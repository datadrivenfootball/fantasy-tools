/* DDF engine, public stand-in (JEG-1730). Serves this week's DDF Values (engine/week12-data.js, file name kept from week 12) through the same API the
 * pages call on window.DDF.engine, and a small value-controls object for the pages and v2 scripts that read the rows
 * directly (window.TradeValueCurveControls). DDF fields only: one value, tier, prior-week value and Consensus per player.
 * See engine/README.md for what is real and what is held at the default settings.
 *
 * Storage (the same keys the site's other scripts read):
 *   localStorage ddf.v2.league-settings   {v:1, scoring, teams, roster, emphasis?}
 *   localStorage ddf-v2-value-overrides   {v:2, basis, values:{player_key: n | {type:'adjustment', delta}}, names}
 *   sessionStorage ddf-v2-link-state      a shared link's overrides for this tab
 *   localStorage ddf.v2.workspaces        the saved league (read only here; engine/seed-league.js seeds the example)
 *
 * API: window.DDF.engine
 *   ready                 Promise<controls>
 *   controls()            the value-controls object (read-only use; settings go through apply)
 *   players()             page records (below), cached per rebuild; player(key) one record
 *   settings()            {scoring, teams, roster:{QB,RB,WR,TE,FLEX,SUPERFLEX,BENCH,K,DST}}
 *   apply(partial)        scoring / teams / superflex / superflexSlots / roster; saved; values stay at the default settings
 *   applyVisit(partial)   the same for this visit only, never saved
 *   meta()                {buildTag, asOf, week, priorWeek, stamp}  (stamp null: pages show the week and as-of date, as live does)
 *   on(fn)                fn() after every rebuild; returns an unsubscribe
 *   overrides.*           all, get, set, remove, clear, count, replaceAll, session
 *   basis() / setBasis()  always {mode:'default'}; setBasis is a no-op kept for callers
 *   basisInfo()           {isDefault:true, mode:'default', label:'DDF Value', percents:{}, sourceStates:[]}
 *   emphasis() / setEmphasis({QB,RB,WR,TE})  position emphasis multipliers (1 = default, 0.5 to 1.5), saved
 *   tradeConsensus(giveKeys, getKeys)  'high'|'medium'|'low' for a trade (your keys, their keys; order-insensitive) or null
 *   priorWeek()           Promise<{available, values:{key: prior DDF Value}, currentValues:{key: DDF Value}, priorWeek, currentWeek}>
 *   league()              {name, teams:[{id,name,keys:Set}], mine:id|null} from the saved league, or null
 *   buildHref({give,get,partner}), defaultRoster(), defaultTeams(), rosterText(r), isStandardRoster()
 *
 * Record: {key, n, pos, team, ddf, base, ov, ovSpec, tier, prior, chg, consensus, count, lowConfidence, est:{}, vaw:null,
 *          vawN:0, row}. ddf = the value every page uses (your override when set); base = DDF Value before your override
 *          (after position emphasis); prior = last week's DDF Value; chg = ddf - prior; vaw is null (not served).
 * Row (controls().getAllRows()): {player_key, name, pos, team, values:{ddf_value}, estimated:{}, ddfTier, ddfPrior,
 *          ddfPipelineValue, valueOverride, valueOverrideSpec, ddfCount, ddfLowConfidence, consensus}.
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var DATA = window.DDF_WEEK12 || {meta: {}, players: []};
  var M = DATA.meta || {};
  var POSITIONS = ["QB", "RB", "WR", "TE"];
  var LEAGUE_KEY = "ddf.v2.league-settings";
  var OV_KEY = "ddf-v2-value-overrides";
  var LINK_KEY = "ddf-v2-link-state";
  var WS_KEY = "ddf.v2.workspaces";
  var SF_SLOTS_MAX = 2;
  var EMPHASIS_BOUNDS = [0.5, 1.5];
  var ROSTER_BOUNDS = {QB: [1, 5], RB: [1, 5], WR: [1, 5], TE: [1, 5], FLEX: [0, 5], SUPERFLEX: [0, 2], BENCH: [0, 14], K: [0, 2], DST: [0, 2]};
  var finite = function (v) { return typeof v === "number" && isFinite(v); };
  var round1 = function (v) { return Math.round(v * 10) / 10; };
  var clone = function (o) { return JSON.parse(JSON.stringify(o)); };
  var DEFAULT_ROSTER = Object.assign({QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 7, K: 1, DST: 1}, M.roster || {});
  var DEFAULTS = {scoring: M.scoring || "ppr", teams: M.teams || 12, roster: clone(DEFAULT_ROSTER)};
  var DEFAULT_EMPHASIS = {QB: 1, RB: 1, WR: 1, TE: 1};

  function readJSON(store, key) { try { return JSON.parse(store.getItem(key) || "null"); } catch (e) { return null; } }
  function writeJSON(store, key, value) { try { store.setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; } }

  /* ---- the week's table ---- */
  var F = M.fields || ["key", "n", "pos", "team", "ddf", "tier", "prior", "consensus"];
  var at = {};
  F.forEach(function (f, i) { at[f] = i; });
  var BASE = (DATA.players || []).map(function (a) {
    return {key: String(a[at.key]), n: a[at.n], pos: a[at.pos], team: a[at.team] || "", ddf: finite(a[at.ddf]) ? a[at.ddf] : null,
      tier: a[at.tier] || null, prior: finite(a[at.prior]) ? a[at.prior] : null, consensus: a[at.consensus] || "medium",
      perceived: at.perceived !== undefined && finite(a[at.perceived]) ? a[at.perceived] : null};
  }).filter(function (p) { return POSITIONS.indexOf(p.pos) >= 0; });
  var BY_KEY = new Map(BASE.map(function (p) { return [p.key, p]; }));

  /* ---- state ---- */
  var league = {scoring: DEFAULTS.scoring, teams: DEFAULTS.teams, roster: clone(DEFAULTS.roster)};
  var emphasis = clone(DEFAULT_EMPHASIS);
  var state = {values: {}, names: {}, basis: {mode: "default"}, session: false};
  var rows = null, cache = null, listeners = [];

  function normalizeEntry(entry) {
    var VL = window.DDFValueLink;
    if (VL && VL.normalizeEntry) return VL.normalizeEntry(entry);
    if (entry && typeof entry === "object" && entry.type === "adjustment") return finite(+entry.delta) ? {type: "adjustment", delta: +entry.delta} : null;
    var n = Number(entry);
    return finite(n) ? Math.min(100, Math.max(0, round1(n))) : null;
  }
  function clampEmphasis(w) {
    var out = clone(DEFAULT_EMPHASIS);
    POSITIONS.forEach(function (p) {
      var v = Number(w && w[p]);
      if (finite(v)) out[p] = Math.min(EMPHASIS_BOUNDS[1], Math.max(EMPHASIS_BOUNDS[0], Math.round(v * 100) / 100));
    });
    return out;
  }
  function emphasisEdited() { return POSITIONS.some(function (p) { return Math.abs(emphasis[p] - 1) > 1e-9; }); }

  /* ---- rows (what controls().getAllRows() returns) ---- */
  function buildRows() {
    if (rows) return rows;
    rows = BASE.map(function (p) {
      var base = p.ddf === null ? null : p.ddf * (emphasis[p.pos] || 1);
      var entry = Object.prototype.hasOwnProperty.call(state.values, p.key) ? state.values[p.key] : null;
      var value = base;
      if (entry !== null && entry !== undefined) {
        value = typeof entry === "number" ? entry : (base === null ? null : Math.min(100, Math.max(0, base + entry.delta)));
      }
      return {player_key: Number(p.key), name: p.n, pos: p.pos, team: p.team, values: {ddf_value: value, perceived: p.perceived}, estimated: {}, missingReasons: {},
        ddfTier: p.tier, ddfPrior: p.prior === null ? null : p.prior * (emphasis[p.pos] || 1), ddfPipelineValue: base, valueOverride: entry === null || entry === undefined ? null : value,
        valueOverrideSpec: entry === null || entry === undefined ? null : entry, ddfCount: 1, ddfLowConfidence: false, consensus: p.consensus};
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
      consensus: row.consensus, perceived: finite(row.values.perceived) ? row.values.perceived : null, count: row.ddfCount, lowConfidence: false, est: {}, vaw: null, vawN: 0, row: row
    };
  }
  function build() {
    if (cache) return cache;
    var list = buildRows().map(record).filter(function (p) { return p.ddf !== null; });
    cache = {list: list, byKey: new Map(list.map(function (p) { return [p.key, p]; }))};
    return cache;
  }
  function changed() {
    rows = null; cache = null;
    try { window.dispatchEvent(new CustomEvent("trade-value-rows-change")); } catch (e) { /* old browsers */ }
    listeners.slice().forEach(function (fn) { try { fn(); } catch (e) { console.error(e); } });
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
    league.teams = [8, 10, 12, 14].filter(function (x) { return x >= t; })[0] || 14;
  }
  function snapshot() {
    var snap = {v: 1, scoring: league.scoring, teams: league.teams, roster: rosterShape()};

    return snap;
  }
  var defaultsText = JSON.stringify({v: 1, scoring: DEFAULTS.scoring, teams: DEFAULTS.teams, roster: DEFAULTS.roster});
  function saveSettings() {
    var text = JSON.stringify(snapshot());
    try {
      if (text === defaultsText) localStorage.removeItem(LEAGUE_KEY);
      else localStorage.setItem(LEAGUE_KEY, JSON.stringify(Object.assign(JSON.parse(text), {savedAt: Date.now()})));
    } catch (e) { /* the settings still apply for this visit */ }
  }
  function applySaved(saved) {
    league = {scoring: DEFAULTS.scoring, teams: DEFAULTS.teams, roster: clone(DEFAULTS.roster)};
    emphasis = clone(DEFAULT_EMPHASIS);
    if (!saved || saved.v !== 1) return;
    var attempt = function (fn) { try { fn(); } catch (e) { /* a part this engine does not accept is skipped */ } };
    if (saved.scoring) attempt(function () { setScoring(saved.scoring); });
    if (saved.teams) attempt(function () { setTeams(saved.teams); });
    Object.keys(saved.roster || {}).forEach(function (k) { attempt(function () { setRosterSpot(k, saved.roster[k]); }); });
    /* Saved position emphasis is ignored: the public site has no emphasis control (Jeremy, 2026-11-30), so values stay at DDF defaults. */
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
  function apply(partial) {
    partial = partial || {};
    setLeague(partial, function (fn) { fn(); });
    saveSettings();
    changed();
    return settings();
  }
  function applyVisit(partial) {
    partial = partial || {};
    setLeague(partial, function (fn) { try { fn(); } catch (e) { /* skipped */ } });
    changed();
    return settings();
  }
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
    var st = readJSON(sessionStorage, "ddf:league");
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
    writeJSON(localStorage, OV_KEY, {v: 2, basis: {mode: "default"}, values: state.values, names: state.names});
  }
  function push() { changed(); build(); mirror(); }
  function load() {
    var saved = readJSON(localStorage, OV_KEY);
    state.values = {}; state.names = {}; state.session = false;
    if (saved && (saved.v === 1 || saved.v === 2) && saved.values && typeof saved.values === "object") {
      Object.keys(saved.values).forEach(function (k) { var e = normalizeEntry(saved.values[k]); if (e !== null) state.values[k] = e; });
      state.names = saved.names && typeof saved.names === "object" ? saved.names : {};
    }
    var link = readJSON(sessionStorage, LINK_KEY);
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
    var stored = readJSON(sessionStorage, LINK_KEY);
    if (stored && stored.sig === sig) return false;
    state.session = true;
    if (link.complete) state.values = {};
    if (link.overrides) Object.keys(link.overrides).forEach(function (k) { var e = normalizeEntry(link.overrides[k]); if (e !== null) state.values[k] = e; });
    writeJSON(sessionStorage, LINK_KEY, {sig: sig, values: state.values, replace: true});
    return true;
  }
  var LINK_TOKEN = /(^#|&)s=/;
  function importLinked() {
    var named = DDF.overrides && DDF.overrides.get ? DDF.overrides.get() : {};
    var names = Object.keys(named || {});
    if (!names.length || JSON.stringify(named) === JSON.stringify(mirrorMap())) return false;
    var byName = new Map(BASE.map(function (p) { return [p.n, p.key]; }));
    var values = {}, labels = {};
    names.forEach(function (n) {
      var key = /^\d+$/.test(n) ? n : byName.get(n);
      var e = normalizeEntry(named[n]);
      if (key && e !== null) { values[key] = e; labels[key] = nameOf(key) || n; }
    });
    if (!Object.keys(values).length) return false;
    state.values = values; state.names = labels; state.session = true;
    writeJSON(sessionStorage, LINK_KEY, {sig: "s:" + location.hash.length, values: state.values, replace: true});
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

  /* ---- position emphasis ---- */
  function setEmphasis(w) {
    emphasis = clampEmphasis(Object.assign(clone(emphasis), w || {}));
    saveSettings();
    push();
    return clone(emphasis);
  }

  /* ---- prior week ---- */
  function priorWeek() {
    var values = {}, current = {};
    buildRows().forEach(function (r) {
      var k = String(r.player_key);
      if (finite(r.ddfPrior)) values[k] = r.ddfPrior;
      if (finite(r.ddfPipelineValue)) current[k] = r.ddfPipelineValue;
    });
    return Promise.resolve({available: true, reason: null, series: "ddf_value", values: values, currentValues: current,
      priorWeek: M.priorWeek || null, currentWeek: M.contentWeek || M.week || null, week: M.priorWeek || null});
  }

  /* ---- league rosters (read only) ---- */
  function savedLeague() {
    var data = readJSON(localStorage, WS_KEY);
    if (!data || data.v !== 1 || !Array.isArray(data.workspaces)) return null;
    var ws = data.workspaces.find(function (w) { return w && w.id === data.activeId; }) || data.workspaces[0];
    if (!ws || !Array.isArray(ws.teams) || !ws.teams.length) return null;
    var teams = ws.teams.map(function (t, i) {
      return {id: String(t.id), name: String(t.name || ("Team " + (i + 1))),
        keys: new Set((t.entries || []).filter(function (e) { return e && e.key !== undefined && e.key !== null; }).map(function (e) { return String(e.key); }))};
    });
    var mine = teams.some(function (t) { return t.id === String(ws.myTeamId); }) ? String(ws.myTeamId) : null;
    return {name: String(ws.name || "Your league"), teams: teams, mine: mine};
  }

  /* ---- trade Consensus (precomputed labels for the example league's rosters; null = not computed) ---- */
  var tcSets = null;
  function tcDecode(text) {
    var out = new Set(), at = 0;
    String(text || "").split(",").forEach(function (part) { if (!part) return; at += parseInt(part, 36); out.add(at); });
    return out;
  }
  function tcLoad() {
    if (tcSets) return tcSets;
    var small = DATA.tradeConsensus || null, wide = window.DDF_TRADE_CONSENSUS_WIDE || null;
    tcSets = {rosters: small ? small.rosters : null, teams: {}, wide: !!wide};
    if (!small) return tcSets;
    [small.sets, wide && wide.sets].forEach(function (sets) {
      Object.keys(sets || {}).forEach(function (t) {
        var slot = tcSets.teams[t] = tcSets.teams[t] || {high: new Set(), medium: new Set(), low: new Set()};
        ["high", "medium", "low"].forEach(function (lab) { tcDecode(sets[t][lab]).forEach(function (c) { slot[lab].add(c); }); });
      });
    });
    return tcSets;
  }
  function tradeConsensus(giveKeys, getKeys) {
    if (window.DDF_TRADE_CONSENSUS_WIDE && tcSets && !tcSets.wide) tcSets = null;
    var T = tcLoad(), R = T.rosters;
    if (!R || !Array.isArray(giveKeys) || !Array.isArray(getKeys) || !giveKeys.length || !getKeys.length) return null;
    var give = giveKeys.map(Number), get = getKeys.map(Number);
    var mineList = R.teams[R.mine] || [];
    var mask = function (list, keys) {
      var m = 0;
      for (var i = 0; i < keys.length; i++) { var at = list.indexOf(keys[i]); if (at < 0) return -1; m += Math.pow(2, at); }
      return m;
    };
    var mm = mask(mineList, give);
    if (mm < 0) return null;
    var names = Object.keys(T.teams);
    for (var i = 0; i < names.length; i++) {
      var tm = mask(R.teams[names[i]] || [], get);
      if (tm < 0) continue;
      var code = mm * 8192 + tm, slot = T.teams[names[i]];
      return slot.high.has(code) ? "high" : slot.medium.has(code) ? "medium" : slot.low.has(code) ? "low" : null;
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
    return {buildTag: M.buildTag || null, asOf: M.asOf || null, week: Number.isInteger(M.week) ? M.week : null,
      priorWeek: Number.isInteger(M.priorWeek) ? M.priorWeek : null, stamp: M.stamp || null};
  }

  /* ---- value controls (the subset of the engine's controls the pages and v2 scripts call) ---- */
  function allocation() {
    var base = Array.isArray(M.allocation) ? M.allocation : [];
    var scale = league.teams / (DEFAULTS.teams || 12);
    return base.map(function (a) {
      var out = {};
      Object.keys(a).forEach(function (k) { out[k] = typeof a[k] === "number" ? Math.round(a[k] * scale) : a[k]; });
      return out;
    });
  }
  var lineup = {injuryHistory: "standard", projectionConfidence: "standard", benchShareOverride: null};
  var weeks = {regularSeasonEnd: 14, playoffWeeks: [15, 17]}, optimizeFor = "season";
  var C = {
    isReady: function () { return true; },
    getAllRows: function () { return buildRows(); },
    getRows: function () { return buildRows(); },
    getPlayer: function (key) { var k = Number(key); return buildRows().find(function (r) { return r.player_key === k; }) || null; },
    searchPlayers: function (q) {
      q = String(q || "").toLowerCase();
      return buildRows().filter(function (r) { return r.name.toLowerCase().indexOf(q) >= 0; });
    },
    getState: function () {
      return {position: "ALL", scoring: league.scoring, teams: league.teams, valueMode: "default", lockOrder: "ddf_value",
        benchShare: M.benchShare || null};
    },
    getRosterShape: rosterShape,
    setLeague: function (partial) { setLeague(partial || {}, function (fn) { fn(); }); changed(); },
    setScoring: function (s) { setScoring(s); changed(); },
    setTeams: function (t) { setTeams(t); changed(); },
    setRosterSpot: function (k, n) { setRosterSpot(k, n); changed(); },
    getValueInfo: function () { return [{key: "perceived", label: "Market Consensus", week: M.week || null, available: true, active: true, included: true, stale: false}]; },
    getAdjustmentWeights: function () { return {allocation: allocation()}; },
    getBenchShare: function () { return M.benchShare || null; },
    getBenchShareReadout: function () { return Object.assign({overall: M.benchShare || null, override: false, overrideValue: null}, M.benchShares || {}); },
    getBasis: function () { return {isDefault: true, mode: "default", label: "DDF Value", percents: {}}; },
    setBasis: function () { /* one valuation: nothing to set */ },
    resetBasis: function () { /* one valuation */ },
    getInspection: function () { return null; },
    getReferenceWeek: function () { return M.week || null; },
    getBuildContentWeek: function () { return M.contentWeek || M.week || null; },
    getContentWeek: function () { return M.contentWeek || M.week || null; },
    setContentWeek: function () { /* one week only */ },
    setWeek: function () { /* one week only */ },
    getLeagueWeeks: function () { return clone(weeks); },
    setLeagueWeeks: function (w) { if (w && Number.isInteger(w.regularSeasonEnd)) weeks = {regularSeasonEnd: w.regularSeasonEnd, playoffWeeks: (w.playoffWeeks || weeks.playoffWeeks).slice(0, 2)}; },
    getOptimizeFor: function () { return optimizeFor; },
    setOptimizeFor: function (v) { if (v) optimizeFor = v; },
    getLineupSettings: function () { return clone(lineup); },
    getLineupSettingsDefaults: function () { return {injuryHistory: "standard", projectionConfidence: "standard", benchShareOverride: null}; },
    setLineupSettings: function (diff) { Object.keys(diff || {}).forEach(function (k) { if (k in lineup) lineup[k] = diff[k]; }); },
    getPositionWeights: function () { return clone(emphasis); },
    getDefaultPositionWeights: function () { return clone(DEFAULT_EMPHASIS); },
    getPositionWeightBounds: function () { return {min: EMPHASIS_BOUNDS[0], max: EMPHASIS_BOUNDS[1]}; },
    setPositionWeights: function (w) { setEmphasis(w); },
    resetPositionWeights: function () { setEmphasis(DEFAULT_EMPHASIS); },
    getValueOverrides: function () { return clone(state.values); },
    setValueOverrides: function (map) { overrides.replaceAll(map); },
    getPriorWeek: function () { return priorWeek(); },
    redraw: function () { /* the pages draw their own graphs */ }
  };
  if (!window.TradeValueCurveControls) window.TradeValueCurveControls = C;

  function init() {
    applySaved(readJSON(localStorage, LEAGUE_KEY));
    var chat = chatLeague();
    if (chat) applyVisit(chat);
    var visit = hashLeague();
    if (visit) applyVisit(visit);
    load();
    applyLinkContext();
    if (LINK_TOKEN.test(location.hash)) importLinked();
    rows = null; cache = null;
    document.addEventListener("ddf:link", function () {
      var arrived = chatLeague();
      if (arrived) applyVisit(arrived);
      if (LINK_TOKEN.test(location.hash) && importLinked()) push();
    });
    window.addEventListener("storage", function (e) {
      if (e.key === OV_KEY && !state.session) { load(); push(); }
      if (e.key === LEAGUE_KEY) { applySaved(readJSON(localStorage, LEAGUE_KEY)); changed(); }
    });
    build();
    mirror();
    return C;
  }
  var ready;
  try { init(); ready = Promise.resolve(C); } catch (e) { console.error(e); ready = Promise.reject(e); ready.catch(function () {}); }

  DDF.engine = {
    ready: ready,
    controls: function () { return C; },
    players: function () { return build().list; },
    player: function (key) { return build().byKey.get(String(key)) || null; },
    settings: settings, defaultRoster: defaultRoster, defaultTeams: defaultTeams, rosterText: rosterText,
    isStandardRoster: isStandardRoster, apply: apply, applyVisit: applyVisit, meta: meta, league: savedLeague,
    on: function (fn) { listeners.push(fn); return function () { listeners = listeners.filter(function (f) { return f !== fn; }); }; },
    overrides: overrides,
    basis: function () { return {mode: "default"}; },
    basisInfo: function () { return {isDefault: true, fellBackToDefault: false, mode: "default", label: "DDF Value", percents: {}, sourceStates: []}; },
    setBasis: function () { return C.getBasis(); },
    emphasis: function () { return clone(emphasis); },
    defaultEmphasis: function () { return clone(DEFAULT_EMPHASIS); },
    emphasisBounds: function () { return EMPHASIS_BOUNDS.slice(); },
    setEmphasis: setEmphasis,
    priorWeek: priorWeek,
    tradeConsensus: tradeConsensus,
    buildHref: buildHref,
    PERCEIVED: [], SOURCES: []
  };
})();
