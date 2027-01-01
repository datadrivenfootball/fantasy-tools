"""JEG-1968: on the public site, Build a Trade's Why follows both valuation selects, as on the private site (JEG-1642).

The public Why was pinned to the default pair (you on DDF Value, them on Market Consensus), so for the other three pairs
the badge and check lines judged a team by one value and the Why by another. For pairs of players in a seeded league and
every pair of valuations, the starter change the Why shows must equal the trade checks' own numbers. Needs a built dist/;
it makes its own one-cell public build. The PR gate runs it in preview.yml's public build step, not tests/registry. Set JEG1968_OLD_WHY=1 to serve the pre-fix script and watch this fail.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_build_offer_render import KEYS_JS, LIVE, SEED_JS
from tests.test_jeg1642_build_why_valuation import READ_JS
from tests.test_public_build import CELL, bps, built_site_ready

VALUATIONS = ("DDF", "Market")
NEW = "ourKey,marketKey:theirKey,senderKey:ourKey,partnerKey:theirKey}"   # as minified in the public build
OLD = 'senderKey:"ddf_value",partnerKey:"perceived"}'


def _unavailable(reason: str) -> Exception:
    """A skip locally; an error in the gate step, which sets PUBLIC_BUILD_REQUIRED=1."""
    if os.environ.get("PUBLIC_BUILD_REQUIRED") == "1":
        return RuntimeError(f"public Why test cannot run (PUBLIC_BUILD_REQUIRED=1): {reason}")
    return _render_env.unavailable(reason)


def set_market_apart(path: Path) -> None:
    """Give Market Consensus its own numbers: 40% above DDF Value for every other player, 40% below for the rest.

    In a projections week the two are nearly equal (JEG-2063), so whether changing Their valuation changed the Why
    depended on the day's data."""
    table = json.loads(path.read_text(encoding="utf-8"))
    ddf, mkt = table["fields"].index("ddf"), table["fields"].index("mkt")
    for i, row in enumerate(table["rows"]):
        if row[ddf] is not None:
            row[mkt] = round(row[ddf] * (1.4 if i % 2 else 0.6), 1)
    path.write_text(json.dumps(table), encoding="utf-8")


class PublicBuildWhyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        reason = built_site_ready()
        if reason:
            raise _unavailable(reason)
        cls.tmp = Path(tempfile.mkdtemp(prefix="public-build-why-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.out = bps.build(DIST, cls.tmp / "dist-public", cells=[CELL], cache=None, receipt=None)
        set_market_apart(cls.out / "data" / f"{CELL}.json")

    def test_why_follows_both_valuations(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:
            raise _unavailable(f"Playwright not available: {exc}") from exc
        overrides = {}
        if os.environ.get("JEG1968_OLD_WHY"):
            text = (self.out / "build-trade.js").read_text(encoding="utf-8")
            self.assertEqual(text.count(NEW), 1)
            overrides["build-trade.js"] = text.replace(NEW, OLD).encode()
        with serve(self.out, overrides) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable(pw))
            page = browser.new_page()
            page.add_init_script(f"({SEED_JS})(null)")
            page.goto(f"{base}/build.html", wait_until="load", timeout=60000)
            keys = [p["key"] for p in page.evaluate(KEYS_JS)[:32]]
            page.close()
            bad, theirs_differ = [], 0
            for g in keys[0:16:4]:
                for r in keys[1:16:8]:
                    page = browser.new_page()
                    page.add_init_script(f"({SEED_JS})({json.dumps(keys)})")
                    page.goto(f"{base}/build.html?mode=league&give={g}&get={r}", wait_until="load", timeout=60000)
                    page.wait_for_function(LIVE, timeout=60000)
                    got = {}
                    for yours in VALUATIONS:
                        for their in VALUATIONS:
                            page.select_option("#your-valuation", yours)
                            page.select_option("#their-valuation", their)
                            page.wait_for_timeout(250)
                            s = page.evaluate(READ_JS)
                            self.assertIsNotNone(s["checks"], f"{g} for {r}, {yours} / {their}: trade not judged")
                            self.assertIsNotNone(s["why"], f"{g} for {r}, {yours} / {their}: no Why shown")
                            got[yours, their] = s["why"]
                            if s["checks"] != s["why"]:
                                bad.append((g, r, yours, their, s))
                    page.close()
                    theirs_differ += got["DDF", "DDF"] != got["DDF", "Market"]
            browser.close()
        self.assertEqual(bad, [], "checks and Why disagree")
        self.assertGreater(theirs_differ, 0, "changing Their valuation never changed the Why")


if __name__ == "__main__":
    unittest.main()
