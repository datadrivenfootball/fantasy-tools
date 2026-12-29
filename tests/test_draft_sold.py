"""Sold tab (JEG-2289): unit tests for draft-sold.js via Node.

Gates covered here:
1. buildRows returns one row per pick with correct fields (auction + snake).
2. Surplus math: ours-price, market-price, platform-price; dash when missing.
3. Filters: pos and team reduce rows; order toggle reverses.
4. Undo: removing the last pick removes its row.
5. Snake rows show pick label and vs-slot diff.
6. Missing price or value shows as dash, never 0 or NaN.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOLD_JS = ROOT / "app" / "draft" / "draft-sold.js"

# ---------------------------------------------------------------------------
# Thin Node wrapper: evaluate an expression that uses DraftSold after loading.
# ---------------------------------------------------------------------------
NODE_WRAPPER = """
const DraftSold = require(%s);
const result = (%s);
process.stdout.write(JSON.stringify(result));
"""


def node_eval(expr: str) -> object:
    """Evaluate a JS expression that has access to DraftSold, return parsed JSON."""
    script = NODE_WRAPPER % (json.dumps(str(SOLD_JS)), expr)
    out = subprocess.check_output(["node", "-e", script], cwd=str(ROOT))
    return json.loads(out)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def auction_state(picks=None):
    return {
        "v": 1,
        "league": {
            "teams": [{"name": "Team A", "budget": 200}, {"name": "Team B", "budget": 200}],
            "budget": 200, "minBid": 1,
        },
        "me": 0,
        "picks": picks or [],
        "overrides": {},
    }


def snake_state(picks=None):
    return {
        "v": 1,
        "league": {
            "teams": [{"name": "Team A"}, {"name": "Team B"}, {"name": "Team C"}],
            "budget": 0, "minBid": 1,
        },
        "me": 0,
        "snake": {"draftType": "snake", "draftOrder": [0, 1, 2]},
        "picks": picks or [],
        "overrides": {},
    }


def model(players=None, order=None, prices=None):
    players = players or {
        "P1": {"name": "Alpha", "pos": "RB", "team": "KC"},
        "P2": {"name": "Beta", "pos": "WR", "team": "SF"},
        "P3": {"name": "Gamma", "pos": "QB", "team": "GB"},
        "P4": {"name": "Delta", "pos": "TE", "team": "DAL"},
    }
    order = order or ["P1", "P2", "P3", "P4"]
    prices = prices or {
        "ours": {"P1": 30, "P2": 20, "P3": 15, "P4": 10},
        "market": {"P1": 28, "P2": 22, "P3": 14, "P4": 11},
        "platform": {"P1": 32, "P2": 18, "P3": 16, "P4": 9},
        "source": {"P1": "vegas", "P2": "proj", "P3": "proj", "P4": "market"},
    }
    return {
        "players": players,
        "pos": {k: v["pos"] for k, v in players.items()},
        "order": order,
        "prices": prices,
        "values": {},
        "tiers": {},
        "counts": {},
    }


# ---------------------------------------------------------------------------
class TestBuildRows(unittest.TestCase):
    def call(self, state, mdl):
        expr = "DraftSold.buildRows(%s, %s)" % (json.dumps(state), json.dumps(mdl))
        return node_eval(expr)

    # 1 -------------------------------------------------------------------- rows / auction
    def test_auction_row_count(self):
        state = auction_state([["P1", 0, 15], ["P2", 1, 10]])
        rows = self.call(state, model())
        self.assertEqual(len(rows), 2)

    def test_auction_row_fields(self):
        state = auction_state([["P1", 0, 15]])
        rows = self.call(state, model())
        r = rows[0]
        self.assertEqual(r["name"], "Alpha")
        self.assertEqual(r["pos"], "RB")
        self.assertEqual(r["teamName"], "Team A")
        self.assertEqual(r["price"], 15)
        self.assertEqual(r["pickNum"], 1)
        self.assertFalse(r["snake"])

    def test_auction_pick_number_label(self):
        state = auction_state([["P1", 0, 15], ["P2", 1, 10]])
        rows = self.call(state, model())
        self.assertEqual(rows[0]["label"], "1")
        self.assertEqual(rows[1]["label"], "2")

    def test_empty_draft_no_rows(self):
        rows = self.call(auction_state(), model())
        self.assertEqual(rows, [])

    # 2 -------------------------------------------------------------------- surplus math
    def test_ours_surplus(self):
        # P1: ours=30, price=15 → surplus = +15
        state = auction_state([["P1", 0, 15]])
        rows = self.call(state, model())
        # surplus is computed in soldHtml, but ours/price/market are on the row
        r = rows[0]
        self.assertEqual(r["ours"], 30)
        self.assertEqual(r["price"], 15)
        self.assertEqual(r["market"], 28)
        self.assertEqual(r["platform"], 32)

    def test_surplus_function_positive(self):
        result = node_eval("DraftSold._surplus(30, 15)")
        self.assertEqual(result, "+$15")

    def test_surplus_function_negative(self):
        result = node_eval("DraftSold._surplus(10, 20)")
        self.assertEqual(result, "\u2212$10")

    def test_surplus_missing_value(self):
        # None/missing value → dash
        result = node_eval("DraftSold._surplus(null, 15)")
        self.assertEqual(result, "\u2013")

    def test_surplus_missing_price(self):
        result = node_eval("DraftSold._surplus(30, null)")
        self.assertEqual(result, "\u2013")

    def test_missing_market_shows_dash(self):
        """Player not in market prices → market field is null, surplus shows dash."""
        mdl = model(prices={
            "ours": {"P1": 30},
            "market": {},  # P1 missing
            "platform": {"P1": 32},
            "source": {"P1": "proj"},
        })
        state = auction_state([["P1", 0, 15]])
        rows = self.call(state, mdl)
        self.assertIsNone(rows[0]["market"])

    def test_missing_price_shows_null(self):
        """Snake picks have no price (p[2] missing)."""
        state = snake_state([["P1", 0]])
        rows = self.call(state, model())
        self.assertIsNone(rows[0]["price"])

    # 3 -------------------------------------------------------------------- filters
    def test_filter_by_pos(self):
        state = auction_state([["P1", 0, 10], ["P2", 1, 5]])  # RB, WR
        rows = self.call(state, model())
        filtered = node_eval("DraftSold.filterRows(%s, 'WR', 'ALL', false)" % json.dumps(rows))
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["pos"], "WR")

    def test_filter_all_pos(self):
        state = auction_state([["P1", 0, 10], ["P2", 1, 5]])
        rows = self.call(state, model())
        filtered = node_eval("DraftSold.filterRows(%s, 'ALL', 'ALL', false)" % json.dumps(rows))
        self.assertEqual(len(filtered), 2)

    def test_filter_by_team(self):
        state = auction_state([["P1", 0, 10], ["P2", 1, 5]])
        rows = self.call(state, model())
        filtered = node_eval("DraftSold.filterRows(%s, 'ALL', '1', false)" % json.dumps(rows))
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["teamIdx"], 1)

    def test_filter_no_match_returns_empty(self):
        state = auction_state([["P1", 0, 10]])
        rows = self.call(state, model())
        filtered = node_eval("DraftSold.filterRows(%s, 'QB', 'ALL', false)" % json.dumps(rows))
        self.assertEqual(filtered, [])

    # 3b ------------------------------------------------------------------- order toggle
    def test_newest_first_reverses(self):
        state = auction_state([["P1", 0, 10], ["P2", 1, 5], ["P3", 0, 8]])
        rows = self.call(state, model())
        oldest = node_eval("DraftSold.filterRows(%s, 'ALL', 'ALL', false)" % json.dumps(rows))
        newest = node_eval("DraftSold.filterRows(%s, 'ALL', 'ALL', true)" % json.dumps(rows))
        self.assertEqual([r["pickNum"] for r in oldest], [1, 2, 3])
        self.assertEqual([r["pickNum"] for r in newest], [3, 2, 1])

    # 4 -------------------------------------------------------------------- undo
    def test_undo_removes_last_row(self):
        """Removing the last pick from state.picks → one fewer row."""
        picks = [["P1", 0, 10], ["P2", 1, 5]]
        state_before = auction_state(picks)
        state_after = auction_state([picks[0]])
        rows_before = self.call(state_before, model())
        rows_after = self.call(state_after, model())
        self.assertEqual(len(rows_before), 2)
        self.assertEqual(len(rows_after), 1)
        self.assertEqual(rows_after[0]["key"], "P1")

    # 5 -------------------------------------------------------------------- snake
    def test_snake_pick_label(self):
        # 3-team draft: pick 4 = round 2, slot 1 → "2.01"
        result = node_eval("DraftSold._pickLabel(4, 3)")
        self.assertEqual(result, "2.01")

    def test_snake_pick_label_first(self):
        self.assertEqual(node_eval("DraftSold._pickLabel(1, 12)"), "1.01")

    def test_snake_row_fields(self):
        picks = [["P1", 0], ["P2", 1]]  # snake: no price
        state = snake_state(picks)
        rows = self.call(state, model())
        self.assertTrue(rows[0]["snake"])
        self.assertEqual(rows[0]["label"], "1.01")
        self.assertEqual(rows[1]["label"], "1.02")
        self.assertIsNone(rows[0]["price"])

    def test_snake_vs_slot_positive(self):
        # P2 has DDF rank 2 in order=[P1,P2,...], picked at slot 3 → vsSlotDiff = 3-2 = +1
        picks = [["P1", 0], ["P3", 1], ["P2", 2]]  # P2 picked 3rd
        state = snake_state(picks)
        rows = self.call(state, model())
        p2_row = next(r for r in rows if r["key"] == "P2")
        # ourRank = model.order.indexOf("P2") + 1 = 2
        self.assertEqual(p2_row["ourRank"], 2)
        # vsSlotDiff = pickNum - ourRank = 3 - 2 = 1
        self.assertEqual(p2_row["vsSlotDiff"], 1)

    def test_snake_vs_slot_negative(self):
        # P3 DDF rank=3, picked at slot 2 → vsSlotDiff = 2-3 = -1 (picked early = good)
        picks = [["P1", 0], ["P3", 1]]
        state = snake_state(picks)
        rows = self.call(state, model())
        p3_row = next(r for r in rows if r["key"] == "P3")
        self.assertEqual(p3_row["vsSlotDiff"], -1)

    def test_snake_vsSlot_function(self):
        self.assertEqual(node_eval("DraftSold._vsSlot(3)"), "+3")
        self.assertEqual(node_eval("DraftSold._vsSlot(-2)"), "\u22122")
        self.assertEqual(node_eval("DraftSold._vsSlot(0)"), "\u00b10")
        self.assertEqual(node_eval("DraftSold._vsSlot(null)"), "\u2013")

    # 6 -------------------------------------------------------------------- missing values never 0 or NaN
    def test_surplus_never_nan(self):
        result = node_eval("DraftSold._surplus(NaN, 10)")
        self.assertNotIn("NaN", result)
        self.assertNotEqual(result, "0")

    def test_vsSlot_never_nan(self):
        result = node_eval("DraftSold._vsSlot(NaN)")
        self.assertNotIn("NaN", result)

    def test_money_missing_shows_dash(self):
        # soldHtml uses money() internally; test via row ours=null
        mdl = model(prices={"ours": {}, "market": {}, "platform": {}, "source": {}})
        state = auction_state([["P1", 0, 10]])
        rows = self.call(state, mdl)
        self.assertIsNone(rows[0]["ours"])
        self.assertIsNone(rows[0]["market"])
        self.assertIsNone(rows[0]["platform"])


class TestSoldHtmlEmpty(unittest.TestCase):
    def test_empty_auction_shows_message(self):
        state = auction_state()
        mdl = model()
        html = node_eval(
            "DraftSold.soldHtml(%s, %s, {pos:'ALL',team:'ALL',newest:true})"
            % (json.dumps(state), json.dumps(mdl))
        )
        self.assertIn("No sales recorded yet", html)
        self.assertNotIn("<table", html)

    def test_empty_snake_shows_message(self):
        state = snake_state()
        mdl = model()
        html = node_eval(
            "DraftSold.soldHtml(%s, %s, {pos:'ALL',team:'ALL',newest:true})"
            % (json.dumps(state), json.dumps(mdl))
        )
        self.assertIn("No picks recorded yet", html)


class TestSoldHtmlContent(unittest.TestCase):
    def html(self, state, mdl, filters=None):
        f = filters or {"pos": "ALL", "team": "ALL", "newest": True}
        return node_eval(
            "DraftSold.soldHtml(%s, %s, %s)" % (json.dumps(state), json.dumps(mdl), json.dumps(f))
        )

    def test_auction_table_has_header_columns(self):
        state = auction_state([["P1", 0, 15]])
        html = self.html(state, model())
        self.assertIn("Price", html)
        self.assertIn("Ours", html)
        self.assertIn("Market", html)
        self.assertIn("Platform", html)

    def test_snake_table_has_vs_slot_column(self):
        state = snake_state([["P1", 0]])
        html = self.html(state, model())
        self.assertIn("Vs slot", html)

    def test_pre_draft_note_present(self):
        state = auction_state([["P1", 0, 10]])
        html = self.html(state, model())
        self.assertIn("pre-draft", html)

    def test_no_match_message_when_filtered_empty(self):
        state = auction_state([["P1", 0, 10]])  # P1 is RB
        html = self.html(state, model(), {"pos": "QB", "team": "ALL", "newest": True})
        self.assertIn("No", html)
        self.assertIn("match", html)

    def test_team_filter_chips_present(self):
        state = auction_state([["P1", 0, 10]])
        html = self.html(state, model())
        self.assertIn("Team A", html)
        self.assertIn("Team B", html)

    def test_missing_market_shows_dash_in_html(self):
        mdl = model(prices={
            "ours": {"P1": 30}, "market": {}, "platform": {"P1": 32}, "source": {}
        })
        state = auction_state([["P1", 0, 15]])
        html = self.html(state, mdl)
        # Surplus cell for market will be "–"
        self.assertIn("\u2013", html)


if __name__ == "__main__":
    unittest.main()
