"""Draft fast gate: path-rule unit tests (JEG-1955).

Pins the is_draft_only() path rules so a ci/local change cannot silently
widen or narrow the draft lane.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci" / "local"))
from draft_gate import (  # noqa: E402
    DRAFT_PREFIXES, REGISTRY_CHECK, SUPPORT_PREFIXES, draft_steps, is_draft_only,
)


class IsDraftOnlyTest(unittest.TestCase):
    # --- paths that ARE in the draft lane ---

    def test_app_draft_file(self):
        self.assertTrue(is_draft_only(["app/draft/index.html"]))

    def test_app_draft_nested(self):
        self.assertTrue(is_draft_only(["app/draft/subdir/draft-engine.js"]))

    def test_docs_draft_tool(self):
        self.assertTrue(is_draft_only(["docs/draft-tool/process.md"]))

    def test_test_draft_prefix(self):
        self.assertTrue(is_draft_only(["tests/test_draft_core.py",
                                       "tests/test_draft_app_render.py"]))

    def test_draft_prefix_in_tests(self):
        self.assertTrue(is_draft_only(["tests/draft_app_fixture.py"]))

    def test_tools_draft_prefix(self):
        self.assertTrue(is_draft_only(["tools/draft_values.mjs"]))

    def test_mixed_draft_paths(self):
        self.assertTrue(is_draft_only([
            "app/draft/draft-core.js",
            "tests/test_draft_core.py",
            "docs/draft-tool/process.md",
            "tools/draft_pull.mjs",
        ]))

    def test_whitespace_in_changed_line(self):
        # changed-files files may carry a trailing newline per line
        self.assertTrue(is_draft_only(["app/draft/index.html\n"]))

    # --- paths that are NOT in the draft lane ---

    def test_empty_list_returns_false(self):
        self.assertFalse(is_draft_only([]))

    def test_non_draft_app_path(self):
        self.assertFalse(is_draft_only(["app/v2/roster.js"]))

    def test_ci_local_file(self):
        self.assertFalse(is_draft_only(["ci/local/pr-gate.sh"]))

    def test_support_paths_pass_next_to_a_draft_path(self):
        # PR 2720's shape: code, session log, registry entry, new suite.
        self.assertTrue(is_draft_only([
            "app/draft/draft-app.js",
            "docs/claude-log/2026-12-22-jeg-2039-setup-while-loading.md",
            "tests/registry/draft_setup_while_loading.txt",
            "tests/test_draft_setup_while_loading.js",
        ]))

    def test_support_paths_alone_take_the_full_gate(self):
        self.assertFalse(is_draft_only(["docs/claude-log/2026-12-23-x.md"]))
        self.assertFalse(is_draft_only(["tests/registry/draft_core.txt"]))
        self.assertFalse(is_draft_only([
            "docs/claude-log/2026-12-23-x.md", "tests/registry/draft_core.txt"]))

    def test_other_registry_and_doc_paths_still_fail(self):
        for path in ("tests/registry/trade_core.txt", "tests/registry/run.py",
                     "tests/registry/README.md", "docs/claude-log.md", "docs/decisions.md"):
            with self.subTest(path=path):
                self.assertFalse(is_draft_only(["app/draft/draft-core.js", path]))

    def test_mixed_draft_and_non_draft_fails(self):
        self.assertFalse(is_draft_only([
            "app/draft/draft-core.js",
            "app/v2/roster.js",
        ]))

    def test_docs_non_draft_tool(self):
        self.assertFalse(is_draft_only(["docs/local-runner.md"]))

    def test_tools_non_draft_prefix(self):
        self.assertFalse(is_draft_only(["tools/import_espn.mjs"]))

    # --- prefix set sanity ---

    def test_all_expected_prefixes_present(self):
        expected = {
            "app/draft/",
            "docs/draft-tool/",
            "tests/test_draft_",
            "tests/draft_",
            "tools/draft_",
        }
        self.assertEqual(set(DRAFT_PREFIXES), expected)
        self.assertEqual(set(SUPPORT_PREFIXES), {"docs/claude-log/", "tests/registry/draft_"})


class RegistryCheckStepTest(unittest.TestCase):
    """A bad registry entry breaks every shard on main, so the draft lane must catch it."""

    def run_check(self, entry=None):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "tests" / "registry"
            reg.mkdir(parents=True)
            shutil.copy(ROOT / "tests" / "registry" / "run.py", reg / "run.py")
            (Path(tmp) / "Makefile").write_text("test-core:\n\tpython3 -m unittest tests.test_listed\n")
            (reg / "draft_ok.txt").write_text("shard: 1\nrun: true\n")
            if entry is not None:
                (reg / "draft_new.txt").write_text(entry)
            return subprocess.run(REGISTRY_CHECK, shell=True, cwd=tmp, capture_output=True, text=True)

    def test_runs_first_and_blocks(self):
        first = draft_steps(ROOT)[0]
        self.assertEqual(first["run"], REGISTRY_CHECK)
        self.assertTrue(first["blocking"])

    def test_valid_registry_passes(self):
        out = self.run_check()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_missing_shard_fails(self):
        out = self.run_check("run: true\n")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("missing shard", out.stderr)

    def test_makefile_duplicate_fails(self):
        out = self.run_check("shard: 2\nrun: python3 -m unittest tests.test_listed\n")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("already listed", out.stderr)

    def test_this_repo_passes(self):
        out = subprocess.run(REGISTRY_CHECK, shell=True, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)


class RenameSourcePathTest(unittest.TestCase):
    """A file moved into a draft path must not pass as draft-only (Codex P1, PR 2646)."""

    def test_moved_file_lists_old_path(self):
        self.assertFalse(is_draft_only(["app/next/ai.html", "docs/draft-tool/ai.html"]))

    def test_pr_gate_diff_lists_both_sides_of_a_rename(self):
        gate = (Path(__file__).resolve().parents[1] / "ci" / "local" / "pr-gate.sh").read_text()
        self.assertIn('git diff --no-renames --name-only "${base}" "${SHA}"', gate)
