"""JEG-1771: queued local-runner runs take the global run lock in arrival order.

Waiters used to loop on `mkdir run.lock.d`, so whichever polled first won. On
2026-11-30 an ESPN run queued at 12:40 UTC started at 14:23, behind a
warehouse run queued 50 minutes later. ci/local/run-lock.sh now gives each
waiter a ticket in run-queue.d and lets only the oldest live one take the lock.

These tests run real bash processes (macOS /bin/bash 3.2 when present)
against a throwaway LOCK_DIR. The first waiter polls ten times slower than the
others, so under the old first-to-poll rule a later waiter would win.
"""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_LOCK_SH = ROOT / "ci" / "local" / "run-lock.sh"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")

# One waiter: join the queue, take the lock, record its name, hold briefly.
DRIVER = r"""
set -euo pipefail
LOCK_DIR="$1"; NAME="$2"; OUT="$3"; HOLD_S="$4"
log() { echo "[${NAME}] $*" >> "${OUT}.log"; }
source "$5"
trap 'run_queue_leave; run_lock_release' EXIT
run_queue_join
run_lock_acquire
echo "${NAME}" >> "${OUT}"
sleep "${HOLD_S}"
"""


def wait_for(cond, timeout=10.0, what="condition"):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


@unittest.skipUnless(BASH and shutil.which("python3") and shutil.which("ps"), "needs bash, python3 and ps")
class RunQueueOrder(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ddf-run-queue-"))
        self.locks = self.tmp / "locks"
        self.locks.mkdir()
        self.queue = self.locks / "run-queue.d"
        self.run_lock = self.locks / "run.lock.d"
        self.out = self.tmp / "order"
        self.driver = self.tmp / "driver.sh"
        self.driver.write_text(DRIVER)
        self.procs = []
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _sleeper(self):
        p = subprocess.Popen(["sleep", "60"])
        self.procs.append(p)
        return p

    # JEG-2036: match only real tickets (<20-digit ns>.<pid>); Python's glob("*")
    # also returns dot files such as .new.<pid>, which are run-lock.sh temp
    # files, not tickets. Including them causes the test to SIGKILL the shell's
    # rename helper and leave the temp file behind.
    _TICKET_RE = re.compile(r"^\d{20}\.\d+$")

    def _tickets(self):
        if not self.queue.exists():
            return []
        return sorted(p.name for p in self.queue.glob("*") if self._TICKET_RE.match(p.name))

    def _waiter(self, name, poll_s, hold_s=0.3):
        env = dict(os.environ, DDF_RUN_LOCK_POLL_S=str(poll_s))
        p = subprocess.Popen([BASH, str(self.driver), str(self.locks), name, str(self.out), str(hold_s),
                              str(RUN_LOCK_SH)], env=env)
        self.procs.append(p)
        # Queued (ticket seen) or already through, when the lock was free to take.
        wait_for(lambda: any(t.endswith(f".{p.pid}") for t in self._tickets()) or name in self._order(),
                 what=f"{name}'s ticket")
        return p

    def _hold_run_lock(self, pid=None):
        self.run_lock.mkdir()
        if pid is not None:
            (self.run_lock / "pid").write_text(str(pid))

    def _order(self):
        return self.out.read_text().split() if self.out.exists() else []

    def _log(self):
        path = Path(f"{self.out}.log")
        return path.read_text() if path.exists() else ""

    def test_waiters_start_in_arrival_order_skipping_dead_ones(self):
        holder = self._sleeper()
        self._hold_run_lock(holder.pid)

        first = self._waiter("first", poll_s=1.0)
        crashed = self._waiter("crashed", poll_s=0.1)
        crashed.send_signal(signal.SIGKILL)  # no trap runs: its ticket stays behind
        crashed.wait()
        # A ticket whose pid now belongs to another process (e.g. after a reboot).
        impostor = self._sleeper()
        (self.queue / f"{time.time_ns():020d}.{impostor.pid}").write_text("Thu Jan  1 00:00:00 1970\n")
        second = self._waiter("second", poll_s=0.1)
        third = self._waiter("third", poll_s=0.1)
        self.assertEqual(5, len(self._tickets()))

        time.sleep(0.5)
        self.assertEqual([], self._order(), "nobody may start while a live run holds the lock")

        holder.kill()  # the holder dies without releasing: stale-lock recovery
        holder.wait()
        for p in (first, second, third):
            self.assertEqual(0, p.wait(timeout=20), self._log())

        self.assertEqual(["first", "second", "third"], self._order(), self._log())
        self.assertEqual([], self._tickets(), "dead tickets are removed and live ones leave on exit")
        self.assertFalse(self.run_lock.exists())
        self.assertIn(f"Removing stale run lock (pid {holder.pid} is gone)", self._log())
        self.assertIn("skipping dead waiter", self._log())
        self.assertIn(f".{crashed.pid}", self._log())
        self.assertIn(f".{impostor.pid}", self._log())

    def test_lock_without_pid_is_cleared_after_two_minutes(self):
        self._hold_run_lock()
        old = time.time() - 300
        os.utime(self.run_lock, (old, old))
        waiter = self._waiter("late", poll_s=0.1)
        self.assertEqual(0, waiter.wait(timeout=10), self._log())
        self.assertEqual(["late"], self._order())
        self.assertIn("no pid for 2+ minutes", self._log())

    def test_fresh_lock_without_pid_is_respected(self):
        self._hold_run_lock()
        waiter = self._waiter("patient", poll_s=0.1)
        time.sleep(1.0)
        self.assertIsNone(waiter.poll(), self._log())
        self.assertEqual([], self._order())
        waiter.send_signal(signal.SIGTERM)
        waiter.wait(timeout=10)
        self.assertEqual([], self._tickets(), "the EXIT trap removes the ticket")


    def test_release_never_removes_a_lock_another_run_holds(self):
        # 2026-12-01: a stray second release deleted the next holder's lock.
        other = self._sleeper()
        waiter = self._waiter("first", poll_s=0.1, hold_s=1.5)
        wait_for(lambda: "first" in self._order(), what="first to take the lock")
        (self.run_lock / "pid").write_text(str(other.pid))
        self.assertEqual(0, waiter.wait(timeout=10), self._log())
        self.assertTrue(self.run_lock.is_dir(), "another run's lock must survive our release")
        self.assertEqual(str(other.pid), (self.run_lock / "pid").read_text())
        self.assertIn("no longer ours", self._log())

    def test_head_waiter_removes_stale_new_temp_files(self):
        # JEG-2036: _run_queue_head must sweep .new.<deadpid> files left by
        # SIGKILLed waiters, while leaving .new.<livepid> files alone.
        self.queue.mkdir(parents=True, exist_ok=True)
        dead = subprocess.Popen(["sleep", "60"])
        dead.kill()
        dead.wait()
        stale = self.queue / f".new.{dead.pid}"
        stale.write_text("stale temp\n")

        # A live pid's temp file must not be touched.
        keeper = subprocess.Popen(["sleep", "60"])
        self.procs.append(keeper)
        live_tmp = self.queue / f".new.{keeper.pid}"
        live_tmp.write_text("live temp\n")

        waiter = self._waiter("solo", poll_s=0.1)
        self.assertEqual(0, waiter.wait(timeout=10), self._log())
        self.assertEqual(["solo"], self._order())
        self.assertFalse(stale.exists(), "_run_queue_head must remove .new.<deadpid>")
        self.assertTrue(live_tmp.exists(), "_run_queue_head must leave .new.<livepid> alone")
        keeper.kill()
        keeper.wait()

    def test_old_lock_with_empty_pid_file_is_cleared_without_spinning(self):
        self._hold_run_lock()
        (self.run_lock / "pid").write_text("")
        old = time.time() - 300
        os.utime(self.run_lock, (old, old))
        waiter = self._waiter("after-empty", poll_s=0.1)
        self.assertEqual(0, waiter.wait(timeout=10), self._log())
        self.assertEqual(["after-empty"], self._order())
        self.assertLessEqual(self._log().count("Removing stale run lock"), 2, self._log())

if __name__ == "__main__":
    unittest.main()
