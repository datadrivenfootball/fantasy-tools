"""Your leagues on the draft page (JEG-2283, Google and Apple JEG-2393): app/draft/index.html in headless Chromium.

The account server is a fake behind Playwright routes: it keeps rows by owner, raises the version on every update and
matches on it, like the table does (tests/test_draft_account.py checks the real policies on Postgres). Nothing here
reaches Supabase, and every address is at example.com.

1. Signed out: the page of before. No request, nothing new in storage, the same link and saved draft.
2. The sign-in link: tokens leave the address, #s= stays, another browser asks first, failures are said plainly.
   Google and Apple: shown only when the project has them on, the code works in the tab that asked and once, the draft
   comes back, cancelling and other people's returns change nothing.
3. A draft made before signing in is offered, never dropped.
4. Leagues: new, open, duplicate, delete with Enter, undo.
5. Nothing is overwritten: two devices, two tabs, a link, another account, signed out, offline, expired, deleted elsewhere,
   a slow answer that arrives after the page moved on.
6. Layout with long names at 320 to 1920 px, escaping, keyboard and focus, no auction words in a snake draft.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
import unittest
import uuid
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from tests import test_draft_snake_board_render as board
from tests.draft_app_fixture import bundle
from tests.test_draft_app_render import PAGE, preview_script
from tests.test_draft_teams_paste import AUCTION_WORDS, WIDE

ROOT = Path(__file__).resolve().parents[1]
KEYS = [p["key"] for p in bundle()["players"] if p["pos"] == "RB"]
ME, OTHER = "me@example.com", "other@example.com"
TOKEN = re.compile(r"(ACCESS|REFRESH)TOKEN\d+")
LONG = "W" * 58
WIDTHS = (320, 390, 1366, 1920)


class Server:
    """Auth and the table, shared by every browser of a test."""

    def __init__(self):
        self.users, self.rows, self.calls, self.tokens, self.n = {}, [], [], {}, 0
        self.down = False       # no answer at all
        self.fail = {}          # (method, path end) -> (status, body), until removed
        self.injury = []       # the public injury history (JEG-2342): on every page, never an account call
        self.on = {"google": True, "email": True, "apple": False}  # /auth/v1/settings, which is public
        self.challenges = {}    # code -> (S256 challenge, email)
        self.back = None        # challenge -> the address Google's page goes to next; None: it stays there
        self.held = None        # a list: answers to a save or an add wait there until released

    def user(self, email):
        return self.users.setdefault(email, str(uuid.uuid5(uuid.NAMESPACE_DNS, email)))

    def issue(self, email):
        self.n += 1
        t = {"access_token": f"ACCESSTOKEN{self.n}", "refresh_token": f"REFRESHTOKEN{self.n}", "expires_in": 3600}
        self.tokens[t["access_token"]] = self.tokens[t["refresh_token"]] = email
        return t

    def hash(self, email):
        t = self.issue(email)
        return f"#access_token={t['access_token']}&expires_in=3600&refresh_token={t['refresh_token']}&token_type=bearer&type=magiclink"

    def code(self, challenge, email):
        """What Supabase sends back after Google: a code tied to the challenge it was asked with."""
        self.n += 1
        code = str(uuid.UUID(int=9000 + self.n))
        self.challenges[code] = (challenge, email)
        return code

    def exchange(self, body):
        challenge, email = self.challenges.get(body["auth_code"], (None, None))
        if not email:
            return 404, {"code": 404, "error_code": "flow_state_not_found"}
        sent = base64.urlsafe_b64encode(hashlib.sha256(body["code_verifier"].encode()).digest()).decode().rstrip("=")
        if sent != challenge:
            return 400, {"code": 400, "error_code": "bad_code_verifier"}
        del self.challenges[body["auth_code"]]
        return 200, {**self.issue(email), "user": {"id": self.user(email), "email": email}, "provider_token": "PROVIDERSECRET1", "provider_refresh_token": "PROVIDERSECRET2"}

    def expire(self):
        self.tokens = {}

    def add(self, email, name, picks=(), **extra):
        teams = [{"name": f"Team {i + 1}", "budget": 200} for i in range(12)]
        state = {"v": 1, "me": 0, "picks": [list(p) for p in picks], "overrides": {}, "pie": "per_team", "ourFactor": "personal", "analystRanksPaste": "",
                 "manualTargets": {}, "manualFades": {}, "league": {"name": name, "budget": 200, "minBid": 1, "teams": teams}, **extra}
        return self.insert(self.user(email), {"name": name, "state": state})

    def insert(self, owner, body):
        self.n += 1
        row = {"id": str(uuid.UUID(int=self.n)), "user_id": owner, "version": 1, "updated_at": "2026-12-30T15:04:%02d+00:00" % (self.n % 60), **body}
        self.rows.append(row)
        return row

    def row(self, name):
        return next(r for r in self.rows if r["name"] == name)

    def touch(self, row, **state):
        """Another device's save."""
        row["state"] = {**copy.deepcopy(row["state"]), **state}
        row["version"] += 1

    def answer(self, method, url, headers, body):
        u, q = urlparse(url), {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        for (m, end), got in self.fail.items():
            if m == method and u.path.endswith(end):
                return got
        if u.path == "/auth/v1/otp":
            return 200, {}
        if u.path == "/auth/v1/logout":
            return 204, None
        if u.path == "/auth/v1/settings":
            return 200, {"external": self.on, "disable_signup": False}
        if u.path == "/auth/v1/token" and q["grant_type"] == "pkce":
            return self.exchange(body)
        if u.path == "/auth/v1/token":
            email = self.tokens.pop(body["refresh_token"], None)
            return (200, self.issue(email)) if email else (400, {"error_code": "refresh_token_not_found"})
        email = self.tokens.get((headers.get("authorization") or "").replace("Bearer ", ""))
        if not email:
            return 401, {"message": "JWT expired"}
        owner = self.user(email)
        if u.path == "/auth/v1/user":
            return 200, {"id": owner, "email": email}
        rid, ver = (q.get(k, "").replace("eq.", "") for k in ("id", "version"))
        hits = [r for r in self.rows if r["user_id"] == owner and rid in ("", r["id"]) and ver in ("", str(r["version"]))]
        show = lambda r: {k: v for k, v in r.items() if k != "user_id"}
        if method == "GET":
            return 200, [{**show(r), "draft_type": "snake" if r["state"].get("snake") else None} for r in hits]
        if method == "POST":
            return 201, [show(self.insert(owner, body))]
        if method == "PATCH":
            for r in hits:
                r.update(copy.deepcopy(body))
                r["version"] += 1
            return 200, [show(r) for r in hits]
        self.rows = [r for r in self.rows if r not in hits]
        return 200, [{"id": r["id"]} for r in hits]

    def handle(self, route):
        rq = route.request
        body = json.loads(rq.post_data) if rq.post_data else None
        if urlparse(rq.url).path.endswith("/draft_injury_status"):
            self.injury.append({"method": rq.method, "authorization": rq.headers.get("authorization") or ""})
            return route.abort() if self.down else route.fulfill(status=200, headers={"access-control-allow-origin": "*"}, content_type="application/json", body="[]")
        self.calls.append({"method": rq.method, "url": rq.url, "body": body})
        if self.down:
            return route.abort()
        if urlparse(rq.url).path == "/auth/v1/authorize":  # the page itself goes there
            to = self.back and self.back(parse_qs(urlparse(rq.url).query)["code_challenge"][0])
            return route.fulfill(status=200, content_type="text/html", body=f"<title>Google</title><script>{'location.replace(' + json.dumps(to) + ')' if to else ''}</script>")
        status, out = self.answer(rq.method, rq.url, rq.headers, body)
        send = lambda: route.fulfill(status=status, headers={"access-control-allow-origin": "*"}, content_type="application/json", body="" if out is None else json.dumps(out))
        if self.held is not None and rq.method in ("PATCH", "POST") and "draft_leagues" in rq.url:
            return self.held.append(send)
        return send()


def state(name="Local draft", picks=(), **extra):
    return Server().add(ME, name, picks, **extra)["state"]


def sale(i, team=1, price=5):
    return [KEYS[i], team, price]


class Leagues(board.SnakeBoardPage):
    """Browser set-up is SnakeBoardPage's; its own tests are not repeated (load_tests below)."""

    def setUp(self):
        self.server = Server()

    def device(self, width=1366):
        """A browser of its own: storage is shared by its tabs only."""
        ctx = self.browser.new_context(viewport={"width": width, "height": 900}, timezone_id="America/Chicago", locale="en-US")
        self.addCleanup(ctx.close)
        ctx.route("https://*.supabase.co/**", self.server.handle)
        ctx.add_init_script(preview_script())
        return ctx

    def tab(self, ctx, fragment="", query="", stored=None):
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.errors, page.logs = [], []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("console", lambda m: page.logs.append(m.text))
        self.addCleanup(lambda: self.assertEqual(page.errors, []))
        if stored:
            page.goto(self.base.rstrip("/") + "/tests/draft_app_fixture.py")
            page.evaluate("t => localStorage.setItem('ddf:draft', t)", self.token(stored))
        page.goto(self.base.rstrip("/") + "/" + PAGE + query + fragment)
        page.wait_for_function(board.READY)
        return page

    def token(self, st):
        """The link token of a state, made by the page's own codec."""
        page = self.device().new_page()
        page.goto(self.base.rstrip("/") + "/" + PAGE)
        page.wait_for_function(board.READY)
        return page.evaluate("s => DraftCore.encodeState(s)", st)

    def signed_in(self, ctx=None, email=ME, stored=None, fragment="", open_=None):
        ctx = ctx or self.device()
        page = self.tab(ctx, self.server.hash(email) + fragment, stored=stored)
        page.click("[data-league=confirm-yes]")
        page.wait_for_selector("[data-league=sign-out]")
        self.idle(page)
        if open_:
            self.open_league(page, open_)
        return page

    def open_sign_in(self, page):
        page.click("nav [data-view=setup]")
        page.wait_for_selector("#lg-sign-in, #lg-email")
        if page.locator("#lg-sign-in").count():
            page.click("#lg-sign-in")
        page.wait_for_selector("#lg-email")

    def with_google(self, page, query=None, email=ME):
        """Google's page opens in this tab and comes straight back. query: what comes back instead of a code."""
        here = self.base.rstrip("/") + "/" + PAGE
        self.server.back = lambda ch: here + "?" + (query or "code=" + self.server.code(ch, email))
        self.open_sign_in(page)
        page.click("#lg-google")
        page.wait_for_url(lambda u: "supabase" not in u and "code=" not in u and "error" not in u)
        page.wait_for_function(board.READY)

    def exchanges(self):
        return [c for c in self.server.calls if "grant_type=pkce" in c["url"]]

    def idle(self, page):
        page.wait_for_function("() => !document.querySelector('#leagues-card [aria-disabled]') && !/Saving|Checking|Loading your leagues/.test(document.querySelector('#leagues-card').innerText)")

    def open_league(self, page, name):
        page.click(f"#leagues-card [data-league=open]:text-is('{name}')")
        page.wait_for_selector(f"#leagues-card [aria-pressed=true]:text-is('{name}')")
        self.idle(page)

    def card(self, page):
        return page.inner_text("#leagues-card")

    def sell(self, page, i, team=1, price=5):
        """A sale as the page makes it, from any screen."""
        page.evaluate("([k, t, p]) => { DraftApp.app.sel = null; DraftApp.select(k); DraftApp.setBid(String(p)); DraftApp.sell(t); }", [KEYS[i], team, price])
        page.evaluate("DraftApp.app.latestSave()")

    def name(self, page):
        return page.evaluate("DraftApp.app.state.league.name")

    def drafts_here(self, page):
        """Every draft in this browser that a person can still get at: {name: picks}."""
        return page.evaluate("""async () => { const out = []; for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i);
          if (!k.startsWith('ddf:draft:unsaved:')) continue; const s = await DraftCore.decodeLink('#s=' + JSON.parse(localStorage[k]).token); out.push([s.league.name, s.picks.map(p => p[0])]); }
          return out; }""")

    def writes(self):
        return [c for c in self.server.calls if c["method"] in ("POST", "PATCH", "DELETE") and "draft_leagues" in c["url"]]

    def bar(self, page):
        """The line under the header; Setup hides it, as the card says the same."""
        return page.text_content("#lg-bar-state") if page.get_attribute("#league-bar", "hidden") is None else ""

    # -------------------------------------------------------------------- 1
    def test_signed_out_is_the_page_of_before(self):
        page = self.tab(self.device())
        for view in ("board", "values", "sold", "rosters", "roster", "setup"):
            page.click(f"nav [data-view={view}]")
        self.sell(page, 0)
        page.evaluate("dispatchEvent(new Event('online')); document.dispatchEvent(new Event('visibilitychange'))")
        token = page.evaluate("DraftApp.app.latestSave()")
        page.wait_for_timeout(200)
        self.assertEqual(self.server.calls, [])
        self.assertEqual(page.evaluate("[Object.keys(localStorage).sort(), Object.keys(sessionStorage), localStorage['ddf:draft'], location.hash]"),
                         [["ddf:draft", "ddf:draft:gameplan"], [], token, "#s=" + token])  # the Game plan's first plan, for a reload
        self.assertFalse(page.is_visible("#league-bar"))
        self.assertIn("Sign in to keep several leagues. Duplicate copies the settings and preferences to a new one.", self.card(page))
        self.assertIn("Nothing is stored on a server.", page.inner_text("#app"))
        page.reload()
        page.wait_for_function(board.READY)
        self.assertEqual(self.picks(page), [sale(0)])
        # A link still opens over it at once.
        page.evaluate("t => { location.hash = '#s=' + t }", self.token(state("Linked", [sale(3)])))
        page.wait_for_function("DraftApp.app.state.league.name === 'Linked'")
        self.assertEqual(self.server.calls, [])

    def test_the_injury_history_never_carries_the_sign_in(self):
        """Read with the public key, signed in or not, and only ever read."""
        page = self.signed_in(stored=state("Home", [sale(0)]))
        self.server.injury.clear()
        page.reload()
        page.wait_for_function(board.READY)
        page.click("nav [data-view=setup]")
        page.wait_for_selector("[data-league=sign-out]")
        self.idle(page)
        self.assertEqual([c["method"] for c in self.server.injury], ["GET"])
        self.assertNotIn("TOKEN", self.server.injury[0]["authorization"])

    def test_load_does_not_wait_for_the_account(self):
        page = self.signed_in(stored=state("Home", [sale(0)]))
        page.click("[data-league=save]")
        self.idle(page)
        waiting = []
        page.context.unroute("https://*.supabase.co/**")
        page.context.route("https://*.supabase.co/**", lambda route: waiting.append(route))  # never answers
        page.reload()
        page.wait_for_function(board.READY)
        self.assertEqual(self.picks(page), [sale(0)])
        self.assertIn("Checking your account", self.bar(page))
        self.assertTrue([r for r in waiting if "draft_injury_status" not in r.request.url])
        for route in waiting:
            route.abort()

    # -------------------------------------------------------------------- 2
    def test_link_asked_for_here_signs_in_and_cleans_the_address(self):
        ctx = self.device()
        first = self.tab(ctx, query="?beta=none", stored=state("Home", [sale(0)]))
        self.open_sign_in(first)
        first.fill("#lg-email", ME)
        first.keyboard.press("Enter")
        self.assertIn(ME, first.inner_text("#lg-sent"))
        otp = next(c for c in self.server.calls if "/otp" in c["url"])
        self.assertEqual(parse_qs(urlparse(otp["url"]).query)["redirect_to"], ["https://ddf.galleryparkholdings.com/draft/"])
        second = self.tab(ctx, self.server.hash(ME))
        second.wait_for_selector("[data-league=sign-out]")
        self.idle(second)
        self.assertRegex(second.url, r"\?beta=none#s=[\w-]+\+[\w-]{2}$")
        self.assertEqual(self.picks(second), [sale(0)])
        # The tab that asked follows.
        first.wait_for_selector("[data-league=sign-out]")
        for page in (first, second):
            text = page.content() + page.url + " ".join(page.logs) + page.evaluate("JSON.stringify([DraftApp.app.state, DraftApp.app.token, history.state])")
            self.assertIsNone(TOKEN.search(text))

    def test_link_with_a_draft_beside_it_keeps_the_draft(self):
        linked = self.token(state("Linked", [sale(4)]))
        page = self.signed_in(fragment="&s=" + linked)
        self.assertEqual(self.name(page), "Linked")
        self.assertIsNone(TOKEN.search(page.url))
        self.assertIn("#s=", page.url)

    def test_link_in_another_browser_asks_first(self):
        for answer in ("no", "yes"):
            with self.subTest(answer):
                page = self.tab(self.device(), self.server.hash(ME), stored=state("Home", [sale(0)]))
                page.wait_for_selector("#lg-confirm")
                self.assertIn("Sign in as " + ME, page.inner_text("#lg-confirm"))
                self.assertIsNone(page.evaluate("localStorage['ddf:draft:session'] || null"))
                self.assertNotIn("access_token", page.url)
                page.focus(f"[data-league=confirm-{answer}]")
                page.keyboard.press("Enter")
                page.wait_for_selector("#lg-sign-in" if answer == "no" else "[data-league=sign-out]")
                self.assertEqual(self.picks(page), [sale(0)])
        self.assertEqual(self.writes(), [])

    def test_link_pasted_into_the_open_page(self):
        page = self.tab(self.device(), stored=state("Home", [sale(0)]))
        page.evaluate("h => { location.hash = h }", self.server.hash(ME))
        page.click("[data-league=confirm-yes]")
        page.wait_for_selector("[data-league=sign-out]")
        self.assertRegex(page.url, r"#s=[\w-]+\+[\w-]{2}$")
        self.assertEqual(self.picks(page), [sale(0)])

    def test_used_link_and_failed_emails_are_said_plainly(self):
        page = self.tab(self.device(), "#error=access_denied&error_code=otp_expired&error_description=x")
        self.assertIn("expired or was already used", page.inner_text("#lg-sign-error"))
        self.assertNotIn("error", page.url)
        for got, words in (((429, {"error_code": "over_email_send_rate_limit"}), "2 an hour"), ((400, {"error_code": "email_address_not_authorized"}), "only goes to addresses that were added"),
                           ((500, {}), "could not be sent"), (None, "could not be reached")):
            with self.subTest(words):
                self.server.fail = {("POST", "/otp"): got} if got else {}
                self.server.down = got is None
                page.fill("#lg-email", ME)
                page.click("[data-league=send]")
                page.wait_for_function("w => (document.querySelector('#lg-sign-error') || {}).innerText?.includes(w)", arg=words)
                self.assertEqual(page.input_value("#lg-email"), ME)
        page.fill("#lg-email", "nobody")
        page.keyboard.press("Enter")
        page.wait_for_function("document.querySelector('#lg-sign-error').innerText.includes('valid email')")
        self.assertEqual(page.evaluate("document.activeElement.id"), "lg-email")

    def test_link_opened_while_offline_can_be_tried_again(self):
        self.server.down = True
        page = self.tab(self.device(), self.server.hash(ME))
        page.wait_for_selector("[data-league=finish]")
        self.server.down = False
        page.click("[data-league=finish]")
        page.click("[data-league=confirm-yes]")
        page.wait_for_selector("[data-league=sign-out]")

    def test_only_the_ways_that_are_on_are_shown_and_only_when_asked(self):
        for on, want in (({"google": True, "apple": False}, ["lg-google"]), ({"google": True, "apple": True}, ["lg-google", "lg-apple"]),
                         ({"google": False, "apple": False}, []), ({"google": "yes", "apple": None}, [])):
            with self.subTest(on):
                self.server = Server()
                self.server.on = on
                page = self.tab(self.device())
                page.click("nav [data-view=setup]")
                self.assertEqual(self.server.calls, [])
                page.focus("#lg-sign-in")
                page.keyboard.press("Enter")
                page.wait_for_selector("#lg-email")
                self.assertEqual([c["url"].split("/auth/v1/")[1] for c in self.server.calls], ["settings"])
                self.assertEqual(page.eval_on_selector_all(".lg-way", "b => b.map(x => x.id)"), want)
                self.assertEqual(page.evaluate("document.activeElement.id"), (want + ["lg-email"])[0])
                self.assertEqual(page.evaluate("Object.keys(sessionStorage)"), [])  # nothing kept until one is pressed
                for i, way in enumerate(want):
                    self.assertEqual(page.get_by_role("button", name="Continue with " + way[3:].title(), exact=True).count(), 1)
                    self.assertEqual(page.evaluate("document.activeElement.id"), way)
                    page.keyboard.press("Tab")
                self.assertEqual(page.evaluate("document.activeElement.id"), "lg-email")
                if "lg-apple" in want:
                    self.assertIn("Share My Email", page.inner_text("#" + page.get_attribute("#lg-apple", "aria-describedby")))
                    sizes = page.eval_on_selector_all(".lg-way", "b => b.map(x => { const r = x.getBoundingClientRect(); return [r.width, r.height]; })")
                    self.assertEqual(sizes[0], sizes[1])
                    self.assertGreaterEqual(sizes[0][1], 44)

    def test_the_email_form_is_there_when_the_ways_cannot_be_read(self):
        for name in ("down", "error", "odd", "silent"):
            with self.subTest(name):
                self.server = Server()
                self.server.fail = {"error": {("GET", "/settings"): (500, {})}, "odd": {("GET", "/settings"): (200, [])}}.get(name, {})
                self.server.down = name == "down"
                ctx = self.device()
                waiting = []
                if name == "silent":
                    ctx.route("**/auth/v1/settings", lambda route: waiting.append(route))  # never answers
                page = self.tab(ctx)
                self.open_sign_in(page)
                self.assertEqual(page.locator(".lg-way, #lg-sign-error").count(), 0)
                for route in waiting:
                    route.abort()
                if name != "silent":
                    self.server.down = False
                    page.fill("#lg-email", ME)
                    page.keyboard.press("Enter")
                    page.wait_for_selector("#lg-sent")

    def test_google_signs_in_and_brings_the_open_draft_back(self):
        ctx = self.device()
        page = self.tab(ctx, query="?beta=none", stored=state("Home", [sale(0)]))
        self.sell(page, 1)
        self.open_sign_in(page)
        page.click("#lg-google")
        page.wait_for_function("document.title === 'Google'")
        # Another tab leaves a different draft in this browser meanwhile.
        other = ctx.new_page()
        other.goto(self.base.rstrip("/") + "/tests/draft_app_fixture.py")
        other.evaluate("t => localStorage.setItem('ddf:draft', t)", self.token(state("Other", [sale(7)])))
        challenge = parse_qs(urlparse(page.url).query)["code_challenge"][0]
        page.goto(self.base.rstrip("/") + "/" + PAGE + "?code=" + self.server.code(challenge, ME))
        page.wait_for_function(board.READY)
        page.wait_for_selector("[data-league=sign-out]")
        self.idle(page)
        self.assertEqual((self.name(page), self.picks(page)), ("Home", [sale(0), sale(1)]))
        self.assertRegex(page.url, r"\?beta=none#s=[\w-]+\+[\w-]{2}$")
        self.assertIn("Signed in as " + ME, self.card(page))
        self.assertEqual(page.locator("#lg-confirm").count(), 0)
        asked = parse_qs(urlparse(next(c["url"] for c in self.server.calls if "/authorize" in c["url"])).query)
        self.assertEqual((asked["provider"], asked["redirect_to"], asked["code_challenge_method"]), (["google"], ["https://ddf.galleryparkholdings.com/draft/"], ["s256"]))
        verifier = self.exchanges()[0]["body"]["code_verifier"]
        seen = page.content() + page.url + " ".join(page.logs) + page.evaluate("JSON.stringify([DraftApp.app.state, DraftApp.app.token, history.state, sessionStorage])") + " ".join(c["url"] for c in self.server.calls)
        self.assertIsNone(TOKEN.search(seen))
        self.assertNotIn(verifier, seen)
        self.assertNotIn("PROVIDERSECRET", seen + page.evaluate("JSON.stringify(localStorage)"))
        # The sign-in is spent: loading or going back asks for nothing again.
        page.reload()
        page.wait_for_function(board.READY)
        page.click("nav [data-view=setup]")
        page.wait_for_selector("[data-league=sign-out]")
        self.assertEqual(len(self.exchanges()), 1)
        self.assertEqual(self.picks(page), [sale(0), sale(1)])

    def test_google_from_a_signed_out_league_saves_its_changes(self):
        row = self.server.add(ME, "Home")
        page = self.signed_in(open_="Home")
        self.server.expire()
        self.sell(page, 0)
        page.wait_for_selector("#lg-sign-in")
        self.with_google(page)
        page.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(row["state"]["picks"], [sale(0)])

    def test_cancelling_and_failing_at_google_change_nothing(self):
        for query, words in (("error=access_denied&error_description=x#error=access_denied&error_description=x&sb=", "was cancelled"),
                             ("error=user_cancelled_authorize#error=user_cancelled_authorize&sb=", "was cancelled"),
                             ("error=access_denied&error_code=signup_disabled&error_description=%3Cimg%20src=x%3E#error=access_denied&error_code=signup_disabled&sb=", "did not work"),
                             ("error=server_error&error_code=unexpected_failure#error=server_error&sb=", "did not work")):
            with self.subTest(query):
                page = self.tab(self.device(), stored=state("Home", [sale(0)]))
                self.with_google(page, query)
                page.wait_for_selector("#lg-google")
                self.assertIn(words, page.inner_text("#lg-sign-error"))
                self.assertEqual(self.picks(page), [sale(0)])
                self.assertEqual(page.evaluate("[sessionStorage['ddf:draft:provider'] || null, localStorage['ddf:draft:session'] || null]"), [None, None])
                self.assertEqual(self.exchanges(), [])
                self.with_google(page)  # and it can be tried again
                page.wait_for_selector("[data-league=sign-out]")
                self.server.challenges, self.server.calls[:] = {}, []

    def test_a_return_this_tab_did_not_start_is_refused(self):
        """Someone else's code, as a link, in a browser with and without a session, and during a sign-in of its own."""
        theirs = lambda: "?code=" + self.server.code("X" * 43, OTHER)
        page = self.tab(self.device(), query=theirs(), stored=state("Home", [sale(0)]))
        page.wait_for_selector("#lg-sign-error")
        self.assertIn("not started in this tab", page.inner_text("#lg-sign-error"))
        self.assertNotIn("code=", page.url)
        self.assertEqual(self.picks(page), [sale(0)])
        self.assertEqual(self.exchanges(), [])
        mine = self.device()
        self.signed_in(mine)
        page = self.tab(mine, query=theirs())
        page.wait_for_selector("#lg-sign-error")
        self.assertIn("Signed in as " + ME, self.card(page))
        page = self.tab(self.device())
        self.with_google(page, theirs()[1:])
        page.wait_for_selector("#lg-sign-error")
        self.assertEqual([c["body"]["auth_code"] in self.server.challenges for c in self.exchanges()], [True])  # asked, and refused
        self.assertIsNone(page.evaluate("localStorage['ddf:draft:session'] || null"))

    def test_back_from_google_and_an_outage_on_the_way_in(self):
        page = self.tab(self.device(), stored=state("Home", [sale(0)]))
        self.open_sign_in(page)
        page.click("#lg-google")
        page.wait_for_function("document.title === 'Google'")
        page.go_back()
        page.wait_for_function(board.READY)
        page.wait_for_function("!document.querySelector('#leagues-card [aria-disabled]')")
        self.assertEqual(self.picks(page), [sale(0)])
        page.reload()
        page.wait_for_function(board.READY)
        self.server.fail = {("POST", "/token"): (503, {})}
        self.with_google(page)
        page.wait_for_selector("[data-league=finish]")
        self.server.fail = {}
        page.click("[data-league=finish]")
        page.wait_for_selector("[data-league=sign-out]")

    # -------------------------------------------------------------------- 3
    def test_a_draft_from_before_is_offered_and_never_dropped(self):
        self.server.add(ME, "Work", [sale(5)])
        page = self.signed_in(stored=state("Home", [sale(0)]))
        self.assertIn("Only in this browser, not in your leagues", self.card(page))
        self.assertEqual(self.writes(), [])  # offered, not done
        self.open_league(page, "Work")
        self.assertIn("kept in this browser, below", page.inner_text("#lg-note"))
        self.assertEqual(self.drafts_here(page), [["Home", [KEYS[0]]]])
        self.assertEqual(self.writes(), [])
        page.click("[data-league=open-kept]")
        page.wait_for_function("DraftApp.app.state.league.name === 'Home'")
        self.idle(page)
        page.click("[data-league=save]")
        page.wait_for_selector("#leagues-card [aria-pressed=true]:text-is('Home')")
        self.idle(page)
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0)])
        self.assertEqual(self.server.row("Work")["state"]["picks"], [sale(5)])
        self.assertEqual(self.server.row("Work")["version"], 1)
        self.assertEqual(self.drafts_here(page), [])
        self.assertIn("Saved to your account", self.card(page))

    def test_an_untouched_page_offers_nothing(self):
        page = self.signed_in()
        self.assertEqual(page.locator("[data-league=save]").count(), 0)
        self.assertEqual(self.bar(page), "")

    def test_the_tab_that_asked_follows_when_the_new_tab_saves(self):
        ctx = self.device()
        first = self.tab(ctx, stored=state("Home", [sale(0)]))
        second = self.signed_in(ctx)
        second.click("[data-league=save]")
        self.idle(second)
        first.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.sell(first, 1)
        first.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(len(self.server.rows), 1)
        self.assertEqual(len(self.server.rows[0]["state"]["picks"]), 2)
        self.assertEqual(self.drafts_here(first), [])

    # -------------------------------------------------------------------- 4
    def test_new_open_and_duplicate(self):
        self.server.add(ME, "Home", [sale(0)], overrides={KEYS[2]: 33}, manualTargets={KEYS[3]: 1}, analystRanksPaste="1. RB Player 01")
        page = self.signed_in(open_="Home")
        page.click("[data-league=duplicate]")
        self.assertEqual(page.input_value("#lg-name"), "Home copy")
        self.assertEqual(page.evaluate("document.activeElement.id + ':' + getSelection().toString()"), "lg-name:Home copy")
        page.keyboard.press("Enter")
        page.wait_for_selector("#leagues-card [aria-pressed=true]:text-is('Home copy')")
        self.idle(page)
        made = self.server.row("Home copy")["state"]
        self.assertEqual([made["picks"], made["overrides"], made["manualTargets"], made["analystRanksPaste"]], [[], {KEYS[2]: 33}, {KEYS[3]: 1}, "1. RB Player 01"])
        self.assertEqual(self.picks(page), [])
        self.sell(page, 7)
        self.idle(page)
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0)])
        self.assertEqual(self.server.row("Home copy")["state"]["picks"], [sale(7)])
        page.click("[data-league=new]")
        page.fill("#lg-name", "")
        page.keyboard.press("Enter")
        self.assertIn("Enter a name", self.card(page))
        page.fill("#lg-name", "Third")
        page.click("[data-league=submit]")
        page.wait_for_selector("#leagues-card [aria-pressed=true]:text-is('Third')")
        self.idle(page)
        self.assertEqual(self.server.row("Home copy")["state"]["picks"], [sale(7)])
        page.click("[data-league=duplicate]")
        page.keyboard.press("Escape")
        self.assertEqual(page.evaluate("document.activeElement.id"), "lg-duplicate")
        self.assertEqual(len(self.server.rows), 3)
        self.assertEqual(self.drafts_here(page), [])

    def test_renaming_in_settings_renames_the_league(self):
        self.server.add(ME, "Home")
        page = self.signed_in(open_="Home")
        page.fill("[data-lg=name]", "Renamed")
        page.keyboard.press("Tab")
        page.wait_for_selector("#leagues-card [aria-pressed=true]:text-is('Renamed')")
        self.idle(page)
        self.assertEqual(self.server.rows[0]["name"], "Renamed")

    def test_opening_a_league_saves_the_last_change_first(self):
        self.server.add(ME, "Home")
        self.server.add(ME, "Work")
        page = self.signed_in(open_="Home")
        page.evaluate("""([k]) => { DraftApp.app.state.league.name; DraftApp.select(k); DraftApp.setBid('9'); DraftApp.sell(2);
          [...document.querySelectorAll('[data-league=open]')].find(b => b.textContent === 'Work').click(); }""", [KEYS[0]])
        page.wait_for_selector("#leagues-card [aria-pressed=true]:text-is('Work')")
        self.idle(page)
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0, 2, 9)])
        self.assertEqual(self.server.row("Work")["state"]["picks"], [])

    def test_delete_asks_and_enter_approves(self):
        self.server.add(ME, "Home", [sale(0)])
        self.server.add(ME, "Work", [sale(1)])
        page = self.signed_in(open_="Home")
        page.click("[data-league=delete]")
        self.assertEqual(page.inner_text("#lg-ask-title"), "Delete Home?")
        self.assertIn("1 sale", page.inner_text("#lg-ask-text"))
        page.keyboard.press("Escape")
        self.assertEqual(len(self.server.rows), 2)
        page.focus("[data-league=delete]")
        page.keyboard.press("Enter")
        self.assertEqual(page.inner_text("#lg-ask-yes").split()[0], "Delete")
        self.assertEqual(page.evaluate("document.activeElement.id"), "lg-ask-yes")
        page.keyboard.press("Enter")
        page.wait_for_selector("[data-league=undo]")
        self.assertEqual([r["name"] for r in self.server.rows], ["Work"])
        self.assertEqual(self.picks(page), [])
        self.assertEqual(self.name(page), "My league")
        page.click("[data-league=undo]")
        page.wait_for_selector("#leagues-card [aria-pressed=true]:text-is('Home')")
        self.idle(page)
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0)])
        self.assertEqual(self.server.row("Work")["state"]["picks"], [sale(1)])

    def test_delete_refuses_when_it_changed_elsewhere(self):
        row = self.server.add(ME, "Home", [sale(0)])
        page = self.signed_in(open_="Home")
        self.server.touch(row, picks=[sale(0), sale(1)])
        page.click("[data-league=delete]")
        page.keyboard.press("Enter")
        page.wait_for_selector("#lg-choice")
        self.assertIn("Not deleted", self.card(page))
        self.assertEqual(self.server.rows, [row])

    # -------------------------------------------------------------------- 5
    def conflict(self, width=1366):
        row = self.server.add(ME, "Home", [sale(0)])
        page = self.signed_in(self.device(width), open_="Home")
        self.server.touch(row, picks=[sale(0), sale(1), sale(2)])
        self.sell(page, 5)
        page.wait_for_selector("#lg-choice")
        self.assertEqual(row["state"]["picks"], [sale(0), sale(1), sale(2)])
        return page, row

    def test_two_devices_the_person_chooses(self):
        for which in ("mine", "theirs"):
            with self.subTest(which):
                self.server = Server()
                page, row = self.conflict()
                text = page.inner_text("#lg-choice")
                self.assertIn("2 sales, last RB Player 06", text)
                self.assertIn("3 sales, last RB Player 03", text)
                self.assertFalse(page.is_visible("#league-bar"))
                page.click("nav [data-view=board]")
                page.evaluate("scrollTo(0, 5000)")
                self.assertIn("Choose which copy", self.bar(page))
                self.assertEqual(page.evaluate("[scrollY > 0, document.querySelector('#league-bar').getBoundingClientRect().top]"), [True, 0])  # still in view
                page.click("#lg-bar-go")
                self.sell(page, 6)  # drafting goes on, and is still not sent
                self.assertEqual(row["version"], 2)
                self.assertIn("3 sales, last RB Player 07", page.inner_text("#lg-choice"))
                page.click(f"[data-league={which}]")
                self.idle(page)
                mine, theirs = [sale(0), sale(5), sale(6)], [sale(0), sale(1), sale(2)]
                self.assertEqual(self.picks(page), mine if which == "mine" else theirs)
                self.assertEqual(row["state"]["picks"], mine if which == "mine" else theirs)
                self.assertEqual(self.drafts_here(page), [["Home", [p[0] for p in (theirs if which == "mine" else mine)]]])  # the other one
                page.click("[data-league=open-kept]")
                page.wait_for_selector("[data-league=save]")
                self.assertEqual(self.picks(page), theirs if which == "mine" else mine)
                self.assertEqual(row["state"]["picks"], mine if which == "mine" else theirs)

    def test_newer_again_while_choosing(self):
        page, row = self.conflict()
        self.server.touch(row, picks=[sale(8)])
        page.click("[data-league=mine]")
        page.wait_for_function("document.querySelector('#lg-choice')?.innerText.includes('RB Player 09')")
        self.assertEqual(row["state"]["picks"], [sale(8)])

    def test_reload_with_a_newer_copy_in_the_account(self):
        row = self.server.add(ME, "Home", [sale(0)])
        page = self.signed_in(open_="Home")
        page.reload()
        page.wait_for_function(board.READY)
        page.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(row["version"], 1)  # nothing changed, nothing sent
        self.server.touch(row, picks=[sale(1)])
        page.reload()
        page.wait_for_function(board.READY)
        # Nothing here that the account has not had: the newer copy opens, and says so.
        page.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Opened the newer copy from your account.'")
        self.assertEqual(self.picks(page), [sale(1)])
        self.assertEqual((row["version"], row["state"]["picks"]), (2, [sale(1)]))  # opened, not sent back
        self.assertEqual(self.drafts_here(page), [])
        page.click("#lg-bar-go")
        self.assertFalse(page.is_visible("#lg-choice"))
        self.assertEqual(page.evaluate("document.activeElement.id"), "lg-title")
        self.sell(page, 2)  # and the next change saves on top of it
        self.idle(page)
        self.assertEqual(row["state"]["picks"], [sale(1), sale(2)])
        self.assertEqual(self.bar(page), "Saved to your account.")

    def test_coming_back_to_the_page_looks_for_a_newer_copy_before_a_change(self):
        row = self.server.add(ME, "Home", [sale(0)])
        page = self.signed_in(open_="Home")
        self.server.touch(row, picks=[sale(1)])
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        self.assertEqual(self.bar(page), "Saved to your account.")  # looked a moment ago
        page.evaluate("() => { const now = Date.now; Date.now = () => now() + 60000; document.dispatchEvent(new Event('visibilitychange')); }")
        page.wait_for_function("DraftApp.app.state.picks[0][0] === '%s'" % KEYS[1])
        self.assertFalse(page.is_visible("#lg-choice"))
        self.assertIn("Opened the newer copy from your account", self.card(page))
        self.assertEqual(row["state"]["picks"], [sale(1)])

    def test_a_change_made_while_looking_is_asked_about(self):
        row = self.server.add(ME, "Home", [sale(0)])
        page = self.signed_in(open_="Home")
        self.server.touch(row, picks=[sale(1)])
        # The answer waits until a sale has been made here.
        page.evaluate("""() => { const f = window.fetch, now = Date.now; Date.now = () => now() + 60000;
          window.fetch = (u, i) => /id=eq/.test(u) && !window.go ? new Promise(r => { window.go = () => r(f(u, i)); }) : f(u, i);
          document.dispatchEvent(new Event('visibilitychange')); }""")
        page.wait_for_function("!!window.go")
        self.sell(page, 5)
        page.evaluate("window.go()")
        page.wait_for_selector("#lg-choice")
        self.assertEqual(self.picks(page), [sale(0), sale(5)])
        self.assertEqual(row["state"]["picks"], [sale(1)])
        self.assertEqual(self.drafts_here(page), [["Home", [KEYS[0], KEYS[5]]]])

    def test_two_tabs_with_two_leagues_never_cross(self):
        self.server.add(ME, "Home", [sale(0)])
        self.server.add(ME, "Work", [sale(1)])
        ctx = self.device()
        home = self.signed_in(ctx, open_="Home")
        work = self.tab(ctx)
        work.click("nav [data-view=setup]")
        self.idle(work)
        self.open_league(work, "Work")
        self.sell(work, 11)
        self.idle(work)
        # Home's tab reloads after Work's tab stored its own draft and league.
        home.reload()
        home.wait_for_function(board.READY)
        self.assertEqual(self.name(home), "Home")
        self.sell(home, 12)
        home.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0), sale(12)])
        self.assertEqual(self.server.row("Work")["state"]["picks"], [sale(1), sale(11)])

    def test_two_tabs_unsaved_offline_both_survive(self):
        self.server.add(ME, "Home", [sale(0)])
        self.server.add(ME, "Work", [sale(1)])
        ctx = self.device()
        home = self.signed_in(ctx, open_="Home")
        work = self.tab(ctx)
        work.click("nav [data-view=setup]")
        self.idle(work)
        self.open_league(work, "Work")
        self.server.down = True
        self.sell(home, 10)
        self.sell(work, 11)
        for page in (home, work):
            page.wait_for_function("document.querySelector('#lg-bar-state').textContent.includes('Not saved to your account. The server could not be reached. This draft is still saved in this browser.')")
        home.close()
        work.close()
        self.server.down = False
        back = self.tab(ctx)  # the last one stored opens, and saves
        back.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(self.server.row("Work")["state"]["picks"], [sale(1), sale(11)])
        back.click("nav [data-view=setup]")
        self.assertIn("Changes not in your account", back.inner_text("#lg-kept"))
        back.click("[data-league=open-kept]")
        back.wait_for_function("DraftApp.app.state.league.name === 'Home'")
        self.idle(back)
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0), sale(10)])
        self.assertEqual(self.drafts_here(back), [])

    def test_offline_then_online_saves_by_itself(self):
        row = self.server.add(ME, "Home")
        page = self.signed_in(open_="Home")
        self.server.down = True
        self.sell(page, 0)
        page.wait_for_selector("[data-league=retry]")
        self.assertIn("Not saved to your account", self.card(page))
        self.server.down = False
        page.evaluate("dispatchEvent(new Event('online'))")
        page.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(row["state"]["picks"], [sale(0)])

    def test_failed_saves_say_so_and_keep_the_draft(self):
        for got, words in (((500, {}), "went wrong on the server"), ((429, {}), "Too many tries"), ((400, {"code": "23514"}), "too large"), ((403, {}), "refused")):
            with self.subTest(words):
                self.server = Server()
                self.server.add(ME, "Home")
                page = self.signed_in(open_="Home")
                self.server.fail = {("PATCH", "/draft_leagues"): got}
                self.sell(page, 0)
                page.wait_for_selector("[data-league=retry]")
                self.assertIn(words, self.card(page))
                self.assertIn("still saved in this browser", self.card(page))
                self.assertEqual(self.drafts_here(page), [["Home", [KEYS[0]]]])
                self.server.fail = {}
                page.click("[data-league=retry]")
                self.idle(page)
                self.assertEqual(self.server.rows[0]["state"]["picks"], [sale(0)])

    def test_expired_session_keeps_the_draft_and_saves_after_sign_in(self):
        row = self.server.add(ME, "Home")
        ctx = self.device()
        page = self.signed_in(ctx, open_="Home")
        self.server.expire()
        self.sell(page, 0)
        page.wait_for_selector("#lg-sign-in")
        self.assertIn("Sign in to save it", self.card(page))
        self.assertIn("Not saved", self.bar(page))
        self.assertEqual(row["state"]["picks"], [])
        back = self.signed_in(ctx)
        self.idle(back)
        self.assertEqual(self.picks(back), [sale(0)])
        back.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(row["state"]["picks"], [sale(0)])

    def test_changes_made_while_signed_out_are_asked_about(self):
        """Weeks later the same page may hold another league altogether."""
        row = self.server.add(ME, "Home", [sale(0)])
        ctx = self.device()
        page = self.signed_in(ctx, open_="Home")
        page.click("[data-league=sign-out]")
        page.wait_for_selector("#lg-sign-in")
        self.sell(page, 9)
        self.assertEqual(row["version"], 1)
        page.close()
        back = self.signed_in(ctx)
        back.wait_for_selector("#lg-choice")
        self.assertIn("while you were signed out", back.inner_text("#lg-choice"))
        self.assertEqual(row["state"]["picks"], [sale(0)])
        back.click("[data-league=mine]")
        self.idle(back)
        self.assertEqual(row["state"]["picks"], [sale(0), sale(9)])

    def test_sign_out_with_unsaved_changes_asks(self):
        self.server.add(ME, "Home")
        page = self.signed_in(open_="Home")
        self.server.fail = {("PATCH", "/draft_leagues"): (500, {})}
        self.sell(page, 0)
        page.wait_for_selector("[data-league=retry]")
        page.click("[data-league=sign-out]")
        page.wait_for_selector("#lg-leaving")
        self.assertEqual(page.evaluate("document.activeElement.id"), "lg-stay")
        page.click("[data-league=stay]")
        self.assertIsNotNone(page.evaluate("localStorage['ddf:draft:session'] || null"))
        page.click("[data-league=sign-out]")
        page.click("[data-league=sign-out-sure]")
        page.wait_for_selector("#lg-sign-in")
        self.assertIsNone(page.evaluate("localStorage['ddf:draft:session'] || null"))
        self.assertEqual(self.picks(page), [sale(0)])
        self.assertIn("still saved in this browser", self.card(page))
        self.assertEqual(self.drafts_here(page), [["Home", [KEYS[0]]]])

    def test_another_account_never_writes_the_first_ones_league(self):
        row = self.server.add(ME, "Home", [sale(0)])
        self.server.add(OTHER, "Theirs", [sale(3)])
        ctx = self.device()
        page = self.signed_in(ctx, open_="Home")
        self.server.fail = {("PATCH", "/draft_leagues"): (500, {})}
        self.sell(page, 1)
        page.wait_for_selector("[data-league=retry]")
        other = self.signed_in(ctx, OTHER)
        self.server.fail = {}
        page.wait_for_function("e => document.querySelector('#leagues-card').innerText.includes(e)", arg=OTHER)
        for tab in (page, other):
            self.idle(tab)
            self.assertNotIn("Only in this browser\n", self.card(tab))  # the first account's copy is not listed
            self.assertEqual(tab.locator("#leagues-card [data-league=open]").all_inner_texts(), ["Theirs"])
        self.sell(page, 2)
        self.idle(page)
        self.assertEqual((row["version"], row["state"]["picks"]), (1, [sale(0)]))
        self.assertEqual(len(self.server.rows), 2)
        # The first person's unsaved sale is still there when they come back.
        mine = self.signed_in(ctx, ME)
        self.assertIn("Changes not in your account", mine.inner_text("#lg-kept"))
        mine.click("#lg-kept [data-league=open-kept]")
        mine.wait_for_function("DraftApp.app.state.picks.length === 2")
        self.idle(mine)
        self.assertEqual(row["state"]["picks"], [sale(0), sale(1)])

    def test_a_change_still_being_encoded_stays_with_the_first_account(self):
        row = self.server.add(ME, "Home", [sale(0)])
        ctx = self.device()
        page = self.signed_in(ctx, open_="Home")
        # The link of the next change is not ready until the account has changed.
        page.evaluate("""() => { const f = DraftCore.encodeState; let first = true;
          DraftCore.encodeState = s => { if (!first) return f(s); first = false; const p = f(s); return new Promise(r => { window.go = () => r(p); }); }; }""")
        page.evaluate("k => { DraftApp.app.sel = null; DraftApp.select(k); DraftApp.setBid('5'); DraftApp.sell(1); }", KEYS[1])
        page.wait_for_function("!!window.go")
        self.signed_in(ctx, OTHER)
        page.wait_for_function("e => document.querySelector('#leagues-card').innerText.includes(e)", arg=OTHER)
        page.evaluate("window.go()")
        page.evaluate("DraftApp.app.latestSave()")
        self.idle(page)
        self.assertEqual(self.drafts_here(page), [["Home", [KEYS[0], KEYS[1]]]])
        self.assertEqual(row["state"]["picks"], [sale(0)])
        mine = self.signed_in(ctx, ME)
        mine.click("#lg-kept [data-league=open-kept]")
        mine.wait_for_function("DraftApp.app.state.picks.length === 2")
        self.idle(mine)
        self.assertEqual(row["state"]["picks"], [sale(0), sale(1)])

    def keys_of(self, page, email):
        """The kept copies of one person: [[name, league id or None]]."""
        return page.evaluate("""u => Object.keys(localStorage).filter(k => k.startsWith('ddf:draft:unsaved:')).map(k => JSON.parse(localStorage[k])).filter(e => e.userId === u).map(e => [e.name, e.id])""", self.server.user(email))

    def test_saving_the_draft_on_the_page_leaves_the_first_ones_copy(self):
        ctx = self.device()
        page = self.signed_in(ctx, stored=state("Loose", [sale(4)]))
        self.assertEqual(self.keys_of(page, ME), [["Loose", None]])
        other = self.signed_in(ctx, OTHER)
        other.click("[data-league=save]")
        self.idle(other)
        self.assertEqual([r["name"] for r in self.server.rows], ["Loose"])
        self.assertIn(["Loose", None], self.keys_of(other, ME))
        other.reload()
        other.wait_for_function(board.READY)
        other.click("nav [data-view=setup]")
        self.idle(other)
        self.assertIn(["Loose", None], self.keys_of(other, ME))
        self.sell(other, 5)
        self.idle(other)
        mine = self.signed_in(ctx, ME)  # two tabs can each hold the copy; it is listed once
        self.assertEqual(mine.locator("#lg-kept [data-league=open-kept]").count(), 1)
        self.assertIn("Loose", mine.inner_text("#lg-kept"))

    def test_a_load_never_clears_another_persons_identical_copy(self):
        for later in (-1000, 1000):  # whichever copy is the newer one
            with self.subTest(later):
                self.server = Server()
                page = self.signed_in(self.device(), stored=state("Loose", [sale(4)]))
                # The same draft kept for someone else, and nothing that says whose page this was.
                page.evaluate("""([u, later]) => { const k = Object.keys(localStorage).find(k => k.startsWith('ddf:draft:unsaved:')), e = JSON.parse(localStorage[k]);
                  localStorage['ddf:draft:unsaved:other'] = JSON.stringify(Object.assign(e, { userId: u, at: e.at + later }));
                  localStorage.removeItem('ddf:draft:open'); sessionStorage.removeItem('ddf:draft:open'); }""", [self.server.user(OTHER), later])
                page.reload()
                page.wait_for_function(board.READY)
                page.click("nav [data-view=setup]")
                self.idle(page)
                for who in (ME, OTHER):
                    self.assertEqual(self.keys_of(page, who), [["Loose", None]])

    def test_a_late_answer_is_not_listed_for_the_next_account(self):
        for what in ("save", "add", "new"):
            with self.subTest(what):
                self.server = Server()
                self.server.add(ME, "Home", [sale(0)])
                self.server.add(OTHER, "Theirs", [sale(3)])
                ctx = self.device()
                page = self.signed_in(ctx, stored=state("Loose", [sale(4)]) if what == "add" else None, open_=None if what == "add" else "Home")
                self.server.held = []
                if what == "save":
                    self.sell(page, 1)
                elif what == "add":
                    page.click("[data-league=save]")
                else:
                    page.click("[data-league=new]")
                    page.fill("#lg-name", "Second")
                    page.click("[data-league=submit]")
                for _ in range(100):
                    if self.server.held:
                        break
                    page.wait_for_timeout(50)
                self.assertEqual(len(self.server.held), 1)
                other = self.signed_in(ctx, OTHER)
                page.wait_for_selector("#leagues-card [data-league=open]:text-is('Theirs')")
                held, self.server.held = self.server.held, None
                for send in held:
                    send()
                self.idle(page)
                page.wait_for_timeout(300)
                for tab in (page, other):
                    self.assertEqual(tab.locator("#leagues-card [data-league=open]").all_inner_texts(), ["Theirs"])

    def test_opening_a_link_never_touches_the_open_league(self):
        row = self.server.add(ME, "Home", [sale(0)])
        linked = self.token(state("Linked", [sale(4)]))
        page = self.signed_in(open_="Home")
        self.server.fail = {("PATCH", "/draft_leagues"): (500, {})}
        self.sell(page, 1)
        page.wait_for_selector("[data-league=retry]")
        self.server.fail = {}
        for how in ("address", "setup", "new tab"):
            with self.subTest(how):
                if how == "address":
                    page.evaluate("t => { location.hash = '#s=' + t }", linked)
                elif how == "setup":
                    page.fill("#open-link", "https://example.com/#s=" + self.token(state("Linked", [sale(4), sale(5)])))
                    page.click("[data-act=open-link]")
                    page.wait_for_function("DraftApp.app.state.picks.length === 2")
                else:
                    page = self.tab(page.context, "#s=" + linked)
                    page.click("nav [data-view=setup]")
                page.wait_for_function("DraftApp.app.state.league.name === 'Linked'")
                self.idle(page)
                self.sell(page, 6)
                self.idle(page)
                self.assertEqual((row["version"], row["state"]["picks"]), (1, [sale(0)]))
                self.assertIn(["Home", [KEYS[0], KEYS[1]]], self.drafts_here(page))
                self.assertIn("not in your leagues", self.card(page))

    def test_a_link_in_a_new_tab_never_picks_up_the_stored_league(self):
        row = self.server.add(ME, "Home", [sale(0)])
        ctx = self.device()
        self.signed_in(ctx, open_="Home").close()
        page = self.tab(ctx, "#s=" + self.token(state("Linked", [sale(4)])))
        page.click("nav [data-view=setup]")
        self.idle(page)
        self.sell(page, 6)
        self.idle(page)
        self.assertEqual((row["version"], row["name"]), (1, "Home"))
        self.assertIn("not in your leagues", self.card(page))
        self.open_league(page, "Home")
        self.assertEqual(self.picks(page), [sale(0)])
        self.assertEqual(self.drafts_here(page), [["Linked", [KEYS[4], KEYS[6]]]])

    def test_an_import_does_not_replace_a_saved_league_unasked(self):
        paste = (ROOT / "tests/fixtures/draft_league/espn_settings_paste-real.txt").read_text()
        row = self.server.add(ME, "Home", (), overrides={KEYS[0]: 20})
        self.server.add(ME, "New league")
        page = self.signed_in(open_="Home")
        page.fill("#league-paste", paste)
        page.click("[data-act=read-paste]")
        self.assertIn("This replaces Home in your account", page.inner_text("#league-msg"))
        self.assertEqual(self.name(page), "Home")
        page.click("[data-act=read-paste]")
        page.wait_for_function("DraftApp.app.state.league.name !== 'Home'")
        self.idle(page)
        self.assertNotEqual(row["name"], "Home")
        self.open_league(page, "New league")
        self.assertEqual(page.input_value("#league-paste"), "")
        page.fill("#league-paste", paste)
        page.click("[data-act=read-paste]")
        self.assertNotEqual(self.name(page), "New league")  # nothing in it yet: nothing to ask

    def test_a_league_still_loading_does_not_land_on_the_next_one(self):
        self.server.add(ME, "Home")
        self.server.add(ME, "Work")
        page = self.signed_in(open_="Home")
        page.evaluate("() => { DraftLeague.load = () => new Promise(r => { window.landed = () => r({ ok: true, league: Object.assign(DraftCore.defaultLeague(), { name: 'Fetched' }) }); }); }")
        page.fill("#league-ref", "123456789012345678")
        page.click("[data-act=fetch-league]")
        self.open_league(page, "Work")
        page.evaluate("landed()")
        page.wait_for_timeout(100)
        self.idle(page)
        self.assertEqual(self.name(page), "Work")
        self.assertEqual({r["name"] for r in self.server.rows}, {"Home", "Work"})

    def test_deleted_on_another_device(self):
        self.server.add(ME, "Home", [sale(0)])
        page = self.signed_in(open_="Home")
        self.server.rows.clear()
        self.sell(page, 1)
        page.wait_for_selector("[data-league=save]")
        self.assertIn("Deleted from your account somewhere else. This copy is only in this browser.", self.card(page))
        self.assertEqual(self.server.rows, [])
        self.assertEqual(len(self.drafts_here(page)), 1)
        page.click("[data-league=save]")
        self.idle(page)
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0), sale(1)])

    def test_a_slow_save_belongs_to_the_league_it_was_for(self):
        self.server.add(ME, "Home")
        linked = self.token(state("Linked", [sale(4)]))
        page = self.signed_in(open_="Home")
        self.server.held = []
        self.sell(page, 0)
        page.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saving\u2026'")
        page.evaluate("t => { location.hash = '#s=' + t }", linked)
        page.wait_for_function("DraftApp.app.state.league.name === 'Linked'")
        self.assertEqual(self.drafts_here(page), [["Home", [KEYS[0]]]])
        held, self.server.held = self.server.held, None
        for send in held:
            send()
        page.wait_for_function("!Object.keys(localStorage).some(k => k.startsWith('ddf:draft:unsaved:'))")  # confirmed, so its copy goes
        self.assertEqual(self.name(page), "Linked")
        self.assertIn("not in your leagues", self.bar(page))
        self.assertEqual([r["name"] for r in self.server.rows], ["Home"])

    def test_quick_changes_are_one_line_of_saves(self):
        row = self.server.add(ME, "Home")
        page = self.signed_in(open_="Home")
        for i in range(6):
            self.sell(page, i, i, 3)
        page.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertEqual(row["state"]["picks"], [sale(i, i, 3) for i in range(6)])
        self.assertEqual(page.locator("#lg-choice").count(), 0)

    def test_storage_that_is_full_stops_the_move(self):
        self.server.add(ME, "Home")
        self.server.add(ME, "Work")
        page = self.signed_in(open_="Home")
        page.evaluate("() => { const real = Storage.prototype.setItem; Storage.prototype.setItem = function (k, v) { if (k.startsWith('ddf:draft:unsaved')) throw new Error('full'); return real.call(this, k, v); }; }")
        self.server.fail = {("PATCH", "/draft_leagues"): (500, {})}
        self.sell(page, 0)
        page.wait_for_selector("[data-league=retry]")
        self.assertIn("Use Copy link to keep it", self.card(page))
        page.click("#leagues-card [data-league=open]:text-is('Work')")
        page.wait_for_selector("#lg-note")
        self.assertIn("so it stays open", page.inner_text("#lg-note"))
        self.assertEqual((self.name(page), self.picks(page)), ("Home", [sale(0)]))
        # A link does not replace it either, from the address bar or from the box.
        mine, linked = page.evaluate("DraftApp.app.token"), self.token(state("Linked", [sale(4)]))
        page.click("nav [data-view=board]")
        page.evaluate("t => { location.hash = '#s=' + t }", linked)
        page.wait_for_selector("text=so it stays open")
        self.assertIn(mine, page.url)
        page.click("nav [data-view=setup]")
        page.fill("#open-link", "#s=" + linked)
        page.press("#open-link", "Enter")
        page.wait_for_timeout(300)
        self.assertEqual((self.name(page), self.picks(page)), ("Home", [sale(0)]))
        self.assertEqual(page.evaluate("DraftApp.app.token"), mine)
        # Once the account has it, the same link opens.
        self.server.fail = {}
        page.click("[data-league=retry]")
        page.wait_for_function("document.querySelector('#lg-state').innerText === 'Home: Saved to your account.'")
        self.assertNotIn("so it stays open", self.card(page))
        page.fill("#open-link", "#s=" + linked)
        page.press("#open-link", "Enter")
        page.wait_for_function("DraftApp.app.state.league.name === 'Linked'")
        self.assertEqual(self.server.row("Home")["state"]["picks"], [sale(0)])

    def test_the_board_is_not_redrawn_by_a_save(self):
        self.server.add(ME, "Home")
        page = self.signed_in(open_="Home")
        page.click("nav [data-view=board]")
        self.server.held = []
        self.sell(page, 0)
        page.fill("#nom", "RB Pl") if page.locator("#nom").count() else page.fill("#q", "RB Pl")
        focused = page.evaluate("() => { window.el = document.activeElement; return el.id; }")
        held, self.server.held = self.server.held, None
        for send in held:
            send()
        page.wait_for_function("document.querySelector('#lg-bar-state').textContent === 'Saved to your account.'")
        self.assertTrue(page.evaluate("document.activeElement === el && el.isConnected"))
        self.assertEqual(page.input_value("#" + focused), "RB Pl")

    def test_what_is_typed_in_the_card_survives_a_redraw(self):
        self.server.add(ME, "Home")
        page = self.signed_in(open_="Home")
        page.click("[data-league=new]")
        page.fill("#lg-name", "Half a na")
        self.server.held = []
        self.sell(page, 0)
        held, self.server.held = self.server.held, None
        for send in held:
            send()
        self.idle(page)
        self.assertEqual(page.input_value("#lg-name"), "Half a na")

    # -------------------------------------------------------------------- 6
    def snake(self, name, live=1):
        return {"snake": {"draftType": "snake", "draftOrder": list(range(12)), "thirdRoundReversal": False}}

    def test_nothing_past_the_edge_with_long_names(self):
        for width in WIDTHS:
            self.server = Server()
            for i in range(3):
                self.server.add(ME, LONG[:56] + "%d" % i, [sale(i)])
            ctx = self.device(width)
            page = self.tab(ctx)
            page.click("nav [data-view=setup]")
            check = lambda what: self.assertEqual(page.evaluate(WIDE), [], (width, what)) or self.assertLessEqual(page.evaluate("Math.max(0, document.querySelector('#league-bar').getBoundingClientRect().right - innerWidth)"), 0)
            check("signed out")
            self.server.on["apple"] = True
            self.open_sign_in(page)
            check("ways to sign in")
            page = self.tab(ctx, self.server.hash("w" * 60 + "@example.com"))
            page.wait_for_selector("#lg-confirm")
            check("confirm")
            page.close()
            page = self.signed_in(ctx, open_=LONG[:56] + "0")
            check("three leagues")
            self.server.touch(self.server.rows[0], picks=[sale(5)])
            self.sell(page, 7)
            page.wait_for_selector("#lg-choice")
            check("choice")
            page.click("nav [data-view=board]")
            check("board, choice")
            page.click("#lg-bar-go")
            page.click("[data-league=mine]")
            self.idle(page)
            page.click("[data-league=duplicate]")
            check("kept copy and form")
            page.click("[data-league=cancel]")
            page.click("[data-league=drop-kept]")
            self.assertLessEqual(page.evaluate("(() => { const r = document.querySelector('#lg-ask').getBoundingClientRect(), d = document.querySelector('#lg-ask'); return Math.max(r.right - innerWidth, d.scrollWidth - d.clientWidth); })()"), 0)
            page.keyboard.press("Enter")
            self.assertEqual(page.locator("#lg-kept").count(), 0)

    def test_names_are_escaped(self):
        bad = "<img src=x onerror=window.hit=1>\"'&"
        self.server.add(ME, bad, [sale(0)])
        self.server.add(ME, "<b>two</b>")
        page = self.signed_in()
        page.click("[data-league=open] >> nth=0")
        page.wait_for_function("DraftApp.app.state.league.name.startsWith('<')")
        self.idle(page)
        self.server.touch(self.server.rows[0], picks=[sale(1)])
        self.server.touch(self.server.rows[1], picks=[sale(1)])
        self.sell(page, 2)
        page.wait_for_selector("#lg-choice")
        page.click("[data-league=mine]")
        self.idle(page)
        page.click("[data-league=duplicate]")
        page.click("[data-league=cancel]")
        page.click("[data-league=drop-kept]")
        self.assertEqual(page.locator("#leagues-card img, #lg-ask img, #league-bar img, #leagues-card b b").count(), 0)
        self.assertIsNone(page.evaluate("window.hit || null"))

    def test_no_auction_words_in_a_snake_draft(self):
        row = self.server.add(ME, "Snake", [[KEYS[0], 0, 0]], **self.snake("Snake"))
        page = self.signed_in(open_="Snake")
        seen = [self.card(page)]
        self.server.touch(row, picks=[[KEYS[3], 0, 0]])
        page.evaluate("DraftApp.app.state.league.name = 'Snake 2'; document.querySelector('[data-lg=name]').value = 'Snake 3'; document.querySelector('[data-lg=name]').dispatchEvent(new Event('change', { bubbles: true }))")
        page.wait_for_selector("#lg-choice")
        seen += [self.card(page), self.bar(page)]
        page.click("[data-league=mine]")
        self.idle(page)
        seen.append(self.card(page))
        page.click("[data-league=delete]")
        seen.append(page.inner_text("#lg-ask"))
        for text in seen:
            self.assertIsNone(AUCTION_WORDS.search(text), text)
            self.assertNotIn("\u2014", text)
        self.assertIn("1 pick", seen[1])

    def test_keyboard_reaches_everything_in_order(self):
        self.server.add(ME, "Home")
        self.server.add(ME, "Work")
        page = self.signed_in(open_="Home")
        page.focus("#lg-title")
        order = []
        for _ in range(6):
            page.keyboard.press("Tab")
            order.append(page.evaluate("document.activeElement.textContent"))
        self.assertEqual(order, ["Home", "Work", "New league", "Duplicate", "Delete", "Sign out"])
        page.focus("[data-league=open]:text-is('Work')")
        page.keyboard.press("Enter")
        page.wait_for_selector("#leagues-card [aria-pressed=true]:text-is('Work')")
        self.idle(page)
        self.assertEqual(page.evaluate("document.activeElement.textContent"), "Work")

    def test_the_page_ships_its_scripts(self):
        from pipelines.build_draft_page import PAGE_FILES
        html = (ROOT / "app/draft/index.html").read_text()
        order = [html.index(f'src="{n}"') for n in ("draft-core.js", "draft-account.js", "draft-leagues.js", "draft-app.js")]
        self.assertEqual(order, sorted(order))
        self.assertLessEqual({"draft-account.js", "draft-leagues.js"}, set(PAGE_FILES))
        outside = re.findall(r'(?:src|href)="(https?://[^"/]+)', html)
        self.assertEqual(set(outside), {"https://fonts.googleapis.com"})  # no third-party script


def load_tests(loader, _tests, _pattern):
    """Leagues' own tests, without the ones it inherits with the browser set-up."""
    own = [n for n in vars(Leagues) if n.startswith("test_")]
    return unittest.TestSuite(Leagues(n) for n in sorted(own))


if __name__ == "__main__":
    unittest.main()
