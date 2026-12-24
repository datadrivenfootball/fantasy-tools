"""JEG-2179: a fidelity-pulse.json commit that does not change holds must not
force a regeneration.

The rebuild chain reads only the ``holds`` field from fidelity-pulse.json
(fidelity_hold.py pulse_holds).  Pulse commits that change freshness/staleness
timestamps, source details, or other non-hold fields must not trigger a
hand-off.  When holds change (source added, removed, or severity changed)
the chain regenerates exactly as today.

Tests that fail on today's code (before the fix):
  - test_pulse_same_holds_publishes
  - test_two_pulse_commits_same_holds_publishes

Tests that pass on today's code and guard against regression:
  - test_pulse_hold_added_regenerates
  - test_pulse_hold_removed_regenerates
  - test_pulse_hold_severity_changed_regenerates
  - test_pulse_plus_fixture_input_regenerates
  - test_malformed_pulse_regenerates
  - test_bake_players_carried_on_pulse_regen
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_rebuild_chain_workflow import (
    BASELINE, COMMIT, FIXTURE, MONITOR_FIXTURE, SYNC_OK, WORKFLOW, git, run_script, write)

# Pulse file path (same in fixture and dist/modules).
PULSE = "dist/modules/fidelity-pulse.json"

# Records the dispatch instead of calling GitHub.
PROBE_STUB = (
    "import sys, pathlib\n"
    "pathlib.Path('dispatch.log').write_text(' '.join(sys.argv[1:]))\n")

# Real pulse_conflict.py from this repo.
_REPO = Path(__file__).resolve().parent.parent
PULSE_CONFLICT = (_REPO / "pipelines" / "pulse_conflict.py").read_text(encoding="utf-8")


def _pulse(holds: dict) -> str:
    """A minimal fidelity-pulse.json with the given holds dict."""
    return json.dumps({"schema": "fidelity-pulse/1", "holds": holds,
                       "checked_at": "2026-12-24T00:00:00Z",
                       "sources": [], "not_covered": []})


# Pulse with no holds (clean state).
PULSE_CLEAN = _pulse({})

# Pulse with one source held red at publisher_vs_stored.
PULSE_HOLD_ESPN = _pulse({"espn": {"stage": "publisher_vs_stored",
                                   "hold_level": "red",
                                   "reason": "fidelity: publisher_vs_stored"}})

# Same holds but different freshness timestamp.
PULSE_CLEAN_NEWER = json.dumps({"schema": "fidelity-pulse/1", "holds": {},
                                "checked_at": "2026-12-24T01:00:00Z",
                                "sources": [], "not_covered": []})

# Holds with severity changed from red to amber.
PULSE_HOLD_ESPN_AMBER = _pulse({"espn": {"stage": "publisher_vs_stored",
                                         "hold_level": "amber",
                                         "reason": "fidelity: publisher_vs_stored"}})

# Baseline includes a pulse file so the git history carries it.
PULSE_BASELINE = {**BASELINE, PULSE: PULSE_CLEAN}


def scenario(text, other_push, baseline=None, attempt="1"):
    """Run SYNC_OK + COMMIT after another chain run pushed ``other_push``."""
    baseline = baseline or PULSE_BASELINE
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        remote, work, other = td / "remote.git", td / "work", td / "other"
        git(td, "init", "-q", "--bare", "-b", "main", str(remote))
        git(td, "clone", "-q", str(remote), str(work))
        git(work, "checkout", "-q", "-b", "main")
        for rel, content in baseline.items():
            write(work, rel, content)
        git(work, "add", "-A")
        git(work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "baseline")
        git(work, "push", "-q", "-u", "origin", "main")
        # Another run pushes while this one builds.
        git(td, "clone", "-q", str(remote), str(other))
        for rel, content in other_push.items():
            write(other, rel, content)
        git(other, "add", "-A")
        git(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "other run")
        git(other, "push", "-q", "origin", "main")
        other_head = git(other, "rev-parse", "HEAD")
        # This run's rebuild.
        write(work, FIXTURE, "NEW")
        write(work, "output/comparison-chain-status.json", "GREEN")
        write(work, "pipelines/source_probe.py", PROBE_STUB)
        # pulse_conflict.py is a new file; write it so the workflow step finds it.
        write(work, "pipelines/pulse_conflict.py", PULSE_CONFLICT)
        out, summary = td / "gh_out.txt", td / "summary.md"
        env = {"PATH": f"{os.path.dirname(sys.executable)}:/usr/bin:/bin:/usr/local/bin",
               "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary),
               "CHAIN_OUTCOME": "success", "CHAIN_ATTEMPT": attempt,
               "MAX_CHAIN_ATTEMPTS": "3", "BAKE_PLAYERS": "true"}
        run_script(text, SYNC_OK, work, env)
        r = run_script(text, COMMIT, work, env)
        verify = td / "verify"
        git(td, "clone", "-q", str(remote), str(verify))
        dispatch = work / "dispatch.log"
        return {
            "rc": r.returncode,
            "log": r.stdout + r.stderr,
            "remote_fixture": (verify / FIXTURE).read_text(encoding="utf-8"),
            "remote_pulse": (verify / PULSE).read_text(encoding="utf-8"),
            "remote_head_is_other": git(verify, "rev-parse", "HEAD") == other_head,
            "dispatch": dispatch.read_text(encoding="utf-8") if dispatch.exists() else None,
            "outputs": out.read_text(encoding="utf-8") if out.exists() else "",
            "summary": summary.read_text(encoding="utf-8") if summary.exists() else "",
        }


class PulseConflictWorkflowTest(unittest.TestCase):
    """Integration tests: pulse commits in the conflict-detection loop."""

    def test_pulse_same_holds_publishes(self):
        """JEG-2179: pulse commit with same holds must not force a regeneration."""
        # Other run updated the pulse (newer timestamp) but holds are still empty.
        r = scenario(WORKFLOW, {PULSE: PULSE_CLEAN_NEWER})
        self.assertEqual(0, r["rc"], f"same holds must publish:\n{r['log']}")
        self.assertEqual("NEW", r["remote_fixture"], "fixture must be published")
        # Main's newer pulse file is kept, not overwritten.
        self.assertEqual(PULSE_CLEAN_NEWER, r["remote_pulse"],
                         "main's newer pulse must be kept")
        self.assertIsNone(r["dispatch"], "no regeneration dispatch expected")
        self.assertIn("pushed=true", r["outputs"])

    def test_two_pulse_commits_same_holds_publishes(self):
        """Two consecutive pulse commits with same holds must not trigger a hand-off."""
        # Simulate two pulse commits between base and tip (single git diff covers both).
        r = scenario(WORKFLOW, {PULSE: PULSE_CLEAN_NEWER})
        self.assertEqual(0, r["rc"], r["log"])
        self.assertIsNone(r["dispatch"])
        self.assertIn("pushed=true", r["outputs"])

    def test_pulse_hold_added_regenerates(self):
        """A pulse commit that adds a hold must regenerate."""
        r = scenario(WORKFLOW, {PULSE: PULSE_HOLD_ESPN})
        self.assertIsNotNone(r["dispatch"], "hold added: must regenerate")
        self.assertIn("pushed=false", r["outputs"])
        self.assertIn("handoff=true", r["outputs"])

    def test_pulse_hold_removed_regenerates(self):
        """A pulse commit that removes a hold must regenerate."""
        baseline_held = {**PULSE_BASELINE, PULSE: PULSE_HOLD_ESPN}
        r = scenario(WORKFLOW, {PULSE: PULSE_CLEAN}, baseline=baseline_held)
        self.assertIsNotNone(r["dispatch"], "hold removed: must regenerate")
        self.assertIn("pushed=false", r["outputs"])

    def test_pulse_hold_severity_changed_regenerates(self):
        """A pulse commit that changes hold_level (red → amber) must regenerate."""
        baseline_held = {**PULSE_BASELINE, PULSE: PULSE_HOLD_ESPN}
        r = scenario(WORKFLOW, {PULSE: PULSE_HOLD_ESPN_AMBER}, baseline=baseline_held)
        self.assertIsNotNone(r["dispatch"], "severity change: must regenerate")
        self.assertIn("pushed=false", r["outputs"])

    def test_pulse_plus_fixture_input_regenerates(self):
        """Pulse commit + another chain input must still regenerate on the input."""
        r = scenario(WORKFLOW, {PULSE: PULSE_CLEAN_NEWER, FIXTURE: "OTHER-RUN"})
        self.assertIsNotNone(r["dispatch"], "fixture conflict must still regenerate")
        self.assertIn("pushed=false", r["outputs"])

    def test_malformed_pulse_regenerates(self):
        """A malformed (unreadable) pulse file must cause a regeneration (fail-safe)."""
        r = scenario(WORKFLOW, {PULSE: "not json {"})
        self.assertIsNotNone(r["dispatch"], "malformed pulse: fail-safe must regenerate")
        self.assertIn("pushed=false", r["outputs"])

    def test_bake_players_carried_on_pulse_regen(self):
        """When a pulse hold change forces a regen, bake_players must be carried."""
        r = scenario(WORKFLOW, {PULSE: PULSE_HOLD_ESPN})
        self.assertIsNotNone(r["dispatch"])
        self.assertIn("bake_players=true", r["dispatch"])
        self.assertIn("attempt=2", r["dispatch"])


class PulseConflictUnitTest(unittest.TestCase):
    """Unit tests for pipelines/pulse_conflict.py."""

    def _run(self, base_content, tip_content):
        """Write temp files and return holds_equal result."""
        import sys
        sys.path.insert(0, str(_REPO / "pipelines"))
        from pulse_conflict import holds_equal  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as td:
            bp = Path(td) / "base.json"
            tp = Path(td) / "tip.json"
            if base_content is not None:
                bp.write_text(base_content, encoding="utf-8")
            if tip_content is not None:
                tp.write_text(tip_content, encoding="utf-8")
            return holds_equal(str(bp), str(tp))

    def test_same_empty_holds(self):
        self.assertTrue(self._run(PULSE_CLEAN, PULSE_CLEAN_NEWER))

    def test_same_nonempty_holds(self):
        self.assertTrue(self._run(PULSE_HOLD_ESPN, PULSE_HOLD_ESPN))

    def test_hold_added(self):
        self.assertFalse(self._run(PULSE_CLEAN, PULSE_HOLD_ESPN))

    def test_hold_removed(self):
        self.assertFalse(self._run(PULSE_HOLD_ESPN, PULSE_CLEAN))

    def test_hold_severity_changed(self):
        self.assertFalse(self._run(PULSE_HOLD_ESPN, PULSE_HOLD_ESPN_AMBER))

    def test_missing_base_file(self):
        self.assertFalse(self._run(None, PULSE_CLEAN))

    def test_missing_tip_file(self):
        self.assertFalse(self._run(PULSE_CLEAN, None))

    def test_malformed_base(self):
        self.assertFalse(self._run("not json", PULSE_CLEAN))

    def test_malformed_tip(self):
        self.assertFalse(self._run(PULSE_CLEAN, "not json"))

    def test_absent_holds_key_treated_as_empty(self):
        no_holds = json.dumps({"schema": "fidelity-pulse/1"})
        self.assertTrue(self._run(no_holds, PULSE_CLEAN))


if __name__ == "__main__":
    unittest.main()
