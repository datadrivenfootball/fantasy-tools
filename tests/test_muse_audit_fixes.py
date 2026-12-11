"""Muse site audit fixes (JEG-1796): checks that run without a browser.

JEG-1802: /check.html and /trade.html are published as stubs that forward to build.html.
JEG-1806: DDF.leagueMeta.info() counts a pasted league only at two teams or more, as setup.html does,
          so connect.html never says "Rosters added" for one typed team and then setup says none were added.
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


INFO_HARNESS = r"""
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const start = src.indexOf('  function info(){'), end = src.indexOf('  function ageLine(');
if (start < 0 || end < 0) throw new Error('info() not found');
const store = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const DDF = {link: {current: () => null}, state: {get: (k, d) => k in store ? store[k] : d}};
const DEFAULT_NAME = 'My league', savedLeague = () => null, ageDays = () => null, band = () => null;
const info = eval('(' + src.slice(start, end).trim().replace(/^function info/, 'function') + ')');
process.stdout.write(JSON.stringify(info()));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class OneTypedTeamIsNotALeague(unittest.TestCase):
    def info(self, pasted):
        proc = subprocess.run(["node", "-e", INFO_HARNESS, str(NEXT / "site.js")], input=json.dumps({"pasted": pasted}),
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(0, proc.returncode, proc.stderr)
        return json.loads(proc.stdout)

    def team(self, name):
        return {"name": name, "players": [{"name": "Josh Allen", "key": "869"}], "unmatched": []}

    def test_one_team_is_not_a_kept_league(self):
        self.assertIsNone(self.info({"v": 1, "source": "manual", "me": None, "teams": [self.team("Alpha")]}))

    def test_two_teams_are_a_kept_league(self):
        got = self.info({"v": 1, "source": "manual", "me": 0, "teams": [self.team("Alpha"), self.team("Bravo")]})
        self.assertEqual("pasted", got["source"])
        self.assertEqual("Alpha", got["team"])

    def test_setup_reads_the_same_threshold(self):
        setup = (NEXT / "setup-entry.js").read_text(encoding="utf-8")
        self.assertRegex(setup, r"pasted\.teams\.length > 1")


class FreshnessSaysFourCharts(unittest.TestCase):
    """JEG-1810 (Jeremy, 2026-12-02: "A"): DDF Value averages the four trade charts, not seven sources."""

    def test_lede_names_four_trade_charts(self):
        page = (NEXT / "freshness.html").read_text(encoding="utf-8")
        self.assertIn("DDF Value averages four trade charts. This page shows which of the seven sources have posted "
                      "this week's data.", page)
        self.assertNotIn("DDF Value averages seven sources", page)


class ValuesMethodologyWording(unittest.TestCase):
    """JEG-1805 (Jeremy, 2026-12-10: "Whatever you recommend" = both fixes)."""

    def setUp(self):
        self.page = (NEXT / "values.html").read_text(encoding="utf-8")

    def test_fantasycalc_line_is_not_circular(self):
        self.assertIn("live market</a>: what people actually pay in trades.", self.page)
        self.assertNotIn("live market</a>: live market activity", self.page)

    def test_zero_and_dash_are_a_two_item_legend(self):
        self.assertIn('<ul class="vlegend-zero"><li><strong>0.0</strong>: he’s past the end of that chart’s list', self.page)
        self.assertIn("<li><strong>— (dash)</strong>: the engine filled him in from the other charts", self.page)
        self.assertNotIn("indexed value shows 0.0 if he falls past", self.page)


AI_PAGES = ("ai.html", "connect.html", "find.html", "index.html", "values.html")
STANDARD_ROSTER = "1 QB, 2 RB, 2 WR, 1 TE, 1 FLEX, 1 K, 1 DEF, 7 bench"


class AiCopyPointsToGuidePage(unittest.TestCase):
    """JEG-1812 (Jeremy, 2026-12-10, voice): Copy puts a short line on the clipboard that sends the chatbot to an
    open page with the full instructions; the full prompt stays as a fallback for chatbots that can't open links."""

    def test_guide_page_holds_the_full_prompt(self):
        import tempfile
        from pipelines import build_root_pages as brp
        with tempfile.TemporaryDirectory() as tmp:
            page = brp.write_ai_guide(Path(tmp)).read_text(encoding="utf-8")
        self.assertEqual(brp.AI_GUIDE, "ai-instructions.html")
        self.assertIn("STEP 0 - CONNECT THE DDF TOOL", page)
        self.assertIn(f"roster slots (default {STANDARD_ROSTER})", page)
        self.assertNotIn("{{", page)
        self.assertNotIn("<script", page)

    def test_roster_text_matches_engine_wording(self):
        from pipelines import build_root_pages as brp
        shape = json.loads((ROOT / "config" / "roster.json").read_text(encoding="utf-8"))["roster_shape"]
        self.assertEqual(brp.roster_text(shape), STANDARD_ROSTER)

    def test_build_writes_the_guide(self):
        import inspect
        from pipelines import build_root_pages as brp
        self.assertIn("write_ai_guide(dist, source)", inspect.getsource(brp.build))

    def test_every_ai_section_copies_the_line_and_keeps_the_full_prompt(self):
        for name in AI_PAGES:
            with self.subTest(page=name):
                page = (NEXT / name).read_text(encoding="utf-8")
                self.assertIn('id="copy-ai-line" type="button">⧉ Copy AI prompt</button>', page)
                self.assertIn('id="copy-prompt" type="button">Copy the full prompt</button>', page)
                self.assertIn('id="prompt-text"', page)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_copied_line_points_beside_the_current_page(self):
        src = (NEXT / "site.js").read_text(encoding="utf-8")
        fn = re.search(r"window\.DDF\.aiGuideLine = function\(\)\{.*?\n  \};", src, re.S).group(0)
        js = ("var window={DDF:{}};var location={href:'https://ddf.galleryparkholdings.com/staging/values.html?x=1#y'};"
              + fn + "process.stdout.write(window.DDF.aiGuideLine());")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(out, "Please read Data Driven Football's guide for AI assistants at "
                              "https://ddf.galleryparkholdings.com/staging/ai-instructions.html "
                              "and use it to help me with my fantasy football league.")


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
                   "rosterNote({}),rosterNote(null)]))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["Injured reserve", "Practice squad", None, None, None])
        self.assertIn("rs:rosterNote(r.row),", src)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_zero_value_replaces_comparables_with_a_note(self):
        src = (NEXT / "values-search.js").read_text(encoding="utf-8")
        num = re.search(r"(?:const|function) num\b.*?\n", src).group(0)
        fn = re.search(r"function isZero\(p\)\{.*?\}\n", src).group(0)
        js = num + fn + "process.stdout.write(JSON.stringify([isZero({ddf:0}),isZero({ddf:0.04}),isZero({ddf:0.05}),isZero({ddf:12}),isZero({ddf:null})]))"
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [True, True, False, False, False])
        self.assertIn('id="vfind-zero"', src)
        self.assertIn("${zero?ZERO_NOTE:", src)
        self.assertIn('class="vfind-rs"', src)


class ValuesShowsWhenDataWasUpdated(unittest.TestCase):
    """JEG-1809 (Jeremy, 2026-12-10: A): Values says when its data was built, as "Data updated Dec 2, 6:23 AM" in
    Central time, so two loads that disagree can be told apart."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_chip_reads_the_build_tag(self):
        src = (NEXT / "values-chart.js").read_text(encoding="utf-8")
        fn = re.search(r"function updatedChip\(tag\)\{.*?\n", src).group(0)
        js = fn + ("process.stdout.write(JSON.stringify([updatedChip('tv-20261202-0623-e5176fb3'),"
                   "updatedChip('tv-20261210-1258-97184159'),updatedChip('tv-20261210-0005-97184159'),"
                   "updatedChip(null),updatedChip('dev')]))")
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out[0], {"text": "Data updated Dec 2, 6:23 AM", "title": "Build tv-20261202-0623-e5176fb3 (Central time)"})
        self.assertEqual(out[1]["text"], "Data updated Dec 10, 12:58 PM")
        self.assertEqual(out[2]["text"], "Data updated Dec 10, 12:05 AM")
        self.assertEqual(out[3:], [None, None])
        self.assertIn("updatedChip(m.buildTag)", src)
        page = (NEXT / "values.html").read_text(encoding="utf-8")
        self.assertIn('<span class="vchip" id="vchip-updated" hidden></span>', page)

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_build_tag_time_is_central(self):
        import os
        import sys
        import tempfile
        from unittest import mock
        sys.path.insert(0, str(ROOT / "pipelines"))
        import sync_dashboard_artifacts as sda
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                   "GIT_AUTHOR_DATE": "2026-12-02T12:23:05+00:00", "GIT_COMMITTER_DATE": "2026-12-02T12:23:05+00:00"}
            subprocess.run(["git", "init", "-q", tmp], check=True, env=env)
            subprocess.run(["git", "-C", tmp, "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=env)
            with mock.patch.object(sda, "ROOT", Path(tmp)):
                tag = sda.build_tag()
        # 12:23 UTC on Dec 2 is 6:23 AM Central (CST, UTC-6); the committer's own clock said UTC.
        self.assertRegex(tag or "", r"^tv-20261202-0623-[0-9a-f]{7,}$")
        # The live-page check computes the expected tag itself; it must use the same Central clock.
        wf = (ROOT / ".github" / "workflows" / "live-page-synthetic.yml").read_text(encoding="utf-8")
        self.assertIn('TZ=America/Chicago git show -s --format=%cd-%h "--date=format-local:%Y%m%d-%H%M"', wf)

class SwitchingPlatformClearsTheBox(unittest.TestCase):
    """JEG-1815 item 5: on Add your league, tapping ESPN after typing a Sleeper username used to keep the username in
    the shared box and look it up as an ESPN league. A person's own tap now clears it; a link for the new platform and a
    programmatic switch (which moves an ID across on purpose) keep it."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_clear_rule(self):
        src = (NEXT / "connect-entry.js").read_text(encoding="utf-8")
        plat = re.search(r"  function platformOf\(text\) \{.*?\n  \}\n", src, re.S).group(0)
        rule = re.search(r"  function clearOnSwitch\(prev, now, byPerson, value\) \{.*?\n  \}\n", src, re.S).group(0)
        cases = [["sleeper", "espn", True, "jeremyb"], ["sleeper", "espn", False, "jeremyb"],
                 ["espn", "sleeper", True, "https://sleeper.com/leagues/123/team"], ["espn", "espn", True, "12345"],
                 [None, "espn", True, "jeremyb"], ["sleeper", "espn", True, "  "], ["espn", "yahoo", True, "12345"]]
        js = plat + rule + "process.stdout.write(JSON.stringify(" + json.dumps(cases) + ".map(c=>clearOnSwitch(...c))))"
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [True, False, False, False, False, False, True])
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
    """JEG-1802 (seen during the audit): the 404 page's "main page" link went to /fantasy-tools/, the GitHub Pages path,
    which is broken where Cloudflare Pages serves the site at the domain root. The link now follows the host."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_home_link_follows_path(self):
        page = (ROOT / "app" / "trade-value-chart" / "404.html").read_text(encoding="utf-8")
        script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
        js = ("const out=[];for(const path of ['/fantasy-tools/nope','/nope','/check']){"
              "const a={href:'/fantasy-tools/',setAttribute(k,v){this.href=v}};"
              "const document={getElementById:()=>a};const location={pathname:path};"
              + script + "out.push(a.href)}process.stdout.write(JSON.stringify(out))")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["/fantasy-tools/", "/", "/"])


if __name__ == "__main__":
    unittest.main()
