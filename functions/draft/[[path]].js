// functions/draft/[[path]].js
// Cloudflare Pages Function: proxy /draft/* to env.DRAFT_ORIGIN.
// Deployed as part of the ddf Pages project; matches only /draft/* routes.
// Env var DRAFT_ORIGIN must be set on the Pages project at deploy time.
// If missing, returns 503 so deploying before the upstream project exists is harmless.
//
// Security: strips Cookie and Authorization before forwarding.
// Adds X-Robots-Tag and Referrer-Policy on all responses including errors.

const SECURITY_HEADERS = {
  "X-Robots-Tag": "noindex, nofollow, noarchive",
  "Referrer-Policy": "no-referrer",
};

function addSecurityHeaders(headers) {
  const h = new Headers(headers);
  for (const [k, v] of Object.entries(SECURITY_HEADERS)) {
    h.set(k, v);
  }
  return h;
}

function secureResponse(body, status, extraHeaders = {}) {
  const h = addSecurityHeaders(extraHeaders);
  return new Response(body, { status, headers: h });
}

export async function onRequest(context) {
  const { request, env } = context;

  // Only allow GET and HEAD.
  if (request.method !== "GET" && request.method !== "HEAD") {
    return secureResponse("Method Not Allowed", 405, {
      Allow: "GET, HEAD",
      "Content-Type": "text/plain",
    });
  }

  const url = new URL(request.url);

  // Redirect /draft (no trailing slash) to /draft/
  if (url.pathname === "/draft") {
    const dest = new URL(request.url);
    dest.pathname = "/draft/";
    const h = addSecurityHeaders({ Location: dest.toString() });
    return new Response(null, { status: 301, headers: h });
  }

  // Check env var.
  const origin = env.DRAFT_ORIGIN;
  if (!origin) {
    return secureResponse("not configured", 503, { "Content-Type": "text/plain" });
  }

  // Build upstream URL: same path and query, rooted at DRAFT_ORIGIN.
  const upstream = new URL(url.pathname + url.search, origin.replace(/\/$/, "") + "/");
  upstream.pathname = url.pathname;
  upstream.search = url.search;

  // Forward request, stripping cookies and auth.
  const proxyHeaders = new Headers(request.headers);
  proxyHeaders.delete("cookie");
  proxyHeaders.delete("authorization");

  let upstreamResp;
  try {
    upstreamResp = await fetch(upstream.toString(), {
      method: request.method,
      headers: proxyHeaders,
      body: request.method === "GET" ? undefined : request.body,
      redirect: "manual", // prevent double-redirect; rewrite Location if needed
    });
  } catch (err) {
    return secureResponse("upstream unreachable", 502, { "Content-Type": "text/plain" });
  }

  // Relay response with security headers injected.
  const respHeaders = addSecurityHeaders(upstreamResp.headers);

  // Rewrite absolute Location headers that point at the upstream origin so they
  // stay on the incoming request's host (prevents leaking the upstream URL on redirects).
  const location = respHeaders.get("Location");
  if (location) {
    try {
      const locUrl = new URL(location);
      const originUrl = new URL(origin);
      if (locUrl.host === originUrl.host) {
        const incomingUrl = new URL(request.url);
        locUrl.protocol = incomingUrl.protocol;
        locUrl.host = incomingUrl.host;
        respHeaders.set("Location", locUrl.toString());
      }
      // Relative Location values (no host) are left unchanged.
    } catch (_) {
      // Not a valid absolute URL; leave Location as-is.
    }
  }

  return new Response(upstreamResp.body, {
    status: upstreamResp.status,
    headers: respHeaders,
  });
}
