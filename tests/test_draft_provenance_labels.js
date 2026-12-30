const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const core = require('../app/draft/draft-core.js');
const leagueReader = require('../app/draft/draft-league.js');

const appSource = fs.readFileSync(path.join(__dirname, '../app/draft/draft-app.js'), 'utf8');
const start = appSource.indexOf('  function settingSourceTag(');
const end = appSource.indexOf('  // ----------------------------------------------------------------- render', start);
assert(start >= 0 && end > start);
const render = new Function('app', 'C', 'esc', 'Ke', 'Le',
  appSource.slice(start, end) + '\nreturn setupHtml();');
const draw = league => render(
  {state: core.newState(league), setup: {}, calc: {derived: {teams: []}, board: {maxBids: []}}},
  core, String, {html: () => ''}, {html: () => '', signedIn: () => false}); // the Keepers and Your leagues cards, not under test
const assertTag = (html, caption, source) =>
  assert(html.includes('<label><span>' + caption + ' <span class="small muted" data-setting-source="'
    + source + '">(' + source + ')</span></span><input'), caption + ': ' + source);

const tagless = core.defaultLeague();
assert(!draw(tagless).includes('data-setting-source'));
assert(!draw({...tagless, platform: 'sleeper'}).includes('data-setting-source'));

const espn = leagueReader.parsePaste(fs.readFileSync(path.join(__dirname,
  'fixtures/draft_league/espn_settings_paste-real.txt'), 'utf8'));
assert(espn.ok);
const imported = draw(espn.league);
assertTag(imported, 'League name', 'imported');
assertTag(imported, 'Budget', 'imported');
assertTag(imported, 'Smallest bid', 'default');
assertTag(imported, 'Catch', 'assumed');
assertTag(imported, 'WR', 'imported');
assert(!imported.includes('not in values yet'));

espn.league.provenance['slot.WR'] = 'edited';
espn.league.provenance.teams = '<unsupported>';
const edited = draw(espn.league);
assertTag(edited, 'WR', 'edited');
assert(edited.includes('<label><span>Teams</span><input'));
assert(!edited.includes('<unsupported>'));
