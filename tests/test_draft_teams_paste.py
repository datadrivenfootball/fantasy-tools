"""The league's teams on Setup (JEG-2305): app/draft/index.html in headless Chromium.

1. Reading a page: tables, alternate lines, names only, the site's own page fixtures; emails dropped; wrong counts refused.
2. Putting it on the league: teams with players, keepers, budgets or a place in the order keep them, or nothing changes. Undo.
3. How a team is shown: four formats, every screen, auction and snake; no manager, two managers of the same name, "You".
4. Finding a team by either name, whatever is showing; a name two teams have is refused with the reason.
5. Saved: link, saved state, old links; a league without managers has neither field.
6. As drawn at 390, 1366 and 1920 px with long names; escaped; focus kept; no auction words in a snake draft.

Layouts: the ESPN settings page is a real paste (names replaced). The rosters pages are the site's own fixtures. The managers,
members and standings pages here are written from what those pages are known to list, except ESPN_MEMBERS: a real
members page's layout (2027-01-01) with every name made up.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tests.draft_app_fixture import bundle
from tests import test_draft_snake_board_render as board
from tests.test_draft_drafted import KEY
from tests.test_draft_snake_keepers import make

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"
SLOTS = {"QB": 1, "RB": 1, "WR": 1, "TE": 0, "FLEX": 0, "SUPERFLEX": 0, "K": 1, "DST": 0, "BN": 1}
TEAMS = ["Gridiron Goblins", "Fourth and Long", "End Zone Express", "Blitz Brigade"]
MANAGERS = ["Casey", "Morgan", "Riley", "Jordan"]
CODES = ["GOB", "4TH", "EZE", "BLTZ"]
PAIRS = [list(p) for p in zip(TEAMS, MANAGERS)]
FORMATS = {"t": "{t}", "m": "{m}", "tm": "{t} \u2013 {m}", "mt": "{m} \u2013 {t}"}
WIDTHS = (390, 1366, 1920)
AUCTION_WORDS = re.compile(r"\b(price|bid|budget|sale|sold|paid|auction)s?\b", re.I)
LONG = "Wwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwwww"


def rows(line, head=""):
    return head + "\n".join(line(t, m, c, i + 1) for i, (t, m, c) in enumerate(zip(TEAMS, MANAGERS, CODES)))


# The real ESPN members page, select all and copy: a cell a line, a second manager
# as its own row, a blank line before some teams, codes that are not all capitals.
ESPN_CODES = ["GOB", "Polo", "7", "BLTZ"]
ESPN_MEMBERS = ("Menu\nESPN\nMy Team\nLeague\nMembers\nOpposing Teams\n\n"
                + "\n\n".join(f"{t} ({c})\n{m}{m if i == 0 else ''}" for i, (t, m, c) in enumerate(zip(TEAMS, MANAGERS, ESPN_CODES)) if i != 2)
                + "\nGet Another Team\n\nLeague MembersSome League\n#\nABBRV\nTEAM NAME\nMANAGER NAME\nEMAIL\nSTATUS\nACTION\n"
                + "\n".join(f"{i + 1}\n{c}\n" + ("\n" if i == 1 else "") + f"{t}\n{m}\nSend Email\nJoined"
                            + ("\nSam\nSend Email\nJoined" if i == 0 else "") + ("\nADD 2ND MANAGERREMOVE MANAGER" if i == 2 else "")
                            for i, (t, m, c) in enumerate(zip(TEAMS, MANAGERS, ESPN_CODES)))
                + "\nSubmit Manager Info and/or Send InvitesCancel\nESPN.com | Member Services | Fantasy Games | Help\n\nFantasy Chat\n")

# name: (page, managers expected)
PAGES = {
    "rank, team, manager": (rows(lambda t, m, c, i: f"{i}\t{t}\t{m}", "Rank\tTeam\tManager\n"), True),
    "ESPN members, with codes, emails and status": (rows(lambda t, m, c, i: f"{i}\t{c}\t{t}\t{m}\t{m.lower()}@example.com\tJoined", "TM#\tABBRV\tTEAM NAME\tMANAGER NAME\tEMAIL\tMANAGER STATUS\n"), True),
    "ESPN members, a real page's layout": (ESPN_MEMBERS, True),
    "Yahoo managers, cells over several lines, menus around": ("Home\nLeague\nPlayers\nTeam\tManager\tEmail\tMoves\n" + rows(lambda t, m, c, i: f"{i}.\nTeam logo\n{t}\n{m}\n{m.lower()}@example.com\t0\t0") + "\nHelp\nPrivacy", True),
    "manager first": (rows(lambda t, m, c, i: f"{m}\t{t}", "Manager\tTeam\n"), True),
    "Sleeper, handles under teams, menus around": ("Sleeper\nLEAGUE\nTEAM\n" + rows(lambda t, m, c, i: f"{t}\n@{m}\n0-0") + "\nChat", True),
    "alternate lines under both headings": (rows(lambda t, m, c, i: f"{t}\n{m}", "Team\nManager\n"), True),
    "alternate lines, an email under each": (rows(lambda t, m, c, i: f"{t}\n{m}\n{m.lower()}@example.com"), True),
    "alternate lines with codes": (rows(lambda t, m, c, i: f"{t} ({c})\n{m}"), True),
    "code on its own line": (rows(lambda t, m, c, i: f"{t}\n{c}\n{m}"), True),
    "wide gaps, no heading": (rows(lambda t, m, c, i: f"{t}    {m}"), True),
    "one line with a dash": (rows(lambda t, m, c, i: f"{t} - {m}"), True),
    "manager in brackets": (rows(lambda t, m, c, i: f"{t} ({m})"), True),
    "standings, division and no manager": (rows(lambda t, m, c, i: f"{i}\t{t}\tEast\t0-0-0\t{i}", "Rank\tTeam\tDivision\tW-L-T\tWaiver\n"), False),
    "names only": ("\n".join(TEAMS), False),
    "numbered names": (rows(lambda t, m, c, i: f"{i}. {t}"), False),
}

READ = "([text, want, known]) => DraftTeams.read(text, want, { known: known || [], rows: DraftApp.app.bundle.players.map(p => ({ player_key: p.key, name: p.name, pos: p.pos, team: p.team })) })"
WIDE = """() => { const out = []; if (document.documentElement.scrollWidth > innerWidth) out.push('page ' + document.documentElement.scrollWidth);
  document.querySelectorAll('header *, #app *').forEach(e => { if (e.closest('.tw,.snake-grid-wrap,nav,.sr') && !e.matches('.tw,.snake-grid-wrap')) return;
    const r = e.getBoundingClientRect(); if (r.width && r.right > innerWidth + 1) out.push(e.tagName + '.' + e.className + '#' + e.id); }); return out.slice(0, 5); }"""


def auction(picks=(), names=None, managers=None, **league) -> dict:
    names = names or ["Team %d" % (i + 1) for i in range(4)]
    teams = [{"name": n, "budget": 100} for n in names]
    for t, m in zip(teams, managers or []):
        if m:
            t["manager"] = m
    return {"v": 1, "me": 0, "overrides": {}, "picks": [[KEY.get(p[0], p[0])] + list(p[1:]) for p in picks],
            "league": {"name": "L", "budget": 100, "minBid": 1, "slots": SLOTS, "teams": teams, **league}}


def snake(managers=MANAGERS, names=TEAMS, live=5, keepers=None, **league) -> dict:
    st = make(len(names), keepers if keepers is not None else [(KEY["QB Player 02"], 1, 4)], live=live, names=names)
    for t, m in zip(st["league"]["teams"], managers or []):
        if m:
            t["manager"] = m
    st["league"].update(league)
    return st


SALES = [["RB Player 01", 1, 40], ["WR Player 01", 2, 30], ["QB Player 01", 0, 20], ["K Player 01", 3, 2, 2]]


class TeamsPaste(unittest.TestCase):
    setUpClass = classmethod(board.SnakeBoardPage.setUpClass.__func__)
    tearDownClass = classmethod(board.SnakeBoardPage.tearDownClass.__func__)
    open = board.SnakeBoardPage.open
    state = board.SnakeBoardPage.state
    picks = board.SnakeBoardPage.picks
    saved = board.SnakeBoardPage.saved

    def go(self, page, view):
        page.evaluate("document.activeElement.blur()")
        page.click("nav [data-view=%s]" % view)

    def setup_page(self, state, **kw):
        page = self.open(state=state, **kw)
        self.go(page, "setup")
        page.wait_for_selector("#teams-paste")
        return page

    def teams(self, page):
        return [[t["name"], t.get("manager", "")] for t in self.state(page)["league"]["teams"]]

    def paste(self, page, text):
        page.fill("#teams-paste", text)
        page.click("#teams-read")
        return page.inner_text("#teams-msg")

    # ------------------------------------------------------------------ 1
    def test_every_layout_is_read(self):
        page = self.open(state=auction())
        for name, (text, managers) in PAGES.items():
            with self.subTest(name):
                got = page.evaluate(READ, [text, 4, None])
                self.assertEqual(got, {"teams": [{"name": t, "manager": m if managers else ""} for t, m in PAIRS]})
                wrong = page.evaluate(READ, [text, 6, None])
                self.assertRegex(wrong.get("error", ""), "Found (4 teams, and this league has 6|(4|8|12) names, and this league has 6 teams)[.]|No list of 6 teams was found")

    def test_the_sites_own_pages(self):
        page = self.open(state=auction())
        real = page.evaluate(READ, [(FIX / "draft_league/espn_settings_paste-real.txt").read_text(), 12, None])["teams"]
        self.assertEqual((len(real), real[0], real[11]), (12, {"name": "Cig Pope", "manager": "Member One"}, {"name": "Darty in the USA", "manager": "Member Eleven"}))
        self.assertEqual(real[5], {"name": "Luther Burstyn", "manager": ""})  # our own team is not in ESPN's list of opponents
        result = page.evaluate(READ, [(FIX / "draft_auction_paste/uso_xviii_2026_raw.txt").read_text(), 12, None])["teams"]
        self.assertEqual((result[0]["name"], result[11]["name"]), ("Hurts Donut", "Amon-Ra Martyr Brown"))
        table = [r.split("|") for r in json.loads((ROOT / "app/next/players-table-1.json").read_text())]
        people = [{"name": r[0], "pos": r[1], "team": r[2], "player_key": r[3]} for r in table]
        for name, n, manager in (("sleeper-14team", 14, "manager0"), ("espn-10team", 10, ""), ("yahoo-12team-superflex", 12, "")):
            with self.subTest(name):
                text = (FIX / "paste_defaults" / (name + ".txt")).read_text()
                got = page.evaluate("([t, n, rows]) => DraftTeams.read(t, n, { rows })", [text, n, people])["teams"]
                self.assertEqual((len(got), got[0], got[1]["name"]), (n, {"name": "Gridiron Gurus", "manager": manager}, "Taco Tuesday"))
                short = page.evaluate("([t, n, rows]) => DraftTeams.read(t, n, { rows })", [text, n + 2, people])
                self.assertIn("Found %d teams, and this league has %d" % (n, n + 2), short["error"])

    def test_what_is_not_a_list_of_teams_is_refused(self):
        page = self.open(state=auction())
        said = lambda text, want=4: page.evaluate(READ, [text, want, None]).get("error", "read")
        self.assertIn("Paste the page first", said("  \n "))
        self.assertIn("No list of 4 teams", said("hello there"))
        self.assertIn("No list of 12 teams", said((FIX / "draft_league/yahoo_settings_paste-real.txt").read_text(), 12))
        self.assertIn("players, not teams", said("RB Player 01\nRB Player 02\nWR Player 01\nWR Player 02"))
        self.assertIn("more than once", said("Dogs\nDogs\nCats\nBirds"))
        self.assertIn("names the 3 other teams but not your own", said("ESPN\nOpposing Teams\n" + "\n".join("%s (%s)\n%s" % (t, c, m) for t, m, c in list(zip(TEAMS, MANAGERS, CODES))[:3]) + "\nGet Another Team"))

    def test_twice_as_many_names_asks_which_are_managers(self):
        """Eight bare names in a league of four: four teams and managers, or a league of eight. Never guessed."""
        page = self.open(state=auction())
        read = lambda text, want, pairs=None: page.evaluate("([t, n, pairs]) => DraftTeams.read(t, n, { pairs })", [text, want, pairs])
        self.assertEqual(read("Team\nGridiron Goblins\nFourth and Long\nEnd Zone Express\nBlitz Brigade", 2), {"ask": 4})
        bare = "\n".join("%s\n%s" % (t, m) for t, m in PAIRS)
        self.assertEqual(read(bare, 4), {"ask": 8})
        self.assertEqual(read(bare, 4, "tm")["teams"], [{"name": t, "manager": m} for t, m in PAIRS])
        self.assertEqual(read(bare, 4, "mt")["teams"], [{"name": m, "manager": t} for t, m in PAIRS])
        self.assertEqual(len(read(bare, 8)["teams"]), 8)
        for state in (auction(), snake(None, ["Team 1", "Team 2", "Team 3", "Team 4"], live=0, keepers=[])):
            for answer, want in (("tm", PAIRS), ("mt", [[m, t] for t, m in PAIRS]), ("no", None)):
                with self.subTest(answer=answer, snake="snake" in state):
                    page = self.setup_page(state, width=390)
                    before = self.teams(page)
                    self.assertIn("8 names, and this league has 4 teams", self.paste(page, bare))
                    self.assertEqual(self.teams(page), before)
                    self.assertFalse(page.evaluate("document.documentElement.scrollWidth > innerWidth"))
                    page.focus("#teams-ask-" + answer)
                    page.keyboard.press("Enter")
                    self.assertEqual(self.teams(page), want or before)
                    self.assertEqual(page.evaluate("document.activeElement.id"), "teams-read")
                    self.assertEqual(page.locator("#teams-ask-tm").count(), 0)
                    if not want:
                        self.assertIn("8 teams, and this league has 4", page.inner_text("#teams-msg"))
                        self.assertEqual(page.input_value("#teams-paste"), bare)

    def test_short_names_in_capitals_are_not_codes(self):
        page = self.open(state=auction())
        read = lambda text, want: page.evaluate(READ, [text, want, None])
        want = {"teams": [{"name": "DOGS", "manager": "Alex"}, {"name": "CATS", "manager": "Blair"}]}
        for text in ("Team\nManager\nDOGS\nAlex\nCATS\nBlair", "Team\tManager\nDOGS\tAlex\nCATS\tBlair", "DOGS\tAlex\nCATS\tBlair", "1. DOGS\tAlex\n2. CATS\tBlair", "DOGS (Alex)\nCATS (Blair)"):
            with self.subTest(text):
                self.assertEqual(read(text, 2), want)
        capitals = {"teams": [{"name": "DOGS", "manager": "ALEX"}, {"name": "CATS", "manager": "BLAIR"}]}
        for text in ("Team\nManager\nDOGS\nALEX\nCATS\nBLAIR", "DOGS\tALEX\nCATS\tBLAIR", "DOGS (ALEX)\nCATS (BLAIR)"):
            with self.subTest(text):
                self.assertEqual(read(text, 2), capitals)
        self.assertEqual(read("Manager\nTeam\nALEX\nThe Dogs\nBLAIR\nThe Cats", 2)["teams"][0], {"name": "The Dogs", "manager": "ALEX"})
        for text in ("DOG\tThe Dogs\nCAT\tThe Cats", "The Dogs (DOG)\nThe Cats (CAT)"):  # these are codes
            with self.subTest(text):
                self.assertEqual(read(text, 2)["teams"][0], {"name": "The Dogs", "manager": ""})

    def test_pairs_are_never_read_in_threes(self):
        page = self.open(state=auction())
        for head in ("Team\nManager\n", ""):
            for names in ("Alpha Wolves\nAlex\nBeta Bears\nBlair\nGamma Goats\nCasey", "DOGS\nALEX\nCATS\nBLAIR\nGOATS\nCASEY"):
                self.assertIn("error", page.evaluate(READ, [head + names, 2, None]))

    def test_managers_are_never_read_as_more_teams(self):
        page = self.open(state=auction())
        for text in ("Team\nManager\nOX\nTaylor\nHawks\nDrew", "Wolves\nMorgan\nx@example.com\nRams\nJo\ny@example.com", "The Dogs\nDOG\nJAMIE\nThe Cats\nCAT\nREESE"):
            with self.subTest(text):
                self.assertIn("error", page.evaluate(READ, [text, 6 if "DOG" in text else 4, None]))
                self.assertEqual(len(page.evaluate(READ, [text, 2, None])["teams"]), 2)

    def test_the_league_tells_which_line_is_the_team(self):
        page = self.open(state=auction())
        text = "\n".join("%s\n%s" % (m, t) for t, m in PAIRS)
        self.assertEqual(page.evaluate(READ, [text, 4, [{"name": t} for t in TEAMS]])["teams"][0], {"name": TEAMS[0], "manager": "Casey"})

    # ------------------------------------------------------------------ 2
    def test_paste_on_setup_shows_what_was_read_and_undoes(self):
        for kind, state in (("auction", auction()), ("snake", snake(None, ["Team 1", "Team 2", "Team 3", "Team 4"], live=0, keepers=[]))):
            for width in WIDTHS:
                with self.subTest(kind=kind, width=width):
                    page = self.setup_page(state, width=width)
                    before = self.teams(page)
                    boxes = page.evaluate("['league-paste', 'teams-paste'].map(i => document.getElementById(i).getBoundingClientRect()).map(r => [r.left, r.top])")
                    self.assertEqual(boxes[0][1] == boxes[1][1], width > 700)  # side by side, or one under the other
                    said = self.paste(page, PAGES["ESPN members, with codes, emails and status"][0])
                    self.assertIn("Read 4 teams and their managers. Now choose My team in Settings", said)
                    self.assertEqual("check the draft order" in said, kind == "snake")
                    self.assertEqual(page.eval_on_selector_all("#teams-got li", "l => l.map(e => e.textContent)"), ["%s %s" % (t, m) for t, m in PAIRS])
                    self.assertEqual(self.teams(page), PAIRS)
                    self.assertEqual(page.input_value("#tg-2"), "Riley")
                    self.assertEqual(page.input_value("#teams-paste"), "")
                    self.assertEqual(page.evaluate("document.activeElement.id"), "teams-read")
                    self.assertNotIn("@", json.dumps(self.saved(page)))
                    self.assertNotIn("example.com", page.content())
                    page.click("#teams-undo")
                    self.assertEqual(self.teams(page), before)
                    self.assertIn("back as they were", page.inner_text("#teams-msg"))
                    self.assertEqual(self.saved(page)["league"], page.evaluate("s => JSON.parse(JSON.stringify(DraftCore.normalizeState(s))).league", state))

    def test_a_wrong_count_changes_nothing(self):
        page = self.setup_page(auction(SALES, TEAMS))
        before = self.state(page)
        text = "Team\tManager\nA\tB\nC\tD\nE\tF"
        self.assertIn("Found 3 teams, and this league has 4.", self.paste(page, text))
        self.assertIn("Nothing changed.", page.inner_text("#teams-msg"))
        self.assertEqual(self.state(page), before)
        self.assertEqual(page.input_value("#teams-paste"), text)
        self.assertEqual(page.locator("#teams-undo").count(), 0)

    def test_teams_with_players_are_matched_by_name_never_by_place(self):
        shuffled = "Team\tManager\n" + "\n".join("\t".join(PAIRS[i]) for i in (2, 0, 3, 1))
        for kind, state in (("auction", auction(SALES, TEAMS)), ("snake", snake(None))):
            with self.subTest(kind):
                page = self.setup_page(state)
                picks = self.picks(page)
                said = self.paste(page, shuffled)
                self.assertNotIn("My team", said)
                self.assertEqual((self.teams(page), self.picks(page)), (PAIRS, picks))

    def test_players_keepers_and_budgets_refuse_an_unclear_page(self):
        text = PAGES["rank, team, manager"][0]
        rich = auction()
        rich["league"]["teams"][1]["budget"] = rich["league"]["teams"][2]["budget"] = 120
        cases = {"sales": (auction(SALES[:3]), "Team 1, Team 2 and Team 3 have players already"), "one keeper": (auction([["RB Player 01", 1, 4, 2]]), "Team 2 has players already"),
                 "budgets": (rich, "Team 2 and Team 3 have players or a changed budget already"), "snake": (snake(None, ["Team 1", "Team 2", "Team 3", "Team 4"]), "Team 1, Team 2, Team 3 and 1 other have players already")}
        for name, (state, why) in cases.items():
            with self.subTest(name):
                page = self.setup_page(state)
                before = self.state(page)
                said = self.paste(page, text)
                self.assertIn(why, said)
                self.assertIn("Nothing changed.", said)
                self.assertEqual(self.state(page), before)
                if name == "snake":
                    self.assertIsNone(AUCTION_WORDS.search(said))
        # Named the way the message says to, the same page is read.
        page = self.setup_page(cases["one keeper"][0])
        self.paste(page, text)
        page.fill("#tn-1", "blitz brigade")
        page.keyboard.press("Tab")
        page.wait_for_timeout(50)
        self.paste(page, text)
        self.assertEqual((self.teams(page)[1], self.picks(page)[0][1]), (["Blitz Brigade", "Jordan"], 1))
        self.assertEqual(sorted(self.teams(page)), sorted(PAIRS))

    def test_a_renamed_team_is_known_by_its_manager_or_by_being_the_last_one_left(self):
        page = self.setup_page(auction(SALES, ["Old Name"] + TEAMS[1:], MANAGERS))
        self.paste(page, "Team\tManager\n" + "\n".join("\t".join(p) for p in reversed(PAIRS)))
        self.assertEqual(self.teams(page), PAIRS)
        page = self.setup_page(auction(SALES, ["Old Name"] + TEAMS[1:]))
        self.paste(page, "\n".join(reversed(TEAMS)))
        self.assertEqual(self.teams(page), [[t, ""] for t in TEAMS])
        page = self.setup_page(auction(SALES, MANAGERS))  # loaded with the managers' names on the teams
        self.paste(page, "Team\tManager\n" + "\n".join("\t".join(p) for p in reversed(PAIRS)))
        self.assertEqual(self.teams(page), PAIRS)
        page = self.setup_page(auction(SALES, TEAMS, MANAGERS))  # a page without managers, or of managers only, loses nothing
        for text in ("\n".join(TEAMS), "\n".join(MANAGERS)):
            self.paste(page, text)
            self.assertEqual(self.teams(page), PAIRS)

    def test_an_order_set_for_named_teams_is_not_scrambled(self):
        state = snake(None, live=0, keepers=[])
        state["snake"]["draftOrder"] = [2, 0, 1, 3]
        page = self.setup_page(state)
        self.assertIn("have a place in the draft order", self.paste(page, "A1\nB1\nC1\nD1"))
        self.assertEqual(self.teams(page), [[t, ""] for t in TEAMS])

    def test_undo_goes_when_a_name_changes_and_keeps_later_sales(self):
        page = self.setup_page(auction())
        self.paste(page, PAGES["alternate lines under both headings"][0])
        page.evaluate("k => { DraftApp.select(k); DraftApp.setBid('7'); DraftApp.sell(2); }", KEY["RB Player 01"])
        page.click("#teams-undo")
        self.assertEqual((self.teams(page)[2][0], self.picks(page)), ("Team 3", [[KEY["RB Player 01"], 2, 7]]))
        page = self.setup_page(auction())
        self.paste(page, PAGES["alternate lines under both headings"][0])
        page.fill("#tg-0", "Someone Else")
        page.keyboard.press("Tab")
        page.wait_for_timeout(50)
        self.assertEqual(page.locator("#teams-undo").count(), 0)

    def test_rows_edit_both_names_and_keep_the_focus(self):
        for state in (auction(), snake(None)):
            page = self.setup_page(state, width=390)
            page.click("#tn-1")
            page.keyboard.press("ControlOrMeta+a")
            page.keyboard.type("Fourth and Long")
            page.keyboard.press("Tab")
            page.wait_for_timeout(50)
            self.assertEqual(page.evaluate("document.activeElement.id"), "tg-1")
            page.keyboard.type("Morgan morgan@example.com")
            page.keyboard.press("Tab")
            page.wait_for_timeout(50)
            self.assertEqual(page.evaluate("document.activeElement.id"), "tb-dn-1" if "snake" not in state else "tn-2")
            self.assertEqual(self.teams(page)[1], ["Fourth and Long", "Morgan"])
            page.fill("#tn-1", "  ")  # a team always has a name
            page.click("#teams-read")  # the press that leaves the field still counts
            page.wait_for_timeout(50)
            self.assertEqual((page.input_value("#tn-1"), page.inner_text("#teams-msg")), ("Fourth and Long", "Paste the page first. Nothing changed."))
            page.select_option("#teams-as", "m")
            self.assertEqual(self.state(page)["league"]["teamsAs"], "m")

    def test_reading_the_settings_again_keeps_managers(self):
        text = (FIX / "draft_league/espn_settings_paste-real.txt").read_text()
        page = self.setup_page(auction())
        page.fill("#league-paste", text)
        page.click("[data-act=read-paste]")
        self.assertIn("and 11 managers", self.paste(page, text))
        page.select_option("#teams-as", "tm")
        page.fill("#league-paste", text)
        page.click("[data-act=read-paste]")
        league = self.state(page)["league"]
        self.assertEqual((league["teams"][0]["manager"], league["teamsAs"]), ("Member One", "tm"))

    # ------------------------------------------------------------------ 3
    def test_every_screen_shows_the_chosen_format(self):
        views = {"auction": {"board": ["#last-sale", "#maxbids", "#sales"], "sold": ["#drafted-list"], "rosters": [".teams", ".rs"], "setup": ["[data-lg=me]", "#kp-list"]},
                 "snake": {"board": ["#snake-grid", "#last-pick"], "sold": ["#sold-table", "#sold-team-sel"], "rosters": [".teams", ".rs"], "values": ["#app"], "setup": ["[data-lg=me]", "#snake-at-0", "#kp-list"]}}
        text = "s => [...document.querySelectorAll(s)].map(e => e.textContent + ' ' + [...e.querySelectorAll('input,[aria-label],[title]')].map(x => (x.value || '') + '|' + (x.getAttribute('aria-label') || '') + '|' + (x.title || '')).join(' ')).join(' ')"
        for kind in views:
            state = auction(SALES, TEAMS, MANAGERS) if kind == "auction" else snake()
            page = self.setup_page(state)
            for fmt, shape in FORMATS.items():
                self.go(page, "setup")
                page.select_option("#teams-as", fmt)
                want = [shape.format(t=t, m=m) for t, m in PAIRS]
                for view, parts in views[kind].items():
                    self.go(page, view)
                    if view == "values":
                        page.fill("#vq", "Player 01")
                    for part in parts:
                        with self.subTest(kind=kind, fmt=fmt, part=view + " " + part):
                            got = page.evaluate(text, part)
                            shown = [w for w in want if w in got]
                            self.assertTrue(shown, got[:300])
                            for w, (t, m) in zip(want, PAIRS):  # and never the other name alone or another shape
                                rest = got.replace(w, "")
                                self.assertNotRegex(rest, r"\b(%s|%s)\b" % (t, m))

    def test_labels(self):
        page = self.open(state=auction())
        label = lambda teams, as_: page.evaluate("([teams, teamsAs]) => { const l = DraftCore.normalizeLeague({ teams, teamsAs }); return l.teams.map((t, i) => DraftCore.teamLabel(l, i)); }", [teams, as_])
        teams = [{"name": "Dogs", "manager": "Pat"}, {"name": "Cats"}, {"name": "Birds", "manager": "pat"}, {"name": "robin", "manager": "Robin"}]
        self.assertEqual(label(teams, None), ["Dogs", "Cats", "Birds", "robin"])
        self.assertEqual(label(teams, "tm"), ["Dogs \u2013 Pat", "Cats", "Birds \u2013 pat", "robin"])
        self.assertEqual(label(teams, "mt"), ["Pat \u2013 Dogs", "Cats", "pat \u2013 Birds", "robin"])
        self.assertEqual(label(teams, "m"), ["Pat \u2013 Dogs", "Cats", "pat \u2013 Birds", "robin"])  # two Pats: both names
        self.assertEqual(label([{"name": "Dogs", "manager": "A"}, {"name": "Dogs", "manager": "B"}], None), ["Dogs \u2013 A", "Dogs \u2013 B"])

    def test_you_stays_you_and_messages_use_the_format(self):
        page = self.open(state=auction(SALES, TEAMS, MANAGERS, teamsAs="m"))
        page.evaluate("k => { DraftApp.select(k); DraftApp.setBid('5'); DraftApp.sell(1); }", KEY["RB Player 02"])
        self.assertIn("to Morgan.", page.evaluate("DraftApp.app.toast"))
        page.evaluate("k => { DraftApp.select(k); DraftApp.setBid('99'); DraftApp.sell(1); }", KEY["RB Player 03"])
        self.assertIn("Over Morgan\u2019s max bid", page.inner_text("#refusal-reason"))
        self.go(page, "sold")
        self.assertIn("You", page.eval_on_selector_all("#drafted-list .tm input", "l => l.map(e => e.value)"))
        self.go(page, "rosters")
        self.assertEqual(page.inner_text(".rt.me .c-name"), "You")
        self.assertNotIn("Casey", page.inner_text("#rosters"))
        page = self.open(state=snake(teamsAs="tm", live=1))
        self.assertIn("(us)", page.inner_text("#snake-grid .sg-me").lower())
        self.assertIn("Fourth and Long \u2013 Morgan", page.inner_text("#snake-pick") + page.inner_text("#block"))

    # ------------------------------------------------------------------ 4
    def test_either_name_finds_the_team_whatever_is_showing(self):
        for fmt in FORMATS:
            for typed in ("riley", "End Zone Express", "end zone express - riley", "Riley \u2013 End Zone Express"):
                with self.subTest(fmt=fmt, typed=typed):
                    page = self.open(state=auction([], TEAMS, MANAGERS, teamsAs=fmt))
                    page.evaluate("k => DraftApp.select(k)", KEY["RB Player 01"])
                    page.fill("#sold-price", "7")
                    page.fill("#sold-tm", typed)
                    page.keyboard.press("Enter")
                    self.assertEqual(self.picks(page), [[KEY["RB Player 01"], 2, 7]])
                    self.go(page, "sold")
                    page.fill("#add-pl", "RB Player 02"); page.keyboard.press("Enter")
                    page.fill("#add-tm", typed); page.keyboard.press("Enter")
                    page.fill("#add-price", "3"); page.keyboard.press("Enter")
                    self.assertEqual(self.picks(page)[1], [KEY["RB Player 02"], 2, 3])
                    page.fill("#show-tm", typed); page.keyboard.press("Enter")
                    self.assertEqual(page.evaluate("DraftApp.app.soldTeam"), "2")
        page = self.open(state=auction([], TEAMS, MANAGERS, teamsAs="t"))  # typed, then Save without choosing from the list
        page.evaluate("k => DraftApp.select(k)", KEY["RB Player 01"])
        page.fill("#sold-price", "7")
        page.fill("#sold-tm", "jord")
        page.click("[data-act=save-sale]")
        self.assertEqual(self.picks(page), [[KEY["RB Player 01"], 3, 7]])

    def test_keepers_by_either_name(self):
        for fmt in FORMATS:
            for kind, state in (("auction", auction([], TEAMS, MANAGERS, teamsAs=fmt)), ("snake", snake(live=0, keepers=[], teamsAs=fmt))):
                with self.subTest(fmt=fmt, kind=kind):
                    page = self.setup_page(state)
                    page.evaluate("document.querySelector('#kp-more').open = true")
                    page.fill("#kp-paste", "RB Player 01, Riley, 1\nRB Player 02, blitz brigade, 2\nRB Player 03, me, 3\nRB Player 04, Morgan - Fourth and Long, 4")
                    page.click("#kp-paste-add")
                    self.assertEqual([p[1] for p in self.picks(page)], [2, 3, 0, 1], page.inner_text("#kp-paste-msg"))
                    page.fill("#kp-pl", "WR Player 05"); page.keyboard.press("Enter")
                    page.fill("#kp-tm", "jordan"); page.keyboard.press("Enter")
                    page.keyboard.type("5"); page.keyboard.press("Enter")
                    self.assertEqual(self.picks(page)[-1][:2], [KEY["WR Player 05"], 3])

    def test_a_name_two_teams_have_is_refused(self):
        names, managers = ["Casey", "Fourth and Long", "End Zone Express", "Blitz Brigade"], ["Drew", "Casey", "Pat Smith", "Pat Jones"]
        for typed in ("casey", "pat"):  # one team's name and another's manager; two managers called Pat
            with self.subTest(typed):
                page = self.open(state=auction([], names, managers))
                page.evaluate("k => DraftApp.select(k)", KEY["RB Player 01"])
                page.fill("#sold-price", "7")
                page.fill("#sold-tm", typed)
                self.assertIn("fits 2 teams", page.inner_text("#sold-tm-list"))
                page.keyboard.press("Enter")
                self.assertEqual(self.picks(page), [])
                page.click("[data-act=save-sale]")
                self.assertIn("\u201c%s\u201d fits 2 teams. Pick the team" % typed, page.inner_text("#toast"))
                self.assertEqual(self.picks(page), [])
                page.fill("#sold-tm", typed)
                page.keyboard.press("ArrowDown"); page.keyboard.press("ArrowDown"); page.keyboard.press("Enter")  # choosing one is not a guess
                self.assertEqual(self.picks(page)[0][1], 1 if typed == "casey" else 3)
                self.go(page, "sold")
                page.fill("#add-pl", "RB Player 02"); page.keyboard.press("Enter")
                page.fill("#add-tm", typed); page.keyboard.press("Enter")
                self.assertIn("fits 2 teams", page.inner_text("#add-tm-list"))
                self.go(page, "setup")
                page.evaluate("document.querySelector('#kp-more').open = true")
                page.fill("#kp-paste", "WR Player 03, %s, 2" % typed)
                page.click("#kp-paste-add")
                self.assertIn("More than one team matches", page.inner_text("#kp-paste-errors"))
                self.assertEqual(len(self.picks(page)), 1)

    def test_a_whole_name_beats_part_of_another(self):
        page = self.open(state=auction([], ["Caseys Crew", "B", "C", "D"], ["Drew", "Casey", "", ""]))
        page.evaluate("k => DraftApp.select(k)", KEY["RB Player 01"])
        page.fill("#sold-price", "7")
        page.fill("#sold-tm", "casey")
        page.keyboard.press("Enter")
        self.assertEqual(self.picks(page)[0][1], 1)

    # ------------------------------------------------------------------ 5
    def test_link_and_saved_state(self):
        for state in (auction(SALES, TEAMS, MANAGERS, teamsAs="mt"), snake(teamsAs="mt")):
            page = self.open(state=state)
            want = self.state(page)
            self.assertEqual(self.saved(page), want)
            self.assertEqual((want["league"]["teamsAs"], want["league"]["teams"][1]["manager"]), ("mt", "Morgan"))
            token = page.evaluate("DraftApp.app.latestSave()")
            self.assertEqual(page.evaluate("localStorage.getItem('ddf:draft')"), token)
            again = self.open(fragment="#s=" + token)
            self.assertEqual(self.state(again), want)
            self.assertIn("Morgan \u2013 Fourth and Long".lower(), again.inner_text("#app").lower())

    def test_an_old_state_gains_nothing(self):
        page = self.open(state=auction(SALES))
        league = self.saved(page)["league"]
        self.assertNotIn("teamsAs", league)
        self.assertTrue(all(sorted(t) == ["budget", "name"] for t in league["teams"]))
        clean = page.evaluate("DraftCore.normalizeLeague({ teamsAs: 'zz', teams: [{ name: 'A', manager: ' a@b.co ' }, { name: 'B', manager: '  Bo   Li x@y.org' }] })")
        self.assertNotIn("teamsAs", clean)
        self.assertEqual([t.get("manager") for t in clean["teams"]], [None, "Bo Li"])

    # ------------------------------------------------------------------ 6
    def test_nothing_past_the_edge_with_long_names(self):
        names, managers = [LONG[:38] + "%02d" % i for i in range(12)], [LONG[:38] + "m%d" % (i % 10) for i in range(12)]
        for kind in ("auction", "snake"):
            state = auction(SALES, names, managers) if kind == "auction" else snake(managers, names, live=14)
            for width in WIDTHS:
                page = self.setup_page(state, width=width)
                for fmt in FORMATS:
                    self.go(page, "setup")
                    page.select_option("#teams-as", fmt)
                    for view in ("setup", "board", "sold", "rosters", "roster", "values"):
                        self.go(page, view)
                        if view == "board" and kind == "auction":
                            page.evaluate("k => DraftApp.select(k)", KEY["RB Player 05"])
                        with self.subTest(kind=kind, width=width, fmt=fmt, view=view):
                            self.assertEqual(page.evaluate(WIDE), [])
                self.go(page, "setup")
                self.paste(page, "\n".join("%s\t%s" % p for p in zip(names, managers)))
                self.assertEqual(page.evaluate(WIDE), [])

    def test_names_are_escaped(self):
        bad = ["<img src=x onerror=window.hit=1>", "\"><b>x</b>", "'&amp;", "<script>window.hit=1</script>"]
        text = "Team\tManager\n" + "\n".join("%s\t%s" % (b, "<i>m%d</i>" % i) for i, b in enumerate(bad))
        for state in (auction(), snake(None, ["Team 1", "Team 2", "Team 3", "Team 4"], live=0, keepers=[])):
            page = self.setup_page(state)
            self.paste(page, text)
            self.assertEqual(self.teams(page), [[b, "<i>m%d</i>" % i] for i, b in enumerate(bad)])
            page.select_option("#teams-as", "tm")
            for view in ("setup", "board", "sold", "rosters", "roster", "values"):
                self.go(page, view)
                self.assertEqual(page.locator("#app img, #app script, #app b b, #app i:text-matches('^m[0-9]')").count(), 0)
            self.assertIsNone(page.evaluate("window.hit || null"))

    def test_no_auction_words_in_a_snake_draft(self):
        page = self.setup_page(snake(None, ["Team 1", "Team 2", "Team 3", "Team 4"], live=0, keepers=[]))
        for text in ("", "x", "a\nb\nc", PAGES["alternate lines under both headings"][0]):
            self.assertIsNone(AUCTION_WORDS.search(self.paste(page, text)))
        self.assertIsNone(AUCTION_WORDS.search(page.inner_text(".pastes") + page.inner_text("#team-rows") + page.inner_text("label:has(#teams-as)")))

    def test_the_page_ships_its_script(self):
        from pipelines.build_draft_page import PAGE_FILES
        html = (ROOT / "app/draft/index.html").read_text()
        self.assertIn("draft-teams.js", PAGE_FILES)
        self.assertLess(html.index('src="draft-teams.js"'), html.index('src="draft-drafted.js"'))


if __name__ == "__main__":
    unittest.main()
