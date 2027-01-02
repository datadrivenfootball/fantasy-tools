// Injury status loader and change checker for the DDF auction draft tool
// (JEG-1675, Phase 4 curated news feed). Reads the public draft_injury_status
// view with parallel paging (JEG-2347); pure function checks whether a player's
// injury status changed after the date his price inputs were pulled.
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
//     -> {result, before, after, changeDate, asOf}
//     asOf        - date of the player's latest row (null when there is none), so
//                   the page can say how fresh the answer is
//     rows        - the array from the Map entry above (or [] / null for no data)
//     pricingDate - ISO date string "YYYY-MM-DD" (or falsy -> result: "unknown")
//     result values:
//       "changed"   - his latest status differs from his status on pricingDate.
//                     after = the latest status; changeDate = the day it began
//       "unchanged" - his latest status is the one he had on pricingDate, even
//                     if it moved and came back in between
//       "unknown"   - no rows for this player, OR pricingDate is earlier than the
//                     player's first row, OR his latest row is older than pricingDate (the
//                     daily job stalled or he left the feed): no status known
//                     for the pricing date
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
//   - The season projections (2026-10-05) and Vegas lines (2026-09-12) are from
//     before the history starts (first row: 2026-10-09). pricingDate before the player's first row ->
//     result "unknown" (not "new"; we cannot prove a change, only an absence).
//   - Loaded in index.html as of JEG-1675 part 2 (2026-12-30).
(function (root) {
  "use strict";

  var CONFIG = {
    url: "https://iskiybsimubiujwuchsl.supabase.co",
    // Supabase publishable key: public by design, read-only.
    key: "sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7"
  };

  // ---- loader ---------------------------------------------------------

  var PAGE = 1000;

  // Build the request URL for one page at the given offset.
  function _pageUrl(offset) {
    return CONFIG.url + "/rest/v1/draft_injury_status"
      + "?select=player_key,snapshot_date,injury_status"
      + "&order=player_key,snapshot_date"
      + "&limit=" + PAGE
      + "&offset=" + offset;
  }

  // Fetch one page; headers object is passed through.
  function _fetchPage(f, offset, headers) {
    return f(_pageUrl(offset), { headers: headers }).then(function (r) {
      if (!r.ok) throw new Error("draft_injury_status: HTTP " + r.status);
      return r;
    });
  }

  // Parse the total from a Content-Range header ("0-999/4725" -> 4725).
  // Returns null when the header is missing or unparseable.
  function _parseTotal(cr) {
    if (!cr) return null;
    var m = /\/(\d+)$/.exec(String(cr).trim());
    return m ? Number(m[1]) : null;
  }

  // Fetch all rows from draft_injury_status with parallel paging (JEG-2347).
  //
  // Strategy:
  //   1. Fetch page 0 with "Prefer: count=exact". The Content-Range response
  //      header ("0-999/4725") gives the total. If it is present and parseable,
  //      fire the remaining pages simultaneously with Promise.all, keeping the
  //      stable order player_key,snapshot_date.
  //   2. If Content-Range is missing or unparseable, continue sequentially from
  //      page 1 using the rows already in hand (no wasted first request).
  //   3. If the assembled row count does not match the total, fall back to a
  //      full sequential re-fetch from offset 0 to get a consistent snapshot.
  //   Any HTTP error rejects, as before.
  //
  // Returns a Map: player_key (number) -> entry object.
  function loadInjuryStatus(opts) {
    var o = opts || {};
    var f = o.fetch || root.fetch.bind(root);

    var headersWithCount = { apikey: CONFIG.key, Prefer: "count=exact" };
    var headersPlain     = { apikey: CONFIG.key };

    // Sequential fallback: fetch pages one at a time starting at offset,
    // prepending acc.
    function seqFrom(offset, acc) {
      return _fetchPage(f, offset, headersPlain).then(function (r) {
        return r.json();
      }).then(function (rows) {
        var next = acc.concat(rows);
        return rows.length === PAGE ? seqFrom(offset + PAGE, next) : buildMap(next);
      });
    }

    return _fetchPage(f, 0, headersWithCount).then(function (r0) {
      var cr = r0.headers && r0.headers.get ? r0.headers.get("Content-Range") : null;
      var total = _parseTotal(cr);

      return r0.json().then(function (firstRows) {

        // No Content-Range (old server, test stub, etc.): continue sequentially
        // using firstRows already in hand.
        if (total === null) {
          return firstRows.length === PAGE
            ? seqFrom(PAGE, firstRows)
            : buildMap(firstRows);
        }

        // All rows fit in one page.
        if (total <= PAGE) {
          if (firstRows.length !== total) {
            // Server said N but sent fewer: restart cleanly.
            return seqFrom(0, []);
          }
          return buildMap(firstRows);
        }

        // Fire remaining pages simultaneously.
        var offsets = [];
        for (var off = PAGE; off < total; off += PAGE) offsets.push(off);

        return Promise.all(offsets.map(function (off) {
          return _fetchPage(f, off, headersPlain).then(function (r) { return r.json(); });
        })).then(function (pages) {
          var all = firstRows;
          for (var i = 0; i < pages.length; i++) all = all.concat(pages[i]);

          if (all.length !== total) {
            // Count mismatch (a page was short or the view changed mid-load):
            // fall back to a full sequential re-fetch.
            return seqFrom(0, []);
          }
          return buildMap(all);
        });
      });
    });
  }

  // Build a Map<player_key, {key, rows}> from flat rows returned by the view.
  // Each entry's rows are sorted ascending by snapshotDate (the view already
  // orders them, but we sort defensively in case paging mixes things up).
  function buildMap(rows) {
    var map = new Map();
    rows.forEach(function (r) {
      if (r.player_key === null || r.player_key === undefined) return; // Number(null) is 0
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
    var EMPTY = { result: "unknown", before: null, after: null, changeDate: null, asOf: null };

    if (!rows || rows.length === 0) return EMPTY;

    // Sort defensively (should already be sorted).
    var sorted = rows.slice().sort(function (a, b) {
      return a.snapshotDate < b.snapshotDate ? -1 : a.snapshotDate > b.snapshotDate ? 1 : 0;
    });

    var firstDate = sorted[0].snapshotDate;
    var asOf = sorted[sorted.length - 1].snapshotDate;
    EMPTY.asOf = asOf;
    if (!pricingDate) return EMPTY;

    // pricingDate is before the player's first row: history does not cover
    // the pricing date, so we cannot prove a change occurred after pricing.
    // Return unknown (not "new") per spec.
    if (pricingDate < firstDate) return EMPTY;

    // The history stops before the pricing date: "unchanged" would be a guess.
    if (asOf < pricingDate) return EMPTY;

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

    // Compare with the latest row, not the first change: a player who went Out
    // and is back must not still read as Out.
    var last = sorted.length - 1;
    var now = sorted[last].injuryStatus;
    if (now === statusAtPricing) {
      return { result: "unchanged", before: statusAtPricing, after: now, changeDate: null, asOf: asOf };
    }
    // Walk back to the day the latest status began.
    while (last > 0 && sorted[last - 1].injuryStatus === now) last--;
    return { result: "changed", before: statusAtPricing, after: now, changeDate: sorted[last].snapshotDate, asOf: asOf };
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
