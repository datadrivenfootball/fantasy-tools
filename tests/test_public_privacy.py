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

Review fixes 2026-12-14: chart words (lead option A), the repo source registry, platform-name scope,
protocol-relative URLs, .txt/.svg/.mjs, www.w3.org namespaces and wrapper exit codes (see the classes below).
"""
from __future__ import annotations

import json
import re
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
            "cells": [CELL], "mkt_basis": MARKET_BASIS["basis"], "notice": MARKET_BASIS["notice"], "ddf_basis": "projections", "prior_note": None,
        },
        "players": {
            "v": 1, "build": BUILD, "fields": ["key", "name", "pos", "team", "status"],
            "rows": [[1000 + i, f"Player {i}", "WR", "DET", None] for i in range(N)],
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
        # ESPN in the league connection page (an import/entry file) is allowed (review 2026-12-14:
        # build.html is a value page and no longer exempt).
        snippet = (
            "<!DOCTYPE html><html><body>"
            "<p>Find your roster: ESPN fantasy.espn.com/football/league/rosters?leagueId=YOURID</p>"
            "</body></html>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_dir(root, extra_html={"connect.html": snippet})
            findings = pp.check_dir(root)
        platform_hits = [f for f in findings if "platform name" in f and "connect.html" in f]
        self.assertEqual(platform_hits, [],
                         f"league-import ESPN in connect.html should pass, got {platform_hits}")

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

# ---------------------------------------------------------------------------
# Review fixes 2026-12-14 (JEG-1907).  Each fixture below failed on the PR head before the fix
# (8bf79323f) and passes now; the comment on each says what the old code did.
# ---------------------------------------------------------------------------

def _hits(findings, name, kind):
    return [f for f in findings if f.startswith(f"{name}:") and kind in f]


class PublicPrivacyChartWords(unittest.TestCase):
    """Blocking 1, lead refinement 2026-12-14: only what a visitor can read counts.  Visible text allows the
    singular drawing-UI "chart" in explicit phrases; code, ids, classes, data-* values, CSS selectors and
    regex literals are never checked; hidden string literals pass only from HIDDEN_STRING_ALLOWLIST."""

    def _chart_hits(self, name, findings):
        return [f for f in findings if f.startswith(f"{name}:") and "chart" in f.lower()]

    def test_plural_charts_in_visible_text_fails(self):
        # Old (8bf79323f): \bchart\b never matched "charts", so "5 of 6 charts" passed.
        findings = _check(extra_html={"values.html": "<p>5 of 6 charts agree.</p>"})
        self.assertTrue(_hits(findings, "values.html", "chart word 'charts' in visible text"), findings)

    def test_analyst_charts_fails(self):
        findings = _check(extra_html={"values.html": "<p>Built from the analyst charts.</p>"})
        self.assertTrue(_hits(findings, "values.html", "chart word 'charts'"), findings)
        self.assertTrue(_hits(findings, "values.html", "banned text 'analyst'"), findings)

    def test_allowed_drawing_phrases_pass(self):
        html = ("<p>Open the Chart tab.</p><p>Each dot on the chart is a player.</p>"
                "<p>The verdict, chart and trade message appear here.</p><button>Chart</button>"
                '<div role="tab" aria-label="Chart"></div><span>Values chart</span>'
                "<p>the value chart to inspect any player</p>")
        findings = _check(extra_html={"values.html": html})
        self.assertEqual(self._chart_hits("values.html", findings), [], findings)

    def test_value_and_trade_charts_fail(self):
        for text in ("the trade charts", "two value charts", "a published chart", "Chart A says 40",
                     "a trade value chart", "the analyst chart"):
            findings = _check(extra_html={"values.html": f"<p>See {text}.</p>"})
            self.assertTrue(self._chart_hits("values.html", findings), f"{text!r}: {findings}")

    def test_chart_label_near_drawing_phrase_fails(self):
        # Old: "value chart" within 40 chars exempted the "Chart A" blend label next to it.
        findings = _check(extra_html={"values.html": "<p>See the chart. Chart A says 40.</p>"})
        self.assertTrue(_hits(findings, "values.html", "banned text 'Chart A'"), findings)
        self.assertTrue(_hits(findings, "values.html", "chart word 'Chart' in visible text"), findings)

    def test_code_ids_classes_and_regex_pass(self):
        js = ('const charts=rows.filter(r=>r.charts);function renderCharts(){return chartValues}\n'
              'const ANCHOR=/^#trade-charts(\\?|$)/;$("trade-charts").hidden=!charts.length;\n')
        html = ('<section class="trade-charts" id="trade-charts" aria-labelledby="charts-title" data-chart="x">'
                '<h2 id="charts-title">Trade value</h2></section><style>.trade-charts svg{width:100%}</style>'
                '<script>var minCharts=2;</script>')
        findings = _check(extra_js={"v2/trade.js": js}, extra_html={"build.html": html})
        self.assertEqual([f for f in findings if "chart" in f.lower()], [], findings)

    def test_visible_strings_and_attributes_fail(self):
        js = 'el.textContent = `Backed by ${n} charts`;\nlocalStorage.setItem("my-charts-key", 1);\n'
        findings = _check(extra_js={"site.js": js},
                          extra_html={"values.html": '<img alt="Four charts" src="x.jpg">'})
        self.assertEqual(len(_hits(findings, "site.js", "'charts' in string text")), 2, findings)
        self.assertTrue(_hits(findings, "values.html", "chart word 'charts' in visible text"), findings)

    def test_legacy_wrapper_flags_plural_charts(self):
        # Old: check_denylist_only used \bchart\b too.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "values.html").write_text("<p>Backed by 3 charts.</p>", encoding="utf-8")
            findings = pp.check_denylist_only(root)
        self.assertTrue([f for f in findings if "chart word 'charts'" in f], findings)

    def test_hidden_allowlist_holds_keys_only(self):
        for literal in pp.HIDDEN_STRING_ALLOWLIST:
            self.assertNotRegex(literal, r"\s", "hidden literals are keys, never prose")
            self.assertNotIn(literal, {"Chart", "Charts", "ESPN", "Yahoo", "Sleeper", "CBS"})


class PublicPrivacySourceNames(unittest.TestCase):
    """Blocking 2: the repo's own source names and "published values" are banned."""

    NAMES = ["DraftSharks", "Draft Sharks", "FantasySharks", "Footballguys", "RotoBaller", "Dynasty Daddy",
             "numberFire", "Fantasy Points", "FantasyPoints.com", "nflverse", "Underdog", "RotoWire",
             "FanDuel research", "Hayden Winks", "published values", "Published value"]

    def test_repo_source_names_fail(self):
        # Old: none of these was in BANNED_PATTERNS.
        for text in self.NAMES:
            findings = _check(extra_html={"values.html": f"<p>Compare with {text} today.</p>"})
            self.assertTrue(_hits(findings, "values.html", "banned text"), f"{text!r} should fail: {findings}")

    def test_lowercase_fantasy_points_passes(self):
        findings = _check(extra_html={"values.html": "<p>Sort by projected fantasy points.</p>"})
        self.assertEqual(_hits(findings, "values.html", "banned text"), [], findings)

    def test_old_lists_still_covered(self):
        # The union the docstring claims: one sample per old denycheck DENY / answers BANNED pattern.
        samples = ["CBS", "USA Today", "usatoday", "usat", "Fantasy Pros", "FantasyCalc", "Razzball",
                   "Dynasty Process", "KeepTradeCut", "KTC", "analyst", "live market", "trade charts",
                   "published charts", "indexed", "rescaled", "projection sources", "held source", "chart depth",
                   "espn-implied", "four charts", "three projections", "2 of 4", "3/4", "chart b", "player pool",
                   "virtual partner", "illustrative", "demo", "mock", "github.io", "supabase", "fantasy-tools",
                   "source freshness", "buy / sell", "Mike Clay", "Dave Richard", "ESPN", "chart_values",
                   "chart_indexed", "players-data", "methodology-data", "comparison-sources", "source_provenance",
                   "sources_included", "sources_excluded", "missing_sources", "basis_members"]
        for text in samples:
            findings = _check(extra_html={"values.html": f"<p>x {text} y</p>"})
            self.assertTrue(_hits(findings, "values.html", ""), f"{text!r} should fail")


class PublicPrivacySourceRegistry(unittest.TestCase):
    """Blocking 2: every source the repo pulls is on the denylist.  Fails when a new source lands
    (a pull_/save_/load_ script, a source_probe policy, a ROS-ranking or audit source, a source host under
    pipelines/ or config/) without a BANNED_PATTERNS (or platform) entry."""

    # Registry entries that are not data sources (scripts named pull_/save_/load_ for other reasons, infra hosts).
    NOT_SOURCES = frozenset({
        "player_status", "player_status_history", "projection_warehouse", "ros_rankings", "value_check",
        "weekly_dashboard", "api.github.com", "github.com", "raw.githubusercontent.com", "api.linear.app",
        "fonts.googleapis.com", "fonts.gstatic.com", "abc.goatcounter.com", "ddf.galleryparkholdings.com",
    })

    @staticmethod
    def _block(text: str, start: str) -> str:
        text = text[text.index(start):]
        return text[:text.index("\n}\n")]

    def _registry(self) -> dict[str, str]:
        pipes = ROOT / "pipelines"
        names: dict[str, str] = {}
        for path in pipes.glob("*.py"):
            m = re.match(r"(?:pull|save|load)_(.+?)(?:_references)?$", path.stem)
            if m:
                names[m.group(1)] = path.name
        probe = self._block((pipes / "source_probe.py").read_text(encoding="utf-8"), "POLICIES: dict")
        for key in re.findall(r'^\s{4}"(\w+)"\s*:', probe, re.M):
            names[key] = "source_probe.POLICIES"
        for fname in ("pull_ros_rankings.py", "research_trade_value_audit.py"):
            for key in re.findall(r'"source":\s*"([^"]+)"', (pipes / fname).read_text(encoding="utf-8")):
                names[key] = fname
        iso = self._block((pipes / "isolate_post_validate.py").read_text(encoding="utf-8"), "SOURCE_NAMES = {")
        for key in re.findall(r'"([^"]+)"', iso):
            names[key] = "isolate_post_validate.SOURCE_NAMES"
        for path in list(pipes.glob("*.py")) + list((ROOT / "config").rglob("*.json")):
            for host in re.findall(r"https?://([A-Za-z0-9.\-]+\.[A-Za-z]{2,})", path.read_text(errors="ignore")):
                names[host.lower()] = f"URL host in {path.name}"
        # The public site's own host (manifest addresses) is an address, not a source.
        own = {re.match(r"https://([^/]+)", a).group(1) for a in
               json.loads((ROOT / "config/public_build/manifest.json").read_text(encoding="utf-8"))["addresses"].values() if a}
        return {k: v for k, v in names.items() if k not in self.NOT_SOURCES and k not in own}

    def test_registry_is_found(self):
        registry = self._registry()
        for expected in ("draftsharks", "fantasysharks", "numberfire_ros", "dynasty_daddy", "rotoballer",
                         "nflverse_history", "footballguys_ros", "www.footballguys.com"):
            self.assertIn(expected, registry)

    def test_every_registry_source_is_banned(self):
        missing = {name: where for name, where in self._registry().items()
                   if not (pp.BANNED_RE.search(name) or pp.PLATFORM_RE.search(name))}
        self.assertEqual(missing, {}, "sources missing from public_privacy.BANNED_PATTERNS")


class PublicPrivacyPlatformScope(unittest.TestCase):
    """Blocking 3: platform names pass only in the exact import/entry files and the AI prompt's import lines,
    and never next to a value term."""

    def test_platform_value_text_in_values_page_fails(self):
        # Old: values.html was in PLATFORM_FILES, so this passed.
        findings = _check(extra_html={"values.html": "<p>ESPN projections: 12 pts</p>"})
        self.assertTrue(_hits(findings, "values.html", "platform name next to value term"), findings)

    def test_platform_text_in_value_page_fails(self):
        # Old: waivers.html was exempt; a platform name with no value term passed anywhere else too.
        findings = _check(extra_html={"waivers.html": "<label>Paste the Free Agents (ESPN) page</label>"})
        self.assertTrue(_hits(findings, "waivers.html", "platform name outside league import"), findings)

    def test_walkthrough_and_provider_blocks_pass(self):
        # Lead decision 2026-12-14 (question 1, option B): exempt the paste walkthrough / provider toggle blocks.
        html = ('<div role="group"><button data-provider="espn">ESPN</button>'
                '<button data-wv-provider="yahoo">Yahoo</button></div>'
                '<div data-walkthrough="espn"><div class="slide"><img src="espn-1.jpg" '
                'alt="ESPN Free Agents page with the Players menu circled"><p>Open Players on ESPN.</p></div></div>'
                '<p>Paste the whole page here.</p>')
        findings = _check(extra_html={"waivers.html": html})
        self.assertEqual(_hits(findings, "waivers.html", "platform"), [], findings)

    def test_value_term_inside_walkthrough_fails(self):
        html = '<div data-wv-walkthrough="yahoo"><p>Sort by Yahoo projections first.</p></div>'
        findings = _check(extra_html={"build.html": html})
        self.assertTrue(_hits(findings, "build.html", "next to value term 'Yahoo'"), findings)

    def test_platform_text_after_walkthrough_fails(self):
        html = '<div data-walkthrough="sleeper"><p>On Sleeper, open Players.</p></div><p>Sleeper status</p>'
        findings = _check(extra_html={"waivers.html": html})
        self.assertEqual(len(_hits(findings, "waivers.html", "platform")), 1, findings)

    def test_platform_code_passes_but_display_text_fails(self):
        # Lead refinement 2026-12-14: code tokens (bySleeperId, row.sleeper_id, {espn: ...}) are not leaks;
        # visible strings naming a platform as a source are.
        js = ('function f(row,fr){return fr.bySleeperId[String(row.sleeper_id)]}\n'
              'const KEYS={espn:1,yahoo:2};if(site==="espn")go();\n'
              'const label=`Sleeper status as of ${day}`;\n')
        findings = _check(extra_js={"v2/player-status-rule.js": js})
        hits = _hits(findings, "v2/player-status-rule.js", "platform")
        self.assertEqual(len(hits), 1, findings)
        self.assertIn("'Sleeper'", hits[0])

    def test_engine_file_code_still_fails(self):
        findings = _check(extra_js={"ddf-engine-public.js": "var espnId = 1;\n"})
        self.assertTrue(_hits(findings, "ddf-engine-public.js", "platform name"), findings)

    def test_nested_index_html_not_exempt(self):
        # Old: name.endswith("index.html") exempted every */index.html.
        findings = _check(extra_html={"learn/index.html": "<p>Connect your Yahoo league</p>"})
        self.assertTrue(_hits(findings, "learn/index.html", "platform name"), findings)

    def test_import_basename_in_other_folder_not_exempt(self):
        # Old: matched on basename, so old/espn-import.js was exempt.
        findings = _check(extra_js={"old/espn-import.js": 'msg("Connect your ESPN league");\n'})
        self.assertTrue(_hits(findings, "old/espn-import.js", "platform name"), findings)

    def test_value_term_in_import_file_fails(self):
        # Old: connect-entry.js was exempt whatever the context.
        findings = _check(extra_js={"connect-entry.js": 'note("ESPN projections: 12 pts");\n'})
        self.assertTrue(_hits(findings, "connect-entry.js", "platform name next to value term"), findings)

    def test_import_file_passes(self):
        js = ('var url = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/leagueHistory/" + id;\n'
              'if (p === "espn" ? value.match(/leagueId=(\\d+)/) : null) go("CBS");\n')
        findings = _check(extra_js={"connect-entry.js": js})
        self.assertEqual(_hits(findings, "connect-entry.js", ""), [], findings)

    def test_cbs_in_import_file_passes(self):
        # Old: "cbs" was banned text everywhere, including the import files.
        findings = _check(extra_js={"rosterparse.js": "var HEADER = /^(espn|yahoo|cbs sports)$/i;\n"})
        self.assertEqual(_hits(findings, "rosterparse.js", ""), [], findings)

    def test_other_platforms_fail_outside_import(self):
        # Old: PLATFORM_RE knew only espn, yahoo and sleeper.
        for text in ("Fleaflicker", "MFL", "NFL.com", "myfantasyleague"):
            findings = _check(extra_html={"values.html": f"<p>Leagues on {text} work too.</p>"})
            self.assertTrue(_hits(findings, "values.html", "platform name"), f"{text!r}: {findings}")

    def test_ai_prompt_lines(self):
        # Old: values.html was exempt, so the value line passed.  Now only the prompt's exact import phrases
        # pass (review 2, 2026-12-14): a line that merely mentions a league or pasting does not.
        prompt = ('<script type="text/plain" id="prompt-text">- Get every roster. Tell me where it lives: '
                  'ESPN fantasy.espn.com/football/league/rosters?leagueId=YOURID ; Yahoo '
                  'football.fantasysports.yahoo.com/f1/YOURID/starters ; Sleeper: just my username. Then go.\n'
                  'Use the Yahoo rankings as a tiebreaker.\n'
                  'Paste your league, then check it on CBS.</script>')
        findings = _check(extra_html={"values.html": f"<html><body>{prompt}</body></html>"})
        hits = _hits(findings, "values.html", "platform name")
        self.assertEqual(len(hits), 2, findings)
        self.assertTrue(any("next to value term 'Yahoo'" in h for h in hits), hits)
        self.assertTrue(any("outside league import 'CBS'" in h for h in hits), hits)

    def test_apostrophe_does_not_hide_value_term(self):
        findings = _check(extra_html={"values.html": "<p>ESPN's projections: 12</p>"})
        self.assertTrue(_hits(findings, "values.html", "next to value term"), findings)

    def test_platform_in_data_fails(self):
        import copy
        docs = copy.deepcopy(_valid_data_docs())
        docs["players"]["rows"][0][1] = "espn"
        findings = _check(data_docs=docs)
        self.assertTrue([f for f in findings if f.startswith("data/players.json") and "platform" in f], findings)


class PublicPrivacyImportCopy(unittest.TestCase):
    """Lead decision 2026-12-14: IMPORT_COPY_ALLOWLIST (exact path + exact phrase) and regex literals in the
    exempt import scripts.  Each allowed case fails on b6d984bbe; each guard shows the match is not a pattern."""

    def _platform_hits(self, name, text, suffix_is_js):
        files = {name: text}
        findings = _check(extra_js=files) if suffix_is_js else _check(extra_html=files)
        return _hits(findings, name, "platform name")

    def test_settings_import_names_pass(self):
        js = '<script>const IMPORT_NAME={sleeper:"Sleeper",espn:"ESPN",yahoo:"Yahoo"};</script>'
        self.assertEqual(self._platform_hits("settings.html", js, False), [])

    def test_waivers_site_name_map_passes(self):
        js = 'const siteName=site=>({espn:"ESPN",yahoo:"Yahoo",sleeper:"Sleeper"})[site]||"";\n'
        self.assertEqual(self._platform_hits("v2/waivers.js", js, True), [])

    def test_finder_site_words_pass(self):
        js = 'const siteWord=site=>site==="espn"?" on the ESPN page":site==="yahoo"?" on the Yahoo page":"";\n'
        self.assertEqual(self._platform_hits("v2/finder.js", js, True), [])

    def test_waivers_paste_label_passes(self):
        html = '<label for="pool">Paste the whole Free Agents (ESPN) or Players (Yahoo) page, or type</label>'
        self.assertEqual(self._platform_hits("waivers.html", html, False), [])

    def test_ai_guide_passes_only_the_prompt_import_phrases(self):
        # JEG-1812: ai-instructions.html is the public prompt as plain HTML, outside the #prompt-text script.
        import html as html_lib
        text = html_lib.escape(" Then go.\n".join(pp.AI_PROMPT_IMPORT_PHRASES), quote=False)
        self.assertEqual(self._platform_hits("ai-instructions.html", f"<pre>{text}</pre>", False), [])
        self.assertTrue(self._platform_hits("learn/guide.html", f"<pre>{text}</pre>", False))
        for bad in ("Paste your league, then check it on CBS.", "Use the Yahoo rankings as a tiebreaker."):
            with self.subTest(bad=bad):
                self.assertEqual(len(self._platform_hits("ai-instructions.html", f"<pre>{text}\n{bad}</pre>", False)), 1)

    def test_phrase_in_another_file_fails(self):
        js = 'const siteWord=s=>s==="espn"?" on the ESPN page":"";\n'
        self.assertTrue(self._platform_hits("v2/trade.js", js, True))

    def test_changed_phrase_fails(self):
        html = "<p>Paste the whole Free Agents (ESPN) page for ESPN rankings</p>"
        self.assertTrue(self._platform_hits("waivers.html", html, False))
        js = 'const siteName=site=>({espn:"ESPN",cbs:"CBS"})[site];\n'
        self.assertTrue(self._platform_hits("v2/waivers.js", js, True))

    def test_not_exempt_copy_still_fails(self):
        # #2615 rewords these (lead 2026-12-14): Sleeper as a data source, a platform next to points.
        js = 'const label=`Sleeper status as of ${day}`;\n'
        self.assertTrue(self._platform_hits("v2/player-status-rule.js", js, True))
        html = "<p>Sort by projected fantasy points. On Yahoo, check the Research tab.</p>"
        self.assertTrue(self._platform_hits("waivers.html", html, False))

    def test_regex_literal_in_import_script_passes(self):
        js = 'var SKIP=/^(espn|yahoo|fantrax|fanduel|draftkings|underdogs?|network)$/i;\n'
        findings = _check(extra_js={"v2/roster-paste.js": js})
        self.assertEqual(_hits(findings, "v2/roster-paste.js", "banned text"), [], findings)

    def test_regex_literal_outside_import_scripts_fails(self):
        js = 'var SKIP=/^(fanduel|underdogs?)$/i;\n'
        findings = _check(extra_js={"v2/trade.js": js})
        self.assertEqual(len(_hits(findings, "v2/trade.js", "banned text")), 2, findings)

    def test_string_in_import_script_still_fails(self):
        findings = _check(extra_js={"v2/roster-paste.js": 'note("Imported from FanDuel");\n'})
        self.assertTrue(_hits(findings, "v2/roster-paste.js", "banned text"), findings)


class PublicPrivacyNonBlockingFixes(unittest.TestCase):
    """Review non-blocking items: protocol-relative URLs, more file types, www.w3.org scope, wrapper exits."""

    def test_protocol_relative_url_fails(self):
        # Old: only http(s):// URLs were checked.
        findings = _check(extra_html={"values.html": '<script src="//cdn.example.net/x.js"></script>'})
        self.assertTrue(_hits(findings, "values.html", "'cdn.example.net' (protocol-relative)"), findings)

    def test_js_line_comment_is_not_a_url(self):
        findings = _check(extra_js={"site.js": "var a = 1;\n// see the notes below\n"})
        self.assertEqual(_hits(findings, "site.js", "URL"), [], findings)

    def test_txt_svg_mjs_are_scanned(self):
        # Old: only .html .js .css .json .md were read.
        for fname in ("robots.txt", "logo.svg", "engine.mjs"):
            findings = _check(extra_js={fname: "made with razzball data\n"})
            self.assertTrue(_hits(findings, fname, "razzball"), f"{fname}: {findings}")

    def test_w3_namespace_attribute_passes(self):
        # Old: www.w3.org was not an allowed host anywhere, so every inline SVG failed.
        html = ('<svg xmlns="http://www.w3.org/2000/svg"></svg>'
                "<i style=\"background:url(&quot;data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'"
                '%3E%3C/svg%3E&quot;)"></i>')
        findings = _check(extra_html={"values.html": html})
        self.assertEqual(_hits(findings, "values.html", "URL"), [], findings)

    def test_w3_outside_namespace_fails(self):
        findings = _check(extra_html={"values.html": '<a href="https://www.w3.org/TR/SVG/">spec</a>'})
        self.assertTrue(_hits(findings, "values.html", "'www.w3.org'"), findings)

    def _wrapper(self, target: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(ROOT / "tools" / "public_preview_denycheck.py"), target],
                              capture_output=True, text=True, cwd=str(ROOT))

    def test_wrapper_findings_exit_1_and_print(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "values.html").write_text("<p>razzball</p>", encoding="utf-8")
            result = self._wrapper(d)
        self.assertEqual(result.returncode, 1, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(lines[-1], "TOTAL 1")
        self.assertIn("razzball", lines[0])
        self.assertIn("found 1 finding", result.stderr)

    def test_wrapper_missing_dir_exits_2(self):
        # Old: a missing folder scanned nothing and printed TOTAL 0 with exit 0 ("clean").
        result = self._wrapper(str(ROOT / "no-such-public-dir"))
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("TOTAL 0", result.stdout)
        self.assertIn("did not run", result.stderr)

    def test_crash_exits_2_not_1(self):
        # Old: an exception escaped as a traceback with exit 1, the same code as "found N".
        original = pp.check_dir
        pp.check_dir = lambda root, **kw: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            with tempfile.TemporaryDirectory() as d:
                self.assertEqual(pp.main([d]), 2)
        finally:
            pp.check_dir = original


class PublicPrivacyReview2(unittest.TestCase):
    """Second review of b166e7bb1 (2026-12-14).  Every fixture here failed on b166e7bb1 and passes now
    (repros: scratchpad review2/probe*.py)."""

    def _fails(self, files, needle=""):
        findings = _check(extra_html=files)
        name = next(iter(files))
        hits = [f for f in findings if f.startswith(f"{name}:") and needle in f]
        self.assertTrue(hits, f"{files!r} should fail: {findings}")
        return hits

    # 1. Import blocks span only real containers with a matching end tag.
    def test_void_element_block_does_not_exempt(self):
        self._fails({"values.html": '<input type="radio" data-provider="espn"><p>Sleeper and CBS below</p>'},
                    "outside league import")

    def test_self_closing_block_does_not_exempt(self):
        self._fails({"values.html": '<span data-walkthrough="x"/><p>Yahoo</p>'}, "'Yahoo'")

    def test_block_attribute_inside_js_string_does_not_exempt(self):
        html = '<div id=a><script>var s=\'<div data-provider="x">\';</script><p>Yahoo below</p></div><p>CBS</p>'
        hits = self._fails({"values.html": html}, "platform name")
        self.assertEqual(len(hits), 2, hits)

    def test_body_block_does_not_exempt(self):
        self._fails({"values.html": '<body data-provider="x"><p>Sleeper column</p></body>'}, "'Sleeper'")

    def test_unclosed_block_does_not_exempt(self):
        self._fails({"waivers.html": '<div data-walkthrough="espn"><p>Open ESPN.</p><p>CBS'}, "'CBS'")

    # 2. BANNED on the visible view.
    def test_banned_names_split_or_hidden_fail(self):
        for text in ("<p>Fantasy<b></b>Pros</p>", "<p>Keep<span>Trade</span>Cut says 4,200</p>",
                     "<p>Fantasy&shy;Pros</p>", "<p>Fantasy&#8203;Calc</p>"):
            self._fails({"values.html": text}, "banned text (visible view)")

    def test_js_escapes_and_concatenation_decoded(self):
        for js in ('el.textContent = "\\u0046antasyPros";', 'el.textContent = "Keep\\x54radeCut";',
                   'el.textContent = "Fantasy" + "Pros";'):
            self._fails({"v.js": js}, "banned text (visible view)")

    # 3. Platform next to a value: numbers, placeholders, .toFixed(, across tags and cells.
    def test_template_value_in_import_script_fails(self):
        self._fails({"sleeper-import.js": 'el.textContent = `Sleeper: ${p.proj.toFixed(1)}`;'}, "next to value")
        self._fails({"espn-import.js": 'row.innerHTML = `<td>ESPN</td><td>${p.pts}</td>`;'}, "next to value")

    def test_value_across_cells_in_walkthrough_fails(self):
        html = '<div data-walkthrough="espn"><table><tr><th>ESPN</th><th>Projected</th></tr></table></div>'
        self._fails({"waivers.html": html}, "next to value term 'ESPN'")

    def test_number_and_new_terms_are_values(self):
        for text in ("Sleeper: 142.1", "ESPN ADP", "Yahoo ECR", "Sleeper proj", "ESPN fpts"):
            self._fails({"values.html": f"<p>{text}</p>"}, "next to value term")
        self._fails({"v.js": 'el.textContent = "Sleeper " + n.toFixed(1);'}, "next to value term")

    # 4. Counts.
    def test_counts_fail(self):
        self._fails({"v.js": "el.textContent = `${a} of ${b} sources agree`;"}, "of")
        self._fails({"values.html": "<p><b>3</b> of 4 sources</p>"}, "3 of 4")
        self._fails({"values.html": "<p>2 of 5 sources agree</p>"}, "2 of 5 sources")
        self._fails({"v.js": "el.textContent = `${a}/4 charts`;"}, "source count")

    def test_bare_slash_count_passes(self):
        findings = _check(extra_html={"v.js": "el.textContent = `${a}/4`;"})
        self.assertEqual(findings, [], findings)

    # 5. data-* attributes shown through CSS attr().
    def test_css_attr_data_attributes_are_visible(self):
        css = "<style>.m::before{content:attr(data-label)}.t:hover::after{content:attr(data-tip)}</style>"
        self._fails({"values.html": css + '<span class="m" data-label="Sleeper projection">12</span>'},
                    "next to value term 'Sleeper'")
        self._fails({"values.html": css + '<i class="t" data-tip="Blended from several charts">i</i>'},
                    "chart word 'charts'")
        findings = _check(extra_html={"values.html": '<i data-tip="Blended from several charts">i</i>'})
        self.assertEqual(findings, [], "data-* not shown by CSS stays code")

    # 6. Cheap fixes.
    def test_nbsp_does_not_shift_copy_allowlist(self):
        ph = "Paste the whole Free Agents (ESPN) or Players (Yahoo) page"
        hits = self._fails({"waivers.html": "<p>" + "&nbsp;" * 5 + ph + " and CBS</p>"}, "platform name")
        self.assertEqual([h for h in hits if "'CBS'" not in h], [], hits)

    def test_trade_value_chart_with_odd_spacing_fails(self):
        self._fails({"values.html": "<p>Our trade&nbsp;value chart</p>"}, "chart word")
        self._fails({"values.html": "<p>Our trade  value chart</p>"}, "chart word")

    def test_escaped_slash_url_fails(self):
        self._fails({"v.json": '{"u":"https:\\/\\/s3.amazonaws.com\\/b\\/values.json"}'}, "s3.amazonaws.com")

    def test_more_file_types_scanned(self):
        for fname, text in (("v.js.map", '{"sourcesContent":["// FantasyPros blend"]}'),
                            ("export.csv", "player,fantasypros,ktc\nA,1,2\n"),
                            ("old.htm", "<p>FantasyPros analyst charts</p>"),
                            ("sitemap.xml", "<u>https://evil.example.com/x</u>"),
                            ("site.webmanifest", '{"name":"KTC blend"}'),
                            ("_redirects", "/x https://api.fantasycalc.com/values 200")):
            self._fails({fname: text})

    def test_js_comment_in_import_script_fails(self):
        self._fails({"sleeper-import.js": "// mirrors Sleeper ADP feed\nvar x=1;"}, "next to value")

    def test_prompt_line_with_league_word_not_exempt(self):
        html = ('<script type="text/plain" id="prompt-text">Paste your league, then list ESPN picks for each '
                'player</script>')
        self._fails({"ai.html": html}, "outside league import 'ESPN'")


class PublicPrivacyLeagueIdsAndOwnData(unittest.TestCase):
    """Lead decisions 2026-12-14: URL-path digits, league/roster IDs and "step N" are not values; the user's
    own Sleeper league data strings in sleeper-import.js pass by exact phrase.  Each pass case failed on
    dfdfc4119."""

    def _platform_hits(self, files):
        findings = _check(extra_html=files)
        name = next(iter(files))
        return [f for f in findings if f.startswith(f"{name}:") and "platform" in f]

    def test_connect_example_ids_pass(self):
        html = ('<p>No password. A league link looks like sleeper.com/leagues/1234567890123456.</p>'
                '<p>In a web address it is the number after <code>/f1/</code>:</p><p class="id-example">'
                'football.fantasysports.yahoo.com/f1/<strong>123456</strong></p>'
                '<p>It is the long number (about 18 digits) after <code>/leagues/</code>:</p><p class="id-example">'
                'sleeper.com/leagues/<strong>123456789012345678</strong></p>'
                "<p>paste it into the Every team's roster box in step 2. Sleeper also takes a league ID.</p>")
        self.assertEqual(self._platform_hits({"connect.html": html}), [])

    def test_real_values_still_fail_in_connect(self):
        for text in ("Sleeper: 142.1", "ESPN rank 12", "Yahoo 98"):
            hits = self._platform_hits({"connect.html": f"<p>{text}</p>"})
            self.assertTrue([h for h in hits if "next to value term" in h], f"{text!r}: {hits}")

    def test_own_league_data_strings_pass(self):
        js = ('var pf=ok?lsKnown(Math.round((s.fpts+(s.fpts_decimal/100))*100)/100,'
              '"sleeper:rosters.settings.fpts+fpts_decimal",asOf):lsMissing("Sleeper roster has no fpts");\n'
              'var lw=w?lsKnown(w,"derived:sleeper:league.settings.playoff_week_start-1",asOf):null;\n')
        self.assertEqual(self._platform_hits({"sleeper-import.js": js}), [])

    def test_own_league_data_phrase_is_exact(self):
        for js in ('x("Sleeper roster has no fpts or projections 12");',
                   'x("Sleeper projected fpts");',
                   'x("sleeper:rosters.settings.fpts");'):
            self.assertTrue(self._platform_hits({"sleeper-import.js": js}), js)
        js = 'x("Sleeper roster has no fpts");'
        self.assertTrue(self._platform_hits({"espn-import.js": js.replace("Sleeper", "ESPN")}), "other file")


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


class PublicPrivacyValuesAddress(unittest.TestCase):
    """JEG-2161: the public site names its own endpoint once, in the engine file. Nothing wider passes."""

    URL = "https://abcdefghijklmnopqrst.supabase.co/functions/v1/get-values-public"

    def _findings(self, name: str, text: str, url: str | None = None) -> list[list[str]]:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, name).write_text(text, encoding="utf-8")
            return [pp.check_dir(Path(tmp), values_url=url), pp.check_denylist_only(Path(tmp), url)]

    def test_only_that_address_in_that_place(self):
        engine, line = "ddf-engine-public.js", f'var VALUES_URL="{self.URL}";'
        self.assertEqual(self._findings(engine, line, self.URL), [[], []])
        other = self.URL.replace("abcdefghijklmnopqrst", "zzzzefghijklmnopqrst")
        cases = {
            "no address given": (engine, line, None),
            "another file": ("site.js", line, self.URL),
            "another project": (engine, line + f'var x="{other}";', self.URL),
            "a longer address": (engine, f'var VALUES_URL="{self.URL}?apikey=1";', self.URL),
            "named twice": (engine, line + line, self.URL),
            "in a sentence": (engine, f'var x="Values from {self.URL}";', self.URL),
        }
        for label, (name, text, url) in cases.items():
            with self.subTest(label):
                full, legacy = self._findings(name, text, url)
                self.assertTrue(full, "check_dir passed it")
                self.assertTrue(legacy, "check_denylist_only passed it")

    def test_the_command_reads_the_manifest(self):
        self.assertEqual(pp.manifest_values_url(),
                         json.loads((ROOT / "config/public_build/manifest.json").read_text(encoding="utf-8"))["addresses"]["values_url"])


class PublicPrivacyPrivateDomain(unittest.TestCase):
    """JEG-2163 fix 4: the private site's bare domain is flagged in plain text and in URL form."""

    def test_bare_domain_in_html_fails(self):
        findings = _check(
            extra_html={"about.html": "<p>Visit ddf.galleryparkholdings.com for info</p>"}
        )
        self.assertTrue(
            any("galleryparkholdings" in f for f in findings),
            f"expected bare domain finding, got {findings}",
        )

    def test_uppercase_bare_domain_fails(self):
        findings = _check(
            extra_html={"about.html": "<p>Visit DDF.GALLERYPARKHOLDINGS.COM for info</p>"}
        )
        self.assertTrue(
            any("galleryparkholdings" in f.lower() for f in findings),
            f"expected case-insensitive bare domain finding, got {findings}",
        )

    def test_https_url_form_fails(self):
        findings = _check(
            extra_html={"about.html": '<a href="https://ddf.galleryparkholdings.com">site</a>'}
        )
        self.assertTrue(
            any("galleryparkholdings" in f for f in findings),
            f"expected https URL form finding, got {findings}",
        )

    def test_unrelated_text_passes(self):
        findings = _check(
            extra_html={"about.html": "<p>Visit our public site for more information.</p>"}
        )
        self.assertFalse(
            any("galleryparkholdings" in f for f in findings),
            f"clean text should pass, got {findings}",
        )


class PublicPrivacyLaunchMode(unittest.TestCase):
    """JEG-2163: `--launch` passes only a build that carries the four real addresses."""

    ADDRESSES = {"site_url": "https://public.example.com", "tool_url": "https://tool.example.com/mcp",
                 "skill_url": "https://public.example.com/skill.zip", "values_url": "https://values.example.com/cell"}
    ROBOTS = '<meta name="robots" content="noindex, nofollow">'

    def _launch(self, addresses=None, built=None, extra="", noindex=True, placeholders=None, files=None):
        """Findings for a build that has the `built` addresses, checked against a manifest with `addresses`."""
        addresses = {**self.ADDRESSES, **(addresses or {})}
        built = {**self.ADDRESSES, **(built or {})}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "dist-public"
            root.mkdir()
            (root / "ai-instructions.html").write_text(f"{self.ROBOTS}<p>{built['site_url']}/connect.html {built['tool_url']} "
                                          f"{built['skill_url']}</p>{extra}", encoding="utf-8")
            links = "".join(f'<a href="{built[k]}">x</a>' for k in ("site_url", "tool_url", "skill_url"))
            (root / "index.html").write_text(self.ROBOTS + links, encoding="utf-8")
            (root / "ddf-engine-public.js").write_text(f'var VALUES_URL = "{built["values_url"]}";', encoding="utf-8")
            (root / "_headers").write_text("/*\n  X-Robots-Tag: noindex\n", encoding="utf-8")
            for name, text in (files or {}).items():
                (root / name).write_text(text, encoding="utf-8")
            manifest = Path(td) / "manifest.json"
            manifest.write_text(json.dumps({"addresses": addresses, "noindex": noindex, "placeholders": placeholders or
                                            {"site_url": "[public site address]", "values_url": ""}}), encoding="utf-8")
            return pp.launch_findings(root, manifest)

    def test_ready_build_passes(self):
        self.assertEqual(self._launch(), [])

    def test_each_unset_address_fails(self):
        for key in self.ADDRESSES:
            for value in (None, ""):
                with self.subTest(key=key, value=value):
                    self.assertEqual(self._launch({key: value}), [f"launch: addresses.{key} is unset"])

    def test_address_that_is_not_real_fails(self):
        for value in ("TBD", "http://public.example.com", "https://localhost", "https://public.example.com/"):
            with self.subTest(value=value):
                found = self._launch({"site_url": value}, {"site_url": value})
                self.assertEqual(len(found), 1, found)
                self.assertIn("site_url is not a plain https address", found[0])

    def test_build_made_before_the_address_was_set_fails(self):
        for key in self.ADDRESSES:
            for old in ("", self.ADDRESSES[key] + "-old", self.ADDRESSES[key] + "/v1"):
                with self.subTest(key=key, old=old):
                    self.assertTrue(any(f"addresses.{key} " in f and "build again" in f
                                        for f in self._launch(built={key: old})))

    def test_address_in_the_wrong_field_fails(self):
        """A values address that is really another public address: the pages have it, the engine file does not."""
        for wrong in ("tool_url", "skill_url", "site_url"):
            with self.subTest(wrong=wrong):
                found = self._launch({"values_url": self.ADDRESSES[wrong]}, {"values_url": ""})
                self.assertEqual(len(found), 1, found)
                self.assertIn("addresses.values_url", found[0])

    def test_private_site_is_refused_in_every_field(self):
        for key in self.ADDRESSES:
            with self.subTest(key=key):
                url = {key: "https://ddf.galleryparkholdings.com/get-values"}
                self.assertEqual(self._launch(url, url), [f"launch: addresses.{key} is the private site: {url[key]}"])

    def test_addresses_that_overlap_pass(self):
        """One host for everything, and an address that starts like the site's connect page or like another address."""
        site = "https://public.example.com"
        for tool, values in (("/connect", "/c"), ("/mcp", "/mcp/values"), ("/api/tool", "/api")):
            with self.subTest(tool=tool, values=values):
                urls = {"site_url": site, "tool_url": site + tool, "values_url": site + values}
                self.assertEqual(self._launch(urls, urls), [])

    def test_placeholder_fails_however_it_is_written(self):
        for text in ("[public DDF tool address]", "&#91;public DDF tool address&#93;", "[public <b>DDF</b> tool address]",
                     r"\u005bpublic DDF tool address\u005d", "[public DDF\n tool address]"):
            with self.subTest(text=text):
                self.assertTrue(any("is left" in f for f in self._launch(extra=f"<p>{text}</p>")))
        self.assertTrue(any("x.js.map" in f for f in self._launch(files={"x.js.map": '"[public site address]"'})))

    def test_reworded_placeholder_fails(self):
        found = self._launch(extra="<p>[set me]</p>", placeholders={"tool_url": "[set me]"})
        self.assertEqual(found, ["ai-instructions.html: placeholder '[set me]' is left"])

    def test_noindex_must_match_the_manifest(self):
        self.assertEqual(len(self._launch(noindex=False)), 3)   # both pages and _headers
        missing = {"404.html": self.ROBOTS}   # its source always has the tag
        self.assertEqual(self._launch(files=missing), [])
        self.assertFalse(any("404.html" in f for f in self._launch(noindex=False, files=missing)))
        self.assertEqual(len(self._launch(files={"learn.html": "<p>no robots tag</p>"})), 1)

    def test_cli_flag_runs_the_launch_check(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            _make_dir(Path(tmp), extra_html={"ai.html": "<p>[public site address]</p>"})
            runs = [subprocess.run([sys.executable, "-m", "pipelines.public_privacy", tmp, *flag], cwd=str(ROOT),
                                   capture_output=True, text=True) for flag in ([], ["--launch"])]
        self.assertNotIn("is left", runs[0].stdout)
        self.assertIn("ai.html: placeholder '[public site address]' is left", runs[1].stdout)
        self.assertEqual(runs[1].returncode, 1)


if __name__ == "__main__":
    unittest.main()
