// Draft pull health check (JEG-1956). Reads the newest draft_pulls row for
// each known source and exits non-zero if any source is stale, failed, or
// missing. Stale limits follow the seasonal cadence: 8 days (192 h) in
// January-May (weekly pull), 36 h in June-December (daily pull).
//
// Usage:
//   node tools/draft_pull_health.mjs [--now <iso>] [--mock-data <json_file>]
//
// --now <iso>   Override the current time (for tests and replays).
// --mock-data <json_file>  Skip the Supabase fetch; read rows from this file
//              instead. The file must be a JSON array of draft_pulls rows
//              [{source, status, rows, pulled_at}, ...].
//
// Output: one line suitable for pasting into a Linear comment, e.g.:
//   draft pull health: FAIL espn stale 40h (limit 36h); fantasypros_ecr ok 23h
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

function arg(name) {
  const i = process.argv.indexOf(`--${name}`);
  return i === -1 ? null : process.argv[i + 1];
}

// Fetch newest row per source from draft_pulls.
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
  if (adp.length > 0) rows.push({ source: "ffc_adp", status: "ok", rows: adp.length, pulled_at: adp[0].pulled_at });
  return rows;
}

export function checkHealth(rows, now) {
  // rows: [{source, status, rows: number, pulled_at: iso_string}, ...]
  // now: Date
  const month = now.getUTCMonth() + 1; // 1-based
  const limitH = staleLimitHours(month);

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
    if (ageMs > limitH * 36e5) {
      results.push({ source, ok: false, reason: "stale", ageH, limitH });
    } else {
      results.push({ source, ok: true, ageH });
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
      else parts.push(`${r.source} ${r.reason}`);
    } else {
      parts.push(`${r.source} ok ${r.ageH}h`);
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
