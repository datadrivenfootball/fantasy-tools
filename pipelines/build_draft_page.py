#!/usr/bin/env python3
"""Publish the draft tool page at dist/draft/ (JEG-1672).

Jeremy, 2026-12-04: "Publish, but unlinked". The page is live at /draft/,
linked from no page, noindex (app/draft/index.html carries its own robots tag).

The page in app/draft/ loads scripts from sibling app folders. In dist/ the
value model and lineup parameters sit at /assets/, so those paths are
rewritten; the roster and league paste readers from app/v2 and app/next are
copied in beside the page (lib/), so /draft/ does not depend on what those
pages publish.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
SOURCE = ROOT / "app" / "draft"
OUTPUT = "draft"

# Browser files the page needs; tests and node-only helpers stay out.
PAGE_FILES = ("index.html", "draft.css", "draft-engine.js", "draft-data.js", "draft-core.js", "draft-account.js", "draft-snake.js",
              "draft-league.js", "analyst-paste.js", "auction-paste.js", "draft-tendencies.js",
              "draft-news.js", "draft-posts.js", "draft-flags.js", "draft-nominations.js", "draft-mock.js", "draft-plan.js",
              "draft-gameplan.js", "draft-gameplan-screen.js",
              "draft-card.js", "draft-teams.js", "draft-sold.js", "draft-drafted.js",
              "draft-keepers.js", "draft-rosters.js", "draft-leagues.js", "draft-app.js")
# Scripts from other app folders, copied beside the page: (path in app/draft/index.html, source).
LIB = {
    "../v2/roster-paste.js": ROOT / "app" / "v2" / "roster-paste.js",
    "../next/rosterparse.js": ROOT / "app" / "next" / "rosterparse.js",
    "../next/league-paste.js": ROOT / "app" / "next" / "league-paste.js",
}
# app/trade-value-chart/assets/ is published as dist/assets/ (sync_dashboard_artifacts.py).
ASSETS_FROM, ASSETS_TO = "../trade-value-chart/assets/", "../assets/"


def build(dist: Path = DIST, source: Path = SOURCE) -> Path:
    out = dist / OUTPUT
    if out.exists():
        shutil.rmtree(out)
    (out / "lib").mkdir(parents=True)
    for name in PAGE_FILES:
        text = (source / name).read_text(encoding="utf-8")
        if name == "index.html":
            for ref, lib_source in LIB.items():
                if f'src="{ref}"' not in text:
                    raise SystemExit(f"build_draft_page: {ref} is no longer loaded by app/draft/index.html")
                text = text.replace(f'src="{ref}"', f'src="lib/{lib_source.name}"')
        text = text.replace(ASSETS_FROM, ASSETS_TO)
        (out / name).write_text(text, encoding="utf-8")
    for lib_source in LIB.values():
        shutil.copy2(lib_source, out / "lib" / lib_source.name)
    return out


if __name__ == "__main__":
    print(f"Wrote {build()}")
    sys.exit(0)
