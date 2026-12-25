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
//                    has not changed in the off-season. A null, missing, or
//                    unparseable value from this source FAILS in the window
//                    ("content date missing"), because a previously-working
//                    date going absent is a signal worth acting on.
//   espn:            source_updated_at column exists in draft_pulls but is
//                    always null — ESPN pull does not capture a source date.
//                    Shown as "content unknown"; never fails.
//   ffc_adp:         draft_adp has no source_updated_at column; FFC ADP rows
//                    only carry pull timestamps. Shown as "content unknown";
//                    never fails.
//
// Null/missing source_updated_at policy:
//   SOURCES_WITH_DATE sources (fantasypros_ecr): fail inside the window when
//     the date is null, absent, or unparseable ("content date missing"). A
//     fresh pull that loses its source date is a data-collection regression.
//   All other sources (espn, ffc_adp): shown as "content unknown" year-round;
//     never fail — these sources have never recorded a date, so absence is a
//     permanent schema constraint, not a signal.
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
//   draft pull health: OK fantasypros_ecr ok 23h content 106.8d; espn ok 23h content unknown; ffc_adp ok 23h content unknown
// Exit 0 when all sources are ok; non-zero otherwise.

// Publishable key: public by design, read-only through RLS (same value as
// app/draft/draft-data.js and the cron migration). Not a secret.
const SUPABASE_URL = "https://iskiybsimubiujwuchsl.supabase.co";
const SUPABASE_KEY = "sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7";

// The first two log every attempt in draft_pulls. ADP (JEG-2156) has only its
// saved rows, so a failed day shows up here as stale.
const LOGGED = ["fantasypros_ecr", "espn"];
const SOURCES = [...LOGGED, "ffc_adp"];

// Sources that are known to record source_updated_at. A null/missing/unparseable
// date from one of these is treated as "content date missing" and fails in-window.
const SOURCES_WITH_DATE = new Set(["fantasypros_ecr"]);

// Stale limit in hours by month (1-based). Jan-May: weekly cadence → 8 days.
// Jun-Dec: daily cadence → 36 h.
function staleLimitHours(month) {
  return month >= 1 && month <= 5 ? 192 : 36;
}

// Content-age window and limit for a given UTC date.
// Returns { limitMs: number|null, failing: boolean }
//   limitMs: null means informational only (no limit enforced).
//   failing: true means the window is active and old content exits non-zero.
export function contentAgeWindow(now) {
  const month = now.getUTCMonth() + 1; // 1-based
  const day   = now.getUTCDate();

  // Jun 1 – Jul 31: pre-draft window, 7-day limit
  if (month === 6 || month === 7) return { limitMs: 7 * 864e5, failing: true };
  // Aug 1 – Sep 9: active draft window, 3-day limit
  if (month === 8 || (month === 9 && day <= 9)) return { limitMs: 3 * 864e5, failing: true };
  // All other dates (Sep 10 – May 31): informational only
  return { limitMs: null, failing: false };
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
  const { limitMs, failing: contentFailing } = contentAgeWindow(now);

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
    // Parse source_updated_at. Treat null, undefined, or NaN as absent.
    const rawDate = row.source_updated_at;
    const srcUpdated = rawDate != null ? new Date(rawDate) : null;
    const dateAbsent = srcUpdated === null || isNaN(srcUpdated.getTime());

    // Sources that must record a date: fail in-window if the date is absent.
    if (dateAbsent && SOURCES_WITH_DATE.has(source) && contentFailing) {
      results.push({ source, ok: false, reason: "content_date_missing", ageH });
      continue;
    }

    // For sources that never record a date (or in-window where the date is
    // absent for a non-SOURCES_WITH_DATE source), contentAgeMs is unknown.
    let contentAgeMs = null;
    if (!dateAbsent) {
      contentAgeMs = now.getTime() - srcUpdated.getTime();
    }

    // Does content age exceed the limit? Compare raw ms (not rounded days).
    const contentOld = contentAgeMs !== null && limitMs !== null && contentAgeMs > limitMs;

    if (contentFailing && contentOld) {
      const contentAgeDays = Math.round(contentAgeMs / 864e5 * 10) / 10;
      const limitDays = limitMs / 864e5;
      results.push({
        source,
        ok: false,
        reason: "content_old",
        ageH,
        contentAgeDays,
        limitDays,
      });
    } else {
      const contentAgeDays = contentAgeMs !== null
        ? Math.round(contentAgeMs / 864e5 * 10) / 10
        : null;
      results.push({
        source,
        ok: true,
        ageH,
        contentAgeDays,   // null = unknown; number = days (display only)
        contentFailing,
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
      else if (r.reason === "content_date_missing") parts.push(`${r.source} ok ${r.ageH}h content date missing`);
      else if (r.reason === "content_old") parts.push(`${r.source} ok ${r.ageH}h content ${r.contentAgeDays}d old (limit ${r.limitDays}d)`);
      else parts.push(`${r.source} ${r.reason}`);
    } else {
      // Show content age or "content unknown" year-round so a bare "ok"
      // is never read as confirming fresh content.
      const contentSuffix = r.contentAgeDays !== null
        ? ` content ${r.contentAgeDays}d`
        : " content unknown";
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
