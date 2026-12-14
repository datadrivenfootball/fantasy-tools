"""JEG-1907 (part 1): public build denylist checker.

Generalises answers_privacy.py and tools/public_preview_denycheck.py into one checker that covers every
section 7 rule of docs/public-build-spec.md.  tools/public_preview_denycheck.py becomes a thin wrapper;
tests/test_public_preview.py keeps working.

Rules checked per file (.html .js .mjs .css .json .md .txt .svg):
1.  BANNED text: every source and publisher the repo pulls (its pull_/save_ scripts, source registries and
    hosts; tests/test_public_privacy.py fails when one is missing), the old denycheck DENY list, the answers
    BANNED list, source-type phrases and source-count phrases.
2.  "chart" words in what a visitor can read (HTML text, visible attributes, string and template literals):
    singular drawing-UI "chart" only in VISIBLE_CHART_OK_RE phrases; code tokens, regex literals, ids, classes,
    data-* values and CSS selectors are never checked; hidden literals pass only from HIDDEN_STRING_ALLOWLIST.
3.  League platform names (ESPN, Sleeper, Yahoo, CBS, NFL.com, Fleaflicker, MFL): see PLATFORM_* below.
4.  3+ decimal numbers in .html, .txt and non-data .json files (not JS/CSS code literals); Q8 exempts ddf/prior.
5.  Extra JSON keys / row shapes and fingerprinted columns: wraps public_data_schema.check_data_dir() for data/.
6.  Private URLs: absolute (https://host) and protocol-relative (//host) URLs to any host not on the allowlist.
7.  The players-data island, private data file fetches, engine markers, unbalanced <private>/<public> fences.

Exceptions (all in one place here, not scattered through the code):
- Drawing-code files (CHART_EXEMPT_FILES, exact relative paths): "chart" anywhere is allowed.
- Hidden string literals (storage keys, event names, ids): HIDDEN_STRING_ALLOWLIST, exact contents.
- League-connection / paste copy naming a platform outside the import files: IMPORT_COPY_ALLOWLIST, exact
  path plus exact phrase.
- Regex literals in the exempt import scripts are code: banned source names there pass (paste-header skips).
- Paste walkthrough / provider toggle blocks (data-provider, data-wv-provider, data-walkthrough,
  data-wv-walkthrough elements): platform names allowed, except next to a value term.
- Slide counters ("1 of 3", "Step 2 of 4"): matched by STEP_CTX_RE.
- www.w3.org: allowed only as an xmlns attribute value (SVG/XML namespace).

Judgment calls (2026-12-11):
- `reindex` removed from BANNED for the public build: it is an internal JS function name in build-trade.js
  and not a source-methodology leak per section 7. It was in answers_privacy.py BANNED for a different reason.
- 3dp decimal rule applies only to rendered text and shipped data; not to .js/.css code literals.
- `abc.goatcounter.com` added to ALLOWED_HOSTS: the live site ships analytics.js with that host.

Review fixes (2026-12-14, JEG-1907 review):
- Chart words (lead refinement 2026-12-14, replacing the identifier-allowlist approach): only text a
  visitor can read counts; see text_segments() and VISIBLE_CHART_OK_RE.
- BANNED now carries the repo's own source names (DraftSharks, Footballguys, numberFire, ...) and
  "published values".
- Platform names pass only in the exact import/entry files, the AI prompt's import lines and the paste
  walkthrough / provider toggle blocks, and never next to a value term; as with chart words, code is not
  checked except in data/* and ddf-engine-public.js.

CLI: python3 -m pipelines.public_privacy <dir>
     python3 pipelines/public_privacy.py <dir>
Prints one line per finding, then "TOTAL N".  Exit 0 = clean, 1 = findings (printed), 2 = did not run.
"""
from __future__ import annotations

import html as _html
import re
import sys
from pathlib import Path

# Ensure pipelines/ is on sys.path for the `import public_data_schema` call below,
# whether this module is run as a script (python3 pipelines/public_privacy.py) or as
# a package (python3 -m pipelines.public_privacy).
_PIPELINES_DIR = Path(__file__).parent
if str(_PIPELINES_DIR) not in sys.path:
    sys.path.insert(0, str(_PIPELINES_DIR))

SCANNED_SUFFIXES: frozenset[str] = frozenset({".html", ".js", ".mjs", ".css", ".json", ".md", ".txt", ".svg"})
SCRIPT_SUFFIXES: frozenset[str] = frozenset({".js", ".mjs"})
# Markdown is the sha-pinned manifesto (prose); the chart-word rule is for code and pages.
CHART_SCAN_SUFFIXES: frozenset[str] = SCANNED_SUFFIXES - {".md"}

# ---------------------------------------------------------------------------
# Where a visitor can read the text (lead refinement 2026-12-14)
#
# Leaks come from what a visitor can read, not from variable names.  Each file is split into segments:
# - code: JS tokens outside string/template text, regex literals, CSS selectors and properties, and HTML
#   attribute values other than VISIBLE_ATTRS (id, class, data-*, for, href, src, ...).  Never checked for
#   chart words or platform names.
# - string: JS/JSON string literals, template-literal text and CSS strings.  Treated as visible text unless
#   the whole literal is on HIDDEN_STRING_ALLOWLIST (storage keys, event names, ids).
# - visible: HTML text nodes, VISIBLE_ATTRS values, <script type="text/plain"> bodies (the AI prompt),
#   comments, and whole .txt/.md files.
# ---------------------------------------------------------------------------

VISIBLE_ATTRS: frozenset[str] = frozenset({
    "alt", "title", "placeholder", "aria-label", "aria-description", "aria-roledescription", "aria-valuetext",
    "value", "content", "label", "summary",
})
JS_SCRIPT_TYPES = frozenset({"text/javascript", "application/javascript", "module"})
JSON_SCRIPT_TYPES = frozenset({"application/json", "application/ld+json", "importmap"})

_HTML_TOKEN_RE = re.compile(
    r"<!--.*?-->"
    r"|<(script|style)\b((?:\"[^\"]*\"|'[^']*'|[^'\">])*)>(.*?)</\1\s*>"
    r"|<[!?/]?[A-Za-z][^>]*>",
    re.I | re.S,
)
_ATTR_RE = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""")
_TAG_NAME_RE = re.compile(r"<\s*([A-Za-z][A-Za-z0-9:-]*)")
_REGEX_PREFIX_CHARS = frozenset("(,=:[!&|?{};+-*%<>~^")
_REGEX_PREFIX_WORDS = frozenset({"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void",
                                 "throw", "instanceof", "yield", "await"})


def _js_segments(src: str, base: int = 0) -> list[tuple[int, int, str]]:
    """String/template-text spans ("string"), comment spans ("visible") and regex literals ("regex", which
    are code) of JS or JSON source."""
    out: list[tuple[int, int, str]] = []
    n = len(src)
    i = 0
    stack: list[int] = []  # open-brace depth inside each ${...} of an enclosing template literal
    prev, prev_word = "", ""

    def template_text(j: int) -> int:
        """Scan template text from j; return the index after the closing ` or after ${ (pushing a level)."""
        start = j
        while j < n:
            if src[j] == "\\":
                j += 2
                continue
            if src[j] == "`":
                out.append((base + start, base + j, "string"))
                return j + 1
            if src.startswith("${", j):
                out.append((base + start, base + j, "string"))
                stack.append(0)
                return j + 2
            j += 1
        out.append((base + start, base + n, "string"))
        return n

    while i < n:
        c = src[i]
        if c.isspace():
            i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            out.append((base + i, base + j, "visible"))
            i = j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append((base + i, base + j, "visible"))
            i = j
            continue
        if c in "\"'":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            out.append((base + i + 1, base + min(j, n), "string"))
            i, prev, prev_word = j + 1, "a", ""
            continue
        if c == "`":
            i, prev, prev_word = template_text(i + 1), "a", ""
            continue
        if c == "/" and (prev in _REGEX_PREFIX_CHARS or prev == "" or prev_word in _REGEX_PREFIX_WORDS):
            j, in_class = i + 1, False
            while j < n and src[j] != "\n":
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                j += 1
            out.append((base + i, base + min(j + 1, n), "regex"))  # code; recorded for import scripts
            i, prev, prev_word = j + 1, "a", ""
            continue
        if c == "{" and stack:
            stack[-1] += 1
        elif c == "}" and stack:
            if stack[-1] == 0:
                stack.pop()
                i, prev, prev_word = template_text(i + 1), "a", ""
                continue
            stack[-1] -= 1
        if c.isalnum() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            prev, prev_word, i = "a", src[i:j], j
            continue
        prev, prev_word = c, ""
        i += 1
    return out


_CSS_STRING_RE = re.compile(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|/\*.*?\*/", re.S)


def _css_segments(src: str, base: int = 0) -> list[tuple[int, int, str]]:
    """CSS strings ("string") and comments ("visible"); selectors and properties are code."""
    return [(base + m.start() + (0 if m.group(0).startswith("/*") else 1),
             base + m.end() - (0 if m.group(0).startswith("/*") else 1),
             "visible" if m.group(0).startswith("/*") else "string")
            for m in _CSS_STRING_RE.finditer(src)]


def _attr_segments(attrs: str, base: int) -> list[tuple[int, int, str]]:
    out = []
    for m in _ATTR_RE.finditer(attrs):
        if m.group(2) is None:
            continue
        name, raw = m.group(1).lower(), m.group(2)
        quoted = raw[:1] in "\"'"
        start = base + m.start(2) + (1 if quoted else 0)
        end = base + m.end(2) - (1 if quoted else 0)
        value = raw[1:-1] if quoted else raw
        if name in VISIBLE_ATTRS:
            out.append((start, end, "visible"))
        elif name == "style":
            out += _css_segments(value, start)
        elif name.startswith("on"):
            out += _js_segments(value, start)
    return out


def _html_segments(src: str) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    pos = 0
    for m in _HTML_TOKEN_RE.finditer(src):
        if m.start() > pos:
            out.append((pos, m.start(), "visible"))
        pos = m.end()
        token = m.group(0)
        if token.startswith("<!--"):
            out.append((m.start(), m.end(), "visible"))
            continue
        if m.group(1):  # <script> or <style> with a body
            attrs, body_start = m.group(2), m.start(3)
            out += _attr_segments(attrs, m.start(2))
            if m.group(1).lower() == "style":
                out += _css_segments(m.group(3), body_start)
                continue
            declared = SCRIPT_TYPE_RE.search(attrs)
            kind = declared.group(1).lower() if declared else "text/javascript"
            if kind in JS_SCRIPT_TYPES or kind in JSON_SCRIPT_TYPES:
                out += _js_segments(m.group(3), body_start)
            else:
                out.append((body_start, m.end(3), "visible"))
            continue
        tag = _TAG_NAME_RE.match(token)
        if tag and not token.startswith(("</", "<!", "<?")):
            out += _attr_segments(token[tag.end():-1], m.start() + tag.end())
    if pos < len(src):
        out.append((pos, len(src), "visible"))
    return out


def text_segments(raw: str, suffix: str) -> list[tuple[int, int, str]]:
    """(start, end, kind) for every span of `raw` a visitor can read ("visible") or that is a literal
    ("string").  Everything not covered is code."""
    if suffix in {".html", ".svg"}:
        return _html_segments(raw)
    if suffix in {".js", ".mjs", ".json"}:
        return _js_segments(raw)
    if suffix == ".css":
        return _css_segments(raw)
    return [(0, len(raw), "visible")]


def _segment_text(raw: str, start: int, end: int, suffix: str) -> str:
    seg = raw[start:end]
    return _html.unescape(seg) if suffix in {".html", ".svg"} else seg


# JEG-1907, lead refinement 2026-12-14: string literals a visitor never reads (storage keys, event names,
# element ids and route keys) that name a chart or a league platform.  Exact, case-sensitive literal
# contents; anything else in a string literal is checked as visible text.  Built from the strings the
# public build ships (jeg-1908-public-pages dist-public and its app/next sources, 2026-12-14).
HIDDEN_STRING_ALLOWLIST: frozenset[str] = frozenset({
    # storage / data keys (ddf_value_charts: lead decision 2026-12-14, question 2 option B)
    "ddf_value_charts", "by_sleeper_id", "charts", "natural-charts",
    # element ids and classes looked up from JS
    "charts-title", "trade-charts", "panel-chart", "v2-find-ts-charts",
    # league-site keys compared in JS (the display names "ESPN", "Yahoo", "Sleeper" are not here)
    "espn", "yahoo", "sleeper",
    # analytics event names
    "league-added/espn", "league-added/sleeper",
})

SCRIPT_TYPE_RE = re.compile(r"""\btype\s*=\s*["']?([^"'\s>]+)""", re.I)

# ---------------------------------------------------------------------------
# "chart" words (lead refinement 2026-12-14)
# ---------------------------------------------------------------------------

# Files that are drawing code end to end (exact paths relative to the scanned root).
CHART_EXEMPT_FILES: frozenset[str] = frozenset({"tradechart.js", "tradechart.css", "values-chart.js"})

# In visible text, the singular drawing-UI "chart" passes only inside these phrases: the lead's list (the
# Chart tab, "on the chart", "the chart", "verdict, chart") plus the old CHART_DRAW_RE phrases that the live
# Values drawing still uses ("Values chart", "the value chart to inspect any player", "landscape chart",
# "chart and value curve", "depth chart").  Plural "charts", counts, and analyst/trade/published charts are
# hits ("trade value chart" too).  A literal or text node that is exactly "Chart" is the tab label.
VISIBLE_CHART_OK_RE = re.compile(
    r"\bchart\s+tab\b|\bthe\s+chart\b(?!s)|\bverdict,\s+chart\b(?!s)"
    r"|(?<!trade )(?<!analyst )(?<!published )\bvalues?\s+chart\b(?!s)"
    r"|\blandscape\s+chart\b(?!s)|\bchart\s+and\s+value\s+curve\b|\bdepth[\s-]chart\b(?!s)",
    re.I,
)
CHART_TAB_LABEL_RE = re.compile(r"^\s*chart\s*$", re.I)

CHART_TOKEN_RE = re.compile(r"[A-Za-z0-9_$]*chart[A-Za-z0-9_$]*", re.I)
_CHART_RE = re.compile(r"chart", re.I)

# Slide / step counters ("Step 1 of 3", "1 of 3:") are UI, not blend counts.
STEP_CTX_RE = re.compile(r'(slide-title">|aria-atomic="true">(Step )?|Step )$')

# ---------------------------------------------------------------------------
# League platform names (spec section 7 "League platforms"; review fix 2026-12-14)
# ---------------------------------------------------------------------------

# Substring match so identifiers (espnId, bySleeperId, cbsros) and hosts count too.
PLATFORM_RE = re.compile(r"espn|cbs|yahoo|sleeper|nfl\.com|fleaflicker|myfantasyleague|\bmfl\b", re.I)

# The only files where platform names may appear (exact paths relative to the scanned root): the spec's
# entry and import files (connect*, setup*, league-paste.js, rosterparse.js, v2/roster-paste.js,
# espn-import.js, sleeper-import.js, sleeper-players.json) plus teams-entry.js (lead review 2026-12-14).
PLATFORM_IMPORT_FILES: frozenset[str] = frozenset({
    "connect.html", "connect-entry.js", "setup.html", "setup-entry.js", "teams-entry.js",
    "league-paste.js", "rosterparse.js", "v2/roster-paste.js",
    "espn-import.js", "sleeper-import.js", "sleeper-players.json",
})

# Platform names are hits anywhere in these files, code included (spec section 7), as in data/*.
PLATFORM_ALWAYS_BANNED: frozenset[str] = frozenset({"ddf-engine-public.js"})

# Paste walkthrough and provider toggle blocks on value pages (waivers.html, build.html): lead decision
# 2026-12-14 (question 1, option B).  The element carrying one of these attributes, and everything inside it.
PLATFORM_IMPORT_BLOCK_RE = re.compile(r"""\bdata-(?:wv-)?(?:provider|walkthrough)\s*=""", re.I)

# JEG-1907, lead decision 2026-12-14: league-connection and paste-instruction copy outside the import files
# that may name a platform.  Exact relative path plus exact phrase (as shipped); never a pattern.  A platform
# name passes only inside one of these phrases, and never next to a value term.
IMPORT_COPY_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "settings.html": ('IMPORT_NAME={sleeper:"Sleeper",espn:"ESPN",yahoo:"Yahoo"}',),
    "v2/waivers.js": ('{espn:"ESPN",yahoo:"Yahoo",sleeper:"Sleeper"}',),
    "v2/finder.js": (" on the ESPN page", " on the Yahoo page"),
    "waivers.html": ("Paste the whole Free Agents (ESPN) or Players (Yahoo) page",),
}


def _import_copy_spans(name: str, raw: str) -> list[tuple[int, int]]:
    spans = []
    for phrase in IMPORT_COPY_ALLOWLIST.get(name, ()):
        start = raw.find(phrase)
        while start != -1:
            spans.append((start, start + len(phrase)))
            start = raw.find(phrase, start + 1)
    return spans


# The AI prompt block (<script type="text/plain" id="prompt-text">) on any page: platform names may appear
# on its lines that are about pasting or connecting a league.
AI_PROMPT_RE = re.compile(r"""<script\b[^>]*\bid\s*=\s*["']?prompt-text\b[^>]*>(.*?)</script\s*>""", re.I | re.S)
IMPORT_CONTEXT_RE = re.compile(
    r"paste|roster|league|username|free agents|players page|select all|import|connect", re.I
)

# "Next to a value": a platform name within VALUE_PROXIMITY chars (same text run) of these terms is always a
# hit, in any file, including the import files and the prompt.  `.value` (a DOM property) is not a value term.
VALUE_PROXIMITY = 80
VALUE_PROXIMITY_RE = re.compile(
    r"(\bprojections?\b|\bprojected\b|rest[\s-]+of[\s-]+season|\bros\b"
    r"|\brank(?:ings?|s)?\b|(?<!\.)\bvalues?\b|\bpoints\b|\bpts\b|estimates?|indexed|rescaled|per[- ]source"
    r"|espn-implied)",
    re.I,
)


def _line_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    return line_start, len(text) if line_end == -1 else line_end


# "Next to" means in the same run of text: the window stops at quotes, tags and code punctuation, so JS such
# as `p==="espn"?value.match(...)` is not a platform name next to a value.
# A single quote between letters is an apostrophe ("ESPN's projections"), not a break.
PHRASE_BREAK_RE = re.compile(r"""[;{}()\[\]=<>"`|?\n]|(?<![A-Za-z])'|'(?![A-Za-z])""")


def _platform_is_value_adjacent(text: str, m_start: int, m_end: int) -> bool:
    """True when a value term sits within VALUE_PROXIMITY chars of a platform-name match, in the same text run."""
    lo = max(0, m_start - VALUE_PROXIMITY)
    hi = min(len(text), m_end + VALUE_PROXIMITY)
    for brk in PHRASE_BREAK_RE.finditer(text, lo, m_start):
        lo = brk.end()
    brk = PHRASE_BREAK_RE.search(text, m_end, hi)
    if brk:
        hi = brk.start()
    return bool(VALUE_PROXIMITY_RE.search(text, lo, hi))


# ---------------------------------------------------------------------------
# URLs
# ---------------------------------------------------------------------------

# Allowed URL hosts.  Absolute URLs to any other host are banned.
ALLOWED_HOSTS: frozenset[str] = frozenset({
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    # Analytics (live site ships abc.goatcounter.com; lead review 2026-12-11)
    "www.google-analytics.com",
    "www.googletagmanager.com",
    "abc.goatcounter.com",
    # Platform import/league hosts (used in entry/import files)
    "api.sleeper.app",
    "fantasy.espn.com",
    "lm-api-reads.fantasy.espn.com",
    "pub.fantasy.espn.com",
    "football.fantasysports.yahoo.com",
    "fantasysports.yahooapis.com",
    "sleeper.com",
})
ABS_URL_RE = re.compile(r"https?://([A-Za-z0-9.\-]+)", re.I)
# Protocol-relative URLs ("//cdn.example.com/x.js") after a quote, paren, =, comma or space.
PROTO_REL_URL_RE = re.compile(
    r"""(?<=[\s"'(`=,])//([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})(?![A-Za-z0-9\-])"""
)
W3_HOST = "www.w3.org"
# www.w3.org passes only as an xmlns attribute value (also inside data: URIs, quotes may be %22/%27).
XMLNS_VALUE_RE = re.compile(r"""\bxmlns(?::[\w-]+)?\s*=\s*(?:["']|%22|%27)?(?=https?://www\.w3\.org/)""", re.I)

# Private data files whose fetch should never appear in a public output.
PRIVATE_FETCH_RE = re.compile(
    r"(assets/comparison-sources-data\.json"
    r"|assets/reference-freshness\.json"
    r"|assets/lineup-parameters\.json"
    r"|assets/lineup-signal\.json"
    r"|assets/history/"
    r"|modules/comparison-chain-status\.json"
    r"|assets/value-model\.js"
    r"|assets/curve-widget\.js"
    r"|assets/product-data\.js"
    r"|assets/comparison-dashboard\.js"
    r"|assets/consolidation-index\.js)",
    re.I,
)

# Engine markers that must not appear in public output.
ENGINE_MARKER_RE = re.compile(
    r"(<!--\s*ddf-engine\s*-->|legacyEngine\b|TradeValueModel\b|ValueModel\b)", re.I
)

# ---------------------------------------------------------------------------
# BANNED list — the union of the old denycheck DENY, answers_privacy BANNED (less `reindex`, see above;
# `espn` and `cbs` move to the platform rule) and the repo's own source registry: the pull_/save_ scripts,
# source_probe.POLICIES, pull_ros_rankings sources, the trade-value audit list and the source hosts under
# pipelines/ and config/.  tests/test_public_privacy.py::PublicPrivacySourceRegistry fails when a source the
# repo pulls is missing here.
# ---------------------------------------------------------------------------

_SEP = r"[\s_.\-]*"


def _name(*words: str) -> str:
    """A multi-word source name, matched with or without spaces, dots, dashes or underscores between words."""
    return _SEP.join(words)


BANNED_PATTERNS = [
    # Trade-chart, projection and ranking publishers
    _name("usa", "today"), r"(?<![a-z])usat(?![a-z])", r"gannett",
    _name("fantasy", "pros"), _name("fantasy", "calc"), r"razzball",
    _name("dynasty", "process"), _name("keep", "trade", "cut"), r"\bktc\b",
    _name("draft", "sharks"), _name("fantasy", "sharks"), _name("football", "guys"), _name("roto", "baller"),
    _name("dynasty", "daddy"), _name("dynasty", "nerds"), _name("number", "fire"), _name("fan", "duel"),
    _name("fantasy", "football", "calculator"), r"nflverse", _name("roto", "wire"), _name("fantasy", "life"),
    _name("roto", "street"), r"(?<![a-z])rsj(?![a-z])", r"underdog",
    # Fantasy Points the publisher; lowercase "fantasy points" is ordinary scoring language.
    r"fantasypoints", _name("fantasy", "points", "data"), r"(?-i:Fantasy\s*Points)",
    # Analysts
    r"mike\s+clay", r"dave\s+richard", _name("hayden", "winks"), r"pianowski",
    # Source-type / methodology phrases
    r"\banalyst\b",
    r"analyst\s+charts?",
    r"live\s+market",
    r"trade\s+charts?",
    r"published\s+charts?",
    r"published\s+values?",
    r"\bindexed\b",
    r"rescaled",
    r"projection\s+sources?",
    r"held\s+source",
    r"chart\s+depth",
    r"espn-implied",
    r"source\s+freshness",
    r"buy\s*/\s*sell",
    # Source-count phrases
    r"four\s+charts?",
    r"three\s+projections?",
    r"\b[0-4]\s+of\s+[0-4]\b",
    r"\b[0-4]/4\b",
    r"\bchart\s+[a-d]\b",
    # Private island / file names
    r"players-data",
    r"methodology-data",
    r"comparison-sources",
    r"chart_values",
    r"chart_indexed",
    r"sources_included",
    r"sources_excluded",
    r"missing_sources",
    r"basis_members",
    r"source_provenance",
    # Infra names
    r"supabase",
    r"github\.io",
    r"fantasy-tools",
    # Other private methodology terms (from denycheck DENY and answers_privacy BANNED)
    r"player\s+pool",
    r"virtual\s+partner",
    r"illustrative",
    r"\bdemo\b",
    r"\bmock\b",
]
BANNED_RE = re.compile("|".join(f"(?:{p})" for p in BANNED_PATTERNS), re.I)

# 3+ decimal places — only applied to .html/.txt and non-data .json (not .js/.css code literals).
LONG_DECIMAL_RE = re.compile(r"(?<![\w.])\d+\.\d{3,}(?![\w.])")

# Fence markers.
PRIVATE_FENCE_RE = re.compile(r"<private>", re.I)
PUBLIC_FENCE_RE = re.compile(r"<public>", re.I)

# Island pattern (HTML).
ISLAND_RE = re.compile(r'<script[^>]*\bid\s*=\s*["\']?(players-data|methodology-data)["\']?', re.I)


# ---------------------------------------------------------------------------
# Per-file checks
# ---------------------------------------------------------------------------

def _relname(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _covered(text: str, start: int, end: int, regex: re.Pattern, pad: int = 40) -> bool:
    """True when a match of `regex` contains text[start:end] (searched within `pad` chars either side)."""
    for m in regex.finditer(text, max(0, start - pad), min(len(text), end + pad)):
        if m.start() <= start and end <= m.end():
            return True
    return False


def _in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(lo <= pos < hi for lo, hi in spans)


def _chart_phrase_ok(text: str, start: int, end: int) -> bool:
    """True when an allowed drawing-UI phrase ("the chart", "Chart tab", "verdict, chart") covers text[start:end]."""
    return _covered(text, start, end, VISIBLE_CHART_OK_RE)


def banned_findings(name: str, text: str, suffix: str = "") -> list[str]:
    """Findings for BANNED patterns.  In the exempt import scripts only, regex literals are code (the paste
    parsers skip header words such as fanduel or underdogs?), lead decision 2026-12-14."""
    regex_spans = []
    if name in PLATFORM_IMPORT_FILES and suffix in SCRIPT_SUFFIXES:
        regex_spans = [(a, b) for a, b, kind in _js_segments(text) if kind == "regex"]
    out = []
    for m in BANNED_RE.finditer(text):
        if _in_spans(m.start(), regex_spans):
            continue
        # Skip a chart phrase inside an allowed drawing-UI phrase ("the chart a ...").
        if _CHART_RE.search(m.group(0)) and _chart_phrase_ok(text, m.start(), m.end()):
            continue
        # Skip slide counters before "X of Y".
        if " of " in m.group(0).lower() and STEP_CTX_RE.search(text[max(0, m.start() - 30): m.start()]):
            continue
        out.append(f"{name}: banned text {m.group(0)!r} at {m.start()}")
    return out


def _element_spans(raw: str, attr_re: re.Pattern) -> list[tuple[int, int]]:
    """Spans of the HTML elements whose start tag matches attr_re (start tag through its matching end tag)."""
    spans = []
    for m in attr_re.finditer(raw):
        tag_start = raw.rfind("<", 0, m.start())
        name = _TAG_NAME_RE.match(raw, tag_start)
        if not name:
            continue
        tag = name.group(1).lower()
        opener = re.compile(rf"<(/?){re.escape(tag)}\b[^>]*>", re.I)
        depth, end = 0, len(raw)
        for t in opener.finditer(raw, tag_start):
            depth += -1 if t.group(1) else 1
            if depth == 0:
                end = t.end()
                break
        spans.append((tag_start, end))
    return spans


def platform_findings(name: str, raw: str, suffix: str, is_data_path: bool) -> list[str]:
    """Platform names.  Always hits in data/* and ddf-engine-public.js.  Elsewhere only visible text and
    string literals count (code is fine); there a name is a hit next to a value term in any file, and
    otherwise passes only in PLATFORM_IMPORT_FILES, the AI prompt's import lines, the paste-walkthrough /
    provider-toggle blocks, or as a hidden literal on HIDDEN_STRING_ALLOWLIST."""
    if is_data_path or name in PLATFORM_ALWAYS_BANNED:
        return [f"{name}: platform name {m.group(0)!r} at {m.start()}" for m in PLATFORM_RE.finditer(raw)]
    import_file = name in PLATFORM_IMPORT_FILES
    is_html = suffix in {".html", ".svg"}
    prompt_spans = [(m.start(1), m.end(1)) for m in AI_PROMPT_RE.finditer(raw)] if is_html else []
    block_spans = _element_spans(raw, PLATFORM_IMPORT_BLOCK_RE) if is_html else []
    out = []
    copy_spans = _import_copy_spans(name, raw)
    for start, end, kind in text_segments(raw, suffix):
        if kind == "regex":
            continue
        seg = _segment_text(raw, start, end, suffix)
        for m in PLATFORM_RE.finditer(seg):
            pos = start + m.start()
            if _platform_is_value_adjacent(seg, m.start(), m.end()):
                out.append(f"{name}: platform name next to value term {m.group(0)!r} at {pos}")
                continue
            if import_file or _in_spans(pos, block_spans) or _in_spans(pos, copy_spans):
                continue
            if kind == "string" and seg in HIDDEN_STRING_ALLOWLIST:
                continue
            if _in_spans(pos, prompt_spans):
                line_start, line_end = _line_bounds(seg, m.start(), m.end())
                if IMPORT_CONTEXT_RE.search(seg, line_start, line_end):
                    continue
            out.append(f"{name}: platform name outside league import {m.group(0)!r} at {pos}")
    return out


def decimal_findings(name: str, text: str) -> list[str]:
    """3+ decimal place numbers in rendered text / shipped data only."""
    return [
        f"{name}: 3+ decimal number {m.group(0)!r} at {m.start()}"
        for m in LONG_DECIMAL_RE.finditer(text)
    ]


def url_findings(name: str, text: str) -> list[str]:
    out = []
    xmlns_starts = {m.end() for m in XMLNS_VALUE_RE.finditer(text)}
    for m in ABS_URL_RE.finditer(text):
        host = m.group(1).lower().rstrip(".")
        if host in ALLOWED_HOSTS or (host == W3_HOST and m.start() in xmlns_starts):
            continue
        out.append(f"{name}: private URL host {host!r} at {m.start()}")
    for m in PROTO_REL_URL_RE.finditer(text):
        host = m.group(1).lower().rstrip(".")
        if host not in ALLOWED_HOSTS:
            out.append(f"{name}: private URL host {host!r} (protocol-relative) at {m.start()}")
    return out


def private_fetch_findings(name: str, text: str) -> list[str]:
    return [
        f"{name}: private data fetch {m.group(0)!r} at {m.start()}"
        for m in PRIVATE_FETCH_RE.finditer(text)
    ]


def engine_findings(name: str, text: str) -> list[str]:
    return [
        f"{name}: engine marker {m.group(0)!r} at {m.start()}"
        for m in ENGINE_MARKER_RE.finditer(text)
    ]


def island_findings(name: str, text: str) -> list[str]:
    return [
        f"{name}: private island {m.group(1)!r} at {m.start()}"
        for m in ISLAND_RE.finditer(text)
    ]


def fence_findings(name: str, text: str) -> list[str]:
    """Unbalanced <private>/<public> fences."""
    privates = len(PRIVATE_FENCE_RE.findall(text))
    publics = len(PUBLIC_FENCE_RE.findall(text))
    if privates != publics:
        return [f"{name}: unbalanced fences: {privates} <private> vs {publics} <public>"]
    return []


def chart_findings(name: str, raw: str, suffix: str) -> list[str]:
    """Chart words in visible text and string literals (code is fine).  A token passes when its literal is on
    HIDDEN_STRING_ALLOWLIST, the text is exactly the "Chart" tab label, or an allowed phrase covers it."""
    if name in CHART_EXEMPT_FILES or suffix not in CHART_SCAN_SUFFIXES:
        return []
    out = []
    for start, end, kind in text_segments(raw, suffix):
        if kind == "regex":
            continue
        seg = _segment_text(raw, start, end, suffix)
        if not _CHART_RE.search(seg):
            continue
        if (kind == "string" and seg in HIDDEN_STRING_ALLOWLIST) or CHART_TAB_LABEL_RE.match(seg):
            continue
        for m in CHART_TOKEN_RE.finditer(seg):
            occurrences = [m.start() + c.start() for c in _CHART_RE.finditer(m.group(0))]
            if all(_chart_phrase_ok(seg, o, o + 5) for o in occurrences):
                continue
            out.append(f"{name}: chart word {m.group(0)!r} in {kind} text at {start + m.start()}")
    return out


# ---------------------------------------------------------------------------
# Directory checker
# ---------------------------------------------------------------------------

def _scanned_files(root: Path):
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        suffix = path.suffix.lower()
        if suffix in SCANNED_SUFFIXES:
            raw = path.read_text(encoding="utf-8", errors="ignore")
            # HTML-decode so &amp;espn; still triggers the whole-text checks; the chart and platform checks
            # split the raw file into code / string / visible segments and decode visible HTML text themselves.
            yield _relname(path, root), suffix, raw, _html.unescape(raw)


def check_dir(root: Path, columns: dict[str, dict[int, float]] | None = None) -> list[str]:
    """All findings for a public output directory (dist-public or app/public-preview).

    Pass ``columns`` (the build's per-player source columns at 1 dp, keyed by label) to enable
    fingerprint checking via public_data_schema.
    """
    import public_data_schema as pds  # resolved via _PIPELINES_DIR in sys.path

    root = Path(root)
    findings: list[str] = []

    for name, suffix, raw, text in _scanned_files(root):
        is_data_path = name.startswith("data/")

        findings += fence_findings(name, text)
        findings += island_findings(name, text)
        findings += private_fetch_findings(name, text)
        findings += engine_findings(name, text)
        findings += banned_findings(name, text, suffix)
        findings += platform_findings(name, raw, suffix, is_data_path)

        # 3dp check: rendered text and non-data JSON (data/ is handled by pds below)
        if suffix in {".html", ".txt"} or (suffix == ".json" and not is_data_path):
            findings += decimal_findings(name, text)

        findings += url_findings(name, text)
        findings += chart_findings(name, raw, suffix)

    # Schema + precision + fingerprint for data/
    data_dir = root / "data"
    if data_dir.is_dir():
        findings += pds.check_data_dir(data_dir, columns=columns)

    return findings


# ---------------------------------------------------------------------------
# Legacy scope — the original denycheck rules for app/public-preview/ (JEG-1730), until PR-F
# ---------------------------------------------------------------------------

# Original DENY list from tools/public_preview_denycheck.py before JEG-1907.  The text rules are the old
# ones; the chart rule is the JEG-1907 one (chart_findings).  Output is NOT byte-compatible with the old
# script: findings print one per line in this module's format, then "TOTAL N".
_LEGACY_DENY = [
    r"cbs", r"usa ?today", r"\busat\b", r"fantasy ?pros", r"fantasy ?calc", r"razzball",
    r"dynasty ?process", r"keep ?trade ?cut", r"\bktc\b", r"analyst", r"live market",
    r"trade charts?", r"published charts?", r"\bindexed\b", r"rescaled", r"projection sources?",
    r"held source", r"chart depth", r"espn-implied", r"four charts", r"three projections",
    r"\b[0-4] of [0-4]\b", r"\b[0-4]/4\b", r"\bchart [a-d]\b", r"player pool",
    r"virtual partner", r"illustrative", r"\bdemo\b", r"\bmock\b", r"github\.io",
    r"supabase", r"fantasy-tools", r"source freshness", r"buy / sell",
]
_LEGACY_DENY_RE = re.compile("|".join(f"(?:{p})" for p in _LEGACY_DENY), re.I)


def check_denylist_only(root: Path) -> list[str]:
    """The original public_preview_denycheck.py text rules plus the JEG-1907 chart rule, for app/public-preview/.

    Does NOT apply the other public_privacy rules (platform names, URLs, 3dp, fences, schema).
    Used by the thin wrapper so test_public_preview.py keeps passing until PR-F.
    """
    root = Path(root)
    findings: list[str] = []
    for name, suffix, raw, text in _scanned_files(root):
        if suffix == ".md":
            continue
        for m in _LEGACY_DENY_RE.finditer(text):
            if _CHART_RE.search(m.group(0)) and _chart_phrase_ok(text, m.start(), m.end()):
                continue
            if " of " in m.group(0).lower() and STEP_CTX_RE.search(text[max(0, m.start() - 30): m.start()]):
                continue
            findings.append(f"{name}: banned text {m.group(0)!r} at {m.start()}")
        findings += chart_findings(name, raw, suffix)
    return findings


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None, legacy: bool = False) -> int:
    """Exit 0 = clean, 1 = findings (all printed, then TOTAL N), 2 = the check did not run."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Public build denylist checker (spec docs/public-build-spec.md section 7).",
    )
    parser.add_argument("dir", help="Path to the public output directory to scan.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Accepted for compatibility; no effect.")
    args = parser.parse_args(argv)

    root = Path(args.dir)
    if not root.is_dir():
        print(f"error: did not run: not a directory: {root}", file=sys.stderr)
        return 2
    try:
        findings = check_denylist_only(root) if legacy else check_dir(root)
    except Exception as exc:  # noqa: BLE001 — a crash must read as "did not run" (2), never as findings (1)
        print(f"error: did not run: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    for f in findings:
        print(f)
    print(f"TOTAL {len(findings)}")
    if findings:
        print(f"public_privacy: found {len(findings)} finding(s) in {root}", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
