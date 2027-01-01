"""JEG-1642: Build a Trade's badge, check lines and Why follow the "Their valuation" select.

tradeFit() judges with the two valuation selects. The Why panel and the roster percent used to be pinned to the Analyst
charts average, so with a single chart or a projection source picked the badge could say one thing and the Why another.
For each pair of players in a seeded league and each single-source "Their valuation", the starter change for you and
for them in the Why panel's numbers must equal the trade checks' own (DDFBuild.state().fit), the numbers the badge
and the check lines are drawn from. Set JEG1642_OLD_WHY=1 to serve the pre-fix script and watch this fail.
"""
from __future__ import annotations

import json
import os
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import pinned_documents
from tests.test_build_offer_render import KEYS_JS, LIVE, SEED_JS

OPTIONS = ["DDF (Projection based)", "FantasyPros", "ESPN projections", "Razzball projections", "FantasyCalc", "CBS Sports"]
READ_JS = """() => {
  const fit = DDFBuild.state().fit, row = [...document.querySelectorAll('#build-why .why-raw tr')].find(r => r.cells[0].textContent === 'Starters');
  const shown = n => Math.abs(n) < 0.05 ? '0.0' : (n > 0 ? '+' : '\u2212') + Math.abs(n).toFixed(1);
  return {pass: document.getElementById('check-pass').textContent.startsWith('\u2713'),
    checks: fit ? [shown(fit.us.starterDelta), shown(fit.them.starterDelta)] : null,
    why: row ? [row.cells[1].textContent, row.cells[2].textContent] : null};
}"""
NEW = "ourKey, marketKey: theirKey, senderKey: ourKey, partnerKey: theirKey}"
OLD = "senderKey: 'ddf_value', partnerKey: 'chart_avg'}"


def setUpModule():
    _render_env.ensure_built()


class BuildWhyValuationTest(unittest.TestCase):
    def test_why_follows_their_valuation(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        overrides = {path: text.encode() for path, text in pinned_documents(DIST).items()}
        if os.environ.get("JEG1642_OLD_WHY"):
            overrides["build-trade.js"] = (DIST / "build-trade.js").read_text().replace(NEW, OLD).encode()
        with serve(DIST, overrides) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            page = browser.new_page()
            page.add_init_script(f"({SEED_JS})(null)")
            page.goto(f"{base}/build.html", wait_until="load", timeout=60000)
            keys = [p["key"] for p in page.evaluate(KEYS_JS)[:32]]
            page.close()
            mine, theirs = keys[0::2], keys[1::2]
            bad, seen = [], 0
            for g in mine[0:16:4]:
                for r in theirs[0:16:4]:
                    page = browser.new_page()
                    page.add_init_script(f"({SEED_JS})({json.dumps(keys)})")
                    page.goto(f"{base}/build.html?mode=league&give={g}&get={r}", wait_until="load", timeout=60000)
                    page.wait_for_function(LIVE, timeout=60000)
                    for option in OPTIONS:
                        page.select_option("#their-valuation", option)
                        page.wait_for_timeout(250)
                        s = page.evaluate(READ_JS)
                        if s["checks"] is None or s["why"] is None:
                            continue
                        seen += 1
                        if s["checks"] != s["why"]:
                            bad.append((g, r, option, s))
                    page.close()
            browser.close()
        self.assertGreater(seen, 0, "no judged trade to compare")
        self.assertEqual(bad, [], "badge, checks and Why disagree for Their valuation")


if __name__ == "__main__":
    unittest.main()
