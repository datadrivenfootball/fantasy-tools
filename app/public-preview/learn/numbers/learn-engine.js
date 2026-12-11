/* Learn > How we get our numbers: stand-in engine adapter (JEG-1730).
   Reads DDF Value rows from the public engine (window.DDF.engine) and builds a
   settings-keyed snapshot for numbers.js. No per-input values; DDF fields only. */
(function () {
  'use strict';

  var SCORING_LABEL = { standard: 'Standard', half_ppr: 'Half PPR', ppr: 'Full PPR' };
  var SLOT_KEYS = ['QB', 'RB', 'WR', 'TE', 'FLEX', 'SUPERFLEX', 'BENCH'];

  function getEngine() { return window.DDF && window.DDF.engine ? window.DDF.engine : null; }

  function rosterLabel(r) {
    return ['QB', 'RB', 'WR', 'TE', 'FLEX'].map(function (k) { return k + (r[k] || 0); }).join(' ') +
      (r.SUPERFLEX ? ' SUPERFLEX' + r.SUPERFLEX : '') + ' BENCH' + (r.BENCH || 0);
  }

  function currentSettings(C) {
    var st = C.getState();
    var roster = C.getRosterShape();
    var r = {};
    SLOT_KEYS.forEach(function (k) { r[k] = Number(roster[k] || 0); });
    return {
      scoring: st.scoring,
      scoringLabel: SCORING_LABEL[st.scoring] || st.scoring,
      teams: Number(st.teams),
      superflex: r.SUPERFLEX > 0,
      roster: r,
      rosterLabel: rosterLabel(r)
    };
  }

  function buildSnap(E) {
    var C = E.controls();
    var settings = currentSettings(C);
    var meta = (E.meta && E.meta()) || { week: 13, asOf: '2026-12-01', buildTag: null };
    var ovCount = (E.overrides && typeof E.overrides.count === 'function') ? E.overrides.count() : 0;
    var rows = C.getAllRows ? C.getAllRows() : [];

    var players = [];
    rows.forEach(function (row) {
      var ddf = row.values && typeof row.values.ddf_value === 'number' ? row.values.ddf_value : null;
      if (ddf === null) return;
      var ovSet = row.valueOverride !== undefined && row.valueOverride !== null;
      players.push({
        player_key: row.player_key,
        name: row.name,
        pos: row.pos,
        team: row.team || '',
        ddf: ddf,
        overrideSet: ovSet,
        override: ovSet ? row.valueOverride : null
      });
    });

    players.sort(function (a, b) { return b.ddf - a.ddf; });
    players.forEach(function (p, i) { p.rank = i + 1; });

    return {
      meta: meta,
      settings: settings,
      overrides: ovCount,
      readerBasis: null,
      players: players
    };
  }

  /* load(want) applies optional settings overrides and returns a promise resolving to a snapshot. */
  function load(want) {
    return new Promise(function (resolve, reject) {
      var E = getEngine();
      if (!E) { reject(new Error('Engine not ready')); return; }
      E.ready.then(function () {
        var C = E.controls();
        if (want) {
          if (want.scoring) C.setScoring ? C.setScoring(want.scoring) : E.apply({ scoring: want.scoring });
          if (want.teams) C.setTeams ? C.setTeams(want.teams) : E.apply({ teams: want.teams });
          if (want.superflex !== undefined) {
            var r = C.getRosterShape ? Object.assign({}, C.getRosterShape()) : {};
            r.SUPERFLEX = want.superflex ? 1 : 0;
            C.setRosterSpot ? C.setRosterSpot(r) : null;
          }
        }
        resolve(buildSnap(E));
      }, reject);
    });
  }

  function onRebuild(fn) {
    window.addEventListener('trade-value-rows-change', function () { fn(); });
  }

  window.DDFLearnEngine = {
    load: load,
    onRebuild: onRebuild
  };
})();
