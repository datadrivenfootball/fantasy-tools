"""JEG-2381: one very low Razzball number for a star labels Razzball and does not drop it.

Asked whether one very low Razzball number for a star should still drop Razzball for everyone, Jeremy chose "A" on
2027-01-01: "No, just show a warning label. Razzball would still be dropped for two or more low stars, a zero, or a
number that's far too high." Razzball only; ESPN and CBS keep the red.

Followed here from the pulse's stage through the hold, the section and the chain status. The label changes no value:
the page's own eligibility rule, value_reference and get-values each give the same answer with the amber hold as with
no hold, also for a source another check leaves out. The sentence on the page is test_jeg2381_low_star_render.

Node, no dist, no browser.
"""
from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "pipelines"))

import fidelity_hold as fh  # noqa: E402
import fidelity_pulse as fp  # noqa: E402
import value_reference as ref  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import _node  # noqa: E402
from tests.test_jeg2098_missing_projection_text import widget_function  # noqa: E402
from tests.test_sentinel_derived_floor import GOOD, PLAYERS, PLAYERS_DATA, chart  # noqa: E402

NOW = datetime(2026, 10, 22, 18, 0, tzinfo=timezone.utc)
ALLEN, LAMAR, BOWERS = 869, 506, 51
STAR = {"name": "Josh Allen", "band_source": "derived"}
DATA = REPO / "data" / "fixtures" / "current"
SECTION_DAY = "2026-10-22"


def stage(values: dict, source="razzball", *, players_data=PLAYERS_DATA, **extras) -> dict:
    """scrape_validity on the healthy stars with `values` changed."""
    return fp.stage_scrape_validity(source, {"players_data": players_data, **extras}, fp.Identity.load(PLAYERS),
                                    publisher=None, stored=None, chart=chart({**GOOD, **values}), chart_week=None, now=NOW)


def decide(scrape: dict, **stages) -> dict | None:
    return fp.hold_decision({"stages": {"scrape_validity": scrape, **stages}}, "s@1", None, NOW, measured_site=SECTION_DAY)


def chain(hold: dict, sources=None) -> tuple[dict, dict]:
    """(razzball's validationHold, chain status) after the chain's hold step."""
    fixture = {"sources": sources or {"razzball": {"vintage": SECTION_DAY, "combos": {"a": 1}}}}
    held, report = fh.apply_fidelity_holds(fixture, {"razzball": hold}, 7)
    return held["sources"]["razzball"].get("validationHold"), fh.update_chain_status({"held": [], "status": "green"}, report, 7)


def dropped_count(severity: str) -> dict:
    """A scrape_validity amber or red for a count drop alone, as the stage writes it."""
    return fp.stage(severity, "player count dropped", signals={"count_drops": [{"side": "stored", "severity": severity}],
                                                               "sentinel_failures": []})


class TheHold(unittest.TestCase):
    def test_one_low_star_is_an_amber_hold_that_names_him_all_the_way(self):
        hold = decide(stage({ALLEN: 9.0}))
        self.assertEqual(("scrape_validity", ["scrape_validity"], "amber", "fidelity: scrape_validity", STAR),
                         tuple(hold[k] for k in ("stage", "stages", "hold_level", "reason", "low_star")))
        section, status = chain(hold)
        self.assertEqual(("amber", "scrape_validity", STAR), tuple(section[k] for k in ("hold_level", "stage", "low_star")))
        detail = status["held_detail"]["razzball"]
        self.assertEqual((["razzball"], "amber", STAR), (status["held"], detail["hold_severity"], detail["low_star"]))

    def test_without_another_projection_the_label_says_which_range_it_used(self):
        self.assertEqual({"name": "Josh Allen", "band_source": "fallback"},
                         decide(stage({ALLEN: 9.0}, players_data=None))["low_star"])

    def test_every_other_fault_is_still_red_and_unlabelled(self):
        cases = {"two low": {ALLEN: 9.0, BOWERS: 2.0}, "a 0": {ALLEN: 0.0}, "below 0": {ALLEN: -1.0}, "too high": {ALLEN: 280.0},
                 "low and high": {ALLEN: 9.0, BOWERS: 90.0}, "a shifted column": {k: 3.0 for k in GOOD}}
        scrapes = {name: stage(values) for name, values in cases.items()}
        scrapes["one low, but ranks out of order"] = stage({ALLEN: 9.0}, rank_guard={"sources": {"razzball": {"inversions": 3}}})
        for name, scrape in scrapes.items():
            with self.subTest(name):
                hold = decide(scrape)
                self.assertEqual(("scrape_validity", "red"), (hold["stage"], hold["hold_level"]))
                self.assertNotIn("low_star", hold)

    def test_a_red_hold_never_carries_the_label_to_the_page(self):
        section, status = chain({**decide(stage({ALLEN: 9.0})), "hold_level": "red"})
        self.assertNotIn("low_star", section)
        self.assertNotIn("low_star", status["held_detail"]["razzball"])

    def test_a_red_in_another_stage_wins(self):
        hold = decide(stage({ALLEN: 9.0}), freshness=fp.stage("red", "old"))
        self.assertEqual(("freshness", "red"), (hold["stage"], hold["hold_level"]))
        self.assertNotIn("low_star", hold)

    def test_espn_and_cbs_keep_the_red(self):
        for source in ("espn", "cbsros"):
            self.assertEqual("red", decide(stage({ALLEN: 9.0}, source))["hold_level"], source)

    def test_an_injured_star_is_not_one_of_two(self):
        """JEG-1630: a low star listed out is excused. Beside one healthy low star it must not make two."""
        out = [{**p, "injury_status": "IR"} if p["name"] == "Lamar Jackson" else p for p in PLAYERS_DATA]
        self.assertIsNone(decide(stage({LAMAR: 4.0}, players_data=out)))
        self.assertEqual(STAR, decide(stage({LAMAR: 4.0, ALLEN: 9.0}, players_data=out))["low_star"])
        self.assertEqual("red", decide(stage({LAMAR: 4.0, ALLEN: 9.0}))["hold_level"])

    def test_the_stages_other_ambers_get_no_label(self):
        self.assertIsNone(decide(dropped_count("amber")))

    def test_a_lagging_source_keeps_its_own_label_and_adds_the_star(self):
        behind = {"status": "amber", "behind": {"snapshot": "s2"}, "counts": {}, "summary": "chart is stale"}
        hold = decide(stage({ALLEN: 9.0}), stored_vs_chart=behind)
        self.assertEqual(("stored_vs_chart", ["stored_vs_chart", "scrape_validity"], STAR),
                         (hold["stage"], hold["stages"], hold["low_star"]))
        self.assertNotIn("low_star", decide(fp.stage("green", ""), stored_vs_chart=behind))

    def test_a_red_about_a_waiting_save_still_leaves_the_live_chart_alone(self):
        """JEG-1194: the low star is no red, so a lost position in a newer save holds only builds from that save."""
        scrape = dropped_count("red")
        scrape["signals"].update({k: stage({ALLEN: 9.0})["signals"][k] for k in ("sentinel_failures", "low_star")})
        behind = {"status": "amber", "behind": {"snapshot": "2026-10-23"}}
        self.assertEqual(fp.SCOPE_STORED_NEWER, decide(scrape, stored_vs_chart=behind)["scope"])
        del scrape["signals"]["low_star"]  # a red star judges the live chart
        self.assertNotIn("scope", decide(scrape, stored_vs_chart=behind))

    def test_a_standing_chain_hold_gets_no_label(self):
        """The chain's own red is stricter: Razzball is left out, so nothing may say it counts."""
        red = {"reason": "chain hold: failed at stage 'promote'", "week": 7}
        section, status = chain(decide(stage({ALLEN: 9.0})),
                                {"razzball": {"vintage": SECTION_DAY, "combos": {}, "validationHold": red}})
        self.assertEqual(red, section)
        self.assertNotIn("low_star", status["held_detail"]["razzball"])

    def test_another_star_asks_for_one_chain_run(self):
        allen, bowers = decide(stage({ALLEN: 9.0})), decide(stage({BOWERS: 2.0}))
        asks = [fp.holds_changed({"razzball": now}, {"holds": {"razzball": before}}, ["razzball"])
                for before, now in ((allen, allen), (allen, bowers), (bowers, bowers))]
        self.assertEqual([False, True, False], asks)

    def test_todays_razzball_has_no_low_star(self):
        """The published data: nobody is labelled, so this changes nothing on the page today."""
        players = json.loads((DATA / "players.json").read_text(encoding="utf-8"))["players"]
        ident = fp.Identity.load([{"player_key": p["player_key"], "full_name": p["name"], "position": p["pos"],
                                   "active": True} for p in players if p.get("player_key") and p.get("pos")])
        cells = {"half|1": {p["player_key"]: {"value": p["rz_ppg"]["half_ppr"]} for p in players
                            if (p.get("rz_ppg") or {}).get("half_ppr") is not None}}
        self.assertEqual([], fp.sentinel_failures("razzball", cells, ident, players_data=players))


AMBER = {"reason": "fidelity: scrape_validity", "stage": "scrape_validity", "hold_level": "amber", "low_star": STAR}
RED = {**AMBER, "hold_level": "red"}


def node(code: str, stdin, *args):
    proc = subprocess.run([_node(), "--experimental-strip-types", "--no-warnings", "-e", code, *map(str, args)],
                          input=json.dumps(stdin), capture_output=True, text=True, timeout=300)
    if proc.returncode:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def v2_function(name: str) -> str:
    src = (REPO / "app" / "v2" / "v2.js").read_text(encoding="utf-8")
    return re.search(rf"^  function {name}\(.*?^  }}$", src, re.S | re.M).group(0)


CURVE_STATUS = r"""
const [data, hidden] = JSON.parse(require("fs").readFileSync(0, "utf8")), status = {querySelectorAll: () => [], classList: {add() {}}};
const $ = () => status, DEFAULT_INDEXED_SOURCES = [], COMPOSITE_INPUT_KEYS = ["usatoday", "cbs"], HOLD_DERIVED_SERIES = {};
const PIPELINE_SOURCE_KEYS = [...COMPOSITE_INPUT_KEYS, "razzball"], HOLD_FIELDS = ["validationHold", "promotionHold"], basisConfig = null;
const pipelineState = {included: PIPELINE_SOURCE_KEYS, hidden: new Set(hidden)}, compositeKeyHeld = (k) => seriesHold(k) !== null;
const sourceLabel = (k) => ({usatoday: "USA Today", cbs: "CBS", razzball: "Razzball"})[k];
""" + "\n".join(widget_function(f) for f in ("sectionHold", "seriesHold", "syncCurveStatus")) + r"""
syncCurveStatus();
process.stdout.write(JSON.stringify(status.innerHTML.split("can be turned on below.")[1]));
"""

V2_CHIP = r"""
const sources = JSON.parse(require("fs").readFileSync(0, "utf8")), PUBLISHER_NAMES = {razzball: "Razzball"};
const window = {TradeValueComparisonData: {sources}};
const document = {createElement: () => ({dataset: {}, attrs: {}, words: [], setAttribute(k, v) { this.attrs[k] = v; },
  appendChild(c) { this.words.push(c.textContent); }, append(...c) { c.forEach((x) => this.words.push(x.textContent || x)); }})};
""" + "\n".join(v2_function(f) for f in ("sourceHold", "sourceHoldLevel", "holdChip")) + r"""
const chip = holdChip("razzball", sourceHoldLevel("razzball"));
process.stdout.write(JSON.stringify([chip.words.join(""), chip.title]));
"""


class TheWordsElsewhere(unittest.TestCase):
    """A low star is not a source that is behind, so neither chart page calls it "lagging"."""

    LAG = {"reason": "fidelity: stored_vs_chart", "stage": "stored_vs_chart", "hold_level": "amber"}

    def test_the_chart_status_line(self):
        def line(hidden=(), **holds):
            return node(CURVE_STATUS, [{"sources": {k: {"validationHold": h} for k, h in holds.items()}}, list(hidden)])
        lagging = " CBS is lagging (included in DDF Value; a refresh is pending)."
        star = " Razzball's number for Josh Allen is unusually low"
        self.assertEqual(star + " (included in DDF Value).", line(razzball=AMBER))
        self.assertEqual(lagging, line(cbs=self.LAG))
        self.assertEqual(lagging + star + " (included in DDF Value).", line(cbs=self.LAG, razzball=AMBER))
        self.assertEqual(star + ".", line(["razzball"], razzball=AMBER), "left out by another check")
        self.assertEqual("", line(razzball=self.LAG))

    def test_the_v2_chip(self):
        def chip(hold):
            return node(V2_CHIP, {"razzball": {"validationHold": hold}})
        self.assertEqual(["⚑ One low number", "Razzball's number for Josh Allen is unusually low: included in DDF Value."], chip(AMBER))
        self.assertEqual(["⚑ Lagging", "Razzball is lagging: included in DDF Value, a refresh is pending."], chip(self.LAG))
        self.assertEqual("⏸ Paused", chip(self.LAG | {"hold_level": "red"})[0])


PAGE_RULE = r"""
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const HOLD_FIELDS = ["validationHold", "promotionHold"], HOLD_DERIVED_SERIES = {razzball: ["razzball_vorp"]};
let data, now, weekView = null;
const sourceMissingFromData = () => false, sourceValidationStatus = () => now.validation, divergenceExcluded = () => now.excluded;
const scoreLabel = () => "PPR", teams = 12, compositeKeyOlderWeek = () => false, activeReferenceWeek = () => 7;
""" + "\n".join(widget_function(f) for f in ("sectionHold", "seriesHold", "compositeBlock", "eligibilityReason")) + r"""
process.stdout.write(JSON.stringify(cases.map((c) => {
  now = c; data = {sources: {razzball: c.hold ? {validationHold: c.hold} : {}}};
  return eligibilityReason("razzball", new Map(c.listed ? [[1, 20]] : []));
})));
"""

GET_VALUES = r"""
const fs = require("fs"), [modelPath, fn, root] = process.argv.slice(1);
const V = require(modelPath), {mapLeague} = require(fn + "/league.ts"), {planWeek, buildPipelineInput} = require(fn + "/pipeline.ts");
const read = (p) => JSON.parse(fs.readFileSync(root + "/" + p, "utf8")), lineupConfig = read("config/lineup_parameters.json");
const detail = read("data/fixtures/current/comparison-sources-data.json"), players = read("data/fixtures/current/players.json").players;
const mapped = mapLeague({scoring: "ppr", teams: 12}, lineupConfig);
process.stdout.write(JSON.stringify(JSON.parse(fs.readFileSync(0, "utf8")).map((c) => {
  const sources = {...detail.sources, razzball: {...detail.sources.razzball, validationHold: c.hold || undefined}};
  const bundle = {ValueModel: V, detail: {...detail, sources, divergence_exclusions: c.excluded ? ["razzball"] : []}, players, lineupConfig};
  const input = buildPipelineInput(bundle, mapped, planWeek(bundle, mapped, null, "2026-12-30"));
  const rows = V.runValuePipeline(input).rows;
  return Object.fromEntries(Object.entries(rows).map(([k, r]) => [k, [r.ddfByVersion.blended.value, r.ddfByVersion.projections.value]]));
})));
"""


class NoValueChanges(unittest.TestCase):
    """The amber hold against no hold, in the three engines. The red hold is the control: it must differ."""

    def test_the_pages_rule(self):
        states = [{"validation": v, "excluded": e, "listed": n} for v in ("live", "candidate") for e in (False, True) for n in (True, False)]
        plain, amber, red = ([*node(PAGE_RULE, [{**s, "hold": hold} for s in states])] for hold in (None, AMBER, RED))
        for state, a, b in zip(states, plain, amber):
            with self.subTest(**state):
                self.assertEqual(a, b)
        self.assertIsNone(amber[0])
        self.assertTrue(red[0]["hidden"])

    def test_get_values(self):
        plain, amber, red, out, out_amber = node(
            GET_VALUES, [{}, {"hold": AMBER}, {"hold": RED}, {"excluded": True}, {"excluded": True, "hold": AMBER}],
            REPO / "app/trade-value-chart/assets/value-model.js", REPO / "supabase/functions/get-values", REPO)
        self.assertGreater(len(plain), 300)
        self.assertEqual(plain, amber)
        self.assertNotEqual(plain, red)
        self.assertEqual(out, out_amber)
        self.assertNotEqual(plain, out)

    def test_value_reference(self):
        doc = json.loads((DATA / "comparison-sources-data.json").read_text(encoding="utf-8"))

        def values(hold=None, exclusions=None):
            d = copy.copy(doc)
            d["sources"] = {**doc["sources"], "razzball": {k: v for k, v in doc["sources"]["razzball"].items() if k != "validationHold"}}
            if hold:
                d["sources"]["razzball"]["validationHold"] = hold
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "fixture.json"
                path.write_text(json.dumps(d), encoding="utf-8")
                inp = ref.Inputs.load(path, DATA / "players.json")
            rows = ref.Setting(inp, "ppr", 12, divergence_exclusions=exclusions).result()["rows"]
            return {k: [r["ddf"][v]["value"] for v in ("blended", "projections")] for k, r in rows.items()}
        plain, out = values(), values(None, {"razzball"})
        self.assertGreater(len(plain), 300)
        self.assertEqual(plain, values(AMBER))
        self.assertNotEqual(plain, values(RED))
        self.assertEqual(out, values(AMBER, {"razzball"}))
        self.assertNotEqual(plain, out)


if __name__ == "__main__":
    unittest.main()
