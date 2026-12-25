"""JEG-616 step 4 parity test: the get-values edge function produces the same
DDF blended values as the headless engine page (engine_dump.py).

The test runs the edge function's pipeline logic in Node.js (loading
value-model.js directly, no browser) and compares every player's DDF blended
value against the Playwright-driven engine dump for the same setting.

Negative-tested: a deliberately wrong bench_per_team (99 instead of 6) must
produce at least one value that differs by more than 0.1 from the correct run.

JEG-1031: the same comparison for custom leagues (roster shape, position shares, bench override,
advanced settings, season weeks), with the edge side mapping the league through
supabase/functions/get-values/league.ts, the module the deployed function uses.

JEG-1179: the same comparison for the week priced. On a synthetic week transition (the served history
index with some sources pushed back one week), the edge side's default week, available weeks, the week's
sources and missing_sources, and every DDF Value match the page's (getWeekState, setWeek), for the
default week and each week asked for. The edge side reads the history through
supabase/functions/get-values/pipeline.ts, the module the deployed function uses.

JEG-1225: the same comparison under a share link's value basis and player overrides. The page gets them through
its own engine setters (setBasis, setValueOverrides, as the Overrides tab applies a link); the edge side reads the
link's basis= and ov= text through app/v2/ddf-value-link.js and supabase/functions/get-values/value-context.ts,
the modules the deployed function uses. Standard, Half PPR and PPR, each with a single-source basis, a blend with an
absolute override and two adjustments, and overrides on our methodology.

Requires: a built dist/ and build/engine/ (make sync), Playwright chromium, node 22.6+.
Run by `make test-unit-modules`; CI sets RENDER_TESTS_REQUIRED=1 so a missing browser fails.
"""
from __future__ import annotations

import atexit
import copy
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import _dist_server, _render_env  # noqa: E402
from tests._holds import without_holds  # noqa: E402
from tests._window_change import recorded  # noqa: E402
from tests._served_weeks import DETAIL, INDEX, pinned_documents  # noqa: E402
from tests.test_week_history import _fixture_today  # noqa: E402


# The Node.js script that runs the edge function's pipeline logic headlessly.
EDGE_RUNNER = ROOT / "tests" / "_edge_pipeline_runner.cjs"
NODE = ["node", "--experimental-strip-types", "--no-warnings", str(EDGE_RUNNER)]

# Test a representative subset of settings (full sweep is slow).
SETTINGS = [
    ("ppr", 12, 0),
    ("half_ppr", 10, 0),
    ("standard", 14, 0),
    ("ppr", 12, 1),  # superflex
]

# JEG-1031: custom leagues (roster shape, shares, bench override, advanced, season weeks), in the
# normalized DDF league form. The page applies them through its own setters, in applyLinkLeague's
# order (league, roster, weeks, advanced, shares last); the endpoint maps them in league.ts.
CUSTOM_LEAGUES = {
    "all_fields": {
        "scoring": "half_ppr", "teams": 10, "roster": {"WR": 3, "BENCH": 6, "SUPERFLEX": 1},
        "shares": {"QB": 0.2, "RB": 0.4, "WR": 0.3, "TE": 0.1}, "bso": 0.2, "inj": "all", "conf": 1.5,
        "weeks": {"regend": 13, "playoffs": [14, 16], "optimize": "playoffs", "week": 5},
    },
    "roster_and_shares": {
        "scoring": "ppr", "teams": 14, "roster": {"QB": 2, "FLEX": 2, "BENCH": 10},
        "shares": {"QB": 0.05, "RB": 0.5, "WR": 0.4, "TE": 0.05},
    },
    "weeks_and_bench": {
        "scoring": "standard", "teams": 8, "bso": 0.05, "conf": 0.5,
        "weeks": {"regend": 12, "playoffs": [13, 15], "optimize": "regular"},
    },
}

PAGE_APPLY_LEAGUE = """(l) => {
    const c = window.TradeValueCurveControls;
    c.setScoring(l.scoring, false); c.setTeams(l.teams, false);
    Object.entries(l.roster || {}).forEach(([k, v]) => c.setRosterSpot(k, v, false));
    const w = l.weeks || {};
    if (w.regend !== undefined || w.playoffs) {
        c.setLeagueWeeks({regularSeasonEnd: w.regend ?? 14, playoffWeeks: w.playoffs || [15, 17]}, false);
    }
    if (w.optimize) c.setOptimizeFor(w.optimize, false);
    if (w.week !== undefined) c.setContentWeek(w.week, false);
    if (l.inj) c.setInjuryHistory(l.inj, false);
    if (l.conf) c.setProjectionConfidence(l.conf, false);
    if (l.bso !== undefined) c.setBenchShareOverride(l.bso, false);
    if (l.shares) c.setPositionWeights(l.shares, false);
    const values = {};
    Object.entries(window.TradeValueCurveHarness.pipeline().rows).forEach(([pk, row]) => {
        const v = row.ddfByVersion?.blended?.value;
        if (typeof v === 'number' && Number.isFinite(v)) values[pk] = v;
    });
    return values;
}"""



@functools.cache
def pinned_files(transform=without_holds) -> dict[str, Path]:
    """JEG-1882: {published path: local file} for the source detail with `transform`'s holds (tests/_holds.py; by
    default none held) and, when a source lags, the history index with every source on the newest served week
    (tests/_served_weeks.py), written once per run. The page is served the same documents (served_overrides) and the
    edge runner reads them (edge_args), so neither side prices the day's holds or a week transition: a held or lagging
    FantasyCalc or USA Today must not change which sources the parity compares (2026-12-06: FantasyCalc on a red
    fidelity hold turned this test red). No source is held because test_week_parity's staged transition may push any
    source back a week (CBS included), and a held source is never listed as missing."""
    out = Path(tempfile.mkdtemp(prefix="edge-parity-pinned-"))
    atexit.register(shutil.rmtree, out, True)
    files = {}
    documents = pinned_documents(ROOT / "dist", transform)
    if recorded(ROOT / "dist"):   # two comparable weeks for the parity of the prior week (JEG-2109)
        index = json.loads(documents.get(INDEX) or (ROOT / "dist" / INDEX).read_text(encoding="utf-8"))
        del index["window_changes"]
        documents = {**documents, INDEX: json.dumps(index)}
    for path, text in documents.items():
        files[path] = out / Path(path).name
        files[path].write_text(text, encoding="utf-8")
    return files


def served_overrides(transform=without_holds) -> dict[str, bytes]:
    """The pinned documents as a tests._dist_server.serve() override, for the page side."""
    return {path: file.read_bytes() for path, file in pinned_files(transform).items()}


def edge_args(transform=without_holds, history_index=True) -> list[str]:
    """The edge runner's arguments for the same pinned documents (history_index=False: the caller passes its own)."""
    files = pinned_files(transform)
    args = ["--comparison", str(files[DETAIL])]
    if history_index and INDEX in files:
        args += ["--history-index", str(files[INDEX])]
    return args


def run_edge(extra, override_bench=None):
    """The edge function's pipeline in Node.js, {pk: blended_value}, on the pinned documents."""
    args = NODE + extra + ["--dist", str(ROOT / "dist")] + edge_args(history_index="--history-index" not in extra)
    if override_bench is not None:
        args += ["--bench", str(override_bench)]
    # JEG-982: both sides read the clock in the served data's own content week. On the real clock, from
    # the Tuesday flip until the new week's charts land, every chart is "not yet published" and both
    # sides price nothing (the test then fails on "0 not greater than 50").
    env = {**os.environ, "TRADE_VALUE_TODAY": _fixture_today()}
    result = subprocess.run(args, capture_output=True, text=True, timeout=60, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"Edge pipeline runner failed: {result.stderr}")
    return json.loads(result.stdout)


def run_edge_pipeline(setting, override_bench=None):
    scoring, teams, sf = setting
    return run_edge(["--scoring", scoring, "--teams", str(teams), "--superflex", str(sf)], override_bench)


def run_edge_league(league, override_bench=None):
    return run_edge(["--league", json.dumps(league)], override_bench)


LEGACY_APPLY = """([scoring, teams, sf]) => {
    const c = window.TradeValueCurveControls;
    c.setScoring(scoring); c.setTeams(teams); c.setRosterSpot('SUPERFLEX', sf);
    const values = {};
    Object.entries(window.TradeValueCurveHarness.pipeline().rows).forEach(([pk, row]) => {
        const v = row.ddfByVersion?.blended?.value;
        if (typeof v === 'number' && Number.isFinite(v)) values[pk] = v;
    });
    return values;
}"""


# JEG-1179: the page's week view (getWeekState) and DDF Value after setWeek (null = the default week).
PAGE_WEEK = """(week) => {
    const c = window.TradeValueCurveControls;
    if (week !== null) c.setWeek(week, false);
    const values = {};
    Object.entries(window.TradeValueCurveHarness.pipeline().rows).forEach(([pk, row]) => {
        const v = row.ddfByVersion?.blended?.value;
        if (typeof v === 'number' && Number.isFinite(v)) values[pk] = v;
    });
    return {values, state: c.getWeekState()};
}"""

WEEK_SOURCES = ["espn", "cbsros", "razzball", "fantasycalc", "usatoday", "fantasypros", "cbs"]


def transition_index(lagging_count):
    """The served history index with `lagging_count` sources pushed back one week behind the newest
    served week N: a week transition on the build's own saved weeks. Only sources served from their
    week's own snapshot move (a kept "superseded" version is tied to its week)."""
    # JEG-1882: staged on the pinned index (every source on the newest week), so the day's own lag can't change it.
    index_path = pinned_files().get(INDEX, ROOT / "dist" / INDEX)
    index = json.loads(index_path.read_text(encoding="utf-8"))
    out = copy.deepcopy(index)
    served = out.get("served") or {}
    weeks = [served[k]["week"] for k in WEEK_SOURCES if isinstance((served.get(k) or {}).get("week"), int)]
    newest = max(weeks)
    movable = [k for k in WEEK_SOURCES if (served.get(k) or {}).get("week") == newest
               and served[k].get("version") != "superseded"]
    if len(movable) < lagging_count or str(newest - 2) not in (out.get("weeks") or {}):
        raise unittest.SkipTest(f"the build's history cannot stage a transition from week {newest}")
    lagging = movable[-lagging_count:]
    for k in lagging:
        served[k] = {**served[k], "week": newest - 1}
    return out, newest, lagging


# JEG-1225: the page's DDF Value per pipeline row after setBasis and setValueOverrides (what the Overrides tab calls
# when a link is applied). The rows carry the override; the pipeline rows say which players the engine prices.
PAGE_VALUE_CONTEXT = """([scoring, basis, overrides]) => {
    const c = window.TradeValueCurveControls;
    c.setScoring(scoring, false); c.setTeams(12, false);
    c.setBasis(basis, false);
    c.setValueOverrides(overrides);
    const priced = window.TradeValueCurveHarness.pipeline().rows;
    const values = {};
    c.getAllRows().forEach(row => {
        const v = row.values && row.values.ddf_value;
        if (String(row.player_key) in priced && typeof v === 'number' && Number.isFinite(v)) values[row.player_key] = v;
    });
    return values;
}"""


def value_context_cases(top):
    """(basis= text, ov= text, the page's basis record, the page's overrides) for the parity cases.

    JEG-1586: override keys are strings; Playwright 1.58 rejects the integer keys older versions coerced."""
    a, b, c = top
    blend = {"mode": "blend", "sources": ["espn", "razzball"], "weights": {"espn": 60, "razzball": 40}}
    return [
        ("fantasycalc", None, {"mode": "single", "source": "fantasycalc"}, {}),
        ("blend:espn.60_razzball.40", f"{a}:58,{b}:+5,{c}:-3", blend,
         {str(a): 58, str(b): {"type": "adjustment", "delta": 5}, str(c): {"type": "adjustment", "delta": -3}}),
        (None, f"{a}:58,{b}:+5", None, {str(a): 58, str(b): {"type": "adjustment", "delta": 5}}),
    ]


def mismatches(engine, edge):
    """(pk, page, edge) where the page's value is more than 0.01 from the edge's (absent = 0)."""
    return [(pk, ev, edge.get(str(pk))) for pk, ev in engine.items()
            if abs(ev - (edge.get(str(pk)) or 0.0)) > 0.01]


class EndpointParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _render_env.ensure_built()
        if not _dist_server.engine_built():
            raise _render_env.unavailable("build/engine not built (run make sync)")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise _render_env.unavailable(f"Playwright is not available: {exc}") from exc
        cls._pw = sync_playwright().start()
        exe = _dist_server.chromium_executable(cls._pw)
        if not exe:
            cls._pw.stop()
            raise _render_env.unavailable("no Chromium available")
        cls._serve = _dist_server.serve(overrides=served_overrides())
        base = cls._serve.__enter__()
        cls._browser = cls._pw.chromium.launch(
            executable_path=exe, args=_render_env.HERMETIC_ARGS)
        cls._base = base

    @classmethod
    def tearDownClass(cls):
        cls._browser.close()
        cls._serve.__exit__(None, None, None)
        cls._pw.stop()

    def page_values(self, script, arg, base=None):
        """A fresh engine page (every run starts from the default league), then `script(arg)`."""
        page = self._browser.new_page()
        try:
            page.add_init_script(_render_env.pin_data_week_script())
            page.goto(f"{base or self._base}/{_dist_server.ENGINE_URL}")
            page.wait_for_function(
                "() => window.TradeValueCurveControls && window.TradeValueCurveControls.isReady()",
                timeout=120000,
            )
            return page.evaluate(script, arg)
        finally:
            page.close()

    def test_parity(self):
        """Edge function pipeline values must match the headless engine page."""
        for setting in SETTINGS:
            with self.subTest(setting=setting):
                engine = self.page_values(LEGACY_APPLY, list(setting))
                edge = run_edge_pipeline(setting)
                self.assertGreater(len(engine), 50)
                self.assertGreater(len(edge), 50)
                bad = mismatches(engine, edge)
                self.assertFalse(bad, f"{len(bad)} mismatches (page, edge): {bad[:10]}")

    def test_custom_league_parity(self):
        """JEG-1031: a custom league prices the same on the endpoint as on the page."""
        for name, league in sorted(CUSTOM_LEAGUES.items()):
            with self.subTest(league=name):
                engine = self.page_values(PAGE_APPLY_LEAGUE, league)
                edge = run_edge_league(league)
                self.assertGreater(len(engine), 50)
                bad = mismatches(engine, edge)
                self.assertFalse(bad, f"{len(bad)} mismatches (page, edge): {bad[:10]}")

    def test_week_parity(self):
        """JEG-1179: on a week transition the endpoint prices the page's default week and each week asked
        for exactly as the page does: same week, weeks, sources, missing_sources and DDF Values."""
        for lagging_count in (3, 4):
            index, newest, lagging = transition_index(lagging_count)
            body = json.dumps(index).encode()
            with tempfile.TemporaryDirectory() as tmp, \
                    _dist_server.serve(overrides={**served_overrides(), INDEX: body}) as base:
                index_path = Path(tmp) / "index.json"
                index_path.write_bytes(body)
                for week in (None, newest, newest - 1):
                    with self.subTest(lagging=lagging, week=week):
                        page = self.page_values(PAGE_WEEK, week, base=base)
                        state = page["state"]
                        self.assertIsNotNone(state, "the page has a week view")
                        self.assertEqual(state["weeks"], [newest, newest - 1])
                        extra = ["--scoring", "ppr", "--teams", "12", "--history-index", str(index_path),
                                 "--with-week", "1"] + ([] if week is None else ["--week", str(week)])
                        edge = run_edge(extra)
                        got = edge["week"]
                        view = state["views"][str(state["week"])]
                        self.assertEqual(
                            (got["week"], got["default_week"], got["weeks"], got["sources"], got["missing_sources"]),
                            (state["week"], state["default_week"], state["weeks"], view["sources"],
                             view["missing_sources"]))
                        if state["week"] == newest:
                            for k in lagging:
                                self.assertIn(k, got["missing_sources"], f"{k} lags: missing, not carried forward")
                        self.assertGreater(len(page["values"]), 50)
                        bad = mismatches(page["values"], edge["values"])
                        self.assertFalse(bad, f"{len(bad)} mismatches (page, edge): {bad[:10]}")

    def test_value_context_parity(self):
        """JEG-1225: under a link's basis and overrides the endpoint prices every player as the page does, in all
        three scorings, and the context moves DDF Value (so a context the endpoint ignored would fail)."""
        base = run_edge_pipeline(("ppr", 12, 0))
        top = [int(pk) for pk, _ in sorted(base.items(), key=lambda kv: -kv[1])[:3]]
        for scoring in ("standard", "half_ppr", "ppr"):
            ours = run_edge_pipeline((scoring, 12, 0))
            for basis, ov, record, overrides in value_context_cases(top):
                with self.subTest(scoring=scoring, basis=basis, ov=ov):
                    page = self.page_values(PAGE_VALUE_CONTEXT, [scoring, record, overrides])
                    extra = ["--scoring", scoring, "--teams", "12", "--superflex", "0"]
                    extra += (["--basis", basis] if basis else []) + (["--ov", ov] if ov else [])
                    edge = run_edge(extra)
                    self.assertGreater(len(page), 50)
                    bad = mismatches(page, edge)
                    self.assertFalse(bad, f"{len(bad)} mismatches (page, edge): {bad[:10]}")
                    self.assertTrue(any(abs(v - ours.get(pk, 0.0)) > 0.1 for pk, v in edge.items()),
                                    "the value context did not change any values")
                    if ov:
                        self.assertAlmostEqual(edge[str(top[0])], 58, places=6)
                        self.assertAlmostEqual(page[str(top[0])], 58, places=6)

    def test_negative_wrong_bench(self):
        """A wrong bench_per_team must produce different values, proving the test catches bugs."""
        setting = ("ppr", 12, 0)
        correct = run_edge_pipeline(setting)
        wrong = run_edge_pipeline(setting, override_bench=99)
        self.assertTrue(
            any(pk in wrong and abs(v - wrong[pk]) > 0.1 for pk, v in correct.items()),
            "Wrong bench_per_team=99 did not change any values.")

    def test_negative_custom_league_field_changes_values(self):
        """Each custom field moves the values, so a wrongly mapped field would fail the parity above."""
        league = CUSTOM_LEAGUES["all_fields"]
        base = run_edge_league(league)
        variants = {
            "wr": {**league, "roster": {**league["roster"], "WR": 2}},
            "shares": {**league, "shares": {"QB": 0.25, "RB": 0.25, "WR": 0.25, "TE": 0.25}},
            "bso": {**league, "bso": 0.1},
            "inj": {**league, "inj": "recent"},
            "conf": {**league, "conf": 1},
            "weeks": {**league, "weeks": {**league["weeks"], "regend": 12, "playoffs": [13, 16]}},
            "optimize": {**league, "weeks": {**league["weeks"], "optimize": "season"}},
        }
        for name, variant in variants.items():
            with self.subTest(field=name):
                other = run_edge_league(variant)
                self.assertTrue(any(abs(base[pk] - other.get(pk, 0.0)) > 0.1 for pk in base),
                                f"changing {name} did not change any values")


if __name__ == "__main__":
    unittest.main()
