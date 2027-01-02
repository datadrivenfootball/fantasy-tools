/* DDF engine, public adapter (JEG-1905; spec docs/public-build-spec.md section 4). The public build swaps it in for
 * ddf-engine.js. It is never in the private build_root_pages.ROOT_FILES and never published under /next/
 * (build_next_preview.PUBLIC_ONLY). It serves pre-built DDF-only tables through the same window.DDF.engine API the
 * v9 public stand-in (JEG-1730 v9 wireframe, engine/ddf-engine-public.js) served, with two differences:
 *   - values follow the settings: apply() loads the table for those settings (data/<cell>.json);
 *   - no position emphasis (v5, 2026-11-30: an invented concept).
 * No value math here. docs/public-data.md describes the files.
 *
 * Data (relative to the page, or window.DDF_PUBLIC_DATA):
 *   data/grid.json     {v, build, as_of, week, prior_week, held, stamp, cells:[cell id], mkt_basis, notice, ddf_basis, prior_note}
 *   data/players.json  {v, build, fields:[key, name, pos, team, status], rows}
 *   data/<cell>.json   {v, cell, build, as_of, week, fields, alloc, bench_share, rows}
 *                      rows: [key, ddf, tier, prior, agr ('h'|'m'|'l'), mkt, vaw, sd, low, mkt_sd]
 * Cell id (the answers rule): <scoring>-<teams>-sf<n>-q<n>w<n>f<n>-b<n>, RB 2 and TE 1 fixed. Settings outside the
 * grid (Q2 A, 2026-12-10) go to the public endpoint below; meanwhile status() is 'working' ("Working out the numbers"),
 * and no player has a value. When no table comes, status() is 'unavailable' and its message says why (JEG-2161); site.js
 * shows both messages where a page has a [data-ddf-values-state] element, and styles.css hides what needs values.
 *
 * Server: window.DDF.publicServer (docs/public-endpoint.md)
 *   cell({settings, week, ddfBasis}, signal)  Promise<a data/<cell>.json document | null>   (op=cell, JEG-2161)
 *       null = there are no values for this league (it is not one we price, or no address is set: then no request is made).
 *       A rejection = the values did not load: no answer in time, a busy or failing server, or a server on another week or
 *       DDF Value basis than data/grid.json. The page never mixes two weeks.
 *       signal is aborted when the reader moves on or time runs out; the promise must then reject.
 *   agreement({cell, trades:[{give:[key], get:[key]}]})  Promise<['h'|'m'|'l'|null, ...]>   (op=agreement: JEG-1993, null here)
 *
 * Storage (the same keys the site's other scripts read):
 *   localStorage ddf.v2.league-settings   {v:1, scoring, teams, roster}
 *   localStorage ddf-v2-value-overrides   {v:2, basis:{mode:'default'}, values:{player_key: n | {type:'adjustment', delta}}, names}
 *   sessionStorage ddf-v2-link-state      a shared link's overrides for this tab
 *   localStorage ddf.v2.workspaces        the saved league (read only)
 *
 * API: window.DDF.engine (tests/node/public_engine_parity_check.cjs pins the list)
 *   ready                 Promise<controls>, after the first table loaded (or it is known that there is none)
 *   arrived               ready for a page that has shown its error already: resolves, never rejects (ddf-engine.js, JEG-2205)
 *   leagueReady           Promise<controls>, as soon as the names, grid.json and the reader's league are in. Forms and name
 *                         lists wait for this one: a table can take SERVER_LIMIT_MS (JEG-2161)
 *   controls()            the value-controls object (read-only use; settings go through apply), null before leagueReady
 *   players()             page records for every priced player, cached per rebuild; player(key) one record
 *   settings()            {scoring, teams, roster:{QB,RB,WR,TE,FLEX,SUPERFLEX,BENCH,K,DST}}
 *   apply(partial)        scoring / teams / superflex / superflexSlots / roster; saved; loads that table
 *   applyVisit(partial)   the same for this visit only, never saved
 *   endVisit()            back to the reader's own league (saved, or their chat link's)
 *   meta()                {buildTag, builtAt (the data's own time, ISO), asOf (the date, YYYY-MM-DD, as the private engine), week, priorWeek, stamp, held, mktBasis, notice, ddfBasis, ddfNotice, ddfLabel, ddfText}  (mktBasis 'projections' and the
 *                         notice that says Market Consensus switched to projection-based values; JEG-1908 shows it. ddfBasis is grid.json
 *                         ddf_basis; ddfNotice and ddfLabel are null and ddfText {} unless it is 'projections': JEG-2063 / JEG-2102,
 *                         site.js shows them)
 *   status()              {state:'ready'|'working'|'unavailable', cell, message, action}  (message: the words a page shows, null
 *                         when ready; action: {href, text}, a link to show after them, or null: League settings, only when
 *                         the league with no values is the reader's own, not one a page link brought)
 *   on(fn)                fn() after every rebuild and status change; returns an unsubscribe
 *   overrides.*           all, get, set, remove, clear, count, replaceAll, session
 *   basis() / setBasis()  always {mode:'default'}; setBasis is a no-op kept for callers
 *   basisInfo()           {isDefault:true, mode:'default', label:'DDF Value', percents:{}, sourceStates:[]}
 *   tradeAgreement(giveKeys, getKeys)  'high'|'medium'|'low' from the server, or null (none yet, or no server)
 *   priorWeek()           Promise<{available, values:{key: prior DDF Value}, currentValues:{key: DDF Value}, priorWeek, currentWeek}>
 *   league()              {name, teams:[{id,name,keys:Set}], mine:id|null} from the saved league, or null
 *   buildHref({give,get,partner}), defaultRoster(), defaultTeams(), rosterText(r), isStandardRoster()
 *
 * Record: {key, n, pos, team, ddf, base, ov, ovSpec, tier, prior, chg, consensus, perceived, vaw, lowConfidence, est:{}, row}.
 *   ddf = the value every page uses (your override when set); base = DDF Value before your override; prior = last
 *   week's DDF Value; consensus = player Agreement ('high'|'medium'|'low'); perceived = Market Consensus (null with
 *   fewer than 2 projection inputs).
 * Row (controls().getAllRows()): {player_key, name, pos, team, offRosterStatus, values:{ddf_value, perceived}, estimated:{}, missingReasons:{},
 *   ddfTier, ddfPrior, ddfPipelineValue, valueOverride, valueOverrideSpec, ddfLowConfidence, consensus, vaw, ddfNoise,
 *   perceivedNoise}. ddfNoise and perceivedNoise are the finder's DDF-side and market-side noise (Q7 A).
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var DATA = typeof window.DDF_PUBLIC_DATA === "string" ? window.DDF_PUBLIC_DATA : "data/";
  var POSITIONS = ["QB", "RB", "WR", "TE"];
  var LEAGUE_KEY = "ddf.v2.league-settings";
  var OV_KEY = "ddf-v2-value-overrides";
  var LINK_KEY = "ddf-v2-link-state";
  var WS_KEY = "ddf.v2.workspaces";
  var SF_SLOTS_MAX = 2;
  var ROSTER_BOUNDS = {QB: [1, 5], RB: [1, 5], WR: [1, 5], TE: [1, 5], FLEX: [0, 5], SUPERFLEX: [0, 2], BENCH: [0, 14], K: [0, 2], DST: [0, 2]};
  var ROW_FIELDS = ["key", "ddf", "tier", "prior", "agr", "mkt", "vaw", "sd", "low", "mkt_sd"];
  var CELL_KEYS = ["v", "cell", "build", "as_of", "week", "fields", "alloc", "bench_share", "rows"];
  var AGREEMENT = {h: "high", m: "medium", l: "low"};
  var WORKING_TEXT = "Working out the numbers";
  var FAILED_TEXT = "The player values did not load. Reload the page to try again.";
  var SETTINGS_ACTION = {href: "settings.html", text: "Check your league settings"};
  var finite = function (v) { return typeof v === "number" && isFinite(v); };
  var round1 = function (v) { return Math.round(v * 10) / 10; };
  var clone = function (o) { return JSON.parse(JSON.stringify(o)); };
  var DEFAULT_ROSTER = {QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 7, K: 1, DST: 1};
  var DEFAULTS = {scoring: "ppr", teams: 12, roster: clone(DEFAULT_ROSTER)};

  /* The endpoint's address: config/public_build/manifest.json addresses.values_url, empty until it is set. */
  var VALUES_URL = "{{public.values_url}}";
  /* A lineup is changed one spot at a time: only the one the reader stops on is asked for. Then the server has until
     SERVER_LIMIT_MS, so a page never stays on WORKING_TEXT. */
  var SERVER_WAIT_MS = 300, SERVER_LIMIT_MS = 15000;
  function askCell(o, signal) {
    if (!/^https:\/\//.test(VALUES_URL)) return Promise.resolve(null);
    var s = o.settings, r = s.roster;
    var q = new URLSearchParams({op: "cell", scoring: s.scoring, teams: s.teams, qb: r.QB, rb: r.RB, wr: r.WR, te: r.TE,
      flex: r.FLEX, superflex: r.SUPERFLEX, bench: r.BENCH});
    if (Number.isInteger(o.week)) q.set("week", o.week);
    if (o.ddfBasis) q.set("ddf_basis", o.ddfBasis);
    return new Promise(function (resolve) { setTimeout(resolve, SERVER_WAIT_MS); }).then(function () {
      return fetch(VALUES_URL + "?" + q, {signal: signal, credentials: "omit"});
    }).then(function (res) {
      if (res.status === 400 || res.status === 422) return null;
      if (!res.ok) throw new Error("values: HTTP " + res.status);
      return res.json();
    });
  }
  if (!DDF.publicServer) {
    DDF.publicServer = {
      cell: askCell,
      agreement: function () { return Promise.resolve(null); }
    };
  }

  /* store: "localStorage" or "sessionStorage", by name: with storage blocked, reading the property itself throws. The page
     then works for the visit, with the standard league. */
  function readJSON(store, key) { try { return JSON.parse(window[store].getItem(key) || "null"); } catch (e) { return null; } }
  function writeJSON(store, key, value) { try { window[store].setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; } }
  function fetchJSON(name) {
    return fetch(DATA + name).then(function (res) {
      if (!res.ok) throw new Error(name + ": HTTP " + res.status);
      return res.json();
    });
  }

  /* ---- data ---- */
  var GRID = null, CELLS = new Set(), NAMES = [], BY_KEY = new Map(), tables = new Map();
  var current = null;                 /* the table for the settings now in use, or null while working / unavailable */
  var status = {state: "working", cell: null, message: WORKING_TEXT, action: null};
  var loadSeq = 0, asking = null;     /* asking: the server request in flight (an AbortController), if any */
  var loading = null;                 /* {key, done}: the table being loaded, if any; done never rejects */

  function validCell(doc) {
    return doc && typeof doc === "object" && Object.keys(doc).join() === CELL_KEYS.join() && Array.isArray(doc.rows)
      && Array.isArray(doc.fields) && doc.fields.join() === ROW_FIELDS.join();
  }
  function indexCell(doc) {
    var at = {}, byKey = new Map();
    ROW_FIELDS.forEach(function (f, i) { at[f] = i; });
    doc.rows.forEach(function (r) {
      byKey.set(String(r[at.key]), {ddf: finite(r[at.ddf]) ? r[at.ddf] : null, tier: r[at.tier] || null,
        prior: finite(r[at.prior]) ? r[at.prior] : null, consensus: AGREEMENT[r[at.agr]] || "medium",
        perceived: finite(r[at.mkt]) ? r[at.mkt] : null, vaw: finite(r[at.vaw]) ? r[at.vaw] : null,
        sd: finite(r[at.sd]) ? r[at.sd] : 0, low: r[at.low] === 1, mktSd: finite(r[at.mkt_sd]) ? r[at.mkt_sd] : 0});
    });
    return {doc: doc, byKey: byKey};
  }

  /* ---- state ---- */
  var league = {scoring: DEFAULTS.scoring, teams: DEFAULTS.teams, roster: clone(DEFAULTS.roster)};
  var state = {values: {}, names: {}, basis: {mode: "default"}, session: false};
  var rows = null, cache = null, listeners = [];

  function normalizeEntry(entry) {
    var VL = window.DDFValueLink;
    if (VL && VL.normalizeEntry) return VL.normalizeEntry(entry);
    if (entry && typeof entry === "object" && entry.type === "adjustment") return finite(+entry.delta) ? {type: "adjustment", delta: +entry.delta} : null;
    var n = Number(entry);
    return finite(n) ? Math.min(100, Math.max(0, round1(n))) : null;
  }

  /* ---- rows (what controls().getAllRows() returns) ---- */
  function buildRows() {
    if (rows) return rows;
    var table = current ? current.byKey : null;
    rows = NAMES.map(function (p) {
      var c = table ? table.get(p.key) : null;
      var base = c ? c.ddf : null;
      var entry = Object.prototype.hasOwnProperty.call(state.values, p.key) ? state.values[p.key] : null;
      var value = base;
      if (table && entry !== null && entry !== undefined) {
        value = typeof entry === "number" ? entry : (base === null ? null : Math.min(100, Math.max(0, base + entry.delta)));
      }
      var ov = table && entry !== null && entry !== undefined;
      return {player_key: Number(p.key), name: p.n, pos: p.pos, team: p.team, offRosterStatus: p.status,
        values: {ddf_value: value, perceived: c ? c.perceived : null}, estimated: {}, missingReasons: {},
        ddfTier: c ? c.tier : null, ddfPrior: c && !(GRID && GRID.prior_note) ? c.prior : null, ddfPipelineValue: base,
        valueOverride: ov ? value : null, valueOverrideSpec: ov ? entry : null,
        ddfLowConfidence: c ? c.low : false, consensus: c ? c.consensus : null, vaw: c ? c.vaw : null,
        ddfNoise: c ? c.sd : 0, perceivedNoise: c ? c.mktSd : 0};
    });
    return rows;
  }
  function record(row) {
    var v = row.values.ddf_value;
    return {
      key: String(row.player_key), n: row.name, pos: row.pos, team: row.team || "",
      ddf: finite(v) ? v : null, base: finite(row.ddfPipelineValue) ? row.ddfPipelineValue : (finite(v) ? v : null),
      ov: row.valueOverride !== null, ovSpec: row.valueOverrideSpec,
      tier: row.ddfTier || null, prior: row.ddfPrior, chg: finite(v) && finite(row.ddfPrior) ? v - row.ddfPrior : null,
      consensus: row.consensus, perceived: finite(row.values.perceived) ? row.values.perceived : null, vaw: row.vaw,
      lowConfidence: row.ddfLowConfidence, est: {}, row: row
    };
  }
  function build() {
    if (cache) return cache;
    var list = buildRows().map(record).filter(function (p) { return p.ddf !== null; });
    cache = {list: list, byKey: new Map(list.map(function (p) { return [p.key, p]; }))};
    return cache;
  }
  /* JEG-1505: the players in players.json with no row in the table in use, by name, as ddf-engine.js unpriced(): for search
     boxes and pick lists only, never in players() or player(). DDF Value is 0; their status is on the row. */
  function unpriced() {
    if (!current) return [];
    build();
    if (!cache.unpriced) {
      cache.unpriced = buildRows().filter(function (r) { return !cache.byKey.has(String(r.player_key)); }).map(function (r) {
        var p = record(Object.assign({}, r, {values: {ddf_value: 0, perceived: null}, ddfPipelineValue: 0}));
        p.ddf = p.base = 0; p.ov = false; p.ovSpec = null;   // a saved override on him is ignored, as before
        p.unpriced = true; p.why = "";
        return p;
      }).sort(function (a, b) { return a.n.localeCompare(b.n); });
    }
    return cache.unpriced;
  }
  function changed() {
    rows = null; cache = null;
    try { window.dispatchEvent(new CustomEvent("trade-value-rows-change")); } catch (e) { /* old browsers */ }
    listeners.slice().forEach(function (fn) { try { fn(); } catch (e) { console.error(e); } });
  }
  /* Kickers and defenses are left out: they do not change which table a league needs. */
  function noTableText() {
    return "We do not have player values for this league setup: " + league.teams + " teams, "
      + rosterText(Object.assign(rosterShape(), {K: 0, DST: 0})) + ".";
  }
  /* 'unavailable' is one of two things: a league outside the grid that has no table (noTable), or values that did not load
     (a file, or the server's answer), where checking the league settings would not help and a reload can. */
  function setStatus(next, cell, noTable) {
    status = {state: next, cell: cell || null,
      message: next === "working" ? WORKING_TEXT : next === "ready" ? null : noTable ? noTableText() : FAILED_TEXT,
      action: noTable && !visiting() ? SETTINGS_ACTION : null};
    try { document.documentElement.setAttribute("data-ddf-values", next); } catch (e) { /* no document */ }
    try { window.dispatchEvent(new CustomEvent("ddf-values-state", {detail: clone(status)})); } catch (e) { /* old browsers */ }
  }

  /* ---- league settings ---- */
  function rosterShape() { return clone(league.roster); }
  function settings() { return {scoring: league.scoring, teams: league.teams, roster: rosterShape()}; }
  function setRosterSpot(k, n) {
    if (!ROSTER_BOUNDS[k]) throw new Error("Unknown roster spot " + k);
    n = Number(n);
    if (!Number.isInteger(n)) throw new Error("Roster spots are whole numbers");
    league.roster[k] = Math.min(ROSTER_BOUNDS[k][1], Math.max(ROSTER_BOUNDS[k][0], n));
  }
  function setScoring(s) { if (["standard", "half_ppr", "ppr"].indexOf(s) < 0) throw new Error("Unknown scoring"); league.scoring = s; }
  function setTeams(t) {
    t = Number(t);
    if (!Number.isInteger(t) || t < 2 || t > 40) throw new Error("Unknown team count");
    league.teams = t;
  }
  /* The answers rule. null = outside the grid (the server prices it). */
  function cellIdOf(s) {
    var r = s.roster;
    if (r.RB !== 2 || r.TE !== 1) return null;
    var id = s.scoring + "-" + s.teams + "-sf" + r.SUPERFLEX + "-q" + r.QB + "w" + r.WR + "f" + r.FLEX + "-b" + r.BENCH;
    return CELLS.has(id) ? id : null;
  }
  var defaultsText = JSON.stringify({v: 1, scoring: DEFAULTS.scoring, teams: DEFAULTS.teams, roster: DEFAULTS.roster});
  // JEG-1728: a league read while another one is being edited waits for Next or Looks right (connect-entry.js waitForNext).
  // Until then its settings are on its own record (ddf:pasted settingsWait), for this tab only: they price every page here,
  // a change to them is kept there, and the saved settings stay the saved league's.
  function waitingRecord() { var p = readJSON("sessionStorage", "ddf:pasted"); return p && p.settingsWait ? p : null; }
  function tabLeague() { var p = waitingRecord(); return p ? p.settingsWait : chatLeague(); }
  function saveSettings() {
    var waiting = waitingRecord();
    if (waiting) { waiting.settingsWait = settings(); writeJSON("sessionStorage", "ddf:pasted", waiting); return; }
    var text = JSON.stringify({v: 1, scoring: league.scoring, teams: league.teams, roster: rosterShape()});
    try {
      if (text === defaultsText) localStorage.removeItem(LEAGUE_KEY);
      else localStorage.setItem(LEAGUE_KEY, JSON.stringify(Object.assign(JSON.parse(text), {savedAt: Date.now()})));
    } catch (e) { /* the settings still apply for this visit */ }
  }
  function applySaved(saved) {
    league = {scoring: DEFAULTS.scoring, teams: DEFAULTS.teams, roster: clone(DEFAULTS.roster)};
    if (!saved || saved.v !== 1) return;
    var attempt = function (fn) { try { fn(); } catch (e) { /* a part this engine does not accept is skipped */ } };
    if (saved.scoring) attempt(function () { setScoring(saved.scoring); });
    if (saved.teams) attempt(function () { setTeams(saved.teams); });
    Object.keys(saved.roster || {}).forEach(function (k) { attempt(function () { setRosterSpot(k, saved.roster[k]); }); });
    /* Saved position emphasis (shares) is ignored: the public site has none (Jeremy, 2026-11-30). */
  }
  /* The reader's own league: the one saved here, or the one their chat link carries through this tab (League settings shows
     it). A page link's league (#route?scoring=..) is someone else's: its lineup is not in the reader's League settings. */
  function applyOwn() {
    applySaved(readJSON("localStorage", LEAGUE_KEY));
    var own = tabLeague();
    if (own) setLeague(own, function (fn) { try { fn(); } catch (e) { /* skipped */ } });
  }
  function visiting() {
    var used = league, lineup = function () { return JSON.stringify([league.scoring, league.teams, Object.assign(rosterShape(), {K: 0, DST: 0})]); };
    var now = lineup();
    applyOwn();
    var own = lineup();
    league = used;
    return now !== own;
  }
  function endVisit() {
    if (visiting()) { applyOwn(); if (GRID) loadTable(); }
    return settings();
  }
  function superflexOf(partial) {
    var n = Number(partial.superflexSlots);
    if (partial.superflexSlots !== undefined && partial.superflexSlots !== null && Number.isInteger(n) && n >= 0) return Math.min(SF_SLOTS_MAX, n);
    if (typeof partial.superflex === "boolean") return partial.superflex ? 1 : 0;
    return null;
  }
  function setLeague(partial, run) {
    var sf = superflexOf(partial);
    if (partial.scoring) run(function () { setScoring(partial.scoring); });
    if (partial.teams) run(function () { setTeams(partial.teams); });
    if (sf !== null) run(function () { setRosterSpot("SUPERFLEX", sf); });
    Object.keys(partial.roster || {}).forEach(function (k) { run(function () { setRosterSpot(k, partial.roster[k]); }); });
  }

  /* The server's table for a league outside the grid, or null. It must be for the week this page's own files are for. */
  function serverTable(s) {
    var ask = asking = new AbortController();
    var timer = setTimeout(function () { ask.abort(); }, SERVER_LIMIT_MS);
    return Promise.resolve().then(function () {
      return DDF.publicServer.cell({settings: s, week: weekOf(GRID), ddfBasis: GRID.ddf_basis || null}, ask.signal);
    }).then(function (doc) {
      if (!doc) return null;
      if (!validCell(doc)) throw new Error("values: not a table");
      if (weekOf(doc) !== weekOf(GRID)) throw new Error("values: week " + doc.week + ", not " + GRID.week);
      return doc;
    }).finally(function () { clearTimeout(timer); });
  }
  function weekOf(doc) { return Number.isInteger(doc.week) ? doc.week : null; }

  /* Load the table for the settings now in use. A table already loaded applies at once; otherwise the status is
     'working' (no values) until it arrives. A late answer for settings no longer in use is dropped. Kickers and defenses
     do not change a table, so a change to them keeps the table, or the load in flight. */
  function loadTable() {
    var s = settings(), id = cellIdOf(s);
    var key = id || "server:" + JSON.stringify([s.scoring, s.teams, Object.assign(s.roster, {K: 0, DST: 0})]);
    if (loading && loading.key === key) { changed(); return loading.done; }
    var seq = ++loadSeq;
    if (asking) asking.abort();
    asking = loading = null;
    if (tables.has(key)) {
      current = tables.get(key);
      setStatus("ready", current.doc.cell);
      changed();
      return Promise.resolve(true);
    }
    current = null;
    setStatus("working", id);
    changed();
    var done = (id ? fetchJSON(id + ".json") : serverTable(s)).then(function (doc) {
      if (seq !== loadSeq) return false;
      loading = null;
      if (!validCell(doc)) { setStatus("unavailable", id, !id); changed(); return false; }
      var t = indexCell(doc);
      tables.set(key, t);
      current = t;
      setStatus("ready", doc.cell);
      changed();
      return true;
    }, function (e) {
      if (seq !== loadSeq) return false;
      loading = null;
      console.error(e);
      setStatus("unavailable", id);
      changed();
      return false;
    });
    loading = {key: key, done: done};
    return done;
  }
  /* Resolves when no table is being loaded, also when the league changed on the way. */
  function settled() { return loading ? loading.done.then(settled) : Promise.resolve(); }
  function apply(partial) {
    partial = partial || {};
    setLeague(partial, function (fn) { fn(); });
    saveSettings();
    if (GRID) loadTable();
    return settings();
  }
  function applyVisit(partial) {
    partial = partial || {};
    setLeague(partial, function (fn) { try { fn(); } catch (e) { /* skipped */ } });
    if (GRID) loadTable();
    return settings();
  }
  /* The settings in use in this tab, read again: the saved ones, then the tab's own league. */
  function reload() { applyOwn(); if (GRID) loadTable(); }
  function defaultRoster() { return clone(DEFAULTS.roster); }
  function defaultTeams() { return DEFAULTS.teams; }
  function isStandardRoster() {
    var base = DEFAULTS.roster, cur = league.roster;
    return Object.keys(base).every(function (k) { return cur[k] === base[k]; });
  }
  function rosterText(r) {
    var parts = [["QB", "QB"], ["RB", "RB"], ["WR", "WR"], ["TE", "TE"], ["FLEX", "FLEX"], ["SUPERFLEX", "SUPERFLEX"], ["K", "K"], ["DST", "DEF"]]
      .filter(function (x) { return r[x[0]] > 0; }).map(function (x) { return r[x[0]] + " " + x[1]; });
    return parts.concat([r.BENCH + " bench"]).join(", ");
  }

  /* An old link's league (#route?scoring=..&teams=..&roster=..) applies for this visit. */
  var HASH_ROSTER = {QB: "QB", RB: "RB", WR: "WR", TE: "TE", FLEX: "FLEX", SF: "SUPERFLEX", BN: "BENCH"};
  function hashLeague() {
    var q = location.hash.indexOf("?");
    if (q < 0 || /^#s=/.test(location.hash)) return null;
    var params = new URLSearchParams(location.hash.slice(q + 1)), out = {};
    if (["standard", "half_ppr", "ppr"].indexOf(params.get("scoring")) < 0) return null;
    out.scoring = params.get("scoring");
    var teams = Number(params.get("teams"));
    if (Number.isInteger(teams) && teams >= 2 && teams <= 40) out.teams = teams;
    var roster = {};
    String(params.get("roster") || "").split(".").forEach(function (part) {
      var m = /^([A-Z]+)(\d+)$/.exec(part);
      if (m && HASH_ROSTER[m[1]]) roster[HASH_ROSTER[m[1]]] = Number(m[2]);
    });
    if (Object.keys(roster).length) out.roster = roster;
    return out;
  }
  /* A chat link's league (sessionStorage ddf:league) prices every page in the tab the same way, for the visit. */
  function chatLeague() {
    var st = readJSON("sessionStorage", "ddf:league");
    var s = st && st.settings;
    if (!s || ["standard", "half_ppr", "ppr"].indexOf(s.scoring) < 0 || !Array.isArray(s.slots) || s.slots.length !== 6) return null;
    var keys = ["QB", "RB", "WR", "TE", "FLEX", "BENCH"], roster = {};
    keys.forEach(function (k, i) { if (Number.isInteger(s.slots[i])) roster[k] = s.slots[i]; });
    roster.SUPERFLEX = !s.superflex ? 0 : (Number(s.superflexSlots) === SF_SLOTS_MAX ? SF_SLOTS_MAX : 1);
    var kd = DDF.link && DDF.link.kdefSlots ? DDF.link.kdefSlots(s) : {K: 1, DST: 1};
    roster.K = kd.K; roster.DST = kd.DST;
    return {scoring: s.scoring, teams: Number(s.teams), roster: roster};
  }

  /* ---- overrides (shared with the site's other pages through the same keys) ---- */
  function nameOf(key) { var p = BY_KEY.get(String(key)); return p ? p.n : (state.names[key] || null); }
  function mirrorMap() {
    var byName = {};
    Object.keys(state.values).forEach(function (k) {
      var name = nameOf(k), row = cache && cache.byKey.get(k), entry = state.values[k];
      var value = typeof entry === "number" ? entry : (row && finite(row.ddf) ? row.ddf : null);
      if (name && finite(value)) byName[name] = round1(value);
    });
    return byName;
  }
  function mirror() {
    if (!DDF.overrides || !DDF.overrides.replace) return;
    DDF.overrides.replace(mirrorMap());
  }
  function stripLinkContext() {
    var q = location.hash.indexOf("?");
    if (q < 0) return;
    var params = new URLSearchParams(location.hash.slice(q + 1));
    ["valuecontext", "basis", "ov"].forEach(function (k) { params.delete(k); });
    var rest = params.toString();
    try { history.replaceState(history.state, "", location.pathname + location.search + location.hash.slice(0, q) + (rest ? "?" + rest : "")); }
    catch (e) { /* the address keeps the link */ }
  }
  function save() {
    if (state.session) {
      state.session = false;
      try { sessionStorage.removeItem(LINK_KEY); } catch (e) { /* nothing stored */ }
      stripLinkContext();
    }
    writeJSON("localStorage", OV_KEY, {v: 2, basis: {mode: "default"}, values: state.values, names: state.names});
  }
  function push() { changed(); build(); mirror(); }
  function load() {
    var saved = readJSON("localStorage", OV_KEY);
    state.values = {}; state.names = {}; state.session = false;
    if (saved && (saved.v === 1 || saved.v === 2) && saved.values && typeof saved.values === "object") {
      Object.keys(saved.values).forEach(function (k) { var e = normalizeEntry(saved.values[k]); if (e !== null) state.values[k] = e; });
      state.names = saved.names && typeof saved.names === "object" ? saved.names : {};
    }
    var link = readJSON("sessionStorage", LINK_KEY);
    if (link && typeof link === "object") {
      state.session = true;
      if (link.ours || link.replace) state.values = {};
      if (link.values) Object.keys(link.values).forEach(function (k) { var e = normalizeEntry(link.values[k]); if (e !== null) state.values[k] = e; });
    }
  }
  function applyLinkContext() {
    var VL = window.DDFValueLink, q = location.hash.indexOf("?");
    if (!VL || !VL.readValueContext || q < 0) return false;
    var link;
    try { link = VL.readValueContext(new URLSearchParams(location.hash.slice(q + 1))); } catch (e) { return false; }
    if (!link || !link.present || (link.complete && link.unread && link.unread.length)) return false;
    var sig = (link.complete ? "full:" : "") + (link.ovText || "");
    var stored = readJSON("sessionStorage", LINK_KEY);
    if (stored && stored.sig === sig) return false;
    state.session = true;
    if (link.complete) state.values = {};
    if (link.overrides) Object.keys(link.overrides).forEach(function (k) { var e = normalizeEntry(link.overrides[k]); if (e !== null) state.values[k] = e; });
    writeJSON("sessionStorage", LINK_KEY, {sig: sig, values: state.values, replace: true});
    return true;
  }
  var LINK_TOKEN = /(^#|&)s=/;
  function importLinked() {
    var named = DDF.overrides && DDF.overrides.get ? DDF.overrides.get() : {};
    var names = Object.keys(named || {});
    if (!names.length || JSON.stringify(named) === JSON.stringify(mirrorMap())) return false;
    var byName = new Map(NAMES.map(function (p) { return [p.n, p.key]; }));
    var values = {}, labels = {};
    names.forEach(function (n) {
      var key = /^\d+$/.test(n) ? n : byName.get(n);
      var e = normalizeEntry(named[n]);
      if (key && e !== null) { values[key] = e; labels[key] = nameOf(key) || n; }
    });
    if (!Object.keys(values).length) return false;
    state.values = values; state.names = labels; state.session = true;
    writeJSON("sessionStorage", LINK_KEY, {sig: "s:" + location.hash.length, values: state.values, replace: true});
    return true;
  }
  var overrides = {
    all: function () { return clone(state.values); },
    get: function (key) { return Object.prototype.hasOwnProperty.call(state.values, String(key)) ? state.values[String(key)] : null; },
    set: function (key, value) {
      var e = normalizeEntry(value);
      if (e === null) return false;
      key = String(key); state.values[key] = e; state.names[key] = nameOf(key) || state.names[key] || "";
      save(); push(); return true;
    },
    remove: function (key) { key = String(key); delete state.values[key]; delete state.names[key]; save(); push(); },
    clear: function () { state.values = {}; state.names = {}; save(); push(); },
    replaceAll: function (map) {
      state.values = {}; state.names = {};
      Object.keys(map || {}).forEach(function (k) { var e = normalizeEntry(map[k]); if (e !== null) { state.values[String(k)] = e; state.names[String(k)] = nameOf(k) || ""; } });
      save(); push();
    },
    count: function () { return Object.keys(state.values).length; },
    session: function () { return state.session; }
  };

  /* ---- prior week ---- */
  function priorWeek() {
    var values = {}, now = {};
    buildRows().forEach(function (r) {
      var k = String(r.player_key);
      if (finite(r.ddfPrior)) values[k] = r.ddfPrior;
      if (finite(r.ddfPipelineValue)) now[k] = r.ddfPipelineValue;
    });
    var prior = GRID && Number.isInteger(GRID.prior_week) ? GRID.prior_week : null;
    var week = current && Number.isInteger(current.doc.week) ? current.doc.week : (GRID ? GRID.week : null);
    var available = Object.keys(values).length > 0;
    return Promise.resolve({available: available, reason: available ? null
      : (GRID && typeof GRID.prior_note === "string" && GRID.prior_note) || "no prior week at these settings", series: "ddf_value",
      values: values, currentValues: now, priorWeek: prior, currentWeek: week, week: prior});
  }

  /* ---- league rosters (read only) ---- */
  function savedLeague() {
    var data = readJSON("localStorage", WS_KEY);
    if (!data || data.v !== 1 || !Array.isArray(data.workspaces)) return null;
    var ws = data.workspaces.find(function (w) { return w && w.id === data.activeId; }) || data.workspaces[0];
    if (!ws || !Array.isArray(ws.teams) || !ws.teams.length) return null;
    var teams = ws.teams.map(function (t, i) {
      t = t || {};   // a damaged saved league still loads
      return {id: String(t.id), name: String(t.name || ("Team " + (i + 1))),
        keys: new Set((t.entries || []).filter(function (e) { return e && e.key !== undefined && e.key !== null; }).map(function (e) { return String(e.key); }))};
    });
    var mine = teams.some(function (t) { return t.id === String(ws.myTeamId); }) ? String(ws.myTeamId) : null;
    return {name: String(ws.name || "Your league"), teams: teams, mine: mine};
  }

  /* ---- trade Agreement (server only, spec section 4; null until the server answers, or with no server) ---- */
  var agreements = new Map(), asked = new Set(), queue = [], queued = false;
  function tradeKey(cell, give, get) {
    var side = function (keys) { return keys.map(String).sort().join(","); };
    return cell + "|" + side(give) + "|" + side(get);
  }
  function flush() {
    queued = false;
    var batch = queue.splice(0), cell = current ? current.doc.cell : null;
    if (!batch.length || !cell) return;
    Promise.resolve().then(function () {
      return DDF.publicServer.agreement({cell: cell, trades: batch.map(function (t) { return {give: t.give, get: t.get}; })});
    }).then(function (labels) {
      if (!Array.isArray(labels)) return;
      var any = false;
      batch.forEach(function (t, i) { if (AGREEMENT[labels[i]]) { agreements.set(t.key, AGREEMENT[labels[i]]); any = true; } });
      if (any) changed();
    }, function (e) { console.error(e); });
  }
  function tradeAgreement(giveKeys, getKeys) {
    if (!current || !Array.isArray(giveKeys) || !Array.isArray(getKeys) || !giveKeys.length || !getKeys.length) return null;
    var key = tradeKey(current.doc.cell, giveKeys, getKeys);
    if (agreements.has(key)) return agreements.get(key);
    if (!asked.has(key)) {
      asked.add(key);
      queue.push({key: key, give: giveKeys.map(Number), get: getKeys.map(Number)});
      if (!queued) { queued = true; setTimeout(flush, 0); }
    }
    return null;
  }

  var BUILD_PAGE = "build.html";
  function buildHref(o) {
    o = o || {};
    var params = new URLSearchParams();
    var partner = typeof o.partner === "string" && o.partner.trim() ? o.partner.trim() : "";
    if (partner) params.append("partner", partner);
    (o.give || []).forEach(function (p) { params.append("give", p.n); });
    (o.get || []).forEach(function (p) { params.append("get", p.n); });
    var text = params.toString();
    return BUILD_PAGE + (text ? "?" + text : "");
  }
  function meta() {
    var g = GRID || {};
    var ddfBasis = typeof g.ddf_basis === "string" ? g.ddf_basis : null, text = basisText(ddfBasis);
    return {buildTag: g.build || null, builtAt: typeof g.as_of === "string" ? g.as_of : null, asOf: typeof g.as_of === "string" ? g.as_of.slice(0, 10) : null, week: Number.isInteger(g.week) ? g.week : null,
      priorWeek: Number.isInteger(g.prior_week) ? g.prior_week : null, stamp: g.stamp || null, held: g.held === true,
      mktBasis: typeof g.mkt_basis === "string" ? g.mkt_basis : null, notice: typeof g.notice === "string" ? g.notice : null,
      ddfBasis: ddfBasis, ddfNotice: text.page || null, ddfLabel: text.label || null, ddfText: text};
  }
  /* JEG-2063 / JEG-2102 (Jeremy, 2026-12-22 and 2026-12-23): what the site says while DDF Value is on projections
     (grid.json ddf_basis), {} otherwise. The kinds are ddf-engine.js basisText's; this copy names no source. The public
     build has no reader's own basis. */
  function basisText(ddfBasis) {
    if (ddfBasis === null) return {exception: "It can be based on projections in some weeks."};
    if (ddfBasis !== "projections") return {};
    return {
      page: "DDF Value is based on projections right now. Too few weekly trade value lists are still publishing.",
      label: "projection-based",
      exception: "Right now it is based on projections.",
      method: "Right now our method uses projections.",
      movers: "Last week’s numbers here use projections too, so they can differ from what the site showed last week.",
      assumes: "DDF Value uses projections right now.",
      learn: "DDF Value is based on projections right now."
    };
  }

  /* ---- value controls (the subset of the engine's controls the pages and v2 scripts call) ---- */
  function allocation() {
    var a = current ? current.doc.alloc : null;
    if (!a) return [];
    return POSITIONS.map(function (pos) {
      var x = a[pos] || {};
      return {pos: pos, direct: x.direct, superflex: x.superflex, flex: x.flex, bench: x.bench, lineup: x.lineup, rostered: x.rostered};
    });
  }
  /* bench_share ships as a percent at 1 dp (docs/public-data.md); the engine's readout is a share. */
  function benchShare(k) {
    var b = current ? current.doc.bench_share : null;
    return b && finite(b[k]) ? b[k] / 100 : null;
  }
  var lineup = {injuryHistory: "standard", projectionConfidence: "standard", benchShareOverride: null};
  var weeks = {regularSeasonEnd: 14, playoffWeeks: [15, 17]}, optimizeFor = "season";
  function weekNow() { return current && Number.isInteger(current.doc.week) ? current.doc.week : (GRID ? GRID.week : null); }
  var C = {
    isReady: function () { return GRID !== null; },
    getAllRows: function () { return buildRows(); },
    getRows: function () { return buildRows(); },
    getPlayer: function (key) { var k = Number(key); return buildRows().find(function (r) { return r.player_key === k; }) || null; },
    searchPlayers: function (q) {
      q = String(q || "").toLowerCase();
      return buildRows().filter(function (r) { return r.name.toLowerCase().indexOf(q) >= 0; });
    },
    getState: function () {
      return {position: "ALL", scoring: league.scoring, teams: league.teams, valueMode: "default", lockOrder: "ddf_value",
        benchShare: benchShare("overall")};
    },
    getRosterShape: rosterShape,
    setLeague: function (partial) { applyVisit(partial || {}); },
    setScoring: function (s) { setScoring(s); loadTable(); },
    setTeams: function (t) { setTeams(t); loadTable(); },
    setRosterSpot: function (k, n) { setRosterSpot(k, n); loadTable(); },
    getValueInfo: function () { return [{key: "perceived", label: "Market Consensus", week: weekNow(), available: true, active: true, included: true, stale: false, basis: GRID && GRID.mkt_basis || null}]; },
    getAdjustmentWeights: function () { return {allocation: allocation()}; },
    getBenchShare: function () { return benchShare("overall"); },
    getBenchShareReadout: function () {
      return {overall: benchShare("overall"), override: false, overrideValue: null,
        QB: benchShare("QB"), RB: benchShare("RB"), WR: benchShare("WR"), TE: benchShare("TE")};
    },
    getBasis: function () { return {isDefault: true, mode: "default", label: "DDF Value", percents: {}}; },
    setBasis: function () { /* one valuation: nothing to set */ },
    resetBasis: function () { /* one valuation */ },
    getReferenceWeek: weekNow,
    getBuildContentWeek: weekNow,
    getContentWeek: weekNow,
    setContentWeek: function () { /* one week only */ },
    setWeek: function () { /* one week only */ },
    getLeagueWeeks: function () { return clone(weeks); },
    setLeagueWeeks: function (w) { if (w && Number.isInteger(w.regularSeasonEnd)) weeks = {regularSeasonEnd: w.regularSeasonEnd, playoffWeeks: (w.playoffWeeks || weeks.playoffWeeks).slice(0, 2)}; },
    getOptimizeFor: function () { return optimizeFor; },
    setOptimizeFor: function (v) { if (v) optimizeFor = v; },
    getLineupSettings: function () { return clone(lineup); },
    getLineupSettingsDefaults: function () { return {injuryHistory: "standard", projectionConfidence: "standard", benchShareOverride: null}; },
    setLineupSettings: function (diff) { Object.keys(diff || {}).forEach(function (k) { if (k in lineup) lineup[k] = diff[k]; }); },
    getValueOverrides: function () { return clone(state.values); },
    setValueOverrides: function (map) { overrides.replaceAll(map); },
    getPriorWeek: function () { return priorWeek(); },
    redraw: function () { /* the pages draw their own graphs */ }
  };
  if (!window.TradeValueCurveControls) window.TradeValueCurveControls = C;

  function init(grid, players) {
    GRID = grid;
    CELLS = new Set(Array.isArray(grid.cells) ? grid.cells : []);
    var at = {};
    (players.fields || []).forEach(function (f, i) { at[f] = i; });
    NAMES = (players.rows || []).map(function (r) {
      return {key: String(r[at.key]), n: r[at.name], pos: r[at.pos], team: r[at.team] || "", status: r[at.status] || null};
    }).filter(function (p) { return POSITIONS.indexOf(p.pos) >= 0; });
    BY_KEY = new Map(NAMES.map(function (p) { return [p.key, p]; }));
    applyOwn();
    var visit = hashLeague();
    if (visit) setLeague(visit, function (fn) { try { fn(); } catch (e) { /* skipped */ } });
    load();
    applyLinkContext();
    document.addEventListener("ddf:link", function () {
      var arrived = chatLeague();
      if (arrived) applyVisit(arrived);
      if (LINK_TOKEN.test(location.hash) && importLinked()) push();
    });
    window.addEventListener("storage", function (e) {
      if (e.key === OV_KEY && !state.session) { load(); push(); }
      if (e.key === LEAGUE_KEY) reload();
    });
    loadTable();
    return C;
  }
  applyOwn();   // before the files: an early apply() changes the reader's league, never the built-in one
  setStatus("working", null);
  var leagueReady = Promise.all([fetchJSON("grid.json"), fetchJSON("players.json")]).then(function (docs) { return init(docs[0], docs[1]); });
  var ready = leagueReady.then(settled).then(function () {
    if (LINK_TOKEN.test(location.hash)) importLinked();
    build();
    mirror();
    return C;
  });
  ready.catch(function (e) { console.error(e); setStatus("unavailable", null); });

  DDF.engine = {
    ready: ready, leagueReady: leagueReady,
    arrived: new Promise(function (resolve) { ready.then(resolve, function () { /* no later try here: ready says so */ }); }),
    controls: function () { return GRID ? C : null; },   // null until there are names, as in ddf-engine.js
    players: function () { return build().list; },
    player: function (key) { return build().byKey.get(String(key)) || null; },
    unpriced: unpriced,
    settings: settings, defaultRoster: defaultRoster, defaultTeams: defaultTeams, rosterText: rosterText,
    isStandardRoster: isStandardRoster, apply: apply, applyVisit: applyVisit, reload: reload, endVisit: endVisit, meta: meta,
    status: function () { return clone(status); },
    league: savedLeague,
    on: function (fn) { listeners.push(fn); return function () { listeners = listeners.filter(function (f) { return f !== fn; }); }; },
    overrides: overrides,
    basis: function () { return {mode: "default"}; },
    basisInfo: function () { return {isDefault: true, fellBackToDefault: false, mode: "default", label: "DDF Value", percents: {}, sourceStates: []}; },
    setBasis: function () { return C.getBasis(); },
    priorWeek: priorWeek,
    tradeAgreement: tradeAgreement,
    buildHref: buildHref,
    PERCEIVED: [], SOURCES: []
  };
})();
