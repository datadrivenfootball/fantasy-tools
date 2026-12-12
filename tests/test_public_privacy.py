"""JEG-1907 (part 1): tests for pipelines/public_privacy.py.

Self-contained (no build, no node).  A clean fixture directory passes; each seeded bad variant fails,
one test per section 7 rule:

- source name in a comment (banned text)
- 3+ decimal number in an HTML file (rule applies to .html; not to .js code literals)
- extra JSON key in data/ (wraps public_data_schema)
- fingerprinted column in data/
- private URL in HTML
- players-data island in HTML
- private data fetch (assets/comparison-sources-data.json)
- unbalanced <private>/<public> fence

Platform name rules (coordinator 2026-12-11):
- league-import UI snippet naming ESPN passes
- "ESPN projections" snippet fails

Also tests: CLI runs as a subprocess and exits 0 on a clean directory.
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

import public_privacy as pp  # noqa: E402
import public_data_schema as pds  # noqa: E402

# ---------------------------------------------------------------------------
# Shared fixture helpers
# ---------------------------------------------------------------------------

CELL = "ppr-12-sf0-q1w2f1-b7"
N = 20
BUILD = "tv-20261210-1430-263c06202"
MARKET_BASIS = json.loads((ROOT / "config" / "public_build" / "market_basis.json").read_text(encoding="utf-8"))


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


def _make_dir(root: Path, extra_html: dict[str, str] | None = None,
              extra_js: dict[str, str] | None = None,
              data_docs: dict | None = None) -> Path:
    index_html = "<!DOCTYPE html><html><head><title>Values</title></head><body></body></html>"
    (root / "index.html").write_text(index_html, encoding="utf-8")
    (root / "site.js").write_text("/* public site */\nvar x = 1;\n", encoding="utf-8")

    for name, text in (extra_html or {}).items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    for name, text in (extra_js or {}).items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    data = root / "data"
    data.mkdir()
    docs = data_docs if data_docs is not None else _valid_data_docs()
    for name, doc in docs.items():
        (data / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")
    return root


def _check(extra_html=None, extra_js=None, data_docs=None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _make_dir(root, extra_html=extra_html, extra_js=extra_js, data_docs=data_docs)
        return pp.check_dir(root)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class PublicPrivacyCleanFixture(unittest.TestCase):
    """A clean fixture produces no findings."""

    def test_clean_passes(self):
        findings = _check()
        self.assertEqual(findings, [], f"clean fixture should pass but got: {findings}")


class PublicPrivacySourceNameInComment(unittest.TestCase):
    """A source name in a JS comment is a finding."""

    def test_source_name_in_comment(self):
        # razzball is a banned source name that must never appear
        findings = _check(extra_js={"ddf-engine-public.js": "// uses razzball data\nvar x = 1;\n"})
        self.assertTrue(
            any("razzball" in f for f in findings),
            f"expected razzball finding, got {findings}",
        )


class PublicPrivacyThreeDecimalNumber(unittest.TestCase):
    """3+ decimal number in HTML is a finding; same number in a JS file is not."""

    def test_three_decimal_in_html(self):
        findings = _check(extra_html={"values.html": "<p>factor 0.1234</p>"})
        self.assertTrue(
            any("3+ decimal" in f for f in findings),
            f"expected 3+ decimal finding in HTML, got {findings}",
        )

    def test_three_decimal_in_js_allowed(self):
        # JS code literals are not checked for 3dp (coordinator 2026-12-11)
        findings = _check(extra_js={"site.js": "var factor = 0.1234;\n"})
        self.assertFalse(
            any("3+ decimal" in f for f in findings),
            f"JS code literal 0.1234 should not be flagged, got {findings}",
        )


class PublicPrivacyExtraJsonKey(unittest.TestCase):
    """An extra key in a data/ JSON file is a finding (via public_data_schema)."""

    def test_extra_json_key(self):
        import copy
        docs = copy.deepcopy(_valid_data_docs())
        docs[CELL]["secret_source"] = "cbs_values"
        findings = _check(data_docs=docs)
        self.assertTrue(
            any("secret_source" in f or "keys" in f for f in findings),
            f"expected extra-key finding, got {findings}",
        )


class PublicPrivacyFingerprintedColumn(unittest.TestCase):
    """A cell column equal to a source column on 40%+ rows is a finding."""

    def test_fingerprinted_column(self):
        import copy
        docs = copy.deepcopy(_valid_data_docs())
        ddf_col = {1000 + i: round(70.1 - i, 1) for i in range(N)}
        columns = {"cbs_indexed": ddf_col}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_dir(root, data_docs=docs)
            findings = pds.check_data_dir(root / "data", columns=columns)
        self.assertTrue(
            any("match" in f or "matches" in f for f in findings),
            f"expected fingerprint finding, got {findings}",
        )


class PublicPrivacyPrivateUrl(unittest.TestCase):
    """An absolute URL to a non-allowlisted host is a finding."""

    def test_private_url(self):
        findings = _check(
            extra_html={"values.html": '<script src="https://private.example.com/bundle.js"></script>'}
        )
        self.assertTrue(
            any("private URL" in f or "private.example.com" in f for f in findings),
            f"expected private URL finding, got {findings}",
        )


class PublicPrivacyPlayersDataIsland(unittest.TestCase):
    """A <script id="players-data"> island in HTML is a finding."""

    def test_players_data_island(self):
        findings = _check(
            extra_html={"index.html": '<script id="players-data" type="application/json">[]</script>'}
        )
        self.assertTrue(
            any("players-data" in f and "island" in f for f in findings),
            f"expected island finding, got {findings}",
        )


class PublicPrivacyPrivateDataFetch(unittest.TestCase):
    """A fetch of assets/comparison-sources-data.json is a finding."""

    def test_private_data_fetch(self):
        findings = _check(
            extra_js={"site.js": 'fetch("assets/comparison-sources-data.json").then(r => r.json());\n'}
        )
        self.assertTrue(
            any("comparison-sources-data" in f for f in findings),
            f"expected private fetch finding, got {findings}",
        )


class PublicPrivacyUnbalancedFence(unittest.TestCase):
    """An unbalanced <private>/<public> fence pair is a finding."""

    def test_unbalanced_fence(self):
        findings = _check(
            extra_html={"values.html": "<!-- <private> -->\n<div>hello</div>\n"}
        )
        self.assertTrue(
            any("unbalanced" in f.lower() or "fence" in f.lower() for f in findings),
            f"expected fence finding, got {findings}",
        )


class PublicPrivacyPlatformNames(unittest.TestCase):
    """Platform name rule: league-import context passes; value-source context fails."""

    def test_league_import_espn_passes(self):
        # ESPN appearing in a league how-to / import UI snippet is allowed
        snippet = (
            "<!DOCTYPE html><html><body>"
            "<p>Find your roster: ESPN fantasy.espn.com/football/league/rosters?leagueId=YOURID</p>"
            "</body></html>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_dir(root, extra_html={"build.html": snippet})
            findings = pp.check_dir(root)
        platform_hits = [f for f in findings if "platform name" in f and "build.html" in f]
        self.assertEqual(platform_hits, [],
                         f"league-import ESPN in build.html should pass, got {platform_hits}")

    def test_espn_projections_fails(self):
        # "ESPN projections" is a value-source reference — must fail
        snippet = (
            "<!DOCTYPE html><html><body>"
            "<p>Using ESPN projections to rank players.</p>"
            "</body></html>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_dir(root, extra_html={"custom.html": snippet})
            findings = pp.check_dir(root)
        platform_hits = [f for f in findings if "platform name" in f and "custom.html" in f]
        self.assertTrue(len(platform_hits) > 0,
                        f"'ESPN projections' should fail, got {findings}")


    def test_espn_rankings_and_values_fail(self):
        # Platform names next to rankings or values are value-source references (lead review 2026-12-11).
        for text in ("ESPN rankings put him 12th.", "Sleeper value: 45.2", "Yahoo points for the week"):
            snippet = f"<!DOCTYPE html><html><body><p>{text}</p></body></html>"
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _make_dir(root, extra_html={"custom.html": snippet})
                findings = pp.check_dir(root)
            hits = [f for f in findings if "platform name" in f and "custom.html" in f]
            self.assertTrue(hits, f"{text!r} should fail, got {findings}")

    def test_third_party_data_host_fails(self):
        snippet = ('<!DOCTYPE html><html><body>'
                   '<a href="https://www.footballoutsiders.com/stats">stats</a></body></html>')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_dir(root, extra_html={"custom.html": snippet})
            findings = pp.check_dir(root)
        self.assertTrue([f for f in findings if "footballoutsiders" in f], f"got {findings}")

class PublicPrivacyCLI(unittest.TestCase):
    """CLI works as both `python3 -m pipelines.public_privacy` and direct script form."""

    def _run_cli(self, form: str, tmpdir: str) -> subprocess.CompletedProcess:
        if form == "module":
            cmd = [sys.executable, "-m", "pipelines.public_privacy", tmpdir]
        else:
            cmd = [sys.executable, str(ROOT / "pipelines" / "public_privacy.py"), tmpdir]
        return subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT))

    def _make_clean(self) -> tempfile.TemporaryDirectory:
        tmp = tempfile.TemporaryDirectory()
        _make_dir(Path(tmp.name))
        return tmp

    def test_module_form_exit_zero_on_clean(self):
        with self._make_clean() as d:
            result = self._run_cli("module", d)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TOTAL 0", result.stdout)

    def test_script_form_exit_zero_on_clean(self):
        with self._make_clean() as d:
            result = self._run_cli("script", d)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("TOTAL 0", result.stdout)

    def test_exit_nonzero_on_finding(self):
        with tempfile.TemporaryDirectory() as d:
            _make_dir(Path(d),
                      extra_html={"index.html": '<script id="players-data">[]</script>'})
            result = self._run_cli("module", d)
        self.assertNotEqual(result.returncode, 0)
        last_line = result.stdout.strip().splitlines()[-1]
        self.assertTrue(last_line.startswith("TOTAL ") and last_line != "TOTAL 0",
                        f"expected non-zero TOTAL, got {last_line!r}")


if __name__ == "__main__":
    unittest.main()
