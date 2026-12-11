"""JEG-1907 (part 1): public build denylist checker.

Generalises answers_privacy.py and tools/public_preview_denycheck.py into one checker that covers every
section 7 rule of docs/public-build-spec.md.  tools/public_preview_denycheck.py becomes a thin wrapper;
tests/test_public_preview.py keeps working.

Rules checked per file:
1.  BANNED text (source/publisher names, domains, source-type phrases, source-count phrases).
2.  3+ decimal numbers in .html and non-data .json files only (not JS/CSS code literals); Q8 exempts ddf/prior.
3.  Extra JSON keys / row shapes: wraps public_data_schema.check_data_dir() for data/.
4.  Fingerprinted columns (delegated to public_data_schema.fingerprint_findings).
5.  Private URLs (absolute URL to any host not on the allowlist).
6.  The players-data island (<script id="players-data"> or id='players-data').
7.  Private data file fetches (assets/comparison-sources-data.json and other assets/ / modules/ files).
8.  Unbalanced <private>/<public> fences.

Exceptions (all in one place here, not scattered through the code):
- Drawing-code files (tradechart.js/css, values-chart.js): "chart" anywhere is allowed.
- The "Chart" tab label in HTML/JS: matched by CHART_TAB_RE.
- Slide counters ("1 of 3", "Step 2 of 4"): matched by STEP_CTX_RE.
- League platform names (espn, yahoo, sleeper): allowed in league-import UI context (PLATFORM_FILES),
  and anywhere not "next to a value" (not near VALUE_PROXIMITY_RE terms). Always banned in data/* and
  ddf-engine-public.js regardless. Judgment call 2026-12-11: spec lists entry/import files; coordinator
  confirmed the rule is context-based for all UI files.

Judgment calls (2026-12-11):
- `reindex` removed from BANNED for the public build: it is an internal JS function name in build-trade.js
  and not a source-methodology leak per section 7. It was in answers_privacy.py BANNED for a different reason.
- 3dp decimal rule applies only to .html files and non-data .json files; not to .js/.css code literals.
  Coordinator confirmed: "Apply the rule to shipped data (JSON and data files) and rendered text."
- `abc.goatcounter.com` added to ALLOWED_HOSTS: the live site ships analytics.js with that host.

CLI: python3 -m pipelines.public_privacy <dir>
     python3 pipelines/public_privacy.py <dir>
Exits non-zero when there are findings; prints one line per finding, then "TOTAL N".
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

# ---------------------------------------------------------------------------
# Allowed exceptions (all in one place, spec section 7 ¶"allowed exceptions")
# ---------------------------------------------------------------------------

# Files whose "chart" hits are all drawing code and need not be reported as denylisted.
CHART_EXEMPT_FILES: frozenset[str] = frozenset({"tradechart.js", "tradechart.css", "values-chart.js"})

# Regex: "chart" hits whose context indicates UI / drawing (not "Chart A/B/C/D" blend labels).
CHART_DRAW_RE = re.compile(
    r"(tradechart|values-chart|vchart|vfs-chart|chart-[a-z]|panel-chart|tab-chart|vaw-chart"
    r"|\bchart:|\|chart\||landscape chart|verdict, chart|value chart|values chart"
    r"|on the chart|depth chart|>chart<|'chart'|\"chart\"|#chart"
    r"|chart and value curve|the chart\b)",
    re.I,
)

# "Chart" as a tab label in the UI (<tab value="Chart"> etc.) — allowed.
CHART_TAB_RE = re.compile(r'(tab|data-tab|aria-label|value)\s*=\s*["\']?Chart["\']?\b', re.I)

# Slide / step counters ("Step 1 of 3", "1 of 3:") are UI, not blend counts.
STEP_CTX_RE = re.compile(r'(slide-title">|aria-atomic="true">(Step )?|Step )$')

# League platform names (espn / yahoo / sleeper) have context-based rules (see module docstring).
#
# PLATFORM_FILES: files where platform names are always allowed (league import and connect UI).
# This covers the spec's listed entry/import files plus broader UI pages confirmed by coordinator.
PLATFORM_FILES: frozenset[str] = frozenset({
    # Spec-listed entry and import files
    "connect.html", "setup.html", "connect-entry.js", "setup-entry.js",
    "league-paste.js", "rosterparse.js", "v2/roster-paste.js",
    "espn-import.js", "sleeper-import.js", "sleeper-players.json",
    # Additional league-import UI files (coordinator 2026-12-11)
    "ai.html", "analytics.js", "build.html", "ddf-opportunity.js", "find.html",
    "index.html", "settings.html", "teams-entry.js", "values.html", "waivers.html",
    "teams.html",
})

# PLATFORM_ALWAYS_BANNED: files where platform names are banned regardless of context.
PLATFORM_ALWAYS_BANNED: frozenset[str] = frozenset({"ddf-engine-public.js"})
# (data/* is also always banned; handled by is_data_path check in url_findings / platform check.)

# "Next to a value": platform names within VALUE_PROXIMITY chars of these terms are banned
# even in files NOT in PLATFORM_ALWAYS_BANNED.
VALUE_PROXIMITY = 80
VALUE_PROXIMITY_RE = re.compile(
    r"(\bprojections?\b|projections?\s+value|rest[\s-]+of[\s-]+season|\bros\b"
    r"|\brank(?:ings?|s)?\b|\bvalues?\b|\bpoints\b|\bpts\b|estimates?|indexed|rescaled|per[- ]source|espn-implied)",
    re.I,
)
PLATFORM_RE = re.compile(r"\b(espn|yahoo|sleeper)\b", re.I)


def _platform_is_value_adjacent(text: str, m_start: int, m_end: int) -> bool:
    """True when a platform-name match sits within VALUE_PROXIMITY chars of a value-source term."""
    window = text[max(0, m_start - VALUE_PROXIMITY): m_end + VALUE_PROXIMITY]
    return bool(VALUE_PROXIMITY_RE.search(window))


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
ABS_URL_RE = re.compile(r'https?://([A-Za-z0-9.\-]+)', re.I)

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
# BANNED list — union of denycheck DENY and answers_privacy BANNED, plus
# additional section 7 phrases.
#
# Judgment call 2026-12-11: `reindex` removed (see module docstring).
# ---------------------------------------------------------------------------

BANNED_PATTERNS = [
    # Source and publisher names
    r"cbs", r"usa\s*today", r"usatoday", r"\busat\b",
    r"fantasy\s*pros", r"fantasypros",
    r"fantasy\s*calc", r"fantasycalc",
    r"razzball",
    r"dynasty\s*process",
    r"keep\s*trade\s*cut", r"\bktc\b",
    r"mike\s+clay", r"dave\s+richard",
    # Source-type / methodology phrases
    r"\banalyst\b",
    r"analyst\s+charts?",
    r"live\s+market",
    r"trade\s+charts?",
    r"published\s+charts?",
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

# 3+ decimal places — only applied to .html and non-data .json (not .js/.css code literals).
# Judgment call 2026-12-11: coordinator confirmed "shipped data and rendered text, not JS code literals."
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


def banned_findings(name: str, text: str, is_platform_file: bool, is_data_path: bool) -> list[str]:
    """Findings for BANNED patterns."""
    out = []
    for m in BANNED_RE.finditer(text):
        # Skip "chart" hits that are drawing-code context.
        if re.search(r"chart", m.group(0), re.I) and CHART_DRAW_RE.search(
            text[max(0, m.start() - 40): m.end() + 40]
        ):
            continue
        # Skip slide counters before "X of Y".
        if " of " in m.group(0).lower() and STEP_CTX_RE.search(text[max(0, m.start() - 30): m.start()]):
            continue
        # Skip "Chart" tab label.
        if re.search(r"^chart$", m.group(0), re.I) and CHART_TAB_RE.search(
            text[max(0, m.start() - 60): m.end() + 10]
        ):
            continue
        out.append(f"{name}: banned text {m.group(0)!r} at {m.start()}")

    # Platform names: always banned in data/* and ddf-engine-public.js; allowed in PLATFORM_FILES;
    # banned elsewhere when adjacent to value-source terms.
    if name in PLATFORM_ALWAYS_BANNED or is_data_path:
        for m in PLATFORM_RE.finditer(text):
            out.append(f"{name}: platform name {m.group(0)!r} at {m.start()}")
    elif not is_platform_file:
        for m in PLATFORM_RE.finditer(text):
            if _platform_is_value_adjacent(text, m.start(), m.end()):
                out.append(f"{name}: platform name next to value term {m.group(0)!r} at {m.start()}")
    return out


def decimal_findings(name: str, text: str) -> list[str]:
    """3+ decimal place numbers in .html / non-data .json only."""
    return [
        f"{name}: 3+ decimal number {m.group(0)!r} at {m.start()}"
        for m in LONG_DECIMAL_RE.finditer(text)
    ]


def url_findings(name: str, text: str) -> list[str]:
    out = []
    for m in ABS_URL_RE.finditer(text):
        host = m.group(1).lower().rstrip(".")
        if host not in ALLOWED_HOSTS:
            out.append(f"{name}: private URL host {host!r} at {m.start()}")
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


def chart_findings(name: str, text: str, is_exempt: bool) -> list[str]:
    """Non-drawing 'chart' hits (blend label sense)."""
    if is_exempt:
        return []
    out = []
    for m in re.finditer(r"\bchart\b", text, re.I):
        ctx = text[max(0, m.start() - 40): m.end() + 40]
        if not CHART_DRAW_RE.search(ctx) and not CHART_TAB_RE.search(ctx):
            out.append(f"{name}: non-drawing chart mention at {m.start()}")
    return out


# ---------------------------------------------------------------------------
# Directory checker
# ---------------------------------------------------------------------------

def check_dir(root: Path, columns: dict[str, dict[int, float]] | None = None) -> list[str]:
    """All findings for a public output directory (dist-public or app/public-preview).

    Pass ``columns`` (the build's per-player source columns at 1 dp, keyed by label) to enable
    fingerprint checking via public_data_schema.
    """
    import public_data_schema as pds  # resolved via _PIPELINES_DIR in sys.path

    root = Path(root)
    findings: list[str] = []

    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        suffix = path.suffix.lower()
        if suffix not in {".html", ".js", ".css", ".json", ".md"}:
            continue

        name = _relname(path, root)
        raw = path.read_text(encoding="utf-8", errors="ignore")
        # HTML-decode so &amp;espn; still triggers.
        text = _html.unescape(raw)

        # Is this file inside the data/ subdirectory?
        is_data_path = name.startswith("data/")
        is_platform = path.name in PLATFORM_FILES or any(name.endswith(f) for f in PLATFORM_FILES)
        is_chart_exempt = path.name in CHART_EXEMPT_FILES

        findings += fence_findings(name, text)
        findings += island_findings(name, text)
        findings += private_fetch_findings(name, text)
        findings += engine_findings(name, text)
        findings += banned_findings(name, text, is_platform, is_data_path)

        # 3dp check: .html always; .json only outside data/ (data/ handled by pds below)
        if suffix == ".html" or (suffix == ".json" and not is_data_path):
            findings += decimal_findings(name, text)

        findings += url_findings(name, text)

        # chart blend-label check only for HTML/JS/CSS
        if suffix in {".html", ".js", ".css"}:
            findings += chart_findings(name, text, is_chart_exempt)

    # Schema + precision + fingerprint for data/
    data_dir = root / "data"
    if data_dir.is_dir():
        findings += pds.check_data_dir(data_dir, columns=columns)

    return findings


# ---------------------------------------------------------------------------
# Legacy compatibility — the original denycheck behavior (JEG-1730)
# ---------------------------------------------------------------------------

# Original DENY list from tools/public_preview_denycheck.py before JEG-1907; kept here verbatim
# so the wrapper's output is byte-compatible with the old script.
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
    """Reproduce the original public_preview_denycheck.py behavior for app/public-preview/.

    Runs only the original DENY text check and non-drawing "chart" check on .html/.js/.css/.json files.
    Does NOT apply the extended public_privacy rules (platform names, URLs, 3dp, fences, schema).
    Used by the thin wrapper so test_public_preview.py keeps passing until PR-F.
    """
    root = Path(root)
    findings: list[str] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if path.suffix.lower() not in {".html", ".js", ".css", ".json"}:
            continue
        name = _relname(path, root)
        text = _html.unescape(path.read_text(encoding="utf-8", errors="ignore"))
        is_chart_exempt = path.name in CHART_EXEMPT_FILES
        # Legacy DENY text only
        for m in _LEGACY_DENY_RE.finditer(text):
            if re.search(r"chart", m.group(0), re.I) and CHART_DRAW_RE.search(
                text[max(0, m.start() - 40): m.end() + 40]
            ):
                continue
            if " of " in m.group(0).lower() and STEP_CTX_RE.search(text[max(0, m.start() - 30): m.start()]):
                continue
            if re.search(r"^chart$", m.group(0), re.I) and CHART_TAB_RE.search(
                text[max(0, m.start() - 60): m.end() + 10]
            ):
                continue
            findings.append(f"{name}: banned text {m.group(0)!r} at {m.start()}")
        # Non-drawing "chart" hits
        if not is_chart_exempt:
            for m in re.finditer(r"\bchart\b", text, re.I):
                ctx = text[max(0, m.start() - 40): m.end() + 40]
                if not CHART_DRAW_RE.search(ctx) and not CHART_TAB_RE.search(ctx):
                    findings.append(f"{name}: non-drawing chart mention at {m.start()}")
    return findings


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _count_line(findings: list[str]) -> str:
    return f"TOTAL {len(findings)}"


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Public build denylist checker (spec docs/public-build-spec.md section 7).",
    )
    parser.add_argument("dir", help="Path to the public output directory to scan.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show per-file summaries even when clean.")
    args = parser.parse_args(argv)

    root = Path(args.dir)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    findings = check_dir(root)
    for f in findings:
        print(f)
    print(_count_line(findings))
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
