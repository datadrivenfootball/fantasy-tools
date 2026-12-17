"""JEG-1700: the local runner must not drop a dispatch of the same workflow
with different inputs.

The source probe starts one trade-chart-ingest per source in the same second
(source=cbs, source=usatoday). On GitHub those queue in the workflow's
concurrency group. ci/local/run-workflow.sh locked on the workflow file name
alone, so every dispatch but the first logged "already running ... skipping"
and exited 1: the USA Today ingest was dropped three times on 2026-11-30 and
the probe gave up after four attempts.

The test runs run-workflow.sh with a throwaway HOME. Another run of the same
workflow holds the per-workflow lock and the global run lock (both owned by a
live process). A dispatch with different inputs must wait for the run lock
(it is still running when the test stops it); an identical dispatch must
still skip at once.

JEG-1771: the waiting dispatch queues a ticket in run-queue.d that its EXIT
trap removes, writes a log named <ts>-<pid>-<file>.log, and pages.yml locks on
the file name alone (it skips the run lock, so inputs must not let a second
deploy start beside the first).
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "ci" / "local" / "run-workflow.sh"
WF = "trade-chart-ingest.yml"


def lock_key(inputs_json: str) -> str:
    """The script's lock key: sha256 of the inputs as sorted JSON, 12 hex
    digits. test_identical_dispatch_still_skips fails if the two disagree."""
    canon = json.dumps(json.loads(inputs_json), sort_keys=True)
    return hashlib.sha256(canon.encode()).hexdigest()[:12]


@unittest.skipUnless(shutil.which("bash") and shutil.which("python3"), "needs bash and python3")
class LocalRunnerLock(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="ddf-runner-lock-"))
        self.locks = self.home / "ddf-runner" / "locks"
        self.locks.mkdir(parents=True)
        # A live process stands in for the run already in progress.
        self.holder = subprocess.Popen(["sleep", "60"])
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        self.holder.kill()
        self.holder.wait()
        shutil.rmtree(self.home, ignore_errors=True)

    def _hold(self, inputs_json: str):
        key = lock_key(inputs_json)
        self.assertRegex(key, r"^[0-9a-f]{12}$")
        (self.locks / f"{WF}.{key}.lock").write_text(str(self.holder.pid))
        # The pre-JEG-1700 lock name, so the old script also sees a live run.
        (self.locks / f"{WF}.lock").write_text(str(self.holder.pid))
        run_lock = self.locks / "run.lock.d"
        run_lock.mkdir()
        (run_lock / "pid").write_text(str(self.holder.pid))

    def _dispatch(self, inputs_json: str, wait: float = 4.0, wf: str = WF, while_running=None, path_prefix=""):
        env = {"HOME": str(self.home), "PATH": path_prefix + os.environ.get("PATH", "/usr/bin:/bin")}
        p = subprocess.Popen(["bash", str(SCRIPT), wf, inputs_json], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             start_new_session=True)
        deadline = time.time() + wait
        while time.time() < deadline and p.poll() is None:
            time.sleep(0.1)
        running = p.poll() is None
        if running and while_running:
            while_running(p.pid)
        if running:
            os.killpg(p.pid, signal.SIGTERM)
        out, _ = p.communicate(timeout=30)
        self.pid = p.pid
        return running, p.returncode, out

    def _queue(self):
        queue = self.locks / "run-queue.d"
        return sorted(t.name for t in queue.glob("*")) if queue.exists() else []

    def test_different_inputs_wait_instead_of_being_dropped(self):
        self._hold(json.dumps({"mode": "write", "source": "cbs", "probe_fp": "aaa"}))
        running, rc, out = self._dispatch(json.dumps({"mode": "write", "source": "usatoday", "probe_fp": "bbb"}))
        self.assertNotIn("already running", out)
        self.assertTrue(running, "a usatoday dispatch must wait for the cbs run, not exit (rc=%r): %s" % (rc, out))

    def test_waiting_dispatch_queues_a_ticket_and_its_own_log(self):
        self._hold(json.dumps({"source": "cbs"}))
        seen = {}

        def check(pid):
            seen["queue"] = self._queue()
            seen["logs"] = sorted(p.name for p in (self.home / "Library/Logs/ddf-runner").glob("*.log"))

        running, rc, out = self._dispatch(json.dumps({"source": "usatoday"}), while_running=check)
        self.assertTrue(running, out)
        self.assertEqual(1, len(seen["queue"]), seen)
        self.assertRegex(seen["queue"][0], r"^\d{20}\.%d$" % self.pid)
        self.assertEqual(1, len(seen["logs"]), seen)
        self.assertRegex(seen["logs"][0], r"^\d{8}T\d{6}Z-%d-%s\.log$" % (self.pid, WF.replace(".", r"\.")))
        self.assertEqual([], self._queue(), "the EXIT trap removes the ticket")

    def test_pages_locks_on_file_name_only(self):
        (self.locks / "pages.yml.lock").write_text(str(self.holder.pid))
        # Safety net: if the lock ever regresses, a stub df reports a full disk so
        # the dispatch refuses to deploy instead of reaching secrets and Cloudflare.
        stubs = self.home / "stubs"
        stubs.mkdir()
        (stubs / "df").write_text("#!/bin/sh\necho 'Filesystem 1M-blocks Used Available'\necho 'stub 1 1 0'\n")
        (stubs / "df").chmod(0o755)
        running, rc, out = self._dispatch(json.dumps({"retry_of": "123"}), wf="pages.yml",
                                          path_prefix=f"{stubs}:")
        self.assertFalse(running)
        self.assertEqual(1, rc)
        self.assertIn("already running", out)

    def test_identical_dispatch_still_skips(self):
        inputs = json.dumps({"mode": "write", "source": "usatoday", "probe_fp": "bbb"})
        self._hold(inputs)
        # Same inputs in another key order: still the same dispatch.
        reordered = json.dumps({"probe_fp": "bbb", "source": "usatoday", "mode": "write"})
        running, rc, out = self._dispatch(reordered)
        self.assertFalse(running)
        self.assertEqual(1, rc)
        self.assertIn("already running", out)


if __name__ == "__main__":
    unittest.main()
