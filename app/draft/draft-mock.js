// DDF draft tool, simulated rivals for a mock auction (JEG-2365). Pure
// functions: no DOM, no network, no clock, no unseeded randomness. Runs in the
// browser (window.DraftMock) and under Node (require). tools/draft_sim.mjs
// drafts against the same rivals. The page loads it for planSlot, which the
// roster planner (draft-plan.js) shares; there is no mock draft screen yet.
//
//   var s = DraftMock.start({league, prices, pos, me, seed, keepers});
//   while (s.nominator != null) {
//     var key = s.nominator === s.me ? OUR PICK : DraftMock.rivalNomination(s);
//     var sale = DraftMock.auction(s, key, OUR BID LIMIT);   // 0 or null: pass
//     s = DraftMock.record(s, sale);
//   }
//
// It never decides our bid or our nomination. A state is never changed in
// place, so keeping the old one is an undo. The same seed, bids and nominations
// give the same draft. A state is also a DraftEngine state (boardRow,
// pushFloors, ...).
//
// Rivals: each rival's limit for a player = room price now (his own
// market/platform blend, inflated live) x seeded noise (lognormal, sigma 0.2)
// x need (1 starting slot, 0.6 bench only) x his taste for the position,
// capped at his max bid and at what he lets himself spend with a reserve kept
// per other open slot.
// Sale: the highest limit wins at the runner-up's limit + the minimum bid
// (English auction); ties break by seed.
//
// Live inflation, always: the rivals were fitted to real auctions with prices
// that move with the money left. The board holds its opening multipliers
// (state.heldFactors, JEG-2311); nothing here reads them.
(function (root) {
  "use strict";

  // Called as E.fn(...) everywhere, never copied to a local name:
  // tools/draft_inflation_season.mjs swaps engine functions in memory.
  var E = root.DraftEngine;
  if (!E && typeof require === "function") E = require("./draft-engine.js");

  var SKILL = E.FLEX_ELIGIBLE.SUPERFLEX;
  var FLEXES = Object.keys(E.FLEX_ELIGIBLE);

  // ------------------------------------------------------------- constants
  // Rival nomination draw over rank (0 = first in rivalOrder among players the
  // nominator can roster): with probability w, P(i) ~ 2^(-i / short) (the
  // room's next star), else P(i) ~ 2^(-i / long) (sleepers, fades, roster
  // fillers). Fitted by maximum likelihood to the 159 skill-player
  // nominations of the USO 2026 auction (tools/draft_nom_calibrate.mjs,
  // 2026-12-16): log-likelihood -568.0 against -604.6 for one exponential
  // (half-life 11.5). One league, one season.
  var NOM_DRAW = { w: 0.85, short: 5.5, long: 46 };

  // How rivals bid (JEG-1979). A rival's limit is
  //   need x (room price x lognormal(sigma) x tendency + normal(dollarSd)),
  // raised to what he set aside for one slot if he likes the player (like),
  // and capped by his max bid and by rivalCap(his reserve).
  //   sigma     relative spread of opinion, the same at every price
  //   dollarSd  whole-dollar spread on top; 0, see below
  //   reserve   dollars a rival keeps back for each other open slot, on average
  //   varied    each rival draws his own reserve per draft (exponential with
  //             that mean: many keep little, a few keep a lot); false = all equal
  //   like      chance that a rival likes a given player and will pay up to one
  //             slot's reserve for him, whatever the published price
  // The cheap end was a cash problem, not a noise problem: with no reserve half
  // the rivals are down to a $1-2 max bid when most $1-5 players come up, and
  // no noise can lift a bid past that. reserve 4 is fitted to the unpriced,
  // $1-5 and $5-15 bands of the USO 2026 auction (109 sales) by
  // tools/draft_noise_calibrate.mjs, 2026-12-23; 3.75 fits about as well. With
  // the reserve in place a dollarSd of 1.5 fits no better, so it stays 0.
  // VARIED_RIVAL_BIDS (JEG-2111, 2026-12-26): with one equal reserve the top
  // rivals still held $13-16 bids after 135 sales (USO $2-4) and players with no
  // price anywhere sold for $1. Varying the reserve fixes the first, like the
  // second. Closer to both real auctions, and the default since 2026-12-26
  // (Jeremy): see docs/draft-tool/engine.md, "Reserves that vary by rival".
  var OLD_RIVAL_BIDS = { sigma: 0.2, dollarSd: 0, reserve: 0, varied: false, like: 0 }; // before JEG-1979
  var EVEN_RIVAL_BIDS = Object.assign({}, OLD_RIVAL_BIDS, { reserve: 4 });
  var VARIED_RIVAL_BIDS = Object.assign({}, EVEN_RIVAL_BIDS, { varied: true, like: 0.3 });
  var RIVAL_BID_MODELS = { old: OLD_RIVAL_BIDS, calibrated: EVEN_RIVAL_BIDS, varied: VARIED_RIVAL_BIDS };
  var DEFAULT_RIVALS = "varied";
  // Bots are not the engine's opponent model (review of f662c66): each bot has
  // its own market/platform blend (uniform 0-1; the model assumes 0.5) and its
  // own position tendencies (lognormal, sigma 0.1), drawn per draft.
  var TENDENCY_SIGMA = 0.1;

  // ---------------------------------------------------------- seeded draws
  // Deterministic per-(draft, team, player) random numbers: the same rival
  // noise whatever we bid.
  function hash32(str) {
    var h = 2166136261 >>> 0;
    for (var i = 0; i < str.length; i += 1) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    return h >>> 0;
  }
  function mulberry32(a) {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    var t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  // One number in [0, 1) for a list of names, e.g. uniform(seed, draft, team, "blend").
  function uniform() { return mulberry32(hash32(Array.prototype.join.call(arguments, "|"))); }
  function gauss() {
    var parts = Array.prototype.join.call(arguments, "|");
    var u1 = Math.max(1e-12, uniform(parts, "a")), u2 = uniform(parts, "b");
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  }

  // Inverse standard normal (Acklam's rational approximation, |error| < 1.2e-9).
  function invNorm(p) {
    var a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
    var b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
    var c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
    var d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
    var lo = 0.02425, q, r;
    if (p < lo) { q = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); }
    if (p > 1 - lo) return -invNorm(1 - p);
    q = p - 0.5; r = q * q;
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  }
  // Expected second-largest of n standard normals (Blom). Rival noise is
  // shifted down by this so the expected runner-up limit equals the room price:
  // rooms pay about market on average (backtest), not market plus the noise.
  function runnerUpShift(n) { return n >= 2 ? invNorm((n - 1 - 0.375) / (n + 0.25)) : 0; }

  // Index drawn from ranked candidates 0..n-1 with weight 2^(-i / halfLife),
  // for a uniform u in [0, 1).
  function rankDraw(n, u, halfLife) {
    if (n <= 0) return -1;
    var q = Math.exp(-Math.LN2 / halfLife);
    var left = u * (1 - Math.pow(q, n)) / (1 - q);
    for (var i = 0; i < n; i += 1) { left -= Math.pow(q, i); if (left < 0) return i; }
    return n - 1;
  }

  // The order rivals see: market dollars, then platform dollars, then FP ECR
  // rank. Both dollar curves stop near the 120th player, so without the ECR
  // rank the cheap end would be ordered by key, i.e. at random.
  function rivalOrder(keys, prices) {
    var market = prices.market || {}, platform = prices.platform || {}, ecr = prices.ecrRank || {};
    var m = function (k) { return market[k] || 0; }, p = function (k) { return platform[k] || 0; };
    var r = function (k) { return ecr[k] != null ? ecr[k] : Infinity; };
    return keys.slice().sort(function (a, b) {
      return m(b) - m(a) || p(b) - p(a) || r(a) - r(b) || (a < b ? -1 : a > b ? 1 : 0);
    });
  }

  // The most a rival lets himself bid: he keeps `reserve` dollars for each other
  // open slot. Once he is short of that he spreads what is left evenly over his
  // open slots. reserve 0 leaves only the league's max bid.
  // Whole dollars only, so a fractional reserve (a calibration candidate) can't
  // put cents into bids and budgets.
  function rivalCap(budgetLeft, open, reserve) {
    if (!reserve) return Infinity;
    return Math.max(Math.floor(budgetLeft - reserve * (open - 1)), Math.floor(budgetLeft / open));
  }

  // One rival's reserve for a draft, from a uniform u in [0, 1).
  function rivalReserve(u, model) {
    return model.varied ? -model.reserve * Math.log(1 - u) : model.reserve;
  }

  // ------------------------------------------------------------ the rosters
  // The open slot a player at pos uses up, or null. team.starts (leagues with
  // RB/WR or WR/TE slots) says he starts once a WR moves over: that takes the
  // WR's new slot.
  function planSlot(team, pos) {
    var open = team.open;
    if (open[pos] > 0) return pos;
    return FLEXES.find(function (s) { return open[s] > 0 && E.FLEX_ELIGIBLE[s].indexOf(pos) !== -1; }) ||
      (team.starts && team.starts[pos] && FLEXES.find(function (s) { return open[s] > 0; })) ||
      (open.BN > 0 ? "BN" : null);
  }
  function openTotal(team) { return Object.keys(team.open).reduce(function (t, s) { return t + team.open[s]; }, 0); }

  // The league the rivals play. K and DST are minimum-bid slots: their dollars
  // come off every budget up front, and nobody bids on them. IR and other
  // slots that aren't drafted are dropped.
  function auctionLeague(league) {
    var shape = E.leagueShape(league), slots = {};
    Object.keys(league.slots).forEach(function (s) {
      if (s === "BN" || E.STARTING_SLOTS.indexOf(s) !== -1) slots[s] = shape.slots[s];
    });
    return { teams: shape.teams, budget: shape.budget - shape.minBidSlotsPerTeam * shape.minBid, minBid: shape.minBid, slots: slots };
  }

  // One more player for a team; roster: its players, him included. With RB/WR
  // or WR/TE slots the whole lineup is set again, best of our prices first.
  function seatPlayer(state, team, roster, price) {
    var key = roster[roster.length - 1], slots = state.league.slots;
    var next = Object.assign({}, team, { budgetLeft: team.budgetLeft - price, open: Object.assign({}, team.open) });
    if (!E.hasNarrowFlex(slots)) { next.open[planSlot(team, state.pos[key])] -= 1; return next; }
    var ours = state.prices.ours || {};
    var has = roster.slice().sort(function (a, b) { return (ours[b] || 0) - (ours[a] || 0); }).map(function (k) { return state.pos[k]; })
      .filter(function (pos) { return SKILL.indexOf(pos) !== -1; }); // a kept K or DST has his own slot
    var line = E.fillLineup(slots, has);
    Object.keys(next.open).forEach(function (s) { next.open[s] = slots[s] - line.slots.filter(function (x) { return x === s; }).length; });
    next.open.BN = (next.open.BN || 0) - line.slots.filter(function (x) { return !x; }).length;
    next.starts = line.starts;
    next.starting = has.filter(function (_, i) { return line.slots[i]; });
    return next;
  }

  // Can this team still nominate and buy? Not with a full roster, not once
  // nobody left fits its open slots (a real league fills those from waivers),
  // and not when keepers left it less than the minimum bid per open slot.
  function canBuy(state, id) {
    var t = state.teams[id];
    return openTotal(t) > 0 && E.maxBid(t, state.league) >= state.league.minBid &&
      state.available.some(function (k) { return planSlot(t, state.pos[k]); });
  }

  // The next team to nominate, from seat `from` on; null when the draft is over.
  function nextNominator(state, from) {
    var n = state.teams.length;
    for (var i = 0; i < n; i += 1) if (canBuy(state, (from + i) % n)) return (from + i) % n;
    return null;
  }

  // His key off the board and onto a roster.
  function give(state, key, id, price) {
    var rosters = state.rosters.slice(), teams = state.teams.slice();
    rosters[id] = rosters[id].concat(key);
    teams[id] = seatPlayer(state, teams[id], rosters[id], price);
    return Object.assign({}, state, { teams: teams, rosters: rosters, myRoster: rosters[state.me],
      available: state.available.filter(function (k) { return k !== key; }) });
  }

  // ----------------------------------------------------------- the auction
  // Start a draft.
  //   league     {teams: count, budget, minBid, slots} as the engine takes it
  //   prices     {ours, market, platform, source, ecrRank}: pre-draft league
  //              dollars; ecrRank (optional) orders players nobody prices
  //   pos        {player key: position}
  //   available  keys that can be drafted (default: all of pos)
  //   me         our team's index
  //   seed, draft  what every random number comes from (draft: default 0)
  //   keepers    [{key, team, price}], team an index
  //   budgets    dollars per team, when they differ (default: league.budget)
  //   first      index of the first nominator (default: drawn from the seed)
  //   rivalBids  one of RIVAL_BID_MODELS (default: varied)
  // -> {league, me, teams: [{id, budgetLeft, open}], available, pos, prices,
  //     rosters, myRoster, sales, nominator, rivals}. league and budgets are
  //     auctionLeague's: without the K and DST slots and their dollars.
  function start(o) {
    var full = E.leagueShape(o.league), league = auctionLeague(o.league), n = league.teams, draft = o.draft == null ? 0 : o.draft;
    var isTeam = function (id) { return Number.isInteger(id) && id >= 0 && id < n; };
    if (!(n >= 2)) throw new Error("a mock draft needs at least 2 teams");
    if (!isTeam(o.me)) throw new Error("me must be a team index");
    if (o.seed == null) throw new Error("a mock draft needs a seed");
    if (o.first != null && !isTeam(o.first)) throw new Error("first must be a team index");
    if (o.budgets && o.budgets.length !== n) throw new Error("budgets must have one entry per team");
    var model = o.rivalBids || RIVAL_BID_MODELS[DEFAULT_RIVALS];
    var teams = [], rosters = [], reserves = [], fixed = [];
    for (var id = 0; id < n; id += 1) {
      var t = { id: id, budgetLeft: league.budget + (o.budgets ? o.budgets[id] - full.budget : 0), open: Object.assign({}, league.slots) };
      if (E.hasNarrowFlex(league.slots)) t.starts = E.fillLineup(league.slots, []).starts;
      teams.push(t); rosters.push([]); fixed.push({ K: full.slots.K, DST: full.slots.DST });
      reserves.push(rivalReserve(uniform(o.seed, draft, id, "reserve"), model));
    }
    var state = { league: league, me: o.me, teams: teams, rosters: rosters, myRoster: rosters[o.me], pos: o.pos, prices: o.prices,
      available: (o.available || Object.keys(o.pos)).filter(function (k) { return SKILL.indexOf(o.pos[k]) !== -1; }),
      sales: [], nominator: null, rivals: { seed: o.seed, draft: draft, bids: model, reserves: reserves } };
    var kept = {};
    (o.keepers || []).forEach(function (k) {
      var pos = o.pos[k.key], left = fixed[k.team];
      if (!isTeam(k.team)) throw new Error("keeper " + k.key + ": team must be a team index");
      if (kept[k.key]) throw new Error("keeper " + k.key + " is kept twice");
      if (!(k.price >= 0)) throw new Error("keeper " + k.key + " needs a price");
      kept[k.key] = true;
      if (left[pos] > 0) {
        // A kept K or DST: his slot's minimum bid is already off the budget.
        left[pos] -= 1;
        state.rosters[k.team].push(k.key);
        state.teams[k.team].budgetLeft -= k.price - league.minBid;
        return;
      }
      if (SKILL.indexOf(pos) === -1 || !planSlot(state.teams[k.team], pos)) throw new Error("keeper " + k.key + " does not fit team " + k.team);
      state = give(state, k.key, k.team, k.price);
    });
    state.nominator = nextNominator(state, o.first != null ? o.first : Math.floor(uniform(o.seed, draft, "first") * n));
    return state;
  }

  // Which sale is up: 1 for the first.
  function turn(state) { return state.sales.length + 1; }

  // Live inflation of the two prices rivals bid on. Never state.heldFactors.
  function liveFactors(state) {
    return { market: E.inflation(state, state.prices.market || {}), platform: E.inflation(state, state.prices.platform || {}) };
  }

  // Who a rival in this seat would nominate now: a draw by rank among the
  // players he can roster (NOM_DRAW).
  function nominationDraw(state, id) {
    var r = state.rivals, team = state.teams[id], at = turn(state);
    var can = rivalOrder(state.available.filter(function (k) { return planSlot(team, state.pos[k]); }), state.prices);
    var h = uniform(r.seed, r.draft, at, "nom-mix") < NOM_DRAW.w ? NOM_DRAW.short : NOM_DRAW.long;
    return can[rankDraw(can.length, uniform(r.seed, r.draft, at, "nom"), h)];
  }

  // The nominating rival's player. Ours is the caller's to choose.
  function rivalNomination(state) {
    if (state.nominator == null) throw new Error("the draft is over");
    if (state.nominator === state.me) throw new Error("it is our nomination: the caller picks the player");
    return nominationDraw(state, state.nominator);
  }

  // Can this team bid on him at all?
  function canBid(state, id, key) {
    var t = state.teams[id];
    return openTotal(t) > 0 && !!planSlot(t, state.pos[key]) && E.maxBid(t, state.league) >= state.league.minBid;
  }

  // Every rival's limit for the nominated player: [{id, limit}], in seat order,
  // only rivals who can bid. 0 = not interested. The nominator is in for at
  // least the minimum bid. live: liveFactors(state), if the caller has it.
  function rivalLimits(state, key, live) {
    var r = state.rivals, model = r.bids, pos = state.pos[key], minBid = state.league.minBid, prices = state.prices;
    var f = live || liveFactors(state);
    var mk = E.inflatedPrice((prices.market || {})[key], f.market.factor, minBid);
    var pl = E.inflatedPrice((prices.platform || {})[key], f.platform.factor, minBid);
    var able = state.teams.filter(function (t) { return t.id !== state.me && canBid(state, t.id, key); });
    var shift = runnerUpShift(able.length);
    return able.map(function (t) {
      var open = openTotal(t), reserve = r.reserves[t.id], need = E.needFactor(t, pos);
      var noise = Math.exp(model.sigma * (gauss(r.seed, r.draft, t.id, key) - shift));
      var blend = uniform(r.seed, r.draft, t.id, "blend");
      var tend = Math.exp(TENDENCY_SIGMA * gauss(r.seed, r.draft, t.id, pos, "tend"));
      var room = mk != null && pl != null ? mk * (1 - blend) + pl * blend : mk != null ? mk : pl != null ? pl : minBid;
      // Math.round (vs floor) spreads bids on cheap players across a 2-unit
      // range instead of collapsing them to a single integer.
      var dollars = model.dollarSd ? model.dollarSd * gauss(r.seed, r.draft, t.id, key, "dollar") : 0;
      var likes = model.like > 0 && uniform(r.seed, r.draft, t.id, key, "like") < model.like;
      var wants = likes ? Math.floor(Math.min(reserve, t.budgetLeft / open)) : 0;
      var limit = Math.min(E.maxBid(t, state.league), rivalCap(t.budgetLeft, open, reserve),
        Math.max(wants, Math.round(room * noise * need * tend + dollars * need)));
      if (t.id === state.nominator) limit = Math.max(limit, minBid);
      return { id: t.id, limit: Math.max(0, limit) };
    });
  }

  // Our bid, checked. Under the minimum bid is a pass.
  function ourLimit(state, key, bid) {
    if (bid == null) return 0;
    if (typeof bid !== "number" || !isFinite(bid) || bid < 0) throw new Error("our bid must be dollars, 0 or more");
    if (bid < state.league.minBid) return 0;
    if (!canBid(state, state.me, key)) throw new Error("we can't roster " + key);
    var most = E.maxBid(state.teams[state.me], state.league);
    if (bid > most) throw new Error("our bid of $" + bid + " is over our max bid of $" + most);
    if (bid !== Math.floor(bid) && bid !== most) throw new Error("our bid must be whole dollars");
    return bid;
  }

  // Sell the nominated player. bid: the most we will pay (0 or null: pass).
  // When nobody bids, the nominator takes him at the minimum: us too, if we
  // nominated him and passed.
  // -> {key, nominator, winner, price, bids: [{id, limit}] in the running,
  //     highest first}. Changes nothing: pass it to record().
  function auction(state, key, bid, live) {
    var r = state.rivals, minBid = state.league.minBid, at = turn(state);
    if (state.nominator == null) throw new Error("the draft is over");
    if (state.available.indexOf(key) === -1) throw new Error("player " + key + " is not available");
    if (!canBid(state, state.nominator, key)) throw new Error("team " + state.nominator + " can't nominate " + key + ": no open slot for him");
    var bids = rivalLimits(state, key, live).concat({ id: state.me, limit: ourLimit(state, key, bid) })
      .filter(function (b) { return b.limit >= minBid; });
    if (!bids.length) bids.push({ id: state.nominator, limit: minBid });
    var tie = function (b) { return uniform(r.seed, r.draft, at, b.id); };
    bids.sort(function (a, b) { return b.limit - a.limit || tie(a) - tie(b); });
    return { key: key, nominator: state.nominator, winner: bids[0].id, price: priceOf(bids, minBid), bids: bids };
  }

  // What the top bidder pays: one minimum bid over the runner-up, never past
  // his own limit.
  function priceOf(bids, minBid) {
    return Math.max(minBid, Math.min(bids[0].limit, (bids.length > 1 ? bids[1].limit : 0) + minBid));
  }

  // The state after a sale: {key, winner, price}. The next nominator is up.
  function record(state, sale) {
    var t = state.teams[sale.winner];
    if (state.nominator == null) throw new Error("the draft is over");
    if (state.available.indexOf(sale.key) === -1) throw new Error("player " + sale.key + " is not available");
    if (!t || !canBid(state, t.id, sale.key)) throw new Error("team " + sale.winner + " can't roster " + sale.key);
    if (!(sale.price >= state.league.minBid && sale.price <= E.maxBid(t, state.league))) throw new Error("team " + t.id + " can't pay $" + sale.price);
    var next = give(state, sale.key, t.id, sale.price);
    next.sales = state.sales.concat({ key: sale.key, team: t.id, price: sale.price });
    next.nominator = nextNominator(next, state.nominator + 1);
    return next;
  }

  var DraftMock = {
    NOM_DRAW: NOM_DRAW,
    OLD_RIVAL_BIDS: OLD_RIVAL_BIDS,
    EVEN_RIVAL_BIDS: EVEN_RIVAL_BIDS,
    VARIED_RIVAL_BIDS: VARIED_RIVAL_BIDS,
    RIVAL_BID_MODELS: RIVAL_BID_MODELS,
    DEFAULT_RIVALS: DEFAULT_RIVALS,
    TENDENCY_SIGMA: TENDENCY_SIGMA,
    uniform: uniform,
    gauss: gauss,
    rankDraw: rankDraw,
    rivalOrder: rivalOrder,
    rivalCap: rivalCap,
    rivalReserve: rivalReserve,
    planSlot: planSlot,
    openTotal: openTotal,
    start: start,
    liveFactors: liveFactors,
    nominationDraw: nominationDraw,
    rivalNomination: rivalNomination,
    canBid: canBid,
    rivalLimits: rivalLimits,
    auction: auction,
    priceOf: priceOf,
    record: record
  };
  root.DraftMock = DraftMock;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftMock;
})(typeof globalThis !== "undefined" ? globalThis : this);
