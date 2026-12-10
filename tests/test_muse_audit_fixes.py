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


if __name__ == "__main__":
    unittest.main()
