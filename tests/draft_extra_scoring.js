// JEG-2305: points per carry, and the settings that are kept but change no number.
// Run by tests/test_draft_league_settings.py, which passes the players file.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const C = require('../app/draft/draft-core.js');
const D = require('../app/draft/draft-data.js');
const L = require('../app/draft/draft-league.js');

const plainPlayers = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const lineup = JSON.parse(fs.readFileSync(path.join(__dirname, '../config/lineup_parameters.json'), 'utf8'));
// The page's players with carries where the real pull has them: not for tight ends.
const CARRIES = { QB: p => p.proj.rush_yds / 5, RB: p => p.proj.rush_yds / 4.3, WR: (p, i) => i % 4 };
const withCarries = JSON.parse(JSON.stringify(plainPlayers));
withCarries.players.forEach((p, i) => { if (CARRIES[p.pos]) p.proj.rush_att = CARRIES[p.pos](p, i); });
const league = scoring => C.normalizeLeague({ ...C.defaultLeague(), scoring: { ...C.defaultLeague().scoring, ...scoring } });
const model = (players, scoring, overrides) => C.buildModel(players, league(scoring), overrides || {}, lineup);
const total = (m, pos) => m.order.filter(k => m.pos[k] === pos).reduce((t, k) => t + (m.prices.ours[k] || 0), 0);
const numbers = m => JSON.stringify([m.prices, m.values, m.tiers, m.order]);

// ---- no points per carry: having the column changes nothing
const base = model(plainPlayers);
assert.equal(numbers(model(withCarries)), numbers(base));
assert(!('carryMissed' in base) && !('noCarries' in base));

// ---- points per carry: running backs gain on wide receivers, unknown is not 0
const m = model(withCarries, { rush_att: 0.2 });
assert(total(m, 'RB') > total(base, 'RB') + 20, total(m, 'RB') + ' ' + total(base, 'RB'));
assert(total(m, 'WR') < total(base, 'WR') - 20);
assert.deepEqual(m.noCarries, ['TE']);
const missed = Object.keys(m.carryMissed).map(k => m.pos[k]);
assert(missed.length > 30 && missed.every(p => p === 'TE'));
assert.equal(numbers(model(withCarries, { rush_att: 0 })), numbers(base));

// ---- a player priced from Vegas keeps his carries: the same points per carry as from his projection
{
  const E = require('../app/draft/draft-engine.js');
  const row = { rush_yds: 1000, rush_tds: 8, rec: 40, rec_yds: 300, rec_tds: 2, fum_lost: 1, rush_att: 240, pass_yds: 0, pass_tds: 0, ints: 0 };
  const lines = { rush_yds: 1100, rush_tds: 9, rec: 42, rec_yds: 310, rec_tds: 2 };
  const ppg = (carry, vegas, proj) => {
    const el = C.engineLeague(league({ rush_att: carry })), players = {}, rows = {}, v = {};
    withCarries.players.forEach(p => { if (p.proj) { players[p.key] = { pos: p.pos, name: p.name }; rows[p.key] = p.proj; } });
    players.x = { pos: 'RB', name: 'X' };
    if (proj) rows.x = proj;
    if (vegas) v.x = vegas;
    const b = E.ddfDraftValues({ league: el, players, projections: { fp: rows }, vegas: v, markets: {}, lineupConfig: lineup, overrides: {} });
    return { ppg: b.ppg && b.ppg.x, value: b.values.x, source: b.source.x, missed: (b.carryMissed || {}).x };
  };
  const from = ppg(0.5, lines, row), none = ppg(0, lines, row);
  assert.equal(from.source, none.source);
  assert(from.value > none.value + 5, JSON.stringify([from, none]));
  assert.equal(from.missed, undefined);
  if (from.ppg !== undefined) assert(Math.abs(from.ppg - none.ppg - 240 * 0.5 / 17) < 1e-9);
  // No carries in the projection, or no projection at all: said so, not counted as 0.
  const { rush_att, ...bare } = row;
  assert.equal(ppg(0.5, lines, bare).missed, 'no-carries');
  assert.equal(ppg(0.5, null, bare).missed, 'no-carries');
  assert(ppg(0.5, lines, null).missed);
  assert.equal(ppg(0.5, null, { ...bare, rush_att: 0 }).missed, undefined); // a projected 0 is known
}
// A value typed in by hand is his value whatever the scoring.
{
  const te = m.order.find(k => m.pos[k] === 'TE');
  assert(!(te in model(withCarries, { rush_att: 0.2 }, { [te]: 30 }).carryMissed));
}
// Before the column is there: no number moves, and the page can say so.
{
  const before = model(plainPlayers, { rush_att: 0.2 });
  assert.equal(numbers(before), numbers(base));
  assert.deepEqual(before.noCarries, ['QB', 'RB', 'WR', 'TE']);
}

// ---- kept, never priced
const kept = Object.fromEntries(C.NOT_IN_VALUES.map((k, i) => [k, i + 0.5]));
assert.deepEqual(C.NOT_IN_VALUES, ['pass_fd', 'rush_fd', 'rec_fd', 'pass_300', 'rush_100', 'rec_100', 'two_pt']);
assert.equal(numbers(model(withCarries, kept)), numbers(base));
assert.deepEqual(Object.keys(league({ pass_fd: 0, rush_att: 0 }).scoring), Object.keys(C.defaultLeague().scoring));
assert(!('two_pt' in league({ two_pt: 1e9 }).scoring) && !('rush_att' in league({ rush_att: 11 }).scoring) && !('rec_fd' in league({ rec_fd: 'x' }).scoring));

// ---- loading, before and after draft_projections_carries_20261230.sql
const view = { snapshot_date: '2026-12-01', season: 2026, player_name: 'New Back', position: 'RB', team: 'DET', player_key: 7, passing_yards: null, passing_tds: null,
  interceptions: null, rushing_yards: 900, rushing_tds: 7, receptions: 30, receiving_yards: 200, receiving_tds: 1, fumbles_lost: 1 };
const load = async (rows, columns) => {
  const pull = s => ({ source: s, pull_date: '2026-12-01', season: 2026, status: 'ok', pulled_at: '2026-12-01T11:15:00Z' });
  const rank = { source: 'fantasypros_ecr', scoring: 'HALF', source_player_id: '2', player_name: 'New Back', pos: 'RB', team: 'DET', rank_overall: 1, tier: 1 };
  const fetch = async url => {
    const at = decodeURIComponent(url).split('/rest/v1/')[1], table = at.split('?')[0], select = /select=([^&]+)/.exec(at)[1];
    if (table === 'draft_projections_latest' && select !== '*' && select.split(',').some(c => !columns.includes(c))) return { ok: false, status: 400, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => table === 'draft_pulls' ? [pull('fantasypros_ecr'), pull('espn')] : table === 'draft_market_latest' ? [rank] : table === 'draft_projections_latest' ? rows : [] };
  };
  return (await D.loadSupabase({ fetch })).players.map(p => p.proj);
};

// ---- importers
const read = text => L.parsePaste(text);
const yahoo = 'League Name:\tX\nSalary Cap Draft Budget:\t$200\nRoster Positions:\tQB, WR, WR, RB, RB, TE, W/R, W/T, W/R/T, BN, BN, IR, IR\nOffense\tLeague Value\tYahoo Default Value\n';
{
  // Row shapes from public Yahoo league settings pages: the league's value, then Yahoo's default.
  const r = read(yahoo + ['Passing Yards\t20 yards per point; 5 points at 300 yards; 7 points at 400 yards\t25 yards per point', 'Passing 1st Downs\t1\t0', 'Rushing Attempts\t.5\t0',
    'Rushing Yards\t10 yards per point; 4 points at 100 yards\t10 yards per point', 'Rushing 1st Downs\t.25\t0', 'Receptions\t.5\t.5', 'Receiving Yards\t10 yards per point; 3 points at 100 yards',
    'Receiving 1st Downs\t.75\t0', '2-Point Conversions\t2\t2'].join('\n'));
  const { scoring, slots, notes } = r.league;
  assert.deepEqual([slots.RBWR, slots.WRTE, slots.FLEX, slots.BN, slots.IR], [1, 1, 1, 2, 2]);
  assert.equal(scoring.pass_yds, 0.05); // not Yahoo's default 25
  assert.equal(scoring.rush_yds, 0.1);  // not the bonus's number
  assert.deepEqual(C.EXTRA_SCORING.map(k => scoring[k]), [0.5, 1, 0.25, 0.75, 5, 4, 3, 2]);
  assert.deepEqual(notes, ['Passing Yards: 7 points at 400 yards']);
  assert.deepEqual(r.unread, notes);
  C.EXTRA_SCORING.forEach(k => assert.equal(r.league.provenance['scoring.' + k], 'imported'));
}
{
  const fixture = fs.readFileSync(path.join(__dirname, 'fixtures/draft_league/espn_settings_paste-real.txt'), 'utf8');
  const more = fixture.replace(/^(Rushing Yards \(RY\).*)$/m, '$1\nRushing Attempts (RA)0.1\nRushing First Down (RFD)0.5\n100-199 yard rushing game (RY100)3')
    .replace(/^2pt Receiving Conversion.*$/m, '2pt Receiving Conversion (2PRE)1');
  assert.notEqual(more, fixture);
  const r = read(more), sc = r.league.scoring;
  assert.deepEqual([sc.rush_att, sc.rush_fd, sc.rush_100, sc.two_pt], [0.1, 0.5, 3, undefined]);
  // One field, three different values: each is listed instead.
  assert.equal(r.unread.filter(u => /^2pt/.test(u)).length, 3);
}
{
  const users = [{ user_id: '1', display_name: 'goblin_king', metadata: { team_name: 'Goblins' } }, { user_id: '2', display_name: 'pat@example.com', metadata: { team_name: false } }];
  const lg = L.fromSleeper({ league_id: '1', name: 'S', total_rosters: 2, roster_positions: ['QB', 'RB', 'WR', 'WRRB_FLEX', 'REC_FLEX', 'RBTE_FLEX', 'FLEX', 'BN'],
    settings: { reserve_slots: 3 }, scoring_settings: { rec: 1, rush_att: 0.2, pass_fd: 0.5, rush_fd: 1, rec_fd: 1, bonus_pass_yd_300: 2, bonus_rush_yd_100: 3, bonus_rec_yd_100: 4,
      bonus_pass_yd_400: 1, pass_2pt: 2, rush_2pt: 2, rec_2pt: 2 } }, users, [], [{ roster_id: 1, owner_id: '1' }, { roster_id: 2, owner_id: '2' }]);
  assert.deepEqual([lg.slots.RBWR, lg.slots.WRTE, lg.slots.FLEX, lg.slots.IR], [1, 1, 2, 3]);
  assert.deepEqual(C.EXTRA_SCORING.map(k => lg.scoring[k]), [0.2, 0.5, 1, 1, 2, 3, 4, 2]);
  assert.deepEqual(lg.notes, ['RB/TE flex, counted as a flex that also takes WR', 'bonus_pass_yd_400 1 (read, not applied)']);
  assert.deepEqual(lg.teams, [{ name: 'Goblins', budget: 200, manager: 'goblin_king' }, { name: 'Team 2', budget: 200 }]);
}
{
  const item = (statId, points) => ({ statId, points });
  const lg = L.fromEspn({ id: 1, settings: { name: 'E', rosterSettings: { lineupSlotCounts: { 0: 1, 3: 1, 5: 2, 20: 5, 21: 1 } },
    scoringSettings: { scoringItems: [item(23, 0.1), item(211, 1), item(212, 2), item(213, 3), item(17, 4), item(37, 5), item(56, 6), item(19, 2), item(26, 2), item(44, 1)] } },
  members: [{ id: '{A}', displayName: 'a@example.com', firstName: 'Casey', lastName: 'Jones' }, { id: '{B}', displayName: 'blitz' }],
  teams: [{ id: 1, name: 'One', owners: ['{A}'] }, { id: 2, location: 'Two', nickname: 'Team', owners: ['{B}'] }, { id: 3, abbrev: 'THR', owners: ['{C}'] }] });
  assert.deepEqual(lg.slots, { QB: 1, RB: 0, WR: 0, TE: 0, RBWR: 1, WRTE: 2, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 5, IR: 1 });
  assert.deepEqual(C.EXTRA_SCORING.map(k => lg.scoring[k]), [0.1, 1, 2, 3, 4, 5, 6, undefined]);
  assert.equal(lg.notes.length, 3);
  assert.deepEqual(lg.teams.map(t => [t.name, t.manager]), [['One', 'Casey Jones'], ['Two Team', 'blitz'], ['THR', undefined]]);
}

(async () => {
  const columns = Object.keys(view);
  const [old] = await load([view], columns), [now] = await load([{ ...view, rush_att: 215 }], columns.concat('rush_att'));
  assert(!('rush_att' in old) && old.rush_yds === 900);
  assert.equal(now.rush_att, 215);
  assert(!('rush_att' in (await load([{ ...view, rush_att: null }], columns))[0]));

  // ---- the draft link and a duplicated league keep all of it; an old link opens as it was
  const st = C.newState({ ...league({ ...kept, rush_att: 0.2 }), slots: { ...C.defaultLeague().slots, RBWR: 1, WRTE: 1, IR: 2 } });
  assert.deepEqual((await C.decodeLink(await C.encodeState(st))).league, st.league);
  const A = require('../app/draft/draft-account.js'), copy = A.duplicateState(st, 'Copy').league;
  assert.deepEqual([copy.scoring, copy.slots], [st.league.scoring, st.league.slots]);
  const oldLink = 'QYVT32vCMBD-V-Ses9Ef6lwfZcrG3Oi6jg2kSGyjK6aJJKkgpf_7LqmyuYf60uv3fXeX8N2lgQNEPgHO6LZmEDWw59RspKoggoqKmnI4q08FRKLmnICgFebCy3FwqiNgGK00RMvmLKZIDHxU1nWxZQaiwPNacikH_XLYLw_75VG_PO6X7_rlSb983y_73hX9im_-f-OyC0igKsW0LNxkNZdG28G-TR1OMAQEPhOIQgLpzJHzxezL0e8f8SzpENLP7vvwnro4fYVo3GLHXKpSbN2yUK1XxwL7e7fekHTYWIygFPbgG-yqav19TvNP0GWNEbDc0iP39zcJ0TlnU1crLrWx3X4vsKBrxtGSR8o3gzhO0BMhDbNbmGGWtQut2Jf5zlJL8L0QNyogQz8jiHwPN8Qj4SRD9-SBKVUWtrhpbZH1es_Uyu41Npa1mtPcSNXRWgr3MCiGozYJFTsdU21sFdLdw0mpwomcOnbUnJ6OaH8A+hQ'; // written by the code before JEG-2305
  const opened = await C.decodeLink(oldLink);
  // The saved JSON, not the packed bytes: those can differ between versions of Node.
  const saved = link => require('node:zlib').inflateRawSync(Buffer.from(link.split('+')[0], 'base64url').subarray(1)).toString();
  assert.equal(saved(await C.encodeState(opened)), saved(oldLink));
  assert.deepEqual(Object.keys(opened.league.slots), ['QB', 'RB', 'WR', 'TE', 'FLEX', 'SUPERFLEX', 'K', 'DST', 'BN']);
  console.log('extra scoring ok');
})().catch(e => { console.error(e); process.exit(1); });
