"""JEG-1907 (part 2): public site render crawl.

Requires dist-public/ to already exist (``make sync-public``). The PR gate runs this in
preview.yml's public build step, right after building it; it is not in tests/registry.

For each HTML page in config/public_build/manifest.json:
  1. Fulfill every request to a non-local origin with an empty 204 (hermetic).
     Track which external hosts were attempted and assert they are all on
     pipelines/public_privacy.py's ALLOWED_HOSTS — an unexpected third-party host
     still fails the test.
  2. No broken same-origin requests (HTTP >= 400 to the local server).
  3. No uncaught script error (a page that throws while loading is broken even when nothing is
     logged to the console) and no unexpected console errors.  Console errors from fulfilled-empty external
     requests (ERR_FAILED for the aborted body) are suppressed; any other error
     still fails.
  4. The fully rendered HTML (page.content() after JS runs) contains no banned
     source name (pp.banned_findings on the live DOM).  Using page.content() rather
     than innerText preserves HTML context (aria-atomic, slide-title attributes)
     that banned_findings relies on for its slide-counter skip conditions.

All four categories are collected before asserting, so none can hide another.

Also clicks every "Copy AI prompt" button and opens the address it copies (JEG-1812).

JEG-2161 adds the league the public site has no values for (3 QB): every page that shows values says so, and shows none of
the empty lists or untrue lines it had in their place. With an endpoint address (a test one, faked here) the same league
shows the endpoint's values, and an answer that is late, failing or for another week ends in a message, never in values.

Skipped when dist-public/ is absent or Playwright is unavailable; PUBLIC_BUILD_REQUIRED=1 (the
gate step) or RENDER_TESTS_REQUIRED=1 turns those skips into errors.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

from tests import _render_env  # noqa: E402
from tests._dist_server import serve  # noqa: E402

import public_privacy as pp  # noqa: E402
import build_public_site as bps  # noqa: E402

DIST_PUBLIC = ROOT / "dist-public"
SLEEPER_FX = ROOT / "tests" / "fixtures" / "sleeper"
SLEEPER_LEAGUE = "100000000000000001"
MANIFEST = bps.load_manifest()
HTML_PAGES = MANIFEST["pages"]  # ["index.html", "values.html", ...]

# JEG-2161. Each page that shows player values, with words it showed (or a part it left empty) for a league with no values.
VALUE_PAGES = {
    "values.html": "Player rank", "find.html": "rosters are not populated", "build.html": "No player added yet",
    "team.html": "0.0", "explore.html": "Add your league first", "partners.html": "No clear match yet",
    "waivers.html": "No available players entered", "learn.html": "could not be loaded",
}
# These load the engine for player names or settings and show no value. compare.html only forwards to values.html.
NO_VALUE_PAGES = {"settings.html", "connect.html", "teams.html", "compare.html"}
IN_GRID_CELL = "ppr-12-sf0-q1w2f1-b7"
NO_TABLE_TEXT = ("We do not have player values for this league setup: 12 teams, 3 QB, 2 RB, 2 WR, 1 TE, 1 FLEX, 7 bench. "
                 "Check your league settings")
LINK_NO_TABLE_TEXT = NO_TABLE_TEXT.removesuffix(" Check your league settings")   # a link's league: not the reader's settings
LINK_LEAGUE = "?scoring=ppr&teams=12&roster=QB3.RB2.WR2.TE1.FLEX1.SF0.BN7"
PRICED_LOW = "The last starters are priced low."
FAILED_TEXT = "The player values did not load. Reload the page to try again."
WORKING_TEXT = "Working out the numbers"
READY_TEXT = "The player values are ready."   # heard, not seen
NOTE = "[data-ddf-values-state]"
# The address build_public_site.py writes from manifest addresses.values_url, as the built engine file carries it.
VALUES_URL = "https://values.example.test/functions/v1/get-values-public"
SITE_VALUES_URL = MANIFEST["addresses"]["values_url"]   # the built site's own (JEG-2401)
BUILT_VALUES_URL = f'var VALUES_URL="{SITE_VALUES_URL or ""}"'
BUILT_LIMIT = "SERVER_LIMIT_MS=15e3"

# External hosts the public site is allowed to contact.  Taken verbatim from
# pipelines/public_privacy.py ALLOWED_HOSTS (the checker uses the same set).
ALLOWED_HOSTS: frozenset[str] = pp.ALLOWED_HOSTS

# UI counters that render as "N of M" but are not source counts (lead review 2026-12-17).
# Slide-step labels are dropped from the DOM text before scanning (SLIDE_STEP_SELECTOR).
# Three exact shapes are cut before scanning: the slide dots' aria-labels ("Go to step 1 of 3"),
# and Explore's progress lines ("0 of 0 evaluating", "2 of 12 rosters entered").
# Anything else shaped "N of M" in rendered text is still a finding.
SLIDE_STEP_SELECTOR = ".slide-step"
_UI_COUNTER_RE = re.compile(r"\bGo to step \d+ of \d+\b|\b\d+ of \d+ (?:evaluating|rosters entered)\b")


def _unavailable(reason: str) -> Exception:
    if os.environ.get("PUBLIC_BUILD_REQUIRED") == "1":
        return RuntimeError(f"public crawl cannot run (PUBLIC_BUILD_REQUIRED=1): {reason}")
    return _render_env.unavailable(reason)


def _require_public_dir() -> Path:
    """Return dist-public/ or raise _unavailable() if it is not ready."""
    if DIST_PUBLIC.is_dir() and (DIST_PUBLIC / "index.html").exists():
        return DIST_PUBLIC
    raise _unavailable(
        "dist-public/ is not built (run 'make sync-public' first)"
    )


class PublicSiteRenderCrawlTest(unittest.TestCase):
    """Playwright render crawl: every public HTML page passes the privacy check."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.pub = _require_public_dir()
        except (unittest.SkipTest, RuntimeError):
            raise
        except Exception as exc:
            raise _unavailable(f"dist-public not available: {exc}") from exc

        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _unavailable(f"Playwright not available: {exc}") from exc

        cls._srv = serve(cls.pub)
        cls.base = cls._srv.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(
                args=_render_env.HERMETIC_ARGS,
                executable_path=_render_env.chromium_executable(),
            )
        except PlaywrightError as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._srv.__exit__(None, None, None)
            raise _unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "browser"):
            cls.browser.close()
        if hasattr(cls, "_pwcm"):
            cls._pwcm.__exit__(None, None, None)
        if hasattr(cls, "_srv"):
            cls._srv.__exit__(None, None, None)

    def _crawl_page(self, page_name: str):
        """Return (console_errors, broken_requests, external_hosts, privacy_findings)."""
        from playwright.sync_api import Error as PlaywrightError

        console_errors: list[str] = []
        broken_requests: list[str] = []
        external_hosts: list[str] = []

        context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        try:
            context.on(
                "console",
                lambda msg: console_errors.append(f"{page_name}: {msg.type} {msg.text}")
                if msg.type == "error" else None,
            )
            page = context.new_page()
            page.on("pageerror", lambda exc: console_errors.append(f"{page_name}: uncaught {exc}"))

            # Fulfill every non-local request with an empty 204.  Using fulfill instead
            # of abort avoids "Failed to load resource: net::ERR_FAILED" console errors
            # (which don't include the URL in msg.text, making them hard to filter).
            # Record the host for the ALLOWED_HOSTS assertion below.
            def _handle_route(route):
                url = route.request.url
                host = urlparse(url).hostname or ""
                if host and host not in ("127.0.0.1", "localhost"):
                    external_hosts.append(host)
                    route.fulfill(status=204, body=b"")
                else:
                    route.continue_()

            page.route("**/*", _handle_route)

            # Track broken same-origin responses (after routing, only local ones remain).
            def _on_response(resp):
                try:
                    if self.base in resp.url and resp.status >= 400:
                        broken_requests.append(
                            f"{page_name}: HTTP {resp.status} {resp.url.replace(self.base, '')}"
                        )
                except Exception:
                    pass

            page.on("response", _on_response)

            try:
                page.goto(f"{self.base}/{page_name}", wait_until="load", timeout=30000)
                page.wait_for_timeout(300)
            except PlaywrightError as exc:
                return [f"{page_name}: page load error: {exc}"], [], [], []

            # Get visible text for the privacy check.  We use innerText so we see
            # exactly what a human (and a search engine) sees after JS runs.
            # DOM_TEXT_DUMP adds title + alt/aria-label attributes that innerText misses.
            try:
                visible_text = page.evaluate(
                    "() => {"
                    "  const attrs = ['alt','aria-label','placeholder','title','value'];"
                    "  const body = document.body ? document.body.cloneNode(true) : null;"
                    "  if (body) { body.querySelectorAll('" + SLIDE_STEP_SELECTOR + "').forEach(e => e.remove());"
                    "    document.documentElement.appendChild(body); }"
                    "  const parts = [document.title, body ? body.innerText : ''];"
                    "  if (body) body.remove();"
                    "  document.querySelectorAll('['+attrs.join('],[') +']').forEach(el => {"
                    "    attrs.forEach(a => { const v = el.getAttribute(a); if (v) parts.push(v); });"
                    "  });"
                    "  return parts.join('\\n');"
                    "}"
                )
            except PlaywrightError as exc:
                # Unread text is not clean text.
                console_errors.append(f"{page_name}: could not read the rendered text: {exc}")
                visible_text = ""

            raw_findings = pp.banned_findings(f"render:{page_name}", _UI_COUNTER_RE.sub("", visible_text))
            privacy_findings = list(raw_findings)
        finally:
            context.close()

        return console_errors, broken_requests, external_hosts, privacy_findings

    def test_crawl_reports_a_page_that_throws(self):
        """An uncaught exception is not a console message, so it needs its own listener."""
        with tempfile.TemporaryDirectory() as tmp:
            for name, script in (("throws", 'document.getElementById("gone").value;'), ("clean", "var ok = 1;")):
                (Path(tmp) / f"{name}.html").write_text(
                    f"<!DOCTYPE html><html><head><title>T</title><link rel='icon' href='data:,'></head>"
                    f"<body><p>Hi</p><script>{script}</script></body></html>", encoding="utf-8")
            with serve(Path(tmp)) as base:
                self.base = base
                try:
                    self.assertIn("uncaught", " ".join(self._crawl_page("throws.html")[0]))
                    self.assertEqual(self._crawl_page("clean.html"), ([], [], [], []))
                finally:
                    del self.base

    def test_copy_ai_prompt_address_opens(self):
        """JEG-1812: every "Copy AI prompt" button copies an address that opens and carries the prompt without scripts."""
        clicked = []
        for page_name in HTML_PAGES:
            if 'id="copy-ai-line"' not in (self.pub / page_name).read_text(encoding="utf-8"):
                continue
            clicked.append(page_name)
            with self.subTest(page=page_name):
                context = self.browser.new_context(viewport={"width": 1280, "height": 900})
                try:
                    page = context.new_page()
                    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(self.base)
                               else route.fulfill(status=204, body=b""))
                    page.goto(f"{self.base}/{page_name}", wait_until="load", timeout=30000)
                    page.evaluate("() => { window.__copied = null; DDF.copyText = t => { window.__copied = t; }; }")
                    page.locator("#copy-ai-line").click()
                    url = re.search(r"https?://\S+", page.evaluate("() => window.__copied")).group(0)
                    self.assertEqual(url, f"{self.base}/ai-instructions.html")
                    answer = context.request.get(url)
                    self.assertEqual(answer.status, 200)
                    self.assertIn("STEP 0 - CONNECT THE DDF TOOL", bps.SCRIPT_OR_STYLE.sub("", answer.text()))
                finally:
                    context.close()
        self.assertEqual(sorted(clicked), ["ai.html", "connect.html", "find.html", "index.html", "values.html"])

    def test_ai_band_is_never_squeezed(self):
        """JEG-1812: the "Copy the full prompt" note is a line under the AI band's row, never a squeezed column in it,
        and the intro text keeps a readable width. Just above the shared 900 px breakpoint (901 to about 970 px) it
        is still 130 to 200 px wide on all four pages, so no width there is listed."""
        for page_name in ("connect.html", "find.html", "index.html", "values.html"):
            for width in (1280, 1024, 900, 820, 768, 700, 600, 375):
                with self.subTest(page=page_name, width=width):
                    context = self.browser.new_context(viewport={"width": width, "height": 900})
                    try:
                        page = context.new_page()
                        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(self.base)
                                   else route.fulfill(status=204, body=b""))
                        page.goto(f"{self.base}/{page_name}", wait_until="load", timeout=30000)
                        box = page.evaluate("""() => { const r = s => document.querySelector(s).getBoundingClientRect();
                            const note = r('.copy-full-note'), row = r('.aiband .ai-in');
                            return {gap: note.top - row.bottom, note: note.width, row: row.width,
                                    intro: r('.aiband .ai-in > p').width}; }""")
                        self.assertGreaterEqual(box["gap"], 0, box)
                        self.assertGreater(box["note"], box["row"] / 2, box)
                        self.assertGreaterEqual(box["intro"], 200, box)
                    finally:
                        context.close()

    def test_all_pages_pass(self):
        """Every public HTML page loads without errors, broken assets, or banned text."""
        all_console: list[str] = []
        all_broken: list[str] = []
        all_external: list[str] = []
        all_privacy: list[str] = []

        for page_name in HTML_PAGES:
            console, broken, external, privacy = self._crawl_page(page_name)
            all_console.extend(console)
            all_broken.extend(broken)
            all_external.extend(external)
            all_privacy.extend(privacy)

        # All external hosts must be on the allowed list.
        unexpected = sorted({h for h in all_external if h not in ALLOWED_HOSTS})

        # Collect all failures before asserting so no category can hide another.
        failures: list[str] = []
        if all_console:
            failures.append("console errors:\n  " + "\n  ".join(all_console))
        if all_broken:
            failures.append("broken same-origin requests:\n  " + "\n  ".join(all_broken))
        if unexpected:
            failures.append(
                "unexpected external hosts (add to ALLOWED_HOSTS if intentional):\n  "
                + "\n  ".join(unexpected)
            )
        if all_privacy:
            failures.append("privacy findings in rendered text:\n  " + "\n  ".join(all_privacy))

        self.assertFalse(failures, "\n\n".join(failures))

    def test_sleeper_league_imports(self):
        """JEG-2157: a Sleeper league ID loads on the public connect page (Sleeper faked).

        sleeper-import.js turns Sleeper's player ids into names with sleeper-players.json, read only when a league is
        imported, so the page crawl cannot see that file missing.
        """
        answers = {f"league/{SLEEPER_LEAGUE}": "league.json", f"league/{SLEEPER_LEAGUE}/users": "users.json",
                   f"league/{SLEEPER_LEAGUE}/rosters": "rosters.json", "state/nfl": "state.json"}
        broken: list[str] = []
        errors: list[str] = []
        context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        try:
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("response", lambda r: broken.append(f"HTTP {r.status} {r.url.replace(self.base, '')}")
                    if r.url.startswith(self.base) and r.status >= 400 else None)

            def _external(route):
                url = route.request.url
                name = answers.get(url.split("/v1/", 1)[1]) if url.startswith("https://api.sleeper.app/v1/") else None
                if name is None:
                    return route.fulfill(status=204, body=b"")
                route.fulfill(status=200, body=(SLEEPER_FX / name).read_text(encoding="utf-8"),
                              content_type="application/json", headers={"Access-Control-Allow-Origin": "*"})

            page.route(lambda url: not url.startswith(self.base), _external)
            page.goto(f"{self.base}/connect.html", wait_until="load", timeout=30000)
            page.wait_for_function("() => window.DDF && DDF.sleeper && DDF.leaguePaste", timeout=30000)
            page.click("[data-provider=sleeper]")
            page.fill("#league-ref", SLEEPER_LEAGUE)
            page.click("#get-link")
            page.wait_for_function(
                "() => !document.getElementById('recognized').hidden"
                " || document.getElementById('link-result').classList.contains('is-error')", timeout=30000)
            self.assertEqual(broken, [], "a file the import reads is not in dist-public")
            self.assertTrue(page.is_visible("#recognized"), page.text_content("#link-result"))
            self.assertEqual(page.text_content("#recognition-title"), "Here's what we read from Sleeper")
            kept = page.evaluate("JSON.parse(sessionStorage.getItem('ddf:pasted'))")
            rosters = json.loads((SLEEPER_FX / "rosters.json").read_text(encoding="utf-8"))
            self.assertEqual((kept["source"], kept["leagueId"], len(kept["teams"])),
                             ("sleeper", SLEEPER_LEAGUE, len(rosters)))
            stars = ["Josh Allen", "Patrick Mahomes", "Lamar Jackson", "Jared Goff"]   # one per fixture roster, in order
            for team, star in zip(kept["teams"], stars):
                self.assertIn(star, json.dumps(team["players"]), f"{team['name']}: ids were not turned into names")
            self.assertEqual(errors, [])
        finally:
            context.close()

    def test_sleeper_players_file_is_names_only(self):
        """The id table carries name, position and team for each player and no value."""
        data = json.loads((self.pub / "sleeper-players.json").read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"v", "pulled_at", "p"})
        self.assertGreater(len(data["p"]), 1000)
        odd = {k: v for k, v in data["p"].items()
               if not (k.isalnum() and len(v) == 3 and all(isinstance(x, str) for x in v) and v[0]
                       and re.fullmatch(r"[A-Z/]{0,5}", v[1]) and re.fullmatch(r"[A-Z]{0,3}", v[2]))}
        self.assertEqual(odd, {})

    # ---- JEG-2161: a league with no values ----

    def _open(self, name: str, *, qb: int = 3, width: int = 1280, server: str | None = None, break_file: str | None = None,
              endpoint=None, limit_ms: int | None = None, link: str = "", hold: str | None = None, scoring: str = "ppr",
              block: str | None = None, saved: bool = True):
        """Open a page with a saved 12-team league (rosters included) that starts `qb` QBs. `server` is a JS function
        standing in for DDF.publicServer.cell; `break_file` is a data file that answers 503. `endpoint` gives the built
        engine file the address VALUES_URL and is a Playwright route handler answering there; `limit_ms` shortens the
        page's wait for it. `link` is a league in the address, as a shared Learn link has it. `hold` is a data file whose
        requests wait in `page.held`; `block` a script that never loads; saved=False: no league. `page.asked` lists every request that left the site."""
        cell = json.loads((self.pub / "data" / f"{IN_GRID_CELL}.json").read_text(encoding="utf-8"))
        people = {r[0]: r for r in json.loads((self.pub / "data" / "players.json").read_text(encoding="utf-8"))["rows"]}
        best = [r[0] for r in sorted(cell["rows"], key=lambda r: -(r[1] or 0))][:180]
        teams = [{"id": f"t{i}", "name": f"Team {i + 1}", "entries": [
            {"key": int(k), "name": people[k][1], "pos": people[k][2]} for k in best[i::12]]} for i in range(12)]
        stored = {
            "ddf.v2.league-settings": {"v": 1, "scoring": scoring, "teams": 12, "roster": {
                "QB": qb, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "SUPERFLEX": 0, "BENCH": 7, "K": 1, "DST": 1}},
            "ddf.v2.workspaces": {"v": 1, "activeId": "w", "workspaces": [
                {"id": "w", "name": "L", "myTeamId": "t0", "teams": teams}]},
        }
        if not saved:
            del stored["ddf.v2.workspaces"]
        context = self.browser.new_context(viewport={"width": width, "height": 900})
        self.addCleanup(context.close)
        page = context.new_page()
        page.add_init_script("Object.entries(%s).forEach(([k, v]) => localStorage.setItem(k, JSON.stringify(v)));"
                             % json.dumps(stored))
        if server:
            page.add_init_script("window.DDF = {publicServer: {cell: %s, agreement: () => Promise.resolve(null)}};" % server)
        page.asked, page.held = [], []

        def _outside(route):
            page.asked.append(route.request.url)
            if endpoint and route.request.url.startswith(VALUES_URL + "?"):
                return endpoint(route)
            if SITE_VALUES_URL and route.request.url.startswith(SITE_VALUES_URL + "?"):   # no endpoint given: it prices no league
                return self._reply(400, {"error": "x", "code": "invalid_request"})(route)
            route.fulfill(status=204, body=b"")
        page.route(lambda url: not url.startswith(self.base), _outside)
        if endpoint:
            js = (self.pub / "ddf-engine-public.js").read_text(encoding="utf-8")
            self.assertEqual((js.count(BUILT_VALUES_URL), js.count(BUILT_LIMIT)), (1, 1))
            js = js.replace(BUILT_VALUES_URL, f'var VALUES_URL="{VALUES_URL}"')
            js = js.replace(BUILT_LIMIT, f"SERVER_LIMIT_MS={limit_ms}") if limit_ms else js
            page.route(lambda url: "/ddf-engine-public.js" in url,
                       lambda route: route.fulfill(status=200, body=js, content_type="text/javascript"))
        if break_file:
            page.route(lambda url: f"/data/{break_file}" in url, lambda route: route.fulfill(status=503, body=b""))
        if block:
            page.route(lambda url: f"/{block}" in url, lambda route: route.abort())
        if hold:
            page.route(lambda url: f"/data/{hold}" in url, lambda route: page.held.append(route))
        page.goto(f"{self.base}/{name}" + ("#numbers/trace" + link if name == "learn.html" else ""), wait_until="load", timeout=30000)
        return page

    def _wait_note(self, page, text: str):
        """Wait for the message, then return it as it reads on the page."""
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        try:
            page.wait_for_function(
                "([q, t]) => { const e = document.querySelector(q); return e && e.textContent.trim() === t; }",
                arg=[NOTE, text], timeout=10000)
        except PlaywrightTimeout:
            self.fail(f"{page.url}: no message {text!r}; it has {page.locator(NOTE).all_text_contents()}")
        self.assertTrue(page.is_visible(NOTE), page.url)

    def test_every_value_page_has_a_message_place(self):
        """A page that loads the engine either has the message element, empty and announced, or shows no value."""
        engine = {n for n in HTML_PAGES if "ddf-engine-public.js" in (self.pub / n).read_text(encoding="utf-8")}
        self.assertEqual(engine - NO_VALUE_PAGES, set(VALUE_PAGES))
        for name in VALUE_PAGES:
            html = (self.pub / name).read_text(encoding="utf-8")
            self.assertEqual(len(re.findall(r'<p data-ddf-values-state(?:="unavailable")? role="status"></p>', html)), 1, name)

    def test_values_ranks_come_back_after_a_search_or_a_filter(self):
        """JEG-2215, on the public page."""
        from tests.test_jeg2215_values_range_render import check_range
        for width in (1280, 375):
            with self.subTest(width=width):
                page = self._open("values.html", qb=1, width=width)
                check_range(self, page)
                page.context.close()

    def test_values_a_search_has_a_range_of_its_own(self):
        """JEG-2227, on the public page."""
        from tests.test_jeg2215_values_range_render import check_pinch, check_search_range
        for check in (check_search_range, check_pinch):
            for width in (1280, 375):
                with self.subTest(check=check.__name__, width=width):
                    page = self._open("values.html", qb=1, width=width)
                    check(self, page)
                    page.context.close()

    def test_no_values_message(self):
        """A 3-QB league the server does not answer for: every value page says so and drops what it cannot fill."""
        for name, gone in VALUE_PAGES.items():
            for width in (1280, 375):
                with self.subTest(page=name, width=width):
                    page = self._open(name, width=width)
                    self._wait_note(page, NO_TABLE_TEXT)
                    self.assertEqual(page.get_attribute(f"{NOTE} a", "href"), "settings.html")
                    text = page.inner_text("body")
                    self.assertNotIn(gone.lower(), text.lower())
                    self.assertEqual(pp.banned_findings(f"render:{name}", _UI_COUNTER_RE.sub("", page.inner_text("main"))), [])
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth - innerWidth"), 0, "scrolls sideways")
                    page.context.close()

    def test_priced_league_shows_no_message(self):
        """The same league with 1 QB is in the grid: values, no message, nothing hidden."""
        for name in VALUE_PAGES:
            with self.subTest(page=name):
                page = self._open(name, qb=1)
                page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state === 'ready'", timeout=15000)
                page.wait_for_timeout(500)   # past the wait before the working line
                self.assertIn(page.text_content(NOTE), ("", READY_TEXT))   # a load slower than 400 ms showed the working line
                self.assertLessEqual(page.evaluate("q => document.querySelector(q).getBoundingClientRect().height", NOTE), 1)
                self.assertFalse(page.evaluate("document.documentElement.hasAttribute('data-ddf-no-values')"))
                page.context.close()

    def test_working_then_values(self):
        """The working line shows while the server has not answered, then its values replace the line, which says so once."""
        cell = (self.pub / "data" / f"{IN_GRID_CELL}.json").read_text(encoding="utf-8")
        server = "() => new Promise(done => { window.answerCell = () => done(%s); })" % cell
        page = self._open("values.html", server=server)
        self._wait_note(page, WORKING_TEXT)
        self.assertFalse(page.is_visible("#panel-chart"))
        page.evaluate("answerCell()")
        page.wait_for_selector("#panel-chart", state="visible", timeout=10000)
        page.wait_for_function("() => document.querySelectorAll('#panel-chart tbody tr').length > 20", timeout=10000)
        self.assertGreater(page.evaluate("document.querySelector('#vchart').getBoundingClientRect().width"), 300)
        self.assertEqual(page.text_content(NOTE), READY_TEXT)
        self.assertLessEqual(page.evaluate("q => document.querySelector(q).getBoundingClientRect().width", NOTE), 1)
        page.context.close()

    def test_changing_settings_on_values(self):
        """Values, Customize: to 3 QB and back. Nothing claims new values while there are none, and they return."""
        page = self._open("values.html", qb=1)
        page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state === 'ready'", timeout=15000)
        slot = "() => { const i = document.getElementById('slot-QB'); i.value = %d; i.dispatchEvent(new Event('input', {bubbles: true})); }"
        page.evaluate(slot % 3)
        self._wait_note(page, NO_TABLE_TEXT)
        self.assertEqual(page.text_content("#set-status"), "QB slots updated.")
        page.evaluate(slot % 1)
        page.wait_for_selector("#panel-chart", state="visible", timeout=10000)
        page.wait_for_function("() => document.querySelectorAll('#panel-chart tbody tr').length > 20", timeout=10000)
        page.context.close()

    def test_a_message_is_announced_once(self):
        """The engine reports 'working' again when it moves from the grid file to the league's own; the words change once."""
        page = self._open("values.html", server="() => new Promise(() => {})")
        self._wait_note(page, WORKING_TEXT)
        writes = page.evaluate("""q => new Promise(done => {
            const el = document.querySelector(q); let n = 0;
            new MutationObserver(list => { n += list.length; }).observe(el, {childList: true, characterData: true, subtree: true});
            window.dispatchEvent(new CustomEvent('ddf-values-state', {detail: DDF.engine.status()}));
            setTimeout(() => done(n), 800); })""", NOTE)
        self.assertEqual(writes, 0)
        page.context.close()

    def test_values_that_do_not_load(self):
        """A failed file or server is not blamed on the league."""
        for name in ("values.html", "learn.html"):
            for broken in ("grid.json", f"{IN_GRID_CELL}.json"):
                with self.subTest(page=name, broken=broken):
                    page = self._open(name, qb=1, break_file=broken)
                    self._wait_note(page, FAILED_TEXT)
                    page.context.close()
        page = self._open("values.html", server="() => Promise.reject(new Error('down'))")
        self._wait_note(page, FAILED_TEXT)
        page.context.close()

    def test_a_reader_with_a_league_is_not_told_to_add_one(self):
        """JEG-2211: Team, Pick players and Pick trading partners when the values do not load, or come late."""
        from tests.test_jeg2211_team_values_fail_render import FAILED, PAGES, SAID, WHOLE
        shown = "() => document.querySelector('.ddf-actionbar__sum').innerText.trim()"
        for name in PAGES:
            for broken in ("grid.json", "players.json"):
                with self.subTest(page=name, broken=broken):
                    page = self._open(name, qb=1, width=375, break_file=broken)
                    self._until(page, lambda: page.evaluate(SAID) == "failed", "it does not say the values did not load")
                    self.assertNotRegex(page.inner_text("main"), "(?i)add your league")
                    notes = [q for q in (NOTE, "#no-league", "#values-fail-note") if page.locator(q).count() and page.is_visible(q)]
                    self.assertEqual(notes, ["#values-fail-note" if name == "team.html" else NOTE], "said once")
                    if name == "partners.html":
                        page.evaluate("document.getElementById('waivers-switch').click()")   # hidden without values
                    self.assertEqual(page.evaluate(shown), FAILED if name == "team.html" else FAILED_TEXT)
                    page.context.close()
            with self.subTest(page=name, league=None):
                page = self._open(name, qb=1, break_file="grid.json", saved=False)
                self._until(page, lambda: page.is_visible("#no-league a[href='connect.html']"), "it does not say to add a league")
                page.context.close()
            with self.subTest(page=name, late=True):
                normal, late = self._open(name, qb=1), self._open(name, qb=1, hold="grid.json")
                self._until(late, lambda: late.held, "nothing was asked for")
                late.wait_for_timeout(1000)
                self.assertIsNone(late.evaluate(SAID), "no message while the file is on its way")
                late.held[0].continue_()
                for page in (normal, late):
                    page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state === 'ready' && !!DDF.league.current()", timeout=15000)
                    page.wait_for_timeout(1500)
                drop = "The player values are ready."   # for screen readers, after a wait
                lines = [[x for x in p.evaluate(WHOLE) if drop not in x and "data-ddf-values-state" not in x] for p in (normal, late)]
                self.assertEqual(lines[1], lines[0])
                normal.context.close()
                late.context.close()

    def test_build_a_trade_never_tells_a_reader_with_a_league_to_add_it(self):
        """JEG-2222: while the values load, when they do not, and when they come late."""
        from tests.test_jeg2211_team_values_fail_render import WHOLE
        from tests.test_jeg2222_build_trade_load_render import ASKS, CARDS, LIVE, SHOWN_CARDS
        for broken in ("grid.json", "players.json"):
            with self.subTest(broken=broken):
                page = self._open("build.html", qb=1, width=375, break_file=broken)
                self._wait_note(page, FAILED_TEXT)
                self.assertEqual(page.evaluate(ASKS), [])
                page.context.close()
        with self.subTest(late=True):
            normal, late = self._open("build.html", qb=1), self._open("build.html", qb=1, hold="grid.json")
            self._until(late, lambda: late.held and late.evaluate("!!window.DDFBuild"), "the page never asked for its values")
            self.assertEqual(late.evaluate(ASKS), [], "told to add a league while the values load")
            self._until(late, lambda: late.inner_text(NOTE).strip(), "it never says that it is loading")
            self.assertEqual(late.evaluate(ASKS), [])
            late.held[0].continue_()

            def lines(p):   # the line for screen readers says once that the values are ready, after a wait
                return [x for x in p.evaluate(WHOLE) if "The player values are ready." not in x and "data-ddf-values-state" not in x]
            for p in (normal, late):
                self._until(p, lambda p=p: p.evaluate(LIVE), "the page never started")
            for _ in range(200):
                if lines(late) == lines(normal):
                    break
                late.wait_for_timeout(100)
            self.assertEqual(lines(late), lines(normal))
        with self.subTest(league=None):   # as it was: the page asks for a league from the start
            page = self._open("build.html", qb=1, hold="grid.json", saved=False)
            self._until(page, lambda: page.held and page.evaluate(SHOWN_CARDS), "it does not ask for a league")
            self.assertEqual(page.evaluate(SHOWN_CARDS), CARDS)
            page.held[0].abort()
            page.context.close()

    def test_build_a_trade_controls_while_the_values_are_missing(self):
        """JEG-2224: no control throws, what the reader did during the wait is kept, the cards follow the league."""
        from tests import test_jeg2224_build_controls_render as steps
        for saved in (True, False):
            with self.subTest("no control throws", league=saved):
                page = self._open("build.html", qb=1, break_file="grid.json", saved=saved)
                thrown = []
                page.on("pageerror", lambda e: thrown.append(str(e)))
                self._wait_note(page, FAILED_TEXT)
                self.assertGreater(page.evaluate(steps.USE_ALL), 15)
                self.assertEqual(thrown, [])
                page.context.close()
            with self.subTest("the choices are kept", league=saved):
                page = self._open("build.html", qb=1, hold="grid.json", saved=saved)
                self._until(page, lambda: page.held and page.evaluate(steps.SCRIPT), "the page never asked for its values")
                steps.choose(page)
                page.held[0].continue_()
                self._until(page, lambda: page.evaluate(steps.LIVE), "the page never started")
                steps.check_chosen(self, page)
                page.context.close()
        with self.subTest("a choice wins over the view of a chat link"):
            page = self._open("ai.html", qb=1, saved=False)
            self._until(page, lambda: page.evaluate("!!DDF.link && !!DDF.link.table(1)"), "the link code never came")
            link = page.evaluate(steps.TOKEN, steps.PICKUP)
            page.context.close()
            page = self._open("build.html" + link, qb=1, hold="grid.json", saved=False)
            self._until(page, lambda: page.held and page.evaluate(steps.SCRIPT + " && !!DDF.leagueMeta.info()"), "the link was never read")
            page.evaluate(steps.CLICK, "[data-pick-kind=trade]")
            page.held[0].continue_()
            self._until(page, lambda: page.evaluate(steps.LIVE), "the page never started")
            self.assertEqual(page.evaluate(steps.PRESSED, "[data-pick-kind=trade]"), "true")
            page.context.close()
        page = self._open("ai.html", qb=1, saved=False)
        self._until(page, lambda: page.evaluate("!!DDF.link && !!DDF.link.table(1)"), "the link code never came")
        chat = page.evaluate(steps.TOKEN, steps.CHAT)
        page.context.close()

        @contextlib.contextmanager
        def opened(address, kept, kind):
            page = self._open("ai.html", qb=1, saved=bool(kind))
            if kept:
                page.evaluate(steps.REMEMBER, kept)
            page.route(lambda url: "/data/grid.json" in url, lambda route: page.held.append(route))
            page.goto(page.url.replace("ai.html", "build.html" + address), wait_until="load")
            self._until(page, lambda: page.held and page.evaluate(steps.SCRIPT), "the page never asked for its values")
            yield page
            page.context.close()

        def start(page):
            page.held[0].continue_()
            self._until(page, lambda: page.evaluate(steps.LIVE), "the page never started")

        steps.check_links(self, chat, opened, start)
        with self.subTest("a league from another tab"):
            page = self._open("build.html", qb=1, hold="grid.json", saved=False)
            self._until(page, lambda: page.held and page.evaluate(steps.ASKING) == steps.ALL_ASK, "it does not ask for a league")
            tab = page.context.new_page()
            tab.goto(page.url.replace("build.html", "ai.html"), wait_until="load")
            key, value = steps.league("saved")[1:]
            for stored, asking in ((value, []), (None, steps.ALL_ASK)):
                tab.evaluate(steps.OTHER_TAB, [key, stored])
                self._until(page, lambda asking=asking: page.evaluate(steps.ASKING) == asking, "the cards stay as they were")
            page.held[0].abort()
            page.context.close()

    def test_build_a_trade_remembers_add_to_my_roster(self):
        """JEG-2225: clicked while the values are missing, the players are added when they come; also by a reload after a failure."""
        from tests import test_jeg2225_roster_click_render as steps
        for name, during, want in steps.DURING:
            with self.subTest(name):
                page = self._open("build.html", qb=1, hold="grid.json", saved=False)
                self._until(page, lambda: page.held and page.evaluate(f"{steps.SCRIPT} && {steps.SHOWN}"), "the page never asked for its values")
                during(page)
                page.held[0].continue_()
                self._until(page, lambda: page.evaluate(steps.LIVE), "the page never started")
                self.assertEqual(page.evaluate(steps.STATE), want)
                page.context.close()
        with self.subTest("the values do not load, then a reload"):
            page = self._open("build.html", qb=1, break_file="grid.json", saved=False)
            self._wait_note(page, FAILED_TEXT)
            steps.paste(page, steps.ONE)
            self.assertEqual([page.evaluate(steps.SAYS), page.evaluate(steps.TEXT)], [steps.ENGINE_FAILED, steps.ONE])
            self.assertTrue(page.is_visible(NOTE), "this build hides the page's parts and shows its own message")
            page.unroute_all()
            page.route(lambda url: not url.startswith(self.base), lambda route: route.fulfill(status=204, body=b""))
            page.reload(wait_until="load")
            self._until(page, lambda: page.evaluate(steps.LIVE), "the page never started")
            self.assertEqual(page.evaluate(steps.STATE), steps.result([steps.ONE], "1 player added to your roster."))
            page.context.close()

    def test_no_element_of_a_page_shows_when_it_is_marked_hidden(self):
        """JEG-2223, on the public pages."""
        from tests.test_jeg2222_build_trade_load_render import STILL_SHOWN
        for name in HTML_PAGES:
            if "styles.css" not in (self.pub / name).read_text(encoding="utf-8"):
                continue
            with self.subTest(page=name):
                page = self._open(name, qb=1)
                self.assertEqual(page.evaluate(STILL_SHOWN), [])
                page.context.close()

    # ---- JEG-2161: the endpoint's values for a league outside the grid ----

    def _table(self, **changes) -> tuple[dict, str]:
        """A 3-QB table as the endpoint sends it (the shipped cell with its best QB at 99.9), and that QB's name."""
        doc = json.loads((self.pub / "data" / f"{IN_GRID_CELL}.json").read_text(encoding="utf-8"))
        people = {r[0]: r for r in json.loads((self.pub / "data" / "players.json").read_text(encoding="utf-8"))["rows"]}
        qb = next(r for r in doc["rows"] if people[r[0]][2] == "QB")
        rows = [[qb[0], 99.9, *qb[2:]], *(r for r in doc["rows"] if r is not qb)]
        return {**doc, "cell": "ppr-12-sf0-q3w2f1-b7", "rows": rows, **changes}, people[qb[0]][1]

    @staticmethod
    def _reply(status: int, body) -> object:
        return lambda route: route.fulfill(status=status, body=body if isinstance(body, str) else json.dumps(body),
                                           content_type="application/json", headers={"Access-Control-Allow-Origin": "*"})

    def _asked(self, page) -> list[dict]:
        return [dict(parse_qsl(urlparse(u).query)) for u in page.asked if u.startswith(VALUES_URL)]

    def test_values_from_the_endpoint(self):
        """A 3-QB league on every value page: one request, for that lineup, week and basis; its values, no message."""
        doc, name = self._table()
        grid = json.loads((self.pub / "data" / "grid.json").read_text(encoding="utf-8"))
        want = {"op": "cell", "scoring": "ppr", "teams": "12", "qb": "3", "rb": "2", "wr": "2", "te": "1", "flex": "1",
                "superflex": "0", "bench": "7", "week": str(grid["week"]), "ddf_basis": grid["ddf_basis"]}
        for page_name in VALUE_PAGES:
            with self.subTest(page=page_name):
                page = self._open(page_name, endpoint=self._reply(200, doc))
                page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state === 'ready'", timeout=15000)
                page.wait_for_timeout(300)
                self.assertEqual(self._asked(page), [want])
                self.assertEqual(page.evaluate("n => DDF.engine.players().find(p => p.n === n).ddf", name), 99.9)
                self.assertIn(page.text_content(NOTE), ("", "The player values are ready."))
                self.assertFalse(page.evaluate("document.documentElement.hasAttribute('data-ddf-no-values')"))
                if page_name == "values.html":
                    page.wait_for_function("n => [...document.querySelectorAll('#panel-chart tbody tr')].some("
                                           "r => r.textContent.includes(n) && r.textContent.includes('99.9'))", arg=name, timeout=10000)
                page.context.close()

    def test_no_request_while_there_is_no_address(self):
        """The build as it ships today (address null) asks no server about a league outside the grid."""
        if MANIFEST["addresses"]["values_url"]:
            self.skipTest("the address is set")
        page = self._open("values.html")
        self._wait_note(page, NO_TABLE_TEXT)
        page.wait_for_timeout(600)
        self.assertEqual([u for u in page.asked if urlparse(u).hostname not in ALLOWED_HOSTS], [])
        page.context.close()

    def test_endpoint_answers_that_are_not_values(self):
        """A league the endpoint does not price is about the league; anything else did not load. No player has a value."""
        doc, _ = self._table()
        cases = {
            "not a league it takes": (self._reply(400, {"error": "x", "code": "invalid_request"}), NO_TABLE_TEXT),
            "no usable table": (self._reply(422, {"error": "x", "code": "league_not_priced"}), NO_TABLE_TEXT),
            "refused, another week": (self._reply(409, {"error": "x", "code": "week_differs"}), FAILED_TEXT),
            "busy": (self._reply(429, {"error": "rate limited"}), FAILED_TEXT),
            "failing": (self._reply(500, {"error": "internal error"}), FAILED_TEXT),
            "unreachable": (lambda route: route.abort(), FAILED_TEXT),
            "a table for another week": (self._reply(200, {**doc, "week": doc["week"] - 1}), FAILED_TEXT),
            "not a table": (self._reply(200, {"players": []}), FAILED_TEXT),
            "not JSON": (self._reply(200, "<html>"), FAILED_TEXT),
        }
        for label, (endpoint, text) in cases.items():
            with self.subTest(label):
                page = self._open("values.html", endpoint=endpoint)
                self._wait_note(page, text)
                self.assertEqual(page.evaluate("DDF.engine.players().length"), 0)
                self.assertEqual(len(self._asked(page)), 1)
                page.context.close()

    def test_endpoint_that_never_answers(self):
        """The page says it is working, then that the values did not load. It does not wait for good."""
        held = []
        page = self._open("values.html", endpoint=held.append, limit_ms=2500)
        self._wait_note(page, WORKING_TEXT)
        self._wait_note(page, FAILED_TEXT)
        self.assertEqual(len(held), 1)
        held[0].abort()
        page.context.close()

    def test_lineup_changed_spot_by_spot(self):
        """Only the lineup the reader stops on is asked for; kickers and defenses ask for nothing."""
        doc, _ = self._table()
        page = self._open("values.html", qb=1, endpoint=self._reply(200, doc))
        page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state === 'ready'", timeout=15000)
        for rb in (3, 4, 5):   # as fast as a reader taps a stepper
            page.evaluate("RB => { DDF.engine.apply({roster: {RB}}); }", rb)
            page.wait_for_timeout(100)
        page.wait_for_function("() => DDF.engine.status().state === 'ready'", timeout=10000)
        page.evaluate("() => DDF.engine.apply({roster: {K: 0, DST: 0}})")
        page.wait_for_timeout(600)
        self.assertEqual([a["rb"] for a in self._asked(page)], ["5"])
        self.assertEqual(page.evaluate("DDF.engine.status().state"), "ready")
        page.context.close()

    def test_learn_recovers_from_a_league_with_no_values(self):
        """Learn: a link to a league with no values, then back to the priced one, shows its numbers again."""
        page = self._open("learn.html", qb=1)
        page.wait_for_function("() => document.getElementById('tr-name').textContent", timeout=15000)
        priced = page.evaluate("location.hash")
        self.assertIn("QB1", priced)
        page.evaluate("h => { location.hash = h; }", priced.replace("QB1", "QB3"))
        self._wait_note(page, LINK_NO_TABLE_TEXT)
        self.assertFalse(page.is_visible("#nx-view-trace"))
        self.assertFalse(page.is_visible(".nx-snap"), "the head line names the league before this one")
        page.evaluate("h => { location.hash = h; }", priced)
        page.wait_for_selector("#nx-view-trace", state="visible", timeout=10000)
        self.assertFalse(page.is_visible("#nx-error"))
        self.assertTrue(page.text_content("#tr-big").strip())
        page.context.close()

    def test_shared_learn_link_without_values(self):
        """A link's league with no values: not the reader's settings to check, and Trace any number brings their own back."""
        down = self._reply(500, {"error": "internal error"})
        for label, endpoint, text in (("no address", None, LINK_NO_TABLE_TEXT), ("not priced", self._reply(422, {}), LINK_NO_TABLE_TEXT),
                                      ("no answer", down, FAILED_TEXT)):
            with self.subTest(label):
                page = self._open("learn.html", qb=1, link=LINK_LEAGUE, endpoint=endpoint)
                self._wait_note(page, text)
                self.assertEqual(page.locator(f"{NOTE} a").count(), 0)
                page.click("#nx-tab-trace")
                page.wait_for_selector("#nx-view-trace", state="visible", timeout=10000)
                self.assertTrue(page.text_content("#tr-big").strip())
                self.assertIn("QB1", page.evaluate("location.hash"))
                self.assertEqual(page.evaluate("DDF.engine.settings().roster.QB"), 1)
                page.context.close()
        # The reader's own league, in a link or not, is theirs to check.
        page = self._open("learn.html", qb=3, link=LINK_LEAGUE)
        self._wait_note(page, NO_TABLE_TEXT)
        page.context.close()

    def test_shared_learn_link_with_values(self):
        """The same link once the endpoint answers: its league's values, and the reader's saved league is not changed."""
        doc, name = self._table()
        page = self._open("learn.html", qb=1, link=LINK_LEAGUE, endpoint=self._reply(200, doc))
        page.wait_for_function("n => document.getElementById('tr-name').textContent.includes(n)", arg=name, timeout=15000)
        self.assertIn("99.9", page.text_content("#tr-big"))
        self.assertEqual([a["qb"] for a in self._asked(page)], ["3"])
        self.assertEqual(page.evaluate("JSON.parse(localStorage.getItem('ddf.v2.league-settings')).roster.QB"), 1)
        page.context.close()

    def test_qb_pool_note_says_priced_only_with_values(self):
        """36 QB starters: the note says the last ones are priced low only while this league has values."""
        doc, _ = self._table()
        for name in ("settings.html", "values.html"):
            for endpoint, priced in ((None, False), (self._reply(500, {}), False), (self._reply(200, doc), True)):
                with self.subTest(page=name, priced=priced):
                    page = self._open(name, endpoint=endpoint)
                    page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state !== 'working'", timeout=15000)
                    page.wait_for_function("() => document.getElementById('qb-pool-note').textContent", timeout=10000)
                    page.wait_for_timeout(500)
                    note = page.text_content("#qb-pool-note")
                    self.assertIn("36 QB starters are needed (3 QB at 12 teams)", note)
                    self.assertEqual(PRICED_LOW in note, priced, note)
                    page.context.close()

    # ---- while a table is on its way (review of PR #2782) ----
    SAVED = "JSON.parse(localStorage.getItem('ddf.v2.league-settings'))"
    CONTINUE = ".ddf-actionbar__next"   # the one on screen; it clicks #finish-setup
    LEAGUE_FORM = "() => document.getElementById('lineup-qb').value === '%s' && document.getElementById('scoring').value === '%s'"

    def _settings(self, **kw):
        """League settings, staying on the page after Continue so what was saved can be read."""
        page = self._open("settings.html", **kw)
        page.route("**/team.html*", lambda route: route.fulfill(status=204, body=b""))
        return page

    def _until(self, page, what, message: str):
        """Wait until `what()` holds, letting the page's routes run."""
        for _ in range(100):
            if what():
                return
            page.wait_for_timeout(100)
        self.fail(message)

    def _saved_after_continue(self, page) -> dict:
        """The league saved by a click on Continue. The standard PPR league is saved as no key at all."""
        before = page.evaluate("localStorage.getItem('ddf.v2.league-settings')")
        page.click(self.CONTINUE)
        page.wait_for_function("was => localStorage.getItem('ddf.v2.league-settings') !== was", arg=before, timeout=5000)
        return page.evaluate(self.SAVED) or {"scoring": "ppr", "teams": 12, "roster": {"QB": 1, "BENCH": 7}}

    def _press(self, page, selector: str):
        """A mouse click where the element is, whether or not it takes clicks."""
        page.locator(selector).scroll_into_view_if_needed()
        box = page.locator(selector).bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    def test_settings_are_the_readers_while_values_load(self):
        """The form holds the reader's league, not the built-in one, before its values arrive; Continue saves that league."""
        for label, kw, qb in (("the endpoint is slow", {"qb": 3, "endpoint": True}, 3),
                              ("a grid league's file is slow", {"qb": 1, "hold": f"{IN_GRID_CELL}.json"}, 1)):
            for width in (1280, 375):
                with self.subTest(label, width=width):
                    held = []
                    page = self._settings(width=width, **{**kw, **({"endpoint": held.append} if kw.get("endpoint") else {})})
                    self._until(page, lambda: held or page.held, "nothing was asked for")
                    self.assertEqual(page.evaluate("DDF.engine.status().state"), "working")
                    page.wait_for_function(self.LEAGUE_FORM % (qb, "PPR"), timeout=3000)
                    saved = self._saved_after_continue(page)
                    self.assertEqual((saved["scoring"], saved["teams"], saved["roster"]["QB"], saved["roster"]["BENCH"]), ("ppr", 12, qb, 7))
                    page.context.close()

    def test_an_edit_while_values_load_is_kept(self):
        """A change made during the wait is still there after the answer, and is what Continue saves."""
        doc, _ = self._table()
        held = []
        page = self._settings(endpoint=held.append)
        self._until(page, lambda: held, "nothing was asked for")
        for _ in range(2):
            page.click("button[aria-label='Increase BENCH']")
        self.assertEqual(page.input_value("#lineup-bench"), "9")
        self._reply(200, doc)(held[0])
        page.wait_for_function("() => DDF.engine.status().state === 'ready'", timeout=10000)
        page.wait_for_timeout(300)
        self.assertEqual((page.input_value("#lineup-bench"), page.input_value("#lineup-qb")), ("9", "3"))
        saved = self._saved_after_continue(page)
        self.assertEqual((saved["scoring"], saved["roster"]["QB"], saved["roster"]["BENCH"]), ("ppr", 3, 9))
        page.context.close()

    def test_nothing_is_saved_from_an_unfilled_form(self):
        """Before the league is in, the form takes no change and Continue saves nothing; the same when it never comes in."""
        page = self._settings(hold="players.json")
        page.wait_for_function("() => document.getElementById('gate-reason').textContent === 'Loading your league settings'", timeout=5000)
        before = page.evaluate(self.SAVED)
        self._press(page, self.CONTINUE)
        self._press(page, "button[aria-label='Increase BENCH']")
        page.wait_for_timeout(900)
        self.assertEqual(page.evaluate(self.SAVED), before)
        self.assertEqual(page.input_value("#lineup-bench"), "7")
        self.assertTrue(page.url.endswith("/settings.html"))
        for route in page.held:
            route.continue_()
        page.wait_for_function(self.LEAGUE_FORM % (3, "PPR"), timeout=10000)
        self.assertEqual(self._saved_after_continue(page)["roster"]["QB"], 3)
        page.context.close()

        page = self._settings(break_file="grid.json")
        page.wait_for_function("() => document.getElementById('gate-reason').textContent.startsWith('Your league settings did not load.')", timeout=5000)
        page.wait_for_timeout(400)   # the bar slides in
        self._press(page, self.CONTINUE)
        page.wait_for_timeout(900)
        self.assertEqual(page.evaluate(self.SAVED), before)
        page.context.close()

    def test_an_early_change_keeps_the_rest_of_the_league(self):
        """A change that reaches the engine before its files (Connect's scoring choice) is saved onto the reader's league."""
        page = self._open("connect.html", hold="players.json")
        page.evaluate("() => { DDF.engine.apply({scoring: 'half_ppr'}); }")
        saved = page.evaluate(self.SAVED)
        self.assertEqual((saved["scoring"], saved["roster"]["QB"]), ("half_ppr", 3))
        page.context.close()

    def test_add_from_waivers_with_an_unpriced_drop(self):
        """JEG-1505: a player no source prices is worth 0.0 as the drop and as the add, and sits on the bench."""
        from tests.test_search_everyone_render import PUBLIC_PLAYER, check_waiver_drop
        page = self._open("build.html", qb=1)
        page.wait_for_function("() => window.DDFBuild && DDF.engine.players().length > 100 && DDF.engine.unpriced().length", timeout=30000)   # before the values, everyone looks unpriced
        p = page.evaluate(PUBLIC_PLAYER)
        page.add_init_script("localStorage.removeItem('ddf.v2.workspaces')")   # no league: your roster is typed on this page
        page.goto(self.base + "/build.html?waivers=1", wait_until="load")
        page.wait_for_function("() => window.DDFBuild && !document.getElementById('waivers-ui').hidden", timeout=30000)
        check_waiver_drop(self, page, p)

    def test_my_league_with_an_unpriced_player(self):
        """JEG-2218: a confirmed unpriced add joins the bench, and one already on my team is the suggested drop."""
        from tests.test_search_everyone_render import BOARD, MY_TEAM, PUBLIC_PLAYER, check_my_league_adds_him
        page = self._open("build.html", qb=1)
        page.wait_for_function("() => window.DDFBuild && DDF.engine.players().length > 100 && DDF.engine.unpriced().length", timeout=30000)   # before the values, everyone looks unpriced
        p, team = page.evaluate(PUBLIC_PLAYER), page.evaluate(MY_TEAM)
        mine = """(() => { const w = JSON.parse(localStorage.getItem('ddf.v2.workspaces')), mine = %s, own = new Set(mine.map(p => String(p.key)));
          w.workspaces[0].teams.forEach(t => { t.entries = t.entries.filter(e => !own.has(String(e.key))); });
          w.workspaces[0].teams[0].entries = mine; localStorage.setItem('ddf.v2.workspaces', JSON.stringify(w)); })()"""
        page.add_init_script(mine % json.dumps(team))
        board = "() => window.DDFBuild && DDFBuild.state().mode === 'league' && document.querySelector('#wv-roster input:checked')"
        page.goto(self.base + "/build.html?waivers=1", wait_until="load")
        page.wait_for_function(board, timeout=30000)
        check_my_league_adds_him(self, page, p)
        page.add_init_script("sessionStorage.clear();" + mine % json.dumps(team + [p]))
        page.goto(self.base + "/build.html?waivers=1&again=1", wait_until="load")
        page.wait_for_function(board, timeout=30000)
        got = page.evaluate(BOARD)
        self.assertEqual(got["drop"], p["key"])
        self.assertLess(got["groups"].index(p["key"]), got["groups"].index("Starters · DDF"))

    def test_player_names_do_not_wait_for_values(self):
        """Edit teams and Paste my league suggest every player while the values are on their way."""
        names = len(json.loads((self.pub / "data" / "players.json").read_text(encoding="utf-8"))["rows"])
        for name, box in (("teams.html", "#tm-options"), ("connect.html", "#player-options")):
            with self.subTest(page=name):
                held = []
                page = self._open(name, endpoint=held.append)
                self._until(page, lambda: held, "nothing was asked for")
                page.wait_for_timeout(500)
                self.assertEqual(page.evaluate("DDF.engine.status().state"), "working")
                self.assertEqual(page.locator(f"{box} option").count(), names)
                page.context.close()

    def test_names_that_come_late_are_still_suggested(self):
        """Asking for the names before their file is in does not leave the page without any."""
        page = self._open("connect.html", hold="players.json")
        page.evaluate("() => { document.getElementById('manual-names').value = 'A\\nB'; document.getElementById('manual-names').dispatchEvent(new Event('input', {bubbles: true}));"
                      " document.getElementById('find-player').value = 'Josh Allen'; document.getElementById('manual-add').click(); }")
        for route in page.held:
            route.continue_()
        page.wait_for_function("() => DDF.engine.status().state !== 'working'", timeout=10000)
        page.wait_for_timeout(300)
        self.assertGreater(page.locator("#player-options option").count(), 1000)
        page.context.close()

    def test_value_pages_fill_in_after_a_late_answer(self):
        """Every page with values draws them when the answer comes seconds later."""
        doc, name = self._table()
        for page_name in VALUE_PAGES:
            with self.subTest(page=page_name):
                now = self._open(page_name, endpoint=self._reply(200, doc))
                held = []
                late = self._open(page_name, endpoint=held.append)
                self._until(late, lambda: held, "nothing was asked for")
                if page_name != "learn.html":   # Learn has its own working line
                    self._wait_note(late, WORKING_TEXT)
                self._reply(200, doc)(held[0])
                for page in (now, late):
                    page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state === 'ready'", timeout=15000)
                    page.wait_for_timeout(1500)
                texts = [" ".join(p.evaluate("document.querySelector('main').innerText").replace("The player values are ready.", "").split())
                         for p in (now, late)]   # that line is for screen readers, after a wait
                self.assertEqual(texts[1], texts[0])
                self.assertGreater(len(texts[0]), 300)
                now.context.close()
                late.context.close()

    def test_a_late_table_for_the_league_before(self):
        """League A's file arrives, or fails, after the reader moved to league B: B's values stay."""
        doc, name = self._table()
        for label, finish in (("arrives", lambda route: route.continue_()), ("fails", lambda route: route.fulfill(status=503, body=b""))):
            with self.subTest(label):
                page = self._open("values.html", qb=1, endpoint=self._reply(200, doc), hold=f"{IN_GRID_CELL}.json")
                self._until(page, lambda: page.held, "league A's file was not asked for")
                page.evaluate("() => { DDF.engine.apply({roster: {QB: 3}}); }")
                page.wait_for_function("() => DDF.engine.status().state === 'ready'", timeout=10000)
                finish(page.held[0])
                page.wait_for_timeout(800)
                self.assertEqual(page.evaluate("DDF.engine.status()")["cell"], doc["cell"])
                self.assertEqual(page.evaluate("n => DDF.engine.players().find(p => p.n === n).ddf", name), 99.9)
                page.context.close()

    def test_kickers_changed_while_values_load(self):
        """A K or DEF change during the wait keeps the request in flight: one request, and its answer is used."""
        doc, name = self._table()
        held = []
        page = self._open("values.html", endpoint=held.append)
        self._until(page, lambda: held, "nothing was asked for")
        page.evaluate("() => { DDF.engine.apply({roster: {K: 0}}); DDF.engine.apply({roster: {DST: 0}}); }")
        page.wait_for_timeout(700)
        self.assertEqual(len(self._asked(page)), 1)
        self._reply(200, doc)(held[0])
        page.wait_for_function("() => DDF.engine.status().state === 'ready'", timeout=10000)
        self.assertEqual(page.evaluate("n => DDF.engine.players().find(p => p.n === n).ddf", name), 99.9)
        self.assertEqual(page.evaluate("DDF.engine.settings().roster.K"), 0)
        page.context.close()

    def test_storage_blocked(self):
        """A browser that blocks site storage (reading either property throws): every page works for the visit, with the
        standard league's values, and League settings opens and says that changes will not be kept."""
        engine = [n for n in HTML_PAGES if "ddf-engine-public.js" in (self.pub / n).read_text(encoding="utf-8")]
        self.assertGreater(len(engine), 9)
        for name in engine:
            with self.subTest(page=name):
                context = self.browser.new_context(viewport={"width": 1280, "height": 900})
                self.addCleanup(context.close)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.add_init_script("for (const k of ['localStorage', 'sessionStorage']) Object.defineProperty(window, k,"
                                     " {get() { throw new DOMException('denied', 'SecurityError'); }});")
                page.route(lambda url: not url.startswith(self.base), lambda route: route.fulfill(status=204, body=b""))
                page.goto(f"{self.base}/{name}" + ("#numbers/trace" if name == "learn.html" else ""), wait_until="load", timeout=30000)
                page.wait_for_function("() => window.DDF && DDF.engine && DDF.engine.status().state === 'ready'", timeout=10000)
                page.wait_for_timeout(500)
                self.assertGreater(page.evaluate("DDF.engine.players().length"), 600)
                self.assertIsNone(page.evaluate("DDF.leagueMeta.savedLeague()"))   # the Bookmark button reads it on a click
                self.assertEqual(errors, [])
                if name == "values.html":
                    self.assertGreater(page.locator("#panel-chart tbody tr").count(), 10)
                if name == "settings.html":
                    page.route("**/team.html*", lambda route: route.fulfill(status=204, body=b""))
                    self.assertTrue(page.evaluate(self.LEAGUE_FORM % (1, "PPR")))
                    page.click("button[aria-label='Increase BENCH']")
                    self.assertEqual(page.input_value("#lineup-bench"), "8")
                    self.assertIn("blocking site storage", page.text_content("#settings-status"))
                    self.assertEqual(page.get_attribute(self.CONTINUE, "aria-disabled"), "false")
                    page.click(self.CONTINUE)
                    self.assertEqual(page.evaluate("DDF.engine.settings().roster.BENCH"), 8)
                context.close()

    def test_settings_when_the_engine_script_does_not_load(self):
        """League settings says that the league did not load; it does not stay on Loading."""
        page = self._open("settings.html", block="ddf-engine-public.js")
        page.wait_for_function("() => document.getElementById('gate-reason').textContent.startsWith('Your league settings did not load.')", timeout=5000)
        page.context.close()

    def test_the_locked_settings_form_is_dimmed(self):
        """While the form holds the built-in league it is dimmed; opening it moves nothing."""
        boxes = "() => [...document.querySelectorAll('main *')].map(e => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; })"
        dim = "() => Number(getComputedStyle(document.getElementById('editor')).opacity)"
        for width in (1280, 375):
            with self.subTest(width=width):
                page = self._settings(qb=1, width=width, hold="players.json")
                page.wait_for_function("() => document.getElementById('gate-reason').textContent === 'Loading your league settings'", timeout=5000)
                page.wait_for_timeout(300)
                self.assertLess(page.evaluate(dim), 0.7)
                locked = page.evaluate(boxes)
                for route in page.held:
                    route.continue_()
                page.wait_for_function(self.LEAGUE_FORM % (1, "PPR"), timeout=10000)
                page.wait_for_timeout(300)
                self.assertEqual(page.evaluate(dim), 1)
                self.assertEqual(page.evaluate(boxes), locked)
                page.context.close()


class PublicToolNamesInBuiltPages(unittest.TestCase):
    """JEG-2163 fix 1 (built pages): every HTML page in dist-public/ must not embed private
    tool names in its prompt blocks or visible text.

    Runs with PUBLIC_BUILD_REQUIRED=1 in preview.yml, which also runs the render crawl.
    Fails (does not skip) when that var is set and dist-public/ is missing.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.dist = _require_public_dir()

    def _reader_text(self, html_path: Path) -> str:
        """What a reader or a chatbot gets from a built page: its prompt blocks and all its visible text."""
        text = html_path.read_text(encoding="utf-8")
        prompts = re.findall(
            r'<script[^>]+id="prompt-text(?:-short)?"[^>]*>(.*?)</script>', text, re.S
        )
        visible = re.sub(r"<!--.*?-->|<(script|style)\b.*?</\1>", " ", text, flags=re.S)
        return "\n".join(prompts + [re.sub(r"<[^>]+>", " ", visible)])

    @staticmethod
    def _load_public_tools() -> frozenset[str]:
        from tests.test_public_tool_names import PUBLIC_TOOLS
        return PUBLIC_TOOLS

    @staticmethod
    def _bad_tokens(text: str, public_tools: frozenset[str]) -> list[str]:
        from tests.test_public_tool_names import _bad_tokens_in_text
        return _bad_tokens_in_text(text, public_tools)

    def test_all_built_pages_name_only_public_tools(self) -> None:
        """No page's prompt or visible text may name a tool mcp-public lacks.

        Mutation: add find_trades to dist-public/ai-instructions.html → this test fails.
        """
        public_tools = self._load_public_tools()
        all_findings: dict[str, list[str]] = {}
        for page in HTML_PAGES:
            path = self.dist / page
            self.assertTrue(path.exists(), f"dist-public/{page} was not built")
            hits = self._bad_tokens(self._reader_text(path), public_tools)
            if hits:
                all_findings[page] = hits
        self.assertEqual(all_findings, {},
                         f"Built pages embed unrecognised snake_case tokens:\n"
                         + "\n".join(f"  {p}: {t}" for p, t in sorted(all_findings.items())))


if __name__ == "__main__":
    unittest.main()
