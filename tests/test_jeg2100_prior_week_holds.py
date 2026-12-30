"""JEG-2100: the week-over-week DDF Value change compares like with like when a projection leaves a player out.

JEG-2081 counts an unlisted projection as 0 and skips a held one. Saved weeks did not record the holds, so the prior
week skipped a player Razzball does not list while this week counted 0, a fall that was only the rule. Now
build_week_history.py saves Razzball's held players, and a week saved without them counts 0 only for a player who is
unlisted this week too (value-model.js savedProjectionHolds and its two Python twins). This week's DDF Value is
unchanged.

The worked-example fixture is priced as two weeks by value-model.js (through get-values' own priorBlock),
value_reference and spec_reference. No dist, no browser, no sync.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "pipelines"))

import build_week_history as history  # noqa: E402
import value_reference as ref  # noqa: E402
from spec_reference import pipeline_live as live  # noqa: E402
from spec_reference import value_pipeline as sp  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import _node  # noqa: E402

VALUE_MODEL = REPO / "app" / "trade-value-chart" / "assets" / "value-model.js"
ANALYSIS = REPO / "supabase" / "functions" / "get-values" / "analysis.ts"
FIXTURE = REPO / "tests" / "fixtures" / "value_pipeline_worked_example.json"
PLAYER = 202    # ESPN prices him above 0; Razzball lists him unless a case drops him
WEEK = 15
MISSING = object()

JS_RUN = r"""
const fs = require("fs");
const [modelPath, analysisPath] = process.argv.slice(1);
const V = require(modelPath), {priorBlock} = require(analysisPath);
const out = JSON.parse(fs.readFileSync(0, "utf8")).map((c) => {
  const docs = {[c.week - 1]: {week: c.week - 1, sources: c.saved}};
  const bundle = {ValueModel: V, detail: {}, players: c.players, history: {index: {served: {}}, docs}};
  const players = Object.fromEntries(c.players.map((p) => [p.player_key, {pos: p.pos, name: ""}]));
  const input = {setting: c.setting, players, sources: c.sources, included: Object.keys(c.sources), hidden: []};
  const now = V.runValuePipeline(input);
  const block = priorBlock(bundle, input, now, c.week, {}, "ppr");
  const cur = {};
  Object.entries(now.rows).forEach(([k, r]) => { cur[k] = r.ddfByVersion.blended.value; });
  return {basis: now.ddfBasis, reason: block.reason, now: cur, prior: block.series.ddf_value.values};
});
process.stdout.write(JSON.stringify(out));
"""


class PriorWeek(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cls.pos = {int(k): p["pos"] for k, p in cls.fx["players"].items()}
        cls.espn = {int(k): float(v) for k, v in cls.fx["inputs"]["p1"]["values"].items()}
        cls.razz = {int(k): float(v) for k, v in cls.fx["inputs"]["p2"]["values"].items()}
        # name -> (listed then, holds saved then, listed now, held now)
        cls.cases = {
            "unlisted both, saved holds": (False, [], False, []),
            "unlisted both, unknown then": (False, MISSING, False, []),
            "newly unlisted, saved holds": (True, [], False, []),
            "newly unlisted, unknown then": (True, MISSING, False, []),
            "held then, unlisted now, saved holds": (False, [PLAYER], False, []),
            "held then, unlisted now, unknown then": (False, MISSING, False, []),
            "missing then, listed now, unknown then": (False, MISSING, True, []),
            "missing then, listed now, saved unlisted": (False, [], True, []),
            "missing then, held now, unknown then": (False, MISSING, False, [PLAYER]),
            "unlisted both, unknown now": (False, [], False, None),
            "listed both": (True, [], True, []),
        }
        cls.js = dict(zip(cls.cases, cls.run_js([cls.js_case(*c) for c in cls.cases.values()])))

    @classmethod
    def razz_values(cls, listed: bool) -> dict:
        return {k: v for k, v in cls.razz.items() if listed or k != PLAYER}

    @classmethod
    def saved(cls, listed: bool, held) -> dict:
        entry = lambda vals: {"week": WEEK - 1, "complete": True, "ppg": {str(k): [v, v, v] for k, v in vals.items()}}
        out = {"espn": entry(cls.espn), "razzball": entry(cls.razz_values(listed))}
        if held is not MISSING:
            out["razzball"]["held"] = held
        return out

    @classmethod
    def js_case(cls, then, held_then, now, held_now) -> dict:
        return {"week": WEEK, "saved": cls.saved(then, held_then),
                "players": [{"player_key": k, "pos": p} for k, p in cls.pos.items()],
                "setting": {**cls.fx["setting"], "promotion_model": False, "flex_bench_seats": False},
                "sources": {"espn": {"family": "projection", "status": "included", "values": cls.espn, "held": []},
                            "razzball": {"family": "projection", "status": "included",
                                         "values": cls.razz_values(now), "held": held_now}}}

    @staticmethod
    def run_js(cases: list) -> list:
        proc = subprocess.run([_node(), "--experimental-strip-types", "--no-warnings", "-e", JS_RUN, str(VALUE_MODEL),
                               str(ANALYSIS)], input=json.dumps(cases), capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            raise AssertionError(proc.stderr[-2000:])
        return json.loads(proc.stdout)

    def change(self, name: str) -> float:
        got = self.js[name]
        return got["now"][str(PLAYER)] - got["prior"][str(PLAYER)]

    def test_premise(self):
        for name, got in self.js.items():
            self.assertIsNone(got["reason"], name)
            self.assertEqual(got["basis"], "projections", name)
        self.assertGreater(self.js["listed both"]["now"][str(PLAYER)], 0)

    def test_unlisted_in_both_weeks_is_no_move(self):
        for name in ("unlisted both, saved holds", "unlisted both, unknown then", "listed both",
                     "unlisted both, unknown now", "missing then, held now, unknown then"):
            self.assertAlmostEqual(self.change(name), 0.0, places=9, msg=name)

    def test_newly_unlisted_is_a_real_fall(self):
        for name in ("newly unlisted, saved holds", "newly unlisted, unknown then"):
            self.assertLess(self.change(name), -0.1, name)   # his price then is saved either way

    def test_held_then_and_unlisted_now(self):
        # Known: he was skipped then and counts 0 now, a real fall. Unknown: it cannot be told from unlisted, no move.
        self.assertLess(self.change("held then, unlisted now, saved holds"), -0.1)
        self.assertAlmostEqual(self.change("held then, unlisted now, unknown then"), 0.0, places=9)

    def test_missing_then_and_listed_now(self):
        # Unknown: skipped then, so the implied 0 does not add a rise. Known unlisted: 0 then, a real rise.
        known = self.change("missing then, listed now, saved unlisted")
        self.assertGreater(known, self.change("missing then, listed now, unknown then") + 0.1)

    def test_value_reference_and_spec_reference_agree(self):
        s = self.fx["setting"]
        league = ref.League(teams=s["teams"], slots=dict(s["slots"]), flex=s["flex"], superflex=s["superflex"],
                            bench=s["bench_per_team"], bench_share=s["bench_share"],
                            flex_eligible=tuple(s["flex_eligible"]), seat_sigma=s.get("seat_sigma"),
                            pie_basis=s.get("pie_basis") or ref.DEFAULT_PIE_BASIS)
        for name, (then, held_then, now, held_now) in self.cases.items():
            saved = self.saved(then, held_then)
            cur = ref.SourceInput("razzball", "projection", self.razz_values(now),
                                  held=None if held_now is None else frozenset(held_now))
            held = ref.saved_projection_holds("razzball", saved["razzball"].get("held"), cur)
            self.assertEqual(ref.saved_projection_holds("espn", None, None), frozenset())
            sources = {"espn": ref.SourceInput("espn", "projection", dict(self.espn), held=frozenset()),
                       "razzball": ref.SourceInput("razzball", "projection", self.razz_values(then), held=held)}
            rf = ref.run_pipeline(league, sources, self.pos, ["espn", "razzball"], hidden=set(),
                                  promotion_model=False, flex_bench_seats=False)["rows"]
            spec_now = {"values": self.razz_values(now), "held": None if held_now is None else set(held_now)}
            spec_held = live.saved_holds({"prior": {"sources": saved}}, "razzball", spec_now)
            self.assertEqual(live.saved_holds({"prior": {"sources": saved}}, "espn", None), set())
            spec = sp.run_week(sp.Setting.from_fixture(copy.deepcopy(s)), self.pos,
                               {"espn": {"family": sp.PROJECTION, "values": self.espn, "held": set()},
                                "razzball": {"family": sp.PROJECTION, "values": self.razz_values(then), "held": spec_held}},
                               ["espn", "razzball"], hidden=[], promotion_model=False, flex_bench_seats=False)["rows"]
            with self.subTest(name):
                self.assertTrue(self.js[name]["prior"])
                for k, v in self.js[name]["prior"].items():
                    self.assertAlmostEqual(v, rf[int(k)]["ddf"]["blended"]["value"], places=9, msg=k)
                    self.assertAlmostEqual(v, spec[int(k)]["ddf_blended"]["value"], places=9, msg=k)


class HistorySavesHolds(unittest.TestCase):
    QUIET = staticmethod(lambda *_: None)

    def players(self, held: list, counted: bool = True) -> dict:
        rows = [{"player_key": 217, "rz_ppg": {"standard": 10.0, "half_ppr": 11.0, "ppr": 12.0},
                 "espn_ppg": {"standard": 10.0, "half_ppr": 11.0, "ppr": 12.0}}]
        rows += [{"player_key": k, "rz_ppg": None, "rz_held": "razzball ppr is 40% of the mean"} for k in held]
        meta = {"rz_snapshot": "2026-10-02", "espn_snapshot": "2026-10-02"}
        if counted:
            meta["n_rz_held"] = len(held)
        return {"meta": meta, "players": rows}

    def entries(self, *args) -> dict:
        return {e["source"]: e for e in history.projection_entries_from_players(self.players(*args), "test")}

    def test_entry_lists_razzballs_holds(self):
        got = self.entries([20, 3])
        self.assertEqual(got["razzball"]["held"], [3, 20])
        self.assertNotIn("held", got["espn"])
        self.assertEqual(self.entries([])["razzball"]["held"], [])            # a counted 0 is known, not unknown
        self.assertNotIn("held", self.entries([], False)["razzball"])         # an older bake says nothing

    def test_holds_do_not_change_the_fingerprint(self):
        self.assertEqual(history.fingerprint(self.entries([3])["razzball"]),
                         history.fingerprint(self.entries([], False)["razzball"]))

    def test_open_week_takes_new_holds_and_a_frozen_week_does_not(self):
        week = history.week_of_day("2026-10-02")
        merge = lambda docs, content, *a: history.merge(docs, list(self.entries(*a).values()), content, log=self.QUIET)
        docs = merge({}, week, [], False)
        self.assertNotIn("held", docs[week]["sources"]["razzball"])
        docs = merge(docs, week, [3])
        self.assertEqual(docs[week]["sources"]["razzball"]["held"], [3])
        history.validate_week_doc(docs[week], week)
        docs = merge(docs, week, [], False)                                    # an entry that says nothing erases nothing
        self.assertEqual(docs[week]["sources"]["razzball"]["held"], [3])
        docs = merge(docs, week + 1, [])
        self.assertEqual(docs[week]["sources"]["razzball"]["held"], [])        # still open while this was merged
        self.assertTrue(docs[week]["frozen"])
        docs = merge(docs, week + 1, [3])
        self.assertEqual(docs[week]["sources"]["razzball"]["held"], [])

    def test_a_held_player_with_a_value_is_refused(self):
        week = history.week_of_day("2026-10-02")
        docs = history.merge({}, list(self.entries([3]).values()), week, log=self.QUIET)
        docs[week]["sources"]["razzball"]["held"] = [217]
        with self.assertRaises(history.HistoryError):
            history.validate_week_doc(docs[week], week)


class PageWiring(unittest.TestCase):
    def test_the_page_sets_a_saved_weeks_holds_only_when_it_prices_that_week(self):
        widget = (VALUE_MODEL.parent / "curve-widget.js").read_text(encoding="utf-8")
        self.assertEqual(widget.count("ValueModel.savedProjectionHolds("), 1)
        body = widget[widget.index("function weekPipeline(week, keys)"):]
        self.assertIn("ValueModel.savedProjectionHolds(key, got.entry.held,", body[:body.index("\n  }\n")])


if __name__ == "__main__":
    unittest.main()
