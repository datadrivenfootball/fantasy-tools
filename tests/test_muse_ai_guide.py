"""JEG-1812: AI Copy button puts a short guide-page line on the clipboard.

The full prompt stays as a fallback for chatbots that can't open links.
Tests are split from test_muse_audit_fixes.py to keep PR A and PR B independent.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEXT = ROOT / "app" / "next"

AI_PAGES = ("ai.html", "connect.html", "find.html", "index.html", "values.html")
STANDARD_ROSTER = "1 QB, 2 RB, 2 WR, 1 TE, 1 FLEX, 1 K, 1 DEF, 7 bench"


class AiCopyPointsToGuidePage(unittest.TestCase):
    """JEG-1812 (Jeremy, 2026-12-10, voice): Copy puts a short line on the clipboard that sends the chatbot to an
    open page with the full instructions; the full prompt stays as a fallback for chatbots that can't open links."""

    def test_guide_page_holds_the_full_prompt(self):
        import tempfile
        from pipelines import build_root_pages as brp
        with tempfile.TemporaryDirectory() as tmp:
            page = brp.write_ai_guide(Path(tmp)).read_text(encoding="utf-8")
        self.assertEqual(brp.AI_GUIDE, "ai-instructions.html")
        self.assertIn("STEP 0 - CONNECT THE DDF TOOL", page)
        self.assertIn(f"roster slots (default {STANDARD_ROSTER})", page)
        self.assertNotIn("{{", page)
        self.assertNotIn("<script", page)

    def test_roster_text_matches_engine_wording(self):
        from pipelines import build_root_pages as brp
        shape = json.loads((ROOT / "config" / "roster.json").read_text(encoding="utf-8"))["roster_shape"]
        self.assertEqual(brp.roster_text(shape), STANDARD_ROSTER)

    def test_build_writes_the_guide(self):
        import inspect
        from pipelines import build_root_pages as brp
        self.assertIn("write_ai_guide(dist, source)", inspect.getsource(brp.build))

    def test_every_ai_section_copies_the_line_and_keeps_the_full_prompt(self):
        for name in AI_PAGES:
            with self.subTest(page=name):
                page = (NEXT / name).read_text(encoding="utf-8")
                self.assertIn('id="copy-ai-line" type="button">\u29c9 Copy AI prompt</button>', page)
                self.assertIn('id="copy-prompt" type="button">Copy the full prompt</button>', page)
                self.assertIn('id="prompt-text"', page)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_copied_line_points_beside_the_current_page(self):
        src = (NEXT / "site.js").read_text(encoding="utf-8")
        fn = re.search(r"window\.DDF\.aiGuideLine = function\(\)\{.*?\n  \};", src, re.S).group(0)
        js = ("var window={DDF:{}};var location={href:'https://ddf.galleryparkholdings.com/staging/values.html?x=1#y'};"
              + fn + "process.stdout.write(window.DDF.aiGuideLine());")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
        self.assertEqual(out, "Please read Data Driven Football's guide for AI assistants at "
                              "https://ddf.galleryparkholdings.com/staging/ai-instructions.html "
                              "and use it to help me with my fantasy football league.")


if __name__ == "__main__":
    unittest.main()
