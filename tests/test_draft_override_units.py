"""Draft links saved before the $200-per-team pie (JEG-1745) keep their overrides' meaning.

A saved override is a DDF Value. The old total was 28 per starting slot, the new one is $200 per team, so a number
typed before the change is scaled by 200 / (28 x starters) once, when the state loads. States saved since carry
pie: "per_team" and are left alone.
"""
from __future__ import annotations

import unittest

from tests.draft_app_fixture import bundle
from tests.test_draft_core import run

SETUP = """
const slots = sf => ({ QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: sf, K: 1, DST: 1, BN: 6 });
const league = sf => C.normalizeLeague(Object.assign(C.defaultLeague(), { slots: slots(sf) }));
const old = (sf, overrides) => { const s = C.newState(league(sf)); s.overrides = overrides; delete s.pie; return s; };
"""


class OverrideUnits(unittest.TestCase):
    def test_an_old_state_is_scaled_by_its_own_starters(self):
        got = run(SETUP + "return [0, 1].map(sf => C.normalizeState(old(sf, { a: 70, b: 0, c: 200 })).overrides);")
        self.assertEqual(got[0], {"a": 71.4, "b": 0, "c": 200})      # 7 starters: x 200/196, capped at 200
        self.assertEqual(got[1], {"a": 62.5, "b": 0, "c": 178.6})    # 8 starters: x 200/224

    def test_scaled_once_and_new_states_left_alone(self):
        got = run(SETUP + """
          const once = C.normalizeState(old(1, { a: 70 })), back = await C.decodeLink('#s=' + await C.encodeState(once));
          const fresh = C.newState(league(1)); fresh.overrides = { a: 70 };
          return { once, twice: C.normalizeState(once), back, fresh: C.normalizeState(fresh) };""")
        self.assertEqual(got["once"]["overrides"], {"a": 62.5})
        self.assertEqual(got["once"]["pie"], "per_team")
        self.assertEqual(got["twice"], got["once"])
        self.assertEqual(got["back"], got["once"])
        self.assertEqual(got["fresh"]["overrides"], {"a": 70})

    def test_an_old_override_at_the_players_own_value_keeps_the_price(self):
        got = run(SETUP + """
          return [0, 1].map(sf => {
            const L = league(sf), base = C.buildModel(input, L, {}, LINEUP);
            const key = base.order.find(k => base.values[k] > 20);
            const before = base.values[key] * 28 * (7 + sf) / 200;   // the same value in the old unit
            const price = o => C.buildModel(input, L, o, LINEUP).prices.ours[key];
            return { base: base.prices.ours[key], loaded: price(C.normalizeState(old(sf, { [key]: before })).overrides),
              unscaled: price({ [key]: before }) };
          });""", bundle())
        for sf, row in enumerate(got):
            self.assertAlmostEqual(row["loaded"], row["base"], delta=0.15, msg=f"superflex {sf}")
        self.assertGreater(abs(got[1]["unscaled"] - got[1]["base"]), 1, "the unscaled override should move the price")


if __name__ == "__main__":
    unittest.main()
