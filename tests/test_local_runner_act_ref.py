"""JEG-1793: a local run keeps github.ref = refs/heads/main when the shared
clone's main moves mid-run.

run-workflow.sh runs each workflow in a detached worktree. act names
github.ref after a local branch pointing at the checked-out commit, and
pages.yml (which skips the run lock) moves the shared clone's main to
origin/main while other runs are going. After a merge mid-run, act found no
branch at HEAD and fell back to refs/heads/master, and rebuild-chain's commit step
printed "Branch run: rebuild publication disabled." On 2026-12-02 that lost
the publish of three green rebuilds (01:23, 05:06, 07:21 UTC).

The script now passes GITHUB_REF to act explicitly. The first test pins that
on the act call; the second runs real act (skipped if absent) on a throwaway
repo whose HEAD no branch points at, with exactly the flag the script uses.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "ci" / "local" / "run-workflow.sh"


def act_call() -> str:
    """The `act "${EVENT}" ...` invocation in run-workflow.sh, continuation lines joined."""
    text = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r'^\s*act "\$\{EVENT\}" \\\n(?:.*\\\n)*.*$', text, re.M)
    if not match:
        raise AssertionError("act invocation not found in run-workflow.sh")
    return match.group(0)


def ref_flag() -> str:
    found = re.search(r'--env "(GITHUB_REF=refs/heads/\$\{REF_NAME\})"', act_call())
    if not found:
        raise AssertionError("run-workflow.sh does not pass GITHUB_REF to act")
    return found.group(1)


class ActRefTest(unittest.TestCase):
    def test_act_call_passes_the_ref(self):
        self.assertEqual(ref_flag(), "GITHUB_REF=refs/heads/${REF_NAME}")
        self.assertIn('REF_NAME="${DDF_REF:-main}"', SCRIPT.read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("act"), "act is not installed")
    def test_detached_head_without_a_branch_still_runs_as_main(self):
        flag = ref_flag().replace("${REF_NAME}", "main")
        with tempfile.TemporaryDirectory(prefix="jeg1793-") as tmp:
            repo = Path(tmp)
            wf = repo / ".github" / "workflows" / "w.yml"
            wf.parent.mkdir(parents=True)
            wf.write_text(
                "on: workflow_dispatch\n"
                "jobs:\n  r:\n    runs-on: ubuntu-latest\n    steps:\n"
                '      - run: echo "REF=[$GITHUB_REF] EXPR=[${{ github.ref }}]"\n',
                encoding="utf-8")
            git = ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t"]
            subprocess.run(git[:3] + ["init", "-q", "-b", "main"], check=True)
            subprocess.run(git + ["add", "-A"], check=True)
            subprocess.run(git + ["commit", "-q", "-m", "a"], check=True)
            subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "b"], check=True)
            # The run's worktree is detached, and main has moved: no branch at HEAD.
            subprocess.run(git + ["checkout", "-q", "--detach", "HEAD"], check=True)
            subprocess.run(git + ["branch", "-f", "main", "HEAD~1"], check=True)

            def run(*extra):
                out = subprocess.run(
                    ["act", "workflow_dispatch", "-W", ".github/workflows/w.yml",
                     "-P", "ubuntu-latest=-self-hosted", *extra],
                    cwd=repo, capture_output=True, text=True, timeout=240)
                return out.stdout + out.stderr

            # Without the flag act falls back to refs/heads/master, which the
            # publish guard (GITHUB_REF != refs/heads/main) reads as a branch run.
            without = run()
            self.assertNotIn("REF=[refs/heads/main]", without,
                             "the failure this guards against no longer reproduces")
            with_flag = run("--env", flag)
            self.assertIn("REF=[refs/heads/main] EXPR=[refs/heads/main]", with_flag)


if __name__ == "__main__":
    unittest.main()
