"""JEG-1781: a chart ahead of the week view is priced on its saved view-week
superflex / 2-QB list (Jeremy, 2026-12-01: "Save superflex lists
(Recommended)"; engine half 2026-12-17: "Opus does the engine
(Recommended)").

On a Tuesday FantasyCalc serves Week N+1 while the view is on Week N, so it is
priced on its saved copy of Week N (JEG-1177). Saved weeks used to keep only
the 1-QB list, so a superflex or 2-QB setting priced FantasyCalc on 1-QB
values. History weeks now also save `natives_sf` (PR #2522); at a setting that
uses superflex values (uses_superflex_values / usesSuperflexValues) it
overlays the saved 1-QB list exactly as `native_superflex` does in the current
week. The prior week (VP-8) stays on the 1-QB list (spec ruling 2026-10-09).

The three engines are checked on the same mixed-week state
(tests/_mixed_week_sf.py): the Python reference (value_reference.Setting), the
get-values edge function (pipeline.ts through tests/_edge_pipeline_runner.cjs)
and the page (curve-widget.js, value_check's headless run, with the value_check
compare against the reference as the parity check). Each check fails on the
engine before this change (the ahead chart's QBs keep their 1-QB values).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "pipelines")]

import value_reference as R  # noqa: E402
from tests import _render_env  # noqa: E402
from tests._mixed_week_sf import DETAIL, INDEX, PremiseUnavailable, ahead_documents, write_history  # noqa: E402

DIST = ROOT / "dist"
AHEAD = "fantasycalc"
EDGE_RUNNER = ROOT / "tests" / "_edge_pipeline_runner.cjs"
NODE = ["node", "--experimental-strip-types", "--no-warnings", str(EDGE_RUNNER)]
_SCENARIO = {}


def setUpModule():
    _render_env.ensure_built()


def scenario():
    if not _SCENARIO:
        try:
            _SCENARIO.update(ahead_documents(DIST, AHEAD))
        except PremiseUnavailable as exc:
            raise unittest.SkipTest(f"mixed week not formable from the built data: {exc}") from exc
    return _SCENARIO


def today_for(docs) -> date:
    from tests.test_week_history import _fixture_today
    return date.fromisoformat(_fixture_today(json.loads(docs[DETAIL])))


def saved_entry(docs, week):
    return json.loads(docs[f"assets/history/week-{week}.json"])["sources"][AHEAD]


def expected(entry, scoring, known, superflex):
    """The ahead chart's natives the spec prices: the saved 1-QB list, with
    the saved superflex list overlaid (every player it lists) when the
    setting uses superflex values."""
    out = {int(k): float(v) for k, v in entry["natives"][scoring].items() if int(k) in known}
    if superflex and out:
        out.update({int(k): float(v) for k, v in (entry.get("natives_sf") or {}).get(scoring, {}).items()
                    if int(k) in known})
    return out


class SnapshotNativesTest(unittest.TestCase):
    """value_reference.snapshot_natives on a hand-made entry."""

    class Inp:
        players = {1: {}, 2: {}, 3: {}}

    ENTRY = {"natives": {"ppr": {"1": 10.0, "2": 5.0}},
             "natives_sf": {"ppr": {"1": 30.0, "3": 2.0, "99": 7.0}}}

    def test_overlay_only_when_the_setting_uses_superflex_values(self):
        self.assertEqual(R.snapshot_natives(self.Inp, AHEAD, self.ENTRY, "ppr"), {1: 10.0, 2: 5.0})
        self.assertEqual(R.snapshot_natives(self.Inp, AHEAD, self.ENTRY, "ppr", True), {1: 30.0, 2: 5.0, 3: 2.0})

    def test_no_saved_superflex_list_keeps_the_1qb_list(self):
        entry = {"natives": self.ENTRY["natives"]}
        self.assertEqual(R.snapshot_natives(self.Inp, AHEAD, entry, "ppr", True), {1: 10.0, 2: 5.0})
        self.assertEqual(R.snapshot_natives(self.Inp, AHEAD, {"natives_sf": self.ENTRY["natives_sf"]}, "ppr", True),
                         {}, "an overlay alone is not a list (as Setting.natives)")


class ReferenceViewWeekTest(unittest.TestCase):
    """The Python reference on the mixed week."""

    @classmethod
    def setUpClass(cls):
        sc = scenario()
        cls.week, cls.docs = sc["week"], sc["docs"]
        cls._tmp = tempfile.TemporaryDirectory()
        cls.hist, cls.fixture = write_history(DIST, cls.docs, Path(cls._tmp.name))
        cls.inp = R.Inputs.load(cls.fixture, today=today_for(cls.docs))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def setting(self, scoring="ppr", superflex=0, qb=1, hist=None):
        return R.Setting(self.inp, scoring, 12, superflex=superflex, qb=qb, hist=R.History(hist or self.hist))

    def test_premise_the_chart_is_ahead_of_the_view(self):
        view = self.setting(superflex=1).week_view()
        self.assertEqual(view["week"], self.week)
        self.assertGreater(view["served_weeks"][AHEAD], self.week)
        self.assertIn(AHEAD, view["saved"])

    def test_superflex_and_2qb_price_on_the_saved_superflex_list(self):
        entry = saved_entry(self.docs, self.week)
        for scoring in entry["natives_sf"]:
            for superflex, qb in ((1, 1), (0, 2)):
                with self.subTest(scoring=scoring, superflex=superflex, qb=qb):
                    got = self.setting(scoring, superflex, qb).state()["current"][AHEAD]
                    want = expected(entry, scoring, self.inp.players, True)
                    self.assertEqual(got, want)
                    self.assertNotEqual(got, expected(entry, scoring, self.inp.players, False))

    def test_1qb_setting_keeps_the_saved_1qb_list(self):
        entry = saved_entry(self.docs, self.week)
        got = self.setting("ppr").state()["current"][AHEAD]
        self.assertEqual(got, expected(entry, "ppr", self.inp.players, False))

    def test_prior_week_stays_on_the_1qb_list(self):
        prior = saved_entry(self.docs, self.week - 1)
        self.assertIn("natives_sf", prior)
        got = self.setting("ppr", superflex=1).state()["prior"][AHEAD]
        self.assertEqual(got, expected(prior, "ppr", self.inp.players, False))

    def test_entry_saved_without_a_superflex_list_keeps_the_1qb_list(self):
        path = self.hist / f"week-{self.week}.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["sources"][AHEAD].pop("natives_sf")
        with tempfile.TemporaryDirectory() as tmp:
            import shutil
            hist = Path(tmp) / "history"
            shutil.copytree(self.hist, hist)
            (hist / path.name).write_text(json.dumps(doc), encoding="utf-8")
            got = self.setting("ppr", superflex=1, hist=hist).state()["current"][AHEAD]
        self.assertEqual(got, expected(doc["sources"][AHEAD], "ppr", self.inp.players, False))


class EdgeViewWeekTest(unittest.TestCase):
    """The get-values edge function (pipeline.ts) on the mixed week."""

    @classmethod
    def setUpClass(cls):
        sc = scenario()
        cls.week, cls.docs = sc["week"], sc["docs"]
        cls._tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls._tmp.name)
        cls.hist, cls.fixture = write_history(DIST, cls.docs, tmp)
        # The runner's players: the players-data island of dist/index.html.
        import re
        html = (DIST / "index.html").read_text(encoding="utf-8")
        island = re.search(r'id="players-data"[^>]*>([\s\S]*?)</script>', html).group(1)
        cls.known = {int(p["player_key"]) for p in json.loads(island)["players"]}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def natives(self, superflex=0):
        args = NODE + ["--scoring", "ppr", "--teams", "12", "--superflex", str(superflex), "--dist", str(DIST),
                       "--history-index", str(self.hist / "index.json"), "--history-dir", str(self.hist),
                       "--comparison", str(self.fixture), "--dump-natives", AHEAD]
        env = {**os.environ, "TRADE_VALUE_TODAY": today_for(self.docs).isoformat()}
        proc = subprocess.run(args, capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
        return {int(k): float(v) for k, v in (json.loads(proc.stdout) or {}).items()}

    def test_superflex_prices_on_the_saved_superflex_list(self):
        entry = saved_entry(self.docs, self.week)
        self.assertEqual(self.natives(1), expected(entry, "ppr", self.known, True))

    def test_1qb_keeps_the_saved_1qb_list(self):
        entry = saved_entry(self.docs, self.week)
        self.assertEqual(self.natives(0), expected(entry, "ppr", self.known, False))


SETTINGS = [{"scoring": "ppr", "teams": 12, "superflex": 1},
            {"scoring": "half_ppr", "teams": 10, "superflex": 1},
            {"scoring": "ppr", "teams": 12, "superflex": 0, "qb": 2},
            {"scoring": "ppr", "teams": 12, "superflex": 0}]


class PageViewWeekParityTest(unittest.TestCase):
    """The page (curve-widget.js) on the mixed week: the ahead chart's Indexed
    values are one factor times the saved superflex-overlay natives (VP-6.4),
    and value_check compare finds no difference from the Python reference."""

    def test_page_prices_the_saved_superflex_list_and_matches_the_reference(self):
        import value_check as vc
        sc = scenario()
        week, docs = sc["week"], sc["docs"]
        today = today_for(docs)
        try:
            engine = vc.run_engine(SETTINGS, today, overrides={k: v.encode("utf-8") for k, v in docs.items()})
        except Exception as exc:  # pragma: no cover - no browser on this machine
            if "playwright" in str(exc).lower() or "executable" in str(exc).lower():
                raise _render_env.unavailable(f"Playwright is not available: {exc}") from exc
            raise
        self.assertEqual(engine["page_errors"], [])
        with tempfile.TemporaryDirectory() as tmp:
            hist, fixture = write_history(DIST, docs, Path(tmp))
            reference = vc.run_reference(SETTINGS, today, fixture=fixture, history=hist)
            inp = R.Inputs.load(fixture, today=today)
        entry = saved_entry(docs, week)
        for s in SETTINGS:
            sid = R.setting_id(s)
            superflex = R.uses_superflex_values({"SUPERFLEX": s["superflex"], "QB": s.get("qb", 1)})
            want = {k: v for k, v in expected(entry, s["scoring"], inp.players, superflex).items() if v > 0}
            rows = engine["settings"][sid]["views"]["indexed"]
            got = {int(k): r[AHEAD] for k, r in rows.items() if r.get(AHEAD) is not None}
            with self.subTest(setting=sid):
                self.assertIn(AHEAD, reference[sid]["composite_inputs"])
                missing = sorted(set(want) - set(got))
                self.assertEqual(missing, [], f"{AHEAD} listed players not priced")
                ratios = [got[k] / v for k, v in want.items()]
                self.assertLess(max(ratios) - min(ratios), 1e-9 * max(ratios),
                                f"{AHEAD} Indexed is not one factor on the saved "
                                f"{'superflex' if superflex else '1-QB'} natives")
        report = vc.compare(engine["settings"], reference)
        bad = {k: a["examples"][:2] for k, a in report["series"].items() if a["mismatches"]}
        self.assertEqual(bad, {})


class SpecSavedNativesTest(unittest.TestCase):
    """pipeline_live.saved_natives on a hand-made saved week."""

    WEEK = 14
    ENTRY = {"complete": True, "week": WEEK,
             "natives": {"ppr": {"1": 10.0, "2": 5.0}},
             "natives_sf": {"ppr": {"1": 30.0, "3": 2.0, "99": 7.0}}}

    def data(self, entry):
        return {"weeks": {self.WEEK: {"week": self.WEEK, "sources": {AHEAD: entry}}},
                "pos_of": {1: "QB", 2: "RB", 3: "QB"}}

    def test_overlay_only_when_asked(self):
        from spec_reference import pipeline_live as pl
        data = self.data(self.ENTRY)
        self.assertEqual(pl.saved_natives(data, AHEAD, "ppr", self.WEEK), {1: 10.0, 2: 5.0})
        self.assertEqual(pl.saved_natives(data, AHEAD, "ppr", self.WEEK, True), {1: 30.0, 2: 5.0, 3: 2.0})

    def test_no_saved_superflex_list_keeps_the_1qb_list(self):
        from spec_reference import pipeline_live as pl
        entry = {k: v for k, v in self.ENTRY.items() if k != "natives_sf"}
        self.assertEqual(pl.saved_natives(self.data(entry), AHEAD, "ppr", self.WEEK, True), {1: 10.0, 2: 5.0})
        entry = {**self.ENTRY, "natives": {"ppr": {"99": 1.0}}}
        self.assertEqual(pl.saved_natives(self.data(entry), AHEAD, "ppr", self.WEEK, True), {},
                         "an overlay alone is not a list (as snapshot_natives)")

    def test_uses_superflex_values_matches_the_engine(self):
        from spec_reference import pipeline_live as pl
        for sf, qb in ((0, 1), (1, 1), (0, 2), (2, 1)):
            setting = pl.vp.Setting(teams=12, slots={**pl.DEFAULT_SLOTS, "QB": qb}, superflex=sf)
            self.assertEqual(pl.uses_superflex_values(setting),
                             R.uses_superflex_values({"SUPERFLEX": sf, "QB": qb}), (sf, qb))


class SpecReferenceViewWeekParityTest(unittest.TestCase):
    """The spec reference (pipeline_live) against the Python reference on the
    mixed week. Before the spec read the saved superflex list (trial merge of
    #2431 + #2522 + #2663 at 320aefb26) PPR/12/SF1 DDF weights differed by up
    to 0.112 here (0.116 in the 2026-12-17 review); SF0 matched."""

    ONLY = ("ppr/12/sf0", "ppr/12/sf1")

    @classmethod
    def setUpClass(cls):
        from spec_reference import pipeline_live as pl
        sc = scenario()
        cls.week, docs = sc["week"], sc["docs"]
        with tempfile.TemporaryDirectory() as tmp:
            hist, fixture = write_history(DIST, docs, Path(tmp))
            cls.spec = pl.build({"history": hist, "fixture": fixture}, only=list(cls.ONLY))["settings"]
            inp = R.Inputs.load(fixture, today=today_for(docs))
            cls.ref = {}
            for sid in cls.ONLY:
                st = R.Setting(inp, "ppr", 12, superflex=int(sid[-1]), hist=R.History(hist))
                cls.ref[sid] = (st.week_view(), st.result())

    def test_ddf_weights_match_at_sf0_and_sf1(self):
        for sid in self.ONLY:
            spec = self.spec[sid]
            view, res = self.ref[sid]
            with self.subTest(setting=sid):
                self.assertEqual((spec["week"]["week"], view["week"]), (self.week, self.week))
                self.assertIn(AHEAD, view["saved"])
                self.assertEqual(sorted(spec["included"]), sorted(res["included"]))
                groups = set(spec["ddf_weights"]) | set(res["ddf_weights"])
                diff = max(abs(spec["ddf_weights"].get(g, 0.0) - res["ddf_weights"].get(g, 0.0)) for g in groups)
                self.assertLess(diff, 1e-12, f"{sid}: max DDF weight difference {diff:.6f}")


if __name__ == "__main__":
    unittest.main()
