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
