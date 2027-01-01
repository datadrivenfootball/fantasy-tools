"""JEG-2293: League import shape matrix.

Tests fromEspn, fromSleeper, and parsePaste across varied league shapes.
All fixtures in this file are SYNTHETIC unless explicitly noted otherwise.
Run: python3 -m pytest tests/test_draft_league_shapes.py -q --tb=short
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "draft_league"
SHAPES_FIX = ROOT / "tests" / "fixtures" / "draft_league_shapes"


def _node():
    node = shutil.which("node")
    if node is None:
        raise unittest.SkipTest("node not installed")
    return node


def _run(js: str) -> object:
    full = "const DL=require('./app/draft/draft-league.js');" + js
    result = subprocess.run(
        [_node(), "-e", full],
        capture_output=True, text=True, check=True, cwd=ROOT
    )
    return json.loads(result.stdout)


def _espn_json(*, teams=10, budget=200, draft_type="AUCTION",
               slot_counts=None, scoring_items=None, pick_order=None,
               order_type="MANUAL"):
    """Minimal synthetic ESPN API payload."""
    if slot_counts is None:
        slot_counts = {"0": 1, "2": 2, "4": 2, "6": 1, "23": 1, "17": 1, "16": 1, "20": 6}
    if scoring_items is None:
        scoring_items = [
            {"statId": 3,  "points": 0.04, "isReversal": False, "pointsOverrides": {}},
            {"statId": 4,  "points": 4.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 20, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
            {"statId": 24, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 25, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 53, "points": 0.5,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 42, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 43, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 72, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
        ]
    team_objs = [{"id": i + 1, "location": "Team", "nickname": str(i + 1), "abbrev": f"T{i+1}"}
                 for i in range(teams)]
    draft_s = {"type": draft_type, "auctionBudget": budget, "orderType": order_type}
    if pick_order is not None:
        draft_s["pickOrder"] = pick_order
    return {
        "id": 99999,
        "settings": {
            "name": "Synthetic ESPN League",
            "draftSettings": draft_s,
            "rosterSettings": {"lineupSlotCounts": {str(k): v for k, v in slot_counts.items()}},
            "scoringSettings": {"scoringItems": scoring_items},
        },
        "teams": team_objs,
    }


def _sleeper_json(*, teams=10, budget=200, draft_type="auction",
                  roster_positions=None, scoring_settings=None):
    """Minimal synthetic Sleeper league payload."""
    if roster_positions is None:
        roster_positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF", "BN", "BN", "BN", "BN", "BN", "BN"]
    if scoring_settings is None:
        scoring_settings = {
            "pass_yd": 0.04, "pass_td": 4.0, "pass_int": -2.0,
            "rush_yd": 0.1, "rush_td": 6.0,
            "rec": 0.5, "rec_yd": 0.1, "rec_td": 6.0,
            "fum_lost": -2.0
        }
    league = {
        "league_id": "899999999999999999",
        "name": "Synthetic Sleeper League",
        "total_rosters": teams,
        "settings": {"num_teams": teams},
        "roster_positions": roster_positions,
        "scoring_settings": scoring_settings,
    }
    users = [{"user_id": str(i + 1), "display_name": f"user{i+1}", "metadata": {}} for i in range(teams)]
    drafts = [{"type": draft_type, "settings": {"budget": budget} if draft_type == "auction" else {}}]
    return league, users, drafts


def _from_espn(payload):
    return _run(f"process.stdout.write(JSON.stringify(DL.fromEspn({json.dumps(payload)})))")


def _from_sleeper(league, users, drafts, rosters=None):
    ro = rosters or []
    return _run(
        f"const lg={json.dumps(league)};const us={json.dumps(users)};"
        f"const dr={json.dumps(drafts)};const ro={json.dumps(ro)};"
        "process.stdout.write(JSON.stringify(DL.fromSleeper(lg,us,dr,ro)))"
    )


def _parse_paste(text):
    return _run(f"process.stdout.write(JSON.stringify(DL.parsePaste({json.dumps(text)})))")


# ---------------------------------------------------------------------------
# ESPN fromEspn shapes (all synthetic)
# ---------------------------------------------------------------------------

class EspnFromApiShapes(unittest.TestCase):
    """Matrix of ESPN API payload shapes. All synthetic."""

    def test_8_teams_auction(self):
        r = _from_espn(_espn_json(teams=8))
        self.assertEqual(len(r["teams"]), 8)
        self.assertEqual(r["draft"]["type"], "auction")

    def test_10_teams_snake(self):
        r = _from_espn(_espn_json(teams=10, draft_type="SNAKE", order_type="MANUAL",
                                   pick_order=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]))
        self.assertEqual(len(r["teams"]), 10)
        self.assertEqual(r["draft"]["type"], "snake")
        self.assertIsNotNone(r["draft"]["order"])

    def test_12_teams_standard_scoring(self):
        items = [
            {"statId": 3,  "points": 0.04, "isReversal": False, "pointsOverrides": {}},
            {"statId": 4,  "points": 4.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 20, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
            {"statId": 24, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 25, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            # No reception stat = standard (rec=0)
            {"statId": 42, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 43, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 72, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
        ]
        r = _from_espn(_espn_json(teams=12, scoring_items=items))
        self.assertEqual(len(r["teams"]), 12)
        self.assertEqual(r["scoring"]["rec"], 0)
        self.assertEqual(r["scoringLabel"], "Standard")

    def test_14_teams_budget_150(self):
        r = _from_espn(_espn_json(teams=14, budget=150))
        self.assertEqual(len(r["teams"]), 14)
        self.assertEqual(r["budget"], 150)
        for t in r["teams"]:
            self.assertEqual(t["budget"], 150)

    def test_6pt_passing_tds(self):
        items = [
            {"statId": 3,  "points": 0.04, "isReversal": False, "pointsOverrides": {}},
            {"statId": 4,  "points": 6.0,  "isReversal": False, "pointsOverrides": {}},  # 6pt TDs
            {"statId": 20, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
            {"statId": 24, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 25, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 53, "points": 1.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 42, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 43, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 72, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
        ]
        r = _from_espn(_espn_json(scoring_items=items))
        self.assertAlmostEqual(r["scoring"]["pass_tds"], 6.0)
        # Custom scoring (6pt TD is non-standard)
        self.assertEqual(r["scoringLabel"], "Custom")

    def test_superflex_slot_7(self):
        """ESPN slot 7 (Offensive Player / SUPERFLEX) must map to SUPERFLEX."""
        slots = {"0": 1, "2": 2, "4": 2, "6": 1, "7": 1, "23": 1, "17": 1, "16": 1, "20": 6}
        r = _from_espn(_espn_json(slot_counts=slots))
        self.assertEqual(r["slots"]["SUPERFLEX"], 1)
        self.assertEqual(r["slots"]["FLEX"], 1)

    def test_no_kicker(self):
        """When no kicker slot is present, K must be 0."""
        slots = {"0": 1, "2": 2, "4": 2, "6": 1, "23": 1, "16": 1, "20": 6}
        r = _from_espn(_espn_json(slot_counts=slots))
        self.assertEqual(r["slots"]["K"], 0)

    def test_no_dst(self):
        """When no DST slot is present, DST must be 0."""
        slots = {"0": 1, "2": 2, "4": 2, "6": 1, "23": 1, "17": 1, "20": 6}
        r = _from_espn(_espn_json(slot_counts=slots))
        self.assertEqual(r["slots"]["DST"], 0)

    def test_3wr(self):
        slots = {"0": 1, "2": 2, "4": 3, "6": 1, "23": 1, "17": 1, "16": 1, "20": 6}
        r = _from_espn(_espn_json(slot_counts=slots))
        self.assertEqual(r["slots"]["WR"], 3)

    def test_two_flex(self):
        """Two flex slots (using different flex slot IDs)."""
        slots = {"0": 1, "2": 2, "4": 2, "6": 1, "3": 1, "23": 1, "17": 1, "16": 1, "20": 6}
        r = _from_espn(_espn_json(slot_counts=slots))
        self.assertEqual((r["slots"]["FLEX"], r["slots"]["RBWR"]), (1, 1))

    def test_ir_slots_kept_apart(self):
        """IR slot (21) is kept as IR and counted in no slot that is drafted."""
        slots = {"0": 1, "2": 2, "4": 2, "6": 1, "23": 1, "17": 1, "16": 1, "20": 6, "21": 2}
        r = _from_espn(_espn_json(slot_counts=slots))
        # Total starters stays the same (IR not in BN or any starter slot)
        self.assertEqual(r["slots"]["BN"], 6)
        self.assertEqual(r["slots"]["IR"], 2)
        for k, v in r["slots"].items():
            self.assertIn(k, ["IR", "QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BN"])

    def test_varied_bench_14(self):
        slots = {"0": 1, "2": 2, "4": 2, "6": 1, "23": 1, "17": 1, "16": 1, "20": 14}
        r = _from_espn(_espn_json(slot_counts=slots))
        self.assertEqual(r["slots"]["BN"], 14)

    def test_te_premium_via_override(self):
        """TE premium: rec stat (53) with pointsOverride slot 6 differing from base."""
        items = [
            {"statId": 3,  "points": 0.04, "isReversal": False, "pointsOverrides": {}},
            {"statId": 4,  "points": 4.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 20, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
            {"statId": 24, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 25, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 53, "points": 1.0,  "isReversal": False, "pointsOverrides": {"6": 1.5}},
            {"statId": 42, "points": 0.1,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 43, "points": 6.0,  "isReversal": False, "pointsOverrides": {}},
            {"statId": 72, "points": 2.0,  "isReversal": True,  "pointsOverrides": {}},
        ]
        r = _from_espn(_espn_json(scoring_items=items))
        self.assertAlmostEqual(r["scoring"]["rec"], 1.0)
        self.assertAlmostEqual(r["scoring"]["bonus_rec_te"], 0.5)


# ---------------------------------------------------------------------------
# Sleeper fromSleeper shapes (all synthetic)
# ---------------------------------------------------------------------------

class SleeperFromApiShapes(unittest.TestCase):
    """Matrix of Sleeper API payload shapes. All synthetic."""

    def test_8_teams_auction_budget_200(self):
        lg, us, dr = _sleeper_json(teams=8)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(len(r["teams"]), 8)
        self.assertEqual(r["budget"], 200)

    def test_10_teams_snake(self):
        lg, us, dr = _sleeper_json(teams=10, draft_type="snake", budget=200)
        # for snake, budget isn't in settings in the same way; override drafts
        dr = [{"type": "snake", "settings": {"reversal_round": 0}, "draft_order": None, "slot_to_roster_id": {}}]
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(len(r["teams"]), 10)
        self.assertEqual(r["draft"]["type"], "snake")

    def test_12_teams_budget_150(self):
        lg, us, dr = _sleeper_json(teams=12, budget=150)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["budget"], 150)
        for t in r["teams"]:
            self.assertEqual(t["budget"], 150)

    def test_14_teams_standard_scoring(self):
        scoring = {
            "pass_yd": 0.04, "pass_td": 4.0, "pass_int": -2.0,
            "rush_yd": 0.1, "rush_td": 6.0,
            "rec": 0, "rec_yd": 0.1, "rec_td": 6.0,
            "fum_lost": -2.0
        }
        lg, us, dr = _sleeper_json(teams=14, scoring_settings=scoring)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(len(r["teams"]), 14)
        self.assertEqual(r["scoring"]["rec"], 0)
        self.assertEqual(r["scoringLabel"], "Standard")

    def test_full_ppr(self):
        scoring = {"pass_yd": 0.04, "pass_td": 4.0, "pass_int": -2.0,
                   "rush_yd": 0.1, "rush_td": 6.0,
                   "rec": 1.0, "rec_yd": 0.1, "rec_td": 6.0, "fum_lost": -2.0}
        lg, us, dr = _sleeper_json(scoring_settings=scoring)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["scoringLabel"], "PPR")

    def test_6pt_passing_tds(self):
        scoring = {"pass_yd": 0.04, "pass_td": 6.0, "pass_int": -2.0,
                   "rush_yd": 0.1, "rush_td": 6.0,
                   "rec": 0.5, "rec_yd": 0.1, "rec_td": 6.0, "fum_lost": -2.0}
        lg, us, dr = _sleeper_json(scoring_settings=scoring)
        r = _from_sleeper(lg, us, dr)
        self.assertAlmostEqual(r["scoring"]["pass_tds"], 6.0)
        self.assertEqual(r["scoringLabel"], "Custom")

    def test_2qb_roster(self):
        """Two QB in roster_positions gives QB=2."""
        positions = ["QB", "QB", "RB", "RB", "WR", "WR", "WR", "TE", "FLEX", "K", "DEF", "BN", "BN", "BN", "BN", "BN"]
        lg, us, dr = _sleeper_json(roster_positions=positions)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["slots"]["QB"], 2)
        self.assertEqual(r["slots"]["WR"], 3)

    def test_superflex(self):
        """SUPER_FLEX in roster_positions gives SUPERFLEX=1."""
        positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "SUPER_FLEX", "K", "DEF", "BN", "BN", "BN", "BN", "BN"]
        lg, us, dr = _sleeper_json(roster_positions=positions)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["slots"]["SUPERFLEX"], 1)
        self.assertEqual(r["slots"]["QB"], 1)

    def test_no_kicker(self):
        """No K in roster_positions gives K=0."""
        positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "DEF", "BN", "BN", "BN", "BN", "BN", "BN"]
        lg, us, dr = _sleeper_json(roster_positions=positions)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["slots"]["K"], 0)

    def test_no_dst(self):
        """No DEF in roster_positions gives DST=0."""
        positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "BN", "BN", "BN", "BN", "BN", "BN"]
        lg, us, dr = _sleeper_json(roster_positions=positions)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["slots"]["DST"], 0)

    def test_two_flex(self):
        positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "FLEX", "K", "DEF", "BN", "BN", "BN", "BN"]
        lg, us, dr = _sleeper_json(roster_positions=positions)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["slots"]["FLEX"], 2)

    def test_ir_ignored(self):
        """IR in roster_positions is not counted in BN or other slots."""
        positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF",
                     "BN", "BN", "BN", "BN", "BN", "BN", "IR", "IR"]
        lg, us, dr = _sleeper_json(roster_positions=positions)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["slots"]["BN"], 6)

    def test_varied_bench_8(self):
        positions = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF",
                     "BN", "BN", "BN", "BN", "BN", "BN", "BN", "BN"]
        lg, us, dr = _sleeper_json(roster_positions=positions)
        r = _from_sleeper(lg, us, dr)
        self.assertEqual(r["slots"]["BN"], 8)

    def test_te_premium(self):
        scoring = {"pass_yd": 0.04, "pass_td": 4.0, "pass_int": -2.0,
                   "rush_yd": 0.1, "rush_td": 6.0,
                   "rec": 1.0, "rec_yd": 0.1, "rec_td": 6.0, "fum_lost": -2.0,
                   "bonus_rec_te": 0.5}
        lg, us, dr = _sleeper_json(scoring_settings=scoring)
        r = _from_sleeper(lg, us, dr)
        self.assertAlmostEqual(r["scoring"]["bonus_rec_te"], 0.5)
        self.assertAlmostEqual(r["scoring"]["rec"], 1.0)


# ---------------------------------------------------------------------------
# ESPN paste shapes (synthetic)
# ---------------------------------------------------------------------------

# Real settings page format (Position  Starters  Maximums layout)
_ESPN_SETTINGS_PAGE_BASE = """\
hsb.accessibility.skipContent
ESPN Fantasy
Fantasy Football Home
My Team
League
League Home
Settings
Members

League Name
Synthetic ESPN League
Number of Teams
{teams}

Position\tStarters\tMaximums
{slots}
Scoring
Passing
Passing Yards (PY)0.04
Passing Touchdowns (PTD){pass_tds}
Interceptions Thrown (INT)-2
Rushing
Rushing Yards (RY)0.1
Rushing Touchdowns (RTD)6
Receiving
Receptions (REC){rec}
Receiving Yards (REY)0.1
Receiving Touchdowns (RETD)6
Miscellaneous
Fumbles Lost (FUML)-2
Teams and Divisions Settings
Get Another Team
Player Rules
"""


def _espn_settings_page(slots_text, teams=10, rec=0.5, pass_tds=4):
    return _ESPN_SETTINGS_PAGE_BASE.format(
        teams=teams, slots=slots_text, rec=rec, pass_tds=pass_tds
    )


# Real ESPN tab-format paste (from app settings, not full page copy)
_ESPN_TAB_BASE = """\
League Name\tSynthetic ESPN League
Teams\t{teams}
Auction Budget\t${budget}
{slots}Passing Yards (PY)\t0.04 pts
Passing Touchdowns (PTD)\t{pass_tds} pts
Interceptions Thrown (INT)\t-2 pts
Rushing Yards (RY)\t0.1 pts
Rushing Touchdowns (RTD)\t6 pts
Receptions (REC)\t{rec} pts
Receiving Yards (REY)\t0.1 pts
Receiving Touchdowns (RETD)\t6 pts
Fumbles Lost\t-2 pts
"""


def _espn_tab_paste(slots_text, teams=10, budget=200, rec=0.5, pass_tds=4):
    return _ESPN_TAB_BASE.format(
        teams=teams, budget=budget, slots=slots_text, rec=rec, pass_tds=pass_tds
    )


class EspnPasteShapes(unittest.TestCase):
    """ESPN paste shape matrix. Synthetic unless noted."""

    # -- Real settings page format --

    def test_settings_page_8teams_standard(self):
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=8, rec=0))
        self.assertTrue(r["ok"])
        self.assertEqual(r["platform"], "espn")
        self.assertEqual(len(r["league"]["teams"]), 8)
        self.assertEqual(r["league"]["slots"]["QB"], 1)
        self.assertEqual(r["league"]["scoring"]["rec"], 0)
        self.assertEqual(r["league"]["scoringLabel"], "Standard")

    def test_settings_page_12teams_ppr(self):
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n3\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n2\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=12, rec=1.0))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["league"]["teams"]), 12)
        self.assertEqual(r["league"]["slots"]["WR"], 3)
        self.assertEqual(r["league"]["slots"]["FLEX"], 2)
        self.assertEqual(r["league"]["scoringLabel"], "PPR")

    def test_settings_page_superflex_op(self):
        """Settings page with Offensive Player (OP) slot must give SUPERFLEX=1."""
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Offensive Player (OP)\n1\nN/A\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["SUPERFLEX"], 1, r["league"]["slots"])

    def test_settings_page_sflex(self):
        """Settings page with Superflex (SFLEX) slot must give SUPERFLEX=1."""
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Superflex (SFLEX)\n1\nN/A\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["SUPERFLEX"], 1, r["league"]["slots"])

    def test_settings_page_no_kicker(self):
        """Settings page with Kicker slot set to 0 starters gives K=0.
        Note: a real ESPN settings page always shows the slot row (count=0 for
        no-kicker leagues); an absent row gets DEFAULT_SLOTS fallback = 1."""
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n0\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["K"], 0)

    def test_settings_page_no_dst(self):
        """Settings page with D/ST slot set to 0 starters gives DST=0.
        Note: a real ESPN settings page always shows the slot row (count=0 for
        no-DST leagues); an absent row gets DEFAULT_SLOTS fallback = 1."""
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n0\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["DST"], 0)

    def test_settings_page_6pt_tds(self):
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=10, pass_tds=6))
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["league"]["scoring"]["pass_tds"], 6.0)
        self.assertEqual(r["league"]["scoringLabel"], "Custom")

    # -- Tab-format paste --

    def test_tab_paste_8teams_halfppr(self):
        slots = (
            "Quarterback (QB)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            "Kicker\t1\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=8, budget=200))
        self.assertTrue(r["ok"])
        self.assertEqual(r["platform"], "espn")
        self.assertEqual(len(r["league"]["teams"]), 8)
        self.assertEqual(r["league"]["slots"]["FLEX"], 1)

    def test_tab_paste_budget_150(self):
        slots = (
            "Quarterback (QB)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            "Kicker\t1\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10, budget=150))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["budget"], 150)

    def test_tab_paste_superflex_recognized(self):
        """Tab paste: Offensive Player row must give SUPERFLEX=1, not FLEX=1.
        FAIL before fix: _espnSlotName maps 'offensive player' to None (dropped)
        and 'superflex' to 'FLEX' (wrong key). Fixed by adding OP/SFLEX case."""
        slots = (
            "Quarterback (QB)\t1\n"
            "Offensive Player (OP)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            "Kicker\t1\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["SUPERFLEX"], 1, r["league"]["slots"])
        self.assertEqual(r["league"]["slots"]["FLEX"], 1)
        # FLEX must not be inflated by the OP slot
        self.assertNotEqual(r["league"]["slots"]["FLEX"], 2)

    def test_tab_paste_superflex_sflex_label(self):
        """Tab paste: 'Superflex' label must give SUPERFLEX=1, not FLEX=1.
        FAIL before fix: 'superflex' matches /flex/i and returns FLEX."""
        slots = (
            "Quarterback (QB)\t1\n"
            "Superflex\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            "Kicker\t1\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["SUPERFLEX"], 1, r["league"]["slots"])
        # FLEX must not be inflated by the SFLEX slot
        self.assertNotEqual(r["league"]["slots"]["FLEX"], 2)

    def test_tab_paste_no_kicker(self):
        """Tab paste with Kicker row set to 0 gives K=0.
        Note: absent Kicker row falls back to DEFAULT_SLOTS=1; must include row
        with count 0 to test a no-kicker shape via tab format."""
        slots = (
            "Quarterback (QB)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            "Kicker\t0\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["K"], 0)

    def test_tab_paste_no_dst(self):
        """Tab paste with Defense/Special Teams row set to 0 gives DST=0.
        Note: absent D/ST row falls back to DEFAULT_SLOTS=1; must include row
        with count 0 to test a no-DST shape via tab format."""
        slots = (
            "Quarterback (QB)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t0\n"
            "Kicker\t1\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["DST"], 0)


# ---------------------------------------------------------------------------
# Sleeper paste shapes (synthetic)
# ---------------------------------------------------------------------------

_SLEEPER_PASTE_BASE = """\
League Name
{name}
League Size
{teams} Teams
Draft Type
Auction (Linear)
Auction Budget
${budget}
Roster Positions
{positions}
Scoring Settings
Passing
Passing Yards\t0.04
Passing Touchdowns\t{pass_tds}
Interceptions\t-2
Rushing
Rushing Yards\t0.1
Rushing Touchdowns\t6
Receiving
Receptions\t{rec}
Receiving Yards\t0.1
Receiving Touchdowns\t6
Miscellaneous
Fumbles Lost\t-2
"""


def _sleeper_paste(positions_str, name="Synthetic", teams=10, budget=200, rec=1.0, pass_tds=4):
    return _SLEEPER_PASTE_BASE.format(
        name=name, teams=teams, budget=budget,
        positions=positions_str, rec=rec, pass_tds=pass_tds
    )


class SleeperPasteShapes(unittest.TestCase):
    """Sleeper paste shape matrix. All synthetic."""

    def test_8_teams_standard(self):
        positions = "QB, RB, RB, WR, WR, TE, FLEX, K, DEF, BN, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=8, rec=0))
        self.assertTrue(r["ok"])
        self.assertEqual(r["platform"], "sleeper")
        self.assertEqual(len(r["league"]["teams"]), 8)
        self.assertEqual(r["league"]["scoringLabel"], "Standard")

    def test_10_teams_ppr_budget_150(self):
        positions = "QB, RB, RB, WR, WR, TE, FLEX, K, DEF, BN, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=10, budget=150, rec=1.0))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["budget"], 150)
        self.assertEqual(r["league"]["scoringLabel"], "PPR")

    def test_12_teams_halfppr(self):
        positions = "QB, RB, RB, WR, WR, TE, FLEX, K, DEF, BN, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=12, rec=0.5))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["league"]["teams"]), 12)
        self.assertEqual(r["league"]["scoringLabel"], "Half PPR")

    def test_14_teams_superflex(self):
        """SUPER_FLEX in roster_positions list must give SUPERFLEX=1."""
        positions = "QB, RB, RB, WR, WR, WR, TE, FLEX, SUPER_FLEX, K, DEF, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=14))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["league"]["teams"]), 14)
        self.assertEqual(r["league"]["slots"]["SUPERFLEX"], 1, r["league"]["slots"])
        self.assertEqual(r["league"]["slots"]["FLEX"], 1)

    def test_2qb(self):
        positions = "QB, QB, RB, RB, WR, WR, WR, TE, FLEX, K, DEF, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["QB"], 2)
        self.assertEqual(r["league"]["slots"]["WR"], 3)

    def test_no_kicker(self):
        positions = "QB, RB, RB, WR, WR, TE, FLEX, DEF, BN, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["K"], 0)

    def test_no_dst(self):
        positions = "QB, RB, RB, WR, WR, TE, FLEX, K, BN, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["DST"], 0)

    def test_two_flex(self):
        positions = "QB, RB, RB, WR, WR, TE, FLEX, FLEX, K, DEF, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["FLEX"], 2)

    def test_6pt_passing_tds(self):
        positions = "QB, RB, RB, WR, WR, TE, FLEX, K, DEF, BN, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=10, pass_tds=6))
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["league"]["scoring"]["pass_tds"], 6.0)
        self.assertEqual(r["league"]["scoringLabel"], "Custom")


# ---------------------------------------------------------------------------
# Yahoo paste shapes (synthetic)
# ---------------------------------------------------------------------------

_YAHOO_PASTE_BASE = """\
Yahoo Sports Fantasy Football
League Settings

League Name: {name}
Max Teams: {teams}
Salary Cap Draft Budget: ${budget}
Roster Positions: {positions}

Offense  League Value  Yahoo Default Value
Passing Yards
{pass_yds}
Passing Touchdowns
{pass_tds}
Interceptions
-1
Rushing Yards
0.1
Rushing Touchdowns
6
Receptions
{rec}
Receiving Yards
0.1
Receiving Touchdowns
6
Fumbles Lost
-2
"""


def _yahoo_paste(positions_str, name="Synthetic", teams=10, budget=200,
                 rec=0.5, pass_tds=4, pass_yds=0.04):
    return _YAHOO_PASTE_BASE.format(
        name=name, teams=teams, budget=budget,
        positions=positions_str, rec=rec, pass_tds=pass_tds, pass_yds=pass_yds
    )


class YahooPasteShapes(unittest.TestCase):
    """Yahoo paste shape matrix. All synthetic."""

    def test_8_teams_standard(self):
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, K, DEF, BN, BN, BN, BN, BN, BN", teams=8, rec=0))
        self.assertTrue(r["ok"])
        self.assertEqual(r["platform"], "yahoo")
        self.assertEqual(len(r["league"]["teams"]), 8)
        self.assertEqual(r["league"]["scoringLabel"], "Standard")

    def test_10_teams_ppr_budget_150(self):
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, K, DEF, BN, BN, BN, BN, BN, BN", teams=10, budget=150, rec=1.0))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["budget"], 150)
        self.assertEqual(r["league"]["scoringLabel"], "PPR")

    def test_12_teams_halfppr(self):
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, K, DEF, BN, BN, BN, BN, BN, BN", teams=12, rec=0.5))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["league"]["teams"]), 12)
        self.assertEqual(r["league"]["scoringLabel"], "Half PPR")

    def test_14_teams_superflex(self):
        """Q/W/R/T token must give SUPERFLEX=1."""
        r = _parse_paste(_yahoo_paste("QB, WR, WR, WR, RB, RB, TE, W/R/T, Q/W/R/T, K, DEF, BN, BN, BN, BN, BN", teams=14))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["league"]["teams"]), 14)
        self.assertEqual(r["league"]["slots"]["SUPERFLEX"], 1, r["league"]["slots"])
        self.assertEqual(r["league"]["slots"]["WR"], 3)

    def test_2qb_no_superflex(self):
        """Two QB in roster, no Q/W/R/T."""
        r = _parse_paste(_yahoo_paste("QB, QB, WR, WR, RB, RB, TE, W/R/T, K, DEF, BN, BN, BN, BN, BN, BN", teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["QB"], 2)

    def test_no_kicker(self):
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, DEF, BN, BN, BN, BN, BN, BN", teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["K"], 0)

    def test_no_dst(self):
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, K, BN, BN, BN, BN, BN, BN", teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["DST"], 0)

    def test_6pt_passing_tds(self):
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, K, DEF, BN, BN, BN, BN, BN, BN", teams=10, pass_tds=6))
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["league"]["scoring"]["pass_tds"], 6.0)
        self.assertEqual(r["league"]["scoringLabel"], "Custom")

    def test_two_flex(self):
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, W/R/T, K, DEF, BN, BN, BN, BN, BN", teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["FLEX"], 2)


# ---------------------------------------------------------------------------
# Missing slot names reported in `missing`
# ---------------------------------------------------------------------------

class MissingSlotNames(unittest.TestCase):
    """JEG-2293: when some slots are read but specific rows are absent,
    _buildPasteResult must name the defaulted slots in `missing`.
    These tests FAIL without the slot-missing fix in _buildPasteResult."""

    def test_espn_paste_absent_k_named_in_missing(self):
        """ESPN tab paste with no Kicker row: 'K (assumed 1)' must appear in missing."""
        slots = (
            "Quarterback (QB)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            # Kicker row intentionally absent
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        self.assertIn("K (assumed 1)", r["missing"], r["missing"])
        # Value is still 1 (the default is applied)
        self.assertEqual(r["league"]["slots"]["K"], 1)

    def test_espn_paste_absent_dst_named_in_missing(self):
        """ESPN tab paste with no D/ST row: 'DST (assumed 1)' must appear in missing."""
        slots = (
            "Quarterback (QB)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            # Defense/Special Teams row intentionally absent
            "Kicker\t1\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        self.assertIn("DST (assumed 1)", r["missing"], r["missing"])
        self.assertEqual(r["league"]["slots"]["DST"], 1)

    def test_espn_tab_paste_absent_rbs_named_in_missing(self):
        """ESPN tab paste with no RB row: 'RB (assumed 2)' must appear in missing.
        Note: Sleeper and Yahoo parsers count ALL positions (absent = explicit 0,
        provenance 'imported'). Only ESPN tab-format paste has absent-row-gets-default
        behavior. This test specifically checks the ESPN tab-format path."""
        slots = (
            "Quarterback (QB)\t1\n"
            # Running Back intentionally absent
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            "Kicker\t1\n"
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        self.assertIn("RB (assumed 2)", r["missing"], r["missing"])
        self.assertEqual(r["league"]["slots"]["RB"], 2)

    def test_sleeper_paste_absent_k_gives_zero_not_default(self):
        """Sleeper counts positions: absent K → K=0 (not DEFAULT=1). No 'K (assumed...)' in missing.
        Contrast with ESPN tab-format where absent row triggers DEFAULT_SLOTS fallback."""
        positions = "QB, RB, RB, WR, WR, TE, FLEX, DEF, BN, BN, BN, BN, BN, BN"
        r = _parse_paste(_sleeper_paste(positions, teams=10))
        self.assertEqual(r["league"]["slots"]["K"], 0)
        for m in r["missing"]:
            self.assertFalse(m.startswith("K "), f"K should be explicit-0, not in missing: {r['missing']}")

    def test_yahoo_paste_absent_dst_gives_zero_not_default(self):
        """Yahoo counts positions: absent DEF → DST=0 (not DEFAULT=1). No 'DST (assumed...)' in missing."""
        r = _parse_paste(_yahoo_paste("QB, WR, WR, RB, RB, TE, W/R/T, K, BN, BN, BN, BN, BN, BN", teams=10))
        self.assertEqual(r["league"]["slots"]["DST"], 0)
        for m in r["missing"]:
            self.assertFalse(m.startswith("DST "), f"DST should be explicit-0, not in missing: {r['missing']}")

    def test_explicit_zero_not_reported_as_missing(self):
        """When a slot row is present with count 0, it must NOT appear in missing."""
        slots = (
            "Quarterback (QB)\t1\n"
            "Running Back (RB)\t2\n"
            "Wide Receiver (WR)\t2\n"
            "Tight End (TE)\t1\n"
            "Flex (W/R/T)\t1\n"
            "Defense/Special Teams\t1\n"
            "Kicker\t0\n"  # explicit 0
            "Bench\t6\n"
        )
        r = _parse_paste(_espn_tab_paste(slots, teams=10))
        for m in r["missing"]:
            self.assertFalse(m.startswith("K "), f"K should not be in missing when explicit 0: {r['missing']}")
        self.assertEqual(r["league"]["slots"]["K"], 0)


# ---------------------------------------------------------------------------
# Extra ESPN paste shapes (10/14 teams, 3WR, two flex, IR, snake)
# ---------------------------------------------------------------------------

class EspnPasteExtraShapes(unittest.TestCase):
    """Additional ESPN settings-page paste shapes. All synthetic."""

    def test_settings_page_10teams_3wr_two_flex(self):
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n3\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["league"]["teams"]), 10)
        self.assertEqual(r["league"]["slots"]["WR"], 3)
        self.assertEqual(r["league"]["slots"]["FLEX"], 2)

    def test_settings_page_14teams_halfppr(self):
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=14, rec=0.5))
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["league"]["teams"]), 14)
        self.assertEqual(r["league"]["scoringLabel"], "Half PPR")

    def test_settings_page_ir_slot_kept_apart(self):
        """IR slot row in settings page is not counted in BN or other slots."""
        slots = (
            "Quarterback (QB)\n1\n16\n"
            "Running Back (RB)\n2\n8\n"
            "Wide Receiver (WR)\n2\n8\n"
            "Tight End (TE)\n1\n4\n"
            "Flex (FLEX)\n1\nN/A\n"
            "Team Defense/Special Teams (D/ST)\n1\n3\n"
            "Place Kicker (K)\n1\n3\n"
            "Bench (BE)\n6\nN/A\n"
            "Injured Reserve (IR)\n2\nN/A\n"
        )
        r = _parse_paste(_espn_settings_page(slots, teams=10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["league"]["slots"]["BN"], 6)
        self.assertEqual(r["league"]["slots"]["IR"], 2)
        for k, v in r["league"]["slots"].items():
            self.assertIn(k, ["IR", "QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BN"])


# ---------------------------------------------------------------------------
# ESPN fromEspn older/missing season shape
# ---------------------------------------------------------------------------

class EspnOlderSeasonShapes(unittest.TestCase):
    """ESPN API shapes for older or unavailable seasons. All synthetic."""

    def test_older_season_id_still_parses(self):
        """An ESPN payload with an older season's data should parse without error."""
        r = _from_espn(_espn_json(teams=10))
        self.assertTrue(len(r["teams"]) > 0)
        self.assertIn("slots", r)

    def test_missing_season_load_error(self):
        """ESPN load with 404 (season not found) returns ok=False."""
        fetch_js = (
            "function(url){return Promise.resolve({ok:false,status:404,"
            "json:function(){return Promise.resolve({})}})}"
        )
        js = (
            "const ref={platform:'espn',id:'99998',season:2019};"
            f"const f={fetch_js};"
            "DL.load(ref,{fetch:f}).then(function(r){"
            "process.stdout.write(JSON.stringify(r));process.exit(0);"
            "}).catch(function(e){"
            "process.stdout.write(JSON.stringify({ok:false,err:String(e)}));"
            "process.exit(0);});"
        )
        r = _run(js)
        self.assertFalse(r["ok"])


# ---------------------------------------------------------------------------
# Private league message check
# ---------------------------------------------------------------------------

class PrivateLeagueMessages(unittest.TestCase):
    """ESPN private league returns a clear message about the link and paste."""

    def _load(self, ref: dict, status: int) -> dict:
        fetch_js = (
            f"function(url){{return Promise.resolve({{ok:false,status:{status},"
            "json:function(){return Promise.resolve({})}})}"
        )
        ref_json = json.dumps(ref)
        js = (
            f"const ref={ref_json};"
            f"const f={fetch_js};"
            "DL.load(ref,{fetch:f}).then(function(r){"
            "process.stdout.write(JSON.stringify(r));process.exit(0);"
            "}).catch(function(e){"
            "process.stdout.write(JSON.stringify({ok:false,err:String(e)}));"
            "process.exit(0);});"
        )
        return _run(js)

    def test_espn_401_message_mentions_paste(self):
        r = self._load({"platform": "espn", "id": "12345"}, 401)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "private")
        # Message must tell the user clearly: link can't be read, paste settings
        msg = r["message"].lower()
        self.assertTrue(
            "paste" in msg or "settings" in msg,
            f"Expected 'paste' or 'settings' in message: {r['message']}"
        )
        self.assertIn("settingsUrl", r)
        self.assertIsNotNone(r["settingsUrl"])

    def test_espn_403_message_mentions_paste(self):
        r = self._load({"platform": "espn", "id": "12345"}, 403)
        self.assertFalse(r["ok"])
        self.assertEqual(r["code"], "private")
        msg = r["message"].lower()
        self.assertTrue("paste" in msg or "settings" in msg)


if __name__ == "__main__":
    unittest.main()
