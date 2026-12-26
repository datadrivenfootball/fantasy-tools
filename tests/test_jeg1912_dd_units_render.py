"""JEG-1912: DDF values show a small "DD" suffix and a header caption on every next-app and v2 page.

Decisions (Jeremy):
- 2026-11-29: numbers get a small "DD" suffix and no $ sign.
- 2026-12-14, caption A, once in each page header: "DDF value, worth $1 per DD of a $200 draft budget",
  with hover on DD: "1 DD = $1 of a $200 draft budget".

Checks (no browser needed — static HTML/CSS/JS source):
1. Each next-app HTML page has exactly one .ddf-dd-caption with the correct text and abbr title.
2. app/next/styles.css has the ::after DD rule.
3. app/draft/index.html has the caption; app/draft/draft.css has the .ddf-dd-caption rule.
4. app/v2/shell.html has the .v2-dd-caption; app/v2/v2.css has the .v2-dd-caption rule.
5. The JS files that surface DDF values include " DD" in the right places (spot-check).
6. No DD suffix appears in contexts that must stay numeric (data-trade-value attr, aria-label for numeric fields).
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NEXT = REPO / "app" / "next"
V2 = REPO / "app" / "v2"
DRAFT = REPO / "app" / "draft"

CAPTION_INNER = 'DDF value, worth $1 per <abbr title="1 DD = $1 of a $200 draft budget">DD</abbr> of a $200 draft budget'

# Pages that must carry the next-app caption
NEXT_PAGES = [
    "build.html", "explore.html", "find.html", "partners.html",
    "team.html", "teams.html", "values.html", "waivers.html",
]


class DdCaptionHtml(unittest.TestCase):
    """Every next-app page carries exactly one header caption."""

    def _page(self, name):
        return (NEXT / name).read_text(encoding="utf-8")

    def test_caption_present_in_all_next_pages(self):
        for name in NEXT_PAGES:
            with self.subTest(page=name):
                html = self._page(name)
                count = html.count('class="ddf-dd-caption"')
                self.assertEqual(count, 1, f"{name}: expected 1 .ddf-dd-caption, got {count}")

    def test_caption_text_correct(self):
        for name in NEXT_PAGES:
            with self.subTest(page=name):
                html = self._page(name)
                self.assertIn(CAPTION_INNER, html, f"{name}: caption text mismatch")

    def test_caption_inside_header(self):
        """The caption must come before </header>."""
        for name in NEXT_PAGES:
            with self.subTest(page=name):
                html = self._page(name)
                cap_pos = html.find('class="ddf-dd-caption"')
                hdr_close = html.find("</header>", cap_pos)
                self.assertGreater(hdr_close, cap_pos, f"{name}: caption is not inside <header>")


class DdCaptionCss(unittest.TestCase):
    """styles.css and draft.css define .ddf-dd-caption."""

    def test_next_styles_has_dd_after_rule(self):
        css = (NEXT / "styles.css").read_text(encoding="utf-8")
        self.assertIn('.ddf-dd-caption', css)
        # The ::after rule for table cells
        self.assertIn('content:"\\202FDD"', css.replace(' ', '').replace('"\\202F', '"\\202F'))

    def test_next_styles_has_ddf_dd_caption_abbr(self):
        css = (NEXT / "styles.css").read_text(encoding="utf-8")
        self.assertIn('.ddf-dd-caption abbr', css)

    def test_draft_css_has_ddf_dd_caption(self):
        css = (DRAFT / "draft.css").read_text(encoding="utf-8")
        self.assertIn('.ddf-dd-caption', css)

    def test_v2_css_has_v2_dd_caption(self):
        css = (V2 / "v2.css").read_text(encoding="utf-8")
        self.assertIn('.v2-dd-caption', css)
        self.assertIn('.v2-dd-suf', css)


class DdCaptionDraft(unittest.TestCase):
    """Draft page has the caption and draft-app.js has the KPI suffix."""

    def test_draft_index_has_caption(self):
        html = (DRAFT / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="ddf-dd-caption"', html)
        self.assertIn(CAPTION_INNER, html)

    def test_draft_app_kpi_suffix(self):
        js = (DRAFT / "draft-app.js").read_text(encoding="utf-8")
        # Both KPI nodes should have the narrow-space DD small
        self.assertIn(r'\u202FDD', js)


class DdV2Caption(unittest.TestCase):
    """v2/shell.html has the v2-dd-caption."""

    def test_shell_has_v2_dd_caption(self):
        html = (V2 / "shell.html").read_text(encoding="utf-8")
        self.assertIn('class="v2-dd-caption"', html)
        self.assertIn(CAPTION_INNER.replace('class="ddf-dd-caption"', 'class="v2-dd-caption"')
                      if 'ddf-dd-caption' in CAPTION_INNER else CAPTION_INNER, html)


class DdJsSpotCheck(unittest.TestCase):
    """Spot-check JS files for DD suffix in DDF value display contexts."""

    def test_find_page_trade_value_dd(self):
        js = (NEXT / "find-page.js").read_text(encoding="utf-8")
        self.assertIn('B.you === "DDF" ? " DD" : ""', js)

    def test_ddf_opportunity_dd(self):
        js = (NEXT / "ddf-opportunity.js").read_text(encoding="utf-8")
        self.assertIn('" DD value (', js)

    def test_build_trade_matchrow_dd(self):
        js = (NEXT / "build-trade.js").read_text(encoding="utf-8")
        # matchRow should use '+ \' DD\'' not 'DDF '
        self.assertIn("' DD'", js)

    def test_v2_v2js_dd(self):
        js = (V2 / "v2.js").read_text(encoding="utf-8")
        self.assertIn('result.key === DDF_KEY ? " DD" : ""', js)

    def test_v2_waivers_dd(self):
        js = (V2 / "waivers.js").read_text(encoding="utf-8")
        self.assertIn('DD starter value', js)

    def test_no_dd_suffix_on_data_trade_value_attr(self):
        """data-trade-value= captures a machine-readable number; DD suffix must not bleed into it."""
        js = (NEXT / "find-page.js").read_text(encoding="utf-8")
        # The attr value ends at the closing " before > — verify the DD suffix only appears after
        # the closing " of data-trade-value, not inside it.
        # The pattern should be: data-trade-value="' + shown(t.edge) + '">' + shown(t.edge) + (... DD ...)
        self.assertIn('data-trade-value="\'', js)
        # DD suffix must not appear inside the attribute value (between data-trade-value=" and the next ")
        attr_val_match = re.search(r'data-trade-value="[^"]*" DD', js)
        self.assertIsNone(attr_val_match, "DD suffix leaked into data-trade-value attribute value")


if __name__ == "__main__":
    unittest.main()
