"""JEG-1544: every built page that shows FantasyCalc values or DDF Value (a FantasyCalc derivative) credits
FantasyCalc with a visible link to https://fantasycalc.com, per their Terms of Usage.

Runs against the built dist/ (`make sync`); skips when dist/values.html, which only sync writes, is missing.
Jeremy, 2026-11-27 (JEG-1544 comment): the credit applies to the private live site only. The source-neutral
public-preview/ and answers/ trees show no source names by design (privacy check), so they are exempt.
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import build_root_pages as brp  # noqa: E402

DIST = ROOT / "dist"
EXEMPT = ("public-preview/", "answers/")

_HIDDEN = re.compile(r"<(script|style)\b.*?</\1>|<!--.*?-->", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_CREDIT = re.compile(r'<a\b[^>]*\bhref=["\']https://fantasycalc\.com/?["\'][^>]*>\s*FantasyCalc\s*</a>', re.I)


def visible(html: str) -> str:
    return _HIDDEN.sub("", html)


def shows_fantasycalc(html: str) -> bool:
    text = _TAG.sub(" ", visible(html))
    return "FantasyCalc" in text or "DDF Value" in text


def has_credit(html: str) -> bool:
    return bool(_CREDIT.search(visible(html)))


class CreditHelpers(unittest.TestCase):
    def test_credit_needs_a_link_to_the_site_root(self):
        page = '<p>DDF Value</p><a href="https://fantasycalc.com/trade-value-chart">chart</a>'
        self.assertTrue(shows_fantasycalc(page))
        self.assertFalse(has_credit(page))
        self.assertTrue(has_credit('<a href="https://fantasycalc.com" rel="noopener">FantasyCalc</a>'))

    def test_hidden_markup_does_not_count(self):
        self.assertFalse(has_credit('<!-- <a href="https://fantasycalc.com">FantasyCalc</a> -->'))
        self.assertFalse(shows_fantasycalc("<script>var l='DDF Value'</script><p>hi</p>"))


class AiGuideCreditsFantasyCalc(unittest.TestCase):
    """ai-instructions.html is written by the build, so a scan of app/ never sees it. Runs without a build."""

    def test_private_guide_has_the_credit_and_the_public_one_does_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = brp.write_ai_guide(Path(tmp)).read_text(encoding="utf-8")
        self.assertTrue(shows_fantasycalc(page))
        self.assertTrue(has_credit(page))
        self.assertNotIn("FantasyCalc", brp.ai_guide_html("the public prompt"))


@unittest.skipUnless((DIST / "values.html").exists(), "needs the built dist/ (make sync)")
class BuiltPagesCreditFantasyCalc(unittest.TestCase):
    def test_every_page_showing_values_links_fantasycalc(self):
        missing, checked = [], 0
        for path in sorted(DIST.rglob("*.html")):
            rel = path.relative_to(DIST).as_posix()
            if rel.startswith(EXEMPT):
                continue
            html = path.read_text(encoding="utf-8")
            if not shows_fantasycalc(html):
                continue
            checked += 1
            if not has_credit(html):
                missing.append(rel)
        self.assertGreater(checked, 5, "found almost no pages that show values; the page scan is broken")
        self.assertEqual([], missing, "pages show FantasyCalc or DDF Value without a visible FantasyCalc link")


if __name__ == "__main__":
    unittest.main()
