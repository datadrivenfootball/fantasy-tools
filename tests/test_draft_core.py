"""Draft tool Phase 1 core (JEG-1667): app/draft/draft-core.js and draft-data.js under Node.

Gates covered here (no browser):
- the engine.md worked example through DraftCore.board (state -> teams -> engine) matches to the dollar,
  with room and with personal inflation, and the rival-cap variant;
- a mid-draft state encodes to a "#s=<token>+<check>" link and decodes to a deep-equal state; a cut or
  mistyped link fails its check; a trade-site (version 1) token is refused;
- the stale warning turns on when the pull is older than a day;
- a full 12-team board recomputes in under 200 ms;
- the data bundle is assembled without guessing names.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.draft_app_fixture import PULLED_AT, bundle

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "draft_worked_example.json").read_text())

PRELUDE = """
const C = require('./app/draft/draft-core.js');
const D = require('./app/draft/draft-data.js');
const E = require('./app/draft/draft-engine.js');
const LINEUP = require('./config/lineup_parameters.json');
const input = JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'));
"""


def run(body: str, payload=None):
    """Run an async JS body with C, D, E, LINEUP and `input`; it must return a JSON value."""
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
    js = PRELUDE + "(async () => {" + body + "})().then(v => process.stdout.write(JSON.stringify(v)));"
    proc = subprocess.run([node, "-e", js, f.name], capture_output=True, text=True, cwd=ROOT, timeout=120)
    Path(f.name).unlink()
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


# The worked example as a draft state: 3 teams with $30, sales in order, and a
# fixed price model (ours and market straight from the fixture).
WORKED_JS = """
const a = input.auction;
const ids = ['A', 'B', 'C'];
const league = C.normalizeLeague({ teams: ids.map(n => ({ name: n, budget: 30 })), budget: 30, minBid: 1,
  slots: Object.assign({ QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 0 }, a.league.slots),
  scoring: E.SCORING_PRESETS.half });
const pos = {}, ours = {}, market = {}, source = {}, players = {};
Object.entries(a.players).forEach(([k, p]) => { pos[k] = p.pos; ours[k] = p.ours; market[k] = p.market; source[k] = 'proj'; players[k] = { key: k, name: k, pos: p.pos }; });
(input.sales || a.sold).forEach(s => { pos[s.key] = s.pos; players[s.key] = { key: s.key, name: s.key, pos: s.pos }; });
const order = Object.keys(a.players).concat((input.sales || a.sold).map(s => s.key));
const model = { league: C.engineLeague(league), players, pos, prices: { ours, market, source }, values: {}, tiers: {}, order };
const state = C.newState(league);
state.me = 0;
state.ourFactor = input.factor;
state.picks = (input.sales || a.sold).map(s => [s.key, ids.indexOf(s.team), s.price]);
const b = C.board(state, model);
return { rows: b.rows, maxBids: b.board.maxBids, inflation: b.inflation, teams: b.derived.teams };
"""


class WorkedExample(unittest.TestCase):
    """engine.md "Worked example": the board the page draws, from a draft state."""

    def check(self, factor, expected_rows, sales=None):
        out = run(WORKED_JS, {"auction": FIXTURE["auction"], "factor": factor, "sales": sales})
        for key, exp in expected_rows.items():
            row = out["rows"][key]
            for field in ("walkAway", "pushFloor", "buyLimit"):
                if field in exp:
                    self.assertEqual(row[field], exp[field], f"{key} {field} ({factor})")
            if "oursInflated" in exp:
                self.assertAlmostEqual(row["oursInflated"], exp["oursInflated"], places=6, msg=f"{key} oursInflated ({factor})")
            # Market is held where the draft opened (JEG-2311): $90 for 12 spots is $78 spare over $40 of
            # value, so 1.95 all draft. The fixture's own 1.25 is the engine without heldFactors.
            self.assertAlmostEqual(row["marketInflated"], 1 + (FIXTURE["auction"]["players"][key]["market"] - 1) * 1.95, places=6, msg=f"{key} marketInflated ({factor})")
        return out

    def test_room_inflation_matches_to_the_dollar(self):
        exp = FIXTURE["auction"]["expected"]
        out = self.check("room", exp["rows"])
        self.assertEqual(out["maxBids"], {"0": 13, "1": 13, "2": 27})
        self.assertAlmostEqual(out["inflation"]["room"], 1.25)
        self.assertAlmostEqual(out["inflation"]["market"], 1.95)
        self.assertEqual(out["inflation"]["moneyLeft"], 58)
        self.assertEqual([t["budgetLeft"] for t in out["teams"]], [15, 14, 29])
        self.assertEqual({k: v for k, v in out["teams"][0]["open"].items() if v}, {"QB": 1, "WR": 1, "TE": 1})
        # the doc's table, spelled out
        self.assertEqual([out["rows"][k]["walkAway"] for k in ("P5", "P6", "P7", "P8", "P9", "P11", "P12")], [13, 12, 0, 7, 7, 2, 2])
        self.assertEqual([out["rows"][k]["pushFloor"] for k in ("P5", "P6", "P7", "P8", "P9", "P11", "P12")], [13, 12, None, 7, 7, 2, 2])

    def test_personal_inflation_matches_to_the_dollar(self):
        out = self.check("personal", FIXTURE["auction"]["expected_personal"]["rows"])
        self.assertAlmostEqual(out["inflation"]["personal"], 0.8)
        self.assertEqual([out["rows"][k]["walkAway"] for k in ("P5", "P6", "P7", "P8", "P9", "P11", "P12")], [9, 8, 0, 5, 5, 1, 1])
        self.assertEqual([out["rows"][k]["pushFloor"] for k in ("P5", "P6", "P8", "P9", "P11", "P12")], [9, 8, 5, 5, 1, 1])

    def test_rival_cap_variant(self):
        # Only B has an open QB slot: B bought the RB and TE instead, C the QB.
        sales = [{"key": "P1", "pos": "RB", "team": "A", "price": 15}, {"key": "P2", "pos": "RB", "team": "B", "price": 10},
                 {"key": "P3", "pos": "TE", "team": "B", "price": 6}, {"key": "P4", "pos": "QB", "team": "C", "price": 1}]
        out = run(WORKED_JS, {"auction": FIXTURE["auction"], "factor": "room", "sales": sales})
        self.assertEqual({k: v for k, v in out["teams"][1]["open"].items() if v}, {"QB": 1, "WR": 1})
        self.assertEqual(out["rows"]["P5"]["buyLimit"], 13)
        self.assertEqual(out["rows"]["P5"]["pushFloor"], 12)


HELD_JS = """
const st = C.newState(C.defaultLeague());
if (input.teams) st.league.teams = st.league.teams.slice(0, input.teams);
const N = st.league.teams.length;
const m = C.buildModel(input.bundle, st.league, {}, LINEUP);
const sell = (n, share) => { for (let i = 0; i < n; i++) { const k = C.derive(st, m).available[0]; st.picks.push([k, i % N, Math.max(1, Math.round((m.prices.market[k] || 1) * share))]); } };
const state = () => C.engineState(st, m, C.derive(st, m));
const live = () => { const s = state(); delete s.heldFactors; return s; };
const { pricer } = await import(process.cwd() + '/tools/draft_inflation_rules.mjs');
const { startPrices } = await import(process.cwd() + '/tools/draft_start_rules.mjs');
const OURS = ['ours', 'oursInflated', 'oursInflatedRoom', 'walkAway', 'rosterValue', 'buyLimit', 'pushFloor', 'myMaxBid', 'rivalCeiling'];
"""


class HeldRoomPrices(unittest.TestCase):
    """Should sell, Consensus and Draft site hold still all draft (JEG-2311) and, in rooms of 10 or more,
    open at the published price plus equal dollars (JEG-2353). Jeremy, 2026-12-31: "A" to both."""

    def test_sales_do_not_move_the_room_and_do_not_touch_ours(self):
        for teams, small in ((12, False), (8, True)):
            with self.subTest(teams=teams):
                out = run(HELD_JS + """
const open = E.board(state()), openLive = E.board(live()), pub = m.prices.published;
const rule = pub ? (q => k => q.map[k])(startPrices('Q', state(), pub.market)) : pricer('B', state(), m.prices.market, { held: openLive.inflation.market.factor });
sell(N * 5, 0.6);
const now = E.board(state()), was = E.board(live()), at = Object.fromEntries(open.rows.map(r => [r.key, r]));
return { published: !!pub, liveMove: was.inflation.market.factor / openLive.inflation.market.factor,
  moved: now.rows.filter(r => r.marketInflated !== at[r.key].marketInflated || r.platformInflated !== at[r.key].platformInflated).length,
  oursDiffer: now.rows.filter((r, i) => OURS.some(f => r[f] !== was.rows[i][f])).length,
  rule: Math.max(...now.rows.map(r => Math.abs((r.marketInflated ?? 0) - (m.prices.market[r.key] > 0 ? rule(r.key) : 0)))),
  room: now.rows.slice(0, 20).map(r => [E.opponentModel(state(), r.key, {}).roomPrice, (r.marketInflated + r.platformInflated) / 2]),
  priced: now.rows.filter(r => r.marketInflated != null).length };
""", {"bundle": bundle(), "teams": teams})
                self.assertEqual(out["published"], not small)
                self.assertGreater(out["liveMove"], 1.1)  # these sales would have moved it
                self.assertGreater(out["priced"], 50)
                self.assertEqual(out["moved"], 0)
                self.assertEqual(out["oursDiffer"], 0)
                self.assertLess(out["rule"], 1e-9)  # the rule that passed the test
                for got, want in out["room"]:
                    self.assertAlmostEqual(got, want, places=9)  # Should sell reads the held prices

    def test_keepers_count_and_later_changes_are_picked_up(self):
        for teams in (12, 8):
            with self.subTest(teams=teams):
                out = run(HELD_JS + """
const IDS = ['market', 'platform'], pub = m.prices.published;
const f = () => { const h = state().heldFactors; return IDS.map(x => pub ? h[x].add : h[x]); };
const want = keep => { const s = Object.assign({}, st, { picks: keep }), es = Object.assign(C.engineState(s, m, C.derive(s, m)), { heldFactors: null });
  return IDS.map(x => pub ? startPrices('Q', es, pub[x]).add : E.boardCache(es)[x].factor); };
const res = [], check = keep => res.push({ got: f(), want: want(keep) });
check([]);
const keep = [[m.order[0], 1, 5, 2], [m.order[3], 2, 9, 3]];
st.picks = keep.slice(); check(keep);
sell(N * 2, 0.6); check(keep);
const late = [m.order[100], 4, 40, 2]; st.picks.push(late); check(keep.concat([late]));
st.league.teams[0].budget = 120; check(keep.concat([late]));
return res;
""", {"bundle": bundle(), "teams": teams})
                for i, r in enumerate(out):
                    for got, want in zip(r["got"], r["want"]):
                        self.assertAlmostEqual(got, want, places=9, msg=f"step {i}")
                self.assertGreater(out[1]["got"][0], out[0]["got"][0])  # bargain keepers leave the room more money
                self.assertEqual(out[1]["got"], out[2]["got"])  # sales change nothing
                self.assertNotEqual(out[2]["got"], out[3]["got"])  # a keeper added late does
                self.assertNotEqual(out[3]["got"], out[4]["got"])  # so does a budget

    def test_new_prices_are_picked_up(self):
        # Same league and keepers, other prices: a rebuilt model, then new price maps on the same model.
        out = run(HELD_JS + """
const f = mm => C.engineState(st, mm, C.derive(st, mm)).heldFactors.market.add;
const less = () => Object.assign({}, m.prices, { published: { platform: m.prices.published.platform,
  market: Object.fromEntries(Object.entries(m.prices.published.market).map(([k, v]) => [k, 1 + (v - 1) / 2])) } });
const first = f(m), rebuilt = f(Object.assign({}, m, { prices: less() })), again = f(m);
m.prices = less();
return { first, rebuilt, again, swapped: f(m) };
""", {"bundle": bundle()})
        self.assertGreater(out["rebuilt"], out["first"] + 1)  # cheaper list, same money: more dollars each
        self.assertEqual(out["again"], out["first"])
        self.assertEqual(out["swapped"], out["rebuilt"])

    def test_ten_teams_is_where_the_new_prices_start(self):
        out = run("""
const at = teams => { const L = { teams, budget: 200, minBid: 1, slots: { RB: 1, BN: 1, K: 1 } }, raw = { a: 61, b: 11, c: 2, d: 1, e: 0 };
  const r = E.roomPrices(raw, L); return { r, old: E.rescaleDollars(raw, L) }; };
return { nine: at(9), ten: at(10), half: E.roomPrices({ a: 61, b: 11 }, { teams: 10, budget: 100, minBid: 1, slots: { RB: 1 } }) };
""")
        self.assertEqual(out["nine"]["r"], {"dollars": out["nine"]["old"], "published": None})
        ten = out["ten"]["r"]
        self.assertEqual(ten["published"], {"a": 61, "b": 11, "c": 2})  # $1 and $0 players get no price
        # $1,970 above the minimums less $71 of listed value, over three listed players.
        for k, v in {"a": 61, "b": 11, "c": 2}.items():
            self.assertAlmostEqual(ten["dollars"][k], v + 1899 / 3, places=9)
        self.assertAlmostEqual(out["half"]["published"]["a"], 1 + 60 * 99 / 199, places=9)  # lists assume $200

    def test_prices_never_go_under_the_minimum_bid(self):
        # Dear lists in a poor room: the dollars are negative and the cheapest player stops at $1.
        out = run("""
const L = { teams: 10, budget: 200, minBid: 1, slots: { BN: 1 } }, raw = {};
for (let i = 0; i < 10; i++) raw['k' + i] = i < 9 ? 230 : 5;
return E.roomPrices(raw, L).dollars;
""")
        self.assertEqual(out["k9"], 1)
        self.assertAlmostEqual(sum(out.values()), 10 * 200 - 0, places=6)


class OpeningPricesOfBothLists(unittest.TestCase):
    """JEG-2353: each list opens on its own prices, and only players who fit the open spots share the dollars."""

    def test_draft_site_uses_its_own_list(self):
        b = bundle()
        for p in b["players"]:  # make the two lists differ
            p["espn"] = {k: (v * 0.5 + 3 if v else v) for k, v in p["espn"].items()}
            for f in p["ecr"].values():
                if f.get("rank") is not None:
                    f["rank"] = f["rank"] + (15 if p["pos"] == "RB" else 0)
        out = run(HELD_JS + """
const rows = E.board(state()).rows, es = state(), pub = m.prices.published, raw = Object.fromEntries(input.bundle.players.map(p => [p.key, p.espn[m.formats.espn]]));
const gap = x => { const q = startPrices('Q', es, pub[x]).map; return Math.max(...rows.filter(r => q[r.key] != null).map(r => Math.abs(r[x + 'Inflated'] - q[r.key]))); };
return { gaps: [gap('market'), gap('platform')], raw: Object.keys(pub.platform).every(k => Math.abs(pub.platform[k] - raw[k]) < 1e-9),
  differ: Object.keys(pub.platform).filter(k => pub.market[k] !== pub.platform[k]).length };
""", {"bundle": b})
        self.assertTrue(out["raw"])  # a $200 league: exactly what the site published
        self.assertGreater(out["differ"], 20)
        self.assertLess(max(out["gaps"]), 1e-9)

    def test_only_as_many_players_as_there_are_spots(self):
        out = run("""
const L = { teams: 10, budget: 200, minBid: 1, slots: { RB: 1, BN: 1 } }, raw = {}, pos = {};
for (let i = 0; i < 40; i++) { raw['k' + (10 + i)] = 60 - i; pos['k' + (10 + i)] = 'RB'; }
const r = E.roomPrices(raw, L), open = { RB: 0, BN: 1 };
const teams = Array.from({ length: 10 }, (_, id) => ({ id, budgetLeft: 100, open })), available = Object.keys(raw).slice(10);
return { priced: Object.keys(r.published).length, add: E.openingDollars({ league: L, teams, available, pos }, r.published) };
""")
        self.assertEqual(out["priced"], 20)  # 10 teams x 2 spots, of 40 listed
        # 10 spots left, $990 above the minimums; the next ten list at $50 down to $41 ($445 above $1).
        self.assertAlmostEqual(out["add"], (990 - 445) / 10, places=9)

    def test_dollars_stop_at_the_open_spots_when_more_players_are_listed(self):
        out = run("""
const L = { teams: 10, budget: 200, minBid: 1, slots: { RB: 1, BN: 1 } }, pub = {}, pos = {};
for (let i = 0; i < 20; i++) { pub['k' + (10 + i)] = 60 - i; pos['k' + (10 + i)] = 'RB'; }
const teams = Array.from({ length: 10 }, (_, id) => ({ id, budgetLeft: 100, open: { RB: 0, BN: 1 } }));
return E.openingDollars({ league: L, teams, available: Object.keys(pub), pos }, pub);
""")
        self.assertAlmostEqual(out, (990 - 545) / 10, places=9)  # $60 down to $51 is $545 above $1


class LinkRoundTrip(unittest.TestCase):
    def setUp(self):
        self.out = run("""
const st = C.newState(C.defaultLeague());
const m = C.buildModel(input, st.league, {}, LINEUP);
st.league.teams[3].budget = 185; st.league.teams[0].name = "Tiny Hands"; st.me = 4; st.ourFactor = 'room';
for (let i = 0; i < 61; i++) st.picks.push([m.order[i * 2], i % 12, 1 + (i * 7) % 40]);
st.overrides[m.order[5]] = 61.25; st.overrides[m.order[80]] = 0;
const token = await C.encodeState(st);
const back = await C.decodeLink('https://example.test/draft/#s=' + token);
const cut = await C.decodeLink('#s=' + token.slice(0, 40) + token.slice(41));
const spaced = await C.decodeLink('#s=' + token.replace('+', ' ') + '.');
const encoded = await C.decodeLink('#s=' + token.replace('+', '%2B') + '&x=1');
const v1 = 'LAECAwEBBgMBf_AwHclLCoAgFAXQrcRt6sSavSVEmzC7qPRFxAixtUed6SnIEK2QAy8IrKddoJDMtPKPFM1MSIELmRC03TMwcgu38c14ZELBMX2joXCamHZGSF_rCw+Pa';
return { token, want: C.normalizeState(st), back, cut, spaced, encoded, tradeSite: await C.decodeLink('#s=' + v1),
  none: await C.decodeLink('#find-trade'), crc: C.crc16('123456789'), check: C.checkChars(token.split('+')[0]) };
""", bundle())

    def test_mid_draft_link_reopens_deep_equal(self):
        self.assertEqual(self.out["back"], self.out["want"])
        self.assertEqual(len(self.out["back"]["picks"]), 61)
        self.assertEqual(self.out["back"]["league"]["teams"][3]["budget"], 185)
        self.assertEqual(self.out["back"]["me"], 4)
        self.assertEqual(self.out["back"]["ourFactor"], "room")
        self.assertEqual(sorted(self.out["back"]["overrides"].values()), [0, 61.3])

    def test_check_and_separators(self):
        self.assertEqual(self.out["crc"], 0x29B1)  # LINK-FORMAT.md check value
        self.assertEqual(self.out["token"].split("+")[1], self.out["check"])
        self.assertEqual(self.out["cut"], {"error": "checksum"})
        self.assertEqual(self.out["spaced"], self.out["want"])
        self.assertEqual(self.out["encoded"], self.out["want"])
        self.assertIsNone(self.out["none"])

    def test_trade_site_token_is_refused(self):
        # LINK-FORMAT.md section 6: a version 1 league link is not a draft state.
        self.assertEqual(self.out["tradeSite"], {"error": "format"})

    def test_link_is_short_enough_to_share(self):
        self.assertLess(len(self.out["token"]), 2000)


class Staleness(unittest.TestCase):
    def test_stale_only_when_the_pull_is_older_than_a_day(self):
        out = run("""
const at = Date.parse(input.asOf.pulledAt), H = 3600000;
return [at + H, at + 24 * H, at + 26 * H, at + 80 * H].map(t => D.staleness(input, t))
  .concat([D.staleness({ asOf: {} }, at), D.staleness({ asOf: { pullDate: '2026-11-20' } }, at)]);
""", bundle())
        self.assertEqual([s["stale"] for s in out], [False, False, True, True, True, True])
        self.assertEqual(out[0]["pullDate"], "2026-11-28")
        self.assertIsNone(out[4]["pullDate"])
        self.assertEqual(PULLED_AT[:10], "2026-11-28")


    def test_january_to_may_allows_the_weekly_pull(self):
        """JEG-2247: the pull is weekly January to May, so a 3-day-old pull is not stale then."""
        out = run("""
const ages = (day, hours) => hours.map(h => D.staleness({ asOf: { pullDate: day, pulledAt: day + 'T11:15:00Z' } }, Date.parse(day + 'T11:15:00Z') + h * 3600000));
return { jan: ages('2027-01-04', [72, 191, 193]), may: ages('2027-05-17', [191, 193]), june: ages('2027-06-02', [24, 26]) };
""")
        self.assertEqual([s["stale"] for s in out["jan"]], [False, False, True])
        self.assertEqual([s["stale"] for s in out["may"]], [False, True])
        self.assertEqual([s["stale"] for s in out["june"]], [False, True])


class SeasonRollover(unittest.TestCase):
    """JEG-2247: FantasyPros and ESPN change season on different days; the board never mixes the two."""

    BODY = """
const rank = (id, name) => ({ source: 'fantasypros_ecr', scoring: 'HALF', source_player_id: id, player_name: name, pos: 'RB', team: 'DET', rank_overall: 1, tier: 1 });
const price = (id, name, dollars) => ({ source: 'espn', scoring: 'PPR', source_player_id: id, player_name: name, pos: 'RB', team: 'DET', dollars });
const rows = { 'fantasypros_ecr|2027-05-10': [rank('1', 'Old Back')], 'espn|2027-05-10': [price('9', 'Old Back', 55)], 'espn|2027-05-17': [price('9', 'Old Back', 55)],
  'fantasypros_ecr|2027-05-17': [rank('2', 'New Back')], 'espn|2027-05-24': [price('8', 'New Back', 60)] };
const pull = (source, pull_date, season) => ({ source, pull_date, season, status: 'ok', pulled_at: pull_date + 'T11:15:00Z' });
const load = async pulls => {
  const newest = {}; pulls.forEach(p => { if (!newest[p.source] || p.pull_date > newest[p.source]) newest[p.source] = p.pull_date; });
  const asked = [];
  const fetch = async url => {
    const u = decodeURIComponent(url), at = u.split('/rest/v1/')[1], table = at.split('?')[0]; asked.push(at);
    let out = [];
    if (table === 'draft_pulls') out = pulls.slice().sort((a, b) => a.pull_date < b.pull_date ? 1 : -1);
    if (table === 'draft_market_latest') out = Object.keys(newest).flatMap(s => rows[s + '|' + newest[s]]);
    if (table === 'draft_market_values') out = rows[/source=eq[.](\\w+)/.exec(at)[1] + '|' + /pull_date=eq[.]([\\d-]+)/.exec(at)[1]];
    if (table === 'draft_adp_latest') out = [{ scoring: 'HALF', teams: 12, player_name: 'New Back', pos: 'RB', team: 'DET', adp: 3, drafts_from: '2027-05-01', drafts_to: '2027-05-20' }];
    return { ok: true, status: 200, json: async () => out };
  };
  const b = await D.loadSupabase({ fetch });
  return { season: b.season, players: b.players.map(p => [p.name, !!p.ecr.HALF, p.espn.PPR || null]), sources: Object.values(b.asOf.sources).map(s => s.season),
    pullDate: b.asOf.pullDate, adp: Object.keys(b.adp || {}), projections: asked.find(a => /^draft_projections/.test(a)), latest: asked.some(a => /^draft_market_latest/.test(a)) };
};
const old = [pull('fantasypros_ecr', '2027-05-10', 2026), pull('espn', '2027-05-10', 2026)];
return {
  before: await load(old),
  half: await load(old.concat([pull('fantasypros_ecr', '2027-05-17', 2027), pull('espn', '2027-05-17', 2026)])),
  both: await load(old.concat([pull('fantasypros_ecr', '2027-05-17', 2027), pull('espn', '2027-05-24', 2027)])),
};
"""

    def setUp(self):
        self.out = run(self.BODY)

    def test_one_source_ahead_keeps_the_whole_board_on_the_old_season(self):
        half = self.out["half"]
        self.assertEqual((half["season"], half["sources"]), (2026, [2026, 2026]))
        self.assertEqual(half["players"], [["Old Back", True, 55]])
        self.assertIn("season=eq.2026", half["projections"])
        self.assertEqual(half["adp"], [])

    def test_the_board_moves_when_both_sources_have(self):
        both = self.out["both"]
        self.assertEqual((both["season"], both["sources"]), (2027, [2027, 2027]))
        self.assertEqual(both["players"], [["New Back", True, 60]])
        self.assertIn("season=eq.2027", both["projections"])
        self.assertEqual(both["adp"], ["HALF"])

    def test_one_season_reads_the_latest_view_as_before(self):
        before = self.out["before"]
        self.assertEqual((before["season"], before["latest"]), (2026, True))
        self.assertEqual(before["players"], [["Old Back", True, 55]])


class BoardSpeed(unittest.TestCase):
    def test_a_sale_recomputes_under_200_ms(self):
        out = run("""
const st = C.newState(C.defaultLeague());
const m = C.buildModel(input, st.league, {}, LINEUP);
const times = [];
for (let i = 0; i < 120; i++) {
  st.picks.push([C.board(st, m).derived.available[0], i % 12, 1]);
  const t = performance.now(); C.board(st, m); times.push(performance.now() - t);
}
return { max: Math.max(...times), players: m.order.length };
""", bundle())
        self.assertLess(out["max"], 200)
        self.assertGreater(out["players"], 250)


class ModelAndRoster(unittest.TestCase):
    def setUp(self):
        self.out = run("""
const st = C.newState(C.defaultLeague());
const m = C.buildModel(input, st.league, {}, LINEUP);
const ours = Object.values(m.prices.ours).reduce((a, b) => a + b, 0);
const sh = E.leagueShape(m.league);
const byName = n => m.order.find(k => m.players[k].name === n);
st.me = 2;
[['RB Player 01', 30], ['RB Player 02', 28], ['RB Player 03', 20], ['RB Player 04', 9], ['WR Player 01', 31], ['QB Player 01', 12], ['QB Player 02', 3], ['K Player 01', 1]]
  .forEach(([n, p]) => st.picks.push([byName(n), 2, p]));
const b = C.board(st, m);
const sum = C.rosterSummary(st, m, b.derived);
const over = Object.assign({}, st, { overrides: { [byName('WR Player 40')]: 90 } });
const m2 = C.buildModel(input, st.league, over.overrides, LINEUP);
st.league.teams[5].budget = 150;
const m3 = C.buildModel(input, C.normalizeLeague(st.league), {}, LINEUP);
return { ours, total: sh.teams * sh.budget, minSlots: sh.teams * sh.minBidSlotsPerTeam, counts: m.counts,
  sources: [...new Set(Object.values(m.prices.source))].sort(), tiers: ['RB Player 01', 'RB Player 30', 'RB Player 60'].map(n => m.tiers[byName(n)]),
  slots: sum.slots.filter(s => s.key).map(s => [s.slot, s.name]), open: b.derived.teams[2].open, summary: sum,
  before: m.prices.ours[byName('WR Player 40')], after: m2.prices.ours[byName('WR Player 40')], afterSource: m2.prices.source[byName('WR Player 40')],
  uneven: Object.values(m3.prices.ours).reduce((a, b) => a + b, 0), cliffs: C.tierCliffs(m, b.derived.available) };
""", bundle())

    def test_prices_add_up_to_the_room(self):
        o = self.out
        self.assertAlmostEqual(o["ours"] + o["minSlots"], o["total"], places=6)
        # a traded budget ($150 for one team) shrinks the room by $50
        self.assertAlmostEqual(o["uneven"] + o["minSlots"], o["total"] - 50, places=6)

    def test_every_price_names_its_source(self):
        self.assertEqual(self.out["sources"], ["proj", "vegas", "vegas+proj"])
        self.assertEqual(self.out["counts"]["vegas"], 6)

    def test_tiers_step_down_a_position(self):
        t = self.out["tiers"]
        self.assertEqual(t[0], 1)
        self.assertTrue(t[0] <= t[1] <= t[2] and t[2] > t[0], t)

    def test_slots_fill_position_then_flex_then_bench(self):
        slots = dict()
        for slot, name in self.out["slots"]:
            slots.setdefault(slot, []).append(name)
        self.assertEqual(len(slots["RB"]), 2)
        self.assertEqual(len(slots["FLEX"]), 1)
        self.assertEqual(slots["QB"], ["QB Player 01"])
        self.assertEqual(sorted(slots["BN"]), ["QB Player 02"] + [n for n in ["RB Player 01", "RB Player 02", "RB Player 03", "RB Player 04"]
                                                              if n not in slots["RB"] + slots["FLEX"]])
        self.assertEqual(slots["K"], ["K Player 01"])
        self.assertEqual({k: v for k, v in self.out["open"].items() if v}, {"WR": 1, "TE": 1, "DST": 1, "BN": 4})

    def test_roster_summary(self):
        s = self.out["summary"]
        self.assertEqual([o["slot"] for o in s["openStarters"]], ["WR", "TE", "DST"])
        self.assertEqual(s["spent"], 134)
        self.assertEqual(s["rosterDollars"], 134)
        self.assertLess(s["starterValue"], s["rosterValue"])
        self.assertTrue(0 < s["starterShare"] < 1)
        for c in s["byeCollisions"]:
            self.assertGreaterEqual(len(c["players"]), 2)

    def test_override_replaces_ddf_value(self):
        self.assertGreater(self.out["after"], self.out["before"] + 10)

    def test_tier_cliffs_count_what_is_left(self):
        by = {c["pos"]: c for c in self.out["cliffs"]}
        self.assertEqual(set(by), {"QB", "RB", "WR", "TE"})
        self.assertGreater(by["WR"]["left"], 0)
        self.assertGreater(by["RB"]["tier"], 0)


class AssembleBundle(unittest.TestCase):
    def test_names_join_and_nothing_is_guessed(self):
        raw = {
            "pulls": [{"pull_date": "2026-11-27", "source": "espn", "season": 2026, "status": "ok", "pulled_at": "2026-11-27T11:15:00+00:00"},
                      {"pull_date": "2026-11-28", "source": "espn", "season": 2026, "status": "ok", "pulled_at": "2026-11-28T11:15:00+00:00"},
                      {"pull_date": "2026-11-28", "source": "fantasypros_ecr", "season": 2026, "status": "failed"},
                      {"pull_date": "2026-11-27", "source": "fantasypros_ecr", "season": 2026, "status": "ok", "pulled_at": "2026-11-27T11:14:00+00:00"}],
            "names": ["Alpha Back|RB|DET|1", "Beta Wideout|WR|CIN|2"],
            "projections": [
                {"player_key": 1, "position": "RB", "team": "DET", "rushing_yards": 1200, "receptions": 50, "passing_yards": None},
                {"player_key": 2, "position": "WR", "team": "CIN", "receiving_yards": 1400},
                {"player_key": 3, "position": "TE", "team": "KC", "receiving_yards": 900},
                {"player_key": 4, "position": "TE", "team": "SF", "receiving_yards": 800},
                {"player_key": 5, "player_name": "Eta Passer", "position": "QB", "team": "BUF", "passing_yards": 3900}],
            "market": [
                {"source": "fantasypros_ecr", "scoring": "HALF", "source_player_id": "11", "player_name": "Alpha Back Jr.", "pos": "RB", "team": "DET", "bye": 6, "rank_overall": 1, "tier": 1, "credit": "Rankings: FantasyPros"},
                {"source": "espn", "scoring": "PPR", "source_player_id": "91", "player_name": "Alpha Back", "pos": "RB", "team": "DET", "dollars": 57, "aav": 73.2, "credit": "ESPN"},
                {"source": "fantasypros_ecr", "scoring": "HALF", "source_player_id": "13", "player_name": "Gamma End", "pos": "TE", "team": "KC", "bye": 10, "rank_overall": 30, "tier": 4},
                {"source": "fantasypros_ecr", "scoring": "HALF", "source_player_id": "14", "player_name": "Delta End", "pos": "TE", "team": "SF", "bye": 9, "rank_overall": 40, "tier": 5},
                {"source": "fantasypros_ecr", "scoring": "HALF", "source_player_id": "15", "player_name": "Epsilon End", "pos": "TE", "team": "SF", "bye": 9, "rank_overall": 90, "tier": 9},
                {"source": "fantasypros_ecr", "scoring": "HALF", "source_player_id": "16", "player_name": "Zeta Kicker", "pos": "K", "team": "DAL", "bye": 7, "rank_overall": 160, "tier": 12}],
            "vegas": [{"player_name": "Alpha Back", "market": "season_rush_yds", "line": 1100.5, "book": "a"},
                      {"player_name": "Alpha Back", "market": "season_rush_yds", "line": 1099.5, "book": "b"},
                      {"player_name": "Alpha Back", "market": "season_rush_tds", "line": None, "book": "b"},
                      {"player_name": "Nobody Known", "market": "season_rec_yds", "line": 700.5, "book": "a"}],
            "projectionSnapshot": "2026-09-11", "vegasSnapshot": "2026-09-12", "vegasSource": "books"}
        b = run("return D.assemble(input);", raw)
        by = {p["name"]: p for p in b["players"]}
        alpha = by["Alpha Back"]
        self.assertEqual(alpha["key"], "1")
        self.assertEqual(alpha["proj"]["rush_yds"], 1200)
        self.assertEqual(alpha["proj"]["pass_yds"], 0)
        self.assertEqual(alpha["ecr"]["HALF"]["rank"], 1)  # "Alpha Back Jr." is the same player
        self.assertEqual(alpha["espn"], {"PPR": 57, "aav": 73.2})
        self.assertEqual(alpha["bye"], 6)
        self.assertEqual(alpha["vegas"], {"season_rush_yds": 1100.0})  # two books averaged; a null line is missing, not 0
        # key 3 (TE, KC) has one market-only TE on that team: named. Key 4 (TE, SF) has two: left out, counted.
        self.assertEqual(by["Gamma End"]["key"], "3")
        self.assertEqual(by["Gamma End"]["proj"]["rec_yds"], 900)
        self.assertIsNone(by["Delta End"]["proj"])
        self.assertEqual(b["dropped"], {"unnamedProjections": 1, "vegasUnmatched": 1, "vegasRejected": 0})
        self.assertEqual(by["Zeta Kicker"]["pos"], "K")
        # a row from the public view carries its own name (no name table needed)
        self.assertEqual(by["Eta Passer"]["key"], "5")
        self.assertEqual(by["Eta Passer"]["proj"]["pass_yds"], 3900)
        # the oldest of the latest ok pulls decides freshness
        self.assertEqual(b["asOf"]["pullDate"], "2026-11-27")
        self.assertEqual(b["asOf"]["sources"]["espn"]["pullDate"], "2026-11-28")
        self.assertEqual(b["credits"], ["ESPN", "Rankings: FantasyPros"])


    def test_vegas_lines_must_be_decimal_strings(self):
        """JEG-1766: "  " was 0 and "0x10" was 16. Only decimal strings and numbers price; the rest are counted."""
        cases = [("  ", None), ("0x10", None), ("1e3", None), ("-3.5", -3.5), ("+7", 7.0), ("45", 45.0), (12.5, 12.5)]
        rows = [{"player_name": "Alpha Back", "market": "m%d" % i, "line": line} for i, (line, _) in enumerate(cases)]
        rows.append({"player_name": "Alpha Back", "market": "m_blank", "line": ""})   # missing, not a reject
        rows.append({"player_name": "Alpha Back", "market": "m_null", "line": None})  # missing, not a reject
        raw = {"pulls": [{"pull_date": "2026-11-27", "source": "espn", "season": 2026, "status": "ok", "pulled_at": "2026-11-27T11:15:00+00:00"}],
               "names": ["Alpha Back|RB|DET|1"],
               "projections": [{"player_key": 1, "position": "RB", "team": "DET", "rushing_yards": 1200}],
               "market": [], "vegas": rows}
        b = run("return D.assemble(input);", raw)
        alpha = [p for p in b["players"] if p["name"] == "Alpha Back"][0]
        want = {"m%d" % i: v for i, (_, v) in enumerate(cases) if v is not None}
        self.assertEqual(alpha["vegas"], want)
        self.assertEqual(b["dropped"]["vegasRejected"], 3)
        self.assertEqual(b["dropped"]["vegasUnmatched"], 0)


def _dst_raw(espn_team: str = "BUF", fp_team: str = "BUF", extra_market: list | None = None) -> dict:
    """Minimal assemble() input: two DST rows (one per source) plus one RB."""
    market = [
        {"source": "espn", "scoring": "STD", "source_player_id": "-16002",
         "player_name": "Bills D/ST", "pos": "D/ST", "team": espn_team, "dollars": 3, "aav": 2.5},
        {"source": "espn", "scoring": "PPR", "source_player_id": "-16002",
         "player_name": "Bills D/ST", "pos": "D/ST", "team": espn_team, "dollars": 4, "aav": 2.5},
        {"source": "fantasypros_ecr", "scoring": "HALF", "source_player_id": "8030",
         "player_name": "Buffalo Bills", "pos": "DEF", "team": fp_team,
         "bye": 7, "rank_overall": 10, "tier": 2, "rank_sd": 3.1},
        {"source": "fantasypros_ecr", "scoring": "STD", "source_player_id": "8030",
         "player_name": "Buffalo Bills", "pos": "DEF", "team": fp_team,
         "bye": 7, "rank_overall": 10, "tier": 2, "rank_sd": 3.1},
        # One skill player so the bundle is non-trivial.
        {"source": "espn", "scoring": "STD", "source_player_id": "91",
         "player_name": "Alpha Back", "pos": "RB", "team": "DET", "dollars": 57},
        {"source": "fantasypros_ecr", "scoring": "STD", "source_player_id": "11",
         "player_name": "Alpha Back", "pos": "RB", "team": "DET",
         "rank_overall": 1, "tier": 1, "rank_sd": 2.0},
    ] + (extra_market or [])
    return {"pulls": [], "projections": [], "market": market, "vegas": []}


class OnePlayerTwoPositions(unittest.TestCase):
    """JEG-2304: sources that disagree on position must not make one person two players."""

    @staticmethod
    def _row(source, sid, name, pos, team, **kw):
        return dict({"source": source, "scoring": "STD", "source_player_id": sid, "player_name": name, "pos": pos, "team": team}, **kw)

    def _players(self, rows, name, projections=()):
        b = run("return D.assemble(input);", {"pulls": [], "vegas": [], "market": rows, "projections": list(projections)})
        return [p for p in b["players"] if p["name"] == name], b

    def test_joins_on_name_and_team(self):
        got, b = self._players([self._row("espn", "5", "Connor Heyward", "TE", "JAX", dollars=1, aav=0.2),
                                self._row("fantasypros_ecr", "9", "Connor Heyward", "RB", "JAC", rank_overall=300, tier=12)], "Connor Heyward")
        self.assertEqual([(p["key"], p["pos"]) for p in got], [("espn:5", "TE")])
        self.assertEqual((got[0]["espn"]["STD"], got[0]["ecr"]["STD"]["rank"]), (1, 300))
        self.assertEqual(b["keyAliases"], {"fp:9": "espn:5"})  # an old link to the other copy still opens

    def test_projection_position_wins(self):
        proj = {"player_key": "77", "player_name": "Connor Heyward", "position": "TE", "team": "LV"}
        got, _ = self._players([self._row("espn", "5", "Connor Heyward", "RB", "LV", dollars=1)], "Connor Heyward", [proj])
        self.assertEqual([(p["key"], p["pos"], p["espn"]["STD"]) for p in got], [("77", "TE", 1)])

    HEYWARD = [dict(source="espn", scoring="STD", source_player_id="5", player_name="Connor Heyward", pos="TE", team="LV"),
               dict(source="fantasypros_ecr", scoring="STD", source_player_id="9", player_name="Connor Heyward", pos="RB", team="LV", rank_overall=300)]

    def test_draft_position_joins_at_either_position(self):
        for pos in ("TE", "RB"):
            b = run("return D.assemble(input);", {"pulls": [], "vegas": [], "projections": [], "market": self.HEYWARD,
                                                  "adp": [{"scoring": "HALF", "teams": 12, "player_name": "Connor Heyward", "pos": pos, "team": "LV", "adp": 180.5}]})
            self.assertEqual([p.get("adp") for p in b["players"]], [{"HALF": 180.5}])

    def test_alias_follows_a_later_projection_key(self):
        proj = {"player_key": "77", "position": "TE", "team": "LV"}  # no name: takes over the market player's key
        got, b = self._players(self.HEYWARD, "Connor Heyward", [proj])
        self.assertEqual(([p["key"] for p in got], b["keyAliases"]), (["77"], {"fp:9": "77"}))

    def test_three_positions_are_one_player(self):
        third = dict(self.HEYWARD[1], source="other", source_player_id="3", pos="WR")
        self.assertEqual(len(self._players(self.HEYWARD + [third], "Connor Heyward")[0]), 1)

    def test_two_people_stay_two(self):
        other_team = [self._row("espn", "5", "Sam Same", "TE", "LV"), self._row("fantasypros_ecr", "9", "Sam Same", "RB", "SEA", rank_overall=9)]
        no_team = [self._row("espn", "5", "Sam Same", "TE", "LV"), self._row("fantasypros_ecr", "9", "Sam Same", "RB", None, rank_overall=9)]
        same_team = [self._row("espn", "5", "Sam Same", "TE", "LV"), self._row("fantasypros_ecr", "9", "Sam Same", "RB", "LV", rank_overall=9),
                     self._row("fantasypros_ecr", "8", "Sam Same", "TE", "LV", rank_overall=50)]
        for rows in (other_team, no_team, same_team):
            got, b = self._players(rows, "Sam Same")
            self.assertEqual((len(got), b["keyAliases"]), (2, {}))


class AdpJoin(unittest.TestCase):
    """JEG-1959: average draft position joins by name and position, defenses by team, and changes nothing else."""

    ADP = [{"scoring": "HALF", "teams": 12, "player_name": "Bills Defense", "pos": "DST", "team": "BUF", "adp": 140.2, "drafts_from": "2026-09-08", "drafts_to": "2026-09-13"},
           {"scoring": "PPR", "teams": 12, "player_name": "Nobody We Know", "pos": "RB", "team": "BUF", "adp": 9.1, "drafts_from": "2026-09-08", "drafts_to": "2026-09-15"}]

    def test_joins_and_adds_no_player(self):
        raw = _dst_raw()
        plain = run("return D.assemble(input);", raw)
        got = run("return D.assemble(input);", dict(raw, adp=self.ADP))
        self.assertEqual(plain["adp"], {})
        self.assertEqual(got["adp"], {"HALF": {"from": "2026-09-08", "to": "2026-09-13", "teams": 12}})  # no PPR player matched
        dst = next(p for p in got["players"] if p["pos"] == "DST")
        self.assertEqual(dst.pop("adp"), {"HALF": 140.2})
        got["adp"] = {}
        self.assertEqual(got, plain)  # nothing else moved, and the unknown player was not added

    def test_failed_adp_request_still_loads_the_board(self):
        r = run("""
const asked = [];
const page = adp => async url => { asked.push(url); if (/draft_adp_latest/.test(url)) return adp;
  const rows = /draft_pulls/.test(url) ? input.pulls : /draft_market_latest/.test(url) ? input.market : [];
  return { ok: true, status: 200, json: async () => rows, text: async () => '' }; };
const good = await D.loadSupabase({ fetch: page({ ok: true, status: 200, json: async () => input.adp }) });
const bad = await D.loadSupabase({ fetch: page({ ok: false, status: 500, json: async () => ({}), text: async () => 'no' }) });
return { good: good.adp, bad: bad.adp, same: good.players.length === bad.players.length, asked: asked.filter(u => /draft_adp/.test(u)).length };
""", dict(_dst_raw(), adp=self.ADP))
        self.assertEqual((list(r["good"]), r["bad"], r["same"], r["asked"]), (["HALF"], {}, True, 2))


class DstTeamJoin(unittest.TestCase):
    """JEG-2131: ESPN 'Bills D/ST' and FantasyPros 'Buffalo Bills' join to one player."""

    def test_dst_joins_on_team_code_produces_one_entry(self):
        """Each team's defense appears exactly once with both its FP rank and ESPN price."""
        b = run("return D.assemble(input);", _dst_raw())
        dst = [p for p in b["players"] if p["pos"] == "DST"]
        self.assertEqual(len(dst), 1, f"expected 1 DST, got {len(dst)}: {[p['name'] for p in dst]}")
        p = dst[0]
        # ESPN data present.
        self.assertIn("STD", p["espn"], "ESPN STD price missing")
        self.assertEqual(p["espn"]["STD"], 3)
        # FantasyPros data present.
        self.assertIn("HALF", p["ecr"], "FP ECR missing")
        self.assertEqual(p["ecr"]["HALF"]["rank"], 10)
        self.assertEqual(p["bye"], 7)

    def test_jac_jax_normalises_to_same_team(self):
        """FantasyPros uses JAC; ESPN uses JAX; they still join."""
        b = run("return D.assemble(input);", _dst_raw(espn_team="JAX", fp_team="JAC"))
        dst = [p for p in b["players"] if p["pos"] == "DST"]
        self.assertEqual(len(dst), 1, f"JAC/JAX did not join: {[p['name'] for p in dst]}")
        p = dst[0]
        self.assertIn("STD", p["espn"])
        self.assertIn("HALF", p["ecr"])

    def test_dst_with_no_team_code_still_appears_once(self):
        """A DST row with no team code is not merged with another entry; it appears on its own."""
        raw = _dst_raw()
        # Remove team from the FP row so name lookup fails and team lookup can't fire.
        for m in raw["market"]:
            if m["source"] == "fantasypros_ecr" and m["pos"] == "DEF":
                m["team"] = None
        b = run("return D.assemble(input);", raw)
        dst = [p for p in b["players"] if p["pos"] == "DST"]
        # ESPN entry (team=BUF) + FP entry (team=None) stay separate: 2 total.
        self.assertEqual(len(dst), 2, "DST with no team should produce its own entry")
        keys = {p["key"] for p in dst}
        self.assertIn("espn:-16002", keys)
        self.assertIn("fp:8030", keys)

    def test_old_espn_key_resolves_via_key_alias(self):
        """keyAliases maps the secondary source's key to the canonical key (backward compat info)."""
        b = run("return D.assemble(input);", _dst_raw())
        # ESPN rows are sorted first (espn < fantasypros_ecr), so the ESPN key is canonical.
        canonical = "espn:-16002"
        alias = "fp:8030"
        dst_keys = {p["key"] for p in b["players"] if p["pos"] == "DST"}
        self.assertIn(canonical, dst_keys, "canonical ESPN key must be in players")
        self.assertNotIn(alias, dst_keys, "FP alias key must NOT appear as a separate player")
        # keyAliases in the bundle maps old FP key -> canonical ESPN key.
        aliases = b.get("keyAliases", {})
        self.assertEqual(aliases.get(alias), canonical,
                         "keyAliases must map fp:8030 -> espn:-16002 for old-link compat")

    def test_non_dst_positions_unchanged(self):
        """The fix touches only DST; QB/RB/WR/TE/K rows are identical before and after."""
        b = run("return D.assemble(input);", _dst_raw())
        rb = [p for p in b["players"] if p["pos"] == "RB"]
        self.assertEqual(len(rb), 1)
        self.assertEqual(rb[0]["name"], "Alpha Back")
        self.assertEqual(rb[0]["espn"]["STD"], 57)
        self.assertEqual(rb[0]["ecr"]["STD"]["rank"], 1)

    def test_normteam_exported(self):
        """D.normTeam is exported and aligns JAC and JAX to the same code."""
        result = run("return { jac: D.normTeam('JAC'), jax: D.normTeam('JAX'), buf: D.normTeam('BUF') };", {})
        self.assertEqual(result["jac"], result["jax"], "JAC and JAX should normalise to the same code")
        self.assertEqual(result["buf"], "BUF")


class CheckSale(unittest.TestCase):
    """C.checkSale and C.posInSlot, plus override round-trip through the link codec."""

    def setUp(self):
        # League: 2 teams, 1 QB + 1 RB + 1 BN slot each, $50 budget, minBid $1.
        # Team Alpha (index 0): spent $47, budgetLeft=$3; QB + BN slots still open.
        #   maxBid = 3 - 1*(2-1) = $2. Trying to sell at $5 -> refused (over max bid).
        #   Trying to sell at $2 -> ok.
        # Team Beta (index 1): spent $3 (on qb2 filling QB slot), budgetLeft=$47.
        #   Open slots: RB=1, BN=1. QB is full.
        #   maxBid = 47 - 1*(2-1) = $46. Trying to sell a QB at $1: within budget
        #   but no slot fits a QB (RB slot != QB, BN does accept any pos, so
        #   actually BN will fit). We need no-BN to test slot refusal.
        # Revised: use a league with QB+RB only (no BN). Team Beta fills QB; has RB open.
        # QB doesn't fit RB slot. This triggers the slot-check path.
        self.out = run("""
const league = C.normalizeLeague({
  teams: [{name:'Team Alpha', budget:50}, {name:'Team Beta', budget:50}],
  budget: 50, minBid: 1,
  slots: {QB:1, RB:1, WR:0, TE:0, FLEX:0, SUPERFLEX:0, K:0, DST:0, BN:0},
  scoring: {rec:0, pass_yds:0.04, pass_tds:4, ints:-2, rush_yds:0.1, rush_tds:6, rec_yds:0.1, rec_tds:6, fum_lost:-2}
});
const pos = {qb1:'QB', qb2:'QB', rb1:'RB', rb2:'RB'};
const model = {
  league: C.engineLeague(league),
  players: {qb1:{key:'qb1',name:'QB One',pos:'QB'}, qb2:{key:'qb2',name:'QB Two',pos:'QB'},
            rb1:{key:'rb1',name:'RB One',pos:'RB'}, rb2:{key:'rb2',name:'RB Two',pos:'RB'}},
  pos, prices:{ours:{qb1:20,qb2:15,rb1:10,rb2:8}, market:{qb1:20,qb2:15,rb1:10,rb2:8},
               source:{qb1:'proj',qb2:'proj',rb1:'proj',rb2:'proj'}},
  values:{}, tiers:{}, order:['qb1','qb2','rb1','rb2']
};
// Team Alpha: spent $47 on rb1 (goes to RB slot), QB still open, BN=0.
//   budgetLeft=$3; open: QB=1, RB=0 -> openSlots=1; maxBid=3-1*(1-1)=$3.
// Team Beta: qb2 fills QB slot ($3), RB still open.
//   budgetLeft=$47; open: QB=0, RB=1 -> openSlots=1; maxBid=47-1*(1-1)=$47.
//   Selling a QB to Beta at $1: price<=$47 (ok on budget) but QB slot=0 and no FLEX/BN -> refused.
const state = C.newState(league);
state.picks = [['rb1', 0, 47], ['qb2', 1, 3]];
const derived = C.derive(state, model);
const boardOut = C.board(state, model);
const maxBids = boardOut.board.maxBids;
// checkSale tests
const overBid = C.checkSale(derived, maxBids, {teamIndex:0, pos:'QB', price:5}, 1);
const noSlot  = C.checkSale(derived, maxBids, {teamIndex:1, pos:'QB', price:1}, 1);
const ok      = C.checkSale(derived, maxBids, {teamIndex:0, pos:'QB', price:2}, 1);
// Override round-trip
const st2 = C.newState(league);
st2.picks = [['qb1', 0, 10, true], ['qb2', 1, 5]];
const norm = C.normalizeState(st2);
const token = await C.encodeState(st2);
const back = await C.decodeLink('#s=' + token);
// Old 3-element pick decodes without override flag
const st3 = C.newState(league); st3.picks = [['qb1', 0, 10]];
const tok3 = await C.encodeState(st3); const back3 = await C.decodeLink('#s=' + tok3);
return {overBid, noSlot, ok, norm, back, back3, maxBids};
""", None)

    def test_over_max_bid_refused(self):
        r = self.out["overBid"]
        self.assertFalse(r["ok"])
        self.assertIn("max bid", r["reason"])

    def test_no_fitting_slot_refused(self):
        # Team Beta's QB slot is full; only RB slot remains, which does not fit QB.
        # Price is within budget so the slot check fires, not the max-bid check.
        r = self.out["noSlot"]
        self.assertFalse(r["ok"])
        self.assertIn("no open slot", r["reason"])

    def test_valid_sale_passes(self):
        self.assertTrue(self.out["ok"]["ok"])

    def test_override_recorded_and_roundtrips(self):
        # 4th element preserved after normalize and encode/decode
        norm_picks = self.out["norm"]["picks"]
        self.assertEqual(norm_picks[0][3], True)   # override pick has 4th element True
        self.assertEqual(len(norm_picks[1]), 3)    # non-override pick is 3 elements
        back_picks = self.out["back"]["picks"]
        self.assertEqual(back_picks[0][3], True)
        self.assertEqual(len(back_picks[1]), 3)

    def test_old_link_without_override_decodes(self):
        # 3-element pick decodes fine, no crash
        picks = self.out["back3"]["picks"]
        self.assertEqual(len(picks), 1)
        self.assertEqual(len(picks[0]), 3)


if __name__ == "__main__":
    unittest.main()


class PickKeysAreData(unittest.TestCase):
    """A pick keyed like an Object.prototype member is still a pick (review of #1569, 2026-12-02)."""

    def test_constructor_and_tostring_keys_kept(self):
        out = run("""
const st = C.newState(C.normalizeLeague({}));
st.picks = [['constructor', 0, 5], ['toString', 1, 6], ['__proto__', 2, 7], ['constructor', 3, 8]];
return C.normalizeState(st).picks;""")
        self.assertEqual(out, [["constructor", 0, 5], ["toString", 1, 6], ["__proto__", 2, 7]])


class NotesCap(unittest.TestCase):
    """Past 20 notes, the league keeps 19 and says how many more there were."""

    def test_cap_counts_the_rest(self):
        out = run("""
const many = C.normalizeLeague({ notes: Array.from({length: 25}, (_, i) => 'n' + i) }).notes;
const few = C.normalizeLeague({ notes: ['a', 'b'] }).notes;
return { many, again: C.normalizeLeague({ notes: many }).notes, few };""")
        self.assertEqual(len(out["many"]), 20)
        self.assertEqual(out["many"][-1], "and 6 more not shown")
        self.assertEqual(out["again"], out["many"])
        self.assertEqual(out["few"], ["a", "b"])


# ---------------------------------------------------------------------------
# migrateStateKeys (JEG-2131): state key migration in draft-app.js
# ---------------------------------------------------------------------------

APP_PRELUDE = """
const APP = require('./app/draft/draft-app.js');
const migrate = APP.migrateStateKeys;
const input = JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'));
"""


def run_app(body: str, payload=None):
    """Run a JS body with migrate (DraftApp.migrateStateKeys) and input."""
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
    js = APP_PRELUDE + "(async () => {" + body + "})().then(v => process.stdout.write(JSON.stringify(v)));"
    proc = subprocess.run([node, "-e", js, f.name], capture_output=True, text=True, cwd=ROOT, timeout=120)
    Path(f.name).unlink()
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


class MigrateStateKeys(unittest.TestCase):
    """JEG-2131: migrateStateKeys maps old FantasyPros DST keys to canonical ESPN keys."""

    def test_pick_key_migrated(self):
        """A pick stored under the old FP key becomes the canonical ESPN key."""
        out = run_app("""
const state = { picks: [['fp:8030', 0, 10]], overrides: {}, manualTargets: {}, manualFades: {} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        self.assertEqual(out["picks"], [["espn:-16002", 0, 10]])

    def test_pick_keeper_flag_preserved(self):
        """The keeper flag on pick[3] survives migration."""
        out = run_app("""
const state = { picks: [['fp:8030', 0, 10, true]], overrides: {}, manualTargets: {}, manualFades: {} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        self.assertEqual(out["picks"], [["espn:-16002", 0, 10, True]])

    def test_collision_new_key_wins_in_picks(self):
        """If both old and new key are sold, the old-key entry is dropped (new key wins)."""
        out = run_app("""
// new key sold at 15, old key also 'sold' at 10
const state = { picks: [['espn:-16002', 1, 15], ['fp:8030', 0, 10]],
                overrides: {}, manualTargets: {}, manualFades: {} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        # Only the new-key entry remains; no duplicate.
        self.assertEqual(len(out["picks"]), 1)
        self.assertEqual(out["picks"][0][0], "espn:-16002")
        self.assertEqual(out["picks"][0][2], 15)

    def test_override_key_migrated(self):
        """A price override stored under the old key is moved to the canonical key."""
        out = run_app("""
const state = { picks: [], overrides: {'fp:8030': 7.5}, manualTargets: {}, manualFades: {} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        self.assertNotIn("fp:8030", out["overrides"])
        self.assertAlmostEqual(out["overrides"].get("espn:-16002"), 7.5)

    def test_override_collision_new_key_wins(self):
        """If both old and new override exist, the new key's value is kept."""
        out = run_app("""
const state = { picks: [], overrides: {'espn:-16002': 20, 'fp:8030': 7.5},
                manualTargets: {}, manualFades: {} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        self.assertNotIn("fp:8030", out["overrides"])
        self.assertAlmostEqual(out["overrides"]["espn:-16002"], 20)

    def test_manual_targets_migrated(self):
        """manualTargets key is migrated to the canonical key."""
        out = run_app("""
const state = { picks: [], overrides: {}, manualTargets: {'fp:8030': 1}, manualFades: {} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        self.assertNotIn("fp:8030", out["manualTargets"])
        self.assertEqual(out["manualTargets"].get("espn:-16002"), 1)

    def test_manual_fades_migrated(self):
        """manualFades key is migrated to the canonical key."""
        out = run_app("""
const state = { picks: [], overrides: {}, manualTargets: {}, manualFades: {'fp:8030': 1} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        self.assertNotIn("fp:8030", out["manualFades"])
        self.assertEqual(out["manualFades"].get("espn:-16002"), 1)

    def test_non_alias_keys_unchanged(self):
        """Keys that are not in keyAliases are left exactly as they are."""
        out = run_app("""
const state = { picks: [['espn:91', 0, 57], ['fp:8030', 1, 10]],
                overrides: {'espn:91': 55, 'fp:8030': 8},
                manualTargets: {'espn:91': 1}, manualFades: {} };
migrate(state, {'fp:8030': 'espn:-16002'});
return state;""")
        # espn:91 unchanged
        self.assertEqual(out["picks"][0][0], "espn:91")
        self.assertAlmostEqual(out["overrides"].get("espn:91"), 55)
        self.assertEqual(out["manualTargets"].get("espn:91"), 1)
        # fp:8030 migrated
        migrated_pick = [p for p in out["picks"] if p[0] == "espn:-16002"]
        self.assertEqual(len(migrated_pick), 1)

    def test_no_aliases_is_noop(self):
        """migrateStateKeys with an empty alias map changes nothing."""
        orig = [["espn:91", 0, 57]]
        out = run_app("""
const state = { picks: [['espn:91', 0, 57]], overrides: {}, manualTargets: {}, manualFades: {} };
migrate(state, {});
return state;""")
        self.assertEqual(out["picks"], orig)

    def test_null_aliases_is_noop(self):
        """migrateStateKeys with null/undefined alias map is a no-op."""
        out = run_app("""
const state = { picks: [['espn:91', 0, 57]], overrides: {}, manualTargets: {}, manualFades: {} };
migrate(state, null);
return state;""")
        self.assertEqual(out["picks"], [["espn:91", 0, 57]])
