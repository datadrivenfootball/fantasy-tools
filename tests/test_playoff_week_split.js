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
