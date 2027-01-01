"""JEG-2005: the Chromium launch abort is INFRA, retried once, never `failed`.

On 2026-12-17 gates started together killed 24 PR heads with a headless Chromium
launch abort (FATAL:mach_port_rendezvous.cc / bootstrap_check_in). Jeremy,
2026-12-22 (option A): pr-gate.sh retries a blocking step whose own log shows
the abort once; if it aborts again the result is `infra`, merge-pr.sh refuses
it, and the poller (triggers.py) may gate that head one more time.

The pr-gate.sh tests run the real script (macOS /bin/bash 3.2 when present) with
a throwaway HOME and git repo, a fake `gh`, and a fake gate venv python whose
gate_steps.py output is a step list chosen by each test. No browser runs.

Run: python3 -m unittest tests.test_local_gate_infra_retry
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
CI_LOCAL = ROOT / "ci" / "local"
BASH = "/bin/bash" if os.path.exists("/bin/bash") else shutil.which("bash")
ABORT = ("[1217/201301.123:FATAL:mach_port_rendezvous.cc(399)] Check failed: kr == KERN_SUCCESS. "
         "bootstrap_check_in org.chromium.Chromium.MachPortRendezvousServer.1234: Permission denied (1100)")

# Stands in for ~/ddf-runner/gates/venv/bin/python: pip and playwright installs are
# no-ops, gate_steps.py prints the test's steps, everything else is real Python.
FAKE_VENV_PYTHON = f"""#!/bin/sh
case "$1 $2" in "-m pip"|"-m playwright") exit 0;; esac
case "$1" in */gate_steps.py) cat "$GATE_TEST_STEPS"; exit 0;; esac
exec {sys.executable} "$@"
"""

FAKE_GH = """#!/bin/sh
echo "$*" >> "$GATE_TEST_GH_LOG"
case "$1 $2" in
  "pr view")
    case "$*" in
      *mergeCommit*) echo merged0;;
      *) printf '{"state":"OPEN","isDraft":false,"baseRefName":"main","headRefOid":"%s","mergeable":"MERGEABLE","title":"t"}\\n' "$GATE_TEST_SHA";;
    esac;;
esac
exit 0
"""


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def step(name, run, blocking=True):
    return {"check": "preview", "name": name, "blocking": blocking, "env": {}, "run": run}


def aborts_loudly_then_passes(counter, aborts):
    """Like aborts_then_passes, but the abort is followed by about 1 MB of output."""
    return (f'n=$(cat "{counter}" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "{counter}"; '
            f'if [ $n -le {aborts} ]; then echo "{ABORT}" >&2; head -c 1048576 /dev/zero | tr "\\0" x; echo; exit 1; fi; echo rendered')


def aborts_then_passes(counter, aborts):
    """A step that prints the Chromium abort and fails its first `aborts` runs."""
    return (f'n=$(cat "{counter}" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "{counter}"; '
            f'if [ $n -le {aborts} ]; then echo "{ABORT}" >&2; exit 1; fi; echo rendered')


class _Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ddf-gate-infra-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.gates = self.home / "ddf-runner" / "gates"
        (self.gates / "results").mkdir(parents=True)
        venv_bin = self.gates / "venv" / "bin"
        venv_bin.mkdir(parents=True)
        (venv_bin / "python").write_text(FAKE_VENV_PYTHON)
        (venv_bin / "python").chmod(0o755)

        self.repo = self.tmp / "repo"
        origin = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", str(origin))
        git(self.tmp, "init", "-q", str(self.repo))
        git(self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "c")
        git(self.repo, "branch", "-M", "main")
        git(self.repo, "remote", "add", "origin", str(origin))
        git(self.repo, "push", "-q", "origin", "main")
        self.sha = git(self.repo, "rev-parse", "HEAD")

        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.bin / "gh").write_text(FAKE_GH)
        (self.bin / "gh").chmod(0o755)
        self.gh_log = self.tmp / "gh.log"
        self.gh_log.touch()

    def env(self, **extra):
        env = {
            "HOME": str(self.home),
            "PATH": f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin",
            "GATE_TEST_GH_LOG": str(self.gh_log),
            "GATE_TEST_SHA": self.sha,
            "DDF_GATE_INFRA_RETRY_DELAY_S": "0",
            "DDF_GATE_LOCK_POLL_S": "0.1",
        }
        env.update(extra)
        return env

    def result(self):
        path = self.gates / "results" / self.sha
        return path.read_text().strip() if path.exists() else ""


@unittest.skipUnless(BASH and shutil.which("git"), "needs bash and git")
class PrGateInfraRetry(_Sandbox):
    def gate(self, steps):
        steps_file = self.tmp / "steps.json"
        steps_file.write_text(json.dumps(steps))
        return subprocess.run([BASH, str(CI_LOCAL / "pr-gate.sh"), "--pr", "7", self.sha], cwd=self.repo,
                              env=self.env(GATE_TEST_STEPS=str(steps_file)),
                              capture_output=True, text=True, timeout=120)

    def statuses(self):
        return [line for line in self.gh_log.read_text().splitlines() if "/statuses/" in line]

    def test_abort_then_pass_passes(self):
        counter = self.tmp / "render-runs"
        out = self.gate([step("render", aborts_then_passes(counter, 1)), step("unit", "true")])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(counter.read_text().strip(), "2", "the aborted step runs exactly twice")
        self.assertTrue(self.result().startswith(f"passed {self.sha}"), self.result())
        self.assertIn("retrying once", out.stdout)
        self.assertIn("state=success", self.statuses()[-1])

    def test_abort_twice_is_infra_not_failed(self):
        counter = self.tmp / "render-runs"
        out = self.gate([step("render", aborts_then_passes(counter, 5)), step("unit", "true")])
        self.assertEqual(out.returncode, 4, out.stdout + out.stderr)
        self.assertEqual(counter.read_text().strip(), "2", "retried once, not more")
        self.assertTrue(self.result().startswith(f"infra {self.sha}"), self.result())
        self.assertNotIn("failed", self.result())
        self.assertIn("PR GATE INFRA", out.stdout)
        self.assertIn("state=error", self.statuses()[-1])

    def test_abort_before_a_large_log_is_still_retried(self):
        # Codex P2 on 2148bfd49: a pipe into grep -q lost the match under pipefail.
        counter = self.tmp / "render-runs"
        out = self.gate([step("render", aborts_loudly_then_passes(counter, 1)), step("unit", "true")])
        self.assertEqual(out.returncode, 0, out.stdout[-2000:] + out.stderr[-2000:])
        self.assertEqual(counter.read_text().strip(), "2")
        self.assertTrue(self.result().startswith(f"passed {self.sha}"), self.result())

    def test_ordinary_failure_stays_failed_and_is_not_retried(self):
        counter = self.tmp / "unit-runs"
        run = f'n=$(cat "{counter}" 2>/dev/null || echo 0); echo $((n+1)) > "{counter}"; echo "AssertionError: boom"; exit 1'
        out = self.gate([step("unit", run)])
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertEqual(counter.read_text().strip(), "1", "an ordinary failure is not retried")
        self.assertTrue(self.result().startswith(f"failed {self.sha}"), self.result())
        self.assertIn("state=failure", self.statuses()[-1])

    def test_abort_retry_then_real_failure_is_failed(self):
        # The retry fails without the abort: that is a real failure, recorded as before.
        counter = self.tmp / "render-runs"
        run = (f'n=$(cat "{counter}" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "{counter}"; '
               f'if [ $n -eq 1 ]; then echo "{ABORT}"; else echo "AssertionError: tap target"; fi; exit 1')
        out = self.gate([step("render", run)])
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertTrue(self.result().startswith(f"failed {self.sha}"), self.result())

    def test_real_failure_wins_over_infra(self):
        out = self.gate([step("render", aborts_then_passes(self.tmp / "r", 5)),
                         step("unit", 'echo "AssertionError: boom"; exit 1')])
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertTrue(self.result().startswith(f"failed {self.sha}"), self.result())

    def test_non_blocking_abort_is_not_retried(self):
        counter = self.tmp / "warn-runs"
        out = self.gate([step("optional", aborts_then_passes(counter, 5), blocking=False)])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(counter.read_text().strip(), "1")


@unittest.skipUnless(BASH and shutil.which("python3"), "needs bash and python3")
class MergePrRefusesInfra(_Sandbox):
    def merge(self, result):
        (self.gates / "results" / self.sha).write_text(result + "\n")
        env = self.env()
        env["PATH"] = f"{self.bin}:{Path(sys.executable).parent}:/usr/bin:/bin"
        return subprocess.run([BASH, str(CI_LOCAL / "merge-pr.sh"), "7"], env=env,
                              capture_output=True, text=True, timeout=60)

    def test_infra_result_is_refused(self):
        out = self.merge(f"infra {self.sha} 2026-12-22T00:00:00Z /tmp/log")
        self.assertEqual(out.returncode, 1)
        self.assertIn("INFRA", out.stderr)
        self.assertNotIn("pr merge", self.gh_log.read_text())

    def test_passed_result_still_merges(self):
        out = self.merge(f"passed {self.sha} 2026-12-22T00:00:00Z /tmp/log")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("pr merge 7", self.gh_log.read_text())


class PollerRegatesInfraOnce(unittest.TestCase):
    """triggers.gate_tick: an `infra` head gets one more automatic gate, then no more."""

    def setUp(self):
        sys.path.insert(0, str(CI_LOCAL))
        import triggers
        self.triggers = triggers
        self.tmp = Path(tempfile.mkdtemp(prefix="ddf-gate-infra-poll-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "results").mkdir()
        self.sha = "a" * 40
        pr_line = json.dumps({"number": 7, "sha": self.sha, "ref": "b", "draft": False, "repo": triggers.SLUG})
        listing = subprocess.CompletedProcess([], 0, stdout=pr_line + "\n", stderr="")
        no_gate_running = subprocess.CompletedProcess([], 1, stdout="", stderr="")
        self.launched = []

        def fake_run(argv, **_kw):
            return listing if argv[0] == "gh" else no_gate_running

        for target, value in (("GATES", self.tmp), ("RUNNER", self.tmp), ("LOCKS", self.tmp),
                              ("free_mb", lambda: 10 ** 6), ("pid_alive", lambda _p: False),
                              ("git", lambda *a, **k: None), ("log", lambda _m: None),
                              ("launch", lambda argv, *a, **k: self.launched.append(argv) or 1)):
            patcher = mock.patch.object(triggers, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(triggers.subprocess, "run", fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(triggers, "DirLock", mock.MagicMock())
        patcher.start()
        self.addCleanup(patcher.stop)
        # Already gated once, automatically.
        self.state = {"gate_baseline": [], "gate_seen": {self.sha: 0}, "gate_tried": {self.sha: 1}}

    def write_result(self, word):
        (self.tmp / "results" / self.sha).write_text(f"{word} {self.sha} 2026-12-22T00:00:00Z /tmp/log\n")

    def test_infra_head_is_regated_once(self):
        self.write_result("infra")
        self.triggers.gate_tick(self.state)
        self.assertEqual(len(self.launched), 1)
        self.assertIn(self.sha, self.state["gate_infra_retried"])
        self.triggers.gate_tick(self.state)  # still infra after the re-gate: no loop
        self.assertEqual(len(self.launched), 1)

    def test_failed_head_is_not_regated(self):
        self.write_result("failed")
        self.triggers.gate_tick(self.state)
        self.assertEqual(self.launched, [])

    def test_passed_head_is_not_regated(self):
        self.write_result("passed")
        self.triggers.gate_tick(self.state)
        self.assertEqual(self.launched, [])


class GateScriptRules(unittest.TestCase):
    def test_detection_matches_both_markers_only(self):
        gate = (CI_LOCAL / "pr-gate.sh").read_text()
        self.assertIn("grep -qE 'mach_port_rendezvous|bootstrap_check_in' <<<", gate)


if __name__ == "__main__":
    unittest.main()
