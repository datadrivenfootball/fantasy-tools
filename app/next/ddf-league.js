/* DDF league adapter for the workspace pages (JEG-1539, lane "team").
 *
 * The reader's league (teams, rosters, which team is theirs) resolved to DDF.engine records, plus the lineup, tier and
 * partner reads the workspace pages share. No value math of its own: starters, bench and totals come from
 * TradeValueFinder (pickStarters / lineupValue / withChartAverage, the functions the live Find a trade page uses) on the
 * engine's own rows; the median is TradeValueTeamSummary.median. This file only picks inputs, applies the published tier
 * rules (DECISIONS "Team assessment rework", "DDF edge threshold 15%") and ranks.
 *
 * League read order (common brief, JEG-1539):
 *   1 DDF.link.current()            a chat link (sessionStorage ddf:league): its settings are the league's settings.
 *                                   A settings-only state confirmed by hand (ddf:link source 'manual', no teams) is
 *                                   not a league here; the confirmed settings already went to the engine.
 *   2 sessionStorage ddf:pasted     connect/setup (JEG-1538): {v:1, teams:[{name, players:[{name,key,pos,..}] | count,
 *                                   unmatched}], me}; read through DDF.pastedLeague() (site.js): one typed team is the
 *                                   league only when no league is saved
 *   3 localStorage ddf.v2.workspaces the active saved league (read only; source 'saved', never copied into ddf:pasted)
 * Nothing here writes ddf:league or ddf:pasted, except setSettings() on a link league (DDF.link.update, as asked).
 *
 * Requires (load before this file, all defer): site.js, ddf-engine.js, v2/finder.js, v2/team-summary.js.
 *
 * API: window.DDF.league
 *   ready            Promise<current()>, after DDF.engine.ready and DDF.link.ready (link decode); a link's settings applied
 *   arrived          the same after DDF.engine.arrived: resolves even when ready was rejected, never rejects (JEG-2205)
 *   current()        {name, source:'link'|'pasted'|'saved', leagueState (pasted/saved: league-state/1 or null), leagueStateReason, weeksFilled (JEG-1685), settings:{scoring, teams, superflex, superflexSlots?, slots:[qb,rb,wr,te,flex,bench], kdef?:[k,def]},
 *                     me:index|null, teams:[{index, name, players:[record | {name, key:null, pos, unpriced:true}],
 *                     unmatched:[{line|name, reason}], count, rostered, notHeld?, kdef?, kdefLines?}], waivers:[record], waiversFromLink:boolean,
 *                     sizeKnown:boolean (the league or the reader gave the roster size, JEG-2167)} or null
 *                     (record = DDF.engine record; waivers = state.waivers when the link has them, else every priced
 *                     player on no roster, "available players", best DDF Value first)
 *   applySettings()  the league's settings -> DDF.engine.apply (only a link league carries settings); true when changed
 *   setSettings(s)   {scoring, teams, superflex, superflexSlots?, slots, kdef?} -> DDF.engine.apply, and DDF.link.update on a link league
 *   myTeam()         current().teams[me] or null
 *   opponents()      every other team that has players (waivers are never a team here)
 *   lineup(team)     {starters, bench, slots:{QB,RB,WR,TE,FLEX,SUPERFLEX}, empty, unpriced, starterValue, benchValue, total,
 *                     analyst:{starterValue, total, complete}, live:{starterValue, total, complete}} — records, engine
 *                     values; analyst = mean of CBS Sports, USA Today, FantasyPros rows (withChartAverage), live = FantasyCalc,
 *                     both on chartRows (a fill-in estimate counts as 0); a side is complete when every DDF starter has
 *                     a value there, so only a real null (a chart that does not run) leaves it incomplete (JEG-1393 d4)
 *   chartRows(rows)  engine rows with each fill-in estimate on the Analyst charts and Live market set to 0 (no price is an
 *                     implied 0), plus the Analyst charts average (F.MARKET_KEY)
 *   fitRows(rows)    engine rows with each fill-in estimate on a current analyst chart set to 0, no average added: what
 *                     every trade search and fit check reads (find-engine.js, build-trade.js; JEG-2143)
 *   positionTiers()  {slots:{QB:[median..],..}, teams:[{index, positions:{QB:{ratio, tier, value, score, medianSum,
 *                     players:[record], empty}, ..}}]} — ratio = sum(min(v, 1.25 x slot median)) / sum(slot medians)
 *                     over the league's real per-slot medians from every team's starters; Strong >= 1.10, Average >= 0.90
 *   leagueTable()    [{index, name, mine, starter, roster, analystStarter, analystRoster, ranks:{..}, tiers:{..}}]
 *                     tiers by column rank in thirds of the team count (12 teams: 1-4 / 5-8 / 9-12)
 *   partnerTags(team) {ddf, analyst, live, ratioAnalyst, ratioLive, tags:['edge'|'analyst'|'live']} starters, 15% edge rule
 *   partnerRank()    [{index, name, rank, score, get:[{pos, amount, mine, theirs}], give:[..], twoWay, ratioAnalyst, partner}]
 *                     every opponent (never waivers), best trading partner first: score = sum over QB/RB/WR/TE where
 *                     one side is Strong (>= 1.10) and the other Weak (< 0.90) of min(surplus, need) on positionTiers
 *                     ratios (1.0 = middle team), both ways; ties by partnerTags ratioAnalyst; score null without my team
 *   held() / setHeld(keys)       explore.html Evaluate/Hold: held player keys (sessionStorage ddf:hold)
 *   skipped() / setSkipped(names) partners.html skipped teams by name (sessionStorage ddf:skip)
 *   moves() / setMoves(list)      waivers.html roster moves [{add:key, drop:key|null, at}] (sessionStorage ddf:moves), applied to my team
 *   waiversOn() / setWaiversOn(b) the shared "also look for waiver pickups" switch (sessionStorage ddf:waivers "1"/"0")
 *   on(fn)           fn(current()) after a league or value change; returns an unsubscribe
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var VALUE_KEY = "ddf_value";
  /*<private>*/var ANALYST = ["cbs", "usatoday", "fantasypros"];
  var LIVE = "fantasycalc";/*</private>*/
  var CAP = 1.25, STRONG = 1.10, AVERAGE = 0.90, EDGE = 1.15;
  var POS_ROWS = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX"];
  var SLOT_KEYS = ["QB", "RB", "WR", "TE", "FLEX", "BENCH"];
  var WS_KEY = "ddf.v2.workspaces";
  var finite = function (v) { return typeof v === "number" && isFinite(v); };
  var F = function () { return window.TradeValueFinder; };
  var listeners = [], cache = null, started = false;

  function readJSON(store, key) { try { return JSON.parse(store.getItem(key) || "null"); } catch (e) { return null; } }
  function linkInfo() { return DDF.state ? DDF.state.get("link", null) : null; }

  /* ---- player resolution ---- */
  function index() {
    var recs = DDF.engine.players();
    return {recs: recs, rows: recs.map(function (r) { return r.row; }), byRow: new Map(recs.map(function (r) { return [r.row, r]; }))};
  }
  // heldKey (JEG-2218): the key of a player we hold but no source prices; key stays null, so nothing that values a team sees them.
  function unpriced(name, pos, heldKey) {
    var out = {name: String(name || ""), key: null, pos: String(pos || "").toUpperCase(), unpriced: true};
    if (heldKey) out.heldKey = heldKey;
    return out;
  }
  // entry: {name, key?, pos?}. A key the engine prices wins; else the name, told apart by position (finder.matchNames).
  function resolve(entry, ix) {
    if (entry.key !== undefined && entry.key !== null && entry.key !== "") {
      var rec = DDF.engine.player(String(entry.key));
      if (rec) return rec;
      // JEG-1505: a key we hold but do not price is that player, never a priced one with the same name.
      if (DDF.engine.unpriced().some(function (p) { return p.key === String(entry.key); })) return unpriced(entry.name, entry.pos, String(entry.key));
    }
    if (entry.name) {
      var hit = F().matchNames([{name: entry.name, pos: entry.pos || ""}], ix.rows).matched[0];
      if (hit) return ix.byRow.get(hit);
    }
    return unpriced(entry.name, entry.pos);
  }
  function linkEntry(p) {
    var info = DDF.link.player(p);
    return {name: info.name || (typeof p === "string" ? p : null), key: info.key || null, pos: info.pos || ""};
  }
  function dedupe(players) {
    var seen = new Set();
    return players.filter(function (p) { if (p.unpriced) return true; if (seen.has(p.key)) return false; seen.add(p.key); return true; });
  }

  /* ---- league sources ---- */
  function fromLink(ix) {
    if (!DDF.link || !DDF.link.current) return null;
    var st = DDF.link.current();
    if (!st || !Array.isArray(st.teams) || !st.teams.length) return null;
    var teams = st.teams.map(function (t, i) {
      var list = Array.isArray(t && t.players) ? t.players : [];
      return {index: i, name: String((t && t.name) || ("Team " + (i + 1))), players: dedupe(list.map(function (p) { return resolve(linkEntry(p), ix); })), unmatched: [], count: list.length};
    });
    var waivers = Array.isArray(st.waivers) && st.waivers.length
      ? dedupe(st.waivers.map(function (p) { return resolve(linkEntry(p), ix); })).filter(function (p) { return !p.unpriced; }) : null;
    var info = linkInfo();
    return {name: String(st.name || (st.league && st.league.name) || "Your league"), source: "link", manual: !!(info && info.source === "manual"),
      settings: st.settings || null, me: Number.isInteger(st.me) && teams[st.me] ? st.me : null, teams: teams, linkWaivers: waivers};
  }
  // JEG-1759: what on a team holds no roster spot: players on IR or taxi (slot IR / IR+ / TAXI), and unmatched lines that are on IR
  // or were read as a player too (a kicker's or defense's line; league-paste.js inferSettings drops the same repeats). Roster moves
  // change the players, never the lines, so the lines are counted as read and the players after the moves (JEG-1773, build()).
  function onIr(e) { return /^(?:IR|TAXI)/i.test(String((e && e.slot) || "")); }
  function linesNotHeld(list, unmatched) {
    var lines = {};
    list.forEach(function (e) { if (e && e.line) lines[e.line] = 1; });
    return (Array.isArray(unmatched) ? unmatched : []).filter(function (u) { return u && ((u.line && lines[u.line]) || onIr(u)); }).length;
  }
  // JEG-1867: the kicker and defense lines a paste keeps apart that hold a spot, as entries for find-engine.js entriesOf.
  function kdefHeld(list, unmatched) {
    return (Array.isArray(unmatched) ? unmatched : []).filter(function (u) { return u && /^(?:K|DEF|DST)$/.test(u.pos || "") && !linesNotHeld(list, [u]); })
      .map(function (u) { var name = String(u.line || u.name || ""); return {key: String(u.key || "x:" + u.pos + ":" + name), name: name, pos: u.pos, team: u.team || "", from: u}; });
  }
  function notHeld(t) { return (t.linesNotHeld || 0) + t.players.filter(function (p) { return t.offSpot.indexOf(p) >= 0; }).length; }
  // JEG-2196: the team's players on IR or taxi, by record, for find-engine.js entriesOf: they are never the drop of a pickup.
  // -> {players, offSpot}
  function rosterOf(list, ix) {
    var off = [], recs = list.map(function (e) {
      var rec = resolve({name: e && e.name, key: e && e.key, pos: e && e.pos}, ix);
      if (onIr(e)) off.push(rec);
      return rec;
    });
    return {players: dedupe(recs), offSpot: off};
  }
  // JEG-2167: does the settings' roster size come from the league or the reader? true: the import gave the lineup, the paste
  // showed the whole lineup, or the reader changed a spot count. false: the standard roster nobody changed, even if the reader
  // confirmed it (a 15-spot reader clicks through too; the QB flex spot alone says nothing of the size), or a link, whose teams
  // leave out kickers and defenses. A saved league keeps the counts as rosterRead (setup-entry.js); one saved before that has
  // none and is judged on its settings. Read by find-engine.js openSpots.
  function sizeKnown(source, rec) {
    if (source === "link") return false;
    if (rec && rec.importSettings && rec.importSettings.roster) return true;
    var read = (rec && (rec.rosterRead || (rec.pasteSettings && rec.pasteSettings.roster))) || {}, keys = SLOT_KEYS.concat(["K", "DST"]);
    if (keys.every(function (k) { return Number.isInteger(read[k]); })) return true;
    var base = DDF.engine.defaultRoster ? DDF.engine.defaultRoster() : null, now = DDF.engine.settings().roster;
    return !!base && !!now && keys.some(function (k) { return now[k] !== (Number.isInteger(read[k]) ? read[k] : base[k]); });
  }
  function fromPasted(ix) {
    var p = DDF.pastedLeague ? DDF.pastedLeague() : null;   // site.js: the one rule for when the pasted league counts (JEG-1806)
    if (!p) return null;
    var teams = p.teams.map(function (t, i) {
      var list = Array.isArray(t && t.players) ? t.players : [];
      var own = rosterOf(list, ix);
      return {index: i, name: String((t && t.name) || ("Team " + (i + 1))), players: own.players, offSpot: own.offSpot,
        unmatched: Array.isArray(t && t.unmatched) ? t.unmatched : [], count: Array.isArray(t && t.players) ? list.length : (Number(t && t.players) || 0),
        linesNotHeld: linesNotHeld(list, t && t.unmatched), kdef: kdefHeld(list, t && t.unmatched), kdefLines: DDF.rosterKdef(t)};
    });
    return {name: String(p.name || "Your league"), source: "pasted", settings: null, me: Number.isInteger(p.me) && teams[p.me] ? p.me : null, teams: teams, linkWaivers: null, sizeKnown: sizeKnown("pasted", p),
      leagueState: p.leagueState || null, leagueStateReason: p.leagueState ? null : (p.leagueStateReason || null), weeksFilled: p.leagueState ? p.weeksFilled || null : null};
  }
  function fromSaved(ix) {
    try { if (!localStorage) return null; } catch (e) { return null; }   // storage blocked: reading the property throws
    var data = readJSON(localStorage, WS_KEY);
    if (!data || data.v !== 1 || !Array.isArray(data.workspaces)) return null;
    var ws = data.workspaces.find(function (w) { return w && w.id === data.activeId; });
    if (!ws || !Array.isArray(ws.teams) || !ws.teams.length) return null;
    var me = null;
    var teams = ws.teams.map(function (t, i) {
      t = t || {};   // a damaged saved league still loads
      if (t.id && String(t.id) === String(ws.myTeamId)) me = i;
      var list = Array.isArray(t.entries) ? t.entries : [];
      var own = rosterOf(list, ix);
      // JEG-2197: lines that matched no player still hold a spot. unlisted (setup-entry.js) lists them; a league saved before it has the paste's own count.
      var extra = Array.isArray(t.unlisted) ? t.unlisted.length : t.provenance && t.provenance.unresolved;
      return {index: i, name: String(t.name || ("Team " + (i + 1))), players: own.players, offSpot: own.offSpot, unmatched: [], count: list.length,
        unlisted: Number.isInteger(extra) && extra > 0 ? extra : 0};
    });
    return {name: String(ws.name || "Your league"), source: "saved", settings: null, me: me, teams: teams, linkWaivers: null, sizeKnown: sizeKnown("saved", ws),
      leagueState: ws.leagueState || null, leagueStateReason: ws.leagueState ? null : (ws.leagueStateReason || "No season state was captured for this league."), weeksFilled: ws.leagueState ? ws.weeksFilled || null : null};
  }
  // The league's settings in the link format; a pasted or saved league has none of its own, so they are the engine's.
  function engineSettings() {
    var s = DDF.engine.settings(), r = s.roster || {};
    var out = {scoring: s.scoring, teams: s.teams, superflex: (r.SUPERFLEX || 0) > 0, slots: SLOT_KEYS.map(function (k) { return r[k] || 0; })};
    if ((r.SUPERFLEX || 0) >= 2) out.superflexSlots = r.SUPERFLEX;   // JEG-1571: absent = 1 slot when superflex
    if (Number.isInteger(r.K) && Number.isInteger(r.DST) && (r.K !== 1 || r.DST !== 1)) out.kdef = [r.K, r.DST];   // JEG-1632: absent = 1 and 1
    return out;
  }
  // JEG-1632: kicker and defense slots of link-format settings as engine roster keys {K, DST}; absent = 1 and 1.
  function kdefSlots(s) {
    if (DDF.link && DDF.link.kdefSlots) return DDF.link.kdefSlots(s);
    var kd = s && Array.isArray(s.kdef) ? s.kdef.map(Number) : [1, 1];
    return {K: kd[0], DST: kd[1]};
  }
  // JEG-1571: QB-eligible flex (superflex) slots in link-format settings: superflexSlots when 2, else the boolean.
  function superflexSlots(s) { return !s || !s.superflex ? 0 : (Number(s.superflexSlots) === 2 ? 2 : 1); }
  // Roster moves from waivers.html ("Confirm roster move", sessionStorage ddf:moves, in order): a local layer over the
  // league, never written into ddf:league / ddf:pasted. add joins my team (skipped if rostered anywhere), drop leaves it.
  function readMoves() {
    var m = DDF.state ? DDF.state.get("moves", []) : [];
    return Array.isArray(m) ? m.filter(function (x) { return x && x.add !== undefined && x.add !== null; }) : [];
  }
  // JEG-2237: a kicker or defense leaves my team: the player entry of a saved league (entriesOf's x:POS:name), else the
  // line a paste keeps apart. One on IR or taxi is never the drop, so his key never comes here.
  function dropSpecial(mine, drop) {
    var i = mine.players.findIndex(function (p) { return p.unpriced && /^(?:K|DEF|DST)$/.test(p.pos) && "x:" + p.pos + ":" + p.name === drop; });
    if (i >= 0) { mine.players.splice(i, 1); return; }
    var held = (mine.kdef || []).find(function (e) { return e.key === drop; });
    if (!held) return;
    mine.kdef = mine.kdef.filter(function (e) { return e !== held; });
    mine.unmatched = mine.unmatched.filter(function (u) { return u !== held.from; });
    mine.kdefLines = mine.kdefLines.filter(function (u) { return u !== held.from; });
  }
  function applyMoves(lg, rostered) {
    var moves = readMoves();
    if (!moves.length || lg.me === null) return;
    var mine = lg.teams[lg.me];
    mine.players = mine.players.slice();
    moves.forEach(function (mv) {
      var add = String(mv.add), drop = mv.drop === null || mv.drop === undefined ? null : String(mv.drop);
      var rec = DDF.engine.player(add);
      if (drop !== null && mine.players.some(function (p) { return !p.unpriced && p.key === drop; })) {
        var stays = function (p) { return p.unpriced || p.key !== drop; };
        mine.players = mine.players.filter(stays);
        if (mine.offSpot) mine.offSpot = mine.offSpot.filter(stays);   // added back later, the player holds a spot
        rostered.delete(drop);
        if (lg.linkWaivers) { var dr = DDF.engine.player(drop); if (dr && dr.ddf !== null && !lg.linkWaivers.some(function (w) { return w.key === drop; })) lg.linkWaivers.push(dr); }
      }
      if (rec && !rostered.has(add)) {
        if (drop !== null) dropSpecial(mine, drop);   // only with the add, so a repeated or unknown add loses nobody
        mine.players.push(rec);
        rostered.add(add);
        if (lg.linkWaivers) lg.linkWaivers = lg.linkWaivers.filter(function (w) { return w.key !== add; });
      }
    });
  }
  function build() {
    if (cache) return cache.value;
    var ix = index();
    var lg = fromLink(ix);
    if (lg && lg.manual && !lg.teams.some(function (t) { return t.players.length; })) lg = null;
    lg = lg || fromPasted(ix) || fromSaved(ix);
    if (!lg) { cache = {value: null}; return null; }
    var rostered = new Set();
    lg.teams.forEach(function (t) { t.players.forEach(function (p) { if (!p.unpriced) rostered.add(p.key); }); });
    applyMoves(lg, rostered);
    lg.teams.forEach(function (t) {
      if (t.offSpot) t.notHeld = notHeld(t);
      t.rostered = t.players.length + (t.kdefLines || []).length;   // JEG-2238
    });
    var waivers = lg.linkWaivers || ix.recs.filter(function (r) { return r.ddf !== null && !rostered.has(r.key); })
      .sort(function (a, b) { return b.ddf - a.ddf || a.key.localeCompare(b.key); });
    var value = {name: lg.name, source: lg.source, settings: lg.source === "link" && lg.settings ? lg.settings : engineSettings(),
      me: lg.me, teams: lg.teams, waivers: waivers, waiversFromLink: !!lg.linkWaivers,
      sizeKnown: lg.sizeKnown === undefined ? sizeKnown(lg.source) : lg.sizeKnown};
    if (lg.source !== "link") { value.leagueState = lg.leagueState; value.leagueStateReason = lg.leagueStateReason; value.weeksFilled = lg.weeksFilled; }   // JEG-1685
    cache = {value: value};
    return value;
  }
  // The journey nav (site.js) shows the post-league links when DDF.leagueKnown is true: same source as the pages.
  function syncNav(cur) {
    var known = !!cur;
    if (DDF.leagueKnown === known) return;
    DDF.leagueKnown = known;
    if (DDF.refreshNav) { try { DDF.refreshNav(); } catch (e) { console.error(e); } }
  }
  function changed() {
    cache = null;
    if (!started) return;
    var cur = build();
    syncNav(cur);
    listeners.slice().forEach(function (fn) { try { fn(cur); } catch (e) { console.error(e); } });
  }

  /* ---- settings ---- */
  function toEngine(s) {
    var out = {};
    if (s.scoring) out.scoring = s.scoring;
    if (Number.isInteger(Number(s.teams)) && Number(s.teams) > 0) out.teams = Number(s.teams);
    if (typeof s.superflex === "boolean") { out.superflex = s.superflex; out.superflexSlots = superflexSlots(s); }
    if (Array.isArray(s.slots)) {
      out.roster = {};
      SLOT_KEYS.forEach(function (k, i) { if (Number.isInteger(s.slots[i])) out.roster[k] = s.slots[i]; });
      var kd = kdefSlots(s);   // a whole league's settings: no kdef means 1 K and 1 DEF
      out.roster.K = kd.K;
      out.roster.DST = kd.DST;
    }
    return out;
  }
  function differs(want) {
    var cur = DDF.engine.settings(), r = cur.roster || {};
    if (want.scoring && want.scoring !== cur.scoring) return true;
    if (want.teams && want.teams !== cur.teams) return true;
    if (Number.isInteger(want.superflexSlots) && want.superflexSlots !== (r.SUPERFLEX || 0)) return true;
    return Object.keys(want.roster || {}).some(function (k) { return want.roster[k] !== r[k]; });
  }
  function applySettings() {
    var cur = build();
    if (!cur || cur.source !== "link" || !cur.settings) return false;
    var want = toEngine(cur.settings);
    if (!differs(want)) return false;
    // A chat link's league applies for the visit (the tab's ddf:league re-applies it on every page); only a reader's
    // own confirm on settings.html saves settings (review of PR #1345: links must not overwrite saved settings).
    try { (DDF.engine.applyVisit || DDF.engine.apply)(want); } catch (e) { console.error(e); return false; }
    return true;
  }
  function setSettings(s) {
    var want = toEngine(s || {});
    var cur = build();
    if (cur && cur.source === "link" && DDF.link && DDF.link.update) {
      var next = Object.assign({}, DDF.link.current().settings, {scoring: s.scoring, teams: Number(s.teams), superflex: !!s.superflex, slots: s.slots.slice()});
      if (superflexSlots(s) === 2) next.superflexSlots = 2; else delete next.superflexSlots;
      if (Array.isArray(s.kdef)) next.kdef = s.kdef.slice(); else delete next.kdef;   // JEG-1632
      DDF.link.update({settings: next});
    }
    var out = DDF.engine.apply(want);
    changed();
    return out;
  }

  /* ---- reads on the engine rows ---- */
  function priced(team) { return (team ? team.players : []).filter(function (p) { return !p.unpriced; }); }
  function recsOf(rows, ix) { return rows.map(function (r) { return ix.get(r); }); }
  // Engine rows for the Analyst charts and Live market figures: a chart's fill-in estimate (row.estimated[k]) is not that
  // chart's own number, so it never counts; the chart does not price him, which is an implied 0 (Jeremy, 2026-11-08,
  // JEG-1393 decision 4: "No price is an implied 0"). A real null (a chart that does not run) stays null. Then the
  // Analyst charts average (F.MARKET_KEY, withChartAverage) is added. DDF Value is untouched.
  /*<private>*/// The analyst charts that are current, when at least two of the three are (Jeremy 2026-11-18, option A; the rule of
  // find-engine.js and build-trade.js). Below two there are none: the Analyst charts average has no value.
  function currentAnalyst() {
    var C = window.TradeValueCurveControls, info = C && C.getSourceInfo ? C.getSourceInfo() : [];
    return ANALYST.filter(function (k) { return info.some(function (i) { return i.key === k && i.available; }); });
  }
  function analystCharts() { var on = currentAnalyst(); return on.length >= 2 ? on : []; }
  // JEG-2139 (Jeremy, 2026-12-24: "Start on DDF Value, so both sides are judged on the same numbers"): what "Their valuation"
  // starts on in Build a Trade and Trade & Waiver Recommendations. Below two current analyst charts it is DDF Value, with
  // the line the page shows; at two it is the Analyst charts again. A start, never a pick: it is not saved or put in a link.
  function theirStart() {
    var C = window.TradeValueCurveControls, info = C && C.getSourceInfo ? C.getSourceInfo() : [];
    if (!info.length || analystCharts().length) return {token: "Market", note: ""};
    return {token: "DDF", note: "Their valuation starts on DDF Value right now, because fewer than two analyst charts are current."};
  }
  // The "Their valuation" the reader picked on this page, kept with this visit's history entry (a reload, Back). null: none.
  function theirPick(value) {
    var state = history.state && typeof history.state === "object" ? history.state : {};
    if (value === undefined) return typeof state.theirValuation === "string" ? state.theirValuation : null;
    try { history.replaceState(Object.assign({}, state, {theirValuation: value}), ""); } catch (e) { /* this visit only */ }
    return value;
  }
  // The one place an estimate becomes the implied 0: rows with each chart in keys at 0 where it only has an estimate.
  function listedRows(rows, keys) {
    return rows.map(function (r) {
      var est = r.estimated || {};
      if (!keys.some(function (k) { return est[k]; })) return r;
      var v = Object.assign({}, r.values);
      keys.forEach(function (k) { if (est[k]) v[k] = 0; });
      return Object.assign({}, r, {values: v});
    });
  }
  function chartRows(rows) { return F().withChartAverage(listedRows(rows, ANALYST.concat([LIVE])), analystCharts()); }
  // JEG-2143 (Jeremy, 2026-12-29: "A: Count 0 there too"): the rows a trade search or fit check reads. Only a current analyst
  // chart counts 0: one that is late, held or failed keeps its row as it is and is left out by the caller. Live market is
  // not an analyst chart, so its estimate still counts in a fit.
  function fitRows(rows) { return listedRows(rows, currentAnalyst()); }/*</private>*//*<public>// Market Consensus rows: the engine's own `perceived` value as it is (null when it has fewer than 2 current sources).
  function perceivedRows(rows) { return rows.slice(); }</public>*/
  function lineup(team) {
    var recs = priced(team), rows = recs.map(function (r) { return r.row; });
    var byRow = new Map(recs.map(function (r) { return [r.row, r]; }));
    var shape = DDF.engine.settings().roster;
    var L = F().lineupValue(rows, shape, VALUE_KEY);
    var slots = {};
    POS_ROWS.forEach(function (s) { slots[s] = recsOf(L.slots[s] || [], byRow); });
/*<private>*/    // The chart figures count a fill-in estimate as 0 (chartRows). Each chart side is complete when every DDF starter has
    // a value there; a bench player without one adds nothing (JEG-1393 decision 4, 2026-11-08).
    var listed = chartRows(rows), byOrig = new Map(rows.map(function (r, i) { return [r, listed[i]]; }));
    var A = F().lineupValue(listed, shape, F().MARKET_KEY);
    var Lv = F().lineupValue(listed, shape, LIVE);
    var startersListed = function (key) { return L.starters.every(function (r) { return finite(byOrig.get(r).values[key]); }); };
    var side = function (v, key) { return {starterValue: v.starterValue, total: v.total, complete: startersListed(key), starters: v.starters.length, unvalued: v.unvalued.length}; };/*</private>*//*<public>    // Market Consensus side: complete when every DDF starter has a Market Consensus value (a null is never 0).
    var MK = F().MARKET_KEY, P = F().lineupValue(rows, shape, MK);
    var perceived = {starterValue: P.starterValue, total: P.total, complete: L.starters.every(function (r) { return finite(r.values[MK]); }), starters: P.starters.length, unvalued: P.unvalued.length};</public>*/
    return {starters: recsOf(L.starters, byRow), bench: recsOf(L.bench, byRow), unvalued: recsOf(L.unvalued, byRow), slots: slots, empty: L.empty,
      unpriced: (team ? team.players : []).filter(function (p) { return p.unpriced; }),
/*<private>*/      starterValue: L.starterValue, benchValue: L.benchValue, total: L.total, counts: L.counts,
      analyst: side(A, F().MARKET_KEY), live: side(Lv, LIVE)};/*</private>*//*<public>      starterValue: L.starterValue, benchValue: L.benchValue, total: L.total, counts: L.counts, perceived: perceived};</public>*/
  }
  function median(values) { return window.TradeValueTeamSummary.median(values); }
  var tierOf = function (ratio) { return ratio >= STRONG ? "strong" : ratio >= AVERAGE ? "average" : "weak"; };
  function rostered(cur) { return cur ? cur.teams.filter(function (t) { return priced(t).length > 0; }) : []; }
  function positionTiers() {
    var cur = build();
    var teams = rostered(cur);
    var lines = new Map(teams.map(function (t) { return [t.index, lineup(t)]; }));
    var shape = DDF.engine.settings().roster;
    var medians = {};
    POS_ROWS.forEach(function (pos) {
      medians[pos] = [];
      for (var i = 0; i < (shape[pos] || 0); i += 1) {
        var vals = teams.map(function (t) { var p = lines.get(t.index).slots[pos][i]; return p ? p.ddf : null; }).filter(finite);
        medians[pos].push(vals.length ? median(vals) : null);
      }
    });
    var out = teams.map(function (t) {
      var L = lines.get(t.index), positions = {};
      POS_ROWS.forEach(function (pos) {
        var meds = medians[pos];
        if (!meds.length) return;
        var players = L.slots[pos], score = 0, medianSum = 0, value = 0;
        meds.forEach(function (m, i) {
          if (!finite(m)) return;
          var v = players[i] ? players[i].ddf : 0;   // an empty slot is a real hole: nobody on the roster can start there
          value += v; score += Math.min(v, CAP * m); medianSum += m;
        });
        var ratio = medianSum > 0 ? score / medianSum : null;
        positions[pos] = {ratio: ratio, tier: ratio === null ? null : tierOf(ratio), value: value, score: score, medianSum: medianSum,
          players: players, empty: L.empty[pos] || 0};
      });
      return {index: t.index, name: t.name, positions: positions};
    });
    return {slots: medians, teams: out};
  }
  function rankTier(rank, n) { return rank <= Math.round(n / 3) ? "strong" : rank <= Math.round(2 * n / 3) ? "average" : "weak"; }
  /*<private>*/var COLUMNS = ["starter", "roster", "analystStarter", "analystRoster"];/*</private>*//*<public>var COLUMNS = ["starter", "roster"];</public>*/
  function leagueTable() {
    var cur = build();
    var rows = rostered(cur).map(function (t) {
      var L = lineup(t);
/*<private>*/      return {index: t.index, name: t.name, mine: cur.me === t.index, starter: L.starterValue, roster: L.total,
        analystStarter: L.analyst.starterValue, analystRoster: L.analyst.total, analystComplete: L.analyst.complete, ranks: {}, tiers: {}};/*</private>*//*<public>      return {index: t.index, name: t.name, mine: cur.me === t.index, starter: L.starterValue, roster: L.total, ranks: {}, tiers: {}};</public>*/
    });
    /*<private>*/// JEG-1862: with no analyst average every analyst lineup sums to 0. That is no data, never a 0: null, not ranked.
    if (!rows.some(function (r) { return r.analystRoster > 0; })) rows.forEach(function (r) { r.analystStarter = r.analystRoster = null; r.analystHeld = true; });/*</private>*/
    COLUMNS.forEach(function (c) {
      rows.forEach(function (r) {
        if (r[c] === null) { r.ranks[c] = r.tiers[c] = null; return; }
        r.ranks[c] = 1 + rows.filter(function (o) { return o[c] > r[c]; }).length;   // ties share the better rank
        r.tiers[c] = rankTier(r.ranks[c], rows.length);
      });
    });
    return rows;
  }
  function partnerTags(team) {
    var L = lineup(team);
/*<private>*/    var ddf = L.starterValue, analyst = L.analyst.starterValue, live = L.live.starterValue;
    // A starter a chart does not list has no chart value, so an incomplete lineup is not judged against that chart
    // (missing is never 0: it would shrink the chart total and fake an edge). Review of PR #1345.
    var ra = L.analyst.complete && analyst > 0 ? ddf / analyst : null, rl = L.live.complete && live > 0 ? ddf / live : null;
    var tags = [];
    if (ra !== null && ra >= EDGE) tags.push("edge");
    if (ra !== null && ra < 1) tags.push("analyst");
    if (rl !== null && rl < 1) tags.push("live");
    return {ddf: ddf, analyst: analyst, live: live, ratioAnalyst: ra, ratioLive: rl, tags: tags, lineup: L,
      analystComplete: Boolean(L.analyst.complete), liveComplete: Boolean(L.live.complete)};/*</private>*//*<public>    // Partner-rank tie-break: DDF starter value / Market Consensus starter value, higher first; a lineup with a starter
    // Market Consensus does not value is not judged (null, sorted last).
    var ddf = L.starterValue, perceived = L.perceived.starterValue;
    var ratio = L.perceived.complete && perceived > 0 ? ddf / perceived : null;
    return {ddf: ddf, perceived: perceived, ratioPerceived: ratio, tags: [], lineup: L, perceivedComplete: Boolean(L.perceived.complete)};</public>*/
  }
  // Partner ranking (JEG-1560, docs/claude-log/2026-11-07-jeg1560-partners-ranking.md). Only positionTiers() ratios
  // (1.0 = the league's middle team at that position), their tiers and partnerTags().ratioAnalyst; no new value math.
  // A position counts only where the published tiers line up (Strong >= 1.10 on one side, Weak < 0.90 on the other):
  //   get(p)  = theirs Strong and mine Weak ? min(theirs - 1, 1 - mine) : 0
  //   give(p) = mine Strong and theirs Weak ? min(mine - 1, 1 - theirs) : 0
  //   score   = sum over QB, RB, WR, TE of get + give; ties by ratioAnalyst (higher first, not judged last), then index.
  // Without my team the score is null and the order is the tie-break alone.
  var FIT_POS = ["QB", "RB", "WR", "TE"];
  function partnerRank() {
    var cur = build();
    if (!cur) return [];
    var tiers = positionTiers();
    var byIndex = new Map(tiers.teams.map(function (t) { return [t.index, t]; }));
    var mine = cur.me !== null ? byIndex.get(cur.me) || null : null;
    var ratio = function (t, p) { var x = t && t.positions[p]; return x && finite(x.ratio) ? x.ratio : null; };
    var rows = cur.teams.filter(function (t) { return t.index !== cur.me && t.players.length; }).map(function (team) {
      var theirs = byIndex.get(team.index) || null, tags = partnerTags(team), get = [], give = [], score = null;
      if (mine) {
        score = 0;
        FIT_POS.forEach(function (p) {
          var m = ratio(mine, p), t = ratio(theirs, p);
          if (m === null || t === null) return;
          var g = t >= STRONG && m < AVERAGE ? Math.min(t - 1, 1 - m) : 0, v = m >= STRONG && t < AVERAGE ? Math.min(m - 1, 1 - t) : 0;
          if (g > 0) get.push({pos: p, amount: g, mine: m, theirs: t});
          if (v > 0) give.push({pos: p, amount: v, mine: m, theirs: t});
          score += g + v;
        });
        var big = function (a, b) { return b.amount - a.amount || FIT_POS.indexOf(a.pos) - FIT_POS.indexOf(b.pos); };
        get.sort(big); give.sort(big);
      }
      return {index: team.index, name: team.name, score: score, get: get, give: give, twoWay: get.length > 0 && give.length > 0,
        /*<private>*/ratioAnalyst: tags.ratioAnalyst, partner: tags};/*</private>*//*<public>ratioPerceived: tags.ratioPerceived, partner: tags};</public>*/
    });
    rows.sort(function (a, b) {
      if (a.score !== null && b.score !== null && a.score !== b.score) return b.score - a.score;
      /*<private>*/var ra = a.ratioAnalyst, rb = b.ratioAnalyst;/*</private>*//*<public>var ra = a.ratioPerceived, rb = b.ratioPerceived;</public>*/
      if (ra !== rb) { if (ra === null) return 1; if (rb === null) return -1; return rb - ra; }
      return a.index - b.index;
    });
    rows.forEach(function (r, i) { r.rank = i + 1; });
    return rows;
  }

  /* ---- workspace choices (session store, shared with find.html / waivers.html) ---- */
  function getList(key) { var v = DDF.state ? DDF.state.get(key, []) : []; return Array.isArray(v) ? v.map(String) : []; }
  function setList(key, list) { if (DDF.state) DDF.state.set(key, (list || []).map(String)); }

  /*<public>// JEG-2161: settingsReady is the league and its settings, without waiting for the player values; ready waits for both.
  </public>*/var /*<private>*/ready = Promise.all([DDF.engine.ready/*</private>*//*<public>settingsReady = Promise.all([DDF.engine.leagueReady</public>*/, DDF.link && DDF.link.ready ? DDF.link.ready.catch(function () { return null; }) : null]).then(begin);
  function begin() {
    started = true;
    cache = null;
    applySettings();
    DDF.engine.on(changed);
    document.addEventListener("ddf:link", function () { setTimeout(function () { changed(); applySettings(); }, 0); });
    window.addEventListener("storage", function (e) { if (e.key === WS_KEY) changed(); });
    var cur = build();
    syncNav(cur);
    return cur;
  }
  /*<public>var ready = settingsReady.then(function () { return DDF.engine.ready; }).then(function () { return build(); });
  </public>*/ready.catch(function (e) { console.error(e); });
  /* JEG-2205: as DDF.engine.arrived. Resolves when the league is in, also after ready was rejected; never rejects. */
  var arrived = new Promise(function (resolve) {
    ready.then(resolve, function () { DDF.engine.arrived.then(function () { if (!started) resolve(begin()); }); });
  });

  DDF.league = {
    ready: ready, arrived: arrived,/*<public> settingsReady: settingsReady,</public>*/
    current: function () { return started ? build() : null; },
    applySettings: applySettings,
    setSettings: setSettings,
    myTeam: function () { var c = DDF.league.current(); return c && c.me !== null ? c.teams[c.me] : null; },
    opponents: function () { var c = DDF.league.current(); return c ? c.teams.filter(function (t) { return t.index !== c.me && t.players.length; }) : []; },
    lineup: lineup,
    positionTiers: positionTiers,
    leagueTable: leagueTable,
    partnerTags: partnerTags,
    partnerRank: partnerRank,
    tierOf: tierOf,
    moves: function () { return readMoves(); },
    setMoves: function (list) { var kept = !!DDF.state && DDF.state.set("moves", Array.isArray(list) ? list : []); changed(); return kept; },
    held: function () { return getList("hold"); },
    setHeld: function (keys) { setList("hold", keys); },
    skipped: function () { return getList("skip"); },
    setSkipped: function (names) { setList("skip", names); },
    waiversOn: function () { try { return sessionStorage.getItem("ddf:waivers") !== "0"; } catch (e) { return true; } },
    setWaiversOn: function (on) { try { sessionStorage.setItem("ddf:waivers", on ? "1" : "0"); } catch (e) { /* this visit only */ } },
    /*<private>*/chartRows: chartRows, fitRows: fitRows, analystCharts: analystCharts, theirStart: theirStart, theirPick: theirPick,/*</private>*//*<public>perceivedRows: perceivedRows,</public>*/
    refresh: changed,
    on: function (fn) { listeners.push(fn); return function () { listeners = listeners.filter(function (f) { return f !== fn; }); }; },
    /*<private>*/RULES: {CAP: CAP, STRONG: STRONG, AVERAGE: AVERAGE, EDGE: EDGE, ANALYST: ANALYST, LIVE: LIVE, VALUE_KEY: VALUE_KEY}/*</private>*//*<public>RULES: {CAP: CAP, STRONG: STRONG, AVERAGE: AVERAGE, EDGE: EDGE, VALUE_KEY: VALUE_KEY}</public>*/
  };
})();
