"""GAP-USAT-RELAY-ANON (2026-10-09): the usatoday-fetch Edge Function is a
service-role-only, allowlisted relay, not a fetch proxy for the anon key.

The deployed function is supabase/functions/usatoday-fetch/index.ts (deployed
with verify_jwt true). Static checks; the live behaviour (anon and publishable
keys refused with 403) is checked by hand at deploy time and recorded in the
risk register.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "supabase" / "functions" / "usatoday-fetch" / "index.ts").read_text(encoding="utf-8")
CALLER = (ROOT / "ops" / "watchdog" / "pull_usatoday.py").read_text(encoding="utf-8")


GATE = 'callerRole(req.headers, (name) => Deno.env.get(name)) !== "service_role"'


class RelaySource(unittest.TestCase):
    def test_service_role_is_required_before_any_fetch(self):
        self.assertIn(GATE, SRC)
        self.assertLess(SRC.index(GATE), SRC.index("await fetch("))
        self.assertIn('import { callerRole } from "./auth.ts";', SRC)

    def test_hosts_are_the_usatoday_set_with_path_rules(self):
        hosts = set(re.findall(r'^\s*"([a-z0-9.-]+)":\s*\[', SRC, re.M))
        self.assertEqual({"www.usatoday.com", "usatoday.com", "amp.usatoday.com", "www.gannett-cdn.com"}, hosts)

    def test_redirects_are_checked_hop_by_hop(self):
        self.assertIn('redirect: "manual"', SRC)
        self.assertNotIn('redirect: "follow"', SRC)
        self.assertIn("allowed(new URL(location, target)", SRC)

    def test_the_ingest_sends_the_service_key(self):
        self.assertIn('os.environ.get("SUPABASE_SERVICE_KEY"', CALLER)
        self.assertIn('"Authorization": "Bearer " + key', CALLER)


# JEG-1700: who counts as the service role, run in node against ./auth.ts.
# The local runner (JEG-1749) sends a new sb_secret_ key on both headers; the
# old check only knew the legacy JWT key and answered 403.
SECRET = "sb_secret_test_runner_key"
LEGACY = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.sig"  # role: service_role
ANON_JWT = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoiYW5vbiJ9.sig"  # role: anon
PUBLISHABLE = "sb_publishable_test_key"
ENV = {"SUPABASE_SERVICE_ROLE_KEY": LEGACY,
       "SUPABASE_SECRET_KEYS": json.dumps({"default": SECRET}),
       "SUPABASE_PUBLISHABLE_KEYS": json.dumps({"default": PUBLISHABLE})}
CASES = [
    # (name, headers, env, expected role)
    ("new secret key on both headers", {"authorization": "Bearer " + SECRET, "apikey": SECRET}, ENV, "service_role"),
    ("new secret key on apikey only", {"apikey": SECRET}, ENV, "service_role"),
    ("legacy service key", {"authorization": "Bearer " + LEGACY, "apikey": LEGACY}, ENV, "service_role"),
    ("legacy service JWT without env", {"authorization": "Bearer " + LEGACY}, {}, "service_role"),
    ("anon JWT", {"authorization": "Bearer " + ANON_JWT, "apikey": ANON_JWT}, ENV, "anon"),
    ("publishable key", {"authorization": "Bearer " + PUBLISHABLE, "apikey": PUBLISHABLE}, ENV, ""),
    ("unknown secret-shaped key", {"authorization": "Bearer sb_secret_other", "apikey": "sb_secret_other"}, ENV, ""),
    ("no headers", {}, ENV, ""),
    ("empty secret env never matches an empty header", {"authorization": "Bearer ", "apikey": ""},
     {"SUPABASE_SECRET_KEYS": json.dumps({"default": ""})}, ""),
    ("unreadable secret env", {"apikey": SECRET}, {"SUPABASE_SECRET_KEYS": "not json"}, ""),
]
RUNNER = r"""
const { callerRole } = await import(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const out = cases.map(([name, headers, env]) => {
  const h = new Map(Object.entries(headers));
  return callerRole({ get: (k) => h.get(k.toLowerCase()) ?? null }, (k) => env[k]);
});
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class RelayCaller(unittest.TestCase):
    def test_caller_roles(self):
        auth = ROOT / "supabase" / "functions" / "usatoday-fetch" / "auth.ts"
        p = subprocess.run(
            ["node", "--experimental-strip-types", "--no-warnings", "--input-type=module",
             "-e", RUNNER, auth.as_uri(), json.dumps([c[:3] for c in CASES])],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout)
        for (name, _h, _e, want), role in zip(CASES, got):
            with self.subTest(name):
                self.assertEqual(want, role)


if __name__ == "__main__":
    unittest.main()
