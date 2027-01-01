/* Trade & Waiver Recommendations: the searches behind find.html and waivers.html (JEG-1539, lane "find").
 *
 * No value math here. The trade search is the live Find a trade search (TradeValueFinder.findTrades, groupTrades,
 * tradeFit) run against every partner the way the live league search does it (TradeValueOpportunities' pairing:
 * findTrades with the available trade charts as the acceptance gate and both lineup checks on, then tradeFit on rows that
 * carry the chart average). The pickups are the live Waivers tab (TradeValueWaivers.evaluateAll) with the live context
 * (TradeValueFinder.ui.depthContext / benchWeights). This file only picks inputs, runs those functions and sorts.
 *
 * Your / Their valuation (find.html selects; tokens kept from the wireframe):
 *   your valuation  -> findTrades ourKey (what you must win on), tradeFit ourKey, the waivers view
 *   their valuation -> tradeFit marketKey (the other team's side of the fit label)
 *   The acceptance gate stays the live one: at least one available trade chart has the package even or better for them.
 *   "Analyst charts" (token Market) = chart_avg over CBS Sports, USA Today and FantasyPros (withChartAverage), or over
 *   the two still available when one is on hold (MIN_ANALYST).
 *
 * API: window.DDF.find
 *   VALUATIONS             token -> {key, label, view, avg}
 *   context()              {shape, expected, weights, gate, analyst, analystMissing, available} from the engine (null before it loads);
 *                          analyst: the available analyst charts when at least MIN_ANALYST (2 of 3) are, else null
 *   chartNames(keys)       "USA Today", "CBS Sports and USA Today" (for the page's notes)
 *   searchPartner(ctx, mine, theirs, opts) -> {trades, total, sanityDropped, guardrailDropped, searched, partial, judged, unjudged}
 *   classify(trade)        'natural' | 'neutral' | 'force' | 'unjudged'
 *   waiverAlternative(...)  JEG-1572: the best available players at the positions received vs the trade (see below);
 *                          searchPartner sets trade.waiver and moves a Natural fit a free pickup mostly matches to neutral
 *   group(trades, opts)    TradeValueFinder.groupTrades per class
 *   openSpots(cur, me, shape) JEG-1759: the roster spots my team really has free (league-held rosters cap the settings' size,
 *                          more strictly when cur.sizeKnown is false, JEG-2167)
 *   pickups(ctx, mineEntries, candEntries, token, open?) -> TradeValueWaivers.evaluateAll output (+ dd, roster entries)
 *   teamPickups(ctx, team, candEntries, token, open, includeKDef) JEG-1867: {all, shown, onlyKDef}: pickups for a team, with
 *                          kickers and defenses left out of the drops unless included (see below)
 *   pickupsByBasis(results, basis, min) JEG-1648: the pickups listed under Starter gain / Bench gain / Both (see below)
 *   pickupsLoosened(results, basis, min) JEG-1759: pickupsByBasis, loosened step by step when it lists nothing
 *   entriesOf(team, withLines?) DDF.league team -> waivers-style entries [{key, name, pos, team, offSpot?}] (offSpot: on IR or taxi;
 *                          withLines: also a pasted team's kicker and defense lines)
 *   rowsOf(team)           DDF.league team -> engine rows (priced players only), the rows searchPartner and the Why take. A current
 *                          analyst chart that does not price a player counts 0 in them (DDF.league.fitRows, JEG-2143)
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var F = function () { return window.TradeValueFinder; };
  var WV = function () { return window.TradeValueWaivers; };
  var ANALYST = ["cbs", "usatoday", "fantasypros"];
  // Jeremy 2026-11-18 (option A): with one analyst chart on hold, the analyst-chart average (and the fit judged on it) uses
  // the two still available; with fewer than two it is off and fit is not judged. The connector's trade chart average
  // (supabase/functions/mcp/fit.ts) likewise runs with one of its four charts missing.
  var MIN_ANALYST = 2;
  var finite = function (v) { return typeof v === "number" && isFinite(v); };

  var VALUATIONS = {
    "DDF": {key: "ddf_value", label: "DDF", view: "ddf"},
    "DDF (Projection based)": {key: "ddf_value_projections", label: "DDF (Projection based)", view: "projections"},
    "Market": {key: "chart_avg", label: "Analyst charts", view: "market", avg: true},
    "CBS Sports": {key: "cbs", label: "CBS Sports", view: "src:cbs"},
    "USA Today": {key: "usatoday", label: "USA Today", view: "src:usatoday"},
    "FantasyPros": {key: "fantasypros", label: "FantasyPros", view: "src:fantasypros"},
    "FantasyCalc": {key: "fantasycalc", label: "Live market (FantasyCalc)", view: "src:fantasycalc"},
    "ESPN projections": {key: "espn", label: "ESPN projections", view: "src:espn"},
    "CBS rest-of-season projections": {key: "cbsros", label: "CBS rest-of-season projections", view: "src:cbsros"},
    "Razzball projections": {key: "razzball", label: "Razzball projections", view: "src:razzball"}
  };
  function valuation(token) { return VALUATIONS[token] || VALUATIONS.DDF; }

  function context() {
    var C = window.TradeValueCurveControls, f = F();
    if (!C || !f || !f.ui || !C.getAllRows) return null;
    var info = C.getSourceInfo ? C.getSourceInfo() : [];
    var available = new Set(info.filter(function (i) { return i.available; }).map(function (i) { return i.key; }));
    var depth = f.ui.depthContext();
    var shape = C.getRosterShape ? C.getRosterShape() : null;
    var analyst = ANALYST.filter(function (k) { return available.has(k); });
    return {shape: shape, expected: depth ? depth.expected : null, weights: f.ui.benchWeights(),
      gate: f.CHART_KEYS.filter(function (k) { return available.has(k); }),
      analyst: analyst.length >= MIN_ANALYST ? analyst : null,
      analystMissing: ANALYST.filter(function (k) { return !available.has(k); })/*<private>*/, available: available/*</private>*/};
  }
  /*<private>*/// JEG-2139: a valuation with no values this week (the analyst average without its charts, or a single source that is not
  // current) cannot judge an offer: its blanks would all count as 0.
  function noValues(ctx, token) { var v = valuation(token); return v.avg ? !ctx.analyst : /^src:/.test(v.view) && !ctx.available.has(v.key); }/*</private>*/
  // The analyst charts' names, for the page's notes ("USA Today", "CBS Sports and USA Today").
  function chartNames(keys) {
    var names = (keys || []).map(function (k) {
      var hit = Object.keys(VALUATIONS).filter(function (t) { return VALUATIONS[t].key === k; })[0];
      return hit ? VALUATIONS[hit].label : k;
    });
    return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  }

  var keyOf = function (r) { return String(r.player_key); };
  function rowsOf(team) {
    var rows = (team ? team.players : []).filter(function (p) { return !p.unpriced && p.row; }).map(function (p) { return p.row; });
    return /*<private>*/DDF.league.fitRows(rows)/*</private>*//*<public>rows</public>*/;
  }
  // JEG-2200: the player keys of everyone on IR or taxi, for searchPartner's opts.offSpot: never a trade's throw-in.
  function offSpotKeys(teams) {
    return [].concat.apply([], (teams || []).map(function (t) { return (t.offSpot || []).filter(function (p) { return !p.unpriced; }).map(function (p) { return String(p.key); }); })).sort();
  }
  // withLines (JEG-1867): also the kicker and defense lines a pasted league keeps apart (team.kdef, ddf-league.js); a saved
  // league has them among its players already.
  function entriesOf(team, withLines) {
    var off = (team && team.offSpot) || [];
    var out = (team ? team.players : []).map(function (p) {
      var e = !p.unpriced ? {key: p.key, name: p.n, pos: p.pos, team: p.team || ""}
        : p.pos === "K" || p.pos === "DEF" || p.pos === "DST" ? {key: "x:" + p.pos + ":" + p.name, name: p.name, pos: p.pos, team: ""}
          : null;   // a name that matched no player: not on the evaluated roster, never a 0
      if (e && off.indexOf(p) >= 0) e.offSpot = true;
      return e;
    }).filter(Boolean);
    return withLines && team && team.kdef ? out.concat(team.kdef) : out;
  }

  // One partner, searched the way the live league search searches a pairing. mine / theirs: engine rows (whole rosters).
  // opts: {your, their, sizes:[1..4], minBench:{QB,RB,WR,TE}, held:Set(player_key), offSpot:[player_key] (offSpotKeys),
  //        waivers:[{row, starterDelta}] (the Waivers tab's results for your roster; JEG-1572)}.
  function searchPartner(ctx, mine, theirs, opts) {
    var f = F(), your = valuation(opts.your), their = valuation(opts.their);
    var sizes = (opts.sizes && opts.sizes.length ? opts.sizes : [1, 2]).slice().sort();
    var held = opts.held || new Set();
    var canAvg = Boolean(ctx.analyst);
    var widen = function (rows) { return canAvg ? f.withChartAverage(rows, ctx.analyst) : rows; };
    // The search reads the rows as the engine gives them; only a chart-average valuation needs the extra series on them.
    var mineS = your.avg ? widen(mine) : mine, theirS = your.avg ? widen(theirs) : theirs;
    var pool = mineS.filter(function (r) { return !held.has(keyOf(r)); });
    var minBench = opts.minBench || {};
    var res = f.findTrades(pool, theirS, {ourKey: your.key, chartKeys: ctx.gate, maxSize: sizes[sizes.length - 1], limit: Infinity, offSpot: opts.offSpot,
      guardrails: {protectedPositions: [], minBackups: {QB: +minBench.QB || 0, RB: +minBench.RB || 0, WR: +minBench.WR || 0, TE: +minBench.TE || 0},
        minDdfEdge: 0, minUserLineupGain: null, minTheirLineupGain: null, shape: ctx.shape, mine: mineS, theirs: theirS, chartKeys: ctx.gate, ourKey: your.key},
      sanity: ctx.shape ? {shape: ctx.shape, mine: mineS, theirs: theirS, keepMine: true, keepTheirs: true} : null});
    /*<private>*/var empty = noValues(ctx, opts.your) || noValues(ctx, opts.their);/*</private>*/
    var judged = Boolean(ctx.shape && ctx.expected && (!their.avg || canAvg) && (!your.avg || canAvg)/*<private>*/ && !empty/*</private>*/);
    // Why an offer has no fit label: "charts" (fewer than two analyst charts for an analyst-chart valuation), "source" (a
    // single source without values) or "depth".
    var unjudged = judged ? null : (your.avg || their.avg) && !canAvg ? "charts" : /*<private>*/empty ? "source" : /*</private>*/"depth";
    var fitCtx = judged ? {shape: ctx.shape, expected: ctx.expected, weights: ctx.weights, ourKey: your.key, marketKey: their.key,
      chartKeys: ctx.analyst || undefined, gateKeys: ctx.gate, z: f.FIT_Z} : null;
    var mineW = widen(mine), theirW = widen(theirs);
    // A list typed on waivers.html is only checked against your roster: a player on either roster here is not available.
    var onRoster = new Set(mine.concat(theirs).map(keyOf));
    var waiverPool = (opts.waivers || []).filter(function (w) { return w && w.row && finite(w.starterDelta) && !onRoster.has(keyOf(w.row)); }).map(function (w) {
      return {row: widen([w.row])[0], pos: w.row.pos, starterDelta: w.starterDelta};
    });
    var byKey = new Map(mineW.concat(theirW).map(function (r) { return [keyOf(r), r]; }));
    var wide = function (rows) { return rows.map(function (r) { return byKey.get(keyOf(r)) || r; }); };
    var slots = ctx.shape ? ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX"].reduce(function (n, s) { return n + (ctx.shape[s] || 0); }, 0) : 0;
    var trades = res.trades.filter(function (t) {
      return sizes.indexOf(t.give.length) >= 0 && sizes.indexOf(t.receive.length) >= 0
        && !t.give.some(function (r) { return held.has(keyOf(r)); });
    }).map(function (t) {
      var give = wide(t.give), recv = wide(t.receive);
      var fit = fitCtx ? f.tradeFit({mine: {roster: mineW, leaving: give, arriving: recv}, theirs: {roster: theirW, leaving: recv, arriving: give}}, fitCtx) : null;
      var out = {give: t.give, receive: t.receive, edge: t.edge, score: t.score, charts: t.charts, pricedCharts: t.pricedCharts,
        rivalOkCount: t.rivalOkCount, chartCount: ctx.gate.length, throwIns: t.throwIns || null, addedThrowIns: t.addedThrowIns || null,
        unbalanced: Boolean(t.unbalanced), fit: fit,
        you: fit ? fit.us.starterDelta : null, them: fit ? fit.them.starterDelta : null};
      out.cls = classify(out);
      // JEG-1572: compare with the best available players at the positions you receive (listed offers only).
      if (out.cls === "natural" || out.cls === "neutral") {
        out.waiver = waiverAlternative({give: give, receive: recv, fit: fit}, mineW, theirW, fitCtx, waiverPool);
        if (out.waiver && out.waiver.demoted && out.cls === "natural") { out.cls = "neutral"; out.waiver.was = "natural"; }
      }
      return out;
    });
    return {trades: trades, total: res.total, sanityDropped: res.sanityDropped, guardrailDropped: res.guardrailDropped || 0,
      searched: {mine: res.mine, theirs: res.theirs}, partial: theirs.filter(function (r) { return ["QB", "RB", "WR", "TE"].indexOf(r.pos) >= 0; }).length < slots,
      judged: judged, unjudged: unjudged};
  }
  // JEG-1572 (a friend's real league, 2026-11-08: "willing to give away some of my good RBs to plug a QB hole that could
  // better be filled via the waiver wire"). Before an offer counts as a Natural fit, the same tradeFit is run again on your
  // roster with the best available players added at the positions you receive (one per player you receive there, best
  // first by the Waivers tab's own starter gain; no drop, since a drop only touches the bench). No new value math: two
  // tradeFit calls on engine rows.
  //   gain       = your starters' change from the trade (the card's number, fit.us.starterDelta)
  //   gainAfter  = the same trade's starters' change once those pickups are on your roster
  //   covered    = (gain - gainAfter) / gain, clamped to 0..1: the share of the trade's gain a free pickup already gets
  //   demoted    = covered >= WAIVER_SHARE (covered is null when the gain is under 0.05), or your side of the Natural fit test fails once the pickups are in (the trade's
  //                gain beyond the waiver option no longer beats what it costs you: the starters you send away)
  // A demoted Natural fit is listed under Partner neutral (its numbers are unchanged). Waivers are never a trade partner:
  // the pickups only change your own roster for the comparison.
  var WAIVER_SHARE = 0.5;
  function waiverAlternative(trade, mineW, theirW, fitCtx, pool) {
    var f = F();
    if (!fitCtx || !trade.fit || !pool || !pool.length) return null;
    var need = {};
    trade.receive.forEach(function (r) { if (["QB", "RB", "WR", "TE"].indexOf(r.pos) >= 0) need[r.pos] = (need[r.pos] || 0) + 1; });
    var picks = [];
    ["QB", "RB", "WR", "TE"].forEach(function (p) {
      if (!need[p]) return;
      pool.filter(function (w) { return w.pos === p && w.starterDelta > 0; }).slice()
        .sort(function (a, b) { return b.starterDelta - a.starterDelta || String(a.row.player_key).localeCompare(String(b.row.player_key)); })
        .slice(0, need[p]).forEach(function (w) { picks.push(w.row); });
    });
    if (!picks.length) return null;
    var roster = mineW.concat(picks);
    var fit2 = f.tradeFit({mine: {roster: roster, leaving: trade.give, arriving: trade.receive}, theirs: {roster: theirW, leaving: trade.receive, arriving: trade.give}}, fitCtx);
    if (!fit2) return null;
    var gain = trade.fit.us.starterDelta, after = fit2.us.starterDelta;
    var covered = finite(gain) && finite(after) && gain >= 0.05 ? Math.max(0, Math.min(1, (gain - after) / gain)) : null;
    var ok = Boolean(fit2.natural && fit2.natural.us && fit2.natural.us.ok);
    return {players: picks.map(function (r) { return {key: keyOf(r), name: r.name, pos: r.pos}; }), gain: gain, gainAfter: after, netAfter: fit2.us.net,
      covered: covered, ok: ok, demoted: (covered !== null && covered >= WAIVER_SHARE) || !ok};
  }
  // Natural fit is tradeFit's label (Natural fit 2, Jeremy 2026-11-19: a real reason on both sides, at least 2 public charts
  // even or better for them, no empty starting slot; the count is judged on ctx.gate, the charts the card counts).
  // Partner neutral: not natural, and the other team's side of the
  // fit is not worse than its noise floor (the live "neutral" / "favorable" reading of their side). The rest are force fits.
  // JEG-1639: a trade whose only failing test is their roster being clearly worse (-3% or more, the Why text's band) is
  // not natural and, its side being within the noise floor, lands here as Partner neutral.
  function classify(t) {
    if (!t.fit) return "unjudged";
    if (t.fit.label === "natural") return "natural";
    return t.fit.them.net >= -t.fit.them.tau ? "neutral" : "force";
  }
  // Groups by the player(s) you receive (the live grouping), separately per class so every card keeps its own label.
  function group(trades, opts) {
    var f = F(), byClass = {};
    trades.forEach(function (t) { (byClass[t.cls] = byClass[t.cls] || []).push(t); });
    var out = [];
    Object.keys(byClass).forEach(function (cls) {
      f.groupTrades(byClass[cls], {ourKey: valuation(opts.your).key}).forEach(function (g) { out.push(Object.assign({cls: cls}, g)); });
    });
    return out;
  }

  // JEG-1759: open roster spots as the league shows them. A team holds every line entered for it: priced players, unmatched
  // names, and the kicker and defense lines a paste keeps apart (team.unmatched), less the lines that hold no spot (IR, a
  // line read twice: team.notHeld, ddf-league.js). A saved league keeps only the number of unmatched lines (team.unlisted, JEG-2197). The league's roster size is the settings' spots, but no more than the
  // largest roster at least a quarter of the teams (two or more) hold: a paste of full 15-player rosters read against the
  // 16-spot standard roster has no open spot, one rival over the size does not reopen it, and rivals a player short do not
  // close a real one. A size below my own roster says the rivals are only part entered, so the settings' spots stand.
  // JEG-2167: when nobody gave the size (cur.sizeKnown false, ddf-league.js), a player on IR may be counted as a held spot
  // unseen, so the cap is the smallest roster a quarter of the teams reach and an open spot shows only below it. When my
  // roster is already past it I have none. Teams with less than half the largest roster are part entered and not counted.
  // null with no team or no size.
  function heldCount(team) {
    if (!team) return 0;
    return Math.max(0, team.players.length + (Array.isArray(team.unmatched) ? team.unmatched.length : 0) + (finite(team.unlisted) ? team.unlisted : 0) - (finite(team.notHeld) ? team.notHeld : 0));
  }
  function leagueRoster(counts) {
    var need = Math.max(2, Math.ceil(counts.length / 4));
    var common = counts.filter(function (n) { return counts.filter(function (m) { return m === n; }).length >= need; });
    return common.length ? Math.max.apply(null, common) : null;
  }
  function smallRoster(counts) {
    var most = Math.max.apply(null, counts.concat(0));
    var whole = counts.filter(function (n) { return n >= most / 2; }).sort(function (a, b) { return a - b; });
    return whole.length > 1 ? whole[Math.max(2, Math.ceil(whole.length / 4)) - 1] : null;
  }
  function openSpots(cur, me, shape) {
    var size = WV().rosterSizeOf(shape);
    if (!me || !finite(size)) return null;
    var held = ((cur && cur.teams) || []).map(heldCount).filter(function (n) { return n > 0; });
    var mineHeld = heldCount(me), seen = leagueRoster(held), small = cur && cur.sizeKnown === false ? smallRoster(held) : null;
    if (small !== null) return Math.max(0, Math.min(size, small) - mineHeld);
    if (seen !== null && seen >= mineHeld) size = Math.min(size, seen);
    return Math.max(0, size - mineHeld);
  }

  // The live Waivers tab's evaluation for the reader's roster. mineEntries / candEntries: [{key, name, pos, team}].
  // open (optional, from openSpots): the roster spots the team really has free; without it, the settings' size less the evaluated rows.
  // JEG-2196: a player on IR or taxi is never the drop (it frees no spot). With no spot free and nobody else to drop, the
  // pickup cannot be made, so it is not in the results.
  function pickups(ctx, mineEntries, candEntries, token, open) {
    var w = WV(), C = window.TradeValueCurveControls;
    var all = /*<private>*/DDF.league.fitRows(C.getAllRows())/*</private>*//*<public>C.getAllRows()</public>*/;
    var byKey = new Map(all.map(function (r) { return [keyOf(r), r]; }));
    var mine = w.rowsFor(mineEntries, byKey);
    var dd = w.dedupe(candEntries, mineEntries);
    var cands = w.rowsFor(dd.kept, byKey);
    var view = w.viewFor(valuation(token).view, null);
    var size = finite(open) ? mine.rows.length + open : w.rosterSizeOf(ctx.shape);
    var wctx = {shape: ctx.shape, weights: ctx.weights, expected: ctx.expected, chartKeys: ctx.analyst, rosterSize: size,
      byes: window.TradeValueByes ? window.TradeValueByes.byes : null, status: w.statusFreshness(window.TradeValueStatus || null, Date.now()), view: view,
      offSpot: new Set((mineEntries || []).filter(function (e) { return e.offSpot; }).map(function (e) { return String(e.key); }))};
    if (!mine.rows.length || !cands.rows.length) return {results: [], combos: [], dd: dd, mine: mine, cands: cands, view: view};
    var out = w.evaluateAll(wctx, mine.rows, cands.rows);
    out.results = out.results.filter(function (r) { return r.drop || r.openSlot !== false; });
    out.dd = dd; out.mine = mine; out.cands = cands;
    return out;
  }

  // JEG-1867 (Jeremy, 2026-12-05: "Don't start waiver recommendations with trading out defenses and kickers, but you can have a
  // toggle to include them noting we aren't evaluating their value yet"). A kicker or defense past the league's slots is worth 0
  // here, so it wins every tie for the drop. Hiding those pickups would hide them all on a full roster, so the drop itself passes
  // over kickers and defenses: marked offSpot, like a player on IR, they are never offered and the next player is.
  //   shown     the pickups to list: includeKDef lets a spare kicker or defense be the drop
  //   all       the pickups as before this rule, for the trade search's waiver comparison: the box never changes a trade
  //   onlyKDef  nothing is shown, because a kicker or defense is the only player who could be dropped
  function teamPickups(ctx, team, candEntries, token, open, includeKDef) {
    var special = function (e) { return F().isNotEvaluated(e); };
    var valued = function (out) { return out.results.some(function (r) { return finite(r.starterDelta); }); };
    var entries = entriesOf(team), withLines = entriesOf(team, true);
    var run = function (list) { return pickups(ctx, list, candEntries, token, open); };
    var all = run(entries), full = function () { return withLines.length > entries.length ? run(withLines) : all; };
    if (includeKDef) return {all: all, shown: full(), onlyKDef: false};
    var shown = entries.some(special) ? run(entries.map(function (e) { return special(e) ? Object.assign({}, e, {offSpot: true}) : e; })) : all;
    return {all: all, shown: shown, onlyKDef: !valued(shown) && valued(full())};
  }

  // JEG-1648 (Max Logan's beta request): choose what a pickup's gain is measured against. No value math: both numbers are
  // the Waivers evaluation's own, computed with the drop it suggests (the bench player he replaces).
  //   starter  starterDelta, the change to your starting lineup (the default, as before)
  //   bench    benchDelta, the engine's weighted bench change (already discounted by the bench weight, as "with bench" is),
  //            for pickups that do not improve a starter: free agents who beat a bench player
  //   both     the starter list, then the bench list
  // gain is the number the minimum is applied to, rounded to a tenth like the cards. Each entry names its basis.
  var BASES = {starter: "Starter gain", bench: "Bench gain", both: "Both"};
  var tenth = function (n) { return Math.round(n * 10) / 10; };
  function pickupsByBasis(results, basis, min) {
    var starter = [], bench = [], floor = +min || 0;
    (results || []).forEach(function (r) {
      if (finite(r.starterDelta) && tenth(r.starterDelta) > 0) starter.push({r: r, basis: "starter", gain: r.starterDelta});
      else if (finite(r.starterDelta) && tenth(r.starterDelta) === 0 && finite(r.benchDelta) && tenth(r.benchDelta) > 0) bench.push({r: r, basis: "bench", gain: r.benchDelta});
    });
    var order = function (list) {
      return list.filter(function (e) { return tenth(e.gain) >= floor; }).sort(function (a, b) {
        return b.gain - a.gain || (b.r.totalDelta || 0) - (a.r.totalDelta || 0) || String(a.r.name).localeCompare(String(b.r.name));
      });
    };
    var lists = basis === "bench" ? [bench] : basis === "both" ? [starter, bench] : [starter];
    return {list: lists.reduce(function (out, l) { return out.concat(order(l)); }, []),
      total: lists.reduce(function (n, l) { return n + l.length; }, 0)};
  }
  // JEG-1759 (Jeremy, 2026-11-30: "When this is going to show 0, then loosen the criteria"): when the chosen basis and minimum
  // list nothing, try the same basis at any gain, then Both at the minimum, then Both at any gain, and keep the first that lists
  // something. Returns pickupsByBasis's {list, total} plus the basis and min used and loosened (true when they changed).
  function pickupsLoosened(results, basis, min) {
    var floor = +min || 0, b = BASES[basis] ? basis : "starter";
    var tries = [[b, floor]];
    if (floor > 0) tries.push([b, 0]);
    if (b !== "both") { tries.push(["both", floor]); if (floor > 0) tries.push(["both", 0]); }
    for (var i = 0; i < tries.length; i++) {
      var p = pickupsByBasis(results, tries[i][0], tries[i][1]);
      if (p.list.length) return {list: p.list, total: p.total, basis: tries[i][0], min: tries[i][1], loosened: i > 0};
    }
    var none = pickupsByBasis(results, b, floor);
    return {list: none.list, total: none.total, basis: b, min: floor, loosened: false};
  }
  // "Starter gain at 2 or more", "Both at any gain": the words for a basis and minimum in the loosened note.
  function filterWords(basis, min) { return (BASES[basis] || basis) + " at " + (+min > 0 ? min + " or more" : "any gain"); }

  // JEG-1647: the one chart-agreement count. A card's "n/4 public trade charts" and the minimum-charts filter both read it.
  // A chart that is missing or held was never judged, so it is not in rivalOkCount and counts as not agreeing.
  function chartAgreement(t) { return {agree: t && t.rivalOkCount > 0 ? t.rivalOkCount : 0, total: t && t.chartCount > 0 ? t.chartCount : 0}; }
  function meetsChartMin(t, min) { return !(min > 0) || chartAgreement(t).agree >= min; }

  var shown = function (n) { return Math.abs(n) < 0.05 ? "0.0" : (n > 0 ? "+" : "−") + Math.abs(n).toFixed(1); };

  DDF.find = {VALUATIONS: VALUATIONS, valuation: valuation, ANALYST: ANALYST, MIN_ANALYST: MIN_ANALYST, chartNames: chartNames, context: context,/*<private>*/ noValues: noValues,/*</private>*/ searchPartner: searchPartner,
    classify: classify, group: group, waiverAlternative: waiverAlternative, WAIVER_SHARE: WAIVER_SHARE, pickups: pickups, openSpots: openSpots, pickupsByBasis: pickupsByBasis, pickupsLoosened: pickupsLoosened, filterWords: filterWords, BASES: BASES, entriesOf: entriesOf, rowsOf: rowsOf, shown: shown, finite: finite,
    chartAgreement: chartAgreement, meetsChartMin: meetsChartMin};
  DDF.find.offSpotKeys = offSpotKeys;   // JEG-2200
  DDF.find.teamPickups = teamPickups;   // JEG-1867
})();
