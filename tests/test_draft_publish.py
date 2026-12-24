"""The draft tool is published at /draft/, linked from no page (JEG-1672; Jeremy, 2026-12-04: "Publish, but unlinked").

pipelines/build_draft_page.py writes dist/draft/ from app/draft/: the value model path points at /assets/, and the
paste readers from app/v2 and app/next are copied beside the page. This builds it into a scratch dist with the
/assets/ files sync publishes, opens /draft/ in Chromium, and checks every request resolves and the page runs.
"""
from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from tests import _render_env
from tests._dist_server import serve
from tests.test_draft_app_render import preview_script

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import build_draft_page  # noqa: E402


class DraftPageBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dist = Path(cls._tmp.name)
        cls.out = build_draft_page.build(cls.dist)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_sync_builds_the_draft_page(self):
        sync = (ROOT / "pipelines" / "sync_dashboard_artifacts.py").read_text(encoding="utf-8")
        self.assertIn("    publish_draft_page(DIST)", sync)
        self.assertLess(sync.index("    publish_draft_page(DIST)"), sync.index("apply_site_noindex(DIST)"))


    def test_page_is_noindex(self):
        self.assertRegex((self.out / "index.html").read_text(encoding="utf-8"), r'<meta name="robots" content="noindex')

    def test_every_local_script_is_published(self):
        html = (self.out / "index.html").read_text(encoding="utf-8")
        for src in re.findall(r'<script src="([^"]+)"', html):
            if src.startswith("../assets/"):
                # sync copies app/trade-value-chart/assets/ to dist/assets/
                self.assertTrue((ROOT / "app" / "trade-value-chart" / "assets" / src[len("../assets/"):]).is_file(), src)
            else:
                self.assertFalse(src.startswith(".."), src)
                self.assertTrue((self.out / src).is_file(), src)
        self.assertNotIn("trade-value-chart", html)

    def test_every_script_the_source_page_loads_is_in_the_build(self):
        # From the source page, not the built one: each script tag in app/draft/index.html has a real, non-empty file
        # in the build, and the built page loads the same number of scripts (JEG-1959: draft-snake.js was missed).
        source = re.findall(r'<script src="([^"]+)"', (ROOT / "app" / "draft" / "index.html").read_text(encoding="utf-8"))
        built = re.findall(r'<script src="([^"]+)"', (self.out / "index.html").read_text(encoding="utf-8"))
        self.assertIn("draft-snake.js", source)
        self.assertEqual([Path(x).name for x in source], [Path(x).name for x in built])
        for src in built:
            if not src.startswith("../assets/"):
                self.assertGreater((self.out / src).stat().st_size, 0, src)

    def test_no_page_links_the_draft_tool(self):
        linked = []
        for page in (ROOT / "app").rglob("*.html"):
            if "draft" in page.relative_to(ROOT / "app").parts:
                continue
            if re.search(r'href="[^"]*\bdraft/', page.read_text(encoding="utf-8", errors="ignore")):
                linked.append(str(page.relative_to(ROOT)))
        self.assertEqual(linked, [])


class DraftBuildFailureSkipsOnlyTheDraftPage(unittest.TestCase):
    """A failing draft build warns and leaves dist/draft out; the rest of the site sync goes on (Opus review of
    #1569, 2026-12-04)."""

    @classmethod
    def setUpClass(cls):
        import sync_dashboard_artifacts
        cls.sync = sync_dashboard_artifacts

    def run_with(self, build):
        real = build_draft_page.build
        build_draft_page.build = build
        self.addCleanup(setattr, build_draft_page, "build", real)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dist = Path(tmp.name)
        (dist / "draft" / "lib").mkdir(parents=True)   # a half-written page from the failed build
        (dist / "draft" / "index.html").write_text("partial", encoding="utf-8")
        from contextlib import redirect_stdout
        import io
        out = io.StringIO()
        with redirect_stdout(out):
            reason = self.sync.publish_draft_page(dist)
        return reason, dist, out.getvalue()

    def test_refused_page_is_skipped_with_a_warning(self):
        def refuse(dist):
            raise SystemExit("build_draft_page: ../v2/roster-paste.js is no longer loaded by app/draft/index.html")
        reason, dist, printed = self.run_with(refuse)
        self.assertIn("roster-paste.js", reason)
        self.assertFalse((dist / "draft").exists())
        self.assertIn("WARNING draft/ not published", printed)

    def test_missing_file_is_skipped_with_a_warning(self):
        def missing(dist):
            raise FileNotFoundError("app/v2/roster-paste.js")
        reason, dist, printed = self.run_with(missing)
        self.assertIn("roster-paste.js", reason)
        self.assertFalse((dist / "draft").exists())

    def test_success_returns_none(self):
        reason, dist, printed = self.run_with(build_draft_page.build)
        self.assertIsNone(reason)
        self.assertTrue((dist / "draft" / "index.html").is_file())
        self.assertNotIn("WARNING", printed)


class DraftPageServed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise _render_env.unavailable("playwright is not installed")
        cls._tmp = tempfile.TemporaryDirectory()
        dist = Path(cls._tmp.name)
        (dist / "assets").mkdir()
        shutil.copy2(ROOT / "app" / "trade-value-chart" / "assets" / "value-model.js", dist / "assets" / "value-model.js")
        shutil.copy2(ROOT / "config" / "lineup_parameters.json", dist / "assets" / "lineup-parameters.json")
        build_draft_page.build(dist)
        cls._server = serve(dist)
        cls.base = cls._server.__enter__()
        cls._pwcm = sync_playwright()
        cls.pw = cls._pwcm.__enter__()
        try:
            cls.browser = cls.pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except Exception as exc:
            cls._pwcm.__exit__(None, None, None)
            cls._server.__exit__(None, None, None)
            cls._tmp.cleanup()
            raise _render_env.unavailable(f"chromium could not start: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pwcm.__exit__(None, None, None)
        cls._server.__exit__(None, None, None)
        cls._tmp.cleanup()

    def test_published_page_runs_with_every_request_answered(self):
        ctx = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors, failed = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: failed.append(f"{r.status} {r.url}") if r.status >= 400 and r.url.startswith(self.base) else None)
        page.on("requestfailed", lambda r: failed.append(f"failed {r.url}") if r.url.startswith(self.base) else None)
        page.add_init_script(preview_script())
        page.goto(self.base.rstrip("/") + "/draft/")
        page.wait_for_function("() => window.DraftApp && DraftApp.app.calc && document.querySelector('#app[data-view]')")
        page.keyboard.press("b")
        self.assertEqual(page.get_attribute("#app", "data-view"), "board")
        self.assertGreater(page.locator("#rows tr[data-key]").count(), 50)
        self.assertEqual(errors, [])
        self.assertEqual(failed, [])
        self.assertTrue(page.evaluate("() => typeof DraftSnake === 'object'"))
        self.assertTrue(page.evaluate("() => typeof DDFRosterPaste === 'object' && !!window.ValueModel"))


if __name__ == "__main__":
    unittest.main()
