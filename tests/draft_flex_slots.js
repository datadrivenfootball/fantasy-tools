// JEG-2305: RB/WR and WR/TE flex slots and IR through the draft tool's roster math.
// Run by tests/test_draft_league_settings.py, which passes the players file.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const E = require('../app/draft/draft-engine.js');
const C = require('../app/draft/draft-core.js');
const S = require('../app/draft/draft-snake.js');

const POS = ['QB', 'RB', 'WR', 'TE'];
const TAKES = { QB: ['QB'], RB: ['RB'], WR: ['WR'], TE: ['TE'], RBWR: ['RB', 'WR'], WRTE: ['WR', 'TE'], FLEX: ['RB', 'WR', 'TE'], SUPERFLEX: POS };
let seed = 20261230;
const rand = n => { seed = seed * 16807 % 2147483647; return seed % n; };

// ---- the lineup against every possible one
function best(slots, list) {
  const seats = Object.keys(TAKES).flatMap(k => Array(slots[k] || 0).fill(k)), memo = new Map();
  const go = (i, used) => {
    if (i === seats.length) return 0;
    const at = i + '|' + used;
    if (!memo.has(at)) memo.set(at, list.reduce((top, p, j) => used & 1 << j || !TAKES[seats[i]].includes(p.pos) ? top
      : Math.max(top, p.v + go(i + 1, used | 1 << j)), go(i + 1, used)));
    return memo.get(at);
  };
  return go(0, 0);
}
for (let run = 0; run < 1500; run += 1) {
  const slots = {};
  Object.keys(TAKES).forEach(k => { slots[k] = rand(3) ? rand(3) : 0; });
  const list = Array.from({ length: 1 + rand(8) }, () => ({ pos: POS[rand(4)], v: 1 + rand(40) })).sort((a, b) => b.v - a.v);
  const line = E.fillLineup(slots, list.map(p => p.pos)), used = {};
  line.slots.forEach((slot, i) => { if (slot) { assert(TAKES[slot].includes(list[i].pos)); used[slot] = (used[slot] || 0) + 1; } });
  Object.keys(used).forEach(k => assert(used[k] <= slots[k]));
  assert.equal(list.reduce((t, p, i) => t + (line.slots[i] ? p.v : 0), 0), best(slots, list), JSON.stringify({ slots, list }));
  const heads = list.map(p => ({ pos: p.pos, v: 1 })), now = best(slots, heads);
  POS.forEach(pos => assert.equal(line.starts[pos], best(slots, heads.concat({ pos, v: 1 })) > now));
}
// Slot by slot, the WR would take RB/WR and strand the RB: WR/TE can't hold him.
assert.deepEqual(E.fillLineup({ RBWR: 1, WRTE: 1 }, ['WR', 'RB']).slots, ['WRTE', 'RBWR']);

// ---- the league: old ones keep their shape, IR is never a spot to draft
const plain = C.normalizeLeague({ ...C.defaultLeague(), slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 6 } });
assert.deepEqual(Object.keys(plain.slots), ['QB', 'RB', 'WR', 'TE', 'FLEX', 'SUPERFLEX', 'K', 'DST', 'BN']);
const league = (slots, extra) => C.normalizeLeague({ ...plain, slots: { ...plain.slots, ...slots }, ...extra });
const ir = league({ IR: 3 });
assert.equal(ir.slots.IR, 3);
assert(!C.SLOT_KEYS.includes('IR'));
assert.equal(C.rosterSpots(ir), C.rosterSpots(plain));
assert.equal(C.rosterSpots(league({ RBWR: 1, WRTE: 2 })), C.rosterSpots(plain) + 3);

const fixture = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const lineup = JSON.parse(fs.readFileSync(path.join(__dirname, '../config/lineup_parameters.json'), 'utf8'));
const model = lg => C.buildModel(fixture, lg, {}, lineup);
const base = model(plain);
const at = pos => base.order.filter(k => base.pos[k] === pos);
const state = (lg, picks) => C.normalizeState({ ...C.newState(lg), picks });
{
  const picks = base.order.slice(0, 20).map((k, i) => [k, i % 12, 10]);
  const strip = b => JSON.stringify([b.board, b.derived, b.inflation]);
  assert.equal(strip(C.board(state(ir, picks), model(ir))), strip(C.board(state(plain, picks), base)), 'IR changes no number');
}

// ---- a WR who can move opens a start for an RB, and every reader agrees
const both = league({ QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, K: 0, DST: 0, BN: 0, RBWR: 1, WRTE: 1 });
{
  const m = model(both), st = state(both, [[at('WR')[0], 0, 30]]), b = C.board(st, m), team = b.derived.teams[0];
  assert.deepEqual([team.open.RBWR, team.open.WRTE], [0, 1]);
  assert.deepEqual(team.starts, { QB: false, RB: true, WR: true, TE: true });
  const sale = pos => C.checkSale(b.derived, b.board.maxBids, { pos, teamIndex: 0, price: 5 }, 1).ok;
  assert.deepEqual(['QB', 'RB', 'WR', 'TE'].map(sale), [false, true, true, true]);
  const inEngine = C.engineState(st, m, b.derived).teams[0];
  assert.equal(E.needFactor(inEngine, 'RB'), 1);
  assert(E.canRoster(inEngine, 'RB') && !E.canRoster(inEngine, 'QB'));
  assert.equal(b.board.maxBids[0], st.league.teams[0].budget - 30 - 1 + 1, 'one spot left: all the money');
  // Then the RB comes: both start, nobody is Extra.
  const next = C.derive(state(both, [[at('WR')[0], 0, 30], [at('RB')[0], 0, 30]]), m).teams[0];
  assert.deepEqual(next.roster.map(r => r.slot), ['WRTE', 'RBWR']);
  assert.equal(next.overflow, 0);
  // Two RBs do not both fit.
  assert.equal(C.derive(state(both, [[at('RB')[0], 0, 30], [at('RB')[1], 0, 30]]), m).teams[0].overflow, 1);
}

// ---- values: the seat route equals the value build's own when every flex is RB/WR/TE
{
  const players = {}, ppg = {};
  base.order.forEach(k => { if (POS.includes(base.pos[k])) { players[k] = { pos: base.pos[k] }; } });
  Object.keys(players).forEach(k => { ppg[k] = E.fantasyPoints(base.players[k].proj, plain.scoring) / 17; });
  [{}, { FLEX: 3 }, { SUPERFLEX: 1 }, { WR: 3, TE: 2, FLEX: 2, SUPERFLEX: 1 }, { FLEX: 0 }].forEach(slots => {
    const lg = C.engineLeague(league(slots)), line = E.preseasonLineup(lineup);
    assert(Object.keys(players).length > 200);
    const own = E._valueBuild(ppg, players, lg, line), seats = E._valueBuild(ppg, players, lg, line, true);
    assert(Object.values(own.values).filter(v => v > 1).length > 80);
    assert.deepEqual(Object.keys(seats.values).sort(), Object.keys(own.values).sort());
    Object.keys(own.values).forEach(k => assert(Math.abs(own.values[k] - seats.values[k]) < 1e-6, JSON.stringify(slots) + k + ' ' + own.values[k] + ' ' + seats.values[k]));
  });
}

// ---- direction: a new flex adds demand where it takes players
const seats = slots => {
  const lg = C.engineLeague(league(slots)), players = {}, ppg = {}, out = { QB: 0, RB: 0, WR: 0, TE: 0 };
  base.order.forEach(k => { if (POS.includes(base.pos[k])) { players[k] = { pos: base.pos[k] }; ppg[k] = E.fantasyPoints(base.players[k].proj, lg.scoring) / 17; } });
  E._valueBuild(ppg, players, lg, null, true).pipeline.allocationMix.forEach(m => POS.forEach(p => { out[p] += m.weight * m.allocation[p].starters; }));
  return out;
};
const near = (a, b) => assert(Math.abs(a - b) < 1e-6, a + ' ' + b);
[{}, { FLEX: 0 }, { SUPERFLEX: 1 }, { FLEX: 3 }].forEach(slots => {
  const before = seats(slots);
  [['RBWR', ['RB', 'WR']], ['WRTE', ['WR', 'TE']]].forEach(([slot, takes]) => {
    const after = seats({ ...slots, [slot]: 1 });
    near(POS.reduce((t, p) => t + after[p] - before[p], 0), 12);
    takes.forEach(p => assert(after[p] >= before[p] - 1e-6, slot + p + JSON.stringify([slots, before, after])));
    near(after.QB, before.QB);
    // TEs can gain a little in FLEX once RB/WR takes backs out of it, but not when there is no FLEX.
    if (slots.FLEX === 0) POS.filter(p => !takes.includes(p)).forEach(p => near(after[p], before[p]));
  });
});
// WR/TE alone can hold no RB, and RB/WR alone no TE.
near(seats({ FLEX: 0, WRTE: 2 }).RB, 24);
near(seats({ FLEX: 0, RBWR: 2 }).TE, 12);

// ---- snake: a backup RB covers the RB/WR slot, a backup TE does not
assert.equal(S.backupStartShare({ RB: 2, RBWR: 1 }, 'RB', 2), S.backupStartShare({ RB: 2, FLEX: 1 }, 'RB', 2));
assert.equal(S.backupStartShare({ TE: 1, RBWR: 1 }, 'TE', 2), S.backupStartShare({ TE: 1 }, 'TE', 2));

// ---- the link
(async () => {
  const st = state(league({ RBWR: 1, WRTE: 1, IR: 2 }), []), back = await C.decodeLink(await C.encodeState(st));
  assert.deepEqual((back.state || back).league.slots, st.league.slots);
  console.log('flex slots ok');
})();
