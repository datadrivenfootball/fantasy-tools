// League tendencies from past auctions (JEG-1838, JEG-1677; prototype v16,
// JEG-1667 comments 2026-11-28/29). Pure, no DOM, no network.
//
// 1. readPast: a pasted past auction results page (Yahoo, ESPN, Sleeper) is
//    read by auction-paste.js. Keepers and K/DEF are left out of the prices;
//    what is kept is each position's prices, highest first, and who was a
//    keeper at what cost (JEG-2147), a kept K or DEF included
//    (JEG-2206). Player names only decide the
//    position, so a player the list does not know still counts when the
//    line names his position ("Tyreek Hill (Mia - WR) $1").
// 2. prior: each past price is compared with this season's market price at
//    the same position rank (rank-based, so a past year needs no market of
//    its own), grouped into position-rank bands (QB/TE 1-3, 4-6, 7-12, 13+;
//    RB/WR 1-6, 7-12, 13-24, 25+). A band's factor: raw = paid / market,
//    shrunk toward 1 by its sample, f = 1 + (raw - 1) x n / (n + 4). A past
//    price beyond the end of this season's market list is left out. Past
//    prices are first put on this league's budget (x this budget / past
//    budget; 1 when they match, as in the prototype).
//    Keepers (JEG-2147): a keeper holds the rank slot this season's market
//    gives him, so the sales fill the slots he leaves open. His cost never
//    sets his rank (it is a contract, not a market price). The budget scale
//    then compares money left with money left: see budgetScale. A kept K or
//    DEF holds no slot (those positions are not compared), but his cost left
//    the room's money like any other keeper's.
// 3. heat (prototype heat()): this draft's own sales, each against the
//    room's clearing price from the opponent model just before the sale,
//    with no tendency in it (so heat never compounds on itself). Keepers are
//    not sales: a league rule set the price, not bidding (JEG-2312). Position
//    layer: hp = prior + (ratio - prior) x n / (n + 3), n = this draft's
//    sales at the position; tier layer on top: h = hp + (ratioTier - hp) x
//    nT / (nT + 3); clamped to 0.6-1.6. With no sale yet the heat is the
//    prior; it fades to the room's own evidence.
// 4. hook: opponentModel's tendency(teamId, pos) for one player. Only the
//    board card's note uses it today; board numbers do not use heat.
// Settled (the note goes): 36 sales of any position, or 6 at his position.
//
// No past auction loaded = no heat, no hook: the board is exactly as before.
(function (root) {
  "use strict";

  var AP = root.AuctionPaste;
  if (!AP && typeof require === "function") AP = require("./auction-paste.js");
  var E = root.DraftEngine;
  if (!E && typeof require === "function") E = require("./draft-engine.js");

  var SKILL = ["QB", "RB", "WR", "TE"];
  // Upper rank of each band but the last (QB/TE 1-3, 4-6, 7-12, 13+; RB/WR
  // 1-6, 7-12, 13-24, 25+).
  var BAND_EDGES = { QB: [3, 6, 12], TE: [3, 6, 12], RB: [6, 12, 24], WR: [6, 12, 24] };
  var PRIOR_SHRINK = 4;   // f = 1 + (raw - 1) x n / (n + 4)
  var LIVE_WEIGHT_K = 3;  // w = n / (n + 3)
  var HEAT_MIN = 0.6, HEAT_MAX = 1.6;
  var LINE_MIN_GAP = 0.05; // the board line shows a band at least 5% off market
  var SETTLED_TOTAL = 36; // the board line goes once the room has this many sales
  var SETTLED_AT_POS = 6; // or this many at the player's position
  var MAX_DRAFTS = 5;
  var POS_IN_TEXT = /\b[A-Z][A-Za-z]{1,3}\s*-\s*(QB|RB|WR|TE)\b/;

  function bandOf(pos, rank) {
    var edges = BAND_EDGES[pos];
    if (!edges) return null;
    for (var i = 0; i < edges.length; i += 1) if (rank <= edges[i]) return i;
    return edges.length;
  }
  function bandLabel(pos, band) {
    var edges = BAND_EDGES[pos];
    if (!edges || band == null) return "";
    var lo = band === 0 ? 1 : edges[band - 1] + 1;
    return band === edges.length ? lo + "+" : lo + "-" + edges[band];
  }

  // text: a past auction results page. players: [{player_key, name, pos,
  // team}] (the board's players). options: {budget (this league's, the
  // default past budget), label}.
  // -> {ok, draft: {label, budget, QB: [prices high to low], RB, WR, TE,
  //    and only when the auction had keepers: keep: [[player key ("" when the
  //    list does not know him, or for a K or DEF), cost]], teams (when the
  //    page lists them)}, counts: {QB, RB, WR, TE}, used, keepers (a kept K or
  //    DEF included), kdef (the K/DEF sold, not kept), unread, unreadUsed,
  //    errors, warnings}
  function readPast(text, players, options) {
    var opts = options || {};
    var leagueBudget = Number(opts.budget) || 200;
    var r = AP.parse(text, players, { budget: Math.max(leagueBudget, 999) });
    // The past league's budget: Yahoo's nomination table when present, else
    // this league's.
    var budgets = (r.teams || []).map(function (t) { return t.budget; }).filter(function (b) { return b > 0; });
    var pastBudget = budgets.length ? budgets.reduce(function (s, b) { return s + b; }, 0) / budgets.length : leagueBudget;
    // A sale is refused only above the richest team's starting budget.
    var maxBudget = budgets.length ? Math.max.apply(null, budgets) : leagueBudget;
    var errors = (r.errors || []).slice();
    var over = [];
    var draft = { label: String(opts.label || "Past auction").slice(0, 40), budget: pastBudget, QB: [], RB: [], WR: [], TE: [] };
    var keepers = 0, kdefSold = 0, unreadUsed = 0, keep = [];
    function addKeeper(s, key) {
      keepers += 1;
      if (s.price > Math.max(maxBudget, leagueBudget)) over.push(s);
      keep.push([key, s.price]);
    }
    (r.sales || []).forEach(function (s) {
      if (s.keeper) { addKeeper(s, s.key); return; }
      if (SKILL.indexOf(s.pos) === -1) return;
      if (s.price > maxBudget) over.push(s);
      draft[s.pos].push(s.price);
    });
    (r.unread || []).forEach(function (u) {
      if (u.keeper) { addKeeper(u, ""); return; }
      var m = String(u.text || "").match(POS_IN_TEXT);
      if (!m) return;
      if (u.price > maxBudget) over.push(u);
      draft[m[1]].push(u.price);
      unreadUsed += 1;
    });
    (r.kdef || []).forEach(function (k) {
      if (k.keeper) addKeeper(k, ""); else kdefSold += 1;
    });
    over.forEach(function (s) {
      errors.push({ lineNo: s.lineNo, text: s.text || s.name, reason: "cost $" + s.price + " over the past budget $" + Math.round(maxBudget) });
    });
    if (keep.length) {
      draft.keep = keep;
      if (budgets.length) {
        // Every listed team counts here, also one whose keepers used its whole
        // budget ($0 left), which pastBudget above leaves out.
        draft.teams = r.teams.length;
        // Whether the page's starting budgets already have keeper costs taken
        // out is not confirmed on a real keeper page. A room cannot spend more
        // than it started with, so when sales plus keepers come to more than
        // the listed budgets, they do: add the costs back. A $0 team shows the
        // same, since no team starts an auction league with nothing.
        var listed = budgets.reduce(function (s, b) { return s + b; }, 0);
        if (r.total > listed || budgets.length < r.teams.length) {
          var costs = (r.sales || []).concat(r.unread || [], r.kdef || [])
            .reduce(function (s, x) { return s + (x.keeper ? x.price : 0); }, 0);
          draft.budget = (listed + costs) / r.teams.length;
        }
      }
    }
    var counts = {}, used = 0;
    SKILL.forEach(function (p) {
      draft[p].sort(function (a, b) { return b - a; });
      counts[p] = draft[p].length; used += draft[p].length;
    });
    return { ok: errors.length === 0 && used > 0, draft: draft, counts: counts, used: used, keepers: keepers,
      kdef: kdefSold, unread: (r.unread || []).length, unreadUsed: unreadUsed,
      errors: errors, warnings: r.warnings || [] };
  }

  // A saved draft (from a link) in one canonical shape, or null.
  function normalizeDraft(d) {
    if (!d || typeof d !== "object") return null;
    var budget = Math.floor(Number(d.budget));
    if (!(budget >= 1 && budget <= 100000)) return null;
    var out = { label: String(d.label || "Past auction").slice(0, 40), budget: budget };
    var n = 0;
    SKILL.forEach(function (p) {
      var xs = Array.isArray(d[p]) ? d[p] : [];
      out[p] = xs.map(function (x) { return Math.floor(Number(x)); })
        .filter(function (x) { return x >= 0 && x <= 100000; }).sort(function (a, b) { return b - a; }).slice(0, 200);
      n += out[p].length;
    });
    // Only when there are keepers, so a draft saved without them (and every
    // link from before JEG-2147) keeps its exact shape. Cost null = unknown.
    var seen = {};
    var keep = (Array.isArray(d.keep) ? d.keep : []).filter(Array.isArray).map(function (k) {
      var cost = k[1] == null || k[1] === "" ? NaN : Math.floor(Number(k[1]));
      return [k[0] == null ? "" : String(k[0]).slice(0, 40), cost >= 0 && cost <= 100000 ? cost : null];
    }).filter(function (k) {
      if (!k[0]) return k[1] != null; // no player and no cost says nothing
      if (seen["k" + k[0]]) return false;
      return (seen["k" + k[0]] = true);
    }).slice(0, 200);
    if (keep.length) {
      out.keep = keep;
      var teams = Math.floor(Number(d.teams));
      if (teams >= 2 && teams <= 40) out.teams = teams;
    }
    return n ? out : null;
  }
  function normalizeDrafts(list) {
    if (!Array.isArray(list)) return [];
    return list.map(normalizeDraft).filter(Boolean).slice(0, MAX_DRAFTS);
  }

  // This season's market by position, highest first, and each player's
  // pre-draft position rank on it.
  function marketCurves(model) {
    var mkt = (model.prices && model.prices.market) || {};
    var byPos = {};
    SKILL.forEach(function (p) { byPos[p] = []; });
    Object.keys(mkt).forEach(function (k) {
      var p = model.pos[k];
      if (byPos[p] && isFinite(mkt[k]) && mkt[k] > 0) byPos[p].push(k);
    });
    var curve = {}, rank = {};
    SKILL.forEach(function (p) {
      byPos[p].sort(function (a, b) { return mkt[b] - mkt[a] || (a < b ? -1 : 1); });
      curve[p] = byPos[p].map(function (k) { return mkt[k]; });
      byPos[p].forEach(function (k, i) { rank[k] = i + 1; });
    });
    return { curve: curve, rank: rank };
  }

  // The market price of a past keeper this season, or 0 when it has none.
  function keeperValue(key, model, mc) {
    var r = key ? mc.rank[key] : null;
    return r ? mc.curve[model.pos[key]][r - 1] : 0;
  }

  // The rank slots the keepers hold: {pos: {slot index: true}}. A keeper this
  // season's market does not price holds none: his rank is unknown, and past
  // the end of the list he would move no one anyway.
  function keeperSlots(d, model, mc) {
    var taken = {};
    SKILL.forEach(function (p) { taken[p] = {}; });
    (d.keep || []).forEach(function (k) {
      if (keeperValue(k[0], model, mc) > 0) taken[model.pos[k[0]]][mc.rank[k[0]] - 1] = true;
    });
    return taken;
  }

  // What a past price is multiplied by to sit beside this season's market.
  // Without keepers: this budget / past budget. With keepers the room bid with
  // the money left after them, on a pool without them, so both sides are the
  // money left: x (share of this season's money the market leaves once the
  // same players are gone) / (share of the past room's money left after the
  // keeper costs). Shares are of each league's own total (budget x teams), so
  // costs (league totals) and budgets (per team) never mix. Keepers at market
  // cost change nothing; bargain keepers leave extra money, which is not the
  // room overpaying. When a keeper's cost or his market price is unknown (a K
  // or DEF has none here), the side we know stands for both.
  function budgetScale(d, model, mc, league) {
    var budget = Number(league.budget) || 200;
    var scale = budget / d.budget;
    if (!d.keep || !d.keep.length) return scale;
    var teamsNow = (Array.isArray(league.teams) ? league.teams.length : Number(league.teams)) || 12;
    var totalNow = budget * teamsNow, totalPast = d.budget * (d.teams || teamsNow);
    var leftNow = 1, leftPast = 1;
    d.keep.forEach(function (k) {
      var worth = keeperValue(k[0], model, mc) / totalNow;
      var cost = k[1] == null ? null : k[1] / totalPast;
      leftNow -= worth > 0 ? worth : (cost || 0);
      leftPast -= cost == null ? worth : cost;
    });
    return leftNow > 0 && leftPast > 0 ? scale * leftNow / leftPast : scale;
  }

  // drafts: normalized past drafts. league: the board's league (budget,
  // teams, minBid). -> {bands: {pos: [{band, label, n, paid, market, raw, factor}]},
  //    byPos: {pos: {n, paid, market, raw}}, n}
  function prior(drafts, model, league) {
    var mc = marketCurves(model);
    var scales = drafts.map(function (d) { return budgetScale(d, model, mc, league); });
    var slots = drafts.map(function (d) { return keeperSlots(d, model, mc); });
    var bands = {}, byPos = {}, total = 0;
    SKILL.forEach(function (p) {
      var acc = [];
      for (var b = 0; b <= BAND_EDGES[p].length; b += 1) acc.push({ band: b, label: bandLabel(p, b), n: 0, paid: 0, market: 0, per: drafts.map(function (d) { return { label: d.label, paid: 0, market: 0 }; }) });
      var pp = { n: 0, paid: 0, market: 0 };
      drafts.forEach(function (d, j) {
        var scale = scales[j], slot = -1;
        d[p].forEach(function (price) {
          do { slot += 1; } while (slots[j][p][slot]); // past the keepers' slots
          var m = mc.curve[p][slot];
          if (!(m > 0)) return; // past the end of this season's market list
          var a = acc[bandOf(p, slot + 1)];
          var paid = price * scale;
          a.n += 1; a.paid += paid; a.market += m;
          a.per[j].paid += paid; a.per[j].market += m;
          pp.n += 1; pp.paid += paid; pp.market += m;
        });
      });
      acc.forEach(function (a) {
        a.raw = a.market > 0 ? a.paid / a.market : 1;
        a.factor = 1 + (a.raw - 1) * a.n / (a.n + PRIOR_SHRINK);
        a.per.forEach(function (e) { e.raw = e.market > 0 ? e.paid / e.market : null; });
      });
      pp.raw = pp.market > 0 ? pp.paid / pp.market : 1;
      bands[p] = acc; byPos[p] = pp; total += pp.n;
    });
    return { bands: bands, byPos: byPos, n: total, rank: mc.rank };
  }

  // Position money shares from a prior() result.
  // -> {pos: {room, market}, per: [{label, pos: {room}}]} where values are
  //    fractions 0-1, or null when the total is 0 (never shown as 0).
  //    room: paid_pos / sum(paid). market: market_pos / sum(market).
  //    per[j]: draft j's room share by position (null when draft j had no sales
  //    in a position or the total across all positions was 0 for that draft).
  function positionShare(pr, drafts) {
    var totalPaid = 0, totalMarket = 0;
    SKILL.forEach(function (p) { totalPaid += pr.byPos[p].paid; totalMarket += pr.byPos[p].market; });
    var pos = {};
    SKILL.forEach(function (p) {
      // null, never 0, when no sale was compared at this position
      pos[p] = {
        room: (totalPaid > 0 && pr.byPos[p].n > 0) ? pr.byPos[p].paid / totalPaid : null,
        market: (totalMarket > 0 && pr.byPos[p].n > 0) ? pr.byPos[p].market / totalMarket : null
      };
    });
    // per-draft: sum paid across all bands for each (draft, position)
    var n = drafts ? drafts.length : 0;
    var per = [];
    for (var j = 0; j < n; j += 1) {
      var totJ = 0;
      SKILL.forEach(function (p) {
        pr.bands[p].forEach(function (b) { totJ += b.per[j].paid; });
      });
      var pj = { label: drafts[j].label, pos: {} };
      SKILL.forEach(function (p) {
        var paidJ = 0;
        pr.bands[p].forEach(function (b) { paidJ += b.per[j].paid; });
        // null when this draft had no compared sale at the position
        pj.pos[p] = (totJ > 0 && paidJ > 0) ? paidJ / totJ : null;
      });
      per.push(pj);
    }
    return { pos: pos, per: n > 1 ? per : [] };
  }

  // This draft's sales, each against the room's clearing price from the
  // opponent model just before it, with no tendency in it. A keeper is not a
  // sale, but his money, roster spot and absence count in the sales after him.
  // core: DraftCore (derive, engineState, isKeeper). -> {sales: [{key, pos, tier, paid, expected}],
  //    count: {pos: n}, total}
  // Each pick's expected price depends only on the picks before it, the
  // league, my team and the model, so a cache keeps the replayed prefix and
  // a new sale costs one step (a full replay is ~50 ms late in a draft).
  var liveCache = null;
  function pickSig(p) { return p[0] + "|" + p[1] + "|" + p[2] + "|" + (p[3] || ""); }
  function live(state, model, core) {
    var ctx = JSON.stringify([state.league, state.me, state.ourFactor]);
    var c = liveCache && liveCache.model === model && liveCache.ctx === ctx ? liveCache : { model: model, ctx: ctx, sigs: [], steps: [] };
    var keep = 0;
    while (keep < c.sigs.length && keep < state.picks.length && c.sigs[keep] === pickSig(state.picks[keep])) keep += 1;
    c.sigs.length = keep; c.steps.length = keep;
    for (var i = keep; i < state.picks.length; i += 1) {
      var pick = state.picks[i], key = pick[0], p = model.pos[key];
      var step = null;
      if (SKILL.indexOf(p) !== -1 && !core.isKeeper(pick)) {
        var before = { v: 1, league: state.league, me: state.me, picks: state.picks.slice(0, i), overrides: state.overrides, ourFactor: state.ourFactor };
        var es = core.engineState(before, model, core.derive(before, model));
        step = { key: key, pos: p, tier: model.tiers ? model.tiers[key] : null, paid: pick[2], expected: E.opponentModel(es, key, {}).clearing };
      }
      c.sigs.push(pickSig(pick)); c.steps.push(step);
    }
    liveCache = c;
    var sales = [], count = {}, total = 0;
    SKILL.forEach(function (p) { count[p] = 0; });
    c.steps.forEach(function (st) {
      if (!st) return;
      count[st.pos] += 1; total += 1;
      if (st.expected > 0) sales.push(st);
    });
    // total: every sale this draft (K/DEF included, keepers not), for the settled rule.
    var sold = state.picks.filter(function (p) { return !core.isKeeper(p); }).length;
    return { sales: sales, count: count, total: sold, skill: total };
  }

  function clamp(h) { return Math.max(HEAT_MIN, Math.min(HEAT_MAX, h)); }

  // Room heat now. -> null with no past auction, else {drafts, prior, live,
  //    settled, at(key) -> {pos, band, label, tier, heat, fromPrior,
  //    priorFactor, priorRaw, priorN, liveRatio, n, nTier, settled, line}}
  function heat(state, model, core) {
    var drafts = normalizeDrafts(state.tend);
    if (!drafts.length || !model.prices || !model.prices.market) return null;
    var pr = prior(drafts, model, state.league);
    var lv = live(state, model, core);
    var settledAll = lv.total >= SETTLED_TOTAL;
    function ratio(list, dflt) {
      var e = list.reduce(function (t, x) { return t + x.expected; }, 0);
      return e > 0 ? list.reduce(function (t, x) { return t + x.paid; }, 0) / e : dflt;
    }
    function at(key) {
      var pos = model.pos[key], rank = pr.rank[key];
      if (!pr.bands[pos] || rank == null) return null;
      var band = bandOf(pos, rank), b = pr.bands[pos][band];
      var tier = model.tiers ? model.tiers[key] : null;
      var atPos = lv.sales.filter(function (x) { return x.pos === pos; });
      var n = atPos.length;
      var hp = b.factor + (ratio(atPos, b.factor) - b.factor) * n / (n + LIVE_WEIGHT_K);
      var inTier = tier != null ? atPos.filter(function (x) { return x.tier === tier; }) : [];
      var nT = inTier.length;
      var h = nT ? hp + (ratio(inTier, hp) - hp) * nT / (nT + LIVE_WEIGHT_K) : hp;
      var settled = settledAll || lv.count[pos] >= SETTLED_AT_POS;
      return { pos: pos, band: band, label: pos + " " + bandLabel(pos, band), tier: tier, heat: clamp(h),
        fromPrior: LIVE_WEIGHT_K / (n + LIVE_WEIGHT_K) * (nT ? LIVE_WEIGHT_K / (nT + LIVE_WEIGHT_K) : 1),
        priorFactor: b.factor, priorRaw: b.raw, priorN: b.n, liveRatio: n ? ratio(atPos, null) : null, n: n, nTier: nT,
        settled: settled, line: !settled && b.n > 0 && Math.abs(b.raw - 1) >= LINE_MIN_GAP };
    }
    // Position-level view for Setup: heat for the position's top band with
    // the position layer only, and the share still from the prior.
    function byPos(pos) {
      var atPos = lv.sales.filter(function (x) { return x.pos === pos; });
      var n = atPos.length;
      return { n: n, sold: lv.count[pos], liveRatio: n ? ratio(atPos, null) : null, weight: n / (n + LIVE_WEIGHT_K),
        bands: pr.bands[pos].map(function (b) {
          return { label: b.label, n: b.n, raw: b.raw, factor: b.factor, per: b.per,
            heat: clamp(b.factor + (ratio(atPos, b.factor) - b.factor) * n / (n + LIVE_WEIGHT_K)) };
        }) };
    }
    return { drafts: drafts, prior: pr, live: lv, settled: settledAll, at: at, byPos: byPos, posShare: positionShare(pr, drafts) };
  }

  // opponentModel's tendency(teamId, pos) for one player: the room heat at
  // his position, band and tier (the same for every rival).
  function hookFor(h, key) {
    if (!h) return undefined;
    var a = h.at(key);
    if (!a) return undefined;
    return function (teamId, pos) { return pos === a.pos ? a.heat : 1; };
  }

  var DraftTendencies = {
    SKILL: SKILL, BAND_EDGES: BAND_EDGES, PRIOR_SHRINK: PRIOR_SHRINK, LIVE_WEIGHT_K: LIVE_WEIGHT_K,
    SETTLED_TOTAL: SETTLED_TOTAL, SETTLED_AT_POS: SETTLED_AT_POS, MAX_DRAFTS: MAX_DRAFTS,
    HEAT_MIN: HEAT_MIN, HEAT_MAX: HEAT_MAX, LINE_MIN_GAP: LINE_MIN_GAP,
    bandOf: bandOf, bandLabel: bandLabel, readPast: readPast, normalizeDraft: normalizeDraft,
    normalizeDrafts: normalizeDrafts, marketCurves: marketCurves, prior: prior, live: live, heat: heat, hookFor: hookFor,
    positionShare: positionShare
  };
  root.DraftTendencies = DraftTendencies;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftTendencies;
})(typeof globalThis !== "undefined" ? globalThis : this);
