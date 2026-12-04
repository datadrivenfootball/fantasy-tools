// tests/test_jeg1827_unlisted_paths.js
// Unit tests for JEG-1827: the /arc/ forwarding function, and /arc/ and /draft/ kept out of the site nav.
// /draft/ is served by the site build, not a forwarder (Jeremy, 2026-12-04; JEG-1672).
// Run: node --test tests/test_jeg1827_unlisted_paths.js
"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
const DIST = path.join(ROOT, "dist");

// ---- helpers ---------------------------------------------------------------

function readSource(relPath) {
  return fs.readFileSync(path.join(ROOT, relPath), "utf8");
}

// Build a mock Pages Function context and call onRequest.
// We need ESM-compatible dynamic import + mocked globals.
async function loadHandler(funcPath) {
  // Provide URL as a global if not already present (Node 10+ has it)
  const src = fs.readFileSync(path.join(ROOT, funcPath), "utf8");
  // We'll eval the module body by stripping the export and wrapping it.
  // Replace `export async function onRequest` with an assignment.
  const adapted = src
    .replace("export async function onRequest(context)", "globalThis.__testHandler = async function(context)")
    .replace(/^export /gm, ""); // strip any other top-level exports
  const { createContext, Script } = require("node:vm");
  const ctx = createContext({ globalThis, Headers, Response, URL, fetch: undefined, console });
  new Script(adapted).runInContext(ctx);
  return ctx.globalThis.__testHandler;
}

function makeRequest(url, opts = {}) {
  const method = opts.method || "GET";
  const headers = new Headers(opts.headers || {});
  return { url, method, headers, body: undefined };
}

function makeContext(handler, url, opts = {}) {
  const env = opts.env || {};
  const request = makeRequest(url, opts);
  return { request, env, params: {} };
}

// ---- security headers constant ----------------------------------------------

const REQUIRED_HEADERS = ["X-Robots-Tag", "Referrer-Policy"];

function checkSecurityHeaders(response) {
  for (const h of REQUIRED_HEADERS) {
    assert.ok(response.headers.has(h), `Response missing header: ${h}`);
  }
  const robots = response.headers.get("X-Robots-Tag") || "";
  assert.ok(robots.includes("noindex"), `X-Robots-Tag must include noindex, got: ${robots}`);
  assert.ok(robots.includes("nofollow"), `X-Robots-Tag must include nofollow, got: ${robots}`);
  const ref = response.headers.get("Referrer-Policy") || "";
  assert.strictEqual(ref, "no-referrer", `Referrer-Policy must be no-referrer, got: ${ref}`);
}

// ---- draft function tests ---------------------------------------------------

// ---- arc function tests -----------------------------------------------------

test("arc function: 503 when ARC_ORIGIN not configured", async () => {
  const handler = await loadHandler("functions/arc/[[path]].js");
  const ctx = makeContext(handler, "http://localhost/arc/");
  const resp = await handler(ctx);
  assert.strictEqual(resp.status, 503);
  checkSecurityHeaders(resp);
});

test("arc function: 405 for POST", async () => {
  const handler = await loadHandler("functions/arc/[[path]].js");
  const ctx = makeContext(handler, "http://localhost/arc/", { method: "POST" });
  const resp = await handler(ctx);
  assert.strictEqual(resp.status, 405);
  checkSecurityHeaders(resp);
});

test("arc function: 301 redirect /arc to /arc/", async () => {
  const handler = await loadHandler("functions/arc/[[path]].js");
  const ctx = makeContext(handler, "http://localhost/arc", { env: { ARC_ORIGIN: "http://upstream" } });
  ctx.request.url = "http://localhost/arc";
  const resp = await handler(ctx);
  assert.strictEqual(resp.status, 301);
  const location = resp.headers.get("Location") || "";
  assert.ok(location.endsWith("/arc/"), `Location should end with /arc/, got: ${location}`);
  checkSecurityHeaders(resp);
});

test("arc function: no cookie or authorization forwarded upstream (static check)", () => {
  // Static assertion: verify the source explicitly strips cookie and authorization headers.
  const src = readSource("functions/arc/[[path]].js");
  assert.ok(
    src.includes('proxyHeaders.delete("cookie")'),
    'arc function must delete cookie header before proxying'
  );
  assert.ok(
    src.includes('proxyHeaders.delete("authorization")'),
    'arc function must delete authorization header before proxying'
  );
});

// ---- Location rewrite and redirect:manual tests (static) --------------------

test("arc function: uses redirect manual to avoid double-redirect (static check)", () => {
  const src = readSource("functions/arc/[[path]].js");
  assert.ok(src.includes('redirect: "manual"'), 'arc function must use redirect: "manual"');
});

// ---- dist nav isolation tests -----------------------------------------------

test("dist: /arc/ does not appear in llms.txt", () => {
  const llms = fs.readFileSync(path.join(DIST, "llms.txt"), "utf8");
  assert.ok(!llms.includes("/arc/"), "llms.txt must not reference /arc/");
});

test("dist: /draft/ does not appear in llms.txt", () => {
  const llms = fs.readFileSync(path.join(DIST, "llms.txt"), "utf8");
  assert.ok(!llms.includes("/draft/"), "llms.txt must not reference /draft/");
});

test("dist: /arc/ does not appear in mcp-server-card.json", () => {
  const card = fs.readFileSync(path.join(DIST, "mcp-server-card.json"), "utf8");
  assert.ok(!card.includes("/arc/"), "mcp-server-card.json must not reference /arc/");
});

test("dist: /draft/ does not appear in mcp-server-card.json", () => {
  const card = fs.readFileSync(path.join(DIST, "mcp-server-card.json"), "utf8");
  assert.ok(!card.includes("/draft/"), "mcp-server-card.json must not reference /draft/");
});

test("dist: /arc/ and /draft/ do not appear in index.html nav", () => {
  const idx = fs.readFileSync(path.join(DIST, "index.html"), "utf8");
  assert.ok(!idx.includes('href="/arc/'), 'index.html nav must not link to /arc/');
  assert.ok(!idx.includes('href="/draft/'), 'index.html nav must not link to /draft/');
});

// ---- behavioural checks added by lead review --------------------------------

async function loadHandlerWithFetch(funcPath, mockFetch) {
  const src = fs.readFileSync(path.join(ROOT, funcPath), "utf8");
  const adapted = src
    .replace("export async function onRequest(context)", "globalThis.__testHandler = async function(context)")
    .replace(/^export /gm, "");
  const { createContext, Script } = require("node:vm");
  const ctx = createContext({ globalThis, Headers, Response, URL, fetch: mockFetch, console });
  new Script(adapted).runInContext(ctx);
  return ctx.globalThis.__testHandler;
}

// /draft/ is served by the site build (pipelines/build_draft_page.py), not a forwarder (Jeremy, 2026-12-04).
for (const [name, origin] of [["arc", "ARC_ORIGIN"]]) {
  test(`${name} function: absolute upstream Location is moved onto the incoming host (behavioural)`, async () => {
    const upstreamOrigin = "https://example-upstream.pages.dev";
    let seenUrl = null;
    const handler = await loadHandlerWithFetch(`functions/${name}/[[path]].js`, async (u) => {
      seenUrl = u;
      return new Response(null, { status: 308, headers: { Location: `${upstreamOrigin}/${name}/page` } });
    });
    const ctx = makeContext(handler, `https://ddf.galleryparkholdings.com/${name}/page.html?x=1`, {
      env: { [origin]: upstreamOrigin },
      headers: { cookie: "secret=1", authorization: "Bearer t" },
    });
    const res = await handler(ctx);
    assert.strictEqual(res.status, 308);
    assert.strictEqual(res.headers.get("Location"), `https://ddf.galleryparkholdings.com/${name}/page`);
    assert.strictEqual(seenUrl, `${upstreamOrigin}/${name}/page.html?x=1`);
    checkSecurityHeaders(res);
  });

  test(`${name} function: relative upstream Location is left unchanged (behavioural)`, async () => {
    const handler = await loadHandlerWithFetch(`functions/${name}/[[path]].js`, async () =>
      new Response(null, { status: 308, headers: { Location: `/${name}/page` } }));
    const ctx = makeContext(handler, `https://ddf.galleryparkholdings.com/${name}/page.html`, {
      env: { [origin]: "https://example-upstream.pages.dev" },
    });
    const res = await handler(ctx);
    assert.strictEqual(res.headers.get("Location"), `/${name}/page`);
  });

  test(`${name} function: cookie and authorization never reach upstream (behavioural)`, async () => {
    let seen = null;
    const handler = await loadHandlerWithFetch(`functions/${name}/[[path]].js`, async (_u, init) => {
      seen = init.headers;
      return new Response("ok", { status: 200 });
    });
    const ctx = makeContext(handler, `https://ddf.galleryparkholdings.com/${name}/`, {
      env: { [origin]: "https://example-upstream.pages.dev" },
      headers: { cookie: "secret=1", authorization: "Bearer t", accept: "text/html" },
    });
    await handler(ctx);
    assert.strictEqual(seen.get("cookie"), null);
    assert.strictEqual(seen.get("authorization"), null);
    assert.strictEqual(seen.get("accept"), "text/html");
  });
}
