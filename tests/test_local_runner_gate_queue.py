"""JEG-2017: PR gates take the gate lock in arrival order, and one gate per (PR, sha).

ci/local/pr-gate.sh used to poll `mkdir gate.lock.d` every 15 s, so whichever
waiter polled first after a release won: on 2026-12-20/21 gates queued for 7
hours were passed by gates queued minutes earlier. It now reuses run-lock.sh's
arrival-order tickets (JEG-1771) in gate-queue.d, and a second submission for a
PR and sha that is already waiting or running exits 3 instead of queueing twice.

These tests run the real pr-gate.sh (macOS /bin/bash 3.2 when present) with a
throwaway HOME, a throwaway git repo and a fake `gh`. DDF_PYTHON points at a fake
python that records which gate got the lock, holds it briefly and fails, so the
gate stops at its venv step right after taking the lock. The first waiter polls
ten times slower than the others, so under the old first-to-poll rule a later
waiter would win.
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
PR_GATE_SH = ROOT / "ci" / "local" / "pr-gate.sh"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")

# Stands in for python3.12: pr-gate.sh calls it first (`-m venv`) once it holds the lock.
FAKE_PYTHON = r"""#!/bin/sh
echo "${GATE_TEST_NAME}" >> "${GATE_TEST_ORDER}"
sleep "${GATE_TEST_HOLD:-0.3}"
exit 1
"""


def wait_for(cond, timeout=15.0, what="condition"):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@unittest.skipUnless(BASH and shutil.which("python3") and shutil.which("ps") and shutil.which("git"),
                     "needs bash, python3, ps and git")
class GateQueue(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ddf-gate-queue-"))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.gates = self.home / "ddf-runner" / "gates"
        self.gates.mkdir(parents=True)
        self.queue = self.gates / "gate-queue.d"
        self.lock = self.gates / "gate.lock.d"
        self.claims = self.gates / "gate-claims.d"
        self.out = self.tmp / "order"
        self.logs = self.tmp / "logs"
        self.logs.mkdir()

        self.repo = self.tmp / "repo"
        origin = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", str(origin))
        git(self.tmp, "init", "-q", str(self.repo))
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "c")
        git(self.repo, "branch", "-M", "main")
        git(self.repo, "remote", "add", "origin", str(origin))
        git(self.repo, "push", "-q", "origin", "main")
        self.sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, check=True,
                                  capture_output=True, text=True).stdout.strip()

        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text("#!/bin/sh\nexit 0\n")
        self.fake_python = self.tmp / "fake-python"
        self.fake_python.write_text(FAKE_PYTHON)
        for path in (gh, self.fake_python):
            path.chmod(0o755)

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

    def _claims(self):
        return sorted(p.name for p in self.claims.glob("*")) if self.claims.exists() else []

    def _order(self):
        return self.out.read_text().split() if self.out.exists() else []

    def _log(self):
        return "\n".join(f"--- {p.name}\n{p.read_text()}" for p in sorted(self.logs.glob("*")))

    def _commit(self, branch, *paths):
        """A pushed-from-main commit on its own branch that adds `paths`. Returns its sha."""
        git(self.repo, "checkout", "-q", "-b", branch, "main")
        for rel in paths:
            f = self.repo / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"{branch}\n")
        git(self.repo, "add", "-A")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", branch)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()
        git(self.repo, "checkout", "-q", "main")
        return sha

    def _start(self, name, pr, poll_s=0.1, hold_s=0.3, extra_bin=None, sha=None):
        path = f"{self.bin}:{os.environ['PATH']}"
        if extra_bin:
            path = f"{extra_bin}:{path}"
        env = dict(os.environ, HOME=str(self.home), PATH=path,
                   DDF_PYTHON=str(self.fake_python), DDF_GATE_LOCK_POLL_S=str(poll_s),
                   GATE_TEST_NAME=name, GATE_TEST_ORDER=str(self.out), GATE_TEST_HOLD=str(hold_s))
        log = open(self.logs / name, "w")
        self.addCleanup(log.close)
        p = subprocess.Popen([BASH, str(PR_GATE_SH), "--pr", str(pr), sha or self.sha], cwd=self.repo, env=env,
                             stdout=log, stderr=subprocess.STDOUT)
        self.procs.append(p)
        return p

    def _gate(self, name, pr, **kw):
        """Start a gate and wait until it is queued (ticket seen) or already has the lock."""
        p = self._start(name, pr, **kw)
        wait_for(lambda: any(t.endswith(f".{p.pid}") for t in self._tickets()) or name in self._order(),
                 what=f"{name}'s ticket\n{self._log()}")
        return p

    def _hold_lock(self, pid):
        """A gate holding the lock, as an older pr-gate.sh leaves it: no ticket, pid file only."""
        self.lock.mkdir()
        (self.lock / "pid").write_text(f"{pid}\n")

    def test_gates_start_in_arrival_order_skipping_dead_ones(self):
        holder = self._sleeper()
        self._hold_lock(holder.pid)

        first = self._gate("first", 1, poll_s=1.0)
        crashed = self._gate("crashed", 2)
        crashed.send_signal(signal.SIGKILL)  # no trap runs: its ticket and claim stay behind
        crashed.wait()
        # A ticket whose pid now belongs to another process (e.g. after a reboot).
        impostor = self._sleeper()
        (self.queue / f"{time.time_ns():020d}.{impostor.pid}").write_text("Thu Jan  1 00:00:00 1970\n")
        second = self._gate("second", 3)
        third = self._gate("third", 4)
        self.assertEqual(5, len(self._tickets()))

        time.sleep(0.5)
        self.assertEqual([], self._order(), "no gate may start while another holds the lock")

        holder.kill()  # the holder dies without releasing: stale-holder cleanup
        holder.wait()
        for p in (first, second, third):
            self.assertEqual(1, p.wait(timeout=30), self._log())  # 1: the fake venv step fails

        self.assertEqual(["first", "second", "third"], self._order(), self._log())
        self.assertEqual([], self._tickets(), "dead tickets are removed and live ones leave on exit")
        self.assertFalse(self.lock.exists())
        self.assertEqual([f"pr2-{self.sha}"], self._claims(), "finished gates drop their claims")
        log = self._log()
        self.assertIn(f"Removing stale gate lock (pid {holder.pid} is gone)", log)
        self.assertIn("skipping dead waiter", log)
        self.assertIn(f".{crashed.pid}", log)
        self.assertIn(f".{impostor.pid}", log)

    def test_draft_only_gates_go_first_and_never_interrupt(self):
        # JEG-2142: draft-only gates pass waiting full gates; arrival order holds within each group.
        full = self._commit("full", "pipelines/x.py")
        mixed = self._commit("mixed", "app/draft/a.js", "app/v2/b.js")  # one file outside the lane: a full gate
        draft1 = self._commit("draft1", "app/draft/a.js", "docs/claude-log/n.md")
        draft2 = self._commit("draft2", "tests/test_draft_x.py")
        holder = self._sleeper()
        self._hold_lock(holder.pid)
        gates = [self._gate(n, i + 1, sha=s, poll_s=p) for i, (n, s, p) in enumerate(
            (("full", full, 0.1), ("mixed", mixed, 0.1), ("draft1", draft1, 1.0), ("draft2", draft2, 0.1)))]
        self.assertEqual([gates[i].pid for i in (2, 3, 0, 1)], [int(t.split(".")[1]) for t in self._tickets()], self._log())
        time.sleep(0.5)
        self.assertEqual([], self._order(), "a draft gate waits for the gate that is running")
        self.assertTrue(self.lock.is_dir())
        holder.kill()
        holder.wait()
        for p in gates:
            self.assertEqual(1, p.wait(timeout=30), self._log())
        self.assertEqual(["draft1", "draft2", "full", "mixed"], self._order(), self._log())
        self.assertEqual(2, self._log().count("queueing ahead of full gates"), self._log())
        self.assertEqual([], self._tickets())

    def test_a_file_moved_into_the_draft_lane_does_not_jump(self):
        (self.repo / "pipelines").mkdir()
        (self.repo / "pipelines" / "old.py").write_text("same content\n" * 20)
        git(self.repo, "add", "-A")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "old")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "checkout", "-q", "-b", "move")
        (self.repo / "tools").mkdir()
        git(self.repo, "mv", "pipelines/old.py", "tools/draft_new.py")
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "move")
        moved = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(1, self._start("move", 1, sha=moved).wait(timeout=30), self._log())
        self.assertNotIn("queueing ahead", self._log())

    def test_a_failed_lane_check_queues_in_arrival_order(self):
        # No python3 for the check: the gate still runs, at its ordinary place.
        broken = self.tmp / "broken"
        broken.mkdir()
        py = broken / "python3"
        real = shutil.which("python3")
        py.write_text(f'#!/bin/sh\ncase "$*" in *draft_gate.py*) exit 2 ;; esac\nexec "{real}" "$@"\n')
        py.chmod(0o755)
        draft = self._commit("draft", "app/draft/a.js")
        holder = self._sleeper()
        self._hold_lock(holder.pid)
        full = self._gate("full", 1)
        late = self._gate("draft", 2, sha=draft, extra_bin=broken)
        holder.kill()
        holder.wait()
        for p in (full, late):
            self.assertEqual(1, p.wait(timeout=30), self._log())
        self.assertEqual(["full", "draft"], self._order(), self._log())

    def test_a_slow_waiter_never_deletes_the_lock_a_draft_gate_just_took(self):
        # Codex P1 on PR 2799: the ordinary head decides the dead holder's lock is stale, then a draft gate joins ahead,
        # clears it and takes the lock. The first waiter's late removal must not delete the new holder's lock.
        slow = self.tmp / "slow"
        slow.mkdir()
        started = self.tmp / "slow-started"
        for tool, match in (("rm", "*gate.lock.d"), ("python3", "*flock*")):
            f = slow / tool
            f.write_text(f'#!/bin/sh\ncase "$*" in {match}) if [ ! -e "{started}" ]; then touch "{started}"; sleep 3; fi ;; esac\n'
                         f'exec "{shutil.which(tool)}" "$@"\n')
            f.chmod(0o755)
        draft = self._commit("draft", "app/draft/a.js")
        holder = self._sleeper()
        self._hold_lock(holder.pid)
        full = self._gate("full", 1, extra_bin=slow)
        holder.kill()
        holder.wait()
        wait_for(started.exists, what=f"the first waiter to start clearing\n{self._log()}")
        jumper = self._start("draft", 2, sha=draft, hold_s=5)
        wait_for(lambda: "draft" in self._order(), timeout=2.8, what=f"the draft gate to take the lock\n{self._log()}")
        time.sleep(4)  # the first waiter's removal has run by now, and the draft gate still holds the lock
        self.assertIsNone(jumper.poll(), self._log())
        self.assertEqual(["draft"], self._order(), "two gates ran at once\n" + self._log())
        self.assertEqual(str(jumper.pid), (self.lock / "pid").read_text().strip())
        for p in (jumper, full):
            self.assertEqual(1, p.wait(timeout=30), self._log())
        self.assertEqual(["draft", "full"], self._order(), self._log())
        self.assertFalse(self.lock.exists())

    def test_failed_temp_cleanup_does_not_stop_the_gate(self):
        # Codex P2 on PR 2799.
        failing = self.tmp / "failing-tmp-rm"
        failing.mkdir()
        rm = failing / "rm"
        rm.write_text('#!/bin/sh\ncase "$*" in *"/tmp."*) exit 1 ;; esac\nexec /bin/rm "$@"\n')
        rm.chmod(0o755)
        gate = self._start("only", 1, extra_bin=failing, sha=self._commit("draft", "app/draft/a.js"))
        self.assertEqual(1, gate.wait(timeout=30), self._log())
        self.assertEqual(["only"], self._order(), self._log())

    def test_duplicate_submission_exits_while_waiting_or_running(self):
        holder = self._sleeper()
        self._hold_lock(holder.pid)
        original = self._gate("original", 7, hold_s=3)

        waiting_dup = self._start("waiting-dup", 7)
        self.assertEqual(3, waiting_dup.wait(timeout=10), self._log())
        self.assertIn(f"already waiting or running as pid {original.pid}", (self.logs / "waiting-dup").read_text())

        other_pr = self._gate("other-pr", 8)  # same sha, another PR: a separate gate
        self.assertEqual(2, len(self._tickets()), "the duplicate never joined the queue")

        holder.kill()
        holder.wait()
        wait_for(lambda: "original" in self._order(), what=f"original to take the lock\n{self._log()}")
        running_dup = self._start("running-dup", 7)
        self.assertEqual(3, running_dup.wait(timeout=10), self._log())

        self.assertEqual(1, original.wait(timeout=30), self._log())
        self.assertEqual(1, other_pr.wait(timeout=30), self._log())
        self.assertEqual(["original", "other-pr"], self._order(), self._log())
        self.assertEqual([], self._claims())

        again = self._start("again", 7)  # once the first gate is done, the PR can be gated again
        self.assertEqual(1, again.wait(timeout=30), self._log())
        self.assertEqual(["original", "other-pr", "again"], self._order())

    def test_stale_claims_are_taken_over(self):
        self.claims.mkdir()
        dead = subprocess.Popen(["true"])
        dead.wait()
        (self.claims / f"pr5-{self.sha}").mkdir()
        (self.claims / f"pr5-{self.sha}" / "owner").write_text(f"{dead.pid} Thu Jan  1 00:00:00 1970\n")
        reused = self._sleeper()  # the owner's pid now belongs to another process
        (self.claims / f"pr6-{self.sha}").mkdir()
        (self.claims / f"pr6-{self.sha}" / "owner").write_text(f"{reused.pid} Thu Jan  1 00:00:00 1970\n")

        for name, pr in (("after-dead", 5), ("after-reuse", 6)):
            self.assertEqual(1, self._start(name, pr).wait(timeout=30), self._log())
        self.assertEqual(["after-dead", "after-reuse"], self._order(), self._log())
        self.assertEqual(2, self._log().count("Taking over a stale claim"), self._log())
        self.assertEqual([], self._claims())

    def test_claim_without_owner_counts_as_live_until_two_minutes_old(self):
        young = self.claims / f"pr9-{self.sha}"
        young.mkdir(parents=True)
        self.assertEqual(3, self._start("young", 9).wait(timeout=10), self._log())
        self.assertTrue(young.is_dir())

        old = time.time() - 300
        os.utime(young, (old, old))
        self.assertEqual(1, self._start("old", 9).wait(timeout=30), self._log())
        self.assertEqual(["old"], self._order())

    def test_exit_never_removes_a_lock_another_gate_holds(self):
        # The old cleanup ran `rm -rf gate.lock.d` whatever its pid said.
        other = self._sleeper()
        gate = self._gate("first", 1, hold_s=1.5)
        wait_for(lambda: "first" in self._order(), what="first to take the lock")
        (self.lock / "pid").write_text(str(other.pid))
        self.assertEqual(1, gate.wait(timeout=10), self._log())
        self.assertTrue(self.lock.is_dir(), "another gate's lock must survive our exit")
        self.assertIn("no longer ours", self._log())

    def test_failing_worktree_cleanup_still_releases_lock_ticket_and_claim(self):
        # Under set -e (bash 3.2) a failing `rm -rf "${WT}"` used to end the EXIT
        # trap before the release, leaving gate.lock.d behind.
        failing = self.tmp / "failing-rm"
        failing.mkdir()
        rm = failing / "rm"
        rm.write_text('#!/bin/sh\ncase "$*" in *"/wt-"*) exit 1 ;; esac\nexec /bin/rm "$@"\n')
        rm.chmod(0o755)
        gate = self._start("first", 1, extra_bin=failing)
        self.assertEqual(1, gate.wait(timeout=30), self._log())
        self.assertEqual(["first"], self._order())
        self.assertFalse(self.lock.exists(), self._log())
        self.assertEqual([], self._tickets())
        self.assertEqual([], self._claims())


if __name__ == "__main__":
    unittest.main()
