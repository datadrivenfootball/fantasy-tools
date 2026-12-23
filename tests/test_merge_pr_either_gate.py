"""JEG-2101: ci/local/merge-pr.sh merges on either full gate at the exact head.

Runs the real script with a fake `gh` and a temporary HOME. Nothing reaches GitHub.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "ci" / "local" / "merge-pr.sh"
SHA = "a" * 40
FAKE_GH = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
box = os.environ["FAKE_GH"]
if args[:2] == ["pr", "view"]:
    print("f" * 40 if "mergeCommit" in args else open(box + "/pr.json").read())
elif args[:2] == ["pr", "merge"]:
    open(box + "/merged", "w").write(" ".join(args))
elif args[:1] == ["api"]:
    if os.path.exists(box + "/api-down"):
        sys.exit("HTTP 502")
    if any("/actions/runs" in a for a in args):
        print(open(box + "/runs.json").read())
        sys.exit(0)
    if any("/files" in a for a in args):
        print(open(box + "/files.txt").read())
        sys.exit(0)
    print(open(box + "/checks.json").read())
else:
    sys.exit("unexpected gh call: " + " ".join(args))
"""


def check(name, conclusion="success", status="completed", suite=1, app="github-actions", sha=SHA):
    return {"name": name, "conclusion": conclusion, "status": status,
            "app": {"slug": app}, "head_sha": sha, "check_suite": {"id": suite}}


def workflow(name, suite, conclusion="success", status="completed", id=None, event="pull_request", sha=SHA):
    return {"name": name, "workflow_id": name, "check_suite_id": suite, "id": id or suite,
            "conclusion": conclusion, "status": status, "event": event, "head_sha": sha}


# suite 1 = Preview build, suite 2 = v2 render test
RUNS = [workflow("Preview build", 1), workflow("v2 render test", 2)]
GREEN = [check("preview"), check("v2-render", suite=2), check("preview-shard (1)"), check("docs-only", "skipped")]


class EitherGate(unittest.TestCase):
    def merge(self, checks=(), runs=RUNS, mac=None, api_down=False, files=""):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "bin").mkdir()
            gh = tmp / "bin" / "gh"
            gh.write_text(FAKE_GH)
            gh.chmod(0o755)
            (tmp / "pr.json").write_text(json.dumps({
                "state": "OPEN", "isDraft": False, "baseRefName": "main",
                "headRefOid": SHA, "mergeable": "MERGEABLE", "title": "t"}))
            (tmp / "runs.json").write_text(json.dumps([{"workflow_runs": list(runs)[:1]}, {"workflow_runs": list(runs)[1:]}]))
            # Two pages, as `gh api --paginate --slurp` returns them.
            checks = list(checks)
            (tmp / "checks.json").write_text(json.dumps(
                [{"check_runs": checks[:2]}, {"check_runs": checks[2:]}]))
            (tmp / "files.txt").write_text(files)
            if api_down:
                (tmp / "api-down").touch()
            results = tmp / "ddf-runner" / "gates" / "results"
            results.mkdir(parents=True)
            if mac is not None:
                (results / SHA).write_text(mac)
            done = subprocess.run(
                ["bash", str(SCRIPT), "7"], capture_output=True, text=True, timeout=60,
                env={**os.environ, "HOME": str(tmp), "FAKE_GH": str(tmp),
                     "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"})
            merged = tmp / "merged"
            return done, merged.read_text() if merged.exists() else ""

    def assertMerges(self, **kw):
        done, merged = self.merge(**kw)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"--match-head-commit {SHA}", merged)
        return done

    def assertRefuses(self, message, **kw):
        done, merged = self.merge(**kw)
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertEqual(merged, "")
        self.assertIn(message, done.stderr)

    def test_mac_gate_alone(self):
        self.assertIn("Mac gate", self.assertMerges(mac=f"passed {SHA} now log").stdout)

    def test_draft_lane_result_still_checks_the_files(self):
        """JEG-1955: a fast draft-gate pass merges only while the PR is draft-only."""
        mac = f"passed draft-lane {SHA} now log"
        self.assertMerges(mac=mac, files="app/draft/index.html\n")
        self.assertRefuses("now touches non-draft paths", mac=mac, checks=GREEN,
                           files="app/draft/index.html\napp/next/values.html\n")

    def test_github_alone(self):
        self.assertIn("GitHub preview", self.assertMerges(checks=GREEN).stdout)

    def test_mac_failure_blocks_even_when_github_is_green(self):
        self.assertRefuses("local gate FAILED", checks=GREEN, mac=f"failed {SHA} now log")

    def test_nothing_reported(self):
        self.assertRefuses("preview has not reported", runs=[])

    def test_one_required_check_missing(self):
        self.assertRefuses("v2-render has not reported", checks=[check("preview")], runs=RUNS[:1])

    def test_required_check_not_green(self):
        for conclusion, status in (("failure", "completed"), ("cancelled", "completed"),
                                   ("skipped", "completed"), (None, "in_progress")):
            with self.subTest(conclusion=conclusion, status=status):
                self.assertRefuses("preview is", checks=[check("preview", conclusion, status), check("v2-render", suite=2)])

    def test_any_other_workflow_failing_or_running(self):
        self.assertRefuses("workflow Main writer is failure", checks=GREEN,
                           runs=RUNS + [workflow("Main writer", 3, "failure")])
        self.assertRefuses("workflow Settings is queued", checks=GREEN,
                           runs=RUNS + [workflow("Settings", 3, None, "queued")])

    def test_superseded_run_is_ignored(self):
        """Seen on #2693: marking a PR ready starts a second run and cancels the first. The cancelled run's
        placeholder jobs ("preview-shard", no shard number) stay on the commit and never get a newer result."""
        old = [workflow("Preview build", 3, "cancelled", id=-3), workflow("v2 render test", 4, "cancelled", id=-4)]
        stale = [check("preview-shard", "cancelled", suite=3), check("preview", "cancelled", suite=3),
                 check("v2-render", "failure", suite=4)]
        self.assertMerges(checks=stale + GREEN, runs=old + RUNS)

    def test_an_older_green_run_does_not_count(self):
        newer = [workflow("Preview build", 3, None, "in_progress", id=99)]
        self.assertRefuses("preview has not reported", checks=GREEN, runs=RUNS + newer)
        self.assertRefuses("workflow Preview build is failure", checks=GREEN + [check("preview", "failure", suite=3)],
                           runs=RUNS + [workflow("Preview build", 3, "failure", id=99)])

    def test_other_apps_and_other_heads_do_not_count(self):
        self.assertRefuses("preview has not reported", checks=[check("preview", app="someone-else"), check("v2-render", suite=2)])
        self.assertRefuses("preview has not reported", checks=[check("preview", sha="b" * 40), check("v2-render", suite=2)])
        self.assertRefuses("preview has not reported", checks=GREEN,
                           runs=[workflow("Preview build", 1, sha="b" * 40), RUNS[1]])

    def test_github_unreachable(self):
        self.assertRefuses("could not read GitHub's checks", api_down=True)

    def test_unknown_mac_result_refuses(self):
        self.assertRefuses("unrecognised gate result", checks=GREEN, mac="draft-lane?")


if __name__ == "__main__":
    unittest.main()
