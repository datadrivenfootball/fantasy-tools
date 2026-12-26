"""Pasted auction draft results (JEG-1667; Jeremy, 2026-11-27: "Paste USO
XVIII"): app/draft/auction-paste.js and tools/draft_auction_paste.mjs.

Player matching is the live roster matcher (app/v2/roster-paste.js). The
invented sample mixes a one-line-per-sale table (tabs, pick numbers, manager
names, a keeper mark) and a sale spread over several lines, with a kicker,
a defense and a nickname.

The USO XVIII fixture is Jeremy's Yahoo draft results copy exactly as
pasted (2026-12-02): 180 picks, then Yahoo's nomination order table, and one
player (Tyreek Hill) missing from the projection list.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "draft_auction_paste"
SAMPLE = (FIX / "sample_ok.txt").read_text()
PLAYERS = json.loads((FIX / "players.json").read_text())
LEAGUE = ROOT / "tools" / "draft_leagues" / "uso-season-xviii-2026.json"
USO_RAW = FIX / "uso_xviii_2026_raw.txt"
USO_PLAYERS = json.loads((FIX / "uso_players.json").read_text())


def _node():
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    return node


def parse(text, players=None):
    js = ("const A=require('./app/draft/auction-paste.js');"
          f"process.stdout.write(JSON.stringify(A.parse({json.dumps(text)},"
          f"{json.dumps(PLAYERS if players is None else players)},{{budget:200}})))")
    return json.loads(subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT).stdout)


class ReadsTheSample(unittest.TestCase):
    def test_sales_costs_and_keepers(self):
        r = parse(SAMPLE)
        self.assertTrue(r["ok"], r["errors"])
        got = {s["key"]: (s["price"], s["keeper"]) for s in r["sales"]}
        self.assertEqual(got, {"202": (70, False), "201": (68, False), "301": (65, True), "302": (52, False),
                               "102": (31, False), "203": (1, False)})
        self.assertEqual([k["price"] for k in r["kdef"]], [2, 1])
        self.assertEqual(r["total"], 290)


class FailsClosed(unittest.TestCase):
    def _bad(self, extra, why):
        r = parse(SAMPLE + "\n" + extra)
        self.assertFalse(r["ok"])
        self.assertTrue(any(why in e["reason"] for e in r["errors"]), r["errors"])

    def test_cost_with_no_player(self):
        self._bad("Team Six\n$12", "cost with no player")

    def test_sold_twice(self):
        self._bad("9\tJosh Allen Buf - QB\tTeam Six\t$12", "sold twice")

    def test_missing_cost(self):
        self._bad("Josh Allen\nBuf - QB\nTeam Six", "no cost")

    def test_cost_over_budget(self):
        self._bad("9\tJosh Allen Buf - QB\tTeam Six\t$250", "outside")

    def test_unknown_player_cost_over_budget(self):
        self._bad("9\tZed Unknownson Det - WR\tTeam Six\t$250", "outside")

    def test_garbled_nomination_row(self):
        self._bad("Nomination Order\tTeam\tStarting Budget\n1\tTeam One\t$200\nTeam Two two hundred", "nomination")

    def test_name_that_fits_two_players_is_an_error_not_unread(self):
        # Opus review of aa52d6dc6: two WR Mike Williams, neither on MIA.
        two = PLAYERS + [{"player_key": 401, "name": "Mike Williams", "pos": "WR", "team": "NYJ"},
                         {"player_key": 402, "name": "Mike Williams", "pos": "WR", "team": "PIT"}]
        r = parse(SAMPLE + "\n9\tMike Williams (Mia - WR)\tTeam Six\t$5", two)
        self.assertFalse(r["ok"])
        self.assertEqual(r["unread"], [])
        self.assertTrue(any(e["reason"].startswith("ambiguous") and e["lineNo"] == SAMPLE.count("\n") + 2
                            for e in r["errors"]), r["errors"])

    def test_multi_line_sale_team_line_picks_between_two_players(self):
        # Delta review of 90f7d95f2: the bare name line is not ambiguous; the
        # next line's team decides, as at aa52d6dc6.
        two = PLAYERS + [{"player_key": 401, "name": "Mike Williams", "pos": "WR", "team": "NYJ"},
                         {"player_key": 402, "name": "Mike Williams", "pos": "WR", "team": "PIT"}]
        r = parse(SAMPLE + "\nMike Williams\nPit - WR\nTeam B\n$5", two)
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn(("402", 5), [(s["key"], s["price"]) for s in r["sales"]])
        self.assertEqual(r["unread"], [])

    def test_manager_line_named_like_two_players_is_not_a_sale(self):
        two = PLAYERS + [{"player_key": 401, "name": "Mike Williams", "pos": "WR", "team": "NYJ"},
                         {"player_key": 402, "name": "Mike Williams", "pos": "WR", "team": "PIT"}]
        r = parse(SAMPLE + "\nTee Higgins\nCin - WR\nMike Williams\n$9",
                  two + [{"player_key": 303, "name": "Tee Higgins", "pos": "WR", "team": "CIN"}])
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn(("303", 9), [(s["key"], s["price"]) for s in r["sales"]])
        self.assertNotIn("402", [s["key"] for s in r["sales"]])

    def test_unread_player_sold_twice(self):
        r = parse(SAMPLE + "\n9\tZed Foo Det - WR\tTeam Six\t$5\n10\tZed Foo Det - WR\tTeam Two\t$7")
        self.assertFalse(r["ok"])
        self.assertTrue(any(e["reason"] == "sold twice: Zed Foo" for e in r["errors"]), r["errors"])
        self.assertEqual([(u["name"], u["price"]) for u in r["unread"]], [("Zed Foo", 5)])

    def test_sale_after_the_nomination_table_is_not_a_sale(self):
        r = parse(SAMPLE + "\nNomination Order\tTeam\tStarting Budget\n1\tTeam One\t$200\n"
                  "9\tJosh Allen Buf - QB\tTeam Six\t$12")
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["sales"]), 6)


class NominationWarnings(unittest.TestCase):
    """Odd nomination rows are warnings, never a refusal."""

    def test_budget_over_league_and_repeated_or_missing_order(self):
        r = parse(SAMPLE + "\nNomination Order\tTeam\tStarting Budget\n1\tTeam One\t$9999\n"
                  "1\tTeam Two\t$200\n4\tTeam Three\t$200")
        self.assertTrue(r["ok"], r["errors"])
        reasons = [w["reason"] for w in r["warnings"]]
        self.assertIn("budget $9999 over the league budget $200", reasons)
        self.assertIn("order 1 repeated", reasons)
        self.assertIn("nomination order 2 missing", reasons)
        self.assertIn("nomination order 3 missing", reasons)
        self.assertEqual(len(reasons), 4)

    def test_clean_table_has_no_warnings(self):
        self.assertEqual(parse(USO_RAW.read_text(), USO_PLAYERS)["warnings"], [])


class UnknownPlayer(unittest.TestCase):
    """A sale of a player the list doesn't know is unread, never a refusal
    of the whole paste (2026-12-02, USO XVIII paste)."""

    def test_listed_as_unread_with_its_cost(self):
        r = parse(SAMPLE + "\n9\tZed Unknownson Det - WR\tTeam Six\t$12")
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(len(r["sales"]), 6)
        self.assertEqual([(u["name"], u["price"], u["keeper"]) for u in r["unread"]], [("Zed Unknownson", 12, False)])
        self.assertEqual(r["total"], 302)

    def test_unknown_over_several_lines_takes_its_cost(self):
        r = parse(SAMPLE + "\nZed Unknownson\nDet - WR\nTeam Six\n$12\nTeam Seven\n$3")
        self.assertEqual([(u["name"], u["price"]) for u in r["unread"]], [("Zed Unknownson", 12)])
        # The next stray cost still has no player before it.
        self.assertFalse(r["ok"])
        self.assertTrue(any("cost with no player" in e["reason"] for e in r["errors"]), r["errors"])


class UsoRawPaste(unittest.TestCase):
    """Jeremy's untouched Yahoo copy reads as pasted."""

    def setUp(self):
        self.r = parse(USO_RAW.read_text(), USO_PLAYERS)

    def test_reads_every_pick(self):
        r = self.r
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual((len(r["sales"]), len(r["kdef"]), len(r["unread"])), (158, 21, 1))
        self.assertEqual(r["total"], 2365)
        self.assertEqual(r["sales"][0]["name"], "Jahmyr Gibbs")
        self.assertEqual(r["sales"][0]["price"], 78)

    def test_unknown_player_is_unread(self):
        u = self.r["unread"]
        self.assertEqual([(x["name"], x["price"], x["lineNo"]) for x in u], [("Tyreek Hill", 1, 130)])

    def test_nomination_order_is_budgets_not_sales(self):
        teams = self.r["teams"]
        self.assertEqual([t["order"] for t in teams], list(range(1, 13)))
        self.assertTrue(all(t["budget"] == 200 for t in teams))
        self.assertEqual(teams[6]["team"], "Tiny Hands")
        last_pick = max(s["lineNo"] for s in self.r["sales"])
        self.assertTrue(all(t["lineNo"] > last_pick for t in teams))


class Tool(unittest.TestCase):
    def _run(self, text, source=None):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "paste.txt").write_text(text)
        players = [{"key": p["player_key"], "name": p["name"], "pos": p["pos"], "team": p["team"]}
                   for p in (PLAYERS if source is None else source)]
        (tmp / "players.json").write_text(json.dumps(players))
        out = subprocess.run([_node(), "tools/draft_auction_paste.mjs", "--in", str(tmp / "paste.txt"),
                              "--players", str(tmp / "players.json"), "--league", str(LEAGUE),
                              "--out", str(tmp / "uso.json")], capture_output=True, text=True, cwd=ROOT)
        return out, tmp / "uso.json"

    def test_writes_backtest_auction_file_without_team_names(self):
        out, f = self._run(SAMPLE)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = json.loads(f.read_text())
        self.assertEqual(len(rows), 6)
        self.assertEqual(set(rows[0]), {"name", "price", "keeper"})
        self.assertNotIn("Team", f.read_text())
        # 12 teams x 15 slots (QB, 2 RB, 3 WR, TE, FLEX, K, DEF, 5 BN).
        self.assertIn("Check: 8 sales read; a full draft is 180", out.stdout)

    def test_uso_raw_paste_saves_with_unread_listed(self):
        out, f = self._run(USO_RAW.read_text(), USO_PLAYERS)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = json.loads(f.read_text())
        self.assertEqual(len(rows), 159)
        self.assertIn({"name": "Tyreek Hill", "price": 1, "keeper": False, "unread": True}, rows)
        self.assertEqual(sum(1 for x in rows if x.get("unread")), 1)
        self.assertIn("Unread: line 130", out.stdout)
        self.assertIn("Nomination order: 12 teams, starting budgets $2400", out.stdout)
        self.assertNotIn("Check:", out.stdout)

    def test_refuses_on_error(self):
        out, f = self._run(SAMPLE + "\nTeam Six\n$12")
        self.assertEqual(out.returncode, 1)
        self.assertFalse(f.exists())


# Players with K and DEF for JEG-2214 tests.
_K_PLAYER = {"player_key": 901, "name": "Brandon Aubrey", "pos": "K", "team": "DAL"}
_DEF_PLAYER = {"player_key": 902, "name": "Detroit Lions", "pos": "DEF", "team": "DET"}
_KDEF_PLAYERS = PLAYERS + [_K_PLAYER, _DEF_PLAYER]

# A minimal paste with a RB, a listed K and a listed DEF all in multi-line format.
_MULTI_RB = "Bijan Robinson\nAtl - RB\n$60\n"
_MULTI_K = "Brandon Aubrey\nDal - K\n$2\n"
_MULTI_DEF = "Detroit Lions\nDet - DEF\n$3\n"


class ListedKDefMultiLine(unittest.TestCase):
    """JEG-2214: a listed kicker or defense in multi-line format must load
    without error; the sale goes to kdef (not sales), price and total are right.
    Before the fix, the team-hint line "Dal - K" was misread as a new player
    while the name line had already set a pending player, causing a parse error
    that blocked the whole paste.
    """

    def test_listed_kicker_multi_line_ok_in_kdef(self):
        """Listed K: name / 'Dal - K' / cost -> kdef, not sales, no error."""
        r = parse(_MULTI_RB + _MULTI_K, _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual([(k["text"], k["price"], k["keeper"]) for k in r["kdef"]], [("Brandon Aubrey", 2, False)])
        self.assertFalse(any(s["key"] == str(_K_PLAYER["player_key"]) for s in r["sales"]))
        self.assertEqual(r["total"], 62)

    def test_listed_def_multi_line_ok_in_kdef(self):
        """Listed DEF: name / 'Det - DEF' / cost -> kdef, not sales, no error."""
        r = parse(_MULTI_RB + _MULTI_DEF, _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual([(k["text"], k["price"], k["keeper"]) for k in r["kdef"]], [("Detroit Lions", 3, False)])
        self.assertFalse(any(s["key"] == str(_DEF_PLAYER["player_key"]) for s in r["sales"]))
        self.assertEqual(r["total"], 63)

    def test_listed_kicker_multi_line_kept(self):
        """Listed K marked Keeper still goes to kdef with keeper=True."""
        r = parse(_MULTI_RB + "Brandon Aubrey\nDal - K\nKeeper\n$2\n", _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(len(r["kdef"]), 1)
        self.assertTrue(r["kdef"][0]["keeper"])
        self.assertEqual(r["kdef"][0]["price"], 2)

    def test_listed_kicker_name_only_no_team_line(self):
        """K name line followed directly by cost (no team line) goes to sales.
        This is existing behavior: without the team-hint line, the parser
        matches the listed player by name and puts him in sales (pos='K').
        The fix does not change this path.
        """
        r = parse(_MULTI_RB + "Brandon Aubrey\n$2\n", _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        # Goes to sales with key 901, not kdef.
        self.assertEqual(len(r["kdef"]), 0)
        self.assertTrue(any(s["key"] == str(_K_PLAYER["player_key"]) for s in r["sales"]))
        self.assertEqual(r["total"], 62)

    def test_skill_no_cost_then_kicker_still_errors(self):
        """A skill player genuinely missing a cost before a listed kicker still errors."""
        r = parse("Bijan Robinson\nBrandon Aubrey\nDal - K\n$2\n", _KDEF_PLAYERS)
        self.assertFalse(r["ok"])
        self.assertTrue(any("no cost before the next player" in e["reason"] for e in r["errors"]), r["errors"])

    def test_all_three_in_full_paste_total_right(self):
        """Listed K and DEF both multi-line, plus a skill player: total covers all three."""
        r = parse(_MULTI_RB + _MULTI_K + _MULTI_DEF, _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(len(r["kdef"]), 2)
        self.assertEqual(len(r["sales"]), 1)
        self.assertEqual(r["total"], 65)  # 60 + 2 + 3

    def test_same_team_other_position_still_errors(self):
        """A listed DEF with no cost, then an unlisted same-team K (or the
        reverse), must error: the second player's cost is not the first's."""
        for text in ("Detroit Lions\nJake Bates\nDet - K\n$2\n", "Brandon Aubrey\nCowboys\nDal - DEF\n$2\n"):
            with self.subTest(text=text):
                r = parse(_MULTI_RB + text, _KDEF_PLAYERS)
                self.assertFalse(r["ok"])
                self.assertTrue(any("no cost before the next player" in e["reason"] for e in r["errors"]), r["errors"])

    def test_dst_team_line_confirms_listed_def(self):
        """'Det - D/ST' and 'Det - DST' name the same position as DEF."""
        for pos in ("D/ST", "DST"):
            with self.subTest(pos=pos):
                r = parse(_MULTI_RB + "Detroit Lions\nDet - " + pos + "\n$3\n", _KDEF_PLAYERS)
                self.assertTrue(r["ok"], r["errors"])
                self.assertEqual([(k["text"], k["price"]) for k in r["kdef"]], [("Detroit Lions", 3)])

    def test_cost_on_team_line(self):
        """Cost on the same line as the team hint ('Dal - K $2') is applied.
        This matches how skill players handle 'Atl - RB $60' on a single line."""
        r = parse(_MULTI_RB + "Brandon Aubrey\nDal - K $2\n", _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual([(k["text"], k["price"]) for k in r["kdef"]], [("Brandon Aubrey", 2)])
        self.assertEqual(r["total"], 62)

    def test_keeper_on_team_line(self):
        """Keeper mark on the team-hint line ('Dal - K Keeper') is captured.
        A silently lost keeper is worse than an error."""
        r = parse(_MULTI_RB + "Brandon Aubrey\nDal - K Keeper\n$2\n", _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(len(r["kdef"]), 1)
        self.assertTrue(r["kdef"][0]["keeper"], "keeper mark on team line must be preserved")
        # 'Dal - K K' (K as keeper abbreviation) also works
        r2 = parse(_MULTI_RB + "Brandon Aubrey\nDal - K K\n$2\n", _KDEF_PLAYERS)
        self.assertTrue(r2["ok"], r2["errors"])
        self.assertTrue(r2["kdef"][0]["keeper"])

    def test_kicker_who_changed_teams_is_confirmed_by_the_next_line(self):
        """JEG-2220: the list has today's team, the paste has the auction's. A
        "- K" line directly under the listed kicker's name is his."""
        for team in ("DAL", "FA", None):
            with self.subTest(listed_team=team):
                players = PLAYERS + [dict(_K_PLAYER, team=team)]
                r = parse(_MULTI_RB + "Brandon Aubrey\n\nJax - K\nTeam Six\n$1\n", players)
                self.assertTrue(r["ok"], r["errors"])
                self.assertEqual([(k["text"], k["price"], k["keeper"]) for k in r["kdef"]], [("Brandon Aubrey", 1, False)])
                self.assertEqual(r["total"], 61)

    def test_changed_team_kicker_keeps_mark_and_cost_on_the_team_line(self):
        r = parse(_MULTI_RB + "Brandon Aubrey\nJax - K Keeper $1\n", _KDEF_PLAYERS)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual([(k["price"], k["keeper"]) for k in r["kdef"]], [(1, True)])

    def test_changed_team_needs_the_line_directly_under_the_name(self):
        """With another line in between, the team line may be another kicker's."""
        r = parse(_MULTI_RB + "Brandon Aubrey\nTeam Six\nJax - K\n$1\n", _KDEF_PLAYERS)
        self.assertFalse(r["ok"])
        self.assertTrue(any("no cost before the next player" in e["reason"] for e in r["errors"]), r["errors"])

    def test_defense_team_mismatch_still_refuses(self):
        r = parse(_MULTI_RB + "Detroit Lions\nChi - DEF\n$3\n", _KDEF_PLAYERS)
        self.assertFalse(r["ok"])
        self.assertTrue(any("no cost before the next player" in e["reason"] for e in r["errors"]), r["errors"])

    def test_other_player_inline_before_kdef_line_errors_and_records_sale(self):
        """An inline 'Cam Little (Jax - K) $1' after a listed K with no cost:
        errors on the listed K and records Cam Little's sale in kdef."""
        r = parse(_MULTI_RB + "Brandon Aubrey\nCam Little (Jax - K) $1\n", _KDEF_PLAYERS)
        self.assertFalse(r["ok"])
        self.assertTrue(any("no cost before the next player" in e["reason"] for e in r["errors"]))
        self.assertEqual(len(r["kdef"]), 1)
        self.assertEqual(r["kdef"][0]["price"], 1)

    def test_multiline_wrong_player_then_kdef_line_errors_and_records_sale(self):
        """Multi-line unlisted player (Cam Little / Jax - K): Brandon Aubrey errors
        (no cost), the kdef sale is correctly recorded (same as old code)."""
        r = parse(_MULTI_RB + "Brandon Aubrey\nCam Little\nJax - K\n$1\n", _KDEF_PLAYERS)
        self.assertFalse(r["ok"])
        self.assertTrue(any("no cost before the next player" in e["reason"] for e in r["errors"]))
        self.assertEqual(len(r["kdef"]), 1)
        self.assertEqual(r["kdef"][0]["price"], 1)


class KeeperMarkOnTeamLine(unittest.TestCase):
    """JEG-2220: "Atl - RB Keeper" under a skill player's name kept its team
    and lost the mark, so a keeper's price was compared as if it had been bid."""

    def _bijan(self, text, players=None):
        r = parse(text, players)
        self.assertTrue(r["ok"], r["errors"])
        return [(s["name"], s["price"], s["keeper"]) for s in r["sales"]]

    def test_mark_is_kept(self):
        for line in ("Atl - RB Keeper", "Atl - RB (Keeper)", "Atl - RB K", "Atl - RB (K)", "(Atl - RB) Keeper", "3. Atl - RB K"):
            with self.subTest(line=line):
                self.assertEqual(self._bijan("Bijan Robinson\n" + line + "\n$60\n"), [("Bijan Robinson", 60, True)])

    def test_no_mark_is_not_a_keeper(self):
        for text in ("Bijan Robinson\nAtl - RB\n$60\n", "Bijan Robinson\nAtl - RB\nSpecial K\n$60\n",
                     "Bijan Robinson\nAtl - RB Special K\n$60\n"):
            with self.subTest(text=text):
                self.assertEqual(self._bijan(text), [("Bijan Robinson", 60, False)])

    def test_mark_does_not_reach_the_next_sale(self):
        got = self._bijan("Bijan Robinson\nAtl - RB Keeper\n$60\nJosh Allen\nBuf - QB\n$12\n")
        self.assertEqual(got, [("Bijan Robinson", 60, True), ("Josh Allen", 12, False)])


class HeadingAboveTheFirstSale(unittest.TestCase):
    """JEG-2220: a column heading was taken as the name for the first sale's
    "Atl - RB" line, which refused the paste."""

    def test_heading_is_not_a_player(self):
        r = parse("Draft Results\nPick Player Salary Team\nBijan Robinson\nAtl - RB\nTeam Six\n$60\n")
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual([(s["name"], s["price"]) for s in r["sales"]], [("Bijan Robinson", 60)])
        self.assertEqual(r["unread"], [])


class UsoOneItemPerLine(unittest.TestCase):
    """The real USO XVIII page rewritten one item per line, with every kicker
    listed under another team, as after a year of moves."""

    def test_reads_every_pick(self):
        lines, names = [], []
        for raw in USO_RAW.read_text().split("\n"):
            m = re.match(r"^(\d+\.)\t(.+?) \(([A-Za-z]+ - [A-Z/]+)\)\t(\$\d+)\t(.*)$", raw)
            if not m:
                lines.append(raw)
                continue
            lines += [m[2], m[3], m[5], m[4]]
            if m[3].endswith("- K"):
                names.append(m[2])
        self.assertGreater(len(names), 5)
        players = USO_PLAYERS + [{"player_key": 9000 + i, "name": n, "pos": "K", "team": "FA"} for i, n in enumerate(names)]
        r = parse("\n".join(lines), players)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual((len(r["sales"]), len(r["kdef"]), len(r["unread"])), (158, 21, 1))
        self.assertEqual(r["total"], 2365)


if __name__ == "__main__":
    unittest.main()
