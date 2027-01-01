"""JEG-2098: a projection number we hold back is not "doesn't project this player".

Razzball projects Bucky Irving; the bake holds the number (rz_held, JEG-555). The page and get-values said Razzball
"doesn't project this player". They now say we hold it back, and the page says why. Checked on value-model.js, on
curve-widget.js's own pipelineReason (cut from the file and run under node) and on value_reference.py. The public
build ships none of this text, so it names no source.

No dist and no browser. About 1 s.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "pipelines"))

import bake_players  # noqa: E402
import value_reference as ref  # noqa: E402
from tests._razzball_hold import RATIO  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import _node  # noqa: E402

ASSETS = REPO / "app" / "trade-value-chart" / "assets"
FIXTURE = REPO / "tests" / "fixtures" / "value_pipeline_worked_example.json"
UNLISTED = "207"   # the fixture's one player p2 does not list
HELD_TEXT = "p2 projects this player, but we hold its number back"
UNLISTED_TEXT = "p2 doesn't project this player"


def run_node(code: str, *args: str) -> object:
    proc = subprocess.run([_node(), "-e", code, *args], capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def widget_function(name: str) -> str:
    """One function of curve-widget.js, by name (two-space indent, closed by its own brace line)."""
    src = (ASSETS / "curve-widget.js").read_text(encoding="utf-8")
    return re.search(rf"^  function {name}\(.*?^  }}$", src, re.S | re.M).group(0)


def widget_reason(player: dict, held: list, source: str = "razzball") -> str:
    """curve-widget.js pipelineReason for one player missing from `source`."""
    code = """
    const ValueModel = require(process.argv[1]);
    const [player, held, source] = JSON.parse(process.argv[2]);
    const seriesSource = k => k, seriesField = () => "adjusted", familyOf = () => "projection", scoreLabel = () => "", teams = 12;
    const pipelineLabel = k => ({razzball: "Razzball", cbsros: "CBS rest of season", espn: "ESPN"})[k];
    const canonicalByKey = new Map([[player.player_key, player]]), pipelineState = {runReasons: {}};
    const values = new Map(); if (held) values.held = held;
    const pipelineNatives = {[source]: values};
    const pipeline = {sources: {[source]: {}}, rows: {[player.player_key]: {reasons: {[source]: pipelineLabel(source) + " doesn't project this player"}}}};
    """ + widget_function("pipelineReason") + """
    process.stdout.write(JSON.stringify(pipelineReason(source, player.player_key)));
    """
    return run_node(code, str(ASSETS / "value-model.js"), json.dumps([player, held, source]))


class HeldText(unittest.TestCase):
    PLAYER = {"player_key": 337, "rz_held": "razzball standard 9.0 ppg is 56% of the ESPN/CBS mean 16.1 (< 60%)"}

    def reasons(self, held: list | None) -> tuple[str, str]:
        code = """
        const VM = require(process.argv[1]); const doc = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
        const sources = {};
        Object.entries(doc.inputs).forEach(([k, s]) => { sources[k] = {family: s.family, status: s.status, values: s.values, label: k}; });
        sources.p2.held = JSON.parse(process.argv[3]);
        const res = VM.runValuePipeline({setting: doc.setting, players: doc.players, sources, included: ["p1", "p2"]});
        process.stdout.write(JSON.stringify(res.rows["207"].reasons.p2));
        """
        js = run_node(code, str(ASSETS / "value-model.js"), str(FIXTURE), json.dumps(held))
        fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        s = fx["setting"]
        league = ref.League(teams=s["teams"], slots=dict(s["slots"]), flex=s["flex"], superflex=s["superflex"],
                            bench=s["bench_per_team"], bench_share=s["bench_share"],
                            pie_basis=s.get("pie_basis") or ref.DEFAULT_PIE_BASIS)
        sources = {k: ref.SourceInput(k, v["family"], {int(i): float(x) for i, x in v["values"].items()},
                                      held=None if held is None or k != "p2" else frozenset(held))
                   for k, v in fx["inputs"].items()}
        res = ref.run_pipeline(league, sources, {int(i): p["pos"] for i, p in fx["players"].items()}, ["p1", "p2"])
        return js, res["rows"][int(UNLISTED)]["reasons"]["p2"]

    def test_the_engine_and_the_reference_say_held(self):
        self.assertEqual(self.reasons([int(UNLISTED)]), (HELD_TEXT, HELD_TEXT))

    def test_an_unlisted_player_keeps_his_text(self):
        self.assertEqual(self.reasons([]), (UNLISTED_TEXT, UNLISTED_TEXT))
        self.assertEqual(self.reasons(None), (UNLISTED_TEXT, UNLISTED_TEXT))

    def test_the_page_says_held_and_why(self):
        text = widget_reason(self.PLAYER, [337])
        self.assertTrue(text.startswith("Razzball projects this player, but we hold its number back: "), text)
        self.assertIn("under 60% of the average of the other projections", text)
        self.assertIn("misses games", text)

    def test_the_page_text_of_an_unlisted_player_and_of_a_saved_week(self):
        for player, held in (({"player_key": 5}, [337]), (self.PLAYER, None)):
            self.assertEqual(widget_reason(player, held), "Razzball doesn't project this player")

    def test_the_stated_share_is_the_bake_rule(self):
        """The ratio of the bake that held him. The rule is off since JEG-2190; back on at another share, the text moves."""
        self.assertIn(bake_players.RZ_OUTLIER_RATIO, (0, RATIO))
        self.assertIn(f"under {RATIO:.0%} of the average", widget_reason(self.PLAYER, [337]))

    def test_the_public_build_ships_none_of_it(self):
        dropped = json.loads((REPO / "config/public_build/manifest.json").read_text(encoding="utf-8"))["dropped"]
        self.assertLessEqual({"assets/value-model.js", "assets/curve-widget.js"}, set(dropped))
        public = (REPO / "app/next/ddf-engine-public.js").read_text(encoding="utf-8")
        self.assertIn("missingReasons: {}", public)


if __name__ == "__main__":
    unittest.main()
