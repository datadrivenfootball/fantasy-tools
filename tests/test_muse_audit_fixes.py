"""Muse site audit fixes (JEG-1796): checks that run without a browser.

JEG-1802: /check.html and /trade.html are published as stubs that forward to build.html.
JEG-1806: one rule for the pasted league, DDF.pastedLeague() in site.js, asked by every reader.
The browser side of JEG-1806, 1809, 1814 and 1815 is in tests/test_muse_audit_render.py.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEXT = ROOT / "app" / "next"


class OldTradeAddressesPublished(unittest.TestCase):
    def test_check_and_trade_stubs_are_published(self):
        from pipelines import build_root_pages as brp
        for name in ("check.html", "trade.html"):
            self.assertIn(name, brp.ROOT_FILES, name)
            self.assertNotIn(name, brp.ROOT_PAGES, name)  # internal links still rewrite straight to build.html
            stub = (NEXT / name).read_text(encoding="utf-8")
            self.assertIn("location.replace('build.html'", stub, name)
            self.assertIn("location.hash", stub, name)


RAW_PASTED_READS = {"connect-entry.js": 1, "site.js": 1}
INFO_HARNESS = r"""
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const cut = (from, to) => { const a = src.indexOf(from), b = src.indexOf(to, a); if (a < 0 || b < 0) throw new Error(from + ' not found'); return src.slice(a, b); };
const {pasted, saved} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const DDF = {link: {current: () => null}, state: {get: (k, d) => k === 'pasted' && pasted ? pasted : d}};
const DEFAULT_NAME = 'My league', savedLeague = () => saved || null, ageDays = () => null, band = () => null;
eval(cut('  function pastedLeague(){', '  function info(){') + cut('  function info(){', '  function ageLine(')
  + 'process.stdout.write(JSON.stringify({info: info(), league: !!DDF.pastedLeague(), ready: DDF.pastedReady()}));');
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class OneRuleForThePastedLeague(unittest.TestCase):
    SAVED = {"id": "L1", "name": "Saved League", "myTeamId": "t1", "teams": [{"id": "t1", "name": "Mine"}]}

    def read(self, teams, saved=None):
        pasted = {"v": 1, "source": "manual", "me": 0, "enteredAt": "2026-12-20", "teams": teams} if teams else None
        proc = subprocess.run(["node", "-e", INFO_HARNESS, str(NEXT / "site.js")], input=json.dumps({"pasted": pasted, "saved": saved}),
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)

    def team(self, name):
        return {"name": name, "players": [{"name": "Josh Allen", "key": "869"}], "unmatched": []}

    def test_one_team_is_the_league_in_use_but_not_ready(self):
        got = self.read([self.team("Alpha")])
        self.assertEqual(("pasted", "2026-12-20"), (got["info"]["source"], got["info"]["enteredAt"]))
        self.assertEqual((True, False), (got["league"], got["ready"]))

    def test_one_team_never_replaces_a_saved_league(self):
        got = self.read([self.team("Alpha")], self.SAVED)
        self.assertEqual(("saved", "Saved League"), (got["info"]["source"], got["info"]["name"]))
        self.assertEqual((False, False), (got["league"], got["ready"]))

    def test_two_teams_are_a_league_with_or_without_a_saved_one(self):
        for saved in (None, self.SAVED):
            got = self.read([self.team("Alpha"), self.team("Bravo")], saved)
            self.assertEqual(("pasted", "Alpha"), (got["info"]["source"], got["info"]["team"]))
            self.assertEqual((True, True), (got["league"], got["ready"]))

    def test_nothing_pasted(self):
        got = self.read(None)
        self.assertEqual((None, False, False), (got["info"], got["league"], got["ready"]))

    def test_no_page_script_reads_the_record_with_its_own_rule(self):
        """A new reader must ask DDF.pastedLeague(). connect-entry.js keeps its raw read: it is the page that edits the record."""
        raw = re.compile(r"""state\.get\(\s*['"]pasted['"]""")
        found = {f.name: len(raw.findall(f.read_text(encoding="utf-8"))) for f in sorted(NEXT.glob("*")) if f.suffix in (".js", ".html")}
        self.assertEqual({k: v for k, v in found.items() if v}, RAW_PASTED_READS)


class FreshnessSaysFourCharts(unittest.TestCase):
    """JEG-1810 (Jeremy, 2026-12-02: "A"): DDF Value averages the four trade charts, not seven sources."""

    def test_lede_names_four_trade_charts(self):
        page = (NEXT / "freshness.html").read_text(encoding="utf-8")
        self.assertIn("DDF Value averages four trade charts", page)
        self.assertIn("This page shows which of the seven sources have posted this week's data.", page)
        self.assertNotIn("DDF Value averages seven sources", page)


class ValuesMethodologyWording(unittest.TestCase):
    """JEG-1805 (Jeremy, 2026-12-10: "Whatever you recommend" = both fixes)."""

    def setUp(self):
        self.page = (NEXT / "values.html").read_text(encoding="utf-8")

    def test_fantasycalc_line_is_not_circular(self):
        self.assertIn("live market</a>: what people actually pay in trades.", self.page)
        self.assertNotIn("live market</a>: live market activity", self.page)

    def test_zero_and_dash_are_a_two_item_legend(self):
        self.assertIn('<ul class="vlegend-zero"><li><strong>0.0</strong>: the player is past the end of that chart’s list', self.page)
        self.assertIn("<li><strong>— (dash)</strong>: the engine filled the player in from the other charts", self.page)
        self.assertNotIn("indexed value shows 0.0 if he falls past", self.page)


class ZeroValueCardNamesStatus(unittest.TestCase):
    """JEG-1814: a player off the active roster with a DDF Value of 0.0 gets his status named on the Find a player card,
    and the card says why no comparable players are listed instead of showing a list of other 0.0 players."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_roster_note_names_only_non_active_status(self):
        src = (NEXT / "values-chart.js").read_text(encoding="utf-8")
        fn = re.search(r"function rosterNote\(row\)\{.*?\n", src).group(0)
        js = fn + ("process.stdout.write(JSON.stringify(["
                   "rosterNote({roster_status:'injured_reserve',roster_status_label:'Injured reserve'}),"
                   "rosterNote({roster_status:'practice_squad',roster_status_label:'Practice squad'}),"
                   "rosterNote({roster_status:'active_roster',roster_status_label:'Active roster'}),"
                   "rosterNote({}),rosterNote(null),"
                   "rosterNote({roster_status:'practice_squad',roster_status_label:'Practice squad',roster_status_inferred:true})]))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["Injured reserve", "Practice squad", None, None, None, None])
        self.assertIn("rs:rosterNote(r.row),", src)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_zero_value_replaces_comparables_with_a_note(self):
        src = (NEXT / "values-search.js").read_text(encoding="utf-8")
        num = "".join(re.search(r"(?:const|function) %s\b.*?\n" % name, src).group(0) for name in ("num", "reads0"))
        fn = re.search(r"function isZero\(p\)\{.*?\n", src).group(0)
        # ddf is the value in use (with the reader's own override), base is DDF Value itself
        js = num + fn + ("process.stdout.write(JSON.stringify([[0,0],[0.04,0.04],[0.05,0.05],[12,12],[null,null],[0,31],[31,0]]"
                         ".map(([ddf,base])=>isZero({ddf,base}))))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [True, True, False, False, False, False, False])
        self.assertIn('id="vfind-zero"', src)
        self.assertIn("${zero?ZERO_NOTE+", src)
        self.assertIn('class="vfind-rs"', src)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_public_players_file_names_the_same_statuses(self):
        """The public tables carry the status (they have no engine row): the same answer as rosterNote() on every kind of row."""
        src = (NEXT / "values-chart.js").read_text(encoding="utf-8")
        fn = re.search(r"function rosterNote\(row\)\{.*?\n", src).group(0)
        js = ("const {offRosterStatus}=require(process.argv[1]);" + fn +
              "const L={active_roster:'Active roster',practice_squad:'Practice squad',injured_reserve:'Injured reserve',"
              "physically_unable_to_perform:'Physically unable to perform list',reserve_list:'Reserve list',free_agent:'Free agent'};"
              "const rows=[{}];for(const k in L)for(const i of [true,false,undefined])rows.push({roster_status:k,roster_status_label:L[k],roster_status_inferred:i});"
              "process.stdout.write(JSON.stringify(rows.map(r=>[rosterNote(r),offRosterStatus(r)])))")
        out = subprocess.run(["node", "-e", js, str(ROOT / "pipelines" / "answer_tables.cjs")], capture_output=True, text=True, check=True).stdout
        pairs = json.loads(out)
        self.assertEqual([a for a, _ in pairs], [b for _, b in pairs])
        self.assertEqual({a for a, _ in pairs if a}, {"Practice squad", "Injured reserve", "Physically unable to perform list", "Reserve list", "Free agent"})


class ValuesShowsWhenDataWasUpdated(unittest.TestCase):
    """JEG-1809 (Jeremy, 2026-12-10: A): Values says when its data was built, as "Data updated Dec 2, 6:23 AM" in
    Central time, so two loads that disagree can be told apart."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_chip_reads_the_datas_own_time(self):
        src = (NEXT / "values-chart.js").read_text(encoding="utf-8")
        fn = re.search(r"function updatedChip\(iso\)\{.*?\n", src).group(0)
        js = fn + ("process.stdout.write(JSON.stringify(['2026-12-02T12:23:05.119Z','2026-12-10T18:58:00+00:00','2026-12-10T06:05:00Z',"
                   "'2026-07-04T17:00:00Z',null,'dev','2026-12-02T12:23:05'].map(updatedChip)))")
        # The reader's own clock must not matter: run it as if in Tokyo.
        import os
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, env={**os.environ, "TZ": "Asia/Tokyo"}).stdout)
        self.assertEqual(out, ["Data updated Dec 2, 6:23 AM", "Data updated Dec 10, 12:58 PM", "Data updated Dec 10, 12:05 AM",
                               "Data updated Jul 4, 12:00 PM", None, None, None])   # no zone in the time: say nothing
        self.assertIn("updatedChip(m.builtAt)", src)
        self.assertIn("builtAt", (NEXT / "ddf-engine.js").read_text(encoding="utf-8"))
        self.assertIn("builtAt", (NEXT / "ddf-engine-public.js").read_text(encoding="utf-8"))
        page = (NEXT / "values.html").read_text(encoding="utf-8")
        self.assertIn('<span class="vchip" id="vchip-updated" hidden></span>', page)


class SwitchingPlatformClearsTheBox(unittest.TestCase):
    """JEG-1815 item 5: on Add your league, tapping ESPN after typing a Sleeper username used to keep the username in
    the shared box and look it up as an ESPN league. A person's own tap clears it only when it clearly belongs to the
    platform being left: ESPN is preselected, so a username typed before tapping Sleeper stays."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_clear_rule(self):
        src = (NEXT / "connect-entry.js").read_text(encoding="utf-8")
        sleeper = (NEXT / "sleeper-import.js").read_text(encoding="utf-8")
        parse = re.search(r"  function parseUsername\(text\) \{.*?\n  \}\n", sleeper, re.S).group(0)
        fns = "".join(re.search(r"  function %s\(.*?\n  \}\n" % name, src, re.S).group(0) for name in ("platformOf", "belongsTo", "clearOnSwitch"))
        link = {"espn": "https://fantasy.espn.com/football/league?leagueId=123456", "yahoo": "https://football.fantasysports.yahoo.com/f1/848938",
                "sleeper": "https://sleeper.com/leagues/100000000000000001/team"}
        cases = [  # left, tapped, by the person, box, cleared
            ("espn", "sleeper", True, "jeremyb", False), ("espn", "sleeper", True, "@jeremyb", False), ("yahoo", "sleeper", True, "jeremyb", False),
            ("sleeper", "espn", True, "jeremyb", True), ("sleeper", "yahoo", True, "jeremyb", True), ("sleeper", "espn", False, "jeremyb", False),
            ("espn", "sleeper", True, "12345678", True), ("espn", "sleeper", True, link["espn"], True), ("yahoo", "sleeper", True, link["yahoo"], True),
            ("espn", "sleeper", True, "100000000000000001", False), ("sleeper", "espn", True, "100000000000000001", True),
            ("espn", "sleeper", True, link["sleeper"], False), ("sleeper", "espn", True, link["sleeper"], True), ("sleeper", "espn", True, link["espn"], False),
            ("espn", "yahoo", True, "12345", False), ("espn", "espn", True, "12345", False), (None, "espn", True, "jeremyb", False),
            ("sleeper", "espn", True, "  ", False), ("sleeper", "espn", True, "my league name", False)]
        js = ("const DDF={sleeper:{parseUsername}};" + parse + fns + "process.stdout.write(JSON.stringify(" + json.dumps([c[:4] for c in cases])
              + ".map(c=>clearOnSwitch(...c))))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual([(*c[:4], got) for c, got in zip(cases, json.loads(out))], cases)
        self.assertIn("applyProvider(e.isTrusted)", src)
        self.assertIn('if (clearOnSwitch(lastProvider, now, byPerson, el.input.value)) el.input.value = "";', src)


class OneSidedTradeLinkNamesTheSide(unittest.TestCase):
    """JEG-1815 item 4 (Jeremy, 2026-12-10: A): a trade link that fills only one side read "Prefilled: No players for
    Jahmyr Gibbs."; it now names the side, and a link with both sides still reads "X for Y"."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_prefill_text(self):
        src = (NEXT / "build-trade.js").read_text(encoding="utf-8")
        lines = [re.search(r"  const %s = .*?\n" % name, src).group(0) for name in ("joinNames", "joinKeys", "prefillText")]
        js = ("const nm=k=>k;" + "".join(lines) + "process.stdout.write(JSON.stringify(["
              "prefillText([],['Jahmyr Gibbs']),prefillText(['Josh Allen'],[]),"
              "prefillText(['Josh Allen'],['Jahmyr Gibbs','Bijan Robinson'])]))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["you get Jahmyr Gibbs", "you give Josh Allen", "Josh Allen for Jahmyr Gibbs and Bijan Robinson"])
        self.assertIn("'Prefilled: ') + prefillText(g, r) + '.'", src)


class SleeperNextAsksForTheUsername(unittest.TestCase):
    """JEG-1815 item 5 (Jeremy, 2026-12-11: A): with Sleeper picked, Add your league's Next read "Paste your rosters to
    continue." right under "Sleeper rosters are public, so there is nothing to copy." It now asks for the username;
    ESPN and Yahoo keep the paste line, and the line follows a platform tap."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_reason_follows_platform(self):
        src = (NEXT / "connect.html").read_text(encoding="utf-8")
        fn = re.search(r"  function noLeagueReason\(\)\{.*?\n  \}\n", src, re.S).group(0)
        js = ("let picked;const document={querySelector:()=>({getAttribute:()=>picked})};" + fn +
              "process.stdout.write(JSON.stringify(['sleeper','espn','yahoo'].map(p=>(picked=p,noLeagueReason()))))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["Enter your Sleeper username to continue.",
                                           "Paste your rosters to continue.", "Paste your rosters to continue."])
        self.assertIn(":noLeagueReason(),'gate-reason');", src)
        self.assertIn("b.addEventListener('click',function(){setTimeout(upd,0)})", src)


class TradeCheckResultMatchesShownTotals(unittest.TestCase):
    """JEG-1815 item 1 (Jeremy, 2026-12-11: A): each side's total shows with two decimals but the result came from the
    unrounded totals, so it could disagree with the screen by 0.01. The result now comes from the totals as shown."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_result_from_shown_totals(self):
        src = (NEXT / "tradechart.js").read_text(encoding="utf-8")
        helpers = "".join(re.search(r"  var %s = .*?\n" % name, src).group(0) for name in ("sum", "num", "shown"))
        fn = re.search(r"  function summarize\(src\)\{.*?\n  \}\n", src, re.S).group(0)
        cases = [
            {"name": "a", "give": [{"n": "x", "v": 10.004}, {"n": "y", "v": 10.004}], "receive": [{"n": "z", "v": 20.014}]},
            {"name": "b", "give": [{"n": "x", "v": 10.004}], "receive": [{"n": "z", "v": 10.008}]},
            {"name": "c", "give": [{"n": "x", "v": 3.333}], "receive": [{"n": "z", "v": 7.777}]},
        ]
        js = (helpers + fn + "process.stdout.write(JSON.stringify(" + json.dumps(cases) +
              ".map(c=>{const r=summarize(c);return [num(r.give),num(r.receive),r.net];})))")
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        for give, receive, net in out:
            self.assertAlmostEqual(net, round(float(receive) - float(give), 2), places=9)
        self.assertEqual([r[2] for r in out], [0, 0.01, 4.45])


class NotFoundPageLinksHomeOnEitherHost(unittest.TestCase):
    """JEG-1802 (seen during the audit): the 404 page's "main page" link went to /fantasy-tools/, the GitHub Pages path.
    GitHub Pages is now retired (JEG-1748); the site is served only from Cloudflare Pages at the domain root.
    The link must be a plain href="/" with no script needed."""

    def test_home_link_goes_to_root(self):
        page = (ROOT / "app" / "trade-value-chart" / "404.html").read_text(encoding="utf-8")
        self.assertIn('href="/"', page, "404 home link must point to /")
        self.assertNotIn("/fantasy-tools/", page, "retired GitHub Pages path must not appear in 404.html")


if __name__ == "__main__":
    unittest.main()
