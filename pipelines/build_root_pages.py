"""Publish swapped redesign pages at the site root (JEG-1534 plan step 1+, JEG-1535 first).

The redesign lives in app/next/ (served as the private /next/ preview by build_next_preview.py). A page moves to the
live root in its swap step by being listed in ROOT_PAGES. Per listed page the build:

- writes dist/<page> from app/next/<page> (no noindex of its own; sync's last step adds the site-wide one, JEG-1567);
- for a page whose source carries <!-- ddf-engine --> (values.html and learn.html must), injects the live value engine exactly as the v2 front door carries it: the build-only engine page's
  body (hidden, inert) and its scripts and data islands (build_v2_page.ENGINE_SCRIPT_MARKER to </body>), at the page's
  <!-- ddf-engine --> marker, before the page's own deferred scripts. No second copy of the value math: the page reads
  the engine's rows through app/next/ddf-engine.js;
- rewrites links to redesign pages that are not live yet (not in ROOT_PAGES) to the live hash routes that do their job
  today (LIVE_ROUTES), in the page and in the shared scripts copied beside it, so no public page links into /next/
  or to a page that does not exist at the root;
- copies the shared files the pages load (ROOT_FILES) to dist/, stamped with ?v=<build tag> like the preview;
- replaces dist/next/<page> with a redirect to the root copy, so the preview has one source of truth for a swapped page.

Re-running with the same tag gives the same output. Adding a page later (Learn, Build a Trade, ...) is one entry in
ROOT_PAGES (and the <!-- ddf-engine --> marker when it needs numbers) plus the files it loads in ROOT_FILES.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "app" / "next"
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT / "pipelines"))
from build_next_preview import DATA_VERSION, LOCAL_ASSET, data_version_script  # noqa: E402
from lib import final_week  # noqa: E402
from build_v2_page import ENGINE_PAGE, ENGINE_SCRIPT_MARKER, FETCH_SHARE_SHIM  # noqa: E402

ROOT_PAGES = ("values.html", "learn.html", "build.html",
              # JEG-1539 (step 5): the workspace pages and the new front door. index.html replaces the v2 shell at
              # the root; build_v2_page writes the v2 shell build-only (build/v2/index.html) for the render harnesses.
              "index.html", "team.html", "explore.html", "partners.html", "find.html", "waivers.html",
              "settings.html", "ai.html", "compare.html",
              # JEG-1538: the entry pages; connect.html reads pasted rosters against the engine's player rows.
              "connect.html", "setup.html",
              # JEG-1740: Edit teams, change rosters by hand after setup (and paste again).
              "teams.html",
              # Source freshness: reads modules/comparison-chain-status.json, no engine.
              "freshness.html")
# A page gets the engine when its source carries the <!-- ddf-engine --> marker; ENGINE_PAGES must carry it.
ENGINE_PAGES = frozenset({"values.html", "learn.html", "build.html", "connect.html"})
# JEG-1762: an engine page that starts its engine on demand (learn.html keeps it in <template id="learn-engine"> for the
# How we get our numbers tab) carries its engine data preloads beside the engine, not in the head: inert in the template,
# so the first view downloads none of the engine's data, and fetched in parallel the moment the engine starts.
LAZY_ENGINE_PAGES = frozenset({"learn.html"})
# Files the root pages load from beside them (copied from app/next/). v2/*.js are already published by build_v2_page.
ROOT_FILES = ("site.js", "styles.css", "players-table-1.json", "ddf-engine.js",
              "values-chart.js", "values-buysell.js", "values-overrides.js", "values-search.js",
              # Learn (JEG-1536): the posts, the markdown renderer and the numbers tabs.
              "learn/render.js", "learn/posts.json", "learn/posts",
              "learn/numbers/learn-engine.js", "learn/numbers/numbers.js",
              # Workspace pages (JEG-1539).
              "actionbar.js", "actionbar.css", "caveats.js", "legacy-routes.js",
              # Lane "team" (JEG-1539): the shared league adapter (DDF.league) for team/explore/partners/settings/find/waivers.
              "ddf-league.js",
              # Lane "find" (JEG-1539): the recommendation and waiver searches, and the two pages' scripts.
              "find-engine.js", "find-page.js", "waivers-page.js",
              # JEG-1558: opportunity size and the roster-improvement percent (team page, Why panel, trade messages).
              "ddf-opportunity.js",
              # JEG-1561 (lane partners-ranking): the shared "Why" panel for a trade (DDFWhy).
              "ddf-why.js",
              # Build a Trade lineup card (2026-11-22): the shared before / after lineup renderer (DDFLineup).
              "ddf-lineup.js",
              # Injury flag on trade players (Jeremy, 2026-11-22: a flag, not a stopper): chip, card line, Why line.
              "injury-flag.js",
              # waivers.html how-to slides (the provider walkthrough).
              # Build a Trade (JEG-1537): the page script, the trade chart component.
              "build-offer.js", "build-trade.js", "tradechart.js", "tradechart.css",
              "assets/howto/slides",
              # Entry pages (JEG-1538): paste reader, page scripts, league ID screenshots (actionbar.* listed above).
              "rosterparse.js", "league-paste.js", "connect-entry.js", "setup-entry.js", "teams-entry.js",
              "img/league-id",
              # Sleeper import (JEG-1570): reads a public league from Sleeper's API in the browser.
              "sleeper-import.js",
              # ESPN public leagues (league entry, 2026-11-24): read from ESPN's league data service in the browser.
              "espn-import.js",
              # JEG-1548: the visit counter wrapper site.js loads (sends nothing until its site code is set).
              "analytics.js",
              # JEG-1802: old Check a trade and Trade detail addresses. The stubs forward ?query and #hash to build.html;
              # copied as files (not ROOT_PAGES), so internal links keep pointing straight at build.html.
              "check.html", "trade.html",
              # Source freshness page script.
              "freshness-page.js")
# JEG-1570: Sleeper player id -> [name, pos, team], from the pipeline's Sleeper identity table, written beside the pages.
SLEEPER_IDENTITY = ROOT / "data" / "inputs" / "sleeper_identity_base.json"
SLEEPER_PLAYERS = "sleeper-players.json"


def sleeper_players(identity: Path = SLEEPER_IDENTITY) -> dict:
    import json
    data = json.loads(identity.read_text(encoding="utf-8"))
    players = {str(k): [v.get("name") or "", v.get("pos") or "", v.get("team") or ""]
               for k, v in sorted(data.get("by_sleeper_id", {}).items(), key=lambda kv: kv[0]) if v.get("name")}
    return {"v": 1, "pulled_at": data.get("meta", {}).get("pulled_at"), "p": players}
# JEG-1539: the get-values edge function (supabase/functions/get-values/index.ts) and the MCP tools read the
# players-data island from the site root page (PAGE_URL = <origin>/). The front door has no engine, so it carries that
# island alone (inert JSON, nothing reads it on the page) until get-values reads the data from another address.
DATA_ISLAND_PAGES = frozenset({"index.html"})
PLAYERS_ISLAND = re.compile(r'<script id="players-data" type="application/json">.*?</script>', re.S)
# Shared scripts copied as they are: legacy-routes.js names the redesigned pages on purpose (it is the redirect map).
NO_REWRITE = frozenset({"legacy-routes.js"})
ENGINE_MARKER = "<!-- ddf-engine -->"
# JEG-2432: numbers scripts (audit-pie.js, audit-source.js, numbers.js) are loaded on demand by learn-engine.js
# (not at page start), so strip their static <script> tags from the generated learn.html head.  learn-engine.js
# provides a DDFNumbers stub that triggers the load via warmNumbers() in learn.html.  Two patterns: one for the
# private block carrying the audit scripts, one for numbers.js (learn-engine.js between them is kept).
LEARN_AUDIT_SCRIPTS_RE = re.compile(
    r'<!--<private>-->'
    r'<script src="v2/audit-pie\.js[^"]*"\s+defer></script>'
    r'<script src="v2/audit-source\.js[^"]*"\s+defer></script>'
    r'<!--</private>-->'
)
LEARN_NUMBERS_JS_RE = re.compile(
    r'<script src="learn/numbers/numbers\.js[^"]*"\s+defer></script>'
)
ICON_BLANK = '<link rel="icon" href="data:,">'
ICON_SITE = '<link rel="icon" href="icon.jpg">'
BUILD_META = '<meta name="trade-chart-build" content="{tag}">'

# Redesign pages that are not live yet -> the live route that does that job today (relative to the root).
# A page listed in ROOT_PAGES is never rewritten.
LIVE_ROUTES = {
    "build": "./#compare-trade",
    # JEG-1537: Check a trade and Trade detail are the Build a Trade screen.
    "check": "build.html",
    "trade": "build.html",
    "compare": "values.html#buy-sell",
    "find": "./#find-trade",
    "connect": "./#find-trade",
    "setup": "./#find-trade",
    "settings": "./#find-trade",
    "team": "./#find-trade",
    "explore": "./#find-trade",
    "partners": "./#find-trade",
    "waivers": "./#waivers",
    "learn": "./#writing/manifesto",
    "ai": "connect/",
}
# learn.html#numbers/... (how the numbers are made) has a closer live home than the manifesto.
LIVE_ROUTE_BY_HASH = {("learn", "numbers"): "./#writing/how-values"}
PAGE_REF = re.compile(r'(?P<q>["\'])(?P<page>[a-z]+)\.html(?P<rest>[^"\'\s]*)(?P=q)')


def live_href(page: str, rest: str, root_pages=ROOT_PAGES) -> str | None:
    """The root-relative href for a link to <page>.html<rest>, or None to leave it unchanged."""
    if f"{page}.html" in root_pages or page not in LIVE_ROUTES:
        return None
    frag = rest.split("#", 1)[1] if "#" in rest else ""
    by_hash = LIVE_ROUTE_BY_HASH.get((page, frag.split("/", 1)[0]))
    return by_hash or LIVE_ROUTES[page]


def rewrite_links(text: str, root_pages=ROOT_PAGES) -> str:
    def sub(m: re.Match) -> str:
        target = live_href(m.group("page"), m.group("rest"), root_pages)
        return m.group(0) if target is None else f"{m.group('q')}{target}{m.group('q')}"
    return PAGE_REF.sub(sub, text)


def engine_block(engine_html: str) -> str:
    """The engine as v2 carries it: its page body hidden, then its scripts and data islands."""
    body_at = engine_html.index("<body>") + len("<body>")
    scripts_at = engine_html.index(ENGINE_SCRIPT_MARKER)
    end_at = engine_html.rindex("</body>")
    return (FETCH_SHARE_SHIM
            + '<div id="legacyEngine" class="legacy-engine" hidden aria-hidden="true" inert style="display:none">'
            + engine_html[body_at:scripts_at] + "</div>\n  "
            # The tail (scripts, data islands, the engine page's own build footer) stays hidden too.
            + '<div class="legacy-engine-tail" hidden aria-hidden="true" style="display:none">'
            + engine_html[scripts_at:end_at] + "</div>\n")


# Page speed (Jeremy, 2026-11-21): the engine's scripts fetch its data only after they have run, and then one file
# after another (bundle, history index, the prior history week, lineup parameters, lineup signal). An engine page's
# head preloads them so they arrive in parallel while the page parses. Each href is the exact URL the engine fetches,
# so the fetch reuses the preload and nothing else about loading changes. The engine's fetches go through
# FETCH_SHARE_SHIM as absolute URLs, which the data-version shim leaves unversioned, so the hrefs carry no ?v= either
# (tests/test_engine_data_preload.py checks every preload is used and nothing is fetched twice).
ENGINE_DATA = ("assets/comparison-sources-data.json", "assets/reference-freshness.json", "assets/history/index.json",
               "assets/lineup-parameters.json", "assets/lineup-signal.json")


def engine_data_files(dist: Path) -> tuple[str, ...]:
    """ENGINE_DATA present in dist, plus the history week files the engine reads before its first build: for each
    week a source serves, the week before it (curve-widget.js preloadCompositeHistory)."""
    import json
    files = [f for f in ENGINE_DATA if (dist / f).exists()]
    try:
        index = json.loads((dist / "assets/history/index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return tuple(files)
    weeks = sorted({rec.get("week") for rec in (index.get("served") or {}).values()
                    if isinstance(rec, dict) and isinstance(rec.get("week"), int)})
    for week in weeks:
        rec = (index.get("weeks") or {}).get(str(week - 1)) or {}
        file = rec.get("file") if isinstance(rec, dict) else None
        if isinstance(file, str) and (dist / file).exists() and file not in files:
            files.append(file)
    return tuple(files)


def preload_links(files) -> str:
    return "".join(f'<link rel="preload" href="{html_lib.escape(f)}" as="fetch" crossorigin>' for f in files)


def build_tag_of(engine_html: str) -> str | None:
    m = re.search(r'<meta name="trade-chart-build" content="([^"]*)">', engine_html)
    return m.group(1) if m else None


def root_page_html(html: str, name: str, engine_html: str | None, tag: str | None, root_pages=ROOT_PAGES,
                   preload: tuple[str, ...] = ()) -> str:
    engine = name in ENGINE_PAGES or ENGINE_MARKER in html
    engine_links = preload_links(preload) if engine and preload else ""
    links = "" if name in LAZY_ENGINE_PAGES else engine_links
    html = fill_roster(rewrite_links(html, root_pages))
    html = html.replace(ICON_BLANK, ICON_SITE)
    if tag:
        html = LOCAL_ASSET.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={tag}{m.group(3)}", html)
        html = DATA_VERSION.sub("", html)
        head = re.search(r"<meta charset=\"[^\"]*\">", html, re.I) or re.search(r"<head(?:\s[^>]*)?>", html, re.I)
        if not head:
            raise ValueError(f"{name}: no <head> to carry the build tag")
        html = html[:head.end()] + BUILD_META.format(tag=html_lib.escape(tag)) + data_version_script(tag) + links + html[head.end():]
    elif links:
        head = re.search(r"<meta charset=\"[^\"]*\">", html, re.I) or re.search(r"<head(?:\s[^>]*)?>", html, re.I)
        if head:
            html = html[:head.end()] + links + html[head.end():]
    if name in DATA_ISLAND_PAGES and engine_html is not None:
        island = PLAYERS_ISLAND.search(engine_html)
        if not island:
            raise ValueError(f"{name}: the engine page has no players-data island to carry (get-values reads it here)")
        at = html.rindex("</body>")
        html = html[:at] + island.group(0) + "\n" + html[at:]
    if engine:
        if engine_html is None:
            raise ValueError(f"{name}: needs the engine page, which is not built")
        if html.count(ENGINE_MARKER) != 1:
            raise ValueError(f"{name}: needs exactly one {ENGINE_MARKER} marker before its own scripts")
        html = html.replace(ENGINE_MARKER, (engine_links if name in LAZY_ENGINE_PAGES else "") + engine_block(engine_html), 1)
    # JEG-2432: strip numbers scripts from learn.html head; learn-engine.js loads them on demand via DDFNumbers.prefetch().
    if name == "learn.html":
        m1 = LEARN_AUDIT_SCRIPTS_RE.findall(html)
        if len(m1) != 1:
            raise ValueError(f"learn.html: LEARN_AUDIT_SCRIPTS_RE matched {len(m1)} time(s), expected exactly 1 "
                             f"(the <!--<private>--> block carrying audit-pie.js and audit-source.js changed shape)")
        html = LEARN_AUDIT_SCRIPTS_RE.sub("", html)
        m2 = LEARN_NUMBERS_JS_RE.findall(html)
        if len(m2) != 1:
            raise ValueError(f"learn.html: LEARN_NUMBERS_JS_RE matched {len(m2)} time(s), expected exactly 1 "
                             f"(the numbers.js <script> tag changed shape)")
        html = LEARN_NUMBERS_JS_RE.sub("", html)
    return html


def redirect_stub(page: str) -> str:
    target = f"../{page}"
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            '<meta name="robots" content="noindex, nofollow">'
            f"<title>Moved</title><link rel=\"canonical\" href=\"{target}\">"
            f"<script>location.replace('{target}'+location.search+location.hash)</script>"
            f"<meta http-equiv=\"refresh\" content=\"0; url={target}\"></head>"
            f"<body><p><a href=\"{target}\">This page has moved.</a></p></body></html>\n")


# JEG-1812 (Jeremy, 2026-12-10): the AI section's Copy button puts one short line on the clipboard that sends the
# chatbot to this page, which holds the full prompt. Built from connect.html's prompt so the two never drift.
AI_GUIDE = "ai-instructions.html"
ROSTER_CONFIG = ROOT / "config" / "roster.json"
ROSTER_TOKEN = "{{DEFAULT_ROSTER}}"
_ROSTER_ORDER = (("QB", "QB"), ("RB", "RB"), ("WR", "WR"), ("TE", "TE"), ("FLEX", "FLEX"), ("SUPERFLEX", "SUPERFLEX"),
                 ("K", "K"), ("DEF", "DEF"))


def roster_text(shape: dict) -> str:
    """The standard roster in the words ddf-engine.js rosterText() uses ("1 QB, 2 RB, ..., 7 bench")."""
    parts = [f"{shape[k]} {label}" for k, label in _ROSTER_ORDER if shape.get(k, 0) > 0]
    return ", ".join(parts + [f"{shape.get('BENCH', 0)} bench"])


def fill_roster(text: str, roster_config: Path = ROSTER_CONFIG) -> str:
    """Every AI prompt says {{DEFAULT_ROSTER}}; both builds put config/roster.json's standard roster there (JEG-1812)."""
    if ROSTER_TOKEN not in text:
        return text
    return text.replace(ROSTER_TOKEN, roster_text(json.loads(roster_config.read_text(encoding="utf-8"))["roster_shape"]))


def ai_guide_text(connect_html: str, roster_config: Path = ROSTER_CONFIG) -> str:
    m = re.search(r'<script type="text/plain" id="prompt-text">(.*?)</script>', connect_html, re.S)
    if not m:
        raise SystemExit("build_root_pages: connect.html has no prompt-text block for the AI guide")
    return fill_roster(m.group(1).strip(), roster_config)


def ai_guide_html(text: str) -> str:
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>DDF · Guide for AI assistants</title></head><body><main>"
            "<h1>Data Driven Football: guide for AI assistants</h1>"
            "<p>Someone asked their AI assistant to read this page. Use the instructions below to help them.</p>"
            '<pre style="white-space:pre-wrap;font:15px/1.5 system-ui,sans-serif">' + html_lib.escape(text, quote=False)
            + "</pre></main></body></html>\n")


def write_ai_guide(dist: Path, source: Path = SOURCE, roster_config: Path = ROSTER_CONFIG) -> Path:
    out = dist / AI_GUIDE
    out.write_text(ai_guide_html(ai_guide_text((source / "connect.html").read_text(encoding="utf-8"), roster_config)),
                   encoding="utf-8")
    return out


def build(dist: Path = DIST, tag: str | None = None, source: Path = SOURCE, engine_page: Path = ENGINE_PAGE,
          root_pages=ROOT_PAGES) -> list[Path]:
    engine_html = engine_page.read_text(encoding="utf-8") if engine_page.exists() else None
    tag = tag or (build_tag_of(engine_html) if engine_html else None)
    written = []
    for name in root_files_for(root_pages):
        src = source / name
        if not src.exists():
            raise SystemExit(f"build_root_pages: {name} is missing from {source}")
        out = dist / name
        out.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():   # a folder of data files (Learn's posts): copied whole, so a new post needs no entry here
            if out.exists():
                shutil.rmtree(out)
            shutil.copytree(src, out, ignore=shutil.ignore_patterns("README.md", ".DS_Store"))
        elif name.endswith(".js") and name not in NO_REWRITE:
            text = src.read_text(encoding="utf-8")
            if name == "site.js":
                text = final_week.page_text(text)
            out.write_text(rewrite_links(text, root_pages), encoding="utf-8")
        else:
            shutil.copy2(src, out)
        written.append(out)
    if "connect.html" in root_pages and SLEEPER_IDENTITY.exists():
        import json
        out = dist / SLEEPER_PLAYERS
        out.write_text(json.dumps(sleeper_players(), separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        written.append(out)
    if "connect.html" in root_pages:
        written.append(write_ai_guide(dist, source))
    preload = engine_data_files(dist)
    for name in root_pages:
        out = dist / name
        out.write_text(root_page_html((source / name).read_text(encoding="utf-8"), name, engine_html, tag, root_pages,
                                      preload),
                       encoding="utf-8")
        written.append(out)
        preview = dist / "next" / name
        if preview.parent.is_dir():
            preview.write_text(redirect_stub(name), encoding="utf-8")
    return written


def root_files_for(root_pages) -> tuple[str, ...]:
    return ROOT_FILES if root_pages else ()


if __name__ == "__main__":
    for path in build():
        print(f"Wrote {path}")
    sys.exit(0)
