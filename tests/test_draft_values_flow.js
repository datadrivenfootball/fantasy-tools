const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const core = require('../app/draft/draft-core.js');
const data = require('../app/draft/draft-data.js');
const root = path.join(__dirname, '..');
const file = name => fs.readFileSync(path.join(root, name), 'utf8');
const index = file('app/draft/index.html');
assert.match(index, /<meta name="robots" content="noindex, nofollow">/);
assert.match(index, /data-view="board" aria-pressed="true"/);
const group = index.match(/<div class="tabs-setup" role="group" aria-label="Draft setup">([\s\S]+?)<\/div>/);
assert(group);
assert.match(group[1], /data-view="setup"[\s\S]+data-view="values"/);
assert.equal((index.match(/data-view="values"/g) || []).length, 1);
assert.doesNotMatch(file('app/next/index.html'), /href="[^"]*\/draft(?:\/|")/);

const source = file('app/draft/draft-app.js');
const start = source.indexOf('  function valuesFlowHtml(');
const end = source.indexOf('  // ----------------------------------------------------------------- roster', start);
assert(start >= 0 && end > start);
const draw = new Function('app', 'C', 'D', 'esc', 'POSITIONS', source.slice(start, end) + '\nreturn valuesHtml();');
const league = core.defaultLeague();
league.teams = league.teams.slice(0, 10);
league.scoring.rec = 0.5;
const state = core.newState(league);
const app = {state, bundle: {asOf: {}}, vq: '', vpos: 'ALL',
  model: {order: [], formats: {ecr: 'PPR', espn: 'PPR'}, counts: {proj: 2, market: 1}}};
const render = () => draw(app, core, data, String, ['ALL', 'QB', 'RB', 'WR', 'TE']);
const html = render();
let last = -1;
for (const text of ['Vegas season props + FantasyPros projections', 'Stats to fantasy points (your scoring, including 0.5 points per reception)',
  'Roster construction for 10 teams, VORP and adjusted VORP', 'DDF Value (expected starts)',
  'Our price (share of spendable auction dollars)', 'we use the market price if available', 'Updated unknown',
  'proj 2 · market 1', 'id="vq"', 'DDF Value (override)']) {
  const next = html.indexOf(text);
  assert(next > last, text);
  last = next;
}
app.bundle.asOf = {pullDate: '2026-11-29', projections: '2026-11-28', vegas: '2026-11-27'};
const dated = render();
assert.match(dated, /Updated 2026-11-29/);
assert.match(dated, /Projections 2026-11-28/);
assert.match(dated, /Vegas lines 2026-11-27/);
