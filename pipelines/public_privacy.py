"""JEG-1907 (part 1): public build denylist checker.

Generalises answers_privacy.py and tools/public_preview_denycheck.py into one checker that covers every
section 7 rule of docs/public-build-spec.md.  tools/public_preview_denycheck.py becomes a thin wrapper;
tests/test_public_preview.py keeps working.

Rules checked per file (.html .js .mjs .css .json .md .txt .svg):
1.  BANNED text: every source and publisher the repo pulls (its pull_/save_ scripts, source registries and
    hosts; tests/test_public_privacy.py fails when one is missing), the old denycheck DENY list, the answers
    BANNED list, source-type phrases and source-count phrases.
2.  "chart" words: every token containing "chart" is a hit unless it is drawing code (CHART_DRAW_RE covers
    that exact occurrence), the "Chart" tab label, or a JS identifier on CHART_IDENTIFIER_ALLOWLIST.
3.  League platform names (ESPN, Sleeper, Yahoo, CBS, NFL.com, Fleaflicker, MFL): see PLATFORM_* below.
4.  3+ decimal numbers in .html, .txt and non-data .json files (not JS/CSS code literals); Q8 exempts ddf/prior.
5.  Extra JSON keys / row shapes and fingerprinted columns: wraps public_data_schema.check_data_dir() for data/.
6.  Private URLs: absolute (https://host) and protocol-relative (//host) URLs to any host not on the allowlist.
7.  The players-data island, private data file fetches, engine markers, unbalanced <private>/<public> fences.

Exceptions (all in one place here, not scattered through the code):
- Drawing-code files (CHART_EXEMPT_FILES, exact relative paths): "chart" anywhere is allowed.
- Slide counters ("1 of 3", "Step 2 of 4"): matched by STEP_CTX_RE.
- www.w3.org: allowed only as an xmlns attribute value (SVG/XML namespace).

Judgment calls (2026-12-11):
- `reindex` removed from BANNED for the public build: it is an internal JS function name in build-trade.js
  and not a source-methodology leak per section 7. It was in answers_privacy.py BANNED for a different reason.
- 3dp decimal rule applies only to rendered text and shipped data; not to .js/.css code literals.
- `abc.goatcounter.com` added to ALLOWED_HOSTS: the live site ships analytics.js with that host.

Review fixes (2026-12-14, JEG-1907 review):
- "chart" matching is back to the old substring sense; lead decision option A: visible chart words are hits,
  JS identifiers pass only from the dated allowlist.
- BANNED now carries the repo's own source names (DraftSharks, Footballguys, numberFire, ...) and
  "published values".
- Platform names pass only in the exact import/entry files and the AI prompt's import lines, and never next
  to a value term.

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
# "chart" words (lead decision 2026-12-14, option A)
# ---------------------------------------------------------------------------

# Files that are drawing code end to end (exact paths relative to the scanned root).
CHART_EXEMPT_FILES: frozenset[str] = frozenset({"tradechart.js", "tradechart.css", "values-chart.js"})

# Drawing / UI phrases.  A chart occurrence passes only when one of these matches covers that occurrence
# itself (not merely somewhere within 40 characters, which let "5 of 6 charts" next to "the chart" pass).
CHART_DRAW_RE = re.compile(
    r"(tradechart|values-chart|vchart|vfs-chart|chart-[a-z]|panel-chart|tab-chart|vaw-chart"
    r"|\bchart:|\|chart\||landscape chart|verdict, chart|value chart|values chart"
    r"|on the chart|depth chart|>chart<|'chart'|\"chart\"|#chart"
    r"|chart and value curve|the chart\b)",
    re.I,
)

# "Chart" as a tab label in the UI (<tab value="Chart"> etc.) — allowed.
CHART_TAB_RE = re.compile(r'(tab|data-tab|aria-label|value)\s*=\s*["\']?Chart["\']?\b', re.I)

# JEG-1907, lead decision 2026-12-14 (option A): JS identifiers containing "chart" that ship in the public
# build.  Built from `grep -oE '[A-Za-z_]*[Cc]hart[A-Za-z_]*' -r dist-public` on the jeg-1908-public-pages
# worktree (2026-12-14).  Exact names only, and only inside JS (.js/.mjs files and HTML <script> blocks).
# Never add a plain word (chart, charts, Chart): visible text must not say chart.  Left off on purpose:
# `ddf_value_charts` (a data key that names the chart blend, the same family as chart_values) and the
# drawing names (vchart, tradechart), which CHART_DRAW_RE already covers.
CHART_IDENTIFIER_ALLOWLIST: frozenset[str] = frozenset({
    "CHARTS_ANCHOR", "CHARTS_KEY", "CHART_KEYS", "CHART_NAMES",
    "MIN_CHARTS", "MIN_CHARTS_FOR_HIGH", "MIN_CHARTS_KEY", "MIN_DEAL_CHARTS", "NATURAL_MIN_CHARTS",
    "SEARCH_MIN_CHARTS",
    "chartAgree", "chartCount", "chartKeys", "chartRows", "chartSet", "chartTotal", "chartUser", "chartsOnly",
    "completeCharts", "minCharts", "pricedCharts", "renderChartPick", "renderCharts", "renderWaiverCharts",
    "restoreMinCharts", "saveMinCharts", "scrollToChartsIfLinked", "scrolledToCharts", "unjudgedCharts",
    "userChart", "withChartAverage",
})

CHART_TOKEN_RE = re.compile(r"[A-Za-z0-9_$]*chart[A-Za-z0-9_$]*", re.I)
_CHART_RE = re.compile(r"chart", re.I)

# HTML <script> blocks that hold JS (not type="text/plain" prompts or JSON islands).
SCRIPT_BLOCK_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
SCRIPT_TYPE_RE = re.compile(r"""\btype\s*=\s*["']?([^"'\s>]+)""", re.I)
JS_SCRIPT_TYPES = frozenset({"text/javascript", "application/javascript", "module"})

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


def _script_spans(text: str, suffix: str) -> list[tuple[int, int]]:
    """Spans of JS code: the whole file for .js/.mjs, the JS <script> blocks for .html, none otherwise."""
    if suffix in SCRIPT_SUFFIXES:
        return [(0, len(text))]
    if suffix != ".html":
        return []
    spans = []
    for m in SCRIPT_BLOCK_RE.finditer(text):
        declared = SCRIPT_TYPE_RE.search(m.group(1))
        if declared and declared.group(1).lower() not in JS_SCRIPT_TYPES:
            continue
        spans.append((m.start(2), m.end(2)))
    return spans


def _chart_is_drawing(text: str, start: int, end: int) -> bool:
    return _covered(text, start, end, CHART_DRAW_RE) or _covered(text, start, end, CHART_TAB_RE)


def banned_findings(name: str, text: str) -> list[str]:
    """Findings for BANNED patterns."""
    out = []
    for m in BANNED_RE.finditer(text):
        # Skip a chart phrase that is itself part of drawing code.
        if _CHART_RE.search(m.group(0)) and _chart_is_drawing(text, m.start(), m.end()):
            continue
        # Skip slide counters before "X of Y".
        if " of " in m.group(0).lower() and STEP_CTX_RE.search(text[max(0, m.start() - 30): m.start()]):
            continue
        out.append(f"{name}: banned text {m.group(0)!r} at {m.start()}")
    return out


def platform_findings(name: str, text: str, suffix: str, is_data_path: bool) -> list[str]:
    """Platform names: allowed only in PLATFORM_IMPORT_FILES and the AI prompt's import lines; never next to
    a value term; always banned in data/*."""
    import_file = name in PLATFORM_IMPORT_FILES and not is_data_path
    prompt_spans = [(m.start(1), m.end(1)) for m in AI_PROMPT_RE.finditer(text)] if suffix == ".html" else []
    out = []
    for m in PLATFORM_RE.finditer(text):
        if _platform_is_value_adjacent(text, m.start(), m.end()):
            out.append(f"{name}: platform name next to value term {m.group(0)!r} at {m.start()}")
            continue
        if import_file:
            continue
        if _in_spans(m.start(), prompt_spans):
            line_start, line_end = _line_bounds(text, m.start(), m.end())
            if IMPORT_CONTEXT_RE.search(text, line_start, line_end):
                continue
        out.append(f"{name}: platform name outside league import {m.group(0)!r} at {m.start()}")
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


def chart_findings(name: str, text: str, suffix: str) -> list[str]:
    """Every token containing "chart" (old substring sense) unless drawing code, the tab label, or an
    allowlisted JS identifier inside JS.  One finding per token."""
    if name in CHART_EXEMPT_FILES or suffix not in CHART_SCAN_SUFFIXES:
        return []
    script_spans = _script_spans(text, suffix)
    out = []
    for m in CHART_TOKEN_RE.finditer(text):
        token = m.group(0)
        if token in CHART_IDENTIFIER_ALLOWLIST and _in_spans(m.start(), script_spans):
            continue
        occurrences = [m.start() + c.start() for c in _CHART_RE.finditer(token)]
        if all(_chart_is_drawing(text, o, o + 5) for o in occurrences):
            continue
        out.append(f"{name}: non-drawing chart word {token!r} at {m.start()}")
    return out


# ---------------------------------------------------------------------------
# Directory checker
# ---------------------------------------------------------------------------

def _scanned_files(root: Path):
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        suffix = path.suffix.lower()
        if suffix in SCANNED_SUFFIXES:
            # HTML-decode so &amp;espn; still triggers.
            text = _html.unescape(path.read_text(encoding="utf-8", errors="ignore"))
            yield _relname(path, root), suffix, text


def check_dir(root: Path, columns: dict[str, dict[int, float]] | None = None) -> list[str]:
    """All findings for a public output directory (dist-public or app/public-preview).

    Pass ``columns`` (the build's per-player source columns at 1 dp, keyed by label) to enable
    fingerprint checking via public_data_schema.
    """
    import public_data_schema as pds  # resolved via _PIPELINES_DIR in sys.path

    root = Path(root)
    findings: list[str] = []

    for name, suffix, text in _scanned_files(root):
        is_data_path = name.startswith("data/")

        findings += fence_findings(name, text)
        findings += island_findings(name, text)
        findings += private_fetch_findings(name, text)
        findings += engine_findings(name, text)
        findings += banned_findings(name, text)
        findings += platform_findings(name, text, suffix, is_data_path)

        # 3dp check: rendered text and non-data JSON (data/ is handled by pds below)
        if suffix in {".html", ".txt"} or (suffix == ".json" and not is_data_path):
            findings += decimal_findings(name, text)

        findings += url_findings(name, text)
        findings += chart_findings(name, text, suffix)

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
    for name, suffix, text in _scanned_files(root):
        if suffix == ".md":
            continue
        for m in _LEGACY_DENY_RE.finditer(text):
            if _CHART_RE.search(m.group(0)) and _chart_is_drawing(text, m.start(), m.end()):
                continue
            if " of " in m.group(0).lower() and STEP_CTX_RE.search(text[max(0, m.start() - 30): m.start()]):
                continue
            findings.append(f"{name}: banned text {m.group(0)!r} at {m.start()}")
        findings += chart_findings(name, text, suffix)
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
