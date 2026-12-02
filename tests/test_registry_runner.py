"""Unit tests for tests/registry/run.py (JEG-1755).

Covers: parsing, shard filtering, failure propagation, malformed files,
and duplicate detection against the Makefile.
"""
from __future__ import annotations

import importlib.util
import sys
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "registry_run", ROOT / "tests" / "registry" / "run.py"
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

parse_entry = _mod.parse_entry
load_entries = _mod.load_entries
check_duplicates = _mod.check_duplicates
run_commands = _mod.run_commands


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write(tmp_path: Path, name: str, content: str) -> Path:
    p = tmp_path / name
    p.write_text(textwrap.dedent(content), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

class ParseEntryTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.mkdtemp()
        self.tmp = Path(self._tmp)

    def _file(self, name: str, content: str) -> Path:
        return _write(self.tmp, name, content)

    def test_valid_single_run(self):
        p = self._file("a.txt", """\
            shard: 2
            run: python3 -m unittest tests.test_foo
        """)
        shard, runs = parse_entry(p)
        self.assertEqual(shard, 2)
        self.assertEqual(runs, ["python3 -m unittest tests.test_foo"])

    def test_valid_multiple_run_lines(self):
        p = self._file("b.txt", """\
            shard: 3
            run: python3 -m unittest tests.test_a
            run: python3 -m unittest tests.test_b
        """)
        shard, runs = parse_entry(p)
        self.assertEqual(shard, 3)
        self.assertEqual(runs, [
            "python3 -m unittest tests.test_a",
            "python3 -m unittest tests.test_b",
        ])

    def test_comments_and_blank_lines_ignored(self):
        p = self._file("c.txt", """\
            # this is a comment

            shard: 1
            # another comment
            run: python3 -m unittest tests.test_x
        """)
        shard, runs = parse_entry(p)
        self.assertEqual(shard, 1)
        self.assertEqual(runs, ["python3 -m unittest tests.test_x"])

    def test_all_valid_shards(self):
        for n in range(1, 6):
            p = self._file(f"shard{n}.txt", f"shard: {n}\nrun: echo ok\n")
            shard, _ = parse_entry(p)
            self.assertEqual(shard, n)

    def test_missing_shard_raises(self):
        p = self._file("bad.txt", "run: python3 -m unittest tests.test_x\n")
        with self.assertRaises(ValueError) as cm:
            parse_entry(p)
        self.assertIn("missing shard", str(cm.exception))

    def test_missing_run_raises(self):
        p = self._file("bad.txt", "shard: 1\n")
        with self.assertRaises(ValueError) as cm:
            parse_entry(p)
        self.assertIn("no run", str(cm.exception))

    def test_non_integer_shard_raises(self):
        p = self._file("bad.txt", "shard: abc\nrun: echo ok\n")
        with self.assertRaises(ValueError) as cm:
            parse_entry(p)
        self.assertIn("not an integer", str(cm.exception))

    def test_out_of_range_shard_raises(self):
        p = self._file("bad.txt", "shard: 6\nrun: echo ok\n")
        with self.assertRaises(ValueError) as cm:
            parse_entry(p)
        self.assertIn("not in 1-5", str(cm.exception))

    def test_zero_shard_raises(self):
        p = self._file("bad.txt", "shard: 0\nrun: echo ok\n")
        with self.assertRaises(ValueError) as cm:
            parse_entry(p)
        self.assertIn("not in 1-5", str(cm.exception))

    def test_unrecognized_line_raises(self):
        p = self._file("bad.txt", "shard: 1\nrun: echo ok\nsomething_else: value\n")
        with self.assertRaises(ValueError) as cm:
            parse_entry(p)
        self.assertIn("unrecognized line", str(cm.exception))

    def test_empty_run_line_raises(self):
        p = self._file("bad.txt", "shard: 1\nrun:\n")
        with self.assertRaises(ValueError) as cm:
            parse_entry(p)
        self.assertIn("empty run", str(cm.exception))


# ---------------------------------------------------------------------------
# Shard filtering
# ---------------------------------------------------------------------------

class ShardFilteringTest(unittest.TestCase):
    ENTRIES = [
        ("alpha.txt", 1, ["echo shard1-alpha"]),
        ("beta.txt",  2, ["echo shard2-beta"]),
        ("gamma.txt", 1, ["echo shard1-gamma"]),
        ("delta.txt", 3, ["echo shard3-delta"]),
    ]

    def _run_capturing(self, entries, shard_filter):
        """Run with mocked subprocess to capture what commands were called."""
        called = []
        def fake_run(cmd, shell=True):
            called.append(cmd)
            class R:
                returncode = 0
            return R()
        with patch.object(_mod.subprocess, "run", fake_run):
            code = run_commands(entries, shard_filter)
        return code, called

    def test_shard_filter_selects_only_matching(self):
        code, called = self._run_capturing(self.ENTRIES, shard_filter=1)
        self.assertEqual(code, 0)
        self.assertEqual(called, ["echo shard1-alpha", "echo shard1-gamma"])

    def test_shard_filter_no_match_runs_nothing(self):
        code, called = self._run_capturing(self.ENTRIES, shard_filter=5)
        self.assertEqual(code, 0)
        self.assertEqual(called, [])

    def test_all_mode_runs_every_command_in_shard_then_filename_order(self):
        code, called = self._run_capturing(self.ENTRIES, shard_filter=None)
        self.assertEqual(code, 0)
        self.assertEqual(called, [
            "echo shard1-alpha",
            "echo shard1-gamma",
            "echo shard2-beta",
            "echo shard3-delta",
        ])


# ---------------------------------------------------------------------------
# Failure propagation
# ---------------------------------------------------------------------------

class FailurePropagationTest(unittest.TestCase):
    def test_nonzero_command_stops_and_returns_code(self):
        import tempfile, os
        tmp = Path(tempfile.mkdtemp())
        # Command that exits non-zero
        entries = [("fail.txt", 1, [f"{sys.executable} -c 'import sys; sys.exit(42)'"])]
        code = run_commands(entries, shard_filter=1)
        self.assertEqual(code, 42)

    def test_commands_after_failure_still_run(self):
        # JEG-1791: a failure no longer hides the commands after it; the exit
        # code is still the first failure's.
        called = []
        def fake_run(cmd, shell=True):
            called.append(cmd)
            class R:
                returncode = 3 if "fail1" in cmd else 5 if "fail2" in cmd else 0
            return R()
        entries = [
            ("a.txt", 1, ["echo fail1"]),
            ("b.txt", 1, ["echo after", "echo fail2"]),
            ("c.txt", 1, ["echo last"]),
        ]
        with patch.object(_mod.subprocess, "run", fake_run):
            code = run_commands(entries, shard_filter=1)
        self.assertEqual(code, 3)
        self.assertEqual(called, ["echo fail1", "echo after", "echo fail2", "echo last"])

    def test_success_returns_zero(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        entries = [("ok.txt", 1, [f"{sys.executable} -c 'import sys; sys.exit(0)'"])]
        code = run_commands(entries, shard_filter=1)
        self.assertEqual(code, 0)


# ---------------------------------------------------------------------------
# load_entries exits on malformed file
# ---------------------------------------------------------------------------

class LoadEntriesTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())

    def test_empty_registry_returns_empty_list(self):
        entries = load_entries(self.tmp)
        self.assertEqual(entries, [])

    def test_valid_files_are_sorted_by_name(self):
        (self.tmp / "z.txt").write_text("shard: 1\nrun: echo z\n")
        (self.tmp / "a.txt").write_text("shard: 2\nrun: echo a\n")
        entries = load_entries(self.tmp)
        self.assertEqual([e[0] for e in entries], ["a.txt", "z.txt"])

    def test_malformed_file_calls_sys_exit(self):
        (self.tmp / "bad.txt").write_text("shard: 99\nrun: echo bad\n")
        with self.assertRaises(SystemExit) as cm:
            load_entries(self.tmp)
        self.assertIn("not in 1-5", str(cm.exception))

    def test_non_txt_files_are_ignored(self):
        (self.tmp / "README.md").write_text("not a registry file")
        entries = load_entries(self.tmp)
        self.assertEqual(entries, [])


# ---------------------------------------------------------------------------
# Duplicate detection
# ---------------------------------------------------------------------------

class DuplicateDetectionTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.makefile = self.tmp / "Makefile"

    def _write_makefile(self, content: str) -> None:
        self.makefile.write_text(textwrap.dedent(content), encoding="utf-8")

    def test_no_conflict_passes(self):
        self._write_makefile("""\
            test-core:
            \tpython3 -m unittest tests.test_existing
            \tpython3 tests/registry/run.py --all
        """)
        entries = [("new.txt", 1, ["python3 -m unittest tests.test_brand_new"])]
        # should not raise or exit
        check_duplicates(entries, self.makefile)

    def test_duplicate_command_calls_sys_exit(self):
        self._write_makefile("""\
            test-core:
            \tpython3 -m unittest tests.test_existing
            \tpython3 tests/registry/run.py --all
        """)
        entries = [("dup.txt", 1, ["python3 -m unittest tests.test_existing"])]
        with self.assertRaises(SystemExit) as cm:
            check_duplicates(entries, self.makefile)
        self.assertIn("already listed", str(cm.exception))

    def test_registry_runner_lines_are_not_flagged(self):
        self._write_makefile("""\
            test-core:
            \tpython3 tests/registry/run.py --all
            test-core-shard-1:
            \tpython3 tests/registry/run.py --shard 1
        """)
        # these lines should not trigger duplicate detection
        entries = [("ok.txt", 1, ["python3 -m unittest tests.test_new"])]
        check_duplicates(entries, self.makefile)  # should not exit

    def test_missing_makefile_is_silently_skipped(self):
        missing = self.tmp / "NonExistentMakefile"
        entries = [("ok.txt", 1, ["python3 -m unittest tests.test_new"])]
        check_duplicates(entries, missing)  # should not exit

    def test_duplicate_in_shard_target_is_caught(self):
        self._write_makefile("""\
            test-core:
            \tpython3 -m unittest tests.test_one
            \tpython3 tests/registry/run.py --all
            test-core-shard-1:
            \tpython3 -m unittest tests.test_one
            \tpython3 tests/registry/run.py --shard 1
        """)
        entries = [("dup.txt", 1, ["python3 -m unittest tests.test_one"])]
        with self.assertRaises(SystemExit) as cm:
            check_duplicates(entries, self.makefile)
        self.assertIn("already listed", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
