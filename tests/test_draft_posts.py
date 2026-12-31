"""News posts on the player card (JEG-2285): the pure rules through Node, then
the card itself in Chromium with canned Bluesky answers. Network is never hit."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tests import _render_env, test_draft_injury_flag_render as base
from tests._dist_server import serve

ROOT = Path(__file__).resolve().parents[1]
ROTO, PFT, RAP = ("did:plc:jitd4nqasdhftyqsw25mjhl2", "did:plc:6yldqhxynki4isg36iszsvr3", "did:plc:hlvr2omhnmvdmfnvmcuhyevz")
NOW = "2026-11-02T12:00:00Z"
SEARCH = "**/app.bsky.feed.searchPosts**"


def post(did, text, at="2026-11-01T10:00:00Z", rkey="3abc", **over):
    return {"uri": f"at://{did}/app.bsky.feed.post/{rkey}", "author": {"did": did}, "labels": [],
            "indexedAt": at, "record": {"text": text, "createdAt": at}, **over}


def node(js):
    if not shutil.which("node"):
        raise unittest.SkipTest("node not installed")
    out = subprocess.run(["node", "-e", "const P=require('./app/draft/draft-posts.js');" + js],
                         capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(out.stdout)


def pick(posts, name="Market RB"):
    return node(f"console.log(JSON.stringify(P.pick({json.dumps(posts)},{json.dumps(name)},Date.parse('{NOW}'))))")


class Rules(unittest.TestCase):
    def test_search_name_drops_suffixes_only(self):
        names = ["Kenneth Walker III", "Marvin Harrison Jr.", "De'Von Achane", "Ivan Pace", 'A "B" C']
        self.assertEqual(node(f"console.log(JSON.stringify({json.dumps(names)}.map(P.searchName)))"),
                         ["Kenneth Walker", "Marvin Harrison", "De'Von Achane", "Ivan Pace", "A B C"])

    def test_initials_are_asked_both_ways(self):
        names = ["A.J. Brown", "DJ Moore", "Marvin Harrison Jr.", "Ty Chandler"]
        self.assertEqual(node(f"console.log(JSON.stringify({json.dumps(names)}.map(P.spellings)))"),
                         [["AJ Brown", "A.J. Brown"], ["DJ Moore", "D.J. Moore"], ["Marvin Harrison"], ["Ty Chandler"]])
        self.assertEqual(len(pick([post(ROTO, "AJ Brown: up"), post(PFT, "A.J. Brown is up")], "A.J. Brown")), 2)
        js = ("const u=[];P.load('A.J. Brown',{now:0,fetch:x=>{u.push(new URL(x).searchParams.get('q'));return Promise.resolve({ok:true,json:()=>({posts:[]})})}})"
              ".then(()=>console.log(JSON.stringify(u.sort())))")
        self.assertEqual(node(js), ['"A.J. Brown"'] * 3 + ['"AJ Brown"'] * 3)

    def test_the_built_page_ships_the_script(self):
        from pipelines import build_draft_page
        self.assertIn("draft-posts.js", build_draft_page.PAGE_FILES)
        self.assertIn('src="draft-posts.js"', (ROOT / "app/draft/index.html").read_text())

    def test_news_url(self):
        got = node("console.log(JSON.stringify([P.newsUrl({name:\"Ja'Marr & Co\",pos:'WR'}),P.newsUrl({name:'Rams D/ST',pos:'DST'})]))")
        self.assertEqual([parse_qs(urlparse(u).query)["q"][0] for u in got], ["Ja'Marr & Co NFL", "Rams defense NFL"])
        self.assertTrue(all(u.startswith("https://news.google.com/search?q=") for u in got))

    def test_newest_three_in_order_without_repeats(self):
        got = pick([post(ROTO, "Market RB: one", "2026-10-01T00:00:00Z"), post(PFT, "Market RB: two", "2026-11-01T00:00:00Z"),
                    post(RAP, "Market RB: three", "2026-10-20T00:00:00Z"), post(PFT, "Market RB: two", "2026-10-31T00:00:00Z"),
                    post(ROTO, "Market RB: four", "2026-10-10T00:00:00Z")])
        self.assertEqual([x["text"][-3:] for x in got], ["two", "ree", "our"])
        self.assertEqual(got[0]["url"], f"https://bsky.app/profile/{PFT}/post/3abc")

    def test_drops_what_should_not_show(self):
        bad = [post("did:plc:lookalike", "Market RB: fake"), post(ROTO, "Someone else"), post(ROTO, "Supermarket RBs"),
               post(ROTO, "Market RB: old", "2026-06-01T00:00:00Z"), post(ROTO, "Market RB: future", "2027-06-01T00:00:00Z"),
               post(ROTO, "Market RB: labeled", labels=[{"val": "spam"}]), post(ROTO, "Market RB: x", uri="javascript:alert(1)"),
               post(ROTO, "Market RB: undated", "nope"), {}, None]
        self.assertEqual(pick(bad), [])

    def test_suffix_apostrophe_and_trailing_link(self):
        self.assertEqual(pick([post(ROTO, "Kenneth Walker: Big day \n\n https://x.com/a")], "Kenneth Walker III")[0]["text"], "Kenneth Walker: Big day")
        self.assertEqual(len(pick([post(ROTO, "De\u2019Von Achane: ACL tear")], "De'Von Achane")), 1)

    def test_one_source_down_still_shows_the_rest_and_all_down_rejects(self):
        js = ("const d=%s;const f=ok=>(u)=>ok&&u.includes(encodeURIComponent('%s'))?Promise.resolve({ok:true,json:()=>Promise.resolve({posts:d})}):Promise.resolve({ok:false,status:500});"
              "const o=ok=>({fetch:f(ok),now:Date.parse('%s')});"
              "P.load('Market RB',o(true)).then(a=>P.load('Market RB',o(false)).then(()=>'no',()=>'rejected').then(b=>console.log(JSON.stringify([a.length,b]))))"
              % (json.dumps([post(ROTO, "Market RB: hi")]), ROTO, NOW))
        self.assertEqual(node(js), [1, "rejected"])


class Card(base.InjuryFlagRender):
    """The card with canned answers. Reuses the injury tests' browser and board."""

    def answer(self, posts, status=200, delay=None):
        self.asked = []

        def handler(route):
            q = parse_qs(urlparse(route.request.url).query)
            self.asked.append((q["q"][0], q["author"][0]))
            mine = [p for p in posts if p["author"]["did"] == q["author"][0]]
            if delay is not None:
                delay.append((route, mine))
                return
            route.fulfill(status=status, headers={"access-control-allow-origin": "*"}, content_type="application/json", body=json.dumps({"posts": mine}))
        return {SEARCH: handler, "**/draft_injury_status**": base._inj_route_ok([])}

    def up(self, page, key):
        page.evaluate("k => DraftApp.select(k)", key)

    THREE = [post(ROTO, "Market RB: Practicing in full", "2026-11-01T10:00:00Z", "3a"),
             post(PFT, "Market RB <img src=x onerror=window.bad=1> will play", "2026-10-31T10:00:00Z", "3b"),
             post(RAP, "Sources: Market RB is fine. " + "Long text. " * 25, "2026-10-30T10:00:00Z", "3c")]

    def test_posts_show_escaped_and_open_on_request(self):
        page = self._open(routes=self.answer(self.THREE))
        self.up(page, "9001")
        page.wait_for_selector(".pnews li")
        self.assertEqual(page.locator(".pnews li").count(), 1)
        page.click("#pn-more")
        self.assertEqual(page.locator(".pnews li").count(), 3)
        self.assertEqual(page.evaluate("document.activeElement.id"), "pn-more")
        self.assertIn("<img src=x", page.locator(".pnews").inner_text())
        self.assertIsNone(page.evaluate("window.bad || null"))
        for a in page.query_selector_all(".pnews a"):
            self.assertEqual((a.get_attribute("target"), a.get_attribute("rel")), ("_blank", "noopener noreferrer"))
        self.assertEqual({q for q, _ in self.asked if "Market" in q}, {'"Market RB"'})
        self.assertEqual(self.errors, [])

    def test_late_posts_move_nothing_and_leave_the_typed_price(self):
        for width in (390, 1280):
            with self.subTest(width=width):
                held = []
                page = self._open(width=width, routes=self.answer(self.THREE, delay=held))
                self.up(page, "9001")
                page.fill("#sold-price", "31")
                page.wait_for_function("() => document.querySelector('.pn-note')")
                page.wait_for_timeout(600)
                tall = page.evaluate("document.getElementById('block').getBoundingClientRect().height")
                self.assertTrue(held)
                for route, mine in held:
                    route.fulfill(headers={"access-control-allow-origin": "*"}, content_type="application/json", body=json.dumps({"posts": mine}))
                page.wait_for_selector(".pnews li")
                self.assertEqual(page.evaluate("document.getElementById('block').getBoundingClientRect().height"), tall)
                self.assertEqual(page.evaluate("[document.activeElement.id, document.activeElement.value]"), ["sold-price", "31"])
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_failure_and_no_posts_keep_the_search_link(self):
        for status, words in ((500, "could not be loaded"), (200, "No recent posts")):
            with self.subTest(status=status):
                page = self._open(routes=self.answer([], status=status))
                self.up(page, "9001")
                page.wait_for_function("w => document.querySelector('.pnews').textContent.includes(w)", arg=words)
                self.assertIn("news.google.com/search?q=Market%20RB%20NFL", page.get_attribute("#pn-search", "href"))
                self.assertEqual(self.errors, [])

    def test_arrowing_past_a_player_does_not_ask_for_him(self):
        page = self._open(routes=self.answer(self.THREE))
        page.wait_for_timeout(700)
        self.asked.clear()
        page.evaluate("DraftApp.select('9002'); DraftApp.select('9001'); DraftApp.select('9002')")
        page.wait_for_timeout(700)
        self.assertNotIn('"Market RB"', [q for q, _ in self.asked])

    def test_off_switch_hides_it_and_asks_nothing(self):
        page = self._open(beta="none", routes=self.answer(self.THREE))
        self.up(page, "9001")
        page.wait_for_timeout(700)
        self.assertEqual((page.locator(".pnews").count(), self.asked), (0, []))


# Only this file's tests run here; the injury tests have their own entry.
for _name in [n for n in dir(base.InjuryFlagRender) if n.startswith("test_")]:
    setattr(Card, _name, None)
del _name


def load_tests(loader, _tests, _pattern):
    return unittest.TestSuite(loader.loadTestsFromTestCase(c) for c in (Rules, Card))


if __name__ == "__main__":
    unittest.main()
