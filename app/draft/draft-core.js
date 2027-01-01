// DDF draft tool core, Phase 1 (JEG-1667). Pure functions between the data
// bundle (draft-data.js), the price engine (draft-engine.js, not edited
// here) and the page (draft-app.js). No DOM, no network. Runs in the
// browser (window.DraftCore) and under Node.
//
// What it does:
//   1. buildModel: bundle + league + overrides -> ours, market and platform
//      prices through the engine, exactly as tools/draft_backtest.mjs shapes
//      them, plus tiers by position.
//   2. derive / board: draft state (league, picks) -> each team's money and
//      open slots -> the engine's board (walk-away, buy limit, push floor B,
//      max bids, inflation).
//   3. tierCliffs, rosterSummary: what is left in each tier; my open
//      starters, bye collisions, starter value against roster value.
//   4. Link codec: any state <-> "#s=<token>+<check>" (LINK-FORMAT.md
//      wrapper and check; format version 2 = a draft-tool state).
//
// state = {v: 1, league, me: team index, picks: [[playerKey, teamIndex,
//   price, ?mark]] (see makePick), overrides: {playerKey: DDF Value}, pie: "per_team" (the unit the
//   overrides are in, JEG-1745), ourFactor: "personal"|"room",
//   tend (only when past auctions are loaded, JEG-1838): [{label, budget,
//   QB, RB, WR, TE: [prices]}] (draft-tendencies.js),
//   snake (only in a snake draft, JEG-1959): {draftType: "snake", draftOrder:
//   [team index per round-1 slot], thirdRoundReversal}; picks then run in
//   draft order with price 0, and a keeper holds his round there instead
//   (snakeSeats, JEG-2296)}
// league = {platform, leagueId, name, teams: [{name, budget}], budget, minBid,
//   slots: {QB,RB,WR,TE,FLEX,SUPERFLEX,K,DST,BN, and RBWR,WRTE,IR when it has them},
//   scoring: {per-stat points, and EXTRA_SCORING when set},
//   scoringLabel, notes}
(function (root) {
  "use strict";

  var E = root.DraftEngine;
  if (!E && typeof require === "function") E = require("./draft-engine.js");

  var SKILL = ["QB", "RB", "WR", "TE"];
  // Every spot that is drafted. RBWR and WRTE (JEG-2305) are kept in a league only
  // when it has them, so league.slots[k] can be missing; IR is kept the same way
  // and is never in this list, because nobody drafts for it.
  var STARTER_SLOTS = E.STARTING_SLOTS.concat(["K", "DST"]);
  var SLOT_KEYS = STARTER_SLOTS.concat(["BN"]);
  var EXTRA_SLOTS = { RBWR: 1, WRTE: 1, IR: 1 };
  var SCORING_KEYS = ["pass_yds", "pass_tds", "ints", "rush_yds", "rush_tds", "rec", "rec_yds", "rec_tds", "fum_lost"];
  // TE premium (extra points per TE reception) is kept only when it is not 0,
  // so a league without one keeps the exact shape (and link) it had before.
  var TE_PREMIUM_KEY = E.TE_PREMIUM_KEY;
  // Kept the same way (JEG-2305). Points per carry is priced. The rest are saved
  // and shown but change no number: first downs, a 300-yard passing game, a
  // 100-yard rushing or receiving game, and any 2-point play. No source we load
  // projects them.
  var NOT_IN_VALUES = ["pass_fd", "rush_fd", "rec_fd", "pass_300", "rush_100", "rec_100", "two_pt"];
  var EXTRA_SCORING = [E.CARRY_KEY].concat(NOT_IN_VALUES);
  function extraLimit(k) { return k === E.CARRY_KEY ? 10 : 100; } // more than this either way is a typing slip
  // A tier is a price band: it holds every player at the position priced
  // within the larger of $3 and 20% of the tier's best player.
  var TIER_GAP_DOLLARS = 3, TIER_GAP_SHARE = 0.2;

  // ----------------------------------------------------------------- league
  function defaultLeague() {
    var teams = [];
    for (var i = 1; i <= 12; i += 1) teams.push({ name: "Team " + i, budget: 200 });
    return { platform: "manual", leagueId: null, name: "My league", teams: teams, budget: 200, minBid: 1,
      slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 6 },
      scoring: Object.assign({}, E.SCORING_PRESETS.half), scoringLabel: "Half PPR", notes: [] };
  }

  function int(x, lo, hi, dflt) {
    var v = Math.floor(Number(x));
    return isFinite(v) && v >= lo && v <= hi ? v : dflt;
  }

  // One canonical shape, so a state survives a link round trip unchanged.
  function normalizeLeague(l) {
    var d = defaultLeague();
    l = l || {};
    var budget = int(l.budget, 1, 100000, d.budget);
    var teams = (Array.isArray(l.teams) && l.teams.length >= 2 && l.teams.length <= 32 ? l.teams : d.teams).map(function (t, i) {
      var out = { name: String((t && t.name) || "Team " + (i + 1)).slice(0, 40), budget: int(t && t.budget, 0, 100000, budget) };
      // Kept only when there is one, so a league without managers is what it was. Never an email.
      var manager = String((t && t.manager) || "").replace(/\S+@\S+\.\S+/g, "").replace(/\s+/g, " ").trim().slice(0, 40);
      if (manager) out.manager = manager;
      return out;
    });
    var slots = {};
    SLOT_KEYS.concat(["IR"]).forEach(function (k) {
      var n = int(l.slots && l.slots[k], 0, 30, l.slots ? 0 : d.slots[k] || 0);
      if (n || !EXTRA_SLOTS[k]) slots[k] = n;
    });
    var scoring = {};
    SCORING_KEYS.forEach(function (k) {
      var v = Number(l.scoring && l.scoring[k]);
      scoring[k] = l.scoring && isFinite(v) ? v : d.scoring[k];
    });
    var tePremium = Number(l.scoring && l.scoring[TE_PREMIUM_KEY]);
    if (isFinite(tePremium) && tePremium !== 0 && Math.abs(tePremium) <= 10) scoring[TE_PREMIUM_KEY] = tePremium;
    EXTRA_SCORING.forEach(function (k) {
      var v = Number(l.scoring && l.scoring[k]);
      if (isFinite(v) && v !== 0 && Math.abs(v) <= extraLimit(k)) scoring[k] = v;
    });
    var p = {};
    ["name", "teams", "budget", "minBid"].concat(SLOT_KEYS.concat(["IR"]).map(function (k) { return "slot." + k; }),
      SCORING_KEYS.concat([TE_PREMIUM_KEY], EXTRA_SCORING).map(function (k) { return "scoring." + k; })).forEach(function (k) {
      var source = l.provenance && l.provenance[k];
      if (["imported", "assumed", "default", "edited"].indexOf(source) >= 0) p[k] = source;
    });
    var result = { platform: String(l.platform || d.platform), leagueId: l.leagueId == null ? null : String(l.leagueId),
      name: String(l.name || d.name).slice(0, 60), teams: teams, budget: budget, minBid: int(l.minBid, 1, 100, 1),
      slots: slots, scoring: scoring, scoringLabel: String(l.scoringLabel || scoringLabel(scoring)),
      notes: capNotes((Array.isArray(l.notes) ? l.notes : []).map(String)) };
    if (Object.keys(p).length) result.provenance = p;
    if (TEAMS_AS[l.teamsAs]) result.teamsAs = l.teamsAs; // the team name alone is the default, and is not kept
    return result;
  }

  // How every screen shows a team (JEG-2305): tm "Team \u2013 Manager", mt the other
  // way round, m the manager, else the team name. A team with no manager shows its
  // name. Where one name alone would be the same for two teams, both names show.
  var TEAMS_AS = { tm: 1, mt: 1, m: 1 };
  function teamLabel(league, i) {
    var t = league.teams[i], as = league.teamsAs;
    if (!t.manager || same(t.manager, t.name)) return t.name;
    var one = function (x) { return as === "m" && x.manager ? x.manager : x.name; };
    if (as !== "tm" && as !== "mt" && !league.teams.some(function (x, j) { return j !== i && same(one(x), one(t)); })) return one(t);
    return as === "m" || as === "mt" ? t.manager + " \u2013 " + t.name : t.name + " \u2013 " + t.manager;
  }
  function same(a, b) { return String(a).trim().toLowerCase() === String(b).trim().toLowerCase(); }

  // At most 20 notes; past that, 19 and a count of the rest, so none drop without a word.
  function capNotes(notes) {
    return notes.length <= 20 ? notes : notes.slice(0, 19).concat(["and " + (notes.length - 19) + " more not shown"]);
  }

  function scoringLabel(scoring) {
    var rec = Number(scoring && scoring.rec) || 0;
    return rec >= 0.75 ? "PPR" : rec >= 0.25 ? "Half PPR" : "Standard";
  }

  // The league the engine prices: its budget is the room's mean budget, so
  // prices add up to the money actually in the room when budgets differ.
  function engineLeague(league) {
    var total = league.teams.reduce(function (t, x) { return t + x.budget; }, 0);
    return { teams: league.teams.length, budget: total / league.teams.length, minBid: league.minBid,
      scoring: league.scoring, slots: league.slots };
  }

  // Published formats closest to the league's scoring (as the backtest does:
  // ESPN publishes Standard and PPR only).
  function ecrFormat(league) {
    var rec = Number(league.scoring.rec) || 0;
    return rec >= 0.75 ? "PPR" : rec >= 0.25 ? "HALF" : "STD";
  }
  function espnFormat(league) { return (Number(league.scoring.rec) || 0) >= 0.25 ? "PPR" : "STD"; }

  // ------------------------------------------------------------------ model
  // -> {league (engine shape), players: {key: bundle row}, pos, prices: {ours,
  //    market, platform, source}, values (DDF Value), tiers: {key: n}, order:
  //    [keys by our price], counts, vegasUsed, formats}
  function buildModel(bundle, league, overrides, lineupConfig) {
    var el = engineLeague(league);
    var players = {}, pos = {}, enginePlayers = {}, proj = {}, vegas = {}, ecr = {}, platformRaw = {}, curve = [];
    var fmt = ecrFormat(league), efmt = espnFormat(league);
    bundle.players.forEach(function (p) {
      players[p.key] = p; pos[p.key] = p.pos;
      if (SKILL.indexOf(p.pos) === -1) return;
      enginePlayers[p.key] = { pos: p.pos, name: p.name };
      if (p.proj) proj[p.key] = p.proj;
      if (p.vegas) { var s = E.vegasStatLine(p.vegas, p.proj); if (s) vegas[p.key] = s; }
      if (p.ecr[fmt] && p.ecr[fmt].rank != null) ecr[p.key] = p.ecr[fmt].rank;
      var d = p.espn[efmt];
      if (d != null) { platformRaw[p.key] = d; if (d > 0) curve.push(d); }
    });
    var marketRaw = E.rankImpliedDollars(ecr, curve);
    var build = E.ddfDraftValues({ league: el, players: enginePlayers, projections: { fp: proj }, vegas: vegas,
      markets: { fp_ecr: marketRaw }, lineupConfig: lineupConfig, overrides: overrides || {} });
    var market = E.roomPrices(marketRaw, el), platform = E.roomPrices(platformRaw, el);
    var prices = E.boardPrices(build, el, market.dollars, platform.dollars);
    if (market.published) prices.published = { market: market.published, platform: platform.published };
    var order = Object.keys(players).sort(function (a, b) {
      var d = (prices.ours[b] || 0) - (prices.ours[a] || 0);
      if (d) return d;
      var m = (prices.market[b] || 0) - (prices.market[a] || 0);
      return m || (a < b ? -1 : a > b ? 1 : 0);
    });
    var model = { league: el, players: players, pos: pos, prices: prices, values: build.values, tiers: tiersOf(prices.ours, pos),
      order: order, counts: build.counts, vegasUsed: build.vegasUsed, formats: { ecr: fmt, espn: efmt } };
    if (build.tePremiumMissed) model.tePremiumMissed = build.tePremiumMissed;
    if (build.carryMissed) {
      model.carryMissed = build.carryMissed;
      // Positions with no projected carries at all: tight ends, or every one when
      // the projections came without the column.
      model.noCarries = SKILL.filter(function (ps) {
        return !Object.keys(proj).some(function (k) { return pos[k] === ps && proj[k] && typeof proj[k][E.CARRY_KEY] === "number"; });
      });
    }
    return model;
  }

  // Tier per priced player, by position, from our prices.
  function tiersOf(ours, pos) {
    var out = {};
    SKILL.forEach(function (ps) {
      var keys = Object.keys(ours).filter(function (k) { return pos[k] === ps; })
        .sort(function (a, b) { return ours[b] - ours[a] || (a < b ? -1 : 1); });
      var tier = 1, best = keys.length ? ours[keys[0]] : 0;
      keys.forEach(function (k) {
        if (best - ours[k] >= Math.max(TIER_GAP_DOLLARS, TIER_GAP_SHARE * best)) { tier += 1; best = ours[k]; }
        out[k] = tier;
      });
    });
    return out;
  }

  // ------------------------------------------------------------ sale check
  // Does a player's position fit in a roster slot?
  function posInSlot(pos, slot) {
    if (slot === pos) return true;
    if (E.FLEX_ELIGIBLE[slot]) return E.FLEX_ELIGIBLE[slot].indexOf(pos) !== -1;
    return slot === "BN";
  }

  // Has this team (from derive) a spot for a player at pos? With RB/WR or WR/TE
  // slots it also says yes when moving a WR it already has makes one.
  function hasSpot(team, pos) {
    return !!(team.starts && team.starts[pos]) || SLOT_KEYS.some(function (k) { return team.open[k] > 0 && posInSlot(pos, k); });
  }

  // Can the buyer at sale.teamIndex buy sale.pos for sale.price?
  // derived: from derive(); maxBids: from board().maxBids; minBid: league.minBid
  // -> {ok: true} or {ok: false, reason: string}
  function checkSale(derived, maxBids, sale, minBid) {
    var team = derived && derived.teams && derived.teams[sale.teamIndex];
    if (!team) return { ok: false, reason: "Unknown buyer." };
    var mb = (maxBids && maxBids[sale.teamIndex] != null)
      ? Math.max(0, maxBids[sale.teamIndex]) : 0;
    if (sale.price > mb) {
      return { ok: false, reason: "Over " + team.name + "’s max bid of $" + mb + "." };
    }
    if (hasSpot(team, sale.pos)) return { ok: true };
    return { ok: false, reason: team.name + " has no open slot for a " + sale.pos + "." };
  }

  // ------------------------------------------------------------------ state
  // DDF Value's total is $200 per team (JEG-1745). States saved before that
  // carry no `pie` and hold overrides in the old unit, 28 per starting slot, so
  // they are scaled once on load; otherwise the overridden players would move
  // against everyone else.
  var PIE_UNIT = "per_team";
  function overrideScale(s, league) {
    if (s && s.pie === PIE_UNIT) return 1;
    var starters = SKILL.concat(["FLEX", "SUPERFLEX"]).reduce(function (n, k) { return n + (league.slots[k] || 0); }, 0);
    return starters > 0 ? 200 / (28 * starters) : 1;
  }

  function newState(league) {
    return { v: 1, league: normalizeLeague(league), me: 0, picks: [], overrides: {}, pie: PIE_UNIT, ourFactor: "personal",
      analystRanksPaste: "", manualTargets: {}, manualFades: {} };
  }

  // Round-1 order: team indices, each team once. Anything else becomes the
  // order of the team list.
  function normalizeDraftOrder(order, nTeams) {
    var list = [], seen = {};
    for (var i = 0; i < nTeams; i += 1) list.push(i);
    var ok = Array.isArray(order) && order.length === nTeams && order.every(function (t) {
      if (list.indexOf(t) === -1 || seen[t]) return false;
      return (seen[t] = true);
    });
    return ok ? order.slice() : list;
  }

  // A pick is [playerKey, teamIndex, price], plus a mark when it has one:
  // true = saved over the team's limit (as in every link so far), 2 = keeper,
  // 3 = both. An older page reads 2 and 3 as a plain sale. In a snake draft a
  // keeper's third entry is the round he costs, never money.
  function isOverride(p) { return p[3] === true || p[3] === 1 || p[3] === 3; }
  function isKeeper(p) { return p[3] === 2 || p[3] === 3; }
  function makePick(key, team, price, override, keeper) {
    var pick = [key, team, price];
    if (override || keeper) pick.push(!keeper ? true : override ? 3 : 2);
    return pick;
  }

  function normalizeState(s) {
    var league = normalizeLeague(s && s.league), snake = !!(s && s.snake && s.snake.draftType === "snake");
    var seen = Object.create(null), picks = [];
    ((s && s.picks) || []).forEach(function (p) {
      if (!Array.isArray(p) || p.length < 3) return;
      var key = String(p[0]), team = int(p[1], 0, league.teams.length - 1, -1), price = int(p[2], 0, 100000, -1);
      if (team < 0 || price < 0 || seen[key]) return;
      // A snake keeper without a round is an ordinary pick.
      seen[key] = 1; picks.push(makePick(key, team, price, isOverride(p), isKeeper(p) && !(snake && !price)));
    });
    var overrides = {}, scale = overrideScale(s, league);
    Object.keys((s && s.overrides) || {}).sort().forEach(function (k) {
      var v = Number(s.overrides[k]);
      if (isFinite(v) && v >= 0 && v <= 200) overrides[k] = Math.min(200, Math.round(v * scale * 10) / 10);
    });
    // Normalize manual targets/fades: keys must be non-empty strings.
    function normKeySet(src) {
      var out = {};
      Object.keys(src || {}).forEach(function (k) { if (k) out[k] = 1; });
      return out;
    }
    var out = { v: 1, league: league, me: int(s && s.me, 0, league.teams.length - 1, 0), picks: picks,
      overrides: overrides, pie: PIE_UNIT, ourFactor: s && s.ourFactor === "room" ? "room" : "personal",
      analystRanksPaste: String((s && s.analystRanksPaste) || ""),
      manualTargets: normKeySet(s && s.manualTargets),
      manualFades: normKeySet(s && s.manualFades) };
    // Past auctions (JEG-1838): kept only when there are some, so a state
    // without them is exactly what it was before.
    if (s && Array.isArray(s.tend) && s.tend.length) {
      var T = root.DraftTendencies;
      if (!T && typeof require === "function") T = require("./draft-tendencies.js");
      var tend = T ? T.normalizeDrafts(s.tend) : [];
      if (tend.length) out.tend = tend;
    }
    // Snake draft (JEG-1959): kept only when draftType is "snake", so an
    // auction state is exactly what it was before. The field survives a link
    // round trip whether the snake flag is on or off (the flag gates the
    // board display, not the state). Picks still use [key, team, price]
    // shape with price 0; the team is set by pick order, not by the user.
    if (snake) {
      out.snake = { draftType: "snake", draftOrder: normalizeDraftOrder(s.snake.draftOrder, league.teams.length),
        thirdRoundReversal: !!s.snake.thirdRoundReversal };
    }
    return out;
  }

  function rosterSpots(league) { return SLOT_KEYS.reduce(function (t, k) { return t + (league.slots[k] || 0); }, 0); }

  // Snake: which pick of the draft each player holds (JEG-2296). A keeper holds
  // his team's pick in his round; the other picks fill what is left, in order.
  // draft: another {draftOrder, thirdRoundReversal} to try (default: the state's).
  // -> {order: [team per pick], open: [pick numbers nobody was kept with],
  //    at: {pick number: pick}, no: {player key: pick number}, live: [picks made
  //    here], kept: [keepers], loose: [keepers whose round has no pick for them],
  //    rounds: the league's, openTotal: open picks in those rounds, now: the pick
  //    on the clock, last: the last pick made here (0: none)}
  function snakeSeats(state, draft) {
    var DS = root.DraftSnake;
    if (!DS && typeof require === "function") DS = require("./draft-snake.js");
    var sn = draft || state.snake, n = state.league.teams.length, rounds = rosterSpots(state.league);
    var kept = state.picks.filter(isKeeper), live = state.picks.filter(function (p) { return !isKeeper(p); });
    var r = Math.max(rounds, Math.ceil(live.length / n)), order, at, no, open, loose;
    // Slots can be removed after picks were made: then the order runs on until it holds them all.
    for (;; r += 1) {
      order = DS.pickOrder(n, r, { draftOrder: sn.draftOrder, thirdRoundReversal: sn.thirdRoundReversal });
      at = {}; no = {}; open = []; loose = [];
      kept.forEach(function (p) {
        var seat = p[2] >= 1 && p[2] <= r ? order.indexOf(p[1], (p[2] - 1) * n) + 1 : 0;
        if (!seat || at[seat]) return loose.push(p);
        at[seat] = p; no[p[0]] = seat;
      });
      for (var i = 1; i <= order.length; i += 1) if (!at[i]) open.push(i);
      if (open.length >= live.length) break;
    }
    live.forEach(function (p, j) { at[open[j]] = p; no[p[0]] = open[j]; });
    return { order: order, open: open, at: at, no: no, live: live, kept: kept, loose: loose, rounds: rounds,
      openTotal: open.filter(function (x) { return x <= n * rounds; }).length,
      now: live.length < open.length ? open[live.length] : order.length + 1, last: live.length ? open[live.length - 1] : 0 };
  }

  // Fill a team's slots with the players it owns: the best lineup starts
  // (DraftEngine.fillLineup), each position's own slots taking its best players,
  // and the rest go to the bench. rank(key) orders "best" (our pre-draft price,
  // else the price paid).
  // -> {assigned: [{key, slot, price}], open: {slot: n}, overflow: n, starts:
  //    {pos: true when one more player there would start}}
  function assignSlots(slots, owned, pos, rank) {
    var open = {};
    SLOT_KEYS.forEach(function (k) { open[k] = Math.max(0, Math.floor(Number(slots[k]) || 0)); });
    var sorted = owned.slice().sort(function (a, b) { return rank(b) - rank(a) || (a.key < b.key ? -1 : 1); });
    var line = E.fillLineup(slots, sorted.map(function (o) { return pos[o.key]; }));
    var slotOf = {};
    function take(o, slot) { slotOf[o.key] = slot; open[slot] -= 1; }
    sorted.forEach(function (o, i) {
      if (line.slots[i]) take(o, line.slots[i]);
      else if ((pos[o.key] === "K" || pos[o.key] === "DST") && open[pos[o.key]] > 0) take(o, pos[o.key]);
    });
    sorted.forEach(function (o) { if (!slotOf[o.key] && open.BN > 0) take(o, "BN"); });
    var overflow = 0;
    var assigned = owned.map(function (o) {
      if (!slotOf[o.key]) overflow += 1;
      return { key: o.key, slot: slotOf[o.key] || "OVER", price: o.price };
    });
    return { assigned: assigned, open: open, overflow: overflow, starts: line.starts };
  }

  // -> {teams: [{id, name, budget, spent, budgetLeft, open, roster, overflow,
  //    starts (only in a league with RB/WR or WR/TE slots)}],
  //    available: [keys in board order], sold: {key: [teamIndex, price]}}
  // A snake draft has no money: a keeper's round is not a price.
  function derive(state, model) {
    var sold = {}, owned = state.league.teams.map(function () { return []; });
    state.picks.forEach(function (p) {
      var price = state.snake && isKeeper(p) ? 0 : p[2];
      sold[p[0]] = [p[1], price];
      owned[p[1]].push({ key: p[0], price: price });
    });
    var rank = function (o) { var v = model.prices.ours[o.key]; return isFinite(v) ? v : 0; };
    var narrow = E.hasNarrowFlex(state.league.slots);
    var teams = state.league.teams.map(function (t, i) {
      var a = assignSlots(state.league.slots, owned[i], model.pos, rank);
      var spent = owned[i].reduce(function (s, o) { return s + o.price; }, 0);
      var team = { id: i, name: teamLabel(state.league, i), budget: t.budget, spent: spent, budgetLeft: t.budget - spent,
        open: a.open, roster: a.assigned, overflow: a.overflow };
      if (narrow) team.starts = a.starts;
      return team;
    });
    return { teams: teams, sold: sold, available: model.order.filter(function (k) { return !sold[k]; }) };
  }

  // Where the room's prices open: every keeper taken, nobody sold. A multiplier,
  // or {add: dollars} in rooms of 10 or more (JEG-2353). Held for the whole
  // draft (JEG-2311). One entry is cached, because each
  // recompute and each replayed sale asks for the same one.
  var opened = null;
  function heldFactors(state, model) {
    var keepers = state.picks.filter(isKeeper), p = model.prices;
    var sig = JSON.stringify([state.league, keepers, !!state.snake]);
    if (opened && opened.model === model && opened.prices === p && opened.sig === sig) return opened.held;
    var derived = derive(Object.assign({}, state, { picks: keepers }), model);
    var start = { league: model.league, teams: engineTeams(derived), available: derived.available, pos: model.pos };
    var at = function (id) {
      if (!p[id]) return null;
      return p.published ? { add: E.openingDollars(start, p.published[id]) } : E.inflation(start, p[id]).factor;
    };
    var held = { market: at("market"), platform: at("platform") };
    opened = { model: model, prices: p, sig: sig, held: held };
    return held;
  }

  function engineTeams(derived) {
    return derived.teams.map(function (t) { return Object.assign({ id: t.id, budgetLeft: t.budgetLeft, open: t.open }, t.starts && { starts: t.starts }); });
  }

  function engineState(state, model, derived) {
    return { league: model.league, me: state.me, ourFactor: state.ourFactor, heldFactors: heldFactors(state, model),
      myRoster: state.picks.filter(function (p) { return p[1] === state.me; }).map(function (p) { return p[0]; }),
      teams: engineTeams(derived),
      available: derived.available, pos: model.pos, prices: model.prices };
  }

  // The whole board for a state: one call per sale. -> {derived, board,
  // rows: {key: engine row}, inflation: {personal, room, market, platform,
  // added: {market, platform} opening dollars, or null in a small room}}
  function board(state, model) {
    var derived = derive(state, model);
    var b = E.board(engineState(state, model, derived));
    var rows = {};
    b.rows.forEach(function (r) { rows[r.key] = r; });
    var inf = b.inflation;
    return { derived: derived, board: b, rows: rows,
      inflation: { personal: inf.ours.personalFactor, room: inf.ours.factor,
        market: inf.market ? inf.market.factor : null, platform: inf.platform ? inf.platform.factor : null,
        added: inf.market && inf.market.add != null ? { market: inf.market.add, platform: inf.platform ? inf.platform.add : null } : null,
        moneyLeft: inf.ours.moneyLeft, valueLeft: inf.ours.valueLeft, openSlots: inf.ours.openSlots } };
  }

  // ------------------------------------------------------------ tier cliffs
  // Per position: the best tier still on the board, how many of it are left,
  // and the dollar drop to the best player of the next tier (pre-draft ours).
  function tierCliffs(model, available) {
    var out = [];
    SKILL.forEach(function (ps) {
      var keys = available.filter(function (k) { return model.pos[k] === ps && model.tiers[k] != null; });
      if (!keys.length) { out.push({ pos: ps, tier: null, left: 0, names: [], next: null, drop: null }); return; }
      var top = keys.reduce(function (m, k) { return Math.min(m, model.tiers[k]); }, Infinity);
      var inTier = keys.filter(function (k) { return model.tiers[k] === top; });
      var rest = keys.filter(function (k) { return model.tiers[k] > top; });
      var low = inTier.reduce(function (m, k) { return Math.min(m, model.prices.ours[k]); }, Infinity);
      var next = rest.length ? rest.reduce(function (m, k) { return Math.max(m, model.prices.ours[k]); }, 0) : null;
      out.push({ pos: ps, tier: top, left: inTier.length, keys: inTier,
        nextTier: rest.length ? rest.reduce(function (m, k) { return Math.min(m, model.tiers[k]); }, Infinity) : null,
        next: next, drop: next == null ? null : low - next });
    });
    return out;
  }

  // ---------------------------------------------------------------- roster
  // My roster: every slot (filled or open), open starters, bye weeks shared
  // by two or more starters, and DDF Value and dollars in starters against
  // the whole roster.
  function rosterSummary(state, model, derived) {
    var me = derived.teams[state.me];
    var bySlot = {};
    me.roster.forEach(function (r) { (bySlot[r.slot] = bySlot[r.slot] || []).push(r); });
    var slots = [];
    SLOT_KEYS.concat(["OVER"]).forEach(function (slot) {
      var filled = (bySlot[slot] || []).slice().sort(function (a, b) { return b.price - a.price; });
      filled.forEach(function (r) {
        var p = model.players[r.key] || {};
        slots.push({ slot: slot, key: r.key, name: p.name || r.key, pos: model.pos[r.key], bye: p.bye, price: r.price,
          value: model.values[r.key] == null ? null : model.values[r.key] });
      });
      for (var i = 0; i < (me.open[slot] || 0); i += 1) slots.push({ slot: slot, key: null });
    });
    var starters = slots.filter(function (s) { return s.key && s.slot !== "BN" && s.slot !== "OVER"; });
    var all = slots.filter(function (s) { return s.key; });
    var sum = function (list, f) { return list.reduce(function (t, s) { return t + (s[f] || 0); }, 0); };
    var byWeek = {};
    starters.forEach(function (s) { if (s.bye != null) (byWeek[s.bye] = byWeek[s.bye] || []).push(s.name); });
    var collisions = Object.keys(byWeek).map(Number).sort(function (a, b) { return a - b; })
      .filter(function (w) { return byWeek[w].length >= 2; })
      .map(function (w) { return { week: w, players: byWeek[w] }; });
    var openStarters = STARTER_SLOTS.filter(function (k) { return me.open[k] > 0; })
      .map(function (k) { return { slot: k, count: me.open[k] }; });
    var rosterValue = sum(all, "value"), starterValue = sum(starters, "value");
    return { slots: slots, openStarters: openStarters, byeCollisions: collisions,
      starterValue: starterValue, rosterValue: rosterValue,
      starterShare: rosterValue > 0 ? starterValue / rosterValue : null,
      starterDollars: sum(starters, "price"), rosterDollars: sum(all, "price"),
      spent: me.spent, budgetLeft: me.budgetLeft, overflow: me.overflow };
  }

  // ------------------------------------------------------------ link codec
  // "#s=<token>+<check>" as in LINK-FORMAT.md: token = base64url of the
  // payload, check = 2 base64url characters from CRC-16/CCITT-FALSE over the
  // token. Payload byte 0 = format version 2 in the top 3 bits (the trade
  // site's decoders reject anything but 1, so a draft link fails closed
  // there) and kind 1 (draft state) in the low 5; the rest is deflate-raw of
  // the UTF-8 JSON state.
  var B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  var LINK_HEADER = (2 << 5) | 1;

  function toBase64Url(bytes) {
    var out = "";
    for (var i = 0; i < bytes.length; i += 3) {
      var b0 = bytes[i], b1 = bytes[i + 1], b2 = bytes[i + 2];
      out += B64[b0 >> 2] + B64[((b0 & 3) << 4) | ((b1 || 0) >> 4)];
      if (i + 1 < bytes.length) out += B64[((b1 & 15) << 2) | ((b2 || 0) >> 6)];
      if (i + 2 < bytes.length) out += B64[b2 & 63];
    }
    return out;
  }
  function fromBase64Url(text) {
    if (!/^[A-Za-z0-9_-]*$/.test(text) || text.length % 4 === 1) return null;
    var out = new Uint8Array(Math.floor(text.length * 3 / 4));
    var acc = 0, bits = 0, n = 0;
    for (var i = 0; i < text.length; i += 1) {
      acc = (acc << 6) | B64.indexOf(text[i]); bits += 6;
      if (bits >= 8) { bits -= 8; out[n] = (acc >> bits) & 255; n += 1; acc &= (1 << bits) - 1; }
    }
    return out.subarray(0, n);
  }
  function crc16(text) {
    var crc = 0xFFFF;
    for (var i = 0; i < text.length; i += 1) {
      crc ^= text.charCodeAt(i) << 8;
      for (var b = 0; b < 8; b += 1) crc = crc & 0x8000 ? ((crc << 1) ^ 0x1021) & 0xFFFF : (crc << 1) & 0xFFFF;
    }
    return crc;
  }
  function checkChars(token) {
    var c = crc16(token);
    return B64[(c >> 10) & 63] + B64[(c >> 4) & 63];
  }
  function pipe(bytes, stream) {
    var w = stream.writable.getWriter();
    w.write(bytes); w.close();
    return new root.Response(stream.readable).arrayBuffer().then(function (b) { return new Uint8Array(b); });
  }

  // -> Promise<"token+check">. Rejects Error("unsupported") without
  // CompressionStream (Safari before 16.4).
  function encodeState(state) {
    if (typeof root.CompressionStream !== "function") return Promise.reject(new Error("unsupported"));
    var json = JSON.stringify(normalizeState(state));
    return pipe(new root.TextEncoder().encode(json), new root.CompressionStream("deflate-raw")).then(function (packed) {
      var payload = new Uint8Array(packed.length + 1);
      payload[0] = LINK_HEADER; payload.set(packed, 1);
      var token = toBase64Url(payload);
      return token + "+" + checkChars(token);
    });
  }

  // The "s" value of a fragment ("#s=...&x=1"), or the text itself.
  function fragmentToken(text) {
    var t = String(text || "").trim();
    if (t.indexOf("#") !== -1) t = t.slice(t.lastIndexOf("#") + 1);
    var m = /(?:^|&)s=([^&]*)/.exec(t);
    if (m) return m[1];
    return /^[A-Za-z0-9_-]{8,}(?:\+|%2B|%20| )[A-Za-z0-9_-]{2}\W*$/i.test(t) ? t : null;
  }

  // -> Promise<state | {error: "checksum"|"format"|"unsupported"} | null>
  // (null: no state in the text). The separator may be "+", a space or
  // "%2B"; trailing punctuation after the check is ignored.
  function decodeLink(text) {
    var raw = fragmentToken(text);
    if (!raw) return Promise.resolve(null);
    var m = /^([A-Za-z0-9_-]+)(?:\+|%2B|%20| )([A-Za-z0-9_-]{2})[^A-Za-z0-9_-]*$/i.exec(raw);
    if (!m) return Promise.resolve({ error: "format" });
    if (checkChars(m[1]) !== m[2]) return Promise.resolve({ error: "checksum" });
    var bytes = fromBase64Url(m[1]);
    if (!bytes || bytes.length < 2 || bytes[0] !== LINK_HEADER) return Promise.resolve({ error: "format" });
    if (typeof root.DecompressionStream !== "function") return Promise.resolve({ error: "unsupported" });
    return pipe(bytes.subarray(1), new root.DecompressionStream("deflate-raw")).then(function (plain) {
      var s = JSON.parse(new root.TextDecoder().decode(plain));
      if (!s || s.v !== 1 || !s.league || !Array.isArray(s.picks)) return { error: "format" };
      return normalizeState(s);
    }).catch(function () { return { error: "format" }; });
  }

  var DraftCore = {
    SLOT_KEYS: SLOT_KEYS, STARTER_SLOTS: STARTER_SLOTS, SCORING_KEYS: SCORING_KEYS, TE_PREMIUM_KEY: TE_PREMIUM_KEY,
    EXTRA_SCORING: EXTRA_SCORING, NOT_IN_VALUES: NOT_IN_VALUES, extraLimit: extraLimit, rosterSpots: rosterSpots,
    TIER_GAP_DOLLARS: TIER_GAP_DOLLARS, TIER_GAP_SHARE: TIER_GAP_SHARE,
    defaultLeague: defaultLeague, normalizeLeague: normalizeLeague, teamLabel: teamLabel, scoringLabel: scoringLabel,
    engineLeague: engineLeague, ecrFormat: ecrFormat, espnFormat: espnFormat,
    buildModel: buildModel, tiersOf: tiersOf,
    posInSlot: posInSlot, hasSpot: hasSpot, checkSale: checkSale, makePick: makePick, isOverride: isOverride, isKeeper: isKeeper,
    snakeSeats: snakeSeats, newState: newState, normalizeState: normalizeState, assignSlots: assignSlots, derive: derive,
    engineState: engineState, board: board, tierCliffs: tierCliffs, rosterSummary: rosterSummary,
    encodeState: encodeState, decodeLink: decodeLink, checkChars: checkChars, crc16: crc16,
    LINK_HEADER: LINK_HEADER
  };
  root.DraftCore = DraftCore;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftCore;
})(typeof globalThis !== "undefined" ? globalThis : this);
