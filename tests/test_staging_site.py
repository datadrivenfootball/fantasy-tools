"""JEG-1824: the staging branch's build adds the signed-in app at account/, noindex, using the site around it.

The copy of that build to /staging/ is tested in tests/test_staging_assemble.py (docs/staging-site.md).
"""
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import build_staging_site as bss  # noqa: E402
import site_noindex as sn  # noqa: E402


class AccountBuildTest(unittest.TestCase):
    """The app as the staging branch's build adds it at account/."""

    def setUp(self):
        self.dist = Path(tempfile.mkdtemp())
        self.out = bss.build_account(self.dist, "tv-test")

    def test_every_app_page_is_published_and_noindex_even_when_the_site_is_indexed(self):
        pages = sorted(p.name for p in bss.SOURCE.glob("*.html"))
        self.assertIn("index.html", pages)
        self.assertEqual(self.out, self.dist / "account")
        self.assertEqual(pages, sorted(p.name for p in self.out.glob("*.html")))
        for name in pages:
            self.assertIn(sn.ROBOTS, (self.out / name).read_text(encoding="utf-8"), name)

    def test_the_app_uses_the_site_around_it_not_the_live_one(self):
        # On /staging/account/ it must load /staging/styles.css and /staging/ pages, so the audit sees
        # the staging site; once promoted to /account/ the same links reach the main site.
        for path in self.out.iterdir():
            if path.suffix == ".html":
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("https://ddf.galleryparkholdings.com/", text, path.name)
                self.assertNotIn("datadrivenfootball.github.io/fantasy-tools", text, path.name)
        self.assertIn('href="../styles.css"', (self.out / "index.html").read_text(encoding="utf-8"))
        bridge = (self.out / "league-bridge.js").read_text(encoding="utf-8")
        self.assertIn('new URL("../", location.href).href', bridge)

    def test_own_scripts_are_version_stamped(self):
        self.assertIn('src="app.js?v=tv-test"', (self.out / "index.html").read_text(encoding="utf-8"))

    def test_extension_zip_beside_the_pages(self):
        with zipfile.ZipFile(self.out / "ddf-espn-extension.zip") as zf:
            self.assertIn("ddf-espn-extension/manifest.json", zf.namelist())


if __name__ == "__main__":
    unittest.main()
