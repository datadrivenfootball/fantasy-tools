"""JEG-1929: runner cleanup keeps fresh and in-use act workspaces.

ci/local/cleanup.sh ran after every DDF run and deleted every
~/.cache/act/<16 hex> folder, checking only the DDF run lock. Other runners on
the Mac (ARC) run act in host mode inside those folders too, so two ARC
validate runs lost their workspace mid-run (FileNotFoundError; cleanup.log
showed ~3 GB freed inside those runs, with act_busy=0).

Each test runs cleanup.sh with a throwaway HOME holding fake act workspaces:
one untouched for 3 hours, one touched just now. With no act running the old
one goes and the fresh one stays. With an act running, both stay.

A fake pgrep on PATH decides whether act "is running", so the result does not
depend on act jobs the Mac mini happens to be running. One test also starts a
real process named "act" and uses the system pgrep (skipped where there is no
pgrep).
"""
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "ci" / "local" / "cleanup.sh"
OLD = "0123456789abcdef"
FRESH = "fedcba9876543210"
NOT_ACT = "keep-me-not-a-workspace"


@unittest.skipUnless(shutil.which("bash"), "needs bash")
class ActCacheCleanup(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="ddf-act-cleanup-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.cache = self.home / ".cache" / "act"
        self.logs = self.home / "Library" / "Logs" / "ddf-runner"
        self.logs.mkdir(parents=True)
        (self.home / "ddf-runner" / "locks").mkdir(parents=True)
        self.bin = self.home / "fakebin"
        self.bin.mkdir()
        three_hours_ago = time.time() - 3 * 3600
        for name, stamp in ((OLD, three_hours_ago), (FRESH, None), (NOT_ACT, three_hours_ago)):
            ws = self.cache / name
            (ws / "repo" / "pipelines").mkdir(parents=True)
            (ws / "repo" / "pipelines" / "build.py").write_text("print(1)\n")
            if stamp is not None:
                for p in sorted(ws.rglob("*"), reverse=True) + [ws]:
                    os.utime(p, (stamp, stamp))

    def _fake_pgrep(self, running: bool):
        pg = self.bin / "pgrep"
        pg.write_text("#!/bin/sh\n"
                      f"echo \"$@\" >> '{self.home}/pgrep.calls'\n"
                      f"exit {0 if running else 1}\n")
        pg.chmod(pg.stat().st_mode | stat.S_IXUSR)

    def _cleanup(self, fake_bin=True):
        path = os.environ.get("PATH", "/usr/bin:/bin")
        if fake_bin:
            path = f"{self.bin}:{path}"
        env = {"HOME": str(self.home), "PATH": path}
        r = subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return (self.logs / "cleanup.log").read_text()

    def _survivors(self):
        return sorted(p.name for p in self.cache.iterdir())

    def test_no_act_running_frees_old_keeps_fresh(self):
        self._fake_pgrep(running=False)
        log = self._cleanup()
        self.assertEqual(self._survivors(), sorted([FRESH, NOT_ACT]))
        self.assertIn(f"kept 1 workspace(s) modified within 120 min: {FRESH}", log)
        self.assertIn("act_cache=cleared, act_removed=1, act_kept=1", log)
        self.assertIn("-x act", (self.home / "pgrep.calls").read_text())

    def test_old_folder_with_fresh_file_inside_is_kept(self):
        # A long act job may leave the folder's own mtime old while writing deeper down.
        (self.cache / OLD / "repo" / "pipelines" / "build.py").write_text("print(2)\n")
        self._fake_pgrep(running=False)
        self._cleanup()
        self.assertEqual(self._survivors(), sorted([OLD, FRESH, NOT_ACT]))

    def test_act_running_skips_act_cache(self):
        self._fake_pgrep(running=True)
        log = self._cleanup()
        self.assertEqual(self._survivors(), sorted([OLD, FRESH, NOT_ACT]))
        self.assertIn("act cache skipped: an act process is running", log)
        self.assertIn("act_cache=skipped-act-running", log)

    def test_pgrep_failure_skips_act_cache(self):
        pg = self.bin / "pgrep"
        pg.write_text("#!/bin/sh\nexit 3\n")
        pg.chmod(pg.stat().st_mode | stat.S_IXUSR)
        log = self._cleanup()
        self.assertEqual(self._survivors(), sorted([OLD, FRESH, NOT_ACT]))
        self.assertIn("act_cache=skipped-unknown", log)

    def test_live_run_lock_still_skips(self):
        self._fake_pgrep(running=False)
        holder = subprocess.Popen(["sleep", "60"])
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        lock = self.home / "ddf-runner" / "locks" / "run.lock.d"
        lock.mkdir()
        (lock / "pid").write_text(str(holder.pid))
        log = self._cleanup()
        self.assertEqual(self._survivors(), sorted([OLD, FRESH, NOT_ACT]))
        self.assertIn("act_busy=1, act_cache=skipped-lock", log)

    @unittest.skipUnless(shutil.which("pgrep") and shutil.which("sleep"), "needs pgrep and sleep")
    def test_real_act_process_from_another_runner_keeps_workspaces(self):
        # A process whose name is exactly "act", started outside the DDF runner
        # (no run lock), as ARC's act job would be.
        fake_act = self.bin / "act"
        shutil.copy(shutil.which("sleep"), fake_act)
        proc = subprocess.Popen([str(fake_act), "60"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        deadline = time.time() + 5
        while subprocess.run(["pgrep", "-x", "act"], capture_output=True).returncode != 0:
            self.assertLess(time.time(), deadline, "fake act never showed in pgrep")
            time.sleep(0.05)
        os.remove(fake_act)  # leave the real pgrep on PATH, not a fake one
        log = self._cleanup(fake_bin=False)
        self.assertEqual(self._survivors(), sorted([OLD, FRESH, NOT_ACT]))
        self.assertIn("act_cache=skipped-act-running", log)


if __name__ == "__main__":
    unittest.main()
