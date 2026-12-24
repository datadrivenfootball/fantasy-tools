"""JEG-1812: AI Copy button puts a short guide-page line on the clipboard.

The full prompt stays as a fallback for chatbots that can't open links. A chatbot reads the guide page without running
its scripts, so on both builds the whole prompt must be in the page's plain HTML. No dist/, npx or browser needed here;
tests/test_public_build.py checks the same on the two built sites, and tests/test_public_site_render.py clicks Copy.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import build_public_site as bps  # noqa: E402
import build_root_pages as brp  # noqa: E402

NEXT = ROOT / "app" / "next"

AI_PAGES = ("ai.html", "connect.html", "find.html", "index.html", "values.html")
PROMPT_IDS = ("prompt-text", "prompt-text-short")
STANDARD_ROSTER = "1 QB, 2 RB, 2 WR, 1 TE, 1 FLEX, 1 K, 1 DEF, 7 bench"


def prompt_of(page: str, ident: str = "prompt-text") -> str:
    return re.search(rf'<script type="text/plain" id="{ident}">(.*?)</script>', page, re.S).group(1).strip()


def config_roster() -> dict:
    shape = json.loads((ROOT / "config" / "roster.json").read_text(encoding="utf-8"))["roster_shape"]
    return {k: n for k, n in shape.items() if n}


def stated_rosters(prompt: str) -> list[dict]:
    """Every default roster a prompt states, read back to {slot: count}; "WR 3", "WR3" and "3 WR" all count."""
    out = []
    for text in re.findall(r"\(default ([^)]*\bbench\b[^)]*|[^)]*\bWR[^)]*)\)", prompt):
        pairs = re.findall(r"(\d+) ([A-Za-z]+)", text) if text[0].isdigit() else \
            [(n, k) for k, n in re.findall(r"([A-Za-z]+) ?(\d+)", text)]
        out.append({k.upper(): int(n) for n, k in pairs})
    return out


def text_without_scripts(page: str) -> str:
    """What a reader that runs no scripts gets: script and style blocks dropped, tags removed, entities decoded."""
    page = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S | re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", page))


class GuideReadsWithoutScripts(unittest.TestCase):
    def check(self, guide: str, prompt: str):
        text = text_without_scripts(guide)
        lines = prompt.splitlines()
        self.assertGreater(len(lines), 40)
        self.assertIn(lines[0], text)
        self.assertIn(lines[-1], text)
        self.assertIn(prompt, text)
        self.assertNotIn("{{", guide)
        self.assertNotIn("}}", text)   # the public page's version script holds a plain "}}"

    def test_private_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            guide = brp.write_ai_guide(Path(tmp)).read_text(encoding="utf-8")
        prompt = prompt_of((NEXT / "connect.html").read_text(encoding="utf-8"))
        self.check(guide, prompt.replace("{{DEFAULT_ROSTER}}", STANDARD_ROSTER))

    def test_public_build(self):
        # The real page steps on the real pages and string table; only the files that need a built dist/ are left out.
        m = dict(bps.load_manifest(), files=[], v2_files=[], generated=[], dist_files=[])
        texts, _, _ = bps.transform(m, bps.load_strings(), ROOT / "no-dist", "tv-test", "notice", strict=False)
        prompt = prompt_of(texts["ai.html"])
        self.assertNotEqual(prompt, prompt_of((NEXT / "ai.html").read_text(encoding="utf-8")), "the public prompt")
        self.check(texts["ai-instructions.html"], prompt)

    def test_every_prompt_states_the_config_roster(self):
        m = dict(bps.load_manifest(), files=[], v2_files=[], generated=[], dist_files=[])
        public, _, _ = bps.transform(m, bps.load_strings(), ROOT / "no-dist", "tv-test", "notice", strict=False)
        for name in AI_PAGES:
            source = (NEXT / name).read_text(encoding="utf-8")
            pages = {"private": brp.fill_roster(source), "public": public[name]}
            for build, page in pages.items():
                for ident in PROMPT_IDS:
                    with self.subTest(build=build, page=name, prompt=ident):
                        self.assertEqual(stated_rosters(prompt_of(page, ident)), [config_roster()])

    def test_stated_rosters_reads_the_old_wordings(self):
        old = {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 1, "BENCH": 6}
        for text in ("QB 1, RB 2, WR 3, TE 1, FLEX 1, bench 6", "QB1 RB2 WR3 TE1 FLEX1 bench 6",
                     "1 QB, 2 RB, 3 WR, 1 TE, 1 FLEX, 6 bench"):
            self.assertEqual(stated_rosters(f"roster slots (default {text})."), [old])

    def test_no_hand_kept_copy(self):
        self.assertFalse((NEXT / "ai-instructions.html").exists(), "both builds write this page from their own prompt")

    def test_public_guide_refuses_a_prompt_it_cannot_finish(self):
        block = '<script type="text/plain" id="prompt-text">{}</script>'
        for page in (block.format("default {{DEFAULT_ROSTER}}"), block.format(" "), "<p>no prompt</p>"):
            with self.subTest(page=page), self.assertRaises(bps.PublicBuildError):
                bps.guide_page(page, "ai.html")


class AiCopyPointsToGuidePage(unittest.TestCase):
    """JEG-1812 (Jeremy, 2026-12-10, voice): Copy puts a short line on the clipboard that sends the chatbot to an
    open page with the full instructions; the full prompt stays as a fallback for chatbots that can't open links."""

    def test_guide_page_holds_the_full_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = brp.write_ai_guide(Path(tmp)).read_text(encoding="utf-8")
        self.assertEqual(brp.AI_GUIDE, "ai-instructions.html")
        self.assertIn("STEP 0 - CONNECT THE DDF TOOL", page)
        self.assertIn(f"roster slots (default {STANDARD_ROSTER})", page)
        self.assertNotIn("{{", page)
        self.assertNotIn("<script", page)

    def test_roster_text_matches_engine_wording(self):
        shape = json.loads((ROOT / "config" / "roster.json").read_text(encoding="utf-8"))["roster_shape"]
        self.assertEqual(brp.roster_text(shape), STANDARD_ROSTER)

    def test_build_writes_the_guide(self):
        import inspect
        self.assertIn("write_ai_guide(dist, source)", inspect.getsource(brp.build))

    def test_every_ai_section_copies_the_line_and_keeps_the_full_prompt(self):
        for name in AI_PAGES:
            with self.subTest(page=name):
                page = (NEXT / name).read_text(encoding="utf-8")
                self.assertIn('id="copy-ai-line" type="button">\u29c9 Copy AI prompt</button>', page)
                self.assertIn('id="copy-prompt" type="button">Copy the full prompt</button>', page)
                self.assertIn('id="prompt-text"', page)
                # The note is its own line under the row; inside .ai-in (a flex row) it is squeezed to a column.
                row = re.search(r'<div class="ai-in">.*?</div>', page, re.S).group(0)
                self.assertNotIn("copy-prompt", row)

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
