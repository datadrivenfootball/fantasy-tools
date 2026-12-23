"""JEG-1886: what DDF Value averages, and the announcement when that changes.

Jeremy, 2026-12-09 06:02 CT: "If the publishers stopped publishing, we should
cutover ddf to run off of the projections sources and put an announcement on
the page so folks know that".

The default (JEG-1073) is unchanged: DDF Value is the equal-weight mean of the
trade charts' Adjusted values. `config/ddf_basis.json` `projections_cutover`
true switches the blended DDF Value to the projections version (ESPN, CBS rest
of season, Razzball: rest-of-season points per game, the same inputs
`ddf_value_projections` already uses, so no weekly projection is mixed in).
It is a named switch, never automatic, and never a carry-forward of a stopped
chart's old week. When it is on, `make sync`:

* writes `ddf_basis` into the published fixture copy, which the browser engine
  (value-model.js `input.ddfBasis`, passed by curve-widget.js) and the Python
  reference (`value_reference.Inputs.ddf_basis`) both read, and
* adds the announcement to every published page that carries the engine.

Off (the default), both are no-ops apart from the `ddf_basis` block saying
"charts".
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONFIG = REPO / "config" / "ddf_basis.json"
BASES = ("charts", "projections")
PUBLISHED_CHARTS = ("usatoday", "fantasycalc", "fantasypros", "cbs")
NOTICE_CLASS = "ddf-basis-notice"
# Pages that compute DDF Value carry the engine (build_root_pages.py and the
# chart page load curve-widget.js); only those get the announcement.
_ENGINE_TAG = re.compile(r"""<script\b[^>]*\bsrc=["'][^"']*curve-widget\.js""", re.I)
_BODY = re.compile(r"<body(?:\s[^>]*)?>", re.I)
_OLD_NOTICE = re.compile(r'<div class="%s"[^>]*>.*?</div>\s*' % NOTICE_CLASS, re.S)


def load_config(path: Path | str | None = None) -> dict:
    """The checked config. Raises ValueError on a config that cannot be
    applied as written (a cutover with no named publisher or no text)."""
    cfg = json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    on = cfg.get("projections_cutover")
    if not isinstance(on, bool):
        raise ValueError("ddf_basis: projections_cutover must be true or false")
    stopped = cfg.get("stopped_publishers") or []
    if not isinstance(stopped, list) or any(k not in PUBLISHED_CHARTS for k in stopped):
        raise ValueError(f"ddf_basis: stopped_publishers must name charts from {PUBLISHED_CHARTS}")
    text, head = cfg.get("announcement"), cfg.get("headline")
    if on and (not stopped or not isinstance(text, str) or not text.strip()
               or not isinstance(head, str) or not head.strip()):
        raise ValueError("ddf_basis: a projections cutover names the stopped publishers, the headline and the announcement")
    return cfg


def published_block(cfg: dict | None = None) -> dict:
    """The `ddf_basis` block of the published fixture copy."""
    cfg = load_config() if cfg is None else cfg
    on = bool(cfg.get("projections_cutover"))
    return {"basis": "projections" if on else "charts",
            "stopped_publishers": list(cfg.get("stopped_publishers") or []) if on else [],
            "headline": cfg.get("headline") if on else None,
            "announcement": cfg.get("announcement") if on else None}


def basis_of(block) -> str:
    """'projections' or 'charts' from a fixture's `ddf_basis` block (absent or
    unknown = 'charts', the JEG-1073 default)."""
    basis = block.get("basis") if isinstance(block, dict) else None
    return basis if basis in BASES else "charts"


def notice_html(text: str, headline: str | None = None) -> str:
    """The callout: a bold headline naming the switch, then the explanation.
    One <div> with inline children only, so _OLD_NOTICE can remove it."""
    head = '<strong style="font-weight:700">%s</strong> ' % html.escape(headline.strip()) if headline else ""
    return ('<div class="%s" role="status" style="position:relative;z-index:1000;margin:0;padding:12px 16px;'
            'background:#fff4d6;border-bottom:2px solid #c99a1e;color:#2b2100;font:15px/1.45 system-ui,'
            '-apple-system,Segoe UI,sans-serif;text-align:left;overflow-wrap:anywhere">%s%s</div>'
            % (NOTICE_CLASS, head, html.escape(text.strip())))


def with_notice(page: str, text: str | None, headline: str | None = None) -> str:
    """The page with the callout right after <body> (text None = the page
    without one). A page that does not carry the engine is unchanged."""
    page = _OLD_NOTICE.sub("", page)
    if not text or not _ENGINE_TAG.search(page):
        return page
    body = _BODY.search(page)
    if body is None:
        return page
    return page[:body.end()] + notice_html(text, headline) + page[body.end():]


def apply_notice(dist: Path, cfg: dict | None = None) -> list[str]:
    """Add (or remove) the announcement on every engine page under dist.
    Returns the dist-relative paths changed."""
    block = published_block(cfg)
    changed = []
    for path in sorted(Path(dist).rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        out = with_notice(text, block["announcement"], block["headline"])
        if out != text:
            path.write_text(out, encoding="utf-8")
            changed.append(str(path.relative_to(dist)))
    return changed
