"""JEG-1907 (part 1): public build denylist checker.

Generalises answers_privacy.py and tools/public_preview_denycheck.py into one checker for the text rules of
docs/public-build-spec.md section 7.  tools/public_preview_denycheck.py becomes a thin wrapper;
tests/test_public_preview.py keeps working.

Section 7 rules this module checks (files: .html .htm .js .mjs .css .json .map .webmanifest .md .txt .csv
.svg .xml and files with no extension):
1.  Banned text: every source and publisher the repo pulls (its pull_/save_/load_ scripts, source registries
    and hosts; tests/test_public_privacy.py fails when one is missing), the old denycheck DENY list, the
    answers BANNED list, source-type phrases and source counts.  Run on the decoded file and again on a
    "visible view" (tags removed, text joined, entities and JS escapes decoded, soft hyphens and zero-width
    characters stripped) so Fantasy<b></b>Pros or Fantasy&shy;Pros still fail.
2.  "chart" words in what a visitor can read: singular drawing-UI "chart" only in VISIBLE_CHART_OK_RE
    phrases; code tokens, regex literals, ids, classes, data-* values (unless CSS shows them through attr())
    and CSS selectors are not checked; hidden literals pass only from HIDDEN_STRING_ALLOWLIST.
3.  League platform names (ESPN, Sleeper, Yahoo, CBS, NFL.com, Fleaflicker, MFL): see PLATFORM_* below.
4.  3+ decimal numbers in rendered text and non-data .json (not JS/CSS code literals).
5.  Schema, precision and fingerprinted columns for data/: wraps public_data_schema.check_data_dir()
    (fingerprints only when the caller passes the build's source columns).
6.  URLs: absolute (https://host, https:\\/\\/host) and protocol-relative (//host) URLs to hosts not on
    ALLOWED_HOSTS.
7.  Engine markers, private data fetches, the players-data / methodology-data islands, and unbalanced
    <private>/<public> fences.

Section 7 rules NOT checked here: the file allowlist against the manifest, "no comments in JS, CSS or HTML",
the players-table-1.json schema, and noindex on a PR build.  build_public_site.py owns those.

Exceptions (all in one place here, not scattered through the code):
- Drawing-code files (CHART_EXEMPT_FILES, exact relative paths): "chart" anywhere is allowed.
- Hidden string literals (storage keys, event names, ids): HIDDEN_STRING_ALLOWLIST, exact contents.
- League-connection / paste copy naming a platform outside the import files: IMPORT_COPY_ALLOWLIST, exact
  path plus exact phrase; the user's own league data named with its platform: OWN_LEAGUE_DATA_ALLOWLIST; the AI prompt's exact import phrases: AI_PROMPT_IMPORT_PHRASES.
- Paste walkthrough / provider toggle blocks: container elements carrying data-provider, data-wv-provider,
  data-walkthrough or data-wv-walkthrough, up to their matching end tag.  Never next to a value term.
- Regex literals in the exempt import scripts are code: banned source names there pass (paste-header skips).
- Slide counters ("1 of 3", "Step 2 of 4"): matched by STEP_CTX_RE.
- www.w3.org: allowed only as an xmlns attribute value (SVG/XML namespace).

Judgment calls (2026-12-11):
- `reindex` removed from BANNED for the public build: it is an internal JS function name in build-trade.js
  and not a source-methodology leak per section 7. It was in answers_privacy.py BANNED for a different reason.
- 3dp decimal rule applies only to rendered text and shipped data; not to .js/.css code literals.
- `abc.goatcounter.com` added to ALLOWED_HOSTS: the live site ships analytics.js with that host.

Review fixes (JEG-1907 reviews and lead decisions, 2026-12-14): see the PR #2610 body and the comments at
each constant below.

CLI: python3 -m pipelines.public_privacy <dir>
     python3 pipelines/public_privacy.py <dir>
Prints one line per finding, then "TOTAL N".  Exit 0 = clean, 1 = findings (printed), 2 = did not run.
"""
from __future__ import annotations

import html as _html
import json
import re
import sys
from pathlib import Path

# Ensure pipelines/ is on sys.path for the `import public_data_schema` call below,
# whether this module is run as a script (python3 pipelines/public_privacy.py) or as
# a package (python3 -m pipelines.public_privacy).
_PIPELINES_DIR = Path(__file__).parent
if str(_PIPELINES_DIR) not in sys.path:
    sys.path.insert(0, str(_PIPELINES_DIR))

HTML_LIKE_SUFFIXES: frozenset[str] = frozenset({".html", ".htm", ".svg", ".xml"})
JS_LIKE_SUFFIXES: frozenset[str] = frozenset({".js", ".mjs", ".json", ".map", ".webmanifest"})
PLAIN_SUFFIXES: frozenset[str] = frozenset({".txt", ".md", ".csv", ""})  # "" = no extension (_headers)
SCANNED_SUFFIXES: frozenset[str] = HTML_LIKE_SUFFIXES | JS_LIKE_SUFFIXES | PLAIN_SUFFIXES | {".css"}
SCRIPT_SUFFIXES: frozenset[str] = frozenset({".js", ".mjs"})
# Markdown is the sha-pinned manifesto (prose); the chart-word rule is for code and pages.
CHART_SCAN_SUFFIXES: frozenset[str] = SCANNED_SUFFIXES - {".md"}
DECIMAL_SUFFIXES: frozenset[str] = frozenset({".html", ".htm", ".txt", ".csv", ".xml"})

# ---------------------------------------------------------------------------
# Where a visitor can read the text (lead refinement 2026-12-14)
#
# Leaks come from what a visitor can read, not from variable names.  Each file is split into segments:
# - code: JS tokens outside string/template text, CSS selectors and properties, and HTML attribute values
#   other than VISIBLE_ATTRS and CSS-shown data-* attributes.  Never checked for chart words or platforms.
# - regex: JS regex literals (code; recorded so the import scripts' header-skip regexes can pass).
# - string: JS/JSON string literals, template-literal text and CSS strings.  Treated as visible text unless
#   the whole literal is on HIDDEN_STRING_ALLOWLIST (storage keys, event names, ids).
# - visible: HTML text nodes, VISIBLE_ATTRS values, <script type="text/plain"> bodies (the AI prompt),
#   comments, and whole .txt/.md/.csv files.
# ---------------------------------------------------------------------------

VISIBLE_ATTRS: frozenset[str] = frozenset({
    "alt", "title", "placeholder", "aria-label", "aria-description", "aria-roledescription", "aria-valuetext",
    "value", "content", "label", "summary",
})
JS_SCRIPT_TYPES = frozenset({"text/javascript", "application/javascript", "module"})
JSON_SCRIPT_TYPES = frozenset({"application/json", "application/ld+json", "importmap"})
SCRIPT_TYPE_RE = re.compile(r"""\btype\s*=\s*["']?([^"'\s>]+)""", re.I)

_HTML_TOKEN_RE = re.compile(
    r"<!--.*?-->"
    r"|<(script|style)\b((?:\"[^\"]*\"|'[^']*'|[^'\">])*)>(.*?)</\1\s*>"
    r"|<[!?/]?[A-Za-z][^>]*>",
    re.I | re.S,
)
_TAG_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9:-]*)((?:\"[^\"]*\"|'[^']*'|[^'\">])*)>", re.S)
_ATTR_RE = re.compile(r"""([^\s=/>"']+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>]+))?""")
_TAG_NAME_RE = re.compile(r"<\s*([A-Za-z][A-Za-z0-9:-]*)")
_REGEX_PREFIX_CHARS = frozenset("(,=:[!&|?{};+-*%<>~^")
_REGEX_PREFIX_WORDS = frozenset({"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void",
                                 "throw", "instanceof", "yield", "await"})
# Data attributes the build's CSS shows through attr(), e.g. content:attr(data-tip) (lead option A, 2026-12-14).
CSS_ATTR_RE = re.compile(r"attr\(\s*(data-[A-Za-z0-9_-]+)", re.I)

Segment = tuple[int, int, str]


def _js_segments(src: str, base: int = 0) -> list[Segment]:
    """String/template-text spans ("string"), comment spans ("visible") and regex literals ("regex", which
    are code) of JS or JSON source."""
    out: list[Segment] = []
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
        # Known gap (follow-up): "/" after "++" or "--" is read as a regex start.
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
            out.append((base + i, base + min(j + 1, n), "regex"))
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


def _css_segments(src: str, base: int = 0) -> list[Segment]:
    """CSS strings ("string") and comments ("visible"); selectors and properties are code."""
    return [(base + m.start() + (0 if m.group(0).startswith("/*") else 1),
             base + m.end() - (0 if m.group(0).startswith("/*") else 1),
             "visible" if m.group(0).startswith("/*") else "string")
            for m in _CSS_STRING_RE.finditer(src)]


def _attr_segments(attrs: str, base: int, css_attrs: frozenset[str]) -> list[Segment]:
    out = []
    for m in _ATTR_RE.finditer(attrs):
        if m.group(2) is None:
            continue
        name, raw = m.group(1).lower(), m.group(2)
        quoted = raw[:1] in "\"'"
        start = base + m.start(2) + (1 if quoted else 0)
        end = base + m.end(2) - (1 if quoted else 0)
        value = raw[1:-1] if quoted else raw
        if name in VISIBLE_ATTRS or name in css_attrs:
            out.append((start, end, "visible"))
        elif name == "style":
            out += _css_segments(value, start)
        elif name.startswith("on"):
            out += _js_segments(value, start)
    return out


def _html_segments(src: str, css_attrs: frozenset[str]) -> list[Segment]:
    out: list[Segment] = []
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
            out += _attr_segments(attrs, m.start(2), css_attrs)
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
            out += _attr_segments(token[tag.end():-1], m.start() + tag.end(), css_attrs)
    if pos < len(src):
        out.append((pos, len(src), "visible"))
    return out


def text_segments(raw: str, suffix: str, css_attrs: frozenset[str] = frozenset()) -> list[Segment]:
    """(start, end, kind) for every span of `raw` that is a literal ("string"), a regex literal ("regex") or
    readable by a visitor ("visible").  Everything not covered is code."""
    if suffix in HTML_LIKE_SUFFIXES:
        segments = _html_segments(raw, css_attrs)
    elif suffix in JS_LIKE_SUFFIXES:
        segments = _js_segments(raw)
    elif suffix == ".css":
        segments = _css_segments(raw)
    else:
        segments = [(0, len(raw), "visible")]
    return sorted(segments)


# Decoding: entities in HTML text, \uXXXX / \xXX escapes in JS strings; soft hyphens and zero-width
# characters dropped; no-break spaces read as spaces.  Every decoded character keeps the raw offset it came
# from, so all spans and reported positions are raw-file offsets (one coordinate space).
_SOFT_CHARS = frozenset("\u00ad\u200b\u200c\u200d\u2060\ufeff")
_DECODE_TRIGGERS = frozenset("&\\\u00a0") | _SOFT_CHARS
_ENTITY_RE = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);?")
_JS_ESCAPE_RE = re.compile(r"\\(?:u\{([0-9a-fA-F]{1,6})\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|([/'\"`\\]))")

# A piece is (start, end, kind, decoded text, raw offset of each decoded character).
Piece = tuple[int, int, str, str, list[int]]


def _decode(raw: str, start: int, end: int, kind: str, suffix: str) -> tuple[str, list[int]]:
    if not any(ch in _DECODE_TRIGGERS for ch in raw[start:end]):
        return raw[start:end], list(range(start, end))
    html_mode = kind == "visible" and suffix in HTML_LIKE_SUFFIXES
    js_mode = kind == "string" and suffix in (JS_LIKE_SUFFIXES | HTML_LIKE_SUFFIXES)
    chars: list[str] = []
    offsets: list[int] = []
    i = start
    while i < end:
        out, nxt = raw[i], i + 1
        if html_mode and out == "&":
            m = _ENTITY_RE.match(raw, i, end)
            if m:
                decoded = _html.unescape(m.group(0))
                if decoded != m.group(0):
                    out, nxt = decoded, m.end()
        elif js_mode and out == "\\":
            m = _JS_ESCAPE_RE.match(raw, i, end)
            if m:
                code = m.group(1) or m.group(2) or m.group(3)
                try:
                    out = chr(int(code, 16)) if code else m.group(4)
                except (ValueError, OverflowError):
                    out = ""
                nxt = m.end()
        for ch in out:
            if ch in _SOFT_CHARS:
                continue
            chars.append(" " if ch == "\u00a0" else ch)
            offsets.append(i)
        i = nxt
    return "".join(chars), offsets


def text_pieces(raw: str, suffix: str, css_attrs: frozenset[str] = frozenset()) -> list[Piece]:
    return [(s, e, kind, *_decode(raw, s, e, kind, suffix)) for s, e, kind in text_segments(raw, suffix, css_attrs)]


# Joined views: the readable pieces of a file in order, joined so text split by tags reads as one run.
VALUE_TOKEN = "#VALUE#"  # stands for a ${...} placeholder or a .toFixed( number next to a string
_TAG_ONLY_GAP_RE = re.compile(r"(?:<[^>]*>)*")
_CONCAT_GAP_RE = re.compile(r"[\"'`]\s*\+\s*[\"'`]")
_TAG_IN_TEXT_RE = re.compile(r"<[^>]*>")


def _joined_view(raw: str, pieces: list[Piece], tag_sep: str,
                 blank_tags: bool = False) -> tuple[str, list[int], list[int | None]]:
    """(view text, raw offset per view character, view start of each piece or None for regex pieces).

    Pieces separated only by tags join with `tag_sep`; JS strings joined by `+` join directly; a ${...}
    placeholder or a .toFixed( between two literals becomes VALUE_TOKEN; anything else is a line break."""
    parts: list[str] = []
    offsets: list[int] = []
    starts: list[int | None] = []
    pos, prev_end = 0, None
    for start, end, kind, text, text_offsets in pieces:
        if kind == "regex":
            starts.append(None)
            continue
        if prev_end is not None:
            gap = raw[prev_end:start]
            if gap.startswith("${") or (".toFixed(" in gap and len(gap) < 200 and not re.search(r"[;\n]", gap)):
                sep = f" {VALUE_TOKEN} "
            elif _CONCAT_GAP_RE.fullmatch(gap):
                sep = ""
            elif _TAG_ONLY_GAP_RE.fullmatch(gap):
                sep = tag_sep
            else:
                sep = "\n"
            parts.append(sep)
            offsets.extend([start] * len(sep))
            pos += len(sep)
        if blank_tags and "<" in text:
            text = _TAG_IN_TEXT_RE.sub(lambda m: " " * len(m.group(0)), text)
        # A literal glued to a .toFixed( number in the same statement ("ESPN " + n.toFixed(1)).
        lead, tail = "", ""
        if kind == "string":
            before = re.split(r"[;\n]", raw[max(0, start - 80):start])[-1]
            after = re.split(r"[;\n]", raw[end:end + 80])[0]
            lead = f"{VALUE_TOKEN} " if ".toFixed(" in before else ""
            tail = f" {VALUE_TOKEN}" if ".toFixed(" in after else ""
        parts.append(lead)
        offsets.extend([start] * len(lead))
        pos += len(lead)
        starts.append(pos)
        parts.append(text + tail)
        offsets.extend(text_offsets + [end] * len(tail))
        pos += len(text) + len(tail)
        prev_end = end
    return "".join(parts), offsets, starts


def _phrase_spans(raw: str, pieces: list[Piece], phrases: tuple[str, ...]) -> list[tuple[int, int]]:
    """Raw spans of exact phrases (whitespace and &nbsp; runs match any whitespace), found in the raw file
    and in each decoded piece."""
    spans = []
    for phrase in phrases:
        rx = re.compile(r"\s+".join(re.escape(word) for word in phrase.split()))
        spans += [m.span() for m in rx.finditer(raw)]
        for _, _, kind, text, offsets in pieces:
            if kind != "regex":
                spans += [(offsets[m.start()], offsets[m.end() - 1] + 1) for m in rx.finditer(text)]
    return spans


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

# ---------------------------------------------------------------------------
# "chart" words (lead refinement 2026-12-14)
# ---------------------------------------------------------------------------

# Files that are drawing code end to end (exact paths relative to the scanned root).
CHART_EXEMPT_FILES: frozenset[str] = frozenset({"tradechart.js", "tradechart.css", "values-chart.js"})

# In visible text, the singular drawing-UI "chart" passes only inside these phrases: the lead's list (the
# Chart tab, "on the chart", "the chart", "verdict, chart") plus the old CHART_DRAW_RE phrases the live
# Values drawing still uses ("Values chart", "the value chart to inspect any player", "landscape chart",
# "chart and value curve", "depth chart"; lead 2026-12-14, option A).  Plural "charts", counts, and
# analyst/trade/published charts are hits; BAD_CHART_RE overrides ("trade value chart").
# A literal or text node that is exactly "Chart" is the tab label.
VISIBLE_CHART_OK_RE = re.compile(
    r"\bchart\s+tab\b|\bthe\s+chart\b(?!s)|\bverdict,\s+chart\b(?!s)|\bvalues?\s+chart\b(?!s)"
    r"|\blandscape\s+chart\b(?!s)|\bchart\s+and\s+value\s+curve\b|\bdepth[\s-]chart\b(?!s)",
    re.I,
)
BAD_CHART_RE = re.compile(r"\b(?:trade|analyst|published)\s+(?:values?\s+)?charts?\b", re.I)
CHART_TAB_LABEL_RE = re.compile(r"^\s*chart\s*$", re.I)

CHART_TOKEN_RE = re.compile(r"[A-Za-z0-9_$]*chart[A-Za-z0-9_$]*", re.I)
_CHART_RE = re.compile(r"chart", re.I)

# Slide / step counters ("Step 1 of 3", "1 of 3:") are UI, not blend counts.
STEP_CTX_RE = re.compile(r'(slide-title">|aria-atomic="true">(Step )?|Step )$')

# ---------------------------------------------------------------------------
# League platform names (spec section 7 "League platforms"; review fixes 2026-12-14)
# ---------------------------------------------------------------------------

# Substring match so identifiers in hidden literals (espnId, cbsros) and hosts count too.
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
# 2026-12-14 (question 1, option B).  Only a container element carrying one of these attributes, from its
# start tag to its matching end tag; void and self-closing elements, html/head/body, and an element with no
# matching end tag give no span.
PLATFORM_IMPORT_BLOCK_RE = re.compile(r"""\bdata-(?:wv-)?(?:provider|walkthrough)\s*=""", re.I)
VOID_TAGS: frozenset[str] = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                                       "param", "source", "track", "wbr"})
NEVER_BLOCK_TAGS: frozenset[str] = frozenset({"html", "head", "body"})

# The AI prompt block (<script type="text/plain" id="prompt-text">) on any page: platform names pass only in
# these exact import phrases (review 2026-12-14: a line merely containing "league" or "paste" no longer counts).
AI_PROMPT_RE = re.compile(r"""<script\b[^>]*\bid\s*=\s*["']?prompt-text\b[^>]*>(.*?)</script\s*>""", re.I | re.S)
AI_PROMPT_IMPORT_PHRASES: tuple[str, ...] = (
    "Tell me where it lives: ESPN fantasy.espn.com/football/league/rosters?leagueId=YOURID ; "
    "Yahoo football.fantasysports.yahoo.com/f1/YOURID/starters ; Sleeper: just my username.",
    "ask me to paste the available players (ESPN Free Agents page, Yahoo Players page)",
)

# JEG-1907, lead decision 2026-12-14: league-connection and paste-instruction copy outside the import files
# that may name a platform.  Exact relative path plus exact phrase (as shipped); never a pattern.  A platform
# name passes only inside one of these phrases, and never next to a value term.
IMPORT_COPY_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "settings.html": ('IMPORT_NAME={sleeper:"Sleeper",espn:"ESPN",yahoo:"Yahoo"}',),
    "v2/waivers.js": ('{espn:"ESPN",yahoo:"Yahoo",sleeper:"Sleeper"}',),
    "v2/finder.js": (" on the ESPN page", " on the Yahoo page"),
    "waivers.html": ("Paste the whole Free Agents (ESPN) or Players (Yahoo) page",),
    # JEG-1812: the same prompt as plain HTML, for a chatbot that runs no scripts; the same two phrases, nothing else.
    "ai-instructions.html": AI_PROMPT_IMPORT_PHRASES,
}

# JEG-1907, lead decision 2026-12-14: the user's own league data read by the import scripts (season points
# for/against and playoff settings from their Sleeper league), named with the platform as provenance.  Not
# third-party valuations or projections.  Exact path plus the whole string literal; these pass even next to
# a value term.
OWN_LEAGUE_DATA_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "sleeper-import.js": (
        "sleeper:rosters.settings.fpts+fpts_decimal",
        "Sleeper roster has no fpts",
        "derived:sleeper:league.settings.playoff_week_start-1",
    ),
}

# "Next to a value": a platform name within VALUE_PROXIMITY chars (same text run, across tags and table
# cells) of these terms is always a hit, in any file, including the import files, blocks and the prompt.
# A number, a ${...} placeholder (VALUE_TOKEN) or .toFixed( counts as a value.  `.value` is a DOM property.
# Not values (lead decision 2026-12-14, option A): digits inside URL paths or after "=", league and roster
# IDs (6+ digits), and "step N".
VALUE_PROXIMITY = 80
VALUE_PROXIMITY_RE = re.compile(
    r"(\bprojections?\b|\bprojected\b|\bproj\b|rest[\s-]+of[\s-]+season|\bros\b|\badp\b|\becr\b|\bfpts\b"
    r"|\brank(?:ings?|s)?\b|(?<!\.)\bvalues?\b|\bpoints\b|\bpts\b|estimates?|indexed|rescaled|per[- ]source"
    r"|espn-implied|#VALUE#|\.toFixed\(|(?<![\w.#/=])(?<!step )\d{1,5}(?:\.\d+)?(?![\w#/]))",
    re.I,
)

# "Next to" means in the same run of text: the window stops at quotes and code punctuation (tags are blanked
# out first, so it crosses them).  A single quote between letters is an apostrophe ("ESPN's projections").
PHRASE_BREAK_RE = re.compile(r"""[;{}()\[\]="`|?\n]|(?<![A-Za-z])'|'(?![A-Za-z])""")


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
    # The public site itself (JEG-2401, Jeremy 2027-01-01). Change it with the manifest's addresses at the move to its own domain.
    "public.galleryparkholdings.com",
    # Platform import/league hosts (used in entry/import files)
    "api.sleeper.app",
    "fantasy.espn.com",
    "lm-api-reads.fantasy.espn.com",
    "pub.fantasy.espn.com",
    "football.fantasysports.yahoo.com",
    "fantasysports.yahooapis.com",
    "sleeper.com",
})
# https://host, and https:\/\/host as JSON and JS strings escape it.
ABS_URL_RE = re.compile(r"https?:(?://|\\/\\/)([A-Za-z0-9.\-]+)", re.I)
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
_COUNT_NOUNS = r"(?:sources?|charts?|analysts?|experts?|projections?|rankings?|markets?)"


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
    # Source-count phrases ("N of M <noun>" for any counts, review 2026-12-14)
    r"four\s+charts?",
    r"three\s+projections?",
    r"\b[0-4]\s+of\s+[0-4]\b",
    rf"(?:\b\d+|{VALUE_TOKEN})\s+of\s+(?:\d+|{VALUE_TOKEN})\s+{_COUNT_NOUNS}\b",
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
    # Private site domain — the https:// form is caught by url_findings; this catches bare plain-text use
    r"ddf\.galleryparkholdings\.com",
    # Other private methodology terms (from denycheck DENY and answers_privacy BANNED)
    r"player\s+pool",
    r"virtual\s+partner",
    r"illustrative",
    r"\bdemo\b",
    r"\bmock\b",
]
BANNED_RE = re.compile("|".join(f"(?:{p})" for p in BANNED_PATTERNS), re.I)

# "N/M" counts (${a}/4, 3/5) are hits only with sources, charts or analysts within COUNT_WINDOW chars.
COUNT_SLASH_RE = re.compile(rf"(?:\b\d+|{VALUE_TOKEN})\s*/\s*(?:\d+\b|{VALUE_TOKEN})")
COUNT_NOUN_RE = re.compile(r"\b(?:sources?|charts?|analysts?)\b", re.I)
COUNT_WINDOW = 60

# 3+ decimal places — only applied to rendered text and non-data .json (not .js/.css code literals).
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
    """True when an allowed drawing-UI phrase covers text[start:end] and no analyst/trade/published chart
    phrase does."""
    return _covered(text, start, end, VISIBLE_CHART_OK_RE) and not _covered(text, start, end, BAD_CHART_RE)


def banned_findings(name: str, text: str, suffix: str = "") -> list[str]:
    """Findings for BANNED patterns on the decoded file.  In the exempt import scripts only, regex literals are
    code (the paste parsers skip header words such as fanduel or underdogs?), lead decision 2026-12-14."""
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


def banned_view_findings(name: str, raw: str, pieces: list[Piece]) -> list[str]:
    """BANNED patterns and source counts on the visible view: readable pieces joined across tags, decoded,
    soft hyphens and zero-width characters stripped.  A match the decoded file already shows as-is is left
    to banned_findings."""
    view, offsets, _ = _joined_view(raw, pieces, tag_sep="")
    out = []
    for m in BANNED_RE.finditer(view):
        raw_start, raw_end = offsets[m.start()], offsets[m.end() - 1] + 1
        if _html.unescape(raw[raw_start:raw_end]) == m.group(0):
            continue
        if _CHART_RE.search(m.group(0)) and _chart_phrase_ok(view, m.start(), m.end()):
            continue
        if " of " in m.group(0).lower() and STEP_CTX_RE.search(raw[max(0, raw_start - 30): raw_start]):
            continue
        out.append(f"{name}: banned text (visible view) {m.group(0)!r} at {raw_start}")
    for m in COUNT_SLASH_RE.finditer(view):
        window = view[max(0, m.start() - COUNT_WINDOW): m.end() + COUNT_WINDOW]
        if COUNT_NOUN_RE.search(window):
            out.append(f"{name}: source count {m.group(0)!r} at {offsets[m.start()]}")
    return out


def _element_spans(raw: str, attr_re: re.Pattern) -> list[tuple[int, int]]:
    """Spans of real container elements whose start tag carries attr_re: start tag through the matching end
    tag.  Tags inside <script>/<style> bodies and comments are not tags.  Void, self-closing and html/head/body
    elements, and elements with no matching end tag, give no span."""
    tags = []  # (is_end, name, start, end, attrs)
    for m in _HTML_TOKEN_RE.finditer(raw):
        if m.group(1) or m.group(0).startswith(("<!", "<?")):
            continue
        t = _TAG_RE.match(m.group(0))
        if t:
            tags.append((t.group(1) == "/", t.group(2).lower(), m.start(), m.end(), t.group(3)))
    spans = []
    for i, (is_end, tag, start, _, attrs) in enumerate(tags):
        if (is_end or tag in VOID_TAGS or tag in NEVER_BLOCK_TAGS or attrs.rstrip().endswith("/")
                or not attr_re.search(attrs)):
            continue
        depth = 0
        for is_end2, tag2, _, end2, attrs2 in tags[i:]:
            if tag2 != tag or (not is_end2 and attrs2.rstrip().endswith("/")):
                continue
            depth += -1 if is_end2 else 1
            if depth == 0:
                spans.append((start, end2))
                break
    return spans


def platform_findings(name: str, raw: str, suffix: str, is_data_path: bool, pieces: list[Piece]) -> list[str]:
    """Platform names.  Always hits in data/* and ddf-engine-public.js.  Elsewhere only visible text and
    string literals count (code is fine); there a name is a hit next to a value term in any file, and
    otherwise passes only in PLATFORM_IMPORT_FILES, the paste-walkthrough / provider-toggle blocks,
    IMPORT_COPY_ALLOWLIST phrases, the AI prompt's exact import phrases, or as a hidden literal."""
    if is_data_path or name in PLATFORM_ALWAYS_BANNED:
        return [f"{name}: platform name {m.group(0)!r} at {m.start()}" for m in PLATFORM_RE.finditer(raw)]
    import_file = name in PLATFORM_IMPORT_FILES
    is_html = suffix in HTML_LIKE_SUFFIXES
    prompt_spans = [(m.start(1), m.end(1)) for m in AI_PROMPT_RE.finditer(raw)] if is_html else []
    prompt_phrase_spans = _phrase_spans(raw, pieces, AI_PROMPT_IMPORT_PHRASES) if prompt_spans else []
    block_spans = _element_spans(raw, PLATFORM_IMPORT_BLOCK_RE) if is_html else []
    copy_spans = _phrase_spans(raw, pieces, IMPORT_COPY_ALLOWLIST.get(name, ()))
    own_data = OWN_LEAGUE_DATA_ALLOWLIST.get(name, ())
    view, _, view_starts = _joined_view(raw, pieces, tag_sep=" ", blank_tags=True)
    out = []
    for (start, end, kind, text, offsets), view_start in zip(pieces, view_starts):
        if view_start is None:
            continue
        for m in PLATFORM_RE.finditer(text):
            pos = offsets[m.start()]
            vi = view_start + m.start()
            if kind == "string" and text in own_data:
                continue
            if _platform_is_value_adjacent(view, vi, vi + len(m.group(0))):
                out.append(f"{name}: platform name next to value term {m.group(0)!r} at {pos}")
                continue
            if import_file or _in_spans(pos, block_spans) or _in_spans(pos, copy_spans):
                continue
            if kind == "string" and text in HIDDEN_STRING_ALLOWLIST:
                continue
            if _in_spans(pos, prompt_spans) and _in_spans(pos, prompt_phrase_spans):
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


def chart_findings(name: str, raw: str, suffix: str, pieces: list[Piece] | None = None) -> list[str]:
    """Chart words in visible text and string literals (code is fine).  A token passes when its literal is on
    HIDDEN_STRING_ALLOWLIST, the text is exactly the "Chart" tab label, or an allowed phrase covers it."""
    if name in CHART_EXEMPT_FILES or suffix not in CHART_SCAN_SUFFIXES:
        return []
    if pieces is None:
        pieces = text_pieces(raw, suffix)
    out = []
    for start, end, kind, text, offsets in pieces:
        if kind == "regex" or not _CHART_RE.search(text):
            continue
        if (kind == "string" and text in HIDDEN_STRING_ALLOWLIST) or CHART_TAB_LABEL_RE.match(text):
            continue
        for m in CHART_TOKEN_RE.finditer(text):
            occurrences = [m.start() + c.start() for c in _CHART_RE.finditer(m.group(0))]
            if all(_chart_phrase_ok(text, o, o + 5) for o in occurrences):
                continue
            out.append(f"{name}: chart word {m.group(0)!r} in {kind} text at {offsets[m.start()]}")
    return out


# ---------------------------------------------------------------------------
# Directory checker
# ---------------------------------------------------------------------------

# JEG-2161: the public site has to name its own endpoint once, and that address has a banned host and may have a banned
# word in it. Only the manifest's address, only as one whole quoted string, only in the engine file, is read as filler of
# the same length. Any other address on that host, any longer one, or the same one anywhere else, is still a finding.
VALUES_URL_FILE = "ddf-engine-public.js"
MANIFEST = Path(__file__).resolve().parents[1] / "config" / "public_build" / "manifest.json"


def manifest_values_url() -> str | None:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["addresses"].get("values_url")


def _without_values_url(name: str, raw: str, values_url: str | None) -> str:
    if not values_url or name != VALUES_URL_FILE:
        return raw
    return raw.replace(f'"{values_url}"', f'"{"x" * len(values_url)}"', 1)


def _scanned_files(root: Path, values_url: str | None = None):
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        suffix = path.suffix.lower()
        if path.name.startswith(".") or suffix not in SCANNED_SUFFIXES:
            continue
        raw = _without_values_url(_relname(path, root), path.read_text(encoding="utf-8", errors="ignore"), values_url)
        # HTML-decode so &amp;espn; still triggers the whole-text checks; the chart, platform and visible-view
        # checks split the raw file into code / string / visible pieces and decode those themselves.
        yield _relname(path, root), suffix, raw, _html.unescape(raw)


def css_attr_names(root: Path) -> frozenset[str]:
    """data-* attributes the build's CSS (stylesheets, <style> blocks, style="") shows through attr()."""
    names = set()
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in HTML_LIKE_SUFFIXES | {".css"}:
            names.update(n.lower() for n in CSS_ATTR_RE.findall(path.read_text(encoding="utf-8", errors="ignore")))
    return frozenset(names)


def check_dir(root: Path, columns: dict[str, dict[int, float]] | None = None, values_url: str | None = None) -> list[str]:
    """All findings for a public output directory (dist-public or app/public-preview).

    Pass ``columns`` (the build's per-player source columns at 1 dp, keyed by label) to enable
    fingerprint checking via public_data_schema. ``values_url`` is the build's own endpoint address (_without_values_url).
    """
    import public_data_schema as pds  # resolved via _PIPELINES_DIR in sys.path

    root = Path(root)
    css_attrs = css_attr_names(root)
    findings: list[str] = []

    for name, suffix, raw, text in _scanned_files(root, values_url):
        is_data_path = name.startswith("data/")
        pieces = text_pieces(raw, suffix, css_attrs)

        findings += fence_findings(name, text)
        findings += island_findings(name, text)
        findings += private_fetch_findings(name, text)
        findings += engine_findings(name, text)
        findings += banned_findings(name, text, suffix)
        findings += banned_view_findings(name, raw, pieces)
        findings += platform_findings(name, raw, suffix, is_data_path, pieces)

        # 3dp check: rendered text and non-data JSON (data/ is handled by pds below)
        if suffix in DECIMAL_SUFFIXES or (suffix == ".json" and not is_data_path):
            findings += decimal_findings(name, text)

        findings += url_findings(name, text)
        findings += chart_findings(name, raw, suffix, pieces)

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


def check_denylist_only(root: Path, values_url: str | None = None) -> list[str]:
    """The original public_preview_denycheck.py text rules plus the JEG-1907 chart rule, for app/public-preview/.

    Does NOT apply the other public_privacy rules (platform names, URLs, 3dp, fences, schema).
    Used by the thin wrapper so test_public_preview.py keeps passing until PR-F.
    """
    root = Path(root)
    css_attrs = css_attr_names(root)
    findings: list[str] = []
    for name, suffix, raw, text in _scanned_files(root, values_url):
        if suffix == ".md":
            continue
        for m in _LEGACY_DENY_RE.finditer(text):
            if _CHART_RE.search(m.group(0)) and _chart_phrase_ok(text, m.start(), m.end()):
                continue
            if " of " in m.group(0).lower() and STEP_CTX_RE.search(text[max(0, m.start() - 30): m.start()]):
                continue
            findings.append(f"{name}: banned text {m.group(0)!r} at {m.start()}")
        findings += chart_findings(name, raw, suffix, text_pieces(raw, suffix, css_attrs))
    return findings


# ---------------------------------------------------------------------------
# Launch check (JEG-2163): run by hand before a public deploy, never on a PR build
# ---------------------------------------------------------------------------

# A plain https address with a dotted host and no trailing slash: pages append "/connect.html" to site_url.
LAUNCH_ADDRESS = re.compile(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[A-Za-z0-9._~-]+)*")
# Where the build writes each address, so one that is stale, cut short or in the wrong field is not taken for it.
LAUNCH_PLACES = {
    "site_url": ("ai-instructions.html", "{}/connect.html"),
    "tool_url": ("ai-instructions.html", "{}"),
    "skill_url": ("ai-instructions.html", "{}"),
    "values_url": (VALUES_URL_FILE, '"{}"'),
}
PRIVATE_HOST = re.compile(r"https://ddf\.galleryparkholdings\.com(?![\w.-])")
ANY_PLACEHOLDER = re.compile(r"\[public [^\]\n]{1,60} address\]", re.I)
ROBOTS_NOINDEX = 'name="robots" content="noindex'


def _plain_forms(raw: str) -> str:
    """The text as written, plus with entities, JSON escapes and tags undone, so none of them hides a placeholder."""
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), _html.unescape(raw))
    return "\n".join(" ".join(t.split()) for t in (raw, text, re.sub(r"<[^>]+>", "", text)))


def launch_findings(root: Path, manifest_path: Path | None = None) -> list[str]:
    """What must be true before `root` goes public. Every address in the manifest is real and stands where the build
    writes it, so a build made before it was set or changed fails; no placeholder is left; and the noindex switch
    matches the manifest."""
    m = json.loads((manifest_path or MANIFEST).read_text(encoding="utf-8"))
    files = {_relname(p, root): p.read_text(encoding="utf-8", errors="ignore")
             for p in sorted(root.rglob("*")) if p.is_file()}
    findings: list[str] = []
    for key, (place, form) in LAUNCH_PLACES.items():
        url = m["addresses"].get(key)
        if not url:
            findings.append(f"launch: addresses.{key} is unset")
        elif not LAUNCH_ADDRESS.fullmatch(str(url)):
            findings.append(f"launch: addresses.{key} is not a plain https address without a trailing slash: {url!r}")
        elif PRIVATE_HOST.match(url):
            findings.append(f"launch: addresses.{key} is the private site: {url}")
        elif not re.search(re.escape(form.format(url)) + r"(?![\w./-])", files.get(place, "")):
            findings.append(f"launch: addresses.{key} ({url}) is not in {place}; build again")
    worded = {" ".join(v.split()) for v in m["placeholders"].values() if v.strip()}
    for name, raw in files.items():
        plain = _plain_forms(raw)
        for text in sorted({v for v in worded if v in plain} | set(ANY_PLACEHOLDER.findall(plain))):
            findings.append(f"{name}: placeholder {text!r} is left")
        if name == "404.html" and not m["noindex"]:
            continue   # its source asks not to be indexed whatever the switch says
        if name.endswith(".html") and (ROBOTS_NOINDEX in raw) != bool(m["noindex"]):
            findings.append(f"{name}: noindex does not match the manifest ({m['noindex']})")
    if ("X-Robots-Tag: noindex" in files.get("_headers", "")) != bool(m["noindex"]):
        findings.append(f"_headers: noindex does not match the manifest ({m['noindex']})")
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
    parser.add_argument("--values-url", help="The public endpoint's address the engine file may name "
                        "(default: addresses.values_url in config/public_build/manifest.json).")
    parser.add_argument("--launch", action="store_true",
                        help="Before a public deploy: also fail on an address that is unset, not real or not in the "
                             "built files, on a placeholder left, and on noindex not matching the manifest.")
    args = parser.parse_args(argv)

    root = Path(args.dir)
    if not root.is_dir():
        print(f"error: did not run: not a directory: {root}", file=sys.stderr)
        return 2
    try:
        values_url = args.values_url or manifest_values_url()
        findings = check_denylist_only(root, values_url) if legacy else check_dir(root, values_url=values_url)
        if args.launch:
            findings += launch_findings(root)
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
