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
// Where each source's content date comes from (JEG-2219):
//   fantasypros_ecr: draft_pulls.source_updated_at, the date FantasyPros states.
//   ffc_adp:         draft_adp.drafts_to, the last day of the drafts behind the
//                    averages; the oldest across the scorings, so one frozen
//                    scoring is enough to show.
//   espn:            the feed states no date, so the newest pull's prices are
//                    compared with earlier pulls. Shown as "unchanged Nd": the
//                    time since the first pull that had today's prices. "Nd+"
//                    means they were already the same at the oldest pull read.
//
// A date that is null, missing or unparseable FAILS inside the window ("content
// date missing"): all three sources have one, so losing it is a regression.
//
// Usage:
//   node tools/draft_pull_health.mjs [--now <iso>] [--mock-data <json_file>]
//
// --now <iso>   Override the current time (for tests and replays).
// --mock-data <json_file>  Skip the Supabase fetch; read rows from this file
//              instead. The file must be a JSON array of draft_pulls-like rows
//              [{source, status, rows, pulled_at, source_updated_at?, unchanged?, at_least?}, ...].
//
// Output: one line suitable for pasting into a Linear comment, e.g.:
//   draft pull health: OK fantasypros_ecr ok 23h content 106.8d; espn ok 23h unchanged 8d+; ffc_adp ok 23h content 104.5d
// Exit 0 when all sources are ok; non-zero otherwise.

import { readFileSync, realpathSync } from "node:fs";
import { fileURLToPath } from "node:url";

// Publishable key: public by design, read-only through RLS (same value as
// app/draft/draft-data.js and the cron migration). Not a secret.
const SUPABASE_URL = "https://iskiybsimubiujwuchsl.supabase.co";
const SUPABASE_KEY = "sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7";

// The first two log every attempt in draft_pulls. ADP (JEG-2156) has only its
// saved rows, so a failed day shows up here as stale.
const LOGGED = ["fantasypros_ecr", "espn"];
const SOURCES = [...LOGGED, "ffc_adp"];

// How far back the ESPN comparison reads: past the longest in-season limit (7 days).
const LOOKBACK_MS = 8 * 864e5;
// ESPN's prices. The player's team is left out: trades move it while the prices stay frozen.
const PRICE_FIELDS = "scoring,source_player_id,dollars,aav,adp";
const PAGE = 1000; // the API returns at most this many rows a request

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

async function get(fetchFn, path) {
  const r = await fetchFn(`${SUPABASE_URL}/rest/v1/${path}`, {
    headers: { "apikey": SUPABASE_KEY, "Authorization": `Bearer ${SUPABASE_KEY}` },
  });
  if (r.ok) return r.json();
  if (r.status === 404) return null;
  throw new Error(`${path.split("?")[0]} fetch: HTTP ${r.status}`);
}

// One pull's prices as text, or null when the pull saved none.
async function espnPrices(fetchFn, pullDate) {
  const rows = [];
  for (;;) {
    const page = await get(fetchFn, `draft_market_values?source=eq.espn&pull_date=eq.${pullDate}` +
      `&select=${PRICE_FIELDS}&order=scoring,source_player_id&limit=${PAGE}&offset=${rows.length}`);
    if (!page) throw new Error("draft_market_values fetch: HTTP 404");
    rows.push(...page);
    if (page.length < PAGE) break;
  }
  return rows.length ? JSON.stringify(rows) : null;
}

// Since when ESPN's prices have been what the newest pull holds. Walks back from the
// newest ok pull and stops at the first different one, or once past LOOKBACK_MS.
// Returns { source_updated_at, unchanged, at_least }, or {} when the newest pull has no prices.
export async function espnUnchangedSince(fetchFn, newest) {
  const current = await espnPrices(fetchFn, newest.pull_date);
  if (current === null) return {};
  const earlier = await get(fetchFn, `draft_pulls?source=eq.espn&status=eq.ok&pull_date=lt.${newest.pull_date}` +
    `&select=pull_date,pulled_at&order=pull_date.desc&limit=12`) || [];
  let since = newest.pulled_at;
  for (const pull of earlier) {
    if (new Date(newest.pulled_at) - new Date(since) >= LOOKBACK_MS) break;
    const prices = await espnPrices(fetchFn, pull.pull_date);
    if (prices === null) continue; // nothing saved to compare
    if (prices !== current) return { source_updated_at: since, unchanged: true, at_least: false };
    since = pull.pulled_at;
  }
  return { source_updated_at: since, unchanged: true, at_least: true };
}

// The end of the oldest drafts_to day across the newest pull's scorings, or null
// when any scoring has no date. Never later than the pull itself.
async function adpContentDate(fetchFn, newest) {
  let oldest = null;
  for (const scoring of ["STD", "HALF", "PPR"]) {
    const rows = await get(fetchFn, `draft_adp?source=eq.ffc_adp&pull_date=eq.${newest.pull_date}` +
      `&scoring=eq.${scoring}&select=drafts_to&order=drafts_to.asc.nullsfirst&limit=1`);
    const day = rows && rows[0] && rows[0].drafts_to;
    if (!day) return null;
    if (oldest === null || day < oldest) oldest = day;
  }
  const end = new Date(`${oldest}T23:59:59Z`);
  return end > new Date(newest.pulled_at) ? newest.pulled_at : end.toISOString();
}

// The newest pull of each source, with its content date.
export async function fetchRows(fetchFn) {
  const rows = [];
  for (const source of LOGGED) {
    const data = await get(fetchFn, `draft_pulls?source=eq.${source}&order=pulled_at.desc&limit=1`);
    if (!data) throw new Error("draft_pulls fetch: HTTP 404");
    if (data.length === 0) continue;
    const row = data[0];
    if (source === "espn" && row.status === "ok") Object.assign(row, await espnUnchangedSince(fetchFn, row));
    rows.push(row);
  }
  // null (404): the table is not there, so the source is missing
  const adp = await get(fetchFn, "draft_adp?source=eq.ffc_adp&select=pull_date,pulled_at&order=pulled_at.desc&limit=1") || [];
  if (adp.length > 0) {
    rows.push({ source: "ffc_adp", status: "ok", rows: adp.length, pulled_at: adp[0].pulled_at,
      source_updated_at: await adpContentDate(fetchFn, adp[0]) });
  }
  return rows;
}

export function checkHealth(rows, now) {
  // rows: [{source, status, rows: number, pulled_at: iso_string,
  //         source_updated_at?: iso_string|null, unchanged?: bool, at_least?: bool}, ...]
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

    // Every source has a date: fail in-window if it is absent.
    if (dateAbsent && contentFailing) {
      results.push({ source, ok: false, reason: "content_date_missing", ageH });
      continue;
    }

    // Off-season an absent date only shows as unknown.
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
        unchanged: row.unchanged === true,
        atLeast: row.at_least === true,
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
        unchanged: row.unchanged === true,
        atLeast: row.at_least === true,
        contentFailing,
      });
    }
  }
  return { ok: results.every((r) => r.ok), results, limitH, month };
}

// "content 5d", or for a source judged by comparison "unchanged 5d" ("5d+" when the
// oldest pull read was already the same).
function contentText(r) {
  return `${r.unchanged ? "unchanged" : "content"} ${r.contentAgeDays}d${r.atLeast ? "+" : ""}`;
}

export function formatResult(health) {
  const parts = [];
  for (const r of health.results) {
    if (!r.ok) {
      if (r.reason === "missing") parts.push(`${r.source} missing`);
      else if (r.reason === "empty") parts.push(`${r.source} empty (0 rows)`);
      else if (r.reason === "failed") parts.push(`${r.source} ${r.detail}`);
      else if (r.reason === "stale") parts.push(`${r.source} stale ${r.ageH}h (limit ${r.limitH}h)`);
      else if (r.reason === "content_date_missing") parts.push(`${r.source} ok ${r.ageH}h content date missing`);
      else if (r.reason === "content_old") parts.push(`${r.source} ok ${r.ageH}h ${contentText(r)} old (limit ${r.limitDays}d)`);
      else parts.push(`${r.source} ${r.reason}`);
    } else {
      // Show content age or "content unknown" year-round so a bare "ok"
      // is never read as confirming fresh content.
      const contentSuffix = r.contentAgeDays !== null
        ? ` ${contentText(r)}`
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
    rows = JSON.parse(readFileSync(mockFile, "utf8"));
  } else {
    rows = await fetchRows(fetch);
  }

  const health = checkHealth(rows, now);
  process.stdout.write(formatResult(health) + "\n");
  if (!health.ok) process.exitCode = 1;
}

// Tests import the functions; only a direct run does the check.
if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((e) => { process.stderr.write(String(e) + "\n"); process.exitCode = 1; });
}
