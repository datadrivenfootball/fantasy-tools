// Draft pull health check (JEG-1956, JEG-2054). Reads the newest draft_pulls
// row for each known source and exits non-zero if any source is stale, failed,
// or missing. Also checks content age via source_updated_at where recorded.
//
// PULL FRESHNESS (existing) — stale limits by month (1-based):
//   Jan–May: weekly cadence → 8 days (192 h)
//   Jun–Dec: daily cadence → 36 h
//
// CONTENT AGE (new, JEG-2054) — reports when source_updated_at is older than
// a season-aware limit. Fails (exits non-zero) only inside the in-season
// window (Jun 1 – Sep 9 inclusive). Outside that window (Sep 10 – May 31)
// content age is informational only.
//
//   Jun 1  – Jul 31:  7-day limit  (pre-draft scouting window)
//   Aug 1  – Sep 9:   3-day limit  (active draft window; drafts typically
//                                    end by Labor Day weekend, ~Sep 7)
//   Sep 10 – May 31:  informational only (no failure, off-season)
//
// Source coverage (verified 2026-12-25 via GET on draft_pulls and draft_adp):
//   fantasypros_ecr: source_updated_at recorded in draft_pulls (column present
//                    and populated). Currently shows 2026-09-10 since the ECR
//                    has not changed in the off-season.
//   espn:            source_updated_at column exists in draft_pulls but is
//                    always null — ESPN pull does not capture a source date.
//                    Shown as "content unknown".
//   ffc_adp:         draft_adp has no source_updated_at column; FFC ADP rows
//                    only carry pull timestamps. Shown as "content unknown".
//
// Null/missing source_updated_at policy: shown as "content unknown", never
// treated as fresh, but does NOT fail in the window. Rationale: espn and
// ffc_adp have never recorded a source date, so a null is a permanent
// data-structure limitation, not an alert signal. Failing on null would create
// constant off-season noise with no actionable path. If a previously-populated
// source (fantasypros_ecr) starts returning null, that is worth investigating
// but is handled by the existing stale-pull check since the pull itself would
// still be occurring.
//
// Usage:
//   node tools/draft_pull_health.mjs [--now <iso>] [--mock-data <json_file>]
//
// --now <iso>   Override the current time (for tests and replays).
// --mock-data <json_file>  Skip the Supabase fetch; read rows from this file
//              instead. The file must be a JSON array of draft_pulls-like rows
//              [{source, status, rows, pulled_at, source_updated_at?}, ...].
//
// Output: one line suitable for pasting into a Linear comment, e.g.:
//   draft pull health: FAIL espn stale 40h (limit 36h); fantasypros_ecr ok 23h content 106d old
// Exit 0 when all sources are ok; non-zero otherwise.

// Publishable key: public by design, read-only through RLS (same value as
// app/draft/draft-data.js and the cron migration). Not a secret.
const SUPABASE_URL = "https://iskiybsimubiujwuchsl.supabase.co";
const SUPABASE_KEY = "sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7";

// The first two log every attempt in draft_pulls. ADP (JEG-2156) has only its
// saved rows, so a failed day shows up here as stale.
const LOGGED = ["fantasypros_ecr", "espn"];
const SOURCES = [...LOGGED, "ffc_adp"];

// Stale limit in hours by month (1-based). Jan-May: weekly cadence → 8 days.
// Jun-Dec: daily cadence → 36 h.
function staleLimitHours(month) {
  return month >= 1 && month <= 5 ? 192 : 36;
}

// Content-age window and limit for a given UTC date.
// Returns { limitDays: number|null, failing: boolean }
//   limitDays: null means informational only (no limit enforced).
//   failing: true means the window is active and old content exits non-zero.
export function contentAgeWindow(now) {
  const month = now.getUTCMonth() + 1; // 1-based
  const day   = now.getUTCDate();

  // Jun 1 – Jul 31: pre-draft window, 7-day limit
  if (month === 6 || month === 7) return { limitDays: 7, failing: true };
  // Aug 1 – Sep 9: active draft window, 3-day limit
  if (month === 8 || (month === 9 && day <= 9)) return { limitDays: 3, failing: true };
  // All other dates (Sep 10 – May 31): informational only
  return { limitDays: null, failing: false };
}

function arg(name) {
  const i = process.argv.indexOf(`--${name}`);
  return i === -1 ? null : process.argv[i + 1];
}

// Fetch newest row per source from draft_pulls (includes source_updated_at).
async function fetchRows(fetchFn) {
  // One request per source: order by pulled_at desc, limit 1.
  const rows = [];
  for (const source of LOGGED) {
    const url = `${SUPABASE_URL}/rest/v1/draft_pulls` +
      `?source=eq.${encodeURIComponent(source)}&order=pulled_at.desc&limit=1`;
    const r = await fetchFn(url, {
      headers: {
        "apikey": SUPABASE_KEY,
        "Authorization": `Bearer ${SUPABASE_KEY}`,
      },
    });
    if (!r.ok) throw new Error(`draft_pulls fetch for ${source}: HTTP ${r.status}`);
    const data = await r.json();
    if (data.length > 0) rows.push(data[0]);
  }
  const r = await fetchFn(`${SUPABASE_URL}/rest/v1/draft_adp?select=pulled_at&order=pulled_at.desc&limit=1`, {
    headers: { "apikey": SUPABASE_KEY, "Authorization": `Bearer ${SUPABASE_KEY}` },
  });
  if (!r.ok && r.status !== 404) throw new Error(`draft_adp fetch: HTTP ${r.status}`);
  const adp = r.ok ? await r.json() : []; // 404: the table is not there, so the source is missing
  // ffc_adp has no source_updated_at column; omit the field so it shows unknown.
  if (adp.length > 0) rows.push({ source: "ffc_adp", status: "ok", rows: adp.length, pulled_at: adp[0].pulled_at });
  return rows;
}

export function checkHealth(rows, now) {
  // rows: [{source, status, rows: number, pulled_at: iso_string,
  //         source_updated_at?: iso_string|null}, ...]
  // now: Date
  const month = now.getUTCMonth() + 1; // 1-based
  const limitH = staleLimitHours(month);
  const { limitDays, failing: contentFailing } = contentAgeWindow(now);

  const results = [];
  for (const source of SOURCES) {
    const row = rows.find((r) => r.source === source);
    if (!row) {
      results.push({ source, ok: false, reason: "missing", detail: "no pull saved" });
      continue;
    }
    if (row.status !== "ok") {
      results.push({ source, ok: false, reason: "failed", detail: `status ${row.status}` });
      continue;
    }
    if (!row.rows || row.rows === 0) {
      results.push({ source, ok: false, reason: "empty", detail: "0 rows in pull" });
      continue;
    }
    const ageMs = now - new Date(row.pulled_at);
    const ageH = Math.round(ageMs / 36e5 * 10) / 10;

    // Pull freshness check (existing behaviour).
    if (ageMs > limitH * 36e5) {
      results.push({ source, ok: false, reason: "stale", ageH, limitH });
      continue;
    }

    // Content age check (JEG-2054).
    // "source_updated_at" in the row: undefined or null → unknown.
    const srcUpdated = row.source_updated_at != null ? new Date(row.source_updated_at) : null;
    let contentAge = null; // null = unknown
    if (srcUpdated !== null) {
      const contentAgeMs = now - srcUpdated;
      contentAge = { days: Math.round(contentAgeMs / 864e5 * 10) / 10 }; // days, 1 decimal
    }

    // Does content age fail in this window?
    let contentOld = false;
    if (contentAge !== null && limitDays !== null && contentAge.days > limitDays) {
      contentOld = true;
    }

    if (contentFailing && contentOld) {
      results.push({
        source,
        ok: false,
        reason: "content_old",
        ageH,
        contentAgeDays: contentAge.days,
        limitDays,
      });
    } else {
      results.push({
        source,
        ok: true,
        ageH,
        contentAge,       // null | { days: number }
        contentFailing,
        limitDays,
      });
    }
  }
  return { ok: results.every((r) => r.ok), results, limitH, month };
}

function formatResult(health) {
  const parts = [];
  for (const r of health.results) {
    if (!r.ok) {
      if (r.reason === "missing") parts.push(`${r.source} missing`);
      else if (r.reason === "empty") parts.push(`${r.source} empty (0 rows)`);
      else if (r.reason === "failed") parts.push(`${r.source} ${r.detail}`);
      else if (r.reason === "stale") parts.push(`${r.source} stale ${r.ageH}h (limit ${r.limitH}h)`);
      else if (r.reason === "content_old") parts.push(`${r.source} ok ${r.ageH}h content ${r.contentAgeDays}d old (limit ${r.limitDays}d)`);
      else parts.push(`${r.source} ${r.reason}`);
    } else {
      // Format the content age suffix.
      let contentSuffix = "";
      if (r.contentAge === null) {
        // Only show "content unknown" when the window is active, to avoid noise.
        if (r.contentFailing) contentSuffix = " content unknown";
      } else {
        // Always show content age; mark as "(info)" when outside failing window.
        const infoFlag = !r.contentFailing && r.limitDays !== null ? " (info)" : "";
        contentSuffix = ` content ${r.contentAge.days}d${infoFlag}`;
      }
      parts.push(`${r.source} ok ${r.ageH}h${contentSuffix}`);
    }
  }
  const status = health.ok ? "OK" : "FAIL";
  return `draft pull health: ${status} ${parts.join("; ")}`;
}

async function main() {
  const nowArg = arg("now");
  const mockFile = arg("mock-data");
  const now = nowArg ? new Date(nowArg) : new Date();

  let rows;
  if (mockFile) {
    const { readFileSync } = await import("node:fs");
    rows = JSON.parse(readFileSync(mockFile, "utf8"));
  } else {
    rows = await fetchRows(fetch);
  }

  const health = checkHealth(rows, now);
  process.stdout.write(formatResult(health) + "\n");
  if (!health.ok) process.exitCode = 1;
}

main().catch((e) => { process.stderr.write(String(e) + "\n"); process.exitCode = 1; });
