"""JEG-1824: /staging/ previews the whole DDF site from the staging branch, kept out of search.

Jeremy, 2026-12-02: a staging site at a /staging-style link on the DDF address, not in the site's
index, so changes are audited before they reach the main site. The deploy builds the `staging`
branch in its own checkout and pipelines/build_staging_site.py copies it to dist/staging/
(docs/staging-site.md). Needs nothing from staging/account/, so it runs on main too.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import build_staging_site as bss  # noqa: E402
import site_noindex as sn  # noqa: E402

PAGE = '<!doctype html><html><head><meta charset="utf-8"><title>{}</title></head><body></body></html>'


def fake_site(root: Path) -> Path:
    """A small built site: home, a nested page, a page already noindex-follow, root robots/sitemap/_headers."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.html").write_text(PAGE.format("home"), encoding="utf-8")
    (root / "learn").mkdir()
    (root / "learn" / "index.html").write_text(PAGE.format("learn"), encoding="utf-8")
    (root / "classic.html").write_text(PAGE.format("c").replace("<title>", '<meta name="robots" content="noindex, follow"><title>'), encoding="utf-8")
    (root / "styles.css").write_text("body{}", encoding="utf-8")
    (root / "robots.txt").write_text("User-agent: *\nAllow: /\n", encoding="utf-8")
    (root / "sitemap.xml").write_text("<urlset/>", encoding="utf-8")
    (root / "_headers").write_text("/*\n  X-Frame-Options: DENY\n", encoding="utf-8")
    return root


class AssembleTest(unittest.TestCase):
    """The deploy copies the staging branch's whole build to /staging/."""

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.staging = fake_site(tmp / "staging-build")
        (self.staging / "account").mkdir()
        (self.staging / "account" / "index.html").write_text(PAGE.format("sign in"), encoding="utf-8")
        self.dist = fake_site(tmp / "dist")
        self.main_home = (self.dist / "index.html").read_text(encoding="utf-8")
        self.out = bss.assemble(self.staging, self.dist)

    def test_the_whole_staging_site_and_the_app_are_published_under_staging(self):
        for rel in ("index.html", "learn/index.html", "styles.css", "account/index.html"):
            self.assertTrue((self.out / rel).exists(), rel)

    def test_every_staging_page_is_noindex(self):
        for page in self.out.rglob("*.html"):
            self.assertIn("noindex", sn._ROBOTS_TAG.search(page.read_text(encoding="utf-8")).group(0), page)

    def test_the_main_site_is_left_as_it_was(self):
        self.assertEqual(self.main_home, (self.dist / "index.html").read_text(encoding="utf-8"))
        self.assertIn("Allow: /", (self.dist / "robots.txt").read_text(encoding="utf-8"))
        self.assertNotIn("staging", (self.dist / "robots.txt").read_text(encoding="utf-8"))
        self.assertNotIn("staging", (self.dist / "sitemap.xml").read_text(encoding="utf-8"))

    def test_staging_copy_has_no_robots_sitemap_or_headers_of_its_own(self):
        for name in ("robots.txt", "sitemap.xml", "_headers"):
            self.assertFalse((self.out / name).exists(), name)

    def test_headers_mark_the_whole_folder_noindex_and_keep_other_rules(self):
        bss.assemble(self.staging, self.dist)  # idempotent: one staging block, never two
        text = (self.dist / "_headers").read_text(encoding="utf-8")
        self.assertIn("/*\n  X-Frame-Options: DENY\n", text)
        self.assertEqual(1, text.count("/staging/*"))
        self.assertIn("X-Robots-Tag: noindex, nofollow", text)

    def test_refuses_overlapping_folders(self):
        with self.assertRaises(SystemExit):
            bss.assemble(self.dist / "staging", self.dist)


class BuildBranchTest(unittest.TestCase):
    """The deploy step: build the staging branch in its own checkout, then assemble."""

    def test_builds_in_a_worktree_with_the_staging_flag_and_always_removes_it(self):
        tmp = Path(tempfile.mkdtemp())
        dist = fake_site(tmp / "dist")
        calls = []

        def run(cmd, cwd=None, env=None, check=False):
            calls.append((cmd, cwd, (env or {}).get(bss.STAGING_BUILD_ENV)))
            if cmd[:1] == ["make"]:
                built = fake_site(Path(cwd) / "dist")
                (built / "account").mkdir()
                (built / "account" / "index.html").write_text(PAGE.format("sign in"), encoding="utf-8")

        out = bss.build_branch("origin/staging", dist, repo=tmp, run=run)
        self.assertEqual(["git", "-C", str(tmp), "worktree", "add", "--detach"], calls[0][0][:6])
        self.assertEqual("origin/staging", calls[0][0][-1])
        self.assertEqual((["make", "sync"], "1"), (calls[1][0], calls[1][2]))
        self.assertEqual(["worktree", "remove"], calls[2][0][3:5])
        self.assertTrue((out / "account" / "index.html").exists())

    def test_a_failed_staging_build_still_removes_the_worktree_and_leaves_dist_alone(self):
        tmp = Path(tempfile.mkdtemp())
        dist = fake_site(tmp / "dist")
        calls = []

        def run(cmd, cwd=None, env=None, check=False):
            calls.append(cmd)
            if cmd[:1] == ["make"]:
                raise RuntimeError("sync failed")

        with self.assertRaises(RuntimeError):
            bss.build_branch("origin/staging", dist, repo=tmp, run=run)
        self.assertEqual(["worktree", "remove"], calls[-1][3:5])
        self.assertFalse((dist / "staging").exists())


if __name__ == "__main__":
    unittest.main()
