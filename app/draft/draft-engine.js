// DDF draft tool price engine, Phase 0 (JEG-1667). Pure functions, no DOM,
// no network: runs in the browser (window.DraftEngine) and under Node
// (require). Not loaded by any live page.
//
// What it does (spec: docs/draft-tool/engine.md):
//   1. Scoring: season stat lines -> fantasy points for the league's scoring.
//   2. Vegas: season-long player prop lines -> a stat line (missing stats
//      filled from a projection), so Vegas enters as one more projection.
//   3. Ours (DDF draft value): the existing value build,
//      ValueModel.runValuePipeline, run at the league's setting with the
//      live page's expected-starts parameters (DDF bench share). No math is
//      forked: this file only shapes inputs and reads blended DDF Value.
//   4. Dollars: DDF Value (or any weight) -> auction dollars for the league's
//      teams, budget and roster, and a snake rank.
//   5. Market and platform prices: raw published dollars (or a published
//      rank mapped onto a dollar curve) rescaled to the league.
//   6. Live auction math: inflation, max bid per team, walk-away price and
//      push floor.
(function (root) {
  "use strict";

  var ValueModel = root.ValueModel;
  if (!ValueModel && typeof require === "function") {
    ValueModel = require("../trade-value-chart/assets/value-model.js");
  }

  var VERSION = "draft-engine/0";
  var SKILL_POSITIONS = ["QB", "RB", "WR", "TE"];
  var MIN_BID_POSITIONS = ["K", "DST"];
  var SEASON_GAMES = 17;
  var EPS = 1e-9;

  // ---------------------------------------------------------------- scoring
  // Per-stat points, ESPN defaults (interception -2). Yahoo's defaults differ
  // only on interceptions (-1): the yahoo_* presets.
  var SCORING_BASE = {
    pass_yds: 0.04, pass_tds: 4, ints: -2, rush_yds: 0.1, rush_tds: 6,
    rec: 0, rec_yds: 0.1, rec_tds: 6, fum_lost: -2
  };
  var SCORING_PRESETS = {
    standard: Object.assign({}, SCORING_BASE),
    half: Object.assign({}, SCORING_BASE, { rec: 0.5 }),
    ppr: Object.assign({}, SCORING_BASE, { rec: 1 }),
    yahoo_standard: Object.assign({}, SCORING_BASE, { ints: -1 }),
    yahoo_half: Object.assign({}, SCORING_BASE, { ints: -1, rec: 0.5 }),
    yahoo_ppr: Object.assign({}, SCORING_BASE, { ints: -1, rec: 1 })
  };
  var STAT_KEYS = Object.keys(SCORING_BASE);

  // ----------------------------------------------------------- roster slots
  // Who each shared starting slot takes, in the order they fill. RBWR and WRTE
  // (JEG-2305) overlap at WR, so filling slots one at a time can leave out a
  // better lineup; every "can he start" question goes through lineupFits.
  var FLEX_ELIGIBLE = { RBWR: ["RB", "WR"], WRTE: ["WR", "TE"], FLEX: ["RB", "WR", "TE"], SUPERFLEX: SKILL_POSITIONS };
  var FLEX_SLOTS = Object.keys(FLEX_ELIGIBLE);
  var ROSTER_SLOTS = SKILL_POSITIONS.concat(MIN_BID_POSITIONS, FLEX_SLOTS, ["BN"]);
  var STARTING_SLOTS = SKILL_POSITIONS.concat(FLEX_SLOTS);
  function slotN(slots, k) { return Math.max(0, Math.floor(Number(slots && slots[k]) || 0)); }
  function hasNarrowFlex(slots) { return slotN(slots, "RBWR") + slotN(slots, "WRTE") > 0; }

  // Can n = {QB, RB, WR, TE} players all start at once? Each position fills its
  // own slots first; the rest fit when no group of positions has more players
  // left over than there are flex slots that take any of them (Hall's theorem).
  function lineupFits(slots, n) {
    for (var group = 1; group < 1 << SKILL_POSITIONS.length; group += 1) {
      var inGroup = function (pos) { return group & 1 << SKILL_POSITIONS.indexOf(pos); };
      var over = SKILL_POSITIONS.reduce(function (t, pos) {
        return t + (inGroup(pos) ? Math.max(0, (n[pos] || 0) - slotN(slots, pos)) : 0);
      }, 0);
      if (over && over > FLEX_SLOTS.reduce(function (t, s) { return t + (FLEX_ELIGIBLE[s].some(inGroup) ? slotN(slots, s) : 0); }, 0)) return false;
    }
    return true;
  }
  function startsToo(slots, n, pos) {
    var more = Object.assign({}, n);
    more[pos] = (more[pos] || 0) + 1;
    return lineupFits(slots, more);
  }

  // The best lineup from positions listed best player first. Taking each player
  // who still fits beside the ones already taken gives the highest total there
  // is. -> {slots: [slot name, or null when he does not start], starts: {pos:
  // true when one more player there would start, moving others if needed}}
  function fillLineup(slots, positions) {
    var n = {}, left = {}, out = positions.map(function () { return null; }), chosen = [];
    positions.forEach(function (pos, i) {
      if (SKILL_POSITIONS.indexOf(pos) === -1 || !startsToo(slots, n, pos)) return;
      n[pos] = (n[pos] || 0) + 1; chosen.push(i);
    });
    STARTING_SLOTS.forEach(function (s) { left[s] = slotN(slots, s); });
    var place = function (slot, takes) {
      chosen.forEach(function (i) {
        if (out[i] || left[slot] <= 0 || takes.indexOf(positions[i]) === -1) return;
        out[i] = slot; left[slot] -= 1;
      });
    };
    SKILL_POSITIONS.forEach(function (pos) { place(pos, [pos]); });
    // RB and TE have one narrow slot each and WR has both, so WR goes last.
    place("RBWR", ["RB"]); place("WRTE", ["TE"]);
    FLEX_SLOTS.forEach(function (s) { place(s, FLEX_ELIGIBLE[s]); });
    var starts = {};
    SKILL_POSITIONS.forEach(function (pos) { starts[pos] = startsToo(slots, n, pos); });
    return { slots: out, starts: starts };
  }

  function scoringRules(scoring) {
    if (typeof scoring === "string") {
      if (!SCORING_PRESETS[scoring]) throw new Error("unknown scoring preset " + scoring);
      return SCORING_PRESETS[scoring];
    }
    return Object.assign({}, SCORING_BASE, scoring || {});
  }

  // TE premium (JEG-1838): extra points per reception for tight ends only.
  // Sleeper's key name; ESPN's TE override and paste rows map to it. Not in
  // STAT_KEYS, so fantasyPoints never reads it; 0 or absent adds nothing.
  var TE_PREMIUM_KEY = "bonus_rec_te";
  function tePremiumPoints(stats, scoring, pos) {
    var bonus = Number(scoring && scoring[TE_PREMIUM_KEY]);
    if (pos !== "TE" || !isFinite(bonus) || bonus === 0) return 0;
    var rec = Number(stats && stats.rec);
    return isFinite(rec) ? rec * bonus : 0;
  }

  // Points per carry (JEG-2305), Sleeper's key name; 0 or absent adds nothing.
  // Carries come only from the projection: no book posts a season line on them.
  // A player with no projected carries has unknown carries, never 0: he goes in
  // carryMissed (ddfDraftValues) and his points leave them out.
  var CARRY_KEY = "rush_att";
  function carryPoints(stats, scoring) {
    var per = Number(scoring && scoring[CARRY_KEY]), n = num(stats && stats[CARRY_KEY]);
    return isFinite(per) && per !== 0 && !isNaN(n) ? n * per : 0;
  }

  function fantasyPoints(stats, scoring) {
    var rules = scoringRules(scoring);
    var pts = 0;
    STAT_KEYS.forEach(function (k) {
      var v = Number(stats && stats[k]);
      if (isFinite(v)) pts += v * rules[k];
    });
    return pts;
  }

  // ------------------------------------------------------------------ Vegas
  // Season-long prop markets (DraftKings "Player Futures", FanDuel "Regular
  // Season") -> stat keys. A prop line is the book's median, not its mean.
  var VEGAS_MARKETS = {
    season_pass_yds: "pass_yds", season_pass_tds: "pass_tds", season_rush_yds: "rush_yds",
    season_rush_tds: "rush_tds", season_receptions: "rec", season_rec_yds: "rec_yds",
    season_rec_tds: "rec_tds"
  };

  // A line or stat is a number or a numeric string; null, "", booleans and
  // anything else are missing, never 0 (fourth review of 31faf01: a null rec
  // yds line read as a Vegas 0).
  // A string must be a plain decimal ("1375.5", "-3", ".5"); Number() also
  // reads "0x10" as 16, "1e3" and "Infinity" (fifth review of 5cc769c).
  var DECIMAL = /^[+-]?(\d+(\.\d*)?|\.\d+)$/;
  function num(x) {
    if (typeof x === "number") return isFinite(x) ? x : NaN;
    if (typeof x !== "string" || !DECIMAL.test(x.trim())) return NaN;
    return Number(x.trim());
  }
  function hasNum(x) { return !isNaN(num(x)); }

  // lines: {market: line}. fallback: a projection's stat line for the same
  // player; stats with no prop take the fallback's value. Returns null when
  // the player has no prop at all (Vegas has no opinion on him).
  function vegasStatLine(lines, fallback) {
    var out = {}, covered = [];
    STAT_KEYS.forEach(function (k) { var f = num(fallback && fallback[k]); out[k] = isNaN(f) ? 0 : f; });
    Object.keys(lines || {}).forEach(function (market) {
      var stat = VEGAS_MARKETS[market];
      var v = num(lines[market]);
      if (stat && !isNaN(v)) { out[stat] = v; covered.push(stat); }
    });
    if (!covered.length) return null;
    out.covered = covered;
    return out;
  }

  // ----------------------------------------------------------------- league
  // league = {teams, budget, minBid?, scoring, slots: {QB, RB, WR, TE, FLEX,
  // SUPERFLEX, K, DST, BN, and RBWR, WRTE when it has them}}. IR slots are
  // filled after the draft and ignored.
  function leagueShape(league) {
    var s = league.slots || {};
    var n = function (k) { return slotN(s, k); };
    var rosterSize = ROSTER_SLOTS
      .reduce(function (t, k) { return t + n(k); }, 0);
    var minBidSlots = n("K") + n("DST");
    return {
      teams: Math.floor(Number(league.teams)),
      budget: Number(league.budget),
      minBid: league.minBid == null ? 1 : Number(league.minBid),
      rosterSize: rosterSize,
      minBidSlotsPerTeam: minBidSlots,
      valuedSlotsPerTeam: rosterSize - minBidSlots,
      slots: { QB: n("QB"), RB: n("RB"), WR: n("WR"), TE: n("TE"), FLEX: n("FLEX"),
        SUPERFLEX: n("SUPERFLEX"), RBWR: n("RBWR"), WRTE: n("WRTE"), K: n("K"), DST: n("DST"), BN: n("BN") }
    };
  }

  // The value build's setting for this league (VP setting shape).
  function pipelineSetting(league) {
    var sh = leagueShape(league);
    return {
      teams: sh.teams,
      slots: { QB: sh.slots.QB, RB: sh.slots.RB, WR: sh.slots.WR, TE: sh.slots.TE },
      flex: sh.slots.FLEX + sh.slots.RBWR + sh.slots.WRTE, // who may fill the narrow ones: narrowFlexMix
      superflex: sh.slots.SUPERFLEX,
      bench_per_team: sh.slots.BN
    };
  }

  // League-wide seats with RBWR or WRTE slots. The value build knows one flex
  // type, so this hands it the finished seat counts (its seatAllocation input)
  // and it does everything after that: replacement lines, bench share, values.
  // Same steps and same functions as its own vpAllocationMix, which this matches
  // when every flex slot takes RB, WR and TE (tests/test_draft_league_settings.py);
  // the one difference is that RBs can't sit in WR/TE slots, nor TEs in RB/WR.
  // -> [[weight, {pos: seats}]]
  function narrowFlexMix(ppg, players, setting, sh, sources) {
    var F = ValueModel.seatFunctions, ORDER = ValueModel.POSITION_ORDER, teams = sh.teams;
    // Own slots and superflex: the value build's own rule (superflex before flex).
    var base = ValueModel.runValuePipeline({ setting: Object.assign({}, setting, { flex: 0, bench_per_team: 0, seat_sigma: 0 }),
      players: players, sources: sources }).allocation;
    var order = {};
    ORDER.forEach(function (pos) {
      order[pos] = Object.keys(ppg).filter(function (k) { return players[k].pos === pos; }).sort(function (a, b) { return ppg[b] - ppg[a]; });
    });
    var after = function (pos, seats) { return order[pos].slice(seats); };
    var items = [];
    FLEX_ELIGIBLE.FLEX.forEach(function (pos) {
      after(pos, base[pos].dedicated + base[pos].superflex).forEach(function (k) { items.push([pos, ppg[k], F.SEAT_SIGMA]); });
    });
    // Most seats RBs, or TEs, can hold. They can't both be over: together they
    // would need more than every flex seat. WR can sit in any of them.
    var seats = teams * setting.flex, cap = { RB: seats - teams * sh.slots.WRTE, TE: seats - teams * sh.slots.RBWR };
    var flex = F.softSelect(items, seats);
    ["RB", "TE"].forEach(function (pos) {
      if (!(flex[pos] > cap[pos])) return;
      flex = F.softSelect(items.filter(function (x) { return x[0] !== pos; }), seats - cap[pos]);
      flex[pos] = cap[pos];
    });
    var out = [];
    F.decompose(flex).forEach(function (fv) {
      var starters = {}, bench = [], benchSeats = {};
      ORDER.forEach(function (pos) { starters[pos] = base[pos].dedicated + base[pos].superflex + fv[1][pos]; });
      var usage = F.vorpBenchDiscount(starters, teams);
      ORDER.forEach(function (pos) {
        after(pos, starters[pos]).forEach(function (k, i) {
          var u = usage(pos, i), worth = Math.max(0, ppg[k]) * u;
          if (worth > 0 && u > 0) bench.push([pos, worth, F.SEAT_SIGMA * u]);
        });
      });
      benchSeats = F.softSelect(bench, Math.min(Math.floor(teams * setting.bench_per_team + 0.5), bench.length));
      F.decompose(benchSeats).forEach(function (bv) {
        var alloc = {};
        ORDER.forEach(function (pos) {
          alloc[pos] = { dedicated: base[pos].dedicated, superflex: base[pos].superflex, flex: fv[1][pos], bench: bv[1][pos],
            starters: starters[pos], rostered: starters[pos] + bv[1][pos] };
        });
        out.push([fv[0] * bv[0], alloc]);
      });
    });
    var top = Math.max.apply(null, out.map(function (x) { return x[0]; }));
    var kept = out.filter(function (x) { return x[0] >= Math.min(top, F.SEAT_PRUNE); });
    var total = kept.reduce(function (t, x) { return t + x[0]; }, 0);
    return kept.map(function (x) { return [x[0] / total, x[1]]; });
  }

  // DDF Values from season points per game. viaSeats: take the narrow-flex route
  // whatever the slots (its test). -> {values, pipeline}
  function valueBuild(ppg, players, league, lineup, viaSeats) {
    var sh = leagueShape(league), setting = pipelineSetting(league);
    var input = { setting: setting, players: players, lineup: lineup,
      sources: { draft: { family: "projection", status: "included", values: ppg, label: "draft" } } };
    var narrow = (viaSeats || hasNarrowFlex(sh.slots)) && Object.keys(ppg).length > 0;
    var mix = narrow ? narrowFlexMix(ppg, players, setting, sh, input.sources) : [[1, null]];
    var runs = mix.map(function (m) { return ValueModel.runValuePipeline(m[1] ? Object.assign({}, input, { seatAllocation: m[1] }) : input); });
    var values = {}, heavy = 0;
    mix.forEach(function (m, i) { if (m[0] > mix[heavy][0]) heavy = i; });
    Object.keys(runs[heavy].rows || {}).forEach(function (k) {
      var sum = 0, weight = 0;
      runs.forEach(function (run, i) {
        var entry = run.rows[k] && run.rows[k].ddfByVersion && run.rows[k].ddfByVersion.projections, v = entry ? entry.value : null;
        if (typeof v === "number" && isFinite(v)) { sum += mix[i][0] * v; weight += mix[i][0]; }
      });
      if (weight > 0) values[k] = sum / weight;
    });
    var pipeline = narrow ? Object.assign({}, runs[heavy], { allocationMix: mix.map(function (m) { return { weight: m[0], allocation: m[1] }; }) }) : runs[0];
    return { values: values, pipeline: pipeline };
  }

  // Preseason expected-starts parameters: the live page's lineup config with
  // the window opened at week 1 (the whole season is ahead at draft time).
  function preseasonLineup(lineupConfig, contentWeek) {
    if (!lineupConfig) return null;
    return ValueModel.resolveLineupParameters(lineupConfig,
      { content_week: contentWeek == null ? 1 : contentWeek });
  }

  // ------------------------------------------------------- ours: DDF values
  // Jeremy, 2026-11-27: "Vegas when available is there, then projections,
  // then market. We are picking by what's available, not averaging."
  // So ours is a fallback, per player and per stat:
  //   1. a Vegas season prop line, where one passed the parser;
  //   2. otherwise that stat from the projection (FantasyPros);
  //   3. a player with no projection and no prop takes his market value.
  // The merged stat line goes through the existing value build once (one
  // projection source; its DDF "projections" version is ours, since with no
  // chart source the blended version is empty). Sources:
  //   "vegas"       every stat the projection has came from a prop
  //   "vegas+proj"  some stats from props, the rest from the projection
  //   "proj"        projection only
  //   "market"      no projection: market value, mapped into DDF units
  var SOURCE_LABELS = ["vegas", "vegas+proj", "proj", "market"];
  var VEGAS_STATS = Object.keys(VEGAS_MARKETS).map(function (m) { return VEGAS_MARKETS[m]; });
  // The stats that score for each position. A player with props but no
  // projection is priced from his props only when they cover all of these;
  // otherwise the market prices him (review of bc19862: a receiving-yards
  // prop alone priced Ja'Marr Chase at $6.9 against a $67 market).
  var POSITION_STATS = {
    QB: ["pass_yds", "pass_tds", "rush_yds", "rush_tds"],
    RB: ["rush_yds", "rush_tds", "rec", "rec_yds", "rec_tds"],
    WR: ["rec", "rec_yds", "rec_tds"],
    TE: ["rec", "rec_yds", "rec_tds"]
  };

  // One player's stat line by source order. vegas: a vegasStatLine result
  // (stats + covered) or a plain stat line (every stat present counts).
  function mergeStatLine(vegas, proj) {
    // A null or missing stat is missing, never a Vegas 0 (review of bc19862).
    var has = function (k) { return !!vegas && hasNum(vegas[k]); };
    var covered = vegas ? (vegas.covered || STAT_KEYS.filter(has)).filter(has) : [];
    var out = {}, fromVegas = 0, relevant = 0;
    STAT_KEYS.forEach(function (k) {
      var pv = proj ? num(proj[k]) : NaN;
      if (isNaN(pv)) pv = 0;
      var useV = covered.indexOf(k) !== -1;
      out[k] = useV ? num(vegas[k]) : pv;
      // Only stats Vegas has a market for decide the label (no book posts
      // season fumbles, so those always come from the projection).
      if (VEGAS_STATS.indexOf(k) !== -1 && (pv !== 0 || useV)) relevant += 1;
      if (useV) fromVegas += 1;
    });
    var source = !fromVegas ? "proj" : (!proj || fromVegas >= relevant ? "vegas" : "vegas+proj");
    return { line: out, source: source };
  }

  // Vegas level (Jeremy, 2026-11-27: "Scale to projections (Recommended)").
  // Book lines and projections sit on different levels (a line is a median,
  // shaded by the book), so each Vegas market is scaled onto the projection's
  // level before the per-stat pick: factor = median over players with both a
  // prop and a projection of (projection / line). Vegas still wins wherever
  // it has a line; only its level moves. A market with no overlap keeps 1.
  function propStatCovered(v, st) {
    return !!v && hasNum(v[st]) && (!v.covered || v.covered.indexOf(st) !== -1);
  }
  function median(xs) {
    var a = xs.slice().sort(function (x, y) { return x - y; }), n = a.length;
    return n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2;
  }
  // A market's factor needs MIN_FACTOR_N players with both a line and a
  // projection (fourth review: with n = 1 the factor cancels the prop).
  // Below that the market takes the pooled factor over every market of the
  // same stat type (yards, TDs, receptions) when the pool reaches the
  // minimum, else 1. basis[st] says which: "market", "pooled" or "none".
  var MIN_FACTOR_N = 10;
  var STAT_TYPE = { pass_yds: "yards", rush_yds: "yards", rec_yds: "yards",
    pass_tds: "tds", rush_tds: "tds", rec_tds: "tds", rec: "receptions" };
  function vegasScaleFactors(vegas, proj, minN) {
    var min = minN == null ? MIN_FACTOR_N : minN;
    var ratios = {}, pooled = {};
    VEGAS_STATS.forEach(function (st) {
      var r = [];
      Object.keys(vegas || {}).forEach(function (k) {
        var v = vegas[k], p = proj && proj[k];
        if (!p || typeof p !== "object" || !propStatCovered(v, st)) return;
        var lv = num(v[st]), pv = num(p[st]);
        if (lv > 0 && pv > 0) r.push(pv / lv);
      });
      ratios[st] = r;
      pooled[STAT_TYPE[st]] = (pooled[STAT_TYPE[st]] || []).concat(r);
    });
    var factors = {}, n = {}, basis = {}, pooledN = {};
    VEGAS_STATS.forEach(function (st) {
      var r = ratios[st], pool = pooled[STAT_TYPE[st]];
      n[st] = r.length;
      pooledN[st] = pool.length;
      if (r.length >= min) { factors[st] = median(r); basis[st] = "market"; }
      else if (pool.length >= min) { factors[st] = median(pool); basis[st] = "pooled"; }
      else { factors[st] = 1; basis[st] = "none"; }
    });
    return { factors: factors, n: n, basis: basis, pooledN: pooledN, minN: min };
  }
  function scaleVegas(vegas, factors) {
    var out = {};
    Object.keys(vegas || {}).forEach(function (k) {
      var v = vegas[k], o = {};
      Object.keys(v).forEach(function (f) { o[f] = v[f]; });
      VEGAS_STATS.forEach(function (st) {
        if (propStatCovered(v, st) && factors[st] != null) o[st] = Number(v[st]) * factors[st];
      });
      out[k] = o;
    });
    return out;
  }

  // DDF values for market-only players: market dollars above the minimum
  // bid times (DDF Value / market surplus) over the players priced by both.
  function marketFallbackValues(values, mkt, floor, wanted) {
    var sumV = 0, sumM = 0, out = {};
    Object.keys(values).forEach(function (k) {
      var mv = Number(mkt[k]);
      if (isFinite(mv) && mv > floor) { sumV += values[k]; sumM += mv - floor; }
    });
    var ratio = sumM > 0 ? sumV / sumM : 0;
    Object.keys(mkt).forEach(function (k) {
      if (!wanted(k)) return;
      var mv = Number(mkt[k]);
      if (isFinite(mv) && mv > floor && ratio > 0) out[k] = (mv - floor) * ratio;
    });
    return out;
  }

  // input = {league, players: {key: {pos, name?}},
  //   projections: {sourceKey: {playerKey: stat line | season points}} (the
  //     first source, or input.projectionSource, is the projection used),
  //   vegas: {playerKey: vegasStatLine result} (optional),
  //   vegasStatus: "ok" (default) | "stale" | "rejected": anything but "ok"
  //     ignores the props, so every player falls back to his projection,
  //   markets: {sourceKey: {playerKey: market value}} (only for players with
  //     no projection and no prop; the first source is used),
  //   lineupConfig: config/lineup_parameters.json (required: DDF's bench
  //     share), overrides: {playerKey: DDF value}}.
  // Returns {values: {key: DDF Value}, source: {key: label}, counts, pipeline}.
  function ddfDraftValues(input) {
    var league = input.league;
    if (!input.lineupConfig) throw new Error("lineupConfig is required (it sets DDF's bench share)");
    var projKey = input.projectionSource || Object.keys(input.projections || {})[0];
    var proj = projKey ? input.projections[projKey] : {};
    var vegasOk = !!input.vegas && (input.vegasStatus == null || input.vegasStatus === "ok");
    var vegasRaw = vegasOk ? input.vegas : {};
    // The factors are recomputed here from the projection being priced, every
    // build; nothing stored is read back (fourth review). vegasScale: false
    // keeps the raw lines.
    var scale = input.vegasScale === false ? null : vegasScaleFactors(vegasRaw, proj);
    var vegas = scale ? scaleVegas(vegasRaw, scale.factors) : vegasRaw;
    var skill = {};
    Object.keys(input.players).forEach(function (k) {
      var p = input.players[k];
      if (SKILL_POSITIONS.indexOf(p.pos) !== -1) skill[k] = { pos: p.pos, name: p.name };
    });
    var source = {}, ppg = {};
    // TE premium 0 or absent leaves every number untouched (byte-identical).
    var tePremium = tePremiumPoints({ rec: 1 }, league.scoring, "TE") !== 0;
    var carries = carryPoints({ rush_att: 1 }, league.scoring) !== 0, carryMissed = {}; // the same for points per carry
    var keys = {};
    var tePremiumMissed = {};
    Object.keys(proj).forEach(function (k) { keys[k] = 1; });
    Object.keys(vegas).forEach(function (k) { keys[k] = 1; });
    Object.keys(keys).forEach(function (k) {
      if (!skill[k]) return;
      var row = proj[k];
      if (row === undefined || row === null) {
        var vl = vegas[k], need = POSITION_STATS[skill[k].pos] || [];
        var cov = mergeStatLine(vl, null);
        var all = need.every(function (st) {
          return propStatCovered(vl, st);
        });
        if (!all) return; // no projection and partial props: the market fallback prices him
        var vpts = fantasyPoints(cov.line, league.scoring);
        if (tePremium) vpts += tePremiumPoints(cov.line, league.scoring, skill[k].pos);
        if (carries) carryMissed[k] = "no-projection";
        if (isFinite(vpts)) { ppg[k] = vpts / SEASON_GAMES; source[k] = "vegas"; }
        return;
      }
      var pts;
      // A points-only row has no receptions, so a TE premium cannot reach it.
      if (typeof row === "number") { pts = row; source[k] = "proj"; if (tePremium && skill[k].pos === "TE") tePremiumMissed[k] = "points-only"; if (carries) carryMissed[k] = "points-only"; }
      else {
        var m = mergeStatLine(vegas[k], row);
        pts = fantasyPoints(m.line, league.scoring);
        if (tePremium) pts += tePremiumPoints(m.line, league.scoring, skill[k].pos);
        // No projected receptions and no receptions prop: the premium has nothing to multiply.
        if (tePremium && skill[k].pos === "TE" && !hasNum(row.rec) && !(vegas[k] && hasNum(vegas[k].rec))) tePremiumMissed[k] = "no-rec";
        // From the projection even when every other stat of his came from Vegas.
        if (carries && hasNum(row[CARRY_KEY])) pts += carryPoints(row, league.scoring);
        else if (carries) carryMissed[k] = "no-carries";
        source[k] = m.source;
      }
      if (isFinite(pts)) ppg[k] = pts / SEASON_GAMES;
    });
    var players = {};
    Object.keys(ppg).forEach(function (k) { players[k] = skill[k]; });
    var built = valueBuild(ppg, players, league, preseasonLineup(input.lineupConfig, input.contentWeek));
    var values = built.values, pipeline = built.pipeline;
    // Market fallback: players with no projection and no usable props.
    // Market values are dollars; the dollars above the minimum bid are mapped
    // into DDF units with the ratio of DDF Value to market surplus over the
    // players priced by both, so his price lands on his market price
    // (review of bc19862: mapping whole dollars put him about 7% under).
    // His DDF value only ranks him; his price is his market dollars in this
    // league (fixedDollars), so the board shows market x inflation for him
    // (fourth review: the mapped value still priced Gibbs ~4% under market).
    var mktKey = Object.keys(input.markets || {})[0];
    var mkt = mktKey ? input.markets[mktKey] : {};
    var fill = marketFallbackValues(values, mkt, leagueShape(league).minBid,
      function (k) { return skill[k] && !source[k]; });
    var mktDollars = Object.keys(fill).length ? rescaleDollars(mkt, league) : {};
    var fixedDollars = {};
    Object.keys(fill).forEach(function (k) {
      values[k] = fill[k]; source[k] = "market";
      if (tePremium && skill[k].pos === "TE") tePremiumMissed[k] = "market";
      if (carries) carryMissed[k] = "market";
      if (mktDollars[k] != null) fixedDollars[k] = mktDollars[k];
    });
    Object.keys(input.overrides || {}).forEach(function (k) {
      var v = num(input.overrides[k]);
      if (!isNaN(v) && v >= 0) { values[k] = v; delete fixedDollars[k]; delete tePremiumMissed[k]; delete carryMissed[k]; }
    });
    var counts = {};
    SOURCE_LABELS.forEach(function (l) { counts[l] = 0; });
    Object.keys(values).forEach(function (k) { if (source[k]) counts[source[k]] += 1; });
    var out = { values: values, source: source, counts: counts, pipeline: pipeline, fixedDollars: fixedDollars,
      vegasFactors: scale ? scale.factors : null, vegasFactorN: scale ? scale.n : null,
      vegasFactorBasis: scale ? scale.basis : null, vegasFactorPooledN: scale ? scale.pooledN : null,
      vegasUsed: vegasOk && Object.keys(input.vegas || {}).length > 0 };
    // Only a TE premium league carries this key, so TE premium 0 output is unchanged.
    if (tePremium) out.tePremiumMissed = tePremiumMissed;
    if (carries) out.carryMissed = carryMissed;
    return out;
  }

  // ---------------------------------------------------------------- dollars
  function sortedKeys(weights) {
    return Object.keys(weights).sort(function (a, b) {
      var d = weights[b] - weights[a];
      return d !== 0 ? d : (a < b ? -1 : a > b ? 1 : 0);
    });
  }

  // weights {key: w >= 0} -> {key: dollars}. The league's top N players by
  // weight (N = teams x valued roster slots) split the surplus dollars
  // (every dollar above the $1-per-slot floor, K and DST included in the
  // floor) in proportion to weight, on top of the minimum bid. Players past
  // N, or with weight 0, get no price. Sum of prices + minBid x (empty pool
  // slots + K/DST slots) = teams x budget.
  // fixed {key: dollars} (optional): pool players priced at exactly these
  // dollars (market-only players); the rest of the surplus is split by weight
  // among the others.
  function pricesFromWeights(weights, league, fixed) {
    var sh = leagueShape(league);
    var poolSize = sh.teams * sh.valuedSlotsPerTeam;
    var surplus = sh.teams * sh.budget - sh.teams * sh.rosterSize * sh.minBid;
    var pool = sortedKeys(weights).filter(function (k) { return weights[k] > 0; }).slice(0, poolSize);
    var isFixed = function (k) { return fixed && fixed[k] != null && isFinite(fixed[k]); };
    var out = {};
    pool.forEach(function (k) {
      if (isFixed(k)) { out[k] = Math.max(sh.minBid, fixed[k]); surplus -= out[k] - sh.minBid; }
    });
    surplus = Math.max(0, surplus);
    var rest = pool.filter(function (k) { return !isFixed(k); });
    var total = rest.reduce(function (t, k) { return t + weights[k]; }, 0);
    rest.forEach(function (k) { out[k] = sh.minBid + (total > 0 ? weights[k] / total * surplus : 0); });
    return out;
  }

  // Board prices from a ddfDraftValues build: ours in dollars plus the source
  // of every price, so each board row carries where its price came from.
  // market / platform: league dollars (roomPrices, or rescaleDollars) or omitted.
  function boardPrices(build, league, market, platform) {
    if (!build || !build.source) throw new Error("boardPrices needs a ddfDraftValues build (values and source)");
    var out = { ours: pricesFromWeights(build.values, league, build.fixedDollars), source: Object.assign({}, build.source) };
    if (market) out.market = market;
    if (platform) out.platform = platform;
    return out;
  }

  // Ours in dollars: DDF Value is a share of a fixed pie, so it splits the
  // surplus directly.
  // A ddfDraftValues build passes its market-only players' dollars through.
  function ourPrices(ddfValues, league) {
    if (ddfValues && ddfValues.values && ddfValues.source) return pricesFromWeights(ddfValues.values, league, ddfValues.fixedDollars);
    return pricesFromWeights(ddfValues, league);
  }

  // Market or platform dollars quoted for a reference league (FantasyPros
  // and ESPN quote 12 or 10 teams, $200) rescaled to this league: each
  // player's dollars above the minimum keep their share of the surplus.
  function rescaleDollars(rawDollars, league) {
    var sh = leagueShape(league);
    var w = {};
    Object.keys(rawDollars).forEach(function (k) {
      var v = Number(rawDollars[k]);
      if (isFinite(v)) w[k] = Math.max(0, v - sh.minBid);
    });
    return pricesFromWeights(w, league);
  }

  // Rooms this size or bigger open at the published prices plus equal dollars
  // (JEG-2353; Jeremy, 2026-12-31: "A"). Smaller rooms keep the stretch: no
  // small auction was there to test on.
  var EQUAL_DOLLARS_MIN_TEAMS = 10;
  var REFERENCE_BUDGET = 200, REFERENCE_MIN_BID = 1; // what the published lists assume

  // Dollars to add to each price so that, never below minBid, together they
  // spend `surplus` dollars above minBid each. Exact, no search.
  function equalDollars(prices, surplus, minBid) {
    var p = prices.slice().sort(function (a, b) { return b - a; }), sum = 0, add = 0;
    for (var n = 1; n <= p.length; n += 1) {
      sum += p[n - 1] - minBid;
      add = (surplus - sum) / n;
      if (n === p.length || p[n] - minBid + add <= 0) break; // the first n stay above minBid
    }
    return add;
  }

  // The published price plus the opening dollars; undefined for a player the
  // list does not price above the minimum.
  function openingPrice(published, add, minBid) {
    return published == null ? undefined : Math.max(minBid, published + add);
  }

  // Market or platform dollars for the room's side of the board. rawDollars:
  // a published $200 list. -> {dollars: league dollars with nobody kept,
  // published: the list at this league's budget, before the opening dollars, or
  // null in a small room, where dollars is rescaleDollars}
  // Market-only players in OUR prices (fixedDollars) stay on rescaleDollars.
  function roomPrices(rawDollars, league) {
    var sh = leagueShape(league), old = rescaleDollars(rawDollars, league);
    if (sh.teams < EQUAL_DOLLARS_MIN_TEAMS) return { dollars: old, published: null };
    var scale = (sh.budget - sh.minBid) / (REFERENCE_BUDGET - REFERENCE_MIN_BID), listed = {}, published = {}, dollars = {};
    Object.keys(rawDollars).forEach(function (k) {
      var v = Number(rawDollars[k]);
      if (isFinite(v) && v > REFERENCE_MIN_BID && scale > 0) listed[k] = sh.minBid + (v - REFERENCE_MIN_BID) * scale;
    });
    // No more players than the room has spots for, as rescaleDollars does.
    sortedKeys(listed).slice(0, sh.teams * sh.valuedSlotsPerTeam).forEach(function (k) { published[k] = listed[k]; });
    var keys = Object.keys(published);
    var add = equalDollars(keys.map(function (k) { return published[k]; }), sh.teams * (sh.budget - sh.rosterSize * sh.minBid), sh.minBid);
    keys.forEach(function (k) { dollars[k] = openingPrice(published[k], add, sh.minBid); });
    return { dollars: dollars, published: published };
  }

  // The opening dollars for a state at the first sale (keepers taken): the
  // money above the minimum, shared by the listed players who will fill the
  // open valued slots.
  function openingDollars(state, published) {
    var minBid = leagueShape(state.league).minBid, inf = inflation(state, published);
    var prices = state.available.filter(function (k) { return MIN_BID_POSITIONS.indexOf(state.pos[k]) === -1 && published[k] > minBid; })
      .map(function (k) { return published[k]; }).sort(function (a, b) { return b - a; }).slice(0, inf.openValuedSlots);
    return equalDollars(prices, inf.surplusLeft, minBid);
  }

  // A published rank (FantasyPros ECR, ADP) has no dollars: the player at
  // rank r takes the r-th highest dollar value of a reference curve (a dollar
  // list from any source, e.g. ESPN's published values). rankMap {key: rank}.
  function rankImpliedDollars(rankMap, curveDollars) {
    var curve = curveDollars.slice().sort(function (a, b) { return b - a; });
    var keys = Object.keys(rankMap).sort(function (a, b) { return rankMap[a] - rankMap[b]; });
    var out = {};
    keys.forEach(function (k, i) { if (i < curve.length) out[k] = curve[i]; });
    return out;
  }

  // Snake rank: order by draft value, ties broken by key.
  function snakeRanks(values) {
    var out = {};
    sortedKeys(values).forEach(function (k, i) { out[k] = i + 1; });
    return out;
  }

  // Average of several dollar maps (market = FantasyPros + other sources).
  function blendDollars(maps) {
    var sum = {}, cnt = {};
    maps.forEach(function (m) {
      Object.keys(m).forEach(function (k) {
        var v = Number(m[k]);
        if (!isFinite(v)) return;
        sum[k] = (sum[k] || 0) + v; cnt[k] = (cnt[k] || 0) + 1;
      });
    });
    var out = {};
    Object.keys(sum).forEach(function (k) { out[k] = sum[k] / cnt[k]; });
    return out;
  }

  // --------------------------------------------------------- live auction
  // state = {league, me: teamId, teams: [{id, budgetLeft, open}], available:
  //   [playerKey], pos: {playerKey: pos}, prices: {ours, market, platform}}
  // open is per-slot counts {QB, RB, WR, TE, RBWR, WRTE, FLEX, SUPERFLEX, K, DST, BN}
  // (a plain count cannot tell K/DST slots from valued ones, so it is
  // refused). Any other key (IR, taxi) is not a draft slot and is ignored.
  // prices are pre-draft league dollars. With RBWR or WRTE slots a team also
  // carries starts (fillLineup): its open slots alone can't say who still starts,
  // because a WR it already has may be able to move.
  function openSlots(open) {
    if (!open || typeof open !== "object") throw new Error("open must be per-slot counts, e.g. {QB: 1, BN: 3}");
    return open;
  }
  function slotCount(open, keys) {
    var o = openSlots(open);
    return keys.reduce(function (t, k) { return t + Math.max(0, Math.floor(Number(o[k]) || 0)); }, 0);
  }
  function openCount(open) { return slotCount(open, ROSTER_SLOTS); }
  function openMinBidSlots(open) { return slotCount(open, MIN_BID_POSITIONS); }

  // Would a player at pos start for this team?
  function wouldStart(team, pos) {
    var o = openSlots(team.open);
    var has = function (k) { return (Number(o[k]) || 0) > 0; };
    if (has(pos)) return true;
    if (team.starts && SKILL_POSITIONS.indexOf(pos) !== -1) return !!team.starts[pos];
    return FLEX_SLOTS.some(function (s) { return FLEX_ELIGIBLE[s].indexOf(pos) !== -1 && has(s); });
  }

  function canRoster(team, pos) { return wouldStart(team, pos) || slotCount(team.open, ["BN"]) > 0; }

  // JEG-2400: certainty check — no other team has both any open roster slot
  // (any slot including K and DST, regardless of position) and enough money to
  // match our bid. "Able" means openCount > 0 AND maxBid >= minBid. Returns the
  // lowest whole-dollar bid no able rival can match (= richest able rival's max
  // bid + minBid; minBid when none are able), and the count of able rivals.
  // A rival can bid his full max bid before us, so we must exceed it by the
  // minimum step. This matches the Endgame (i): "Open $1 above the best of
  // them." IR slots are not roster slots: openCount already excludes them.
  function noRivalLeft(teams, meId, league) {
    if (meId == null) return null;
    var minBid = leagueShape(league).minBid;
    var able = teams.filter(function (t) {
      return t.id !== meId && openCount(t.open) > 0 && maxBid(t, league) >= minBid;
    });
    var richest = able.length === 0 ? 0
      : able.reduce(function (m, t) { return Math.max(m, maxBid(t, league)); }, 0);
    var winningPrice = richest + minBid;
    return { winningPrice: winningPrice, ableCount: able.length };
  }

  // Most a team can bid and still fill every other open slot at the minimum.
  function maxBid(team, league) {
    var minBid = leagueShape(league).minBid;
    var open = openCount(team.open);
    return open > 0 ? team.budgetLeft - minBid * (open - 1) : 0;
  }

  // Inflation for one price map: surplus dollars still in the room divided
  // by surplus value still on the board, where value counts only the best
  // available players who will fill the open valued slots (K and DST slots
  // are minimum-bid slots). factor 1.25 = every remaining player costs 25%
  // more above the minimum than his pre-draft price.
  function inflation(state, priceMap) {
    var league = state.league;
    var minBid = leagueShape(league).minBid;
    var moneyLeft = 0, openTotal = 0, openValued = 0;
    state.teams.forEach(function (t) {
      var o = openCount(t.open);
      moneyLeft += t.budgetLeft; openTotal += o; openValued += o - openMinBidSlots(t.open);
    });
    var surplusLeft = moneyLeft - openTotal * minBid;
    var avail = state.available.filter(function (k) {
      return MIN_BID_POSITIONS.indexOf(state.pos[k]) === -1 && isFinite(priceMap[k]);
    }).sort(function (a, b) { return priceMap[b] - priceMap[a] || (a < b ? -1 : 1); });
    var valueLeft = avail.slice(0, openValued).reduce(function (t, k) {
      return t + Math.max(0, priceMap[k] - minBid);
    }, 0);
    var factor = valueLeft > 0 ? surplusLeft / valueLeft : null;
    // Personal factor: our surplus dollars against our fair share of the
    // value left (value left x our share of the open valued slots). Equal to
    // the room factor while we hold an average share of money per slot;
    // higher when rivals have spent faster than us, so unspent cash raises
    // our bids instead of going to waste.
    var personal = null;
    if (state.me != null && factor != null) {
      var mine = teamById(state, state.me);
      var myOpen = openCount(mine.open), myValued = myOpen - openMinBidSlots(mine.open);
      var mySurplus = mine.budgetLeft - myOpen * minBid;
      personal = myValued > 0 && openValued > 0 ? mySurplus / (valueLeft * myValued / openValued) : null;
      if (state.budgetRule === "need" && personal != null) {
        var plan = plannedValue(state, mine, priceMap, avail.slice(0, openValued));
        if (plan > 0) personal = mySurplus / plan;
      }
    }
    return { moneyLeft: moneyLeft, openSlots: openTotal, openValuedSlots: openValued,
      surplusLeft: surplusLeft, valueLeft: valueLeft, factor: factor,
      inflation: factor == null ? null : factor - 1, personalFactor: personal };
  }

  // JEG-2287 options, all off unless the state sets them (no board does yet):
  //   upgradeRule: true     a player better than one of our starters is worth
  //     what he adds to our lineup, not a flat bench share (needs myRoster).
  //   budgetRule: "need"    the personal factor plans bench slots at the bench
  //     share the buy limit really pays, starting slots at starter value.
  //   benchWeight: number   the bench share itself (default benchStuckFactor).
  function benchWeightOf(state) {
    return state.benchWeight == null ? OPPONENT_DEFAULTS.benchStuckFactor : state.benchWeight;
  }

  // Value above the minimum we plan to buy: our share of the league's open
  // starting slots (the best players left), plus benchWeight x our share of
  // its open bench slots (the next best). pool: best first, one per open slot.
  function plannedValue(state, mine, priceMap, pool) {
    var minBid = leagueShape(state.league).minBid;
    var sum = function (keys) { return keys.reduce(function (t, k) { return t + Math.max(0, priceMap[k] - minBid); }, 0); };
    var starts = state.teams.reduce(function (t, x) { return t + slotCount(x.open, STARTING_SLOTS); }, 0);
    var bench = state.teams.reduce(function (t, x) { return t + slotCount(x.open, ["BN"]); }, 0);
    return (starts > 0 ? sum(pool.slice(0, starts)) * slotCount(mine.open, STARTING_SLOTS) / starts : 0) +
      (bench > 0 ? benchWeightOf(state) * sum(pool.slice(starts)) * slotCount(mine.open, ["BN"]) / bench : 0);
  }

  // Best-lineup total of [{pos, price}] in the league's starting slots.
  function lineupTotal(players, slots) {
    var list = players.slice().sort(function (a, b) { return b.price - a.price; });
    var at = fillLineup(slots, list.map(function (p) { return p.pos; })).slots;
    return STARTING_SLOTS.reduce(function (total, slot) {
      return list.reduce(function (t, p, i) { return at[i] === slot ? t + p.price : t; }, total);
    }, 0);
  }

  // What a player at this inflated price is worth to our roster: all of it in
  // an open starting slot, benchWeight of it when only the bench fits. With
  // upgradeRule he also counts in full for what he adds to our best lineup, so
  // the player he pushes to the bench is the one valued at benchWeight.
  function ownRosterValue(state, me, key, price, factor) {
    if (price == null || !canRoster(me, state.pos[key])) return 0;
    var weight = benchWeightOf(state), minBid = leagueShape(state.league).minBid;
    var need = needFactor(me, state.pos[key], { benchNeed: weight });
    var benchOnly = needFactor(me, state.pos[key], { benchNeed: -1 }) === -1;
    if (!benchOnly || state.upgradeRule !== true) return price * need;
    var mine = (state.myRoster || []).map(function (k) {
      var p = inflatedPrice(state.prices.ours[k], factor, minBid);
      return { pos: state.pos[k], price: p == null ? minBid : p };
    });
    var gain = lineupTotal(mine.concat([{ pos: state.pos[key], price: price }]), state.league.slots) -
      lineupTotal(mine, state.league.slots);
    return weight * price + (1 - weight) * Math.max(0, gain);
  }

  function inflatedPrice(price, factor, minBid) {
    if (!isFinite(price) || price <= 0 || factor == null) return null;
    return minBid + Math.max(0, price - minBid) * factor;
  }

  // A market or platform price now. c: that map's boardCache entry. With opening
  // dollars (c.add) it is the published price plus them; otherwise price x factor.
  function roomPriceNow(c, map, key, minBid) {
    if (!c) return null;
    if (c.add == null) return inflatedPrice(map && map[key], c.factor, minBid);
    var v = openingPrice(c.published[key], c.add, minBid);
    return v == null ? null : v;
  }

  function teamById(state, id) {
    for (var i = 0; i < state.teams.length; i += 1) if (state.teams[i].id === id) return state.teams[i];
    throw new Error("no team " + id);
  }

  // The board row for one available player. All bids are whole dollars.
  //   walkAway: the most we pay = our inflated price rounded down, capped at
  //     our max bid and at the best rival max bid (among rivals who can
  //     roster him) + $1, since no rival can force us higher. $1 when he is
  //     outside our priced pool but we have a slot; 0 when we have no slot.
  //   buyLimit: what he is worth to our roster as it stands: walk-away when
  //     he fills an open starting slot, half his inflated price
  //     (benchStuckFactor) when only the bench fits, 0 with no slot or no price
  //     (ownRosterValue; state.upgradeRule adds what he improves our lineup by).
  //   pushFloor (rule B, Jeremy 2026-11-27: "Roster value (Recommended)"):
  //     the buy limit capped at the best rival max bid - $1 (above that no
  //     rival can top us, so the bid is a purchase, not a push); null below
  //     the minimum bid. Rules A and C stay in pushFloors() for comparison.
  function boardRow(state, key, cache) {
    var league = state.league;
    var minBid = leagueShape(league).minBid;
    var c = cache || boardCache(state);
    var me = teamById(state, state.me);
    var pos = state.pos[key];
    var p = state.prices;
    var ours = p.ours ? p.ours[key] : undefined;
    var market = p.market ? p.market[key] : undefined;
    var platform = p.platform ? p.platform[key] : undefined;
    // state.ourFactor: "personal" (default; Jeremy, 2026-11-27: "Personal by
    // default (Recommended)") = our money share vs slot share, see
    // inflation(); or "room" = the room's factor. The room-factor price is
    // always returned too (oursInflatedRoom), for reference.
    var usePersonal = state.ourFactor !== "room" && c.ours.personalFactor != null;
    var ourFactor = usePersonal ? c.ours.personalFactor : c.ours.factor;
    var oursInfl = inflatedPrice(ours, ourFactor, minBid);
    var oursInflRoom = inflatedPrice(ours, c.ours.factor, minBid);
    var marketInfl = roomPriceNow(c.market, p.market, key, minBid);
    var platformInfl = roomPriceNow(c.platform, p.platform, key, minBid);
    var myMax = maxBid(me, league);
    var rivalCeiling = 0;
    state.teams.forEach(function (t) {
      if (t.id !== state.me && canRoster(t, pos)) rivalCeiling = Math.max(rivalCeiling, maxBid(t, league));
    });
    var walkAway = 0;
    if (canRoster(me, pos) && myMax >= minBid) {
      var own = oursInfl != null ? Math.floor(oursInfl + EPS) : minBid;
      walkAway = Math.max(minBid, Math.min(myMax, own, rivalCeiling + minBid));
    }
    var rosterVal = ownRosterValue(state, me, key, oursInfl, ourFactor);
    var buyLimit = Math.max(0, Math.min(walkAway, Math.floor(rosterVal + EPS)));
    var pushFloor = null;
    if (buyLimit >= minBid) {
      var pb = Math.min(buyLimit, rivalCeiling - minBid);
      pushFloor = pb >= minBid ? pb : null;
    }
    // Why is buyLimit where it is? Used by the card step sentence (JEG-2415).
    // "rivals": the best rival can't go higher, so this already wins him.
    // "money":  our max bid is the ceiling, not our value.
    // "value":  our roster value (or walk-away from our price) is the ceiling.
    // Ties: rivals beats money beats value, so the most useful fact shows first.
    var limitReason;
    if (buyLimit < minBid) {
      limitReason = "value"; // step not shown
    } else if (Math.floor(rosterVal + EPS) < walkAway) {
      limitReason = "value"; // rosterValue caps buyLimit below walkAway
    } else if (rivalCeiling + minBid <= myMax && rivalCeiling + minBid <= own) {
      limitReason = "rivals"; // rival ceiling is tightest (or tied for tightest)
    } else if (myMax <= own) {
      limitReason = "money"; // our max bid is tighter than value
    } else {
      limitReason = "value"; // own (value) is tightest
    }
    // Every priced row names its price source (fourth review: rows built
    // without boardPrices carried null). Build prices with boardPrices.
    var src = (state.priceSource && state.priceSource[key]) || (p.source && p.source[key]) || null;
    if (!src && ours != null) throw new Error("no price source for " + key + ": build prices with DraftEngine.boardPrices");
    if (!src) src = "unpriced";
    return { key: key, pos: pos, source: src, ours: ours, market: market, platform: platform,
      oursInflated: oursInfl, oursInflatedRoom: oursInflRoom, ourFactor: usePersonal ? "personal" : "room",
      marketInflated: marketInfl, platformInflated: platformInfl,
      walkAway: walkAway, rosterValue: rosterVal, buyLimit: buyLimit, pushFloor: pushFloor,
      myMaxBid: myMax, rivalCeiling: rivalCeiling, limitReason: limitReason };
  }

  // Push floor rule A (first draft, kept for comparison only): the lowest of
  // walk-away, inflated market price - $1 and the best rival max bid - $1.
  function pushFloorRuleA(row, minBid) {
    if (!(row.walkAway >= minBid) || row.marketInflated == null) return null;
    var a = Math.min(row.walkAway, Math.floor(row.marketInflated + EPS) - 1, row.rivalCeiling - 1);
    return a >= minBid ? a : null;
  }

  // state.heldFactors {market, platform}: what the draft opened with (keepers
  // counted): a multiplier, or in rooms of 10 or more {add: dollars}, which go on
  // state.prices.published (JEG-2353). The board always sets them, so Should sell, Consensus and
  // Draft site do not move with the money left (JEG-2311, Jeremy 2026-12-31:
  // "A"). Ours never uses them. Without them, as in the simulators and
  // backtests, both maps keep live inflation.
  function boardCache(state) {
    var p = state.prices, held = state.heldFactors || {};
    function room(id) {
      if (!p[id]) return null;
      var c = inflation(state, p[id]), h = held[id];
      if (h == null) return c;
      if (typeof h === "number") { c.factor = h; c.inflation = h - 1; return c; }
      c.factor = c.inflation = null; // no multiplier to show or use
      c.add = h.add; c.published = p.published[id];
      return c;
    }
    return { ours: inflation(state, p.ours || {}), market: room("market"), platform: room("platform") };
  }

  // Whole board: inflation per price, max bid per team, a row per player.
  function board(state) {
    var cache = boardCache(state);
    var maxBids = {};
    state.teams.forEach(function (t) { maxBids[t.id] = maxBid(t, state.league); });
    return { version: VERSION, inflation: cache, maxBids: maxBids,
      rows: state.available.map(function (k) { return boardRow(state, k, cache); }) };
  }

  // ------------------------------------------------------ opponent model
  // docs/draft-tool/engine.md "Push floor, thought through" and
  // research-nominations-opponents.md. Estimates only: a rival's real limit
  // is unknown, so each estimate carries a relative spread (sigma).
  var OPPONENT_DEFAULTS = {
    benchNeed: 0.6,        // need factor when only a bench slot fits him
    sigma: 0.2,            // relative spread of a rival's limit around the estimate
    platformBlend: 0.5,    // room price = market x (1 - blend) + platform x blend
    benchStuckFactor: 0.5, // our value of a bench-only player, share of his price
    targetMargin: 2,       // $ over the cost to win that makes him a target (and Bid)
    drainWeight: 0.5,      // what a rival dollar drained is worth to us (candidate C)
    stuckAllowance: 1      // most expected $ loss we accept on one push (candidate C)
  };

  // 1 when a starting slot (his position or a flex slot) is open for him,
  // benchNeed when only the bench fits, 0 when nothing does.
  function needFactor(team, pos, opts) {
    if (wouldStart(team, pos)) return 1;
    return slotCount(team.open, ["BN"]) > 0 ? (opts || OPPONENT_DEFAULTS).benchNeed : 0;
  }

  function normCdf(z) { return 0.5 * (1 + ValueModel.esErf(z / Math.SQRT2)); }

  // A rival's tendency function for one player. options.tendencyFor(key)
  // (per player: room heat, DraftTendencies.hookFor(heat, key)) wins over a
  // single options.tendency; neither = multiplier 1 for every rival.
  function tendencyOf(opts, key) {
    var fn = opts.tendencyFor ? opts.tendencyFor(key) : opts.tendency;
    return typeof fn === "function" ? fn : null;
  }

  // The room's price for a player now and every rival's estimated limit
  // (O1, Jeremy 2026-12-14: willingness = min(max bid, room price x need x
  // tendency); O2: room price = inflated market blended with the inflated
  // platform price). tendency(teamId, pos) -> multiplier (default 1).
  // Clearing = min(w1, w2 + $1): the runner-up's limit + $1, never past the
  // top rival's own limit (he will not pay more than he is willing to).
  function opponentModel(state, key, options) {
    var opts = Object.assign({}, OPPONENT_DEFAULTS, options || {});
    var league = state.league;
    var minBid = leagueShape(league).minBid;
    var c = (options && options.cache) || boardCache(state);
    var pos = state.pos[key];
    var p = state.prices;
    var m = roomPriceNow(c.market, p.market, key, minBid);
    var pl = roomPriceNow(c.platform, p.platform, key, minBid);
    var room = m != null && pl != null ? m * (1 - opts.platformBlend) + pl * opts.platformBlend : (m != null ? m : pl);
    var rivals = [];
    var tendFn = tendencyOf(opts, key);
    state.teams.forEach(function (t) {
      if (t.id === state.me) return;
      var need = needFactor(t, pos, opts);
      var mb = maxBid(t, league);
      if (need <= 0 || mb < minBid) return;
      var tend = tendFn ? tendFn(t.id, pos) : 1;
      // uncapped: his willingness before the max-bid cap (the money he would
      // need); estimate: willingness = min(max bid, uncapped).
      var uncapped = room == null ? minBid : Math.max(minBid, room * need * tend);
      rivals.push({ id: t.id, need: need, maxBid: mb, estimate: Math.min(mb, uncapped), uncapped: uncapped });
    });
    rivals.sort(function (a, b) { return b.estimate - a.estimate || b.maxBid - a.maxBid; });
    var w1 = rivals.length ? rivals[0].estimate : 0;
    var w2 = rivals.length > 1 ? rivals[1].estimate : (rivals.length ? minBid : 0);
    var clearing = rivals.length ? Math.min(w1, w2 + minBid) : null;
    // The most any rival who can roster him could bid (not the max bid of
    // the rival with the highest estimate).
    var topMax = rivals.reduce(function (m, r) { return Math.max(m, r.maxBid); }, 0);
    return { pos: pos, roomPrice: room, rivals: rivals, w1: w1, w2: w2, clearing: clearing,
      topRivalMaxBid: topMax, opts: opts };
  }

  // Our value of him to our roster as it stands: his inflated price when he
  // starts for us, benchStuckFactor of it when only the bench fits, 0 when
  // nothing fits.
  function rosterValue(state, key, _model, cache) {
    var row = boardRow(state, key, cache);
    var v = row.rosterValue;
    return { value: v, buyLimit: Math.max(0, Math.min(row.walkAway, Math.floor(v + EPS))), row: row };
  }

  // Push floor candidates for one player (engine.md "Push floor, thought
  // through"). Returns the classification (target / neutral / fade /
  // uncontested: cost to win = best rival limit + $1 against our roster
  // value), our buy limit and the push floor under each candidate:
  //   A  lowest of walk-away, market - $1, best rival max - $1 (first draft)
  //   B  our roster value: the most we are glad to own him at (buy limit)
  //   C  B, plus a bounded overreach on fades and neutrals: the bid above B
  //      that maximises drained rival dollars x drainWeight minus expected
  //      stuck loss, keeping expected loss <= stuckAllowance
  function pushFloors(state, key, options) {
    var cache = (options && options.cache) || boardCache(state);
    var model = opponentModel(state, key, Object.assign({}, options, { cache: cache }));
    var opts = model.opts;
    var minBid = leagueShape(state.league).minBid;
    var rv = rosterValue(state, key, model, cache);
    var row = rv.row;
    var me = teamById(state, state.me);
    var myMax = maxBid(me, state.league);
    var canBid = canRoster(me, model.pos) && myMax >= minBid;
    var costToWin = model.rivals.length ? model.w1 + minBid : minBid;
    var cls = !canRoster(me, model.pos) ? "no slot"
      : myMax < minBid ? "no money"
      : !model.rivals.length ? "uncontested"
      : rv.value >= costToWin + opts.targetMargin ? "target"
      : rv.value <= costToWin - opts.targetMargin ? "fade" : "neutral";
    var cap = Math.min(myMax, model.topRivalMaxBid - minBid);
    var a = pushFloorRuleA(row, minBid);
    // Buy limit: the most we pay to own him (may exceed every rival's max
    // bid: then we simply win). Push floor B: the same, but never past the
    // best rival max - $1, since above that no rival can top us and the bid
    // is a purchase, not a push.
    var base = canBid && rv.buyLimit >= minBid ? rv.buyLimit : null;
    var pushB = base == null ? null : Math.min(base, model.topRivalMaxBid - minBid);
    if (pushB != null && pushB < minBid) pushB = null;
    var cBest = base, cDetail = null;
    if (canBid && model.rivals.length && cls !== "target") {
      var sd = Math.max(1, opts.sigma * model.w1);
      var from = base == null ? 0 : base;
      var best = 0;
      for (var bid = Math.max(minBid, from + 1); bid <= cap; bid += 1) {
        var pStuck = normCdf((bid - model.w1) / sd);
        var drain = Math.max(0, bid - Math.max(from, model.w2));
        var loss = Math.max(0, bid - rv.value);
        var expLoss = pStuck * loss;
        if (expLoss > opts.stuckAllowance + EPS) break;
        var gain = (1 - pStuck) * drain * opts.drainWeight - expLoss;
        if (gain > best + EPS) { best = gain; cBest = bid; cDetail = { pStuck: pStuck, drain: drain, expectedLoss: expLoss, gain: gain }; }
      }
    }
    // C, like B, never past the best rival max bid - $1 (review of f0fcfb1).
    if (cBest != null) cBest = Math.min(cBest, model.topRivalMaxBid - minBid);
    if (cBest != null && cBest < minBid) cBest = null;
    return { key: key, classification: cls, costToWin: costToWin, clearing: model.clearing,
      w1: model.w1, w2: model.w2, rosterValue: rv.value, buyLimit: rv.buyLimit, walkAway: row.walkAway,
      pushFloor: { A: a, B: pushB, C: cBest }, candidateC: cDetail, rivals: model.rivals.length,
      roomPrice: model.roomPrice };
  }

  // Nomination plays (research-nominations-opponents.md), ranked:
  //   uncontested  a target at most one rival can chase now
  //   drain        a fade two or more needy rivals will bid past our value
  //   endgame      every rival is down to a $1-$2 max bid: our best target
  //   discovery    otherwise the priciest player we do not need to win
  // Scores are in dollars. Returns up to `limit` suggestions.
  function nominationPlays(state, options) {
    var opts = Object.assign({ limit: 3, scan: 120 }, options || {});
    var cache = boardCache(state);
    var minBid = leagueShape(state.league).minBid;
    var me = teamById(state, state.me);
    var rivalsMax = 0;
    state.teams.forEach(function (t) { if (t.id !== state.me) rivalsMax = Math.max(rivalsMax, maxBid(t, state.league)); });
    var room = state.prices.market || state.prices.ours;
    var keys = state.available.filter(function (k) { return canRoster(me, state.pos[k]); })
      .sort(function (a, b) { return (room[b] || 0) - (room[a] || 0) || (a < b ? -1 : 1); }).slice(0, opts.scan);
    var plays = [];
    keys.forEach(function (k) {
      var pf = pushFloors(state, k, Object.assign({}, opts, { cache: cache }));
      var needy = 0;
      opponentModel(state, k, Object.assign({}, opts, { cache: cache })).rivals.forEach(function (r) {
        if (r.need >= 1 && r.estimate >= pf.buyLimit) needy += 1;
      });
      if (rivalsMax <= 2 * minBid && pf.buyLimit >= minBid) {
        plays.push({ key: k, play: "endgame", score: 100 + pf.rosterValue, detail: pf });
      } else if ((pf.classification === "target" || pf.classification === "uncontested") && needy <= 1) {
        plays.push({ key: k, play: "uncontested", score: 50 + pf.rosterValue - pf.costToWin, detail: pf });
      } else if (pf.classification === "fade" && needy >= 2 && pf.clearing >= pf.buyLimit + 3) {
        plays.push({ key: k, play: "drain", score: 25 + pf.clearing - pf.buyLimit, detail: pf });
      } else if (pf.classification !== "target") {
        plays.push({ key: k, play: "discovery", score: (pf.roomPrice || 0) / 10, detail: pf });
      }
    });
    plays.sort(function (a, b) { return b.score - a.score || (a.key < b.key ? -1 : 1); });
    return plays.slice(0, opts.limit);
  }

  // ------------------------------------------------------- opponent flags
  // Four flags per available player (O1-O2, Jeremy 2026-12-14; definitions
  // from research-nominations-opponents.md section 1), plus the cheap-room
  // note. Estimates only; no visible board number reads them (Phase 2 flag,
  // JEG-1957).
  //   bid          our walk-away is at least targetMargin ($2) over the cost
  //                to win: the top rival's limit + $1 (Jeremy 2026-12-17,
  //                option C). Bid means we can actually buy him at a discount.
  //   uncontested  at most one rival has a starting need and the money for
  //                him (max bid >= his uncapped willingness)
  //   drain        two or more rivals with a starting need are willing to
  //                pay over our walk-away
  //   scarcity     rivals with a starting need at his position over the
  //                players left in the position's best tier still on the
  //                board; the flag is set over 1.0. Needs tiers
  //                (options.tiers or state.tiers, {key: n}); null without.
  //   cheapRoom    (row field, not a flag) the clearing price, the runner-up
  //                rival's limit + $1, when our walk-away is at least
  //                targetMargin over it; null otherwise. Set whether or not
  //                Bid fires: the room is cheap even when one rival will
  //                outbid us (Jeremy 2026-12-17, option C).
  // options: as opponentModel (tendency, tendencyFor), plus tiers.
  function scarcityAt(state, pos, tiers, needy) {
    if (!tiers) return null;
    var top = Infinity, left = 0;
    state.available.forEach(function (k) {
      if (state.pos[k] !== pos || tiers[k] == null) return;
      if (tiers[k] < top) { top = tiers[k]; left = 0; }
      if (tiers[k] === top) left += 1;
    });
    if (!left) return null;
    return { tier: top, left: left, needy: needy, ratio: needy / left };
  }

  function opponentFlags(state, key, options) {
    var opts = Object.assign({}, OPPONENT_DEFAULTS, options || {});
    var cache = opts.cache || boardCache(state);
    var minBid = leagueShape(state.league).minBid;
    var model = opponentModel(state, key, Object.assign({}, opts, { cache: cache }));
    var row = boardRow(state, key, cache);
    var wa = row.walkAway;
    var starters = model.rivals.filter(function (r) { return r.need >= 1; });
    var withMoney = starters.filter(function (r) { return r.maxBid + EPS >= r.uncapped; }).length;
    var overUs = starters.filter(function (r) { return r.estimate > wa + EPS; }).length;
    var costToWin = model.rivals.length ? model.w1 + minBid : minBid;
    var clearing = model.clearing == null ? minBid : model.clearing;
    var tiers = opts.tiers || state.tiers || null;
    var sc = opts.scarcityByPos && model.pos in opts.scarcityByPos ? opts.scarcityByPos[model.pos]
      : scarcityAt(state, model.pos, tiers, starters.length);
    return { key: key, pos: model.pos, roomPrice: model.roomPrice, clearing: model.clearing,
      costToWin: costToWin, w1: model.w1, w2: model.w2, walkAway: wa,
      rivals: model.rivals.length, startingNeed: starters.length, startingNeedWithMoney: withMoney,
      willingOverWalkAway: overUs, scarcity: sc,
      cheapRoom: wa + EPS >= clearing + opts.targetMargin ? clearing : null,
      flags: {
        bid: wa >= minBid && wa + EPS >= costToWin + opts.targetMargin,
        uncontested: withMoney <= 1,
        drain: overUs >= 2,
        scarcity: !!sc && sc.ratio > 1 + EPS
      } };
  }

  // Flags for every available player, sharing one inflation cache and one
  // scarcity per position. -> {key: opponentFlags row}
  function opponentBoard(state, options) {
    var opts = Object.assign({}, options || {});
    var cache = opts.cache || boardCache(state);
    var tiers = opts.tiers || state.tiers || null;
    var byPos = {};
    if (tiers) {
      var minBid = leagueShape(state.league).minBid;
      SKILL_POSITIONS.forEach(function (ps) {
        var needy = 0;
        state.teams.forEach(function (t) {
          if (t.id !== state.me && needFactor(t, ps) >= 1 && maxBid(t, state.league) >= minBid) needy += 1;
        });
        byPos[ps] = scarcityAt(state, ps, tiers, needy);
      });
    }
    var out = {};
    var rowOpts = Object.assign({}, opts, { cache: cache, scarcityByPos: tiers ? byPos : null });
    state.available.forEach(function (k) { out[k] = opponentFlags(state, k, rowOpts); });
    return out;
  }

  var DraftEngine = {
    VERSION: VERSION,
    SCORING_PRESETS: SCORING_PRESETS,
    VEGAS_MARKETS: VEGAS_MARKETS,
    fantasyPoints: fantasyPoints,
    tePremiumPoints: tePremiumPoints,
    TE_PREMIUM_KEY: TE_PREMIUM_KEY,
    CARRY_KEY: CARRY_KEY,
    FLEX_ELIGIBLE: FLEX_ELIGIBLE,
    STARTING_SLOTS: STARTING_SLOTS,
    hasNarrowFlex: hasNarrowFlex,
    fillLineup: fillLineup,
    _valueBuild: valueBuild,
    vegasStatLine: vegasStatLine,
    leagueShape: leagueShape,
    pipelineSetting: pipelineSetting,
    preseasonLineup: preseasonLineup,
    SOURCE_LABELS: SOURCE_LABELS,
    mergeStatLine: mergeStatLine,
    vegasScaleFactors: vegasScaleFactors,
    scaleVegas: scaleVegas,
    ddfDraftValues: ddfDraftValues,
    pricesFromWeights: pricesFromWeights,
    ourPrices: ourPrices,
    boardPrices: boardPrices, MIN_FACTOR_N: MIN_FACTOR_N, STAT_TYPE: STAT_TYPE,
    marketFallbackValues: marketFallbackValues,
    rescaleDollars: rescaleDollars,
    roomPrices: roomPrices,
    openingDollars: openingDollars,
    rankImpliedDollars: rankImpliedDollars,
    blendDollars: blendDollars,
    snakeRanks: snakeRanks,
    canRoster: canRoster,
    noRivalLeft: noRivalLeft,
    maxBid: maxBid,
    inflation: inflation,
    inflatedPrice: inflatedPrice,
    boardRow: boardRow,
    pushFloorRuleA: pushFloorRuleA,
    board: board,
    boardCache: boardCache,
    OPPONENT_DEFAULTS: OPPONENT_DEFAULTS,
    needFactor: needFactor,
    opponentModel: opponentModel,
    rosterValue: rosterValue,
    pushFloors: pushFloors,
    nominationPlays: nominationPlays,
    opponentFlags: opponentFlags,
    opponentBoard: opponentBoard
  };
  root.DraftEngine = DraftEngine;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftEngine;
})(typeof globalThis !== "undefined" ? globalThis : this);
