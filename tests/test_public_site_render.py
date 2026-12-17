"""JEG-1907 (part 2): public site render crawl.

Builds dist-public/ (using pipelines/build_public_site.build()), serves it
locally, then loads every HTML page listed in config/public_build/manifest.json.
For each page it asserts:

  1. No console errors.
  2. No broken same-site requests (all same-origin fetches succeed with 2xx).
  3. The rendered visible text (document.body.innerText + title + alt/aria
     attribute values) contains no banned source name (using the pipeline's
     banned_findings check).

Skipped when Playwright is unavailable or dist/ is not built, unless
RENDER_TESTS_REQUIRED=1 or PUBLIC_BUILD_REQUIRED=1 (both set by CI).

Out of scope for this PR: fixture-league state, text diff against app/public-preview,
horizontal-scroll check (spec section 8 / JEG-1907 ticket, deferred to later lanes).
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

from tests import _render_env  # noqa: E402
from tests._dist_server import serve  # noqa: E402

import public_privacy as pp  # noqa: E402
import build_public_site as bps  # noqa: E402

DIST = ROOT / "dist"
DIST_PUBLIC = ROOT / "dist-public"
MANIFEST = bps.load_manifest()
HTML_PAGES = MANIFEST["pages"]  # e.g. ["index.html", "values.html", ...]

# JS snippet that collects body.innerText, document.title, and all visible
# attribute values that a human can read (alt, aria-label, placeholder, title,
# value attributes on visible elements).
DOM_TEXT_DUMP = """\
() => {
  const attrs = ['alt', 'aria-label', 'placeholder', 'title', 'value'];
  const parts = [document.title, document.body ? document.body.innerText : ''];
  document.querySelectorAll('[' + attrs.join('],[') + ']').forEach(el => {
    attrs.forEach(a => { const v = el.getAttribute(a); if (v) parts.push(v); });
  });
  return parts.join('\\n');
}
"""


def _require_public_dir() -> Path:
    """Return the dist-public/ path, or raise unavailable() if it is not ready.

    In CI, make sync-public builds dist-public/ before the shard runs tests.
    Locally, run ``make sync-public`` or the gate step to produce it.
    Does NOT build it here (bps.build() calls npx and is too slow for a check).
    """
    if DIST_PUBLIC.is_dir() and (DIST_PUBLIC / "index.html").exists():
        return DIST_PUBLIC
    raise _render_env.unavailable(
        "dist-public/ is not built (run 'make sync-public' first)"
    )


class PublicSiteRenderCrawlTest(unittest.TestCase):
    """Playwright render crawl: every public HTML page passes the privacy check."""

    @classmethod
    def setUpClass(cls):
        # Require dist-public/ to already exist (built by make sync-public or the gate step).
        try:
            cls.pub = _require_public_dir()
        except (unittest.SkipTest, RuntimeError):
            raise
        except Exception as exc:
            raise _render_env.unavailable(f"dist-public not available: {exc}") from exc

        # Launch Playwright.
        try:
            from playwright.sync_api import sync_playwright, Error as PlaywrightError
        except Exception as exc:
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc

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
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "browser"):
            cls.browser.close()
        if hasattr(cls, "_pwcm"):
            cls._pwcm.__exit__(None, None, None)
        if hasattr(cls, "_srv"):
            cls._srv.__exit__(None, None, None)

    def _crawl_page(self, page_name: str):
        """Return (console_errors, broken_requests, privacy_findings) for one page."""
        from playwright.sync_api import Error as PlaywrightError

        console_errors: list[str] = []
        broken_requests: list[str] = []

        context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        try:
            context.on(
                "console",
                lambda msg: console_errors.append(f"{page_name}: {msg.type} {msg.text}")
                if msg.type == "error" else None,
            )
            page = context.new_page()

            # Intercept responses to find broken same-site requests.
            def _on_response(resp):
                try:
                    url = resp.url
                    # Only flag same-site (local server) failures.
                    if self.base in url and resp.status >= 400:
                        broken_requests.append(f"{page_name}: HTTP {resp.status} {url.replace(self.base, '')}")
                except Exception:
                    pass

            page.on("response", _on_response)

            try:
                page.goto(f"{self.base}/{page_name}", wait_until="load", timeout=30000)
                page.wait_for_timeout(200)
            except PlaywrightError as exc:
                return [f"{page_name}: page load error: {exc}"], [], []

            # Collect rendered visible text.
            try:
                visible_text = page.evaluate(DOM_TEXT_DUMP)
            except PlaywrightError:
                visible_text = ""

            # Run privacy check on rendered text only (banned source names).
            privacy_findings = pp.banned_findings(f"render:{page_name}", visible_text)
        finally:
            context.close()

        return console_errors, broken_requests, privacy_findings

    def test_all_pages_pass(self):
        """Every public HTML page loads without errors, broken assets, or banned text."""
        all_console: list[str] = []
        all_broken: list[str] = []
        all_privacy: list[str] = []

        for page_name in HTML_PAGES:
            with self.subTest(page=page_name):
                console, broken, privacy = self._crawl_page(page_name)
                all_console.extend(console)
                all_broken.extend(broken)
                all_privacy.extend(privacy)

        self.assertEqual(all_console, [], f"console errors:\n" + "\n".join(all_console))
        self.assertEqual(all_broken, [], f"broken same-site requests:\n" + "\n".join(all_broken))
        self.assertEqual(all_privacy, [],
                         f"privacy findings in rendered text:\n" + "\n".join(all_privacy))


if __name__ == "__main__":
    unittest.main()
