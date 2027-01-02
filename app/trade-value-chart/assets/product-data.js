// JEG-363 (2026-10-04): FE adapter for the JEG-327 v1 read contract.
//
// This is the ONLY module in app/trade-value-chart/ that talks to the
// contract surfaces. Every other FE module (curve-widget.js,
// comparison-dashboard.js, future methodology renderer, etc.) calls into this
// module and never reads a legacy fixture path directly.
//
// Contract spec: docs/contract/fe-read-contract-v1.md §8
//   - Semantic methods: getPlayerValues(), getPlayers(),
//     getProductOptions(), getSnapshot(). (getPlayerContext(), the player
//     news/adjustment context, was retired 2026-10-08 with the news artifact.)
//   - initProductData() is fail-closed (contract_version mismatch,
//     source_map_coverage failure, empty players, missing active snapshot).
//
// During the Phase D migration the api.* contract views are not yet
// materialised (Roman applies the DDL in sql/contract/api_v1.sql separately
// and runs `NOTIFY pgrst, 'reload schema'`). To keep the chart rendering
// during the strangler-fig window, this adapter reads the legacy fixtures
// (assets/comparison-sources-data.json and the #players-data inline island) and
// projects them into the contract's frozen surface shapes. The fixture
// paths remain ONLY here; consumers call into the semantic methods.
//
// Alignment with JEG-325 (consolidation-index.js): the per-cell value
// lookups that JEG-325 already indexes are reused via the
// window.TradeValueConsolidation.handle. This module owns the fixture
// fetch + projection; consolidation-index owns the per-cell O(1) lookup.
// When the contract api.* materialises, this module's reader swaps to PostgREST
// without changing the public methods.

(() => {
  "use strict";

  // ---------- Configuration ----------

  const CONTRACT_VERSION = "1.0.0";

  // Legacy fixture paths. v1 contract backs these with api.* views; until
  // those views are published we read the fixtures and project them. These
  // strings must NOT appear anywhere in app/trade-value-chart/ except here.
  const LEGACY_PATHS = Object.freeze({
    detail: "assets/comparison-sources-data.json",
    playersInlineId: "players-data",
  });

  // JEG-484: same-origin static assets get no short timeout. A 4s timeout on
  // a slow first load (backgrounded tab, slow network) silently dropped an
  // asset. Each asset is retried with backoff instead; the
  // per-attempt ceiling only guards against a connection that never ends.
  // JEG-2205: on the site, FETCH_SHARE_SHIM (pipelines/build_v2_page.py) ends a request that stops sending data after
  // 15 s and makes a new one, so this limit must be long enough for a slow file. Neither kind of give-up is retried here.
  const FETCH_ATTEMPT_TIMEOUT_MS = 180000;
  const FETCH_RETRY_DELAYS_MS = Object.freeze([500, 1500]); // 3 attempts in all

  // Source keys verbatim from contract §3.4.2 (api.product_options.source_keys).
  const SOURCE_KEYS = Object.freeze([
    "usatoday",
    "fantasycalc",
    "fantasypros",
    "cbs",
    "espn",
    "cbsros",
    "razzball",
    "fantasycalc_adjusted",
    "usatoday_adjusted",
    "fantasypros_adjusted",
    "cbs_adjusted",
    // Pure VORP keys (raw value-above-waivers curves).
    "espn_vorp",
    "cbsros_vorp",
    "razzball_vorp",
  ]);

  // Adjusted indexed keys (drive the pause logic in §3.4.2).
  const ADJUSTED_INDEXED_KEYS = Object.freeze([
    "fantasycalc_adjusted",
    "usatoday_adjusted",
    "fantasypros_adjusted",
    "cbs_adjusted",
  ]);

  // An *_adjusted series has no fixture section of its own: it is the raw
  // published chart's Adjusted values, so its section is the chart's.
  const rawSourceKey = key => (key.endsWith("_adjusted") ? key.slice(0, -"_adjusted".length) : key);

  // Pure VORP keys (browser-computed from per-game projections).
  const PURE_VORP_KEYS = Object.freeze(["espn_vorp", "cbsros_vorp", "razzball_vorp"]);


  // As-published sources (singleScale: true in normalizeToFixedPie).
  const AS_PUBLISHED_KEYS = Object.freeze(["usatoday", "fantasycalc", "fantasypros", "cbs"]);

  // FantasyCalc family emits _qbN combo suffix; every other source collapses.
  // Mirrors consolidation-index.js QB_AWARE_SOURCES so the two stay in sync.
  const QB_AWARE_SOURCES = new Set(["fantasycalc", "fantasycalc_adjusted"]);

  // ---------- Internal state ----------

  const state = {
    initialized: false,
    initError: null,
    detail: null,            // raw legacy comparison-sources-data.json
    players: [],             // canonical players from inline island
    playerByKey: new Map(),  // player_key -> player record
    playerKeysBySourceId: new Map(), // sourceId -> playerKey (legacy fixture)
    consolidation: null,     // reference to window.TradeValueConsolidation
    missingSources: Object.freeze([]), // source sections absent from the fixture (dropped, not fatal)
    snapshot: null,          // contract-shaped api.product_snapshot
    options: null,           // contract-shaped api.product_options
    activeSnapshotId: null,
    freshness: null,         // JEG-432 R5 buildSourceFreshness() at load
    loadStatus: {},          // JEG-484: asset name -> {ok, error, attempts}
    detailFailed: null,      // JEG-1774: Promise that rejects when the detail asset exhausts all attempts
    detailFailedReject: null, // resolver for detailFailed
  };

  // JEG-1774: a stable promise that rejects the moment the detail asset has permanently failed
  // (all attempts exhausted). Created once so callers can race it without polling.
  (function () {
    state.detailFailed = new Promise(function (_, reject) { state.detailFailedReject = reject; });
    // Prevent unhandled-rejection noise from callers who race it but succeed on E.ready.
    state.detailFailed.catch(function () {});
  }());

  // ---------- Fetch helpers ----------

  function fetchJSON(path, timeoutMs) {
    if (typeof fetch !== "function") return Promise.reject(new Error("fetch unavailable"));
    let controller = null;
    let timer = null;
    if (typeof AbortController === "function") {
      try {
        controller = new AbortController();
      } catch (e) {
        controller = null;
      }
    }
    const opts = controller ? { signal: controller.signal } : {};
    return new Promise((resolve, reject) => {
      timer = setTimeout(() => {
        if (controller) controller.abort();
        reject(Object.assign(new Error(`${path} fetch timed out after ${timeoutMs}ms`), { stalled: true }));
      }, timeoutMs);
      fetch(path, opts)
        .then(response => {
          if (!response.ok) {
            reject(new Error(`${path} request failed (${response.status})`));
            return null;
          }
          return response.json();
        })
        .then(payload => {
          clearTimeout(timer);
          resolve(payload);
        })
        .catch(err => {
          clearTimeout(timer);
          reject(err);
        });
    });
  }

  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

  // JEG-484: fetch a same-origin JSON asset with retry + backoff, recording
  // the outcome in state.loadStatus[name] so a failure is never silent.
  async function fetchAsset(name, path) {
    const status = { ok: false, error: null, attempts: 0 };
    state.loadStatus[name] = status;
    for (let attempt = 0; attempt <= FETCH_RETRY_DELAYS_MS.length; attempt += 1) {
      if (attempt > 0) await delay(FETCH_RETRY_DELAYS_MS[attempt - 1]);
      status.attempts = attempt + 1;
      try {
        const payload = await fetchJSON(path, FETCH_ATTEMPT_TIMEOUT_MS);
        status.ok = true;
        status.error = null;
        return payload;
      } catch (err) {
        status.error = err && err.message ? err.message : String(err);
        if (err && err.stalled) break;   // minutes have passed, or the shim has made its own retries
      }
    }
    // JEG-1774: mark permanently failed so callers can detect exhaustion without recounting retries.
    status.failed = true;
    if (name === "detail" && state.detailFailedReject) {
      state.detailFailedReject(new Error("engine data file " + name + " failed: " + status.error));
    }
    throw new Error(status.error);
  }

  function loadPlayersInline() {
    if (typeof document === "undefined") return {};
    try {
      const el = document.getElementById(LEGACY_PATHS.playersInlineId);
      return el ? JSON.parse(el.textContent || "{}") : {};
    } catch (e) {
      return {};
    }
  }

  // ---------- Contract-shape projection ----------

  // Build api.product_snapshot (frozen). Field shape per contract §3.5.2.
  function buildSnapshot(detail) {
    const sources = detail && typeof detail.sources === "object" ? detail.sources : {};
    return Object.freeze({
      snapshot_id: String(detail?.bake_id || "legacy-fixture"),
      contract_version: CONTRACT_VERSION,
      built_at: detail?.built_at || null,
      value_weeks: detail?.value_weeks || {},
      sources,
      source_validation: detail?.source_validation || {},
      // JEG-610 item 2: source keys excluded by a divergence 'exclude' resolution.
      divergence_exclusions: Array.isArray(detail?.divergence_exclusions) ? [...detail.divergence_exclusions] : [],
      espn_zeroed: Array.isArray(detail?.espn_zeroed) ? [...detail.espn_zeroed] : [],
      methodology_combos: detail?.methodology_combos || null,
      reference_freshness: detail?.reference_freshness || null,
      // pie_vintage_per_source: contract §3.5.2 — bake_id keyed map. Legacy
      // fixture collapses to bake_id globally; consumers should treat a null
      // here as "not published yet, fall back to bake_id".
      pie_vintage_per_source: detail?.pie_vintage_per_source || null,
      players_snapshot_at: detail?.built_at || null,
      bake_id: detail?.bake_id || null,
      // Marker so callers can tell the v1-fixture projection from a real
      // api.* surface (the v1 cutover will flip it false).
      _isLegacyProjection: true,
    });
  }

  // Build api.product_options (frozen). Field shape per contract §3.4.2.
  function buildOptions() {
    return Object.freeze({
      product_key: "default",
      contract_version: CONTRACT_VERSION,
      bench_share: Object.freeze({
        default: 0.15,
        min: 0.01,
        max: 0.30,
        user_settable: true,
      }),
      bench_share_default: 0.15,
      bench_share_min: 0.01,
      bench_share_max: 0.30,
      bench_share_user_settable: true,
      default_scoring: "full",
      default_teams: 12,
      default_roster_shape: Object.freeze({ QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BENCH: 7 }),
      default_lock_order: "ddf_value",
      default_view_mode: "indexed",
      default_reference_source: "usatoday",
      default_position_weights: null,
      min_shared_for_pie: 40,
      starter_markup_sane_band: Object.freeze([0.98, 1.6]),
      peak_agreement_band: Object.freeze([0.80, 1.25]),
      source_keys: SOURCE_KEYS,
      adjusted_indexed_keys: ADJUSTED_INDEXED_KEYS,
      pure_vorp_keys: PURE_VORP_KEYS,
      as_published_keys: AS_PUBLISHED_KEYS,
      _isLegacyProjection: true,
    });
  }

  // Build api.players (frozen array). Field shape per contract §3.2.2.
  // The legacy inline island exposes {player_key, full_name, name, pos,
  // team, espn_ppg, rz_ppg, cbsros_ppg, ecr_ppg, blend_ppg, games_remaining,
  // ir_zeroed}. We forward the fields consumers already read (full_name,
  // espn_ppg, rz_ppg, cbsros_ppg) and add the contract-mandated
  // canonical_name + kdst_excluded_from_chart + ir_zeroed so the cutover
  // does not change downstream semantics.
  // GAP-025 (Jeremy, 2026-10-07): published charts keep their values as
  // published; players ESPN projects at 0 get a visible badge, and (second
  // decision, same day: "Yes, use 0") an ESPN value of 0.0 rather than none --
  // see rowValue in curve-widget.js and sourceValue in comparison-dashboard.js. The
  // flag reads the bake's own ESPN fields: espn_status "ineligible" means ESPN
  // lists the player with a zero projection (injured or out), and an ESPN row
  // whose per-game projection is 0 in every scoring is the same thing.
  // espn_status "absent" means ESPN has no row at all; that is missing, not 0,
  // and never gets the badge.
  const ESPN_ZERO_BADGE = Object.freeze({
    label: "ESPN: 0 (out)",
    symbol: "\u2298",
    title: "ESPN lists this player but projects 0 points for the weeks we count (injured or out), so our ESPN value for him is 0.0. Trade charts keep each publisher's own ranking (rescaled to our point scale), so a chart that still pays for him is paying for a player ESPN expects to score nothing.",
  });
  function espnProjectsZero(player) {
    if (player?.espn_status === "ineligible") return true;
    if (player?.espn_status === "absent") return false;
    const ppg = player?.espn_ppg;
    if (!ppg || typeof ppg !== "object") return false;
    const values = Object.values(ppg);
    return values.length > 0 && values.every(value => typeof value === "number" && value === 0);
  }

  function buildPlayers(playersPayload) {
    const raw = Array.isArray(playersPayload?.players) ? playersPayload.players : [];
    return Object.freeze(raw.map(player => {
      const playerKey = Number(player.player_key);
      const canonicalName = String(player.full_name || player.name || "").trim();
      const pos = String(player.pos || "");
      const isKdst = pos === "K" || pos === "DST";
      return Object.freeze({
        player_key: playerKey,
        canonical_name: canonicalName,
        pos,
        team: String(player.team || "—"),
        ir_zeroed: Boolean(player.ir_zeroed),
        espn_projects_zero: espnProjectsZero(player),
        kdst_excluded_from_chart: isKdst,
        espn_ppg: player.espn_ppg || null,
        // JEG-1199: ESPN's rest-of-season total behind espn_ppg, shown on
        // Values auditing as the publisher's own number. Read only; no value
        // reads it.
        espn_ros: player.espn_ros || null,
        // JEG-2109: the weeks that total covers, e.g. "16-17".
        espn_weeks: playersPayload?.meta?.ros_weeks || null,
        rz_ppg: player.rz_ppg || null,
        // JEG-555: why Razzball's rate is held for him (then rz_ppg is null), or null. Undefined when the bake does
        // not carry the field: projectionHolds tells "nobody held" from "not known" by it (JEG-2190).
        rz_held: player.rz_held,
        // JEG-2174: Razzball no longer lists him; its number for him is the one from this date (kept 3 days).
        rz_carried_from: player.rz_carried_from || null,
        cbsros_ppg: player.cbsros_ppg || null,
        ecr_ppg: player.ecr_ppg || null,
        blend_ppg: player.blend_ppg || null,
        games_remaining: Number.isFinite(Number(player.games_remaining)) ? Number(player.games_remaining) : null,
        // JEG-502: roster status from the active NFL universe (bake_players.py).
        roster_status: player.roster_status || null,
        roster_status_label: player.roster_status_label || null,
        roster_status_inferred: player.roster_status_inferred === true,
        injury_status: player.injury_status || null,
        depth_chart_position: player.depth_chart_position || null,
        depth_chart_order: Number.isFinite(Number(player.depth_chart_order)) && player.depth_chart_order !== null
          ? Number(player.depth_chart_order) : null,
        sleeper_id: player.sleeper_id || null,
        universe_only: player.universe_only === true,
        unpriced_reason: player.unpriced_reason || null,
        // Legacy aliases (removed by the v1 contract cutover).
        full_name: canonicalName,
        name: canonicalName,
        _isLegacyProjection: true,
      });
    }));
  }

  // Build the per-cell composite key (matches consolidation-index.js exactly).
  // Mirrors ValueModel.sourceComboKey: the widget's scoring names (ppr /
  // half_ppr / standard) map to the fixture's combo prefixes (full / half /
  // standard), and the FantasyCalc family carries the _qbN suffix.
  // A scoring name with no fixture prefix returns null so the caller
  // fail-closes (no cross-scoring borrowing) instead of reading a wrong combo.
  const SCORING_PREFIX = {ppr: "full", full: "full", half_ppr: "half", half: "half",
    standard: "standard"};
  function comboKeyFor(source, scoring, teams, qbVariant) {
    const prefix = SCORING_PREFIX[scoring];
    if (!prefix) return null;
    const needsQb = QB_AWARE_SOURCES.has(source);
    const qbSuffix = needsQb ? `_${qbVariant || "qb1"}` : "";
    return `${prefix}_${teams}${qbSuffix}`;
  }

  // ---------- Source freshness (JEG-432 R5) ----------
  //
  // Content calendar: a port of pipelines/nfl_week.py current_nfl_week(),
  // which flips on TUESDAY (after Monday night), when publishers release the
  // new week. NOT ops/watchdog/_common.nfl_week (flips Thursday) — see
  // GAP-WEEK-CALENDARS. tests/test_source_freshness.py pins this port to the
  // Python function date by date, so the two calendars cannot drift apart.
  const CONTENT_WEEK_1_START_UTC = Date.UTC(2026, 8, 8); // Tue 2026-09-08
  // The last content week (nfl_week.py REGULAR_SEASON_WEEKS). JEG-1155: the one
  // definition of the bound. curve-widget.js validates a reader-set content
  // week against this export, so every week the calendar produces can be set.
  const CONTENT_WEEK_MAX = 18;
  const DAY_MS = 86400000;

  // Series key -> the snapshot source whose metadata dates it. The browser-
  // computed VORP vs waivers series share their projection source's vintage.
  const VINTAGE_SOURCE_FOR_SERIES = Object.freeze({
    espn_vorp: "espn",
    cbsros_vorp: "cbsros",
    razzball_vorp: "razzball",
  });

  function isoDay(value) {
    const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
    return match ? `${match[1]}-${match[2]}-${match[3]}` : null;
  }

  // The reader's calendar day. The content week is an Eastern-time concept
  // (it turns over after Monday Night Football), so use America/New_York when
  // Intl is available. window.TRADE_VALUE_TODAY (YYYY-MM-DD) overrides, as it
  // already does for curve-widget.js.
  // The one wall-clock read on this page. window.TRADE_VALUE_NOW (an ISO instant) pins it for tests (JEG-1178).
  function wallClock() {
    const pinned = typeof window !== "undefined" ? Date.parse(window.TRADE_VALUE_NOW || "") : NaN;
    if (Number.isFinite(pinned)) return new Date(pinned);
    const instant = new Date();
    return instant;
  }

  // JEG-1178 (JEG-1176): the stale deadline for sources still on the earlier week. True once Central time is past
  // Thursday 12:00 of the content week `week` (the week most sources have moved to). A page pinned to a day
  // (TRADE_VALUE_TODAY) with no pinned instant reads that day from midnight.
  function pastThursdayNoon(week) {
    if (!Number.isInteger(week) || week < 1) return false;
    const thursday = new Date(CONTENT_WEEK_1_START_UTC + ((week - 1) * 7 + 2) * DAY_MS).toISOString().slice(0, 10);
    let day;
    let minutes;
    const pinnedNow = typeof window !== "undefined" ? Date.parse(window.TRADE_VALUE_NOW || "") : NaN;
    const pinnedDay = typeof window !== "undefined" && !Number.isFinite(pinnedNow) ? isoDay(window.TRADE_VALUE_TODAY) : null;
    if (pinnedDay) {
      day = pinnedDay;
      minutes = 0;
    } else {
      try {
        const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
          timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit",
          hour: "2-digit", minute: "2-digit", hourCycle: "h23",
        }).formatToParts(wallClock()).map(part => [part.type, part.value]));
        day = `${parts.year}-${parts.month}-${parts.day}`;
        minutes = Number(parts.hour) * 60 + Number(parts.minute);
      } catch (e) {
        return false;
      }
    }
    return day > thursday || (day === thursday && minutes > 12 * 60);
  }

  function todayIsoDay(override) {
    const forced = isoDay(override !== undefined ? override
      : (typeof window !== "undefined" ? window.TRADE_VALUE_TODAY : null));
    if (forced) return forced;
    const now = new Date();
    try {
      return new Intl.DateTimeFormat("en-CA", {
        timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
      }).format(now);
    } catch (e) {
      return now.toISOString().slice(0, 10);
    }
  }

  function contentWeekForDay(day) {
    const iso = isoDay(day);
    if (!iso) return null;
    const [y, m, d] = iso.split("-").map(Number);
    const days = Math.round((Date.UTC(y, m - 1, d) - CONTENT_WEEK_1_START_UTC) / DAY_MS);
    if (days < 0) return 1; // preseason, as nfl_week.py
    return Math.min(Math.max(Math.floor(days / 7) + 1, 1), CONTENT_WEEK_MAX);
  }

  function parseWeekLabel(value) {
    const match = String(value || "").match(/week\s*(\d+)|wk\s*(\d+)/i);
    return match ? Number(match[1] || match[2]) : null;
  }

  // The content week a source's values belong to, and which field said so.
  // A publisher's own "Week N" label wins; otherwise the content date (the
  // publisher's date, then our pull date) is placed on the content calendar.
  // Returns {week:null} when nothing dates the source — never a guess.
  function sourceVintage(meta) {
    const m = meta && typeof meta === "object" ? meta : {};
    const designated = parseWeekLabel(m.week_designated);
    if (designated) return {week: designated, basis: "week_designated", date: isoDay(m.content_vintage)};
    const vintageWeek = parseWeekLabel(m.content_vintage);
    if (vintageWeek) return {week: vintageWeek, basis: "content_vintage", date: null};
    const dated = [
      ["content_vintage", m.content_vintage],
      ["vintage", m.vintage],
      ["espn_snapshot", m.espn_snapshot],
      ["lineage.raw_vintage", m.lineage && m.lineage.raw_vintage],
      ["fetched_at", m.fetched_at],
    ].find(([, value]) => isoDay(value));
    if (dated) return {week: contentWeekForDay(dated[1]), basis: dated[0], date: isoDay(dated[1])};
    return {week: null, basis: null, date: null};
  }

  // Per-series freshness against the current content week.
  //   status: "current" | "older" | "unknown" — the honest flag (R5).
  //   first_load_reference_week: the oldest week any weekly published chart
  //     has reached (the view's week), capped at the content week. This is
  //     the week the chart defaults to on first load; every current weekly
  //     source is at or above it and so none are excluded. Only sources from
  //     a genuinely earlier week (before all current sources) would be hidden,
  //     so the first load always shows the full current set (JEG-1783).
  //   Rest-of-season projection series (ESPN, CBS ROS, Razzball) carry the
  //   flag but are never excluded: they are the bottom-up curves (ESPN is the
  //   anchor every indexed curve is pinned to).
  function buildSourceFreshness(sources, opts) {
    const options = opts || {};
    const today = todayIsoDay(options.today);
    const currentWeek = contentWeekForDay(today);
    const src = sources && typeof sources === "object" ? sources : {};
    const seriesKeys = Array.isArray(options.seriesKeys) ? options.seriesKeys : SOURCE_KEYS;
    // An *_adjusted series is the raw published chart's Adjusted values
    // (curve-widget), so it is as old as that chart: date it by the raw
    // source, as curve-widget weekForSource does.
    const metaFor = key => {
      const base = VINTAGE_SOURCE_FOR_SERIES[key] || key;
      return src[rawSourceKey(base)] || null;
    };
    const rows = {};
    seriesKeys.forEach(key => {
      const meta = metaFor(key);
      if (!meta) return;
      const vintage = sourceVintage(meta);
      const weekly = vintage.basis === "week_designated" || vintage.basis === "content_vintage";
      const status = vintage.week === null ? "unknown" : (vintage.week >= currentWeek ? "current" : "older");
      rows[key] = {
        series_key: key,
        vintage_week: vintage.week,
        vintage_basis: vintage.basis,
        vintage_date: vintage.date,
        week_designated: meta.week_designated || null,
        content_vintage: meta.content_vintage || null,
        cadence: weekly ? "weekly" : "rest_of_season",
        current_content_week: currentWeek,
        status,
        is_older_week: status === "older",
        weeks_behind: vintage.week === null ? null : Math.max(0, currentWeek - vintage.week),
      };
    });
    const weeklyWeeks = Object.values(rows)
      .filter(row => row.cadence === "weekly" && row.vintage_week !== null)
      .map(row => row.vintage_week);
    // JEG-1783: use the view's week (oldest any source has reached) so all
    // current sources are included on first load, not just the most advanced.
    const referenceWeek = weeklyWeeks.length ? Math.min(...weeklyWeeks, currentWeek) : null;
    const excluded = [];
    Object.values(rows).forEach(row => {
      row.excluded_on_first_load = row.cadence === "weekly" && referenceWeek !== null &&
        row.vintage_week !== null && row.vintage_week < referenceWeek;
      if (row.excluded_on_first_load) excluded.push(row.series_key);
    });
    return {
      calendar: "content_week_tuesday_flip",
      calendar_source: "pipelines/nfl_week.py",
      today,
      current_content_week: currentWeek,
      first_load_reference_week: referenceWeek,
      first_load_excluded: excluded,
      series: rows,
    };
  }

  // One reader-facing freshness label per series (GAP-043). Every surface
  // (health cards, header, chart toggles, table notes, v2) words a series'
  // content week through this, from the buildSourceFreshness() row, so no
  // surface can show a constant badge, a build time, or a stale `published`.
  //   current: "Week 5"
  //   older weekly chart: "Week 4 · newer week not yet published"
  //   older projections: "Week 4 · projections dated Oct 3"
  function freshnessLabel(row) {
    if (!row || row.vintage_week === null || row.vintage_week === undefined) {
      return {status: "unknown", text: "content week unknown"};
    }
    const week = `Week ${row.vintage_week}`;
    if (row.status !== "older") return {status: "current", text: week};
    if (row.cadence === "weekly") return {status: "older", text: `${week} · newer week not yet published`};
    const iso = isoDay(row.vintage_date);
    const dated = iso ? new Intl.DateTimeFormat("en-US", {month: "short", day: "numeric", timeZone: "UTC"})
      .format(new Date(`${iso}T00:00:00Z`)) : null;
    return {status: "older", text: dated ? `${week} · projections dated ${dated}` : `${week} · projections not refreshed this week`};
  }

  // ---------- Source x method pair registry (JEG-432 R1) ----------
  //
  // One row per (source, method). The allowed pairs come from the Trade
  // Dashboard v2 design; everything else (availability, reason, vintage) is
  // derived from the shipped data for the reader's league — no counts are
  // hardcoded. Copy rule copy-vorp-001: the design's "Pure VORP" ships as
  // "VORP vs waivers".
  const PAIR_METHODS = Object.freeze([
    Object.freeze({id: "adjusted", label: "Our Data Driven Adjustments"}),
    Object.freeze({id: "indexed", label: "Indexed"}),
    Object.freeze({id: "vorp_vs_waivers", label: "Value above waivers"}),
  ]);
  // source -> {label, kind, series: {method -> series key}}. A method missing
  // from `series` is not offered for that source.
  const PAIR_SOURCES = Object.freeze([
    {source: "fantasycalc", label: "FantasyCalc", kind: "chart", series: {adjusted: "fantasycalc_adjusted", indexed: "fantasycalc"}},
    {source: "fantasypros", label: "FantasyPros", kind: "chart", series: {adjusted: "fantasypros_adjusted", indexed: "fantasypros"}},
    {source: "cbs", label: "CBS", kind: "chart", series: {adjusted: "cbs_adjusted", indexed: "cbs"}},
    {source: "usatoday", label: "USA Today", kind: "chart", series: {adjusted: "usatoday_adjusted", indexed: "usatoday"}},
    {source: "espn", label: "ESPN", kind: "projections", series: {adjusted: "espn", vorp_vs_waivers: "espn_vorp"}},
    {source: "cbsros", label: "CBS ROS", kind: "projections", series: {adjusted: "cbsros", vorp_vs_waivers: "cbsros_vorp"}},
    {source: "razzball", label: "Razzball", kind: "projections", series: {adjusted: "razzball", vorp_vs_waivers: "razzball_vorp"}},
  ].map(entry => Object.freeze({...entry, series: Object.freeze({...entry.series})})));
  const DEFAULT_PAIR_METHOD = "adjusted";
  // Series priced from per-game projections on the player records, not from
  // fixture combos. Field names match the players island.
  const PPG_FIELD_FOR_SERIES = Object.freeze({
    cbsros: "cbsros_ppg", razzball: "rz_ppg",
    espn_vorp: "espn_ppg", cbsros_vorp: "cbsros_ppg", razzball_vorp: "rz_ppg",
  });
  const CHART_POSITIONS = new Set(["QB", "RB", "WR", "TE"]);
  const PPG_SCORING_FIELD = {ppr: "ppr", full: "ppr", half_ppr: "half_ppr", half: "half_ppr", standard: "standard"};

  function notOfferedText(entry, method) {
    if (method.id === "indexed") {
      return `${entry.label} publishes projections, not a trade chart, so there is nothing to index.`;
    }
    if (method.id === "vorp_vs_waivers") {
      return `Value above waivers needs per-game projections; ${entry.label} publishes trade values only.`;
    }
    return `${method.label} is not offered for ${entry.label}.`;
  }

  // Players a series can price for this league, counted on chart positions.
  // Combo-backed series count combo rows that resolve to a chart player;
  // projection-backed series count players with a per-game projection.
  // The one saved league setup every other setting derives from (league-settings-001).
  const DERIVATION_BASE_TEAMS = 12;

  function seriesCoverage(seriesKey, ctx) {
    const ppgField = PPG_FIELD_FOR_SERIES[seriesKey];
    if (ppgField) {
      const field = PPG_SCORING_FIELD[ctx.scoring];
      if (!field) return {kind: "ppg", count: 0, savedTeams: []};
      const count = ctx.players.filter(p => CHART_POSITIONS.has(p.pos) &&
        Number.isFinite(Number(p[ppgField] && p[ppgField][field]))).length;
      return {kind: "ppg", count, savedTeams: null};
    }
    const sourceKey = rawSourceKey(seriesKey);
    const combos = (ctx.sources[sourceKey] && ctx.sources[sourceKey].combos) || {};
    const prefix = SCORING_PREFIX[ctx.scoring];
    const savedTeams = [...new Set(Object.keys(combos)
      .map(key => key.match(/^([a-z]+)_(\d+)/))
      .filter(match => match && match[1] === prefix)
      .map(match => Number(match[2])))].sort((a, b) => a - b);
    // JEG-332 (#378): published charts at an unsaved team count are derived in
    // the browser from the saved 12-team setup (ValueModel.derivePublishedSetup),
    // so the 12-team base is what makes the pair available there. Only a
    // missing base for this scoring is league_setting_unsupported.
    let combo = combos[comboKeyFor(sourceKey, ctx.scoring, ctx.teams, "qb1")];
    let kind = "combo";
    if (!combo && Number(ctx.teams) !== DERIVATION_BASE_TEAMS) {
      combo = combos[comboKeyFor(sourceKey, ctx.scoring, DERIVATION_BASE_TEAMS, "qb1")];
      kind = "derived";
    }
    if (!combo) return {kind: "combo", count: null, savedTeams};
    const cell = combo.values || combo.reindexed || {};
    let count = 0;
    Object.entries(cell).forEach(([sourceId, value]) => {
      const playerKey = ctx.playerKeysBySourceId.get(sourceId);
      const player = Number.isInteger(playerKey) ? ctx.playerByKey.get(playerKey) : null;
      if (player && CHART_POSITIONS.has(player.pos) && Number.isFinite(Number(value))) count += 1;
    });
    return {kind, count, savedTeams, derivedFrom: kind === "derived" ? DERIVATION_BASE_TEAMS : null};
  }

  // buildPairRegistry({sources, players, playerKeysBySourceId, scoring,
  //   teams, minShared, freshness, isAdjustedPaused}) -> {rows, ...}
  // Pure: every input is passed in, so tests drive it without a DOM.
  function buildPairRegistry(input) {
    const ctx = {
      sources: (input && input.sources) || {},
      players: Array.isArray(input && input.players) ? input.players : [],
      playerKeysBySourceId: (input && input.playerKeysBySourceId) || new Map(),
      scoring: (input && input.scoring) || "full",
      teams: Number((input && input.teams) || 12),
    };
    ctx.playerByKey = new Map(ctx.players.map(p => [Number(p.player_key), p]));
    const minShared = Number(input && input.minShared) || 40;
    const freshness = (input && input.freshness) || buildSourceFreshness(ctx.sources, {});
    const isPaused = typeof (input && input.isAdjustedPaused) === "function" ? input.isAdjustedPaused : () => false;
    const rows = [];
    PAIR_SOURCES.forEach(entry => {
      PAIR_METHODS.forEach(method => {
        const seriesKey = entry.series[method.id] || null;
        const fresh = seriesKey ? freshness.series[seriesKey] || null : null;
        const row = {
          source: entry.source,
          source_label: entry.label,
          method: method.id,
          method_label: method.label,
          series_key: seriesKey,
          is_default_method: method.id === DEFAULT_PAIR_METHOD,
          scoring: ctx.scoring,
          teams: ctx.teams,
          available: false,
          excluded_on_first_load: false,
          reason_code: null,
          reason_text: null,
          vintage_week: fresh ? fresh.vintage_week : null,
          vintage_basis: fresh ? fresh.vintage_basis : null,
          vintage_status: fresh ? fresh.status : null,
          shared_players: null,
        };
        if (!seriesKey) {
          row.reason_code = "not_offered";
          row.reason_text = notOfferedText(entry, method);
          rows.push(row);
          return;
        }
        const coverage = seriesCoverage(seriesKey, ctx);
        row.shared_players = coverage.count;
        row.derived_from_teams = coverage.derivedFrom || null;
        if (coverage.count === null) {
          row.reason_code = "league_setting_unsupported";
          row.reason_text = coverage.savedTeams && coverage.savedTeams.length
            ? `${entry.label} is saved for ${coverage.savedTeams.join("/")}-team leagues so far; ${ctx.teams}-team values are not available yet.`
            : `${entry.label} has no saved values for this scoring yet.`;
        } else if (coverage.count < minShared) {
          row.reason_code = "insufficient_overlap";
          row.reason_text = `${entry.label} prices ${coverage.count} chart players for this league; at least ${minShared} are needed to put it on the same scale.`;
        } else if (method.id === "adjusted" && isPaused(seriesKey)) {
          row.reason_code = "adjustment_pending";
          row.reason_text = `Our adjustments for ${entry.label} are not validated for this league yet.`;
        } else {
          row.available = true;
          if (fresh && fresh.excluded_on_first_load) {
            row.excluded_on_first_load = true;
            row.reason_code = "stale_vintage";
            row.reason_text = `${entry.label} is still on Week ${fresh.vintage_week}; other sources have Week ${freshness.first_load_reference_week}. It starts switched off, and you can turn it on.`;
          }
        }
        rows.push(row);
      });
    });
    return {
      scoring: ctx.scoring,
      teams: ctx.teams,
      min_shared_for_pie: minShared,
      current_content_week: freshness.current_content_week,
      first_load_reference_week: freshness.first_load_reference_week,
      methods: PAIR_METHODS,
      rows,
    };
  }

  // ---------- Public surface (the semantic methods) ----------

  // getPlayerValues({source, scoring, teams, qbVariant, view}) — contract §8.1.
  // Returns a frozen per-cell object, or null when the cell is not on the
  // shipped snapshot. The returned Map<playerKey, number> is the FE's only
  // read for per-cell values; legacy deep-path reads are eliminated.
  function getPlayerValues(query) {
    if (!state.initialized || !state.detail) {
      throw new Error("product-data.js: getPlayerValues() called before initProductData() resolved. Render refused.");
    }
    if (!query || typeof query !== "object") {
      throw new Error("product-data.js: getPlayerValues() requires a query object. Render refused.");
    }
    const { source, scoring, teams, qbVariant = "qb1", view = "combo_reindexed" } = query;
    if (!source || !scoring || !Number.isFinite(Number(teams))) {
      throw new Error(`product-data.js: getPlayerValues() missing required keys (source=${source} scoring=${scoring} teams=${teams}). Render refused.`);
    }

    // Pure VORP sources have no per-cell rows on api.player_values (the
    // browser computes them from per-game projections); return null and let
    // the consumer read api.players via getPlayers() for the projection.
    if (PURE_VORP_KEYS.includes(source)) return null;

    const detail = state.detail;
    const sourceKey = rawSourceKey(source);
    const comboKeyStr = comboKeyFor(sourceKey, scoring, teams, qbVariant);
    const combo = detail.sources?.[sourceKey]?.combos?.[comboKeyStr];
    if (!combo) return null;

    // Reindexed values are the default for combo_reindexed; native comes
    // from combo.native; passthrough view has its own field (not in legacy).
    let cellField = null;
    if (view === "combo_reindexed") cellField = combo.values || combo.reindexed || null;
    else if (view === "native") cellField = combo.native || null;
    // JEG332-SUPERFLEX-FLEX: the publisher's OWN superflex / 2-QB values
    // (FantasyCalc numQbs=2; the CBS 2QB, USA Today Superflex and FantasyPros
    // 2QB Value QB columns), same units as `native`, only for the players the
    // publisher prices differently. Absent until a producer saves them; the
    // engine then derives superflex from the 1-QB natives.
    else if (view === "native_superflex") cellField = combo.native_superflex || null;
    else if (view === "vorp" || view === "vorp_indexed" || view === "adj_values") {
      // Legacy fixture does not yet separate these views; collapse to the
      // reindexed cell until the bake ships them.
      cellField = combo.values || combo.reindexed || null;
    }
    if (!cellField) return null;

    const values = new Map();
    Object.entries(cellField).forEach(([sourceId, rawValue]) => {
      const playerKey = state.playerKeysBySourceId.get(sourceId);
      if (!Number.isInteger(playerKey)) return;
      const num = Number(rawValue);
      if (!Number.isFinite(num)) return;
      values.set(playerKey, num);
    });

    // pie_vintage: bake_id for combo_reindexed / ddf_translated; null for
    // passthrough. Legacy projection: bake_id globally.
    const pieVintage = (view === "combo_reindexed") ? (state.snapshot?.bake_id || null) : null;

    // value_provenance: legacy projection cannot enumerate all six enum
    // values; infer from source and view.
    let valueProvenance = "native";
    if (view === "combo_reindexed") {
      valueProvenance = QB_AWARE_SOURCES.has(sourceKey) ? "indexed" : "indexed";
    } else if (view === "vorp") valueProvenance = "vorp";
    else if (view === "vorp_indexed") valueProvenance = "vorp_indexed";
    else if (view === "adj_values") valueProvenance = "adj";

    let modelVsPublished = "published";
    if (["espn", "cbsros", "razzball"].includes(sourceKey)) modelVsPublished = "model";

    const detailLocator = `sources.${sourceKey}.combos.${comboKeyStr}.${cellField === combo.native ? "native" : cellField === combo.native_superflex ? "native_superflex" : "values"}`;

    return Object.freeze({
      values,
      tier_price_vector: null, // not in legacy; v1 ships per §3.1.2 once bake lands
      pie_vintage: pieVintage,
      bake_id: state.snapshot?.bake_id || null,
      coverage_class: values.size ? "full" : "view_limited_source",
      value_provenance: valueProvenance,
      model_vs_published: modelVsPublished,
      detail_locator: detailLocator,
      // Legacy alias so the comparator + dashboard row can show source
      // metadata without re-reading the snapshot.
      source_meta: state.snapshot?.sources?.[sourceKey] || null,
      index_total: combo.index_total || null,
      _isLegacyProjection: true,
    });
  }

  // getPlayers() — contract §8.1. Returns a frozen array of api.players.
  function getPlayers() {
    if (!state.initialized) {
      throw new Error("product-data.js: getPlayers() called before initProductData() resolved. Render refused.");
    }
    return state.players;
  }

  // getProductOptions() — contract §8.1. Returns the singleton.
  function getProductOptions() {
    if (!state.initialized) {
      throw new Error("product-data.js: getProductOptions() called before initProductData() resolved. Render refused.");
    }
    return state.options;
  }

  // getSnapshot() — contract §8.1. Returns the active api.product_snapshot.
  function getSnapshot() {
    if (!state.initialized) {
      throw new Error("product-data.js: getSnapshot() called before initProductData() resolved. Render refused.");
    }
    return state.snapshot;
  }

  // getSourceFreshness() — JEG-432 R5 (contract v1.1 additive). Per-series
  // vintage against the current content week, computed at load time.
  function getSourceFreshness() {
    if (!state.initialized) {
      throw new Error("product-data.js: getSourceFreshness() called before initProductData() resolved. Render refused.");
    }
    return state.freshness;
  }

  // getPairRegistry({scoring, teams, isAdjustedPaused}) — JEG-432 R1
  // (contract v1.1 additive). One row per (source, method) for the reader's
  // league. `scoring` accepts the contract spelling (full/half/standard) or
  // the widget's (ppr/half_ppr/standard).
  function getPairRegistry(query) {
    if (!state.initialized) {
      throw new Error("product-data.js: getPairRegistry() called before initProductData() resolved. Render refused.");
    }
    const q = query || {};
    return buildPairRegistry({
      sources: state.snapshot.sources,
      players: state.players,
      playerKeysBySourceId: state.playerKeysBySourceId,
      scoring: q.scoring || state.options.default_scoring,
      teams: q.teams || state.options.default_teams,
      minShared: state.options.min_shared_for_pie,
      freshness: state.freshness,
      isAdjustedPaused: q.isAdjustedPaused,
    });
  }

  // ---------- Transitional helpers (not contract surfaces) ----------

  // getPlayerByKey(playerKey): convenience accessor so consumers don't have
  // to iterate getPlayers() on every chart tick.
  function getPlayerByKey(playerKey) {
    if (!state.initialized) return null;
    const key = Number(playerKey);
    return state.playerByKey.get(key) || null;
  }

  // getPlayerKeysBySourceId(): the legacy fixture's sourceId -> playerKey
  // map (used to build the values map for non-anchor sources during the
  // strangler-fig window). Returns null when no detail loaded.
  function getPlayerKeysBySourceId() {
    if (!state.initialized) return null;
    return state.playerKeysBySourceId;
  }

  // getLoadStatus(): JEG-484 read-only load outcome per asset, e.g.
  // {assets: {detail: {ok, error, attempts, failed}}}. Available before init finishes (and after it fails).
  // JEG-1774: `failed` is true when all attempts are exhausted and the asset is permanently unavailable.
  function getLoadStatus() {
    const assets = {};
    Object.entries(state.loadStatus).forEach(([name, status]) => {
      assets[name] = { ok: status.ok, error: status.error, attempts: status.attempts, failed: status.failed || false };
    });
    return { assets };
  }

  // getProviderInfo(): debug surface for the chart health panel.
  function getProviderInfo() {
    if (!state.initialized) {
      return { provider: "uninitialized", initError: state.initError };
    }
    return {
      provider: "legacy-fixture-projection",
      contractVersion: CONTRACT_VERSION,
      bakeId: state.snapshot?.bake_id || null,
      playersLoaded: state.players.length,
      consolidationProvider: state.consolidation?.providerInfo?.() || null,
      initError: state.initError,
    };
  }

  // ---------- Fail-closed init ----------

  // initProductData({contractVersion="1.0.0"} = {})
  // Contract §8.2 fail-closed semantics:
  //   - detail fetch fails → throws
  //   - contract_version mismatch → throws
  //   - players empty → throws
  //   - source_map_coverage failed → throws
  //   - consolidation init threw → throws (defense in depth; the index is
  //     used by every per-cell lookup so its absence is fail-closed).
  async function initProductData(opts) {
    if (state.initialized) {
      return publicHandle;
    }
    const options = opts || {};
    const expectedVersion = options.contractVersion || CONTRACT_VERSION;
    if (expectedVersion !== CONTRACT_VERSION) {
      throw new Error(`Unknown contract version ${expectedVersion}. Render refused.`);
    }

    // Detail is mandatory (the chart's primary data is here).
    let detail;
    try {
      detail = await fetchAsset("detail", LEGACY_PATHS.detail);
    } catch (err) {
      throw new Error(`Data contract fetch failed (${LEGACY_PATHS.detail}): ${err && err.message ? err.message : err}. Render refused.`);
    }
    if (!detail || typeof detail !== "object") {
      throw new Error("Data contract payload is empty. Render refused.");
    }

    state.detail = detail;

    // Players from the inline island; throw on missing (contract §8.2).
    const playersPayload = loadPlayersInline();
    state.players = buildPlayers(playersPayload);
    state.playerByKey = new Map();
    state.players.forEach(p => state.playerByKey.set(p.player_key, p));

    // sourceId -> player_key map (legacy fixture uses string IDs; the
    // canonical identity is the player_key integer).
    state.playerKeysBySourceId = new Map();
    const detailPlayerKeys = detail?.player_keys || {};
    Object.entries(detailPlayerKeys).forEach(([sourceId, playerKey]) => {
      const num = Number(playerKey);
      if (Number.isInteger(num)) state.playerKeysBySourceId.set(sourceId, num);
    });

    // Build contract-shaped snapshot + options.
    state.snapshot = buildSnapshot(detail);
    state.options = buildOptions();
    state.freshness = Object.freeze(buildSourceFreshness(state.snapshot.sources, {}));
    state.activeSnapshotId = state.snapshot.snapshot_id;

    // Source map coverage (GAP-MISSING-SECTION-REFUSES-RENDER). A source whose
    // section is absent is DROPPED, not fatal: its series reads as
    // unavailable (no values, never zeros) and the rest of the chart renders.
    // JEG-508 (VP-1.6): no source is required, ESPN included. The dropped
    // keys are exposed as getMissingSources() so the page can say which
    // source is unavailable.
    // An *_adjusted series is derived from its chart's section.
    const sourcesMap = state.snapshot.sources || {};
    const missing = SOURCE_KEYS.filter(k => {
      if (PURE_VORP_KEYS.includes(k)) return false; // pure VORP has no fixture entry
      return !sourcesMap[rawSourceKey(k)];
    });
    if (missing.length) {
      console.warn(`[product-data] sourceMapCoverage: ${missing.join(", ")} missing from the fixture; shown as unavailable, the rest renders.`);
    }
    state.missingSources = Object.freeze([...missing]);

    // Wire up the consolidation index (JEG-325 bridge) for per-cell O(1) lookups.
    // We pass the already-fetched detail so it does not refetch.
    if (typeof window !== "undefined" && window.TradeValueConsolidation) {
      try {
        await window.TradeValueConsolidation.init({ detail });
        state.consolidation = window.TradeValueConsolidation;
      } catch (err) {
        throw new Error(`ConsolidationIndex init failed: ${err && err.message ? err.message : err}. Render refused.`);
      }
    }

    state.initialized = true;
    console.info(`[product-data] ready contract=${CONTRACT_VERSION} bake=${state.snapshot.bake_id || "n/a"} players=${state.players.length}`);
    return publicHandle;
  }

  // Source sections absent from the fixture, dropped from the chart rather than
  // refusing the render (any source, ESPN included: JEG-508 VP-1.6).
  function getMissingSources() {
    return [...state.missingSources];
  }

  // ---------- Public handle (frozen) ----------

  // The semantic methods + transitional helpers. Consumers hold this
  // handle and never read window.TradeValueProductData internals.
  const publicHandle = Object.freeze({
    // The contract surfaces (spec §8.1; getPlayerContext retired 2026-10-08).
    getPlayerValues,
    getPlayers,
    getProductOptions,
    getSnapshot,
    // Contract v1.1 additive (JEG-432 R5/R1).
    getSourceFreshness,
    getPairRegistry,
    pastThursdayNoon,
    // Transitional helpers (not contract surfaces).
    getPlayerByKey,
    getPlayerKeysBySourceId,
    getProviderInfo,
    getMissingSources,
    getLoadStatus,
    get detailFailed() { return state.detailFailed; },   // JEG-1774: Promise that rejects when detail asset fails
    // Constants exported so consumers stop redefining them locally.
    SOURCE_KEYS,
    ADJUSTED_INDEXED_KEYS,
    PURE_VORP_KEYS,
    AS_PUBLISHED_KEYS,
    QB_AWARE_SOURCES,
    CONTRACT_VERSION,
    ESPN_ZERO_BADGE,
  });

  // ---------- Export ----------

  const api = {
    initProductData,
    // Re-export the semantic methods at the top level so callers can
    // import the module as a flat namespace without the handle.
    getPlayerValues,
    getPlayers,
    getProductOptions,
    getSnapshot,
    getSourceFreshness,
    getPairRegistry,
    // Pure builders, exported for tests (no DOM, no fetch).
    contentWeekForDay,
    CONTENT_WEEK_MAX,
    pastThursdayNoon,
    sourceVintage,
    buildSourceFreshness,
    freshnessLabel,
    buildPairRegistry,
    PAIR_METHODS,
    PAIR_SOURCES,
    // Transitional + meta.
    getPlayerByKey,
    getPlayerKeysBySourceId,
    getProviderInfo,
    getMissingSources,
    getLoadStatus,
    get detailFailed() { return state.detailFailed; },   // JEG-1774: Promise that rejects when detail asset fails
    handle: () => publicHandle,
    SOURCE_KEYS,
    ADJUSTED_INDEXED_KEYS,
    PURE_VORP_KEYS,
    AS_PUBLISHED_KEYS,
    QB_AWARE_SOURCES,
    CONTRACT_VERSION,
    ESPN_ZERO_BADGE,
    espnProjectsZero,
  };
  if (typeof window !== "undefined") {
    window.TradeValueProductData = api;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})();