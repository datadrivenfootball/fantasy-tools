"""JEG-1824: the DDF staging site at /staging/ on the DDF address, kept out of search.

Jeremy, 2026-12-02: a staging site "accessible through essentially a ... slash staging
type of link", not part of the site's index, where the sign-in and the features after it
are built and audited before they move to the main site.

`make sync` copies staging/account/ to dist/staging/ (the signed-in app: sign-in, league
connections, the planner pages). Nothing on the public site links to it. Three things keep
it out of search, whatever site_noindex.SITE_NOINDEX says for the rest of the site:
  - every page carries <meta name="robots" content="noindex, nofollow">;
  - dist/_headers sends X-Robots-Tag: noindex, nofollow for /staging/* (Cloudflare Pages
    reads _headers from the output folder), which also covers its scripts and the zip;
  - no sitemap or robots.txt lists it (a robots Disallow would stop crawlers from seeing
    the noindex, so it is deliberately not used).
The unpublished DDF ESPN extension is zipped beside it, as the old publish script did.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

from site_noindex import noindex_html

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "staging" / "account"
EXTENSION = ROOT / "staging" / "extension"
EXTENSION_FILES = ("manifest.json", "background.js", "popup.html")
SKIP = {"robots.txt"}  # only a host-root robots.txt is read; see the module note

HEADERS_BEGIN = "# staging (JEG-1824): begin"
HEADERS_END = "# staging (JEG-1824): end"
HEADERS_BLOCK = f"""{HEADERS_BEGIN}
/staging/*
  X-Robots-Tag: noindex, nofollow
  Cache-Control: no-cache
{HEADERS_END}
"""

_ASSET = re.compile(r'(src|href)="([a-z0-9-]+\.(?:js|css))"')


def stamp_assets(html: str, ver: str) -> str:
    """Version-stamp the page's own scripts and styles so a phone never pairs a new page with an old script."""
    return _ASSET.sub(lambda m: f'{m.group(1)}="{m.group(2)}?v={ver}"', html)


def write_headers(dist: Path) -> None:
    """Add (or replace) the staging block in dist/_headers, keeping anything else in it."""
    path = dist / "_headers"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    text = re.sub(rf"{re.escape(HEADERS_BEGIN)}.*?{re.escape(HEADERS_END)}\n?", "", text, flags=re.S)
    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text + HEADERS_BLOCK, encoding="utf-8")


def build(dist: Path, tag: str | None, source: Path = SOURCE, extension: Path = EXTENSION) -> Path:
    out = dist / "staging"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    ver = tag or "dev"
    for path in sorted(source.iterdir()):
        if not path.is_file() or path.name in SKIP or path.name.startswith("."):
            continue
        if path.suffix == ".html":
            html = noindex_html(stamp_assets(path.read_text(encoding="utf-8"), ver), f"staging/{path.name}")
            (out / path.name).write_text(html, encoding="utf-8")
        else:
            shutil.copy2(path, out / path.name)
    if extension.is_dir():
        with zipfile.ZipFile(out / "ddf-espn-extension.zip", "w", zipfile.ZIP_DEFLATED) as zf:
            for name in EXTENSION_FILES:
                if (extension / name).exists():
                    zf.write(extension / name, f"ddf-espn-extension/{name}")
    write_headers(dist)
    return out
