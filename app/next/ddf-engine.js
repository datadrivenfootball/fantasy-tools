/* DDF engine adapter for the redesigned pages (JEG-1535).
 *
 * No value math here. The page carries the same engine the live site runs (value-model.js, product-data.js,
 * curve-widget.js, injected by pipelines/build_root_pages.py, hidden), and this file only reads its rows and passes
 * the reader's settings, value basis and overrides to it. Every number a page shows is an engine row value, so a player
 * has one DDF Value on every page for the same settings. A value the engine does not have stays null (never 0).
 *
 * Storage bridge (plan D4, until the old pages retire): the reader's league settings and overrides live where the
 * live pages keep them, so both halves of the site show the same numbers:
 *   localStorage ddf.v2.league-settings   {v:1, scoring, teams, roster, weeks?, adv?, shares?}  (v2.js leagueSnapshot)
 *   localStorage ddf-v2-value-overrides   {v:2, basis, values:{player_key: n | {type:'adjustment', delta}}, names}
 *   sessionStorage ddf-v2-link-state      a shared link's basis and overrides for this tab (overrides.js)
 * Overrides are mirrored by name into the redesign's own session store (DDF.overrides, 'ddf:overrides') for its
 * other pages and the header pill. A link's value context (#...?valuecontext=1&basis=..&ov=.., the live format,
 * v2/ddf-value-link.js) applies for the visit and is saved only when the reader changes something.
 *
 * API: window.DDF.engine
 *   rosterState()         {state: none | on | off | blocked, reasons, text}: whether the league's own rosters set the bench (JEG-1188)
 *   setRostersOn(bool)    the reader's switch for it; syncRosters() re-reads the league after it changed
 *   ready                 Promise<controls>, after the first build and the saved settings/overrides are applied
 *   arrived               the same for a page that has shown its error already: resolves whenever the engine comes, never rejects
 *   controls()            window.TradeValueCurveControls (read-only use; settings go through apply)
 *   players()             page records for every priced player (see record below), cached per rebuild
 *   player(key)           one record
 *   settings()            {scoring, teams, roster:{QB,RB,WR,TE,FLEX,SUPERFLEX,BENCH,K,DST}}
 *   apply(partial)        set scoring / teams / superflex (bool) / superflexSlots (0-2, wins over the bool) / roster;
 *                         saves; returns settings()
 *   applyVisit(partial)   the same (plus weeks, week, adv, shares) for this visit only, never saved (a shared trade link's league)
 *   meta()                {buildTag, builtAt (the data's own time, ISO), asOf, week, ddfBasis, ddfNotice, ddfLabel, ddfText, earlierWeek} (ddfBasis "charts", "projections" or
 *                         null when unknown, JEG-2063; ddfNotice the page line and ddfLabel the short tag while the value
 *                         shown is on projections, else null; ddfText the other sentences, see basisText below, JEG-2102)
 *   on(fn)                fn() after every rebuild (settings, basis or override change); returns an unsubscribe
 *   overrides.*           all(), get(key), set(key, value|{type:'adjustment', delta}), remove(key), clear(), count(),
 *                         replaceAll(map), session()
 *   basis() / setBasis(rec) the live basis record {mode:'default'} | {mode:'single', source} | {mode:'blend', sources, weights}
 *   priorWeek()           Promise of the engine's prior-week DDF Value (getPriorWeek('ddf_value'))
 *   league()              read-only roster bridge from ddf.v2.workspaces: {name, teams:[{id,name,keys:Set}], mine:id|null} or null
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var CHARTS = ["cbs", "usatoday", "fantasypros", "fantasycalc"];
  var SOURCES = ["cbs", "usatoday", "fantasypros", "fantasycalc", "espn", "cbsros", "razzball"];
  var POSITIONS = ["QB", "RB", "WR", "TE"];
  var LEAGUE_KEY = "ddf.v2.league-settings";
  var OV_KEY = "ddf-v2-value-overrides";
  var LINK_KEY = "ddf-v2-link-state";
  var WS_KEY = "ddf.v2.workspaces";
  var SF_SLOTS_MAX = 2;   // JEG-1571: curve-widget.js ROSTER_BOUNDS.SUPERFLEX
  var finite = function (v) { return typeof v === "number" && isFinite(v); };
  var C = null, cache = null, listeners = [], state = {values: {}, names: {}, basis: {mode: "default"}, session: false};

  /* store: "localStorage" or "sessionStorage", by name: with storage blocked, reading the property itself throws. The page
   * still works for the visit with the standard league (JEG-2171). */
  function readJSON(store, key) { try { return JSON.parse(window[store].getItem(key) || "null"); } catch (e) { return null; } }
  function writeJSON(store, key, value) { try { window[store].setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; } }

  function normalizeEntry(entry) {
    var VL = window.DDFValueLink;
    if (VL && VL.normalizeEntry) return VL.normalizeEntry(entry);
    if (entry && typeof entry === "object" && entry.type === "adjustment") return finite(+entry.delta) ? {type: "adjustment", delta: +entry.delta} : null;
    var n = Number(entry);
    return finite(n) ? Math.min(100, Math.max(0, Math.round(n * 10) / 10)) : null;
  }

  /* ---- page records ---- */
  // ins = the inspection's model row (vorp, ddfByVersion); ddfBasis = the pipeline's ddfBasis (JEG-2063);
  function record(row, ins, ddfBasis) {
    var v = row.values || {}, est = row.estimated || {};
    var listed = function (k) { return finite(v[k]) && !est[k] ? v[k] : null; };
    var vorp = ins ? ins.vorp : null;
    var vaw = null, vawN = 0;
    if (vorp) {
      // JEG-1992 (Jeremy, 2026-12-22, "Yes, use projections too"): Value above waivers follows DDF Value's basis.
      // On "charts" it is unchanged (the four charts' VORP); on "projections" it averages the projections version's
      // own inputs (current, not hidden, pricing him). Under 2 inputs it is null (the Market Consensus rule).
      // answer_tables.cjs valueAboveWaivers is the twin. On "projections" a projection that prices his position but
      // does not list him counts 0 (projections are never missing); since JEG-2081 DDF Value's projections version
      // counts that 0 too, so its sources are exactly the inputs. One held for him, or whose holds are unknown, is
      // skipped there (value-model.js projectionHolds).
      var sum = 0;
      if (ddfBasis === "projections") {
        var proj = (ins.ddfByVersion && ins.ddfByVersion.projections && ins.ddfByVersion.projections.sources) || [];
        proj.forEach(function (k) { sum += finite(vorp[k]) ? vorp[k] : 0; vawN += 1; });
      } else {
        // JEG-2079 (Jeremy, 2026-12-22, "Leave them out"): only the charts DDF Value's charts version averages
        // (not held), in CHARTS order.
        var held = (ins.ddfByVersion && ins.ddfByVersion.charts && ins.ddfByVersion.charts.sources) || [];
        CHARTS.forEach(function (k) { if (held.indexOf(k) >= 0 && finite(vorp[k])) { sum += vorp[k]; vawN += 1; } });
      }
      vaw = vawN >= 2 ? sum / vawN : null;
    }
    var spec = row.valueOverrideSpec || null;
    return {
      key: String(row.player_key), n: row.name, pos: row.pos, team: row.team || "",
      ddf: finite(v.ddf_value) ? v.ddf_value : null,
      base: finite(row.ddfPipelineValue) ? row.ddfPipelineValue : (finite(v.ddf_value) ? v.ddf_value : null),
      ov: row.valueOverride !== null && row.valueOverride !== undefined, ovSpec: spec,
      cbs: listed("cbs"), usat: listed("usatoday"), fp: listed("fantasypros"), fc: listed("fantasycalc"),
      espn: listed("espn"), cbsros: listed("cbsros"), razzball: listed("razzball"),
      est: est, vaw: vaw, vawN: vawN, tier: row.ddfTier || null, count: row.ddfCount || 0,
      lowConfidence: Boolean(row.ddfLowConfidence), row: row
    };
  }
  function build() {
    if (cache) return cache;
    var rows = C.getAllRows();
    var inspect = null;
    try { inspect = C.getInspection ? C.getInspection() : null; } catch (e) { inspect = null; }
    var ddfBasis = inspect && inspect.valuePipeline ? inspect.valuePipeline.ddfBasis : null;
    var list = rows.filter(function (r) { return POSITIONS.indexOf(r.pos) >= 0; }).map(function (r) {
      var ins = inspect && inspect.rows ? inspect.rows[String(r.player_key)] : null;
      return record(r, ins, ddfBasis);
    }).filter(function (p) {
      return p.ddf !== null || SOURCES.some(function (k) { return p[k === "usatoday" ? "usat" : k === "fantasypros" ? "fp" : k === "fantasycalc" ? "fc" : k] !== null; });
    });
    var byKey = new Map(list.map(function (p) { return [p.key, p]; }));
    cache = {list: list, byKey: byKey};
    return cache;
  }
  /* JEG-1505: the players we hold that no chart or projection prices, by name, for search boxes and pick lists only. They
     are not in players() or player(), so no rank, value list, league total or suggestion counts them. DDF Value is 0, as
     the engine's search has always shown it (GL-20); why = the reason; no source has a number. */
  function unpriced() {
    build();
    if (!cache.unpriced) {
      cache.unpriced = (C.getUnpricedPlayers ? C.getUnpricedPlayers() : []).filter(function (r) { return !cache.byKey.has(String(r.player_key)); }).map(function (r) {
        var values = Object.assign({}, r.values);
        ["ddf_value", "ddf_value_charts", "ddf_value_projections"].forEach(function (k) { if (!finite(values[k])) values[k] = 0; });
        var row = Object.assign({}, r, {values: values, team: r.team === "\u2014" ? "" : r.team});
        var p = record(row, null, null);
        ["cbs", "usat", "fp", "fc", "espn", "cbsros", "razzball"].forEach(function (k) { p[k] = null; });
        p.count = 0; p.ddf = p.base = 0; p.ov = false; p.ovSpec = null;   // a saved override on him is ignored, as before
        p.unpriced = true; p.why = r.unpriced_reason || "No chart or projection prices this player.";
        return p;
      });
    }
    return cache.unpriced;
  }
  function changed() {
    cache = null;
    rosterNote();
    listeners.slice().forEach(function (fn) { try { fn(); } catch (e) { console.error(e); } });
  }

  /* ---- league settings (shared with the live pages) ---- */
  function settings() {
    var st = C.getState();
    return {scoring: st.scoring, teams: st.teams, roster: C.getRosterShape()};
  }
  function applySaved(saved) {
    if (!saved || saved.v !== 1) return;
    var attempt = function (fn) { try { fn(); } catch (e) { /* a part the engine no longer accepts is skipped, like v2.js */ } };
    // Scoring, teams and roster in one engine rebuild (C.setLeague) rather than one per change: a saved league
    // used to run the value pipeline up to once per changed setting on every page load. Same end state.
    var league = {roster: {}};
    var shape = C.getRosterShape();
    if (saved.scoring && saved.scoring !== C.getState().scoring) league.scoring = saved.scoring;
    if (Number.isInteger(saved.teams) && saved.teams !== C.getState().teams) league.teams = saved.teams;
    Object.keys(shape).forEach(function (k) {
      var want = saved.roster && saved.roster[k];
      if (Number.isInteger(want) && want !== shape[k]) league.roster[k] = want;
    });
    var changed = league.scoring || league.teams || Object.keys(league.roster).length;
    if (!changed) { /* saved league already matches: no call, as before */ }
    else if (C.setLeague) attempt(function () { C.setLeague(league, false); });
    else {
      attempt(function () { if (league.scoring) C.setScoring(league.scoring, false); });
      attempt(function () { if (league.teams) C.setTeams(league.teams, false); });
      attempt(function () { Object.keys(league.roster).forEach(function (k) { C.setRosterSpot(k, league.roster[k], false); }); });
    }
    attempt(function () {
      var w = saved.weeks, build = C.getBuildContentWeek ? C.getBuildContentWeek() : null;
      if (!w || !Number.isInteger(build) || !C.setLeagueWeeks) return;
      var cur = C.getLeagueWeeks();
      if (w.regularEnd !== cur.regularSeasonEnd || w.playoffLo !== cur.playoffWeeks[0] || w.playoffHi !== cur.playoffWeeks[1]) {
        C.setLeagueWeeks({regularSeasonEnd: w.regularEnd, playoffWeeks: [w.playoffLo, w.playoffHi]});
      }
      if (w.optimize && w.optimize !== C.getOptimizeFor()) C.setOptimizeFor(w.optimize);
      var content = w.build === build ? w.content : build;
      if (content !== C.getContentWeek()) C.setContentWeek(content === build ? null : content);
    });
    attempt(function () {
      if (!saved.adv || !C.setLineupSettings) return;
      var cur = C.getLineupSettings(), diff = {};
      ["injuryHistory", "projectionConfidence", "benchShareOverride"].forEach(function (k) { if (k in saved.adv && saved.adv[k] !== cur[k]) diff[k] = saved.adv[k]; });
      if (Object.keys(diff).length) C.setLineupSettings(diff);
    });
    attempt(function () {
      var s = saved.shares;
      if (s && C.setPositionWeights && POSITIONS.every(function (p) { return finite(s[p]); })) C.setPositionWeights(s);
    });
  }
  // The same record v2.js leagueSnapshot() writes, read from the engine's current state (so weeks, advanced and
  // position shares are what the engine now uses, never a stale copy); equal to the site defaults = not kept.
  var defaults = null;
  function snapshot() {
    var cur = settings();
    var snap = {v: 1, scoring: cur.scoring, teams: cur.teams, roster: cur.roster};
    try {
      var build = C.getBuildContentWeek ? C.getBuildContentWeek() : null;
      if (Number.isInteger(build) && C.getLeagueWeeks && C.getContentWeek && C.getOptimizeFor) {
        var w = C.getLeagueWeeks();
        snap.weeks = {build: build, content: C.getContentWeek(), regularEnd: w.regularSeasonEnd, playoffLo: w.playoffWeeks[0], playoffHi: w.playoffWeeks[1], optimize: C.getOptimizeFor()};
      }
      if (C.getLineupSettings && C.setLineupSettings) {
        var a = C.getLineupSettings();
        snap.adv = {injuryHistory: a.injuryHistory, projectionConfidence: a.projectionConfidence, benchShareOverride: a.benchShareOverride};
      }
      var shares = C.getPositionWeights ? C.getPositionWeights() : null, base = C.getDefaultPositionWeights ? C.getDefaultPositionWeights() : null;
      if (shares && base && POSITIONS.some(function (p) { return Math.abs(Number(shares[p]) - Number(base[p])) > 5e-4; })) {
        snap.shares = {};
        POSITIONS.forEach(function (p) { snap.shares[p] = Number(Number(shares[p]).toFixed(4)); });
      }
    } catch (e) { /* the parts the engine reports are kept */ }
    return snap;
  }
  // JEG-1646: the site's standard roster (the engine's own defaults, read once before any saved or linked settings apply)
  // and whether the roster now in use is exactly that. The settings and team pages say so in plain words.
  function defaultRoster() { return defaults ? JSON.parse(defaults).roster : null; }
  // JEG-1689: the site's standard team count, read the same way (settings.html names what a paste left standard).
  function defaultTeams() { return defaults ? JSON.parse(defaults).teams : null; }
  function isStandardRoster() {
    var base = defaultRoster(), cur = settings().roster;
    return !!base && Object.keys(base).every(function (k) { return cur[k] === base[k]; });
  }
  function rosterText(r) {
    var parts = [["QB", "QB"], ["RB", "RB"], ["WR", "WR"], ["TE", "TE"], ["FLEX", "FLEX"], ["SUPERFLEX", "SUPERFLEX"], ["K", "K"], ["DST", "DEF"]]
      .filter(function (x) { return r[x[0]] > 0; }).map(function (x) { return r[x[0]] + " " + x[1]; });
    return parts.concat([r.BENCH + " bench"]).join(", ");
  }
  function saveSettings() {
    var text = JSON.stringify(snapshot());
    try {
      var off = rostersOff() ? {rosters: "off"} : null;   // JEG-1188: the bench switch stays with the league
      if (text === defaults && !off) localStorage.removeItem(LEAGUE_KEY);
      else localStorage.setItem(LEAGUE_KEY, JSON.stringify(Object.assign(JSON.parse(text), {savedAt: Date.now()}, off)));
    } catch (e) { /* the settings still apply for this visit */ }
  }
  // JEG-1571: QB-eligible flex (superflex) slots per team, 0-2. superflexSlots (a count) wins over the superflex
  // boolean (true = 1 slot, as before); null = the partial does not say.
  function superflexOf(partial) {
    var n = Number(partial.superflexSlots);
    if (partial.superflexSlots !== undefined && partial.superflexSlots !== null && Number.isInteger(n) && n >= 0) return Math.min(SF_SLOTS_MAX, n);
    if (typeof partial.superflex === "boolean") return partial.superflex ? 1 : 0;
    return null;
  }
  // A partial's scoring, teams, superflex and roster, in the order apply() always set them (the roster's own
  // SUPERFLEX wins over the superflex flag), through one engine rebuild when the engine has C.setLeague.
  // run(fn) calls each step: directly for apply(), guarded for applyVisit().
  function setLeague(partial, run) {
    var sf = superflexOf(partial);
    var roster = {};
    if (sf !== null) roster.SUPERFLEX = sf;
    if (partial.roster) Object.keys(partial.roster).forEach(function (k) { roster[k] = partial.roster[k]; });
    if (C.setLeague) {
      var league = {roster: roster};
      if (partial.scoring) league.scoring = partial.scoring;
      if (partial.teams) league.teams = Number(partial.teams);
      run(function () { C.setLeague(league, false); });
      return;
    }
    if (partial.scoring) run(function () { C.setScoring(partial.scoring, false); });
    if (partial.teams) run(function () { C.setTeams(Number(partial.teams), false); });
    Object.keys(roster).forEach(function (k) { run(function () { C.setRosterSpot(k, roster[k], false); }); });
  }
  function apply(partial) {
    partial = partial || {};
    setLeague(partial, function (fn) { fn(); });
    saveSettings();
    changed();
    return settings();
  }
  // The same settings for this visit only (a shared link's league, JEG-1537): nothing is saved, as v2 applyLinkLeague.
  function applyVisit(partial) {
    partial = partial || {};
    var attempt = function (fn) { try { fn(); } catch (e) { /* a part the engine does not accept is skipped */ } };
    // v2 applyLinkLeague's order: season weeks, the league, the week, advanced settings, position shares last.
    var w = partial.weeks;
    if (w && C.setLeagueWeeks) attempt(function () {
      var cur = C.getLeagueWeeks();
      if (w.regularEnd !== cur.regularSeasonEnd || w.playoffLo !== cur.playoffWeeks[0] || w.playoffHi !== cur.playoffWeeks[1]) {
        C.setLeagueWeeks({regularSeasonEnd: w.regularEnd, playoffWeeks: [w.playoffLo, w.playoffHi]});
      }
      if (w.optimize !== C.getOptimizeFor()) C.setOptimizeFor(w.optimize);
      if (w.content !== C.getContentWeek()) C.setContentWeek(w.content === w.build ? null : w.content);
    });
    setLeague(partial, attempt);
    if (Number.isInteger(partial.week) && C.setWeek) attempt(function () { C.setWeek(partial.week, false); });
    if (partial.adv && C.setLineupSettings) attempt(function () {
      var cur = C.getLineupSettings(), diff = {};
      ["injuryHistory", "projectionConfidence", "benchShareOverride"].forEach(function (k) { if (k in partial.adv && partial.adv[k] !== cur[k]) diff[k] = partial.adv[k]; });
      if (Object.keys(diff).length) C.setLineupSettings(diff);
    });
    if (partial.shares && C.setPositionWeights) attempt(function () { C.setPositionWeights(partial.shares, false); });
    changed();
    return settings();
  }

  // JEG-1539: an old v2 link's league (#route?scoring=..&teams=..&roster=.., chat site_url; legacy-routes.js carries the
  // query after the page's own hash) applies for this visit, as v2 applied a link's league. Build a Trade and Learn read
  // the same parameters themselves; applying them twice gives the same state. Weeks and advanced settings: build.html only.
  var HASH_ROSTER = {QB: "QB", RB: "RB", WR: "WR", TE: "TE", FLEX: "FLEX", SF: "SUPERFLEX", BN: "BENCH"};
  function hashLeague() {
    var at = location.hash.indexOf("?");
    if (at < 0 || /^#s=/.test(location.hash)) return null;
    var q = new URLSearchParams(location.hash.slice(at + 1)), out = {};
    if (["standard", "half_ppr", "ppr"].indexOf(q.get("scoring")) < 0) return null;
    out.scoring = q.get("scoring");
    var teams = Number(q.get("teams"));   /* a count between sizes rounds up (9 -> 10), below 8 uses 8, above 14 uses 14 (Jeremy, 2026-11-24) */
    if (Number.isInteger(teams) && teams >= 2 && teams <= 40) out.teams = [8, 10, 12, 14].filter(function (t) { return t >= teams; })[0] || 14;
    var roster = {};
    String(q.get("roster") || "").split(".").forEach(function (part) {
      var m = /^([A-Z]+)(\d+)$/.exec(part);
      if (m && HASH_ROSTER[m[1]]) roster[HASH_ROSTER[m[1]]] = Number(m[2]);
    });
    if (Object.keys(roster).length) out.roster = roster;
    return out;
  }

  // JEG-1539 (review of PR #1345): a chat link's league (sessionStorage ddf:league, LINK-FORMAT settings) prices every
  // engine page in the tab the same way, for the visit only, so Values / Learn / Build agree with Team and Find.
  function chatLeague() {
    var st = readJSON("sessionStorage", "ddf:league");
    var s = st && st.settings;
    if (!s || ["standard", "half_ppr", "ppr"].indexOf(s.scoring) < 0 || !Array.isArray(s.slots) || s.slots.length !== 6) return null;
    var keys = ["QB", "RB", "WR", "TE", "FLEX", "BENCH"], roster = {};
    keys.forEach(function (k, i) { if (Number.isInteger(s.slots[i])) roster[k] = s.slots[i]; });
    roster.SUPERFLEX = !s.superflex ? 0 : (Number(s.superflexSlots) === SF_SLOTS_MAX ? SF_SLOTS_MAX : 1);
    // JEG-1632: kicker and defense slots (kdef [k, def]; absent = 1 and 1). Roster spots only, never valued.
    var kd = DDF.link && DDF.link.kdefSlots ? DDF.link.kdefSlots(s) : {K: 1, DST: 1};
    roster.K = kd.K; roster.DST = kd.DST;
    return {scoring: s.scoring, teams: Number(s.teams), roster: roster};
  }

  /* ---- basis and overrides (shared with the live Overrides tab) ---- */
  function engineBasis() { return !state.basis || state.basis.mode === "default" ? null : state.basis; }
  function cleanBasis(rec) {
    if (!rec || typeof rec !== "object" || rec.mode === "default" || !rec.mode) return {mode: "default"};
    if (rec.mode === "single" && SOURCES.indexOf(rec.source) >= 0) return {mode: "single", source: rec.source};
    if (rec.mode === "blend") {
      var named = (Array.isArray(rec.sources) ? rec.sources : Object.keys(rec.weights || {})).filter(function (k) { return SOURCES.indexOf(k) >= 0; });
      if (!named.length) return {mode: "default"};
      var weights = {};
      named.forEach(function (k) { var w = Number(rec.weights && rec.weights[k]); weights[k] = Math.min(100, Math.max(1, Math.round(finite(w) ? w : 1))); });
      return {mode: "blend", sources: named, weights: weights};
    }
    return {mode: "default"};
  }
  function nameOf(key) { var r = C.getPlayer ? C.getPlayer(Number(key)) : null; return r && r.name ? r.name : (state.names[key] || null); }
  function mirrorMap() {
    var byName = {};
    Object.keys(state.values).forEach(function (k) {
      var name = nameOf(k), row = cache && cache.byKey.get(k);
      var entry = state.values[k];
      var value = typeof entry === "number" ? entry : (row && finite(row.ddf) ? row.ddf : null);
      if (name && finite(value)) byName[name] = Math.round(value * 10) / 10;
    });
    return byName;
  }
  function mirror() {
    // The redesign's other pages and the header pill read overrides by name ('ddf:overrides'); absolute values only
    // (that store has no adjustments), so an adjustment shows there as the value it produces.
    if (!DDF.overrides || !DDF.overrides.replace) return;
    var byName = {};
    Object.keys(state.values).forEach(function (k) {
      var name = nameOf(k), row = cache && cache.byKey.get(k);
      var entry = state.values[k];
      var value = typeof entry === "number" ? entry : (row && finite(row.ddf) ? row.ddf : null);
      if (name && finite(value)) byName[name] = Math.round(value * 10) / 10;
    });
    mirroring = true;
    try { DDF.overrides.replace(byName); } finally { mirroring = false; }
  }
  var mirroring = false;
  // Every save is a reader's own change: a shared link's visit-only state ends here and what is on screen becomes the
  // reader's saved overrides (as v2 overrides.js does once the recipient changes something). The link's value context
  // leaves the address too, so a reload does not apply the link again over the saved state.
  function save() {
    if (state.session) {
      state.session = false;
      try { sessionStorage.removeItem(LINK_KEY); } catch (e) { /* nothing stored */ }
      stripLinkContext();
    }
    writeJSON("localStorage", OV_KEY, {v: 2, basis: state.basis, values: state.values, names: state.names});
  }
  function stripLinkContext() {
    var q = location.hash.indexOf("?");
    if (q < 0) return;
    var params = new URLSearchParams(location.hash.slice(q + 1));
    ["valuecontext", "basis", "ov"].forEach(function (k) { params.delete(k); });
    var rest = params.toString();
    try { history.replaceState(history.state, "", location.pathname + location.search + location.hash.slice(0, q) + (rest ? "?" + rest : "")); }
    catch (e) { /* the address keeps the link; the saved state still wins over a reload of it only after this tab closes */ }
  }
  function push() {
    C.setBasis(engineBasis(), false);
    C.setValueOverrides(state.values);
    changed();
    mirror();
  }
  function load() {
    var saved = readJSON("localStorage", OV_KEY);
    state.values = {}; state.names = {}; state.basis = {mode: "default"}; state.session = false;
    if (saved && (saved.v === 1 || saved.v === 2) && saved.values && typeof saved.values === "object") {
      Object.keys(saved.values).forEach(function (k) { var e = normalizeEntry(saved.values[k]); if (e !== null) state.values[k] = e; });
      state.names = saved.names && typeof saved.names === "object" ? saved.names : {};
      if (saved.v === 2) state.basis = cleanBasis(saved.basis);
    }
    var link = readJSON("sessionStorage", LINK_KEY);
    if (link && typeof link === "object") {
      state.session = true;
      if (link.ours) { state.basis = {mode: "default"}; state.values = {}; }
      else {
        if (link.replace) state.values = {};
        if (link.basis) state.basis = cleanBasis(link.basis);
        if (link.values) Object.keys(link.values).forEach(function (k) { var e = normalizeEntry(link.values[k]); if (e !== null) state.values[k] = e; });
      }
    }
  }
  // A link in the live format (#overrides?valuecontext=1&basis=...&ov=...): applies for this tab's visit.
  function applyLinkContext() {
    var VL = window.DDFValueLink, q = location.hash.indexOf("?");
    if (!VL || !VL.readValueContext || q < 0) return false;
    var params = new URLSearchParams(location.hash.slice(q + 1));
    var link;
    try { link = VL.readValueContext(params); } catch (e) { return false; }
    if (!link || !link.present || (link.complete && link.unread && link.unread.length)) return false;
    var sig = (link.complete ? "full:" : "") + (link.basisText || "") + "|" + (link.ovText || "");
    var stored = readJSON("sessionStorage", LINK_KEY);
    if (stored && stored.sig === sig) return false;   // already applied in this tab (load() restored it)
    state.session = true;
    if (link.complete) state.values = {};
    if (link.basis || link.complete) state.basis = cleanBasis(link.basis || {mode: "default"});
    if (link.overrides) Object.keys(link.overrides).forEach(function (k) { var e = normalizeEntry(link.overrides[k]); if (e !== null) state.values[k] = e; });
    writeJSON("sessionStorage", LINK_KEY, {sig: sig, basis: state.basis, values: state.values, replace: true});
    return true;
  }
  // A redesign chat link (#s=...) carries overrides by name; site.js moves them into 'ddf:overrides' when it arrives.
  // Only then are they read, as that link's visit-only state (replacing what is shown, like a complete live link).
  // On an ordinary load 'ddf:overrides' is just this page's own mirror, never a source: re-reading it would bring back
  // overrides the reader removed on the live pages.
  var LINK_TOKEN = /(^#|&)s=/;
  function importLinked() {
    var named = DDF.overrides && DDF.overrides.get ? DDF.overrides.get() : {};
    var names = Object.keys(named || {});
    if (!names.length || JSON.stringify(named) === JSON.stringify(mirrorMap())) return false;   // only this page's own mirror
    var byName = new Map(C.getAllRows().map(function (r) { return [r.name, String(r.player_key)]; }));
    var values = {}, labels = {};
    names.forEach(function (n) {
      var key = /^\d+$/.test(n) ? n : byName.get(n);
      var e = normalizeEntry(named[n]);
      if (key && e !== null) { values[key] = e; labels[key] = nameOf(key) || n; }
    });
    if (!Object.keys(values).length) return false;
    state.values = values; state.names = labels; state.session = true;
    writeJSON("sessionStorage", LINK_KEY, {sig: "s:" + location.hash.length, basis: state.basis, values: state.values, replace: true});
    return true;
  }
  var overrides = {
    all: function () { return JSON.parse(JSON.stringify(state.values)); },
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
  function setBasis(rec) {
    state.basis = cleanBasis(rec);
    save(); push();
    return C.getBasis();
  }

  /* ---- league rosters (read-only from the live League tab) ---- */
  function league() {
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

  /* ---- the league's own rosters set the bench (JEG-1188) ----
     Jeremy, 2026-10-29 ("we focus on vorp, let other managers make stupid decisions and capitalize") and 2026-12-29 ("B: Yes,
     now"). The league in use (the order of ddf-league.js: chat link, pasted, saved) goes to the engine, which judges it at every
     rebuild (curve-widget.js setLeagueRosters, ValueModel.leagueCompleteness) and then prices every read with it: DDF Value
     against the best player nobody in the league has, the trade charts at the depth the league really holds. A league that does
     not qualify keeps the standard bench, and the page says why.
     A roster counts when it was read from the league (a paste or an import; not typed by hand, not a chat link) in the last 7
     days, and every line of it matched a player. The day it was read is enteredAt, never a later edit. */
  // The reader's switch (settings.html) is saved with the league settings, as rosters: "off", so Start fresh clears it too.
  var NOT_VALUED = /^(?:K|DEF|DST)$/;
  function rostersOff() { var rec = readJSON("localStorage", LEAGUE_KEY); return !!rec && rec.rosters === "off"; }
  function dayStart(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
    return m ? new Date(+m[1], +m[2] - 1, +m[3]).getTime() : null;
  }
  // One team for the engine. list: its players; missed: roster lines that matched nobody (null = unknown).
  function rosterFor(id, list, missed, loadedAt) {
    var players = (Array.isArray(list) ? list : []).filter(function (p) { return p && !NOT_VALUED.test(p.pos || ""); });
    var keyed = players.filter(function (p) { return p.key !== undefined && p.key !== null && p.key !== ""; });
    return {id: String(id), unresolved: missed === null ? null : missed + players.length - keyed.length, loadedAt: loadedAt,
      players: keyed.map(function (p) { return {key: String(p.key), slot: p.slot}; })};
  }
  // -> {source, me, teams} or null (no league with two teams)
  function rosterLeague() {
    var link = null;
    try { link = DDF.link && DDF.link.current ? DDF.link.current() : null; } catch (e) { link = null; }
    if (link && Array.isArray(link.teams) && link.teams.some(function (t) { return t && Array.isArray(t.players) && t.players.length; })) return {source: "link", teams: null};
    var rec = DDF.pastedLeague ? DDF.pastedLeague() : null, ws = !rec && DDF.leagueMeta ? DDF.leagueMeta.savedLeague() : null, out = null;
    if (rec) {
      var read = rec.source === "manual" ? null : dayStart(rec.enteredAt);
      out = {source: "pasted", me: rec.me, teams: rec.teams.map(function (t, i) {
        var list = Array.isArray(t && t.players) ? t.players : [], lines = {};
        list.forEach(function (p) { if (p && p.line) lines[p.line] = 1; });
        var missed = (Array.isArray(t && t.unmatched) ? t.unmatched : []).filter(function (u) { return u && u.reason !== "kdef" && !(u.line && lines[u.line]); }).length;
        return rosterFor(i, list, missed, read);
      })};
    } else if (ws) {
      out = {source: "saved", me: ws.teams.findIndex(function (t) { return t && t.id && String(t.id) === String(ws.myTeamId); }), teams: ws.teams.map(function (t, i) {
        var pv = (t && t.provenance) || {}, unresolved = Number.isInteger(pv.unresolved) && pv.coverage !== "bench_omitted" ? pv.unresolved : null;
        // unlisted loses a line the reader has added by hand since; unresolved does not. unreadReserve: such lines on IR or taxi.
        if (Array.isArray(t && t.unlisted) && Number.isInteger(pv.unreadReserve)) unresolved = t.unlisted.length + pv.unreadReserve;
        return rosterFor(i, t && t.entries, unresolved, finite(pv.observedAt) ? dayStart(ws.enteredAt) || pv.observedAt : null);
      })};
    }
    if (!out || out.teams.length < 2) return null;
    applyRosterMoves(out);
    return out;
  }
  // The roster moves confirmed on the Waivers page (ddf:moves), on the team in view: the rule of ddf-league.js applyMoves.
  function applyRosterMoves(lg) {
    var moves = DDF.state ? DDF.state.get("moves", []) : [], mine = lg.teams[lg.me];
    if (!mine || !Array.isArray(moves)) return;
    moves.forEach(function (mv) {
      if (!mv || mv.add === undefined || mv.add === null) return;
      var add = String(mv.add), drop = mv.drop === undefined || mv.drop === null ? null : String(mv.drop);
      if (drop !== null) mine.players = mine.players.filter(function (p) { return p.key !== drop; });
      if (C.getPlayer(Number(add)) && !lg.teams.some(function (t) { return t.players.some(function (p) { return p.key === add; }); })) mine.players.push({key: add});
    });
  }
  // Hands the league in use to the engine. true when the values changed (every listener has then been told).
  // Learn explains the standard bench step by step, so it keeps it and says so.
  var rosterSource = null, onLearn = !!document.getElementById("learn-main");
  function setRosters() {
    if (!C || !C.setLeagueRosters) return false;
    var lg = rosterLeague();
    rosterSource = lg ? lg.source : null;
    try { return C.setLeagueRosters(lg && lg.teams ? {teams: lg.teams, now: Date.now(), off: onLearn || rostersOff()} : null, false); }
    catch (e) { console.error(e); return C.setLeagueRosters(null, false); }
  }
  function syncRosters() {
    var moved = setRosters();
    if (moved) { changed(); mirror(); } else rosterNote();
    return moved;
  }
  function setRostersOn(on) {
    var rec = readJSON("localStorage", LEAGUE_KEY) || JSON.parse(defaults);
    if (on) delete rec.rosters; else rec.rosters = "off";
    try { localStorage.setItem(LEAGUE_KEY, JSON.stringify(rec)); } catch (e) { return false; }
    syncRosters();
    return true;
  }
  var ROSTER_WHY = {team_count: "the number of teams does not match your settings", empty_team: "a team has no players",
    short_roster: "a team has fewer players than starting spots", duplicate_owner: "a player is on two teams",
    unresolved: "some roster lines did not match a player", no_timestamp: "the rosters were not read from your league’s site",
    stale: "the rosters are a week old or more"};
  // {state: none | on | off | blocked, reasons, text}: none = no league of two teams or more; off = the reader's switch.
  function rosterState() {
    var s = C && C.getLeagueRosters ? C.getLeagueRosters() : null;
    if (!rosterSource || !s) return {state: "none", reasons: [], text: ""};
    if (rosterSource === "link") return {state: "blocked", reasons: ["link"], text: "Bench values use a standard bench, not your league’s rosters, because this league came from a link."};
    if (s.on) return {state: "on", reasons: [], text: "Bench values use your league’s own rosters: a player counts for what he adds over the best player nobody has."};
    if (s.complete) return {state: onLearn && !rostersOff() ? "on" : "off", reasons: [], text: "Bench values use a standard bench, because your league’s rosters are switched off."};
    return {state: "blocked", reasons: s.reasons, text: "Bench values use a standard bench, not your league’s rosters, because " + s.reasons.map(function (r) { return ROSTER_WHY[r] || r; }).join(", and ") + "."};
  }
  // One line under the page's basis notice, on every page that has one.
  function rosterNote() {
    var at = document.querySelector('p[data-ddf-basis-notice="page"]');
    if (!at) return;
    var st = rosterState(), p = document.getElementById("league-bench-note");
    if (!p) {
      if (st.state === "none") return;
      p = document.createElement("p"); p.id = "league-bench-note"; p.className = "muted";
      at.after(p);
    }
    p.hidden = st.state === "none";
    p.dataset.state = st.state;
    var a = document.createElement("a");
    a.href = "settings.html#league-rosters"; a.textContent = "League settings";
    p.replaceChildren(st.text + " ", a);
  }

  // Build a Trade link for players ({give:[record], get:[record]}): build.html?give=<name>&get=<name> (JEG-1537). The
  // key form (a hash route: ?give=<keys>) is kept for a BUILD_PAGE that names one.
  var BUILD_PAGE = 'build.html';
  function buildHref(o) {
    o = o || {};
    var give = o.give || [], get = o.get || [];
    var partner = typeof o.partner === "string" && o.partner.trim() ? o.partner.trim() : "";   // JEG-1645: the team the offer is with
    if (BUILD_PAGE.indexOf("#") >= 0) {
      var q = [];
      if (give.length) q.push("give=" + give.map(function (p) { return p.key; }).join(","));
      if (get.length) q.push("get=" + get.map(function (p) { return p.key; }).join(","));
      if (partner) q.push("partner=" + encodeURIComponent(partner));
      return BUILD_PAGE + (q.length ? "?" + q.join("&") : "");
    }
    var params = new URLSearchParams();
    if (partner) params.append("partner", partner);
    give.forEach(function (p) { params.append("give", p.n); });
    get.forEach(function (p) { params.append("get", p.n); });
    var text = params.toString();
    return BUILD_PAGE + (text ? "?" + text : "");
  }

  function meta() {
    var tag = document.querySelector('meta[name="trade-chart-build"]');
    var asOf = null;
    try { asOf = JSON.parse(document.getElementById("players-data").textContent).meta.as_of || null; } catch (e) { asOf = null; }
    // JEG-1795: the week the engine is pricing (its week view: the default,
    // or the reader's pick), so labels always match the numbers. The build's
    // reference week is only the fallback before the week view resolves; on
    // 2026-12-02 a held ESPN put the engine on Week 12 while this read 13.
    var view = null;
    try { view = C && C.getWeekState ? C.getWeekState() : null; } catch (e) { view = null; }
    var week = view && Number.isInteger(view.week) ? view.week
      : (C && C.getReferenceWeek ? C.getReferenceWeek() : null);
    // JEG-2063 (Jeremy, 2026-12-22): the family DDF Value averages this week (the week view's ddf_basis). With no week
    // view (the history index did not load) the pipeline still knows it (JEG-2102). null = unknown: claim neither.
    var ddfBasis = view && typeof view.ddf_basis === "string" ? view.ddf_basis : null;
    if (!ddfBasis) {
      try { ddfBasis = C.getInspection().valuePipeline.ddfBasis || null; } catch (e) { ddfBasis = null; }
    }
    // A reader's own basis (Values > Overrides) wins over ours, unless none of its sources is available this week:
    // then the engine shows the default, so the notice is for him too (JEG-2102).
    var basis = null;
    try { basis = C && C.getBasis ? C.getBasis() : null; } catch (e) { basis = null; }
    var readerBasis = !!(basis && basis.isDefault === false && !basis.fellBackToDefault);
    // An earlier week, picked by the reader: that view can skip a projection that does not list a player, so nothing is
    // said about why one is missing (JEG-2102).
    var earlier = !!(view && Number.isInteger(view.week) && Number.isInteger(view.default_week) && view.week < view.default_week);
    var text = basisText(ddfBasis, readerBasis, earlier);
    // JEG-1188: Learn keeps the standard bench, so its numbers can differ from the other pages'.
    if (onLearn && rosterState().state === "on") text.learn = (text.learn ? text.learn + " " : "") + "Your league’s own rosters set bench values on the other pages. The numbers here use the standard bench, so they can differ.";
    // JEG-1809: when the data was built (the published sources file's own built_at), not the page's build tag.
    var builtAt = null;
    try { builtAt = window.TradeValueProductData.getSnapshot().built_at || null; } catch (e) { builtAt = null; }
    return {buildTag: tag ? tag.content : null, builtAt: builtAt, asOf: asOf, week: Number.isInteger(week) ? week : null,
      ddfBasis: ddfBasis, ddfNotice: text.page || null, ddfLabel: text.label || null, ddfText: text, earlierWeek: earlier};
  }
  /* JEG-2102 (Jeremy, 2026-12-23: "site needs to make it clear throughout that DDF is based on projections at this point
     in the season"): every sentence the site shows about it, in one place. {} on the charts basis, so nothing shows.
     Pages take one by kind: <p data-ddf-basis-notice="page" hidden> (site.js), or meta().ddfText from a script.
       About the value shown (absent while a reader's own basis decides it): page, label, buysell, movers, assumes, same.
       About our method (the exception after a sentence that says "four trade charts"): exception, method, pie, weights,
       nochart, missing, basis, learn. On an unknown basis only exception and method, worded to be true on both. */
  var PROJECTION_NAMES = {espn: "ESPN", cbsros: "CBS rest of season", razzball: "Razzball"};
  var CHART_NAMES = {cbs: "CBS Sports", usatoday: "USA Today", fantasypros: "FantasyPros", fantasycalc: "FantasyCalc"};
  function listed(names) { return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1]; }
  function inUse(version, names) {
    try { return C.getCompositeInputs(version).series.map(function (k) { return names[k] || k; }); } catch (e) { return []; }
  }
  function basisText(ddfBasis, readerBasis, earlier) {
    if (ddfBasis === null) {
      return {exception: "When fewer than two trade charts are publishing, it is the average of the projections instead.",
        method: "When fewer than two trade charts are publishing, our method uses the average of the projections."};
    }
    if (ddfBasis !== "projections") return {};
    var why = ", because too few trade charts are still publishing.";
    var projections = inUse("ddf_value_projections", PROJECTION_NAMES), charts = inUse("ddf_value_charts", CHART_NAMES);
    var named = "the projections" + (projections.length ? " (" + projections.join(", ") + ")" : "");
    // JEG-2174: the one source whose number outlasts its list.
    var kept = projections.indexOf("Razzball") >= 0 ? ", and Razzball’s last number counts for 3 days after it drops a player" : "";
    var text = {
      exception: "Right now " + (readerBasis ? "the default" : "it") + " is the average of the projections instead" + why,
      method: "Right now our method uses the average of " + named + why,
      pie: "Right now it splits across the projections instead" + why,
      weights: "Right now DDF Value uses the projections’ weights" + why,
      nochart: "Right now no trade chart is in DDF Value" + why,
      missing: "Right now DDF Value uses projections: one that does not project a player counts as 0 for that player" + kept + ". If we hold a projection back, it is left out of the average.",
      basis: "Right now the default is the average of " + named + " instead" + why,
      learn: "DDF Value is based on projections right now. Where these pages describe trade charts feeding DDF Value, the projections do that job until two charts publish again."
    };
    if (earlier) delete text.missing;
    if (readerBasis) return text;
    text.same = "Right now DDF Value uses projections too, so the two are the same.";
    text.page = "DDF Value is based on projections right now. Too few trade charts are still publishing.";
    text.label = "projection-based";
    text.buysell = charts.length ? "Right now this compares projections (DDF Value) with the trade charts still publishing: " + listed(charts) + "."
      : "DDF Value is based on projections right now, and no trade chart is still publishing to compare it with.";
    text.movers = "Last week’s numbers here use projections too, so they can differ from what the site showed last week.";
    text.assumes = "DDF Value uses projections right now, so the chart estimates described here do not affect it.";
    return text;
  }

  /* After a minute `ready` rejects and the page says so, but not while a data file is still on its way (JEG-2205:
     FETCH_SHARE_SHIM ends each one that hangs, and says how many are left), nor in the 15 seconds after the last one. An
     engine that comes later still starts: `arrived` then resolves. */
  var giveUp, gaveUp = false;
  var late = new Promise(function (resolve, reject) { giveUp = reject; });
  var begun = new Promise(function (resolve) {
    var last = Date.now(), waited = 0, limit = 60000;   // time the page was awake: a suspended tab does not use up the minute
    (function wait() {
      var c = window.TradeValueCurveControls;
      if (c && c.isReady && c.isReady()) { C = c; return resolve(c); }
      var now = Date.now(); waited += Math.max(0, Math.min(now - last, 2000)); last = now;
      if (window.DDFFilesLoading && window.DDFFilesLoading()) limit = Math.max(limit, waited + 15000);
      if (!gaveUp && waited > limit) { gaveUp = true; giveUp(new Error("The value engine did not load.")); }
      setTimeout(wait, gaveUp ? 500 : 60);
    })();
  }).then(function (c) {
    defaults = JSON.stringify(snapshot());
    applySaved(readJSON("localStorage", LEAGUE_KEY));
    var chat = chatLeague();
    if (chat) applyVisit(chat);
    var visit = hashLeague();   // an explicit link on this address wins over the tab's chat league
    if (visit) applyVisit(visit);
    load();
    applyLinkContext();
    if (LINK_TOKEN.test(location.hash)) importLinked();
    C.setBasis(engineBasis(), false);
    if (Object.keys(state.values).length) C.setValueOverrides(state.values);
    setRosters();
    cache = null;
    window.addEventListener("trade-value-rows-change", function () { cache = null; });
    document.addEventListener("ddf:link", function () {
      var arrived = chatLeague();
      if (arrived) applyVisit(arrived);
      if (LINK_TOKEN.test(location.hash) && importLinked()) push();
      syncRosters();
    });
    window.addEventListener("storage", function (e) {
      if (e.key === OV_KEY && !state.session) { load(); push(); }
      if (e.key === WS_KEY) syncRosters();
      if (e.key === LEAGUE_KEY) { applySaved(readJSON("localStorage", LEAGUE_KEY) || JSON.parse(defaults)); if (!syncRosters()) changed(); }
    });
    document.addEventListener("ddf:pasted", syncRosters);
    build();
    mirror();
    rosterNote();
    return c;
  });
  var ready = Promise.race([begun, late]);
  ready.catch(function (e) { console.error(e); });
  var arrived = new Promise(function (resolve) { begun.then(resolve, function () { /* ready says so */ }); });

  DDF.engine = {
    ready: ready, arrived: arrived,
    controls: function () { return C; },
    players: function () { return build().list; },
    player: function (key) { return build().byKey.get(String(key)) || null; },
    unpriced: unpriced,
    settings: settings, defaultRoster: defaultRoster, defaultTeams: defaultTeams, rosterText: rosterText, isStandardRoster: isStandardRoster, apply: apply, applyVisit: applyVisit, meta: meta, league: league,
    on: function (fn) { listeners.push(fn); return function () { listeners = listeners.filter(function (f) { return f !== fn; }); }; },
    overrides: overrides,
    basis: function () { return JSON.parse(JSON.stringify(state.basis)); },
    basisInfo: function () { return C && C.getBasis ? C.getBasis() : null; },
    setBasis: setBasis,
    syncRosters: syncRosters, rosterState: rosterState, setRostersOn: setRostersOn,
    priorWeek: function () { return C.getPriorWeek("ddf_value"); },
    buildHref: buildHref,
    CHARTS: CHARTS, SOURCES: SOURCES
  };
})();
