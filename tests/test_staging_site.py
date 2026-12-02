"""JEG-1824: the staging app is published at /staging/ and kept out of search.

Jeremy, 2026-12-02: a staging site at a /staging-style link on the DDF address, not in the
site's index. pipelines/build_staging_site.py copies staging/account/ to dist/staging/.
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


class StagingBuildTest(unittest.TestCase):
    def setUp(self):
        self.dist = Path(tempfile.mkdtemp())
        self.out = bss.build(self.dist, "tv-test")

    def test_every_staging_page_is_published_and_noindex_even_when_the_site_is_indexed(self):
        pages = sorted(p.name for p in bss.SOURCE.glob("*.html"))
        self.assertIn("index.html", pages)
        self.assertEqual(pages, sorted(p.name for p in self.out.glob("*.html")))
        for name in pages:
            html = (self.out / name).read_text(encoding="utf-8")
            self.assertIn(sn.ROBOTS, html, name)  # set by the staging build itself, not by SITE_NOINDEX

    def test_headers_mark_the_whole_folder_noindex_and_keep_other_rules(self):
        (self.dist / "_headers").write_text("/assets/*\n  Cache-Control: max-age=60\n", encoding="utf-8")
        bss.build(self.dist, "tv-test")
        bss.build(self.dist, "tv-test")  # idempotent: one staging block, never two
        text = (self.dist / "_headers").read_text(encoding="utf-8")
        self.assertIn("/assets/*\n  Cache-Control: max-age=60\n", text)
        self.assertEqual(1, text.count("/staging/*"))
        self.assertIn("X-Robots-Tag: noindex, nofollow", text)

    def test_not_listed_in_any_robots_txt(self):
        self.assertFalse((self.out / "robots.txt").exists())
        self.assertFalse((self.dist / "robots.txt").exists())

    def test_own_scripts_are_version_stamped_and_no_dead_github_origin_remains(self):
        index = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="app.js?v=tv-test"', index)
        for path in self.out.iterdir():
            if path.suffix in (".html", ".js"):
                self.assertNotIn("datadrivenfootball.github.io/fantasy-tools", path.read_text(encoding="utf-8"), path.name)

    def test_extension_zip_beside_the_pages(self):
        with zipfile.ZipFile(self.out / "ddf-espn-extension.zip") as zf:
            self.assertIn("ddf-espn-extension/manifest.json", zf.namelist())


if __name__ == "__main__":
    unittest.main()
