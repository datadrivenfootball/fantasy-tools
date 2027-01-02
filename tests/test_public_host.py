"""JEG-2401: the public site's own hosting: its two proxied addresses, its AI skill, and its publish script."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import time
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


class AfterThePrivateSite(unittest.TestCase):
    """The pages.yml branch of run-workflow.sh, with stand-ins for git, the private deploy and deploy-public.sh."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.locks = self.home / "ddf-runner" / "locks"
        self.pages_lock = self.locks / "pages.yml.lock"
        self.calls, self.go = self.home / "calls", self.home / "go"
        self.calls.touch()
        scripts, stubs = self.home / "scripts", self.home / "stubs"
        for folder in (scripts, stubs, self.home / "ddf-runner" / "repo" / ".git"):
            folder.mkdir(parents=True)
        for name in ("run-workflow.sh", "run-lock.sh"):
            shutil.copy(ROOT / "ci" / "local" / name, scripts / name)
        (scripts / "secrets.sh").write_text("", encoding="utf-8")
        public = (f'echo "start $NAME" >> "{self.calls}"\n[ "$PUBLIC" = fail ] && exit 1\n'
                  f'while [ ! -e "{self.go}" ]; do sleep 0.1; done\necho "end $NAME" >> "{self.calls}"')
        self.script(self.home / "deploy-public.sh", public)
        self.script(scripts / "deploy-cloudflare.sh", f'echo "private $NAME" >> "{self.calls}"\n[ "$PRIVATE" != fail ]')
        self.script(stubs / "df", "echo head; echo 'x 1 1 99999'")
        self.script(stubs / "git", f'case "$3 $4" in\n"worktree add") mkdir -p "$6/ci/local"; cp "{self.home}/deploy-public.sh" '
                                   '"$6/ci/local/";;\n"worktree remove") rm -rf "$6";;\nesac')
        self.stubs, self.scripts, self.runs = stubs, scripts, []
        self.addCleanup(self.stop)

    def script(self, path: Path, body: str):
        path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def stop(self):
        self.go.touch()
        for run in self.runs:
            if run.poll() is None:
                run.kill()
            run.communicate()

    def start(self, name: str, **env) -> subprocess.Popen:
        run = subprocess.Popen(["/bin/bash", str(self.scripts / "run-workflow.sh"), "pages.yml"], text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               env={"HOME": str(self.home), "PATH": f"{self.stubs}:{Path(sys.executable).parent}:/usr/bin:/bin",
                                    "NAME": name, "PUBLIC": "", "PRIVATE": "", "DDF_RUN_LOCK_POLL_S": "0.1", **env})
        self.runs.append(run)
        return run

    def lines(self) -> list[str]:
        return self.calls.read_text(encoding="utf-8").splitlines()

    def until(self, done, what: str):
        deadline = time.time() + 20
        while not done():
            self.assertLess(time.time(), deadline, f"timed out waiting for {what}: {self.lines()}")
            time.sleep(0.05)

    def test_the_next_private_deploy_never_waits_and_the_newest_public_one_wins(self):
        a = self.start("a")
        self.until(lambda: "start a" in self.lines(), "a's public step")
        later = []
        for name in "bc":
            self.assertFalse(self.pages_lock.exists())
            later.append(self.start(name))
            self.until(lambda: f"private {name}" in self.lines() and not self.pages_lock.exists(), f"{name}'s private deploy")
        self.go.touch()
        out = [run.communicate(timeout=30)[0] for run in (a, *later)]
        self.assertEqual([run.returncode for run in (a, *later)], [0, 0, 0], out)
        self.assertEqual(self.lines(), ["private a", "start a", "private b", "private c", "end a", "start c", "end c"])
        self.assertIn("A newer run is waiting", out[1])
        self.assertEqual([p.name for p in self.locks.iterdir() if p.name.endswith((".lock", ".lock.d"))], [])
        self.assertEqual(list((self.home / "ddf-runner" / "runs").iterdir()), [])

    def test_finishing_leaves_the_next_runs_lock_alone(self):
        a = self.start("a")
        self.until(lambda: "start a" in self.lines(), "a's public step")
        self.pages_lock.write_text("1", encoding="utf-8")
        self.go.touch()
        a.communicate(timeout=30)
        self.assertEqual(self.pages_lock.read_text(encoding="utf-8"), "1")

    def test_a_failed_or_stuck_public_step_does_not_change_the_result(self):
        for env, rc in (({"PUBLIC": "fail"}, 1), ({"DDF_PUBLIC_LIMIT_S": "1"}, 124)):
            with self.subTest(env):
                run = self.start("a", **env)
                out = run.communicate(timeout=30)[0]
                self.assertEqual(run.returncode, 0, out)
                self.assertIn(f"deploy-public.sh failed (rc={rc};", out)
                self.assertFalse((self.locks / "public-site.lock.d").exists())

    def test_no_public_step_after_a_failed_private_deploy(self):
        run = self.start("a", PRIVATE="fail")
        out = run.communicate(timeout=30)[0]
        self.assertEqual((run.returncode, self.lines()), (1, ["private a"]), out)


if __name__ == "__main__":
    unittest.main()
