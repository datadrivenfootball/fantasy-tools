"""JEG-2163 fix 1: every public prompt names only tools that mcp-public really has.

Reads the authoritative public list from supabase/functions/mcp/public-text.ts
(PUBLIC_TOOL_NAMES) and reads all tool names from supabase/functions/mcp/tools.ts
(the full TOOLS array).  Any snake_case word in a public prompt file must be either a
public tool or on the small non-tool whitelist below; if it matches a known private-only
tool or any other unrecognised snake_case token, the test fails.

Built-page checks (dist-public/) are in test_public_site_render.py, which runs with
PUBLIC_BUILD_REQUIRED=1 in the CI pipeline that also builds the public site.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# Parse the authoritative tool lists from TypeScript source files
# ---------------------------------------------------------------------------

def _read_public_tool_names() -> frozenset[str]:
    """Extract the string array from PUBLIC_TOOL_NAMES in public-text.ts."""
    src = (ROOT / "supabase" / "functions" / "mcp" / "public-text.ts").read_text(encoding="utf-8")
    m = re.search(r'export const PUBLIC_TOOL_NAMES\s*=\s*\[([^\]]+)\]', src, re.S)
    if not m:
        raise AssertionError("Could not find PUBLIC_TOOL_NAMES in supabase/functions/mcp/public-text.ts")
    return frozenset(re.findall(r'"([a-z_]+)"', m.group(1)))


def _read_all_tool_names() -> frozenset[str]:
    """Extract all tool names from the TOOLS array in tools.ts."""
    src = (ROOT / "supabase" / "functions" / "mcp" / "tools.ts").read_text(encoding="utf-8")
    m = re.search(r'const TOOLS\s*=\s*\[(.*?)\]\s*(?:as const|;)', src, re.S)
    if not m:
        raise AssertionError("Could not find TOOLS array in supabase/functions/mcp/tools.ts")
    return frozenset(re.findall(r'name:\s*"([a-z_]+)"', m.group(1)))


PUBLIC_TOOLS = _read_public_tool_names()
ALL_TOOLS = _read_all_tool_names()
PRIVATE_ONLY_TOOLS = ALL_TOOLS - PUBLIC_TOOLS

# ---------------------------------------------------------------------------
# Whitelist of snake_case tokens that appear in prompts but are NOT tool names.
# Must never include any of the public tools — the allowed set for tools comes
# solely from PUBLIC_TOOL_NAMES.
# ---------------------------------------------------------------------------

_NOT_TOOLS: frozenset[str] = frozenset({
    # Config file keys that appear in code examples (e.g. [mcp_servers.ddf])
    "mcp_servers",
    # Template variable parts that appear inside {{public.xxx}} blocks after stripping
    # (belt-and-suspenders in case the regex strips them incompletely)
    "site_url", "tool_url", "skill_url", "values_url",
})

# Pattern for snake_case words (at least one underscore)
_SNAKE_RE = re.compile(r'\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b')
# Strip {{...}} template blocks before scanning
_TEMPLATE_RE = re.compile(r'\{\{[^}]+\}\}')


def _bad_tokens_in_text(text: str, public_tools: frozenset[str],
                        private_only_tools: frozenset[str] | None = None) -> list[str]:
    """Return every problematic token in ``text``.

    Two checks:
    1. Snake_case tokens (contain underscores): must be in public_tools or _NOT_TOOLS.
    2. Private-only tool names (no underscores included): flagged as whole words
       so that a tool removed from PUBLIC_TOOL_NAMES is caught even if it has no
       underscore (e.g. 'explain' becomes private once dropped from PUBLIC_TOOL_NAMES).
    """
    if private_only_tools is None:
        private_only_tools = PRIVATE_ONLY_TOOLS
    cleaned = _TEMPLATE_RE.sub('', text)
    hits = []
    seen: set[str] = set()

    # Track 1: snake_case tokens must be public or whitelisted
    for m in _SNAKE_RE.finditer(cleaned):
        token = m.group(1)
        if token in seen:
            continue
        seen.add(token)
        if token in public_tools:
            continue
        if token in _NOT_TOOLS:
            continue
        hits.append(token)

    # Track 2: private-only tool names as whole words (catches no-underscore names like 'explain')
    for name in sorted(private_only_tools):
        if name in seen:
            continue
        if re.search(rf'\b{re.escape(name)}\b', cleaned):
            seen.add(name)
            hits.append(name)

    return hits


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class PublicToolNamesInPrompts(unittest.TestCase):
    """Public prompt source files must not name tools that mcp-public does not have.

    Mutation tests:
    - Drop a tool from PUBLIC_TOOL_NAMES → prompts that name it now fail
    - Add a private/unknown snake_case token to a prompt → fails immediately
    """

    def _check_file(self, path: Path) -> list[str]:
        text = path.read_text(encoding="utf-8")
        return _bad_tokens_in_text(text, PUBLIC_TOOLS)

    def test_long_prompt_names_only_public_tools(self):
        path = ROOT / "config" / "public_build" / "prompts" / "ai-prompt.txt"
        hits = self._check_file(path)
        self.assertEqual(hits, [],
                         f"{path.name} has unrecognised snake_case tokens: {hits}\n"
                         f"Public tools: {sorted(PUBLIC_TOOLS)}\n"
                         f"Whitelist: {sorted(_NOT_TOOLS)}")

    def test_short_prompt_names_only_public_tools(self):
        path = ROOT / "config" / "public_build" / "prompts" / "ai-prompt-short.txt"
        hits = self._check_file(path)
        self.assertEqual(hits, [],
                         f"{path.name} has unrecognised snake_case tokens: {hits}\n"
                         f"Public tools: {sorted(PUBLIC_TOOLS)}\n"
                         f"Whitelist: {sorted(_NOT_TOOLS)}")

    def test_prompts_link_the_site_with_its_full_address(self):
        """A reader inside a chatbot has no page to resolve a bare connect.html against."""
        for name in ("ai-prompt.txt", "ai-prompt-short.txt"):
            text = (ROOT / "config" / "public_build" / "prompts" / name).read_text(encoding="utf-8")
            with self.subTest(prompt=name):
                self.assertIn("{{public.site_url}}/connect.html", text)
                self.assertNotRegex(text, r"(?<!\{\{public\.site_url\}\}/)\b[a-z-]+\.html")


if __name__ == "__main__":
    unittest.main()
