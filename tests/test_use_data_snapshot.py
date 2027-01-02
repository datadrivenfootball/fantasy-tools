"""JEG-1923: the PR gate tests the PR's code on the pinned data snapshot.

A data-only commit on main (a source hold, a week rollover) must not change
what the gate's code tests read; a PR's own data changes must still be tested;
production must never deploy a checkout that holds the snapshot.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import use_data_snapshot as uds  # noqa: E402

FIXTURES = Path("data/fixtures/current")
HISTORY = Path("data/history")
INPUTS = Path("data/inputs")
LEGS = Path("data/ddf-two-tier")


def leg(day: str, source: str = "espn") -> str:
    return f"{LEGS}/ddf-{day}-{source}-ppr-12t-0p15/ddf_leg.json"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def write(repo: Path, rel: str, doc) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, sort_keys=True))


def read(repo: Path, rel: str):
    return json.loads((repo / rel).read_text())


class SnapshotRepo(unittest.TestCase):
    """A repo whose main has live data and a snapshot refreshed from it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        write(self.repo, f"{FIXTURES}/players.json", {"fantasycalc": "week 13", "players": 3})
        write(self.repo, f"{HISTORY}/index.json", {"weeks": [12, 13]})
        write(self.repo, f"{HISTORY}/week-13.json", {"week": 13})
        write(self.repo, f"{INPUTS}/espn_anchor.json", {"espn_snapshot": "2026-12-06"})
        write(self.repo, leg("20261201"), {"value": 1})
        write(self.repo, leg("20261206"), {"value": 2})
        write(self.repo, leg("20261204", "razzball"), {"value": 3})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "live data")
        uds.refresh(self.repo, "HEAD")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "snapshot")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.snapshot_players = read(self.repo, f"{FIXTURES}/players.json")

    def tearDown(self):
        self.tmp.cleanup()

    def data_commit_on_main_holding_a_source(self):
        """The runner's kind of commit: live data only, no code."""
        write(self.repo, f"{FIXTURES}/players.json", {"fantasycalc": "HELD", "players": 2})
        write(self.repo, f"{HISTORY}/week-14.json", {"week": 14})
        write(self.repo, f"{HISTORY}/index.json", {"weeks": [12, 13, 14]})
        write(self.repo, f"{INPUTS}/espn_anchor.json", {"espn_snapshot": "2026-12-10"})
        write(self.repo, leg("20261206"), {"value": "rebuilt later the same day"})
        write(self.repo, leg("20261210"), {"value": "newer"})
        write(self.repo, leg("20261205", "razzball"), {"value": "newer"})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "Automated comparison rebuild")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")

    def test_refresh_records_its_source_commit(self):
        meta = read(self.repo, str(uds.META))
        self.assertEqual(git(self.repo, "rev-parse", "HEAD~1"), meta["source_commit"])
        self.assertEqual(self.snapshot_players,
                         read(self.repo, f"{uds.SNAPSHOT_DIR}/fixtures/current/players.json"))

    def test_a_data_only_commit_on_main_does_not_reach_the_tests(self):
        self.data_commit_on_main_holding_a_source()
        git(self.repo, "checkout", "-qb", "pr")  # a code-only PR cut from that main
        (self.repo / "code.py").write_text("x = 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "code change")
        report = uds.apply(self.repo, uds.pr_changed_paths(self.repo))
        self.assertEqual(self.snapshot_players, read(self.repo, f"{FIXTURES}/players.json"))
        self.assertEqual({"weeks": [12, 13]}, read(self.repo, f"{HISTORY}/index.json"))
        # The ESPN anchor CSV moves with the fixtures (JEG-1923 gate, 2026-12-11).
        self.assertEqual({"espn_snapshot": "2026-12-06"},
                         read(self.repo, f"{INPUTS}/espn_anchor.json"))
        self.assertFalse((self.repo / HISTORY / "week-14.json").exists(),
                         "a live-only week file must not survive the snapshot")
        self.assertEqual([], report["kept_from_pr"])
        self.assertTrue((self.repo / uds.MARKER).exists())

    def test_the_projection_legs_are_pinned_with_the_fixtures_built_from_them(self):
        # JEG-1882: pinned fixtures beside live legs differ on nearly every player.
        self.assertEqual({Path(leg("20261206")).relative_to(LEGS).as_posix(),
                          Path(leg("20261204", "razzball")).relative_to(LEGS).as_posix()},
                         uds._files(self.repo / uds.SNAP_LEGS), "only each source's newest leg is copied")
        self.data_commit_on_main_holding_a_source()
        git(self.repo, "checkout", "-qb", "pr")
        write(self.repo, leg("20261211"), {"value": "the PR's own leg"})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "a PR that adds a leg")
        report = uds.apply(self.repo, uds.pr_changed_paths(self.repo))
        self.assertEqual({"value": 2}, read(self.repo, leg("20261206")))
        self.assertEqual({"value": 3}, read(self.repo, leg("20261204", "razzball")))
        self.assertFalse((self.repo / leg("20261210")).exists(), "a newer live leg must not survive the snapshot")
        self.assertFalse((self.repo / leg("20261205", "razzball")).exists())
        self.assertEqual({"value": 1}, read(self.repo, leg("20261201")), "older legs are history and stay")
        self.assertEqual([leg("20261211")], report["kept_from_pr"])

    def test_without_the_snapshot_the_hold_reaches_the_tests(self):
        # The failure the snapshot exists to prevent (JEG-1882).
        self.data_commit_on_main_holding_a_source()
        self.assertNotEqual(self.snapshot_players, read(self.repo, f"{FIXTURES}/players.json"))

    def test_a_prs_own_data_change_is_still_tested(self):
        git(self.repo, "checkout", "-qb", "pr")
        write(self.repo, f"{HISTORY}/week-13.json", {"week": 13, "fixed": True})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "fix week-13 timestamps")
        self.data_commit_on_main_holding_a_source_on_origin_only()
        report = uds.apply(self.repo, uds.pr_changed_paths(self.repo))
        self.assertEqual({"week": 13, "fixed": True}, read(self.repo, f"{HISTORY}/week-13.json"))
        self.assertEqual([f"{HISTORY}/week-13.json"], report["kept_from_pr"])
        self.assertEqual(self.snapshot_players, read(self.repo, f"{FIXTURES}/players.json"))

    def data_commit_on_main_holding_a_source_on_origin_only(self):
        branch = git(self.repo, "rev-parse", "--abbrev-ref", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        self.data_commit_on_main_holding_a_source()
        git(self.repo, "checkout", "-q", branch)

    def test_apply_refuses_outside_ci_without_force(self):
        env = {k: v for k, v in os.environ.items() if k != "CI"}
        proc = subprocess.run([sys.executable, str(ROOT / "tests" / "use_data_snapshot.py"),
                               "--apply", "--root", str(self.repo)],
                              capture_output=True, text=True, env=env)
        self.assertEqual(2, proc.returncode, proc.stderr)
        self.assertFalse((self.repo / uds.MARKER).exists())


class DeployRefusesTheSnapshot(unittest.TestCase):
    def test_deploy_script_checks_the_marker_before_building(self):
        script = (ROOT / "ci" / "local" / "deploy-cloudflare.sh").read_text()
        guard = script.index("data/.pr-gate-snapshot")
        self.assertLess(guard, script.index("make sync"),
                        "the snapshot guard must run before anything is built or deployed")
        self.assertIn("exit 1", script[guard:script.index("make sync")])

    def test_the_marker_path_matches(self):
        self.assertEqual("data/.pr-gate-snapshot", uds.MARKER.as_posix())


class MakePinsTheSnapshotClock(unittest.TestCase):
    """JEG-1923: with the marker present, make exports DDF_NOW = the snapshot's commit
    time, so the gate's week history and tests use the snapshot's week, not today's."""

    def _make_ddf_now(self, root: Path, env: dict) -> str:
        mk = root / "Makefile.probe"
        mk.write_text((ROOT / "Makefile").read_text().split("TODAY ?=")[0]
                      + "probe:\n\t@echo \"now=$$DDF_NOW\"\n", encoding="utf-8")
        proc = subprocess.run(["make", "-s", "-f", str(mk), "probe"], cwd=str(root),
                              capture_output=True, text=True, env=env)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return proc.stdout.strip()

    def test_marker_pins_ddf_now(self):
        import tempfile
        env = {k: v for k, v in os.environ.items() if k != "DDF_NOW"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual("now=", self._make_ddf_now(root, env))
            (root / "data").mkdir()
            (root / uds.MARKER).write_text(json.dumps(
                {"snapshot": {"source_committed_at": "2026-12-06T17:59:03-06:00"}}))
            self.assertEqual("now=2026-12-06T17:59:03-06:00", self._make_ddf_now(root, env))
            env["DDF_NOW"] = "2026-11-01T12:00:00-05:00"
            self.assertEqual("now=2026-11-01T12:00:00-05:00", self._make_ddf_now(root, env))


class CheckedInSnapshot(unittest.TestCase):
    def test_snapshot_is_complete_and_dated(self):
        meta = json.loads((ROOT / uds.META).read_text())
        self.assertRegex(meta["source_commit"], r"^[0-9a-f]{40}$")
        for snap_rel, _live in uds.PAIRS:
            self.assertTrue((ROOT / snap_rel).is_dir(), snap_rel)
        self.assertTrue((ROOT / uds.SNAPSHOT_DIR / "fixtures/current/players.json").exists())
        self.assertTrue((ROOT / uds.SNAPSHOT_DIR / "history/index.json").exists())
        legs = uds.newest_leg_dates(uds._files(ROOT / uds.SNAP_LEGS))
        self.assertEqual({"espn", "cbsros", "razzball"}, set(legs))


if __name__ == "__main__":
    unittest.main()
