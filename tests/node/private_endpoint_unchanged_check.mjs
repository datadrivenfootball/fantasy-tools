// JEG-1906: the private get-values and mcp answers are byte-for-byte what they were before the public profile was
// added. Runs the functions as they were at a baseline commit (git archive of supabase/functions/get-values and
// supabase/functions/mcp into a temp dir) and as they are now, on the same built dist/ and the same requests, and
// compares status, headers and body text.
//
// For a PR that must leave the private answers alone. Not a gate check: a later PR may change them on purpose, and a
// shallow checkout has no older commit to compare with. Run it with --baseline $(git merge-base origin/main HEAD), or
// through tests/test_public_endpoint_privacy.py with PRIVATE_ENDPOINT_BASE=<ref>.
//
// Usage: node --experimental-strip-types --no-warnings tests/node/private_endpoint_unchanged_check.mjs <dist> --baseline <ref>
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const ROOT = resolve(new URL("../..", import.meta.url).pathname);
const args = process.argv.slice(2);
const at = args.indexOf("--baseline");
const ref = at >= 0 ? args[at + 1] : null;
assert.ok(ref, "pass --baseline <ref>, for example $(git merge-base origin/main HEAD)");
const dist = resolve(args.filter((_, i) => at < 0 || (i !== at && i !== at + 1))[0] || "dist");

const work = mkdtempSync(join(tmpdir(), "jeg1906-baseline-"));
try {
  const tar = execFileSync("git", ["-C", ROOT, "archive", ref, "supabase/functions/get-values", "supabase/functions/mcp"],
    { maxBuffer: 1 << 28 });
  execFileSync("tar", ["-x", "-C", work], { input: tar });

  globalThis.fetch = async (url) => {
    const path = new URL(String(url)).pathname.replace(/^\/fantasy-tools/, "");
    const file = join(dist, path === "/" || path === "" ? "index.html" : path);
    try { return new Response(readFileSync(file), { status: 200 }); } catch { return new Response("not found", { status: 404 }); }
  };
  const handlerFrom = async (url) => {
    let handler = null;
    globalThis.Deno = { env: { get: () => undefined }, serve: (h) => { handler = h; } };
    await import(url);
    assert.equal(typeof handler, "function", `${url} registered a Deno.serve handler`);
    return handler;
  };
  const before = await handlerFrom(pathToFileURL(join(work, "supabase/functions/get-values/index.ts")).href);
  const after = await handlerFrom(pathToFileURL(join(ROOT, "supabase/functions/get-values/index.ts")).href);

  let ip = 0;
  const request = (spec) => {
    const n = ++ip;
    const headers = { "x-forwarded-for": `10.9.${n >> 8}.${n & 255}`, ...(spec.headers ?? {}) };
    if (spec.method === "GET") return new Request(`https://fn.test/functions/v1/get-values?${spec.query ?? ""}`, { headers });
    if (spec.method === "OPTIONS") return new Request("https://fn.test/functions/v1/get-values", { method: "OPTIONS", headers });
    return new Request("https://fn.test/functions/v1/get-values", { method: "POST",
      headers: { "content-type": "application/json", ...headers }, body: spec.raw ?? JSON.stringify(spec.body) });
  };
  const snapshot = async (res) => ({ status: res.status, headers: [...res.headers.entries()].sort(), body: await res.text() });
  const compare = async (label, spec) => {
    const a = await snapshot(await before(request(spec)));
    const b = await snapshot(await after(request(spec)));
    assert.deepEqual(b.headers, a.headers, `${label}: headers changed`);
    assert.equal(b.status, a.status, `${label}: status changed`);
    assert.ok(b.body === a.body, `${label}: body changed (${a.body.length} -> ${b.body.length} bytes)`);
    return a;
  };

  const custom = { roster: { WR: 3, BENCH: 6 }, shares: { QB: 0.2, RB: 0.4, WR: 0.3, TE: 0.1 }, bso: 0.2,
    inj: "all", conf: 1.5, weeks: { regend: 13, playoffs: [14, 16], optimize: "playoffs" } };
  const first = JSON.parse((await compare("default GET", { method: "GET", query: "scoring=ppr&teams=12" })).body);
  assert.ok(first.players.length > 50, "the default answer prices players");
  const key = first.players[0].player_key;
  const cases = [
    ["half ppr 10 superflex", { body: { scoring: "half_ppr", teams: 10, superflex: 1 } }],
    ["standard 14", { body: { scoring: "standard", teams: 14 } }],
    ["custom league", { body: { scoring: "half_ppr", teams: 10, superflex: 1, league: custom } }],
    ["include charts", { body: { scoring: "ppr", teams: 12, include: "charts" } }],
    ["include series,prior", { body: { scoring: "ppr", teams: 12, include: "series,prior" } }],
    ["include audit", { body: { scoring: "ppr", teams: 12, include: "audit" } }],
    ["overrides", { body: { scoring: "ppr", teams: 12, ov: `${key}:50` } }],
    ["overrides unreadable", { body: { scoring: "ppr", teams: 12, ov: "nope" } }],
    ["basis", { body: { scoring: "ppr", teams: 12, basis: "fantasycalc" } }],
    ["split charts", { body: { scoring: "ppr", teams: 12, split: "charts" } }],
    ["week asked", { body: { scoring: "ppr", teams: 12, week: first.week } }],
    ["week unavailable", { body: { scoring: "ppr", teams: 12, week: 3 } }],
    ["week invalid", { body: { scoring: "ppr", teams: 12, week: 99 } }],
    ["bad scoring", { body: { scoring: "bogus" } }],
    ["bad teams", { body: { teams: 7 } }],
    ["bad include", { body: { include: "bogus" } }],
    ["bad split", { body: { split: "bogus" } }],
    ["bad json", { raw: "{nope" }],
    ["preflight allowed origin", { method: "OPTIONS", headers: { origin: "https://ddf.galleryparkholdings.com" } }],
    ["preflight other origin", { method: "OPTIONS", headers: { origin: "https://example.com" } }],
    ["GET allowed origin", { method: "GET", query: "scoring=ppr&teams=12", headers: { origin: "http://localhost:3000" } }],
  ];
  for (const [label, spec] of cases) await compare(label, { method: "POST", ...spec });
  console.log(`get-values: ${cases.length + 1} requests, private answers unchanged against ${ref.slice(0, 9)}`);

  // The MCP server: the old rpc.ts against the new one, on the same requests, with get-values priced by the
  // handler above (so values are real) and the site's codec and paste reader.
  const require = createRequire(import.meta.url);
  const codec = require(join(ROOT, "app/v2/ddf-state.js"));
  const oldRpc = await import(pathToFileURL(join(work, "supabase/functions/mcp/rpc.ts")).href);
  const oldLeague = await import(pathToFileURL(join(work, "supabase/functions/mcp/league.ts")).href);
  const newRpc = await import(pathToFileURL(join(ROOT, "supabase/functions/mcp/rpc.ts")).href);
  const newLeague = await import(pathToFileURL(join(ROOT, "supabase/functions/mcp/league.ts")).href);
  const read = (p) => readFileSync(join(ROOT, p), "utf8");
  const kdef = (() => { try { return readFileSync(join(dist, "v2/kdef-names.js"), "utf8"); } catch { return null; } })();
  const pasteSources = [kdef, read("app/v2/roster-paste.js"), read("app/next/rosterparse.js"), read("app/next/league-paste.js")];
  const oldDeps = { codec, siteOrigin: "https://site.test", paste: oldLeague.evalPasteReader(pasteSources).reader };
  const newDeps = { codec, siteOrigin: "https://site.test", paste: newLeague.evalPasteReader(pasteSources).reader };
  const fetchValues = async (scoring, teams, superflex, league, week) => {
    const res = await after(request({ method: "POST", body: { scoring, teams, superflex, league, week } }));
    if (!res.ok) throw new Error(`get-values ${res.status}`);
    return await res.json();
  };
  const top = first.players.filter((p) => p.value > 5);
  const names = (from, n) => top.slice(from, from + n).map((p) => p.name);
  const roster = (from, n) => top.slice(from, from + n).map((p) => `${p.pos} ${p.name}`);
  const paste = ["Team Alpha", ...roster(0, 9), "", "Team Bravo", ...roster(9, 9), "", "Team Charlie", ...roster(18, 9)].join("\n");
  const settings = { scoring: "ppr", superflex: false, teams: 12 };
  const calls = [
    ["initialize", { protocolVersion: "2025-06-18" }],
    ["tools/list", {}],
    ["tools/call", { name: "get_values", arguments: { ...settings, limit: 25 } }],
    ["tools/call", { name: "get_values", arguments: { ...settings, position: "WR", limit: 10 } }],
    ["tools/call", { name: "get_player_value", arguments: { ...settings, names: `${names(0, 1)[0]}, ${names(5, 1)[0]}, Nobody Atall` } }],
    ["tools/call", { name: "trade_targets", arguments: { ...settings, player_name: names(4, 1)[0] } }],
    ["tools/call", { name: "trade_targets", arguments: { ...settings, league_paste: paste, my_team: 0 } }],
    ["tools/call", { name: "compare_trade", arguments: { ...settings, give: names(2, 1)[0], get: names(3, 2).join(", ") } }],
    ["tools/call", { name: "compare_trade", arguments: { ...settings, give: names(2, 1)[0], get: names(3, 1)[0], league_paste: paste, my_team: 0 } }],
    ["tools/call", { name: "make_state", arguments: { ...settings, league_paste: paste, my_team: 0, give: names(1, 1)[0], get: names(10, 1)[0] } }],
    ["tools/call", { name: "read_state", arguments: { state: `https://site.test/#compare-trade?s=ppr&t=12` } }],
    ["tools/call", { name: "explain", arguments: { topic: "methodology" } }],
    ["tools/call", { name: "explain", arguments: { topic: "sources" } }],
    ["tools/call", { name: "nope", arguments: {} }],
  ];
  let id = 0;
  for (const [method, params] of calls) {
    const msg = { jsonrpc: "2.0", id: ++id, method, params };
    const a = JSON.stringify(await oldRpc.handleRpc(msg, fetchValues, oldDeps));
    const b = JSON.stringify(await newRpc.handleRpc(msg, fetchValues, newDeps));
    assert.ok(a === b, `mcp ${method} ${params?.name ?? ""}: reply changed\nbefore: ${a.slice(0, 400)}\nafter:  ${b.slice(0, 400)}`);
  }
  console.log(`mcp: ${calls.length} calls, private replies unchanged against ${ref.slice(0, 9)}`);

  // The MCP HTTP layer (mcp/index.ts before, mcp/server.ts now): method, preflight, parse error, batch,
  // notification-only (202) and the per-address rate limit (429 on the 61st request in a minute).
  const mcpBefore = await handlerFrom(pathToFileURL(join(work, "supabase/functions/mcp/index.ts")).href);
  const mcpAfter = await handlerFrom(pathToFileURL(join(ROOT, "supabase/functions/mcp/index.ts")).href);
  const mcpRequest = (spec) => {
    const headers = { "x-forwarded-for": spec.ip ?? `10.8.${++ip >> 8}.${ip & 255}`, ...(spec.headers ?? {}) };
    if (spec.method === "GET" || spec.method === "OPTIONS") {
      return new Request("https://fn.test/functions/v1/mcp", { method: spec.method, headers });
    }
    return new Request("https://fn.test/functions/v1/mcp", { method: "POST",
      headers: { "content-type": "application/json", ...headers }, body: spec.raw ?? JSON.stringify(spec.body) });
  };
  const compareMcp = async (label, spec) => {
    const a = await snapshot(await mcpBefore(mcpRequest(spec)));
    const b = await snapshot(await mcpAfter(mcpRequest(spec)));
    assert.deepEqual(b.headers, a.headers, `mcp http ${label}: headers changed`);
    assert.equal(b.status, a.status, `mcp http ${label}: status changed`);
    assert.ok(b.body === a.body, `mcp http ${label}: body changed\nbefore: ${a.body.slice(0, 300)}\nafter:  ${b.body.slice(0, 300)}`);
    return a;
  };
  const note = { jsonrpc: "2.0", method: "notifications/initialized" };
  const httpCases = [
    ["GET", { method: "GET" }, 405],
    ["preflight", { method: "OPTIONS", headers: { origin: "https://claude.ai" } }, null],
    ["parse error", { raw: "{nope" }, 400],
    ["batch", { body: [{ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-06-18" } },
      { jsonrpc: "2.0", id: 2, method: "tools/list", params: {} }, note] }, 200],
    ["notification only", { body: note }, 202],
    ["single", { body: { jsonrpc: "2.0", id: 3, method: "tools/list", params: {} } }, 200],
  ];
  for (const [label, spec, status] of httpCases) {
    const a = await compareMcp(label, spec);
    if (status !== null) assert.equal(a.status, status, `mcp http ${label}: status ${a.status}`);
  }
  let limited = null;
  for (let n = 1; n <= 61; n++) limited = await compareMcp(`rate ${n}`, { ip: "10.7.0.1", body: note });
  assert.equal(limited.status, 429, "the 61st request in a minute is rate limited");
  console.log(`mcp http: ${httpCases.length + 61} requests, private HTTP replies unchanged against ${ref.slice(0, 9)}`);
  console.log("ok");
} finally {
  rmSync(work, { recursive: true, force: true });
}
