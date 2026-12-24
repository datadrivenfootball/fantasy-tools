// Nomination suggestions (JEG-1676, Phase 2 flag ?beta=nominations). Pure
// functions over the engine's opponent model (draft-engine.js opponentBoard,
// JEG-1957); no DOM, no network. Runs in the browser (window.DraftNominations)
// and under Node (require).
//
// Plays (docs/draft-tool/research-nominations-opponents.md section 2) and
// Jeremy's decisions of 2026-12-14 on JEG-1668:
//   N1 automatic mix: Drain and Price discovery early, Uncontested buy
//      whenever it fires, Tier cliff mid-draft, Endgame late; every
//      suggestion is labeled with its play.
//   N2 buy as soon as a target shows Uncontested; once a third of the room's
//      money is spent, drain only when it does not delay a target.
//   N3 a drain: clearing price at least $3 over our walk-away, and at least
//      two rivals with a starting need can pay it.
//   N4 top three suggestions, one per play where possible.
//
// suggest(state, options) -> {spentShare, early, suggestions: [{key, pos,
//   play, label, reason, open, stopAt, score, facts}]}
//   state: the engine's board state (DraftCore.engineState).
//   options: tiers ({key: tier}, needed for Tier cliff), tendencyFor (room
//     heat hook, as opponentBoard), limit (3).
// Each player appears once, under the first play (in display order) that
// takes him. open is the opening bid; stopAt the most we bid.
(function (root) {
  "use strict";

  var E = root.DraftEngine;
  if (!E && typeof require === "function") E = require("./draft-engine.js");

  var SKILL = ["QB", "RB", "WR", "TE"];
  var STARTING_SLOTS = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX"];
  var EPS = 1e-9;
  var DEFAULTS = {
    limit: 3,
    drainMargin: 3,         // N3: clearing at least $3 over our walk-away
    drainPayers: 2,         // N3: rivals with a starting need who can pay it
    buyFirstShare: 1 / 3,   // N2: from this share of the room's money spent, drain only with no buy waiting
    discoveryBand: [0.25, 0.75], // mid-priced: room-price rank within this share of the open starting slots
    discoveryNeed: 2,       // "a position many rivals need": at least this many rivals with a starting need
    endgameCeiling: 2       // Endgame: every rival who can roster him is at max bid <= this x the minimum bid
  };
  var LABELS = { uncontested: "Uncontested buy", drain: "Drain", tierCliff: "Tier cliff",
    discovery: "Price discovery", endgame: "Endgame" };

  function dollars(v) { return "$" + Math.round(v); }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  function byScore(a, b) { return b.score - a.score || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0); }

  function teamOf(state, id) {
    for (var i = 0; i < state.teams.length; i += 1) if (state.teams[i].id === id) return state.teams[i];
    throw new Error("no team " + id);
  }

  function openStarting(team) {
    return STARTING_SLOTS.reduce(function (t, k) { return t + Math.max(0, Math.floor(Number(team.open[k]) || 0)); }, 0);
  }

  // Share of the room's starting money spent (every team, ours included).
  function spentShare(state) {
    var shape = E.leagueShape(state.league);
    var room = shape.budget * shape.teams;
    if (!(room > 0)) return 0;
    var left = state.teams.reduce(function (t, x) { return t + x.budgetLeft; }, 0);
    return Math.max(0, Math.min(1, 1 - left / room));
  }

  // Display order of the plays (N1, N2). Buys always lead (N2: "buy as soon
  // as a target shows Uncontested"). Early (under a third spent): drain and
  // price discovery; tier cliff waits for mid-draft. From a third on: no
  // price discovery, and drain only when no uncontested buy is waiting.
  function playOrder(early, buyWaiting) {
    if (early) return ["uncontested", "drain", "discovery", "endgame"];
    var order = ["uncontested", "endgame", "tierCliff"];
    if (!buyWaiting) order.push("drain");
    return order;
  }

  function suggest(state, options) {
    var opts = Object.assign({}, DEFAULTS, options || {});
    var margin = opts.targetMargin != null ? opts.targetMargin : E.OPPONENT_DEFAULTS.targetMargin;
    var minBid = E.leagueShape(state.league).minBid;
    var me = teamOf(state, state.me);
    var share = spentShare(state);
    var early = share < opts.buyFirstShare - EPS;
    var out = { spentShare: share, early: early, suggestions: [] };
    if (E.maxBid(me, state.league) < minBid) return out;

    var cache = E.boardCache(state);
    var flagOpts = { cache: cache, tiers: opts.tiers || null, tendencyFor: opts.tendencyFor, tendency: opts.tendency };
    var flags = E.opponentBoard(state, flagOpts);
    var modelOpts = { cache: cache, tendencyFor: opts.tendencyFor, tendency: opts.tendency };
    var skill = state.available.filter(function (k) { return SKILL.indexOf(state.pos[k]) !== -1; });

    // Price discovery's mid-priced band: rank by room price among the open
    // starting slots still to fill across the room.
    var starting = state.teams.reduce(function (t, x) { return t + openStarting(x); }, 0);
    var priced = skill.filter(function (k) { return flags[k].roomPrice != null; })
      .sort(function (a, b) { return flags[b].roomPrice - flags[a].roomPrice || (a < b ? -1 : 1); });
    var rankOf = {};
    priced.forEach(function (k, i) { rankOf[k] = i; });
    var bandLo = Math.floor(starting * opts.discoveryBand[0]), bandHi = Math.ceil(starting * opts.discoveryBand[1]);
    var bandMid = (bandLo + bandHi - 1) / 2;

    var cands = { uncontested: [], drain: [], tierCliff: [], discovery: [], endgame: [] };
    var rows = {};
    skill.forEach(function (k) {
      var pos = state.pos[k];
      if (!E.canRoster(me, pos)) return;
      var f = flags[k];
      var row = E.boardRow(state, k, cache);
      rows[k] = row;
      var facts = { walkAway: row.walkAway, buyLimit: row.buyLimit, pushFloor: row.pushFloor, rosterValue: row.rosterValue,
        clearing: f.clearing, costToWin: f.costToWin, roomPrice: f.roomPrice, startingNeed: f.startingNeed,
        startingNeedWithMoney: f.startingNeedWithMoney, rivalCeiling: row.rivalCeiling };
      var target = row.buyLimit >= minBid && row.rosterValue >= f.costToWin + margin;

      // Endgame: every rival who can roster him is down to a $1-$2 max bid;
      // the bid that wins outright is the best of those + $1.
      var winBid = Math.max(minBid, row.rivalCeiling + minBid);
      var endgame = row.rivalCeiling <= opts.endgameCeiling * minBid + EPS && row.buyLimit >= winBid;
      if (endgame) {
        cands.endgame.push({ key: k, pos: pos, play: "endgame", score: row.rosterValue - winBid, open: winBid, stopAt: winBid, facts: facts,
          reason: "Every rival who can roster him is at a max bid of " + dollars(row.rivalCeiling) + " or less: open at " +
            dollars(winBid) + " and he is ours (worth " + dollars(row.rosterValue) + " to us)." });
      }

      // Uncontested buy: a target (worth at least the cost to win + $2 to
      // our roster, and affordable) that at most one rival with a starting
      // need has the money to chase. An endgame player is left to Endgame.
      if (!endgame && target && f.flags.uncontested && row.buyLimit + EPS >= Math.ceil(f.costToWin - EPS)) {
        var chasers = f.startingNeedWithMoney;
        cands.uncontested.push({ key: k, pos: pos, play: "uncontested", score: row.rosterValue - f.costToWin,
          open: minBid, stopAt: row.buyLimit, facts: facts,
          reason: (chasers ? "Only 1 rival with an open starter can chase him" : "No rival with an open starter can chase him") +
            "; about " + dollars(f.costToWin) + " wins him, worth " + dollars(row.rosterValue) + " to us. Stop at " + dollars(row.buyLimit) + "." });
      }

      // Drain (N3): clearing >= walk-away + $3 and two or more rivals with a
      // starting need whose max bid reaches the clearing price.
      if (!target && f.clearing != null && f.clearing + EPS >= row.walkAway + opts.drainMargin) {
        var payers = E.opponentModel(state, k, modelOpts).rivals.filter(function (r) {
          return r.need >= 1 && r.maxBid + EPS >= f.clearing;
        }).length;
        if (payers >= opts.drainPayers) {
          var stop = row.pushFloor != null ? row.pushFloor : minBid;
          cands.drain.push({ key: k, pos: pos, play: "drain", score: f.clearing - row.walkAway, open: minBid, stopAt: stop, facts: facts,
            reason: plural(payers, "rival", "rivals") + " with an open starter can pay about " + dollars(f.clearing) + ", " +
              dollars(f.clearing - row.walkAway) + " over our walk-away of " + dollars(row.walkAway) + ". Push to " + dollars(stop) + " at most." });
        }
      }

      // Price discovery: a mid-priced player we do not want (not a target)
      // at a position many rivals still need to start.
      if (!target && rankOf[k] != null && rankOf[k] >= bandLo && rankOf[k] < bandHi && f.startingNeed >= opts.discoveryNeed) {
        var stopD = row.pushFloor != null ? row.pushFloor : minBid;
        cands.discovery.push({ key: k, pos: pos, play: "discovery",
          score: f.startingNeed - Math.abs(rankOf[k] - bandMid) / (starting + 1), open: minBid, stopAt: stopD, facts: facts,
          reason: plural(f.startingNeed, "rival needs", "rivals need") + " a " + pos + " starter; the room expects about " +
            dollars(f.roomPrice) + ". His price reads the room's inflation before our targets come up. Push to " + dollars(stopD) + " at most." });
      }
    });

    // Tier cliff: scarcity over 1.0 at a position where we have no open
    // starting slot. The pick is the second-to-last player left in the best
    // tier (the last one when only one is left), by our pre-draft price.
    var tiers = opts.tiers;
    if (tiers) {
      SKILL.forEach(function (pos) {
        if (!E.canRoster(me, pos) || E.needFactor(me, pos) >= 1) return;
        var any = null;
        for (var i = 0; i < skill.length && !any; i += 1) if (state.pos[skill[i]] === pos) any = flags[skill[i]];
        var sc = any && any.scarcity;
        if (!sc || !(sc.ratio > 1 + EPS)) return;
        var ours = state.prices.ours || {};
        var inTier = skill.filter(function (k) { return state.pos[k] === pos && tiers[k] === sc.tier; })
          .sort(function (a, b) { return (ours[b] || 0) - (ours[a] || 0) || (a < b ? -1 : 1); });
        var k = inTier[Math.max(0, inTier.length - 2)];
        var row = rows[k];
        if (!k || !row) return;
        var f = flags[k];
        // The room must outbid the most we would pay: otherwise he is a
        // cheap buy for us, not a player rivals overpay for.
        if (f.clearing == null || f.clearing + EPS < row.buyLimit + minBid) return;
        var stopT = row.pushFloor != null ? row.pushFloor : minBid;
        cands.tierCliff.push({ key: k, pos: pos, play: "tierCliff", score: sc.ratio, open: minBid, stopAt: stopT,
          facts: { walkAway: row.walkAway, buyLimit: row.buyLimit, pushFloor: row.pushFloor, rosterValue: row.rosterValue,
            clearing: f.clearing, costToWin: f.costToWin, roomPrice: f.roomPrice, scarcity: sc },
          reason: plural(sc.needy, "rival needs", "rivals need") + " a " + pos + " starter and " + plural(sc.left, "is", "are") +
            " left in tier " + sc.tier + "; our " + pos + " is set. Rivals overpay for him, then the last one. Push to " + dollars(stopT) + " at most." });
      });
    }

    Object.keys(cands).forEach(function (p) { cands[p].sort(byScore); });
    var order = playOrder(early, cands.uncontested.length > 0);
    var used = {}, picks = [];
    function take(play) {
      var list = cands[play];
      for (var i = 0; i < list.length; i += 1) {
        if (used[list[i].key]) continue;
        used[list[i].key] = true;
        picks.push(Object.assign({ label: LABELS[play] }, list[i]));
        return true;
      }
      return false;
    }
    // N4: one per play first, in display order; then fill from the same
    // order with each play's next best.
    order.forEach(take);
    var progress = true;
    while (picks.length < opts.limit && progress) {
      progress = false;
      for (var j = 0; j < order.length && picks.length < opts.limit; j += 1) if (take(order[j])) progress = true;
    }
    out.suggestions = picks.slice(0, opts.limit);
    return out;
  }

  var DraftNominations = { DEFAULTS: DEFAULTS, LABELS: LABELS, spentShare: spentShare, playOrder: playOrder, suggest: suggest };
  root.DraftNominations = DraftNominations;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftNominations;
})(typeof globalThis !== "undefined" ? globalThis : this);
