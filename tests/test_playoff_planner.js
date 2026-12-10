const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../staging/account/plan.js'), 'utf8');
const extract = (start, end) => {
  const a = source.indexOf(start), b = source.indexOf(end, a);
  assert(a >= 0 && b > a);
  return source.slice(a, b);
};
const document = {
  createElement(tag) {
    return {tag, attrs: {}, children: [], setAttribute(k, v) { this.attrs[k] = v; },
      appendChild(child) { this.children.push(child); }};
  },
  createTextNode(textContent) { return {textContent}; }
};
const render = new Function('document',
  extract('  function el(', '  async function api(')
  + extract('  var isNum', '  /* Data age')
  + extract('  function renderPlayoffPlanner(', '  function renderGames(')
  + '\nreturn renderPlayoffPlanner;')(document);
const move = (text, gain) => ({kind: 'add', text, gain});
const plan = {games: [
  {week: 17, phase: 'playoffs', mine: {total: 0}, moves: [move('B', 2), move('A', -6), move('True zero', 0)]},
  {week: 15, phase: 'regular', mine: {total: 99}, moves: [move('Not a playoff move', 99)]},
  {week: 16, phase: 'playoffs', mine: {total: null}, moves: [move('A', 4), move('B', 1), move('Not evaluated', null)]}
]};
const section = render(plan);
assert.equal(section.children[0].textContent, 'Playoff Planner');
const scrollRegion = section.children[2];
assert.equal(scrollRegion.attrs.role, 'region');
assert.equal(scrollRegion.attrs['aria-label'], 'Playoff projections by week');
assert.equal(scrollRegion.attrs.tabindex, '0');
const css = fs.readFileSync(path.join(__dirname, '../staging/account/plan.css'), 'utf8');
assert.match(css, /\.gl-playoff-wrap\s*\{[^}]*overflow-x:\s*auto\b/);
const table = scrollRegion.children[0];
assert.deepEqual(table.children[0].children[0].children.map(n => n.textContent), ['Projection or move', 'Week 16', 'Week 17']);
const [total, moves] = table.children[1].children;
assert.equal(total.children[1].children[0].textContent, '—');
assert.equal(total.children[2].children[0].textContent, '0.0');
const rows = cell => cell.children[0].children.map(li => li.children.map(n => n.textContent));
assert.deepEqual(rows(moves.children[1]), [['A ', '+4.0'], ['B ', '+1.0'], ['Not evaluated ', '—']]);
assert.deepEqual(rows(moves.children[2]), [['B ', '+2.0'], ['A ', '−6.0'], ['True zero ', '0.0']]);
assert.match(moves.children[1].children[0].children[2].children[1].attrs['aria-label'], /Not available/);
assert.deepEqual(plan.games.map(g => g.week), [17, 15, 16]);
assert.equal(render({games: [plan.games[1]]}), null);

const emptyMovesPlan = {games: [{week: 16, phase: 'playoffs', mine: {total: 12}, moves: []}]};
const emptyMovesTable = render(emptyMovesPlan).children[2].children[0];
const emptyMovesCell = emptyMovesTable.children[1].children[1].children[1];
assert.deepEqual(emptyMovesCell.children.map(node => [node.tag, node.textContent]),
  [['span', 'No moves listed']]);

// Exercise the settings-to-display path, not just hand-labeled game objects.
require('../staging/account/weekly.js');
const teamKeys = ['a', 'b', 'c', 'd'];
const summary = {
  current_week: 16, my_team_key: 'a',
  settings: {playoff_start_week: 16, playoff_teams: 4, roster_positions: ['WR']},
  teams: teamKeys.map(key => ({
    team_key: key, name: key, roster: [{player_id: key, name: key, position: 'WR', slot: 'WR'}]
  }))
};
const weekly = {
  weeks: [16, 17],
  players: Object.fromEntries(teamKeys.map(key => [key, {weeks: {16: {points: key === 'a' ? 0 : 12}}}]))
};
const buildPlan = league => globalThis.DDFWeekly.plan(league, weekly, {runs: 4, now: '2026-12-23T00:00:00Z'});
const generated = buildPlan(summary);
assert.deepEqual(generated.games.map(g => [g.week, g.phase, g.mine.total]),
  [[16, 'playoffs', 0], [17, 'playoffs', null]]);
const beforeRender = JSON.parse(JSON.stringify(generated.games));
const generatedTable = render(generated).children[2].children[0];
assert.deepEqual(generatedTable.children[0].children[0].children.map(n => n.textContent),
  ['Projection or move', 'Week 16', 'Week 17']);
const generatedTotals = generatedTable.children[1].children[0].children;
assert.equal(generatedTotals[1].children[0].textContent, '0.0');
assert.equal(generatedTotals[2].children[0].textContent, '—');
assert.match(generatedTotals[2].children[0].attrs['aria-label'], /Not available/);
// The ordinary Game by game renderer receives the same game and move order.
assert.deepEqual(JSON.parse(JSON.stringify(generated.games)), beforeRender);

const unknown = buildPlan({...summary, settings: {roster_positions: ['WR']}});
assert.deepEqual(unknown.games.map(g => [g.week, g.phase]), [[16, 'regular'], [17, 'regular']]);
assert(unknown.missing.some(row => row.what === 'Playoff format'));
assert.equal(render(unknown), null);
