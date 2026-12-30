/* Learn > How we get our numbers (JEG-1536).
   Value pie (one player's DDF Value by chart, plus the league Health check), Source build-up,
   Trace, Glossary and the full value logic, all read from the live engine on this page through
   learn/numbers/learn-engine.js. This file renders; it never computes a value.
   Routes: #numbers/pie/<player_key>, #numbers/build-up/<source>[/<position>], #numbers/trace/<player_key>,
   #numbers/glossary[/<term>], #numbers/logic. Any of them may end in
   ?scoring=<standard|half_ppr|ppr>&teams=<8|10|12|14>&roster=QB1.RB2.WR2.TE1.FLEX1.SF0.BN7 to pin the league settings. */
(function () {
  'use strict';
  var VIEWS = /*<private>*/['pie', 'build-up', 'trace', 'glossary', 'logic']/*</private>*//*<public>['trace', 'glossary']</public>*/;
  var POSITIONS = ['ALL', 'QB', 'RB', 'WR', 'TE'];
  var COLORS = ['#0f5139', '#2f8f6b', '#6bb394', '#b5dcc8'];
  var PAGE = 50;
  var QUICK = 5;
  var LE = function () { return window.DDFLearnEngine; };

  var snap = null, byKey = {}, byName = {}, loading = null, loadedQuery = null;
  var state = { view: /*<private>*/'pie'/*</private>*//*<public>'trace'</public>*/, player: null, source: /*<private>*/'cbs'/*</private>*//*<public>null</public>*/, position: 'ALL', limit: PAGE, query: '' };
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var calm = function () { return !window.matchMedia || !window.matchMedia('(prefers-reduced-motion: no-preference)').matches; };
  var isNumbersHash = function () { return /^#numbers(\/|\?|$)/.test(location.hash); };

  /* ---------- number formatting ---------- */
  var DASH = '—';
  var num = function (n) { return typeof n === 'number' && isFinite(n); };
  var f1 = function (n) { return num(n) ? Number(n).toFixed(1).replace(/^-0\.0$/, '0.0').replace('-', '−') : DASH; };
  /*<private>*/var fPub = function (src, n) {
    if (!num(n)) return DASH;
    return src === 'fantasycalc' ? Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 }) : f1(n);
  };
  /*</private>*/var fPts = function (n) { return num(n) ? Number(n).toFixed(2) : DASH; };
  var fInt = function (n) { return num(n) ? Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 }) : DASH; };
  var fFactor = function (n) { return num(n) ? String(Number(n.toPrecision(6))) : DASH; };
  var tenths = function (n) { return Math.round(Number(n) * 10); };
  var trim = function (s) { return s.replace(/(\.\d*?[1-9])0+$/, '$1').replace(/\.0+$/, '.0'); };
  var pct = function (v) { return (v * 100).toFixed(1) + '%'; };
  var label = function (s) { return LE().LABELS[s] || s; };

  /* ---------- settings ---------- */
  var SLOT_CODE = { QB: 'QB', RB: 'RB', WR: 'WR', TE: 'TE', FLEX: 'FLEX', SUPERFLEX: 'SF', BENCH: 'BN' };
  function rosterParam(r) {
    return ['QB', 'RB', 'WR', 'TE', 'FLEX', 'SUPERFLEX', 'BENCH'].map(function (k) { return SLOT_CODE[k] + (r[k] || 0); }).join('.');
  }
  function parseRoster(text) {
    var out = {};
    String(text || '').split('.').forEach(function (part) {
      var m = /^(QB|RB|WR|TE|FLEX|SF|BN)(\d{1,2})$/.exec(part);
      if (!m) return;
      var key = { SF: 'SUPERFLEX', BN: 'BENCH' }[m[1]] || m[1];
      out[key] = Number(m[2]);
    });
    return Object.keys(out).length ? out : null;
  }
  function querySettings(q) {
    var p = new URLSearchParams(q || '');
    var s = {};
    var sc = p.get('scoring');
    if (sc && LE().SCORING_LABEL[sc]) s.scoring = sc;
    var t = Number(p.get('teams'));
    if (Number.isInteger(t) && t >= 2 && t <= 40) s.teams = [8, 10, 12, 14].filter(function (x) { return x >= t; })[0] || 14;   /* a count between sizes rounds up (9 -> 10), below 8 uses 8, above 14 uses 14 (Jeremy, 2026-11-24) */
    var r = parseRoster(p.get('roster'));
    if (r) s.roster = r;
    return Object.keys(s).length ? s : null;
  }
  function settingsQuery(st) {
    return '?scoring=' + st.scoring + '&teams=' + st.teams + '&roster=' + rosterParam(st.roster);
  }
  function settingsLine(st) {
    return st.scoringLabel + ', ' + st.teams + ' teams, roster ' + st.rosterLabel + (st.superflex ? ' (superflex)' : '');
  }
  /* ---------- formulas ---------- */
  /*<private>*/function onProj() { return snap.family === 'projection'; }
  /* What DDF Value averages for him: every chart on the charts basis; on the projections, his own list (learn-engine.js
     projectionParts), where a projection that does not project him counts 0 and a held one is not counted (JEG-2102). */
  function counted(p) {
    return onProj() ? p.parts.filter(function (x) { return x.state === 'value' || x.state === 'zero'; })
      : snap.charts.map(function (s) { return { source: s, value: p.sources[s] ? p.sources[s].adjusted : null }; });
  }
  function shownMean(p) {
    var c = counted(p), t = c.reduce(function (a, x) { return a + tenths(x.value); }, 0);
    return t / (10 * c.length);
  }
  function tiesOut(p) { return f1(shownMean(p)) === f1(p.ddf); }
  function inDdf(p) { var c = counted(p); return c.length > 0 && c.every(function (x) { return num(x.value); }) && snap.basis.isDefault; }
  function formula(p) {
    if (!inDdf(p)) return f1(p.ddf) + ' (' + basisNote(p) + ')';
    var parts = counted(p).map(function (x) { return f1(x.value); });
    var m = trim(shownMean(p).toFixed(3));
    return '(' + parts.join(' + ') + ') ÷ ' + parts.length + ' = ' + m + (tiesOut(p) ? ' → ' + f1(p.ddf) : '; DDF Value ' + f1(p.ddf));
  }
  function basisNote(p) {
    if (!snap.basis.isDefault) return 'built from your value basis, ' + snap.basis.label;
    var have = p.ddfSources.map(label);
    if (!have.length) return 'no source prices this player right now';
    return 'the average of the ' + have.length + ' chart' + (have.length === 1 ? '' : 's') + ' that price this player: ' + have.join(', ');
  }
  /* Which projections do not simply add their number for him, in words: '' when every one does, and on the charts basis. */
  function partsLine(p) {
    if (!onProj()) return '';
    var some = function (test) { return p.parts.filter(test).map(function (x) { return label(x.source); }); };
    var zero = some(function (x) { return x.state === 'zero'; }), one = some(function (x) { return x.state === 'held' && !x.week; });
    var week = some(function (x) { return x.state === 'held' && x.week; }), none = some(function (x) { return x.state === 'none'; });
    /* An earlier week can skip a projection that does not list him, so it says what counts and not why (JEG-2102). */
    if (snap.earlier) return [zero.length ? names(zero) + (zero.length === 1 ? ' counts' : ' each count') + ' as 0 for this player.' : '',
      none.length ? names(none) + (none.length === 1 ? ' is' : ' are') + ' not in the average for this player.' : ''].filter(Boolean).join(' ');
    return [
      zero.length ? names(zero) + (zero.length === 1 ? ' does not project this player, so it counts' : ' do not project this player, so each counts') + ' as 0.' : '',
      one.length ? 'We are holding ' + names(one) + '’s number for this player, so it is not in the average.' : '',
      week.length ? names(week) + (week.length === 1 ? ' is held this week, so it is' : ' are held this week, so they are') + ' not in the average.' : '',
      none.length ? names(none) + (none.length === 1 ? ' has no number we can count for this player, so it is' : ' have no number we can count for this player, so they are') + ' not in the average.' : ''
    ].filter(Boolean).join(' ');
  }
  function names(list) { return list.length < 2 ? list.join('') : list.slice(0, -1).join(', ') + ' and ' + list[list.length - 1]; }
  function numWord(n) { return ['no', 'one', 'two', 'three', 'four'][n] || String(n); }
  function inputWord() { return numWord(snap.inputs.length) + ' projection' + (snap.inputs.length === 1 ? '' : 's'); }
  /* The note under a formula: which projections count as 0 or are held, then the rounding note when it is needed. */
  function formulaNote(p) { return [partsLine(p), inDdf(p) && !tiesOut(p) ? ROUNDING_NOTE : ''].filter(Boolean).join(' '); }
  var ROUNDING_NOTE = 'The adjusted values are shown rounded to one decimal; DDF Value averages the unrounded values.';
  function chartWord() { return snap.charts.length === 4 ? 'four' : String(snap.charts.length); }
  /* "three analyst charts and the live market, FantasyCalc" (R3-OP-07): FantasyCalc is the live market, not a published chart. */
  function chartMix() {
    var an = snap.charts.filter(function (s) { return s !== 'fantasycalc'; }), fc = snap.charts.indexOf('fantasycalc') >= 0;
    var words = ['no', 'one', 'two', 'three'];
    var a = an.length === 3 ? 'three analyst charts' : an.length ? (words[an.length] || an.length) + ' analyst chart' + (an.length > 1 ? 's' : '') + ', ' + an.map(label).join(' and ') + (fc ? ',' : '') : '';
    return [a, fc ? 'the live market, FantasyCalc' : ''].filter(Boolean).join(' and ');
  }
  /*</private>*/function pieText() {
    return fInt(snap.pie) + (num(snap.perTeam) && Number.isInteger(snap.perTeam)
      ? ' = ' + snap.perTeam + ' × ' + snap.settings.teams + ' teams' : '');
  }
  function snapshotLine() {
    var m = snap.meta;
    return [m.week ? DDF.weekLabel(m.week, m.builtAt) : null, m.asOf ? 'as of ' + m.asOf : null, m.build ? 'build ' + m.build : null].filter(Boolean).join(' · ');
  }
  /* Learn shows the model's own DDF Value at the default basis; the reader's overrides and basis apply on the other pages. */
  function overridesLine() {
    var notes = [];
    if (snap.overrides) notes.push('your ' + snap.overrides + ' override' + (snap.overrides === 1 ? ' is' : 's are') + ' not applied here');
    if (snap.readerBasis) notes.push('your value basis (' + snap.readerBasis + ') is not applied here');
    return notes.length ? notes.join('; ') + (/*<private>*/onProj() ? ' (the model’s own value, average of the projections)' : /*</private>*/' (the model’s own value, four-chart average)') : 'no overrides (the model’s own value)';
  }
  function permalink(view, arg) {
    return location.href.split('#')[0] + '#numbers/' + view + (arg !== undefined && arg !== '' ? '/' + arg : '') + settingsQuery(snap.settings);
  }
  function link(view, arg) { return '#numbers/' + view + (arg !== undefined && arg !== '' ? '/' + arg : '') + state.query; }

  /*<private>*//* Razzball dropped him and his last number still counts (JEG-2174): the line gives the date. */
  function projects(x, pts) { return x.lastListed ? ' last projected this player on ' + x.lastListed + ', at ' + pts + ' points a game' : ' projects ' + pts + ' points a game'; }
  function keptNote(lead) { return snap.inputs.indexOf('razzball') >= 0 ? lead + 'Razzball’s last number counts for 3 days after it drops a player' : ''; }
  function llmProjections(p) {
    var inputs = p.parts.map(function (x) {
      var r = p.sources[x.source];
      return label(x.source) + (x.state === 'value' ? projects(x, fPts(r.published)) + ' → adjusted ' + f1(r.adjusted)
        : x.state === 'zero' ? (snap.earlier ? ': counts as 0' : ': does not project this player, counts as 0') : x.state === 'held' ? ': held, not in the average' : ': no number, not in the average');
    }).join('; ');
    return 'DDF Value, ' + p.name + ' (' + p.pos + '), ' + settingsLine(snap.settings) + ', ' + snapshotLine() + '.\n' +
      'Basis: projections, because fewer than two trade charts are publishing.\n' +
      'Inputs: ' + inputs + '.\n' +
      'Rule: DDF Value = mean of the adjusted projections = ' + formula(p) +
      (inDdf(p) && !tiesOut(p) ? ' (the tool averages the unrounded adjusted values)' : '') + '. Overrides and value basis: not applied (the model’s own value).\n' +
      'Adjusted totals per projection = value pie ' + pieText() + '.\n' +
      'Trace: ' + permalink('trace', p.player_key);
  }
  function llmText(p) {
    if (onProj()) return llmProjections(p);
    var inputs = snap.charts.map(function (s) {
      var r = p.sources[s];
      if (!r) return label(s) + ': not priced';
      return label(s) + ' published ' + fPub(s, r.published).replace(/,/g, '') + ' → indexed ' + f1(r.indexed) + ' → adjusted ' + f1(r.adjusted) + (r.estimated ? ' (' + fillWords(r.fillPath) + ')' : '');
    }).join('; ');
    return 'DDF Value, ' + p.name + ' (' + p.pos + '), ' + settingsLine(snap.settings) + ', ' + snapshotLine() + '.\n' +
      'Inputs: ' + inputs + '.\n' +
      'Rule: DDF Value = mean of the ' + chartWord() + ' adjusted trade charts = ' + formula(p) +
      (inDdf(p) && !tiesOut(p) ? ' (the tool averages the unrounded adjusted values)' : '') + '. Overrides and value basis: not applied (the model’s own value).\n' +
      'Indexed = published x one factor per chart: ' + snap.charts.map(function (s) { return label(s) + ' ' + fFactor(snap.sources[s].factor); }).join(', ') + '.\n' +
      'Adjusted totals per chart = value pie ' + pieText() + '.\n' +
      'Trace: ' + permalink('trace', p.player_key);
  }
  function jsonFor(p) {
    var srcMeta = {}, proj = onProj();
    if (proj) snap.inputs.forEach(function (s) {
      var m = snap.sources[s];
      srcMeta[s] = { label: m.label, players_projected: m.listed, adjusted_total: m.totals.adjusted };
    });
    else snap.charts.forEach(function (s) {
      var m = snap.sources[s];
      srcMeta[s] = { label: m.label, players_listed: m.listed, filled_in: m.filledIn, totals: m.totals, index_factor: m.factor };
    });
    return JSON.stringify({
      snapshot: { week: snap.meta.week, as_of: snap.meta.asOf, build: snap.meta.build, settings: snap.settings, overrides: 'not applied (model value)', basis: proj ? 'projections (' + snap.inputs.map(label).join(', ') + ', equal weight), because fewer than two trade charts are publishing' : 'default (four trade charts, equal weight)',
        rule: proj ? 'DDF Value = mean of the adjusted projections' + (snap.earlier ? '' : '; one that does not project the player counts as 0, a held one is left out' + keptNote('; ')) : 'DDF Value = mean of the adjusted trade charts that price the player', value_pie: snap.pie },
      player: { player_key: p.player_key, name: p.name, pos: p.pos, ddf_value: p.ddf, ddf_rank: p.rank, sources: proj ? projectionSources(p) : p.sources },
      sources: srcMeta, permalink: permalink('trace', p.player_key)
    }, null, 2);
  }

  function projectionSources(p) {
    var out = {};
    p.parts.forEach(function (x) {
      var r = p.sources[x.source];
      out[x.source] = { projected_points: r ? r.published : null, last_listed: x.lastListed, adjusted: r ? r.adjusted : null, counted_as: x.value,
        status: { value: 'averaged', zero: snap.earlier ? 'counts as 0' : 'does not project this player, counts as 0', held: 'held, not averaged', none: 'not averaged' }[x.state] };
    });
    return out;
  }

  /*</private>*//* ---------- tabs ---------- */
  function setArea(area) {
    var numbers = area === 'numbers';
    $('panel-writing').hidden = numbers;
    $('panel-numbers').hidden = !numbers;
    setTabs($('learn-area-tabs'), numbers ? 'tab-numbers' : 'tab-writing');
  }
  function setTabs(list, activeId) {
    Array.prototype.forEach.call(list.querySelectorAll('[role=tab]'), function (t) {
      var on = t.id === activeId;
      t.setAttribute('aria-selected', String(on));
      t.tabIndex = on ? 0 : -1;
    });
  }
  function wireTabKeys(list) {
    list.addEventListener('keydown', function (e) {
      var tabs = Array.prototype.slice.call(list.querySelectorAll('[role=tab]'));
      var i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      var j = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : null;
      if (j === null) return;
      e.preventDefault();
      j = (j + tabs.length) % tabs.length;
      tabs[j].focus();
      tabs[j].click();
    });
  }

  /* ---------- player pickers ---------- */
  function fillPickers() {
    $('nx-players').innerHTML = snap.players.map(function (p) { return '<option data-key="' + p.player_key + '" value="' + esc(p.name) + '">' + esc(p.pos + ' · ' + f1(p.ddf)) + '</option>'; }).join('');
  }
  function wirePicker(input, view) {
    var status = $(input.id + '-hint');
    var tryPick = function (final) {
      if (!snap) return;
      var p = byName[input.value.trim().toLowerCase()];
      if (p) { status.textContent = ''; if (p.player_key !== state.player || state.view !== view) location.hash = link(view, p.player_key); return; }
      if (final && input.value.trim()) {
        var q = input.value.trim().toLowerCase();
        var hits = snap.players.filter(function (x) { return x.name.toLowerCase().indexOf(q) >= 0; });
        if (hits.length === 1) { input.value = hits[0].name; tryPick(false); return; }
        status.textContent = hits.length ? hits.length + ' players match. Pick one from the list.' : 'No player by that name has a DDF Value at these settings.';
      }
    };
    input.addEventListener('input', function () { tryPick(false); });
    input.addEventListener('change', function () { tryPick(true); });
    input.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); tryPick(true); } });
  }
  function quickPicks(el, view) {
    el.innerHTML = snap.players.slice(0, QUICK).map(function (p) {
      return '<a class="nx-chip" href="' + link(view, p.player_key) + '"' + (p.player_key === state.player ? ' aria-current="true"' : '') + '>' + esc(p.name) + '</a>';
    }).join('');
  }
  /*<private>*/function estTag(r) { return r && r.estimated ? ' <span class="nx-est" title="' + esc(fillWords(r.fillPath).replace(/^f/, 'F')) + '">est.</span>' : ''; }

  /* ---------- (a) Value pie: one player ---------- */
  function renderPie(p, animate) {
    var proj = onProj(), one = proj ? 'projection' : 'chart', STATE = { held: 'held', none: 'not counted' };
    var parts = proj ? p.parts.map(function (x) { return { s: x.source, v: x.value, state: x.state }; })
      : snap.charts.map(function (s) { return { s: s, v: p.sources[s] ? p.sources[s].adjusted : null }; });
    var sum = parts.reduce(function (a, g) { return a + (num(g.v) ? g.v : 0); }, 0);
    var R = 70, C = 2 * Math.PI * R, start = 0, GAP = 1.5;
    var segs = parts.map(function (g, i) {
      var share = num(g.v) && sum > 0 ? g.v / sum : 0;
      var len = share * C;
      var seg = { s: g.s, i: i, share: share, len: Math.max(len - GAP, 0.1), off: -start, v: g.v, state: g.state };
      start += len;
      return seg;
    });
    var n = counted(p).length;
    $('pie-title').textContent = 'What makes up ' + p.name + '’s ' + f1(p.ddf);
    $('pie-chart').innerHTML = '<svg viewBox="0 0 200 200" class="nx-donut" role="img" aria-labelledby="pie-svg-title pie-svg-desc">' +
      '<title id="pie-svg-title">Each ' + one + '’s share of ' + esc(p.name) + '’s DDF Value</title>' +
      '<desc id="pie-svg-desc">' + esc(segs.map(function (g) { return label(g.s) + ' ' + (num(g.v) ? trim((tenths(g.v) / (10 * n)).toFixed(3)) : STATE[g.state] || 'not priced') + (STATE[g.state] ? '' : ' (' + pct(g.share) + ')'); }).join(', ')) + '. Total ' + f1(p.ddf) + '.</desc>' +
      '<g transform="rotate(-90 100 100)">' + segs.filter(function (g) { return g.share > 0; }).map(function (g) {
        return '<circle cx="100" cy="100" r="' + R + '" fill="none" stroke="' + COLORS[g.i % COLORS.length] + '" stroke-width="36" data-len="' + g.len.toFixed(2) + '"' +
          ' stroke-dasharray="' + (animate ? '0 ' + C.toFixed(2) : g.len.toFixed(2) + ' ' + C.toFixed(2)) + '" stroke-dashoffset="' + g.off.toFixed(2) + '"></circle>';
      }).join('') + '</g>' +
      '<text x="100" y="98" text-anchor="middle" class="nx-donut-val">' + f1(p.ddf) + '</text>' +
      '<text x="100" y="120" text-anchor="middle" class="nx-donut-cap">DDF Value</text></svg>';
    var tSum = parts.reduce(function (a, g) { return a + (num(g.v) ? tenths(g.v) : 0); }, 0);
    $('pie-table').innerHTML = '<caption class="nx-sr">' + esc(p.name) + ': each ' + one + '’s contribution to DDF Value</caption>' +
      '<thead><tr><th scope="col">' + (proj ? 'Projection' : 'Chart') + '</th><th scope="col">Adjusted</th><th scope="col">÷ ' + n + ' = contribution</th><th scope="col">Share</th></tr></thead><tbody>' +
      segs.map(function (g) {
        var r = p.sources[g.s];
        return '<tr data-src="' + g.s + '"><th scope="row"><span class="nx-sw" style="background:' + COLORS[g.i % COLORS.length] + '"></span>' + esc(label(g.s)) + estTag(r) + '</th><td class="nx-n">' + (STATE[g.state] || f1(g.v)) + '</td><td class="nx-n">' + (num(g.v) ? trim((tenths(g.v) / (10 * n)).toFixed(3)) : DASH) + '</td><td class="nx-n">' + (STATE[g.state] ? DASH : pct(g.share)) + '</td></tr>';
      }).join('') +
      '</tbody><tfoot><tr><th scope="row">Sum, then ÷ ' + n + ' = DDF Value</th><td class="nx-n">' + trim((tSum / 10).toFixed(1)) + '</td><td class="nx-n">' + (inDdf(p) ? trim(shownMean(p).toFixed(3)) : f1(p.ddf)) + '</td><td class="nx-n">' + (proj && !(sum > 0) ? DASH : '100%') + '</td></tr></tfoot>';
    $('pie-formula').textContent = 'DDF Value = ' + formula(p);
    var note = formulaNote(p);
    $('pie-round').textContent = note;
    $('pie-round').hidden = !note;
    $('pie-trace').href = link('trace', p.player_key);
    $('pie-dd').textContent = p.name + ' is #' + p.rank + ' by DDF Value at these settings.';
    if (animate) requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        Array.prototype.forEach.call($('pie-chart').querySelectorAll('circle'), function (c, i) {
          c.style.transition = 'stroke-dasharray .7s cubic-bezier(.2,.7,.2,1) ' + (i * 0.12) + 's';
          c.setAttribute('stroke-dasharray', c.getAttribute('data-len') + ' ' + C.toFixed(2));
        });
      });
    });
  }

  /* ---------- (a2) Health check: does every source add up to the value pie? ---------- */
  var STATUS = { pass: 'Pass', flag: 'Look', info: 'Info' };
  var CHECK_NAME = { reconcile: 'Indexed values vs DDF Value', starters: 'Totals of players labelled starter', bench: 'Totals of players labelled bench' };
  function checkReason(c) {
    return String(c.reason || '').replace(/Player values add up/g, 'Values add up').replace(/Rescaled/g, 'Indexed');
  }
  function renderHealth() {
    var data = LE().health(snap);
    var host = $('hc-body');
    if (!data) { host.innerHTML = '<p class="nx-hint">The checks could not be computed.</p>'; return; }
    var flagged = data.checks.filter(function (c) { return c.status === 'flag'; }).length;
    $('hc-sum').textContent = flagged ? flagged + ' of ' + data.checks.length + ' checks need a look.' : 'All ' + data.checks.length + ' checks pass or are for information.';
    var rows = data.rows;
    var src = function (r) { return esc(label(r.src)); };
    var POS = ['QB', 'RB', 'WR', 'TE'];
    var totalsFlag = (data.checks.filter(function (c) { return c.id === 'totals'; })[0] || {}).sources || [];
    var html = '<ul class="nx-checks">' + data.checks.map(function (c) {
      return '<li class="nx-check is-' + esc(c.status) + '"><span class="nx-pill">' + (STATUS[c.status] || esc(c.status)) + '</span><b>' + esc(CHECK_NAME[c.id] || c.name) + '</b><span>' + esc(checkReason(c)) + '</span></li>';
    }).join('') + '</ul>';
    html += '<p class="nx-hint" id="hc-spread">Spread = (highest − lowest) ÷ the middle source: how far apart the sources are, as a share of the middle one.</p>';
    /* JEG-1393 (R1-CX-03, R1-OP-09): the total counts every priced player's adjusted value. The role columns split it by
       the label each source gives the player; a player labelled waiver can still carry a small averaged value, so that
       remainder has its own column and the three add up to the total. */
    var roleHead = '<th scope="col">Players labelled starter</th><th scope="col">Players labelled bench</th><th scope="col">Players labelled waiver</th><th scope="col">Total, every player</th>';
    html += '<h3 class="nx-h3">Do sources agree on total value?</h3><p class="nx-hint">Each row is a source. Each player is counted under the role that source gives them (starter, bench or waiver), and the three columns add up to the total. The total is every player’s adjusted value and equals the value pie (' + f1(data.pie) + ') by construction. Starter totals should be similar across sources; bench totals differ because sources price bench players differently.</p>' +
      '<div class="nx-scroll" tabindex="0" role="region" aria-label="Totals by source"><table class="nx-table nx-hc"><thead><tr><th scope="col">Source</th>' + roleHead + '<th scope="col">Per roster slot</th></tr></thead><tbody>' +
      rows.map(function (r) {
        var off = totalsFlag.indexOf(r.src) >= 0 || Math.abs(r.totalAdjusted - data.pie) > 0.5;
        return '<tr data-src="' + esc(r.src) + '"><th scope="row">' + src(r) + '</th><td class="nx-n">' + f1(r.starterTotal) + '</td><td class="nx-n">' + f1(r.benchTotal) + '</td><td class="nx-n">' + f1(r.waiverTotal) + '</td><td class="nx-n' + (off ? ' nx-off' : '') + '">' + f1(r.totalAdjusted) + '</td><td class="nx-n">' + (num(r.perRosterable) ? r.perRosterable.toFixed(2) : DASH) + '</td></tr>';
      }).join('') + '</tbody></table></div>';
    html += '<details class="nx-details"><summary>Do sources agree by position?</summary><p class="nx-hint">Within each position, the values of players labelled starter should agree within 24%. QB is shown for reference and never flagged. The budget is the position’s share of the value pie; the total, every player at the position, equals it.</p>' +
      POS.map(function (pos, pi) {
        return '<h4 class="nx-h4">' + pos + '</h4><div class="nx-scroll" tabindex="0" role="region" aria-label="' + pos + ' by source"><table class="nx-table nx-hc"><thead><tr><th scope="col">Source</th>' + roleHead + '<th scope="col">Budget</th></tr></thead><tbody>' +
          rows.map(function (r) {
            var d = r.positions[pi];
            return '<tr><th scope="row">' + src(r) + '</th><td class="nx-n">' + f1(d.starterAdj) + '</td><td class="nx-n">' + f1(d.benchAdj) + '</td><td class="nx-n">' + f1(d.waiverAdj) + '</td><td class="nx-n">' + f1(d.posAdj) + '</td><td class="nx-n">' + f1(d.budget) + '</td></tr>';
          }).join('') + '</tbody></table></div>';
      }).join('') + '</details>';
    html += '<details class="nx-details"><summary>Are any players filled in?</summary><p class="nx-hint">A filled-in player is one the source did not list, so the engine ' + esc(FILL_RULE.replace(/^filled in/, 'filled them in')) + '.' + esc(fillCurveNote(rows)) + ' Each cell is filled-in players out of the rostered slots at that position; over 75% needs a look.</p>' +
      '<div class="nx-scroll" tabindex="0" role="region" aria-label="Filled-in players by source"><table class="nx-table nx-hc"><thead><tr><th scope="col">Source</th>' + POS.map(function (p) { return '<th scope="col">' + p + '</th>'; }).join('') + '<th scope="col">All</th></tr></thead><tbody>' +
      rows.map(function (r) {
        return '<tr><th scope="row">' + src(r) + '</th>' + r.positions.map(function (d) {
          return '<td class="nx-n' + (d.estShare > 0.75 ? ' nx-off' : '') + '">' + d.nEstimated + ' of ' + d.rostered + '</td>';
        }).join('') + '<td class="nx-n">' + r.totalEstimated + ' of ' + r.totalRostered + '</td></tr>';
      }).join('') + '</tbody></table></div></details>';
    host.innerHTML = html;
  }

  /* ---------- (b) Source build-up ---------- */
  function curveSvg(model) {
    var stages = model.family === 'chart' ? ['indexed', 'adjusted'] : ['adjusted'];
    var pts = model.rows.slice(0, Math.max(state.limit, PAGE));
    var max = 0;
    stages.forEach(function (st) { pts.forEach(function (r) { if (num(r[st]) && r[st] > max) max = r[st]; }); });
    if (!pts.length || !max) return '';
    var W = 640, H = 180, L = 34, B = 22, n = pts.length;
    var x = function (i) { return L + (n === 1 ? 0 : i * (W - L - 6) / (n - 1)); };
    var y = function (v) { return 6 + (H - B - 6) * (1 - v / max); };
    var line = function (st) {
      var d = pts.map(function (r, i) { return num(r[st]) ? (x(i).toFixed(1) + ',' + y(r[st]).toFixed(1)) : null; }).filter(Boolean).join(' ');
      return '<polyline points="' + d + '" fill="none" stroke="' + (st === 'adjusted' ? '#0f5139' : '#8fb9a3') + '" stroke-width="2"' + (st === 'indexed' ? ' stroke-dasharray="5 4"' : '') + '></polyline>';
    };
    return '<svg class="nx-curve" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(model.label + ': ' + stages.join(' and ') + ' value by the source’s own rank, top ' + n) + '">' +
      '<line x1="' + L + '" y1="' + (H - B) + '" x2="' + W + '" y2="' + (H - B) + '" stroke="#c9d1cb"></line>' +
      '<text x="' + (L - 6) + '" y="12" text-anchor="end" class="nx-ax">' + Math.round(max) + '</text><text x="' + (L - 6) + '" y="' + (H - B) + '" text-anchor="end" class="nx-ax">0</text>' +
      '<text x="' + L + '" y="' + (H - 6) + '" class="nx-ax">rank 1</text><text x="' + W + '" y="' + (H - 6) + '" text-anchor="end" class="nx-ax">rank ' + n + '</text>' +
      stages.map(line).join('') + '</svg>' +
      '<p class="nx-legend-line">' + (stages.length > 1 ? '<span><i class="nx-key nx-key-dash"></i>Indexed</span>' : '') + '<span><i class="nx-key"></i>Adjusted</span></p>';
  }
  function renderBuildUp() {
    var src = state.source, pos = state.position;
    var model = LE().buildUp(snap, src, pos);
    Array.prototype.forEach.call($('bu-sources').querySelectorAll('a'), function (a) {
      if (a.getAttribute('data-src') === src) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
      a.href = link('build-up', a.getAttribute('data-src') + (pos !== 'ALL' ? '/' + pos : ''));
    });
    Array.prototype.forEach.call($('bu-positions').querySelectorAll('a'), function (a) {
      var p = a.getAttribute('data-pos');
      if (p === pos) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
      a.href = link('build-up', src + (p !== 'ALL' ? '/' + p : ''));
    });
    var name = label(src);
    $('bu-title').textContent = 'Source build-up: ' + name + (pos !== 'ALL' ? ', ' + pos : '');
    var url = LE().sourceUrl(src, pos);
    $('bu-link').innerHTML = url ? '<a class="nx-link" href="' + esc(url) + '" target="_blank" rel="noopener">Open ' + esc(name) + '’s own page (new tab)</a>' : '';
    if (!model || !model.hasData) {
      $('bu-explain').innerHTML = '';
      $('bu-curve').innerHTML = '';
      $('bu-worked').innerHTML = '';
      $('bu-table').innerHTML = '';
      $('bu-meta').textContent = name + ' has no values at these settings this week' + (model && model.status ? ' (' + (/^held:/.test(model.status) ? 'held: ' + holdWords(model.status) : model.status) + ')' : '') + '.';
      $('bu-more').hidden = true;
      return;
    }
    var chart = model.family === 'chart';
    var ex = model.rows[0];
    var exP = byKey[ex.key];
    var srcMeta = snap.sources[src];
    var explain = chart
      ? '<li><b>Published</b><span>The source’s own units. ' + esc(name) + ' lists ' + esc(ex.name) + ' at ' + fPub(src, ex.published) + '.</span></li>' +
        '<li><b>Indexed</b><span>Put on one scale: published × one factor for the chart, so the chart lines up with DDF Value. ' + factorText(src) + ' ' + fPub(src, ex.published) + ' × ' + fFactor(srcMeta && srcMeta.factor) + ' = ' + f1(ex.indexed) + '.</span></li>'
      : '<li><b>Projected points</b><span>' + esc(name) + ' projects ' + esc(ex.name) + ' at ' + fPts(ex.published) + ' points a game. A projection is not indexed to another chart.</span></li>';
    explain += '<li><b>Adjusted</b><span>For your league settings: the ' + (chart ? 'published value' : 'projection') + ' minus the waiver line at the player’s position, turned into a start-worthy part and a fill-in part (each scaled by availability and the player’s chance of starting or filling in, so together they are the player’s expected lineup share of it, not all of it), each paid at its group’s rate so the source’s total is the league’s value pie (' + esc(pieText()) + '). ' +
      (chart ? 'The waiver and starter lines and the parts are in the chart’s published units, so the step starts from the published value: ' + fPub(src, ex.published) + ' → ' : '') + f1(ex.adjusted) + '.' + (chart ? ' Starting from the indexed value (' + f1(ex.indexed) + ') with every line on that scale gives the same result: adjusted values do not depend on a chart’s scale, so indexing changes no DDF number.' : '') + ' The worked example below shows each step for one player.</span></li>';
    var exF = exP ? ' ' + esc(ex.name) + ': ' + esc(formula(exP)) + '.' + (partsLine(exP) ? ' ' + esc(partsLine(exP)) : '') : '';
    explain += onProj()
      ? (chart ? '<li><b>DDF Value</b><span>Trade charts are not in DDF Value right now, because too few are still publishing. It is the average of the ' + inputWord() + ' (' + esc(names(snap.inputs.map(label))) + ') instead.' + exF + '</span></li>'
        : snap.inputs.indexOf(src) >= 0 ? '<li><b>DDF Value</b><span>The average of the ' + inputWord() + ', each at its adjusted value.' + exF + '</span></li>'
        : '<li><b>DDF Value</b><span>' + esc(name) + ' is not in DDF Value right now. It is the average of the ' + inputWord() + ' (' + esc(names(snap.inputs.map(label))) + ').' + exF + '</span></li>')
      : chart
      ? '<li><b>DDF Value</b><span>The average of the ' + chartWord() + ' charts’ adjusted values. ' + (exP ? esc(ex.name) + ': ' + esc(formula(exP)) + '.' : '') + '</span></li>'
      : '<li><b>DDF Value</b><span>Projections are an alternate view: they are not in DDF Value, which averages the ' + chartWord() + ' trade charts.</span></li>';
    $('bu-explain').innerHTML = explain;
    $('bu-curve').innerHTML = curveSvg(model);
    renderWorked(model);
    var rows = model.rows.slice(0, state.limit);
    /* On the projections basis the comparison column is the other sources of the same kind, and goes when there are none. */
    var others = (onProj() && !chart ? snap.inputs : snap.charts).filter(function (s) { return s !== src; });
    var hasOthers = onProj() ? others.length > 0 : chart, otherWord = chart ? 'charts' : 'projections';
    var head = '<tr><th scope="col">#</th><th scope="col">Player</th><th scope="col">Pos</th><th scope="col">Role</th>' +
      (chart ? '<th scope="col">Published</th><th scope="col">Indexed</th>' : '<th scope="col">Projected points / game</th>') +
      '<th scope="col">Adjusted</th>' + (hasOthers ? '<th scope="col"><span class="nx-th2">Other ' + otherWord + ', adjusted</span><span class="nx-th3">' + esc(others.map(label).join(' · ')) + '</span></th>' : '') + '<th scope="col">DDF Value</th></tr>' +
      '<tr class="nx-explain-row"><td></td><td>What each column is</td><td></td><td></td>' + (chart ? '<td>' + esc(name) + '’s own units</td><td>On one scale</td>' : '<td>' + esc(name) + '’s projection</td>') +
      '<td>For your league</td>' + (hasOthers ? '<td>The other ' + otherWord + '</td>' : '') + '<td>Average of ' + (onProj() ? 'the ' + inputWord() : chartWord()) + '</td></tr>';
    var ROLE = { starter: 'Starter', bench: 'Bench', waiver: 'Waiver' };
    var body = rows.map(function (r) {
      var p = byKey[r.key];
      var oth = p ? others.map(function (s) { return partWord(p, s) || (p.sources[s] ? f1(p.sources[s].adjusted) : DASH); }).join(' · ') : DASH;
      return '<tr data-key="' + esc(r.key) + '"><td class="nx-n nx-muted">' + r.rank + '</td><th scope="row">' + esc(r.name) + (r.estimated ? estTag(p && p.sources[src] && p.sources[src].estimated ? p.sources[src] : { estimated: true }) : '') + '</th><td>' + esc(r.pos) + '</td><td>' + esc(ROLE[r.role] || r.role || DASH) + '</td>' +
        (chart ? '<td class="nx-n">' + fPub(src, r.published) + '</td><td class="nx-n">' + f1(r.indexed) + '</td>' : '<td class="nx-n">' + fPts(r.published) + '</td>') +
        '<td class="nx-n nx-strong">' + f1(r.adjusted) + '</td>' + (hasOthers ? '<td class="nx-n nx-muted">' + oth + '</td>' : '') +
        '<td class="nx-n nx-ddf">' + (p ? '<a href="' + link('trace', p.player_key) + '" aria-label="Trace ' + esc(r.name) + '’s DDF Value ' + f1(p.ddf) + '">' + f1(p.ddf) + '</a>' : DASH) + '</td></tr>';
    }).join('');
    $('bu-table').innerHTML = '<caption class="nx-sr">' + esc(name) + ' build-up, ' + esc(settingsLine(snap.settings)) + '</caption><thead>' + head + '</thead><tbody>' + body + '</tbody>' +
      '<tfoot><tr><td></td><th scope="row">Totals, all ' + model.shown + ' players</th><td></td><td></td>' +
      (chart ? '<td class="nx-n">' + fPub(src, sumListed(model)) + '</td><td class="nx-n">' + f1(model.totals.indexed) + '</td>' : '<td></td>') +
      '<td class="nx-n">' + f1(model.totals.adjusted) + '</td>' + (hasOthers ? '<td></td>' : '') + '<td></td></tr></tfoot>';
    $('bu-meta').textContent = (pos === 'ALL' ? 'Adjusted total = the value pie, ' + fInt(snap.pie) + '. ' : '') +
      model.shown + ' players, ' + model.estimatedCount + ' ' + fillCount(src, pos, model.estimatedCount) + ', marked est. Showing ' + rows.length + ' of ' + model.shown + ' in ' + name + '’s order.' + (chart ? ' The published total counts only the players ' + name + ' lists. The indexed total also counts the filled-in players, so dividing it by the published total does not give the factor: ' + factorText(src) : '') + ' A dash means the engine has no value there; it is never zero.' +
      (model.status ? statusNote(model.status, chart) : '');
    var more = $('bu-more');
    more.hidden = model.shown <= state.limit;
    more.textContent = 'Show ' + Math.min(PAGE, model.shown - state.limit) + ' more';
  }
  /* A projection's cell for a player it has no number for: what DDF Value does about it. */
  function partWord(p, s) {
    var x = p.parts ? p.parts.filter(function (y) { return y.source === s; })[0] : null;
    return !x ? '' : x.state === 'zero' ? '0.0' : x.state === 'held' ? 'held' : x.state === 'none' ? 'not counted' : '';
  }
  /* The worked path from a source's own number to its adjusted value, one player, from the engine's own readouts
     (DDFLearnEngine.worked: getInspection's per-player parts and the source's rates). For a projection it starts at
     projected points; for a trade chart (JEG-1393, R1-CX-07 / R1-OP-07) at the published value, in the chart's own units. */
  /* Enough decimals that the printed equation reproduces the result (R1-CX-08); a positive part is never shown as 0. */
  function fPart(n) {
    if (!num(n)) return DASH;
    var t = Number(n).toFixed(4);
    if (n > 0 && Number(t) === 0) return 'under 0.0001';
    return t.replace('-', '−');
  }
  function fRate(n) { return num(n) ? Number(n).toPrecision(5) : DASH; }
  function workedEquation(w) {
    if (!w || !num(w.adjusted)) return DASH;
    if (![w.starterPart, w.starterRate, w.fillInPart, w.fillInRate].every(num)) return f1(w.adjusted);
    return fPart(w.starterPart) + ' × ' + fRate(w.starterRate) + ' + ' + fPart(w.fillInPart) + ' × ' + fRate(w.fillInRate) + ' ≈ ' + w.adjusted.toFixed(3) + ' → ' + f1(w.adjusted);
  }
  /* R2-OP-03 / R2-CX-02: each part and rate as its formula with this player's numbers. The engine runs every league
     allocation the seat counts can produce and restates each part at the averaged rate, so these single-formula
     figures come out close to, not equal to, the parts it shows. */
  function fProb(n) { return !num(n) ? DASH : n >= 0.1 ? n.toFixed(4) : String(Number(n.toPrecision(3))); }
  function fGroup(src, n) { return !num(n) ? DASH : src === 'fantasycalc' || n >= 1000 ? fInt(n) : n.toFixed(2); }
  function fApprox(n) { return Math.abs(n) >= 100 ? n.toPrecision(4) : n.toFixed(2); }
  function workedFormulas(w, src, units) {
    var out = {};
    if ([w.availability, w.aboveWaivers, w.startWorthy].every(num)) {
      out.starterPart = fProb(w.availability) + ' × ' + units(w.aboveWaivers) + ' × ' + fProb(w.startWorthy) + ' ≈ ' + fApprox(w.availability * w.aboveWaivers * w.startWorthy);
    }
    if ([w.availability, w.aboveWaivers, w.fillInChance].every(num)) {
      out.fillInPart = fProb(w.availability) + ' × ' + units(w.aboveWaivers) + ' × ' + fProb(w.fillInChance) + ' ≈ ' + fApprox(w.availability * w.aboveWaivers * w.fillInChance);
    }
    var rate = function (budget, weight, total, moved) {
      if (moved) return 'a budget moved between the position’s starter and fill-in groups at these settings; see Full value logic';
      if (![budget, weight, total].every(num) || total <= 0) return null;
      return '(' + fInt(w.pie) + ' × ' + (weight * 100).toFixed(2) + '% = ' + f1(budget) + ') ÷ ' + fGroup(src, total) + ' ≈ ' + fRate(budget / total);
    };
    out.starterRate = rate(w.starterBudget, w.starterWeight, w.starterGroupTotal, w.starterMoved);
    out.fillInRate = rate(w.fillInBudget, w.fillInWeight, w.fillInGroupTotal, w.fillInMoved);
    if (num(w.aboveWaivers) && num(w.vorpFactor)) out.pieVaw = units(w.aboveWaivers) + ' × ' + fFactor(w.vorpFactor) + ' ≈ ' + f1(w.aboveWaivers * w.vorpFactor);
    /* R4-OP-09: what the value-pie factor is, with its own division. */
    if (num(w.vorpFactor) && num(w.surplusTotal) && w.surplusTotal > 0 && num(w.pie)) {
      var ratio = w.pie / w.surplusTotal;
      var total = src === 'fantasycalc' ? fInt(w.surplusTotal) : Number(w.surplusTotal.toFixed(2)).toLocaleString('en-US', { minimumFractionDigits: 2 });
      out.pieFactor = 'Value-pie factor = value pie ÷ this source’s total value above the waiver line over its work list (' + fInt(w.pie) + ' ÷ ' + total + ' ≈ ' + fFactor(ratio) + ')' +
        (fFactor(ratio) !== fFactor(w.vorpFactor) ? '; the engine averages each allocation’s own factor over the ' + w.allocations + ' league allocations, which gives ' + fFactor(w.vorpFactor) : '') + '. It is not the Indexed factor';
    }
    /* R4-OP-04: the spread and the chance above the starter line, with its numbers. */
    if (num(w.sigmaRel) && num(w.published) && num(w.sigma)) {
      out.sigma = w.sigmaRel.toFixed(4) + ' × ' + units(w.published) + ' = ' + units(w.sigmaRel * w.published) +
        (w.sigmaFloor > 0 ? '; σ is never under the floor of ' + units(w.sigmaFloor) + (w.sigma > w.sigmaRel * w.published + 1e-9 ? ', so σ = ' + units(w.sigma) : '') : '');
    }
    if (num(w.sigma) && w.sigma > 0 && num(w.starterLine) && num(w.published)) {
      var z = (w.starterLine - w.published) / w.sigma;
      out.chance = '1 − Φ((' + units(w.starterLine) + ' − ' + units(w.published) + ') ÷ ' + units(w.sigma) + ') = 1 − Φ(' + z.toFixed(3).replace('-', '−') + ')' + (num(w.startWorthy) ? ' ≈ ' + (w.startWorthy * 100).toFixed(1) + '%' + (w.allocations > 1 ? ' (the engine’s chance, averaged over the ' + w.allocations + ' league allocations like the lines)' : '') : '');
    }
    return out;
  }
  /* R5-OP-02: where availability, the starter line, the spread rate and the DDF weights come from, with the engine's
     own inputs at the reader's setting (Full value logic is fixed at its own setting). Each line says so when its
     arithmetic does not give the engine's figure. */
  var pct2 = function (v) { return (v * 100).toFixed(2) + '%'; };
  var withNums = function (sym, nums) { return sym + (nums ? ': ' + nums : ''); };
  var andThen = function (s) { return s ? s + '. ' : ''; };
  function availText(w, pos) {
    if (![w.byeShare, w.missRate, w.availability].every(num)) return '';
    var a = (1 - w.byeShare) * (1 - w.missRate);
    return '(1 − bye share ' + pct2(w.byeShare) + ') × (1 − ' + pos + ' missed-game rate ' + pct2(w.missRate) + ') = ' +
      (1 - w.byeShare).toFixed(4) + ' × ' + (1 - w.missRate).toFixed(4) + ' = ' + pct(a) +
      (Math.abs(a - w.availability) > 1e-9 ? '; the engine’s availability is ' + pct(w.availability) : '');
  }
  function lineText(w, pos, plain) {
    var L = w.starterLineParts;
    if (!L || !num(w.starterLine) || !L.groups.length) return '';
    var who = function (pt, rank) { var p = byKey[pt.key]; return pos + rank + ' ' + (p ? p.name + ' ' : '') + plain(pt.value); };
    var one = function (g) {
      if (!g.last) return 'fewer than ' + g.starters + ' players listed, so the waiver line, ' + plain(L.waiver);
      var t = g.next ? '(' + who(g.last, g.starters) + ' + ' + who(g.next, g.starters + 1) + ') ÷ 2 = ' + plain(g.mid) : who(g.last, g.starters) + ', the last player listed';
      return t + (g.floored ? ', under the waiver line, so ' + plain(g.line) : '');
    };
    /* JEG-1727: when the weighted sum agrees with the engine's line, state the engine's figure (the row's own value):
       summation order can leave the sum one ulp under a 2 dp tie (0.32499999999999996 for eight reads of 0.325) and
       print a different figure from the row and from every read it averages. */
    var ok = Math.abs(L.line - w.starterLine) <= 1e-6 * Math.max(1, Math.abs(w.starterLine));
    var body = L.groups.length === 1 ? one(L.groups[0]) + ' (' + L.groups[0].starters + ' ' + pos + ' starters)'
      : L.groups.map(function (g) { return pct(g.share) + ' of the league allocations have ' + g.starters + ' ' + pos + ' starters: ' + one(g); }).join('; ') +
        '; weighted by those shares, ' + plain(ok ? w.starterLine : L.line);
    return body + (ok ? '' : '; the engine’s line is ' + plain(w.starterLine));
  }
  /* R6-OP-01: the waiver line's derivation, read from each league allocation's own list (learn-engine.js
     waiverLineParts). Says so when the weighted reads do not give the engine's line. */
  var WAIVER_RULE = { chart: 'the value of the first player past the league’s rostered count on this chart’s list', projection: 'the mean of the 7 players around the first seat past the league’s rostered count on this projection’s list' };
  function waiverText(w, pos, plain) {
    var L = w.waiverLineParts;
    if (!L || !L.reads.length) return '';
    var proj = L.family === 'projection';
    var one = function (x) {
      if (x.short) return 'the list ends before seat ' + (x.rostered + 1) + ', so the last player listed, ' + pos + x.listed + ' ' + nameOf(x.key) + plain(x.value);
      if (proj) return pos + x.lo + '–' + pos + x.hi + ', mean ' + plain(x.waiver);
      return pos + (x.rostered + 1) + ' ' + nameOf(x.key) + (x.estimated ? '(est.) ' : '') + plain(x.value);
    };
    /* JEG-1727: as lineText, the agreeing weighted line is stated as the engine's figure, so a 2 dp tie cannot print
       0.32 under reads and a row of 0.33. */
    var ok = Math.abs(L.line - w.waiver) <= 1e-6 * Math.max(1, Math.abs(w.waiver));
    var h = L.heavy, many = L.reads.length > 1;
    var body = one(h) + (many ? ' at the heaviest allocation (' + h.rostered + ' ' + pos + 's rostered)' : ' (' + h.rostered + ' ' + pos + 's rostered)');
    if (many) {
      var ns = L.reads.map(function (x) { return x.rostered; });
      var lo = Math.min.apply(null, ns), hi = Math.max.apply(null, ns);
      var seats = lo === hi ? pos + (lo + 1) : proj ? 'bands around ' + pos + (lo + 1) + ' to ' + pos + (hi + 1) : pos + (lo + 1) + ' to ' + pos + (hi + 1);
      var keys = L.reads.map(function (x) { return x.key; });
      var same = !proj && keys.every(function (k) { return k && k === keys[0]; });
      body += '; weighted over the ' + L.reads.length + ' league allocations (' + (lo === hi ? lo : lo + ' to ' + hi) + ' rostered, read at ' + seats +
        (same && lo !== hi ? ', the same player in each allocation’s own list' : '') + ') = ' + plain(ok ? w.waiver : L.line);
    }
    return body + (ok ? '' : '; the engine’s line is ' + plain(w.waiver));
  }
  function nameOf(key) { var p = byKey[key]; return p ? p.name + ' ' : ''; }
  /* R6-OP-07: above the waiver line is published − waiver line only when the allocations agree; the engine's figure is
     value above waivers on the value pie ÷ the averaged value-pie factor (value-model.js vpBlendSourcePlayers). */
  function aboveText(w, plain) {
    if (![w.published, w.waiver, w.aboveWaivers].every(num)) return '';
    var diff = w.published - w.waiver, floored = Math.max(0, diff);
    /* R8-CX-01: v = max(0, published − waiver line); a value at or below the line is 0, not a negative surplus. */
    var sub = diff < 0
      ? 'max(0, ' + plain(w.published) + ' − ' + plain(w.waiver) + ') = max(0, ' + plain(diff) + ') = ' + plain(0)
      : plain(w.published) + ' − ' + plain(w.waiver) + ' = ' + plain(diff);
    if (plain(floored) === plain(w.aboveWaivers) || !num(w.aboveWaiversPie) || !num(w.vorpFactor)) return sub;
    return 'here the engine’s figure is value above waivers on the value pie ' + w.aboveWaiversPie.toFixed(3) + ' ÷ the averaged value-pie factor ' + fFactor(w.vorpFactor) + ' = ' + plain(w.aboveWaivers) +
      '; it differs from ' + sub + ' because each of the ' + w.allocations + ' league allocations has its own waiver line and value-pie factor';
  }
  function spreadText(w, pos) {
    if (!num(w.sigmaRel)) return '';
    var c = w.chartSpread;
    if (w.family !== 'chart') {
      return pos + ' projection spread rate ' + w.sigmaRel.toFixed(4) + ', measured from past projections at ' + pos + (w.sigmaFloor > 0 ? ', with a floor of ' + w.sigmaFloor.toFixed(2) + ' points a game' : '');
    }
    if (!c || !num(c.rate)) return pos + ' chart spread rate ' + w.sigmaRel.toFixed(4);
    var conf = num(w.confidence) ? w.confidence : 1;
    var first = Math.floor((c.starters || 0) / 2) + 1, last = first + (c.band || 0) - 1;
    var core = c.band > 0
      ? pos + ' chart spread rate ' + c.rate.toFixed(4) + ' = the median chart disagreement at ' + pos + ' ranks ' + first + '–' + last +
        ' (' + c.band + ' players at least two charts list, each chart scaled to one total and the players ranked by their average; the band runs from half the ' +
        c.starters + ' seats ' + pos + ' could start in, every flex and superflex seat counted, to ' + c.rostered + ' (the ' + c.starters + ' seats plus ' + pos + '’s ' + (c.rostered - c.starters) + ' bench seats from a fixed D’Hondt split' +
        (num(w.leagueRostered) && w.leagueRostered !== c.rostered ? ', not the league’s ' + w.leagueRostered + ' rostered' : '') + ') or the end of the list). A player’s disagreement is the standard deviation of the charts’ scaled values ÷ their average'
      : pos + ' chart spread rate ' + c.rate.toFixed(4) + ', the default (no players in the band)';
    return core + (conf !== 1 ? '; × projection confidence ' + conf + ' = ' + (c.rate * conf).toFixed(4) : '') +
      (Math.abs(c.rate * conf - w.sigmaRel) > 1e-9 ? '; the engine uses ' + w.sigmaRel.toFixed(4) : '');
  }
  function weightText(wi, pos, role) {
    if (!wi) return '';
    var n = wi.rows.length, q = wi.twoQb, sh = wi.shares;
    var meanOf = function (rows) { return '(' + rows.map(function (x) { return label(x.source) + ' ' + pct2(x.share); }).join(' + ') + ') ÷ ' + rows.length; };
    /* JEG-1569 (VP-4.6): on the charts-only split the mean is over the included trade charts. */
    var who = wi.split === 'charts' ? 'trade charts' : wi.split === 'projections' ? 'projections' : 'sources';
    var plainMean = 'the mean of the ' + n + ' included ' + who + '’ own ' + pos + ' ' + role + ' shares (held ones too): ' + meanOf(wi.rows) + ' = ' + pct2(wi.mean) +
      (wi.split === 'projections' ? ' (on the charts-only split a projection is priced on the projections’ own weights)' : '');
    var renorm = function () { return Math.abs(wi.total - 1) > 5e-6 ? ', ÷ ' + pct2(wi.total) + ' (the 8 groups’ means summed, so the weights add up to 100%)' : ''; };
    if (!wi.verified) {
      /* A setting the derivation below does not reproduce: name the gap instead of a reason. */
      return 'DDF weight ' + pct2(wi.weight) + '; ' + plainMean + ', and the engine’s weight is ' + pct2(wi.weight);
    }
    var base;
    if (q && pos === 'QB') {
      /* R7-CX-01: 2-QB without superflex (value-model.js vpWeightsOver, JEG-1366). */
      base = 'in a league with two or more QB slots and no superflex, the QB groups come from the included projections only (held ones too): the mean of their own QB ' + role + ' shares ' +
        meanOf(q.projections) + ' = ' + pct2(wi.base);
    } else if (q) {
      base = 'in a league with two or more QB slots and no superflex, the QB groups come from the included projections only (QB starter ' + pct2(q.qbStarter) + ' + QB fill-in ' + pct2(q.qbBench) +
        '), and RB, WR and TE keep their relative shares of the remaining ' + pct2(q.remainder) + ': ' + plainMean + ', × ' + pct2(q.remainder) + ' ÷ ' + pct2(q.restRaw) +
        ' (the RB, WR and TE means summed) = ' + pct2(wi.base);
    } else {
      base = plainMean + renorm() + (Math.abs(wi.total - 1) > 5e-6 ? ' = ' + pct2(wi.base) : '');
    }
    if (sh && num(sh.chartShare)) {
      /* JEG-1616: a projection keeps its own split, scaled by the reader's change to the trade charts' split. */
      base += '; your saved position share for ' + pos + ' (' + pct2(sh.share) + ', against the trade charts’ ' + pct2(sh.chartShare) + ') scales it by the same change: ' +
        pct2(wi.base) + ' × ' + pct2(sh.share) + ' ÷ ' + pct2(sh.chartShare) + ', ÷ ' + pct2(sh.scaledSum) + ' (the 8 scaled weights summed) = ' + pct2(wi.computed);
    } else if (sh) {
      base += '; your saved position share for ' + pos + ' (' + pct2(sh.share) + ', starter and fill-in together) then keeps the starter-to-fill-in ratio: ' +
        pct2(wi.base) + ' × ' + pct2(sh.share) + ' ÷ (' + pct2(sh.baseStarter) + ' + ' + pct2(sh.baseBench) + ') = ' + pct2(wi.computed);
    }
    var approx = wi.exact ? '' : '; the engine applies this in each league allocation and averages the results, which gives ' + pct2(wi.weight);
    return 'DDF weight ' + pct2(wi.weight) + ' = ' + base + approx;
  }
  /* R7-OP-03: the league allocations behind the seat counts at the reader's setting. Allocations that give this
     position the same seats are merged (their weights added); the other positions are what differ between them. */
  function allocText(w, pos) {
    var A = w.allocationParts;
    if (!A || !A.list.length) return '';
    var n = function (x) { return num(x) ? (Math.abs(x - Math.round(x)) < 1e-9 ? String(Math.round(x)) : x.toFixed(2)) : DASH; };
    var seats = function (a) {
      var parts = [n(a.dedicated) + ' dedicated'];
      if (a.flex) parts.push(n(a.flex) + ' flex');
      if (a.superflex) parts.push(n(a.superflex) + ' superflex');
      return n(a.starters) + ' starters (' + parts.join(' + ') + ') + ' + n(a.bench) + ' bench = ' + n(a.rostered) + ' rostered';
    };
    var merged = [], bySig = {};
    A.list.forEach(function (a) {
      var sig = [a.dedicated, a.flex, a.superflex, a.bench].join('/');
      if (bySig[sig]) { bySig[sig].weight += a.weight; return; }
      bySig[sig] = Object.assign({}, a); merged.push(bySig[sig]);
    });
    merged.sort(function (a, b) { return b.weight - a.weight; });
    var e = A.expected;
    var lead = e && num(e.starters) ? 'Expected ' + pos + ' seats at these settings: ' + seats(e) + '. ' : '';
    var how = 'Flex and bench seats are shared out by projected points, so expected counts can be fractional; the engine runs ' +
      (A.list.length === 1 ? 'one whole-seat league allocation' : 'the ' + A.list.length + ' whole-seat league allocations they produce and averages every number by weight') + '. ';
    if (merged.length === 1) return lead + how + (A.list.length === 1 ? 'It gives ' : 'All of them give ') + pos + ' ' + seats(merged[0]);
    return lead + how + 'At ' + pos + ': ' + merged.map(function (a) { return seats(a) + ' in ' + pct(a.weight); }).join('; ');
  }
  /* R5-OP-05: how a filled-in player got his estimate. */
  var FILL_RULE = 'filled in (from the other charts or, when none is usable, from the chart’s own values against projected points)';
  function fillWords(path) {
    return path === 'curve' ? 'filled in from the chart’s own values against projected points' : path === 'peers' ? 'filled in from the other charts' : FILL_RULE;
  }
  var ALL_POS = ['QB', 'RB', 'WR', 'TE'];
  function fillCount(src, pos, count) {
    var m = LE().fillMethods(snap, src, pos === 'ALL' ? ALL_POS : [pos]);
    if (!count || !m || m.other || m.peers + m.curve !== count) return FILL_RULE;
    if (!m.curve) return 'filled in from the other charts';
    if (!m.peers) return 'filled in from the chart’s own values against projected points (no other chart was usable)';
    return 'filled in (' + m.peers + ' from the other charts, ' + m.curve + ' from the chart’s own values against projected points, where no other chart was usable)';
  }
  function fillCurveNote(rows) {
    var own = rows.map(function (r) { var m = LE().fillMethods(snap, r.src, ALL_POS); return m && m.curve ? label(r.src) + ' ' + m.curve : null; }).filter(Boolean);
    return own.length ? ' This week ' + own.join(', ') + ' came from the chart’s own values; the rest from the other charts.' : ' This week every one came from the other charts.';
  }
  function rateNote(w) {
    return w.allocations > 1
      ? 'Averaged rate = Σ allocation weight × that allocation’s rate, over the ' + w.allocations + ' league allocations the seat counts produce; the ≈ figure divides the averaged budget by the averaged total, so it is close to the averaged rate, not equal; see Full value logic §5'
      : 'One league allocation at these settings, so the formula gives the rate shown';
  }
  var HOLD_WORDS = {
    'fidelity: scrape_validity': 'its latest scrape failed validation',
    'fidelity: freshness': 'the publisher has a newer week than the chart shows',
    'fidelity: publisher_vs_stored': 'its stored values no longer match the publisher’s',
    'fidelity: stored_vs_chart': 'the chart no longer matches its stored values',
    'did not pass source validation': 'it did not pass source validation'
  };
  function holdWords(status) { var code = String(status).replace(/^held:\s*/, ''); return HOLD_WORDS[code] || code; }
  function statusNote(status, chart) {
    var out = chart || onProj() ? 'DDF Value' : 'DDF Value · projections';
    if (!/^held:\s*/.test(status)) return ' Left out of ' + out + ' this week: ' + status + '.';
    var vp = snap.inspection && snap.inspection.valuePipeline;
    var end = chart ? 'the DDF weights and the pie.' : vp && vp.ddfSplit === 'charts' ? 'the league allocation and the projections\u2019 own weights.' : 'the league allocation and the DDF weights.';
    return ' Held this week (' + holdWords(status) + '): left out of ' + out + ', but still counted in ' + end;
  }
  function partsNote() {
    return 'The parts and rates shown are the engine’s parts at the averaged rates: it runs each league allocation the seat counts can produce and restates each part at the averaged rate, so one allocation’s formula (the ≈ figures) gives a close but not identical number. ' +
      'A fill-in rate can be higher than the starter rate: fill-in parts are small, so a small budget over a small total can still be a larger rate. ' +
      '<a href="' + link('logic') + '">Every formula and input: Full value logic</a>.';
  }
  function renderWorked(model) {
    var host = $('bu-worked');
    if (!model || !model.rows.length) { host.innerHTML = ''; return; }
    var chart = model.family === 'chart';
    var src = model.source;
    var r = model.rows.filter(function (x) { return x.key === state.worked; })[0] || model.rows[0];
    var w = LE().worked(snap, src, r.key) || {};
    var units = function (n) { return !num(n) ? DASH : !chart ? n.toFixed(2) + ' points a game' : src === 'fantasycalc' ? fInt(n) : n.toFixed(2); };
    var v = function (n, kind) {
      if (!num(n)) return DASH;
      return kind === 'count' ? String(n) : kind === 'pct' ? (n * 100).toFixed(1) + '%' : kind === 'rate' ? fRate(n) : kind === 'units' ? units(n) : kind === 'f1' ? f1(n) : fPart(n);
    };
    var row = function (labelText, n, kind, how, howHtml) {
      return '<tr><th scope="row">' + esc(labelText) + (how ? '<span class="nx-how">' + esc(how) + (howHtml || '') + '</span>' : '') + '</th><td class="nx-n">' + v(n, kind) + '</td></tr>';
    };
    var unitWord = chart ? esc(label(src)) + '’s own units' : 'points a game';
    var unitName = chart ? label(src) + ' units' : 'points a game';
    var plain = function (n) { return !num(n) ? DASH : src === 'fantasycalc' ? fInt(n) : n.toFixed(2); };
    var fx = workedFormulas(w, src, units);
    host.innerHTML = '<details class="nx-details" open><summary>From ' + (chart ? 'published' : 'projection') + ' to adjusted value, one player</summary>' +
      '<div class="nx-pick"><label for="bu-worked-pick">Player</label><select id="bu-worked-pick" class="nx-select">' +
      model.rows.map(function (x) { return '<option value="' + esc(x.key) + '"' + (x.key === r.key ? ' selected' : '') + '>' + esc(x.name + ' (' + x.pos + ')') + '</option>'; }).join('') + '</select></div>' +
      '<div class="nx-scroll"><table class="nx-table nx-worked"><caption class="nx-sr">' + esc(r.name) + ': ' + (chart ? 'published' : 'projection') + ' to adjusted value</caption><tbody>' +
      row(chart ? 'Published' + (w.estimated ? ' (' + fillWords(w.fillPath) + ')' : '') : 'Projected points', w.published, 'units') +
      row(r.pos + ' league allocations', w.allocationParts ? w.allocationParts.list.length : null, 'count', allocText(w, r.pos)) +
      row(r.pos + ' waiver line', w.waiver, 'units', withNums('= ' + WAIVER_RULE[chart ? 'chart' : 'projection'].replace(chart ? 'this chart’s' : 'this projection’s', label(src) + '’s'), waiverText(w, r.pos, plain))) +
      row(r.pos + ' starter line', w.starterLine, 'units', withNums('= the midpoint of the last starter’s and the first non-starter’s values on ' + label(src) + '’s list at your league’s counts, never below the waiver line', lineText(w, r.pos, plain))) +
      row('Above the waiver line (' + unitName + ')', w.aboveWaivers, 'units', withNums('= ' + (chart ? 'published' : 'projected points') + ' − waiver line', aboveText(w, plain))) +
      row('Value above waivers (on the value pie)', w.aboveWaiversPie, 'f1', fx.pieVaw ? withNums('= above the waiver line × this source’s value-pie factor', fx.pieVaw) + (fx.pieFactor ? '. ' + fx.pieFactor : '') : '') +
      row('Availability', w.availability, 'pct', withNums('= (1 − bye share) × (1 − the position’s missed-game rate)', availText(w, r.pos))) +
      row('Spread σ', w.sigma, 'units', fx.sigma ? withNums('= ' + r.pos + (chart ? ' chart spread rate' : ' projection spread rate') + ' × ' + (chart ? 'published' : 'projected points'), fx.sigma) + (spreadText(w, r.pos) ? '. ' + spreadText(w, r.pos) : '') : '',
        '. <a href="' + link('logic') + '">Full value logic §1</a> gives the spread rule (at its own fixed setting).') +
      row('Chance above the starter line', w.startWorthy, 'pct', fx.chance ? withNums('= 1 − Φ((starter line − ' + (chart ? 'published' : 'projected points') + ') ÷ σ), where Φ is the standard normal cumulative probability (the chance a standard normal draw is at or below the number)', fx.chance) : '') +
      row('Expected lineup share', w.lineupShare, 'pct') +
      row('Chance of filling in from the bench', w.fillInChance, 'pct', '= Σ over bench bands of P(the player’s level is in the band) × P(enough of a team’s starters are out for that band to play); see Full value logic. Check: expected lineup share ÷ availability − chance above the starter line gives the same number') +
      row('Start-worthy part', w.starterPart, null, withNums('= availability × above the waiver line × chance above the starter line', fx.starterPart)) +
      row('Fill-in part', w.fillInPart, null, withNums('= availability × above the waiver line × chance of filling in', fx.fillInPart)) +
      row('Starter rate', w.starterRate, 'rate', withNums('= ' + r.pos + ' starter budget (value pie × DDF weight) ÷ ' + label(src) + '’s total of ' + r.pos + ' start-worthy parts', fx.starterRate) + '. ' + andThen(weightText(w.starterWeightInputs, r.pos, 'starter')) + rateNote(w)) +
      row('Fill-in rate', w.fillInRate, 'rate', withNums('= ' + r.pos + ' fill-in budget (value pie × DDF weight) ÷ ' + label(src) + '’s total of ' + r.pos + ' fill-in parts', fx.fillInRate) + '. ' + andThen(weightText(w.fillInWeightInputs, r.pos, 'fill-in')) + rateNote(w)) +
      '<tr><th scope="row">Adjusted = start-worthy part × starter rate + fill-in part × fill-in rate</th><td class="nx-n">' + esc(workedEquation(w)) + '</td></tr>' +
      '</tbody></table></div><p class="nx-hint">The lines, the value above the waiver line and the parts are in ' + unitWord + '; value above waivers on the value pie is the site’s Value above waivers for this source. The league’s roster sets the waiver line and the starter line at the player’s position; the engine works out each seat count the league can produce on its own and restates the value above the waiver line as value above waivers on the value pie ÷ the averaged value-pie factor, so ' + (chart ? 'the published value' : 'the projection') + ' minus the waiver line can differ a little from the value above the waiver line. ' +
      'The rates fund each position’s starter and fill-in budget from the value pie (' + esc(pieText()) + '). ' + partsNote() +
      (chart ? ' The chart is adjusted from its published numbers: multiplying them by one factor (indexing) would change the rates by the opposite factor and leave the adjusted value the same.' : '') +
      ' The engine keeps full precision; a dash means it does not expose that readout.</p></details>';
    $('bu-worked-pick').addEventListener('change', function () { state.worked = this.value; renderWorked(model); $('bu-worked-pick').focus(); });
  }

  /* The index factor's division, with both totals over the same players (R1-CX-04 / R1-OP-10). */
  function factorText(src) {
    var m = snap.sources[src], t = m && m.factorTotals;
    if (!t || !num(t.ddf) || !num(t.published) || !num(m.factor)) return 'Factor ' + fFactor(m && m.factor) + '.';
    return 'Factor = the total DDF Value of the ' + fInt(t.players) + ' players ' + esc(label(src)) + ' lists (' + fPts(t.ddf) + ') ÷ their total published value (' + fPub(src, t.published) + ') = ' + fFactor(m.factor) + '; filled-in players are left out of both totals.';
  }
  function sumListed(model) {
    return model.rows.reduce(function (t, r) { return t + (!r.estimated && num(r.published) ? r.published : 0); }, 0);
  }

  /* Trace's per-chart formulas (R2-OP-03 / R2-CX-02): the ≈ single-formula figure, then the engine's part at the averaged rates. */
  function traceParts(w, s, u) {
    var fx = workedFormulas(w, s, u), bits = [];
    var add = function (name, f, how, shown) { if (f) bits.push(name + ' ' + esc(f) + ' (' + how + ' ' + shown + ')'); };
    var formulaOnly = function (f) { return f && f.charAt(0) === '(' ? f : null; };
    add('start-worthy part', fx.starterPart, 'shown at the averaged rates:', fPart(w.starterPart));
    add('fill-in part', fx.fillInPart, 'shown at the averaged rates:', fPart(w.fillInPart));
    var avg = w.allocations > 1 ? 'the engine’s rate, the weight-average of each of the ' + w.allocations + ' league allocations’ own rate:' : 'the engine’s rate:';
    add('starter rate', formulaOnly(fx.starterRate), avg, fRate(w.starterRate));
    add('fill-in rate', formulaOnly(fx.fillInRate), avg, fRate(w.fillInRate));
    return bits.length ? '; ' + bits.join('; ') : '';
  }

  /* R5-OP-02: the inputs every chart shares at this position, with their derivation at these settings. */
  function traceInputs(w, pos) {
    var items = [
      ['Availability ' + (num(w.availability) ? pct(w.availability) : DASH), availText(w, pos)],
      ['Spread rate', spreadText(w, pos)],
      [pos + ' league allocations', allocText(w, pos)],
      [pos + ' starter group', weightText(w.starterWeightInputs, pos, 'starter')],
      [pos + ' fill-in group', weightText(w.fillInWeightInputs, pos, 'fill-in')]
    ].filter(function (x) { return x[1]; });
    return items.length ? '<p class="nx-hint nx-tr-inputs"><b>The same for every ' + (onProj() ? 'projection' : 'chart') + ' at ' + esc(pos) + ', at these settings.</b> ' +
      items.map(function (x) { return esc(x[0]) + ': ' + esc(x[1]) + '.'; }).join(' ') + '</p>' : '';
  }

  /* Trace's first two steps while DDF Value is on projections (JEG-2102): the same path, from projected points. */
  function renderTraceProjections(p) {
    var n = counted(p).length, listed = p.parts.filter(function (x) { return x.state === 'value'; }).length, shared = null;
    $('tr-step1').textContent = numWord(listed).replace(/^./, function (c) { return c.toUpperCase(); }) + ' projection' + (listed === 1 ? ' gives' : 's give') + ' this player’s points a game; adjusted fits each to your league';
    $('tr-step2').textContent = n === 1 ? 'Only one projection counts for this player' : 'Average of the ' + numWord(n) + ' values that count';
    var WORD = snap.earlier ? { zero: 'counts as 0 for ' + p.name + '.', none: 'is not in the average for ' + p.name + '.' }
      : { zero: 'does not project ' + p.name + ', so it counts as 0.', none: 'has no number we can count for ' + p.name + ', so it is not in the average.' };
    $('tr-adj-body').innerHTML = '<ul class="nx-adj-lines">' + p.parts.map(function (x) {
      var s = x.source, w = x.state === 'value' ? LE().worked(snap, s, p.player_key) : null;
      if (!w) return '<li><b>' + esc(label(s)) + '</b> ' + esc(WORD[x.state] || (x.state === 'held' ? (x.week ? 'is held this week' : 'has a number for ' + p.name + ' that we are holding') + ', so it is not in the average.' : 'gives ' + p.name + ' an adjusted value of ' + f1(x.value) + '.')) + '</li>';
      if (!shared) shared = w;
      var u = function (v) { return !num(v) ? DASH : v.toFixed(2); };
      var line = lineText(w, p.pos, u), wline = waiverText(w, p.pos, u), above = aboveText(w, u);
      return '<li><b>' + esc(label(s)) + '</b>:' + esc(projects(x, u(w.published))) + ' − ' + esc(p.pos) + ' waiver line ' + u(w.waiver) + (wline ? ' (' + esc(WAIVER_RULE.projection) + ': ' + esc(wline) + ')' : '') +
        ' → ' + u(w.aboveWaivers) + ' above the waiver line (points a game' + (num(w.aboveWaiversPie) ? '; value above waivers on the value pie ' + f1(w.aboveWaiversPie) : '') +
        (above && above.indexOf('engine’s figure') >= 0 ? '; ' + esc(above) : '') + ')' +
        (num(w.starterLine) ? '; ' + esc(p.pos) + ' starter line ' + u(w.starterLine) + (line ? ' = ' + esc(line) : '') : '') +
        traceParts(w, s, u) + '; adjusted = ' + esc(workedEquation(w)) +
        ' <a href="' + link('build-up', s) + '" data-worked="' + esc(String(p.player_key)) + '">every step</a></li>';
    }).join('') + '</ul>' + (shared ? traceInputs(shared, p.pos) : '') + '<p class="nx-hint">Starter line = the midpoint of the last starter’s and the first non-starter’s values on that projection’s list at your league’s counts, never below the waiver line. Start-worthy part = availability × above the waiver line × chance above the starter line; fill-in part = availability × above the waiver line × chance of filling in; rate = the position group’s budget (value pie × DDF weight) ÷ this projection’s total of those parts. ' +
      'Adjusted = start-worthy part × starter rate + fill-in part × fill-in rate, in points a game. ' + partsNote() + '</p>';
    $('tr-pub').innerHTML = '<caption class="nx-sr">' + esc(p.name) + ': projected points and adjusted value by projection</caption><thead><tr><th scope="col">Projection</th><th scope="col">Projected points / game</th><th scope="col">Adjusted</th></tr></thead><tbody>' +
      p.parts.map(function (x) {
        var r = p.sources[x.source];
        return '<tr data-src="' + x.source + '"><th scope="row">' + esc(label(x.source)) + estTag(r) + '</th><td class="nx-n">' + (x.state === 'held' ? 'held' : fPts(r && r.published)) + '</td><td class="nx-n nx-strong">' + (partWord(p, x.source) || f1(x.value)) + '</td></tr>';
      }).join('') + '</tbody>';
  }

  /*</private>*//* ---------- (c) Trace ---------- */
  function renderTrace(p) {
    $('tr-name').textContent = p.name + ' · ' + p.pos;
    $('tr-big').textContent = f1(p.ddf);
    $('tr-sub').textContent = 'DDF Value · #' + p.rank + ' by DDF Value · ' + settingsLine(snap.settings);
    /*<private>*/var proj = onProj();
    $('tr-adj').querySelector('summary').textContent = 'How each ' + (proj ? 'projection' : 'chart’s published value') + ' becomes its adjusted value';
    if (proj) renderTraceProjections(p);
    else {
    $('tr-step1').textContent = chartWord().replace(/^./, function (c) { return c.toUpperCase(); }) + ' charts publish a value; indexed shows it on DDF Value’s scale, and adjusted fits it to your league';
    /* How each chart's published value becomes its adjusted value, for this player (R1-CX-07 / R1-OP-07). */
    var shared = null;
    $('tr-adj-body').innerHTML = '<ul class="nx-adj-lines">' + snap.charts.map(function (s) {
      var w = LE().worked(snap, s, p.player_key);
      var r = p.sources[s];
      if (!w) return '<li><b>' + esc(label(s)) + '</b> does not list ' + esc(p.name) + (r && num(r.adjusted) ? '; its adjusted value is ' + f1(r.adjusted) + (r.adjusted === 0 ? ' (the player’s value is at or below its waiver line)' : '') + '.' : '.') + '</li>';
      if (!shared) shared = w;
      var u = function (n) { return !num(n) ? DASH : s === 'fantasycalc' ? fInt(n) : n.toFixed(2); };
      var line = lineText(w, p.pos, u), wline = waiverText(w, p.pos, u), above = aboveText(w, u);
      return '<li><b>' + esc(label(s)) + '</b>: published ' + u(w.published) + (w.estimated ? ' (' + fillWords(w.fillPath) + ')' : '') + ' − ' + esc(p.pos) + ' waiver line ' + u(w.waiver) + (wline ? ' (' + esc(WAIVER_RULE.chart) + ': ' + esc(wline) + ')' : '') +
        ' → ' + u(w.aboveWaivers) + ' above the waiver line (' + esc(label(s)) + ' units' + (num(w.aboveWaiversPie) ? '; value above waivers on the value pie ' + f1(w.aboveWaiversPie) : '') +
        (above && above.indexOf('engine’s figure') >= 0 ? '; ' + esc(above) : '') + ')' +
        (num(w.starterLine) ? '; ' + esc(p.pos) + ' starter line ' + u(w.starterLine) + (line ? ' = ' + esc(line) : '') : '') +
        traceParts(w, s, u) + '; adjusted = ' + esc(workedEquation(w)) +
        ' <a href="' + link('build-up', s) + '" data-worked="' + esc(String(p.player_key)) + '">every step</a></li>';
    }).join('') + '</ul>' + (shared ? traceInputs(shared, p.pos) : '') + '<p class="nx-hint">Starter line = the midpoint of the last starter’s and the first non-starter’s values on that chart’s list at your league’s counts, never below the waiver line. Start-worthy part = availability × above the waiver line × chance above the starter line; fill-in part = availability × above the waiver line × chance of filling in; rate = the position group’s budget (value pie × DDF weight) ÷ this chart’s total of those parts. ' +
      'Adjusted = start-worthy part × starter rate + fill-in part × fill-in rate, in each chart’s own units. Indexing multiplies a chart by one factor, which the adjustment ignores, so it changes no DDF number. ' + partsNote() + '</p>';
    }
    Array.prototype.forEach.call($('tr-adj-body').querySelectorAll('a[data-worked]'), function (a) {
      a.addEventListener('click', function () { state.worked = a.getAttribute('data-worked'); });
    });
    if (!proj) $('tr-step2').textContent = 'Average of the ' + chartWord() + ' adjusted values';
    if (!proj) $('tr-pub').innerHTML = '<caption class="nx-sr">' + esc(p.name) + ': published, indexed and adjusted by chart</caption><thead><tr><th scope="col">Chart</th><th scope="col">Published</th><th scope="col" class="nx-fac">× factor</th><th scope="col">Indexed</th><th scope="col">Adjusted</th></tr></thead><tbody>' +
      snap.charts.map(function (s) {
        var r = p.sources[s];
        return '<tr data-src="' + s + '"><th scope="row">' + esc(label(s)) + estTag(r) + '</th><td class="nx-n">' + fPub(s, r && r.published) + '</td><td class="nx-n nx-muted nx-fac">' + fFactor(snap.sources[s].factor) + '</td><td class="nx-n">' + f1(r && r.indexed) + '</td><td class="nx-n nx-strong">' + f1(r && r.adjusted) + '</td></tr>';
      }).join('') + '</tbody>';
    $('tr-avg').textContent = formula(p);
    var note = formulaNote(p);
    $('tr-round').textContent = note;
    $('tr-round').hidden = !note;
    /*</private>*/$('tr-pin').textContent = snapshotLine() + ' · ' + settingsLine(snap.settings) + ' · ' + overridesLine();
    $('tr-ov').innerHTML = p.overrideSet ? 'Your override for ' + esc(p.name) + ' is ' + f1(p.override) + '. It replaces DDF Value on the other pages; this trace shows the model’s own value. <a href="values.html#overrides">See your overrides</a>' : '';
    $('tr-ov').hidden = !p.overrideSet;
    /*<private>*/$('tr-llm').textContent = llmText(p);
    /*</private>*/$('tr-status').textContent = '';
  }

  /* ---------- (d) Glossary: examples filled from the engine ---------- */
  function fillGlossary() {
    var top = snap.players[0];
    if (!top) return;
    /*<private>*/var cbs = top.sources.cbs, fc = top.sources.fantasycalc;
    /*</private>*/var set = function (k, text) { Array.prototype.forEach.call(document.querySelectorAll('[data-gl="' + k + '"]'), function (el) { el.textContent = text; }); };
    /*<private>*/set('published', cbs && fc && !cbs.estimated && !fc.estimated ? ' Right now CBS Sports lists ' + top.name + ' at ' + fPub('cbs', cbs.published) + ' and FantasyCalc lists them at ' + fPub('fantasycalc', fc.published) + '.' : '');
    /*</private>*/set('pie', ' (' + pieText() + ' at ' + settingsLine(snap.settings) + ')');
    /*<private>*/var vaw = top.sources && snap.inspection.rows[String(top.player_key)];
    /* JEG-1992: Value above waivers follows DDF Value's basis. On the projections it is the engine's own figure
       (ddf-engine.js record(): every current projection pricing the position, a missing one at 0, none under 2). */
    var vawProjOn = snap.meta.ddfBasis === 'projections';
    var vawRec = vawProjOn && window.DDF && window.DDF.engine && window.DDF.engine.player ? window.DDF.engine.player(String(top.player_key)) : null;
    /* JEG-2079: on the charts basis a held chart is left out, as in DDF Value's charts version. */
    var vawCharts = (vaw && vaw.ddfByVersion && vaw.ddfByVersion.charts && vaw.ddfByVersion.charts.sources) || [];
    var vawKeys = vawProjOn ? [] : snap.charts.filter(function (s) { return vawCharts.indexOf(s) >= 0; });
    var vals = vaw && vaw.vorp ? vawKeys.map(function (s) { return vaw.vorp[s]; }).filter(num) : [];
    var vawFig = vawProjOn ? (vawRec && num(vawRec.vaw) ? vawRec.vaw : null)
      : (vals.length >= 2 && vals.length === vawKeys.length ? vals.reduce(function (a, b) { return a + b; }, 0) / vals.length : null);
    set('vaw', vawFig !== null ? ' (right now ' + top.name + ': ' + f1(vawFig) + ' above waivers, DDF Value ' + f1(top.ddf) + ')' : '');/*</private>*//*<public>set('vaw', num(top.vaw) ? ' (right now ' + top.name + ': ' + f1(top.vaw) + ' above waivers, DDF Value ' + f1(top.ddf) + ')' : '');</public>*/
  }

  /* ---------- (e) Full value logic (the engine-built explainer, framed) ---------- */
  /* R3-CX-03: the framed page is a fixed example, so name its setting (read from its own header strip, which it renders
     from its data) and link back to the Trace at the settings chosen here. */
  function logicSetting() {
    try {
      var doc = $('logic-frame').contentDocument, span = doc && doc.querySelector('#strip span');
      var m = span && span.textContent.match(/^\s*(\d+) teams · ([^·]+?) · (.+?)\s*$/);
      if (m) $('logic-setting').textContent = m[1] + '-team ' + m[2] + ' with the roster ' + m[3];
    } catch (e) { /* keep the default wording */ }
  }
  function showLogic(query) {
    var frame = $('logic-frame');
    $('logic-back').href = '#numbers/trace' + (state.player ? '/' + state.player : '') + (query || state.query);
    if (!frame.getAttribute('src')) { frame.addEventListener('load', logicSetting); frame.setAttribute('src', frame.getAttribute('data-src')); }
    else logicSetting();
  }
  window.addEventListener('message', function (e) {
    var d = e.data;
    var frame = $('logic-frame');
    if (frame && e.source === frame.contentWindow && d && d.type === 'ddf-value-logic-height' && d.height > 0) frame.style.height = Math.ceil(d.height) + 'px';
  });

  /* ---------- routing ---------- */
  function parse() {
    var raw = location.hash.replace(/^#numbers\/?/, '');
    var qAt = raw.indexOf('?');
    var path = qAt >= 0 ? raw.slice(0, qAt) : raw;
    var query = qAt >= 0 ? raw.slice(qAt) : '';
    var parts = path.split('/');
    var view = VIEWS.indexOf(parts[0]) >= 0 ? parts[0] : /*<private>*/'pie'/*</private>*//*<public>'trace'</public>*/;
    return { view: view, arg: decodeURIComponent(parts[1] || ''), arg2: decodeURIComponent(parts[2] || ''), query: query, canonical: VIEWS.indexOf(parts[0]) >= 0 };
  }
  function syncSubTabs() {
    /*<private>*/$('nx-tab-pie').href = link('pie', state.player || '');
    $('nx-tab-build-up').href = link('build-up', state.source + (state.position !== 'ALL' ? '/' + state.position : ''));
    /*</private>*/$('nx-tab-trace').href = link('trace', state.player || '');
    $('nx-tab-glossary').href = link('glossary');
    /*<private>*/$('nx-tab-logic').href = link('logic');
    /*</private>*/setTabs($('nx-tabs'), 'nx-tab-' + state.view);
    VIEWS.forEach(function (v) { $('nx-view-' + v).hidden = v !== state.view; });
    $('nx-settings-wrap').hidden = state.view === 'glossary' || state.view === 'logic';
  }
  function setBusy(on) {
    $('panel-numbers').setAttribute('aria-busy', String(on));
    $('nx-loading').hidden = !on;
  }

  function ensureLoaded(query) {
    var want = querySettings(query);
    var key = want ? settingsQuery(Object.assign({ scoring: '', teams: 0, roster: {} }, want)) : '';
    if (snap && (!want || key === loadedQuery)) return Promise.resolve(snap);
    if (loading && loading.key === key) return loading.p;
    setBusy(true);
    var p = LE().load(want).then(function (s) {
      snap = s;
      loadedQuery = key || settingsQuery(s.settings);
      byKey = {}; byName = {};
      s.players.forEach(function (pl) { byKey[pl.player_key] = pl; byName[pl.name.toLowerCase()] = pl; });
      onSnapshot();
      $('nx-error').hidden = true;
      setBusy(false);
      return s;
    }, function (err) {
      setBusy(false);
      console.warn('Numbers: ', err);
      /*<private>*/$('nx-error').hidden = false;
      if (!awaiting && LE().onArrival) { awaiting = true; LE().onArrival(reload); }/*</private>*//*<public>// no values for the league: site.js's message says so (JEG-2161), and going back to settings that worked loads again
      loadedQuery = '';
      $('nx-error').hidden = !!(window.DDF.engine && window.DDF.engine.status().state === 'unavailable');</public>*/
      throw err;
    });
    loading = { key: key, p: p };
    return p;
  }

  var awaiting = false;   // the error is up and the engine may still come (JEG-2205)
  function reload() { $('nx-error').hidden = true; snap = null; loadedQuery = null; loading = null; lastRendered = ''; if (isNumbersHash()) route(); }

  function onSnapshot() {
    var st = snap.settings;
    state.query = settingsQuery(st);
    $('nx-snapshot').textContent = snapshotLine();
    $('nx-settings').textContent = settingsLine(st) + ' · ' + overridesLine();
    /*<private>*/$('nx-method').textContent = !snap.inputs.length ? 'No source is available at these settings right now, so there is no DDF Value to explain.' : 'DDF Value is the average of the ' + (onProj() ? inputWord() + ' (' + names(snap.inputs.map(label)) + ')' : chartWord() + ' trade charts (' + chartMix() + ')') + ', each adjusted to your league: how much more a player is worth than a freely available one at the same position, turned into a start-worthy part and a fill-in part against your league’s starter line (the player’s expected share of it in a lineup, after byes and injuries, so together less than the whole), each paid at its group’s rate.';
    $('nx-sources').textContent = 'The analyst charts are CBS Sports, USA Today and FantasyPros; the live market is FantasyCalc. ' + (onProj() ? 'Too few of them are publishing to be in DDF Value right now.' + (snap.earlier ? '' : ' A projection that does not project a player counts as 0 for that player' + keptNote(', and ') + '. One we hold, for the week or for one player, is left out of the average') + (snap.heldInputs.length && !snap.earlier ? ' (held this week: ' + names(snap.heldInputs.map(label)) + ')' : '') + (snap.earlier ? '' : '.') +
        (snap.lateInputs.length ? ' ' + names(snap.lateInputs.map(label)) + (snap.lateInputs.length === 1 ? ' has' : ' have') + ' not posted ' + (snap.meta.week ? 'Week ' + snap.meta.week : 'this week') + ' yet, so ' + (snap.lateInputs.length === 1 ? 'it is' : 'they are') + ' left out until then.' : '')
      : 'A chart that is held this week is left out of the average, never counted as zero.');
    /* Source build-up opens on a source DDF Value uses, until the reader picks one. */
    if (onProj() && !state.picked && snap.inputs.length) state.source = snap.inputs[0];/*</private>*//*<public>$('nx-method').textContent = 'DDF Value is ' + (snap.meta.ddfBasis === 'projections' ? 'based on projections right now' : 'a blend of expert and market signals') + ', each adjusted to your league: how much more a player is worth than a freely available one at the same position, turned into a start-worthy part and a fill-in part against your league’s starter line (the player’s expected share of it in a lineup, after byes and injuries, so together less than the whole), each paid at its group’s rate. Values update weekly.';</public>*/
    $('set-scoring').value = st.scoring;
    $('set-teams').value = String(st.teams);
    $('set-sf').checked = st.superflex;
    fillPickers();
    fillGlossary();
    if (!state.player || !byKey[state.player]) state.player = snap.players.length ? snap.players[0].player_key : null;
    lastRendered = '';
  }

  var lastRendered = '';
  function route() {
    if (!isNumbersHash()) { setArea('writing'); return; }
    setArea('numbers');
    var r = parse();
    state.view = r.view;
    /* These two show no numbers, but their notices say what DDF Value is built from, which only the engine knows. */
    if ((r.view === 'glossary' || r.view === 'logic') && LE() && LE().boot) LE().boot().catch(function () {});
    if (r.view === 'glossary') { syncSubTabs(); showGlossary(r.arg); return; }
    if (r.view === 'logic') { syncSubTabs(); showLogic(r.query); $('nx-live').textContent = 'Full value logic selected.'; return; }
    syncSubTabs();
    ensureLoaded(r.query).then(function () { if (parse().view === r.view) render(r); }, function () {});
  }
  function render(r) {
    if (!r.canonical) { history.replaceState(null, '', link(/*<private>*/'pie'/*</private>*//*<public>'trace'</public>*/, state.player || '')); r = parse(); }
    var prev = { view: lastView, player: state.player, source: state.source, position: state.position, query: lastLiveQuery };
    if ((r.view === 'pie' || r.view === 'trace') && r.arg) {
      if (byKey[r.arg]) state.player = +r.arg;
      else if (state.player) { $('nx-live').textContent = 'That player has no DDF Value at these settings. Showing ' + byKey[state.player].name + '.'; history.replaceState(null, '', link(r.view, state.player)); r = parse(); }
    }
    /*<private>*/if (r.view === 'build-up') {
      var known = LE().buildUpSources().map(function (s) { return s.key; });
      if (r.arg && known.indexOf(r.arg) >= 0) { state.source = r.arg; state.picked = true; }
      else if (r.arg) { history.replaceState(null, '', link('build-up', state.source)); r = parse(); }
      var pos = r.arg2 && POSITIONS.indexOf(r.arg2.toUpperCase()) >= 0 ? r.arg2.toUpperCase() : 'ALL';
      if (pos !== state.position || state.source !== prev.source) state.limit = PAGE;
      state.position = pos;
    }
    /*</private>*/if (!r.query) history.replaceState(null, '', location.hash + state.query);
    syncSubTabs();
    var p = byKey[state.player];
    var key = state.view + '|' + loadedQuery + '|' + (state.view === 'build-up' ? state.source + state.position + state.limit : state.player);
    if (key === lastRendered) return;
    lastRendered = key;
    lastView = state.view;
    /*<private>*/if (state.view === 'pie' && p) {
      $('pie-pick').value = p.name; quickPicks($('pie-quick'), 'pie');
      renderPie(p, !calm());
      renderHealth();
    } else /*</private>*/if (state.view === 'trace' && p) {
      $('tr-pick').value = p.name; quickPicks($('tr-quick'), 'trace');
      renderTrace(p);
    }/*<private>*/ else if (state.view === 'build-up') {
      renderBuildUp();
    }/*</private>*/
    /* R5-OP-08: a settings change re-announces, so the status never keeps the old setting's DDF Value. */
    var changed = state.view !== prev.view || state.player !== prev.player || state.source !== prev.source || state.position !== prev.position || loadedQuery !== prev.query;
    lastLiveQuery = loadedQuery;
    if (changed || !$('nx-live').textContent) {
      $('nx-live').textContent = state.view === 'build-up'
        ? 'Source build-up: ' + label(state.source) + (state.position !== 'ALL' ? ', ' + state.position : '') + ' selected.'
        : p ? (state.view === 'pie' ? 'Value pie: ' : 'Trace: ') + p.name + ' selected, DDF Value ' + f1(p.ddf) + '.' : '';
    }
  }
  var lastView = null, lastLiveQuery = null;

  function showGlossary(term) {
    var prevView = lastView;
    lastView = 'glossary';
    /* Source rename (Jeremy, 2026-11-06): the old Market term now lives at Analyst charts; old links still land on it. */
    /*<private>*/if (term === 'market') { term = 'analyst-charts'; history.replaceState(null, '', '#numbers/glossary/analyst-charts' + state.query); }
    /*</private>*/var el = term ? $('g-' + term) : null;
    if (term && !el) history.replaceState(null, '', '#numbers/glossary' + state.query);
    Array.prototype.forEach.call($('nx-view-glossary').querySelectorAll('.nx-term'), function (t) { t.classList.toggle('is-current', t === el); });
    var key = 'glossary|' + (el ? term : '');
    if (key === lastRendered) return;
    lastRendered = key;
    if (el) {
      el.scrollIntoView({ block: 'start', behavior: calm() ? 'auto' : 'smooth' });
      el.focus({ preventScroll: true });
      $('nx-live').textContent = 'Glossary: ' + el.querySelector('dt').textContent + '.';
    } else if (prevView !== 'glossary') {
      $('nx-live').textContent = 'Glossary selected.';
    }
  }

  function copy(text, btn) {
    btn.focus();
    var status = $('tr-status');
    if (window.DDF && DDF.copyText) return DDF.copyText(text, status, 'Copied.');
    return navigator.clipboard.writeText(text).then(function () { status.textContent = 'Copied.'; }, function () { status.textContent = 'Copy did not work here. Select the text below instead.'; });
  }

  function changeSettings() {
    if (!snap) return;
    var r = Object.assign({}, snap.settings.roster);
    r.SUPERFLEX = $('set-sf').checked ? 1 : 0;
    var q = settingsQuery({ scoring: $('set-scoring').value, teams: Number($('set-teams').value), roster: r });
    var cur = parse();
    var arg = cur.view === 'build-up' ? state.source + (state.position !== 'ALL' ? '/' + state.position : '') : (cur.view === 'pie' || cur.view === 'trace') ? state.player : '';
    location.hash = '#numbers/' + cur.view + (arg ? '/' + arg : '') + q;
  }

  function init() {
    wireTabKeys($('learn-area-tabs'));
    wireTabKeys($('nx-tabs'));
    /*<private>*/$('bu-sources').innerHTML = LE() ? LE().buildUpSources().map(function (s) { return '<a class="nx-chip" href="#numbers/build-up/' + s.key + '" data-src="' + s.key + '">' + esc(s.label) + '</a>'; }).join('') : '';
    $('bu-positions').innerHTML = POSITIONS.map(function (p) { return '<a class="nx-chip" href="#numbers/build-up/cbs/' + p + '" data-pos="' + p + '">' + (p === 'ALL' ? 'All' : p) + '</a>'; }).join('');
    wirePicker($('pie-pick'), 'pie');
    /*</private>*/wirePicker($('tr-pick'), 'trace');
    /*<private>*/$('bu-more').addEventListener('click', function () { state.limit += PAGE; lastRendered = ''; renderBuildUp(); lastRendered = 'build-up|' + loadedQuery + '|' + state.source + state.position + state.limit; });
    $('tr-copy-llm').addEventListener('click', function () { copy(llmText(byKey[state.player]), this); });
    /*</private>*/$('tr-copy-link').addEventListener('click', function () { copy(permalink('trace', state.player), this); });
    /*<private>*/$('tr-copy-json').addEventListener('click', function () { copy(jsonFor(byKey[state.player]), this); });
    /*</private>*/['set-scoring', 'set-teams', 'set-sf'].forEach(function (id) { $(id).addEventListener('change', changeSettings); });
    /* JEG-1762: the engine starts on demand; begin loading it when the reader reaches for this tab, so it is
       usually in by the time the tab opens. */
    var warm = function () { if (LE() && LE().boot) LE().boot().catch(function () {}); };
    ['pointerenter', 'focus', 'touchstart'].forEach(function (ev) { $('tab-numbers').addEventListener(ev, warm, { once: true, passive: true }); });
    window.addEventListener('hashchange', route);
    /* The reader's league or overrides changed elsewhere (another tab): read the engine again. */
    if (LE()) LE().onRebuild(reload);
    route();
  }
  /* JEG-1762 (Jeremy, 2026-11-30: B): once the Writing text is showing, learn.html calls prefetch() when the browser
     is idle, so the engine and the reader's numbers are ready before the tab opens. One load: nothing happens when a
     snapshot is in or loading, or when a #numbers route is already loading its own settings. */
  function prefetch() {
    if (snap || loading || isNumbersHash()) return loading ? loading.p : Promise.resolve(snap);
    return ensureLoaded('').catch(function () { return null; });
  }
  window.DDFNumbers = { isNumbersHash: isNumbersHash, snapshot: function () { return snap; }, prefetch: prefetch };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
