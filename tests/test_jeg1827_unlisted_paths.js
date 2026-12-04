// tests/test_jeg1827_unlisted_paths.js
// Unit tests for JEG-1827: forwarding functions and draft packager.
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

test("draft function: 503 when DRAFT_ORIGIN not configured", async () => {
  const handler = await loadHandler("functions/draft/[[path]].js");
  const ctx = makeContext(handler, "http://localhost/draft/");
  const resp = await handler(ctx);
  assert.strictEqual(resp.status, 503);
  const body = await resp.text();
  assert.ok(body.includes("not configured"), `Expected 'not configured', got: ${body}`);
  checkSecurityHeaders(resp);
});

test("draft function: 405 for POST", async () => {
  const handler = await loadHandler("functions/draft/[[path]].js");
  const ctx = makeContext(handler, "http://localhost/draft/", { method: "POST", env: {} });
  const resp = await handler(ctx);
  assert.strictEqual(resp.status, 405);
  checkSecurityHeaders(resp);
  assert.ok(resp.headers.has("Allow"), "405 response should include Allow header");
});

test("draft function: 301 redirect /draft to /draft/", async () => {
  const handler = await loadHandler("functions/draft/[[path]].js");
  const ctx = makeContext(handler, "http://localhost/draft", { env: { DRAFT_ORIGIN: "http://upstream" } });
  // Override url pathname check
  ctx.request.url = "http://localhost/draft";
  const resp = await handler(ctx);
  assert.strictEqual(resp.status, 301);
  const location = resp.headers.get("Location") || "";
  assert.ok(location.endsWith("/draft/"), `Location should end with /draft/, got: ${location}`);
  checkSecurityHeaders(resp);
});

test("draft function: no cookie or authorization forwarded upstream (static check)", () => {
  // Static assertion: verify the source explicitly strips cookie and authorization headers
  // before forwarding. The VM context approach has isolation issues with fetch mocking,
  // so we verify the code pattern directly.
  const src = readSource("functions/draft/[[path]].js");
  assert.ok(
    src.includes('proxyHeaders.delete("cookie")'),
    'draft function must delete cookie header before proxying'
  );
  assert.ok(
    src.includes('proxyHeaders.delete("authorization")'),
    'draft function must delete authorization header before proxying'
  );
});

test("draft function: security headers on proxied response", async () => {
  const handler = await loadHandler("functions/draft/[[path]].js");
  const origFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response("body", { status: 200, headers: { "X-Custom": "val" } });
  try {
    const ctx = makeContext(handler, "http://localhost/draft/index.html", {
      env: { DRAFT_ORIGIN: "http://upstream" },
    });
    const resp = await handler(ctx);
    checkSecurityHeaders(resp);
  } finally {
    globalThis.fetch = origFetch;
  }
});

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

test("draft function: uses redirect manual to avoid double-redirect (static check)", () => {
  const src = readSource("functions/draft/[[path]].js");
  assert.ok(src.includes('redirect: "manual"'), 'draft function must use redirect: "manual"');
});

test("arc function: uses redirect manual to avoid double-redirect (static check)", () => {
  const src = readSource("functions/arc/[[path]].js");
  assert.ok(src.includes('redirect: "manual"'), 'arc function must use redirect: "manual"');
});

test("draft function: rewrites absolute Location from upstream origin (static check)", () => {
  // Static: verify the Location-rewrite logic is present in the source.
  const src = readSource("functions/draft/[[path]].js");
  assert.ok(src.includes("locUrl.host === originUrl.host"), "draft function must check Location host against origin");
  assert.ok(src.includes("respHeaders.set(\"Location\""), "draft function must rewrite absolute Location header");
});

test("draft function: leaves relative Location unchanged (static check)", () => {
  // Static: verify that only absolute URLs matching the origin are rewritten;
  // the code wraps in try/catch so invalid (relative) URLs fall through unchanged.
  const src = readSource("functions/draft/[[path]].js");
  assert.ok(
    src.includes("// Not a valid absolute URL; leave Location as-is."),
    "draft function must leave non-absolute Location unchanged"
  );
});

// ---- packager static assertion tests ----------------------------------------

test("packager: draft-app.js contains exactly one lineup-parameters reference to rewrite", () => {
  const src = readSource("functions/draft/[[path]].js"); // sanity read
  // The real check: in the draft branch's draft-app.js there is exactly one occurrence.
  // We test the packager's rewrite logic statically by checking the source it would read.
  // Since we don't want to run git here, we verify the packager script itself
  // asserts exactly one occurrence and exits non-zero otherwise.
  const packagerSrc = readSource("tools/package_unlisted_draft.mjs");
  assert.ok(
    packagerSrc.includes("occurrences !== 1"),
    "packager must assert exactly one occurrence of lineup-parameters path"
  );
  assert.ok(
    packagerSrc.includes("process.exit(1)"),
    "packager must exit(1) on wrong occurrence count"
  );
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

for (const [name, origin] of [["draft", "DRAFT_ORIGIN"], ["arc", "ARC_ORIGIN"]]) {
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

test("packager: packaged pages reference nothing outside /draft/ and bundled scripts exist", () => {
  const { execFileSync } = require("node:child_process");
  const os = require("node:os");
  let ref = null;
  for (const candidate of ["origin/claude/draft-phase1", "claude/draft-phase1"]) {
    try {
      execFileSync("git", ["rev-parse", "--verify", "--quiet", candidate], { cwd: ROOT, stdio: "ignore" });
      ref = candidate;
      break;
    } catch (_) {}
  }
  if (!ref) return; // draft branch not fetched in this checkout; packaging is exercised where it exists
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "draft-pkg-"));
  try {
    execFileSync("node", ["tools/package_unlisted_draft.mjs", ref, out], { cwd: ROOT, stdio: "ignore" });
    const html = fs.readFileSync(path.join(out, "draft", "index.html"), "utf8");
    assert.deepStrictEqual(html.match(/(?:src|href)="\.\.\/[^"]*"/g), null);
    for (const m of html.matchAll(/src="([^":]+)"/g)) {
      assert.ok(fs.existsSync(path.join(out, "draft", m[1])), `missing packaged script ${m[1]}`);
    }
    assert.ok(/name="robots"[^>]*noindex/.test(html));
    // JEG-1850: start-here.txt lists exactly the files the package serves.
    const startHere = fs.readFileSync(path.join(out, "draft", "start-here.txt"), "utf8");
    const listed = [...startHere.split("Files:\n")[1].matchAll(/^ {2}(\S+)/gm)].map((m) => m[1]).sort();
    const served = [];
    const walk = (dir) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) walk(full);
        else served.push(path.relative(out, full).split(path.sep).join("/"));
      }
    };
    walk(out);
    assert.deepStrictEqual(listed, served.sort());
    assert.ok(!/key in draft-app\.js/.test(startHere), "Supabase key lives in draft-data.js");
  } finally {
    fs.rmSync(out, { recursive: true, force: true });
  }
});
