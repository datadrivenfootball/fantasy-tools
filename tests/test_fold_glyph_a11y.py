"""Fold and sort arrows (▸ ▾ ▴) are drawn, never read aloud (JEG-1718).

A screen reader puts an arrow into the control's name ("Show players ▾",
"More ▾", "Advanced ▾"), because it reads stylesheet-drawn text and button
text alike. The open/closed state is already announced by aria-expanded,
<details>, or aria-sort, so the arrow is decoration.

Rules checked over app/ sources:
  * A stylesheet arrow (content: "▾" or "\\25BE") is followed by the
    alt-text form `content: "▾" / ""`. Browsers without alt-text support keep
    the first declaration and still draw the arrow.
  * A script that writes an arrow with textContent/innerHTML puts it in an
    aria-hidden span, or sits on a control that has its own aria-label.

Chromium check (2026-12-09): `content:" ▾"` gave the name "Old glyph ▾";
`content:" ▾" / ""` gave "New glyph"; a button "Show players ▾" read the
arrow, "Show players<span aria-hidden> ▾</span>" did not.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
ARROW = r"(?:\s?[▸▾▴]|\\25B[48E])"
CSS_PLAIN = re.compile(r"""content\s*:\s*(["'])(""" + ARROW + r""")\1\s*(?=[;}])""", re.I)
JS_WRITE = re.compile(r"""(?:textContent|innerHTML)\s*=.*[▸▾▴]""")


def _sources(*suffixes: str):
    for path in sorted(APP.rglob("*")):
        if path.suffix in suffixes and "node_modules" not in path.parts:
            yield path


def css_offenders(text: str) -> list[str]:
    """Plain arrow `content:` declarations with no alt-text twin right after."""
    bad = []
    for m in CSS_PLAIN.finditer(text):
        glyph = re.escape(m.group(2))
        twin = re.compile(r"""\s*;\s*content\s*:\s*["']""" + glyph + r"""["']\s*/\s*["']{2}""", re.I)
        if not twin.match(text, m.end()):
            bad.append(m.group(0))
    return bad


def js_offenders(text: str) -> list[str]:
    """Arrow writes that are neither aria-hidden nor on an aria-labelled control."""
    lines = text.splitlines()
    bad = []
    for i, line in enumerate(lines):
        if not JS_WRITE.search(line):
            continue
        window = "\n".join(lines[max(0, i - 3): i + 1])
        if 'aria-hidden' in window or 'aria-label' in window:
            continue
        bad.append(f"{i + 1}: {line.strip()[:120]}")
    return bad


class FoldGlyphA11y(unittest.TestCase):
    def test_stylesheet_arrows_have_empty_alt_text(self):
        found = {}
        for path in _sources(".css", ".html"):
            bad = css_offenders(path.read_text(encoding="utf-8"))
            if bad:
                found[str(path.relative_to(APP))] = bad
        self.assertEqual(found, {}, "add `content: \"▾\" / \"\"` after each plain arrow")

    def test_script_arrows_are_aria_hidden(self):
        found = {}
        for path in _sources(".js"):
            bad = js_offenders(path.read_text(encoding="utf-8"))
            if bad:
                found[str(path.relative_to(APP))] = bad
        self.assertEqual(found, {}, "wrap the arrow in <span aria-hidden=\"true\">")

    def test_guard_catches_the_old_patterns(self):
        self.assertTrue(css_offenders('summary::after{content:"\\25BE";font-size:12px}'))
        self.assertTrue(css_offenders("x::after { content: \" ▾\"; }"))
        self.assertFalse(css_offenders('x::after{content:"\\25BE";content:"\\25BE"/""}'))
        self.assertFalse(css_offenders("x::after { content: \" ▾\"; content: \" ▾\" / \"\"; }"))
        self.assertTrue(js_offenders('toggle.textContent = open ? "Hide players ▴" : "Show players ▾";'))
        self.assertFalse(js_offenders('g.setAttribute("aria-hidden", "true");\ng.textContent = "▾";'))


if __name__ == "__main__":
    unittest.main()
