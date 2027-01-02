/* DDF weekly planner (JEG-1736, staging). Pure: no DOM, no network. Loaded by the staging pages and by deno test.
 * Weekly scoring only (Jeremy, 2026-11-27, revision 3): each side's best legal lineup from weekly projections, a win
 * chance from the projected margin plus a weekly spread, Yahoo's number beside it. DDF Value is never read here.
 * Missing is never 0: a player with no projection is listed as unscored with its reason; a team week whose lineup
 * cannot be scored from real data is null.
 *
 * globalThis.DDFWeekly:
 *   plan(summary, weekly, opts)            -> the Season Plan planner (docs/signed-in-features.md)
 *   slotsOf(summary)                       -> starter slots, e.g. ["QB","WR","WR","WR","RB","RB","TE","W/R/T","K","DEF"]
 *   lineup(slots, players)                 -> best legal lineup for one team week
 *   teamWeek(summary, weekly, roster, week)-> Lineup for a roster (array of snapshot roster entries) in one week
 *   winChance(margin, sd)                  -> P(win) for a projected margin and one team's weekly sd
 *   fitSpread(summary)                     -> {sd, basis, n}
 */
(function (root) {
  "use strict";
  var ELIGIBLE = {
    QB: ["QB"], RB: ["RB"], WR: ["WR"], TE: ["TE"], K: ["K"], DEF: ["DEF"], "D/ST": ["DEF"], DST: ["DEF"],
    "W/R/T": ["RB", "WR", "TE"], FLEX: ["RB", "WR", "TE"],
    "W/R": ["RB", "WR"], "RB/WR": ["RB", "WR"], WRRB_FLEX: ["RB", "WR"],
    "W/T": ["WR", "TE"], "WR/TE": ["WR", "TE"], REC_FLEX: ["WR", "TE"],
    "Q/W/R/T": ["QB", "RB", "WR", "TE"], OP: ["QB", "RB", "WR", "TE"], SUPER_FLEX: ["QB", "RB", "WR", "TE"]
  };
  var DEFAULT_SD = 22; // one team's weekly sd when the league gives too few Yahoo matchups to fit it
  var GOALS = [
    {id: "high_score", label: "Weekly high score"},
    {id: "record", label: "Best regular-season record"},
    {id: "seed", label: "Playoff seed"},
    {id: "playoffs", label: "Win the playoffs"}
  ];

  function num(x) { return typeof x === "number" && isFinite(x) ? x : null; }
  function isNum(x) { return typeof x === "number" && isFinite(x); }
  function r1(x) { return x === null ? null : Math.round(x * 10) / 10; }
  function r3(x) { return x === null ? null : Math.round(x * 1000) / 1000; }
  function posOf(p) { var s = String((p && p.position) || "").toUpperCase(); return s === "DST" || s === "D/ST" ? "DEF" : s; }
  function ord(n) { var s = ["th", "st", "nd", "rd"], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); }
  function rec(t) { var s = t.wins + "-" + t.losses; return t.ties ? s + "-" + t.ties : s; }

  // ---------- normal distribution ----------
  function phi(z) { // standard normal cdf (Abramowitz-Stegun 7.1.26, error < 1.5e-7)
    var t = 1 / (1 + 0.3275911 * Math.abs(z) / Math.SQRT2);
    var y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-z * z / 2);
    return z >= 0 ? (1 + y) / 2 : (1 - y) / 2;
  }
  function phiInv(p) { // Acklam's rational approximation
    var a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
    var b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
    var c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
    var d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
    var q, r;
    if (p < 0.02425) { q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
    if (p > 1 - 0.02425) { q = Math.sqrt(-2 * Math.log(1 - p)); return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
    q = p - 0.5; r = q * q;
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  }
  function winChance(margin, sd) { return margin === null ? null : phi(margin / (sd * Math.SQRT2)); }
  function rng(seed) { // mulberry32
    var s = seed >>> 0;
    return function () { s += 0x6D2B79F5; var t = s; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }
  function gauss(rand) { var u = 1 - rand(), v = rand(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }

  // The weekly spread, fitted from Yahoo's own projections and win probabilities in this league (unplayed games):
  // p = phi(margin / (sd * sqrt 2)), so sd = margin / (sqrt 2 * phiInv(p)). Median over matchups.
  function fitSpread(summary) {
    var est = [];
    (summary.schedule || []).forEach(function (w) {
      (w.matchups || []).forEach(function (m) {
        var pp = m.projected_points || [], wp = m.win_probability || [];
        if (m.status === "final" || m.status === "live" || num(pp[0]) === null || num(pp[1]) === null || num(wp[0]) === null) return;
        var p = wp[0], margin = pp[0] - pp[1];
        if (p <= 0.03 || p >= 0.97 || Math.abs(p - 0.5) < 0.04 || Math.abs(margin) < 2) return;
        var z = phiInv(p);
        if (z * margin <= 0) return; // Yahoo's favourite is not the projection's favourite: no information on sd
        est.push(margin / (Math.SQRT2 * z));
      });
    });
    if (est.length < 3) return {sd: DEFAULT_SD, basis: "default " + DEFAULT_SD + " points (too few Yahoo matchups to fit)", n: est.length};
    est.sort(function (a, b) { return a - b; });
    var sd = est[Math.floor(est.length / 2)];
    sd = Math.max(12, Math.min(40, sd));
    return {sd: r1(sd), basis: "fitted from Yahoo's projections and win chances in " + est.length + " matchups", n: est.length};
  }

  // ---------- lineups ----------
  function slotsOf(summary) {
    var st = summary.settings || {};
    var rp = (st.roster_positions || []).filter(function (s) { return ELIGIBLE[s]; });
    if (rp.length) return rp;
    var r = (st.ddf && st.ddf.roster) || {QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, K: 1, DST: 1}, out = [];
    ["QB", "RB", "WR", "TE"].forEach(function (p) { for (var i = 0; i < (r[p] || 0); i++) out.push(p); });
    for (var i = 0; i < (r.FLEX || 0); i++) out.push("W/R/T");
    if (st.ddf && st.ddf.superflex) for (var j = 0; j < (st.ddf.superflexSlots || 1); j++) out.push("Q/W/R/T");
    for (var k = 0; k < (r.K || 0); k++) out.push("K");
    for (var l = 0; l < (r.DST || 0); l++) out.push("DEF");
    return out;
  }
  function canFill(p, slot) {
    var el = ELIGIBLE[slot] || [];
    return el.indexOf(p.pos) >= 0;
  }
  // Dedicated slots first, then narrow flex, then wide: flex sets nest on every platform DDF reads, so greedy by
  // points within that order is the best legal lineup.
  function slotOrder(slots) {
    return slots.map(function (s, i) { return {slot: s, i: i, w: (ELIGIBLE[s] || []).length}; })
      .sort(function (a, b) { return a.w - b.w || a.i - b.i; });
  }
  // true when every pair of slot eligibility sets is nested or disjoint (then greedy in slotOrder is optimal)
  function nests(slots) {
    var sets = slots.map(function (s) { return ELIGIBLE[s] || []; });
    return sets.every(function (a) { return sets.every(function (b) {
      var ab = a.every(function (x) { return b.indexOf(x) >= 0; }), ba = b.every(function (x) { return a.indexOf(x) >= 0; });
      var meet = a.some(function (x) { return b.indexOf(x) >= 0; });
      return ab || ba || !meet;
    }); });
  }
  // exhaustive search over the few players who could start (top k per position, k = slots that take it)
  function exactPicks(slots, real) {
    var cap = {}; slots.forEach(function (s) { (ELIGIBLE[s] || []).forEach(function (p) { cap[p] = (cap[p] || 0) + 1; }); });
    var seen = {}, cand = real.filter(function (p) { seen[p.pos] = (seen[p.pos] || 0) + 1; return seen[p.pos] <= (cap[p.pos] || 0); });
    var order = slotOrder(slots), best = {v: -1, pick: null}, pick = new Array(slots.length), used = {};
    (function go(k, v) {
      if (k === order.length) { if (v > best.v) best = {v: v, pick: pick.slice()}; return; }
      var o = order[k], any = false;
      cand.forEach(function (p) {
        if (used[p.player_id] || !canFill(p, o.slot)) return;
        any = true; used[p.player_id] = true; pick[o.i] = p; go(k + 1, v + p.points); used[p.player_id] = false;
      });
      pick[o.i] = null; go(k + 1, v); // leaving it empty is always legal
    })(0, 0);
    return best.pick;
  }
  function lineup(slots, players) {
    // a player on bye cannot start: he sits on the bench as BYE, and a slot nobody else can fill is empty (a real 0)
    var real = players.filter(function (p) { return p.points !== null && !p.bye; })
      .sort(function (a, b) { return b.points - a.points || (a.player_id < b.player_id ? -1 : 1); });
    var missing = players.filter(function (p) { return p.points === null; });
    var used = {}, starters = new Array(slots.length), empty = [];
    var exact = nests(slots) ? null : exactPicks(slots, real);
    slotOrder(slots).forEach(function (o) {
      var pick = exact ? exact[o.i] : real.filter(function (p) { return !used[p.player_id] && canFill(p, o.slot); })[0];
      if (pick) { used[pick.player_id] = true; starters[o.i] = Object.assign({slot: o.slot}, pick); }
      else { empty.push(o.slot); starters[o.i] = {slot: o.slot, player_id: null, name: null, pos: null, points: null, note: "Empty"}; }
    });
    // A slot left empty by byes and outs is a real 0. One a missing player could have filled is missing data.
    var blocked = empty.filter(function (s) { return missing.some(function (p) { return canFill(p, s); }); });
    var total = blocked.length ? null : starters.reduce(function (t, s) { return t + (s.points || 0); }, 0);
    return {
      total: total === null ? null : r1(total),
      starters: starters,
      bench: real.filter(function (p) { return !used[p.player_id] && !p.assumed; }).concat(players.filter(function (p) { return p.bye; })), // an assumed waiver pickup never sits on a bench
      empty_slots: empty,
      unscored: missing.map(function (p) { return {player_id: p.player_id, name: p.name, pos: p.pos, reason: p.note || "No projection"}; }),
      reason: blocked.length ? "No projection for a player who would start at " + blocked.join(", ") : null
    };
  }
  var SRC_NAME = {espn: "ESPN", sleeper: "Sleeper", espn_live: "ESPN"};
  function kickText(ms) {
    return new Date(ms).toLocaleString("en-US", {weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short"});
  }
  function firstKick(weekly, week) {
    var ks = Object.keys((weekly.kickoffs || {})[String(week)] || {}).map(function (t) { return Date.parse(weekly.kickoffs[String(week)][t]); }).filter(isFinite);
    return ks.length ? Math.min.apply(null, ks) : null;
  }
  function playerWeek(weekly, entry, week) {
    var w = weekly.players[entry.player_id] || {};
    var c = (w.weeks || {})[String(week)] || null;
    var pos = posOf(entry);
    return {
      player_id: entry.player_id, name: entry.name, pos: pos, nfl_team: entry.nfl_team || null,
      points: c ? num(c.points) : null, source: c ? c.source : null, status: entry.status || null,
      rescored: c && c.source ? c.rescored !== false : null,
      source_tag: c && c.source ? SRC_NAME[c.source] + (c.rescored === false ? " · default scoring" : " · your scoring") : null,
      source_label: c && c.source ? (c.rescored === false ? SRC_NAME[c.source] + "'s default scoring, not your league's" : SRC_NAME[c.source] + " projected stats, rescored with your league's scoring") : null,
      bye: !!(c && c.bye), note: c ? c.note : (weekly.players[entry.player_id] ? "No projection this week" : "Not in the weekly read"),
      slot_now: entry.slot || null, match: w.match || null
    };
  }
  var RESERVE = {IR: true, "IR+": true, NA: true, TAXI: true}; // reserve slots cannot start without a roster move
  function active(roster) { return (roster || []).filter(function (e) { return !RESERVE[String(e.slot || "").toUpperCase()]; }); }
  // K and DEF streaming (Jeremy, 2026-11-27): when a team's kicker or defense is on bye or at replacement value, assume
  // a waiver pickup worth the average of the top four available that week (so it does not hinge on winning one claim).
  // Same for opponents. It is a quiet assumed move, not a call-out.
  function streamPlayers(summary, weekly, week, slots, startedFn) {
    var out = [];
    ["K", "DEF"].forEach(function (pos) {
      if (!slots.some(function (sl) { return (ELIGIBLE[sl] || []).indexOf(pos) >= 0; })) return;
      var pool = (summary.free_agents || []).filter(function (f) { return posOf(f) === pos && !(startedFn && startedFn(f)); })
        .map(function (f) { return playerWeek(weekly, f, week); })
        .filter(function (p) { return p.points !== null && !p.bye && p.points > 0; })
        .sort(function (a, b) { return b.points - a.points; }).slice(0, 4);
      if (!pool.length) return;
      var avg = pool.reduce(function (a, p) { return a + p.points; }, 0) / pool.length;
      out.push({player_id: "stream:" + pos, name: "Waiver " + (pos === "K" ? "kicker" : "defense"), pos: pos, nfl_team: null, points: r1(avg), source: "assumed", status: null, bye: false,
        assumed: true, rescored: true, source_tag: "Waiver avg", pool: pool.map(function (p) { return p.name + " " + p.points.toFixed(1); }),
        source_label: "Assumed waiver pickup: the average of the top " + pool.length + " available (" + pool.map(function (p) { return p.name + " " + p.points.toFixed(1); }).join(", ") + ")",
        note: "Assumed pickup (top-" + pool.length + " waiver average)"});
    });
    return out;
  }
  function teamWeek(summary, weekly, roster, week, slots) {
    slots = slots || slotsOf(summary);
    return lineup(slots, active(roster).map(function (e) { return playerWeek(weekly, e, week); }).concat(streamPlayers(summary, weekly, week, slots)));
  }
  // The live week: the team's score so far (Yahoo) plus the best lineup still open. A current starter whose NFL game
  // has kicked off is locked in his slot (his points are in the score so far); the open slots take the best players
  // who have not played yet.
  var TEAM_ALIAS = {LAR: "LA", JAC: "JAX", WSH: "WAS"};
  function kickoffOf(weekly, entry, week) {
    var t = String(entry.nfl_team || "").toUpperCase(); t = TEAM_ALIAS[t] || t;
    var at = ((weekly.kickoffs || {})[String(week)] || {})[t];
    return at ? Date.parse(at) : null;
  }
  // An opponent's lineup (Jeremy, 2026-11-27, JEG-1737 rule A): the lineup as set on the platform, with obvious holes
  // filled — a starter on bye, projected 0 (ESPN's sign of an out week), listed Out/IR in the current week, or an
  // empty slot gets the best bench player for that slot. Nothing else changes. Our own team uses its best lineup,
  // because the page's moves tell you to set it.
  var OUTS = {O: true, IR: true, PUP: true, NFI: true, SUSP: true, NA: true, "IR-R": true, OUT: true, INJURY_RESERVE: true, SUSPENSION: true}; // Yahoo codes, then ESPN's
  function setFilled(summary, weekly, roster, week, slots, opts) {
    opts = opts || {};
    var ros = active(roster);
    var gone = function (e, p) { return p.bye || p.points === 0 || (week === opts.cur && OUTS[String(e.status || "").toUpperCase()]); };
    var need = slots.slice(), kept = [], holes = [], used = {}, stream = streamPlayers(summary, weekly, week, slots, opts.started);
    ros.forEach(function (e) {
      if (!e.slot || e.slot === "BN" || !ELIGIBLE[e.slot]) return;
      var i = need.indexOf(e.slot); if (i < 0) return;
      need.splice(i, 1); used[e.player_id] = true;
      var p = playerWeek(weekly, e, week);
      var st = (p.pos === "K" || p.pos === "DEF") && p.points !== null ? stream.filter(function (x) { return x.pos === p.pos; })[0] : null;
      if (gone(e, p) || (st && p.points <= st.points)) holes.push({slot: e.slot, out: p}); else kept.push(Object.assign({slot: e.slot}, p));
    });
    need.forEach(function (sl) { holes.push({slot: sl, out: null}); });
    var bench = ros.filter(function (e) { return !used[e.player_id]; }).map(function (e) { return playerWeek(weekly, e, week); })
      .filter(function (p) { return !(p.bye || p.points === 0 || (week === opts.cur && OUTS[String(p.status || "").toUpperCase()])); });
    var fill = lineup(holes.map(function (h) { return h.slot; }), bench.concat(stream));
    var missing = kept.filter(function (k) { return k.points === null; });
    var total = missing.length || fill.total === null ? null : r1(kept.reduce(function (a, k) { return a + k.points; }, 0) + fill.total);
    var order = function (x) { var i = slots.indexOf(x.slot); return i < 0 ? 99 : i; };
    return {
      total: total, rule: "set_filled",
      starters: kept.concat(fill.starters).sort(function (a, b) { return order(a) - order(b); }),
      bench: fill.bench.concat(holes.filter(function (h) { return h.out; }).map(function (h) { return Object.assign({}, h.out, {note: (h.out.bye ? "BYE" : "Out") + ": replaced in the set lineup"}); })),
      empty_slots: fill.empty_slots,
      unscored: missing.map(function (k) { return {player_id: k.player_id, name: k.name, pos: k.pos, reason: (k.note || "No projection") + " (in the set lineup)"}; }).concat(fill.unscored),
      reason: missing.length ? "A starter in their set lineup has no projection" : fill.reason,
      filled: holes.map(function (h, i) { var inn = fill.starters.filter(function (x) { return x.slot === h.slot; })[0]; return {slot: h.slot, out: h.out ? h.out.name : null, "in": inn && inn.player_id ? inn.name : null}; })
    };
  }
  function weekFor(summary, weekly, roster, week, slots, rule, cur) {
    return rule === "set" ? setFilled(summary, weekly, roster, week, slots, {cur: cur}) : teamWeek(summary, weekly, roster, week, slots);
  }
  function liveWeek(summary, weekly, team, week, slots, banked, now, rule) {
    var full = weekFor(summary, weekly, team.roster, week, slots, rule, week);
    if (banked === null) return full;
    var started = function (e) { var k = kickoffOf(weekly, e, week); return k !== null && k <= now; };
    var ros = active(team.roster);
    var locked = ros.filter(function (e) { return e.slot && e.slot !== "BN" && ELIGIBLE[e.slot] && started(e); });
    var open = slots.slice();
    locked.forEach(function (e) { var i = open.indexOf(e.slot); if (i >= 0) open.splice(i, 1); });
    var restRos = ros.filter(function (e) { return locked.indexOf(e) < 0 && !started(e); });
    var l = rule === "set" ? setFilled(summary, weekly, restRos, week, open, {cur: week, started: started})
      : lineup(open, restRos.map(function (e) { return playerWeek(weekly, e, week); }).concat(streamPlayers(summary, weekly, week, open, started)));
    var GAME_MS = 3.5 * 3600 * 1000; // a game's length, for the share of a game in progress still to come
    var inPlay = 0;
    var lockedRows = locked.map(function (e) {
      var p = playerWeek(weekly, e, week), k = kickoffOf(weekly, e, week);
      var left = k === null ? 0 : Math.max(0, Math.min(1, (k + GAME_MS - now) / GAME_MS));
      if (left > 0 && p.points !== null) inPlay += p.points * left;
      return Object.assign({}, p, {slot: e.slot, points: null, played: true, note: left > 0 ? "Playing: score so far plus " + Math.round(left * 100) + "% of his projection" : "Played: in the score so far"});
    });
    var stillToCome = l.total === null ? null : l.total + inPlay;
    return Object.assign({}, l, {
      total: stillToCome === null ? null : r1(banked + stillToCome), banked: banked, still_to_come: stillToCome === null ? null : r1(stillToCome), live: true,
      starters: lockedRows.concat(l.starters), played: locked.map(function (e) { return e.name; }),
      bench: l.bench.concat(ros.filter(function (e) { return locked.indexOf(e) < 0 && started(e); }).map(function (e) { return Object.assign(playerWeek(weekly, e, week), {played: true, note: "Played (bench)"}); })),
      full_projection: full.total
    });
  }
  function winChance2(margin, sdA, sdB) { return margin === null ? null : phi(margin / Math.sqrt(sdA * sdA + sdB * sdB)); }

  // ---------- season simulation (regular season, then the bracket) ----------
  function bracketPlan(spots) {
    // first-round pairings by seed, and how the next rounds fill; Yahoo does not reseed.
    if (spots === 2) return {byes: 0, rounds: [[[1, 2]]]};
    if (spots === 4) return {byes: 0, rounds: [[[1, 4], [2, 3]], [["w0", "w1"]]]};
    if (spots === 6) return {byes: 2, rounds: [[[3, 6], [4, 5]], [[1, "w1"], [2, "w0"]], [["w0", "w1"]]]};
    if (spots === 8) return {byes: 0, rounds: [[[1, 8], [4, 5], [2, 7], [3, 6]], [["w0", "w1"], ["w2", "w3"]], [["w0", "w1"]]]};
    return null;
  }

  function plan(summary, weekly, opts) {
    opts = opts || {};
    var RUNS = opts.runs || 10000;
    // objective (Jeremy, 2026-11-29): "championship" (default) = the chance of winning the league championship ("assume
    // the championship goal is the default"); playoff spot and seed count only through it. "money" = expected prize
    // money from settings.payouts (opt-in).
    var objMoney = opts.objective === "money";
    var rand = rng(opts.seed || 1736);
    var st = summary.settings || {};
    var teams = summary.teams || [];
    var meKey = opts.myTeamKey || summary.my_team_key;
    var me = teams.filter(function (t) { return t.team_key === meKey; })[0];
    if (!me) throw new Error("Pick your team first.");
    var slots = slotsOf(summary);
    var spread = fitSpread(summary);
    var sd = spread.sd;
    var cur = num(summary.current_week) || (weekly.weeks || [])[0] || 1;
    var lastReg = num(st.last_regular_week) || (num(st.playoff_start_week) ? st.playoff_start_week - 1 : null);
    var spots = num(st.playoff_teams);
    var bp = spots ? bracketPlan(spots) : null;
    var weeks = (weekly.weeks || []).filter(function (w) { return w >= cur; });
    var regWeeks = weeks.filter(function (w) { return lastReg === null || w <= lastReg; });
    var poWeeks = weeks.filter(function (w) { return lastReg !== null && w > lastReg; });
    var name = {}; teams.forEach(function (t) { name[t.team_key] = t.name; });
    var stand = {}; teams.forEach(function (t) {
      var s = t.standings || {};
      stand[t.team_key] = {wins: s.wins || 0, losses: s.losses || 0, ties: s.ties || 0, pf: num(s.points_for) || 0, rank: num(s.rank)};
    });

    // every team's best lineup, every week
    var now = opts.now ? Date.parse(opts.now) : Date.now();
    // the score so far is as of the snapshot, so a game counts as banked only if it kicked off before the pull
    var lockAt = Math.min(now, Date.parse(summary.pulled_at) || now);
    var schedAt = {}; (summary.schedule || []).forEach(function (w) { schedAt[w.week] = w.matchups || []; });
    var bankedOf = function (k, w) {
      var m = (schedAt[w] || []).filter(function (x) { return x.status === "live" && x.team_keys && x.team_keys.indexOf(k) >= 0; })[0];
      return m ? num((m.points || [])[m.team_keys.indexOf(k)]) : null;
    };
    var tw = {}, sdOf = {}; // tw[team][week] = Lineup; sdOf[team][week] = that week's spread (smaller once games are played)
    teams.forEach(function (t) {
      tw[t.team_key] = {}; sdOf[t.team_key] = {};
      weeks.forEach(function (w) {
        var b = w === cur ? bankedOf(t.team_key, w) : null;
        var rule = t.team_key === meKey ? "best" : "set";
        // a roster change (a trade made now) counts only from opts.fromWeek; earlier weeks keep the rosters in opts.before
        var tt = t;
        if (opts.fromWeek && w < opts.fromWeek && opts.before) { var bt = (opts.before.teams || []).filter(function (x) { return x.team_key === t.team_key; })[0]; if (bt) tt = Object.assign({}, t, {roster: bt.roster}); }
        var l = b === null ? weekFor(summary, weekly, tt.roster, w, slots, rule, cur) : liveWeek(summary, weekly, tt, w, slots, b, lockAt, rule);
        tw[t.team_key][w] = l;
        sdOf[t.team_key][w] = l.live && l.full_projection ? sd * Math.sqrt(Math.max(0.05, Math.min(1, (l.still_to_come || 0) / l.full_projection))) : sd;
      });
    });
    var liveNote = weeks.some(function (w) { return teams.some(function (t) { return tw[t.team_key][w].live; }); });
    function proj(teamKey, w, m) { // a team week's mean: DDF's lineup, else Yahoo's projection (named in sources)
      var l = tw[teamKey] && tw[teamKey][w];
      if (l && l.total !== null) return l.total;
      if (m && w === cur) { var i = m.team_keys.indexOf(teamKey), y = num((m.projected_points || [])[i]); if (y !== null) return y; } // Yahoo only this week
      return null;
    }
    var sched = {}; (summary.schedule || []).forEach(function (w) { sched[w.week] = w.matchups || []; });
    var regGames = []; // [{week, a, b, ma, mb}]
    regWeeks.forEach(function (w) {
      (sched[w] || []).forEach(function (m) {
        if (m.status === "final" || !m.team_keys || m.team_keys.length !== 2) return;
        regGames.push({week: w, a: m.team_keys[0], b: m.team_keys[1], ma: proj(m.team_keys[0], w, m), mb: proj(m.team_keys[1], w, m)});
      });
    });
    var weekMean = {}; weeks.forEach(function (w) {
      var xs = teams.map(function (t) { return proj(t.team_key, w); }).filter(function (x) { return x !== null; });
      weekMean[w] = xs.length ? xs.reduce(function (a, b) { return a + b; }, 0) / xs.length : null;
    });

    var keys = teams.map(function (t) { return t.team_key; });
    // Odds need every game they rest on scored. In a week where no team has a projected total there is nothing to
    // simulate, so the odds are null with the reason: never a coin flip, never today's standings read as a certainty.
    var isDark = function (w) { return weekMean[w] === null; };
    var darkReg = regGames.map(function (g) { return g.week; }).filter(function (w, i, all) { return isDark(w) && all.indexOf(w) === i; });
    var hasBracket = !!(bp && poWeeks.length >= bp.rounds.length);
    var darkPo = hasBracket ? poWeeks.slice(0, bp.rounds.length).filter(isDark) : [];
    var simOk = !darkReg.length, titleOk = hasBracket && simOk && !darkPo.length;
    var darkText = function (ws) { return "no team has a full projected lineup in week" + (ws.length > 1 ? "s " : " ") + ws.join(", "); };
    var oddsReason = !simOk ? darkText(darkReg) : darkPo.length ? darkText(darkPo) : null;
    var myGames = regGames.filter(function (g) { return g.a === meKey || g.b === meKey; });
    var acc = {playoff: 0, top: 0, bye: 0, title: 0, seedSum: 0, n: 0, money: 0};
    var seedCount = {}; keys.forEach(function (k) { seedCount[k] = new Array(teams.length + 1).fill(0); });
    var byWins = {}; // my final wins -> {n, playoff, bye}
    var byGame = myGames.map(function () { return {win: {n: 0, playoff: 0, bye: 0, top: 0, title: 0, runner: 0, money: 0}, loss: {n: 0, playoff: 0, bye: 0, top: 0, title: 0, runner: 0, money: 0}}; });
    var poStake = {}, poScores = {}, poThird = {}; // poStake[w] = my playoff game that week, won or lost -> title and runner-up counts
    // League payouts (settings.payouts): {source, place: {"1": $, "2": $, ...}, high_score_week: $, high_score_through_week,
    // best_record: $}. JEG-1734 makes them editable. Older shape {title, runner_up} is read as places 1 and 2.
    var payouts = opts.payouts || st.payouts || {};
    var places = payouts.place ? payouts.place : (isNum(payouts.title) || isNum(payouts.runner_up) ? {1: payouts.title || 0, 2: payouts.runner_up || 0} : null);
    var thirdGame = !!(places && (isNum(places[3]) || isNum(places["3"])) && places[3] !== places[4]); // a 3rd-place game decides money
    var hsWeekPays = function (w) { return isNum(payouts.high_score_week) && (!isNum(payouts.high_score_through_week) || w <= payouts.high_score_through_week); };
    var hsWins = {}; weeks.forEach(function (w) { hsWins[w] = 0; });
    var poOpp = {}; poWeeks.forEach(function (w) { poOpp[w] = {}; });
    var poAlive = {}; poWeeks.forEach(function (w) { poAlive[w] = 0; });
    var poWin = {}; poWeeks.forEach(function (w) { poWin[w] = 0; });
    var titleBy = {}; keys.forEach(function (k) { titleBy[k] = 0; });

    for (var run = 0; run < RUNS; run++) {
      var W = {}, PF = {};
      keys.forEach(function (k) { W[k] = stand[k].wins + stand[k].ties / 2; PF[k] = stand[k].pf; });
      var score = {}; // score[w][team]
      weeks.forEach(function (w) {
        score[w] = {};
        keys.forEach(function (k) {
          var mu = proj(k, w); if (mu === null) mu = weekMean[w];
          score[w][k] = mu === null ? null : mu + (sdOf[k] ? sdOf[k][w] : sd) * gauss(rand);
        });
        var best = null, bk = null;
        keys.forEach(function (k) { if (score[w][k] !== null && (best === null || score[w][k] > best)) { best = score[w][k]; bk = k; } });
        if (bk === meKey) hsWins[w]++;
      });
      var myResults = [];
      regGames.forEach(function (g) {
        var sa = g.ma === null ? score[g.week][g.a] : g.ma + (score[g.week][g.a] - (proj(g.a, g.week) === null ? weekMean[g.week] : proj(g.a, g.week)));
        var sb = g.mb === null ? score[g.week][g.b] : g.mb + (score[g.week][g.b] - (proj(g.b, g.week) === null ? weekMean[g.week] : proj(g.b, g.week)));
        if (sa === null || sb === null) { if (g.a === meKey || g.b === meKey) myResults.push(null); return; }
        PF[g.a] += sa; PF[g.b] += sb;
        var aw = sa > sb;
        W[aw ? g.a : g.b] += 1;
        if (g.a === meKey || g.b === meKey) myResults.push((g.a === meKey) === aw);
      });
      var order = keys.slice().sort(function (x, y) { return W[y] - W[x] || PF[y] - PF[x]; });
      var seed = {}; order.forEach(function (k, i) { seed[k] = i + 1; seedCount[k][i + 1]++; });
      var mySeed = seed[meKey], inPo = spots ? mySeed <= spots : false, hasBye = bp && bp.byes ? mySeed <= bp.byes : false;
      acc.n++; acc.seedSum += mySeed; if (inPo) acc.playoff++; if (mySeed === 1) acc.top++; if (hasBye) acc.bye++;
      var fw = W[meKey] - stand[meKey].ties / 2;
      byWins[fw] = byWins[fw] || {n: 0, playoff: 0, bye: 0};
      byWins[fw].n++; if (inPo) byWins[fw].playoff++; if (hasBye) byWins[fw].bye++;
      myResults.forEach(function (won, i) { if (won === null) return; var b = byGame[i][won ? "win" : "loss"]; b.n++; if (inPo) b.playoff++; if (hasBye) b.bye++; if (mySeed === 1) b.top++; });
      // the bracket, one round per playoff week; with a 3rd-place payout, the semifinal losers play for it in the last week
      if (titleOk) {
        var bySeed = {}; order.forEach(function (k, i) { bySeed[i + 1] = k; });
        var prev = [], prevLosers = [], runner = null, third = null, fourth = null, myPo = [], elimPlace = null;
        var lastR = bp.rounds.length - 1;
        bp.rounds.forEach(function (round, ri) {
          var w = poWeeks[ri], next = [], losers = [];
          var res = function (x) { return typeof x === "string" ? prev[+x.slice(1)] : bySeed[x]; };
          var games = round.map(function (pair) { return [res(pair[0]), res(pair[1]), "main"]; });
          if (ri === lastR && ri > 0 && prevLosers.length === 2 && thirdGame) games.push([prevLosers[0], prevLosers[1], "third"]);
          games.forEach(function (gm) {
            var a = gm[0], b = gm[1];
            var sa = score[w][a], sb = score[w][b];
            var win = sa === null || sb === null ? (rand() < 0.5 ? a : b) : sa > sb ? a : b, lose = win === a ? b : a;
            if (a === meKey || b === meKey) {
              var o = a === meKey ? b : a;
              poOpp[w][o] = (poOpp[w][o] || 0) + 1; poAlive[w]++;
              if (gm[2] === "third") poThird[w] = (poThird[w] || 0) + 1;
              var os = o === a ? sa : sb; if (os !== null) (poScores[w] = poScores[w] || []).push(os); // the score I would need to beat
              if (win === meKey) poWin[w]++;
              myPo.push({w: w, won: win === meKey});
            }
            if (gm[2] === "main") {
              next.push(win); losers.push(lose);
              if (ri === lastR) runner = lose;
              // a loser before the final finishes just below the teams still alive (2 per game next round): 3rd, 5th, ...
              else if (lose === meKey) elimPlace = 2 * bp.rounds[ri + 1].length + 1;
            }
            else { third = win; fourth = lose; }
          });
          prev = next; prevLosers = losers;
        });
        titleBy[prev[0]]++;
        if (prev[0] === meKey) acc.title++;
        var tWon = prev[0] === meKey, rWon = runner === meKey;
        var place = tWon ? 1 : rWon ? 2 : third === meKey ? 3 : fourth === meKey ? 4 : elimPlace; // no 3rd-place game: semifinal losers tie for 3rd
        // money from where I finish (league payouts), plus a best-record prize if the league pays one
        var money = places ? (place ? (places[place] || 0) : 0) + (isNum(payouts.best_record) && mySeed === 1 ? payouts.best_record : 0) : null;
        if (money !== null) acc.money += money;
        myResults.forEach(function (won, i) { if (won === null) return; var bk = byGame[i][won ? "win" : "loss"]; if (tWon) bk.title++; if (rWon) bk.runner++; if (money !== null) bk.money += money; });
        myPo.forEach(function (x) { var ps = poStake[x.w] = poStake[x.w] || {win: {n: 0, title: 0, runner: 0, money: 0}, loss: {n: 0, title: 0, runner: 0, money: 0}}; var bk = ps[x.won ? "win" : "loss"]; bk.n++; if (tWon) bk.title++; if (rWon) bk.runner++; if (money !== null) bk.money += money; });
      }
    }
    var P = function (x) { return r3(x / acc.n); };
    var simOut = !simOk ? {runs: null, playoff_p: null, top_seed_p: null, bye_p: null, title_p: null, expected_seed: null, by_final_wins: [], reason: oddsReason} : {
      reason: oddsReason, runs: acc.n, playoff_p: spots ? P(acc.playoff) : null, top_seed_p: P(acc.top), bye_p: bp && bp.byes ? P(acc.bye) : null,
      title_p: titleOk ? P(acc.title) : null, expected_seed: r1(acc.seedSum / acc.n),
      by_final_wins: Object.keys(byWins).map(Number).sort(function (a, b) { return a - b; }).map(function (w) {
        var b = byWins[w]; return {wins: w, p_reach: P(b.n), playoff_p: r3(b.playoff / b.n), bye_p: bp && bp.byes ? r3(b.bye / b.n) : null};
      })
    };
    var fw0 = stand[meKey].wins;
    var clinch = simOut.by_final_wins.filter(function (b) { return b.playoff_p === 1 && b.p_reach >= 0.001; })[0];
    var safe = simOut.by_final_wins.filter(function (b) { return b.playoff_p >= 0.95 && b.p_reach >= 0.001; })[0];
    simOut.clinch_wins = clinch ? clinch.wins : null;
    simOut.safe_wins = safe ? safe.wins : null;

    // ---------- the games ----------
    // A game's stake: what winning it instead of losing it is worth across the goals the result decides (title,
    // runner-up, best record; seeding has no own prize in USO and is inside the title odds). Dollars where the league's
    // payout is known; otherwise points of title odds (1 = one percentage point of title chance; best record = 20).
    // The weekly high score is not here: points decide it, not the result, so it shows as expected dollars on its own.
    // d P(my score is the week's highest) / d my mean, by numeric integration over normal scores
    function hsSlope(w) {
      var others = keys.filter(function (k) { return k !== meKey; }).map(function (k) { var mu = proj(k, w); return {mu: mu === null ? weekMean[w] : mu, s: sdOf[k][w]}; })
        .filter(function (o) { return o.mu !== null; });
      var mu0 = proj(meKey, w), s0 = sdOf[meKey][w];
      if (mu0 === null) return 0;
      var P = function (mu) {
        var tot = 0, steps = 240, lo = mu - 5 * s0, dx = 10 * s0 / steps;
        for (var i = 0; i < steps; i++) {
          var x = lo + (i + 0.5) * dx, f = Math.exp(-0.5 * Math.pow((x - mu) / s0, 2)) / (s0 * Math.sqrt(2 * Math.PI));
          var prod = 1; for (var j = 0; j < others.length; j++) prod *= phi((x - others[j].mu) / others[j].s);
          tot += f * prod * dx;
        }
        return tot;
      };
      return (P(mu0 + 0.5) - P(mu0 - 0.5));
    }
    function priceStake(g, dTitle, dRunner, dTop, dMoney) {
      if (places) { // the league's payouts are known: the stake is the change in expected prize money
        g.stake.dollars = isNum(dMoney) ? Math.round(dMoney) : null;
        g.stake.title_points = null; g.stake.unpriced = [];
        g.stake.text = isNum(dMoney) ? "a $" + Math.max(0, Math.round(dMoney)) + " game (prize money at stake)" : null; // below 0 is simulation noise
        return;
      }
      var dollars = 0, priced = false, te = 0, unpriced = false;
      var add = function (key, d, teWeight) {
        if (!isNum(d)) return;
        if (isNum(payouts[key])) { dollars += payouts[key] * d; priced = true; }
        else if (teWeight) { te += teWeight * d; unpriced = true; }
      };
      add("title", dTitle, 100); add("runner_up", dRunner, 0); add("best_record", dTop, 20);
      g.stake.dollars = priced ? Math.round(dollars) : null;
      g.stake.title_points = unpriced ? r1(te) : null;
      g.stake.text = (priced ? "$" + Math.round(dollars) : "") + (priced && unpriced ? " + " : "") + (unpriced ? r1(te).toFixed(1) + " pts of title odds" : "") + " at stake";
      g.stake.unpriced = ["title", "runner_up", "best_record"].filter(function (k) { return !isNum(payouts[k]); });
    }
    function oddsText(o) {
      if (!o) return null;
      var pc = function (x) { return x >= 0.995 && x < 1 ? ">99%" : x > 0 && x < 0.005 ? "<1%" : Math.round(100 * x) + "%"; };
      var pair = function (lab, x) { return lab + " " + pc(x.win) + " with a win, " + (x.loss === 0 ? "out with a loss" : pc(x.loss) + " with a loss"); };
      return o.title ? pair("Title odds", o.title) : o.playoffs ? pair("Playoff odds", o.playoffs) : null;
    }
    var gamesOut = [];
    var myWinP = [];
    weeks.forEach(function (w) {
      var phase = poWeeks.indexOf(w) >= 0 ? "playoffs" : "regular";
      var m = (sched[w] || []).filter(function (x) { return x.team_keys && x.team_keys.indexOf(meKey) >= 0; })[0] || null;
      var oppKey = m ? m.team_keys[1 - m.team_keys.indexOf(meKey)] : null;
      var i = m ? m.team_keys.indexOf(meKey) : -1;
      var mine = Object.assign({team_key: meKey, name: me.name}, tw[meKey][w]);
      var theirs = oppKey ? Object.assign({team_key: oppKey, name: name[oppKey]}, tw[oppKey][w]) : null;
      var margin = theirs && mine.total !== null && theirs.total !== null ? r1(mine.total - theirs.total) : null;
      var ddf = margin === null ? null : r3(winChance2(margin, sdOf[meKey][w], sdOf[oppKey][w]));
      // Yahoo's number only for the current week (Jeremy, 2026-11-27): later weeks Yahoo projects lineups as they sit today
      var yahoo = w === cur && m && num((m.win_probability || [])[i]) !== null ? m.win_probability[i] : null;
      var yp = w === cur && m && num((m.projected_points || [])[i]) !== null ? {mine: m.projected_points[i], theirs: num(m.projected_points[1 - i])} : null;
      var totals = keys.map(function (k) { return {k: k, t: proj(k, w)}; }).filter(function (x) { return x.t !== null; }).sort(function (a, b) { return b.t - a.t; });
      var myRank = totals.map(function (x) { return x.k; }).indexOf(meKey) + 1;
      var topOther = totals.filter(function (x) { return x.k !== meKey; })[0];
      var g = {
        week: w, phase: phase, status: m ? m.status : null,
        opp: oppKey ? {team_key: oppKey, name: name[oppKey], wins: stand[oppKey].wins, losses: stand[oppKey].losses, ties: stand[oppKey].ties, rank: stand[oppKey].rank, playoff_p: spots && simOk ? r3(seedCount[oppKey].slice(1, spots + 1).reduce(function (a, b) { return a + b; }, 0) / acc.n) : null} : null,
        opp_note: null, likely: null,
        mine: mine, theirs: theirs, margin: margin,
        win: {ddf: ddf, yahoo: yahoo}, yahoo_proj: yp,
        high_score: {chance: isDark(w) ? null : r3(hsWins[w] / acc.n), my_rank: myRank || null, of: totals.length, top: topOther ? {name: name[topOther.k], total: r1(topOther.t)} : null},
        stake: {playoffs: null, seed: null}, type: phase === "playoffs" ? "playoff" : null, goals: [], moves: []
      };
      if (phase === "playoffs" && !oppKey) {
        var alive = poAlive[w] || 0;
        g.opp_note = !titleOk ? "Set by the bracket, which could not be simulated: " + (oddsReason || "the full bracket is not in the data") + "."
          : !alive ? "Set by the bracket. You do not reach this game in the simulation."
          : poThird[w] ? "Set by the bracket: the final in " + Math.round(100 * (alive - poThird[w]) / acc.n) + "% of runs, the 3rd-place game in " + Math.round(100 * poThird[w] / acc.n) + "%."
          : "Set by the bracket. You reach this game in " + Math.round(100 * alive / acc.n) + "% of runs.";
        g.likely = Object.keys(poOpp[w] || {}).map(function (k) { return {team_key: k, name: name[k], p: r3(poOpp[w][k] / Math.max(1, alive)), total: r1(proj(k, w))}; })
          .sort(function (a, b) { return b.p - a.p; }).slice(0, 3);
        if (alive) g.win.ddf = r3(poWin[w] / alive);
        // the score to clear (Jeremy, 2026-11-27): from who gets in and how they score, the opponent's score across the
        // runs where you play this game; most likely target = the median, range = the middle half of outcomes
        var sc = (poScores[w] || []).slice().sort(function (x, y) { return x - y; });
        var q = function (f) { return sc.length ? r1(sc[Math.min(sc.length - 1, Math.floor(f * sc.length))]) : null; };
        if (sc.length) g.target = {score: q(0.5), low: q(0.25), high: q(0.75), runs: sc.length, mine: mine.total};
        if (g.likely.length && g.likely[0].total !== null && mine.total !== null) g.margin = r1(mine.total - g.likely[0].total);
      }
      var gi = myGames.map(function (x) { return x.week; }).indexOf(w);
      if (gi >= 0 && !simOk) myWinP.push(g.win.ddf); // its win chance still counts; its stake is unknown
      else if (gi >= 0) {
        var bw = byGame[gi].win, bl = byGame[gi].loss;
        var rate = function (b, k) { return b.n ? b[k] / b.n : null; };
        var sp = rate(bw, "playoff") !== null && rate(bl, "playoff") !== null ? r3(rate(bw, "playoff") - rate(bl, "playoff")) : null;
        var key2 = bp && bp.byes ? "bye" : "top";
        var ss = rate(bw, key2) !== null && rate(bl, key2) !== null ? r3(rate(bw, key2) - rate(bl, key2)) : null;
        var tp = rate(bw, "top") !== null && rate(bl, "top") !== null ? rate(bw, "top") - rate(bl, "top") : null;
        g.stake = {playoffs: spots ? sp : null, seed: ss, top_seed: tp === null ? null : r3(tp), seed_basis: key2 === "bye" ? "first-round bye" : "1st seed"};
        var p = g.win.ddf;
        var s1 = Math.abs(sp || 0), s2 = Math.abs(ss || 0);
        // framework §3b: free = stake about 0; seed game = moves the seed more than the odds of getting in;
        // bankable = 75%+ or a low stake; must-win = high stake and 35-65%; favored 65-75%; uphill under 35%
        g.type = s1 < 0.02 && s2 < 0.02 ? "free" : s2 > s1 && s2 >= 0.05 ? "seed_game"
          : (p !== null && p >= 0.75) || s1 < 0.05 ? "bankable" : p === null ? "must_win" : p > 0.65 ? "favored" : p < 0.35 ? "uphill" : "must_win";
        myWinP.push(p);
        var titleSim = titleOk; // title and runner-up counts exist only with the full bracket
        var diff = function (k) { var a = rate(bw, k), b = rate(bl, k); return a === null || b === null ? null : a - b; };
        priceStake(g, titleSim ? diff("title") : null, titleSim ? diff("runner") : null, tp, titleSim ? diff("money") : null);
        // Championship: a regular-season game is worth its swing in title odds (the bracket is played from each seed, so a
        // playoff spot and the seed count only through it). Without the full bracket: its swing in playoff odds.
        g.stake.odds = {playoffs: spots ? {win: r3(rate(bw, "playoff")), loss: r3(rate(bl, "playoff"))} : null,
          seed: ss === null ? null : {win: r3(rate(bw, key2)), loss: r3(rate(bl, key2)), basis: g.stake.seed_basis},
          title: titleSim && bw.n && bl.n ? {win: r3(bw.title / bw.n), loss: r3(bl.title / bl.n)} : null};
        g.odds_stake = Math.max(0, g.stake.odds.title ? g.stake.odds.title.win - g.stake.odds.title.loss : (sp || 0)); /* below 0 is simulation noise */
        if (!g.stake.odds.title && sp === null) g.odds_stake = null;
        g.odds_basis = g.stake.odds.title ? "title" : sp === null ? null : "playoffs";
        if (!titleSim && g.stake.text) g.stake.text += places ? "" : " (title odds need " + (hasBracket ? "projections for the playoff weeks" : "the full bracket") + ", so only best record counts)";
        if (!titleSim && places) g.stake.text = hasBracket ? "Stake needs projections for the playoff weeks" : "Stake needs the full bracket";
      }
      if (phase === "playoffs" && poStake[w] && poStake[w].win.n && poStake[w].loss.n) {
        var pw = poStake[w].win, pl = poStake[w].loss;
        priceStake(g, pw.title / pw.n - pl.title / pl.n, pw.runner / pw.n - pl.runner / pl.n, 0, pw.money / pw.n - pl.money / pl.n);
        g.stake.odds = {title: {win: r3(pw.title / pw.n), loss: r3(pl.title / pl.n)}}; // a playoff game: its swing in title odds
        g.odds_stake = Math.max(0, pw.title / pw.n - pl.title / pl.n); g.odds_basis = "title";
        if (places && thirdGame && w === poWeeks[poWeeks.length - 1] && g.stake.text) // the last week is the final or the 3rd-place game
          g.stake.text += " (final: $" + ((places[1] || 0) - (places[2] || 0)) + ", 3rd-place game: $" + ((places[3] || 0) - (places[4] || 0)) + ")";
      }
      if (hsWeekPays(w) && isNum(g.high_score.chance)) g.high_score.expected_dollars = Math.round(payouts.high_score_week * g.high_score.chance * 100) / 100;
      else if (isNum(payouts.high_score_week)) g.high_score.no_payout = true; // e.g. USO pays the high score in weeks 1-15 only
      // dollars per projected point this week: the game's stake times how much a point moves the win chance, plus the
      // high-score payout times how much a point moves the chance of the week's top score (Portfolio Value in $/pt)
      var sdM = sdOf[meKey][w], sdO = oppKey ? sdOf[oppKey][w] : sd, sdd = Math.sqrt(sdM * sdM + sdO * sdO);
      var reach = phase === "playoffs" ? (poAlive[w] || 0) / acc.n : 1; // the stake is conditional on playing the game; per-point weights are not
      var dens = isNum(g.margin) ? Math.exp(-0.5 * Math.pow(g.margin / sdd, 2)) / (sdd * Math.sqrt(2 * Math.PI)) : null;
      g.reach = phase === "playoffs" && !titleOk ? null : r3(reach);
      // odds per projected point this week (the Wins & title objective): the game's odds stake times how much a point
      // moves the win chance; no payouts and no high score in it
      g.odds_per_point = isNum(g.odds_stake) && dens !== null ? reach * g.odds_stake * dens : null;
      if (places) {
        var lg = isNum(g.stake.dollars) && dens !== null ? reach * g.stake.dollars * dens : null;
        var lh = hsWeekPays(w) ? payouts.high_score_week * hsSlope(w) : 0;
        g.dollars_per_point = lg === null && !lh ? null : Math.round(((lg || 0) + lh) * 100) / 100;
      }
      if (objMoney && g.high_score.chance >= 0.08) g.goals.push("high_score");
      if (phase === "regular" && g.stake.top_seed !== null && Math.abs(g.stake.top_seed) >= 0.02) g.goals.push("record");
      if (phase === "regular" && g.stake.seed !== null && Math.abs(g.stake.seed) >= 0.02) g.goals.push("seed");
      if (phase === "playoffs" || (g.stake.playoffs !== null && Math.abs(g.stake.playoffs) >= 0.02)) g.goals.push("playoffs");
      if (!objMoney) { // Championship: the stake reads as title odds (Season Plan keeps percentages), and no $ anywhere
        g.stake.text = oddsText(g.stake.odds);
        g.stake.unpriced = [];
        delete g.high_score.expected_dollars;
      }
      g.objective = objMoney ? "money" : "championship";
      g.moves = movesFor(summary, weekly, me, w, slots, mine, cur, m, {now: now, lockAt: lockAt});
      gamesOut.push(g);
    });

    // wins distribution over the remaining regular-season games (independent games, DDF win chances)
    var dist = [1];
    myWinP.forEach(function (p) {
      if (p === null) return;
      var nx = new Array(dist.length + 1).fill(0);
      dist.forEach(function (v, k) { nx[k] += v * (1 - p); nx[k + 1] += v * p; });
      dist = nx;
    });
    var counted = myWinP.filter(function (p) { return p !== null; }).length;
    var winsOut = {dist: dist.map(function (p, k) { return {wins: k, p: r3(p)}; }).reverse(), expected: r1(dist.reduce(function (a, p, k) { return a + p * k; }, 0)), games: counted};

    // header sentences
    var s0 = stand[meKey], need = [];
    var left = myGames.length;
    need.push(rec(s0) + ", " + (s0.rank ? ord(s0.rank) : "rank unknown") + ". " + (left ? left + " regular-season game" + (left === 1 ? "" : "s") + " left." : "Regular season done."));
    if (spots && oddsReason) need.push((simOk ? "Title odds are" : "Playoff and title odds are") + " not available: " + oddsReason + ".");
    if (spots && simOk) {
      if (simOut.playoff_p === 1) need.push("You make the playoffs in every simulated season.");
      else if (simOut.playoff_p === 0) need.push("You miss the playoffs in every simulated season. The weekly high score is still live.");
      else {
        var c = simOut.clinch_wins, sf = simOut.safe_wins;
        if (c !== null) need.push("Win " + Math.max(0, c - fw0) + " more and you make the playoffs in every simulated season" + (sf !== null && sf < c ? "; win " + Math.max(0, sf - fw0) + " and you make it in " + Math.round(100 * (simOut.by_final_wins.filter(function (b) { return b.wins === sf; })[0].playoff_p)) + "% of them." : "."));
        else if (sf !== null) need.push("Win " + Math.max(0, sf - fw0) + " more and you make the playoffs in at least 95% of simulated seasons.");
        need.push("Playoff chance now: " + Math.round(100 * simOut.playoff_p) + "%.");
      }
      if (bp && bp.byes && simOut.bye_p !== null && simOut.bye_p > 0 && simOut.bye_p < 1) {
        var byeAt = simOut.by_final_wins.filter(function (b) { return b.bye_p !== null && b.bye_p >= 0.5; })[0];
        if (byeAt) need.push("Win " + Math.max(0, byeAt.wins - fw0) + " for a first-round bye in most runs (" + Math.round(100 * simOut.bye_p) + "% now).");
      }
    }

    var hsExpected = gamesOut.filter(function (g) { return g.phase === "regular"; }).reduce(function (a, g) { return a + (g.high_score.chance || 0); }, 0);
    var hsDollars = gamesOut.reduce(function (a, g) { return a + (g.high_score.expected_dollars || 0); }, 0);
    var full = titleOk;
    var expMoney = places && full ? Math.round(acc.money / acc.n) : null;
    var minPlace = places && spots ? Math.min.apply(null, Object.keys(places).filter(function (k) { return +k <= spots; }).map(function (k) { return places[k]; })) : null;
    var psrc = payouts.source ? " (" + payouts.source + ")" : "";
    // Championship: the weekly high score and the best record are not goals in themselves; seed and playoffs show as
    // the steps to the title; no $ in the details
    var pay = objMoney ? payouts : {};
    var goals = GOALS.filter(function (g) { return objMoney ? !(g.id === "record" && payouts.best_record === 0) : g.id !== "high_score" && g.id !== "record"; }).map(function (g) { // no prize, no goal
      var detail = !simOk && g.id !== "high_score" ? "Not available: " + oddsReason : g.id === "high_score" ? (isNum(payouts.high_score_week)
          ? "$" + payouts.high_score_week + " a week" + (isNum(payouts.high_score_through_week) ? " through week " + payouts.high_score_through_week : "") + psrc + ". Expected from the weeks left: $" + hsDollars.toFixed(2) + "."
          : "Expected weekly high scores left: " + hsExpected.toFixed(1)) + (oddsReason ? " Weeks without projections are not counted." : "")
        : g.id === "record" ? (isNum(pay.best_record) ? "$" + pay.best_record + " prize" + psrc + "; " : "") + "best record in " + Math.round(100 * simOut.top_seed_p) + "% of runs"
        : g.id === "seed" ? "Expected seed " + simOut.expected_seed + (simOut.bye_p !== null ? "; bye in " + Math.round(100 * simOut.bye_p) + "%" : "")
        : objMoney && expMoney !== null ? "$" + expMoney + " expected prize money" + psrc + ": playoffs " + Math.round(100 * (simOut.playoff_p || 0)) + "% (worth at least $" + minPlace + "), title " + Math.round(100 * simOut.title_p) + "% ($" + (places[1] || 0) + ")"
        : simOut.title_p !== null ? "Playoffs in " + Math.round(100 * (simOut.playoff_p || 0)) + "%; title in " + Math.round(100 * simOut.title_p) + "%"
        : spots ? "Playoffs in " + Math.round(100 * (simOut.playoff_p || 0)) + "%; title odds " + (hasBracket ? "not available: " + oddsReason : "need the bracket's remaining rounds") : "Playoff format not in the data";
      return {id: g.id, label: g.label, detail: detail};
    });

    var standings = teams.map(function (t) {
      var s = stand[t.team_key], sc = seedCount[t.team_key];
      return {team_key: t.team_key, name: t.name, wins: s.wins, losses: s.losses, ties: s.ties, rank: s.rank, points_for: s.pf,
        playoff_p: spots && simOk ? r3(sc.slice(1, spots + 1).reduce(function (a, b) { return a + b; }, 0) / acc.n) : null,
        title_p: titleOk ? r3(titleBy[t.team_key] / acc.n) : null,
        seed_p: simOk ? sc.slice(1).map(function (x) { return r3(x / acc.n); }) : []};
    }).sort(function (a, b) { return (a.rank || 99) - (b.rank || 99); });

    var sources = [], missing = [];
    var src = weekly.as_of || {};
    sources.push("Player projections: ESPN's weekly projected stat lines" + (src.espn ? " (as of " + src.espn.slice(0, 16).replace("T", " ") + " UTC)" : "") + ", Sleeper's where ESPN has none. Each number on this page carries its source.");
    sources.push("K and DEF: ESPN's weekly projected stat lines, read live" + (src.kdef ? " " + src.kdef.slice(0, 16).replace("T", " ") + " UTC" : "") + ". kickers are joined to ESPN by id where the crosswalk has one, else by NFL team and last name; defenses by NFL team (JEG-1738); ESPN's points-allowed band 18-21 is split three quarters to 14-20 and one quarter to 21-27.");
    var sb = weekly.scoring_basis || {};
    sources.push("Sim win chance: your best legal lineup and the opponent's set lineup (holes filled), from weekly player projections" + (sb.rescored ? " rescored with your league's scoring settings" : " in each source's default scoring (your league's settings are not in the data)") + "; the margin between the two totals becomes a chance with a weekly spread of " + sd + " points per team (" + spread.basis + "). DDF Value and trade values are not used. Yahoo's number is Yahoo's own, shown beside it.");
    if (sb.text) sources.push(sb.text + ((sb.missing || []).length ? " Not in the projected stat lines, so not counted: " + sb.missing.join(", ") + "." : "") + ((sb.notes || []).length ? " " + sb.notes.join("; ") + "." : ""));
    if (liveNote) sources.push("Week " + cur + " is under way: each team's total is its score so far (Yahoo) plus the best lineup among players whose game has not kicked off (nflverse kickoff times), with a spread that shrinks as games are played.");
    sources.push("Lineups: yours is your best legal lineup; each opponent's is the lineup they have set, with players on bye, Out or IR (or projected 0) and empty slots filled by their best bench player, nothing else changed. Yahoo's win chance is shown for the current week only, because for later weeks Yahoo projects lineups as they sit today.");
    sources.push("Kickers and defenses: when a team's kicker or defense is on bye, or no better than the average of the top four available on waivers that week, that average is counted as an assumed pickup (so it does not depend on winning one claim). Every team gets the same assumption.");
    if (!objMoney) sources.push("Optimizing for winning your league championship: every game's stake is its swing in title odds. The bracket is played out from each seed, so a playoff spot and the seed count only through the title odds they bring" + (full ? "" : !simOk ? " (not available: " + oddsReason + ")" : " (" + (hasBracket ? oddsReason : "the full bracket is not in the data") + ", so regular-season games use their swing in playoff odds)") + ". Prize money is not used here (switch Optimize for to Prize money to see it).");
    else if (places) sources.push("Payouts" + psrc + ": " + Object.keys(places).sort().map(function (k) { return ord(+k) + " $" + places[k]; }).join(", ") +
      (isNum(payouts.high_score_week) ? "; weekly high score $" + payouts.high_score_week + (isNum(payouts.high_score_through_week) ? " in weeks 1-" + payouts.high_score_through_week : "") : "") +
      (isNum(payouts.best_record) ? "; best record $" + payouts.best_record : "") + ". A game's stake is the change in expected prize money between winning and losing it; the high score is shown on its own, since points decide it, not the result." +
      (thirdGame ? " The semifinal losers play for 3rd in the last week." : ""));
    else sources.push("Stakes: what winning a game instead of losing it is worth across the title, runner-up and best record, in dollars where the league's payout is known" + (isNum(payouts.high_score_week) ? " (the weekly high score pays $" + payouts.high_score_week + "; it is shown on its own, since points decide it, not the result)" : "") + ". Payouts not set yet count as points of title odds (1 = one point of title chance; best record = 20).");
    sources.push(simOk ? "Season and bracket: " + acc.n.toLocaleString("en-US") + " simulated runs, games independent; tiebreak points for." : "Season and bracket: not simulated, because " + oddsReason + ".");
    if (summary.source && summary.source.kind === "flaim") sources.push("League data via Flaim (stand-in until Yahoo is approved).");
    if (oddsReason) missing.push({what: simOk ? "Title odds" : "Playoff and title odds", reason: oddsReason});
    // a team with no total in a simulated week is filled in, so say which team, which week and with what
    if (simOk) keys.forEach(function (k) {
      var avg = [], yah = [], who = [];
      weeks.forEach(function (w) {
        var l = tw[k][w], g = regGames.filter(function (x) { return x.week === w && (x.a === k || x.b === k); })[0];
        if (l.total !== null || !(g || (titleOk && poWeeks.indexOf(w) >= 0 && poWeeks.indexOf(w) < bp.rounds.length))) return;
        (g && (g.a === k ? g.ma : g.mb) !== null ? yah : avg).push(w);
        (l.unscored || []).forEach(function (u) { if (who.indexOf(u.name) < 0) who.push(u.name); });
      });
      var wk = function (ws) { return "week" + (ws.length > 1 ? "s " : " ") + ws.join(", "); };
      var uses = [avg.length ? "the league-average total in " + wk(avg) : null, yah.length ? "Yahoo's projected total in " + wk(yah) : null].filter(Boolean);
      if (uses.length) missing.push({what: name[k], reason: "No full projected lineup" + (who.length ? " (no projection for " + who.join(", ") + ")" : "") + ", so the odds use " + uses.join(" and ")});
    });
    (weekly.unmatched || []).forEach(function (u) { missing.push({what: u.name, reason: u.reason}); });
    var byTeam = 0;
    Object.keys(weekly.players || {}).forEach(function (id) {
      var p = weekly.players[id];
      if (p.match === "team" || p.match === "team_name") byTeam++;
      else if (p.match === "name") missing.push({what: p.name, reason: "Matched to ESPN by name only; ESPN files him " + ((p.weeks && Object.keys(p.weeks).map(function (w) { return p.weeks[w].note; }).filter(Boolean)[0]) || "under another team").replace(/^ESPN lists him /, "") + ""});
    });
    if (byTeam) missing.push({what: "Kickers and defenses", reason: byTeam + " matched to ESPN by NFL team (no id is shared across platforms for K and DEF)"});
    if (!spots) missing.push({what: "Playoff format", reason: "Playoff teams not in the league data"});

    return {
      league: {name: summary.name, season: summary.season, current_week: cur, last_regular_week: lastReg, playoff_start_week: num(st.playoff_start_week), playoff_teams: spots,
        num_teams: teams.length, trade_deadline: st.trade_deadline || null, scoring: (st.ddf && st.ddf.scoring) || null, pulled_at: summary.pulled_at || null},
      me: {team_key: meKey, name: me.name, wins: s0.wins, losses: s0.losses, ties: s0.ties, rank: s0.rank, points_for: s0.pf},
      standings: standings, spread: spread, wins: winsOut, sim: simOut, need: need, goals: goals, games: gamesOut,
      // waiver money (Jeremy, 2026-11-27): FAAB never comes back, so today's balance is the most a team can have later
      faab: st.waiver_type && st.waiver_type !== "faab" ? null : teams.map(function (t) {
        var sp = standings.filter(function (x) { return x.team_key === t.team_key; })[0] || {};
        return {team_key: t.team_key, name: t.name, faab: num(t.faab_remaining), waiver_priority: num(t.waiver_priority), playoff_p: sp.playoff_p, me: t.team_key === meKey};
      }).sort(function (a, b) { return (b.faab === null ? -1 : b.faab) - (a.faab === null ? -1 : a.faab); }),
      objective: objMoney ? "money" : "championship",
      sources: sources, missing: missing, spreads: sdOf[meKey], payouts: payouts, money: {expected: expMoney, high_score_left: r1(hsDollars), source: payouts.source || null,
        expected_exact: places && full ? acc.money / acc.n : null, high_score_exact: hsDollars}, // unrounded, for comparing two plans
      lineup_rule: "Your lineup: your best legal lineup. Opponents: their lineup as set, with byes, Outs and empty slots filled from their bench (nothing else changed).",
      win_note: "How the Sim is calculated: your best legal lineup against the opponent's lineup as set (byes, Outs and empty slots filled from their bench), from weekly player projections" + (sb.rescored ? " rescored to your league's scoring" : " (each source's default scoring, not your league's)") + "; the gap becomes a chance with a weekly spread of " + sd + " points per team. Yahoo's number, shown for this week only, is Yahoo's own."
    };
  }

  // ---------- moves aimed at one game ----------
  function movesFor(summary, weekly, me, w, slots, mine, cur, m, ctx) {
    ctx = ctx || {};
    var out = [];
    var roster = active(me.roster);
    // one week's total for a roster: the live week counts the score so far plus the open slots
    var totalOf = function (ros) {
      return mine.live ? liveWeek(summary, weekly, {roster: ros}, w, slots, mine.banked, ctx.lockAt, "best").total : teamWeek(summary, weekly, ros, w, slots).total;
    };
    var played = function (e) { var k = kickoffOf(weekly, e, w); return mine.live && k !== null && k <= ctx.now; };
    // advice is about who can still move now, on both sides of the comparison (the total above is as of the snapshot)
    var adv = mine.live ? liveWeek(summary, weekly, me, w, slots, mine.banked, ctx.now, "best") : mine;
    // start/sit: only the current week has a set lineup to compare with; only players yet to play can move
    if (w === cur && (!m || m.status !== "final")) {
      var startersNow = roster.filter(function (e) { return e.slot && e.slot !== "BN" && ELIGIBLE[e.slot] && !played(e); }).map(function (e) { return playerWeek(weekly, e, w); });
      // the assumed K/DEF waiver pickup is not a player you can start: its slots stay out of the start/sit comparison
      var assumedSlots = adv.starters.filter(function (s) { return s.assumed; }).map(function (s) { return s.slot; });
      startersNow = startersNow.filter(function (p) { var i = assumedSlots.indexOf(p.slot_now); if (i < 0) return true; assumedSlots.splice(i, 1); return false; });
      var openBest = adv.starters.filter(function (s) { return s.player_id && !s.played && !s.assumed; });
      var nowOpen = startersNow.reduce(function (a, p) { return a + (p.points || 0); }, 0);
      var bestOpen = openBest.reduce(function (a, p) { return a + (p.points || 0); }, 0);
      var unknown = startersNow.some(function (p) { return p.points === null; }); // a starter with no projection: no made-up gain
      var ins = openBest.filter(function (s) { return startersNow.every(function (p) { return p.player_id !== s.player_id; }); });
      var outs = startersNow.filter(function (p) { return openBest.every(function (s) { return s.player_id !== p.player_id; }); });
      if (!unknown && ins.length && mine.total !== null && bestOpen - nowOpen >= 0.5) {
        var ks = ins.concat(outs).map(function (x) { return kickoffOf(weekly, x, w); }).filter(function (x) { return x !== null; });
        var who = function (x) { return {name: x.name, pos: x.pos, points: x.points, kickoff: kickoffOf(weekly, x, w)}; };
        out.push({kind: "start", text: "Start " + ins.map(function (s) { return s.name; }).join(", ") + (outs.length ? " over " + outs.map(function (p) { return p.name; }).join(", ") : ""), gain: r1(bestOpen - nowOpen),
          when: ks.length ? "before the first of those games, " + kickText(Math.min.apply(null, ks)) : "before their games start", ins: ins.map(who), outs: outs.map(who)});
      }
    }
    // watch: a starter listed Q or D who has not played yet (an injury designation is this week's news only)
    if (w === cur) adv.starters.forEach(function (s) {
      if (!s.player_id || s.played || !/^(Q|D|GTD|QUESTIONABLE|DOUBTFUL)$/i.test(String(s.status || ""))) return;
      var t = totalOf(roster.filter(function (e) { return e.player_id !== s.player_id; }));
      var without = mine.live ? null : teamWeek(summary, weekly, roster.filter(function (e) { return e.player_id !== s.player_id; }), w, slots);
      var sub = without ? without.starters.filter(function (x) { return x.player_id && mine.starters.every(function (y) { return y.player_id !== x.player_id; }); })[0] : null;
      var sk = kickoffOf(weekly, s, w);
      out.push({kind: "watch", pos: s.pos, text: s.name + " is " + s.status + ": if he sits, " + (sub ? sub.name + " starts" : without ? "the slot is empty" : "the next best player starts"), gain: t !== null && mine.total !== null ? r1(t - mine.total) : null,
        when: sk !== null ? "decide before his game, " + kickText(sk) : "decide before his game starts"});
    });
    // adds from the free agents in the snapshot: this week's gain once the cheapest drop is made
    // K and DEF come from the assumed waiver pickup (top-4 average), so they are not separate add moves
    var fas = (summary.free_agents || []).filter(function (fa) { return !played(fa) && posOf(fa) !== "K" && posOf(fa) !== "DEF"; });
    if (fas.length && mine.total !== null) {
      var cands = fas.map(function (fa) {
        var p = playerWeek(weekly, fa, w);
        if (p.points === null || p.bye) return null;
        var t = totalOf(roster.concat([fa]));
        return t === null ? null : {fa: fa, p: p, gain: t - mine.total};
      }).filter(function (x) { return x && x.gain >= 2; }).sort(function (a, b) { return b.gain - a.gain; });
      var shown = {};
      cands.forEach(function (c) {
        if (shown[c.p.pos] || out.filter(function (o) { return o.kind === "add"; }).length >= 2) return;
        var drop = dropCandidate(summary, weekly, roster.concat([c.fa]), slots, w, c.fa.player_id);
        var after = drop ? roster.concat([c.fa]).filter(function (e) { return e.player_id !== drop.player_id; }) : roster.concat([c.fa]);
        var t = totalOf(after), gain = t === null ? null : t - mine.total;
        if (gain === null || gain < 2) return;
        shown[c.p.pos] = true;
        var fk = kickoffOf(weekly, c.fa, w), wk1 = firstKick(weekly, w);
        out.push({kind: "add", text: "Add " + c.fa.name + " (" + c.p.pos + ", " + c.p.points.toFixed(1) + ")" + (drop ? "; drop " + drop.name : ""), gain: r1(gain),
          when: fk !== null ? "before his game, " + kickText(fk) + (wk1 !== null && wk1 < fk ? " (waiver claims run earlier)" : "") : wk1 !== null ? "before week " + w + "'s first game, " + kickText(wk1) : "before week " + w + "'s games start",
          player_id: c.fa.player_id, drop_id: drop ? drop.player_id : null});
      });
    }
    mine.starters.filter(function (x) { return x.assumed; }).forEach(function (x) {
      out.push({kind: "assumed", text: "Pick up a " + (x.pos === "K" ? "kicker" : "defense") + " from waivers: counted at the top-" + x.pool.length + " average, " + x.points.toFixed(1) + " (" + x.pool.join(", ") + ")", gain: null, when: null});
    });
    if (mine.empty_slots.length) out.push({kind: "bye", text: "No one to start at " + mine.empty_slots.join(", ") + (mine.live ? " among players yet to play" : " (byes or outs)"), gain: null, when: null});
    return out;
  }
  // the bench player whose loss costs the least over the weeks left (weekly projections, never DDF Value)
  // noKdef: never K or DEF (the trade pages make no K/DEF recommendations, so they never say "drop your kicker")
  function dropCandidate(summary, weekly, roster, slots, fromWeek, keepId, noKdef) {
    var weeks = (weekly.weeks || []).filter(function (w) { return w >= fromWeek; });
    var base = {}; weeks.forEach(function (w) { base[w] = teamWeek(summary, weekly, roster, w, slots).total; });
    var best = null;
    roster.forEach(function (e) {
      if (RESERVE[String(e.slot || "").toUpperCase()] || e.player_id === keepId || (noKdef && isKdef(posOf(e)))) return;
      var rest = roster.filter(function (x) { return x.player_id !== e.player_id; });
      var cost = 0, ok = true, own = 0;
      weeks.forEach(function (w) {
        var t = teamWeek(summary, weekly, rest, w, slots).total; if (t === null || base[w] === null) ok = false; else cost += base[w] - t;
        own += playerWeek(weekly, e, w).points || 0;
      });
      // ties (several players the lineup never needs) go to the one with the fewest projected points
      if (ok && (best === null || cost < best.cost - 1e-9 || (Math.abs(cost - best.cost) < 1e-9 && own < best.own))) best = {player_id: e.player_id, name: e.name, cost: cost, own: own};
    });
    return best;
  }

  // ---------- Cover (Team page): what each starter's absence costs, week by week, and who covers ----------
  function teamOf(summary, key) { return (summary.teams || []).filter(function (t) { return t.team_key === key; })[0] || null; }
  // Weeks still ahead. Once the current week's first game has kicked off, that week is a live score, not a plan:
  // cover, trade and recommendations count from the next week (the Season Plan page shows the live week on its own terms).
  function weeksLeft(summary, weekly, now) {
    var cur = num(summary.current_week) || 1, t = now ? Date.parse(now) : Date.now();
    var fk = firstKick(weekly, cur);
    return (weekly.weeks || []).filter(function (w) { return w > cur || (w === cur && (fk === null || fk > t)); });
  }
  function cover(summary, weekly, teamKey) {
    var t = teamOf(summary, teamKey || summary.my_team_key); if (!t) throw new Error("Pick your team first.");
    var slots = slotsOf(summary), weeks = weeksLeft(summary, weekly, arguments[3] && arguments[3].now), roster = active(t.roster);
    var base = {}; weeks.forEach(function (w) { base[w] = teamWeek(summary, weekly, roster, w, slots); });
    var startIds = {}; weeks.forEach(function (w) { base[w].starters.forEach(function (s) { if (s.player_id) startIds[s.player_id] = true; }); });
    var starters = roster.filter(function (e) { return startIds[e.player_id] && posOf(e) !== "K" && posOf(e) !== "DEF"; }).map(function (e) {
      var row = {player_id: e.player_id, name: e.name, pos: posOf(e), slot: e.slot || null, status: e.status || null, weeks: {}, total_cost: 0, worst: null, kind: "ok", shared_with: [], _covers: {}};
      var rest = roster.filter(function (x) { return x.player_id !== e.player_id; });
      weeks.forEach(function (w) {
        var me = playerWeek(weekly, e, w), b = base[w];
        var starts = b.starters.some(function (s) { return s.player_id === e.player_id; });
        if (!starts) { row.weeks[w] = {points: me.points, starts: false, bye: me.bye, cost: 0, cover: null}; return; }
        var without = teamWeek(summary, weekly, rest, w, slots);
        var cost = b.total !== null && without.total !== null ? r1(b.total - without.total) : null;
        var inId = without.starters.filter(function (s) { return s.player_id && b.starters.every(function (y) { return y.player_id !== s.player_id; }); })[0] || null;
        var emptyNow = without.empty_slots.length > b.empty_slots.length;
        row.weeks[w] = {points: me.points, starts: true, bye: me.bye, cost: cost, cover: inId ? {player_id: inId.player_id, name: inId.name, points: inId.points} : null, empty: emptyNow};
        if (cost === null) row.total_cost = null; else if (row.total_cost !== null) row.total_cost = r1(row.total_cost + cost);
        if (cost !== null && (!row.worst || cost > row.worst.cost)) row.worst = {week: w, cost: cost};
        if (inId) row._covers[inId.player_id] = (row._covers[inId.player_id] || []).concat([w]);
        var share = me.points ? cost / me.points : null;
        if (emptyNow || (share !== null && share >= 0.5)) row.kind = "hole";
        else if (row.kind !== "hole" && share !== null && share >= 0.25) row.kind = "thin";
      });
      return row;
    });
    // shared cover: one backup covers two or more starters
    var by = {}; starters.forEach(function (r) { Object.keys(r._covers).forEach(function (c) { (by[c] = by[c] || []).push(r.player_id); }); });
    starters.forEach(function (r) {
      Object.keys(r._covers).forEach(function (c) { by[c].forEach(function (id) { if (id !== r.player_id && r.shared_with.indexOf(id) < 0) r.shared_with.push(id); }); });
      delete r._covers;
    });
    var rank = {hole: 0, thin: 1, ok: 2};
    starters.sort(function (a, b) { return rank[a.kind] - rank[b.kind] || (b.total_cost || 0) - (a.total_cost || 0); });
    // No K or DEF (Jeremy, 2026-11-29): "we don't evaluate kickers and defenses in the trade tool, so we shouldn't be
    // surfacing recommendations about them here." The lineups above still count them; Cover lists QB/RB/WR/TE only.
    var notes = ["Cost = your best lineup that week minus your best lineup without him, from weekly projections.",
      "QB, RB, WR and TE only: DDF does not evaluate kickers and defenses, so it does not cover them. Your lineup totals still count them."];
    return {weeks: weeks, starters: starters, notes: notes};
  }

  // ---------- Build a Trade: both sides by week, and player by player ----------
  // a player who arrives in a trade starts on the bench (he can fill a hole, not take a set slot)
  function swap(roster, outIds, ins) { return roster.filter(function (e) { return outIds.indexOf(e.player_id) < 0; }).concat(ins.map(function (e) { return Object.assign({}, e, {slot: "BN"}); })); }
  // The best waiver adds for one roster (Build a Trade, Jeremy 2026-11-29: "we also need to include their waiver adds"):
  // greedy, up to `max` adds, QB/RB/WR/TE only (no K or DEF recommendations), each the free agent that adds the most to
  // the best lineup over the weeks left, with the cheapest non-K/DEF drop when the roster is full. An add must be worth
  // at least 2 points over those weeks. `taken` is shared, so two teams never add the same player.
  function waiverAdds(summary, weekly, roster, weeks, slots, taken, max) {
    var spots = ((summary.settings || {}).roster_positions || []).filter(function (x) { return !RESERVE[String(x).toUpperCase()]; }).length;
    var ros = roster.slice(), adds = [];
    var totals = function (r) { return weeks.map(function (w) { return teamWeek(summary, weekly, r, w, slots).total; }); };
    var gainOver = function (base, r) { var t = totals(r); return weeks.reduce(function (a, w, i) { return t[i] === null || base[i] === null ? a : a + t[i] - base[i]; }, 0); };
    var onRoster = function (id) { return ros.some(function (e) { return e.player_id === id; }); };
    for (var k = 0; k < (max || 2); k++) {
      var base = totals(ros), room = spots > 0 && active(ros).length < spots;
      var cands = (summary.free_agents || []).filter(function (fa) { return !taken[fa.player_id] && !isKdef(posOf(fa)) && !onRoster(fa.player_id); })
        .map(function (fa) { var e = Object.assign({}, fa, {slot: "BN"}); return {e: e, g: gainOver(base, ros.concat([e]))}; })
        .filter(function (c) { return c.g >= 2; }).sort(function (a, b) { return b.g - a.g; }).slice(0, 4);
      var best = null;
      cands.forEach(function (c) {
        var withFa = ros.concat([c.e]);
        var drop = room ? null : dropCandidate(summary, weekly, withFa, slots, weeks[0], c.e.player_id, true);
        if (!room && !drop) return;
        var after = drop ? withFa.filter(function (e) { return e.player_id !== drop.player_id; }) : withFa, g = gainOver(base, after);
        if (g >= 2 && (!best || g > best.gain)) best = {e: c.e, drop: drop, gain: g, roster: after};
      });
      if (!best) break;
      taken[best.e.player_id] = true; ros = best.roster;
      adds.push({player_id: best.e.player_id, name: best.e.name, pos: posOf(best.e), drop: best.drop ? {player_id: best.drop.player_id, name: best.drop.name} : null, gain: r1(best.gain)});
    }
    return {roster: ros, adds: adds};
  }
  function tradeImpact(summary, weekly, myKey, partnerKey, giveIds, getIds, opts) {
    opts = opts || {};
    var me = teamOf(summary, myKey || summary.my_team_key), them = teamOf(summary, partnerKey);
    if (!me || !them) throw new Error("Pick both teams.");
    var slots = slotsOf(summary), weeks = weeksLeft(summary, weekly, opts.now);
    var give = me.roster.filter(function (e) { return giveIds.indexOf(e.player_id) >= 0; });
    var get = them.roster.filter(function (e) { return getIds.indexOf(e.player_id) >= 0; });
    var myAfter = swap(me.roster, giveIds, get), theirAfter = swap(them.roster, getIds, give);
    var myBefore = me.roster, theirBefore = them.roster, added = null;
    if (opts.waivers) { // both teams' best waiver adds, before and after the trade; claims in waiver-priority order
      var wp = function (t) { var x = num(t.waiver_priority); return x === null ? 99 : x; };
      var first = wp(them) < wp(me) ? 1 : 0;
      var claim = function (rosters) {
        var taken = {}, out = [null, null];
        [first, 1 - first].forEach(function (i) { out[i] = waiverAdds(summary, weekly, rosters[i], weeks, slots, taken, 2); });
        return out;
      };
      var pre = claim([me.roster, them.roster]), post = claim([myAfter, theirAfter]);
      myBefore = pre[0].roster; theirBefore = pre[1].roster; myAfter = post[0].roster; theirAfter = post[1].roster;
      added = {before: [pre[0].adds, pre[1].adds], after: [post[0].adds, post[1].adds], first: first};
    }
    var sd = opts.sd || fitSpread(summary).sd;
    var curW = num(summary.current_week);
    // Jeremy, 2026-11-29: "Both rosters need to assume they are putting in their best lineups each week."
    var side = function (t, before, after, rule) {
      var o = {team_key: t.team_key, name: t.name, before: {}, after: {}, delta: {}, total_delta: 0, lineups: {}, rule: rule};
      weeks.forEach(function (w) {
        var b = weekFor(summary, weekly, before, w, slots, rule, curW), a = weekFor(summary, weekly, after, w, slots, rule, curW);
        o.before[w] = b.total; o.after[w] = a.total;
        o.delta[w] = b.total !== null && a.total !== null ? r1(a.total - b.total) : null;
        o.lineups[w] = {before: b, after: a};
        if (o.delta[w] === null) o.total_delta = null; else if (o.total_delta !== null) o.total_delta = r1(o.total_delta + o.delta[w]);
      });
      return o;
    };
    var sides = [side(me, myBefore, myAfter, "best"), side(them, theirBefore, theirAfter, "best")];
    if (added) { sides[0].adds_before = added.before[0]; sides[0].adds_after = added.after[0]; sides[1].adds_before = added.before[1]; sides[1].adds_after = added.after[1]; sides[added.first].claims_first = true; }
    var sched = {}; (summary.schedule || []).forEach(function (w) { sched[w.week] = w.matchups || []; });
    var games = weeks.map(function (w) {
      var m = (sched[w] || []).filter(function (x) { return x.team_keys && x.team_keys.indexOf(me.team_key) >= 0; })[0];
      if (!m) return {week: w, opp_name: null, is_partner: false, win_before: null, win_after: null};
      var ok = m.team_keys[1 - m.team_keys.indexOf(me.team_key)], opp = teamOf(summary, ok);
      var isP = ok === them.team_key;
      // the partner plays its best lineup (both teams in this trade do); any other opponent follows rule A (set lineup,
      // holes filled), as on the Season Plan page
      var cur = num(summary.current_week);
      var ob = isP ? sides[1].before[w] : setFilled(summary, weekly, opp.roster, w, slots, {cur: cur}).total;
      var oa = isP ? sides[1].after[w] : ob;
      var mb = sides[0].before[w], ma = sides[0].after[w];
      return {week: w, opp_name: opp.name, is_partner: isP,
        margin_before: mb !== null && ob !== null ? r1(mb - ob) : null, margin_after: ma !== null && oa !== null ? r1(ma - oa) : null,
        win_before: mb !== null && ob !== null ? r3(winChance(mb - ob, sd)) : null,
        win_after: ma !== null && oa !== null ? r3(winChance(ma - oa, sd)) : null};
    });
    var moving = give.map(function (e) { return {e: e, from: me, to: them}; }).concat(get.map(function (e) { return {e: e, from: them, to: me}; }));
    var players = moving.map(function (x) {
      var fromSide = x.from === me ? sides[0] : sides[1], toSide = x.to === me ? sides[0] : sides[1];
      var wk = {};
      weeks.forEach(function (w) {
        var p = playerWeek(weekly, x.e, w);
        var sb = fromSide.lineups[w].before.starters.some(function (s) { return s.player_id === x.e.player_id; });
        var sa = toSide.lineups[w].after.starters.some(function (s) { return s.player_id === x.e.player_id; });
        wk[w] = {points: p.points, source: p.source, bye: p.bye, note: p.note, starts_before: sb, starts_after: sa};
      });
      return {player_id: x.e.player_id, name: x.e.name, pos: posOf(x.e), nfl_team: x.e.nfl_team || null, status: x.e.status || null, from_team: x.from.name, to_team: x.to.name, weeks: wk};
    });
    sides.forEach(function (s) { delete s.lineups; });
    return {weeks: weeks, sides: sides, games: games, players: players};
  }

  // ---------- Trade & Waiver Recommendations: ranked by weekly gain ----------
  function isKdef(pos) { return pos === "K" || pos === "DEF"; }
  // an add whose drop is K or DEF: the best other drop for that week instead, or null (the live week is not redone)
  function addWithoutKdefDrop(summary, weekly, me, m, g) {
    var ros = active(me.roster);
    var dropped = ros.filter(function (e) { return e.player_id === m.drop_id; })[0];
    if (!dropped || !isKdef(posOf(dropped))) return m;
    var fa = (summary.free_agents || []).filter(function (f) { return f.player_id === m.player_id; })[0];
    if (!fa || g.mine.live || g.mine.total === null) return null; /* the live week counts banked points: not redone here */
    var slots = slotsOf(summary), withFa = ros.concat([fa]);
    var drop = dropCandidate(summary, weekly, withFa, slots, g.week, fa.player_id, true);
    if (!drop) return null; /* the planner's move had a drop, so the roster is full: no add without one */
    var t = teamWeek(summary, weekly, drop ? withFa.filter(function (e) { return e.player_id !== drop.player_id; }) : withFa, g.week, slots).total;
    var gain = t === null ? null : r1(t - g.mine.total);
    if (gain === null || gain < 2) return null;
    return Object.assign({}, m, {text: m.text.replace(/; drop .*$/, "") + (drop ? "; drop " + drop.name : ""), gain: gain, drop_id: drop ? drop.player_id : null});
  }
  // a start/sit move with the K and DEF swaps taken out: K and DEF fill only their own slots, so the gain of the rest is
  // exactly their points in minus their points out. Null when only K or DEF changed.
  function startWithoutKdef(m) {
    var ins = m.ins.filter(function (x) { return !isKdef(x.pos); }), outs = m.outs.filter(function (x) { return !isKdef(x.pos); });
    if (ins.length === m.ins.length && outs.length === m.outs.length) return m;
    if (!ins.length) return null;
    var sum = function (l) { return l.reduce(function (a, x) { return a + (x.points || 0); }, 0); };
    var gain = r1(sum(ins) - sum(outs)); if (gain < 0.5) return null;
    var ks = ins.concat(outs).map(function (x) { return x.kickoff; }).filter(function (x) { return x !== null && x !== undefined; });
    return Object.assign({}, m, {text: "Start " + ins.map(function (x) { return x.name; }).join(", ") + (outs.length ? " over " + outs.map(function (x) { return x.name; }).join(", ") : ""), gain: gain,
      when: ks.length ? "before the first of those games, " + kickText(Math.min.apply(null, ks)) : "before their games start"});
  }
  /* Trades are allowed through the deadline day (Yahoo tradeEndDate), in the viewer's local date. */
  function tradeOpen(dl, now) {
    if (!dl || dl.none || !dl.date) return false;
    var d = now ? new Date(now) : new Date(), pad = function (n) { return (n < 10 ? "0" : "") + n; };
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) <= dl.date;
  }
  function recommendations(summary, weekly, myKey, opts) {
    opts = opts || {};
    var me = teamOf(summary, myKey || summary.my_team_key); if (!me) throw new Error("Pick your team first.");
    var slots = slotsOf(summary), weeks = weeksLeft(summary, weekly, opts.now);
    var p = opts.plan || null;
    // "For your games left": each week's points weighted by what they are worth that week. objective "money": $ per
    // point (league payouts); otherwise Championship (the default, Jeremy 2026-11-29): title odds per point. With neither, plain points.
    var weight = {};
    var money = opts.objective === "money";
    var inDollars = money && !!(p && p.games.some(function (g) { return isNum(g.dollars_per_point); }));
    var inOdds = !money && !!(p && p.games.some(function (g) { return isNum(g.odds_per_point); }));
    weeks.forEach(function (w) {
      var g = p ? p.games.filter(function (x) { return x.week === w; })[0] : null;
      var k = inDollars ? "dollars_per_point" : "odds_per_point";
      weight[w] = inDollars || inOdds ? (g && isNum(g[k]) ? g[k] : 0) : 1;
    });
    var base = {}; weeks.forEach(function (w) { base[w] = teamWeek(summary, weekly, me.roster, w, slots).total; });
    var gainOver = function (roster) {
      var by = {}, tot = 0, wt = 0, ok = true;
      weeks.forEach(function (w) {
        var t = teamWeek(summary, weekly, roster, w, slots).total;
        if (t === null || base[w] === null) { by[w] = null; ok = false; return; }
        by[w] = r1(t - base[w]); tot += t - base[w]; wt += (t - base[w]) * weight[w];
      });
      return {by: by, total: ok ? r1(tot) : null, weighted: ok ? (inOdds ? wt : r1(wt)) : null}; // odds stay unrounded (a chance, for ranking)
    };
    // adds: each free agent, with the drop that costs least once he is in
    // no K or DEF pickups or moves here (Jeremy, 2026-11-29: DDF does not evaluate them in the trade tool); the
    // Season Plan page is the one place their assumed waiver pickups are planned
    var adds = (summary.free_agents || []).filter(function (fa) { return !isKdef(posOf(fa)); }).map(function (fa) {
      var withFa = me.roster.concat([fa]);
      var drop = dropCandidate(summary, weekly, withFa, slots, weeks[0], fa.player_id, true);
      var after = drop ? withFa.filter(function (e) { return e.player_id !== drop.player_id; }) : withFa;
      var g = gainOver(after);
      return {player_id: fa.player_id, name: fa.name, pos: posOf(fa), nfl_team: fa.nfl_team || null, status: fa.status || null, percent_owned: num(fa.percent_owned),
        drop: drop ? {player_id: drop.player_id, name: drop.name} : null, gain_by_week: g.by, total_gain: g.total, weighted_gain: g.weighted};
    }).filter(function (a) { return a.total_gain !== null && a.total_gain >= 0.5; })
      .sort(function (a, b) { return b.total_gain - a.total_gain; }).slice(0, opts.maxAdds || 12);
    // Who else this pickup helps, and the FAAB they have left: context for a bid, not a bid. Gain = what he adds to
    // that team's best lineups over the same weeks (no drop counted), weekly projections only.
    var others = (summary.teams || []).filter(function (t) { return t.team_key !== me.team_key; }).map(function (t) {
      var b = {}; weeks.forEach(function (w) { b[w] = teamWeek(summary, weekly, t.roster, w, slots).total; });
      return {t: t, base: b};
    });
    adds.forEach(function (a) {
      var fa = (summary.free_agents || []).filter(function (f) { return f.player_id === a.player_id; })[0];
      a.rivals = others.map(function (o) {
        var g = 0, ok = true;
        weeks.forEach(function (w) { var t = teamWeek(summary, weekly, o.t.roster.concat([fa]), w, slots).total; if (t === null || o.base[w] === null) ok = false; else g += t - o.base[w]; });
        // a team with a week nobody can score is listed with no number and the reason (after the teams with a number)
        return {team_key: o.t.team_key, name: o.t.name, gain: ok ? r1(g) : null, why: ok ? null : "a week of their lineup has no projection",
          faab: num(o.t.faab_remaining), waiver_priority: num(o.t.waiver_priority), before_drop: true};
      }).filter(function (x) { return x.gain === null || x.gain >= 1; }).sort(function (x, y) { return (y.gain === null ? -1 : y.gain) - (x.gain === null ? -1 : x.gain); }).slice(0, 3);
    });
    // trades: one for one with each other team, both sides' weekly lineups; kept when I gain and they do not lose much
    var trades = [];
    (summary.teams || []).forEach(function (t) {
      if (t.team_key === me.team_key) return;
      var tb = {}; weeks.forEach(function (w) { tb[w] = teamWeek(summary, weekly, t.roster, w, slots).total; });
      me.roster.forEach(function (gv) {
        if (gv.slot === "IR" || posOf(gv) === "K" || posOf(gv) === "DEF") return;
        t.roster.forEach(function (gt) {
          if (gt.slot === "IR" || posOf(gt) === "K" || posOf(gt) === "DEF") return;
          var mine = gainOver(swap(me.roster, [gv.player_id], [gt]));
          if (mine.total === null || mine.total < 2) return;
          var theirs = 0, tok = true, after = swap(t.roster, [gt.player_id], [gv]);
          weeks.forEach(function (w) { var a = teamWeek(summary, weekly, after, w, slots).total; if (a === null || tb[w] === null) tok = false; else theirs += a - tb[w]; });
          if (!tok || theirs < -(opts.partnerSlack || 1)) return;
          trades.push({partner_key: t.team_key, partner_name: t.name, give: [{player_id: gv.player_id, name: gv.name, pos: posOf(gv)}], get: [{player_id: gt.player_id, name: gt.name, pos: posOf(gt)}],
            my_gain_by_week: mine.by, my_total: mine.total, my_weighted: mine.weighted, their_total: r1(theirs), partner_plays_me_week: playsMe(summary, me.team_key, t.team_key, weeks)});
        });
      });
    });
    // Would they say yes? A weekly-lineup gain for us means nothing if the partner would never take it. opts.accept(t)
    // is the live site's acceptance test (Find passes its Natural fit bar: at least 2 live public trade charts call the
    // package even or better for them, Market = trade tools). Without it, trades are not offered at all.
    var before = trades.length;
    trades = typeof opts.accept !== "function" ? [] : trades.filter(function (t) { var m = opts.accept(t); t.market = m || null; return !!(m && !m.unknown && m.ok); });
    var unchecked = before - trades.length; // left out: fails the acceptance test, or a player has no trade chart value
    var key = opts.sort === "games" ? "my_weighted" : "my_total";
    trades.sort(function (a, b) { return (b[key] || 0) - (a[key] || 0); });
    if (opts.sort === "games") adds.sort(function (a, b) { return (b.weighted_gain || 0) - (a.weighted_gain || 0); });
    trades = trades.slice(0, opts.maxTrades || 15);
    // Your moves, in time order: the planner's per-game moves, by when they must happen
    var moves = [];
    if (p) p.games.forEach(function (g) {
      g.moves.forEach(function (m) {
        if (m.kind === "bye" || m.kind === "assumed" || (m.kind === "watch" && isKdef(m.pos))) return;
        if (m.kind === "start" && m.ins) m = startWithoutKdef(m);
        if (m && m.kind === "add" && m.drop_id) m = addWithoutKdefDrop(summary, weekly, me, m, g);
        if (!m) return;
        moves.push({week: g.week, kind: m.kind, text: m.text, gain: m.gain, when: m.when || "week " + g.week, when_sort: g.week * 10 + (m.kind === "add" ? 0 : m.kind === "start" ? 2 : 1), player_id: m.player_id || null});
      });
    });
    var dl = summary.settings && summary.settings.trade_deadline;
    if (trades.length && tradeOpen(dl, opts.now)) moves.push({week: null, kind: "trade", text: "Trade window: best idea " + trades[0].give[0].name + " for " + trades[0].get[0].name + " (" + (trades[0].my_total > 0 ? "+" : "") + trades[0].my_total + " over the weeks left)", gain: trades[0].my_total, when: "by " + dl.date + " (trade deadline)", when_sort: 0});
    moves.sort(function (a, b) { return a.when_sort - b.when_sort; });
    if (inDollars) { // the weighted gains are expected dollars
      adds.forEach(function (x) { if (isNum(x.weighted_gain)) x.weighted_gain = Math.round(x.weighted_gain * 100) / 100; });
      trades.forEach(function (x) { if (isNum(x.my_weighted)) x.my_weighted = Math.round(x.my_weighted * 100) / 100; });
    }
    return {weeks: weeks, weight: weight, weight_unit: inDollars ? "$" : inOdds ? "title odds" : "points", objective: inDollars ? "money" : inOdds ? "championship" : "points", adds: adds, trades: trades, trades_unchecked: unchecked, moves_in_time: moves,
      me: {faab: num(me.faab_remaining), waiver_priority: num(me.waiver_priority), faab_budget: num((summary.settings || {}).faab_budget)}};
  }
  // ---------- one pickup, as the live Waiver pickups card names it (JEG-1736: enrich the live cards, not a second list) ----------
  // fa: a snapshot roster-shaped entry {player_id, name, position, nfl_team}; dropId: the live card's drop, else the
  // cheapest drop by weekly projections. Returns my gain by week, the win chance change in my game each week, expected
  // dollars when the plan has $/pt, and who else he helps (their FAAB): context for a bid, not a bid.
  function addImpact(summary, weekly, myKey, fa, dropId, opts) {
    opts = opts || {};
    var me = teamOf(summary, myKey || summary.my_team_key); if (!me || !fa) return null;
    var slots = slotsOf(summary), weeks = weeksLeft(summary, weekly, opts.now), cur = num(summary.current_week);
    var roster = active(me.roster), entry = Object.assign({}, fa, {slot: "BN"});
    // no drop named: with an open roster spot nobody goes; with a full roster, the cheapest drop by weekly projections
    var spots = ((summary.settings || {}).roster_positions || []).filter(function (x) { return !RESERVE[String(x).toUpperCase()]; }).length;
    var room = spots > 0 && roster.length < spots;
    var drop = dropId ? roster.filter(function (e) { return e.player_id === dropId; })[0] || null
      : room ? null : dropCandidate(summary, weekly, roster.concat([entry]), slots, weeks[0], fa.player_id, true);
    var after = roster.concat([entry]).filter(function (e) { return !drop || e.player_id !== drop.player_id; });
    var sd = opts.sd || fitSpread(summary).sd, sched = {};
    (summary.schedule || []).forEach(function (w) { sched[w.week] = w.matchups || []; });
    var out = {player_id: fa.player_id, name: fa.name, drop: drop ? {player_id: drop.player_id, name: drop.name} : null, weeks: weeks, delta: {}, total: 0, games: [], dollars: null};
    weeks.forEach(function (w) {
      var b = teamWeek(summary, weekly, roster, w, slots).total, a = teamWeek(summary, weekly, after, w, slots).total;
      out.delta[w] = b === null || a === null ? null : r1(a - b);
      if (out.delta[w] === null) out.total = null; else if (out.total !== null) out.total = r1(out.total + out.delta[w]);
      var m = (sched[w] || []).filter(function (x) { return x.team_keys && x.team_keys.indexOf(me.team_key) >= 0; })[0];
      var opp = m ? teamOf(summary, m.team_keys[1 - m.team_keys.indexOf(me.team_key)]) : null;
      var o = opp ? setFilled(summary, weekly, opp.roster, w, slots, {cur: cur}).total : null;
      out.games.push({week: w, opp_name: opp ? opp.name : null, win_before: b !== null && o !== null ? r3(winChance(b - o, sd)) : null, win_after: a !== null && o !== null ? r3(winChance(a - o, sd)) : null});
    });
    out.dollars = dollarsFor(opts.plan, out.delta);
    out.odds = oddsFor(opts.plan, out.delta);
    out.rivals = rivalsFor(summary, weekly, me, entry, weeks, slots);
    return out;
  }
  // expected dollars of a week-by-week point change, at the plan's $/pt (null without league payouts)
  // the Wins & title value of a change in weekly points: sum of points x odds per point (a chance, 0-1; ranking only,
  // never shown as a percentage on the trade pages). `peak` = the week that carries most of it.
  function oddsFor(plan, delta) {
    if (!plan || !plan.games || !plan.games.some(function (g) { return isNum(g.odds_per_point); })) return null;
    var t = 0, any = false, peak = null, pv = 0, wsum = 0, wn = 0;
    plan.games.forEach(function (g) {
      var d = delta[g.week]; if (!isNum(d) || !isNum(g.odds_per_point)) return;
      var v = d * g.odds_per_point; t += v; any = true; wsum += g.odds_per_point; wn++;
      if (Math.abs(v) > pv) { pv = Math.abs(v); peak = g.week; }
    });
    // season points: the title-odds change in the units of a projected point, i.e. each week's points weighted by
    // that week's title odds per point relative to the average week left (a point in an average week = 1)
    var avg = wn ? wsum / wn : 0;
    return any ? {value: t, peak: peak, season_points: avg > 0 ? r1(t / avg) : null} : null;
  }
  function dollarsFor(plan, delta) {
    if (!plan || !plan.games || !plan.games.some(function (g) { return isNum(g.dollars_per_point); })) return null;
    var t = 0, any = false;
    plan.games.forEach(function (g) { var d = delta[g.week]; if (isNum(d) && isNum(g.dollars_per_point)) { t += d * g.dollars_per_point; any = true; } });
    return any ? Math.round(t * 100) / 100 : null;
  }
  function rivalsFor(summary, weekly, me, entry, weeks, slots) {
    return (summary.teams || []).filter(function (t) { return t.team_key !== me.team_key; }).map(function (t) {
      var g = 0, ok = true;
      weeks.forEach(function (w) {
        var b = teamWeek(summary, weekly, t.roster, w, slots).total, a = teamWeek(summary, weekly, t.roster.concat([entry]), w, slots).total;
        if (a === null || b === null) ok = false; else g += a - b;
      });
      return {team_key: t.team_key, name: t.name, gain: ok ? r1(g) : null, why: ok ? null : "a week of their lineup has no projection",
        faab: num(t.faab_remaining), waiver_priority: num(t.waiver_priority), before_drop: true};
    }).filter(function (x) { return x.gain === null || x.gain >= 1; }).sort(function (x, y) { return (y.gain === null ? -1 : y.gain) - (x.gain === null ? -1 : x.gain); }).slice(0, 3);
  }

  function playsMe(summary, myKey, otherKey, weeks) {
    var hit = (summary.schedule || []).filter(function (w) { return weeks.indexOf(w.week) >= 0 && (w.matchups || []).some(function (m) { return m.team_keys && m.team_keys.indexOf(myKey) >= 0 && m.team_keys.indexOf(otherKey) >= 0; }); })[0];
    return hit ? hit.week : null;
  }

  root.DDFWeekly = {plan: plan, slotsOf: slotsOf, lineup: lineup, teamWeek: teamWeek, playerWeek: playerWeek, winChance: winChance, fitSpread: fitSpread, phi: phi, dropCandidate: dropCandidate, cover: cover, tradeImpact: tradeImpact, waiverAdds: waiverAdds, recommendations: recommendations,
    addImpact: addImpact, dollarsFor: dollarsFor, oddsFor: oddsFor, tradeOpen: tradeOpen};
})(typeof globalThis !== "undefined" ? globalThis : this);
