"""Draft tool TE premium (JEG-1838): import with provenance, re-pricing, and the
"not in values yet" tag.

- TE premium 0 (or absent) leaves the model byte-identical.
- A TE premium adds TE projected receptions x the bonus to TE points before the
  value build; other positions' points are unchanged.
- A TE priced by the market fallback (no receptions) keeps its market price and
  is tagged on the board.
- Sleeper (bonus_rec_te), the ESPN API (stat 53, slot-6 override) and the
  Yahoo/Sleeper paste readers import it as scoring.bonus_rec_te, "imported".
- Setup shows the field with its source tag, and "not in values yet" only when
  the values on screen were built without it.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.draft_app_fixture import bundle
from tests.test_draft_core import run

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "draft_league"


def _bundle_with_market_te():
    b = bundle()
    # TE Player 06 loses his projection: no receptions, so the market prices him.
    for p in b["players"]:
        if p["name"] == "TE Player 06":
            p["proj"] = None
            p["vegas"] = None
    return b


MODEL_JS = """
const base = C.normalizeLeague(Object.assign(C.defaultLeague(), {}));
const withScoring = extra => C.normalizeLeague(Object.assign({}, base, { scoring: Object.assign({}, base.scoring, extra) }));
const strip = m => JSON.stringify({ prices: m.prices, values: m.values, order: m.order, tiers: m.tiers, counts: m.counts,
  league: m.league, tePremiumMissed: m.tePremiumMissed });
"""


class TePremiumZeroIsByteIdentical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run(MODEL_JS + """
const absent = C.buildModel(input, base, {}, LINEUP);
const zero = C.buildModel(input, withScoring({ bonus_rec_te: 0 }), {}, LINEUP);
const zeroImported = C.normalizeLeague(Object.assign({}, base, { scoring: Object.assign({}, base.scoring, { bonus_rec_te: 0 }),
  provenance: { 'scoring.bonus_rec_te': 'imported' } }));
const zeroBuild = C.buildModel(input, zeroImported, {}, LINEUP);
const raw = E.ddfDraftValues({ league: { teams: 12, budget: 200, scoring: base.scoring, slots: base.slots },
  players: Object.fromEntries(input.players.filter(p => p.proj).map(p => [p.key, { pos: p.pos, name: p.name }])),
  projections: { fp: Object.fromEntries(input.players.filter(p => p.proj).map(p => [p.key, p.proj])) },
  lineupConfig: LINEUP });
const rawZero = E.ddfDraftValues({ league: { teams: 12, budget: 200, scoring: Object.assign({}, base.scoring, { bonus_rec_te: 0 }), slots: base.slots },
  players: Object.fromEntries(input.players.filter(p => p.proj).map(p => [p.key, { pos: p.pos, name: p.name }])),
  projections: { fp: Object.fromEntries(input.players.filter(p => p.proj).map(p => [p.key, p.proj])) },
  lineupConfig: LINEUP });
const st = C.newState(withScoring({ bonus_rec_te: 0 }));
const stBase = C.newState(base);
return { absent: strip(absent), zero: strip(zero), zeroBuild: strip(zeroBuild),
  absentFull: JSON.stringify(absent), zeroFull: JSON.stringify(zero),
  raw: JSON.stringify(raw), rawZero: JSON.stringify(rawZero), rawHasKey: 'tePremiumMissed' in rawZero,
  modelHasKey: 'tePremiumMissed' in zero, scoringKeys: Object.keys(zero.league.scoring),
  link: await C.encodeState(st), linkBase: await C.encodeState(stBase) };
""", _bundle_with_market_te())

    def test_model_is_byte_identical(self):
        self.assertEqual(self.out["zero"], self.out["absent"])
        self.assertEqual(self.out["zeroBuild"], self.out["absent"])
        self.assertEqual(self.out["zeroFull"], self.out["absentFull"])

    def test_engine_output_is_byte_identical(self):
        self.assertEqual(self.out["rawZero"], self.out["raw"])
        self.assertFalse(self.out["rawHasKey"])
        self.assertFalse(self.out["modelHasKey"])

    def test_league_shape_and_link_unchanged(self):
        self.assertNotIn("bonus_rec_te", self.out["scoringKeys"])
        self.assertEqual(self.out["link"], self.out["linkBase"])


class TePremiumReprices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run(MODEL_JS + """
const off = C.buildModel(input, base, {}, LINEUP);
const on = C.buildModel(input, withScoring({ bonus_rec_te: 0.5 }), {}, LINEUP);
const key = name => input.players.find(p => p.name === name).key;
// Points the build sees: same call with a capture of the pipeline input.
const VM = global.ValueModel || require('./app/trade-value-chart/assets/value-model.js');
const seen = [];
const orig = VM.runValuePipeline;
VM.runValuePipeline = function (args) { seen.push(args.sources.draft.values); return orig.apply(this, arguments); };
C.buildModel(input, base, {}, LINEUP);
C.buildModel(input, withScoring({ bonus_rec_te: 0.5 }), {}, LINEUP);
VM.runValuePipeline = orig;
const te1 = key('TE Player 01'), te3 = key('TE Player 03'), wr1 = key('WR Player 01'), rb1 = key('RB Player 01'), te6 = key('TE Player 06');
const proj = k => input.players.find(p => p.key === k).proj;
return { offTe1: off.values[te1], onTe1: on.values[te1], ppgOff: seen[0], ppgOn: seen[1],
  te1, te3, wr1, rb1, te6, te3Rec: proj(te3).rec,
  missed: on.tePremiumMissed, offSource: off.prices.source[te6], onOurs: on.prices.ours[te6], offOurs: off.prices.ours[te6],
  te1Vegas: input.players.find(p => p.key === te1).vegas };
""", _bundle_with_market_te())

    def test_te_points_gain_receptions_times_bonus(self):
        o = self.out
        # TE Player 03 is projection-only: his rec comes straight from the projection.
        self.assertAlmostEqual(o["ppgOn"][o["te3"]] - o["ppgOff"][o["te3"]], o["te3Rec"] * 0.5 / 17, places=9)
        # TE Player 01 has a Vegas receptions line (scaled); his bonus uses the merged line, so it is > 0.
        self.assertGreater(o["ppgOn"][o["te1"]], o["ppgOff"][o["te1"]])

    def test_other_positions_points_unchanged(self):
        o = self.out
        for k in (o["wr1"], o["rb1"]):
            self.assertEqual(o["ppgOn"][k], o["ppgOff"][k])

    def test_te_value_rises(self):
        self.assertGreater(self.out["onTe1"], self.out["offTe1"])

    def test_market_te_is_flagged_not_guessed(self):
        o = self.out
        self.assertEqual(o["offSource"], "market")
        self.assertEqual(o["missed"], {o["te6"]: "market"})
        self.assertNotIn(o["te6"], o["ppgOn"])


class TePremiumImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lg = json.loads((FIX / "sleeper_league.json").read_text())
        lg["scoring_settings"]["bonus_rec_te"] = 0.5
        espn = json.loads((FIX / "espn_league.json").read_text())
        for item in espn["settings"]["scoringSettings"]["scoringItems"]:
            if item["statId"] == 53:
                item["pointsOverrides"] = {"6": item["points"] + 0.75}
        yahoo = (FIX / "yahoo_settings_paste-reconstructed.txt").read_text()
        sleeper = (FIX / "sleeper_settings_paste-reconstructed.txt").read_text()
        cls.out = run("""
const L = require('./app/draft/draft-league.js');
const i = input;
const read = t => { const r = L.parsePaste(t); return { te: r.league.scoring.bonus_rec_te, src: r.league.provenance['scoring.bonus_rec_te'],
  unread: r.unread, found: r.found, rec: r.league.scoring.rec }; };
const rows = ['TE Premium Receptions\\t0.5', 'Tight End Premium 0.5 pts', 'TE Premium\\n0.5', 'Reception Bonus - TE\\t1',
  'Tight End Premium Receiving Yards\\t0.5', 'TE-Premium Receiving Yards\\t0.5', 'TE Premium\\t0'];
const paste = {};
for (const [name, text] of [['yahoo', i.yahoo], ['sleeper', i.sleeper]]) paste[name] = rows.map(r => read(text + '\\n' + r));
const sl = L.fromSleeper(i.lg, [], []);
const es = L.fromEspn(i.espn);
const state = C.newState(C.normalizeLeague(sl));
const back = await C.decodeLink(await C.encodeState(state));
return { paste, rows, sleeper: { te: sl.scoring.bonus_rec_te, prov: sl.provenance, notes: sl.notes },
  espn: { te: es.scoring.bonus_rec_te, prov: es.provenance, notes: es.notes, rec: es.scoring.rec },
  link: { te: back.league.scoring.bonus_rec_te, src: back.league.provenance['scoring.bonus_rec_te'] } };
""", {"lg": lg, "espn": espn, "yahoo": yahoo, "sleeper": sleeper})

    def test_sleeper_api(self):
        s = self.out["sleeper"]
        self.assertEqual(s["te"], 0.5)
        self.assertEqual(s["prov"], {"scoring.bonus_rec_te": "imported"})
        self.assertFalse([n for n in s["notes"] if "bonus_rec_te" in n])

    def test_espn_api_override_less_base(self):
        e = self.out["espn"]
        self.assertEqual(e["te"], 0.75)
        self.assertEqual(e["prov"], {"scoring.bonus_rec_te": "imported"})
        self.assertFalse([n for n in e["notes"] if "for TE" in n])

    def test_paste_rows(self):
        for provider in ("yahoo", "sleeper"):
            got = self.out["paste"][provider]
            for row, r in zip(self.out["rows"], got):
                label = row.replace("\t", " ")
                if "Receiving Yards" in row:
                    self.assertIsNone(r.get("te"), (provider, row))
                    self.assertIn(label, r["unread"], (provider, row))
                elif row.endswith("\t0"):
                    self.assertIsNone(r.get("te"), (provider, row))  # 0 is no premium
                else:
                    want = 1 if "Bonus" in row else 0.5
                    self.assertEqual(r["te"], want, (provider, row))
                    self.assertEqual(r["src"], "imported", (provider, row))
                    self.assertIn("scoring.bonus_rec_te", r["found"])
                    self.assertFalse([u for u in r["unread"] if "TE" in u or "Tight" in u], (provider, row))

    def test_link_round_trip(self):
        self.assertEqual(self.out["link"], {"te": 0.5, "src": "imported"})


class TePremiumSetupTags(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run("""
const fs = require('fs');
const src = fs.readFileSync('app/draft/draft-app.js', 'utf8');
const start = src.indexOf('  function settingSourceTag(');
const end = src.indexOf('  // ----------------------------------------------------------------- render', start);
const render = new Function('app', 'C', 'SCORING_FIELDS', 'esc', 'Ke', src.slice(start, end) + '\\nreturn setupHtml();');
const draw = (league, model, fixed) => render({ state: C.newState(league), model, fixedModel: !!fixed, setup: {},
  calc: { derived: { teams: [] }, board: { maxBids: [] } } }, C, [['rec', 'Receptions']], String, { html: () => '' });
const lg = C.normalizeLeague(Object.assign(C.defaultLeague(), { scoring: Object.assign({}, C.defaultLeague().scoring, { bonus_rec_te: 0.5 }),
  provenance: { 'scoring.bonus_rec_te': 'imported' } }));
const applied = { tePremiumMissed: {} };
const editStart = src.indexOf('  function editLeague(');
const app = { state: C.newState(C.defaultLeague()) };
const edit = Function('app', 'C', 'rebuild', 'commit', src.slice(editStart, src.indexOf('\\n  }', editStart) + 4) + '\\nreturn editLeague;')(app, C, () => {}, () => {});
edit(l => { l.scoring.bonus_rec_te = 1; });
const edited = JSON.parse(JSON.stringify(app.state.league));
edit(l => { l.scoring.bonus_rec_te = 0; });
return { applied: draw(lg, applied), stale: draw(lg, { }), fixed: draw(lg, applied, true), none: draw(C.defaultLeague(), {}),
  edited, cleared: app.state.league };
""")

    def test_field_with_imported_tag(self):
        html = self.out["applied"]
        self.assertIn('TE premium (extra per TE catch) <span class="small muted" data-setting-source="imported">(imported)</span>', html)
        self.assertIn('data-score="bonus_rec_te" value="0.5"', html)
        self.assertNotIn("not in values yet", html)

    def test_not_in_values_yet_when_values_built_without_it(self):
        self.assertIn("(not in values yet)", self.out["stale"])
        self.assertIn("(not in values yet)", self.out["fixed"])

    def test_no_premium_no_tag(self):
        html = self.out["none"]
        self.assertIn('data-score="bonus_rec_te" value="0"', html)
        self.assertNotIn("not in values yet", html)

    def test_edit_marks_edited_and_zero_drops_key(self):
        self.assertEqual(self.out["edited"]["scoring"]["bonus_rec_te"], 1)
        self.assertEqual(self.out["edited"]["provenance"]["scoring.bonus_rec_te"], "edited")
        self.assertNotIn("bonus_rec_te", self.out["cleared"]["scoring"])


class TePremiumEnginePaths(unittest.TestCase):
    """Vegas-only, points-only, no-receptions and override paths of ddfDraftValues (review of 43a4e2bfa)."""

    @classmethod
    def setUpClass(cls):
        cls.out = run("""
const b = input;
const skill = b.players.filter(p => ['QB', 'RB', 'WR', 'TE'].includes(p.pos));
const tes = skill.filter(p => p.pos === 'TE');
const vegasTe = tes[20], pointsTe = tes[21], noRecTe = tes[22], overTe = tes[23];
const players = Object.fromEntries(skill.map(p => [p.key, { pos: p.pos, name: p.name }]));
const proj = Object.fromEntries(skill.filter(p => p.proj).map(p => [p.key, p.proj]));
delete proj[vegasTe.key];
proj[pointsTe.key] = 150;
const { rec, ...noRec } = proj[noRecTe.key]; proj[noRecTe.key] = noRec;
const v = vegasTe.proj;
const vegas = { [vegasTe.key]: { rec: 50, rec_yds: 600, rec_tds: 4, covered: ['rec', 'rec_yds', 'rec_tds'] } };
const base = { teams: 12, budget: 200, scoring: Object.assign({}, E.SCORING_PRESETS.half), slots: C.defaultLeague().slots };
const VM = require('./app/trade-value-chart/assets/value-model.js');
const seen = [];
const orig = VM.runValuePipeline;
VM.runValuePipeline = function (args) { seen.push(args.sources.draft.values); return orig.apply(this, arguments); };
const build = (bonus, overrides) => E.ddfDraftValues({ league: Object.assign({}, base, { scoring: Object.assign({}, base.scoring, bonus == null ? {} : { bonus_rec_te: bonus }) }),
  players, projections: { fp: proj }, vegas, vegasScale: false, lineupConfig: LINEUP, overrides: overrides || {} });
const off = build(null), on = build(0.5), over = build(0.5, { [pointsTe.key]: 3 });
VM.runValuePipeline = orig;
return { vegasDelta: seen[1][vegasTe.key] - seen[0][vegasTe.key], vegasSource: on.source[vegasTe.key],
  pointsSame: seen[1][pointsTe.key] === seen[0][pointsTe.key], noRecSame: seen[1][noRecTe.key] === seen[0][noRecTe.key],
  missed: on.tePremiumMissed, overMissed: over.tePremiumMissed, keys: { pointsTe: pointsTe.key, noRecTe: noRecTe.key } };
""", bundle())

    def test_vegas_only_te_gets_premium_on_prop_receptions(self):
        self.assertEqual(self.out["vegasSource"], "vegas")
        self.assertAlmostEqual(self.out["vegasDelta"], 50 * 0.5 / 17, places=9)

    def test_points_only_and_no_receptions_are_flagged_not_guessed(self):
        k = self.out["keys"]
        self.assertTrue(self.out["pointsSame"])
        self.assertTrue(self.out["noRecSame"])
        self.assertEqual(self.out["missed"], {k["pointsTe"]: "points-only", k["noRecTe"]: "no-rec"})

    def test_override_clears_flag(self):
        self.assertEqual(self.out["overMissed"], {self.out["keys"]["noRecTe"]: "no-rec"})


class TePremiumImportEdges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lg = json.loads((FIX / "sleeper_league.json").read_text())
        espn = json.loads((FIX / "espn_league.json").read_text())
        yahoo = (FIX / "yahoo_settings_paste-reconstructed.txt").read_text()
        cls.out = run("""
const L = require('./app/draft/draft-league.js');
const espnWith = (ov, extra) => { const j = JSON.parse(JSON.stringify(input.espn));
  j.settings.scoringSettings.scoringItems.forEach(it => { if (it.statId === 53) Object.assign(it, { pointsOverrides: ov }, extra || {}); });
  return L.fromEspn(j); };
const base53 = input.espn.settings.scoringSettings.scoringItems.find(it => it.statId === 53).points;
const paste = row => { const r = L.parsePaste(input.yahoo + '\\n' + row); return { te: r.league.scoring.bonus_rec_te, src: r.league.provenance['scoring.bonus_rec_te'],
  unread: r.unread, notes: r.league.notes }; };
const sl = L.fromSleeper(Object.assign({}, input.lg, { scoring_settings: Object.assign({}, input.lg.scoring_settings, { bonus_rec_te: 15 }) }), [], []);
return { big: paste('TE Premium\\t15'), tiny: paste('TE Premium Receptions\\t0.0000001'), ppr: paste('TE Premium (PPR) 1.5'),
  sleeperBig: { te: sl.scoring.bonus_rec_te, notes: sl.notes },
  espnTiny: espnWith({ 6: base53 + 1e-10 }), espnBig: espnWith({ 6: base53 + 12 }), espnZero: espnWith({ 6: 0 }), base53 };
""", {"lg": lg, "espn": espn, "yahoo": yahoo})

    def test_out_of_range_is_listed_not_dropped(self):
        big = self.out["big"]
        self.assertIsNone(big.get("te"))
        self.assertIn("TE Premium 15", big["unread"])
        self.assertIn("TE Premium 15 (outside -10 to 10)", big["notes"])
        self.assertIsNone(self.out["sleeperBig"].get("te"))
        self.assertIn("bonus_rec_te 15 (read, not applied: outside -10 to 10)", self.out["sleeperBig"]["notes"])
        self.assertNotIn("bonus_rec_te", self.out["espnBig"]["scoring"])
        self.assertTrue([n for n in self.out["espnBig"]["notes"] if "for TE" in n])

    def test_tiny_value_is_no_premium(self):
        self.assertIsNone(self.out["tiny"].get("te"))
        self.assertIsNone(self.out["tiny"].get("src"))
        self.assertNotIn("bonus_rec_te", self.out["espnTiny"]["scoring"])
        self.assertEqual(self.out["espnTiny"]["provenance"], {})
        self.assertFalse([n for n in self.out["espnTiny"]["notes"] if "for TE" in n])

    def test_ambiguous_ppr_row_stays_unread(self):
        self.assertIsNone(self.out["ppr"].get("te"))

    def test_espn_override_zero_is_minus_base(self):
        self.assertEqual(self.out["espnZero"]["scoring"]["bonus_rec_te"], -self.out["base53"])


if __name__ == "__main__":
    unittest.main()
