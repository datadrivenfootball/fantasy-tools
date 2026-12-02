// ddf-account router (JEG-1732): DDF sign-in (Supabase Auth) plus read-only league
// connections for Sleeper, Yahoo and ESPN, private staging only.
//
// Every route but the Yahoo callback needs a Supabase user JWT, and the user's email
// must be on ddf_accounts.allowlist. Logs carry the route, status, time and error code
// only: never a body, a token, a cookie or an email.
import { randomToken, seal, unseal } from "./crypto.ts";
import { AppError, Fetch } from "./errors.ts";
import { type EspnSession, espnFanLeagues, espnSeasonNow, parseEspnLeagueId, readEspnExtras, readEspnLeague, summarizeEspn, validEspnSession } from "./espn.ts";
import { pullSleeper, type SlimPlayer, sleeperLeagues, sleeperPlayerIndex, sleeperUser } from "./sleeper.ts";
import { SIZES, type DdfSettings } from "./shape.ts";
import { type Connection, publicConnection, type Store } from "./store.ts";
import { buildWeekly, fetchEspnKdef, fetchXwalk, type KdefRow, type XwalkRow } from "./weekly.ts";
import { authorizeUrl, exchangeCode, pullYahoo, refreshTokens, yahooConfig, yahooLeagues, type YahooTokens } from "./yahoo.ts";

export type AuthUser = { id: string; email: string | null; email_confirmed: boolean };
export type Deps = {
  store: Store;
  fetch: Fetch;
  authUser: (jwt: string) => Promise<AuthUser | null>;
  deleteAuthUser: (id: string) => Promise<void>;
  tokenKey: () => Promise<CryptoKey>;
  env: (k: string) => string | undefined;
  functionsBase: string; // https://<ref>.supabase.co/functions/v1
  allowedOrigins: string[];
  now: () => Date;
  log: (fields: Record<string, unknown>) => void;
};

const SLEEPER_CACHE = "sleeper_players_v1";
// Abuse limits for real users (JEG-1824): one pull per league a minute, and a cap on leagues per account.
export const REFRESH_COOLDOWN_MS = 60_000;
export const MAX_LEAGUES = 20;
const XWALK_CACHE = "player_id_xwalk_v1"; // Sleeper + Dynasty Daddy ids, daily
const KDEF_CACHE = "espn_kdef_weekly_v2:"; // v2 keeps the stat lines // + season, every 6 hours
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DAY = 86400000;

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });
}

function corsHeaders(req: Request, allowed: string[]) {
  const origin = req.headers.get("origin") || "";
  if (!allowed.includes(origin)) return {} as Record<string, string>;
  return {
    "access-control-allow-origin": origin,
    "access-control-allow-headers": "authorization, content-type, apikey, x-client-info",
    "access-control-allow-methods": "GET, POST, DELETE, OPTIONS",
    "access-control-max-age": "600",
    vary: "origin",
  };
}

async function body<T>(req: Request): Promise<T> {
  try {
    return (await req.json()) as T;
  } catch {
    throw new AppError(400, "bad_json", "The request body is not JSON.");
  }
}

const aad = (c: Pick<Connection, "user_id" | "platform">) => `${c.user_id}:${c.platform}`;

export function validSettings(s: unknown): DdfSettings {
  const bad = (why: string): never => {
    throw new AppError(400, "bad_settings", `Settings not saved: ${why}.`);
  };
  if (!s || typeof s !== "object") bad("no settings");
  const x = s as Record<string, unknown>;
  if (!["ppr", "half_ppr", "standard"].includes(String(x.scoring))) bad("scoring must be ppr, half_ppr or standard");
  if (typeof x.superflex !== "boolean") bad("superflex must be true or false");
  if (x.teams !== undefined && !SIZES.includes(Number(x.teams))) bad("teams must be 8, 10, 12 or 14");
  if (x.superflexSlots !== undefined && ![1, 2].includes(Number(x.superflexSlots))) bad("superflexSlots must be 1 or 2");
  const out: DdfSettings = { scoring: x.scoring as DdfSettings["scoring"], superflex: x.superflex as boolean };
  if (x.teams !== undefined) out.teams = Number(x.teams);
  if (x.superflexSlots !== undefined) out.superflexSlots = Number(x.superflexSlots);
  if (x.roster !== undefined) {
    const r = x.roster as Record<string, unknown>;
    const keys = ["QB", "RB", "WR", "TE", "FLEX", "BENCH", "K", "DST"] as const;
    const roster = {} as NonNullable<DdfSettings["roster"]>;
    for (const k of keys) {
      const v = Number(r?.[k]);
      const hi = k === "K" || k === "DST" ? 3 : 20;
      if (!Number.isInteger(v) || v < 0 || v > hi) bad(`roster.${k} must be a whole number 0-${hi}`);
      roster[k] = v;
    }
    out.roster = roster;
  }
  return out;
}

export function makeApp(d: Deps) {
  async function yahooToken(conn: Connection): Promise<string> {
    const cfg = yahooConfig(d.env, d.functionsBase);
    if (!cfg) throw new AppError(503, "yahoo_not_configured", "Yahoo is not set up yet: the DDF Yahoo app keys are not in Supabase secrets.");
    if (!conn.secret_ciphertext || !conn.secret_iv) throw new AppError(409, "yahoo_no_token", "Connect Yahoo again.");
    const key = await d.tokenKey();
    let t = await unseal<YahooTokens>(key, { ciphertext: conn.secret_ciphertext, iv: conn.secret_iv }, aad(conn));
    if (t.expires_at - 60000 < d.now().getTime()) {
      t = await refreshTokens(d.fetch, cfg, t, d.now().getTime());
      const s = await seal(key, t, aad(conn));
      await d.store.setSecret(conn.id, s.ciphertext, s.iv, new Date(t.expires_at).toISOString());
    }
    return t.access_token;
  }

  async function espnSession(conn: Connection): Promise<EspnSession | undefined> {
    if (!conn.secret_ciphertext || !conn.secret_iv) return undefined;
    return await unseal<EspnSession>(await d.tokenKey(), { ciphertext: conn.secret_ciphertext, iv: conn.secret_iv }, aad(conn));
  }

  async function cached<T>(key: string, maxAgeMs: number, load: () => Promise<T>): Promise<T | null> {
    const hit = await d.store.cacheGet(key);
    if (hit && d.now().getTime() - Date.parse(hit.fetched_at) <= maxAgeMs) return hit.body as T;
    const fresh = await load().catch(() => null);
    if (fresh) { await d.store.cachePut(key, fresh); return fresh; }
    return (hit?.body as T) ?? null; // a stale copy beats nothing; the as_of on the response says how old
  }

  async function weekly(summary: unknown) {
    return await buildWeekly(summary, {
      rows: (season, from, e, s) => d.store.warehouseRows(season, from, e, s),
      schedule: (season) => d.store.nflSchedule(season),
      xwalk: async () => (await cached<XwalkRow[]>(XWALK_CACHE, DAY, () => fetchXwalk(d.fetch))) ?? [],
      kdef: (season) => cached<{ as_of: string; players: KdefRow[] }>(KDEF_CACHE + season, DAY / 4, () => fetchEspnKdef(d.fetch, season, d.now())),
    });
  }

  async function sleeperIndex(): Promise<Record<string, SlimPlayer>> {
    let cached = await d.store.cacheGet(SLEEPER_CACHE);
    if (!cached || d.now().getTime() - Date.parse(cached.fetched_at) > DAY) {
      const fresh = await sleeperPlayerIndex(d.fetch).catch(() => null);
      if (fresh) {
        await d.store.cachePut(SLEEPER_CACHE, fresh);
        cached = { body: fresh, fetched_at: d.now().toISOString() };
      }
    }
    return (cached?.body || {}) as Record<string, SlimPlayer>;
  }

  async function sleeperNames(ids: string[]) {
    const all = await sleeperIndex();
    return Object.fromEntries(ids.filter((id) => all[id]).map((id) => [id, all[id]]));
  }

  function tooSoon(pulledAt: string | null | undefined) {
    const ago = pulledAt ? d.now().getTime() - Date.parse(pulledAt) : Infinity;
    if (ago >= 0 && ago < REFRESH_COOLDOWN_MS) {
      const wait = Math.ceil((REFRESH_COOLDOWN_MS - ago) / 1000);
      throw new AppError(429, "refresh_too_soon", `This league was just updated. Try again in ${wait} seconds.`);
    }
  }

  async function pull(user: AuthUser, conn: Connection, leagueKey: string, season?: number) {
    if (conn.platform === "flaim") {
      throw new AppError(409, "flaim_snapshot", "This league's data comes from a Flaim snapshot while Yahoo approval is pending. DDF reloads it; there's nothing to refresh here yet.");
    }
    let summary, raw;
    if (conn.platform === "sleeper") {
      ({ summary, raw } = await pullSleeper(d.fetch, leagueKey, conn.external_id, sleeperNames, d.now(), sleeperIndex));
    } else if (conn.platform === "espn") {
      const yr = season ?? espnSeasonNow(d.now());
      // A signed-in ESPN account (external_id "swid:...") pulls any of its leagues; a public-league
      // connection is the league itself.
      const id = conn.external_id.startsWith("swid:") ? leagueKey : conn.external_id;
      if (!/^\d{1,12}$/.test(id)) throw new AppError(400, "invalid_league", "That is not an ESPN league ID.");
      const session = await espnSession(conn);
      const lg = await readEspnLeague(d.fetch, id, yr, session);
      const extras = await readEspnExtras(d.fetch, id, yr, session, typeof lg?.scoringPeriodId === "number" ? lg.scoringPeriodId : lg?.status?.currentMatchupPeriod ?? null);
      raw = { ...lg, ddf_transactions: extras.raw.transactions }; // the free-agent pool is too big to keep raw; its summary is kept
      summary = summarizeEspn(lg, id, yr, d.now(), { swid: session?.swid ?? null, extras });
    } else {
      ({ summary, raw } = await pullYahoo(d.fetch, await yahooToken(conn), leagueKey, d.now()));
    }
    const row = await d.store.upsertLeague({
      user_id: user.id, connection_id: conn.id, platform: conn.platform, league_key: summary.league_key,
      season: summary.season, name: summary.name, my_team_key: summary.my_team_key, summary, raw, pulled_at: summary.pulled_at,
    });
    const { raw: _r, ...rest } = row;
    return rest;
  }

  async function route(req: Request, user: AuthUser, parts: string[]): Promise<Response> {
    const [a, b, c] = parts;
    const m = req.method;
    if ((a === "connections" || a === "leagues") && b && !UUID.test(b)) throw new AppError(404, "not_found", "That is not on your account.");
    if (m === "GET" && a === "me") {
      const conns = await d.store.connections(user.id);
      return json({
        user: { id: user.id, email: user.email },
        connections: conns.map(publicConnection),
        leagues: await d.store.leagues(user.id),
        yahoo_configured: yahooConfig(d.env, d.functionsBase) !== null,
      });
    }
    if (m === "POST" && a === "sleeper" && b === "connect") {
      const { username } = await body<{ username: string }>(req);
      const su = await sleeperUser(d.fetch, username);
      const conn = await d.store.upsertConnection({ user_id: user.id, platform: "sleeper", external_id: su.user_id, display_name: su.display_name, secret_ciphertext: null, secret_iv: null, token_expires_at: null });
      return json({ connection: publicConnection(conn), ...(await sleeperLeagues(d.fetch, su.user_id)) });
    }
    if (m === "POST" && a === "espn" && b === "session") {
      // Sent by the DDF browser extension after the user signs in at espn.com: ESPN's own session
      // cookies, checked against ESPN, then stored sealed. DDF never sees the ESPN password.
      const session = validEspnSession(await body<{ espn_s2?: string; swid?: string }>(req));
      const yr = espnSeasonNow(d.now());
      const found = await espnFanLeagues(d.fetch, session, yr);
      const sealed = await seal(await d.tokenKey(), session, aad({ user_id: user.id, platform: "espn" }));
      const conn = await d.store.upsertConnection({ user_id: user.id, platform: "espn", external_id: `swid:${session.swid}`, display_name: "ESPN account", secret_ciphertext: sealed.ciphertext, secret_iv: sealed.iv, token_expires_at: null });
      return json({ connection: publicConnection(conn), ...found });
    }
    if (m === "POST" && a === "espn" && b === "connect") {
      // Always the current season (Jeremy, 2026-11-27: "Season in espn should be default current year").
      const req2 = await body<{ league_id: string; espn_s2?: string; swid?: string }>(req);
      const parsed = parseEspnLeagueId(String(req2.league_id ?? ""));
      if (!parsed) throw new AppError(400, "invalid_league", "Paste your ESPN league link, or the number after leagueId=.");
      const yr = espnSeasonNow(d.now());
      const session = req2.espn_s2 || req2.swid ? validEspnSession(req2) : undefined;
      const lg = await readEspnLeague(d.fetch, parsed.id, yr, session); // check access before storing anything
      let sealed: { ciphertext: Uint8Array; iv: Uint8Array } | null = null;
      if (session) sealed = await seal(await d.tokenKey(), session, aad({ user_id: user.id, platform: "espn" }));
      const conn = await d.store.upsertConnection({ user_id: user.id, platform: "espn", external_id: parsed.id, display_name: String(lg?.settings?.name || `ESPN ${parsed.id}`).slice(0, 80), secret_ciphertext: sealed?.ciphertext ?? null, secret_iv: sealed?.iv ?? null, token_expires_at: null });
      return json({ connection: publicConnection(conn), season: yr, leagues: [{ league_key: parsed.id, name: conn.display_name, season: yr, teams: lg?.settings?.size ?? null }] });
    }
    if (m === "POST" && a === "yahoo" && b === "start") {
      const cfg = yahooConfig(d.env, d.functionsBase);
      if (!cfg) throw new AppError(503, "yahoo_not_configured", "Yahoo is not set up yet: the DDF Yahoo app keys are not in Supabase secrets.");
      const { return_to } = await body<{ return_to: string }>(req);
      const back = String(return_to || "");
      if (!d.allowedOrigins.some((o) => back === o || back.startsWith(o + "/"))) throw new AppError(400, "bad_return_to", "return_to must be the staging page.");
      const state = randomToken();
      await d.store.putState(state, user.id, "yahoo", back);
      return json({ url: authorizeUrl(cfg, state) });
    }
    if (m === "POST" && a === "yahoo" && b === "finish") {
      const { handoff } = await body<{ handoff: string }>(req);
      const h = handoff ? await d.store.takeHandoff(String(handoff)) : null;
      if (!h) throw new AppError(400, "yahoo_handoff_expired", "That Yahoo sign-in expired. Press Connect Yahoo again.");
      if (h.user_id !== user.id) throw new AppError(403, "yahoo_handoff_other_user", "That Yahoo sign-in was started by another DDF account.");
      const conn = await d.store.upsertConnection({ user_id: user.id, platform: "yahoo", external_id: h.external_id, display_name: "Yahoo", secret_ciphertext: h.secret_ciphertext, secret_iv: h.secret_iv, token_expires_at: h.token_expires_at });
      return json({ connection: publicConnection(conn) });
    }
    if (a === "connections" && b) {
      const conn = await d.store.connection(user.id, b);
      if (!conn) throw new AppError(404, "not_found", "That connection is not on your account.");
      if (m === "DELETE" && !c) {
        await d.store.deleteConnection(user.id, b);
        return json({ deleted: true });
      }
      if (m === "GET" && c === "leagues") {
        if (conn.platform === "sleeper") return json(await sleeperLeagues(d.fetch, conn.external_id));
        if (conn.platform === "yahoo") return json(await yahooLeagues(d.fetch, await yahooToken(conn)));
        if (conn.platform === "flaim") {
          return json({ leagues: (await d.store.leagues(user.id)).filter((l) => l.connection_id === conn.id).map((l) => ({ league_key: l.league_key, name: l.name, season: l.season, league_id: l.id })) });
        }
        if (conn.external_id.startsWith("swid:")) {
          const session = await espnSession(conn);
          if (!session) throw new AppError(409, "espn_no_session", "Connect ESPN again with the DDF extension.");
          return json(await espnFanLeagues(d.fetch, session, espnSeasonNow(d.now())));
        }
        return json({ leagues: [{ league_key: conn.external_id, name: conn.display_name }] });
      }
    }
    if (a === "leagues") {
      if (m === "POST" && !b) {
        const { connection_id, league_key, season } = await body<{ connection_id: string; league_key: string; season?: number }>(req);
        const conn = await d.store.connection(user.id, String(connection_id));
        if (!conn) throw new AppError(404, "not_found", "That connection is not on your account.");
        const mine = await d.store.leagues(user.id);
        const same = mine.find((l) => l.platform === conn.platform && l.league_key === String(league_key));
        if (same) tooSoon(same.pulled_at);
        else if (mine.length >= MAX_LEAGUES) throw new AppError(409, "too_many_leagues", `An account can hold ${MAX_LEAGUES} leagues. Remove one to add another.`);
        return json({ league: await pull(user, conn, String(league_key), season ? Number(season) : undefined) });
      }
      if (b) {
        const lg = await d.store.league(user.id, b);
        if (!lg) throw new AppError(404, "not_found", "That league is not on your account.");
        if (m === "GET" && !c) {
          const url = new URL(req.url);
          if (url.searchParams.get("raw") === "1") return json({ league: lg });
          const { raw: _r, ...rest } = lg;
          return json({ league: rest });
        }
        if (m === "GET" && c === "weekly") return json({ weekly: await weekly(lg.summary) });
        if (m === "DELETE" && !c) return json({ deleted: await d.store.deleteLeague(user.id, b) });
        if (m === "POST" && c === "refresh") {
          const conn = await d.store.connection(user.id, lg.connection_id);
          if (!conn) throw new AppError(404, "not_found", "That league's connection is gone.");
          tooSoon(lg.pulled_at);
          return json({ league: await pull(user, conn, lg.league_key, lg.season) });
        }
        if (m === "POST" && c === "team") {
          const { team_key } = await body<{ team_key: string }>(req);
          const teams = ((lg.summary as { teams?: { team_key: string }[] })?.teams || []).map((t) => t.team_key);
          if (!teams.includes(String(team_key))) throw new AppError(400, "bad_team", "That team is not in this league.");
          const { raw: _r, ...rest } = (await d.store.updateLeague(user.id, b, { my_team_key: String(team_key) }))!;
          return json({ league: rest });
        }
        if (m === "POST" && c === "confirm") {
          const { settings } = await body<{ settings: unknown }>(req);
          const { raw: _r, ...rest } = (await d.store.updateLeague(user.id, b, { confirmed_settings: validSettings(settings), confirmed_at: d.now().toISOString() }))!;
          return json({ league: rest });
        }
      }
    }
    if (m === "DELETE" && a === "account") {
      await d.store.deleteUserData(user.id);
      await d.deleteAuthUser(user.id);
      return json({ deleted: true });
    }
    throw new AppError(404, "no_route", "Unknown request.");
  }

  async function yahooCallback(url: URL): Promise<Response> {
    const state = url.searchParams.get("state") || "";
    const st = state ? await d.store.takeState(state) : null;
    if (!st) return new Response("This Yahoo sign-in link expired. Go back to DDF and press Connect Yahoo again.", { status: 400 });
    const back = (code: string, ok: boolean) =>
      new Response(null, { status: 302, headers: { location: `${st.return_to}#yahoo=${ok ? "connected" : "error"}${ok ? "" : "&code=" + code}` } });
    const code = url.searchParams.get("code");
    if (!code) return back(String(url.searchParams.get("error") || "denied").replace(/[^a-z_]/gi, "").slice(0, 40), false);
    const cfg = yahooConfig(d.env, d.functionsBase);
    if (!cfg) return back("yahoo_not_configured", false);
    try {
      // Review finding 1 (CSRF): the callback never attaches tokens to an account. It parks them,
      // sealed, under a one-time handoff id that only this browser sees; POST /yahoo/finish then
      // stores them only for the same signed-in DDF user who pressed Connect Yahoo.
      const t = await exchangeCode(d.fetch, cfg, code, d.now().getTime());
      const key = await d.tokenKey();
      const s = await seal(key, t, aad({ user_id: st.user_id, platform: "yahoo" }));
      const handoff = randomToken();
      await d.store.putHandoff({ id: handoff, user_id: st.user_id, platform: "yahoo", external_id: t.guid || "yahoo", secret_ciphertext: s.ciphertext, secret_iv: s.iv, token_expires_at: new Date(t.expires_at).toISOString() });
      return new Response(null, { status: 302, headers: { location: `${st.return_to}#yahoo=finish&h=${handoff}` } });
    } catch (e) {
      return back(e instanceof AppError ? e.code : "error", false);
    }
  }

  return async function handle(req: Request): Promise<Response> {
    const t0 = Date.now();
    const url = new URL(req.url);
    const parts = url.pathname.split("/").filter(Boolean);
    const at = parts.indexOf("ddf-account");
    const rest = at >= 0 ? parts.slice(at + 1) : parts;
    const routeName = `${req.method} /${rest.map((p) => (/^[0-9a-f-]{36}$/.test(p) ? ":id" : p)).join("/")}`;
    const cors = corsHeaders(req, d.allowedOrigins);
    let res: Response, code: string | null = null;
    try {
      if (req.method === "OPTIONS") res = new Response(null, { status: 204, headers: cors });
      else if (req.method === "GET" && rest[0] === "yahoo" && rest[1] === "callback") res = await yahooCallback(url);
      else {
        const jwt = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
        const user = jwt ? await d.authUser(jwt) : null;
        if (!user) throw new AppError(401, "signed_out", "Sign in to DDF first.");
        // Review finding 7: an allowlisted address counts only once its owner has confirmed it.
        // Open sign-up (JEG-1824) is off unless DDF_OPEN_SIGNUP=1; a confirmed email is required either way.
        const open = d.env("DDF_OPEN_SIGNUP") === "1";
        if (!user.email || !user.email_confirmed || (!open && !(await d.store.isAllowed(user.email)))) throw new AppError(403, "not_allowlisted", "This staging build is limited to invited accounts.");
        res = await route(req, user, rest);
      }
    } catch (e) {
      const err = e instanceof AppError ? e : new AppError(500, "internal", "Something went wrong on DDF's side. Try again.");
      code = err.code;
      res = json({ error: { code: err.code, message: err.message } }, err.status);
    }
    for (const [k, v] of Object.entries(cors)) res.headers.set(k, v);
    d.log({ fn: "ddf-account", route: routeName, status: res.status, ms: Date.now() - t0, code });
    return res;
  };
}
