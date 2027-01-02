// JEG-2401: the public site's /mcp and /api/values. Run by tests/test_public_host.py; no network.
import assert from "node:assert/strict";
import {onRequest as mcp} from "../../public-host/functions/mcp.js";
import {onRequest as values} from "../../public-host/functions/api/values.js";

let seen = null, answer = null, queue = [];
globalThis.fetch = async (url, init) => { seen = {url: String(url), ...init}; calls++; const a = queue.shift() || answer; if (a instanceof Error) throw a; return a; };
globalThis.setTimeout = fn => { queueMicrotask(fn); return 0; };
let calls = 0;
const ask = (fn, url, init) => fn({request: new Request(url, init)});
const reply = (body, status = 200, headers = {}) => new Response(body, {status, headers});
const SITE = "https://public.galleryparkholdings.com";

// A values request: the query passes, the reader's address becomes the rate-limit key, and nothing private goes along.
answer = reply('{"v":1}', 200, {"content-type": "application/json", "cache-control": "public, max-age=300",
  "access-control-allow-origin": "*", "sb-project-ref": "secretref", "x-served-by": "upstream", "set-cookie": "a=b"});
let r = await ask(values, `${SITE}/api/values?op=cell&teams=12`, {headers: {"cf-connecting-ip": "203.0.113.9",
  "x-forwarded-for": "1.1.1.1", cookie: "s=1", authorization: "Bearer x"}});
assert.equal(new URL(seen.url).pathname, "/functions/v1/get-values-public");
assert.equal(new URL(seen.url).search, "?op=cell&teams=12");
assert.equal(seen.headers.get("x-forwarded-for"), "203.0.113.9");
assert.equal(seen.headers.get("cookie"), null);
assert.equal(seen.headers.get("authorization"), null);
assert.equal(await r.text(), '{"v":1}');
assert.equal(r.headers.get("cache-control"), "public, max-age=300");
assert.equal(r.headers.get("x-robots-tag"), "noindex");
for (const h of ["sb-project-ref", "x-served-by", "set-cookie"]) assert.equal(r.headers.get(h), null, h);

// An AI app's call: the body and its content type pass through, to the public tool only.
answer = reply('{"jsonrpc":"2.0"}', 200, {"content-type": "application/json"});
r = await ask(mcp, `${SITE}/mcp`, {method: "POST", body: '{"id":1}', headers: {"content-type": "application/json"}});
assert.equal(new URL(seen.url).pathname, "/functions/v1/mcp-public");
assert.equal(new TextDecoder().decode(seen.body), '{"id":1}');
assert.equal(r.status, 200);

// A path or host in the request never picks the upstream.
await ask(mcp, `${SITE}/mcp/../get-values`, {method: "POST", body: "{}"});
assert.equal(new URL(seen.url).pathname, "/functions/v1/mcp-public");

// The function's own refusals pass with their text: the page reads the status.
for (const status of [400, 409, 422, 429]) {
  answer = reply('{"error":"x"}', status);
  r = await ask(values, `${SITE}/api/values`);
  assert.equal(r.status, status);
  assert.equal(await r.text(), '{"error":"x"}');
}
// Server errors, redirects and an unreachable host never show the upstream's text.
for (const bad of [reply("Supabase: boot error", 500), reply("Supabase", 503), reply("Supabase", 546), new Error("https://x.supabase.co failed"),
  reply(null, 302, {location: "https://x.supabase.co"})]) {
  answer = bad;
  r = await ask(values, `${SITE}/api/values`);
  assert.ok(r.status >= 500, `${r.status}`);
  assert.equal(await r.text(), '{"error":"not available right now"}');
  assert.equal(r.headers.get("location"), null);
}
// Nor does a refusal from the host in front of the function.
for (const status of [401, 403, 404]) {
  answer = reply("Requested function was not found at x.supabase.co", status);
  r = await ask(mcp, `${SITE}/mcp`, {method: "POST", body: "{}"});
  assert.equal(r.status, status);
  assert.equal(await r.text(), '{"error":"not available right now"}');
}
// A worker that stopped is asked again; a refusal or the function's own error is not.
calls = 0; queue = [reply("x", 546)]; answer = reply('{"v":1}');
r = await ask(values, `${SITE}/api/values?op=cell`);
assert.deepEqual([r.status, calls], [200, 2]);
calls = 0; answer = reply("{}", 429);
r = await ask(mcp, `${SITE}/mcp`, {method: "POST", body: "{}"});
assert.deepEqual([r.status, calls], [429, 1]);
calls = 0; answer = reply("{}", 500);
r = await ask(values, `${SITE}/api/values`, {method: "POST", body: "{"});
assert.deepEqual([r.status, calls], [500, 1]);
// Other methods stop here.
seen = null;
r = await ask(values, `${SITE}/api/values`, {method: "DELETE"});
assert.equal(r.status, 405);
assert.equal(seen, null);
console.log("ok");
