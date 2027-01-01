"""JEG-1867: waiver pickups leave kickers and defenses out unless the reader includes them, and a button jumps to them.

Jeremy, 2026-12-05: "Don't start waiver recommendations with trading out defenses and kickers, but you can have a toggle to
include them noting we aren't evaluating their value yet. ... We should also have a button so the page just scrolls to the
waivers."

Before: a kicker or defense past the league's slots is worth 0, so it won every tie for the drop: with one spare defense on a
full roster, every pickup on find.html and waivers.html read "You drop Bears D/ST".

What we guard, on the rendered find.html and waivers.html:
- Default: pickups are still listed on a full roster (hiding them after the ranking hid them all), each names a drop, and no
  card or two-for-two adds or drops a kicker or defense. The box is off, and its note says DDF doesn't value them yet.
- Box on: the spare one is the drop, in a saved league and in a pasted one (whose K and DEF lines are kept apart). Box off
  again: the first list again. The trades never change. The one kicker and one defense the league starts are never dropped, with a second one on IR either.
- Edge cases: no K or DEF slots, an open roster spot, a player on IR, and a roster where only a kicker or defense can go.
- Jump to waivers: by mouse and keyboard, with the section closed or its box off, it shows the section below the sticky
  header with the focus on its heading. A search that finishes later does not push it away, and does not pull back a reader
  who has scrolled, clicked or moved the focus; once there, nothing holds the page. No league: no button.
- 375, 390 and 1280 wide: no sideways scroll, and no new text under 12px.
- Drift: the default check fails when find-engine.js is served without the rule.
"""
from __future__ import annotations

import json
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_ddf_why import _launch
from tests.test_team_engine_parity import seed_script
from tests.test_waiver_open_spots import full_paste_league

SPARE = "Bears D/ST"
PAGES = {
    "find.html": {"box": "#pickup-kdef", "cards": "#pickup-cards", "basis": "#pickup-basis", "min": "#minimum-gain", "note": "#pickup-note"},
    "waivers.html": {"box": "#adds-kdef", "cards": "#adds", "basis": "#adds-basis", "min": "#adds-min", "note": "#adds-note"},
}
# find.html has drawn its trades and pickups; waivers.html has judged its adds
READY = {
    "find.html": "() => window.DDF && DDF.findPage && DDF.findPage.state.sig !== '' && !DDF.findPage.state.running && /^Searched/.test(document.querySelector('#search-status').textContent)",
    "waivers.html": "() => window.DDF && DDF.waiversPage && DDF.waiversPage.last()",
}
SHOWN = r"""([box, note]) => ({
  cards: [...document.querySelectorAll(box + ' [data-pickup]')].map(c => [c.dataset.add, c.dataset.drop, c.textContent.replace(/\s+/g, ' ')]),
  combos: [...document.querySelectorAll('#pickup-combos li')].map(l => l.textContent),
  trades: [...document.querySelectorAll('[data-offer]')].map(c => [c.dataset.cls, c.dataset.partner, c.dataset.give, c.dataset.receive, c.dataset.you]),
  note: document.querySelector(note).textContent,
  overflow: document.documentElement.scrollWidth > window.innerWidth + 1})"""
# the scroll has arrived: the section at its resting place, its heading clear of the sticky header, and the focus on it
JUMPED = r"""() => {
  const s = document.querySelector('#sec-waivers'), h = s.querySelector('h2').getBoundingClientRect(), bar = document.querySelector('header').getBoundingClientRect().bottom;
  return !s.hidden && s.open && Math.abs(s.getBoundingClientRect().top - parseFloat(getComputedStyle(s).scrollMarginTop)) < 2
    && h.height > 0 && h.top >= bar && h.bottom <= innerHeight / 2 && document.activeElement === s.querySelector('summary');
}"""


# find-page.js waits with setTimeout(resolve, 0) between two teams (a promise's own resolve is native code): hold those
SLOW_SEARCH = r"""(function(){ window.searchHeld = true; window.searchWaits = []; const real = window.setTimeout;
  window.setTimeout = function (fn, ms) { if (window.searchHeld && ms === 0 && /\[native code\]/.test(String(fn))) { searchWaits.push(fn); return 0; } return real.apply(window, arguments); }; })();
"""
COUNT_JUMPS = "() => { const s = document.querySelector('#sec-waivers'), real = s.scrollIntoView; window.jumps = 0; s.scrollIntoView = function () { jumps += 1; return real.apply(s, arguments); }; }"
TWO_FRAMES = "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"


def league(spare: bool = True) -> dict:
    """12 full 15-player rosters (13 skill players, a K and a DEF line). Mine also holds a second defense, so it is over full."""
    lg = full_paste_league()
    for t in lg["teams"]:
        for u in t["unmatched"]:
            u["key"] = f"x:{u['pos']}:{u['name'].lower()}"
    if spare:
        lg["teams"][0]["unmatched"].append({"line": SPARE, "pos": "DEF", "team": "CHI", "key": "x:DEF:CHI", "reason": "kdef"})
    return lg


def saved_script(lg: dict, change=None) -> str:
    """The same league as a returning reader has it: the copy setup-entry.js saves, with K and DEF among the entries."""
    teams = [{"id": f"t{i}", "name": t["name"], "entries": [{k: p[k] for k in ("key", "name", "pos", "slot") if p.get(k)} for p in t["players"]]
              + [{"key": u["key"], "name": u["line"], "pos": u["pos"]} for u in t["unmatched"]]} for i, t in enumerate(lg["teams"])]
    if change:
        change(teams)
    store = {"v": 1, "activeId": "w", "workspaces": [{"id": "w", "name": "L", "myTeamId": "t0", "teams": teams}]}
    return ("(function(){ try { if (sessionStorage.getItem('t-seeded')) return; localStorage.clear(); sessionStorage.clear();"
            f" sessionStorage.setItem('t-seeded','1'); localStorage.setItem('ddf.v2.workspaces', {json.dumps(json.dumps(store))}); }} catch(_){{}} }})()")


def kdef_cards(shown: dict) -> list:
    """Cards and two-for-twos that add or drop a kicker or defense (keys x:K:..., x:DEF:...; names in the seeded league)."""
    bad = [c for c in shown["cards"] if c[0].startswith("x:") or c[1].startswith("x:") or SPARE in c[2]]
    return bad + [c for c in shown["combos"] if SPARE in c or "K Kicker" in c or "DEF Defense" in c]


class WaiverKDefToggleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        _render_env.ensure_built()
        for page in PAGES:
            if not (DIST / page).exists():
                raise _render_env.unavailable(f"dist/{page} is not built")
        cls.sync_playwright = staticmethod(sync_playwright)

    def setUp(self):
        self._pw = self.sync_playwright()
        self.browser = _launch(self._pw.__enter__())
        self.addCleanup(lambda: self._pw.__exit__(None, None, None))
        self.addCleanup(self.browser.close)

    def _open(self, base, name, script, width=1280, height=900, ready=True):
        page = self.browser.new_page(viewport={"width": width, "height": height})
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.route(lambda u: not u.startswith(base), lambda r: r.abort())
        page.add_init_script(script)
        page.goto(f"{base}/{name}", wait_until="domcontentloaded", timeout=60000)
        if ready:
            page.wait_for_function(READY[name], timeout=180000)
        return page

    def _all(self, page, name):
        """Every pickup with any gain, starters and bench."""
        ids = PAGES[name]
        page.select_option(ids["basis"], "both")
        page.select_option(ids["min"], "0")
        return self._shown(page, name)

    @staticmethod
    def _shown(page, name):
        return page.evaluate(SHOWN, [PAGES[name]["cards"], PAGES[name]["note"]])

    @staticmethod
    def _not_spare(shown):
        return [c for c in shown["cards"] if not c[1].startswith("x:DEF:") or SPARE not in c[2]] or ([] if shown["cards"] else ["no cards"])

    def _default_errors(self, page, name) -> list[str]:
        s = self._all(page, name)
        errors = []
        if not s["cards"]:
            errors.append("a spare defense must not hide every pickup")
        if kdef_cards(s):
            errors.append(f"by default no pickup adds or drops a kicker or defense: {kdef_cards(s)[:2]}")
        if not all(c[1] for c in s["cards"]):
            errors.append("a full roster's pickup names a drop")
        return errors

    def test_a_spare_defense_is_the_drop_only_when_included(self):
        with serve(DIST) as base:
            for name in PAGES:
                for kind, script in (("saved", saved_script(league())), ("pasted", seed_script(league()))):
                    with self.subTest(page=name, league=kind):
                        page, box = self._open(base, name, script), PAGES[name]["box"]
                        self.assertEqual(self._default_errors(page, name), [])
                        off = self._shown(page, name)
                        self.assertFalse(page.is_checked(box), "off by default")
                        self.assertIn("DDF doesn’t value kickers and defenses yet", page.text_content(f"{box}-note"))
                        page.check(box)
                        on = self._shown(page, name)
                        self.assertEqual(self._not_spare(on), [], "included, the spare defense is the drop")
                        self.assertFalse([c for c in on["cards"] if c[0].startswith("x:")], "none is suggested as an add")
                        page.uncheck(box)
                        self.assertEqual(self._shown(page, name), off, "off again is the first list again")
                        if name == "find.html":
                            self.assertTrue(off["trades"])
                            self.assertEqual(on["trades"], off["trades"], "the box never changes a trade")
                        self.assertEqual(page.errors, [])
                        page.close()

    def test_a_kicker_and_defense_the_league_starts_are_never_the_drop(self):
        with serve(DIST) as base:
            for script in (saved_script(league(spare=False)), seed_script(league(spare=False))):
                page = self._open(base, "waivers.html", script)
                off = self._all(page, "waivers.html")
                page.check("#adds-kdef")
                self.assertTrue(off["cards"])
                self.assertEqual(self._shown(page, "waivers.html"), off)
                page.close()

    def test_a_player_on_ir_does_not_make_the_active_one_spare(self):
        """Review of d2fcf5eff: one active kicker and one on IR left the active kicker "spare". The same for a defense."""
        with serve(DIST) as base:
            for pos in ("K", "DEF"):
                def second_on_ir(teams):
                    teams[0]["entries"].append({"key": f"x:{pos}:ir", "name": f"Hurt {pos}", "pos": pos, "slot": "IR"})  # noqa: B023
                for name in PAGES:
                    with self.subTest(pos=pos, page=name):
                        page = self._open(base, name, saved_script(league(spare=False), second_on_ir))
                        off = self._all(page, name)
                        self.assertTrue(off["cards"])
                        page.check(PAGES[name]["box"])
                        self.assertEqual([c for c in self._shown(page, name)["cards"] if c[1].startswith("x:")], [], "the league starts the active one")
                        page.close()

    def test_edge_rosters(self):
        def one_short(teams):   # an open spot: a pickup needs no drop, a two-for-two needs one
            teams[0]["entries"] = teams[0]["entries"][2:]

        def on_ir(teams):   # the player who would be dropped is on IR: the next one is, not the defense
            teams[0]["entries"] = [dict(e, slot="IR") if e["key"] == self.lowest else e for e in teams[0]["entries"]]

        def only_kdef(teams):   # every player on IR, and the other spots held by names that matched nobody
            teams[0]["entries"] = [dict(e, slot="IR") if not e["key"].startswith("x:") else e for e in teams[0]["entries"]]
            teams[0]["unlisted"] = [f"Unknown Name {i}" for i in range(13)]

        with serve(DIST) as base:
            page = self._open(base, "waivers.html", saved_script(league()))
            self.lowest = self._all(page, "waivers.html")["cards"][0][1]
            # a league without K or DEF slots: both of mine are spare
            page.evaluate("() => { DDF.engine.apply({roster: {K: 0, DST: 0}}); }")
            page.wait_for_function("() => DDF.engine.settings().roster.K === 0 && DDF.waiversPage.last()", timeout=60000)
            page.evaluate("() => DDF.waiversPage.render()")
            self.assertEqual(self._default_errors(page, "waivers.html"), [], "no K or DEF slots")
            page.check("#adds-kdef")
            self.assertTrue(all(c[1].startswith("x:") for c in self._shown(page, "waivers.html")["cards"]))
            page.close()

            for name in PAGES:
                with self.subTest(page=name):
                    box = PAGES[name]["box"]
                    page = self._open(base, name, saved_script(league(), one_short))
                    s = self._all(page, name)
                    self.assertTrue(s["cards"])
                    self.assertEqual({c[1] for c in s["cards"]}, {""}, "an open spot needs no drop")
                    self.assertEqual(kdef_cards(s), [])
                    page.close()

                    page = self._open(base, name, saved_script(league(), on_ir))
                    self.assertEqual(self._default_errors(page, name), [], "a player on IR")
                    self.assertNotIn(self.lowest, {c[1] for c in self._shown(page, name)["cards"]})
                    page.close()

                    page = self._open(base, name, saved_script(league(), only_kdef))
                    s = self._all(page, name)
                    self.assertEqual(s["cards"], [])
                    self.assertIn("The only players you could drop are kickers and defenses. Check “Include kickers and defenses” to include them.", s["note"])
                    page.check(box)
                    s = self._shown(page, name)
                    self.assertEqual(self._not_spare(s), [])
                    self.assertNotIn("The only players", s["note"])
                    self.assertEqual(page.errors, [])
                    page.close()

    def test_jump_to_waivers(self):
        with serve(DIST) as base:
            for width, height in ((375, 740), (390, 844), (1280, 700)):
                with self.subTest(width=width):
                    page = self._open(base, "find.html", saved_script(league()), width, height)
                    closed = "() => { document.querySelector('#sec-waivers').open = false; }"
                    for how, before in (("mouse", None), ("keyboard", None), ("mouse", closed), ("keyboard", "off")):
                        page.evaluate("() => { scrollTo(0, 0); document.activeElement.blur(); }")
                        page.wait_for_function("() => scrollY === 0")
                        page.evaluate(TWO_FRAMES)   # Chromium drops a smooth scroll that starts in the same frame as a scripted one
                        if before == "off":
                            page.uncheck("#see-waivers")
                            page.evaluate("() => scrollTo(0, 0)")
                            self.assertTrue(page.evaluate("() => document.querySelector('#sec-waivers').hidden"))
                        elif before:
                            page.evaluate(before)
                        self.assertFalse(page.evaluate(JUMPED))
                        if how == "mouse":
                            page.click("#jump-waivers")
                        else:
                            page.focus("#jump-waivers")
                            page.keyboard.press("Enter")
                        page.wait_for_function(JUMPED, timeout=15000)
                        self.assertTrue(page.is_checked("#see-waivers"))
                    # the next Tab is the section's first control
                    page.keyboard.press("Tab")
                    self.assertEqual(page.evaluate("() => document.activeElement.id"), "pickup-basis")
                    self.assertFalse(self._shown(page, "find.html")["overflow"], "no sideways scroll")
                    self.assertEqual(page.errors, [])
                    page.close()

    def test_jump_during_a_slow_search(self):
        """The search stops between two teams; the jump lands, and the trades are then drawn above the section."""
        moved_on = {   # what a reader does before the trades are drawn: the page then leaves him where he is
            "a scroll": "() => scrollTo({top: 300, behavior: 'instant'})",
            "a click": "() => document.querySelector('#show-neutral').click()",
            "the focus": "() => document.querySelector('#sort').focus({preventScroll: true})",
        }
        with serve(DIST) as base:
            for width, height in ((390, 844), (1280, 900)):
                for name, act in ((None, None), ("nothing, from before the league has loaded", None), *moved_on.items()):
                    with self.subTest(width=width, then=name):
                        page = self._open(base, "find.html", SLOW_SEARCH + saved_script(league()), width, height, ready=False)
                        early = bool(name) and not act
                        if early:
                            page.click("#jump-waivers")
                        page.wait_for_function("() => window.searchWaits && searchWaits.length && /^Searching/.test(document.querySelector('#search-status').textContent)", timeout=120000)
                        if not early:
                            page.click("#jump-waivers")
                            page.wait_for_function(JUMPED, timeout=15000)
                        page.evaluate(COUNT_JUMPS)
                        if act:
                            page.evaluate(act)
                            page.evaluate(TWO_FRAMES)
                        page.evaluate("() => { window.searchHeld = false; searchWaits.splice(0).forEach(f => f()); }")
                        page.wait_for_function(READY["find.html"], timeout=180000)
                        if act:
                            page.evaluate(TWO_FRAMES)
                            self.assertEqual(page.evaluate("() => jumps"), 0, f"pulled back after {name}")
                        else:
                            self.assertTrue(page.evaluate("() => document.querySelectorAll('[data-offer]').length"))
                            page.wait_for_function(JUMPED, timeout=15000)
                        self.assertEqual(page.errors, [])
                        page.close()

    def test_jump_lets_go_once_it_has_arrived(self):
        """Review of d2fcf5eff: after a jump and a scroll that was no wheel, touch or key, a box or a resize pulled the page back."""
        box = "() => { const r = document.querySelector('#show-natural').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }"
        with serve(DIST) as base:
            for name in ("a box", "a resize"):
                with self.subTest(then=name):
                    page = self._open(base, "find.html", saved_script(league()))
                    page.click("#jump-waivers")
                    page.wait_for_function(JUMPED, timeout=15000)
                    page.evaluate("() => scrollTo({top: 450, behavior: 'instant'})")
                    page.evaluate(TWO_FRAMES)
                    self.assertTrue(page.evaluate(box))
                    if name == "a box":
                        page.evaluate("() => { const b = document.querySelector('#show-natural'); b.focus({preventScroll: true}); b.click(); }")
                    else:
                        page.set_viewport_size({"width": 1000, "height": 900})
                    page.evaluate(TWO_FRAMES)
                    page.evaluate(TWO_FRAMES)
                    self.assertLess(page.evaluate("() => scrollY"), 1000, f"{name} moved the page back to the waivers")
                    if name == "a box":
                        self.assertTrue(page.evaluate(box), "the box the reader is on stays on the screen")
                    self.assertEqual(page.errors, [])
                    page.close()

    def test_no_league_has_no_jump(self):
        with serve(DIST) as base:
            page = self._open(base, "find.html", seed_script(None), 390, 844, ready=False)
            page.wait_for_function("() => !document.querySelector('.flag-noleague').hidden", timeout=120000)
            self.assertFalse(page.is_visible("#jump-waivers"), "there is no section to jump to")
            self.assertFalse(page.is_visible("#pickup-kdef"))
            self.assertEqual(page.errors, [])

    def test_new_text_is_readable_and_fits(self):
        small = """sels => sels.map(s => document.querySelector(s)).filter(e => parseFloat(getComputedStyle(e).fontSize) < 12).map(e => e.outerHTML.slice(0, 80))"""
        with serve(DIST) as base:
            for width in (375, 390, 1280):
                for name, sels in (("find.html", ["#jump-waivers", "#pickup-kdef-note"]), ("waivers.html", ["#adds-kdef-note"])):
                    page = self._open(base, name, saved_script(league()), width)
                    self.assertEqual(page.evaluate(small, sels), [], f"{name} {width}")
                    self.assertFalse(self._shown(page, name)["overflow"], f"{name} {width}: sideways scroll")
                    page.close()

    def test_guard_fails_on_drift(self):
        src = (DIST / "find-engine.js").read_text()
        needle = "special(e) ? Object.assign({}, e, {offSpot: true}) : e"
        self.assertIn(needle, src)
        with serve(DIST, {"find-engine.js": src.replace(needle, "e").encode()}) as base:
            page = self._open(base, "waivers.html", saved_script(league()))
            self.assertTrue(any("adds or drops a kicker" in e for e in self._default_errors(page, "waivers.html")), "the rule's removal was not caught")


if __name__ == "__main__":
    unittest.main()
