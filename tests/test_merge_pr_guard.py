"""ci/local/merge-pr.sh refuses unless the gate passed and a review exists on the exact head (JEG-1987).

PR #2624 merged with its only gate run (FAILED) and its only review on an older head.
These tests run the real script against a stub `gh` on PATH and a temporary HOME, and
check whether the script reached `gh pr merge`.
"""
import json
import os
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "ci" / "local" / "merge-pr.sh"
HEAD = "615089f8bbc4df581bed2c53669813f560be2a22"
OLD = "96fa78676e1482b085317a4bed7a998829fab098"

STUB = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys
    d = os.environ["STUB_DIR"]
    args = sys.argv[1:]
    with open(os.path.join(d, "calls.log"), "a") as f:
        f.write(" ".join(args) + "\\n")
    if args[:2] == ["pr", "view"] and "mergeCommit" in args:
        print("deadbeef" * 5)
    elif args[:2] == ["pr", "view"]:
        print(open(os.path.join(d, "pr.json")).read())
    elif args[:1] == ["api"] and "/reviews" in args[1]:
        page = int(args[1].rsplit("page=", 1)[1])
        rows = json.load(open(os.path.join(d, "reviews.json")))
        print(json.dumps(rows[(page - 1) * 100: page * 100]))
    elif args[:2] == ["pr", "merge"]:
        pass
    else:
        sys.exit("stub gh: unexpected call " + " ".join(args))
''')


class MergePrGuardTest(unittest.TestCase):
    def run_merge(self, gate_line, reviews):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            bin_dir = tmp / "bin"
            bin_dir.mkdir()
            gh = bin_dir / "gh"
            gh.write_text(STUB)
            gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
            (tmp / "pr.json").write_text(json.dumps({
                "state": "OPEN", "isDraft": False, "baseRefName": "main",
                "headRefOid": HEAD, "mergeable": "MERGEABLE", "title": "t"}))
            (tmp / "reviews.json").write_text(json.dumps(reviews))
            results = tmp / "home" / "ddf-runner" / "gates" / "results"
            results.mkdir(parents=True)
            if gate_line is not None:
                (results / HEAD).write_text(gate_line + "\n")
            env = dict(os.environ, HOME=str(tmp / "home"), STUB_DIR=str(tmp),
                       PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
            proc = subprocess.run(["bash", str(SCRIPT), "2624"], env=env,
                                  capture_output=True, text=True, timeout=60)
            calls = (tmp / "calls.log").read_text() if (tmp / "calls.log").exists() else ""
            merged = any(line.startswith("pr merge") for line in calls.splitlines())
            return proc, merged

    def passed(self, sha=HEAD):
        return f"passed {sha} 2026-12-14T16:00:00Z /logs/pr-gate.log"

    def review(self, sha, state="COMMENTED"):
        return {"commit_id": sha, "state": state, "user": {"login": "x"}}

    def test_refuses_with_no_review(self):
        proc, merged = self.run_merge(self.passed(), [])
        self.assertFalse(merged, proc.stdout + proc.stderr)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no review on head", proc.stderr)

    def test_refuses_when_only_review_is_on_older_head(self):
        proc, merged = self.run_merge(self.passed(), [self.review(OLD)])
        self.assertFalse(merged, proc.stdout + proc.stderr)
        self.assertNotEqual(proc.returncode, 0)

    def test_dismissed_or_pending_review_does_not_count(self):
        proc, merged = self.run_merge(
            self.passed(), [self.review(HEAD, "DISMISSED"), self.review(HEAD, "PENDING")])
        self.assertFalse(merged, proc.stdout + proc.stderr)

    def test_refuses_gate_file_that_names_another_commit(self):
        proc, merged = self.run_merge(self.passed(OLD), [self.review(HEAD)])
        self.assertFalse(merged, proc.stdout + proc.stderr)
        self.assertIn("does not name that commit", proc.stderr)

    def test_refuses_without_gate_result(self):
        proc, merged = self.run_merge(None, [self.review(HEAD)])
        self.assertFalse(merged, proc.stdout + proc.stderr)

    def test_refuses_failed_gate(self):
        proc, merged = self.run_merge(
            f"failed {HEAD} 2026-12-14T16:00:00Z /logs/x.log", [self.review(HEAD)])
        self.assertFalse(merged, proc.stdout + proc.stderr)

    def test_merges_with_passed_gate_and_review_on_head(self):
        proc, merged = self.run_merge(self.passed(), [self.review(OLD), self.review(HEAD)])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(merged)

    def test_inherited_pass_line_still_accepted(self):
        line = f"passed; 1 inherited from main {HEAD} 2026-12-14T16:00:00Z /logs/x.log"
        proc, merged = self.run_merge(line, [self.review(HEAD, "APPROVED")])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(merged)

    def test_review_on_second_page_is_found(self):
        reviews = [self.review(OLD)] * 100 + [self.review(HEAD)]
        proc, merged = self.run_merge(self.passed(), reviews)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(merged)


if __name__ == "__main__":
    unittest.main()
