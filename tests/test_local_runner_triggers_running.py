"""JEG-1771 (review note on #1627): ci/local/triggers.py running() must see a
live run under either lock name run-workflow.sh has used: <file>.<inputs-hash>.lock
(JEG-1700) and <file>.lock (before JEG-1700, and pages.yml now). A dead pid is
not running, and one workflow's name must not match a longer one that starts
with it (trade-chart.yml vs trade-chart-ingest.yml).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ci" / "local"))
import triggers  # noqa: E402


class Running(unittest.TestCase):
    def setUp(self):
        self.locks = Path(tempfile.mkdtemp(prefix="ddf-triggers-running-"))
        self.addCleanup(shutil.rmtree, self.locks, True)
        self._saved = triggers.LOCKS
        triggers.LOCKS = self.locks
        self.addCleanup(setattr, triggers, "LOCKS", self._saved)
        self.live = subprocess.Popen(["sleep", "60"])
        self.addCleanup(self.live.wait)
        self.addCleanup(self.live.kill)
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.dead_pid = dead.pid

    def lock(self, name, pid):
        (self.locks / name).write_text(f"{pid}\n")

    def test_no_lock(self):
        self.assertFalse(triggers.running("trade-chart.yml"))

    def test_dead_pid(self):
        self.lock("trade-chart.yml.0123456789ab.lock", self.dead_pid)
        self.lock("trade-chart.yml.lock", self.dead_pid)
        self.assertFalse(triggers.running("trade-chart.yml"))

    def test_live_new_style_lock(self):
        self.lock("trade-chart.yml.0123456789ab.lock", self.live.pid)
        self.assertTrue(triggers.running("trade-chart.yml"))

    def test_live_old_style_lock(self):
        self.lock("trade-chart.yml.lock", self.live.pid)
        self.assertTrue(triggers.running("trade-chart.yml"))
        self.lock("pages.yml.lock", self.live.pid)
        self.assertTrue(triggers.running("pages.yml"))

    def test_prefix_of_another_workflow_does_not_match(self):
        self.lock("trade-chart-ingest.yml.0123456789ab.lock", self.live.pid)
        self.lock("trade-chart-ingest.yml.lock", self.live.pid)
        self.assertFalse(triggers.running("trade-chart.yml"))
        self.assertTrue(triggers.running("trade-chart-ingest.yml"))

    def test_garbage_pid_is_not_running(self):
        self.lock("trade-chart.yml.lock", "unknown")
        self.assertFalse(triggers.running("trade-chart.yml"))


if __name__ == "__main__":
    unittest.main()
