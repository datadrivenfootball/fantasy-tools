"""JEG-2162: the AI prompt's trade rules match what the DDF tool does.

The prompt told readers' assistants that one trade chart was enough for a package and that averages use 3 sources. The
tool asks for 3 of the 4 charts, or all of them when fewer have prices (find-trades.ts minChartsFor), and DDF Value moves
to the projections when fewer than 2 charts are current (JEG-2063). The numbers are read out of the prompt and compared
with the code, so changing either one alone fails. Node, no dist, no browser.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from pipelines import value_reference

ROOT = Path(__file__).resolve().parents[1]
PROMPT = re.compile(r'<script type="text/plain" id="prompt-text">(.*?)</script>', re.S)
PACKAGE_RULE = re.compile(
    r"A package only appears if at least (\d+) of the (\d+) trade charts have it even or better for the other team, "
    r"or all of them when fewer than (\d+) have prices\.")
DDF_RULE = re.compile(
    r"DDF Value averages the current trade charts; when fewer than (\d+) are current, it uses the average of the "
    r"projection sources instead, so say which one it is using\.")
OLD_RULES = ("at least one trade chart has it even or better", "averages use 3 sources", 'label "2 of 3"')

NODE = """
import { createRequire } from "node:module";
import { findTradesForPair, minChartsFor } from "./supabase/functions/mcp/find-trades.ts";
const finder = createRequire(process.cwd() + "/")("./app/v2/finder.js");
const keys = finder.CHART_KEYS;
const row = (player_key, ddf, charts) => ({ player_key, name: `P${player_key}`, pos: "WR",
  values: { [finder.OUR_KEY]: ddf, ...Object.fromEntries(keys.map((k, i) => [k, charts[i]])) } });
// Found when the first `fair` of the `priced` charts have the other team ahead and the rest have it behind.
const found = (priced, fair) => findTradesForPair(finder,
  [row(1, 20, keys.map((_, i) => i >= priced ? null : i < fair ? 40 : 10))],
  [row(2, 40, keys.map((_, i) => i >= priced ? null : 30))],
  { maxSize: 1, limit: 10, pricedCharts: priced }).trades.length === 1;
const counts = keys.map((_, i) => i + 1);
console.log(JSON.stringify({ charts: keys.length,
  bar: Object.fromEntries(counts.map((n) => [n, minChartsFor(finder, n)])),
  unknown: minChartsFor(finder),
  fewest: Object.fromEntries(counts.map((n) => [n, counts.find((fair) => fair <= n && found(n, fair)) ?? null])) }));
"""


def prompts():
    """{page: full prompt} for every private page that carries one."""
    out = {}
    for path in sorted((ROOT / "app/next").glob("*.html")):
        match = PROMPT.search(path.read_text(encoding="utf-8"))
        if match:
            out[path.name] = match.group(1)
    return out


class PromptRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prompts = prompts()

    def test_every_copy_is_the_same(self):
        self.assertEqual(sorted(self.prompts), ["ai.html", "connect.html", "find.html", "index.html", "values.html"])
        self.assertEqual(len(set(self.prompts.values())), 1)

    def test_old_rules_are_gone(self):
        for page, text in self.prompts.items():
            for old in OLD_RULES:
                with self.subTest(page=page, old=old):
                    self.assertNotIn(old, text)

    @unittest.skipIf(shutil.which("node") is None, "node not installed")
    def test_package_rule_is_the_tools(self):
        run = subprocess.run(
            ["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", NODE],
            cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])
        tool = json.loads(run.stdout.strip().splitlines()[-1])
        for page, text in self.prompts.items():
            with self.subTest(page=page):
                said = PACKAGE_RULE.search(text)
                self.assertIsNotNone(said, "the prompt does not state the package rule")
                need, charts, all_below = map(int, said.groups())
                self.assertEqual(charts, tool["charts"])
                self.assertEqual(need, tool["unknown"])
                rule = {str(n): n if n < all_below else need for n in range(1, charts + 1)}
                self.assertEqual(rule, tool["bar"], "minChartsFor, by how many charts have prices")
                self.assertEqual(rule, tool["fewest"], "the fewest fair charts the search lists a package with")

    def test_ddf_value_rule_is_the_engines(self):
        engine = re.search(r"var MIN_CURRENT_CHARTS = (\d+);",
                           (ROOT / "app/trade-value-chart/assets/value-model.js").read_text(encoding="utf-8"))
        self.assertEqual(int(engine.group(1)), value_reference.MIN_CURRENT_CHARTS)
        for page, text in self.prompts.items():
            with self.subTest(page=page):
                said = DDF_RULE.search(text)
                self.assertIsNotNone(said, "the prompt does not state the DDF Value rule")
                self.assertEqual(int(said.group(1)), value_reference.MIN_CURRENT_CHARTS)

    def test_public_prompt_states_neither_rule(self):
        # The public tool has no package search, and the public site names no charts.
        for name in ("ai-prompt.txt", "ai-prompt-short.txt"):
            text = (ROOT / "config/public_build/prompts" / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertNotRegex(text, r"(?i)package only appears|trade chart|averages use|2 of 3")


if __name__ == "__main__":
    unittest.main()
