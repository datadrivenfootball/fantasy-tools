const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const core = require('../app/draft/draft-core.js');
const data = require('../app/draft/draft-data.js');
const draftLeague = require('../app/draft/draft-league.js');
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
const helpersStart = source.indexOf('  function esc(');
const helpersEnd = source.indexOf('  function minBid(', helpersStart);
assert(helpersStart >= 0 && helpersEnd > helpersStart);
// The injury flag is on by default; this test stubs injuryFlagHtml to "" to stay focused on values.
const draw = new Function('app', 'C', 'D', 'POSITIONS',
  'const injuryFlagHtml = () => "";\n' + source.slice(helpersStart, helpersEnd) + source.slice(start, end) + '\nreturn valuesHtml();');
const league = core.defaultLeague();
league.teams = league.teams.slice(0, 10);
league.scoring.rec = 0.5;
const state = core.newState(league);
const app = {state, bundle: {asOf: {}}, vq: '', vpos: 'ALL',
  model: {order: [], formats: {ecr: 'PPR', espn: 'PPR'}, counts: {proj: 2, market: 1}}};
const render = () => draw(app, core, data, ['ALL', 'QB', 'RB', 'WR', 'TE']);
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


// The checked ESPN roster-paste fixture supplies identities, not values. Give
// one matched QB a real numeric zero and leave the matched RB without sources;
// omit one actual pasted name entirely so its identity cannot be matched.
const fixture = 'tests/fixtures/league_paste/espn-league-rosters.txt';
const unmatched = 'Kaelon Black';
const observations = JSON.parse(file('tests/fixtures/JEG-1202/platform_observations.json')).observations;
const players = observations.filter(row => row.file === fixture && row.spelling !== unmatched)
  .map((row, i) => ({key: String(row.player_key ?? 'fixture-' + i), name: row.spelling,
    pos: row.pos === 'DEF' ? 'DST' : row.pos, team: row.team, ecr: {}, espn: {}, proj: null}));
const zero = players.find(player => player.name === 'C.J. Stroud');
const unpriced = players.find(player => player.name === 'Javonte Williams');
assert(zero && unpriced);
assert(file(fixture).includes(unmatched));
assert(!players.some(player => player.name === unmatched));
zero.proj = {pass_yds: 300, pass_tds: 1};
const imported = draftLeague.parsePaste(file(fixture), {rows: players.map(player => ({
  player_key: player.key, name: player.name, pos: player.pos === 'DST' ? 'DEF' : player.pos, team: player.team
}))});
assert.equal(imported.source, 'rosters');
app.state = core.newState(imported.league);
app.bundle = {players, asOf: {}};
app.model = core.buildModel(app.bundle, app.state.league, {[zero.key]: 0},
  JSON.parse(file('config/lineup_parameters.json')));
app.calc = {derived: core.derive(app.state, app.model)};
assert.equal(app.model.values[zero.key], 0);
assert(app.model.players[unpriced.key]);
assert.equal(app.model.values[unpriced.key], undefined);
const results = query => {
  app.vq = query;
  const body = render().match(/<tbody id="vrows">([\s\S]*?)<\/tbody>/);
  assert(body);
  return body[1];
};
const noResults = '<tr><td colspan="10" class="muted">No players with values match this search</td></tr>';
assert.equal(results(unmatched), noResults);
assert.equal(results(unpriced.name), noResults);
const zeroRow = results(zero.name);
assert(zeroRow.includes('data-key="' + zero.key + '"'));
assert.match(zeroRow, /aria-label="DDF Value for C\.J\. Stroud" value="0\.0"/);
assert(!zeroRow.includes(noResults));
