"""JEG-2401: the public site's own hosting: its two proxied addresses, its AI skill, and its publish script."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import build_public_site as bps  # noqa: E402
import public_privacy as pp  # noqa: E402
from tests.test_public_tool_names import PUBLIC_TOOLS, _bad_tokens_in_text  # noqa: E402

MANIFEST = json.loads(bps.MANIFEST.read_text(encoding="utf-8"))
ADDRESSES = MANIFEST["addresses"]


class Addresses(unittest.TestCase):
    def test_every_address_is_on_the_public_site(self):
        """No address names the project behind the functions, and each path is one this site serves."""
        host = urlparse(ADDRESSES["site_url"]).hostname
        self.assertEqual({urlparse(u).hostname for u in ADDRESSES.values()}, {host})
        self.assertIn(host, pp.ALLOWED_HOSTS)
        functions = ROOT / "public-host" / "functions"
        for key in ("tool_url", "values_url"):
            self.assertTrue((functions / (urlparse(ADDRESSES[key]).path.strip("/") + ".js")).is_file(), key)
        self.assertIn(urlparse(ADDRESSES["skill_url"]).path.strip("/"), bps.SKILL_FILES)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_proxy(self):
        done = subprocess.run(["node", str(ROOT / "tests/node/public_host_proxy_check.mjs")],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "ok"), done.stderr)


class Skill(unittest.TestCase):
    def test_skill_names_no_source_and_only_public_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            bps.write_skill(Path(tmp), MANIFEST)
            text = (Path(tmp) / "skill.txt").read_text(encoding="utf-8")
            with zipfile.ZipFile(Path(tmp) / "skill.zip") as zf:
                self.assertEqual(zf.namelist(), ["data-driven-football/SKILL.md"])
                self.assertEqual(zf.read("data-driven-football/SKILL.md").decode("utf-8"), text)
            (Path(tmp) / "skill.zip").unlink()
            self.assertEqual(pp.check_denylist_only(Path(tmp)), [])
        self.assertIn(ADDRESSES["tool_url"], text)
        self.assertNotIn("{{", text)
        arguments = {"league_paste", "my_team"}
        self.assertEqual([t for t in _bad_tokens_in_text(text, PUBLIC_TOOLS) if not any(a in t for a in arguments)], [])


class Publish(unittest.TestCase):
    def publish(self, failing: str = "", drops: int = 0, snapshot: bool = False) -> tuple[int, list[str], str]:
        """Run the script with stand-ins for make, python3 and npx. Nothing is built or published."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "bin").mkdir()
            (root / "public-host").mkdir()
            (root / "data").mkdir()
            if snapshot:
                (root / "data" / ".pr-gate-snapshot").touch()
            calls = root / "calls"
            calls.touch()
            stubs = {
                "make": f'echo "make $1" >> "{calls}"; [ "{failing}" != make ]',
                "python3": f'echo "check $2 $3" >> "{calls}"; [ "{failing}" != check ]',
                "npx": f'echo "upload from ${{PWD##*/}}: $*" >> "{calls}"; [ "$(grep -c upload "{calls}")" -gt {drops} ]',
            }
            for name, body in stubs.items():
                (root / "bin" / name).write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
                (root / "bin" / name).chmod(0o755)
            env = {"PATH": f"{root / 'bin'}:/usr/bin:/bin", "HOME": tmp, "DDF_RUN_DIR": str(root), "DDF_UPLOAD_WAIT": "0",
                   "CLOUDFLARE_API_TOKEN": "stub", "CLOUDFLARE_ACCOUNT_ID": "stub"}
            done = subprocess.run(["/bin/bash", str(ROOT / "ci/local/deploy-public.sh")], env=env, capture_output=True,
                                  text=True, timeout=60)
            return done.returncode, calls.read_text(encoding="utf-8").splitlines(), done.stdout + done.stderr

    def test_builds_checks_then_uploads_from_its_own_folder(self):
        code, calls, out = self.publish()
        self.assertEqual(code, 0, out)
        self.assertEqual(calls[:2], ["make sync-public", "check dist-public --launch"])
        self.assertEqual(len(calls), 3)
        self.assertTrue(calls[2].startswith("upload from public-host: "), calls[2])
        self.assertIn("/dist-public --project-name ddf-public --branch main", calls[2])

    def test_nothing_is_uploaded_after_a_failed_step(self):
        for failing in ("make", "check"):
            with self.subTest(failing):
                code, calls, _ = self.publish(failing=failing)
                self.assertNotEqual(code, 0)
                self.assertEqual([c for c in calls if c.startswith("upload")], [])
        self.assertEqual(self.publish(snapshot=True)[:2], (1, []))

    def test_upload_retries(self):
        code, calls, _ = self.publish(drops=2)
        self.assertEqual((code, len(calls)), (0, 5))
        code, calls, out = self.publish(drops=99)
        self.assertEqual((code, len(calls)), (1, 5))
        self.assertNotIn("Deploy complete", out)


if __name__ == "__main__":
    unittest.main()
