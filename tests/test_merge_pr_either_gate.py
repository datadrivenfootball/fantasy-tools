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
import json, os, subprocess, sys
args = sys.argv[1:]
box = os.environ["FAKE_GH"]
if args[:2] == ["pr", "view"]:
    print("f" * 40 if "mergeCommit" in args else open(box + "/pr.json").read())
elif args[:2] == ["pr", "merge"]:
    open(box + "/merged", "w").write(" ".join(args))
elif args[:1] == ["api"]:
    if os.path.exists(box + "/api-down") and any(open(box + "/api-down").read() in a for a in args):
        sys.exit("HTTP 502")
    if any("/actions/runs" in a for a in args):
        print(open(box + "/runs.json").read())
        sys.exit(0)
    for part, name in (("/files", "/files.json"), ("/statuses", "/statuses.json")):
        if any(part in a for a in args):
            # Without --paginate GitHub returns the first page only. jq is the real one.
            pages = json.load(open(box + name))
            for page in pages if "--paginate" in args else pages[:1]:
                subprocess.run(["jq", "-r", args[args.index("--jq") + 1]], input=json.dumps(page), text=True, check=True)
            sys.exit(0)
    print(open(box + "/checks.json").read())
else:
    sys.exit("unexpected gh call: " + " ".join(args))
"""


def check(name, conclusion="success", status="completed", suite=1, app="github-actions", sha=SHA):
    return {"name": name, "conclusion": conclusion, "status": status,
            "app": {"slug": app}, "head_sha": sha, "check_suite": {"id": suite}}


PATHS = {"Preview build": "preview.yml", "v2 render test": "v2-render-test.yml"}


def workflow(name, suite, conclusion="success", status="completed", id=None, event="pull_request", sha=SHA):
    return {"path": ".github/workflows/" + PATHS.get(name, "other.yml"), "name": name, "workflow_id": name, "check_suite_id": suite, "id": id or suite,
            "conclusion": conclusion, "status": status, "event": event, "head_sha": sha}


# suite 1 = Preview build, suite 2 = v2 render test
RUNS = [workflow("Preview build", 1), workflow("v2 render test", 2)]
GREEN = [check("preview"), check("v2-render", suite=2), check("preview-build"), check("preview-shard (1)"),
         check("preview-shard (2)"), check("render-tests (journey)", suite=2), check("docs-only")]
# What GitHub reports on a docs-only PR (seen on #2731).
SKIPPED = [check("preview"), check("v2-render", suite=2), check("preview-build", "skipped"),
           check("preview-shard", "skipped"), check("render-tests", "skipped", suite=2)]


class EitherGate(unittest.TestCase):
    def merge(self, checks=(), runs=RUNS, mac=None, api_down=None, files=(), statuses=(), pr=None):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "bin").mkdir()
            gh = tmp / "bin" / "gh"
            gh.write_text(FAKE_GH)
            gh.chmod(0o755)
            (tmp / "pr.json").write_text(json.dumps({
                "state": "OPEN", "isDraft": False, "baseRefName": "main",
                "headRefOid": SHA, "mergeable": "MERGEABLE", "title": "t", **(pr or {})}))
            (tmp / "runs.json").write_text(json.dumps([{"workflow_runs": list(runs)[:1]}, {"workflow_runs": list(runs)[1:]}]))
            # Two pages, as `gh api --paginate --slurp` returns them.
            checks = list(checks)
            (tmp / "checks.json").write_text(json.dumps(
                [{"check_runs": checks[:2]}, {"check_runs": checks[2:]}]))
            files = [{"filename": f} if isinstance(f, str) else {"filename": f[1], "previous_filename": f[0]} for f in files]
            (tmp / "files.json").write_text(json.dumps([files[:1], files[1:]]))
            statuses = [{"context": c, "state": s} for c, s in statuses]
            (tmp / "statuses.json").write_text(json.dumps([statuses[:1], statuses[1:]]))
            if api_down:
                (tmp / "api-down").write_text(api_down)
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
        self.assertMerges(mac=mac, files=["app/draft/index.html"])
        self.assertRefuses("now touches non-draft paths", mac=mac, checks=GREEN,
                           files=["app/draft/index.html", "app/next/values.html"])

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

    def test_docs_only_pr_merges(self):
        self.assertMerges(checks=SKIPPED, files=["AGENTS.md", "docs/a.png", ("docs/old.md", "docs/new.md")])

    def test_skipped_tests_do_not_clear_code(self):
        """Review of #2732: GitHub calls a PR docs-only from new names alone, and never rechecks after a base change."""
        for files in (["docs/a.md", "pipelines/engine.py"], [("pipelines/engine.py", "docs/engine.py")],
                      ["docs/methodology.md"], ["app/llm/a.md"], []):
            with self.subTest(files=files):
                self.assertRefuses("skipped the build and tests as docs-only", checks=SKIPPED, files=files)
        for i, name in ((2, "preview-build"), (3, "preview-shard"), (4, "render-tests")):
            with self.subTest(only_skipped=name):
                checks = [c for c in GREEN if not c["name"].startswith(name)] + [SKIPPED[i]]
                self.assertRefuses("skipped the build and tests as docs-only", checks=checks, files=["app/a.js"])

        one_shard = GREEN + [check("preview-shard (3)", "skipped")]
        self.assertRefuses("skipped the build and tests as docs-only", checks=one_shard, files=["app/a.js"])

    def test_docs_rule_matches_the_workflows(self):
        script = SCRIPT.read_text()
        for name in ("preview.yml", "v2-render-test.yml"):
            text = (ROOT / ".github" / "workflows" / name).read_text()
            block = text[text.index('case "$f" in'):text.index("esac")]
            rules = [line.split(")")[0].strip() for line in block.splitlines()[1:] if ")" in line]
            self.assertEqual(rules, ["docs/methodology.md|docs/math-review-agenda.md|docs/use-ddf-in-claude-chatgpt.md",
                                     "app/llm/*", "*.md", "docs/*", "*"], f"{name}: update docs_only in merge-pr.sh too")
        self.assertIn("|".join(rules[:2]) + ") return 1", script)

    def test_mac_failure_status_blocks_without_a_result_file(self):
        self.assertRefuses("local gate FAILED", checks=GREEN, statuses=[("other", "success"), ("local-gate", "failure")])
        for newer in ("pending", "error", "failure"):
            self.assertRefuses("local gate FAILED", checks=GREEN,
                               statuses=[("local-gate", newer), ("local-gate", "failure"), ("local-gate", "success")])
        self.assertMerges(checks=GREEN, statuses=[("local-gate", "success"), ("local-gate", "failure")])
        self.assertMerges(checks=GREEN, statuses=[("local-gate", "error"), ("other", "failure")])

    def test_empty_mac_result_refuses(self):
        self.assertRefuses("is empty", checks=GREEN, mac="")

    def test_same_named_job_in_another_workflow_does_not_count(self):
        other = [workflow("Other", 3), workflow("Main writer", 4)]
        self.assertRefuses("preview has not reported", runs=other,
                           checks=[check("preview", suite=3), check("v2-render", suite=4)])

    def test_a_manual_run_does_not_replace_the_pull_request_run(self):
        manual = workflow("Preview build", 3, id=99, event="workflow_dispatch")
        failed = workflow("Preview build", 1, "failure")
        self.assertRefuses("workflow Preview build is failure", checks=GREEN, runs=[failed, RUNS[1], manual])

    def test_closed_draft_and_stacked_prs_refuse(self):
        for message, pr in (("is CLOSED", {"state": "CLOSED"}), ("is a draft", {"isDraft": True}),
                            ("not main", {"baseRefName": "claude/parent"}), ("is CONFLICTING", {"mergeable": "CONFLICTING"})):
            with self.subTest(message=message):
                self.assertRefuses(message, checks=GREEN, pr=pr)

    def test_github_unreachable(self):
        self.assertRefuses("could not read GitHub's checks", checks=GREEN, api_down="/actions/runs")
        self.assertRefuses("could not read GitHub's checks", checks=GREEN, api_down="/check-runs")
        self.assertRefuses("could not read the Mac gate's commit status", checks=GREEN, api_down="/statuses")
        self.assertRefuses("could not fetch the PR's changed-file list", checks=SKIPPED, files=["a.md"], api_down="/files")

    def test_unknown_mac_result_refuses(self):
        self.assertRefuses("unrecognised gate result", checks=GREEN, mac="draft-lane?")


if __name__ == "__main__":
    unittest.main()
