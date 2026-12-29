// Injury status loader and change checker for the DDF auction draft tool
// (JEG-1675, Phase 4 curated news feed). Reads the public draft_injury_status
// view with paging; pure function checks whether a player's injury status
// changed after the date his price inputs were pulled.
// No DOM. UMD (browser: window.DraftNews, Node: require).
//
// API:
//   loadInjuryStatus({fetch})
//     -> Promise<Map<number, {rows:[{snapshotDate, injuryStatus}], key:number}>>
//     Fetches all rows from public.draft_injury_status (player_key, snapshot_date,
//     injury_status) with auto-paging. Returns a Map keyed by player_key (number).
//     Rows within each entry are sorted ascending by snapshotDate.
//
//   checkInjuryChange(rows, pricingDate)
//     -> {result, before, after, changeDate}
//     rows        - the array from the Map entry above (or [] / null for no data)
//     pricingDate - ISO date string "YYYY-MM-DD" (or falsy -> result: "unknown")
//     result values:
//       "changed"   - status changed after pricingDate; before/after/changeDate set
//       "unchanged" - rows exist and no change since pricingDate
//       "unknown"   - no rows for this player, OR pricingDate is earlier than the
//                     player's first row (history does not cover the pricing date)
//     Same-day policy: a row dated the same day as pricingDate is treated as
//       BEFORE (not after). The pricing inputs were pulled on that day; a status
//       captured the same day is considered part of that pricing snapshot.
//     A recovery (Out/Doubtful/etc -> null) counts as a change.
//     Null injury_status means "healthy / not listed" and is distinct from "no rows".
//
// Design notes (JEG-1675, 2026-12-29):
//   - The view already returns only first row, change rows, and latest row per
//     player, so the client does not re-filter; it just stores what it gets.
//   - Two sleeper_ids may share a player_key; the view resolves that by picking
//     the smallest sleeper_id on ties. The JS sees only player_key.
//   - The season projections were pulled 2026-09-11, before the history starts
//     (first row: 2026-10-09). pricingDate before the player's first row ->
//     result "unknown" (not "new"; we cannot prove a change, only an absence).
//   - The module is loaded but NOT wired to the page yet (part 1 of 2).
(function (root) {
  "use strict";

  var CONFIG = {
    url: "https://iskiybsimubiujwuchsl.supabase.co",
    // Supabase publishable key: public by design, read-only.
    key: "sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7"
  };

  // ---- loader ---------------------------------------------------------

  // Fetch all rows from draft_injury_status with auto-paging (same pattern as
  // draft-data.js getAll). Returns a Map: player_key (number) -> entry object.
  function loadInjuryStatus(opts) {
    var o = opts || {};
    var f = o.fetch || root.fetch.bind(root);
    var out = [], page = 1000;

    function next(offset) {
      var url = CONFIG.url + "/rest/v1/draft_injury_status"
        + "?select=player_key,snapshot_date,injury_status"
        + "&order=player_key,snapshot_date"
        + "&limit=" + page
        + "&offset=" + offset;
      return f(url, { headers: { apikey: CONFIG.key } }).then(function (r) {
        if (!r.ok) throw new Error("draft_injury_status: HTTP " + r.status);
        return r.json();
      }).then(function (rows) {
        out = out.concat(rows);
        return rows.length === page ? next(offset + page) : buildMap(out);
      });
    }

    return next(0);
  }

  // Build a Map<player_key, {key, rows}> from flat rows returned by the view.
  // Each entry's rows are sorted ascending by snapshotDate (the view already
  // orders them, but we sort defensively in case paging mixes things up).
  function buildMap(rows) {
    var map = new Map();
    rows.forEach(function (r) {
      var key = Number(r.player_key);
      if (!isFinite(key)) return;
      var entry = map.get(key);
      if (!entry) { entry = { key: key, rows: [] }; map.set(key, entry); }
      entry.rows.push({
        snapshotDate: String(r.snapshot_date),
        injuryStatus: r.injury_status !== undefined ? r.injury_status : null
      });
    });
    // Sort each player's rows ascending by snapshotDate.
    map.forEach(function (entry) {
      entry.rows.sort(function (a, b) {
        return a.snapshotDate < b.snapshotDate ? -1 : a.snapshotDate > b.snapshotDate ? 1 : 0;
      });
    });
    return map;
  }

  // ---- change checker -------------------------------------------------

  // Pure: given a player's rows array and a pricingDate string, return a
  // change descriptor. No network, no side effects.
  //
  // pricingDate: "YYYY-MM-DD" or falsy -> unknown.
  // rows: array of {snapshotDate, injuryStatus} sorted ascending, or null/[].
  function checkInjuryChange(rows, pricingDate) {
    var EMPTY = { result: "unknown", before: null, after: null, changeDate: null };

    if (!pricingDate) return EMPTY;
    if (!rows || rows.length === 0) return EMPTY;

    // Sort defensively (should already be sorted).
    var sorted = rows.slice().sort(function (a, b) {
      return a.snapshotDate < b.snapshotDate ? -1 : a.snapshotDate > b.snapshotDate ? 1 : 0;
    });

    var firstDate = sorted[0].snapshotDate;

    // pricingDate is before the player's first row: history does not cover
    // the pricing date, so we cannot prove a change occurred after pricing.
    // Return unknown (not "new") per spec.
    if (pricingDate < firstDate) return EMPTY;

    // Find the status as of pricingDate (last row with snapshotDate <= pricingDate).
    // Same-day rows count as "before" (pricing inputs and history captured on the
    // same calendar day are treated as contemporaneous).
    var statusAtPricing = null;
    var foundPricing = false;
    for (var i = 0; i < sorted.length; i++) {
      if (sorted[i].snapshotDate <= pricingDate) {
        statusAtPricing = sorted[i].injuryStatus;
        foundPricing = true;
      }
    }

    if (!foundPricing) return EMPTY;

    // Find the first row strictly after pricingDate with a different status.
    for (var j = 0; j < sorted.length; j++) {
      if (sorted[j].snapshotDate <= pricingDate) continue;
      if (sorted[j].injuryStatus !== statusAtPricing) {
        return {
          result: "changed",
          before: statusAtPricing,
          after: sorted[j].injuryStatus,
          changeDate: sorted[j].snapshotDate
        };
      }
    }

    // Rows exist past pricingDate, but status has not changed.
    return { result: "unchanged", before: statusAtPricing, after: statusAtPricing, changeDate: null };
  }

  var DraftNews = {
    loadInjuryStatus: loadInjuryStatus,
    checkInjuryChange: checkInjuryChange,
    // Exposed for tests.
    _buildMap: buildMap
  };
  root.DraftNews = DraftNews;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftNews;
})(typeof globalThis !== "undefined" ? globalThis : this);
