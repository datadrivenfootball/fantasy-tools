// Shared value model for the trade-value chart.
//
// Why this file exists: the curve widget and the player table each carried
// their OWN copy of the role map, the fixed-pie normalisation and the roster
// allocation. Two implementations of one invariant drift, and nothing catches
// it because each stays internally consistent. They had already drifted --
// the table rendered Jahmyr Gibbs at 76.5 for the ESPN leg while the curve
// above it peaked at 69.5 for the same source, on the same page load.
//
// Everything here is PURE: no module state, no DOM, no closures over league
// settings. Callers pass what they have. That is what makes the two callers
// testable against each other (see the divergence test), which is the only
// thing that keeps them from drifting again.
//
// Ordering note: player order comes from the ACTIVE LOCK, never from a
// preseason consensus rank. A positional rank is not an overall ordering --
// four players share rank 1 -- so using it put the QB1 at x=1 ahead of the
// RB1, which read as "Josh Allen is the most valuable asset in fantasy".
(function (root) {
  "use strict";

  var POSITION_ORDER = ["QB", "RB", "WR", "TE"];
  var DEFAULT_FLEX_ELIGIBLE = ["RB", "WR", "TE"];
  // Minimum shared players before a source may be anchored on the shared set.
  var MIN_SHARED_FOR_PIE = 40;

  function sourceComboKey(source, scoring, teams, qbSlots) {
    var score = {ppr: "full", full: "full", half_ppr: "half", half: "half",
      standard: "standard"}[scoring];
    if (!score || !Number.isInteger(teams) || teams <= 0) return null;
    var key = score + "_" + teams;
    if (source === "fantasycalc" || source === "fantasycalc_adjusted") {
      var qb = qbSlots;
      if (qb !== 1 && qb !== 2) return null;
      key += "_qb" + qb;
    }
    // Exact identity only: never borrow another league size or QB grain.
    return key;
  }

  // JEG332-SUPERFLEX-FLEX (Jeremy 2026-10-08, option A): superflex is a
  // DEDICATED roster slot (shape.SUPERFLEX = slots per team, 0 or 1 on the
  // page), filled after the dedicated slots and before FLEX by the best
  // remaining player with QBs eligible. It no longer widens FLEX: FLEX stays
  // RB/WR/TE. (Before 2026-10-08 SUPERFLEX was a flag that made QB eligible
  // for every FLEX slot; no control could set it.)
  var SUPERFLEX_ELIGIBLE = ["QB", "RB", "WR", "TE"];

  function superflexCount(shape) {
    var n = Math.floor(Number(shape && shape.SUPERFLEX) || 0);
    return n > 0 ? n : 0;
  }

  // JEG-1365 (Jeremy 2026-10-29, audit decision 9 A): a published chart's own
  // superflex / 2-QB values (native_superflex) price a league with a
  // superflex slot or 2+ dedicated QB slots. Seat counts are unchanged.
  function usesSuperflexValues(shape) {
    return superflexCount(shape) > 0 || Math.floor(Number(shape && shape.QB) || 0) >= 2;
  }

  // JEG-1366 (Jeremy 2026-10-30, pick A): a league with 2+ dedicated QB
  // slots and no superflex slot takes its QB share of the pie from its own
  // points above the 2-QB replacement level (the projections' QB weights),
  // not the charts' superflex-market share. A superflex league is unchanged.
  // JEG-1569: which sources set DDF Value's position split (VP-4). The live
  // default is "all"; "charts" is the trade charts only (Jeremy 2026-11-07,
  // option A; the default flips only on his go). A run picks it with
  // setting.ddf_split, or engine-locally with the global DDF_VALUE_SPLIT
  // (Node: the DDF_VALUE_SPLIT environment variable, as the Python reference).
  var DDF_VALUE_SPLIT_DEFAULT = "charts";  // JEG-1569 flip (Jeremy's go: "Flip all now.", 2026-11-09 CT; "Flip now", 2026-11-11)
  var DDF_VALUE_SPLITS = ["all", "charts"];
  // JEG-2063 (Jeremy, 2026-12-22, "Under 2 charts"): DDF Value (blended)
  // averages the trade charts only while at least this many are current (in I
  // and not on a red hold; the week view already left out a chart on an older
  // week). Under it, DDF Value is the projections version (the current
  // projections, the same DDF weights) and says so. Twins:
  // value_reference.MIN_CURRENT_CHARTS, spec_reference MIN_CURRENT_CHARTS.
  var MIN_CURRENT_CHARTS = 2;
  // "charts" | "projections": the family DDF Value averages, given the current
  // (in I, not hidden) chart and projection counts. With no current projection
  // the charts stay (a projections fallback would leave every value blank).
  function vpDdfBasis(currentCharts, currentProjections) {
    return currentCharts < MIN_CURRENT_CHARTS && currentProjections > 0 ? "projections" : "charts";
  }
  function vpDdfSplit(setting) {
    var asked = setting && setting.ddf_split;
    if (DDF_VALUE_SPLITS.indexOf(asked) >= 0) return asked;
    var local = typeof globalThis !== "undefined" ? globalThis.DDF_VALUE_SPLIT : undefined;
    if (DDF_VALUE_SPLITS.indexOf(local) >= 0) return local;
    // Under Node only (test runners): the same env var the Python reference reads. Never under Deno, so a
    // Supabase secret cannot move get-values off the page's split; get-values passes setting.ddf_split.
    var underNode = typeof Deno === "undefined" && typeof process !== "undefined" && process.versions &&
      process.versions.node && process.env;
    var env = underNode ? process.env.DDF_VALUE_SPLIT : undefined;
    if (DDF_VALUE_SPLITS.indexOf(env) >= 0) return env;
    return DDF_VALUE_SPLIT_DEFAULT;
  }

  function usesTwoQbNativeShare(shape) {
    return superflexCount(shape) === 0 && Math.floor(Number(shape && shape.QB) || 0) >= 2;
  }

  function flexEligible(shape) {
    return DEFAULT_FLEX_ELIGIBLE.slice();
  }

  // Stable, preseason-free tiebreak. Values decide order; this only settles
  // exact ties so the ordering is deterministic across reloads and callers.
  function stableTiebreak(a, b) {
    if (!a || !b) return 0;
    return String(a.name || "").localeCompare(String(b.name || ""))
      || (Number(a.player_key) - Number(b.player_key));
  }

  // ---------------------------------------------------------------------
  // JEG-702 (Jeremy 2026-10-16, Q1: "Both: point the checks at the live
  // engine and retire the unused code."): the browser port of the
  // published-chart value-above-waivers translation (translatePublishedVorp,
  // positionalMaxForSetup, imputeExtension and their helpers) had no caller on
  // the page after JEG-482 / JEG-508 and was removed. The server translation
  // (pipelines/vorp_translation/unified.py) stays: its grains are a record.
  // The 2-QB direction check now runs on the value pipeline
  // (tests/test_two_qb_direction.py).

  // Highest-averages (D'Hondt) seat allocation, used by the value pipeline's
  // bench seats (VP-2.2d, vpBenchSeats). Ties go to the first position in
  // POSITION_ORDER (Python max() keeps the first).
  function apportionSlots(weights, total) {
    if (!(total >= 0) || Math.floor(total) !== total) {
      throw new Error("slot total must be a nonnegative integer");
    }
    POSITION_ORDER.forEach(function (pos) {
      var w = weights[pos];
      if (w !== undefined && (!isFinite(w) || w < 0)) {
        throw new Error("allocation weights must be finite and nonnegative");
      }
    });
    var result = {};
    POSITION_ORDER.forEach(function (pos) { result[pos] = 0; });
    var eligible = POSITION_ORDER.filter(function (pos) { return (weights[pos] || 0) > 0; });
    if (total && !eligible.length) throw new Error("positive slot total requires positive weights");
    for (var i = 0; i < total; i += 1) {
      var best = null, bestScore = -Infinity;
      eligible.forEach(function (pos) {
        var score = weights[pos] / (result[pos] + 1);
        if (score > bestScore) { best = pos; bestScore = score; }
      });
      result[best] += 1;
    }
    return result;
  }

  // ---------------------------------------------------------------------
  // League-settings engine for published charts (league-settings-001).
  //
  // The backend saves ONE setup per scoring: 12 teams, standard roster.
  // isSavedSetup says whether the reader's league is that setup. Every
  // published chart value at any setting comes from runValuePipeline
  // (JEG-508, VP-6.4: the chart's natives times one factor). The browser
  // derivation that preceded it (derivePublishedSetup, league-settings-001/6)
  // and the batch published views (derivePublishedViews,
  // published-views-001/3) were retired by JEG-539.
  var SAVED_SETUP_TEAMS = 12;
  var SAVED_SETUP_SHAPE = {QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BENCH: 7};

  function isSavedSetup(teams, shape) {
    if (Number(teams) !== SAVED_SETUP_TEAMS) return false;
    shape = shape || {};
    if (superflexCount(shape)) return false;
    return Object.keys(SAVED_SETUP_SHAPE).every(function (key) {
      return Number(shape[key]) === SAVED_SETUP_SHAPE[key];
    });
  }

  // DDF Composite Value (JEG-455 / JEG-471, Jeremy 2026-10-08): the
  // equal-weight mean of a player's finite values on the included series.
  // A series that does not price him is left out, never counted as 0; a
  // real 0 (ESPN lists him at 0, GAP-025) is a finite value and counts.
  // values: {seriesKey: number|null}; keys: the included series, in order.
  // Returns {value: mean or null when no included series prices him,
  // count, used: the keys that went into the mean}.
  function compositeValue(values, keys) {
    var used = [];
    var sum = 0;
    (keys || []).forEach(function (key) {
      var v = values ? values[key] : null;
      if (typeof v !== "number" || !isFinite(v)) return;
      used.push(key);
      sum += v;
    });
    return { value: used.length ? sum / used.length : null, count: used.length, used: used };
  }

  // ===================================================================
  // Value Pipeline (source-neutral), docs/methodology.md "Value Pipeline
  // (source-neutral, 2026-10-09)", VP-0..VP-8. JEG-508.
  //
  // One pure function, runValuePipeline(input), turns every source's natives
  // at one league setting into value above waivers, Adjusted values, DDF
  // Value (three versions), Indexed values and tiers. No source has a
  // special role: ESPN is a projection like CBS ROS and Razzball. The widget
  // feeds it the natives it has loaded and reads every number it shows from
  // the result; tests/test_value_pipeline_engine.py pins it to the worked
  // example (tests/fixtures/value_pipeline_worked_example.json) to 1e-6.
  //
  // input = {
  //   setting: {teams, slots: {QB,RB,WR,TE}, flex, superflex, bench_per_team,
  //             bench_share (optional; 0.15 default), position_shares
  //             (optional {pos: share}), pie_basis (optional; "per_team"
  //             default = budget_per_team x teams, "per_slot_28" = the old
  //             28 x teams x starting slots, JEG-1745), budget_per_team
  //             (optional; 200)},
  //   players: {key: {pos, name?}},
  //   sources: {key: {family: "projection"|"chart", status: "included" |
  //             <exclusion reason>, values: {playerKey: native}, label?}},
  //   included: [keys] (optional; overrides status, used for the prior week
  //             so both weeks share one I, VP-8),
  //   compositeInputs: [keys] (optional; the reader's selection, VP-1.5),
  //   basisConfig: {mode: "default"|"single"|"blend", source?, sources?,
  //             weights?: {key: integer percent}} (optional; JEG-1044, the
  //             reader's value basis, VP-6.3; null/default = today's
  //             equal-weight projections, byte-identical),
  //   pie: number (optional; VP-8 prior week reuses the current pie)
  // }
  // Player keys are numeric strings; every output map is keyed by String(key).
  // ===================================================================
  var VALUE_PIPELINE_VERSION = "value-pipeline/2";
  // JEG-630: market bench ratios from config/market_bench.json (frozen,
  // Jeremy 2026-10-10). Convention rule 1: bench weight = starters * ratio,
  // then D'Hondt. Replaces the hardcoded VP_BENCH_MIX_12 {10,27,33,10}.
  var MARKET_BENCH_RATIOS = {
    one_qb: {QB: 0.88, RB: 0.83, WR: 1.03, TE: 0.40},
    two_qb: {QB: 0.28, RB: 0.69, WR: 0.85, TE: 0.44}
  };
  var VP_IMPUTE_MIN_FIT = 3;
  var VP_ESTIMATE_FIT_N = 10;
  var VP_DEFAULT_BENCH_SHARE = 0.15;
  var VP_PIE_PER_STARTING_SLOT = 28;
  // JEG-1745 (Jeremy, 2026-12-09): "in a 12 team league, the whole pie is
  // 12 x 200". The default pie is $200 per team; "per_slot_28" keeps the old
  // OC-1 total (28 x teams x starting slots) to reproduce earlier results.
  // A pure scale: every value is the old one times 200 / (28 x starters).
  var VP_PIE_BASIS_PER_SLOT = "per_slot_28";
  var VP_PIE_BASIS_PER_TEAM = "per_team";
  var VP_DEFAULT_PIE_BASIS = VP_PIE_BASIS_PER_TEAM;
  var VP_BUDGET_PER_TEAM = 200;

  function vpPieTotal(teams, startingSlots, basis, budgetPerTeam) {
    var b = basis || VP_DEFAULT_PIE_BASIS;
    if (b === VP_PIE_BASIS_PER_SLOT) return VP_PIE_PER_STARTING_SLOT * teams * startingSlots;
    if (b === VP_PIE_BASIS_PER_TEAM) {
      return (Number.isFinite(budgetPerTeam) ? budgetPerTeam : VP_BUDGET_PER_TEAM) * teams;
    }
    throw new Error("unknown pie basis " + b);
  }
  var VP_FLEX_ELIGIBLE = ["RB", "WR", "TE"];
  var VP_ROLES = ["starter", "bench"];

  function vpGroupKey(pos, role) { return pos + "|" + role; }

  function vpEmptyGroups() {
    var out = {};
    POSITION_ORDER.forEach(function (pos) {
      VP_ROLES.forEach(function (role) { out[vpGroupKey(pos, role)] = 0; });
    });
    return out;
  }

  function vpPosIndex(pos) { return POSITION_ORDER.indexOf(pos); }

  // round_half_up for the bench seat total (VP-2.2d).
  function vpRoundHalfUp(x) { return Math.floor(x + 0.5); }

  // VP-2.2d: D'Hondt bench seats via roster convention (market bench ratios,
  // JEG-630). weight_p = starters_p * backups_per_starter_p, then D'Hondt
  // over POSITION_ORDER. Ties to position order (earliest wins).
  // slots: {QB:n, RB:n, WR:n, TE:n} dedicated per team.
  // opts.superflex: true when the roster has a superflex slot.
  // opts.flexFilled: optional {pos: count} of flex starters already assigned.
  function vpBenchSeats(slots, teams, benchPerTeam, opts) {
    opts = opts || {};
    var key = (opts.superflex || ((slots && slots.QB) || 1) >= 2) ? "two_qb" : "one_qb";
    var ratios = MARKET_BENCH_RATIOS[key];
    var ff = opts.flexFilled || {};
    var weights = {};
    POSITION_ORDER.forEach(function (pos) {
      var starters = ((slots && slots[pos]) || 0) + (ff[pos] || 0);
      weights[pos] = starters * (ratios[pos] || 0);
    });
    return apportionSlots(weights, vpRoundHalfUp(teams * benchPerTeam));
  }

  function vpNumKey(a, b) { return Number(a) - Number(b); }

  // JEG-1188: per-position league counts and the replacement line from a
  // loaded league's rosters, at one of two levels (Jeremy, 2026-10-29: "we
  // focus on vorp, let other managers make stupid decisions and capitalize").
  //   "ddf" (default): pure value over replacement. Replacement is the
  //     league's best available player at the position, the first player in
  //     the order no team holds (IR and taxi players are held). His index is
  //     the replacement line and can sit inside the starter line; bench counts
  //     the players above replacement beyond the starters, not bench seats.
  //   "market": the league's active depth. held = players in the order on a
  //     team and not in an IR or taxi slot; bench = held - starters (floor 0),
  //     line at starters + bench. Feeds the other side only.
  // `rostered`: every key on a team; `reserve`: keys in IR or taxi slots.
  // Keys compare as strings. Mirrors roster_convention.league_depth.
  var VP_BENCH_LEVELS = ["ddf", "market"];
  var VP_LEAGUE_DEPTH_FIELDS = ["replacement", "replacement_key", "held", "reserve", "bench_basis",
    "modeled_starters"];
  function vpLeagueDepth(starters, orders, rostered, level, reserve) {
    var lvl = level == null ? "ddf" : level;
    if (VP_BENCH_LEVELS.indexOf(lvl) === -1) throw new Error("bench level must be ddf or market, got " + lvl);
    var held = {}, res = {};
    rostered.forEach(function (k) { held[String(k)] = true; });
    (reserve || []).forEach(function (k) { res[String(k)] = true; });
    var out = {};
    POSITION_ORDER.forEach(function (pos) {
      var order = orders[pos] || [];
      var s = starters[pos] || 0;
      var free = order.length, nHeld = 0, nRes = 0;
      for (var i = 0; i < order.length; i += 1) {
        var k = String(order[i].key);
        if (res[k]) nRes += 1;
        else if (held[k]) nHeld += 1;
        else if (free === order.length) free = i;
      }
      var bench, line, basis;
      if (lvl === "ddf") { bench = Math.max(0, free - s); line = free; basis = "above_replacement"; }
      else { bench = Math.max(0, nHeld - s); line = s + bench; basis = "rostered_depth"; }
      out[pos] = { bench: bench, replacement: line,
        replacement_key: free < order.length ? String(order[free].key) : null,
        held: nHeld, reserve: nRes, best_free_index: free, bench_basis: basis };
    });
    return out;
  }
  // JEG-1249: `orders` kept to the players held on active roster spots. The
  // market level fills its starters from these, so a position the league
  // holds fewer players at shows a shortage, never invented holdings.
  // Mirrors roster_convention.market_order.
  function vpMarketOrder(orders, rostered, reserve) {
    var held = {}, res = {};
    (reserve || []).forEach(function (k) { res[String(k)] = true; });
    rostered.forEach(function (k) { if (!res[String(k)]) held[String(k)] = true; });
    var out = {};
    Object.keys(orders).forEach(function (pos) {
      out[pos] = (orders[pos] || []).filter(function (r) { return held[String(r.key)]; });
    });
    return out;
  }
  // JEG-1249: the ddf level's waiver row in one source's work order: the
  // replacement player's own row, else the source's own best free player
  // (first row no team holds; IR and taxi count as held), else -1 (the
  // caller's insufficient_coverage path). Mirrors
  // roster_convention.replacement_waiver_index.
  function vpReplacementWaiverIndex(work, replacementKey, rostered) {
    var i;
    if (replacementKey != null) {
      for (i = 0; i < work.length; i += 1) if (String(work[i].key) === String(replacementKey)) return i;
    }
    var held = {};
    (rostered || []).forEach(function (k) { held[String(k)] = true; });
    for (i = 0; i < work.length; i += 1) if (!held[String(work[i].key)]) return i;
    return -1;
  }
  function vpLeagueBench(starters, orders, rostered, level, reserve) {
    var d = vpLeagueDepth(starters, orders, rostered, level, reserve);
    var out = {};
    POSITION_ORDER.forEach(function (pos) { out[pos] = d[pos].bench; });
    return out;
  }

  // JEG-1188: a loaded league may set replacement only when its rosters are
  // complete, matched and fresh; any reason keeps the modeled line. input:
  // {teamsExpected, startingSlotsPerTeam, now, maxAgeMs?, teams: [{id,
  // players: [{key, slot?}] (valued players only), unresolved, loadedAt}]}.
  // Returns {ok, reasons, rostered, reserve}. Mirrors
  // roster_convention.league_completeness.
  var VP_RESERVE_SLOTS = ["IR", "IR+", "IR-R", "IL", "RES", "RESERVE", "TAXI", "NA"];
  var VP_ROSTER_MAX_AGE_MS = 7 * 24 * 3600 * 1000;
  var VP_COMPLETENESS_REASONS = ["team_count", "empty_team", "short_roster", "duplicate_owner", "unresolved",
    "no_timestamp", "stale"];
  function vpIsReserveSlot(slot) {
    return slot != null && VP_RESERVE_SLOTS.indexOf(String(slot).trim().toUpperCase()) !== -1;
  }
  function vpLeagueCompleteness(input) {
    var teams = input.teams || [];
    var maxAge = vpFinite(input.maxAgeMs) ? input.maxAgeMs : VP_ROSTER_MAX_AGE_MS;
    var found = {};
    if (teams.length !== Number(input.teamsExpected)) found.team_count = true;
    var owner = {}, rostered = {}, reserve = {};
    teams.forEach(function (t) {
      var players = t.players || [];
      if (!players.length) found.empty_team = true;
      var active = players.filter(function (p) { return !vpIsReserveSlot(p.slot); }).length;
      if (active < Number(input.startingSlotsPerTeam)) found.short_roster = true;
      players.forEach(function (p) {
        var k = String(p.key);
        if (Object.prototype.hasOwnProperty.call(owner, k) && owner[k] !== String(t.id)) found.duplicate_owner = true;
        owner[k] = String(t.id);
        rostered[k] = true;
        if (vpIsReserveSlot(p.slot)) reserve[k] = true;
      });
      // null = not recorded (a league saved before JEG-1188): unknown, so not matched.
      if (t.unresolved == null || !(Number(t.unresolved) <= 0)) found.unresolved = true;
      if (!vpFinite(t.loadedAt) || t.loadedAt <= 0) found.no_timestamp = true;
      else if (input.now - t.loadedAt > maxAge) found.stale = true;
    });
    var reasons = VP_COMPLETENESS_REASONS.filter(function (r) { return found[r]; });
    return { ok: !reasons.length, reasons: reasons, rostered: Object.keys(rostered).sort(),
      reserve: Object.keys(reserve).sort() };
  }

  // JEG-1047 (Jeremy, 2026-10-29: "A"): a projection source's waiver line is
  // the mean of the 7 players around the first non-rostered seat (work[N]),
  // clipped to the list (N = 0: the top up to 4). Its own copy, not a call to
  // RosterConvention.waiverBandLine: tests/test_waiver_band_line.py checks this
  // function through runValuePipeline against roster_convention.waiver_band_line,
  // the Python reference and the spec reference (JEG-1244).
  var VP_WAIVER_BAND_HALF_WIDTH = 3;
  function vpWaiverBand(work, N) {
    var lo = Math.max(0, N - VP_WAIVER_BAND_HALF_WIDTH);
    var hi = Math.min(work.length, N + VP_WAIVER_BAND_HALF_WIDTH + 1);
    var sum = 0;
    for (var i = lo; i < hi; i++) sum += work[i].native;
    return sum / (hi - lo);
  }

  // JEG-1121: the usage discount of the k-th bench candidate at a position,
  // c^(1 + floor(k / t1)) with c = starters_per_team × (bye_rate + miss_rate)
  // and t1 = round(2 × c × teams). Returns disc(pos, k). Mirrors
  // roster_convention.vorp_bench_discount.
  // miss rates (from lineup_parameters.json, rounded for Python parity)
  var VORP_MISS = {QB: 0.12, RB: 0.14, WR: 0.11, TE: 0.15};
  var VORP_BYE = 1.0 / 17.0;
  function vpVorpBenchDiscount(starters, teams) {
    var c = {}, t1 = {};
    POSITION_ORDER.forEach(function (pos) {
      c[pos] = ((starters[pos] || 0) / teams) * (VORP_BYE + (VORP_MISS[pos] || 0.12));
      // t1[pos] = round(2 × coverage_rate × teams): tier-1 boundary.
      t1[pos] = Math.max(1, Math.round(2.0 * c[pos] * teams));
    });
    return function (pos, k) { return Math.pow(c[pos], 1 + Math.floor(k / (t1[pos] || 1))); };
  }

  function vpCounts(m) {
    var out = {};
    POSITION_ORDER.forEach(function (pos) { out[pos] = Math.trunc(Number((m || {})[pos]) || 0); });
    return out;
  }

  // JEG-1335 (JEG-1333 option B; Jeremy, 2026-10-29 "Go with B", 2026-10-30
  // "Letter A"): flex seats, and with no league loaded the bench seats too,
  // are shared by the players near the cutoff. Each candidate holds
  // Phi((score - tau) / sigma) of a seat, tau set so the shares fill the
  // seats; the fractional counts become a weighted mix of whole allocations
  // (systematic rounding), the pipeline runs once per allocation and every
  // value is weight-averaged. sigma (mean PPG) = 0 is today's hard rule.
  // These are the seat functions of fractional-seats.js (JEG-1334), kept here
  // because the page, the edge functions and the headless check load this one
  // file; tests/test_fractional_seats_engine.py holds the copies equal.
  var VP_SEAT_SIGMA = 0.75;
  var VP_SEAT_PRUNE = 1e-3;
  var VP_SEAT_BISECT = 200;

  function vpSeatAdd(out, p, v) { out[p] = (out[p] || 0) + v; }

  // items: [[pos, score, sigma]] in tie-break order. Returns {pos: seats}.
  function vpSoftSelect(items, n) {
    var out = {};
    n = Math.trunc(n);
    if (n <= 0 || !items.length) return out;
    var i;
    if (n >= items.length) {
      for (i = 0; i < items.length; i += 1) vpSeatAdd(out, items[i][0], 1);
      return out;
    }
    var allZero = true, anyZero = false, gmax = -Infinity, smin = Infinity, smax = -Infinity;
    for (i = 0; i < items.length; i += 1) {
      var g = +items[i][2], sc = +items[i][1];
      if (g > 0) allZero = false; else anyZero = true;
      if (g > gmax) gmax = g;
      if (sc < smin) smin = sc;
      if (sc > smax) smax = sc;
    }
    if (allZero) {
      var ranked = items.map(function (_x, j) { return j; });
      ranked.sort(function (a, b) {
        var d = (+items[b][1]) - (+items[a][1]);
        return d !== 0 ? d : a - b;
      });
      for (i = 0; i < n; i += 1) vpSeatAdd(out, items[ranked[i]][0], 1);
      return out;
    }
    if (anyZero) throw new Error("vpSoftSelect: sigma must be all zero or all positive");
    var lo = smin - 50 * gmax - 1, hi = smax + 50 * gmax + 1, tau, tot;
    for (var it = 0; it < VP_SEAT_BISECT; it += 1) {
      tau = 0.5 * (lo + hi);
      if (tau <= lo || tau >= hi) break;  // the interval can't shrink further
      tot = 0;
      for (i = 0; i < items.length; i += 1) tot += esPhi((+items[i][1] - tau) / (+items[i][2]));
      if (tot > n) lo = tau; else hi = tau;
    }
    tau = 0.5 * (lo + hi);
    for (i = 0; i < items.length; i += 1) vpSeatAdd(out, items[i][0], esPhi((+items[i][1] - tau) / (+items[i][2])));
    tot = 0;
    var keys = Object.keys(out);
    // Sum in insertion order, as Python does.
    for (i = 0; i < keys.length; i += 1) tot += out[keys[i]];
    if (tot <= 0) return out;
    var scaled = {};
    for (i = 0; i < keys.length; i += 1) scaled[keys[i]] = out[keys[i]] * n / tot;
    return scaled;
  }

  // Fractional counts (summing to a whole number) to [[weight, counts]].
  function vpDecompose(frac) {
    var positions = POSITION_ORDER;
    var fl = {}, f = {}, tot = 0, p, j;
    positions.forEach(function (q) {
      var v = +(frac[q] || 0);
      fl[q] = Math.floor(v + 1e-12);
      f[q] = Math.max(0, v - fl[q]);
    });
    for (j = 0; j < positions.length; j += 1) tot += f[positions[j]];
    var k = Math.floor(tot + 0.5);
    if (k === 0) return [[1, Object.assign({}, fl)]];
    var scale = k / tot, ends = {}, c = 0;
    for (j = 0; j < positions.length; j += 1) {
      p = positions[j];
      ends[p] = [c, c + f[p] * scale];
      c += f[p] * scale;
    }
    var set = {0: 0, 1: 1};
    positions.forEach(function (q) { set[ends[q][0] % 1] = ends[q][0] % 1; set[ends[q][1] % 1] = ends[q][1] % 1; });
    var pts = Object.keys(set).map(function (key) { return set[key]; }).sort(function (a, b) { return a - b; });
    var got = {}, order = [];
    for (j = 0; j + 1 < pts.length; j += 1) {
      var u0 = pts[j], u1 = pts[j + 1];
      if (u1 - u0 < 1e-12) continue;
      var u = 0.5 * (u0 + u1), sel = Object.assign({}, fl);
      positions.forEach(function (q) {
        var a = ends[q][0], b = ends[q][1];
        for (var m = 0; m < k; m += 1) {
          if (a <= u + m && u + m < b) { sel[q] += 1; break; }
        }
      });
      var key = positions.map(function (q) { return sel[q]; }).join(",");
      if (!(key in got)) { got[key] = 0; order.push(key); }
      got[key] += u1 - u0;
    }
    return order.map(function (key) {
      var parts = key.split(",").map(Number), counts = {};
      positions.forEach(function (q, idx) { counts[q] = parts[idx]; });
      return [got[key], counts];
    });
  }

  function vpHardBench(remaining, score, totalBench, disc) {
    var counts = {};
    POSITION_ORDER.forEach(function (p) { counts[p] = 0; });
    for (var seat = 0; seat < Math.max(0, Math.trunc(totalBench)); seat += 1) {
      var best = -1e18, winner = null;
      for (var j = 0; j < POSITION_ORDER.length; j += 1) {
        var p = POSITION_ORDER[j], cands = remaining[p] || [], k = counts[p];
        if (k >= cands.length) continue;
        var eff = Math.max(0, +(score[cands[k]] || 0)) * disc(p, k);
        if (eff > best || (eff === best && winner !== null && vpPosIndex(p) < vpPosIndex(winner))) {
          best = eff; winner = p;
        }
      }
      if (winner === null || best <= 0) break;
      counts[winner] += 1;
    }
    return counts;
  }

  // fractional_seats.allocation_mix: [[weight, {pos: {flex, bench}}]].
  function vpSeatMix(o) {
    var t = Math.trunc(o.teams), d = o.dedicated, sf = o.superflex, sigma = +o.sigma;
    var order = o.order, score = o.score;
    var fitems = [];
    POSITION_ORDER.forEach(function (p) {
      if (o.flexEligible.indexOf(p) < 0) return;
      (order[p] || []).forEach(function (id, idx) {
        if (idx >= d[p] + sf[p]) fitems.push([vpPosIndex(p), id, p]);
      });
    });
    fitems.sort(function (a, b) { return a[0] - b[0] || vpNumKey(a[1], b[1]); });
    var items = fitems.map(function (x) { return [x[2], +score[x[1]], sigma]; });
    var fxf = vpSoftSelect(items, Math.trunc(o.flexSeats));
    var fxIn = {};
    POSITION_ORDER.forEach(function (p) { fxIn[p] = fxf[p] || 0; });
    var out = [];
    vpDecompose(fxIn).forEach(function (fv) {
      var wv = fv[0], fx = fv[1], starters = {}, remaining = {};
      POSITION_ORDER.forEach(function (p) {
        starters[p] = d[p] + sf[p] + fx[p];
        remaining[p] = (order[p] || []).slice(starters[p]);
      });
      var disc = vpVorpBenchDiscount(starters, t), verts;
      if (!o.softBench || !(sigma > 0)) {
        verts = [[1, vpHardBench(remaining, score, o.benchSeats, disc)]];
      } else {
        var bitems = [];
        POSITION_ORDER.forEach(function (p) {
          remaining[p].forEach(function (id, k) {
            var dk = +disc(p, k), eff = Math.max(0, +(score[id] || 0)) * dk;
            if (eff > 0 && dk > 0) bitems.push([p, eff, sigma * dk]);
          });
        });
        var nb = Math.min(Math.trunc(o.benchSeats), bitems.length);
        var bf = vpSoftSelect(bitems, nb), bIn = {};
        POSITION_ORDER.forEach(function (p) { bIn[p] = bf[p] || 0; });
        verts = vpDecompose(bIn);
      }
      verts.forEach(function (bv) {
        var a = {};
        POSITION_ORDER.forEach(function (p) {
          a[p] = { flex: fx[p], bench: Math.trunc(bv[1][p] || 0) };
        });
        out.push([wv * bv[0], a]);
      });
    });
    var kept = out.filter(function (x) { return x[0] >= VP_SEAT_PRUNE; });
    if (!kept.length) kept = [out.reduce(function (m, x) { return x[0] > m[0] ? x : m; })];
    var tot = 0;
    kept.forEach(function (x) { tot += x[0]; });
    return kept.map(function (x) { return [x[0] / tot, x[1]]; });
  }

  function vpSeatSigma(setting) {
    var v = setting.seat_sigma;
    return vpFinite(v) ? v : VP_SEAT_SIGMA;
  }

  // VP-2.2 with fractional seats: [[weight, allocation]], weights summing to
  // 1, each allocation vpAllocate's shape. Flex is fractional everywhere; the
  // bench only with no league loaded and the VORP bench rule (a loaded
  // league's bench comes from its rosters, the D'Hondt bench from the flex
  // split, per vertex). Superflex keeps the hard rule. Mirrors
  // value_reference.allocation_mix.
  function vpAllocationMix(orders, setting) {
    var base = vpAllocate(orders, setting);
    var sigma = vpSeatSigma(setting);
    if (!(sigma > 0)) return [[1, base]];
    var teams = Number(setting.teams) || 0;
    var loaded = Array.isArray(setting.league_rostered);
    var o = loaded && setting.bench_level === "market"
      ? vpMarketOrder(orders, setting.league_rostered, setting.league_reserve) : orders;
    var ids = {}, score = {}, d = {}, sf = {};
    POSITION_ORDER.forEach(function (pos) {
      ids[pos] = (o[pos] || []).map(function (r) { score[r.key] = r.score; return r.key; });
      d[pos] = base[pos].dedicated;
      sf[pos] = base[pos].superflex;
    });
    var softBench = !loaded && setting.flex_bench_seats !== false;
    var mix = vpSeatMix({ teams: teams, dedicated: d, superflex: sf, flexEligible: VP_FLEX_ELIGIBLE,
      flexSeats: teams * Math.max(0, Number(setting.flex) || 0),
      benchSeats: vpRoundHalfUp(teams * Math.max(0, Number(setting.bench_per_team) || 0)),
      order: ids, score: score, sigma: sigma, softBench: softBench });
    return mix.map(function (v) {
      var flex = {}, bench = {};
      POSITION_ORDER.forEach(function (pos) { flex[pos] = v[1][pos].flex; bench[pos] = v[1][pos].bench; });
      return [v[0], vpAllocate(orders, setting, { flex: flex, bench: softBench ? bench : null })];
    });
  }

  // Counts and indexes in a pipeline result: a blend of vertices takes them
  // from the heaviest vertex instead of averaging (JEG-1335).
  var VP_BLEND_HELD = {};
  ["dedicated", "superflex", "flex", "bench", "starters", "rostered", "modeled_starters", "replacement",
    "held", "reserve", "listed", "rank", "players", "band", "shared_players", "count", "prior_count",
    "setting", "sharedPlayers"].forEach(function (k) { VP_BLEND_HELD[k] = true; });

  function vpIsPlainObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  // Weight-average [[weight, value]] over the vertex runs: objects key by key
  // over the runs holding the key; numbers over the runs where they are a
  // number (weights renormalized; one value when they all agree; null when
  // none is); everything else and the VP_BLEND_HELD counts from the heaviest
  // run (the first on a tie). Mirrors value_reference.blend_values.
  function vpBlend(parts, key) {
    var heavy = parts[0];
    parts.forEach(function (x) { if (x[0] > heavy[0]) heavy = x; });
    // "players" is held as a count; a source's per-player records blend.
    if (key !== undefined && VP_BLEND_HELD[key] && !(key === "players" && vpIsPlainObject(heavy[1]))) return heavy[1];
    // A null beside objects counts as no entry.
    var objs = parts.filter(function (x) { return vpIsPlainObject(x[1]); });
    if (objs.length && parts.every(function (x) {
      return vpIsPlainObject(x[1]) || x[1] === null || x[1] === undefined;
    })) {
      parts = objs;
      var keys = [], seen = {};
      parts.forEach(function (x) {
        Object.keys(x[1]).forEach(function (k) {
          if (!Object.prototype.hasOwnProperty.call(seen, k)) { seen[k] = true; keys.push(k); }
        });
      });
      var out = {};
      keys.forEach(function (k) {
        out[k] = vpBlend(parts.filter(function (x) { return Object.prototype.hasOwnProperty.call(x[1], k); })
          .map(function (x) { return [x[0], x[1][k]]; }), k);
      });
      return out;
    }
    var nums = parts.filter(function (x) { return vpFinite(x[1]); });
    var numOrNull = parts.every(function (x) { return vpFinite(x[1]) || x[1] === null || x[1] === undefined; });
    if (nums.length && numOrNull) {
      if (nums.every(function (x) { return x[1] === nums[0][1]; })) return nums[0][1];
      var tw = 0, tv = 0;
      nums.forEach(function (x) { tw += x[0]; tv += x[0] * x[1]; });
      return tv / tw;
    }
    return heavy[1];
  }

  // VP-2.2 a-e on per-position orders. `orders[pos]` = [{key, score}] already
  // sorted best first; `score` is m (or the source's own native in the
  // degenerate case, VP-2.2f). Returns {pos: {dedicated, superflex, flex,
  // bench, starters, rostered}}. fixed (JEG-1335): one vertex of
  // vpAllocationMix, {flex: {pos: n}, bench: {pos: n} | null}, in place of the
  // hard flex cutoff (on the held players at the market level) and, with no
  // league loaded, the hard bench cutoff. Omitted = today's hard rule.
  function vpAllocate(orders, setting, fixed) {
    var teams = Number(setting.teams) || 0;
    var slots = setting.slots || {};
    var sfSlots = Math.max(0, Number(setting.superflex) || 0);
    var flexSlots = Math.max(0, Number(setting.flex) || 0);
    var alloc = {};
    POSITION_ORDER.forEach(function (pos) {
      alloc[pos] = { dedicated: teams * (Number(slots[pos]) || 0), superflex: 0, flex: 0,
        bench: 0, starters: 0, rostered: 0 };
    });
    function takeBest(eligiblePositions, offsetOf, count, from) {
      var cand = [];
      eligiblePositions.forEach(function (pos) {
        var order = (from || orders)[pos] || [];
        for (var i = offsetOf(pos); i < order.length; i += 1) {
          cand.push({ pos: pos, key: order[i].key, score: order[i].score });
        }
      });
      cand.sort(function (a, b) {
        if (a.score !== b.score) return b.score - a.score;
        var pa = vpPosIndex(a.pos), pb = vpPosIndex(b.pos);
        if (pa !== pb) return pa - pb;
        return vpNumKey(a.key, b.key);
      });
      var taken = { QB: 0, RB: 0, WR: 0, TE: 0 };
      cand.slice(0, Math.max(0, count)).forEach(function (c) { taken[c.pos] += 1; });
      return taken;
    }
    var sf = takeBest(POSITION_ORDER, function (pos) { return alloc[pos].dedicated; }, teams * sfSlots);
    POSITION_ORDER.forEach(function (pos) { alloc[pos].superflex = sf[pos]; });
    var isMarket = Array.isArray(setting.league_rostered) && setting.bench_level === "market";
    var fixedFlex = fixed && fixed.flex ? vpCounts(fixed.flex) : null;
    var fx = fixedFlex && !isMarket ? fixedFlex : takeBest(VP_FLEX_ELIGIBLE, function (pos) {
      return alloc[pos].dedicated + alloc[pos].superflex;
    }, teams * flexSlots);
    // JEG-1121 revised: bench allocation.
    var benchPerTeam = Math.max(0, Number(setting.bench_per_team) || 0);
    if (Array.isArray(setting.league_rostered)) {
      // JEG-1188: a loaded league sets the bench from its own rosters.
      var lgModeled = {}, lgStarters = {};
      POSITION_ORDER.forEach(function (pos) {
        lgModeled[pos] = alloc[pos].dedicated + (sf[pos] || 0) + (fx[pos] || 0);
      });
      if (setting.bench_level === "market") {
        // JEG-1249: market starters come from held players only.
        var heldOrders = vpMarketOrder(orders, setting.league_rostered, setting.league_reserve);
        POSITION_ORDER.forEach(function (pos) {
          alloc[pos].dedicated = Math.min(alloc[pos].dedicated, (heldOrders[pos] || []).length);
        });
        sf = takeBest(POSITION_ORDER, function (pos) { return alloc[pos].dedicated; }, teams * sfSlots,
          heldOrders);
        POSITION_ORDER.forEach(function (pos) { alloc[pos].superflex = sf[pos]; });
        fx = fixedFlex || takeBest(VP_FLEX_ELIGIBLE, function (pos) {
          return alloc[pos].dedicated + alloc[pos].superflex;
        }, teams * flexSlots, heldOrders);
      }
      POSITION_ORDER.forEach(function (pos) {
        lgStarters[pos] = alloc[pos].dedicated + (sf[pos] || 0) + (fx[pos] || 0);
      });
      var lgDepth = vpLeagueDepth(lgStarters, orders, setting.league_rostered, setting.bench_level,
        setting.league_reserve);
      POSITION_ORDER.forEach(function (pos) {
        lgDepth[pos].modeled_starters = lgModeled[pos];
        alloc[pos].bench = lgDepth[pos].bench;
        VP_LEAGUE_DEPTH_FIELDS.forEach(function (f) { alloc[pos][f] = lgDepth[pos][f]; });
      });
    } else if (setting.flex_bench_seats === false) {
      // D'Hondt path (backward compat; flex_bench_seats=false used by fixture tests).
      var isTwoQb = sfSlots > 0 || (Number(slots.QB) || 0) >= 2;
      var ff = null;
      if (!isTwoQb) {
        ff = {};
        POSITION_ORDER.forEach(function (pos) { ff[pos] = ((sf[pos] || 0) + (fx[pos] || 0)) / teams; });
      }
      var bench = vpBenchSeats(slots, teams, benchPerTeam, {superflex: isTwoQb, flexFilled: ff});
      POSITION_ORDER.forEach(function (pos) { alloc[pos].bench = bench[pos]; });
    } else if (fixed && fixed.bench) {
      var fixedBench = vpCounts(fixed.bench);
      POSITION_ORDER.forEach(function (pos) { alloc[pos].bench = fixedBench[pos]; });
    } else {
      // JEG-1121 stable: bench fills by PPG × usage discount in one cross-position pass.
      // Replacement level = 0 (any positive-PPG player competes).
      // Discount for backup k at pos: c^(1 + floor(k / t1)), where
      // c = starters_per_team × (bye_rate + miss_rate), t1 = round(2 × c × teams).
      // No D'Hondt fallback; seats left unfilled if no positive-PPG candidates remain.
      var vorpStarters = {};
      POSITION_ORDER.forEach(function (pos) {
        vorpStarters[pos] = alloc[pos].dedicated + (sf[pos] || 0) + (fx[pos] || 0);
      });
      var vorpDiscount = vpVorpBenchDiscount(vorpStarters, teams);
      // Greedy bench fill: seats go to the highest PPG × discount candidate.
      var benchCounts = {};
      POSITION_ORDER.forEach(function (pos) { benchCounts[pos] = 0; });
      var totalBench = vpRoundHalfUp(teams * benchPerTeam);
      for (var bSlot = 0; bSlot < totalBench; bSlot++) {
        var bestEff = -Infinity, bestPos = null, anyCandidate = false;
        POSITION_ORDER.forEach(function (pos) {
          var order = orders[pos] || [];
          var offset = alloc[pos].dedicated + (sf[pos] || 0) + (fx[pos] || 0);
          var idx = offset + (benchCounts[pos] || 0);
          if (idx >= order.length) return;
          anyCandidate = true;
          var raw = order[idx].score || 0;
          var eff = Math.max(0, raw) * vorpDiscount(pos, benchCounts[pos] || 0);
          var pi = vpPosIndex(pos), bi = bestPos !== null ? vpPosIndex(bestPos) : Infinity;
          if (eff > bestEff || (eff === bestEff && pi < bi)) {
            bestEff = eff; bestPos = pos;
          }
        });
        if (bestPos === null || !anyCandidate) break;
        if (bestEff <= 0) break;  // no positive-PPG candidates remain; leave seats unfilled
        benchCounts[bestPos] = (benchCounts[bestPos] || 0) + 1;
      }
      POSITION_ORDER.forEach(function (pos) { alloc[pos].bench = benchCounts[pos] || 0; });
    }
    POSITION_ORDER.forEach(function (pos) {
      var a = alloc[pos];
      a.flex = fx[pos] || 0;
      a.starters = a.dedicated + a.superflex + a.flex;
      a.rostered = a.starters + a.bench;
    });
    return alloc;
  }

  function vpMedian(xs) {
    var s = xs.slice().sort(function (a, b) { return a - b; });
    var n = s.length;
    if (!n) return null;
    return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
  }

  function vpFinite(v) { return typeof v === "number" && isFinite(v); }

  function vpLabel(sources, key) {
    var s = sources[key];
    return (s && s.label) || key;
  }

  function vpListLabels(labels) {
    if (labels.length <= 1) return labels.join("");
    if (labels.length === 2) return labels[0] + " and " + labels[1];
    return labels.slice(0, -1).join(", ") + " and " + labels[labels.length - 1];
  }

  // ===================================================================
  // Expected starts (JEG-536, es-value-001; docs/methodology.md ES-0..ES-15).
  // With input.lineup set, the two parts of ES-5 replace the VP-2.6 slices:
  // each player's value above waivers is split into a start-worthy part and
  // a fill-in part by the lineup share of his level, and the bench share
  // becomes an output (ES-14). Without input.lineup the pipeline runs the
  // VP-2.6 slices at the bench share, as before (the JEG-508 worked example).
  //
  // input.lineup = the resolved parameters (resolveLineupParameters below,
  // the mirror of pipelines/derive_lineup_parameters.resolve()):
  //   {bye, projection_confidence, positions: {pos: {m, sigma_rel, sigma_floor}}}
  // setting.bench_share_override: null (default) or a share; when set it
  // replaces the computed share as the bench groups' weight (VP-3.4).
  // ===================================================================
  var LINEUP_OBJECTIVES = ["season", "regular", "playoffs"];
  var LINEUP_INJURY_HISTORY = ["recent", "all"];
  var LINEUP_PROJECTION_CONFIDENCE = [0.5, 1, 1.5];
  var LINEUP_DEFAULT_LEAGUE_WEEKS = { regular_season_end: 14, playoff_weeks: [15, 17] };
  var BENCH_SHARE_OVERRIDE_BOUNDS = [0.01, 0.30];
  var ES_DEFAULT_CHART_SIGMA = 0.2;     // ES-15.3: no chart pair at the position
  var ES_CHART_COMMON_TOTAL = 1000;     // ES-15.3: the common scale's total

  // ES-12 window: [lo, hi]; lo > hi = empty.
  function lineupWindow(objective, contentWeek, leagueWeeks) {
    var lw = leagueWeeks || LINEUP_DEFAULT_LEAGUE_WEEKS;
    var pLo = lw.playoff_weeks[0], pHi = lw.playoff_weeks[1];
    if (objective === "season") return [contentWeek + 1, pHi];
    if (objective === "regular") return [contentWeek + 1, lw.regular_season_end];
    if (objective === "playoffs") return [Math.max(pLo, contentWeek + 1), pHi];
    throw new Error("unknown objective " + objective);
  }

  // League-wide share of team-weeks in [lo, hi] that are byes.
  function lineupByeShare(byes, lo, hi) {
    var weeks = hi - lo + 1;
    var teams = Object.keys(byes || {});
    if (!(weeks > 0) || !teams.length) return 0;
    var withBye = 0;
    teams.forEach(function (t) { var w = byes[t]; if (lo <= w && w <= hi) withBye += 1; });
    return withBye / (teams.length * weeks);
  }

  // Weeks of projection drift to the window's middle.
  function lineupDriftHorizon(win, contentWeek) {
    if (win[1] < win[0]) return 0;
    return Math.max(0, win[0] - contentWeek - 1) + (win[1] - win[0] + 1) / 2;
  }

  // Mirror of derive_lineup_parameters.resolve(cfg, objective, injury_history,
  // league_weeks, content_week, projection_confidence). `settings` keys are
  // the Python argument names; a missing one takes the config's default.
  function resolveLineupParameters(cfg, settings) {
    settings = settings || {};
    var d = cfg.defaults;
    var objective = settings.objective || d.objective;
    var injury = settings.injury_history || d.injury_history;
    var lwIn = settings.league_weeks || {};
    var leagueWeeks = {
      regular_season_end: lwIn.regular_season_end !== undefined ? lwIn.regular_season_end
        : d.league_weeks.regular_season_end,
      playoff_weeks: (lwIn.playoff_weeks || d.league_weeks.playoff_weeks).slice()
    };
    var contentWeek = settings.content_week === undefined || settings.content_week === null
      ? cfg.content_week : settings.content_week;
    var scale = settings.projection_confidence === undefined || settings.projection_confidence === null
      ? d.projection_confidence : settings.projection_confidence;
    if (LINEUP_INJURY_HISTORY.indexOf(injury) === -1) throw new Error("unknown injury history " + injury);
    var win = lineupWindow(objective, contentWeek, leagueWeeks);
    var bye = win[1] >= win[0] ? lineupByeShare(cfg.byes, win[0], win[1]) : 0;
    var h = lineupDriftHorizon(win, contentWeek);
    var out = { objective: objective, injury_history: injury, league_weeks: leagueWeeks,
      content_week: contentWeek, projection_confidence: scale, window: win, bye: bye,
      horizon_weeks: h, positions: {} };
    POSITION_ORDER.forEach(function (pos) {
      var b = cfg.positions[pos];
      var m = (objective === "playoffs" ? b.m_late : b.m)[injury];
      var weekly = b.sigma_weekly * Math.sqrt(h);
      var sig = Math.sqrt(b.sigma_now * b.sigma_now + weekly * weekly);
      out.positions[pos] = { m: m, sigma_rel: sig * scale, sigma_floor: b.sigma_floor * scale };
    });
    return out;
  }

  // erf to double precision: the all-positive series
  // erf(x) = 2/sqrt(pi) exp(-x^2) sum_n 2^n x^(2n+1) / (1*3*...*(2n+1)),
  // and +-1 beyond |x| = 6 (erfc(6) < 3e-17).
  function esErf(x) {
    if (x === 0) return 0;
    var ax = Math.abs(x);
    if (ax >= 6) return x > 0 ? 1 : -1;
    var term = ax, sum = ax, x2 = ax * ax;
    for (var n = 1; n < 500; n += 1) {
      term *= 2 * x2 / (2 * n + 1);
      sum += term;
      if (term < sum * 1e-17) break;
    }
    var r = 2 / Math.sqrt(Math.PI) * Math.exp(-x2) * sum;
    if (r > 1) r = 1;
    return x > 0 ? r : -r;
  }

  function esPhi(z) { return 0.5 * (1 + esErf(z / Math.SQRT2)); }

  // P(lo < X <= hi), X ~ N(mu, s); a point mass when s = 0; hi may be Infinity.
  function esProbBand(mu, s, lo, hi) {
    if (hi <= lo) return 0;
    if (s <= 0) return lo < mu && mu <= hi ? 1 : 0;
    var za = (lo - mu) / s;
    if (hi === Infinity) return 1 - esPhi(za);
    return esPhi((hi - mu) / s) - esPhi(za);
  }

  // Standard normal pdf (needed by esBandSurplus).
  function esNormPdf(z) {
    return Math.exp(-0.5 * z * z) / Math.sqrt(2 * Math.PI);
  }

  // JEG-530: E[(X - w)⁺ × 1{lo < X <= hi}] for X ~ N(mu, s), w <= lo.
  // The convex option form (manifesto §5): pays for the SIZE of the upside
  // in each band, not just the probability of being in it. Ported from
  // expected_starts_model.band_surplus.
  function esBandSurplus(mu, s, w, lo, hi) {
    if (hi <= lo) return 0;
    if (s <= 0) {
      return (lo < mu && (hi === Infinity || mu <= hi) && mu > w) ? (mu - w) : 0;
    }
    var za = (lo - mu) / s;
    if (hi === Infinity) {
      return (mu - w) * (1 - esPhi(za)) + s * esNormPdf(za);
    }
    var zc = (hi - mu) / s;
    return (mu - w) * (esPhi(zc) - esPhi(za)) + s * (esNormPdf(za) - esNormPdf(zc));
  }

  // P(Binomial(n, q) >= k).
  function esBinomialAtLeast(n, q, k) {
    if (k <= 0) return 1;
    if (n <= 0 || k > n) return 0;
    var total = 0;
    for (var j = k; j <= n; j += 1) {
      var c = 1;
      for (var i = 1; i <= j; i += 1) c = c * (n - j + i) / i;
      total += c * Math.pow(q, j) * Math.pow(1 - q, n - j);
    }
    return total;
  }

  // Python's round(): half to even (ES-15.2, n_p).
  function esRoundHalfEven(x) {
    var f = Math.floor(x), diff = x - f;
    if (diff > 0.5) return f + 1;
    if (diff < 0.5) return f;
    return f % 2 === 0 ? f : f + 1;
  }

  function esMean(xs) { var s = 0; xs.forEach(function (x) { s += x; }); return s / xs.length; }

  function esStdev(xs) {
    var m = esMean(xs), ss = 0;
    xs.forEach(function (x) { ss += (x - m) * (x - m); });
    return Math.sqrt(ss / (xs.length - 1));
  }

  // ES-15.3 chart sigma: the charts in I on a common scale (one factor per
  // chart, 1000 / its total over the players every one of them lists); per
  // position, players at least two charts list ranked by their mean; the
  // median of sd / mean over ranks [S'/2, N') where S', N' are the starters
  // and rostered counts position p would have filling its dedicated slots,
  // the superflex and flex slots it is eligible for, and its bench seats on
  // its own (expected_starts_model.chart_sigma_from). Listed natives only.
  function esChartSigma(chartKeys, listed, setting) {
    var teams = Number(setting.teams) || 0;
    var slots = setting.slots || {};
    var flexElig = setting.flex_eligible || VP_FLEX_ELIGIBLE;
    var benchOpts = {superflex: (Number(setting.superflex) || 0) > 0};
    // MR-28: approximate flex_filled for bench weights when flex_bench_seats on
    // Skipped in 2-QB / superflex (Jeremy, 2026-10-23, option A).
    var isTwoQbSigma = (Number(setting.superflex) || 0) > 0 || (Number(slots.QB) || 0) >= 2;
    if (setting.flex_bench_seats !== false && !isTwoQbSigma) {
      // shared keys across all charts (same as the shared computation below)
      var sharedKeys = {};
      chartKeys.forEach(function (src) {
        var ks = {};
        POSITION_ORDER.forEach(function (pos) {
          listed[src][pos].forEach(function (r) { ks[r.key] = (ks[r.key] || 0); });
        });
        if (!Object.keys(sharedKeys).length) { sharedKeys = ks; }
        else {
          Object.keys(sharedKeys).forEach(function (k) {
            if (!(k in ks)) delete sharedKeys[k];
          });
        }
      });
      // Build pos_of from listed data to count per-position shared players
      var posOf = {};
      chartKeys.forEach(function (src) {
        POSITION_ORDER.forEach(function (pos) {
          listed[src][pos].forEach(function (r) { posOf[r.key] = pos; });
        });
      });
      var ff = {};
      var sfTotal = teams * Math.max(0, Number(setting.superflex) || 0);
      var fxTotal = teams * Math.max(0, Number(setting.flex) || 0);
      POSITION_ORDER.forEach(function (pos) {
        var nListed = Object.keys(sharedKeys).filter(function (k) { return posOf[k] === pos; }).length;
        var ded = teams * (Number(slots[pos]) || 0);
        var avail = Math.max(0, nListed - ded);
        // JEG-1121: sfTotal/fxTotal/avail are league-wide; normalize to per-team.
        ff[pos] = Math.min(sfTotal + ((flexElig.indexOf(pos) >= 0) ? fxTotal : 0), avail) / teams;
      });
      benchOpts.flexFilled = ff;
    }
    var bench = vpBenchSeats(slots, teams, Math.max(0, Number(setting.bench_per_team) || 0), benchOpts);
    var maps = chartKeys.map(function (src) {
      var m = {};
      POSITION_ORDER.forEach(function (pos) { listed[src][pos].forEach(function (r) { m[r.key] = r.native; }); });
      return m;
    });
    var shared = maps.length ? Object.keys(maps[0]).filter(function (k) {
      return maps.every(function (m) { return Object.prototype.hasOwnProperty.call(m, k); });
    }).sort(vpNumKey) : [];
    var factors = maps.map(function (m) {
      var tot = 0;
      shared.forEach(function (k) { tot += m[k]; });
      return tot > 0 ? ES_CHART_COMMON_TOTAL / tot : 1;
    });
    var out = {};
    POSITION_ORDER.forEach(function (pos) {
      var acc = {};
      chartKeys.forEach(function (src, ci) {
        listed[src][pos].forEach(function (r) {
          (acc[r.key] = acc[r.key] || []).push(r.native * factors[ci]);
        });
      });
      var rows = Object.keys(acc).filter(function (k) { return acc[k].length >= 2; })
        .map(function (k) { return { key: k, mean: esMean(acc[k]), sd: esStdev(acc[k]) }; })
        .sort(function (a, b) { return a.mean !== b.mean ? b.mean - a.mean : vpNumKey(a.key, b.key); });
      var dedicated = teams * (Number(slots[pos]) || 0);
      var extra = teams * Math.max(0, Number(setting.superflex) || 0)
        + (flexElig.indexOf(pos) !== -1 ? teams * Math.max(0, Number(setting.flex) || 0) : 0);
      var starters = dedicated + Math.min(extra, Math.max(0, rows.length - dedicated));
      var rostered = starters + bench[pos];
      var band = rows.slice(Math.floor(starters / 2), rostered).filter(function (r) { return r.mean > 0; });
      out[pos] = { sigma_rel: band.length ? vpMedian(band.map(function (r) { return r.sd / r.mean; }))
        : ES_DEFAULT_CHART_SIGMA, players: rows.length, band: band.length, shared_players: shared.length,
        starters: starters, rostered: rostered };
    });
    return out;
  }

  // ES-3 / ES-4 for one source and position on its work list (sorted, listed
  // and estimated). Returns the lines, bands and each row's parts.
  function esPositionParts(work, starters, teams, waiver, starterLine, m, bye, sigmaRel, sigmaFloor) {
    var avail = (1 - bye) * (1 - m);
    var q = bye + (1 - bye) * m;
    var nPerTeam = teams ? Math.max(1, esRoundHalfEven(starters / teams)) : 1;
    var edges = [starterLine];
    for (var k = 1; ; k += 1) {
      var idx = starters + k * teams;
      if (!teams || idx >= work.length || work[idx].native <= waiver) break;
      edges.push(work[idx].native);
    }
    var bands = [];
    for (var d = 1; d < edges.length; d += 1) {
      bands.push({ depth: d, lo: edges[d], hi: edges[d - 1], fill: esBinomialAtLeast(nPerTeam, q, d) });
    }
    bands.push({ depth: edges.length, lo: waiver, hi: edges[edges.length - 1],
      fill: esBinomialAtLeast(nPerTeam, q, edges.length) });
    var parts = work.map(function (r) {
      var x = r.native;
      var s = x > 0 ? Math.max(sigmaRel * x, sigmaFloor) : sigmaFloor;
      var v = Math.max(0, x - waiver);
      var pStart = esProbBand(x, s, starterLine, Infinity);
      var fillProb = 0;
      bands.forEach(function (b) { fillProb += b.fill * esProbBand(x, s, b.lo, b.hi); });
      // JEG-530: option form parts (convex, pays for the size of the upside).
      var optStart = esBandSurplus(x, s, waiver, starterLine, Infinity);
      var optFill = 0;
      bands.forEach(function (b) { optFill += b.fill * esBandSurplus(x, s, waiver, b.lo, b.hi); });
      return { sigma: s, startWorthy: pStart, lineupShare: avail * (pStart + fillProb),
        starterPart: avail * (v * pStart), benchPart: avail * (v * fillProb),
        optionStarterPart: avail * optStart, optionBenchPart: avail * optFill };
    });
    return { avail: avail, unavailable: q, nPerTeam: nPerTeam, bands: bands, parts: parts };
  }

  // JEG-1142 (Jeremy, 2026-10-27): no role-change math (neither the bench
  // promotion boost nor the starter demotion cut) applies to values until the
  // JEG-1144 risk research supports it. This master switch overrides
  // setting.promotion_model; the model code below is kept for later.
  // Mirrored in pipelines/value_reference.py and spec_reference/value_pipeline.py.
  var PROMOTION_MODEL_ENABLED = false;

  // JEG-969: promotion/demotion rates (measured from 2015-2025 nflverse actuals).
  // Mirrors config/promotion_rates.json.
  var PROMOTION_RATES = {
    QB: {"1": 0.018, "2": 0.017, "3": 0.015, "4+": 0.005},
    RB: {"1": 0.022, "2": 0.019, "3": 0.017, "4+": 0.006},
    WR: {"1": 0.023, "2": 0.020, "3": 0.022, "4+": 0.007},
    TE: {"1": 0.020, "2": 0.015, "3": 0.015, "4+": 0.009}
  };
  var DEMOTION_RATES = { QB: 0.020, RB: 0.014, WR: 0.015, TE: 0.018 };
  var PROMOTION_SEASON_WEEKS = 17;

  function esPromotionRate(pos, depth) {
    if (depth <= 0) return 0;
    var rates = PROMOTION_RATES[pos] || {};
    var key = depth <= 3 ? String(depth) : "4+";
    return Number(rates[key] || rates["4+"] || 0);
  }

  function esDemotionRate(pos) {
    return Number(DEMOTION_RATES[pos] || 0);
  }

  // Apply promotion/demotion model to ES parts. Off by default; enabled
  // when setting.promotion_model is truthy. Modifies lineup share and
  // part values to reflect persistent role-change probability.
  function esApplyPromotionModel(es, work, starters, teams, pos, weeksRemaining, waiver) {
    if (!es || !es.parts || es.avail <= 0 || weeksRemaining <= 0) return es;
    var avail = es.avail;
    var nPerTeam = es.nPerTeam;
    var parts = es.parts.map(function (pt, i) {
      var rank = i + 1;
      var ls = pt.lineupShare;
      var sp = pt.starterPart;
      var fp = pt.benchPart;

      if (rank > starters) {
        // Bench player: promotion bonus
        var depth = rank - starters;
        var ratePw = esPromotionRate(pos, depth);
        var promoBonusShare = ratePw * weeksRemaining * 0.5;
        var newLs = Math.min(avail, ls + promoBonusShare * (avail - ls));
        var v = Math.max(0, work[i].native - (waiver || 0));
        if (ls > 0 && v > 0) {
          var scale = newLs / ls;
          sp = sp * scale;
          fp = fp * scale;
        } else if (v > 0) {
          // No lineup share yet but value above waivers: promotion gives some
          // (matches value_reference._apply_promotion_model, JEG-1152).
          sp = avail * v * promoBonusShare;
          fp = 0;
        }
        ls = newLs;
      } else if (rank > starters - nPerTeam * teams && rank <= starters) {
        // Marginal starter: demotion risk
        var ratePw = esDemotionRate(pos);
        var demoPenaltyShare = ratePw * weeksRemaining * 0.5;
        var newLs = Math.max(0, ls - demoPenaltyShare * ls);
        if (ls > 0) {
          var scale = newLs / ls;
          sp = sp * scale;
          fp = fp * scale;
        }
        ls = newLs;
      }
      return { sigma: pt.sigma, startWorthy: pt.startWorthy, lineupShare: ls,
        starterPart: sp, benchPart: fp,
        optionStarterPart: pt.optionStarterPart, optionBenchPart: pt.optionBenchPart };
    });
    return { avail: es.avail, unavailable: es.unavailable, nPerTeam: es.nPerTeam,
      bands: es.bands, parts: parts };
  }

  // ===================================================================
  // JEG-1044: the value basis (VP-6.3). "Our value" is DDF Value, the blended
  // version. By default it is the equal-weight mean of the trade charts'
  // Adjusted values (JEG-1073). A reader may instead name one source ("single") or a
  // weighted mean over any subset ("blend") on the same Adjusted scale. The
  // basis only changes which Adjusted values the blended version averages (and
  // therefore the Indexed basis, tiers and ranking that read it); VP-1 to
  // VP-5 (allocation, weights, pie, Adjusted values) never see it, and the
  // charts-only and projections versions are unchanged (Jeremy, 2026-10-24).
  // Returns null for the default, else {mode, keys: [requested keys in the
  // caller's source order], weights: {key: positive number}}.
  function vpNormalizeBasis(cfg, sourceKeys) {
    if (!cfg || typeof cfg !== "object" || !cfg.mode || cfg.mode === "default") return null;
    var asked = [], weights = {};
    if (cfg.mode === "single") {
      var one = cfg.source !== undefined && cfg.source !== null ? cfg.source
        : (Array.isArray(cfg.sources) ? cfg.sources[0] : null);
      if (one === null || one === undefined) return null;
      asked = [String(one)];
      weights[asked[0]] = 1;
    } else if (cfg.mode === "blend") {
      var named = Array.isArray(cfg.sources) ? cfg.sources
        : Object.keys(cfg.weights || {});
      named.forEach(function (k) {
        k = String(k);
        var w = cfg.weights && cfg.weights[k] !== undefined ? Number(cfg.weights[k]) : 1;
        if (!vpFinite(w) || w <= 0 || weights[k] !== undefined) return;
        asked.push(k); weights[k] = w;
      });
    } else {
      return null;
    }
    var keys = sourceKeys.filter(function (k) { return asked.indexOf(k) !== -1; });
    return asked.length ? { mode: cfg.mode, asked: asked, keys: keys, weights: weights } : null;
  }

  // The weighted mean of `keys` over the player's finite Adjusted values,
  // re-normalised over the sources that price him. {value, used}.
  function vpWeightedMean(adjusted, keys, weights) {
    var used = [], sum = 0, wsum = 0;
    keys.forEach(function (k) {
      var v = adjusted[k];
      if (!vpFinite(v)) return;
      used.push(k); sum += weights[k] * v; wsum += weights[k];
    });
    return { value: used.length ? sum / wsum : null, used: used };
  }

  // JEG-1058: the fixed-pie scale an override lives on (spec 3.6).
  var OVERRIDE_MIN = 0;
  var OVERRIDE_MAX = 100;
  // An override that arrives from outside the editor (a share link, an import,
  // a saved record) is put on the scale the editor shows: an absolute value
  // between 0 and 100, an adjustment within the scale's span. The value it
  // produces is the same either way, because the result is capped anyway.
  function clampOverrideValue(value) {
    return Math.min(OVERRIDE_MAX, Math.max(OVERRIDE_MIN, value));
  }
  function clampOverrideDelta(delta) {
    return Math.min(OVERRIDE_MAX, Math.max(-OVERRIDE_MAX, delta));
  }

  // JEG-1035 / JEG-1044 / JEG-1058: a reader override of DDF Value is a
  // row-level overlay applied after the pipeline. It touches only the DDF
  // entry it is given; Adjusted values, the pie, Indexed factors and the
  // charts-only version are never read or written. Returns the entry (mutated).
  //
  // Two kinds (spec 3.1): an absolute value ("worth 58.0") and an adjustment
  // ("+5", "-3") added to the pipeline's own value. What the reader set is
  // normalised first: a number is an absolute value, an object carries its
  // type. An entry that cannot be used (not a number, an absolute below zero)
  // is refused rather than applied; one that is past the top of the scale is
  // capped, so the value the reader sees is the value that is applied.
  function normalizeOverride(override) {
    if (override === null || override === undefined) return null;
    if (typeof override === "number") {
      if (!Number.isFinite(override) || override < OVERRIDE_MIN) return null;
      return {type: "absolute", value: clampOverrideValue(override)};
    }
    if (typeof override === "string") {
      if (override === "") return null;
      var text = Number(override);
      if (!Number.isFinite(text) || text < OVERRIDE_MIN) return null;
      return {type: "absolute", value: clampOverrideValue(text)};
    }
    if (typeof override !== "object") return null;
    if (override.type === "adjustment") {
      if (typeof override.delta !== "number" && typeof override.delta !== "string") return null;
      if (override.delta === "") return null;
      var delta = Number(override.delta);
      if (!Number.isFinite(delta)) return null;
      return {type: "adjustment", delta: clampOverrideDelta(delta)};
    }
    if (typeof override.value !== "number" && typeof override.value !== "string") return null;
    if (override.value === "") return null;
    var value = Number(override.value);
    if (!Number.isFinite(value) || value < OVERRIDE_MIN) return null;
    return {type: "absolute", value: clampOverrideValue(value)};
  }

  function applyDdfOverride(entry, override) {
    entry.pipelineValue = entry.value;
    var spec = normalizeOverride(override);
    entry.overridden = spec !== null;
    if (!spec) return entry;
    if (spec.type === "adjustment") {
      // A player no source prices has no pipeline value to add to (spec 7.1
      // test 7): the adjustment is the value.
      var base = typeof entry.pipelineValue === "number" && Number.isFinite(entry.pipelineValue) ? entry.pipelineValue : 0;
      entry.value = Math.min(OVERRIDE_MAX, Math.max(OVERRIDE_MIN, base + spec.delta));
    } else {
      entry.value = spec.value;
    }
    entry.reason = null;
    entry.lowConfidence = false;
    entry.confidenceNote = null;
    return entry;
  }

  // The players a projection prices but we hold back, one by one, as a pipeline source's `held` list: an array when
  // the holds are known, null when they are not. A projection's missing player is an implied 0 only when he is not
  // held, so null means nobody missing from it counts (skipped, never 0).
  //   ESPN, CBS rest of season: no per-player hold rule, so [] always.
  //   Razzball: the bake can hold a rate far below the ESPN/CBS mean and writes why in rz_held on the player's row
  //   (bake_players.razzball_outlier_reason, JEG-555, JEG-611: "never filled, never zero"). `rows` = the players
  //   rows its values were read from; none for a saved week (savedWeekHolds). The hold is off since JEG-2190
  //   (2026-12-30): rows that carry rz_held as null say nobody is held, and the list is empty. No row with the
  //   field at all reads as unknown: a bake from before it.
  function projectionHolds(source, rows) {
    if (source === "espn" || source === "cbsros") return [];
    if (source !== "razzball" || !rows) return null;
    var keys = [], known = false;
    rows.forEach(function (p) {
      if (p.rz_held !== undefined) known = true;
      if (p.rz_held) keys.push(Number(p.player_key));
    });
    return known ? keys : null;
  }

  // JEG-2105: `held` for a source priced on its saved copy of the week shown (it already serves a later week).
  // saved = the week entry's own `held`. A week saved without one is unknown (null): nobody missing from it counts 0.
  function savedWeekHolds(source, saved) {
    return projectionHolds(source, null) || (Array.isArray(saved) ? saved.map(Number) : null);
  }

  // JEG-2100: the prior week's `held` for the same source, so the week-over-week change compares like with like.
  // saved = the week entry's own `held` (build_week_history.py writes Razzball's), or undefined when it was saved
  // without one. current = the source as this week prices it, {values: {key: native}, held}.
  //   Saved holds known: they are used, so a player unlisted then counts 0 then.
  //   Not known: a player missing then counts 0 then only if he is unlisted now too. Missing then and listed or held
  //   now stays skipped, because the saved week cannot say which he was. The implied 0 alone never makes a move.
  //   This week's own holds unknown: unknown, because this week skips its missing players as well.
  function savedProjectionHolds(source, saved, current) {
    var always = projectionHolds(source, null);
    if (always) return always;
    if (!current || !Array.isArray(current.held)) return null;
    if (Array.isArray(saved)) return saved.map(Number);
    return Object.keys(current.values || {}).map(Number).concat(current.held);
  }

  // Why a projection we hold back for a player is missing, in plain words, or null when we do not hold it (JEG-2098:
  // the page said "doesn't project this player"). `player` = his players row. The hold: bake_players.py
  // razzball_outlier_reason (JEG-555), off since JEG-2190: only a row baked before that has rz_held.
  function projectionMissReason(source, label, player) {
    if (source === "razzball" && player && player.rz_held) {
      // JEG-2174: a number kept after Razzball dropped him is held by the same rule.
      return label + (player.rz_carried_from
        ? " last projected this player on " + player.rz_carried_from + ", but we hold that number back: it is"
        : " projects this player, but we hold its number back: it is")
        + " under 60% of the average of the other projections, most likely because it assumes he misses games";
    }
    return null;
  }

  function runValuePipeline(input) {
    var setting = input.setting || {};
    var players = input.players || {};
    var sources = input.sources || {};
    // Source order = the caller's order (the widget passes its canonical
    // series order; the fixture lists p1, p2, c1..c5). Peers, `m` sums and
    // the DDF source lists follow it.
    var sourceKeys = Object.keys(sources);
    var posOf = function (key) {
      var p = players[key];
      return p && vpPosIndex(p.pos) !== -1 ? p.pos : null;
    };
    var familyOf = function (key) { return sources[key].family === "projection" ? "projection" : "chart"; };

    // --- VP-1 included set
    var included, excluded = [];
    if (Array.isArray(input.included)) {
      included = sourceKeys.filter(function (k) { return input.included.indexOf(k) !== -1; });
    } else {
      included = sourceKeys.filter(function (k) { return sources[k].status === "included"; });
    }
    sourceKeys.forEach(function (k) {
      if (included.indexOf(k) === -1) {
        excluded.push({ key: k, reason: sources[k].status && sources[k].status !== "included"
          ? sources[k].status : "not included" });
      }
    });
    var inI = {};
    included.forEach(function (k) { inI[k] = true; });
    // JEG-569 part 2: hidden (held) sources participate in the pipeline
    // (weights, pie, universe) so no other source's Adjusted/VORP values
    // change.  They are excluded from the DDF blend and Indexed basis.
    var hiddenKeys = Array.isArray(input.hidden) ? input.hidden : [];
    var isHidden = {};
    hiddenKeys.forEach(function (k) { isHidden[k] = true; });
    // JEG-1044: the reader's basis. A basis none of whose sources is usable
    // (not in I, or hidden) falls back to the default and says so.
    var basisAsked = vpNormalizeBasis(input.basisConfig, sourceKeys);
    var basisPlan = null;
    if (basisAsked) {
      var basisMembers = basisAsked.keys.filter(function (k) { return inI[k] && !isHidden[k]; });
      if (basisMembers.length) basisPlan = { mode: basisAsked.mode, keys: basisMembers, weights: basisAsked.weights };
    }

    // --- Lists (VP-0, VP-2.1): finite natives at a known position.
    var listed = {}; // src -> {pos: [{key, native}] sorted}
    var nativeOf = {}; // src -> {key: native}
    sourceKeys.forEach(function (src) {
      var vals = sources[src].values || {};
      var byPos = { QB: [], RB: [], WR: [], TE: [] };
      var nat = {};
      Object.keys(vals).forEach(function (rawKey) {
        var key = String(rawKey);
        var v = vals[rawKey];
        if (v === null || v === undefined || v === "") return;
        v = Number(v);
        if (!isFinite(v)) return;
        var pos = posOf(key);
        if (!pos) return;
        nat[key] = v;
        byPos[pos].push({ key: key, native: v });
      });
      POSITION_ORDER.forEach(function (pos) {
        byPos[pos].sort(function (a, b) {
          if (a.native !== b.native) return b.native - a.native;
          return vpNumKey(a.key, b.key);
        });
      });
      listed[src] = byPos;
      nativeOf[src] = nat;
    });

    // --- Mean points per game m (VP-0), from the projections in I.
    var projI = included.filter(function (k) { return familyOf(k) === "projection"; });
    var chartsI = included.filter(function (k) { return familyOf(k) === "chart"; });
    var meanPpg = {};
    var allKeys = {};
    sourceKeys.forEach(function (src) {
      Object.keys(nativeOf[src]).forEach(function (k) { allKeys[k] = true; });
    });
    Object.keys(allKeys).forEach(function (k) {
      var sum = 0, n = 0;
      projI.forEach(function (src) {
        if (Object.prototype.hasOwnProperty.call(nativeOf[src], k)) { sum += nativeOf[src][k]; n += 1; }
      });
      if (n) meanPpg[k] = sum / n;
    });
    var degenerate = projI.length === 0;
    var ppgOrder = {}; // pos -> [{key, score}]
    POSITION_ORDER.forEach(function (pos) {
      ppgOrder[pos] = Object.keys(meanPpg).filter(function (k) { return posOf(k) === pos; })
        .map(function (k) { return { key: k, score: meanPpg[k] }; })
        .sort(function (a, b) { return a.score !== b.score ? b.score - a.score : vpNumKey(a.key, b.key); });
    });

    // --- VP-2.2 league allocation (once, on the projected-points order).
    // JEG-1335: input.seatAllocation is one vertex of the fractional-seat mix;
    // without it the mix is built, and a mix of more than one vertex runs the
    // pipeline at each and returns the weight-averaged result.
    var allocation = null;
    if (!degenerate) {
      if (input.seatAllocation) {
        allocation = input.seatAllocation;
      } else {
        var seatMix = vpAllocationMix(ppgOrder, setting);
        if (seatMix.length > 1) {
          return vpBlendRuns(seatMix, seatMix.map(function (v) {
            return runValuePipeline(Object.assign({}, input, { seatAllocation: v[1] }));
          }));
        }
        allocation = seatMix[0][1];
      }
    }

    // --- VP-2.4a rosterable / fill sets.
    var fillSets = {};
    POSITION_ORDER.forEach(function (pos) {
      fillSets[pos] = allocation
        ? ppgOrder[pos].slice(0, allocation[pos].rostered + 1).map(function (r) { return r.key; })
        : [];
    });

    // --- Pie (VP-5.1)
    var slots = setting.slots || {};
    var startingSlots = POSITION_ORDER.reduce(function (s, p) { return s + (Number(slots[p]) || 0); }, 0)
      + (Number(setting.flex) || 0) + (Number(setting.superflex) || 0);
    var pie = vpFinite(input.pie) ? input.pie
      : vpPieTotal(Number(setting.teams) || 0, startingSlots, setting.pie_basis, setting.budget_per_team);
    var bsInput = vpFinite(setting.bench_share) ? setting.bench_share : VP_DEFAULT_BENCH_SHARE;
    // ES-5 / ES-14: with lineup parameters the parts replace the slices and
    // the bench share is computed unless the reader's override is set.
    var lineup = input.lineup && input.lineup.positions ? input.lineup : null;
    var esMode = !!lineup;
    var bsOverride = vpFinite(setting.bench_share_override) ? setting.bench_share_override : null;
    if (esMode) bsInput = bsOverride;
    var esConfidence = esMode && vpFinite(lineup.projection_confidence) ? lineup.projection_confidence : 1;
    var chartSigma = esMode ? esChartSigma(chartsI, listed, setting) : null;

    // JEG-528: timing factor = fraction of the season window remaining.
    // Fill-in (bench) value scales by this; starter value does not.
    // When not in ES mode or no window, timingFactor = 1 (no discount).
    var timingFactor = 1;
    if (esMode && lineup.window && lineup.window[1] >= lineup.window[0]) {
      var windowWeeks = lineup.window[1] - lineup.window[0] + 1;
      var fullSeasonWeeks = LINEUP_DEFAULT_LEAGUE_WEEKS.playoff_weeks[1];
      timingFactor = Math.min(1, windowWeeks / fullSeasonWeeks);
    }

    // JEG-969: promotion/demotion model. Off for everyone since JEG-1142
    // (PROMOTION_MODEL_ENABLED); setting.promotion_model only matters if that
    // master switch is turned back on.
    var promoEnabled = PROMOTION_MODEL_ENABLED && (setting.promotion_model !== false) && esMode;
    var promoWeeksRemaining = 0;
    if (promoEnabled && lineup.window && lineup.window[1] >= lineup.window[0]) {
      promoWeeksRemaining = lineup.window[1] - lineup.window[0] + 1;
    } else if (promoEnabled) {
      promoWeeksRemaining = PROMOTION_SEASON_WEEKS;
    }

    var chartPeersFor = function (src) {
      return chartsI.filter(function (k) { return k !== src; });
    };

    // --- VP-2.4 fill-in estimate for chart `src`, player `key` at `pos`.
    function estimateFor(src, key, pos) {
      var own = listed[src][pos];
      var ownIndex = {};
      own.forEach(function (r) { ownIndex[r.key] = true; });
      var cap = own[own.length - 1].native;
      var info = { peers: {}, cap: cap, path: null, raw: null, value: null, capped: false };
      var ests = [];
      var usedPeers = [];
      chartPeersFor(src).forEach(function (peer) {
        var peerNat = nativeOf[peer];
        if (!Object.prototype.hasOwnProperty.call(peerNat, key)) return;
        var shared = own.filter(function (r) { return Object.prototype.hasOwnProperty.call(peerNat, r.key); });
        var fit = shared.slice(shared.length - Math.min(VP_ESTIMATE_FIT_N, shared.length));
        var num = 0, den = 0;
        fit.forEach(function (r) { num += r.native; den += peerNat[r.key]; });
        var rec = { usable: false, fitPlayers: fit.map(function (r) { return r.key; }), num: num, den: den,
          ratio: null, peerNative: peerNat[key], estimate: null };
        if (fit.length >= VP_IMPUTE_MIN_FIT && den > 0) {
          rec.usable = true;
          rec.ratio = num / den;
          rec.estimate = rec.ratio * peerNat[key];
          ests.push(rec.estimate);
          usedPeers.push(peer);
        }
        info.peers[peer] = rec;
      });
      var raw;
      if (ests.length) {
        info.path = "peers";
        info.usedPeers = usedPeers;
        raw = vpMedian(ests);
      } else {
        info.path = "curve";
        var pts = own.filter(function (r) { return vpFinite(meanPpg[r.key]); });
        pts = pts.slice(pts.length - Math.min(VP_ESTIMATE_FIT_N, pts.length));
        var mI = meanPpg[key];
        var allEqual = pts.every(function (r) { return meanPpg[r.key] === meanPpg[pts[0].key]; });
        if (pts.length >= VP_IMPUTE_MIN_FIT && !allEqual) {
          var sm = 0, sx = 0;
          pts.forEach(function (r) { sm += meanPpg[r.key]; sx += r.native; });
          var mm = sm / pts.length, mx = sx / pts.length;
          var sxy = 0, sxx = 0;
          pts.forEach(function (r) {
            var dm = meanPpg[r.key] - mm;
            sxy += dm * (r.native - mx);
            sxx += dm * dm;
          });
          var slope = sxy / sxx;
          var intercept = mx - slope * mm;
          raw = intercept + slope * mI;
          info.curve = { kind: "ols", points: pts.map(function (r) { return r.key; }), slope: slope,
            intercept: intercept, meanPpg: mI };
        } else {
          var low = null;
          own.forEach(function (r) { if (vpFinite(meanPpg[r.key]) && meanPpg[r.key] > 0) low = r; });
          if (low) {
            raw = low.native * mI / meanPpg[low.key];
            info.curve = { kind: "proportional", points: [low.key], low: low.key, meanPpg: mI };
          } else {
            raw = 0;
            info.curve = { kind: "none", points: [], meanPpg: mI };
          }
        }
      }
      info.raw = raw;
      info.value = Math.min(Math.max(raw, 0), cap);
      info.capped = raw > cap;
      var label = vpLabel(sources, src);
      info.reason = info.path === "peers"
        ? "Estimated: " + label + " doesn't list him; scaled from "
          + vpListLabels(usedPeers.map(function (k) { return vpLabel(sources, k); }))
        : "Estimated: no chart lists him; from " + label + "'s values against projected points";
      return info;
    }

    // --- VP-2 / VP-3 per source.
    var out = {};
    sourceKeys.forEach(function (src) {
      var family = familyOf(src);
      var srcAlloc = allocation;
      if (degenerate) {
        var ownOrders = {};
        POSITION_ORDER.forEach(function (pos) {
          ownOrders[pos] = listed[src][pos].map(function (r) { return { key: r.key, score: r.native }; });
        });
        srcAlloc = vpAllocate(ownOrders, setting);
      }
      var positions = {};
      var playersOut = {};
      var groups = vpEmptyGroups();
      var surplusTotal = 0;
      POSITION_ORDER.forEach(function (pos) {
        var a = srcAlloc[pos];
        var own = listed[src][pos];
        var work = own.map(function (r) { return { key: r.key, native: r.native, estimated: false }; });
        var estimates = {};
        if (family === "chart" && !degenerate && own.length) {
          var ownSet = {};
          own.forEach(function (r) { ownSet[r.key] = true; });
          fillSets[pos].forEach(function (k) {
            if (ownSet[k]) return;
            var est = estimateFor(src, k, pos);
            estimates[k] = est;
            work.push({ key: k, native: est.value, estimated: true });
          });
          work.sort(function (x, y) {
            if (x.native !== y.native) return y.native - x.native;
            if (x.estimated !== y.estimated) return x.estimated ? 1 : -1;
            return vpNumKey(x.key, y.key);
          });
        }
        var N = a.rostered, S = a.starters;
        // JEG-1188: the waiver line sits at the replacement index, which a
        // loaded league can put inside the starter line.
        var W = a.replacement !== undefined ? a.replacement : N;
        if (a.bench_basis === "above_replacement") {
          // JEG-1249: the replacement player's own row in this source.
          W = vpReplacementWaiverIndex(work, a.replacement_key, setting.league_rostered);
          if (W < 0) W = work.length;
        }
        var method, waiver = null, starterLine = null;
        if (work.length > W) {
          // JEG-1047 / JEG-1249: a projection's line is the 7-player band around the line row W (the replacement
          // player's own row at the ddf level, the held index at the market level, N with no league); a chart
          // reads the one player at W.
          waiver = family === "projection" ? vpWaiverBand(work, W) : work[W].native;
          method = work[W].estimated ? "estimated" : "roster_determined";
        } else if (work.length) {
          waiver = work[work.length - 1].native;
          method = "insufficient_coverage";
        } else {
          method = "no_players";
        }
        if (method !== "no_players") {
          // Convention rule 3 (JEG-630): midpoint of last starter and first
          // non-starter, replacing the old first-non-starter rule.
          if (S > 0 && work.length >= S) {
            var lastStarter = work[S - 1].native;
            if (work.length > S) {
              starterLine = (lastStarter + work[S].native) / 2.0;
            } else {
              starterLine = lastStarter;
            }
          } else {
            starterLine = waiver;
          }
          starterLine = Math.max(starterLine, waiver);
        }
        // ES-3 / ES-4: the lineup share of each row's level (expected starts).
        var es = null;
        if (esMode && method !== "no_players") {
          var lp = lineup.positions[pos];
          var sigRel = family === "chart" ? chartSigma[pos].sigma_rel * esConfidence : lp.sigma_rel;
          var sigFloor = family === "chart" ? 0 : lp.sigma_floor;
          es = esPositionParts(work, S, Number(setting.teams) || 0, waiver, starterLine, lp.m, lineup.bye,
            sigRel, sigFloor);
          es.sigmaRel = sigRel;
          es.sigmaFloor = sigFloor;
          es.m = lp.m;
          // JEG-969: apply promotion/demotion model if enabled
          if (promoEnabled && promoWeeksRemaining > 0) {
            es = esApplyPromotionModel(es, work, S, Number(setting.teams) || 0, pos, promoWeeksRemaining, waiver);
            es.sigmaRel = sigRel;
            es.sigmaFloor = sigFloor;
            es.m = lp.m;
          }
        }
        var bsum = 0, ssum = 0, vsum = 0;
        work.forEach(function (r, i) {
          var rank = i + 1;
          var v = Math.max(0, r.native - waiver);
          var bsl, ssl, part = es ? es.parts[i] : null;
          if (part) {
            // ES-5: start-worthy part and fill-in part (bsl := fi, ssl := sw).
            bsl = part.benchPart;
            ssl = part.starterPart;
          } else {
            bsl = Math.max(0, Math.min(r.native, starterLine) - waiver);
            ssl = Math.max(0, r.native - starterLine);
          }
          bsum += bsl; ssum += ssl; vsum += v;
          // JEG-530: option form parts (convex upside); null when not in ES mode.
          var optBsl = part ? part.optionBenchPart : null;
          var optSsl = part ? part.optionStarterPart : null;
          playersOut[r.key] = { pos: pos, native: r.native, estimated: r.estimated, rank: rank,
            role: rank <= S ? "starter" : (rank <= N ? "bench" : "waiver"),
            vorp: v, benchSlice: bsl, starterSlice: ssl, adjusted: 0, vorpDisplay: 0,
            lineupShare: part ? part.lineupShare : null, startWorthy: part ? part.startWorthy : null,
            optionBenchSlice: optBsl, optionStarterSlice: optSsl,
            optionAdjusted: 0, timingAdjusted: 0 };
        });
        groups[vpGroupKey(pos, "starter")] = ssum;
        groups[vpGroupKey(pos, "bench")] = bsum;
        surplusTotal += vsum;
        positions[pos] = { dedicated: a.dedicated, superflex: a.superflex, flex: a.flex, bench: a.bench,
          starters: S, rostered: N, listed: own.length, nEstimated: Object.keys(estimates).length,
          estimates: estimates, method: method, waiver: waiver, starterLine: starterLine,
          avail: es ? es.avail : null, bands: es ? es.bands : null,
          lineup: es ? { m: es.m, unavailable: es.unavailable, nPerTeam: es.nPerTeam,
            sigmaRel: es.sigmaRel, sigmaFloor: es.sigmaFloor } : null };
        if (a.replacement !== undefined) {
          VP_LEAGUE_DEPTH_FIELDS.forEach(function (f) { positions[pos][f] = a[f]; });
        }
      });
      var total = 0;
      POSITION_ORDER.forEach(function (pos) {
        total += groups[vpGroupKey(pos, "starter")] + groups[vpGroupKey(pos, "bench")];
      });
      var sSum = 0, bSum = 0;
      POSITION_ORDER.forEach(function (pos) {
        sSum += groups[vpGroupKey(pos, "starter")];
        bSum += groups[vpGroupKey(pos, "bench")];
      });
      var hasWeights = total > 0;
      var starterMix = null, benchMix = null, weights = null;
      if (hasWeights) {
        if (sSum > 0) {
          starterMix = {};
          POSITION_ORDER.forEach(function (pos) { starterMix[pos] = groups[vpGroupKey(pos, "starter")] / sSum; });
        }
        if (bSum > 0) {
          benchMix = {};
          POSITION_ORDER.forEach(function (pos) { benchMix[pos] = groups[vpGroupKey(pos, "bench")] / bSum; });
        }
        weights = vpEmptyGroups();
        POSITION_ORDER.forEach(function (pos) {
          var sm = starterMix ? starterMix[pos] : 0;
          var bm = benchMix ? benchMix[pos] : 0;
          if (esMode && bsInput === null) {
            // ES-15.1: the source's own implied weights, each group's share
            // of its parts (the bench share is an output).
            weights[vpGroupKey(pos, "starter")] = groups[vpGroupKey(pos, "starter")] / total;
            weights[vpGroupKey(pos, "bench")] = groups[vpGroupKey(pos, "bench")] / total;
          } else if (starterMix && benchMix) {
            weights[vpGroupKey(pos, "starter")] = (1 - bsInput) * sm;
            weights[vpGroupKey(pos, "bench")] = bsInput * bm;
          } else {
            weights[vpGroupKey(pos, "starter")] = sm;
            weights[vpGroupKey(pos, "bench")] = bm;
          }
        });
      }
      out[src] = { family: family, status: inI[src] ? "included" : (sources[src].status || "excluded"),
        included: !!inI[src], label: vpLabel(sources, src), positions: positions, players: playersOut,
        groups: groups, totalVorp: total, surplusTotal: surplusTotal, hasWeights: hasWeights, starterMix: starterMix,
        benchMix: benchMix, weights: weights, allocation: srcAlloc };
    });

    // --- VP-4 DDF weights.
    // JEG-1569: which sources set the split. "all" (DDF_VALUE_SPLIT_DEFAULT,
    // live): every source in I, with the JEG-1366 2-QB rule. "charts"
    // (setting.ddf_split, or the engine-local global DDF_VALUE_SPLIT): the
    // charts in I set the split DDF Value and the charts are priced on, with
    // no 2-QB projection rule; the projections in I set their own split, which
    // prices the projection sources and so DDF Projections. No chart with
    // weights: every source, as "all". No projection with weights: the
    // projections are priced on the charts' split.
    var ddfSplit = vpDdfSplit(setting);
    function vpWeightsOver(splitSrc, twoQbRule) {
      var Sraw = {}, Braw = {};
      POSITION_ORDER.forEach(function (pos) {
        var ss = 0, sn = 0, bs = 0, bn = 0;
        splitSrc.forEach(function (src) {
          var o = out[src];
          if (!o.hasWeights || o.positions[pos].method === "no_players") return;
          if (o.starterMix) { ss += o.starterMix[pos]; sn += 1; }
          if (o.benchMix) { bs += o.benchMix[pos]; bn += 1; }
        });
        Sraw[pos] = sn ? ss / sn : 0;
        Braw[pos] = bn ? bs / bn : 0;
      });
      var sumS = 0, sumB = 0;
      POSITION_ORDER.forEach(function (pos) { sumS += Sraw[pos]; sumB += Braw[pos]; });
      var bsStar;
      var W = vpEmptyGroups();
      if (esMode && bsInput === null) {
        // ES-15.1: the mean of the sources' own weights per group (over the
        // sources VP-4.1 counts at that position), renormalized to 1. The bench
        // share applied is the bench groups' total: an output.
        var Wraw = vpEmptyGroups(), wTotal = 0;
        POSITION_ORDER.forEach(function (pos) {
          VP_ROLES.forEach(function (role) {
            var g = vpGroupKey(pos, role), sum = 0, n = 0;
            splitSrc.forEach(function (src) {
              var o = out[src];
              if (!o.hasWeights || o.positions[pos].method === "no_players") return;
              sum += o.weights[g]; n += 1;
            });
            Wraw[g] = n ? sum / n : 0;
            wTotal += Wraw[g];
          });
        });
        bsStar = 0;
        POSITION_ORDER.forEach(function (pos) {
          VP_ROLES.forEach(function (role) {
            var g = vpGroupKey(pos, role);
            W[g] = wTotal > 0 ? Wraw[g] / wTotal : 0;
          });
          bsStar += W[vpGroupKey(pos, "bench")];
        });
      } else {
        bsStar = sumB === 0 ? 0 : (sumS === 0 ? 1 : bsInput);
        POSITION_ORDER.forEach(function (pos) {
          W[vpGroupKey(pos, "starter")] = sumS > 0 ? (1 - bsStar) * Sraw[pos] / sumS : 0;
          W[vpGroupKey(pos, "bench")] = sumB > 0 ? bsStar * Braw[pos] / sumB : 0;
        });
      }
      // JEG-1366: in a 2-QB league with no superflex slot the QB groups are the
      // mean over the included projections; RB/WR/TE keep their relative shares
      // of the rest (with a fixed bench share, starters and bench separately).
      var twoQbProjs = !twoQbRule || !usesTwoQbNativeShare({ QB: (setting.slots || {}).QB, SUPERFLEX: setting.superflex }) ? []
        : included.filter(function (src) {
          var o = out[src];
          return o.family === "projection" && o.hasWeights && o.positions.QB.method !== "no_players";
        });
      if (twoQbProjs.length && esMode && bsInput === null) {
        var qW = {};
        VP_ROLES.forEach(function (role) {
          var sum = 0;
          twoQbProjs.forEach(function (src) { sum += out[src].weights[vpGroupKey("QB", role)]; });
          qW[role] = sum / twoQbProjs.length;
        });
        var restW = 0;
        Object.keys(W).forEach(function (g) { if (g.indexOf("QB|") !== 0) restW += W[g]; });
        var scaleW = restW > 0 ? (1 - qW.starter - qW.bench) / restW : 0;
        Object.keys(W).forEach(function (g) {
          W[g] = g.indexOf("QB|") === 0 ? qW[g.split("|")[1]] : W[g] * scaleW;
        });
        bsStar = 0;
        POSITION_ORDER.forEach(function (pos) { bsStar += W[vpGroupKey(pos, "bench")]; });
      } else if (twoQbProjs.length) {
        [["starter", "starterMix", 1 - bsStar], ["bench", "benchMix", bsStar]].forEach(function (spec) {
          var role = spec[0], mix = spec[1], target = spec[2], sum = 0, n = 0;
          twoQbProjs.forEach(function (src) { if (out[src][mix]) { sum += out[src][mix].QB; n += 1; } });
          if (!n) return;
          var q = target * sum / n, rest = 0;
          POSITION_ORDER.forEach(function (pos) { if (pos !== "QB") rest += W[vpGroupKey(pos, role)]; });
          var scale = rest > 0 ? (target - q) / rest : 0;
          POSITION_ORDER.forEach(function (pos) {
            var g = vpGroupKey(pos, role);
            W[g] = pos === "QB" ? q : W[g] * scale;
          });
        });
      }
      return { W: W, bsStar: bsStar, Sraw: Sraw, Braw: Braw };
    }
    var splitCharts = [], splitProjs = [];
    if (ddfSplit === "charts") {
      splitCharts = included.filter(function (src) { return out[src].family === "chart" && out[src].hasWeights; });
      splitProjs = included.filter(function (src) { return out[src].family === "projection" && out[src].hasWeights; });
    }
    var vw = splitCharts.length ? vpWeightsOver(splitCharts, false) : vpWeightsOver(included, true);
    var W = vw.W, bsStar = vw.bsStar, Sraw = vw.Sraw, Braw = vw.Braw;
    var Wp = splitCharts.length && splitProjs.length ? vpWeightsOver(splitProjs, false).W : null;
    var WBase = {};
    Object.keys(W).forEach(function (g) { WBase[g] = W[g]; });
    var shares = setting.position_shares;
    if (shares && typeof shares === "object") {
      // JEG-1616: W takes the reader's shares as they are. The projections keep
      // their own split, scaled by the change the reader made to W (share / W's
      // own share) and renormalized to 1, so a small edit is a small change.
      var wpTotal = 0;
      POSITION_ORDER.forEach(function (pos) {
        var stKey = vpGroupKey(pos, "starter"), beKey = vpGroupKey(pos, "bench");
        var sum = WBase[stKey] + WBase[beKey];
        if (vpFinite(shares[pos]) && sum > 0) {
          W[stKey] = WBase[stKey] * shares[pos] / sum;
          W[beKey] = WBase[beKey] * shares[pos] / sum;
          if (Wp) {
            Wp[stKey] = Wp[stKey] * shares[pos] / sum;
            Wp[beKey] = Wp[beKey] * shares[pos] / sum;
          }
        }
        if (Wp) wpTotal += Wp[stKey] + Wp[beKey];
      });
      if (Wp && wpTotal > 0) Object.keys(Wp).forEach(function (g) { Wp[g] /= wpTotal; });
    }

    // --- VP-5 budgets, rates, Adjusted, VORP display.
    var budgets = vpEmptyGroups();
    Object.keys(W).forEach(function (g) { budgets[g] = pie * W[g]; });
    // JEG-1569: the projections' own budgets ("charts" split only).
    var budgetsProj = null;
    if (Wp) {
      budgetsProj = vpEmptyGroups();
      Object.keys(Wp).forEach(function (g) { budgetsProj[g] = pie * Wp[g]; });
    }
    sourceKeys.forEach(function (src) {
      var o = out[src];
      var srcBudgets = budgetsProj && o.family === "projection" ? budgetsProj : budgets;
      if (budgetsProj) o.budgets = srcBudgets;
      var rates = vpEmptyGroups();
      var funded = {};
      Object.keys(srcBudgets).forEach(function (g) { funded[g] = srcBudgets[g]; });
      var moved = [], unpaid = [];
      if (o.hasWeights) {
        POSITION_ORDER.forEach(function (pos) {
          VP_ROLES.forEach(function (role) {
            var g = vpGroupKey(pos, role);
            var other = vpGroupKey(pos, role === "starter" ? "bench" : "starter");
            if (o.groups[g] === 0 && srcBudgets[g] > 0) {
              if (o.groups[other] > 0) {
                funded[other] += srcBudgets[g];
                funded[g] = 0;
                moved.push({ from: g, to: other, amount: srcBudgets[g] });
              } else {
                unpaid.push({ group: g, amount: srcBudgets[g] });
              }
            }
          });
        });
        Object.keys(rates).forEach(function (g) { rates[g] = o.groups[g] > 0 ? funded[g] / o.groups[g] : 0; });
      }
      // VP-5.6: one factor per source so its value above waivers sums to the
      // pie (ES-15.4: over the surplus, which the parts no longer equal).
      var vorpFactor = o.hasWeights && o.surplusTotal > 0 ? pie / o.surplusTotal : 0;
      Object.keys(o.players).forEach(function (k) {
        var r = o.players[k];
        if (!o.hasWeights) { r.adjusted = 0; r.vorpDisplay = 0; r.optionAdjusted = 0; r.timingAdjusted = 0; return; }
        var rbench = rates[vpGroupKey(r.pos, "bench")];
        var rstarter = rates[vpGroupKey(r.pos, "starter")];
        r.adjusted = rbench * r.benchSlice + rstarter * r.starterSlice;
        r.vorpDisplay = r.vorp * vorpFactor;
        // JEG-530: option-form adjusted value (convex upside) through the
        // same share-form rates. The option premium is the difference.
        if (r.optionBenchSlice !== null && r.optionStarterSlice !== null) {
          r.optionAdjusted = rbench * r.optionBenchSlice + rstarter * r.optionStarterSlice;
        } else {
          r.optionAdjusted = r.adjusted;
        }
        // JEG-528: timing-adjusted value. The bench (fill-in) part is scaled
        // by the fraction of the season remaining (horizon). Starter part is
        // unaffected (starters produce every week they play).
        r.timingAdjusted = rbench * r.benchSlice * timingFactor + rstarter * r.starterSlice;
      });
      o.rates = rates;
      o.unfundedMoved = moved;
      o.unfundedGroups = unpaid;
      o.vorpFactor = vorpFactor;
    });

    // --- VP-6 rows.
    var rowKeys = Object.keys(allKeys).sort(vpNumKey);
    var rows = {};
    var selection = Array.isArray(input.compositeInputs) ? input.compositeInputs : null;
    // JEG-1073 (Jeremy, 2026-10-25): DDF Value = the Adjusted trade charts
    // (FantasyCalc, USA Today, FantasyPros, CBS), equal weight. The projections
    // version is the alternate. This reverses JEG-804. With no chart in I the
    // blended value is unavailable (null), never a fallback to projections
    // (Jeremy, 2026-10-25). JEG-2063 narrows that to weeks with
    // MIN_CURRENT_CHARTS current charts: under it, blended = the projections.
    var notHidden = function (k) { return !isHidden[k]; };
    var ddfBasis = vpDdfBasis(chartsI.filter(notHidden).length, projI.filter(notHidden).length);
    var blendedI = ddfBasis === "projections" ? projI : chartsI;
    var versionSources = {
      blended: blendedI,
      charts: chartsI,
      projections: projI
    };
    // Per projection: its held players {key: true}, or null when unknown (projectionHolds).
    var heldBy = {};
    sourceKeys.forEach(function (src) {
      if (familyOf(src) !== "projection") return;
      heldBy[src] = Array.isArray(sources[src].held) ? {} : null;
      if (heldBy[src]) sources[src].held.forEach(function (k) { heldBy[src][k] = true; });
    });
    // A current, not hidden projection that prices the position, does not list him and does not hold him: his implied
    // 0 there (JEG-1992). The row lists the ones in the reader's selection, only when there is one; the Indexed basis
    // ignores the selection (VP-6.4).
    function isImpliedZero(src, key, status) {
      return status === "unlisted" && Boolean(heldBy[src]) && !heldBy[src][key] && Boolean(inI[src]) && !isHidden[src];
    }
    function rowCell(src, key) {
      var o = out[src];
      var pos = posOf(key);
      var p = o.players[key];
      if (p) {
        return { status: p.estimated ? "estimated" : "listed", player: p };
      }
      if (o.positions[pos].method === "no_players") {
        return { status: "no_players", reason: o.label + " doesn't price " + pos };
      }
      if (o.family === "projection") {
        // Held is not unlisted (JEG-2098); the page adds why (projectionMissReason).
        if (heldBy[src] && heldBy[src][key]) {
          return { status: "held", reason: o.label + " projects this player, but we hold its number back" };
        }
        return { status: "unlisted", reason: o.label + " doesn't project this player" };
      }
      return { status: "below_depth", reason: "Below rosterable depth; " + o.label + " doesn't list him" };
    }
    rowKeys.forEach(function (key) {
      var row = { key: key, pos: posOf(key), name: players[key] && players[key].name,
        meanPpg: vpFinite(meanPpg[key]) ? meanPpg[key] : null,
        adjusted: {}, vorp: {}, indexed: {}, estimated: {}, estimatedPath: {}, reasons: {}, ddfByVersion: {} };
      sourceKeys.forEach(function (src) {
        var c = rowCell(src, key);
        if (c.player) {
          row.adjusted[src] = c.player.adjusted;
          row.vorp[src] = c.player.vorpDisplay;
          if (c.player.estimated) {
            var est = out[src].positions[row.pos].estimates[key];
            row.estimated[src] = est.reason;
            row.estimatedPath[src] = est.path;
          }
        } else if (c.status === "below_depth") {
          row.adjusted[src] = 0;
          row.vorp[src] = 0;
          row.reasons[src] = c.reason;
        } else {
          row.adjusted[src] = null;
          row.vorp[src] = null;
          row.reasons[src] = c.reason;
          if (isImpliedZero(src, key, c.status) && (!selection || selection.indexOf(src) !== -1)) (row.impliedZero = row.impliedZero || []).push(src);
        }
      });
      // ES-10: the blended mean over I of the sources' lineup share of his
      // level and of P(X > l), over the sources with him on their work list.
      row.lineupShare = null;
      row.startWorthy = null;
      row.lineupShareBySource = {};
      if (esMode) {
        var shSum = 0, swSum = 0, shN = 0;
        sourceKeys.forEach(function (src) {
          var p = out[src].players[key];
          if (!p || p.lineupShare === null) return;
          row.lineupShareBySource[src] = p.lineupShare;
          if (!inI[src]) return;
          shSum += p.lineupShare; swSum += p.startWorthy; shN += 1;
        });
        if (shN) { row.lineupShare = shSum / shN; row.startWorthy = swSum / shN; }
      }
      // JEG-530: option value = mean over I of (optionAdjusted - adjusted).
      // JEG-528: timing value = mean over I of (adjusted - timingAdjusted).
      // Both are separate series; DDF Value is unchanged.
      row.optionValue = null;
      row.timingValue = null;
      if (esMode) {
        var optSum = 0, optN = 0, timeSum = 0, timeN = 0;
        included.forEach(function (src) {
          if (isHidden[src]) return;
          var p = out[src].players[key];
          if (!p) return;
          if (vpFinite(p.optionAdjusted) && vpFinite(p.adjusted)) {
            optSum += p.optionAdjusted - p.adjusted;
            optN += 1;
          }
          if (vpFinite(p.timingAdjusted) && vpFinite(p.adjusted)) {
            timeSum += p.adjusted - p.timingAdjusted;
            timeN += 1;
          }
        });
        if (optN) row.optionValue = optSum / optN;
        if (timeN) row.timingValue = timeSum / timeN;
      }
      Object.keys(versionSources).forEach(function (version) {
        var keys = versionSources[version].filter(function (k) {
          // JEG-930 (Jeremy, 2026-10-23): the charts-only version ignores the blend selection.
          return version === "charts" || !selection || selection.indexOf(k) !== -1;
        });
        // JEG-569 part 2: hidden (held) sources are excluded from the DDF
        // blend.  They contributed to weights and pie so no other source's
        // Adjusted/VORP values change; the DDF blend is recomputed from the
        // remaining visible sources.
        var used = [], sum = 0;
        keys.forEach(function (k) {
          if (isHidden[k]) return;
          var v = row.adjusted[k];
          // JEG-2081 (Jeremy, 2026-12-22, "Count it as 0"): a projection that prices the position but does not list
          // him counts 0 in DDF Value, the implied 0 a chart already gets (VP-6.2). One held for him, or whose holds
          // are unknown, is not in impliedZero and is skipped (projectionHolds). row.adjusted stays null.
          if (!vpFinite(v) && row.impliedZero && row.impliedZero.indexOf(k) !== -1) v = 0;
          if (!vpFinite(v)) return;
          used.push(k); sum += v;
        });
        var blendValue = used.length ? sum / used.length : null;
        if (basisPlan && version === "blended") {
          var wm = vpWeightedMean(row.adjusted, basisPlan.keys, basisPlan.weights);
          used = wm.used; blendValue = wm.value;
        }
        // One source pricing him is a low-confidence note only when the
        // reader chose several; a one-source basis is not "only one source".
        var oneIsThin = !(basisPlan && version === "blended" && basisPlan.keys.length === 1);
        var entry = { value: blendValue, count: used.length, sources: used,
          lowConfidence: used.length === 1 && oneIsThin, reason: null };
        if (!included.length) entry.reason = "No source available this week";
        else if (!used.length) entry.reason = "No source prices this player";
        else if (used.length === 1 && oneIsThin) entry.reason = "Only one source prices this player";
        row.ddfByVersion[version] = entry;
      });
      rows[key] = row;
    });

    // --- VP-6.4 Indexed. Its basis is blended DDF Value over I. Reading
    // (VP-1.5): the reader's input selection "never changes ... any source's
    // values", and Indexed is a source's values, so the basis ignores the
    // selection; with no selection it is exactly the displayed blended value.
    // JEG-569 part 2: hidden sources are excluded from the basis (consistent
    // with the DDF blend) so fixedPieIndexed holds.
    // JEG-1073: the Indexed basis is the blended DDF Value, now the Adjusted
    // chart average (Jeremy, 2026-10-25: Indexed is just the scaling). Use
    // versionSources.blended so the basis stays equal to the displayed
    // blended DDF Value.
    var indexBasis = {};
    rowKeys.forEach(function (key) {
      // JEG-1044: with a reader basis the Indexed basis is that basis (the
      // blended value), so every chart is rescaled to it.
      if (basisPlan) { indexBasis[key] = rows[key].ddfByVersion.blended.value; return; }
      var sum = 0, n = 0;
      versionSources.blended.forEach(function (k) {
        if (isHidden[k]) return;
        var v = rows[key].adjusted[k];
        // JEG-2081: the implied 0 DDF Value counts, so the basis (and the bench-share readout) is DDF Value.
        if (!vpFinite(v) && isImpliedZero(k, key, rowCell(k, key).status)) v = 0;
        if (!vpFinite(v)) return;
        sum += v; n += 1;
      });
      indexBasis[key] = n ? sum / n : null;
    });
    var indexed = {};
    sourceKeys.forEach(function (src) {
      var o = out[src];
      if (o.family !== "chart") return;
      var ddfTotal = 0, nativeTotal = 0, n = 0;
      POSITION_ORDER.forEach(function (pos) {
        listed[src][pos].forEach(function (r) {
          var d = indexBasis[r.key];
          if (!vpFinite(d)) return;
          ddfTotal += d; nativeTotal += r.native; n += 1;
        });
      });
      // Ruling 7 (JEG-508): a basis total <= 0 gives a null factor, never 0.
      var factor = n && nativeTotal > 0 && ddfTotal > 0 ? ddfTotal / nativeTotal : null;
      indexed[src] = { factor: factor, sharedPlayers: n, ddfTotal: ddfTotal, nativeTotal: nativeTotal };
      o.indexedFactor = factor;
      rowKeys.forEach(function (key) {
        var row = rows[key];
        var p = o.players[key];
        if (p) {
          row.indexed[src] = factor === null ? null : p.native * factor;
          if (factor === null) row.reasons[src] = row.reasons[src] || "Not enough shared players to index";
        } else {
          // Lead's ruling 4 (JEG-508): with a null factor the whole chart's
          // Indexed series is null, players below rosterable depth included.
          row.indexed[src] = factor !== null && row.adjusted[src] === 0 ? 0 : null;
        }
      });
    });
    sourceKeys.forEach(function (src) {
      if (out[src].family === "projection") {
        out[src].indexedFactor = null;
        rowKeys.forEach(function (key) { rows[key].indexed[src] = rows[key].adjusted[src]; });
      }
    });

    // --- VP-7 slot fill, tiers, ranking.
    var slotFill = allocation;
    if (!slotFill) {
      var ddfOrders = {};
      POSITION_ORDER.forEach(function (pos) {
        ddfOrders[pos] = rowKeys.filter(function (k) {
          return rows[k].pos === pos && vpFinite(rows[k].ddfByVersion.blended.value);
        }).map(function (k) { return { key: k, score: rows[k].ddfByVersion.blended.value }; })
          .sort(function (a, b) { return a.score !== b.score ? b.score - a.score : vpNumKey(a.key, b.key); });
      });
      slotFill = vpAllocate(ddfOrders, setting);
    }
    vpAssignTiers(rows, rowKeys, slotFill);
    var defaultRanking = vpDefaultRanking(rows, rowKeys);

    // ES-14 readout: the bench tier's share of each position's blended DDF
    // Value and of the whole (players ranked S_p+1..N_p on the projected-
    // points order of VP-2.2, over every player in that order; blended over
    // I, the reader's input selection ignored like the Indexed basis).
    var readout = null;
    if (!degenerate) {
      readout = { QB: null, RB: null, WR: null, TE: null, overall: null,
        override: esMode ? bsOverride !== null : true,
        overrideValue: esMode ? bsOverride : bsInput,
        fillInShare: bsStar,
        method: esMode ? "expected-starts" : "fixed-share" };
      var benchAll = 0, totalAll = 0;
      POSITION_ORDER.forEach(function (pos) {
        var bench = 0, total = 0;
        ppgOrder[pos].forEach(function (r, i) {
          var v = indexBasis[r.key];
          if (!vpFinite(v)) return;
          total += v;
          if (i >= allocation[pos].starters && i < allocation[pos].rostered) bench += v;
        });
        readout[pos] = total > 0 ? bench / total : null;
        benchAll += bench; totalAll += total;
      });
      readout.overall = totalAll > 0 ? benchAll / totalAll : null;
    }

    var result = {
      version: VALUE_PIPELINE_VERSION,
      setting: setting,
      pie: pie,
      method: esMode ? "expected-starts" : "slices",
      benchShare: readout,
      benchShareInput: bsInput,
      benchShareOverride: esMode ? bsOverride : null,
      lineup: lineup,
      chartSigma: chartSigma,
      benchShareApplied: bsStar,
      included: included,
      excluded: excluded,
      basis: basisAsked ? { mode: basisAsked.mode, requested: basisAsked.asked.slice(),
        applied: !!basisPlan, members: basisPlan ? basisPlan.keys.slice() : [],
        weights: basisPlan ? Object.assign({}, basisPlan.weights) : {},
        fellBackToDefault: !basisPlan } : null,
      degenerate: degenerate,
      // JEG-2063: the family DDF Value (blended) averages this run.
      ddfBasis: ddfBasis,
      meanPpg: meanPpg,
      allocation: allocation,
      slotFill: slotFill,
      fillSets: fillSets,
      starterMixMean: Sraw,
      benchMixMean: Braw,
      ddfWeights: W,
      ddfWeightsBeforeShares: WBase,
      budgets: budgets,
      sources: out,
      indexed: indexed,
      rows: rows,
      defaultRanking: defaultRanking,
      timingFactor: timingFactor
    };
    // JEG-1569: present only on the "charts" split, so the live result is unchanged.
    if (ddfSplit === "charts") {
      result.ddfSplit = splitCharts.length ? "charts" : "all";
      result.ddfWeightsProjections = Wp;
      result.budgetsProjections = budgetsProj;
    }
    return result;
  }

  // VP-7.3 "a DDF Value of 0 is waiver": a value within this of 0 counts as 0.
  // The engine and value_reference.py agree to 1e-9; their float noise (e.g.
  // 1.2e-18 here vs 0.0 there) must not split a tier (JEG-1853).
  var VP_TIER_ZERO = 1e-9;

  // VP-7.3: each row's tier from its rank on the blended DDF Value.
  function vpAssignTiers(rows, rowKeys, slotFill) {
    POSITION_ORDER.forEach(function (pos) {
      var ranked = rowKeys.filter(function (k) {
        return rows[k].pos === pos && vpFinite(rows[k].ddfByVersion.blended.value);
      }).sort(function (a, b) {
        var da = rows[a].ddfByVersion.blended.value, db = rows[b].ddfByVersion.blended.value;
        if (da !== db) return db - da;
        var ma = rows[a].meanPpg, mb = rows[b].meanPpg;
        if (ma !== mb) {
          if (ma === null) return 1;
          if (mb === null) return -1;
          return mb - ma;
        }
        return vpNumKey(a, b);
      });
      ranked.forEach(function (k, i) {
        var rank = i + 1;
        var v = rows[k].ddfByVersion.blended.value;
        rows[k].tier = Math.abs(v) <= VP_TIER_ZERO ? "waiver"
          : (rank <= slotFill[pos].starters ? "starter" : (rank <= slotFill[pos].rostered ? "bench" : "waiver"));
      });
    });
    rowKeys.forEach(function (k) { if (rows[k].tier === undefined) rows[k].tier = null; });
  }

  function vpDefaultRanking(rows, rowKeys) {
    return rowKeys.slice().sort(function (a, b) {
      var da = rows[a].ddfByVersion.blended.value, db = rows[b].ddfByVersion.blended.value;
      var fa = vpFinite(da), fb = vpFinite(db);
      if (fa !== fb) return fa ? -1 : 1;
      if (fa && da !== db) return db - da;
      return vpNumKey(a, b);
    });
  }

  // JEG-1335: one result from the runs at each vertex of the seat mix. Values
  // are the weight-average (vpBlend); the allocation, slot fill and fill sets
  // are the heaviest vertex's, and the tiers and ranking are recomputed on
  // the blended values. Mirrors value_reference._blend_runs.
  // JEG-1335: a source's per-player records after the blend. A player off the
  // source's work list in one allocation holds 0 there, so his adjusted value
  // (and display VORP, option and timing values) is the weight-average with 0
  // for that allocation, as his row's value is, and the source still sums to
  // the pie. Players on the list only in other allocations rank after the
  // heaviest allocation's. Each slice is restated at the blended rate,
  // sum_v w_v * rate_v * slice_v / rate, so rate x slice adds up to the
  // blended value for each player and group. Twin of
  // value_reference._blend_source_players.
  var VP_SLICE_FIELDS = [["benchSlice", "bench"], ["starterSlice", "starter"],
    ["optionBenchSlice", "bench"], ["optionStarterSlice", "starter"]];
  var VP_SOURCE_VALUE_FIELDS = ["adjusted", "vorpDisplay", "optionAdjusted", "timingAdjusted"];
  // JEG-1335: Indexed stays one factor per chart under the seat mix (VP-6.4,
  // JEG-482): the factor is the weight-average of the allocations' factors,
  // and every player the blended chart prices is his native times it. A
  // player priced in only some allocations would otherwise carry a part
  // value there and could sit below a player the chart ranks lower.
  function vpReindexBlended(out) {
    Object.keys(out.indexed || {}).forEach(function (src) {
      var f = out.indexed[src].factor, o = (out.sources || {})[src];
      if (!vpFinite(f) || !o || !vpIsPlainObject(o.players)) return;
      Object.keys(o.players).forEach(function (k) {
        if (out.rows[k]) out.rows[k].indexed[src] = o.players[k].native * f;
      });
    });
  }

  function vpBlendSourcePlayers(mix, runs, out) {
    var tot = 0, heavy = 0;
    mix.forEach(function (v, j) { tot += v[0]; if (v[0] > mix[heavy][0]) heavy = j; });
    Object.keys(out.sources || {}).forEach(function (src) {
      var o = out.sources[src], rates = o.rates || {}, players = o.players;
      var vsrc = runs.map(function (r) { return (r.sources || {})[src] || {}; });
      // A budget moved to the other role, or unpaid, in some allocations: the
      // blended amount is the weight-average with 0 where it was not.
      [["unfundedMoved", ["from", "to"]], ["unfundedGroups", ["group"]]].forEach(function (fk) {
        var field = fk[0], kf = fk[1];
        if (!Array.isArray(o[field])) return;
        var acc = {}, order = [];
        mix.forEach(function (v, j) {
          (vsrc[j][field] || []).forEach(function (rec) {
            var id = kf.map(function (f) { return rec[f]; }).join("\u0000");
            if (!Object.prototype.hasOwnProperty.call(acc, id)) { acc[id] = { rec: rec, amount: 0 }; order.push(id); }
            acc[id].amount += v[0] * rec.amount;
          });
        });
        o[field] = order.map(function (id) {
          var out1 = {};
          kf.forEach(function (f) { out1[f] = acc[id].rec[f]; });
          out1.amount = acc[id].amount / tot;
          return out1;
        });
      });
      if (!vpIsPlainObject(players)) return;
      // The work order: the heaviest allocation's, then the players on the
      // list only in other allocations, by their own rank there.
      var hp = vsrc[heavy].players || {}, byPos = {};
      Object.keys(players).forEach(function (k) {
        var pl = players[k];
        if (vpIsPlainObject(pl) && vpFinite(pl.rank)) (byPos[pl.pos] = byPos[pl.pos] || []).push(k);
      });
      Object.keys(byPos).forEach(function (q) {
        byPos[q].sort(function (a, b) {
          var ia = Object.prototype.hasOwnProperty.call(hp, a) ? 0 : 1, ib = Object.prototype.hasOwnProperty.call(hp, b) ? 0 : 1;
          if (ia !== ib) return ia - ib;
          if (players[a].rank !== players[b].rank) return players[a].rank - players[b].rank;
          return a < b ? -1 : a > b ? 1 : 0;
        });
        byPos[q].forEach(function (k, n) { players[k].rank = n + 1; });
      });
      Object.keys(players).forEach(function (k) {
        var pl = players[k];
        if (!vpIsPlainObject(pl)) return;
        var recs = mix.map(function (v, j) {
          var rs = (runs[j].sources || {})[src] || {};
          return [v[0], (rs.players || {})[k] || {}, rs.rates || {}];
        });
        VP_SOURCE_VALUE_FIELDS.forEach(function (f) {
          if (!vpFinite(pl[f])) return;
          var t = 0;
          recs.forEach(function (x) { t += x[0] * (vpFinite(x[1][f]) ? x[1][f] : 0); });
          pl[f] = t / tot;
        });
        VP_SLICE_FIELDS.forEach(function (fk) {
          var f = fk[0], g = pl.pos + "|" + fk[1], rate = rates[g];
          if (!vpFinite(pl[f]) || !vpFinite(rate) || rate === 0) return;
          var part = 0;
          recs.forEach(function (x) { if (vpFinite(x[1][f]) && vpFinite(x[2][g])) part += x[0] * x[2][g] * x[1][f]; });
          pl[f] = part / tot / rate;
        });
        // Value above waivers is restated at the blended display factor, so
        // vorp x factor is the blended display VORP, as for a single run.
        if (vpFinite(pl.vorp) && vpFinite(pl.vorpDisplay) && vpFinite(o.vorpFactor) && o.vorpFactor > 0) {
          pl.vorp = pl.vorpDisplay / o.vorpFactor;
        }
      });
    });
  }

  function vpBlendRuns(mix, runs) {
    var parts = mix.map(function (v, j) { return [v[0], runs[j]]; });
    var out = vpBlend(parts);
    vpBlendSourcePlayers(mix, runs, out);
    vpReindexBlended(out);
    var heavy = 0;
    mix.forEach(function (v, j) { if (v[0] > mix[heavy][0]) heavy = j; });
    var alloc = mix[heavy][1];
    var rows = out.rows, rowKeys = Object.keys(runs[heavy].rows);
    // A row's estimate and reason labels start as the heaviest allocation's;
    // the estimates made only in lighter ones are added below.
    Object.keys(rows).forEach(function (k) {
      var hr = runs[heavy].rows[k];
      if (!hr) return;
      ["estimated", "estimatedPath", "reasons"].forEach(function (f) {
        if (Object.prototype.hasOwnProperty.call(hr, f)) rows[k][f] = vpIsPlainObject(hr[f]) ? Object.assign({}, hr[f]) : hr[f];
      });
    });
    // JEG-2143: a player one chart estimates only in a lighter allocation has part of that estimate in his blended value,
    // so his row is marked too, with the label of the heaviest allocation that estimated him; the "below rosterable
    // depth" reason is then no longer true. Labels only: no value is read or written here.
    mix.map(function (v, j) { return j; }).sort(function (a, b) { return mix[b][0] - mix[a][0] || a - b; }).forEach(function (j) {
      Object.keys(rows).forEach(function (k) {
        var r = rows[k], lr = runs[j].rows[k];
        Object.keys((lr && lr.estimated) || {}).forEach(function (src) {
          if (r.estimated[src]) return;
          r.estimated[src] = lr.estimated[src];
          r.estimatedPath[src] = lr.estimatedPath[src];
          delete r.reasons[src];
        });
      });
    });
    rowKeys.forEach(function (k) { delete rows[k].tier; });
    vpAssignTiers(rows, rowKeys, alloc);
    out.allocation = alloc;
    out.slotFill = alloc;
    out.fillSets = runs[heavy].fillSets;
    // The blended estimates are the union over the allocations, so the
    // estimated count is theirs (the heaviest run's count would drop an
    // estimate made only in a lighter allocation).
    Object.keys(out.sources || {}).forEach(function (src) {
      var pos = out.sources[src].positions || {};
      Object.keys(pos).forEach(function (q) {
        if (pos[q] && pos[q].estimates) pos[q].nEstimated = Object.keys(pos[q].estimates).length;
      });
    });
    out.defaultRanking = vpDefaultRanking(rows, rowKeys);
    out.allocationMix = mix.map(function (v) { return { weight: v[0], allocation: v[1] }; });
    var expected = {};
    POSITION_ORDER.forEach(function (pos) {
      expected[pos] = {};
      ["dedicated", "superflex", "flex", "bench", "starters", "rostered"].forEach(function (f) {
        var t = 0;
        mix.forEach(function (v) { t += v[0] * v[1][pos][f]; });
        expected[pos][f] = t;
      });
    });
    out.allocationExpected = expected;
    return out;
  }

  // Compact, JSON-safe summary for TradeValueCurveDiagnostics.valuePipeline
  // (VP-11). Player-level detail stays on the rows.
  function valuePipelineDiagnostics(result) {
    var sources = {};
    Object.keys(result.sources).forEach(function (src) {
      var o = result.sources[src];
      var positions = {};
      POSITION_ORDER.forEach(function (pos) {
        var p = o.positions[pos];
        var estimates = {};
        Object.keys(p.estimates).forEach(function (k) {
          var e = p.estimates[k];
          var peers = {};
          Object.keys(e.peers).forEach(function (peer) {
            var r = e.peers[peer];
            peers[peer] = { usable: r.usable, fitPlayers: r.fitPlayers, ratio: r.ratio, estimate: r.estimate };
          });
          estimates[k] = { path: e.path, peers: peers, curve: e.curve || null, raw: e.raw, cap: e.cap,
            capped: e.capped, value: e.value, reason: e.reason };
        });
        positions[pos] = { method: p.method, waiver: p.waiver, starterLine: p.starterLine,
          starters: p.starters, rostered: p.rostered, listed: p.listed, nEstimated: p.nEstimated,
          avail: p.avail, bands: p.bands, lineup: p.lineup, estimates: estimates };
        if (p.replacement !== undefined) {
          VP_LEAGUE_DEPTH_FIELDS.forEach(function (f) { positions[pos][f] = p[f]; });
        }
      });
      sources[src] = { family: o.family, included: o.included, totalVorp: o.totalVorp,
        surplusTotal: o.surplusTotal, groups: o.groups,
        weights: o.weights, starterMix: o.starterMix, benchMix: o.benchMix, rates: o.rates,
        unfundedGroups: o.unfundedGroups, unfundedMoved: o.unfundedMoved, vorpFactor: o.vorpFactor,
        indexedFactor: o.indexedFactor === undefined ? null : o.indexedFactor, positions: positions };
    });
    var diag = {
      version: result.version, setting: result.setting, pie: result.pie, method: result.method,
      benchShare: result.benchShare, benchShareInput: result.benchShareInput,
      benchShareOverride: result.benchShareOverride, lineup: result.lineup, chartSigma: result.chartSigma,
      benchShareApplied: result.benchShareApplied, included: result.included, excluded: result.excluded,
      basis: result.basis || null,
      degenerate: result.degenerate, ddfBasis: result.ddfBasis || null,
      ddfWeights: result.ddfWeights, allocation: result.allocation,
      slotFill: result.slotFill, fillSets: result.fillSets,
      allocationMix: result.allocationMix || null, allocationExpected: result.allocationExpected || null,
      seatSigma: vpSeatSigma(result.setting || {}),
      sources: sources
    };
    // JEG-1569: the split's keys, only on the "charts" split (the live diagnostics are unchanged).
    if (result.ddfSplit !== undefined) {
      diag.ddfSplit = result.ddfSplit;
      diag.ddfWeightsProjections = result.ddfWeightsProjections;
      Object.keys(sources).forEach(function (src) {
        if (result.sources[src].budgets) sources[src].budgets = result.sources[src].budgets;
      });
    }
    return diag;
  }

  // JEG-1177 (JEG-1176): the week-transition rule. Python twin:
  // pipelines/week_state.py; both are pinned to
  // tests/fixtures/week_state_vectors.json (tests/test_week_state.py).
  // entries: [{source, week}] for the sources that feed DDF Value at one
  // league setting, each with the week it serves. Default week = the newest
  // week when MORE than half serve it, else the week before (exactly half
  // stays on the week before; Jeremy, 2026-10-27). A source with no known
  // week counts in the total. No carry-forward: the newest view lists only
  // the sources serving it; the previous view lists those serving previous
  // or newest (a moved source is read from its saved previous week).
  function weekState(entries) {
    var rows = [];
    var seen = {};
    (entries || []).forEach(function (item) {
      if (!item || !item.source || seen[item.source]) return;
      seen[item.source] = true;
      var week = Number.isInteger(item.week) ? item.week : null;
      rows.push({source: String(item.source), week: week});
    });
    var weeks = rows.map(function (r) { return r.week; }).filter(function (w) { return w !== null; });
    if (!weeks.length) {
      return {newest: null, previous: null, default_week: null, transition: false, weeks: [],
        on_newest: 0, total: rows.length, views: {}};
    }
    var newest = Math.max.apply(null, weeks);
    var previous = newest - 1;
    var byName = function (a, b) { return a < b ? -1 : a > b ? 1 : 0; };
    var everyone = rows.map(function (r) { return r.source; }).sort(byName);
    var onNewest = rows.filter(function (r) { return r.week === newest; })
      .map(function (r) { return r.source; }).sort(byName);
    var total = rows.length;
    var transition = onNewest.length < total;
    var views = {};
    views[String(newest)] = {sources: onNewest,
      missing_sources: everyone.filter(function (s) { return onNewest.indexOf(s) === -1; })};
    if (transition) {
      var prevSources = rows.filter(function (r) { return r.week === previous || r.week === newest; })
        .map(function (r) { return r.source; }).sort(byName);
      views[String(previous)] = {sources: prevSources,
        missing_sources: everyone.filter(function (s) { return prevSources.indexOf(s) === -1; })};
    }
    return {newest: newest, previous: previous,
      default_week: 2 * onNewest.length > total ? newest : previous,
      transition: transition, weeks: transition ? [newest, previous] : [newest],
      on_newest: onNewest.length, total: total, views: views};
  }
  function defaultWeek(entries) {
    return weekState(entries).default_week;
  }

  root.ValueModel = {
    weekState: weekState,
    defaultWeek: defaultWeek,
    VALUE_PIPELINE_VERSION: VALUE_PIPELINE_VERSION,
    PROMOTION_MODEL_ENABLED: PROMOTION_MODEL_ENABLED,
    VP_DEFAULT_BENCH_SHARE: VP_DEFAULT_BENCH_SHARE,
    VP_PIE_PER_STARTING_SLOT: VP_PIE_PER_STARTING_SLOT,
    VP_PIE_BASIS_PER_SLOT: VP_PIE_BASIS_PER_SLOT,
    VP_PIE_BASIS_PER_TEAM: VP_PIE_BASIS_PER_TEAM,
    VP_DEFAULT_PIE_BASIS: VP_DEFAULT_PIE_BASIS,
    VP_BUDGET_PER_TEAM: VP_BUDGET_PER_TEAM,
    vpPieTotal: vpPieTotal,
    projectionHolds: projectionHolds,
    savedProjectionHolds: savedProjectionHolds,
    savedWeekHolds: savedWeekHolds,
    projectionMissReason: projectionMissReason,
    runValuePipeline: runValuePipeline,
    applyDdfOverride: applyDdfOverride,
    normalizeOverride: normalizeOverride,
    OVERRIDE_MIN: OVERRIDE_MIN,
    OVERRIDE_MAX: OVERRIDE_MAX,
    normalizeBasis: vpNormalizeBasis,
    resolveLineupParameters: resolveLineupParameters,
    lineupWindow: lineupWindow,
    LINEUP_OBJECTIVES: LINEUP_OBJECTIVES,
    LINEUP_INJURY_HISTORY: LINEUP_INJURY_HISTORY,
    LINEUP_PROJECTION_CONFIDENCE: LINEUP_PROJECTION_CONFIDENCE,
    LINEUP_DEFAULT_LEAGUE_WEEKS: LINEUP_DEFAULT_LEAGUE_WEEKS,
    BENCH_SHARE_OVERRIDE_BOUNDS: BENCH_SHARE_OVERRIDE_BOUNDS,
    esErf: esErf,
    esNormPdf: esNormPdf,
    esBandSurplus: esBandSurplus,
    esBinomialAtLeast: esBinomialAtLeast,
    valuePipelineDiagnostics: valuePipelineDiagnostics,
    compositeValue: compositeValue,
    SAVED_SETUP_TEAMS: SAVED_SETUP_TEAMS,
    SAVED_SETUP_SHAPE: SAVED_SETUP_SHAPE,
    isSavedSetup: isSavedSetup,
    apportionSlots: apportionSlots,
    POSITION_ORDER: POSITION_ORDER,
    DEFAULT_FLEX_ELIGIBLE: DEFAULT_FLEX_ELIGIBLE,
    MIN_SHARED_FOR_PIE: MIN_SHARED_FOR_PIE,
    sourceComboKey: sourceComboKey,
    flexEligible: flexEligible,
    SUPERFLEX_ELIGIBLE: SUPERFLEX_ELIGIBLE,
    superflexCount: superflexCount,
    usesSuperflexValues: usesSuperflexValues,
    usesTwoQbNativeShare: usesTwoQbNativeShare,
    DDF_VALUE_SPLIT_DEFAULT: DDF_VALUE_SPLIT_DEFAULT,
    ddfSplit: vpDdfSplit,
    MIN_CURRENT_CHARTS: MIN_CURRENT_CHARTS,
    ddfBasis: vpDdfBasis,
    stableTiebreak: stableTiebreak,
    assignTiers: vpAssignTiers,
    TIER_ZERO: VP_TIER_ZERO,
    BENCH_LEVELS: VP_BENCH_LEVELS,
    leagueDepth: vpLeagueDepth,
    leagueCompleteness: vpLeagueCompleteness,
    isReserveSlot: vpIsReserveSlot,
    ROSTER_MAX_AGE_MS: VP_ROSTER_MAX_AGE_MS,
    // JEG-1335: the seat functions, for tests/test_fractional_seats_engine.py.
    seatFunctions: { softSelect: vpSoftSelect, decompose: vpDecompose, seatMix: vpSeatMix,
      vorpBenchDiscount: vpVorpBenchDiscount, SEAT_SIGMA: VP_SEAT_SIGMA, SEAT_PRUNE: VP_SEAT_PRUNE }
  };
})(typeof globalThis !== "undefined" ? globalThis : this);

if (typeof module !== "undefined" && module.exports) module.exports = globalThis.ValueModel;
