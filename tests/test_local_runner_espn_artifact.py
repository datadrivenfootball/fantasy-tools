"""JEG-1780: the chain's bake decision finds the ESPN scrape CSV the local
runner kept (~/ddf-runner/artifacts), not only GitHub's artifact API.

On 2026-12-01 every rebuild-chain run logged "CSV vintage 2026-11-28 !=
Supabase latest espn_snapshot_date 2026-12-01": GitHub's API still returned the
last GitHub-hosted scrape, the local scrapes' artifacts were invisible to it,
and the ESPN leg stayed on the 2026-11-28 snapshot (served as Week 12).

These tests run the real "Decide whether to bake players.json" script with
stub checks, so they pin the behaviour, not the wording.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci" / "local"))
sys.path.insert(0, str(ROOT / "tests"))
import latest_artifact  # noqa: E402
from test_rebuild_chain_workflow import find_step, script_of  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "rebuild-chain.yml"
HEADER = "player,player_norm,pos,team,eligible,espn_snapshot_date\n"

# Stub check: Supabase's latest ESPN snapshot is 2026-12-01.
CHECK_STUB = """import sys
text = open(sys.argv[1]).read()
if "2026-12-01" not in text:
    print("FAIL-CLOSED: CSV vintage != Supabase latest espn_snapshot_date 2026-12-01")
    sys.exit(1)
"""
# Stub decide: report which ESPN CSV it was handed.
DECIDE_STUB = """import sys
args = sys.argv[1:]
print("decide espn_csv=" + args[args.index("--espn-csv") + 1])
"""
# Stub gh: lists GH_FIXTURE/artifacts.json through the step's own --jq filter and
# "downloads" GH_FIXTURE/<run id>.csv. Without a fixture every call fails.
GH_STUB = """#!/bin/sh
echo "$@" >> "$GH_CALLS"
[ -n "$GH_FIXTURE" ] || exit 1
case "$1" in
  api) exec jq -r "$4" "$GH_FIXTURE/artifacts.json" ;;
  run) mkdir -p "$9" && cp "$GH_FIXTURE/$3.csv" "$9/espn_projections.csv" ;;
esac
"""


def write_artifact(root: Path, run: str, snapshot: str, name: str = "espn-projections") -> Path:
    folder = root / run / "1" / name
    folder.mkdir(parents=True)
    path = folder / f"{name}.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("espn_projections.csv", HEADER + f"Joe Burrow,joe burrow,QB,CIN,True,{snapshot}\n")
    return path


class ArtifactZipsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="jeg1780-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_newest_run_of_the_named_workflow_first(self):
        older = write_artifact(self.tmp, "20261130T154432Z-espn-supabase-sync.yml", "2026-11-30")
        newest = write_artifact(self.tmp, "20261201T181656Z-espn-supabase-sync.yml", "2026-12-01")
        write_artifact(self.tmp, "20261201T190000Z-espn-weekly-store.yml", "2026-12-01")
        write_artifact(self.tmp, "20261201T191000Z-espn-supabase-sync.yml", "2026-12-01", name="other")
        (self.tmp / "not-a-run").mkdir()
        got = latest_artifact.artifact_zips(self.tmp, "espn-supabase-sync.yml", "espn-projections")
        self.assertEqual(got, [newest, older])

    def test_run_folders_with_a_pid_count_and_sort_by_time(self):
        # JEG-1771 added the runner's pid to run folder names; both forms are runs.
        old_form = write_artifact(self.tmp, "20261201T181656Z-espn-supabase-sync.yml", "2026-12-01")
        pid_form = write_artifact(self.tmp, "20261201T193613Z-69973-espn-supabase-sync.yml", "2026-12-01")
        write_artifact(self.tmp, "20261201T200000Z-70000-espn-weekly-store.yml", "2026-12-01")
        got = latest_artifact.artifact_zips(self.tmp, "espn-supabase-sync.yml", "espn-projections")
        self.assertEqual(got, [pid_form, old_form])

    def test_missing_root_prints_nothing(self):
        out = subprocess.run([sys.executable, str(ROOT / "ci/local/latest_artifact.py"),
                              "--root", str(self.tmp / "absent"), "--workflow", "w.yml", "--name", "n"],
                             capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout, "")


class DecideStepTest(unittest.TestCase):
    """The decide step's script, run in a scratch tree with stub checks."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="jeg1780-decide-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.tree = self.tmp / "repo"
        (self.tree / "ci/local").mkdir(parents=True)
        (self.tree / "pipelines").mkdir()
        (self.tree / "data/inputs").mkdir(parents=True)
        shutil.copy(ROOT / "ci/local/latest_artifact.py", self.tree / "ci/local/latest_artifact.py")
        (self.tree / "pipelines/check_espn_bake_csv.py").write_text(CHECK_STUB)
        (self.tree / "pipelines/projection_identity.py").write_text(DECIDE_STUB)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(GH_STUB)
        (bin_dir / "gh").chmod(0o755)
        self.artifacts = self.tmp / "artifacts"
        self.artifacts.mkdir()
        self.extract = self.tmp / "espn-artifact"
        self.gh_calls = self.tmp / "gh-calls"
        block = find_step(WORKFLOW.read_text(encoding="utf-8"), "Decide whether to bake players.json")
        self.assertIsNotNone(block)
        # Keep the test off the runner's real /tmp/espn-artifact.
        self.script = script_of(block).replace("/tmp/espn-artifact", str(self.extract))
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                    "DDF_RUNNER_ARTIFACTS": str(self.artifacts), "GH_CALLS": str(self.gh_calls), "GH_FIXTURE": "",
                    "GITHUB_REPOSITORY": "owner/repo", "FORCE": "false",
                    "GITHUB_STEP_SUMMARY": str(self.tmp / "summary.md")}

    def run_step(self):
        return subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", self.script],
                              cwd=self.tree, env=self.env, capture_output=True, text=True)

    def test_uses_newest_local_artifact_that_passes_the_check(self):
        write_artifact(self.artifacts, "20261130T224504Z-espn-supabase-sync.yml", "2026-11-30")
        write_artifact(self.artifacts, "20261201T181656Z-espn-supabase-sync.yml", "2026-12-01")
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn(f"decide espn_csv={self.extract}/espn_projections.csv", out.stdout)
        self.assertIn("2026-12-01", (self.extract / "espn_projections.csv").read_text())
        self.assertFalse(self.gh_calls.exists(), "GitHub's artifact API is not needed")

    def test_skips_a_newer_local_artifact_that_fails_the_check(self):
        write_artifact(self.artifacts, "20261201T181656Z-espn-supabase-sync.yml", "2026-12-01")
        write_artifact(self.artifacts, "20261201T190000Z-espn-supabase-sync.yml", "2026-11-30")
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn(f"decide espn_csv={self.extract}/espn_projections.csv", out.stdout)
        self.assertIn("2026-12-01", (self.extract / "espn_projections.csv").read_text())

    def test_no_usable_local_artifact_falls_back_to_github_then_anchor(self):
        write_artifact(self.artifacts, "20261130T224504Z-espn-supabase-sync.yml", "2026-11-30")
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("decide espn_csv=data/inputs/espn_projections.csv", out.stdout)
        self.assertIn("no usable ESPN scrape CSV", out.stdout)
        self.assertIn("actions/artifacts?name=espn-projections", self.gh_calls.read_text())

    # JEG-2145: GitHub's path tries its newest three main-branch artifacts.

    def github_artifacts(self, *runs):
        """Serve (run id, branch, expired, snapshot date) artifacts, newest first."""
        fixture = self.tmp / "gh-fixture"
        fixture.mkdir()
        (fixture / "artifacts.json").write_text(json.dumps({"artifacts": [
            {"expired": expired, "workflow_run": {"id": run, "head_branch": branch}}
            for run, branch, expired, _ in runs]}))
        for run, _, _, snapshot in runs:
            (fixture / f"{run}.csv").write_text(
                HEADER + f"Joe Burrow,joe burrow,QB,CIN,True,{snapshot} run {run}\n")
        self.env["GH_FIXTURE"] = str(fixture)

    def downloaded(self):
        return [line.split()[2] for line in self.gh_calls.read_text().splitlines()
                if line.startswith("run download")]

    def test_next_newest_github_artifact_is_used_when_the_newest_fails(self):
        self.github_artifacts((15, "claude/branch", False, "2026-12-01"), (14, "main", True, "2026-12-01"),
                              (13, "main", False, "2026-11-30"), (12, "main", False, "2026-12-01"),
                              (11, "main", False, "2026-12-01"))
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn(f"decide espn_csv={self.extract}/espn_projections.csv", out.stdout)
        self.assertIn("run 12", (self.extract / "espn_projections.csv").read_text())
        self.assertEqual(self.downloaded(), ["13", "12"])  # not the branch's, not the expired one
        self.assertNotIn("::warning", out.stdout)

    def test_three_failing_github_artifacts_leave_the_anchor_with_a_warning(self):
        self.github_artifacts(*[(run, "main", False, "2026-11-30") for run in (13, 12, 11)],
                              (10, "main", False, "2026-12-01"))
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("decide espn_csv=data/inputs/espn_projections.csv", out.stdout)
        self.assertIn("::warning title=bake-players::no usable ESPN scrape CSV (GitHub runs tried: 13 12 11)", out.stdout)
        self.assertEqual(self.downloaded(), ["13", "12", "11"])


if __name__ == "__main__":
    unittest.main()
