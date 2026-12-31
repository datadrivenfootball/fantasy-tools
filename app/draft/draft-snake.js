// DDF draft tool, snake mode core (JEG-1959). Pure functions, no DOM, no
// network: runs in the browser (window.DraftSnake) and under Node (require).
// The board that calls it is in draft-app.js, behind ?beta=snake.
//
// Spec: docs/draft-tool/snake.md. Same opponent model as the auction board
// (research-nominations-opponents.md, section 4): the clearing price becomes
// the chance a player is gone before our next pick, and Uncontested becomes
// "will still be there next pick".
//
//   1. Pick order: snake, optional third-round reversal; our picks and the
//      rival picks between now and our next pick (the window).
//   2. P(gone): a player's draft spot is his rank among the players still
//      available (by market rank) plus normal noise whose spread widens with
//      his market rank. That gives a base chance of going in the window.
//      Each window pick's need for his position (DraftEngine.needFactor:
//      1 open starting slot, 0.6 bench only, 0 no slot) scales his hazard,
//      and one multiplier on every hazard makes the chances add up to the
//      number of picks in the window.
//   3. Still there: P(gone) under DEFAULTS.stillThere (0.2).
//   4. Recommendation: our value (DDF draft dollars, the board's ours price)
//      minus the expected best value left at his position at our next pick
//      (wait-cost), times our need for him (ourNeedFactor: later backups at
//      a position count for less, snake only). Top three, one per position.
(function (root) {
  "use strict";

  var E = root.DraftEngine;
  if (!E && typeof require === "function") E = require("./draft-engine.js");
  var VM = root.ValueModel;
  if (!VM && typeof require === "function") VM = require("../trade-value-chart/assets/value-model.js");

  var DEFAULTS = {
    thirdRoundReversal: false,
    stillThere: 0.2,          // "still there next pick" when P(gone) is below this
    spread: "rank",           // "rank": base + slope x market rank; "ecr": the pull's ECR sd when present
    spreadBase: 1,            // picks
    spreadSlope: 0.1,         // picks of spread per place of market rank
    benchNeed: E.OPPONENT_DEFAULTS.benchNeed,            // rivals, as in the auction opponent model
    ourBenchNeed: E.OPPONENT_DEFAULTS.benchStuckFactor,  // us, first backup, as in the auction rosterValue
    top: 3
  };
  var P_MAX = 1 - 1e-9;       // keeps a near-certain base chance's hazard finite
  var TAIL_Z = -5;            // below this z, Phi via erf loses precision and then rounds to 0
  var LOG_SQRT_2PI = 0.5 * Math.log(2 * Math.PI);

  function opts(o) { return Object.assign({}, DEFAULTS, o || {}); }
  function phi(z) { return 0.5 * (1 + VM.esErf(z / Math.SQRT2)); }

  // ln Phi(z) for z < TAIL_Z, from the Laplace continued fraction for the Mills
  // ratio: Phi(z) = pdf(z) / (x + 1/(x + 2/(x + 3/(x + ...)))), x = -z. Finite
  // for any finite z, where Phi itself underflows to 0 below about z = -38.
  function logPhiTail(z) {
    var x = -z, t = x;
    for (var k = 60; k >= 1; k -= 1) t = x + k / t;
    return -0.5 * x * x - LOG_SQRT_2PI - Math.log(t);
  }

  // -> {base, logHazard}: base = min(P_MAX, Phi(z)), ln of -ln(1 - base).
  // In the far tail the hazard is ~base, so its log stays finite and every
  // player a rival can roster keeps a positive (if tiny) chance of going.
  function baseAndLogHazard(z) {
    if (z >= TAIL_Z) {
      var b = Math.min(P_MAX, phi(z));
      return { base: b, logHazard: Math.log(-Math.log(1 - b)) };
    }
    var lp = logPhiTail(z), bt = Math.exp(lp);
    return { base: bt, logHazard: bt > 0 ? Math.log(-Math.log1p(-bt)) : lp };
  }

  function logSumExp(xs) {
    var mx = -Infinity;
    xs.forEach(function (x) { if (x > mx) mx = x; });
    if (mx === -Infinity) return -Infinity;
    var s = 0;
    xs.forEach(function (x) { s += Math.exp(x - mx); });
    return mx + Math.log(s);
  }

  // P = 1 - exp(-lambda x w) from ln lambda and ln w; exact near 0 and 1.
  function goneFromLogs(logLambda, logW) {
    return logW === -Infinity ? 0 : -Math.expm1(-Math.exp(logLambda + logW));
  }

  // ------------------------------------------------------------ pick order
  // Round r (1-based) runs in round-1 order when forward. Plain snake: odd
  // rounds forward. Third-round reversal: round 1 forward, rounds 2 and 3
  // reversed, then alternating (round 4 forward, 5 reversed, ...).
  function forward(round, thirdRoundReversal) {
    if (!thirdRoundReversal) return round % 2 === 1;
    return round === 1 || (round >= 3 && round % 2 === 0);
  }

  // -> [team index per overall pick]; pick p (1-based) is order[p - 1].
  // draftOrder: team indices in round-1 order (default 0..teams-1).
  function pickOrder(teams, rounds, o) {
    var op = opts(o);
    var first = op.draftOrder || [];
    if (!first.length) for (var i = 0; i < teams; i += 1) first.push(i);
    if (first.length !== teams) throw new Error("draftOrder must list every team once");
    var back = first.slice().reverse(), out = [];
    for (var r = 1; r <= rounds; r += 1) out.push.apply(out, forward(r, op.thirdRoundReversal) ? first : back);
    return out;
  }

  function ourPicks(order, me) {
    var out = [];
    order.forEach(function (t, i) { if (t === me) out.push(i + 1); });
    return out;
  }

  // Rival picks from `from` up to (not including) `to`; to = null runs to the
  // end of the draft. Our own picks are skipped. -> [team index]
  function rivalPicks(order, me, from, to) {
    var out = [], end = to == null ? order.length + 1 : to;
    for (var p = from; p < end && p <= order.length; p += 1) if (order[p - 1] !== me) out.push(order[p - 1]);
    return out;
  }

  // now: the overall pick on the clock (1-based).
  // ourPick: our first pick at or after now; afterPick: our pick after that.
  // nextPick: the pick P(gone) is measured against: afterPick when we are on
  // the clock ("if we pass on him now"), else ourPick.
  function timeline(order, me, now) {
    var mine = ourPicks(order, me);
    var ourPick = null, afterPick = null;
    for (var i = 0; i < mine.length; i += 1) {
      if (mine[i] >= now) { ourPick = mine[i]; afterPick = i + 1 < mine.length ? mine[i + 1] : null; break; }
    }
    var onClock = order[now - 1] === me;
    var nextPick = onClock ? afterPick : ourPick;
    return { now: now, onClock: onClock, ourPick: ourPick, afterPick: afterPick, nextPick: nextPick,
      goneWindow: rivalPicks(order, me, now, nextPick),
      waitWindow: ourPick == null ? [] : rivalPicks(order, me, ourPick + 1, afterPick) };
  }

  // ------------------------------------------------------------ P(gone)
  // Spread of a player's draft spot, in picks, by his market rank.
  function spread(rank, sd, o) {
    var op = opts(o);
    var byRank = op.spreadBase + op.spreadSlope * rank;
    if (op.spread === "ecr" && sd != null && isFinite(sd) && sd > 0) return Math.max(1, sd);
    return byRank;
  }

  // Players in market order: ranked first by rank, then unranked by value.
  // Each gets availRank (1-based among those available) and an effective
  // market rank (unranked players continue after the last ranked one).
  function marketOrder(players) {
    var ranked = [], unranked = [];
    players.forEach(function (p) { (p.rank != null && isFinite(p.rank) ? ranked : unranked).push(p); });
    ranked.sort(function (a, b) { return a.rank - b.rank || (b.value || 0) - (a.value || 0) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0); });
    unranked.sort(function (a, b) { return (b.value || 0) - (a.value || 0) || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0); });
    var last = ranked.length ? ranked[ranked.length - 1].rank : 0;
    return ranked.concat(unranked).map(function (p, i) {
      var rank = i < ranked.length ? p.rank : last + (i - ranked.length + 1);
      return { key: p.key, pos: p.pos, value: Number(p.value) || 0, rank: rank, sd: p.sd, availRank: i + 1 };
    });
  }

  // Mean need of the window's picks for each position (repeat picks by the
  // same team count twice). No team data: need 1 everywhere.
  function windowNeed(windowTeams, teamsById, benchNeed) {
    var cache = {};
    return function (pos) {
      if (cache[pos] != null) return cache[pos];
      if (!windowTeams.length || !teamsById) return (cache[pos] = 1);
      var sum = 0;
      windowTeams.forEach(function (id) {
        var t = teamsById[id];
        sum += t ? E.needFactor(t, pos, { benchNeed: benchNeed }) : 1;
      });
      return (cache[pos] = sum / windowTeams.length);
    };
  }

  // rows: from marketOrder. -> {pGone: [per row], base, need, sigma, lambda, logLambda}
  // base_i = Phi((m + 0.5 - availRank_i) / sigma_i), hazard_i = -ln(1 - base_i),
  // P_i = 1 - exp(-lambda x need_i x hazard_i), lambda solved so sum P_i = m.
  // Worked in logs (w_i = need_i x hazard_i as ln w_i): a far-tail hazard can
  // sit below the smallest double, and lambda can then exceed the largest.
  function goneChances(rows, windowTeams, teamsById, o) {
    var op = opts(o);
    var m = windowTeams.length, n = rows.length;
    var need = windowNeed(windowTeams, teamsById, op.benchNeed);
    var sigma = new Array(n), base = new Array(n), logW = new Array(n), nu = new Array(n), p = new Array(n);
    var eligible = 0, minLogW = Infinity;
    for (var i = 0; i < n; i += 1) {
      var r = rows[i];
      sigma[i] = spread(r.rank, r.sd, op);
      nu[i] = need(r.pos);
      if (!m) { base[i] = 0; logW[i] = -Infinity; continue; }
      var bh = baseAndLogHazard((m + 0.5 - r.availRank) / sigma[i]);
      base[i] = bh.base;
      // No rival can roster him (need 0): never gone. Otherwise a finite ln w.
      logW[i] = nu[i] > 0 ? Math.log(nu[i]) + bh.logHazard : -Infinity;
      if (logW[i] > -Infinity) { eligible += 1; if (logW[i] < minLogW) minLogW = logW[i]; }
    }
    var lambda, logLambda;
    if (!m) { lambda = 0; logLambda = -Infinity; }
    else if (eligible <= m) { lambda = Infinity; logLambda = Infinity; }  // every player someone wants is gone
    else {
      // S(lambda) = sum_i (1 - exp(-lambda w_i)) rises with lambda; bisect on
      // ln lambda inside a bracket that provably holds S = m:
      //   lo: S <= lambda x sum w = m / 2 < m.
      //   hi: lambda x w_i >= ln(m + 1) for every eligible i, so each
      //       P_i >= m / (m + 1) and S >= eligible x m / (m + 1) >= m.
      var lo = Math.log(m / 2) - logSumExp(logW);
      var hi = Math.log(Math.log(m + 1)) - minLogW;
      for (var it = 0; it < 200 && hi - lo > 1e-12; it += 1) {
        var mid = (lo + hi) / 2, s = 0;
        for (var j = 0; j < n; j += 1) s += goneFromLogs(mid, logW[j]);
        if (s < m) lo = mid; else hi = mid;
      }
      logLambda = (lo + hi) / 2;
      lambda = Math.exp(logLambda);
    }
    for (var k = 0; k < n; k += 1) {
      p[k] = !m || logW[k] === -Infinity ? 0 : logLambda === Infinity ? 1 : goneFromLogs(logLambda, logW[k]);
    }
    return { pGone: p, base: base, need: nu, sigma: sigma, lambda: lambda, logLambda: logLambda, picks: m };
  }

  // ------------------------------------------------------------ extra backups
  // Snake only (Jeremy, 2026-12-23: "A"): auctions keep the flat bench factor,
  // because the decay cost them points on real 2026 inputs (engine.md,
  // "Extra backups in the auction").
  //
  // Weekly chance a starter is out, byes aside (JEG-1990). ASSUMPTIONS from
  // docs/research/jeg1990-backup-bench-value.md, not fitted to injury data.
  // DST is the value behind that note's factor table; its text omits it.
  var WEEKLY_OUT_CHANCE = { QB: 0.06, RB: 0.14, WR: 0.10, TE: 0.10, K: 0.02, DST: 0.05 };
  var BYE_CHANCE = 1 / 17;

  // P(X >= k), X ~ Binomial(n, q).
  function binomTail(n, k, q) {
    var term = Math.pow(1 - q, n), below = 0;
    for (var i = 0; i < k; i += 1) { below += term; term *= (n - i) / (i + 1) * q / (1 - q); }
    return 1 - below;
  }

  // Weekly start chance of the k-th backup at pos relative to the first. He
  // starts when at least k of the s starters he covers and the k - 1 backups
  // ahead of him are out. s = the league's slots at pos, plus every
  // flex that takes RB/WR/TE, plus SUPERFLEX for QB (the note's reading). A
  // league with no such slot counts as one.
  function backupStartShare(slots, pos, k) {
    if (k <= 1) return 1;
    var n = function (x) { return Math.max(0, Math.floor(Number(slots[x]) || 0)); };
    var s = n(pos);
    if (pos === "QB") s += n("SUPERFLEX");
    else ["RBWR", "WRTE", "FLEX"].forEach(function (slot) { if (E.FLEX_ELIGIBLE[slot].indexOf(pos) !== -1) s += n(slot); });
    s = Math.max(1, s);
    var q = (WEEKLY_OUT_CHANCE[pos] || 0) + BYE_CHANCE;
    return Math.max(0, binomTail(s + k - 1, k, q) / binomTail(s, 1, q));
  }

  // Our need for a position: E.needFactor, with the bench factor falling as
  // we hold more backups there (team.bench: {pos: our players in BN slots}).
  // Without team.bench or the league's slots, every backup gets benchNeed.
  function ourNeedFactor(team, pos, slots, benchNeed) {
    var held = team.bench && slots ? Math.max(0, Math.floor(Number(team.bench[pos]) || 0)) : 0;
    return E.needFactor(team, pos, { benchNeed: held ? benchNeed * backupStartShare(slots, pos, held + 1) : benchNeed });
  }

  // ------------------------------------------------------------ recommendation
  // Expected best value at a position at our next pick: players by value,
  // E = sum_i v_i x (1 - P_i) x prod_{j before i} P_j (chances independent).
  function expectedBest(list) {
    var e = 0, allGone = 1;
    for (var i = 0; i < list.length; i += 1) {
      e += list[i].value * (1 - list[i].p) * allGone;
      allGone *= list[i].p;
    }
    return e;
  }

  function dollars(x) { return "$" + Math.round(x); }
  function pct(x) { return Math.round(x * 100) + "%"; }

  function reason(c, afterPick, stillThere, onClock) {
    var bench = c.myNeed < 1 ? " Bench only for us." : "";
    if (afterPick == null) return "Our last pick: " + dollars(c.value) + (onClock ? ", the most value left." : ", the best bet for it.") + bench;
    var line = c.pos + " drops from " + dollars(c.value) + " now to about " + dollars(c.waitValue) + " at pick " +
      afterPick + "; " + pct(c.pWait) + " chance he is gone by then";
    return line + (c.pWait < stillThere ? ", so he can wait." : ".") + bench;
  }

  // rows from marketOrder; pWait: P(gone) before our pick after this one, over
  // every rival pick from now. pBefore: P(gone) before our upcoming pick; null
  // on the clock, where every player is there to take. Off the clock a player
  // counts by the chance he reaches us (Jeremy, 2026-12-24: "A", JEG-2170).
  // me: our team {open, bench}; afterPick: our pick after this one (null = none).
  // o.slots: the league's slots, for the backup decay (none = every backup
  // gets ourBenchNeed).
  function recommend(rows, pWait, me, afterPick, o, pBefore) {
    var op = opts(o);
    var myNeed = function (pos) { return me ? ourNeedFactor(me, pos, op.slots, op.ourBenchNeed) : 1; };
    var byPos = {};
    rows.forEach(function (r, i) { (byPos[r.pos] = byPos[r.pos] || []).push({ key: r.key, value: r.value, p: pWait[i], rank: r.rank }); });
    var wait = {};
    Object.keys(byPos).forEach(function (pos) {
      var list = byPos[pos].sort(function (a, b) { return b.value - a.value || a.rank - b.rank || (a.key < b.key ? -1 : 1); });
      wait[pos] = afterPick == null ? 0 : expectedBest(list);
    });
    var cands = [];
    rows.forEach(function (r, i) {
      var need = myNeed(r.pos);
      if (need <= 0) return;
      var reach = pBefore ? 1 - pBefore[i] : 1;
      cands.push({ key: r.key, pos: r.pos, rank: r.rank, value: r.value, waitValue: wait[r.pos], myNeed: need,
        pWait: pWait[i], reach: reach, score: reach * need * (r.value - wait[r.pos]) });
    });
    cands.sort(function (a, b) {
      return b.score - a.score || b.myNeed - a.myNeed || b.value - a.value || a.rank - b.rank || (a.key < b.key ? -1 : 1);
    });
    // One per position: the best score there. On the clock that is always the
    // best player (same wait-cost, same need); off the clock it can be a lesser
    // one who is likelier to reach us. A second at a position is only a filler.
    var out = [], seen = {};
    cands.forEach(function (c) { if (out.length < op.top && !seen[c.pos]) { seen[c.pos] = 1; out.push(c); } });
    cands.forEach(function (c) { if (out.length < op.top && out.indexOf(c) === -1) out.push(c); });
    out.forEach(function (c) { c.reason = reason(c, afterPick, op.stillThere, !pBefore); });
    return out;
  }

  // ------------------------------------------------------------ one call per pick
  // input = {order: [team index per pick] or {teams, rounds, draftOrder,
  //   thirdRoundReversal}, me: team index, now: pick on the clock (1-based),
  //   teams: [{id, open: per-slot counts, bench: {pos: n}}] (engine shape;
  //   optional), slots: the league's slots (with our bench counts, our later
  //   backups at a position lose need: ourNeedFactor),
  //   players: [{key, pos, rank, sd, value}] still available, options,
  //   numbers: with an explicit order that leaves picks out (keepers, JEG-2296),
  //   the real number of each of its picks; now counts in the order given, and
  //   every pick number that comes back is a real one}
  // -> {now, round, onClock, ourPick, afterPick, nextPick, picksBefore,
  //    window, rows: [{key, pos, rank, availRank, value, sigma, need, base,
  //    pGone, stillThere}] in market order, recs: top three, lambda, logLambda}
  function recompute(input) {
    var op = Object.assign(opts(input.options), input.slots ? { slots: input.slots } : null);
    var order = Array.isArray(input.order) ? input.order
      : pickOrder(input.order.teams, input.order.rounds, Object.assign({}, op, input.order));
    var tl = timeline(order, input.me, input.now);
    if (input.numbers) ["now", "ourPick", "afterPick", "nextPick"].forEach(function (k) { if (tl[k] != null) tl[k] = input.numbers[tl[k] - 1]; });
    var teamsById = null;
    if (input.teams) { teamsById = {}; input.teams.forEach(function (t) { teamsById[t.id] = t; }); }
    var rows = marketOrder(input.players || []);
    var gone = goneChances(rows, tl.goneWindow, teamsById, op);
    // Off the clock, waiting costs what is left after both windows: the picks
    // before ours and the picks between ours and our next one.
    var pWait = gone.pGone;
    if (!tl.onClock) {
      pWait = goneChances(rows, tl.goneWindow.concat(tl.waitWindow), teamsById, op).pGone
        .map(function (p, i) { return Math.max(p, gone.pGone[i]); });
    }
    var out = rows.map(function (r, i) {
      return { key: r.key, pos: r.pos, rank: r.rank, availRank: r.availRank, value: r.value, sigma: gone.sigma[i],
        need: gone.need[i], base: gone.base[i], pGone: gone.pGone[i], stillThere: gone.pGone[i] < op.stillThere };
    });
    var teamsN = Array.isArray(input.order) ? null : input.order.teams;
    return { now: tl.now, round: teamsN ? Math.ceil(tl.now / teamsN) : null, onClock: tl.onClock,
      ourPick: tl.ourPick, afterPick: tl.afterPick, nextPick: tl.nextPick, picksBefore: tl.goneWindow.length,
      window: tl.goneWindow, lambda: gone.lambda, logLambda: gone.logLambda, rows: out,
      recs: tl.ourPick == null ? [] : recommend(rows, pWait, teamsById && teamsById[input.me], tl.afterPick, op, tl.onClock ? null : gone.pGone) };
  }

  // Players for recompute from a DraftCore model: market rank and spread from
  // FantasyPros ECR in the league's format, value = the board's ours price.
  function playersFromModel(model, available) {
    var fmt = model.formats && model.formats.ecr;
    return available.map(function (k) {
      var p = model.players[k] || {}, e = (p.ecr && p.ecr[fmt]) || {};
      var v = model.prices.ours[k];
      return { key: k, pos: model.pos[k], rank: e.rank != null ? e.rank : null, sd: e.sd != null ? e.sd : null,
        value: isFinite(v) ? v : 0 };
    });
  }

  var DraftSnake = {
    DEFAULTS: DEFAULTS,
    forward: forward,
    pickOrder: pickOrder,
    ourPicks: ourPicks,
    rivalPicks: rivalPicks,
    timeline: timeline,
    spread: spread,
    marketOrder: marketOrder,
    goneChances: goneChances,
    WEEKLY_OUT_CHANCE: WEEKLY_OUT_CHANCE,
    backupStartShare: backupStartShare,
    ourNeedFactor: ourNeedFactor,
    expectedBest: expectedBest,
    recommend: recommend,
    recompute: recompute,
    playersFromModel: playersFromModel
  };
  root.DraftSnake = DraftSnake;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftSnake;
})(typeof globalThis !== "undefined" ? globalThis : this);
