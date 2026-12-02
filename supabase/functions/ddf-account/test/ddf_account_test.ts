// deno-lint-ignore-file require-await -- the Store interface is async; the in-memory and stub versions have nothing to await
// Hermetic tests for ddf-account (JEG-1732): no network, no database.
//   deno test --allow-read supabase/functions/ddf-account/test/
import { assert, assertEquals, assertRejects } from "jsr:@std/assert@1";
import { MAX_LEAGUES, makeApp, validSettings, type Deps } from "../app.ts";
import { importTokenKey, seal, unseal } from "../crypto.ts";
import { espnDdfSettings, readEspnExtras, summarizeEspn } from "../espn.ts";
import { pullSleeper, sleeperDdfSettings } from "../sleeper.ts";
import { MemoryStore } from "../store.ts";
import { pullYahoo, ymerge, yitems } from "../yahoo.ts";

const ROOT = new URL("../../../../", import.meta.url);
const fixture = async (p: string) => JSON.parse(await Deno.readTextFile(new URL(p, ROOT)));
const KEY_B64 = btoa(String.fromCharCode(...new Uint8Array(32).map((_, i) => i + 1)));

// The site's own settings translators, loaded as the pages load them.
await import(new URL("app/next/sleeper-import.js", ROOT).href);
await import(new URL("app/next/espn-import.js", ROOT).href);
// deno-lint-ignore no-explicit-any
const DDF = (globalThis as any).DDF;

function jsonRes(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

// ---------- Sleeper ----------
async function sleeperFetch() {
  const live = await fixture("tests/fixtures/sleeper-live/full.json");
  return {
    live,
    fetch: async (u: string | URL) => {
      const url = String(u);
      const m = /league\/\d+\/matchups\/(\d+)$/.exec(url);
      if (m) return jsonRes(live.matchups[m[1]] ?? []);
      if (url.endsWith("/users")) return jsonRes(live.users);
      if (url.endsWith("/rosters")) return jsonRes(live.rosters);
      if (url.endsWith("/state/nfl")) return jsonRes(live.state);
      if (/league\/\d+$/.test(url)) return jsonRes(live.league);
      if (url.endsWith("/players/nfl")) return jsonRes({ "4984": { full_name: "Josh Allen", position: "QB", team: "BUF" } });
      if (/\/user\/[A-Za-z0-9_]+$/.test(url)) return jsonRes({ user_id: "u1", display_name: "Manager 1" });
      if (/\/user\/u1\/leagues\/nfl\/\d+$/.test(url)) return jsonRes([{ league_id: live.league.league_id, name: "Test league", season: "2026", total_rosters: 12 }]);
      return jsonRes(null, 404);
    },
  };
}

Deno.test("Sleeper settings match the site's settingsOf on every Sleeper fixture", async () => {
  for (const p of ["tests/fixtures/sleeper/league.json", "tests/fixtures/sleeper-live/full.json", "tests/fixtures/sleeper-live/divisions.json", "tests/fixtures/sleeper-live/preseason.json"]) {
    const f = await fixture(p);
    const lg = f.league ?? f;
    assertEquals(sleeperDdfSettings(lg), DDF.sleeper.settingsOf(lg), p);
  }
});

Deno.test("Sleeper pull reads settings, rosters, standings, schedule, deadline, FAAB and waiver priority", async () => {
  const { live, fetch } = await sleeperFetch();
  const names = async (ids: string[]) => Object.fromEntries(ids.filter((i) => i === "4984").map((i) => [i, { n: "Josh Allen", p: "QB", t: "BUF" }]));
  const { summary } = await pullSleeper(fetch, live.league.league_id, "u1", names, new Date("2026-11-27T12:00:00Z"));
  assertEquals(summary.settings.trade_deadline, { week: 14, date: null, none: false, source: "sleeper:league.settings.trade_deadline" });
  assertEquals(summary.settings.waiver_type, "faab");
  assertEquals(summary.settings.faab_budget, 100);
  assertEquals(summary.settings.playoff_start_week, 15);
  assertEquals(summary.settings.last_regular_week, 14);
  assertEquals(summary.teams.length, 12);
  const t1 = summary.teams.find((t) => t.team_key === "1")!;
  assertEquals(t1.faab_remaining, 100 - live.rosters.find((r: { roster_id: number }) => r.roster_id === 1).settings.waiver_budget_used);
  assert(t1.waiver_priority !== null);
  assert(summary.teams.every((t) => t.standings.rank !== null && t.standings.wins !== null));
  assertEquals(summary.schedule.length, 14);
  // weeks after the current week (10) carry no score, never a 0
  const wk = (n: number) => summary.schedule[n - 1].matchups.flatMap((m) => m.points);
  assert(wk(10).some((p) => p !== null && p > 0));
  assert(wk(11).length > 0 && wk(11).every((p) => p === null));
  assertEquals(summary.my_team_key, "10"); // fixture user u1 owns roster 10
  assertEquals(summary.pulled_at, "2026-11-27T12:00:00.000Z");
  // The current week (10) has real scores: live, not final.
  assert(summary.schedule[9].matchups.every((m) => m.status === "live"));
  assert(summary.schedule[8].matchups.every((m) => m.status === "final"));
  // A rostered id with no name stays null and is listed, never guessed.
  assert(summary.missing.some((m) => m.path === "teams[].roster[].name"));
});

Deno.test("Sleeper: an unstarted current week and a missing FAAB spend are null, never 0 or the full budget", async () => {
  const { live, fetch } = await sleeperFetch();
  const rosters = structuredClone(live.rosters);
  delete rosters[0].settings.waiver_budget_used;
  const zeroWeek = (live.matchups["10"] as { points: number }[]).map((m) => ({ ...m, points: 0 }));
  const f = async (u: string | URL) => {
    const url = String(u);
    if (url.endsWith("/rosters")) return jsonRes(rosters);
    if (url.endsWith("/matchups/10")) return jsonRes(zeroWeek);
    return fetch(u);
  };
  const { summary } = await pullSleeper(f, live.league.league_id, "u1", async () => ({}));
  assert(summary.schedule[9].matchups.every((m) => m.status === "not_started" && m.points.every((p) => p === null)));
  const t = summary.teams.find((x) => x.team_key === String(rosters[0].roster_id))!;
  assertEquals(t.faab_remaining, null);
  assert(summary.missing.some((m) => m.path === "teams[].faab_remaining"));
});

Deno.test("Sleeper: refreshing a past season's league keeps its played weeks", async () => {
  const { live, fetch } = await sleeperFetch();
  const f = async (u: string | URL) => String(u).endsWith("/state/nfl") ? jsonRes({ ...live.state, season: "2027", league_season: "2027", week: 1 }) : fetch(u);
  const { summary } = await pullSleeper(f, live.league.league_id, "u1", async () => ({}));
  assert(summary.schedule[9].matchups.every((m) => m.status === "final" && m.points.some((p) => p !== null)));
});

// ---------- ESPN ----------
Deno.test("ESPN settings match the site's settingsOf, and the summary reads teams", async () => {
  const s = await fixture("tests/fixtures/espn/settings.json");
  const t = await fixture("tests/fixtures/espn/teams.json");
  const lg = { ...s, ...t, settings: s.settings };
  assertEquals(espnDdfSettings(lg), DDF.espn.settingsOf(lg));
  const sum = summarizeEspn(lg, String(lg.id), 2026, new Date("2026-11-27T12:00:00Z"));
  assertEquals(sum.teams.length, lg.teams.length);
  assert(sum.teams.every((x) => x.name.length > 0));
});

// ---------- Yahoo ----------
const team = (key: string, name: string, extra: Record<string, unknown>[], tail: Record<string, unknown>) =>
  [[{ team_key: key }, { team_id: key.split(".t.")[1] }, { name }, [], ...extra, { managers: [{ manager: { manager_id: "1", nickname: name + " mgr", guid: "G" + key } }] }], tail];
function yahooFixtures() {
  const lk = "470.l.848938";
  const meta = { league_key: lk, name: "USO", num_teams: 2, current_week: 1, start_week: "1", end_week: "2", season: "2026" };
  const settings = {
    uses_faab: "1", playoff_start_week: "15", num_playoff_teams: "6", trade_end_date: "2026-11-28", waiver_type: "R",
    roster_positions: [
      { roster_position: { position: "QB", count: 1 } }, { roster_position: { position: "RB", count: 2 } },
      { roster_position: { position: "WR", count: 3 } }, { roster_position: { position: "TE", count: 1 } },
      { roster_position: { position: "W/R/T", count: 1 } }, { roster_position: { position: "K", count: 1 } },
      { roster_position: { position: "DEF", count: 1 } }, { roster_position: { position: "BN", count: 6 } },
    ],
    stat_modifiers: { stats: [{ stat: { stat_id: "11", value: "0.5" } }] },
  };
  const teamsStand = {
    "0": { team: team(lk + ".t.2", "Tiny Hands", [{ waiver_priority: 3 }, { faab_balance: "55" }, { is_owned_by_current_login: 1 }], { team_standings: { rank: "1", outcome_totals: { wins: "9", losses: "3", ties: 0 }, points_for: "1500.5", points_against: "1300.25" } }) },
    "1": { team: team(lk + ".t.3", "Other", [{ waiver_priority: 1 }, { faab_balance: "80" }], { team_standings: { rank: "2", outcome_totals: { wins: "8", losses: "4", ties: 0 }, points_for: "1400", points_against: "1350" } }) },
    count: 2,
  };
  const player = (k: string, n: string, pos: string, slot: string) => ({ player: [[{ player_key: k }, { name: { full: n } }, { editorial_team_abbr: "Buf" }, { display_position: pos }], { selected_position: [{ coverage_type: "week" }, { position: slot }] }] });
  const teamsRoster = {
    "0": { team: [[{ team_key: lk + ".t.2" }], { roster: { "0": { players: { "0": player("470.p.1", "Josh Allen", "QB", "QB"), "1": player("470.p.2", "Bench Guy", "WR", "BN"), count: 2 } } } }] },
    "1": { team: [[{ team_key: lk + ".t.3" }], { roster: { "0": { players: { "0": player("470.p.3", "Other QB", "QB", "QB"), count: 1 } } } }] },
    count: 2,
  };
  const board = (w: number) => ({ league: [meta, { scoreboard: { "0": { matchups: { "0": { matchup: { "0": { teams: { "0": { team: [[{ team_key: lk + ".t.2" }], { team_points: { total: String(100 + w) }, team_projected_points: { total: "110.5" } }] }, "1": { team: [[{ team_key: lk + ".t.3" }], { team_points: { total: "90" }, team_projected_points: { total: "101.2" } }] }, count: 2 } }, week: String(w), is_playoffs: "0" } }, count: 1 } } } }] });
  return { lk, settings: { league: [meta, { settings: [settings] }] }, standings: { league: [meta, { standings: [{ teams: teamsStand }] }] }, roster: { league: [meta, { teams: teamsRoster }] }, board };
}
function yahooFetch(status = 200) {
  const fx = yahooFixtures();
  const seen: { url: string; auth: string | null }[] = [];
  const f = async (u: string | URL, init?: RequestInit) => {
    const url = String(u);
    seen.push({ url, auth: new Headers(init?.headers).get("authorization") });
    if (status !== 200) return jsonRes({}, status);
    const fc = (x: unknown) => jsonRes({ fantasy_content: x });
    if (url.includes("/settings")) return fc(fx.settings);
    if (url.includes("/standings")) return fc(fx.standings);
    if (url.includes("/teams/roster")) return fc(fx.roster);
    const w = /scoreboard;week=(\d+)/.exec(url);
    if (w) return fc(fx.board(Number(w[1])));
    if (url.includes("/stats;type=")) return jsonRes({}, 400);
    return jsonRes({}, 404);
  };
  return { fx, f, seen };
}

Deno.test("Yahoo helpers flatten Yahoo's array-of-objects JSON", () => {
  assertEquals(ymerge([{ a: 1 }, [{ b: 2 }, { c: 3 }]]), { a: 1, b: 2, c: 3 });
  assertEquals(yitems({ "1": { x: "b" }, "0": { x: "a" }, count: 2 }, "x"), ["a", "b"]);
});

Deno.test("Yahoo pull reads settings, standings, FAAB, waivers, rosters and team projections", async () => {
  const { fx, f, seen } = yahooFetch();
  const { summary } = await pullYahoo(f, "tok", fx.lk, new Date("2026-11-27T12:00:00Z"));
  assertEquals(summary.settings.ddf, { scoring: "half_ppr", superflex: false, roster: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, BENCH: 6, K: 1, DST: 1 }, teams: 8 });
  assertEquals(summary.settings.trade_deadline.date, "2026-11-28");
  assertEquals(summary.my_team_key, fx.lk + ".t.2");
  const th = summary.teams[0];
  assertEquals([th.name, th.faab_remaining, th.waiver_priority, th.standings.wins, th.standings.rank], ["Tiny Hands", 55, 3, 9, 1]);
  assertEquals(th.roster.map((p) => [p.name, p.slot, p.nfl_team]), [["Josh Allen", "QB", "BUF"], ["Bench Guy", "BN", "BUF"]]);
  assertEquals(summary.schedule.map((w) => w.matchups[0].projected_points), [[110.5, 101.2], [110.5, 101.2]]);
  assertEquals(summary.schedule.map((w) => w.matchups[0].points), [[101, 90], [null, null]]); // week 2 not played yet
  assert(summary.missing.some((m) => m.path === "settings.faab_budget"));
  assert(seen.every((s) => s.auth === "Bearer tok" && s.url.includes("format=json")));
});

Deno.test("Yahoo: a preevent matchup has no score even in the current week", async () => {
  const yf = yahooFetch();
  const f = async (u: string | URL, init?: RequestInit) => {
    const r = await yf.f(u, init);
    if (!/scoreboard;week=1/.test(String(u))) return r;
    const body = await r.json();
    body.fantasy_content.league[1].scoreboard["0"].matchups["0"].matchup.status = "preevent";
    return jsonRes(body);
  };
  const { summary } = await pullYahoo(f, "tok", yf.fx.lk);
  assertEquals(summary.schedule[0].matchups[0].points, [null, null]);
  assertEquals(summary.schedule[0].matchups[0].status, "not_started");
});

Deno.test("Yahoo 403 (app not approved yet) says so", async () => {
  const { fx, f } = yahooFetch(403);
  const e = await assertRejects(() => pullYahoo(f, "tok", fx.lk));
  assertEquals((e as { code: string }).code, "yahoo_app_not_approved");
});

// ---------- crypto ----------
Deno.test("tokens seal and open only with the same user and platform", async () => {
  const key = await importTokenKey(KEY_B64);
  const s = await seal(key, { access_token: "secret-access" }, "u:yahoo");
  assert(!new TextDecoder().decode(s.ciphertext).includes("secret-access"));
  assertEquals(await unseal(key, s, "u:yahoo"), { access_token: "secret-access" });
  await assertRejects(() => unseal(key, s, "other:yahoo"));
  await assertRejects(() => importTokenKey(btoa("short")));
});

// ---------- router ----------
function makeDeps(overrides: Partial<Deps> = {}) {
  const store = new MemoryStore();
  store.allow.add("me@example.com");
  const logs: string[] = [];
  const deleted: string[] = [];
  const users: Record<string, { id: string; email: string; email_confirmed: boolean }> = {
    "jwt-me": { id: "11111111-1111-4111-8111-111111111111", email: "me@example.com", email_confirmed: true },
    "jwt-other": { id: "22222222-2222-4222-8222-222222222222", email: "other@example.com", email_confirmed: true },
    "jwt-unconfirmed": { id: "33333333-3333-4333-8333-333333333333", email: "me@example.com", email_confirmed: false },
  };
  const deps: Deps = {
    store,
    fetch: async () => jsonRes(null, 404),
    authUser: async (jwt) => users[jwt] ?? null,
    deleteAuthUser: async (id) => { deleted.push(id); },
    tokenKey: () => importTokenKey(KEY_B64),
    env: (k) => ({ YAHOO_CLIENT_ID: "cid", YAHOO_CLIENT_SECRET: "csecret" } as Record<string, string>)[k],
    functionsBase: "https://ref.supabase.co/functions/v1",
    allowedOrigins: ["https://datadrivenfootball.github.io"],
    now: () => new Date("2026-11-27T12:00:00Z"),
    log: (f) => logs.push(JSON.stringify(f)),
    ...overrides,
  };
  return { deps, store, logs, deleted, users };
}
const BASE = "https://ref.supabase.co/functions/v1/ddf-account";
const call = (h: (r: Request) => Promise<Response>, method: string, path: string, jwt?: string, body?: unknown, origin = "https://datadrivenfootball.github.io") =>
  h(new Request(BASE + path, {
    method,
    headers: { ...(jwt ? { authorization: "Bearer " + jwt } : {}), "content-type": "application/json", origin },
    body: body === undefined ? undefined : JSON.stringify(body),
  }));

Deno.test("signed out is 401, a user not on the allowlist is 403", async () => {
  const { deps } = makeDeps();
  const h = makeApp(deps);
  assertEquals((await call(h, "GET", "/me")).status, 401);
  assertEquals((await call(h, "GET", "/me", "jwt-other")).status, 403);
  assertEquals((await call(h, "GET", "/me", "jwt-unconfirmed")).status, 403); // allowlisted address, not confirmed
  assertEquals((await call(h, "GET", "/leagues/not-a-uuid", "jwt-me")).status, 404); // never a 500 from Postgres
  const ok = await call(h, "GET", "/me", "jwt-me");
  assertEquals(ok.status, 200);
  assertEquals(ok.headers.get("access-control-allow-origin"), "https://datadrivenfootball.github.io");
  const elsewhere = await call(h, "GET", "/me", "jwt-me", undefined, "https://evil.example");
  assertEquals(elsewhere.headers.get("access-control-allow-origin"), null);
});

Deno.test("Sleeper end to end: connect, pull, pick team, confirm, refresh, disconnect, delete account", async () => {
  const { fetch } = await sleeperFetch();
  let clock = Date.parse("2026-11-27T12:00:00Z");
  const { deps, store, deleted, logs } = makeDeps({ fetch, now: () => new Date(clock) });
  const h = makeApp(deps);
  const con = await (await call(h, "POST", "/sleeper/connect", "jwt-me", { username: "manager_1" })).json();
  assertEquals(con.leagues.length, 1);
  const pulled = await call(h, "POST", "/leagues", "jwt-me", { connection_id: con.connection.id, league_key: con.leagues[0].league_key });
  assertEquals(pulled.status, 200);
  const { league } = await pulled.json();
  assertEquals(league.raw, undefined);
  assertEquals(league.summary.teams.length, 12);
  assertEquals((await call(h, "POST", `/leagues/${league.id}/team`, "jwt-me", { team_key: "nope" })).status, 400);
  assertEquals((await (await call(h, "POST", `/leagues/${league.id}/team`, "jwt-me", { team_key: "3" })).json()).league.my_team_key, "3");
  assertEquals((await call(h, "POST", `/leagues/${league.id}/confirm`, "jwt-me", { settings: { scoring: "ppr", superflex: true, teams: 11 } })).status, 400);
  const conf = await (await call(h, "POST", `/leagues/${league.id}/confirm`, "jwt-me", { settings: league.summary.settings.ddf })).json();
  assertEquals(conf.league.confirmed_settings, league.summary.settings.ddf);
  // a refresh inside a minute of the last pull is refused, not re-pulled (JEG-1824 limits)
  const soon = await call(h, "POST", `/leagues/${league.id}/refresh`, "jwt-me");
  assertEquals(soon.status, 429);
  assertEquals((await soon.json()).error.code, "refresh_too_soon");
  clock += 61_000;
  // refresh keeps the chosen team
  const ref = await (await call(h, "POST", `/leagues/${league.id}/refresh`, "jwt-me")).json();
  assertEquals(ref.league.my_team_key, "3");
  // another allowlisted user cannot read it
  store.allow.add("other@example.com");
  assertEquals((await call(h, "GET", `/leagues/${league.id}`, "jwt-other")).status, 404);
  // disconnect removes its leagues
  assertEquals((await call(h, "DELETE", `/connections/${con.connection.id}`, "jwt-me")).status, 200);
  assertEquals(store.lgs.length, 0);
  assertEquals((await call(h, "DELETE", "/account", "jwt-me")).status, 200);
  assertEquals(deleted, ["11111111-1111-4111-8111-111111111111"]);
  assert(logs.every((l) => !l.includes("me@example.com")));
});

Deno.test("Yahoo OAuth: state is single-use, tokens are sealed, nothing secret is logged", async () => {
  const yf = yahooFetch();
  const f = async (u: string | URL, init?: RequestInit) => {
    if (String(u).includes("get_token")) {
      assertEquals(new Headers(init?.headers).get("authorization"), "Basic " + btoa("cid:csecret"));
      return jsonRes({ access_token: "ACCESS-123", refresh_token: "REFRESH-456", expires_in: 3600, xoauth_yahoo_guid: "GUID1" });
    }
    return yf.f(u, init);
  };
  const { deps, store, logs } = makeDeps({ fetch: f });
  const h = makeApp(deps);
  assertEquals((await call(h, "POST", "/yahoo/start", "jwt-me", { return_to: "https://evil.example/x" })).status, 400);
  const { url } = await (await call(h, "POST", "/yahoo/start", "jwt-me", { return_to: "https://datadrivenfootball.github.io/ddf-staging/" })).json();
  const auth = new URL(url);
  assertEquals(auth.searchParams.get("redirect_uri"), "https://ref.supabase.co/functions/v1/ddf-account/yahoo/callback");
  const state = auth.searchParams.get("state")!;
  const cb = await h(new Request(`${BASE}/yahoo/callback?code=CODE-1&state=${state}`));
  assertEquals(cb.status, 302);
  const loc = cb.headers.get("location")!;
  assert(loc.startsWith("https://datadrivenfootball.github.io/ddf-staging/#yahoo=finish&h="));
  const handoff = new URLSearchParams(loc.split("#")[1]).get("h")!;
  assertEquals((await h(new Request(`${BASE}/yahoo/callback?code=CODE-1&state=${state}`))).status, 400); // state is single-use
  // The callback attached nothing: tokens wait for the same signed-in DDF user.
  assertEquals(store.conns.length, 0);
  store.allow.add("other@example.com");
  assertEquals((await call(h, "POST", "/yahoo/finish", "jwt-other", { handoff })).status, 403);
  assertEquals(store.conns.length, 0);
  // That attempt consumed the handoff, so a fresh start is needed.
  assertEquals((await call(h, "POST", "/yahoo/finish", "jwt-me", { handoff })).status, 400);
  const again = new URL((await (await call(h, "POST", "/yahoo/start", "jwt-me", { return_to: "https://datadrivenfootball.github.io/ddf-staging/" })).json()).url).searchParams.get("state")!;
  const cb2 = await h(new Request(`${BASE}/yahoo/callback?code=CODE-1&state=${again}`));
  const handoff2 = new URLSearchParams(cb2.headers.get("location")!.split("#")[1]).get("h")!;
  assertEquals((await call(h, "POST", "/yahoo/finish", "jwt-me", { handoff: handoff2 })).status, 200);
  const conn = store.conns[0];
  assertEquals([conn.platform, conn.external_id], ["yahoo", "GUID1"]);
  const stored = new TextDecoder().decode(conn.secret_ciphertext!);
  assert(!stored.includes("ACCESS-123") && !stored.includes("REFRESH-456"));
  const me = await (await call(h, "GET", "/me", "jwt-me")).json();
  assertEquals(me.connections[0].has_secret, true);
  assertEquals(JSON.stringify(me).includes("secret_ciphertext"), false);
  const pulled = await (await call(h, "POST", "/leagues", "jwt-me", { connection_id: conn.id, league_key: yf.fx.lk })).json();
  assertEquals(pulled.league.my_team_key, yf.fx.lk + ".t.2");
  assert(yf.seen.every((s) => s.auth === "Bearer ACCESS-123"));
  assert(logs.every((l) => !/ACCESS-123|REFRESH-456|CODE-1|csecret/.test(l) && !l.includes(state) && !l.includes(handoff2)));
});

Deno.test("expired Yahoo tokens refresh and are re-sealed", async () => {
  let refreshed = 0;
  const yf = yahooFetch();
  const f = async (u: string | URL, init?: RequestInit) => {
    if (String(u).includes("get_token")) {
      refreshed++;
      assert(String(init?.body).includes("grant_type=refresh_token"));
      return jsonRes({ access_token: "NEW", expires_in: 3600 });
    }
    return yf.f(u, init);
  };
  const { deps, store } = makeDeps({ fetch: f });
  const key = await importTokenKey(KEY_B64);
  const uid = "11111111-1111-4111-8111-111111111111";
  const s = await seal(key, { access_token: "OLD", refresh_token: "R", expires_at: Date.parse("2026-11-27T11:00:00Z"), guid: "G" }, `${uid}:yahoo`);
  const conn = await store.upsertConnection({ user_id: uid, platform: "yahoo", external_id: "G", display_name: "Yahoo", secret_ciphertext: s.ciphertext, secret_iv: s.iv, token_expires_at: null });
  const h = makeApp(deps);
  assertEquals((await call(h, "POST", "/leagues", "jwt-me", { connection_id: conn.id, league_key: yf.fx.lk })).status, 200);
  assertEquals(refreshed, 1);
  const t = await unseal<{ access_token: string; refresh_token: string }>(key, { ciphertext: conn.secret_ciphertext!, iv: conn.secret_iv! }, `${uid}:yahoo`);
  assertEquals([t.access_token, t.refresh_token], ["NEW", "R"]);
  assert(yf.seen.every((x) => x.auth === "Bearer NEW"));
});

Deno.test("confirmed settings are checked", () => {
  assertEquals(validSettings({ scoring: "ppr", superflex: false, teams: 12 }), { scoring: "ppr", superflex: false, teams: 12 });
  for (const bad of [null, { scoring: "x", superflex: false }, { scoring: "ppr", superflex: "no" }, { scoring: "ppr", superflex: false, roster: { QB: -1 } }]) {
    let threw = false;
    try { validSettings(bad); } catch { threw = true; }
    assert(threw, JSON.stringify(bad));
  }
});

Deno.test("ESPN: a private league is refused before anything is stored", async () => {
  const { deps, store } = makeDeps({ fetch: async () => jsonRes({}, 401) });
  const h = makeApp(deps);
  const r = await call(h, "POST", "/espn/connect", "jwt-me", { league_id: "https://fantasy.espn.com/football/league?leagueId=123456&seasonId=2026" });
  assertEquals(r.status, 403);
  assertEquals((await r.json()).error.code, "espn_private");
  assertEquals(store.conns.length, 0);
});

Deno.test("ESPN private league: session keys are checked, sent as cookies, sealed at rest, reused on pull", async () => {
  const s = await fixture("tests/fixtures/espn/settings.json");
  const t = await fixture("tests/fixtures/espn/teams.json");
  const lg = { ...s, ...t, settings: s.settings };
  const S2 = "AEB" + "x".repeat(120);
  const SWID = "{1A2B3C4D-1111-2222-3333-444455556666}";
  const cookies: (string | null)[] = [];
  const f = async (_u: string | URL, init?: RequestInit) => {
    const c = new Headers(init?.headers).get("cookie");
    cookies.push(c);
    return c === `espn_s2=${S2}; SWID=${SWID}` ? jsonRes(lg) : jsonRes({}, 401);
  };
  const { deps, store, logs } = makeDeps({ fetch: f });
  const h = makeApp(deps);
  const noKeys = await call(h, "POST", "/espn/connect", "jwt-me", { league_id: "123456" });
  assertEquals((await noKeys.json()).error.code, "espn_private");
  assertEquals((await call(h, "POST", "/espn/connect", "jwt-me", { league_id: "123456", espn_s2: S2, swid: "not-a-guid" })).status, 400);
  const wrong = await call(h, "POST", "/espn/connect", "jwt-me", { league_id: "123456", espn_s2: "B" + S2, swid: SWID });
  assertEquals((await wrong.json()).error.code, "espn_session_rejected");
  assertEquals(store.conns.length, 0);
  // SWID without braces is accepted and normalized
  const ok = await (await call(h, "POST", "/espn/connect", "jwt-me", { league_id: "https://fantasy.espn.com/football/league?leagueId=123456", espn_s2: S2, swid: SWID.slice(1, -1).toLowerCase() })).json();
  assertEquals(ok.season, 2026); // always the current season
  const conn = store.conns[0];
  assert(!new TextDecoder().decode(conn.secret_ciphertext!).includes(S2));
  const pulled = await call(h, "POST", "/leagues", "jwt-me", { connection_id: conn.id, league_key: "123456" });
  assertEquals(pulled.status, 200);
  assertEquals(cookies.at(-1), `espn_s2=${S2}; SWID=${SWID}`);
  assert(logs.every((l) => !l.includes(S2) && !l.includes("1A2B3C4D")));
  const me = await (await call(h, "GET", "/me", "jwt-me")).json();
  assert(!JSON.stringify(me).includes(S2));
});

Deno.test("ESPN sign-in (extension): session checked against ESPN, leagues listed, any listed league pulls", async () => {
  const s = await fixture("tests/fixtures/espn/settings.json");
  const t = await fixture("tests/fixtures/espn/teams.json");
  const lg = { ...s, ...t, settings: s.settings };
  const S2 = "AEB" + "y".repeat(120), SWID = "{1A2B3C4D-1111-2222-3333-444455556666}";
  const fan = { preferences: [
    { metaData: { entry: { abbrev: "FFL", seasonId: 2026, entryLocation: "Tiny", entryNickname: "Hands", groups: [{ groupId: 111111, groupName: "Private League", groupSize: 12 }] } } },
    { metaData: { entry: { abbrev: "FFL", seasonId: 2025, groups: [{ groupId: 222222, groupName: "Last year" }] } } },
    { metaData: { entry: { abbrev: "FBA", seasonId: 2026, groups: [{ groupId: 333333, groupName: "Basketball" }] } } },
  ] };
  const urls: string[] = [];
  const f = async (u: string | URL, init?: RequestInit) => {
    urls.push(String(u));
    const ok = new Headers(init?.headers).get("cookie") === `espn_s2=${S2}; SWID=${SWID}`;
    if (!ok) return jsonRes({}, 401);
    return String(u).includes("fan.api.espn.com") ? jsonRes(fan) : jsonRes(lg);
  };
  const { deps, store, logs } = makeDeps({ fetch: f });
  const h = makeApp(deps);
  assertEquals((await (await call(h, "POST", "/espn/session", "jwt-me", { espn_s2: "B" + S2, swid: SWID })).json()).error.code, "espn_session_rejected");
  assertEquals(store.conns.length, 0);
  const r = await (await call(h, "POST", "/espn/session", "jwt-me", { espn_s2: S2, swid: SWID })).json();
  assertEquals(r.leagues, [{ league_key: "111111", name: "Private League", season: 2026, teams: 12, team_name: "Tiny Hands" }]);
  const conn = store.conns[0];
  assertEquals([conn.external_id, conn.display_name], [`swid:${SWID}`, "ESPN account"]);
  assert(!new TextDecoder().decode(conn.secret_ciphertext!).includes(S2));
  assertEquals((await (await call(h, "GET", `/connections/${conn.id}/leagues`, "jwt-me")).json()).leagues.length, 1);
  const pulled = await call(h, "POST", "/leagues", "jwt-me", { connection_id: conn.id, league_key: "111111" });
  assertEquals(pulled.status, 200);
  assert(urls.at(-1)!.includes("/leagues/111111?"));
  assertEquals((await call(h, "POST", "/leagues", "jwt-me", { connection_id: conn.id, league_key: "x; drop" })).status, 400);
  assert(logs.every((l) => !l.includes(S2) && !l.includes("1A2B3C4D")));
});

Deno.test("DDF extension: answers only the staging page, sends ESPN cookies only to DDF, never back to the page", async () => {
  const src = await Deno.readTextFile(new URL("staging/extension/background.js", ROOT));
  const manifest = JSON.parse(await Deno.readTextFile(new URL("staging/extension/manifest.json", ROOT)));
  assertEquals(manifest.permissions, ["cookies"]);
  // Jeremy, 2026-11-28 ("Free GitHub org"): the app's own origin plus the old staging origin while it redirects.
  // Jeremy, 2026-12-02 (JEG-1824): staging now lives at /staging/ on the DDF address, and only that path may connect.
  assertEquals(manifest.externally_connectable.matches.filter((m: string) => m.startsWith("https://")), ["https://ddf.galleryparkholdings.com/staging/*", "https://ddf-app.github.io/*", "https://datadrivenfootball.github.io/*"]);
  let listener: (msg: unknown, sender: { origin: string }, reply: (r: unknown) => void) => unknown = () => {};
  let cookies: Record<string, string> = { espn_s2: "AEB" + "z".repeat(80), SWID: "{1A2B3C4D-1111-2222-3333-444455556666}" };
  const posted: { url: string; auth: string | null; body: string }[] = [];
  const chromeStub = {
    cookies: { get: ({ name }: { name: string }) => Promise.resolve(cookies[name] ? { value: cookies[name] } : null) },
    runtime: { onMessageExternal: { addListener: (fn: typeof listener) => { listener = fn; } }, getManifest: () => manifest },
  };
  const fetchStub = (url: string, init: RequestInit) => {
    posted.push({ url, auth: new Headers(init.headers).get("authorization"), body: String(init.body) });
    return Promise.resolve(jsonRes({ connection: { id: "c1" }, season: 2026, leagues: [{ league_key: "111111" }] }));
  };
  new Function("chrome", "fetch", src)(chromeStub, fetchStub);
  const ask = (msg: unknown, origin: string) => new Promise((res) => { const sync = listener(msg, { origin }, res); if (sync !== true) {/* replied */} });
  assertEquals(await ask({ type: "ping" }, "https://evil.example"), { ok: false, code: "bad_origin" });
  assertEquals(((await ask({ type: "ping" }, "https://datadrivenfootball.github.io")) as { ok: boolean }).ok, true);
  assertEquals(((await ask({ type: "ping" }, "https://ddf-app.github.io")) as { ok: boolean }).ok, true);
  assertEquals(((await ask({ type: "ping" }, "https://ddf.galleryparkholdings.com")) as { ok: boolean }).ok, true);
  const r = await ask({ type: "connect-espn", jwt: "x".repeat(40) }, "https://datadrivenfootball.github.io") as Record<string, unknown>;
  assertEquals(r.ok, true);
  assert(!JSON.stringify(r).includes(cookies.espn_s2)); // the page never gets the cookies
  assertEquals(posted[0].url, "https://iskiybsimubiujwuchsl.supabase.co/functions/v1/ddf-account/espn/session");
  assertEquals(posted[0].auth, "Bearer " + "x".repeat(40));
  assertEquals(JSON.parse(posted[0].body), { espn_s2: cookies.espn_s2, swid: cookies.SWID });
  cookies = {};
  assertEquals(((await ask({ type: "connect-espn", jwt: "x".repeat(40) }, "https://datadrivenfootball.github.io")) as { code: string }).code, "espn_signed_out");
});

Deno.test("Flaim stand-in league: reads like any league, refuses a live refresh, lists under its connection", async () => {
  const snap = JSON.parse(await Deno.readTextFile(new URL("supabase/functions/ddf-account/test/flaim-snapshot.example.json", ROOT)));
  assertEquals([snap.shape, snap.source.kind, snap.platform], ["ddf-connected-league/0", "flaim", "yahoo"]);
  assert(snap.teams.length > 0 && Array.isArray(snap.schedule) && Array.isArray(snap.missing));
  const { deps, store } = makeDeps();
  const uid = "11111111-1111-4111-8111-111111111111";
  const conn = await store.upsertConnection({ user_id: uid, platform: "flaim", external_id: "flaim", display_name: "Flaim", secret_ciphertext: null, secret_iv: null, token_expires_at: null });
  store.lgs.push({ id: "00000000-0000-4000-8000-0000000000aa", user_id: uid, connection_id: conn.id, platform: "yahoo", league_key: snap.league_key, season: snap.season,
    name: snap.name, my_team_key: snap.my_team_key, summary: snap, raw: snap, confirmed_settings: null, confirmed_at: null, pulled_at: snap.pulled_at, source: "flaim" });
  const h = makeApp(deps);
  const lg = await (await call(h, "GET", "/leagues/00000000-0000-4000-8000-0000000000aa", "jwt-me")).json();
  assertEquals([lg.league.source, lg.league.summary.teams[0].name], ["flaim", "Tiny Hands"]);
  const r = await call(h, "POST", "/leagues/00000000-0000-4000-8000-0000000000aa/refresh", "jwt-me");
  assertEquals([r.status, (await r.json()).error.code], [409, "flaim_snapshot"]);
  const list = await (await call(h, "GET", `/connections/${conn.id}/leagues`, "jwt-me")).json();
  assertEquals(list.leagues.map((l: { league_key: string }) => l.league_key), ["470.l.848938"]);
  // confirming settings works the same as for a direct league
  assertEquals((await call(h, "POST", "/leagues/00000000-0000-4000-8000-0000000000aa/confirm", "jwt-me", { settings: snap.settings.ddf })).status, 200);
});

// ---------- JEG-1824: what a launch pull reads ----------
Deno.test("JEG-1824 Sleeper: injury status, free agents and transactions", async () => {
  const { live, fetch } = await sleeperFetch();
  const tx = [
    { type: "waiver", status: "complete", status_updated: Date.parse("2026-11-20T09:00:00Z"), roster_ids: [3], adds: { "9001": 3 }, drops: { "4984": 3 }, settings: { waiver_bid: 12 } },
    { type: "trade", status: "complete", status_updated: Date.parse("2026-11-22T09:00:00Z"), roster_ids: [1, 2], adds: { "a": 1, "b": 2 }, drops: { "b": 1, "a": 2 } },
    { type: "waiver", status: "failed", status_updated: Date.parse("2026-11-21T09:00:00Z"), roster_ids: [4], adds: { "9002": 4 }, drops: null },
  ];
  const f = async (u: string | URL) => {
    const m = /\/transactions\/(\d+)$/.exec(String(u));
    if (m) return jsonRes(m[1] === "10" ? tx : []);
    return fetch(u);
  };
  const pool = {
    "4984": { n: "Josh Allen", p: "QB", t: "BUF", s: "Questionable", r: 5 },
    "9001": { n: "Free Runner", p: "RB", t: "NYJ", s: null, r: 120 },
    "9002": { n: "Hurt Receiver", p: "WR", t: "MIA", s: "Out", r: 80 },
    "9003": { n: "No Team", p: "WR", t: null, s: null, r: 1 },
    "9004": { n: "Lineman", p: "OL", t: "KC", s: null, r: 2 },
    "KC": { n: "Kansas City Chiefs", p: "DEF", t: "KC", s: null, r: 300 },
    "11256": { n: "Rostered Hurt", p: "WR", t: "DET", s: "IR", r: 50 },
  };
  const names = async (ids: string[]) => Object.fromEntries(ids.filter((i) => i in pool).map((i) => [i, pool[i as keyof typeof pool]]));
  const { summary } = await pullSleeper(f, live.league.league_id, "u1", names, new Date("2026-11-27T12:00:00Z"), async () => pool);
  const rostered = new Set(summary.teams.flatMap((t) => t.roster.map((r) => r.player_id)));
  const fa = summary.free_agents!;
  assert(fa.every((p) => !rostered.has(p.player_id)), "a rostered player is never a free agent");
  assertEquals(fa.map((p) => p.player_id), ["4984", "9002", "9001", "KC"].filter((id) => !rostered.has(id))); // by Sleeper rank; no team-less or non-fantasy players
  // injury designation, not null, on a roster and in the pool alike
  const allen = summary.teams.flatMap((t) => t.roster).find((r) => r.player_id === "4984") ?? fa.find((p) => p.player_id === "4984");
  assertEquals(allen?.status, "Questionable");
  assertEquals(summary.teams.flatMap((t) => t.roster).find((r) => r.player_id === "11256")?.status, "IR");
  assertEquals(fa.find((p) => p.player_id === "9002")?.status, "Out");
  // transactions: completed only, newest first, FAAB bid kept
  assertEquals(summary.transactions!.map((t) => t.type), ["trade", "waiver"]);
  assertEquals(summary.transactions![1], { at: "2026-11-20T09:00:00.000Z", type: "waiver", team_keys: ["3"], adds: ["9001"], drops: ["4984"], note: "FAAB bid 12" });
  assert(summary.sources.some((s) => s.startsWith("sleeper:league/transactions/1..")));
  assert(!summary.missing.some((m) => m.path === "free_agents" || m.path === "transactions"));
});

Deno.test("JEG-1824 Sleeper: a player list that does not load is a listed gap, never an empty pool passed off as none", async () => {
  const { live, fetch } = await sleeperFetch();
  const { summary } = await pullSleeper(fetch, live.league.league_id, "u1", async () => ({}), new Date("2026-11-27T12:00:00Z"), async () => ({}));
  assertEquals(summary.free_agents, undefined);
  assert(summary.missing.some((m) => m.path === "free_agents"));
});

Deno.test("JEG-1824 ESPN: free agents, transactions, waiver order type and my team from the sign-in", async () => {
  const s = await fixture("tests/fixtures/espn/settings.json");
  const t = await fixture("tests/fixtures/espn/teams.json");
  const lg = structuredClone({ ...s, ...t, settings: s.settings });
  const owner = String(lg.teams[1].owners?.[0] ?? "{AAAAAAAA-0000-0000-0000-000000000001}");
  lg.teams[1].owners = [owner];
  lg.settings.acquisitionSettings = { ...(lg.settings.acquisitionSettings || {}), isUsingAcquisitionBudget: false, waiverOrderReset: false };
  const faBody = { players: [
    { id: 1, status: "FREEAGENT", player: { id: 1, fullName: "Open Back", defaultPositionId: 2, proTeamId: 20, injuryStatus: "ACTIVE", eligibleSlots: [2, 3, 23, 20, 21], ownership: { percentOwned: 41.5 } } },
    { id: 2, status: "WAIVERS", player: { id: 2, fullName: "Hurt End", defaultPositionId: 4, proTeamId: 12, injuryStatus: "QUESTIONABLE", eligibleSlots: [6, 5, 23] } },
    { id: 3, status: "FREEAGENT", player: { id: 3, fullName: "Retired", defaultPositionId: 3, proTeamId: 0 } },
  ] };
  const txBody = { transactions: [
    { id: "x1", type: "WAIVER", status: "EXECUTED", teamId: 4, processDate: Date.parse("2026-11-25T08:00:00Z"), bidAmount: 7, items: [{ playerId: 1, type: "ADD", fromTeamId: 0, toTeamId: 4 }, { playerId: 9, type: "DROP", fromTeamId: 4, toTeamId: 0 }] },
    { id: "x2", type: "WAIVER", status: "FAILED_INVALIDPLAYERSOURCE", teamId: 5, processDate: Date.parse("2026-11-25T08:00:00Z"), items: [] },
    { id: "x3", type: "TRADE_ACCEPT", status: "EXECUTED", teamId: 2, processDate: Date.parse("2026-11-26T08:00:00Z"), items: [{ playerId: 5, type: "ADD", fromTeamId: 3, toTeamId: 2 }, { playerId: 6, type: "ADD", fromTeamId: 2, toTeamId: 3 }] },
  ] };
  const seen: string[] = [];
  const f = async (u: string | URL, init?: RequestInit) => {
    const url = String(u);
    seen.push(url + " " + (new Headers(init?.headers).get("x-fantasy-filter") ? "filter" : ""));
    if (url.includes("view=kona_player_info")) return jsonRes(faBody);
    if (url.includes("view=mTransactions2")) return jsonRes(url.endsWith("scoringPeriodId=13") ? txBody : { transactions: [] });
    return jsonRes(null, 404);
  };
  const extras = await readEspnExtras(f, "123", 2026, { espn_s2: "x".repeat(80), swid: owner.toUpperCase() }, 13);
  assertEquals(extras.tx_weeks, [10, 11, 12, 13]);
  assert(seen.some((u) => u.includes("kona_player_info") && u.endsWith("filter")));
  const sum = summarizeEspn(lg, String(lg.id), 2026, new Date("2026-11-27T12:00:00Z"), { swid: owner.toLowerCase(), extras });
  assertEquals(sum.my_team_key, String(lg.teams[1].id));
  assertEquals(sum.settings.waiver_type, "rolling");
  assertEquals(sum.free_agents!.map((p) => [p.player_id, p.availability, p.status]), [["1", "free_agent", null], ["2", "waivers", "QUESTIONABLE"]]);
  assertEquals(sum.free_agents![0].eligible_positions, ["RB", "RB/WR", "FLEX"]);
  assertEquals(sum.free_agents![0].percent_owned, 41.5);
  assertEquals(sum.transactions!.map((x) => x.type), ["trade", "waiver"]);
  assertEquals(sum.transactions![0].team_keys.sort(), ["2", "3"]);
  assertEquals(sum.transactions![1], { at: "2026-11-25T08:00:00.000Z", type: "waiver", team_keys: ["4"], adds: ["1"], drops: ["9"], note: "FAAB bid 7" });
  assert(!sum.missing.some((m) => ["free_agents", "transactions", "my_team_key", "settings.waiver_type"].includes(m.path)));
  // without a sign-in, or when the reads fail, the gaps are listed and nothing is guessed
  const bare = summarizeEspn(lg, String(lg.id), 2026, new Date("2026-11-27T12:00:00Z"), { extras: await readEspnExtras(async () => jsonRes(null, 500), "123", 2026, undefined, 13) });
  assertEquals(bare.my_team_key, null);
  assertEquals(bare.free_agents, undefined);
  for (const path of ["free_agents", "transactions", "my_team_key"]) assert(bare.missing.some((m) => m.path === path), path);
  lg.settings.acquisitionSettings.waiverOrderReset = true;
  assertEquals(summarizeEspn(lg, String(lg.id), 2026).settings.waiver_type, "reverse_standings");
});

Deno.test("JEG-1824 sign-up: invited accounts only unless DDF_OPEN_SIGNUP=1; a confirmed email is required either way", async () => {
  const closed = makeApp(makeDeps().deps);
  assertEquals((await call(closed, "GET", "/me", "jwt-other")).status, 403);
  const { deps } = makeDeps({ env: (k) => (k === "DDF_OPEN_SIGNUP" ? "1" : undefined) });
  const open = makeApp(deps);
  assertEquals((await call(open, "GET", "/me", "jwt-other")).status, 200);
  assertEquals((await call(open, "GET", "/me", "jwt-unconfirmed")).status, 403);
});

Deno.test("JEG-1824 limits: an account holds at most MAX_LEAGUES leagues", async () => {
  const { fetch } = await sleeperFetch();
  const { deps, store } = makeDeps({ fetch });
  const h = makeApp(deps);
  const con = await (await call(h, "POST", "/sleeper/connect", "jwt-me", { username: "manager_1" })).json();
  for (let i = 0; i < MAX_LEAGUES; i++) {
    store.lgs.push({ id: crypto.randomUUID(), user_id: "11111111-1111-4111-8111-111111111111", connection_id: con.connection.id, platform: "sleeper", league_key: `x${i}`, season: 2026, name: "x", my_team_key: null, summary: {}, raw: null, pulled_at: "2026-11-01T00:00:00Z" } as never);
  }
  const res = await call(h, "POST", "/leagues", "jwt-me", { connection_id: con.connection.id, league_key: con.leagues[0].league_key });
  assertEquals(res.status, 409);
  assertEquals((await res.json()).error.code, "too_many_leagues");
});
