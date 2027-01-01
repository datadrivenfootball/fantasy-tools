"""Draft tool accounts and saved leagues (JEG-2283).

Three layers:
- app/draft/draft-account.js under Node against a small fake of Supabase Auth and the table:
  every duplicate field, conflicts, signed-out behaviour, expired sessions, malformed rows,
  the sign-in link beside a draft in the fragment, and tokens never leaving the session.
- static checks on the migration and its rollback (always run).
- the migration on a throwaway local Postgres with production's default privileges: two
  people and anon against the grants, policies, limits and version (skipped without Postgres).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests.test_jeg1367_api_invoker_migration import Cluster, _pg_bindir, sql_only

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = (ROOT / "supabase/migrations/draft_leagues_20261229.sql").read_text(encoding="utf-8")
ROLLBACK = (ROOT / "supabase/rollbacks/draft_leagues_20261229.sql").read_text(encoding="utf-8")

PRELUDE = r"""
const C = require('./app/draft/draft-core.js');
const A = require('./app/draft/draft-account.js');
const U1 = '11111111-1111-4111-8111-111111111111', U2 = '22222222-2222-4222-8222-222222222222';
const crypto2 = require('crypto');
const logged = [];
['log', 'info', 'warn', 'error', 'debug'].forEach(k => { console[k] = (...a) => logged.push(a); });

// A state that uses every field normalizeState and normalizeLeague can return.
function fullState() {
  const st = C.newState(C.defaultLeague());
  Object.assign(st.league, { platform: 'espn', leagueId: '998877', name: 'Home league', budget: 150, minBid: 2,
    notes: ['Kicker scoring'], provenance: { budget: 'imported', 'slot.QB': 'edited' }, scoringLabel: 'Custom', teamsAs: 'tm' });
  st.league.teams = [{ name: 'Me', budget: 140 }, { name: 'B', manager: 'Bo', budget: 150 }, { name: 'C', budget: 160 }];
  st.league.slots.SUPERFLEX = 1;
  st.league.scoring.rec = 0.75; st.league.scoring[C.TE_PREMIUM_KEY] = 0.5;
  return C.normalizeState(Object.assign(st, { me: 2, picks: [['p1', 0, 30], ['p2', 1, 12, true]], overrides: { p3: 22.5 },
    ourFactor: 'room', analystRanksPaste: '1. Player One', manualTargets: { p4: 1 }, manualFades: { p5: 1 },
    tend: [{ label: '2025', budget: 200, QB: [20], RB: [60, 40], WR: [50], TE: [15], keep: [['p9', 7]], teams: 10 }],
    snake: { draftType: 'snake', draftOrder: [2, 0, 1], thirdRoundReversal: true } }));
}

function memStore() {
  const m = new Map();
  return { m, getItem: k => m.has(k) ? m.get(k) : null, setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k) };
}

// Auth and the table, enough to exercise the client. Row ownership itself is
// tested on real Postgres below.
function server() {
  const s = { calls: [], rows: [], users: {}, refreshOk: true, n: 0, down: false, override: null, flows: {} };
  // Supabase after Google said yes: a code tied to the challenge in the address.
  s.code = (url, id, email) => { const c = '77777777-7777-4777-8777-' + String(++s.n).padStart(12, '0');
    s.flows[c] = { challenge: new URL(url).searchParams.get('code_challenge'), id, email }; return c; };
  s.issue = (id, email) => { const n = ++s.n; const t = { access_token: 'ACCESSTOKEN' + n, refresh_token: 'REFRESHTOKEN' + n, expires_in: 3600 };
    s.users[t.access_token] = { id, email }; s.users[t.refresh_token] = { id, email }; return t; };
  s.expire = t => { delete s.users[t]; };
  const reply = (status, body) => ({ status, text: async () => body === undefined ? '' : JSON.stringify(body) });
  s.fetch = async (url, init) => {
    const u = new URL(url), body = init.body ? JSON.parse(init.body) : null;
    s.calls.push({ method: init.method, url, headers: init.headers, body });
    if (s.down) throw new Error('network ' + JSON.stringify(init.headers));
    if (s.override) { const r = s.override(u, init, body); if (r) return reply(r[0], r[1]); }
    if (u.pathname === '/auth/v1/otp') return reply(200, {});
    if (u.pathname === '/auth/v1/logout') return reply(204);
    if (u.pathname === '/auth/v1/settings') return reply(200, { external: { google: true, apple: false, email: true } });
    if (u.searchParams.get('grant_type') === 'pkce') {
      const f = s.flows[body.auth_code];
      if (!f) return reply(404, { error_code: 'flow_state_not_found' });
      if (crypto2.createHash('sha256').update(body.code_verifier).digest('base64url') !== f.challenge) return reply(400, { error_code: 'bad_code_verifier' });
      delete s.flows[body.auth_code];
      return reply(200, Object.assign(s.issue(f.id, f.email), { user: { id: f.id, email: f.email }, provider_token: 'PROVIDERSECRET1', provider_refresh_token: 'PROVIDERSECRET2' }));
    }
    if (u.pathname === '/auth/v1/token') {
      const who = s.users[body.refresh_token];
      if (!who || !s.refreshOk) return reply(400, { error_code: 'refresh_token_not_found' });
      s.expire(body.refresh_token);
      return reply(200, s.issue(who.id, who.email));
    }
    const who = s.users[(init.headers.authorization || '').replace('Bearer ', '')];
    if (!who) return reply(401, { code: 'PGRST303', message: 'JWT expired' });
    if (u.pathname === '/auth/v1/user') return reply(200, who);
    const q = u.searchParams, id = (q.get('id') || '').replace('eq.', ''), ver = (q.get('version') || '').replace('eq.', '');
    const mine = s.rows.filter(r => r.user_id === who.id && (!id || r.id === id) && (!ver || String(r.version) === ver));
    const out = r => { const { user_id, ...rest } = r; return JSON.parse(JSON.stringify(rest)); };
    if (init.method === 'GET') return reply(200, mine.map(r => Object.assign(out(r), { draft_type: r.state.snake ? 'snake' : null })));
    if (init.method === 'POST') {
      const r = Object.assign({ id: '00000000-0000-4000-8000-' + String(s.rows.length + 1).padStart(12, '0'), user_id: who.id, version: 1,
        updated_at: '2026-12-29T12:00:00+00:00' }, body);
      s.rows.push(r); return reply(201, [out(r)]);
    }
    if (init.method === 'PATCH') { mine.forEach(r => { Object.assign(r, body); r.version += 1; }); return reply(200, mine.map(out)); }
    if (init.method === 'DELETE') { s.rows = s.rows.filter(r => mine.indexOf(r) < 0); return reply(200, mine.map(out)); }
  };
  return s;
}
function client(s, storage, clock, tabStorage) {
  return A.create({ url: 'https://db.test', key: 'sb_publishable_x', fetch: s.fetch, storage, tabStorage, now: () => clock.t, locks: null });
}
function hashOf(t) { return '#access_token=' + t.access_token + '&expires_in=3600&refresh_token=' + t.refresh_token + '&token_type=bearer&type=magiclink'; }
async function signedIn(s, email = 'me@example.com', id = U1) {
  const storage = memStore(), clock = { t: 1e12 }, acct = client(s, storage, clock);
  await acct.requestLink(email);
  acct.takeRedirect(hashOf(s.issue(id, email)));
  const r = await acct.finishSignIn();
  if (!r.ok) throw new Error('fixture sign-in failed: ' + r.error);
  s.calls.length = 0;
  return { acct, storage, clock };
}
"""


def run(body: str):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    js = PRELUDE + "(async () => {" + body + "})().then(v => process.stdout.write(JSON.stringify(v)));"
    proc = subprocess.run([node, "-e", js], capture_output=True, text=True, cwd=ROOT, timeout=60)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


class DuplicateTest(unittest.TestCase):
    def test_every_field_is_listed_as_copy_or_clear(self):
        r = run("""const st = fullState();
            return { state: Object.keys(st), league: Object.keys(st.league), ds: A.DUPLICATE_STATE, dl: A.DUPLICATE_LEAGUE };""")
        self.assertEqual(sorted(r["state"]), sorted(r["ds"]))
        self.assertEqual(sorted(r["league"]), sorted(r["dl"]))
        self.assertLessEqual(set(r["ds"].values()), {"copy", "clear"})
        self.assertLessEqual(set(r["dl"].values()), {"copy", "clear", "rename"})

    def test_the_fixture_covers_every_field_in_the_code(self):
        """A new optional field must show up here even if nobody adds it to fullState()."""
        core = (ROOT / "app/draft/draft-core.js").read_text(encoding="utf-8")
        body = core[core.index("function normalizeState("):core.index("// Fill a team's slots")]
        optional = set(re.findall(r"\bout\.(\w+) = ", body))
        self.assertEqual({"tend", "snake"}, optional)
        league = core[core.index("function normalizeLeague("):core.index("// At most 20 notes")]
        self.assertEqual({"provenance", "teamsAs"}, set(re.findall(r"\bresult\.(\w+) = ", league)))

    def test_each_field_is_copied_or_cleared(self):
        r = run("const st = fullState(); return { from: st, to: A.duplicateState(st, 'Work league'), after: st, again: fullState() };")
        a, b = r["from"], r["to"]
        for k in ("v", "me", "overrides", "pie", "ourFactor", "analystRanksPaste", "manualTargets", "manualFades", "tend", "snake"):
            with self.subTest(field=k):
                self.assertEqual(a[k], b[k])
        for k in ("platform", "teams", "budget", "minBid", "slots", "scoring", "scoringLabel", "notes", "provenance"):
            with self.subTest(league=k):
                self.assertEqual(a["league"][k], b["league"][k])
        self.assertEqual(2, len(a["picks"]))
        self.assertEqual([], b["picks"])
        self.assertIsNone(b["league"]["leagueId"])
        self.assertEqual("Work league", b["league"]["name"])
        self.assertEqual(r["again"], r["after"], "the original is unchanged")

    def test_default_name_and_no_shared_objects(self):
        r = run("""const st = fullState(); st.league.name = 'x'.repeat(60);
            const d = A.duplicateState(st); d.manualTargets.z = 1; d.league.teams[0].name = 'changed';
            return { name: d.league.name, t: st.manualTargets, team: st.league.teams[0].name };""")
        self.assertEqual("x" * 55 + " copy", r["name"])
        self.assertEqual({"p4": 1}, r["t"])
        self.assertEqual("Me", r["team"])

    def test_auction_copy_has_no_snake_or_past_auctions_keys(self):
        r = run("return Object.keys(A.duplicateState(C.newState(C.defaultLeague())));")
        self.assertNotIn("snake", r)
        self.assertNotIn("tend", r)


class SignInTest(unittest.TestCase):
    def test_fragment_split_keeps_the_draft(self):
        r = run("""return {
            plain: A.takeAuthHash('#s=abcDEF_-123+xy&beta=snake'), none: A.takeAuthHash(''),
            mixed: A.takeAuthHash('#s=abcDEF_-123+xy&access_token=ACCESSTOKEN1&refresh_token=REFRESHTOKEN1&expires_in=3600&token_type=bearer&type=magiclink'),
            expired: A.takeAuthHash('#error=access_denied&error_code=otp_expired&error_description=%3Cb%3Ehi'),
            cut: A.takeAuthHash('#access_token=ACCESSTOKEN1&expires_in=3600'),
            bad: A.takeAuthHash('#access_token=%0d%0aX-Evil: 1aaaaaaa&refresh_token=REFRESHTOKEN1&expires_in=3600') };""")
        self.assertEqual({"found": False, "clean": "#s=abcDEF_-123+xy&beta=snake"}, r["plain"])
        self.assertEqual({"found": False, "clean": ""}, r["none"])
        self.assertEqual("#s=abcDEF_-123+xy", r["mixed"]["clean"])
        self.assertTrue(r["mixed"]["tokens"])
        self.assertEqual({"found": True, "clean": "", "error": "link_expired"}, r["expired"])
        self.assertEqual({"found": True, "clean": "", "error": "link_bad"}, r["cut"])
        self.assertEqual({"found": True, "clean": "", "error": "link_bad"}, r["bad"])

    def test_link_request(self):
        r = run("""const s = server(), a = client(s, memStore(), { t: 1 });
            const bad = await a.requestLink('nope'); const n = s.calls.length;
            const ok = await a.requestLink(' Me@Example.com ');
            s.override = () => [429, {}]; const busy = await a.requestLink('me@example.com');
            return { bad: bad.error, n, ok, call: s.calls[0], busy: busy.error };""")
        self.assertEqual(("bad_email", 0, "busy"), (r["bad"], r["n"], r["busy"]))
        self.assertTrue(r["ok"]["ok"])
        self.assertEqual("https://db.test/auth/v1/otp?redirect_to=https%3A%2F%2Fddf.galleryparkholdings.com%2Fdraft%2F", r["call"]["url"])
        self.assertEqual("me@example.com", r["call"]["body"]["email"])
        self.assertNotIn("authorization", r["call"]["headers"])

    def test_requested_link_signs_in_and_returns_extra(self):
        r = run("""const s = server(), st = memStore(), a = client(s, st, { t: 1e12 });
            await a.requestLink('me@example.com', 'snake');
            const taken = a.takeRedirect(hashOf(s.issue(U1, 'me@example.com')));
            const before = a.user(), fin = await a.finishSignIn();
            return { taken, before, fin, user: a.user(), pending: st.getItem(A.PENDING_KEY) };""")
        self.assertEqual({"found": True, "clean": "", "search": "", "back": ""}, r["taken"])
        self.assertIsNone(r["before"])
        self.assertEqual({"ok": True, "email": "me@example.com", "extra": "snake"}, r["fin"])
        self.assertEqual("me@example.com", r["user"]["email"])
        self.assertIsNone(r["pending"])

    def test_link_not_requested_here_needs_a_yes(self):
        r = run("""const out = {};
            for (const [name, asked, wait] of [['none', null, 0], ['other', 'me@example.com', 0], ['old', 'evil@example.com', 3600001]]) {
              const s = server(), clock = { t: 1e12 }, a = client(s, memStore(), clock);
              if (asked) await a.requestLink(asked);
              clock.t += wait;
              a.takeRedirect(hashOf(s.issue(U2, 'evil@example.com')));
              const first = await a.finishSignIn(), user = a.user();
              if (name === 'other') { a.dropSignIn(); out[name] = [first.error, first.email, user, (await a.finishSignIn(true)).error]; }
              else out[name] = [first.error, first.email, user, (await a.finishSignIn(true)).ok];
            }
            return out;""")
        self.assertEqual(["confirm", "evil@example.com", None, True], r["none"])
        self.assertEqual(["confirm", "evil@example.com", None, "signed_out"], r["other"])
        self.assertEqual(["confirm", "evil@example.com", None, True], r["old"])

    def test_network_failure_keeps_the_link_and_a_forged_one_is_dropped(self):
        r = run("""const s = server(), a = client(s, memStore(), { t: 1e12 });
            await a.requestLink('me@example.com');
            a.takeRedirect(hashOf(s.issue(U1, 'me@example.com')));
            s.down = true; const off = await a.finishSignIn(); s.down = false; const ok = await a.finishSignIn();
            await a.signOut();
            a.takeRedirect('#access_token=FORGEDTOKEN&refresh_token=FORGEDTOKEN2&expires_in=3600');
            return [off.error, ok.ok, (await a.finishSignIn(true)).error, a.user()];""")
        self.assertEqual(["offline", True, "link_bad", None], r)


class ProviderTest(unittest.TestCase):
    """Google and Apple (JEG-2393): PKCE, one attempt per tab, used once."""

    def test_providers_come_from_the_settings(self):
        r = run("""const s = server(), a = client(s, memStore(), { t: 1 }), out = [await a.providers()];
            for (const ext of [{ google: true, apple: true }, { google: 'true', apple: 1 }, {}, null, 'x']) {
              s.override = () => [200, { external: ext }]; out.push(await a.providers()); }
            s.override = () => [500, {}]; out.push(await a.providers());
            s.override = null; s.down = true; out.push(await a.providers());
            return { got: out.map(x => x.ok ? x.on : x.error), call: [s.calls[0].method, s.calls[0].url, 'authorization' in s.calls[0].headers] };""")
        self.assertEqual([["google"], ["google", "apple"], [], [], "server", "server", "server", "offline"], r["got"])
        self.assertEqual(["GET", "https://db.test/auth/v1/settings", False], r["call"])

    def test_query_split(self):
        r = run("""return ['', '?beta=snake', '?beta=snake&code=abcd-1234&x=1', '?code=%0d%0aX', '?code=', '?code', '?error=access_denied&sb=',
            '?error=user_cancelled_authorize', '?error=access_denied&error_code=user_banned', '?error_code=otp_expired', '?code=abcd-1234&error=server_error'].map(A.takeAuthQuery);""")
        self.assertEqual([
            {"found": False, "clean": ""}, {"found": False, "clean": "?beta=snake"}, {"found": True, "clean": "?beta=snake&x=1", "code": "abcd-1234"},
            *[{"found": True, "clean": "", "error": "provider_failed"}] * 3,
            *[{"found": True, "clean": "", "cancelled": True, "error": "cancelled"}] * 2,
            {"found": True, "clean": "", "cancelled": False, "error": "provider_failed"}, {"found": True, "clean": "", "cancelled": False, "error": "link_expired"},
            {"found": True, "clean": "", "cancelled": False, "error": "provider_failed"}], r)

    def test_sign_in_with_a_code(self):
        r = run("""const s = server(), st = memStore(), tab = memStore(), a = client(s, st, { t: 1e12 }, tab);
            const go = await a.startProvider('google', { extra: { beta: 'snake' }, back: '#s=abc-_1+xy' });
            const kept = JSON.parse(tab.getItem(A.ATTEMPT_KEY)), calls = s.calls.length, code = s.code(go.url, U1, 'me@example.com');
            const taken = a.takeRedirect('', '?code=' + code), left = tab.getItem(A.ATTEMPT_KEY);
            const fin = await a.finishSignIn(), replay = (a.takeRedirect('', '?code=' + code), await a.finishSignIn(true));
            return { url: go.url, go: Object.keys(go), kept, calls, taken, left, fin, replay: replay.error, user: a.user(), code,
              seen: JSON.stringify([go, taken, fin, [...st.m.values()], s.calls.map(c => c.url)]), logged: logged.length, list: (await a.list()).ok };""")
        q = dict(re.findall(r"[?&](\w+)=([^&]*)", r["url"]))
        self.assertTrue(r["url"].startswith("https://db.test/auth/v1/authorize?"))
        self.assertEqual({"provider": "google", "redirect_to": "https%3A%2F%2Fddf.galleryparkholdings.com%2Fdraft%2F", "code_challenge": q["code_challenge"],
                          "code_challenge_method": "s256", "prompt": "select_account"}, q)
        self.assertRegex(r["kept"]["verifier"], r"^[\w-]{43}$")
        self.assertRegex(q["code_challenge"], r"^[\w-]{43}$")
        self.assertNotEqual(r["kept"]["verifier"], q["code_challenge"])
        self.assertEqual((0, None), (r["calls"], r["left"]))
        self.assertEqual({"found": True, "clean": "", "search": "", "back": "#s=abc-_1+xy"}, r["taken"])
        self.assertEqual({"ok": True, "email": "me@example.com", "extra": {"beta": "snake"}}, r["fin"])
        self.assertEqual(("not_started", "11111111-1111-4111-8111-111111111111", True, 0), (r["replay"], r["user"]["id"], r["list"], r["logged"]))
        for secret in (r["kept"]["verifier"], r["code"], "PROVIDERSECRET"):
            self.assertNotIn(secret, r["seen"])

    def test_stale_foreign_and_cancelled_returns_sign_nobody_in(self):
        r = run("""const out = {}, theirs = 'https://x.test/?code_challenge=' + 'X'.repeat(43);
            for (const name of ['nothing', 'foreign', 'otherTab', 'stale', 'clockBack', 'cancel', 'refused', 'edited', 'signedOut', 'tokens']) {
              const s = server(), clock = { t: 1e12 }, st = memStore(), tab = memStore(), a = client(s, st, clock, tab);
              const go = name === 'nothing' ? { url: theirs } : await a.startProvider('google', { back: '#s=abc' });
              let b = a, hash = '', q = '?code=' + s.code(name === 'foreign' ? theirs : go.url, U2, 'evil@example.com');
              if (name === 'otherTab') b = client(s, st, clock, memStore());
              if (name === 'stale') clock.t += 600001;
              if (name === 'clockBack') clock.t -= 1;
              if (name === 'cancel') { q = '?error=access_denied'; hash = '#error=access_denied&sb='; }
              if (name === 'refused') q = '?error=access_denied&error_code=user_banned';
              if (name === 'edited') tab.setItem(A.ATTEMPT_KEY, '{"verifier":"x","at":' + clock.t + '}');
              if (name === 'signedOut') await a.signOut();
              if (name === 'tokens') { q = ''; hash = hashOf(s.issue(U2, 'evil@example.com')); }
              const t = b.takeRedirect(hash, q), got = await b.finishSignIn();
              out[name] = [got.error, b.user(), t.clean + t.search, s.calls.filter(c => c.url.includes('pkce')).length];
            }
            return out;""")
        want = {"nothing": ("not_started", 0), "foreign": ("provider_failed", 1), "otherTab": ("not_started", 0), "stale": ("not_started", 0),
                "clockBack": ("not_started", 0), "cancel": ("cancelled", 0), "refused": ("provider_failed", 0), "edited": ("not_started", 0),
                "signedOut": ("not_started", 0), "tokens": ("confirm", 0)}
        self.assertEqual({k: [e, None, "", n] for k, (e, n) in want.items()}, r)

    def test_an_outage_keeps_the_code_and_a_bad_answer_does_not(self):
        r = run("""const s = server(), a = client(s, memStore(), { t: 1e12 }, memStore());
            const go = async () => { const g = await a.startProvider('google'); a.takeRedirect('', '?code=' + s.code(g.url, U1, 'me@example.com')); };
            await go(); s.down = true; const off = await a.finishSignIn(); s.down = false; const ok = await a.finishSignIn();
            await a.signOut(); const bad = [];
            for (const body of [{}, { access_token: 'ACCESSTOKEN9', refresh_token: 'REFRESHTOKEN9', expires_in: 3600 },
                { access_token: 'ACCESSTOKEN9', refresh_token: 'REFRESHTOKEN9', expires_in: 3600, user: { id: U1, email: '' } }]) {
              await go(); s.override = () => [200, body]; bad.push((await a.finishSignIn()).error, (await a.finishSignIn()).error, a.user()); s.override = null; }
            await go(); const p = a.finishSignIn(); a.dropSignIn(); const dropped = (await p).error;
            return [off.error, ok.ok, bad, dropped, a.user()];""")
        self.assertEqual(["offline", True, ["provider_failed", "signed_out", None] * 3, "signed_out", None], r)

    def test_nothing_starts_when_the_tab_cannot_keep_it(self):
        r = run("""const s = server(), no = () => { throw new Error('denied'); }, clock = { t: 1 };
            const mk = o => A.create(Object.assign({ url: 'https://db.test', key: 'k', fetch: s.fetch, storage: memStore(), now: () => clock.t, locks: null }, o));
            const lost = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
            const got = [await mk({ tabStorage: { getItem: no, setItem: no, removeItem: no } }).startProvider('google'), await mk({ tabStorage: null }).startProvider('google'),
              await mk({ tabStorage: lost }).startProvider('google'), await mk({ tabStorage: memStore(), crypto: { getRandomValues: x => x } }).startProvider('google'),
              await mk({ tabStorage: memStore() }).startProvider('github&x=1')];
            const tab = memStore(); await mk({ tabStorage: tab }).startProvider('apple', { back: 'https://evil.test/' });
            return [got.map(x => [x.error, x.url || null]), JSON.parse(tab.getItem(A.ATTEMPT_KEY)).back];""")
        self.assertEqual([[["no_keep", None]] * 4 + [["provider_off", None]], ""], r)


class SessionTest(unittest.TestCase):
    def test_signed_out_makes_no_request_and_does_not_throw(self):
        r = run("""const s = server(), a = client(s, memStore(), { t: 1 }), st = fullState(), id = U1;
            const got = [await a.list(), await a.get(id), await a.add(st), await a.save(id, 1, st), await a.duplicate(id), await a.remove(id, 1)];
            const out = await a.signOut();
            return { e: got.map(x => x.error), calls: s.calls.length, user: a.user(), out };""")
        self.assertEqual(["signed_out"] * 6, r["e"])
        self.assertEqual((0, None, {"ok": True}), (r["calls"], r["user"], r["out"]))

    def test_signed_out_link_codec_is_unchanged(self):
        r = run("""const st = fullState(); const back = await C.decodeLink('#s=' + await C.encodeState(st));
            return [JSON.stringify(back) === JSON.stringify(st)];""")
        self.assertEqual([True], r)

    def test_refresh_before_expiry_once_for_parallel_calls(self):
        r = run("""const s = server(), { acct, clock } = await signedIn(s);
            clock.t += 3600 * 1000 - 30000;
            const got = await Promise.all([acct.list(), acct.list(), acct.list()]);
            return { ok: got.map(x => x.ok), refreshes: s.calls.filter(c => c.url.includes('/token')).length };""")
        self.assertEqual({"ok": [True] * 3, "refreshes": 1}, r)

    def test_server_says_expired_refresh_and_retry_once(self):
        r = run("""const s = server(), { acct } = await signedIn(s);
            s.expire('ACCESSTOKEN1');
            const ok = await acct.list();
            s.override = u => u.pathname.startsWith('/rest') ? [401, {}] : null;
            const dead = await acct.list();
            return { ok: ok.ok, dead: dead.error, user: acct.user() };""")
        self.assertEqual({"ok": True, "dead": "expired", "user": None}, r)

    def test_dead_refresh_token_signs_out_but_an_outage_does_not(self):
        r = run("""const s = server(), { acct, clock } = await signedIn(s), st = fullState();
            clock.t += 3600 * 1000;
            s.override = u => u.pathname === '/auth/v1/token' ? [503, {}] : null;
            const outage = await acct.add(st), still = !!acct.user();
            s.override = null; s.refreshOk = false;
            const dead = await acct.add(st);
            return [outage.error, still, dead.error, acct.user(), (await acct.add(st)).error, s.rows.length];""")
        self.assertEqual(["server", True, "expired", None, "signed_out", 0], r)

    def test_sign_out_during_a_refresh_stays_signed_out(self):
        r = run("""const s = server(), { acct, clock } = await signedIn(s);
            clock.t += 3600 * 1000;
            const p = acct.list(); await acct.signOut();
            return [(await p).error, acct.user()];""")
        self.assertEqual(["signed_out", None], r)

    def test_a_request_never_moves_to_another_account(self):
        r = run("""const out = {}, U9 = '99999999-9999-4999-8999-999999999999';
            // Another tab signs in as someone else while `when` is being answered.
            const start = async (when, act, clockMs = 0) => {
              const s = server(), { acct, storage, clock } = await signedIn(s), made = await acct.add(fullState());
              const other = s.issue(U9, 'other@example.com');
              const swap = () => storage.setItem(A.SESSION_KEY, JSON.stringify({ access: other.access_token, refresh: other.refresh_token,
                expiresAt: clock.t + 3600e3, userId: U9, email: 'other@example.com' }));
              clock.t += clockMs; let done = false;
              const real = s.fetch, hook = async (u, i) => { const x = await real(u, i); if (!done && when(new URL(u), i)) { done = true; swap(); } return x; };
              const a = A.create({ url: 'https://db.test', key: 'k', fetch: hook, storage, now: () => clock.t, locks: null });
              const got = await act(a, made.league, s);
              return [got.error, s.rows.filter(x => x.user_id === U9).length, s.rows.length, a.user().email];
            };
            const token = u => u.pathname === '/auth/v1/token';
            out.add = await start(token, a => a.add(fullState()), 3600e3);
            out.retry = await start(token, (a, l, s) => { s.expire('ACCESSTOKEN1'); return a.add(fullState()); });
            out.duplicate = await start((u, i) => i.method === 'GET', (a, l) => a.duplicate(l.id, 'Copy'));
            return out;""")
        for step, got in r.items():
            with self.subTest(step=step):
                self.assertEqual(["switched", 0, 1, "other@example.com"], got)

    def test_full_storage_does_not_bring_an_old_session_back(self):
        r = run("""const s = server(), { storage, clock } = await signedIn(s);
            let full = true;
            const st = { getItem: storage.getItem, setItem: (k, v) => { if (full) throw new Error('quota'); storage.setItem(k, v); },
              removeItem: k => { if (full) throw new Error('quota'); storage.removeItem(k); } };
            const a = client(s, st, clock);
            clock.t += 3600e3;
            const listed = (await a.list()).ok, again = (await a.list()).ok;
            const refreshes = s.calls.filter(c => c.url.includes('/token')).length;
            await a.signOut(); const out = a.user();
            full = false; // another tab signs in: its session is newer than ours
            storage.setItem(A.SESSION_KEY, JSON.stringify({ access: 'ACCESSTOKEN77', refresh: 'REFRESHTOKEN77', expiresAt: clock.t + 1, userId: U1, email: 'new@example.com' }));
            return [listed, again, refreshes, out, a.user().email];""")
        self.assertEqual([True, True, 1, None, "new@example.com"], r)

    def test_storage_that_refuses_still_works_for_the_page(self):
        r = run("""const s = server(), no = () => { throw new Error('denied'); };
            const a = client(s, { getItem: no, setItem: no, removeItem: no }, { t: 1e12 });
            await a.requestLink('me@example.com'); a.takeRedirect(hashOf(s.issue(U1, 'me@example.com')));
            const fin = await a.finishSignIn(), list = await a.list(); await a.signOut();
            return [fin.ok, list.ok, a.user()];""")
        self.assertEqual([True, True, None], r)

    def test_tokens_stay_out_of_links_results_urls_rows_and_console(self):
        r = run("""const s = server(), { acct, storage } = await signedIn(s), st = fullState();
            Object.assign(st, { access_token: 'ACCESSTOKEN1', session: { refresh: 'REFRESHTOKEN1' } });
            st.league.access_token = 'ACCESSTOKEN1';
            const results = [acct.user(), await acct.add(st)];
            const id = results[1].league.id;
            results.push(await acct.list(), await acct.get(id), await acct.save(id, 1, st), await acct.save(id, 1, fullState()), await acct.duplicate(id));
            const link = await C.decodeLink('#s=' + await C.encodeState(st));
            s.down = true; results.push(await acct.list(), await acct.add(st)); s.down = false;
            const has = x => /ACCESSTOKEN|REFRESHTOKEN/.test(JSON.stringify(x));
            return { results: has(results), link: has(link), acct: has(acct), rows: has(s.rows), urls: has(s.calls.map(c => c.url)),
              bodies: has(s.calls.map(c => c.body)), logged: logged.length, control: has(s.calls.map(c => c.headers)),
              keys: [...storage.m.keys()].filter(k => has(storage.m.get(k))) };""")
        self.assertTrue(r.pop("control"), "the token is in the request header, so the search can find it")
        self.assertEqual(["ddf:draft:session"], r.pop("keys"))
        self.assertEqual(0, r.pop("logged"))
        self.assertEqual({k: False for k in r}, r)


class LeagueTest(unittest.TestCase):
    def test_add_list_get_save_duplicate_remove(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const a = (await acct.add(st)).league, saved = (await acct.save(a.id, 1, st)).league;
            const d = (await acct.duplicate(a.id, 'Second')).league, list = await acct.list();
            const body = s.calls.find(c => c.method === 'PATCH').body;
            const gone = await acct.remove(d.id, d.version);
            return { a, same: JSON.stringify(a.state) === JSON.stringify(st), v: saved.version, d, list, body: Object.keys(body), gone, left: s.rows.length };""")
        self.assertEqual((1, 2, True), (r["a"]["version"], r["v"], r["same"]))
        self.assertEqual("Home league", r["a"]["name"])
        self.assertEqual(("Second", [], 1), (r["d"]["name"], r["d"]["state"]["picks"], r["d"]["version"]))
        self.assertEqual("snake", r["d"]["state"]["snake"]["draftType"])
        self.assertEqual([True, True], [x["snake"] for x in r["list"]["leagues"]])
        self.assertEqual(["name", "state"], r["body"], "only the columns a person may write are sent")
        self.assertEqual(({"ok": True}, 1), (r["gone"], r["left"]))

    def test_stale_save_is_refused_and_reported(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const id = (await acct.add(st)).league.id;
            const laptop = JSON.parse(JSON.stringify(st)); laptop.me = 0;
            const phone = JSON.parse(JSON.stringify(st)); phone.me = 1;
            await acct.save(id, 1, laptop);
            const stale = await acct.save(id, 1, phone), del = await acct.remove(id, 1);
            return { stale, me: s.rows[0].state.me, version: s.rows[0].version, del: del.error };""")
        self.assertEqual(("conflict", 2, 0), (r["stale"]["error"], r["stale"]["current"]["version"], r["stale"]["current"]["state"]["me"]))
        self.assertEqual((0, 2, "conflict"), (r["me"], r["version"], r["del"]))

    def test_own_save_whose_answer_was_lost_is_not_a_conflict(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const id = (await acct.add(st)).league.id; st.me = 1;
            await acct.save(id, 1, st);
            s.rows[0].state = Object.fromEntries(Object.entries(s.rows[0].state).reverse()); // jsonb reorders keys
            const again = await acct.save(id, 1, st);
            return [again.ok, again.league.version];""")
        self.assertEqual([True, 2], r)

    def test_deleted_elsewhere_and_bad_ids(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const id = (await acct.add(st)).league.id; s.rows = []; s.calls.length = 0;
            const gone = await acct.save(id, 1, st), n = s.calls.length;
            const bad = [await acct.get('x&user_id=eq.1'), await acct.save(id + '&version=gt.0', 1, st), await acct.remove(id, '1&id=neq.0')];
            return { gone: gone.error, bad: bad.map(x => x.error), sent: s.calls.length - n };""")
        self.assertEqual({"gone": "gone", "bad": ["gone"] * 3, "sent": 0}, r)

    def test_malformed_rows(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const good = (await acct.add(st)).league, base = s.rows[0];
            const mk = x => Object.assign({}, base, x);
            const bad = [null, 7, mk({ id: 'x' }), mk({ name: null }), mk({ version: '1' }), mk({ version: 0 }), mk({ updated_at: 'soon' }),
              mk({ state: null }), mk({ state: 'x' }), mk({ state: [] }), mk({ state: {} }), mk({ state: { v: 2, league: {}, picks: [] } }),
              mk({ state: { v: 1, league: [], picks: [] } }), mk({ state: { v: 1, league: {}, picks: 'x' } })];
            const parsed = bad.map(A.rowToLeague);
            let reply; s.override = () => reply;
            reply = [200, [mk({}), null, mk({ version: null })]]; const list = await acct.list();
            reply = [200, [mk({ state: { v: 2, league: {}, picks: [] } })]]; const got = await acct.get(good.id);
            const dup = await acct.duplicate(good.id);
            reply = [200, { message: 'not rows' }]; const odd = await acct.list();
            return { parsed, n: list.leagues.length, unreadable: list.unreadable, got: got.error, dup: dup.error, odd: odd.error };""")
        self.assertEqual([None] * 14, r["parsed"])
        self.assertEqual((1, 2), (r["n"], r["unreadable"]))
        self.assertEqual(("unreadable", "unreadable", "server"), (r["got"], r["dup"], r["odd"]))

    def test_server_limits_have_their_own_message(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState(), out = [];
            for (const [status, body] of [[400, { code: 'P0001', message: 'draft_leagues_limit' }], [400, { code: '23514', message: 'x' }],
              [403, { code: '42501' }], [500, null], [429, {}]]) { s.override = () => [status, body]; out.push((await acct.add(st)).error); }
            return out;""")
        self.assertEqual(["limit", "too_big", "refused", "server", "busy"], r)

    def test_text_postgres_refuses_is_cleaned(self):
        r = run(r"""const st = fullState();
            st.analystRanksPaste = 'a\u0000b\uDC00\uDC00c\uD83D d\uD83D\uDE00'; st.league.teams[0].name = 'x'.repeat(39) + '\uD83D\uDE00';
            const out = A.stateForServer(st);
            return [out.analystRanksPaste, out.league.teams[0].name, /\\u0000|\\ud[89a-f]/.test(JSON.stringify(out))];""")
        self.assertEqual(["abc d\U0001F600", "x" * 39, False], r)


class SaverTest(unittest.TestCase):
    def test_quick_changes_never_conflict_with_themselves(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const saver = A.createSaver(acct, (await acct.add(st)).league), jobs = [];
            for (const me of [0, 1, 2, 0, 1]) { st.me = me; jobs.push(saver.push(st)); }
            const got = await Promise.all(jobs);
            return { ok: got.every(x => x.ok), me: s.rows[0].state.me, version: saver.version(), patches: s.calls.filter(c => c.method === 'PATCH').length };""")
        self.assertEqual({"ok": True, "me": 1, "version": 3, "patches": 2}, r)

    def test_conflict_stops_saves_until_the_person_chooses(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const lg = (await acct.add(st)).league, saver = A.createSaver(acct, lg);
            const other = JSON.parse(JSON.stringify(st)); other.me = 1; await acct.save(lg.id, 1, other);
            st.me = 0; const a = saver.push(st), b = saver.push(st), c = [await a, await b, await saver.push(st)].map(x => x.error);
            const kept = s.rows[0].state.me, mine = await saver.keepMine(st), after = await saver.push(st);
            return [c, kept, mine.ok, s.rows[0].state.me, after.ok, saver.stopped()];""")
        self.assertEqual([["conflict"] * 3, 1, True, 0, True, None], r)

    def test_an_outage_does_not_stop_later_saves(self):
        r = run("""const s = server(), { acct } = await signedIn(s), st = fullState();
            const saver = A.createSaver(acct, (await acct.add(st)).league);
            s.down = true; const off = await saver.push(st); s.down = false;
            return [off.error, (await saver.push(st)).ok, saver.version()];""")
        self.assertEqual(["offline", True, 2], r)


# ------------------------------------------------------------------ database
class MigrationTextTest(unittest.TestCase):
    def test_only_draft_objects_and_no_anon_access(self):
        s = sql_only(MIGRATION)
        for name in re.findall(r"public\.(\w+)", s):
            self.assertTrue(name.startswith("draft_leagues"), name)
        self.assertEqual([], re.findall(r"grant[^;]*\banon\b", s))
        self.assertEqual([], re.findall(r"create policy[^;]*\b(?:anon|public)\b(?!\.)[^;]*;", s))
        self.assertEqual(4, len(re.findall(r"create policy", s)))
        self.assertNotRegex(s, r"(?i)security definer|drop table|alter table (?!public\.draft_leagues )")

    def test_rollback_drops_everything_created(self):
        r = sql_only(ROLLBACK)
        self.assertIn("drop table if exists public.draft_leagues;", r)
        self.assertIn("drop function if exists public.draft_leagues_before_write();", r)


# What production has before this migration (read 2026-12-29): the roles, auth.uid(),
# and the default privileges that give anon and authenticated SELECT and MAINTAIN on new tables.
FIXTURE = """
create role anon nologin; create role authenticated nologin; create role service_role nologin bypassrls;
create schema auth; grant usage on schema auth, public to anon, authenticated, service_role;
create table auth.users (id uuid primary key, email text);
create function auth.uid() returns uuid language sql stable as
  $$ select (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')::uuid $$;
alter default privileges in schema public grant select, maintain on tables to anon, authenticated;
alter default privileges in schema public grant all on tables to service_role;
alter default privileges in schema public grant execute on functions to anon, authenticated, service_role;
insert into auth.users values ('11111111-1111-4111-8111-111111111111', 'a@example.com'), ('22222222-2222-4222-8222-222222222222', 'b@example.com');
"""
A_ID, B_ID = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
STATE = """'{"v": 1, "league": {}, "picks": []}'"""
BINDIR = _pg_bindir()


@unittest.skipUnless(BINDIR, "no local Postgres binaries; the text checks still ran")
class PoliciesOnPostgresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pg = Cluster(BINDIR)
        # Homebrew's Postgres stops at startup when no locale is set, as in a non-login shell.
        with mock.patch.dict(os.environ, {"LC_ALL": "en_US.UTF-8"} if sys.platform == "darwin" else {}):
            cls.pg.start()
        cls.addClassCleanup(cls.pg.stop)
        cls.pg.psql(FIXTURE)

    def setUp(self):
        self.pg.psql(ROLLBACK)
        self.pg.psql(MIGRATION)
        self.a = self.ask(A_ID, f"insert into public.draft_leagues (name, state) values ('A1', {STATE}) returning id;")
        self.b = self.ask(B_ID, f"insert into public.draft_leagues (name, state) values ('B1', {STATE}) returning id;")

    def ask(self, who, sql):
        role = "authenticated" if who else "anon"
        claims = json.dumps({"sub": who, "role": role} if who else {"role": role})
        return self.pg.psql(f"set request.jwt.claims = '{claims}';\nset role {role};\n{sql}").strip()

    def refused(self, who, sql, why="permission denied"):
        with self.assertRaisesRegex(AssertionError, why):
            self.ask(who, sql)

    def table(self):
        return self.pg.psql("select id, user_id, name, version, state from public.draft_leagues order by name;")

    def test_owner_can_use_their_own_row(self):
        self.assertEqual(f"{A_ID}|1", self.pg.psql(f"select user_id, version from public.draft_leagues where id = '{self.a}';").strip())
        self.assertEqual("A1", self.ask(A_ID, "select name from public.draft_leagues;"))
        self.assertEqual("2", self.ask(A_ID, f"update public.draft_leagues set name = 'A2', state = {STATE} where id = '{self.a}' and version = 1 returning version;"))
        self.assertEqual("", self.ask(A_ID, f"update public.draft_leagues set name = 'A3' where id = '{self.a}' and version = 1 returning version;"),
                         "a stale save changes no row")
        self.assertEqual("A2|2", self.ask(A_ID, "select name, version from public.draft_leagues;"))
        self.assertEqual(self.a, self.ask(A_ID, f"delete from public.draft_leagues where id = '{self.a}' returning id;"))

    def test_neither_person_can_reach_the_other(self):
        before = self.table()
        for me, theirs in ((A_ID, self.b), (B_ID, self.a)):
            with self.subTest(me=me):
                self.assertEqual("0", self.ask(me, f"select count(*) from public.draft_leagues where id = '{theirs}';"))
                self.assertEqual("1", self.ask(me, "select count(*) from public.draft_leagues;"))
                self.assertEqual("", self.ask(me, f"update public.draft_leagues set name = 'taken' where id = '{theirs}' returning id;"))
                self.assertEqual("", self.ask(me, f"delete from public.draft_leagues where id = '{theirs}' returning id;"))
        self.assertEqual(before, self.table())

    def test_owner_id_version_and_times_cannot_be_written(self):
        before = self.table()
        for col, val in (("user_id", f"'{B_ID}'"), ("id", f"'{B_ID}'"), ("version", "9"), ("created_at", "now()"), ("updated_at", "now()")):
            with self.subTest(column=col):
                self.refused(A_ID, f"update public.draft_leagues set {col} = {val} where id = '{self.a}';")
                self.refused(A_ID, f"insert into public.draft_leagues (name, state, {col}) values ('x', {STATE}, {val});")
        self.refused(A_ID, "truncate public.draft_leagues;")
        self.refused(A_ID, "select public.draft_leagues_before_write();")
        self.assertEqual(before, self.table())

    def test_policies_hold_without_the_column_grants(self):
        """Each layer on its own: with every column writable, a row still cannot be given away or planted."""
        self.pg.psql("grant insert, update on public.draft_leagues to authenticated;")
        self.refused(A_ID, f"insert into public.draft_leagues (name, state, user_id) values ('x', {STATE}, '{B_ID}');", "row-level security")
        self.ask(A_ID, f"update public.draft_leagues set user_id = '{B_ID}', version = 40 where id = '{self.a}';")
        self.assertEqual(f"{A_ID}|2", self.pg.psql(f"select user_id, version from public.draft_leagues where id = '{self.a}';").strip())
        self.pg.psql("alter table public.draft_leagues disable trigger draft_leagues_before_write;")
        self.refused(A_ID, f"update public.draft_leagues set user_id = '{B_ID}' where id = '{self.a}';", "row-level security")

    def test_anon_can_do_nothing(self):
        for sql in ("select count(*) from public.draft_leagues;", f"insert into public.draft_leagues (name, state) values ('x', {STATE});",
                    "update public.draft_leagues set name = 'x';", "delete from public.draft_leagues;", "truncate public.draft_leagues;",
                    "select public.draft_leagues_before_write();"):
            with self.subTest(sql=sql):
                self.refused(None, sql)
        privs = self.pg.psql("select string_agg(p, ',') from unnest(array['select','insert','update','delete','truncate','references','trigger','maintain']) p "
                             "where has_table_privilege('anon', 'public.draft_leagues', p) or (p in ('select','insert','update','references') "
                             "and has_any_column_privilege('anon', 'public.draft_leagues', p));").strip()
        self.assertEqual("", privs)

    def test_signed_in_without_an_id_gets_nothing(self):
        out = self.pg.psql("set request.jwt.claims = '{}'; set role authenticated; select count(*) from public.draft_leagues;").strip()
        self.assertEqual("0", out)
        with self.assertRaises(AssertionError):
            self.pg.psql(f"set request.jwt.claims = '{{}}'; set role authenticated; insert into public.draft_leagues (name, state) values ('x', {STATE});")

    def test_postgres_refuses_the_text_the_client_cleans(self):
        for bad in ("\\u0000", "\\ud83d"):
            self.refused(A_ID, f"insert into public.draft_leagues (name, state) values ('x', '{{\"x\": \"{bad}\"}}');", "unsupported Unicode|invalid input syntax")

    def test_size_shape_and_count_limits(self):
        for state in ("jsonb_build_object('x', repeat('a', 262144))", "'[]'::jsonb", "'\"x\"'::jsonb"):
            self.refused(A_ID, f"insert into public.draft_leagues (name, state) values ('x', {state});", "check constraint")
        self.refused(A_ID, f"update public.draft_leagues set state = jsonb_build_object('x', repeat('a', 262144)) where id = '{self.a}';", "check constraint")
        for name in ("''", "repeat('n', 81)"):
            self.refused(A_ID, f"insert into public.draft_leagues (name, state) values ({name}, {STATE});", "check constraint")
        many = "insert into public.draft_leagues (name, state) select 'n' || g, {s} from generate_series(1, {n}) g;"
        self.refused(A_ID, many.format(s=STATE + "::jsonb", n=50), "draft_leagues_limit")
        self.ask(A_ID, many.format(s=STATE + "::jsonb", n=49))
        self.refused(A_ID, f"insert into public.draft_leagues (name, state) values ('x', {STATE});", "draft_leagues_limit")
        self.ask(B_ID, f"insert into public.draft_leagues (name, state) values ('B2', {STATE});")
        self.assertEqual("50", self.ask(A_ID, "select count(*) from public.draft_leagues;"))

    def test_simultaneous_inserts_cannot_pass_the_limit(self):
        self.ask(A_ID, f"insert into public.draft_leagues (name, state) select 'n' || g, {STATE}::jsonb from generate_series(1, 48) g;")
        sql = (f"set request.jwt.claims = '{{\"sub\": \"{A_ID}\"}}'; set role authenticated; begin; "
               f"insert into public.draft_leagues (name, state) values ('race', {STATE}); select pg_sleep(0.5); commit;")
        args = [f"{BINDIR}/psql", "-h", self.pg.dir, "-p", "54367", "-U", "postgres", "-d", "postgres", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-c", sql]
        procs = [subprocess.Popen(self.pg.prefix + args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) for _ in range(4)]
        errors = [p.communicate(timeout=30)[1] for p in procs]
        self.assertEqual(3, sum("draft_leagues_limit" in e for e in errors), errors)
        self.assertEqual("50", self.ask(A_ID, "select count(*) from public.draft_leagues;"))

    def test_deleting_the_person_deletes_their_leagues(self):
        out = self.pg.psql(f"begin; delete from auth.users where id = '{A_ID}'; select name from public.draft_leagues; rollback;").strip()
        self.assertEqual("B1", out)

    def test_applies_twice_and_rolls_back_clean(self):
        before = self.table()
        self.pg.psql(MIGRATION)
        self.assertEqual(before, self.table())
        self.pg.psql(ROLLBACK)
        self.pg.psql(ROLLBACK)
        left = self.pg.psql("select count(*) from pg_class where relname like 'draft_leagues%' union all select count(*) from pg_proc where proname like 'draft_leagues%';")
        self.assertEqual(["0", "0"], left.split())

    def test_a_weaker_migration_is_caught(self):
        """The two-person test must fail when the row rule is missing."""
        weak = MIGRATION.replace("for select to authenticated using (user_id = (select auth.uid()))", "for select to authenticated using (true)")
        self.assertNotEqual(MIGRATION, weak)
        self.pg.psql(ROLLBACK)
        self.pg.psql(weak)
        self.ask(B_ID, f"insert into public.draft_leagues (name, state) values ('B1', {STATE});")
        self.assertEqual("1", self.ask(A_ID, "select count(*) from public.draft_leagues;"))


if __name__ == "__main__":
    unittest.main()
