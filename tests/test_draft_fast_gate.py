"""Draft fast gate: path-rule unit tests (JEG-1955).

Pins the is_draft_only() path rules so a ci/local change cannot silently
widen or narrow the draft lane.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ci" / "local"))
from draft_gate import DRAFT_PREFIXES, is_draft_only  # noqa: E402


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

    def test_registry_draft_txt_not_covered(self):
        # tests/registry/draft_*.txt starts with tests/registry/, not tests/draft_
        self.assertFalse(is_draft_only(["tests/registry/draft_core.txt"]))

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


class RenameSourcePathTest(unittest.TestCase):
    """A file moved into a draft path must not pass as draft-only (Codex P1, PR 2646)."""

    def test_moved_file_lists_old_path(self):
        self.assertFalse(is_draft_only(["app/next/ai.html", "docs/draft-tool/ai.html"]))

    def test_pr_gate_diff_lists_both_sides_of_a_rename(self):
        gate = (Path(__file__).resolve().parents[1] / "ci" / "local" / "pr-gate.sh").read_text()
        self.assertIn('git diff --no-renames --name-only "${base}" "${SHA}"', gate)
