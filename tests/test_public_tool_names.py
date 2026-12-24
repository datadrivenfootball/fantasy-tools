"""JEG-2163 fix 1: every public prompt and page names only tools that mcp-public really has.

Reads the authoritative list from supabase/functions/mcp/public-text.ts (PUBLIC_TOOL_NAMES)
and verifies that no public prompt file, nor the built public pages that embed the prompt,
references a tool that is not in that list.

Private prompts (app/next/*.html script blocks outside the public fence) are not checked here.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# Parse the authoritative public tool list from the TypeScript source
# ---------------------------------------------------------------------------

def _read_public_tool_names() -> frozenset[str]:
    """Extract the string array from PUBLIC_TOOL_NAMES in public-text.ts."""
    src = (ROOT / "supabase" / "functions" / "mcp" / "public-text.ts").read_text(encoding="utf-8")
    m = re.search(r'export const PUBLIC_TOOL_NAMES\s*=\s*\[([^\]]+)\]', src, re.S)
    if not m:
        raise AssertionError("Could not find PUBLIC_TOOL_NAMES in supabase/functions/mcp/public-text.ts")
    return frozenset(re.findall(r'"([a-z_]+)"', m.group(1)))


PUBLIC_TOOLS = _read_public_tool_names()

# ---------------------------------------------------------------------------
# Pattern for detecting a tool name reference (function-call style: name(...) or bare name)
# ---------------------------------------------------------------------------

# Matches a word that looks like a DDF tool function name (lowercase with underscores)
# when it appears as a standalone identifier (not inside a longer word).
_TOOL_NAME_RE = re.compile(r'\b([a-z]+(?:_[a-z]+)+)\b')

# Known tool-like tokens that are not tool names and can be ignored.
_NOT_TOOLS = frozenset({
    "read_state", "make_state",  # always public
    "get_values", "get_player_value", "trade_targets", "compare_trade", "explain",  # always public
    "ddf_state", "my_team", "league_paste", "league_teams",  # parameter names, not tools
    "half_ppr", "ppr_12", "sf0",  # format tokens
})


def _private_tools_in_text(text: str, public_tools: frozenset[str]) -> list[str]:
    """Return every token in ``text`` that looks like a DDF tool name but is not in ``public_tools``."""
    # Only look at lines that could plausibly be a tool-call reference
    hits = []
    for m in _TOOL_NAME_RE.finditer(text):
        token = m.group(1)
        if token in _NOT_TOOLS:
            continue
        # Heuristic: skip tokens that are clearly programming constructs (long, mixed, or look like CSS/JS)
        if len(token) > 40:
            continue
        # Check known private DDF tool names only
        # We only flag tokens that look like they could be DDF tool names but aren't public:
        # specifically those that start with known DDF tool prefixes and use underscores.
        if token not in public_tools and _looks_like_ddf_tool(token):
            hits.append(token)
    return hits


_DDF_TOOL_PREFIXES = (
    "get_", "find_", "trade_", "compare_", "make_", "read_", "explain",
    "risers_", "audit_", "list_",
)


def _looks_like_ddf_tool(token: str) -> bool:
    return any(token.startswith(p) for p in _DDF_TOOL_PREFIXES)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class PublicToolNamesInPrompts(unittest.TestCase):
    """Public prompt files must not name tools that mcp-public does not have."""

    def _check_file(self, path: Path) -> list[str]:
        text = path.read_text(encoding="utf-8")
        return _private_tools_in_text(text, PUBLIC_TOOLS)

    def test_long_prompt_names_only_public_tools(self):
        path = ROOT / "config" / "public_build" / "prompts" / "ai-prompt.txt"
        hits = self._check_file(path)
        self.assertEqual(hits, [],
                         f"{path.name} references private tools: {hits}\n"
                         f"Public tools: {sorted(PUBLIC_TOOLS)}")

    def test_short_prompt_names_only_public_tools(self):
        path = ROOT / "config" / "public_build" / "prompts" / "ai-prompt-short.txt"
        hits = self._check_file(path)
        self.assertEqual(hits, [],
                         f"{path.name} references private tools: {hits}\n"
                         f"Public tools: {sorted(PUBLIC_TOOLS)}")


class PublicToolNamesInBuiltPages(unittest.TestCase):
    """Built public pages (dist-public/) must not embed private tool names in their prompt blocks."""

    DIST = ROOT / "dist-public"

    def _prompt_text(self, html_path: Path) -> str:
        """Extract text from script#prompt-text and script#prompt-text-short blocks."""
        text = html_path.read_text(encoding="utf-8")
        blocks = re.findall(r'<script[^>]+id="prompt-text(?:-short)?"[^>]*>(.*?)</script>', text, re.S)
        return "\n".join(blocks)

    @unittest.skipUnless((ROOT / "dist-public").is_dir(), "dist-public/ not built")
    def test_built_ai_page_prompt_names_only_public_tools(self):
        ai_html = self.DIST / "ai.html"
        if not ai_html.exists():
            self.skipTest("dist-public/ai.html not built")
        prompt = self._prompt_text(ai_html)
        hits = _private_tools_in_text(prompt, PUBLIC_TOOLS)
        self.assertEqual(hits, [],
                         f"dist-public/ai.html prompt references private tools: {hits}\n"
                         f"Public tools: {sorted(PUBLIC_TOOLS)}")

    @unittest.skipUnless((ROOT / "dist-public").is_dir(), "dist-public/ not built")
    def test_built_connect_page_prompt_names_only_public_tools(self):
        connect_html = self.DIST / "connect.html"
        if not connect_html.exists():
            self.skipTest("dist-public/connect.html not built")
        prompt = self._prompt_text(connect_html)
        hits = _private_tools_in_text(prompt, PUBLIC_TOOLS)
        self.assertEqual(hits, [],
                         f"dist-public/connect.html prompt references private tools: {hits}\n"
                         f"Public tools: {sorted(PUBLIC_TOOLS)}")


if __name__ == "__main__":
    unittest.main()
