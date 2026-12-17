"""JEG-1867: waiver pickups exclude K/DEF by default; a toggle includes them; jump button is in find.html.

Three tests, all pure (no browser):
  1. shownPickups(results, false) removes K and DEF/DST candidates.
  2. shownPickups(results, true) keeps every candidate including K/DEF.
  3. find.html contains the #include-kdef checkbox and #jump-to-waivers button.

Discrimination: the tests fail when the filter is absent or inverted, and when the DOM elements are missing.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIND_ENGINE_JS = ROOT / "app" / "next" / "find-engine.js"
FIND_HTML = ROOT / "app" / "next" / "find.html"

# Minimal browser shim so find-engine.js (which writes to window.DDF.find) can run in Node.
PRELUDE = r"""
var window = {};
window.DDF = { find: null };
var DDF = window.DDF;
eval(require('fs').readFileSync(process.argv[1], 'utf8'));
var F = window.DDF.find;
var input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
// Build fake results: each entry is {candidate: {pos}, starterDelta, name}
var results = input.map(function(p) {
  return {candidate: {pos: p.pos, player_key: 'x:' + p.pos + ':' + p.name}, name: p.name, pos: p.pos, starterDelta: 2.0, verdict: 'Pick up'};
});
var out = {off: F.shownPickups(results, false).map(function(r){return r.name;}),
           on:  F.shownPickups(results, true).map(function(r){return r.name;})};
console.log(JSON.stringify(out));
"""

CANDIDATES = [
    {"name": "Josh Allen", "pos": "QB"},
    {"name": "Bears D", "pos": "DEF"},
    {"name": "Harrison Butker", "pos": "K"},
    {"name": "Davante Adams", "pos": "WR"},
    {"name": "Niners D", "pos": "DST"},
]


def _run_node(payload):
    if not shutil.which("node"):
        raise unittest.SkipTest("node is not installed")
    result = subprocess.run(
        ["node", "-e", PRELUDE, str(FIND_ENGINE_JS)],
        input=json.dumps(payload),
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


class ShownPickupsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run_node(CANDIDATES)

    def test_kdef_excluded_by_default(self):
        """K, DEF, and DST candidates are hidden when includeKDef is false."""
        shown = self.out["off"]
        self.assertIn("Josh Allen", shown, "QB should be shown by default")
        self.assertIn("Davante Adams", shown, "WR should be shown by default")
        self.assertNotIn("Bears D", shown, "DEF should be hidden by default")
        self.assertNotIn("Harrison Butker", shown, "K should be hidden by default")
        self.assertNotIn("Niners D", shown, "DST should be hidden by default")

    def test_kdef_shown_when_toggled(self):
        """All candidates including K/DEF are shown when includeKDef is true."""
        shown = self.out["on"]
        self.assertIn("Josh Allen", shown)
        self.assertIn("Davante Adams", shown)
        self.assertIn("Bears D", shown, "DEF should appear when toggle is on")
        self.assertIn("Harrison Butker", shown, "K should appear when toggle is on")
        self.assertIn("Niners D", shown, "DST should appear when toggle is on")


class FindHtmlElementsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = FIND_HTML.read_text(encoding="utf-8")

    def test_include_kdef_checkbox_present(self):
        """find.html has an #include-kdef checkbox."""
        self.assertIn('id="include-kdef"', self.html, "#include-kdef checkbox must exist in find.html")

    def test_jump_to_waivers_button_present(self):
        """find.html has a #jump-to-waivers button."""
        self.assertIn('id="jump-to-waivers"', self.html, "#jump-to-waivers button must exist in find.html")
