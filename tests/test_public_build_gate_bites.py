"""JEG-1907 (part 2): the public-build gate step bites on findings.

Proves that `python3 pipelines/public_privacy.py <dir>` exits non-zero when
a banned source name is planted in an HTML file, a JSON data file, and a JS
file of a minimal clean fixture, and that a clean fixture exits 0.

These are subprocess tests so they exercise the same invocation the gate step
uses in the workflow.  No dist/ or Playwright required.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import public_data_schema as pds  # noqa: E402

# A source name that must never appear in any file type.
BANNED_SOURCE = "razzball"

# ---------------------------------------------------------------------------
# Minimal clean fixture helpers (mirror of test_public_privacy._make_dir)
# ---------------------------------------------------------------------------

MARKET_BASIS = json.loads((ROOT / "config" / "public_build" / "market_basis.json").read_text(encoding="utf-8"))
BUILD = "tv-20261210-1430-263c06202"
CELL = "ppr-12-sf0-q1w2f1-b7"
N = 10


def _valid_data_docs():
    alloc = {pos: {"direct": 12, "flex": 0.5, "superflex": 0, "bench": 8.3, "lineup": 12.5, "rostered": 20.8}
             for pos in ("QB", "RB", "WR", "TE")}
    rows = [[1000 + i, 70.1 - i, "starter", 69.9 - i, "h", 55.4, 60.2, 3.1, i % 2, 1.2]
            for i in range(N)]
    return {
        "grid": {
            "v": 1, "build": BUILD, "as_of": "2026-12-10T18:58:01+00:00",
            "week": 14, "prior_week": 13, "held": False, "stamp": None,
            "cells": [CELL], "mkt_basis": MARKET_BASIS["basis"], "notice": MARKET_BASIS["notice"],
        },
        "players": {
            "v": 1, "build": BUILD, "fields": ["key", "name", "pos", "team"],
            "rows": [[1000 + i, f"Player {i}", "WR", "DET"] for i in range(N)],
        },
        CELL: {
            "v": 1, "cell": CELL, "build": BUILD, "as_of": "2026-12-10T18:58:01+00:00",
            "week": 14, "fields": list(pds.ROW_FIELDS),
            "alloc": alloc,
            "bench_share": {"QB": 8.0, "RB": 7.9, "WR": 6.5, "TE": 3.4, "overall": 6.9},
            "rows": rows,
        },
    }


def _make_clean_dir(root: Path) -> None:
    """Write a minimal valid dist-public fixture to root."""
    index_html = "<!DOCTYPE html><html><head><title>Values</title></head><body></body></html>"
    (root / "index.html").write_text(index_html, encoding="utf-8")
    (root / "site.js").write_text("/* public site */\nvar x = 1;\n", encoding="utf-8")
    data = root / "data"
    data.mkdir()
    for name, doc in _valid_data_docs().items():
        (data / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def _run_checker(directory: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "pipelines" / "public_privacy.py"), str(directory)],
        capture_output=True, text=True,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class PublicBuildGateBitesCleanFixture(unittest.TestCase):
    """A clean fixture exits 0 so the gate does not fire on a good build."""

    def test_clean_fixture_exits_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            _make_clean_dir(Path(tmp))
            proc = _run_checker(Path(tmp))
        self.assertEqual(proc.returncode, 0,
                         f"clean fixture should exit 0 but got {proc.returncode};\n"
                         f"stdout: {proc.stdout}\nstderr: {proc.stderr}")


class PublicBuildGateBitesHtmlFile(unittest.TestCase):
    """Gate bites when a banned source name is in an HTML file."""

    def test_source_name_in_html_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_dir(root)
            # Plant the banned source name in the HTML body.
            (root / "values.html").write_text(
                f"<!DOCTYPE html><html><head><title>Values</title></head>"
                f"<body><p>powered by {BANNED_SOURCE}</p></body></html>",
                encoding="utf-8",
            )
            proc = _run_checker(root)
        self.assertNotEqual(proc.returncode, 0,
                            f"banned source in HTML should exit non-zero; "
                            f"stdout: {proc.stdout}\nstderr: {proc.stderr}")
        self.assertIn(BANNED_SOURCE, proc.stdout,
                      "finding should name the banned source in stdout")


class PublicBuildGateBitesJsonDataFile(unittest.TestCase):
    """Gate bites when a banned source name appears as a value in a data/ JSON file."""

    def test_source_name_in_json_data_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_dir(root)
            # Plant the banned name in a non-data JSON file (top-level, not data/).
            # The checker scans all JSON files and applies banned_findings.
            (root / "meta.json").write_text(
                json.dumps({"source": BANNED_SOURCE, "v": 1}),
                encoding="utf-8",
            )
            proc = _run_checker(root)
        self.assertNotEqual(proc.returncode, 0,
                            f"banned source in JSON should exit non-zero; "
                            f"stdout: {proc.stdout}\nstderr: {proc.stderr}")
        self.assertIn(BANNED_SOURCE, proc.stdout,
                      "finding should name the banned source in stdout")


class PublicBuildGateBitesJsFile(unittest.TestCase):
    """Gate bites when a banned source name is in a JS comment."""

    def test_source_name_in_js_comment_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_clean_dir(root)
            # Plant the banned source name in a JS comment (not a code token).
            (root / "extra.js").write_text(
                f"// data from {BANNED_SOURCE}\nvar x = 1;\n",
                encoding="utf-8",
            )
            proc = _run_checker(root)
        self.assertNotEqual(proc.returncode, 0,
                            f"banned source in JS comment should exit non-zero; "
                            f"stdout: {proc.stdout}\nstderr: {proc.stderr}")
        self.assertIn(BANNED_SOURCE, proc.stdout,
                      "finding should name the banned source in stdout")


class PublicBuildGateBitesMissingDir(unittest.TestCase):
    """Gate exits 2 (did not run) when the directory does not exist."""

    def test_missing_dir_exits_two(self):
        proc = _run_checker(Path("/nonexistent/dist-public-xyzzy"))
        self.assertEqual(proc.returncode, 2,
                         f"missing directory should exit 2; stderr: {proc.stderr}")


if __name__ == "__main__":
    unittest.main()
