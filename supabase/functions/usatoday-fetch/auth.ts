// Who may call the usatoday-fetch relay (GAP-USAT-RELAY-ANON, JEG-1700).
//
// Service role only. A caller counts as the service role when it sends:
//   - one of the project's secret API keys (sb_secret_..., listed in the
//     platform env SUPABASE_SECRET_KEYS as a JSON object of name -> key), on
//     the Authorization bearer or the apikey header, or
//   - the legacy service_role key (SUPABASE_SERVICE_ROLE_KEY), or
//   - a JWT whose role claim is service_role (the gateway's verify_jwt has
//     already checked its signature).
// The anon key, publishable keys and anything else get "".
//
// JEG-1700: the local runner (JEG-1749) holds a new sb_secret_ key. It is not
// a JWT, so the old check refused it with 403 and every USA Today ingest from
// the Mac failed once usatoday.com walled the direct fetch.

export type HeaderGetter = { get(name: string): string | null };
export type EnvGetter = (name: string) => string | undefined;

function secretKeys(env: EnvGetter): string[] {
  const keys: string[] = [];
  const legacy = env("SUPABASE_SERVICE_ROLE_KEY") ?? "";
  if (legacy) keys.push(legacy);
  const raw = env("SUPABASE_SECRET_KEYS") ?? "";
  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        for (const v of Object.values(parsed)) {
          if (typeof v === "string" && v.startsWith("sb_secret_")) keys.push(v);
        }
      }
    } catch {
      // Unreadable env: fall back to the legacy key and JWT role only.
    }
  }
  return keys;
}

// Reads the role claim WITHOUT checking the signature: safe only because the
// gateway's verify_jwt checks it first. Never deploy with verify_jwt=false.
function jwtRole(token: string): string {
  try {
    const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const role = JSON.parse(atob(part + "=".repeat((4 - part.length % 4) % 4))).role;
    return typeof role === "string" ? role : "";
  } catch {
    return "";
  }
}

export function callerRole(headers: HeaderGetter, env: EnvGetter): string {
  const bearer = (headers.get("authorization") ?? "").replace(/^Bearer\s+/i, "").trim();
  const apikey = (headers.get("apikey") ?? "").trim();
  const keys = secretKeys(env);
  for (const token of [bearer, apikey]) {
    if (token && keys.includes(token)) return "service_role";
  }
  return jwtRole(bearer);
}
