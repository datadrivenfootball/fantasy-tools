/* Trade & Waiver Recommendations: the searches behind find.html and waivers.html (JEG-1539, lane "find").
 *
 * No value math here. The trade search is the live Find a trade search (TradeValueFinder.findTrades, groupTrades,
 * tradeFit) run against every partner the way the live league search does it (TradeValueOpportunities' pairing:
 * findTrades with Market Consensus as the acceptance gate and both lineup checks on, then tradeFit on rows that carry
 * Market Consensus). The pickups are the live Waivers tab (TradeValueWaivers.evaluateAll) with the live context
 * (TradeValueFinder.ui.depthContext / benchWeights). This file only picks inputs, runs those functions and sorts.
 *
 * Valuations (fixed on the public page): your side is DDF Value (findTrades ourKey, tradeFit ourKey, the waivers view);
 * their side is Market Consensus (tradeFit marketKey = TradeValueFinder.MARKET_KEY). The acceptance gate: the package
 * looks even or better to them on Market Consensus (TradeValueFinder.PERCEIVED_KEYS).
 *
 * API: window.DDF.find
 *   VALUATIONS / valuation(token) token -> {key, label, view, avg}
 *   context()              {shape, expected, weights, gate, perceived} from the engine (null before it loads);
 *                          perceived: the perceived-value keys when served, else null (fit not judged)
 *   searchPartner(ctx, mine, theirs, opts) -> {trades, total, sanityDropped, guardrailDropped, searched, partial, judged, unjudged}
 *                          each trade also carries perceivedGain (tradeFit them.net), theirDdf (their
 *                          DDF Value change, -edge) and consensus ('high' | 'medium' | 'low' | null, DDF.engine.tradeConsensus)
 *   classify(trade)        'natural' | 'neutral' | 'force' | 'unjudged'
 *   waiverAlternative(...)  JEG-1572: the best available players at the positions received vs the trade (see below);
 *                          searchPartner sets trade.waiver and moves a Natural fit a free pickup mostly matches to neutral
 *   group(trades, opts)    TradeValueFinder.groupTrades per class
 *   pickups(ctx, mineEntries, candEntries, token) -> TradeValueWaivers.evaluateAll output (+ dd, roster entries)
 *   pickupsByBasis(results, basis, min) JEG-1648: the pickups listed under Starter gain / Bench gain / Both (see below)
 *   consensusOf(trade) / meetsConsensus(trade, min)  the offer's Agreement band and the Agreement filter
 *   entriesOf(team)        DDF.league team -> waivers-style entries [{key, name, pos, team}]
 *   rowsOf(team)           DDF.league team -> engine rows (priced players only)
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var F = function () { return window.TradeValueFinder; };
  var WV = function () { return window.TradeValueWaivers; };
  // Market Consensus is read from TradeValueFinder.PERCEIVED_KEYS; with none served, fit is not judged.
  var MIN_PERCEIVED = 1;
  var finite = function (v) { return typeof v === "number" && isFinite(v); };

  // Your side: DDF Value. Their side: Market Consensus (the finder's PERCEIVED_KEY, read when this runs).
  var VALUATIONS = {
    "DDF": {key: "ddf_value", label: "DDF", view: "ddf"},
    "Perceived": {key: null, label: "Market", view: "market", avg: true}
  };
  function valuation(token) {
    var v = VALUATIONS[token] || VALUATIONS.DDF;
    return v.avg ? Object.assign({}, v, {key: F().PERCEIVED_KEY}) : v;
  }

  function context() {
    var C = window.TradeValueCurveControls, f = F();
    if (!C || !f || !f.ui || !C.getAllRows) return null;
    var info = C.getValueInfo ? C.getValueInfo() : null;
    var available = new Set(info ? info.filter(function (i) { return i.available; }).map(function (i) { return i.key; }) : f.PERCEIVED_KEYS);
    var depth = f.ui.depthContext();
    var shape = C.getRosterShape ? C.getRosterShape() : null;
    var gate = f.PERCEIVED_KEYS.filter(function (k) { return available.has(k); });
    return {shape: shape, expected: depth ? depth.expected : null, weights: f.ui.benchWeights(), gate: gate,
      perceived: gate.length >= MIN_PERCEIVED ? gate : null};
  }

  var keyOf = function (r) { return String(r.player_key); };
  function rowsOf(team) {
    return (team ? team.players : []).filter(function (p) { return !p.unpriced && p.row; }).map(function (p) { return p.row; });
  }
  function entriesOf(team) {
    return (team ? team.players : []).map(function (p) {
      if (!p.unpriced) return {key: p.key, name: p.n, pos: p.pos, team: p.team || ""};
      if (p.pos === "K" || p.pos === "DEF" || p.pos === "DST") return {key: "x:" + p.pos + ":" + p.name, name: p.name, pos: p.pos, team: ""};
      return null;   // a name that matched no player: not on the evaluated roster, never a 0
    }).filter(Boolean);
  }

  // One partner, searched the way the live league search searches a pairing. mine / theirs: engine rows (whole rosters).
  // opts: {your, their, sizes:[1..4], minBench:{QB,RB,WR,TE}, held:Set(player_key),
  //        waivers:[{row, starterDelta}] (the Waivers tab's results for your roster; JEG-1572)}.
  function searchPartner(ctx, mine, theirs, opts) {
    var f = F(), your = valuation(opts.your), their = valuation(opts.their);
    var sizes = (opts.sizes && opts.sizes.length ? opts.sizes : [1, 2]).slice().sort();
    var held = opts.held || new Set();
    var canAvg = Boolean(ctx.perceived);
    var widen = function (rows) { return canAvg ? f.withPerceived(rows, ctx.perceived) : rows; };
    // The search reads the rows as the engine gives them; only a perceived-value valuation needs the extra series on them.
    var mineS = your.avg ? widen(mine) : mine, theirS = your.avg ? widen(theirs) : theirs;
    var pool = mineS.filter(function (r) { return !held.has(keyOf(r)); });
    var minBench = opts.minBench || {};
    var res = f.findTrades(pool, theirS, {ourKey: your.key, perceivedKeys: ctx.gate, maxSize: sizes[sizes.length - 1], limit: Infinity,
      guardrails: {protectedPositions: [], minBackups: {QB: +minBench.QB || 0, RB: +minBench.RB || 0, WR: +minBench.WR || 0, TE: +minBench.TE || 0},
        minDdfEdge: 0, minUserLineupGain: null, minTheirLineupGain: null, shape: ctx.shape, mine: mineS, theirs: theirS, perceivedKeys: ctx.gate, ourKey: your.key},
      sanity: ctx.shape ? {shape: ctx.shape, mine: mineS, theirs: theirS, keepMine: true, keepTheirs: true} : null});
    var judged = Boolean(ctx.shape && ctx.expected && (!their.avg || canAvg) && (!your.avg || canAvg));
    // Why an offer has no fit label: "perceived" (no Market Consensus served) or "depth".
    var unjudged = judged ? null : (your.avg || their.avg) && !canAvg ? "perceived" : "depth";
    var fitCtx = judged ? {shape: ctx.shape, expected: ctx.expected, weights: ctx.weights, ourKey: your.key, marketKey: their.key,
      perceivedKeys: ctx.perceived || undefined, gateKeys: ctx.gate, z: f.FIT_Z} : null;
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
      // The partner box always reads Market gain (Jeremy, 2026-11-27), whatever Their valuation is.
      var mfit = fit && their.key !== F().PERCEIVED_KEY && canAvg ? f.tradeFit({mine: {roster: mineW, leaving: give, arriving: recv}, theirs: {roster: theirW, leaving: recv, arriving: give}}, Object.assign({}, fitCtx, {marketKey: F().PERCEIVED_KEY})) : fit;
      var out = {give: t.give, receive: t.receive, edge: t.edge, score: t.score, perceived: t.perceived, pricedPerceived: t.pricedPerceived,
        rivalOkCount: t.rivalOkCount, throwIns: t.throwIns || null, addedThrowIns: t.addedThrowIns || null,
        unbalanced: Boolean(t.unbalanced), fit: fit,
        you: fit ? fit.us.starterDelta : null, them: fit ? fit.them.starterDelta : null,
        perceivedGain: mfit && finite(mfit.them.net) ? mfit.them.net : null, theirDdf: finite(t.edge) ? -t.edge : null,
        consensus: consensusOf({give: t.give, receive: t.receive})};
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
  // Natural fit is tradeFit's label (Natural fit 2, Jeremy 2026-11-19: a real reason on both sides, it looks even or better
  // to them, no empty starting slot).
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

  // The live Waivers tab's evaluation for the reader's roster. mineEntries / candEntries: [{key, name, pos, team}].
  function pickups(ctx, mineEntries, candEntries, token) {
    var w = WV(), C = window.TradeValueCurveControls;
    var byKey = new Map(C.getAllRows().map(function (r) { return [keyOf(r), r]; }));
    var mine = w.rowsFor(mineEntries, byKey);
    var dd = w.dedupe(candEntries, mineEntries);
    var cands = w.rowsFor(dd.kept, byKey);
    var view = w.viewFor(valuation(token).view, null);
    var wctx = {shape: ctx.shape, weights: ctx.weights, expected: ctx.expected, perceivedKeys: ctx.perceived, rosterSize: w.rosterSizeOf(ctx.shape),
      byes: window.TradeValueByes ? window.TradeValueByes.byes : null, status: w.statusFreshness(window.TradeValueStatus || null, Date.now()), view: view};
    if (!mine.rows.length || !cands.rows.length) return {results: [], combos: [], dd: dd, mine: mine, cands: cands, view: view};
    var out = w.evaluateAll(wctx, mine.rows, cands.rows);
    out.dd = dd; out.mine = mine; out.cands = cands;
    return out;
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

  // The offer's Agreement: how fair the offer looks to the other manager. The label comes from the engine's table
  // (DDF.engine.tradeConsensus(giveKeys, getKeys) -> 'high' | 'medium' | 'low' | null); null means no band, never a guess.
  var CONSENSUS_RANK = {low: 1, medium: 2, high: 3};
  function consensusOf(t) {
    var E = DDF.engine;
    if (!t || !E || typeof E.tradeConsensus !== "function") return null;
    try {
      var c = E.tradeConsensus(t.give.map(keyOf), t.receive.map(keyOf));
      return CONSENSUS_RANK[c] ? c : null;
    } catch (e) { return null; }
  }
  // The Agreement filter: Any (""), or at least that band (Low: any band; Medium: Medium or High; High: High only).
  function meetsConsensus(t, min) {
    if (!min || !CONSENSUS_RANK[min]) return true;
    return Boolean(t && t.consensus && CONSENSUS_RANK[t.consensus] >= CONSENSUS_RANK[min]);
  }

  var shown = function (n) { return Math.abs(n) < 0.05 ? "0.0" : (n > 0 ? "+" : "−") + Math.abs(n).toFixed(1); };

  DDF.find = {VALUATIONS: VALUATIONS, valuation: valuation, MIN_PERCEIVED: MIN_PERCEIVED, context: context, searchPartner: searchPartner,
    classify: classify, group: group, waiverAlternative: waiverAlternative, WAIVER_SHARE: WAIVER_SHARE, pickups: pickups, pickupsByBasis: pickupsByBasis, BASES: BASES, entriesOf: entriesOf, rowsOf: rowsOf, shown: shown, finite: finite,
    consensusOf: consensusOf, meetsConsensus: meetsConsensus, CONSENSUS_RANK: CONSENSUS_RANK};
})();
