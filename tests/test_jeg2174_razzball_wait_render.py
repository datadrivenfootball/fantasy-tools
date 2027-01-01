"""JEG-2174, rendered: what the pages say about a player Razzball dropped whose last number still counts.

Three real players of the built data. Two get the mark the bake writes (`rz_carried_from`) in the page's own player
data: one Razzball prices, one held (JEG-555; nobody is since JEG-2190, so the test holds one as an older bake would).
The third is ordinary and must read as before.

  Learn        the first is dated on DDF Value's card and trace, the held one is "held", the method line gives the rule
  v2 audit     Razzball's first step dates the first and not the third
  the reason   the engine's text for the held one gives the date

Needs `make sync` and Chromium. About 40 s.
"""
from __future__ import annotations

import json
import re
import unittest

from tests import test_jeg2102_basis_text_render as base
from tests import test_v2_panels_render

DAY = "2026-12-23"
ISLAND = re.compile(r'(<script[^>]*id="players-data"[^>]*>)(.*?)(</script>)', re.S)
BAD = re.compile(r"NaN|undefined|\b0 (?:trade )?charts|\(\s*\)|÷ 0(?![.\d])")
RULE = "Razzball’s last number counts for 3 days after it drops a player"


class Rendered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base.Rendered.setUpClass.__func__(cls)
        doc = json.loads(ISLAND.search((base.DIST / "learn.html").read_text(encoding="utf-8")).group(2))
        rows = sorted((p for p in doc["players"] if (p.get("espn_ppg") or {}).get("ppr")), key=lambda p: -p["espn_ppg"]["ppr"])
        priced = [p for p in rows if p.get("rz_ppg") and p["pos"] == "RB"]
        cls.carried, cls.ordinary = priced[0], priced[1]
        cls.held = next((p for p in rows if p.get("rz_held")), priced[2])

    def open(self, url: str):
        marked = {p["player_key"] for p in (self.carried, self.held)}
        site = re.match(r"https?://[^/]+/", url).group(0)
        found = []

        def island(match):
            doc = json.loads(match.group(2))
            for p in doc["players"]:
                if p["player_key"] in marked:
                    p["rz_carried_from"] = DAY
                    if p["player_key"] == self.held["player_key"]:
                        p["rz_held"] = p.get("rz_held") or "razzball ppr 1.0 ppg is 10% of the ESPN/CBS mean 10.0 (< 60%)"
                        p.pop("rz_ppg", None)
                    found.append(p["player_key"])
            return match.group(1) + json.dumps(doc).replace("</", "<\\/") + match.group(3)

        def serve_page(route):
            reply = route.fetch()
            route.fulfill(response=reply, body=ISLAND.sub(island, reply.text()))
        context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(context.close)
        page = context.new_page()
        self.errors: list[str] = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.route(lambda u: not u.startswith(site), lambda route: route.abort())
        for name, text in self.docs["projections"].items():
            page.route(f"**/{name}*", lambda route, _r=None, b=text: route.fulfill(status=200, content_type="application/json", body=b))
        page.route(lambda u: u.split("#")[0] == url.split("#")[0], serve_page)
        page.goto(url, wait_until="domcontentloaded", timeout=90000)
        page.wait_for_function("() => window.TradeValueCurveControls?.isReady()", timeout=90000)
        page.wait_for_timeout(1200)
        self.assertEqual(marked, set(found))
        return page

    def test_learn(self):
        page = self.open(self.base + "learn.html#numbers/pie")
        page.wait_for_function("() => window.DDFNumbers && DDFNumbers.snapshot()", timeout=90000)
        self.assertIn(RULE, page.text_content("#nx-sources"))
        dated = f"Razzball last projected this player on {DAY}, at"
        for view in ("pie", "trace"):
            for who, player in (("carried", self.carried), ("ordinary", self.ordinary), ("held", self.held)):
                with self.subTest(view=view, who=who):
                    page.evaluate(f"location.hash = '#numbers/{view}/{player['player_key']}'")
                    page.wait_for_timeout(500)
                    text = " ".join(page.text_content(f"#nx-view-{view} .nx-card").replace(":", "").split())
                    self.assertIsNone(BAD.search(text), text[:600])
                    self.assertIn(player["name"].split()[-1], text)
                    if view == "trace":
                        self.assertEqual(who == "carried", dated in text, text[:1500])
                    if who == "held":
                        self.assertIn("held", text)
        self.assertEqual([], self.errors)

    def test_the_held_reason_gives_the_date(self):
        page = self.open(self.base + "learn.html#numbers/pie")
        got = page.evaluate("(key) => JSON.stringify(TradeValueCurveControls.getAllRows().find((r) => r.player_key === key))",
                            self.held["player_key"])
        self.assertIn(f"Razzball last projected this player on {DAY}, but we hold that number back", got)

    def test_v2_audit(self):
        with test_v2_panels_render._built_dist() as url:
            page = self.open(url.split("#")[0] + "#values-auditing/single-source")
            page.wait_for_selector("#audit-source-root .as-seg", timeout=90000)
            page.evaluate("""() => document.querySelector('#audit-source-root .as-seg[data-source="razzball"]').click()""")
            for who, player in (("carried", self.carried), ("ordinary", self.ordinary)):
                with self.subTest(who):
                    page.select_option("#as-worked-player", value=str(player["player_key"]))
                    text = page.text_content(".as-projection")
                    self.assertIn("What Razzball publishes", text)
                    self.assertEqual(who == "carried", f"Razzball last listed this player on {DAY}; that number is kept for 3 days." in text)
            self.assertEqual([], self.errors)


if __name__ == "__main__":
    unittest.main()
