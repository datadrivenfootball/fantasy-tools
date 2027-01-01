"""JEG-2098: a low Razzball number is held against ESPN's published rate (Jeremy, 2026-12-29: "A: ESPN's published
rate"), not ESPN per game played through Week 18 (his 2026-10-16 choice, JEG-702).

The real bake runs on seven players whose two ESPN rates give different answers. The Razzball leg and the fidelity
pulse must then hold exactly the players the bake holds (JEG-611), also when there is nothing to compare with.
The hold is off as shipped (JEG-2190, tests/test_jeg2190_razzball_always_counts.py); here it runs with its old ratio.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "pipelines"), str(REPO / "pipelines" / "lib"), str(REPO / "tests")]

import bake_players  # noqa: E402
import build_espn_section_from_ddf_leg as section  # noqa: E402
import build_razzball_ddf_leg as leg  # noqa: E402
import fidelity_pulse  # noqa: E402
from _razzball_hold import hold_on  # noqa: E402
from test_jeg1830_source_basis import SCORINGS, bake_rows  # noqa: E402

PULSE = fidelity_pulse.projection_module("razzball")


def player(name, espn, espn_18, cbs, razzball):
    """espn, espn_18, cbs: (points, receptions, games he is projected in). The team plays 11 games through Week 17 and
    12 through Week 18; ESPN's published rate is over the 11, CBS's over the 12."""
    return {"name": name, "espn": espn, "espn_18": espn_18, "cbs": cbs, "razzball": (razzball,) * 3}


NONE = (0.0, 0, 0)
RELEASED, NEWLY_HELD, HELD, WEEK_18_ONLY, NOTHING, CBS_ONLY, FLOOR = range(1, 8)
PLAYERS = {
    # ESPN 88 / 11 = 8 published, 100 / 5 = 20 per game played; CBS 5. The line is 3.9, and was 7.5.
    RELEASED: player("Misses Games", (88.0, 0, 4), (100.0, 0, 5), (60.0, 0, 6), 5.0),
    HELD: player("Low Either Way", (88.0, 0, 4), (100.0, 0, 5), (60.0, 0, 6), 3.0),
    # ESPN 10 published, 111 / 12 = 9.25 with a poor Week 18. The line is 6, and was 5.55.
    NEWLY_HELD: player("Poor Week 18", (110.0, 0, 11), (111.0, 0, 12), None, 5.8),
    # ESPN publishes no rate for the next three. The first was compared with his Week 18 alone (20).
    WEEK_18_ONLY: player("Back In Week 18", NONE, (20.0, 0, 1), None, 5.0),
    NOTHING: player("No Other Number", NONE, NONE, None, 5.0),
    CBS_ONLY: player("Only On CBS", NONE, NONE, (120.0, 0, 12), 5.0),
    # The mean, 2.9, is under the 3-point floor.
    FLOOR: player("Fringe", (31.9, 0, 11), (31.9, 0, 11), None, 0.1),
}
WANT = {HELD, NEWLY_HELD, CBS_ONLY}


def razzball_row(key):
    rate = PLAYERS[key]["razzball"][0]
    return {"player_key": key, "player_name": PLAYERS[key]["name"], "player_norm": PLAYERS[key]["name"].lower(),
            "pos": "WR", "team": "BUF",
            **dict.fromkeys([*leg.SCORING_PG.values(), *PULSE.GUARD_SCORINGS.values()], rate)}


class HoldReadsThePublishedRate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(hold_on())
        cls.rows = bake_rows(PLAYERS)

    def reason(self, key, espn):
        rates = dict(zip(SCORINGS, PLAYERS[key]["razzball"]))
        return bake_players.razzball_outlier_reason(rates, espn, self.rows[key].get("cbsros_ppg"))

    def test_the_two_espn_rates_differ_here(self):
        """Without this the tests below would pass on either rate."""
        played = {k: dict.fromkeys(SCORINGS, PLAYERS[k]["espn_18"][0] / PLAYERS[k]["espn_18"][2])
                  for k in (RELEASED, NEWLY_HELD, WEEK_18_ONLY)}
        self.assertEqual({RELEASED: 8.0, NEWLY_HELD: 10.0}, {k: self.rows[k]["espn_ppg"]["ppr"] for k in (RELEASED, NEWLY_HELD)})
        self.assertEqual({RELEASED: True, NEWLY_HELD: False, WEEK_18_ONLY: True},
                         {k: bool(self.reason(k, espn)) for k, espn in played.items()})

    def test_the_bake_holds_against_the_published_rate(self):
        self.assertEqual(WANT, {k for k in PLAYERS if self.rows[k].get("rz_held")})
        self.assertIn("46% of the ESPN/CBS mean 6.5", self.rows[HELD]["rz_held"])
        self.assertIn("58% of the ESPN/CBS mean 10.0", self.rows[NEWLY_HELD]["rz_held"])
        self.assertIn("50% of the ESPN/CBS mean 10.0", self.rows[CBS_ONLY]["rz_held"])   # ESPN is no 0 in the mean

    def test_held_is_dropped_and_the_rest_keep_their_own_number(self):
        for k in PLAYERS:
            own = None if k in WANT else dict(zip(SCORINGS, PLAYERS[k]["razzball"]))
            self.assertEqual(own, self.rows[k].get("rz_ppg"), PLAYERS[k]["name"])

    def test_the_leg_and_the_pulse_give_the_bakes_reasons(self):
        want = {k: self.rows[k]["rz_held"] for k in WANT}
        stored = [razzball_row(k) for k in PLAYERS]
        self.assertEqual(want, {r["player_key"]: why for r in stored
                                if (why := leg.hold_reason(r, self.rows[r["player_key"]]))})
        self.assertEqual(want, PULSE.chart_drops(stored, refs=self.rows))

    def test_the_leg_prices_everyone_the_bake_does_not_hold(self):
        with tempfile.TemporaryDirectory() as d:
            files = {"snapshot": {"vintage_date": "2026-10-14", "rows": [razzball_row(k) for k in PLAYERS], "row_count": len(PLAYERS)},
                     "fixture": {"player_keys": {p["name"].lower(): k for k, p in PLAYERS.items()}},
                     "players": {"players": list(self.rows.values())}}
            paths = {}
            for name, doc in files.items():
                paths[name] = Path(d) / f"{name}.json"
                paths[name].write_text(json.dumps(doc), encoding="utf-8")
            resolved, review, _, _ = leg.load_razzball_lists(paths["snapshot"], "ppr", paths["fixture"], paths["players"])
        self.assertEqual(WANT, {r["player_key"] for r in review if r["reason"] == "rz_held"})
        self.assertEqual(set(PLAYERS) - WANT, {r["player_key"] for r in resolved["WR"]})

    def test_nothing_to_compare_with_is_never_a_hold(self):
        """Irving and Osborn on 2026-12-29: Razzball has a number, ESPN and CBS have none."""
        row = self.rows[NOTHING]
        self.assertEqual((None, None), (row.get("espn_ppg"), row.get("cbsros_ppg")))
        for ref in (row, {}, {"espn_ppg": None, "cbsros_ppg": None}, {"espn_ppg": dict.fromkeys(SCORINGS, 0.0)}):
            self.assertIsNone(self.reason(NOTHING, bake_players.hold_espn_ppg(ref)))
            self.assertIsNone(leg.hold_reason(razzball_row(NOTHING), ref))
            self.assertEqual({}, PULSE.chart_drops([razzball_row(NOTHING)], refs={NOTHING: ref}))

    def test_a_row_baked_before_the_change_is_read_with_its_own_rate(self):
        """Until the first rebuild, the leg and the pulse must agree with the players.json they read."""
        before = {**self.rows[RELEASED], "espn_hold_ppg": dict.fromkeys(SCORINGS, 20.0)}
        self.assertNotIn("espn_hold_ppg", self.rows[RELEASED])
        self.assertIn("40% of the ESPN/CBS mean 12.5", leg.hold_reason(razzball_row(RELEASED), before))
        self.assertEqual({RELEASED}, set(PULSE.chart_drops([razzball_row(RELEASED)], refs={RELEASED: before})))


class FirstRebuilds(unittest.TestCase):
    """The hourly rebuild runs without a bake, so a chart can be built by the new code from a players.json of the old
    one. The bake then lands on main before the next chart, and the pulse compares the two."""

    DAY = "2026-10-14"
    WORD = {"standard": "standard", "half_ppr": "half", "ppr": "full"}

    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(hold_on())
        rows = bake_rows(PLAYERS)
        cls.baked = {k: rows[k] for k in PLAYERS}
        cls.old = {}
        for k, row in cls.baked.items():
            points, _, games = PLAYERS[k]["espn_18"]
            cls.old[k] = {**row, "espn_hold_ppg": dict.fromkeys(SCORINGS, points / games)} if games else row
        cls.slug = {k: p["name"].lower() for k, p in PLAYERS.items()}

    def chart(self, rows):
        """The ESPN section by its own builder, and Razzball's as its leg fills it. The chart before it carried a
        hold_native."""
        combos = {f"{word}_{t}": {"hold_native": {"stale": 1.0}} for word in self.WORD.values() for t in section.TEAM_COUNTS}
        natives = lambda field: {f"{w}_12": {"native": {self.slug[k]: r[field][s] for k, r in rows.items() if r.get(field)}}
                                 for s, w in self.WORD.items()}
        held = {k for k, r in rows.items() if leg.hold_reason(razzball_row(k), r)}
        razzball = {f"{w}_12": {"native": {self.slug[k]: PLAYERS[k]["razzball"][0] for k in PLAYERS if k not in held}}
                    for w in self.WORD.values()}
        doc = {"player_keys": {s: k for k, s in self.slug.items()},
               "sources": {"espn": {"combos": combos}, "cbsros": {"combos": natives("cbsros_ppg")},
                           "razzball": {"vintage": self.DAY, "combos": razzball}}}
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for s in SCORINGS:
                (d / s).mkdir()
                (d / s / "ddf_leg.json").write_text(json.dumps({
                    "bake_id": f"ddf-20261014-espn-{s}-12t-0p15", "generated_at": f"{self.DAY}T12:00:00Z",
                    "inputs": {"espn_snapshot_date": self.DAY, "espn_csv_sha256": "a" * 64},
                    "values": [{"player_key": k, "value": 1.0, "ppg": r["espn_ppg"][s]}
                               for k, r in rows.items() if r.get("espn_ppg")]}), encoding="utf-8")
            (d / "chart.json").write_text(json.dumps(doc), encoding="utf-8")
            (d / "players.json").write_text(json.dumps({"players": list(rows.values())}), encoding="utf-8")
            argv = ["section", "--fixture", str(d / "chart.json"), "--players", str(d / "players.json")]
            with mock.patch.object(section, "LEG_DIR", d), mock.patch.object(sys, "argv", argv), \
                    mock.patch("builtins.print"):
                section.main()
            return json.loads((d / "chart.json").read_text(encoding="utf-8")), held

    def pulse(self, chart, main_rows):
        class Ident:
            reg = None

            def __getattr__(self, _attr):
                return lambda *a, **k: None
        rows = [{**razzball_row(k), "pulled_at": f"{self.DAY}T07:00:00Z"} for k in PLAYERS]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "players.json"
            path.write_text(json.dumps({"players": list(main_rows.values())}), encoding="utf-8")
            with mock.patch.object(fidelity_pulse, "PLAYERS_FIXTURE", path):
                return fidelity_pulse.stage_projection_chart(
                    "razzball", PULSE, chart, None, None, Ident(), fidelity_pulse.parse_ts(f"{self.DAY}T13:40:00Z"),
                    self.DAY, rows, verified_keys=set(PLAYERS))[0]

    def with_hold_native(self, chart):
        return {name for name, c in chart["sources"]["espn"]["combos"].items() if "hold_native" in c}

    def test_new_code_on_an_old_players_json_is_never_red(self):
        chart, held = self.chart(self.old)
        self.assertEqual({RELEASED, HELD, WEEK_18_ONLY, CBS_ONLY}, held)
        self.assertEqual("green", self.pulse(chart, self.old)["status"])
        after_the_bake = self.pulse(chart, self.baked)
        self.assertEqual("amber", after_the_bake["status"], after_the_bake["summary"])
        self.assertEqual(({RELEASED, WEEK_18_ONLY}, {NEWLY_HELD}),
                         (set(after_the_bake["guard_lag"]["lifted"]), set(after_the_bake["guard_lag"]["newly_held"])))
        self.assertEqual({f"{w}_12" for w in self.WORD.values()}, self.with_hold_native(chart))

    def test_after_the_bake_the_reference_is_gone(self):
        chart, held = self.chart(self.baked)
        self.assertEqual(WANT, held)
        self.assertEqual(set(), self.with_hold_native(chart))
        self.assertEqual("green", self.pulse(chart, self.baked)["status"])


if __name__ == "__main__":
    unittest.main()
