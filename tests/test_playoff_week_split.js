const assert = require('node:assert/strict');
require('../staging/account/weekly.js');

const wr = id => ({player_id: id, name: id, position: 'WR', slot: 'WR'});
const summary = {current_week: 15, my_team_key: 'a', settings: {roster_positions: ['WR']}, teams: [
  {team_key: 'a', name: 'A', roster: [wr('x')]},
  {team_key: 'b', name: 'B', roster: [wr('y')]}
]};
const weekly = {weeks: [16, 17], players: {
  x: {weeks: {16: {points: 12}, 17: {points: 15}}},
  y: {weeks: {16: {points: 16}, 17: {points: 9}}}
}};
const run = () => globalThis.DDFWeekly.tradeImpact(summary, weekly, 'a', 'b', ['x'], ['y'], {sd: 15});

// Opposite weekly effects must not disappear into the combined value.
const full = run();
assert.deepEqual(full.weeks, [16, 17]);
assert.deepEqual(full.sides.map(s => s.delta), [{16: 4, 17: -6}, {16: -4, 17: 6}]);

// A missing projection cannot erase the known week or read as a zero.
delete weekly.players.y.weeks[17];
const missing = run();
assert.deepEqual(missing.sides.map(s => s.delta), [{16: 4, 17: null}, {16: -4, 17: null}]);
assert.equal(missing.sides[0].total_delta, null);

// Check the actual Find presentation as well as the numbers it receives.
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../staging/account/find-weekly.js'), 'utf8');
const start = source.indexOf('  function el(');
const end = source.indexOf('  /* ---------- the league data');
assert(start >= 0 && end > start);
const document = {
  createElement(tag) {
    return {tag, attrs: {}, children: [], setAttribute(k, v) { this.attrs[k] = v; },
      appendChild(child) { this.children.push(child); }};
  },
  createTextNode(text) { return {textContent: text}; }
};
const state = {plan: {games: [16, 17].map(week => ({week, phase: 'playoffs'}))}};
const render = new Function('document', 'state', source.slice(start, end) + '\nreturn chipsOf;')(document, state);
const chips = render(full.weeks, full.sides[0].delta, full.games).children;
assert.deepEqual(chips.map(c => c.children[0].textContent), ['W16', 'W17']);
assert.deepEqual(chips.map(c => c.children[1].textContent), ['+4.0', '−6.0']);
assert(chips.every(c => Object.hasOwn(c.attrs, 'data-playoff')));
const unavailable = render(missing.weeks, missing.sides[0].delta, missing.games).children;
assert.equal(unavailable[0].children[1].textContent, '+4.0');
assert.equal(unavailable[1].attrs['data-dir'], 'na');
assert.match(unavailable[1].attrs['aria-label'], /Week 17 \(playoffs\): not available/);
assert.equal(unavailable[1].children[1].textContent, '—');

// Decision fixture: neither move is better across both playoff weeks.
// Compare the real weekly numbers; do not bake in a preferred week or sort.
weekly.players.y.weeks = {16: {points: 13}, 17: {points: 17}};
const alternate = run();
assert.deepEqual(alternate.sides[0].delta, {16: 1, 17: 2});
assert(full.sides[0].delta[16] > alternate.sides[0].delta[16]);
assert(full.sides[0].delta[17] < alternate.sides[0].delta[17]);

weekly.players.y.weeks = {16: {points: 16}, 17: {points: 15}};
const unchanged = run();
const zero = render(unchanged.weeks, unchanged.sides[0].delta, unchanged.games).children[1];
assert.equal(unchanged.sides[0].delta[17], 0);
assert.equal(zero.children[1].textContent, '0.0');
assert.equal(zero.attrs['data-dir'], 'flat');
