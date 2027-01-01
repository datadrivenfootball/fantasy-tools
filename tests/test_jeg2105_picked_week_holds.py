"""JEG-2105: a source that already moved to the next week is priced on its saved copy when the reader picks the week
before, and that copy's own `held` list decides who is skipped.

The engines dropped the list there, so the holds read as unknown and a player Razzball does not list was skipped
instead of counting 0 (Daniel Jones read 43.2 instead of 28.8). The rules (Jeremy, 2026-12-23): unlisted counts 0;
"Numbers we withheld or failed to read never count as 0", so a held player is skipped, and so is everyone missing from
a saved week that says nothing about its holds.

The committed players are priced by get-values' own week plan and input (pipeline.ts), by value_reference.Setting, and
curve-widget.js's own week-view functions are run for the page. No dist, no browser, no sync.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "pipelines"))

import value_reference as ref  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import _node  # noqa: E402
from tests.test_jeg2098_missing_projection_text import widget_function, widget_reason  # noqa: E402

VALUE_MODEL = REPO / "app" / "trade-value-chart" / "assets" / "value-model.js"
FUNCTION = REPO / "supabase" / "functions" / "get-values"
WEEK = 15           # the week picked; Razzball serves WEEK + 1
FIELDS = {"espn": "espn_ppg", "cbsros": "cbsros_ppg", "razzball": "rz_ppg"}
SCORINGS = ("standard", "half_ppr", "ppr")
HELD_NOTE = "razzball ppr is 40% of the mean"
HELD_TEXT = "Razzball projects this player, but we hold its number back"
MISSING = object()
SENTINEL = REPO / "tests/fixtures/saved_week_holds_sentinel.json"

EDGE = r"""
const fs = require("fs");
const [modelPath, fn, lineupPath] = process.argv.slice(1);
const V = require(modelPath), {mapLeague} = require(fn + "/league.ts");
const {planWeek, buildPipelineInput} = require(fn + "/pipeline.ts"), {priorBlock} = require(fn + "/analysis.ts");
const lineupConfig = JSON.parse(fs.readFileSync(lineupPath, "utf8"));
const mapped = mapLeague({scoring: "ppr", teams: 12}, lineupConfig);
const out = JSON.parse(fs.readFileSync(0, "utf8")).map((c) => {
  const ValueModel = c.old_model ? {...V, savedWeekHolds: undefined} : V;
  const bundle = {ValueModel, detail: c.detail, players: c.players, lineupConfig, history: c.history};
  const plan = planWeek(bundle, mapped, c.week, "2026-12-16");
  if (!plan.ok) throw new Error(plan.error);
  const input = buildPipelineInput(bundle, mapped, plan), run = V.runValuePipeline(input);
  const block = priorBlock(bundle, input, run, plan.week, plan.served, "ppr");
  const pick = (f) => Object.fromEntries(Object.entries(run.rows).map(([k, r]) => [k, f(r)]));
  return {week: plan.week, held: input.sources.razzball.held, values: pick((r) => r.ddfByVersion.blended.value),
    sources: pick((r) => r.ddfByVersion.blended.sources), reasons: pick((r) => r.reasons.razzball || null),
    prior: block.series.ddf_value.values};
});
process.stdout.write(JSON.stringify(out));
"""

PAGE = r"""
const ValueModel = require(process.argv[1]);
const {week, index, doc, keys} = JSON.parse(require("fs").readFileSync(0, "utf8"));
const PIPELINE_SOURCE_KEYS = ["espn", "cbsros", "razzball"], HISTORY_SCORING_INDEX = {ppr: 2};
const selectedWeek = week, familyOf = () => "projection", scoringField = () => "ppr", scoreLabel = () => "PPR";
const canonicalByKey = new Map(keys.map((k) => [k, {}]));
const historyNow = () => index, historyWeekDocNow = () => doc, currentNatives = () => new Map([[1, 1]]);
const eligibilityReason = () => null, historyNatives = () => new Map(), sourceLabel = (k) => k;
const servedWeekOf = (k) => ({served: index.served[k]}), mapToValues = (m) => Object.fromEntries(m);
const pipelineSetting = () => ({}), pipelinePlayers = () => ({}), pipelineLabel = (k) => k, basisConfig = null;
const resolvedLineup = () => null;
""" + "\n".join(widget_function(f) for f in ("historyPpg", "historyEntryOf", "weekNatives", "resolveWeekView", "runPipeline")) \
    .replace("ValueModel.runValuePipeline(", "((input) => input)(") + r"""
const view = resolveWeekView();
process.stdout.write(JSON.stringify({week: view.week, sources: runPipeline(view.savedNatives, ["razzball"]).sources}));
"""


def node(code: str, stdin, *args) -> object:
    proc = subprocess.run([_node(), "--experimental-strip-types", "--no-warnings", "-e", code, *map(str, args)],
                          input=json.dumps(stdin), capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


class PickedWeek(unittest.TestCase):
    """On the committed players, with the two players chosen from them."""

    PLAYERS = REPO / "data/fixtures/current/players.json"

    @classmethod
    def setUpClass(cls):
        doc = json.loads(cls.PLAYERS.read_text(encoding="utf-8"))
        cls.base = [{"player_key": int(p["player_key"]), "name": p["name"], "pos": p["pos"],
                     **{f: p.get(f) for f in FIELDS.values()}, "espn_status": p.get("espn_status")}
                    for p in doc["players"] if p.get("pos") in ref.POSITIONS and p.get("name")]
        listed = [p for p in cls.base if all((p[f] or {}).get("ppr") for f in FIELDS.values())]
        top = sorted(listed, key=lambda p: -p["espn_ppg"]["ppr"])
        # Two well-valued players Razzball lists, taken off its list for the saved week; HELD is always held then.
        cls.player, cls.held = doc.get("player", top[0]["player_key"]), doc.get("held", top[1]["player_key"])
        # name -> (`held` saved with the week, players held now, the week asked for)
        cls.cases = {
            "unlisted, saved holds": ([cls.held], [], WEEK),
            "held, saved holds": ([cls.held, cls.player], [], WEEK),
            "held then and now": ([cls.held, cls.player], [cls.player], WEEK),
            "no holds saved": (MISSING, [cls.held], WEEK),
            "empty holds saved": ([], [cls.held], WEEK),
            "next week": ([cls.held], [cls.held], WEEK + 1),
        }
        cls.edge = dict(zip(cls.cases, cls.run_edge([cls.case(*c) for c in cls.cases.values()])))

    @classmethod
    def rows(cls, missing=(), held=()) -> list:
        """The players rows with Razzball's number taken off `missing` and `held`, and the hold written on `held`."""
        gone = {*missing, *held}
        return [{**p, "rz_ppg": None if p["player_key"] in gone else p["rz_ppg"],
                 "rz_held": HELD_NOTE if p["player_key"] in held else None} for p in cls.base]

    @classmethod
    def doc(cls, week: int, held) -> dict:
        """A saved week: every projection's own numbers, Razzball without the two players."""
        sources = {}
        for key, field in FIELDS.items():
            ppg = {str(p["player_key"]): [p[field][s] for s in SCORINGS] for p in cls.rows([cls.player, cls.held]) if p[field]}
            if key == "espn":
                ppg.update({str(p["player_key"]): [0, 0, 0] for p in cls.base if ref.espn_projects_zero(p) and not p[field]})
            sources[key] = {"week": week, "complete": True, "ppg": ppg}
        if held is not MISSING:
            sources["razzball"]["held"] = held
        return {"week": week, "sources": sources}

    @classmethod
    def case(cls, saved_held, held_now, week, served=WEEK + 1, rows=None) -> dict:
        return {"week": week, "detail": {"sources": {k: {"label": k} for k in FIELDS}, "player_keys": {}},
                "players": rows or cls.rows(held=held_now),
                "history": {"index": {"served": {"espn": {"week": max(week, WEEK)}, "cbsros": {"week": max(week, WEEK)},
                                                 "razzball": {"week": served}}},
                            "docs": {str(WEEK): cls.doc(WEEK, saved_held), str(WEEK - 1): cls.doc(WEEK - 1, [cls.held])}}}

    @staticmethod
    def run_edge(cases: list) -> list:
        return node(EDGE, cases, VALUE_MODEL, FUNCTION, REPO / "config/lineup_parameters.json")

    def of(self, name: str, what: str, player=None):
        return self.edge[name][what][str(player or self.player)]

    def test_an_unlisted_player_counts_0(self):
        name = "unlisted, saved holds"
        self.assertEqual(self.edge[name]["week"], WEEK)
        self.assertEqual(self.of(name, "sources"), ["espn", "cbsros", "razzball"])
        self.assertAlmostEqual(self.of(name, "values"), self.of("no holds saved", "values") * 2 / 3, places=9)
        self.assertGreater(self.of(name, "values"), 1)

    def test_a_held_player_is_skipped(self):
        for name, player in (("held, saved holds", self.player), ("held then and now", self.player),
                             ("unlisted, saved holds", self.held)):
            self.assertEqual(self.of(name, "sources", player), ["espn", "cbsros"], name)
            self.assertEqual(self.of(name, "reasons", player).lower(), HELD_TEXT.lower(), name)

    def test_a_week_saved_without_holds_skips_and_never_counts_0(self):
        self.assertIsNone(self.edge["no holds saved"]["held"])
        for player in (self.player, self.held):    # one unlisted now too would count 0 under JEG-2100's stand-in
            self.assertEqual(self.of("no holds saved", "sources", player), ["espn", "cbsros"])
        # A counted "nobody held" is known, not unknown.
        self.assertEqual(self.of("empty holds saved", "sources"), ["espn", "cbsros", "razzball"])

    def test_the_picked_week_reads_as_it_did_when_it_was_served(self):
        for name, held in (("unlisted, saved holds", [self.held]), ("held, saved holds", [self.held, self.player])):
            live = self.run_edge([self.case(held, [], WEEK, served=WEEK,
                                            rows=self.rows([self.player, self.held], held))])[0]
            self.assertEqual(sorted(live["held"]), sorted(self.edge[name]["held"]), name)
            for what in ("values", "sources", "prior"):
                self.assertEqual(live[what], self.edge[name][what], f"{name}: {what}")

    def test_the_current_week_ignores_the_picked_weeks_holds(self):
        other = self.run_edge([self.case(MISSING, [self.held], WEEK + 1)])[0]
        self.assertEqual(self.edge["next week"]["week"], WEEK + 1)
        for what in ("held", "values", "sources"):
            self.assertEqual(other[what], self.edge["next week"][what])

    def test_a_model_published_before_the_rule_skips(self):
        old = self.run_edge([{**self.case([self.held], [], WEEK), "old_model": True}])[0]
        self.assertIsNone(old["held"])

    def test_value_reference_agrees(self):
        for name, (saved_held, held_now, week) in self.cases.items():
            c = self.case(saved_held, held_now, week)
            with tempfile.TemporaryDirectory() as tmp:
                fixture, players = Path(tmp) / "fixture.json", Path(tmp) / "players.json"
                fixture.write_text(json.dumps(c["detail"]), encoding="utf-8")
                players.write_text(json.dumps({"players": c["players"]}), encoding="utf-8")
                inp = ref.Inputs.load(fixture, players)
            hist = ref.History(Path("/nonexistent"))
            hist.index = c["history"]["index"]
            hist._weeks = {int(w): d for w, d in c["history"]["docs"].items()}
            setting = ref.Setting(inp, "ppr", 12, hist=hist, week=week)
            rows = setting.result()["rows"]
            prior = setting.prior_result()["rows"]
            with self.subTest(name):
                self.assertEqual(setting.week_view()["week"], week)
                self.assertGreater(len(self.edge[name]["values"]), 100)
                for k, v in self.edge[name]["values"].items():
                    self.assertAlmostEqual(v or 0, rows[int(k)]["ddf"]["blended"]["value"] or 0, places=6, msg=k)
                for k, v in self.edge[name]["prior"].items():
                    self.assertAlmostEqual(v, prior[int(k)]["ddf"]["blended"]["value"], places=6, msg=k)

    def test_sources_given_only_natives_read_the_holds_as_unknown(self):
        """The research scripts (tools/research*) price a week from its natives alone: unknown holds, never today's."""
        setting = object.__new__(ref.Setting)
        setting.inp = ref.Inputs.__new__(ref.Inputs)
        object.__setattr__(setting.inp, "players", {1: {"rz_held": HELD_NOTE}})
        natives = {k: {1: 5.0} for k in ("espn", "razzball", "fantasycalc")}
        held = {k: src.held for k, src in setting._sources(natives).items()}
        self.assertEqual(held, {k: ref.projection_holds(k, None) if ref.FAMILY[k] == "projection" else None for k in natives})
        self.assertIsNone(held["razzball"])

    def test_the_page_passes_the_saved_holds(self):
        for held, want in (([self.held], [self.held]), ([], []), (MISSING, None)):
            c = self.case(held, [self.player], WEEK)
            got = node(PAGE, {"week": WEEK, "index": c["history"]["index"], "doc": c["history"]["docs"][str(WEEK)],
                              "keys": [p["player_key"] for p in self.base]}, VALUE_MODEL)
            self.assertEqual(got["week"], WEEK)
            self.assertEqual(list(got["sources"]), ["razzball"])       # the one source priced on its saved copy
            self.assertEqual(got["sources"]["razzball"]["held"], want)
            self.assertNotIn(str(self.player), got["sources"]["razzball"]["values"])

    def test_the_page_text_of_a_player_held_only_in_the_picked_week(self):
        self.assertEqual(widget_reason({"player_key": 5}, [5]), HELD_TEXT)
        self.assertEqual(widget_reason({"player_key": 5}, [6]), "Razzball doesn't project this player")


class SavedSentinel(PickedWeek):
    """The same checks on the saved case, which later data refreshes cannot change."""

    PLAYERS = SENTINEL


if __name__ == "__main__":
    unittest.main()
