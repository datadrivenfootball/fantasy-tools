const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const C = require('../app/draft/draft-core.js');
const L = require('../app/draft/draft-league.js');
const E = require('../app/draft/draft-engine.js');
const load = name => fs.readFileSync(path.join(__dirname,'fixtures/draft_league',name+'_settings_paste-real.txt'),'utf8');

(async () => {
  const yahoo = L.parsePaste(load('yahoo')), espn = L.parsePaste(load('espn'));
  for (const result of [yahoo, espn]) {
    assert(result.ok);
    assert(result.unread.length);
    assert.equal(result.league.budget, 200);
    assert.equal(result.league.provenance.budget, 'imported');
    assert.equal(result.league.provenance.minBid, 'default');
  }
  assert.equal(yahoo.league.slots.SUPERFLEX, 0);
  assert.equal(yahoo.league.provenance['slot.SUPERFLEX'], 'imported');
  assert.equal(espn.league.scoring.rec, 0);
  assert.equal(espn.league.provenance['scoring.rec'], 'assumed');
  const explicit = load('espn').replace('Receiving Yards (REY)0.1', 'Receptions (REC)0\nReceiving Yards (REY)0.1');
  assert.equal(L.parsePaste(explicit).league.provenance['scoring.rec'], 'imported');

  // Reconstructed settings fixture tests the parser, not a live Sleeper connection.
  const sleeper = L.parsePaste(fs.readFileSync(path.join(__dirname, 'fixtures/draft_league',
    'sleeper_settings_paste-reconstructed.txt'), 'utf8'));
  assert.equal(sleeper.platform, 'sleeper');
  assert(sleeper.ok);
  assert.equal(sleeper.league.provenance.budget, 'imported');
  assert.equal(sleeper.league.provenance['scoring.rec'], 'imported');

  // Explicit unsupported rows must not masquerade as base rates or be consumed
  // as a prior label's wrapped value. These additions are synthetic parser cases.
  const bonus = 'Bonus for 100 Rushing Yards\t3';
  const premium = 'Tight End Premium Receiving Yards\t0.5';
  const teControl = 'TE Premium Receptions\t0.5';
  for (const provider of ['yahoo', 'sleeper']) {
    const fixture = fs.readFileSync(path.join(__dirname, 'fixtures/draft_league',
      provider + '_settings_paste-reconstructed.txt'), 'utf8');
    const base = L.parsePaste(fixture);
    for (const row of ['Interceptions -2 points', 'Interceptions\n-2 pts']) {
      const paste = fixture.replace(/Interceptions\t-[12]/, row)
        .replace(/Receptions\t[^\r\n]+/, 'Receptions 0.2 points');
      const {league} = L.parsePaste(paste);
      assert.equal(league.scoring.ints, -2);
      assert.equal(league.provenance['scoring.ints'], 'imported');
      assert.equal(league.scoring.rec, 0.2);
      assert.equal(league.provenance['scoring.rec'], 'imported');
    }
    // Leading-dot negative with a pts suffix must import as -0.25, not 0.25 or default.
    for (const row of ['Receptions -.25 pts', 'Receptions\n-.25 pts']) {
      const neg = L.parsePaste(fixture.replace(/Receptions\t[^\r\n]+/, row));
      assert.equal(neg.league.scoring.rec, -0.25, provider + ': ' + row);
      assert.equal(neg.league.provenance['scoring.rec'], 'imported', provider + ': ' + row);
    }
    const modifiers = ['Passing Touchdowns (2-Point Passing Conversion) 2',
      'Rushing Touchdowns (2-Pt Rushing Conversion) 2',
      'Receiving Touchdowns (Two-Point Receiving Conversion) 2',
      'Passing Touchdowns (2-Pt) 2', 'Receiving Touchdowns (Two-Point) 2',
      'Passing Yards 2 Point Conversion\t2', 'TE-Premium Receiving Yards\t0.5',
      '300+ Passing Yards\t3'];
    if (provider === 'yahoo') modifiers.push('Bonus Passing Yards 50 yards per point');
    for (const row of modifiers) {
      const invalid = L.parsePaste(fixture + '\n' + row);
      assert.equal(invalid.league.scoring.pass_tds, 4, row);
      assert.deepEqual(invalid.league.scoring, base.league.scoring, provider + ': ' + row);
      assert(invalid.unread.includes(row.replace('\t', ' ')), row);
      assert(invalid.league.notes.includes(row.replace('\t', ' ')), row);
    }
    // Every kind of 2-point play at once has a field now (JEG-2305).
    const twoPoint = L.parsePaste(fixture.replace(/^2-Point.*$/gmi, '') + '\n2-point conversion\t3');
    assert.equal(twoPoint.league.scoring.two_pt, 3, provider);
    assert.equal(twoPoint.league.provenance['scoring.two_pt'], 'imported');
    const adjacent = fixture.replace('Rushing Yards\t0.1', 'Rushing Yards');
    assert.notEqual(adjacent, fixture);
    const adjacentResult = L.parsePaste(adjacent);
    assert.equal(adjacentResult.league.scoring.rush_tds, 6);
    assert.equal(adjacentResult.league.provenance['scoring.rush_tds'], 'imported');
    assert.equal(adjacentResult.league.provenance['scoring.rush_yds'], 'default');
    assert.equal(adjacentResult.league.scoring.rush_yds, C.defaultLeague().scoring.rush_yds);
    const signedAndZero = fixture.replace('Rushing Yards\t0.1', 'Rushing Yards\n+0.1')
      .replace(/Interceptions\t(-[12])/, 'Interceptions\n$1')
      .replace(/Receptions\t[^\r\n]+/, 'Receptions\n0');
    const signedResult = L.parsePaste(signedAndZero);
    assert.equal(signedResult.league.scoring.rush_yds, 0.1);
    assert.equal(signedResult.league.scoring.rec, 0);
    assert.equal(signedResult.league.provenance['scoring.rec'], 'imported');
    assert.equal(signedResult.league.scoring.ints, base.league.scoring.ints);
    assert.equal(signedResult.league.provenance['scoring.ints'], 'imported');
    if (provider === 'yahoo') {
      const ratio = fixture.replace('Passing Yards\t0.04', 'Passing Yards 25 yards per point');
      assert.notEqual(ratio, fixture);
      const perPoint = L.parsePaste(ratio);
      assert.equal(perPoint.league.scoring.pass_yds, 0.04);
      assert.equal(perPoint.league.provenance['scoring.pass_yds'], 'imported');
      assert(!perPoint.unread.includes('Passing Yards 25 yards per point'));
    }
    const wrapped = fixture.replace('Rushing Yards\t0.1', 'Rushing Yards\n0.1');
    assert.notEqual(wrapped, fixture);
    const wrappedResult = L.parsePaste(wrapped);
    assert.deepEqual(wrappedResult.league.scoring, base.league.scoring);
    assert.equal(wrappedResult.league.provenance['scoring.rush_yds'], 'imported');
    const blocks = [bonus + '\n' + premium + '\n' + teControl,
      'Rushing Yards\n' + bonus + '\nReceiving Yards\n' + premium];
    for (const block of blocks) {
      for (const text of [block + '\n' + fixture, fixture + '\n' + block]) {
        const pasted = L.parsePaste(text);
        assert(pasted.ok, provider);
        assert.equal(pasted.platform, provider);
        // JEG-1838 TE premium: the receptions premium row now imports as
        // bonus_rec_te; the base rates stay as they were.
        const {bonus_rec_te: tePremium, ...baseRates} = pasted.league.scoring;
        assert.deepEqual(baseRates, base.league.scoring, provider);
        assert.equal(tePremium, block.includes(teControl) ? 0.5 : undefined, provider);
        assert.equal(pasted.league.provenance['scoring.bonus_rec_te'], block.includes(teControl) ? 'imported' : undefined);
        assert(!pasted.unread.includes(teControl.replace('\t', ' ')));
        assert.equal(pasted.league.provenance['scoring.rush_yds'], 'imported');
        assert.equal(E.fantasyPoints({rush_yds: 100}, pasted.league.scoring), 10);
        for (const label of [bonus, premium].filter(row => block.includes(row))) {
          const normalized = label.replace('\t', ' ');
          assert(pasted.unread.includes(normalized), normalized);
          assert(pasted.league.notes.includes(normalized), normalized);
        }
      }
    }
  }

  // A roster page supplies inferred slots, not explicit rules. Missing slots
  // use the shipped fallback, rather than an estimate inferred from the paste.
  const playerRows = JSON.parse(fs.readFileSync(path.join(__dirname, '../app/next/players-table-1.json'),
    'utf8')).map(row => {
    const [name, pos, team, player_key] = row.split('|');
    return {name, pos, team, player_key};
  });
  const roster = L.parsePaste(fs.readFileSync(path.join(__dirname, 'fixtures/league_paste',
    'sleeper-league-rosters.txt'), 'utf8'), {rows: playerRows});
  assert.equal(roster.source, 'rosters');
  assert.equal(roster.league.provenance['slot.WR'], 'assumed');
  assert(roster.missing.includes('slots.DST'));
  assert.equal(roster.league.slots.DST, C.defaultLeague().slots.DST);
  assert.equal(roster.league.provenance['slot.DST'], 'default');
  assert.equal(roster.league.provenance.budget, 'default');
  assert.equal(roster.league.provenance['scoring.rec'], 'default');

  const app = {state:C.newState(yahoo.league)};
  const src = fs.readFileSync(path.join(__dirname,'../app/draft/draft-app.js'),'utf8');
  const start = src.indexOf('  function editLeague(');
  const edit = Function('app','C','rebuild','commit',src.slice(start,src.indexOf('\n  }',start)+4)+'\nreturn editLeague;')(app,C,()=>{},()=>{});
  edit(l => { l.scoring.rec = 0; });
  assert.equal(app.state.league.provenance['scoring.rec'], 'edited');
  app.state.league.provenance.invalid = 'imported';
  app.state.league.provenance.budget = 'invalid';
  const decoded = await C.decodeLink(await C.encodeState(app.state));
  assert.equal(decoded.league.provenance['scoring.rec'], 'edited');
  assert.equal(decoded.league.provenance['slot.SUPERFLEX'], 'imported');
  assert.equal(decoded.league.provenance.budget, undefined);
  assert.equal(decoded.league.provenance.invalid, undefined);
  assert.equal(C.newState(C.defaultLeague()).league.provenance, undefined);
})().catch(error => { console.error(error); process.exitCode = 1; });
