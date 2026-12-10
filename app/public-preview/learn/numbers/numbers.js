/* Learn > How we get our numbers (JEG-1730).
   Trace any number and Glossary, read from the stand-in engine through
   learn/numbers/learn-engine.js. This file renders; it never computes a value.
   Routes: #numbers/trace/<player_key>, #numbers/glossary[/<term>].
   Either may end in ?scoring=<s>&teams=<n>&roster=QB1.RB2.WR2.TE1.FLEX1.SF0.BN7. */
(function () {
  'use strict';
  var VIEWS = ['trace', 'glossary'];
  var QUICK = 5;
  var LE = function () { return window.DDFLearnEngine; };

  var snap = null, byKey = {}, byName = {}, loading = null, loadedQuery = null;
  var state = { view: 'trace', player: null, query: '' };
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var calm = function () { return !window.matchMedia || !window.matchMedia('(prefers-reduced-motion: no-preference)').matches; };
  var isNumbersHash = function () { return /^#numbers(\/|\?|$)/.test(location.hash); };

  /* ---------- number formatting ---------- */
  var DASH = '—';
  var num = function (v) { return typeof v === 'number' && isFinite(v); };
  var f1 = function (v) { return num(v) ? v.toFixed(1) : DASH; };

  /* ---------- settings query ---------- */
  function settingsQuery(st) {
    if (!st) return '';
    var r = st.roster || {};
    var def = { scoring: 'ppr', teams: 12, QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 7 };
    if (st.scoring === def.scoring && st.teams === def.teams &&
        (r.QB || 0) === def.QB && (r.RB || 0) === def.RB && (r.WR || 0) === def.WR &&
        (r.TE || 0) === def.TE && (r.FLEX || 0) === def.FLEX &&
        (r.SUPERFLEX || 0) === def.SUPERFLEX && (r.BENCH || 0) === def.BENCH) return '';
    return '?scoring=' + st.scoring + '&teams=' + st.teams +
      '&roster=QB' + (r.QB || 0) + '.RB' + (r.RB || 0) + '.WR' + (r.WR || 0) +
      '.TE' + (r.TE || 0) + '.FLEX' + (r.FLEX || 0) + '.SF' + (r.SUPERFLEX || 0) + '.BN' + (r.BENCH || 0);
  }

  function querySettings(query) {
    if (!query) return null;
    var params = new URLSearchParams(query.replace(/^\?/, ''));
    var scoring = params.get('scoring');
    var teams = Number(params.get('teams'));
    var rStr = params.get('roster');
    if (!scoring && !teams && !rStr) return null;
    var r = {};
    if (rStr) rStr.split('.').forEach(function (s) {
      var m = s.match(/^([A-Z]+)(\d+)$/);
      if (m) r[m[1] === 'SF' ? 'SUPERFLEX' : m[1] === 'BN' ? 'BENCH' : m[1]] = Number(m[2]);
    });
    return { scoring: scoring || 'ppr', teams: teams || 12, superflex: (r.SUPERFLEX || 0) > 0, roster: r };
  }

  /* ---------- display helpers ---------- */
  function settingsLine(st) {
    return st.scoringLabel + ', ' + st.teams + ' teams, roster ' + st.rosterLabel + (st.superflex ? ' (superflex)' : '');
  }

  function snapshotLine() {
    var m = snap.meta;
    return [m.week ? 'Week ' + m.week : null, m.asOf ? 'as of ' + m.asOf : null, m.buildTag ? 'build ' + m.buildTag : null].filter(Boolean).join(' · ');
  }

  function overridesLine() {
    var notes = [];
    if (snap.overrides) notes.push('your ' + snap.overrides + ' override' + (snap.overrides === 1 ? ' is' : 's are') + ' not applied here');
    if (snap.readerBasis) notes.push('your value basis (' + snap.readerBasis + ') is not applied here');
    return notes.length ? notes.join('; ') + ' (the model’s own value)' : 'no overrides (the model’s own value)';
  }

  function permalink(view, arg) {
    return location.href.split('#')[0] + '#numbers/' + view + (arg !== undefined && arg !== '' ? '/' + arg : '') + settingsQuery(snap.settings);
  }

  function link(view, arg) { return '#numbers/' + view + (arg !== undefined && arg !== '' ? '/' + arg : '') + state.query; }

  /* ---------- tab / aria helpers ---------- */
  function setTabs(tablist, activeId) {
    if (!tablist) return;
    Array.prototype.forEach.call(tablist.querySelectorAll('[role=tab]'), function (t) {
      var on = t.id === activeId;
      t.setAttribute('aria-selected', String(on));
      t.tabIndex = on ? 0 : -1;
    });
  }

  function wireTabKeys(tablist) {
    if (!tablist) return;
    tablist.addEventListener('keydown', function (e) {
      var tabs = Array.prototype.slice.call(tablist.querySelectorAll('[role=tab]:not([hidden])'));
      var i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      var next = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? (i + 1) % tabs.length
        : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? (i - 1 + tabs.length) % tabs.length : -1;
      if (next >= 0) { e.preventDefault(); tabs[next].focus(); tabs[next].click(); }
    });
  }

  /* ---------- area show/hide ---------- */
  function setArea(which) {
    $('panel-writing').hidden = which !== 'writing';
    $('panel-numbers').hidden = which !== 'numbers';
    setTabs($('learn-area-tabs'), which === 'numbers' ? 'tab-numbers' : 'tab-writing');
  }

  /* ---------- player picker ---------- */
  function fillPickers() {
    if (!snap) return;
    $('nx-players').innerHTML = snap.players.map(function (p) {
      return '<option data-key="' + p.player_key + '" value="' + esc(p.name) + '">' + esc(p.pos + ' · ' + f1(p.ddf)) + '</option>';
    }).join('');
  }

  function quickPicks(el, prefix) {
    if (!snap || !el) return;
    el.innerHTML = snap.players.slice(0, QUICK).map(function (p) {
      return '<a class="nx-chip" href="' + esc(link('trace', p.player_key)) + '"' +
        (state.player === p.player_key ? ' aria-current="true"' : '') +
        '>' + esc(p.name) + '</a>';
    }).join('');
  }

  function wirePicker(input, prefix) {
    if (!input) return;
    input.addEventListener('input', function () {
      var q = input.value.toLowerCase().trim();
      if (!q || !snap) { $('tr-pick-hint').textContent = ''; return; }
      var hits = snap.players.filter(function (x) { return x.name.toLowerCase().indexOf(q) >= 0; });
      if (hits.length === 1) {
        state.player = hits[0].player_key;
        history.replaceState(null, '', link('trace', state.player) + state.query);
        renderTrace(hits[0]);
        quickPicks($('tr-quick'), prefix);
        $('tr-pick-hint').textContent = '';
      } else {
        $('tr-pick-hint').textContent = hits.length ? hits.length + ' matches' : 'No match';
      }
    });
    input.addEventListener('change', function () {
      if (!snap) return;
      var q = input.value.toLowerCase().trim();
      var hit = snap.players.find(function (x) { return x.name.toLowerCase() === q; });
      if (hit) { state.player = hit.player_key; history.replaceState(null, '', link('trace', state.player)); renderTrace(hit); quickPicks($('tr-quick'), prefix); }
    });
  }

  /* ---------- Trace ---------- */
  var lastRendered = '';

  function renderTrace(p) {
    if (!p) return;
    $('tr-name').textContent = p.name + ' · ' + p.pos;
    $('tr-big').textContent = f1(p.ddf);
    $('tr-sub').textContent = 'DDF Value · #' + p.rank + ' by DDF Value · ' + settingsLine(snap.settings);
    var ovMsg = p.overrideSet
      ? 'Your override for ' + esc(p.name) + ' is ' + f1(p.override) + '. It replaces DDF Value on the other pages; this trace shows the model’s own value. <a href="values.html#overrides">See your overrides</a>'
      : '';
    $('tr-ov').innerHTML = ovMsg;
    $('tr-ov').hidden = !p.overrideSet;
    $('tr-pin').textContent = snapshotLine() + ' · ' + settingsLine(snap.settings) + ' · ' + overridesLine();
    $('tr-status').textContent = '';
  }

  /* ---------- Glossary ---------- */
  function showGlossary(term) {
    var prevView = lastRendered.split('|')[0];
    var el = term ? $('g-' + term) : null;
    if (term && !el) history.replaceState(null, '', '#numbers/glossary' + state.query);
    Array.prototype.forEach.call($('nx-view-glossary').querySelectorAll('.nx-term'), function (t) {
      t.classList.toggle('is-current', t === el);
    });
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

  /* ---------- copy ---------- */
  function copy(text, btn) {
    btn.focus();
    var status = $('tr-status');
    if (window.DDF && DDF.copyText) return DDF.copyText(text, status, 'Copied.');
    return navigator.clipboard.writeText(text).then(
      function () { status.textContent = 'Copied.'; },
      function () { status.textContent = 'Could not copy. Select and copy the URL from the address bar instead.'; }
    );
  }

  /* ---------- settings form ---------- */
  function changeSettings() {
    if (!snap) return;
    var r = Object.assign({}, snap.settings.roster);
    r.SUPERFLEX = $('set-sf').checked ? 1 : 0;
    var q = settingsQuery({ scoring: $('set-scoring').value, teams: Number($('set-teams').value), roster: r });
    var cur = parse();
    var arg = (cur.view === 'trace') ? state.player : '';
    location.hash = '#numbers/' + cur.view + (arg ? '/' + arg : '') + q;
  }

  /* ---------- load ---------- */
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
      setBusy(false);
      return s;
    }, function (err) {
      setBusy(false);
      console.warn('Numbers: ', err);
      $('nx-error').hidden = false;
      throw err;
    });
    loading = { key: key, p: p };
    return p;
  }

  function onSnapshot() {
    var st = snap.settings;
    state.query = settingsQuery(st);
    $('nx-snapshot').textContent = snapshotLine();
    $('nx-settings').textContent = settingsLine(st) + ' · ' + overridesLine();
    $('nx-method').textContent = 'DDF Value is a blend of expert and market signals, each adjusted to your league: how much more a player is worth than a freely available one at his position, turned into a start-worthy part and a fill-in part against your league’s starter line (his expected share of it in a lineup, after byes and injuries, so together less than the whole), each paid at its group’s rate. Values update weekly.';
    $('nx-sources').textContent = '';
    $('set-scoring').value = st.scoring;
    $('set-teams').value = String(st.teams);
    $('set-sf').checked = st.superflex;
    fillPickers();
    if (!state.player || !byKey[state.player]) state.player = snap.players.length ? snap.players[0].player_key : null;
    lastRendered = '';
  }

  /* ---------- routing ---------- */
  function parse() {
    var raw = location.hash.replace(/^#numbers\/?/, '');
    var qAt = raw.indexOf('?');
    var path = qAt >= 0 ? raw.slice(0, qAt) : raw;
    var query = qAt >= 0 ? raw.slice(qAt) : '';
    var parts = path.split('/');
    var view = VIEWS.indexOf(parts[0]) >= 0 ? parts[0] : 'trace';
    return { view: view, arg: decodeURIComponent(parts[1] || ''), query: query, canonical: VIEWS.indexOf(parts[0]) >= 0 };
  }

  function syncSubTabs() {
    $('nx-tab-trace').href = link('trace', state.player || '');
    $('nx-tab-glossary').href = link('glossary');
    setTabs($('nx-tabs'), 'nx-tab-' + state.view);
    VIEWS.forEach(function (v) { var el = $('nx-view-' + v); if (el) el.hidden = v !== state.view; });
    $('nx-settings-wrap').hidden = state.view === 'glossary';
  }

  function route() {
    if (!isNumbersHash()) { setArea('writing'); return; }
    setArea('numbers');
    var r = parse();
    state.view = r.view;
    if (r.view === 'glossary') { syncSubTabs(); showGlossary(r.arg); return; }
    syncSubTabs();
    ensureLoaded(r.query).then(function () { if (parse().view === r.view) render(r); }, function () {});
  }

  function render(r) {
    if (!r.canonical) { history.replaceState(null, '', link('trace', state.player || '')); r = parse(); }
    if (r.view === 'trace' && r.arg) {
      var k = +r.arg;
      if (byKey[k]) state.player = k;
      else if (state.player) { history.replaceState(null, '', link('trace', state.player)); r = parse(); }
    }
    if (!r.query) history.replaceState(null, '', location.hash + state.query);
    syncSubTabs();
    var p = byKey[state.player];
    var key = 'trace|' + loadedQuery + '|' + state.player;
    if (key === lastRendered) return;
    lastRendered = key;
    if (p) {
      $('tr-pick').value = p.name;
      quickPicks($('tr-quick'), 'trace');
      renderTrace(p);
      $('nx-live').textContent = 'Trace: ' + p.name + ' selected, DDF Value ' + f1(p.ddf) + '.';
    }
  }

  function init() {
    wireTabKeys($('learn-area-tabs'));
    wireTabKeys($('nx-tabs'));
    wirePicker($('tr-pick'), 'trace');
    $('tr-copy-link').addEventListener('click', function () { copy(permalink('trace', state.player), this); });
    ['set-scoring', 'set-teams', 'set-sf'].forEach(function (id) { $(id).addEventListener('change', changeSettings); });
    window.addEventListener('hashchange', route);
    if (LE()) LE().onRebuild(function () { snap = null; loadedQuery = null; loading = null; lastRendered = ''; if (isNumbersHash()) route(); });
    route();
  }

  window.DDFNumbers = { isNumbersHash: isNumbersHash, snapshot: function () { return snap; }, refresh: function () { snap = null; loadedQuery = null; loading = null; lastRendered = ''; if (isNumbersHash()) route(); } };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
