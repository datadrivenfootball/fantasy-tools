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
        return {k: v for k, v in names.items() if k not in self.NOT_SOURCES}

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
        # Old: values.html was exempt, so the value line passed.  Now only the prompt's import lines pass.
        prompt = ('<script type="text/plain" id="prompt-text">Paste my league\'s Rosters page: '
                  'ESPN fantasy.espn.com/football/league/rosters?leagueId=YOURID\n'
                  'Use the Yahoo rankings as a tiebreaker.\n'
                  'Then compare Sleeper ADP.</script>')
        findings = _check(extra_html={"values.html": f"<html><body>{prompt}</body></html>"})
        hits = _hits(findings, "values.html", "platform name")
        self.assertEqual(len(hits), 2, findings)
        self.assertTrue(any("next to value term 'Yahoo'" in h for h in hits), hits)
        self.assertTrue(any("outside league import 'Sleeper'" in h for h in hits), hits)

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
        pp.check_dir = lambda root: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            with tempfile.TemporaryDirectory() as d:
                self.assertEqual(pp.main([d]), 2)
        finally:
            pp.check_dir = original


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
