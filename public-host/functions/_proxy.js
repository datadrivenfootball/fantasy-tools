// The public site's own addresses for its two Supabase functions (JEG-2401), so no page, prompt or reply names the
// project behind them. Only the methods, headers and paths below pass; the upstream is fixed here, never taken from
// the request.
const UPSTREAM = "https://iskiybsimubiujwuchsl.supabase.co/functions/v1/";
const SEND = ["content-type", "accept", "mcp-protocol-version", "mcp-session-id"];
const RETURN = ["content-type", "cache-control", "allow", "retry-after", "mcp-session-id",
  "access-control-allow-origin", "access-control-allow-methods", "access-control-allow-headers"];

// The functions' own refusals: their text names nothing and the page reads it. Any other refusal comes from the host in
// front of them, and its text could name it.
const REFUSALS = [400, 405, 409, 413, 422, 429];

const RETRIES = 2, RETRY_MS = 400;

const pick = (from, names) => {
  const out = new Headers();
  for (const name of names) if (from.has(name)) out.set(name, from.get(name));
  return out;
};

export function proxyTo(name, methods) {
  return async ({request}) => {
    if (!methods.includes(request.method)) {
      return new Response("Method Not Allowed", {status: 405, headers: {Allow: methods.join(", "), "X-Robots-Tag": "noindex"}});
    }
    const headers = pick(request.headers, SEND);
    // The functions limit requests per reader by this header. Without it every reader would share one limit.
    headers.set("x-forwarded-for", request.headers.get("cf-connecting-ip") || "unknown");
    const url = UPSTREAM + name + new URL(request.url).search;
    const body = request.method === "POST" ? await request.arrayBuffer() : undefined;
    const ask = () => fetch(url, {method: request.method, headers, redirect: "manual", body}).catch(() => null);
    let reply = await ask();
    // Several unusual leagues at the same moment can stop one worker (546, measured 2027-01-01). Every call only reads,
    // so ask again after a short, uneven wait. A plain 500 is the function's own error and would only repeat.
    for (let tries = 0; tries < RETRIES && (!reply || reply.status > 500); tries++) {
      await new Promise(done => setTimeout(done, RETRY_MS * (1 + tries + Math.random())));
      reply = await ask();
    }
    if (!reply || (reply.status >= 300 && !REFUSALS.includes(reply.status))) {
      const status = reply && reply.status >= 400 && reply.status <= 599 ? reply.status : 502;
      return Response.json({error: "not available right now"}, {status, headers: {"Access-Control-Allow-Origin": "*", "X-Robots-Tag": "noindex"}});
    }
    const out = pick(reply.headers, RETURN);
    out.set("X-Robots-Tag", "noindex");
    return new Response(reply.body, {status: reply.status, headers: out});
  };
}
