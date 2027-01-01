#!/usr/bin/env python3
"""Data fidelity pulse (JEG-480): publisher site -> stored raw -> live chart.

Jeremy, 2026-10-08: "Data fidelity is the most critical part of the project,
else it's just junk and will lose the audience."

For each source this checks, end to end:

  1. publisher_vs_stored   Re-reads the publisher's live page or API and
                           compares every player's value with the newest bake
                           stored in Supabase for that week, in every scoring
                           and the superflex / 2-QB columns. Flags players the
                           publisher lists that are not stored, stored players
                           the publisher does not list, value mismatches, a
                           page whose week is not the stored week, and an
                           article that is not the one the stored rows name.
  2. stored_vs_chart       The live site's published native values (the
                           deployed assets/comparison-sources-data.json the
                           page loads) equal the stored bake the chart was
                           built from, player by player.
  3. freshness             The publisher has posted a newer week than the
                           live chart shows.
  4. reference_vs_engine   The JEG-479 engine-vs-Python-reference report
                           (value-check.json), when one is published.
  5. scrape_validity       Signals the scrape may have missed: sudden player
                           count drops per position (vs the prior week's
                           history) and JEG-482 published-rank inversions.

Sources: the trade charts (USA Today, FantasyCalc, FantasyPros, CBS) are read
here; the projection sources (ESPN, CBS rest of season, Razzball) through
pipelines/fidelity_sources/<source>.py (contract in its __init__).

Independence. The publisher pages are parsed here with the standard library's
HTML parser (a DOM-style table walk keyed on column headers), not with the
ingest scrapers' regular expressions (ops/watchdog/pull_*.py), so a scraper
bug cannot hide itself by being run twice. Articles are discovered here
independently too (sitemaps, news sitemap, URL candidates) and the result is
compared with the article URL the stored rows name. Shared on purpose: the
fetch transport for USA Today (the Supabase relay, ops/watchdog/pull_usatoday.
fetch_via_relay: usatoday.com walls GitHub runner IPs) and the canonical
player resolver (pipelines/lib/canonical_players.py + player_aliases.py),
because the stored rows are keyed by the same player_key.

Match rule (stated, not tuned): exact. A stored native value matches the
publisher when it equals the number the publisher printed, which already
carries the publisher's own rounding (only float storage noise below 1e-9 is
ignored: a stored 36.4 against a printed 36 is a mismatch). The chart's
native value matches the stored bake when the two are equal to 1e-9.
There is no tolerance band, with one stated exception: FantasyCalc is a live
crowd feed with no versioned snapshot, so a difference from the stored bake
is movement since the save (amber, listed) unless it is systemic, a column
swap, or a player missing above the list's churn line (red); see RULES.
Players the page's player universe excludes (the chart file's player_keys)
are amber and listed by name rather than red: the publisher values them, the
page by design cannot show them.

Status per stage: red = wrong or missing numbers; amber = known, explainable
lag (publisher revised or posted a new week inside the grace window, a newer
stored bake the chart has not picked up, publisher names our canonical table
cannot resolve); unknown = the check could not read an input; n/a = the stage
does not apply or its input is not published yet. A source is the worst of
its stages (unknown counts as amber). Never blocks a deploy.

    python3 pipelines/fidelity_pulse.py --out output/fidelity-pulse.json \
        [--sources usatoday,cbs] [--write-supabase] [--offline-dir DIR]
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import sys as _sys  # noqa: E402
from pathlib import Path as _Path  # noqa: E402
# `lib` lives in pipelines/; make it importable whatever the CWD, checkout path or
# import order (tests import this module as pipelines.X without pipelines/ on sys.path).
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from lib.timestamps import parse_iso_timestamp  # noqa: E402
from lib.repository import SITE_URL as SITE
from decimal import ROUND_HALF_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "pipelines", ROOT / "pipelines" / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from lib import final_week, trade_value_reads  # noqa: E402

SCHEMA = "fidelity-pulse/1"
CHECK_NAME = "fidelity_pulse"
SEASON = 2026
SITE_FIXTURE = SITE + "assets/comparison-sources-data.json"
VALUE_CHECK_PATHS = ("output/value-check.json", "dist/modules/value-check.json")
VALUE_CHECK_URL = SITE + "modules/value-check.json"
UA = f"DataDrivenFootball-fidelity-pulse/1.0 (+{SITE}modules/status.html)"
HOST_GAP_S = 1.0           # politeness: at least this long between two requests to one host

GRACE_HOURS = 24           # a publisher revision after the save is 'update available' (amber) this long, then stale (red)
NEW_WEEK_GRACE_HOURS = 24  # a newer publisher week inside this window is amber, after it red
FC_DRIFT_REL = 0.25        # FantasyCalc movement band (relative to the stored value), see docstring
FC_DRIFT_ABS = 50          # ... or this many FantasyCalc points, whichever is larger
FC_SYSTEMIC_SHARE = 0.10   # more than this share of values outside the band is a broken save, not movement
FC_SWAP_RATIO = 1.5        # a stored list this much closer to another live list than to its own is a column swap
FC_GRAIN_CHECK_MAX_AGE_S = 7200  # skip the grain check when the bake is older than this (seconds); FantasyCalc's
                                 # scoring gap (~0.5-1.5% of value) is smaller than 2-hour intraday crowd drift,
                                 # so stale bakes produce false-positive column-swap reds (JEG-705)
EXAMPLES = 8
MAX_DIVERGENCE_ROWS = 200  # per source per run, written to public.fidelity_divergences

TRADE_CHARTS = ("usatoday", "fantasycalc", "fantasypros", "cbs")
PROJECTIONS = ("espn", "cbsros", "razzball", "draftsharks", "fantasysharks")  # readers: pipelines/fidelity_sources/<source>.py
SOURCES = TRADE_CHARTS + PROJECTIONS
LABEL = {"usatoday": "USA Today", "fantasycalc": "FantasyCalc", "fantasypros": "FantasyPros", "cbs": "CBS",
         "espn": "ESPN", "cbsros": "CBS rest of season", "razzball": "Razzball",
         "draftsharks": "Draft Sharks", "fantasysharks": "Fantasy Sharks"}
NOT_COVERED: dict[str, str] = {}
PROJECTION_AMBER_DAYS = 1  # projections are re-read daily (ingest on change, at least every 20 h)
PROJECTION_RED_DAYS = 3
# JEG-520 / JEG-480 (2026-10-09): projections change during the day (ESPN moved
# Pat Bryant to injured reserve at 20:17Z, after the 19:25Z save, and re-spread
# Denver's receivers). A stage-1 difference is a fault only when the publisher
# still serves the content the save was made from: the source probe's
# fingerprint (pipelines/source_probe.py) recorded with the save (acked_fp)
# equals the fingerprint read now. A changed fingerprint is a daily update
# waiting for the next ingest (amber) while the save is younger than
# PROJECTION_STALE_HOURS; after that the stored copy is stale (red).
PROJECTION_STALE_HOURS = 24
# Jeremy, 2026-10-10 (JEG-520): ESPN intraday drift is "Amber, then re-sync".
# A live value that differs from a row saved before the publisher's last change
# is amber ("update available") and the pulse dispatches the source's sync
# workflow (a projection module's RESYNC_WORKFLOW); only a mismatch that
# survives the re-sync (the save's fingerprint equals the one read now) is red.
# One request per publisher version: the same fingerprint is not re-dispatched
# for this long (by the pulse, or after the change probe dispatched it).
RESYNC_RETRY_HOURS = 3
ACK_MATCH_MINUTES = 15     # an ack this close to the stored save names the content that save read
BLOCK_SHARE = 0.10         # missing + extra players above this share of a position is a block, never an update
BLOCK_MIN = 3              # ... and at least this many players
DROP_AMBER = 0.95          # a position's player count below this share of the prior week is amber (alert only)
DROP_RED = 0.90            # ... below this share (a drop of more than 10%), red and held, when the publisher's
                           # own list did not drop with it (Jeremy 2026-10-09, JEG-520: hold only on big drops)
SCORINGS = ("std", "half", "full")
STAGES = ("publisher_vs_stored", "stored_vs_chart", "freshness", "reference_vs_engine", "scrape_validity")
RANK = {"green": 0, "n/a": 0, "amber": 1, "unknown": 1, "red": 2}
# JEG-520: the stages whose red holds the source (reference_vs_engine reds are held by the JEG-479 value check).
HOLD_STAGES = ("publisher_vs_stored", "stored_vs_chart", "freshness", "scrape_validity")
HOLD_PREFIX = "fidelity: "

# Stored scoring labels per table, and the chart's combo names.
STORED_SCORING = {
    "cbs": {"standard": "std", "half_ppr": "half", "ppr": "full"},
    "default": {"std": "std", "half": "half", "full": "full"},
}
SITE_COMBO = {"std": "standard_12", "half": "half_12", "full": "full_12"}

RULES = {
    "match": "exact: the stored native equals the number the publisher printed (its own rounding; float noise "
             "below 1e-9 ignored); the chart native equals the stored native to 1e-9",
    "publisher_vs_stored": "red on any publisher player missing from the stored bake, stored player not on the "
                           "publisher page, value mismatch, page week != stored week, or a different article; "
                           f"amber when the publisher revised the page after the save and less than {GRACE_HOURS} h ago, "
                           "or when publisher names do not resolve to a canonical player (a projection source's "
                           "conflicts in config/reviewed_position_exceptions.json are listed, not amber)",
    "fantasycalc": "FantasyCalc is a live crowd feed with no versioned snapshot, so values that moved since the save "
                   "are amber and listed (players outside the max("
                   f"{FC_DRIFT_REL:.0%}, {FC_DRIFT_ABS} points) band by name). Red: more than {FC_SYSTEMIC_SHARE:.0%} of values "
                   "outside that band (a broken save, not movement); a stored list closer to another live list "
                   f"(scoring or QB setting) than to its own by {FC_SWAP_RATIO}x (column swap); a player above the list's "
                   "churn line (its 15th-percentile value) on one side only",
    "universe": "players the chart's player universe (the chart file's player_keys) excludes are amber and listed "
                "by name: the publisher values them, the page cannot show them",
    "stored_vs_chart": "red on any difference between the live chart's native values and the stored bake the chart "
                       "was built from; amber when a newer stored bake (different values) is not on the chart yet",
    "freshness": f"amber when the publisher posted a newer week than the chart shows less than {NEW_WEEK_GRACE_HOURS} h "
                 "ago, red after that",
    "reference_vs_engine": "red when the JEG-479 value check reports a disagreement for the source; n/a while no "
                           "report is published",
    "projections": "ESPN, CBS rest of season, Razzball: stage 1 compares the publisher's own numbers with the "
                   "newest stored snapshot in the publisher's unit (ESPN and CBS rest-of-season totals, Razzball per "
                   "game), exactly. A difference is red when the publisher still serves the content the save read "
                   "(the source probe's fingerprint recorded with the save equals the one read now: stored != "
                   "same-version publisher), or when a block of players is missing or extra (more than "
                   f"{BLOCK_SHARE:.0%} of a position, at least {BLOCK_MIN}). It is amber while the publisher's own "
                   f"update stamp is newer than the snapshot (inside {GRACE_HOURS} h), the change probe has seen "
                   "content no ingest saved yet, or the fingerprint changed since the save (a daily update; red once "
                   f"the save is older than {PROJECTION_STALE_HOURS} h: stale), and amber 'unconfirmed' when no "
                   "fingerprint was recorded with the save or none can be read now. ESPN (Jeremy 2026-10-10, "
                   "'Amber, then re-sync'): every such amber is 'update available' and the pulse dispatches the ESPN "
                   f"sync (one request per publisher version per {RESYNC_RETRY_HOURS} h); only a mismatch that "
                   "survives the re-sync is red. Stage 2: the chart's per-game native equals the stored snapshot it was built from, "
                   "rounded half-up to the chart's printed decimals; players our missed-games guard holds are left off, and "
                   "when the hold list changed after the live chart was built (the chart's own ESPN and CBS rates "
                   "explain the difference) it is amber, behind until the next update. Stage 3: chart snapshot older than "
                   f"{PROJECTION_AMBER_DAYS} d amber, {PROJECTION_RED_DAYS} d red, or the publisher's own update "
                   "date is newer than the chart's",
    "scrape_validity": "signals that a scrape may have missed (Jeremy 2026-10-09): a position's stored or chart "
                       f"player count below {DROP_AMBER:.0%} of the prior week's is amber (alert only), below "
                       f"{DROP_RED:.0%} red (held) when the publisher's own list for that position did not drop below "
                       f"{DROP_RED:.0%} too (if it did, or it was not read, amber); a player our own rule leaves off "
                       "the chart is counted as on it (JEG-2368); "
                       "JEG-482 published-rank inversions are red; so is a sentinel star (Allen, Lamar Jackson, "
                       "Mahomes, Gibbs, Nacua, Bowers) on a projection source's chart outside his per-game band "
                       "derived from other sources (JEG-592, JEG-807), unless he is below it and the injury feed lists him "
                       "out (IR, PUP, Out, suspended; JEG-1630), which is listed, not held. One Razzball star below his "
                       "band and above 0 is amber: labelled, and Razzball still counts (JEG-2381). "
                       "A player absent from a fully loaded chart means 0; "
                       "absences that may be processing errors are stages 1 and 2",
    "rollup": "a source is the worst of its stages; unknown (input unreadable) counts as amber",
    "hold": "JEG-520: a red in publisher_vs_stored, stored_vs_chart, freshness or scrape_validity holds that source "
            "and its derived series (the chain's validationHold, reason 'fidelity: <stage>'): kept out of DDF Value, "
            "labelled, a published chart served from its last good section. Amber and unknown never hold; "
            "reference_vs_engine reds are already held by the JEG-479 value check. While held, stored_vs_chart is "
            "n/a (the chart shows the kept section) unless the hold was stored_vs_chart on the same stored save, "
            "which stays red until a newer save; freshness reads the stored week or snapshot instead of the chart's.",
    "tolerance": "per-source tolerance (JEG-520, measured in docs/fidelity-tolerances.md): FantasyCalc live-feed "
                 f"movement band max({FC_DRIFT_REL:.0%}, {FC_DRIFT_ABS} points), red only above {FC_SYSTEMIC_SHARE:.0%} "
                 "of values outside it; article charts exact against the same article version, a later revision is "
                 f"'update available' for {GRACE_HOURS} h, then stale; projections exact against the same publisher "
                 f"version (probe fingerprint), a changed version amber for {PROJECTION_STALE_HOURS} h, then stale; "
                 "ESPN amber, then re-sync: red only when the mismatch survives a fresh sync",
    "resave": "stage 2: a same-day re-save after the chart was built (the snapshot's last row write, or the probe "
              "fingerprint acknowledged with that save, is after the chart's raw_built_at) is amber until the next "
              "chain run for every changed, added or dropped player stage 1 shows equal to the publisher",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def parse_ts(value) -> datetime | None:
    if not value:
        return None
    s = str(value).strip().replace("Z", "+00:00").replace(" ", "T", 1)
    try:
        dt = parse_iso_timestamp(s)
    except ValueError:
        try:
            dt = datetime.fromisoformat(s[:10])
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def worst(*statuses) -> str:
    flat = [s for s in statuses if s]
    return max(flat, key=lambda s: RANK.get(s, 1), default="green")


def rollup(status: str) -> str:
    """A stage status as it counts toward the source status."""
    return {"unknown": "amber", "n/a": "green"}.get(status, status)


# --------------------------------------------------------------------------
# Transport
# --------------------------------------------------------------------------

class Fetcher:
    """Polite HTTP GET: honest User-Agent, one request per host per HOST_GAP_S,
    gzip, one retry on a network error or 5xx. Returns (status, text, final_url)."""

    BLOCKED = (401, 402, 403, 429)

    def __init__(self, gap_s: float = HOST_GAP_S, relay: Callable | None = None):
        self.gap_s = gap_s
        self.last: dict[str, float] = {}
        self.relay = relay
        self.log: list[dict] = []

    def _wait(self, host: str) -> None:
        delay = self.last.get(host, 0) + self.gap_s - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.last[host] = time.monotonic()

    def get(self, url: str, timeout: float = 60, headers: dict | None = None) -> tuple[int, str, str]:
        host = urllib.parse.urlparse(url).hostname or ""
        status, text = 0, ""
        for attempt in (1, 2):
            self._wait(host)
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept-Encoding": "gzip",
                "Accept": "text/html,application/json,application/xml;q=0.9,*/*;q=0.5", **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    raw = r.read()
                    if r.headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    status, text = r.status, raw.decode("utf-8", "replace")
                    break
            except urllib.error.HTTPError as e:
                status, text = e.code, ""
                if e.code < 500:
                    break
            except Exception as e:  # noqa: BLE001 - network error: retry once, then report status 0
                status, text = 0, f"{type(e).__name__}: {e}"
        via = "direct"
        if status in self.BLOCKED and self.relay and host.endswith("usatoday.com"):
            got = self.relay(url)
            if got:
                status, text, via = got[0], got[1], "supabase relay"
        self.log.append({"url": url, "status": status, "via": via})
        return status, text, url


def usatoday_relay(url: str):
    """The ingest's own fetch transport for usatoday.com (Supabase Edge Function
    `usatoday-fetch`): GitHub runner IPs get HTTP 402. Transport only; its
    parsing code is not used."""
    sys.path.insert(0, str(ROOT / "ops" / "watchdog"))
    try:
        from pull_usatoday import fetch_via_relay  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None
    return fetch_via_relay(url)


# --------------------------------------------------------------------------
# Independent HTML table reader (stdlib html.parser, keyed on headers)
# --------------------------------------------------------------------------

@dataclass
class Table:
    heading: str
    rows: list[list[str]] = field(default_factory=list)


_INVISIBLE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")


class _TableParser(HTMLParser):
    """Every <table> as rows of cell texts, with the text of the last heading
    (h1-h4) or <caption> before it. Nested markup inside cells is flattened."""

    HEADINGS = ("h1", "h2", "h3", "h4", "caption")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[Table] = []
        self.title = ""
        self._heading = ""
        self._hbuf: list[str] | None = None
        self._tbuf: list[str] | None = None
        self._skip = 0  # inside <style>/<script>: their text is not page text
        self._table: Table | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self._skip += 1
            return
        if tag == "title":
            self._tbuf = []
        elif tag in self.HEADINGS:
            self._hbuf = []
        elif tag == "table":
            self._depth += 1
            if self._depth == 1:
                self._table = Table(self._heading)
        elif tag == "tr" and self._table is not None and self._depth == 1:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self._skip = max(0, self._skip - 1)
            return
        if tag == "title" and self._tbuf is not None:
            # The document title is the first <title>; later ones are SVG icon titles.
            self.title = self.title or " ".join("".join(self._tbuf).split())
            self._tbuf = None
        elif tag in self.HEADINGS and self._hbuf is not None:
            # JEG-1700: a heading with no visible text keeps the position. The Week 12 2026
            # FantasyPros page has an <h3> between the QB heading and the QB table holding only
            # a pasted Google Sheets <style> block; its CSS was read as heading text, replaced
            # "Quarterback ..." and the QB table was read as no position. Style/script text is
            # skipped (handle_data); invisible characters are dropped here.
            text = " ".join(_INVISIBLE.sub("", "".join(self._hbuf)).split())
            if text:
                self._heading = text
                if tag == "caption" and self._table is not None:
                    self._table.heading = text
            self._hbuf = None
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            if self._row:
                self._table.rows.append(self._row)
            self._row = None
        elif tag == "table":
            if self._depth == 1 and self._table is not None:
                self.tables.append(self._table)
                self._table = None
            self._depth = max(0, self._depth - 1)

    def handle_data(self, data):
        if self._skip:
            return
        if self._tbuf is not None:
            self._tbuf.append(data)
        if self._hbuf is not None:
            self._hbuf.append(data)
        if self._cell is not None:
            self._cell.append(data)


def parse_page(html: str) -> tuple[str, list[Table]]:
    p = _TableParser()
    p.feed(html or "")
    p.close()
    return p.title, p.tables


def json_ld_dates(html: str) -> dict:
    """dateModified / datePublished from the page's structured data."""
    out = {}
    for key in ("dateModified", "datePublished"):
        m = re.search(r'"%s"\s*:\s*"([^"]+)"' % key, html or "")
        out[key] = m.group(1) if m else None
    return out


POSITION_WORDS = (("quarterback", "QB"), ("running back", "RB"), ("wide receiver", "WR"), ("tight end", "TE"))


def position_of(heading: str) -> str | None:
    h = (heading or "").lower()
    hits = {pos for word, pos in POSITION_WORDS if word in h}
    return hits.pop() if len(hits) == 1 else None


def header_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


@dataclass
class PubRow:
    name: str
    pos: str
    team: str | None
    values: dict  # grain -> printed text
    gp: str | None = None  # games the values cover, when the page prints them


# Column meaning per publisher: header_key -> list of grains it feeds.
# A grain is "<scoring>|<qb_slots>". QB values are published once (no
# per-scoring QB column), so the 1-QB column feeds every scoring, and the
# superflex / 2-QB column feeds qb_slots 2 (each source's documented rule).
ALL_QB1 = [f"{s}|1" for s in SCORINGS]
ALL_QB2 = [f"{s}|2" for s in SCORINGS]
COLUMNS = {
    "usatoday": {"name": ("player",), "team": (),
                 "QB": {"1qb": ALL_QB1, "sflex": ALL_QB2, "superflex": ALL_QB2},
                 "other": {"std": ["std|1"], "standard": ["std|1"], "half": ["half|1"], "halfppr": ["half|1"],
                           "ppr": ["full|1"], "full": ["full|1"], "fullppr": ["full|1"]}},
    "cbs": {"name": ("player",), "team": ("tm", "team"),
            "QB": {"1qb4": ALL_QB1, "2qb": ALL_QB2},
            "other": {"non": ["std|1"], "05": ["half|1"], "ppr": ["full|1"]}},
    "fantasypros": {"name": ("name", "player"), "team": ("team",),
                    "QB": {"value": ALL_QB1, "2qbvalue": ALL_QB2},
                    "other": {"value": ALL_QB1}},
}


def read_tables(source: str, tables: list[Table]) -> tuple[list[PubRow], list[str]]:
    """Publisher rows from a chart article's position tables. Returns (rows, notes)."""
    spec = COLUMNS[source]
    rows: list[PubRow] = []
    notes: list[str] = []
    seen_pos: dict[str, int] = {}
    for t in tables:
        pos = position_of(t.heading)
        if not pos or not t.rows:
            continue
        header = [header_key(h) for h in t.rows[0]]
        name_i = next((i for i, h in enumerate(header) if h in spec["name"]), None)
        if name_i is None:
            notes.append(f"{pos} table '{t.heading[:60]}': no player column in header {t.rows[0]}")
            continue
        team_i = next((i for i, h in enumerate(header) if h in spec["team"]), None)
        colmap = spec["QB"] if pos == "QB" else spec["other"]
        cols = {i: colmap[h] for i, h in enumerate(header) if h in colmap}
        if not cols:
            notes.append(f"{pos} table '{t.heading[:60]}': no value column in header {t.rows[0]}")
            continue
        seen_pos[pos] = seen_pos.get(pos, 0) + 1
        for r in t.rows[1:]:
            if len(r) <= name_i or not r[name_i] or header_key(r[name_i]) in spec["name"]:
                continue
            values = {}
            for i, grains in cols.items():
                cell = r[i].strip() if i < len(r) else ""
                if NUMBER.match(cell):
                    for g in grains:
                        values[g] = cell
            rows.append(PubRow(r[name_i], pos, r[team_i] if team_i is not None and team_i < len(r) else None, values))
    missing = [p for _, p in POSITION_WORDS if p not in seen_pos]
    if missing:
        notes.append(f"no table found for {', '.join(missing)}")
    dup = [p for p, n in seen_pos.items() if n > 1]
    if dup:
        notes.append(f"more than one table for {', '.join(dup)} (values merged, last wins)")
    return rows, notes


def read_fantasycalc(payloads: dict) -> tuple[list[PubRow], list[str]]:
    """payloads: grain -> FantasyCalc API list. One row per player across grains."""
    by_id: dict[Any, PubRow] = {}
    notes = []
    for grain, payload in payloads.items():
        if not isinstance(payload, list):
            notes.append(f"{grain}: API answer is not a list")
            continue
        for item in payload:
            pl = (item or {}).get("player") or {}
            val = item.get("value") if isinstance(item, dict) else None
            if not pl.get("name") or val is None:
                continue
            pid = pl.get("id") or pl.get("name")
            row = by_id.setdefault(pid, PubRow(pl["name"], str(pl.get("position") or "").upper(),
                                               pl.get("maybeTeam"), {}))
            row.values[grain] = str(int(val)) if float(val).is_integer() else str(val)
    return list(by_id.values()), notes


def page_week(url: str, title: str) -> tuple[int | None, str | None]:
    """(week, problem). Week from the URL slug and the page title; they must agree."""
    mu = re.search(r"week-(\d{1,2})(?!\d)", url or "", re.I)
    mt = re.search(r"\bweek\s*(\d{1,2})\b", title or "", re.I)
    wu, wt = (int(mu.group(1)) if mu else None), (int(mt.group(1)) if mt else None)
    if wu is not None and wt is not None and wu != wt:
        return None, f"URL says week {wu}, title says week {wt}"
    if wu is None and wt is None:
        return None, "no week in URL or title"
    return (wu if wu is not None else wt), None


# --------------------------------------------------------------------------
# Identity
# --------------------------------------------------------------------------

class Identity:
    """Canonical player resolution (public.players + the verified alias list)."""

    def __init__(self, registry):
        self.reg = registry

    @classmethod
    def load(cls, player_rows: list[dict] | None = None) -> "Identity":
        import canonical_players  # noqa: PLC0415
        if player_rows is not None:
            return cls(canonical_players.load_registry(player_rows))
        return cls(canonical_players.load_registry())

    def resolve(self, name: str, pos: str | None) -> tuple[int | None, str]:
        import canonical_players  # noqa: PLC0415
        return canonical_players.resolve_with_reason(name, position=pos, registry=self.reg)

    def resolve_any(self, name: str) -> int | None:
        import canonical_players  # noqa: PLC0415
        return canonical_players.resolve_skill(name, registry=self.reg)

    def name(self, key) -> str | None:
        e = self.reg.by_key.get(int(key)) if key is not None else None
        return e["full_name"] if e else None

    def uuid(self, key) -> str | None:
        e = self.reg.by_key.get(int(key)) if key is not None else None
        return e.get("uuid") if e else None

    def pos(self, key) -> str | None:
        e = self.reg.by_key.get(int(key)) if key is not None else None
        return e["position"] if e else None


def publisher_grains(rows: list[PubRow], ident: Identity) -> tuple[dict, list[dict]]:
    """{grain: {player_key: cell}} and the names that did not resolve."""
    from canonical_players import SILENT_REASONS  # noqa: PLC0415
    grains: dict[str, dict] = {}
    unresolved = []
    for r in rows:
        key, reason = ident.resolve(r.name, r.pos)
        if key is None:
            if reason in SILENT_REASONS:
                continue  # an inactive player at another position: nothing to compare, no flag (JEG-539)
            unresolved.append({"name": r.name, "pos": r.pos, "team": r.team, "reason": reason, **({"gp": r.gp} if r.gp else {}),
                               "values": dict(sorted(r.values.items()))})
            continue
        for g, text in r.values.items():
            grains.setdefault(g, {})[key] = {"value": float(text), "text": text, "name": r.name, "pos": r.pos}
    return grains, unresolved


# --------------------------------------------------------------------------
# Stored raw (Supabase)
# --------------------------------------------------------------------------

STORED_COLUMNS = "player_key,player_norm,position,scoring,qb_slots,week,bake_id,native_value,created_at,pulled_at,source_url"


def stored_table(source: str) -> str:
    return "cbs_trade_values" if source == "cbs" else "source_trade_values"


class SupabaseStore:
    """Reads (and the history write) through the env-based sbclient."""

    def __init__(self):
        import gh_sbclient as sb  # noqa: PLC0415
        self.sb = sb

    def latest_week(self, source: str) -> int | None:
        table = stored_table(source)
        params = (f"?select=week&source=eq.{source}&variant=eq.as_published"
                  "&or=(qb_slots.is.null,qb_slots.eq.1)&week=not.is.null")
        if table == trade_value_reads.INDEXED_TABLE:  # JEG-2047
            rows = trade_value_reads.newest_row_per_scoring(lambda p: self.sb.get(table, p), params, SEASON)
        else:
            rows = self.sb.get(table, f"{params}&season=eq.{SEASON}&order=week.desc&limit=1")
        return max(int(r["week"]) for r in rows) if rows else None

    def rows(self, source: str, week: int) -> list[dict]:
        table = stored_table(source)
        params = (f"?select=id,{STORED_COLUMNS}&source=eq.{source}&variant=eq.as_published"
                  f"&season=eq.{SEASON}&week=eq.{week}")
        if table == trade_value_reads.INDEXED_TABLE:
            return trade_value_reads.read_rows(lambda p: self.sb.get(table, p), params)
        return self.sb.get_all(table, params)

    def players(self) -> list[dict] | None:
        return None  # canonical_players.load_registry reads public.players itself

    def latest_snapshot(self, mod) -> str | None:
        rows = self.sb.get(mod.STORED_TABLE, f"?select={mod.SNAPSHOT_COLUMN}&{mod.SNAPSHOT_COLUMN}=not.is.null"
                                             f"&order={mod.SNAPSHOT_COLUMN}.desc&limit=1")
        return str(rows[0][mod.SNAPSHOT_COLUMN]) if rows else None

    def snapshot_rows(self, mod, snapshot: str) -> list[dict]:
        return self.sb.get_all(mod.STORED_TABLE, f"?select=id,_written_at,{mod.STORED_SELECT}"
                                                 f"&{mod.SNAPSHOT_COLUMN}=eq.{snapshot}")

    def rows_before(self, mod, snapshot: str, listed: list[dict]) -> list[dict]:
        """JEG-2174: the days before `snapshot`, for the players `listed` does not have."""
        from latest_save import carry_filter  # noqa: PLC0415
        return self.sb.get_all(mod.STORED_TABLE, f"?select=id,_written_at,{mod.STORED_SELECT}"
                                                 + carry_filter(listed, snapshot, mod.SNAPSHOT_COLUMN))

    def probe_state(self, source: str) -> dict | None:
        rows = self.sb.get("source_probe_state", f"?select=*&source=eq.{source}")
        return rows[0] if rows else None

    def live_fingerprint(self, source: str) -> dict | None:
        """The source probe's fingerprint of what the publisher serves now (same function the ingest acks)."""
        import source_probe  # noqa: PLC0415
        return source_probe.run_probe(source)

class OfflineStore:
    """Test / local seam: stored_<source>.json files ({"rows": [...]}) and players.json."""

    def __init__(self, directory: Path):
        self.dir = Path(directory)

    def _doc(self, source):
        p = self.dir / f"stored_{source}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"rows": []}

    def latest_week(self, source):
        weeks = [r["week"] for r in self._doc(source)["rows"]
                 if r.get("week") is not None and (r.get("qb_slots") in (None, 1))]
        return max(weeks) if weeks else None

    def rows(self, source, week):
        return [r for r in self._doc(source)["rows"] if r.get("week") == week]

    def players(self):
        p = self.dir / "players.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def latest_snapshot(self, mod):
        dates = [str(r[mod.SNAPSHOT_COLUMN]) for r in self._doc(mod.SOURCE)["rows"] if r.get(mod.SNAPSHOT_COLUMN)]
        return max(dates) if dates else None

    def snapshot_rows(self, mod, snapshot):
        return [r for r in self._doc(mod.SOURCE)["rows"] if str(r.get(mod.SNAPSHOT_COLUMN)) == str(snapshot)]

    def rows_before(self, mod, snapshot, listed):
        return [r for r in self._doc(mod.SOURCE)["rows"] if str(r.get(mod.SNAPSHOT_COLUMN) or "9") < str(snapshot)]

    def probe_state(self, source):
        p = self.dir / "probe_state.json"
        return (json.loads(p.read_text(encoding="utf-8")).get(source) if p.exists() else None)

    def live_fingerprint(self, source):
        p = self.dir / "live_fingerprint.json"
        return (json.loads(p.read_text(encoding="utf-8")).get(source) if p.exists() else None)


def group_bakes(rows: list[dict]) -> list[dict]:
    """Bakes of one week, oldest first: id, saved_at (max created_at), pulled_at, url, rows."""
    bakes: dict[Any, list[dict]] = {}
    for r in rows:
        bakes.setdefault(r.get("bake_id"), []).append(r)
    out = []
    for bid, rs in bakes.items():
        if trade_value_reads.is_unfinished(bid, rs):  # JEG-2258: the import skips it too
            continue
        urls = {r.get("source_url") for r in rs if r.get("source_url")}
        out.append({"bake_id": bid,
                    "saved_at": max((parse_ts(r.get("created_at")) for r in rs if r.get("created_at")),
                                    default=None),
                    "pulled_at": max((parse_ts(r.get("pulled_at")) for r in rs if r.get("pulled_at")),
                                     default=None),
                    "source_url": urls.pop() if len(urls) == 1 else None,
                    "source_urls": sorted(urls) if len(urls) > 1 else None,
                    "rows": rs})
    floor = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(out, key=lambda b: (b["saved_at"] or floor, str(b["bake_id"] or "")))


def stored_grains(source: str, rows: list[dict], ident: Identity | None = None) -> tuple[dict, list[dict]]:
    """{grain: {player_key: cell}} from one bake's rows; rows without a key or value are listed."""
    scoring_map = STORED_SCORING.get(source, STORED_SCORING["default"])
    grains: dict[str, dict] = {}
    bad = []
    for r in rows:
        s = scoring_map.get(str(r.get("scoring") or "").lower())
        qb = int(r.get("qb_slots") or 1)
        key, val = r.get("player_key"), r.get("native_value")
        if s is None or key is None or val is None:
            bad.append({"player_norm": r.get("player_norm"), "scoring": r.get("scoring"), "qb_slots": qb,
                        "player_key": key, "native_value": val})
            continue
        name = (ident.name(key) if ident else None) or r.get("player_norm")
        grains.setdefault(f"{s}|{qb}", {})[int(key)] = {"value": float(val), "text": None, "name": name,
                                                        "pos": r.get("position")}
    return grains, bad


# --------------------------------------------------------------------------
# Live chart (the deployed fixture the page loads)
# --------------------------------------------------------------------------

def site_section(doc: dict, source: str) -> dict:
    return ((doc or {}).get("sources") or {}).get(source) or {}


def site_meta(doc: dict, source: str) -> dict:
    sec = site_section(doc, source)
    prov = sec.get("source_provenance") or {}
    week = prov.get("week_designated")
    if week is None:
        m = re.search(r"(\d+)", str(sec.get("week_designated") or ""))
        week = int(m.group(1)) if m else None
    return {"week": int(week) if week is not None else None,
            "imported_at": prov.get("source_pulled_at"),
            "snapshot_fetched_at": prov.get("snapshot_fetched_at") or sec.get("fetched_at"),
            "url": prov.get("source_url") or sec.get("url"),
            "content_vintage": sec.get("content_vintage") or prov.get("content_vintage")}


def measured_site_identity(site_doc: dict | None, source: str) -> str | None:
    """The live page section's build identity, stamped on a hold as
    measured_site (JEG-799 B2). The same function the hold step compares
    the candidate with (fidelity_hold.section_identity): charts by
    snapshot_fetched_at, projections by snapshot date (JEG-807)."""
    if not site_doc:
        return None
    from fidelity_hold import section_identity  # noqa: PLC0415
    return section_identity(site_section(site_doc, source))


def measured_built_at(site_doc: dict | None, source: str) -> str | None:
    """When the live projection section was built, stamped on a red hold so the hold step can tell a rebuilt section
    of the same snapshot from the one measured here (JEG-2152, fidelity_hold.rebuilt_since)."""
    from fidelity_hold import section_built_at  # noqa: PLC0415
    return section_built_at(site_section(site_doc, source))


def site_grains(doc: dict, source: str, ident: Identity | None = None) -> tuple[dict, list[dict]]:
    """{grain: {player_key: cell}} from the chart's native (1-QB) and native_superflex (2-QB) maps."""
    sec = site_section(doc, source)
    top_keys = (doc or {}).get("player_keys") or {}
    combos = sec.get("combos") or {}
    grains: dict[str, dict] = {}
    unresolved = []
    for s, combo in SITE_COMBO.items():
        c = combos.get(combo) or combos.get(f"{combo}_qb1")
        if not c:
            continue
        keys = {**top_keys, **(c.get("player_keys") or {})}
        for field_name, qb in (("native", 1), ("native_superflex", 2)):
            for slug, val in (c.get(field_name) or {}).items():
                if val is None:
                    continue
                key = keys.get(slug)
                if key is None and ident is not None:
                    key = ident.resolve_any(slug)
                if key is None:
                    unresolved.append({"slug": slug, "grain": f"{s}|{qb}", "value": val})
                    continue
                grains.setdefault(f"{s}|{qb}", {})[int(key)] = {"value": float(val), "text": None, "name": slug,
                                                                "pos": None}
    return grains, unresolved


# --------------------------------------------------------------------------
# Comparison (pure)
# --------------------------------------------------------------------------

def decimals(text: str | None) -> int:
    return len(text.split(".", 1)[1]) if text and "." in text else 0


def equal_after_rounding(printed: str, stored: float) -> bool:
    """Exact rule: the stored native equals the number the publisher printed
    (which already carries the publisher's own rounding). Only float storage
    noise is ignored (the stored value is read to 9 decimals); a stored 36.4
    against a printed 36 is a mismatch, not a rounding."""
    try:
        return (Decimal(repr(float(stored))).quantize(Decimal("1e-9"), rounding=ROUND_HALF_UP)
                == Decimal(printed).quantize(Decimal("1e-9")))
    except (InvalidOperation, ValueError):
        return False


def compare(left: dict, right: dict, *, printed: bool) -> dict:
    """Player-by-player comparison of two {grain: {key: cell}} maps.

    printed=True: left carries the publisher's printed text (exact after its
    rounding). printed=False: both are our copies; equal to 1e-9.
    missing = in left, not in right; extra = in right, not in left."""
    out = {"compared": 0, "matched": 0, "mismatches": [], "missing": [], "extra": [], "grains": {}}
    for g in sorted(set(left) | set(right)):
        L, R = left.get(g, {}), right.get(g, {})
        gm = {"left": len(L), "right": len(R), "mismatched": 0, "missing": 0, "extra": 0}
        for k in sorted(L.keys() & R.keys()):
            out["compared"] += 1
            lv, rv = L[k], R[k]
            same = ((equal_after_rounding(lv["text"], rv["value"])
                     or (lv.get("text_alt") is not None and equal_after_rounding(lv["text_alt"], rv["value"])))
                    if printed and lv.get("text") is not None
                    else abs(lv["value"] - rv["value"]) <= 1e-9)
            if same:
                out["matched"] += 1
                continue
            gm["mismatched"] += 1
            out["mismatches"].append({"type": "value_mismatch", "grain": g, "player_key": k,
                                      "name": lv.get("name") or rv.get("name"), "pos": lv.get("pos") or rv.get("pos"),
                                      "left": lv.get("text") if printed and lv.get("text") is not None else lv["value"],
                                      "right": rv["value"], "delta": round(rv["value"] - lv["value"], 6)})
        for k in sorted(L.keys() - R.keys()):
            gm["missing"] += 1
            out["missing"].append({"type": "missing", "grain": g, "player_key": k, "name": L[k].get("name"),
                                   "pos": L[k].get("pos"), "left": L[k].get("text") or L[k]["value"], "right": None})
        for k in sorted(R.keys() - L.keys()):
            gm["extra"] += 1
            out["extra"].append({"type": "extra", "grain": g, "player_key": k, "name": R[k].get("name"),
                                 "pos": R[k].get("pos"), "left": None, "right": R[k]["value"]})
        out["grains"][g] = gm
    return out


def worst_examples(cmp: dict, n: int = EXAMPLES) -> list[dict]:
    """Largest value differences first, then the most valuable missing / extra players."""
    mism = sorted(cmp["mismatches"], key=lambda m: -abs(m["delta"]))
    gone = sorted(cmp["missing"] + cmp["extra"],
                  key=lambda m: -float(m["left"] if m["left"] is not None else m["right"] or 0))
    out, seen = [], set()
    for m in mism[: n // 2 + 1] + gone[: n // 2] + mism[n // 2 + 1:] + gone[n // 2:]:
        ident = (m["type"], m["grain"], m["player_key"])
        if ident not in seen:
            seen.add(ident)
            out.append(m)
        if len(out) >= n:
            break
    return out


def players(items: list[dict]) -> int:
    """Distinct players among per-column entries."""
    return len({m["player_key"] for m in items})


def player_names(items: list[dict]) -> str:
    """The distinct players' names among per-column entries, cut for a summary line."""
    return ", ".join(sorted({m.get("name") or str(m["player_key"]) for m in items}))[:200]


def problem_count(cmp: dict) -> int:
    return len(cmp["mismatches"]) + len(cmp["missing"]) + len(cmp["extra"])


def chart_universe(site_doc: dict | None) -> set[int]:
    """The players the page can show (the chart file's player_keys). A section
    drops a player outside it (pipelines/build_week_history.py notes CBS week 5
    pricing Tyreek Hill, who is not in it)."""
    return {int(v) for v in ((site_doc or {}).get("player_keys") or {}).values() if v is not None}


def exempt_chart_drops(cmp: dict, drops: dict[int, str]) -> list[dict]:
    """Move cmp['missing'] entries for players the chart drops by rule into
    cmp['dropped_by_rule'] (JEG-807) and return them with the rule's reason."""
    if not drops:
        cmp.setdefault("dropped_by_rule", [])
        return []
    kept, moved = [], []
    for m in cmp["missing"]:
        reason = drops.get(m.get("player_key"))
        (moved if reason else kept).append(dict(m, reason=reason) if reason else m)
    cmp["missing"] = kept
    cmp["dropped_by_rule"] = moved
    return moved


def split_universe(cmp: dict, side: str, universe: set[int]) -> list[dict]:
    """Move cmp[side] entries for players outside the page's universe to
    cmp['outside_universe'] and return them grouped one per player."""
    if not universe:
        return []
    keep, out = [], []
    for m in cmp[side]:
        (keep if m["player_key"] in universe else out).append(m)
    cmp[side] = keep
    cmp.setdefault("outside_universe", []).extend(out)
    players: dict[int, dict] = {}
    for m in out:
        p = players.setdefault(m["player_key"], {"player_key": m["player_key"], "name": m.get("name"),
                                                 "pos": m.get("pos"), "values": {}})
        p["values"][m["grain"]] = m["left"] if m["left"] is not None else m["right"]
    return sorted(players.values(), key=lambda p: -max(float(v) for v in p["values"].values()))


def stage(status: str, summary: str, **kw) -> dict:
    return {"status": status, "summary": summary, **kw}


def divergence_items(cmp: dict) -> list[dict]:
    """Every per-player difference of a comparison, typed for the history table."""
    out = list(cmp.get("mismatches", [])) + list(cmp.get("missing", [])) + list(cmp.get("extra", []))
    out += [dict(m, type="outside_universe") for m in cmp.get("outside_universe", [])]
    out += [dict(m, type="list_churn") for m in cmp.get("churn", [])]
    return out


# --------------------------------------------------------------------------
# Publisher reads (discovery + fetch + independent parse)
# --------------------------------------------------------------------------

def article_key(u: str | None) -> str:
    """An article's identity: host + path without date directories. FantasyPros
    serves one article under several /YYYY/MM/ paths (the week-5 chart answers
    identically at /2026/09/ and /2026/10/), so the date part is not identity."""
    if not u:
        return ""
    p = urllib.parse.urlparse(u.strip())
    segs = [s for s in p.path.split("/") if s and not re.fullmatch(r"\d{2}|\d{4}", s)]
    return f"{p.netloc.lower().removeprefix('www.')}/{'/'.join(segs)}"


def sitemap_entries(xml: str) -> list[tuple[str, str | None]]:
    """(loc, lastmod or news publication date) for each <url> of a sitemap."""
    out = []
    for block in re.findall(r"<url>(.*?)</url>", xml or "", re.S):
        loc = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block)
        mod = re.search(r"<(?:lastmod|news:publication_date)>\s*([^<\s]+)\s*<", block)
        if loc:
            out.append((loc.group(1), mod.group(1) if mod else None))
    return out


def chart_week_urls(entries, must: tuple[str, ...]) -> dict[int, tuple[str, str | None]]:
    """Newest trade-chart article per week among sitemap entries."""
    best: dict[int, tuple[str, str | None]] = {}
    for loc, mod in entries:
        low = loc.lower()
        if not all(w in low for w in must):
            continue
        m = re.search(r"week-(\d{1,2})(?!\d)", low)
        if not m:
            continue
        wk = int(m.group(1))
        if wk not in best or (mod or "") >= (best[wk][1] or ""):
            best[wk] = (loc, mod)
    return best


def discover(source: str, fetch: Fetcher, now: datetime, site_week: int | None) -> dict:
    """Publisher articles by week: {week: {"url", "published"}}, plus notes.
    Independent of the ingest's discovery code."""
    found: dict[int, dict] = {}
    notes: list[str] = []
    months = [(now.year, now.month), ((now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12))]
    if source == "usatoday":
        for y, m in months:
            st, xml, _ = fetch.get(f"https://www.gannett-cdn.com/sitemaps/USAT/web/web-sitemap-{y:04d}-{m:02d}.xml")
            if st != 200 or "</urlset>" not in xml:
                notes.append(f"USA Today sitemap {y}-{m:02d}: HTTP {st}{'' if st != 200 else ' (truncated)'}")
                continue
            for wk, (loc, mod) in chart_week_urls(sitemap_entries(xml),
                                                  ("/sports/fantasy/football/", "trade", "chart")).items():
                if wk not in found or (mod or "") >= (found[wk]["published"] or ""):
                    found[wk] = {"url": loc, "published": mod}
    elif source == "fantasypros":
        st, xml, _ = fetch.get("https://www.fantasypros.com/sitemaps/articles-sitemap.php")
        if st == 200:
            for wk, (loc, mod) in chart_week_urls(sitemap_entries(xml), ("fantasy-football-trade-value-chart",)).items():
                found[wk] = {"url": loc, "published": mod}
        else:
            notes.append(f"FantasyPros news sitemap: HTTP {st}")
        if site_week is not None and site_week + 1 not in found:
            for y, m in months:
                url = (f"https://www.fantasypros.com/{y:04d}/{m:02d}/"
                       f"fantasy-football-trade-value-chart-week-{site_week + 1}-{SEASON}/")
                st, _html, _ = fetch.get(url)
                if st == 200:
                    found[site_week + 1] = {"url": url, "published": json_ld_dates(_html).get("datePublished")}
                    break
    elif source == "cbs" and site_week is not None:
        for wk in (site_week, site_week + 1):
            url = f"https://www.cbssports.com/fantasy/football/news/dave-richards-{SEASON}-week-{wk}-trade-chart/"
            st, html, _ = fetch.get(url)
            if st == 200:
                found[wk] = {"url": url, "published": json_ld_dates(html).get("datePublished"), "html": html}
            elif st != 404:
                notes.append(f"CBS week {wk} candidate: HTTP {st}")
    return {"by_week": found, "notes": notes}


FC_API = "https://api.fantasycalc.com/values/current?isDynasty=false&numQbs={qb}&numTeams=12&ppr={ppr}"
FC_PPR = {"std": 0, "half": 0.5, "full": 1}


def read_publisher(source: str, fetch: Fetcher, stored: dict, disc: dict) -> dict:
    """The publisher's current values for the stored week: {rows, url, week, title, dates, notes, error}."""
    if source == "fantasycalc":
        payloads, notes = {}, []
        for s, ppr in FC_PPR.items():
            for qb in (1, 2):
                url = FC_API.format(qb=qb, ppr=ppr)
                st, text, _ = fetch.get(url)
                if st != 200:
                    return {"error": f"FantasyCalc API HTTP {st} for {url}"}
                try:
                    payloads[f"{s}|{qb}"] = json.loads(text)
                except ValueError:
                    return {"error": f"FantasyCalc API answer is not JSON for {url}"}
        rows, notes = read_fantasycalc(payloads)
        return {"rows": rows, "url": "https://api.fantasycalc.com/values/current (12 teams, 1 and 2 QB, 3 scorings)",
                "week": None, "title": None, "dates": {}, "notes": notes, "fetched_at": iso(utcnow())}

    week = stored.get("week")
    found = (disc.get("by_week") or {}).get(week) if week is not None else None
    url = (found or {}).get("url") or stored.get("source_url")
    if not url:
        return {"error": f"no {LABEL[source]} article found for week {week} (discovery and stored rows name none)"}
    html = (found or {}).get("html")
    if html is None:
        st, html, _ = fetch.get(url)
        if st != 200 or not html:
            return {"error": f"{LABEL[source]} article HTTP {st}: {url}", "url": url}
    title, tables = parse_page(html)
    rows, notes = read_tables(source, tables)
    if not rows:
        return {"error": f"no player rows parsed from {url} ({'; '.join(notes) or 'no tables'})", "url": url}
    wk, wk_problem = page_week(url, title)
    return {"rows": rows, "url": url, "discovered_url": (found or {}).get("url"), "week": wk,
            "week_problem": wk_problem, "title": title, "dates": json_ld_dates(html), "notes": notes,
            "fetched_at": iso(utcnow())}


# --------------------------------------------------------------------------
# Stages
# --------------------------------------------------------------------------

def fc_classify(cmp: dict) -> tuple[bool, float, list[dict]]:
    """FantasyCalc movement: (systemic, largest relative move, moves outside the band).

    Individual players move on news (a backup QB named starter jumps 50%), so
    a single large move is shown, not failed. Systemic means more than
    FC_SYSTEMIC_SHARE of the compared values sit outside the band, which
    movement over hours does not produce (measured 2026-10-08: 15 of 1,161
    values outside after 4 h, 1.3%) and a broken save does."""
    worst_rel = 0.0
    outside = []
    for m in cmp["mismatches"]:
        base = abs(float(m["right"])) or 1.0
        rel = abs(m["delta"]) / base
        worst_rel = max(worst_rel, rel)
        if abs(m["delta"]) > max(FC_DRIFT_ABS, FC_DRIFT_REL * base):
            outside.append(m)
    systemic = cmp["compared"] > 0 and len(outside) > FC_SYSTEMIC_SHARE * cmp["compared"]
    return systemic, worst_rel, outside


def fc_list_churn(cmp: dict, left: dict, right: dict) -> list[dict]:
    """FantasyCalc lists ~200 players; as values move, players at the bottom
    enter and leave. Missing / extra players valued at or below the list's
    churn line (the 15th-percentile value of that list, or FC_DRIFT_ABS) are
    movement, not a fidelity fault: moved to cmp['churn'].

    JEG-1630: all six lists share one player set, chosen by the 1-QB value
    (checked live 2026-11-16: 196 players, identical ids in every list). A QB
    at the bottom of the 1-QB list leaves the 2-QB lists too, where his value
    sits far above that list's churn line (Kyler Murray 2026-11-15: 1-QB 18 to
    40, 2-QB 145 to 352), and held FantasyCalc red. So a 2-QB entry is judged
    on the 1-QB list of the same scoring when the player is gone from that
    list as well; a player kept in 1-QB but dropped from 2-QB is not churn."""
    def churn_line(src: dict, grain: str) -> float:
        vals = sorted(c["value"] for c in src.get(grain, {}).values())
        return max(FC_DRIFT_ABS, vals[int(len(vals) * 0.15)] if vals else 0)

    churn = []
    for side, src, other in (("missing", left, right), ("extra", right, left)):
        keep = []
        for m in cmp[side]:
            grain = m["grain"]
            v = float(m["left"] if m["left"] is not None else m["right"])
            scoring, _, qb = grain.partition("|")
            one_qb = f"{scoring}|1"
            cell = src.get(one_qb, {}).get(m["player_key"])
            if qb != "1" and cell is not None and m["player_key"] not in other.get(one_qb, {}):
                grain, v = one_qb, float(cell["value"])
            (churn if v <= churn_line(src, grain) else keep).append(m)
        cmp[side] = keep
    cmp["churn"] = churn
    return churn


def fc_grain_check(left: dict, right: dict, *, bake_age_s: float | None = None) -> list[str]:
    """Column-swap cross-check: each stored FantasyCalc list must be closest to
    the live list of the same scoring and QB setting (sum of absolute
    differences over shared players).

    JEG-705: FantasyCalc's scoring gap (~0.5-1.5% of value) is smaller than
    the intraday crowd drift after ~2 hours, so this check only runs on fresh
    bakes where drift cannot exceed the gap. On a stale bake, drift makes
    stored "full" appear closer to live "half" than to live "full", producing
    false-positive column-swap reds."""
    if bake_age_s is not None and bake_age_s > FC_GRAIN_CHECK_MAX_AGE_S:
        return []
    # JEG-807 (2026-10-22): a swap is mutual. Two stored columns exchanged at
    # save time put stored A nearest live B AND stored B nearest live A. One
    # live list moving on its own (pulse 09:40Z: the std lists moved ~1% since
    # the 08:05Z save while full and half matched it exactly) puts stored std
    # nearest live half, but stored half stays nearest live half; that is
    # drift larger than the scoring gap, not a swap, and it held FantasyCalc
    # red with every full/half value equal.
    nearest, dist_of = {}, {}
    for g, R in right.items():
        dist = {}
        for g2, L in left.items():
            shared = R.keys() & L.keys()
            if len(shared) >= 20:
                dist[g2] = sum(abs(R[k]["value"] - L[k]["value"]) for k in shared) / len(shared)
        if dist:
            nearest[g], dist_of[g] = min(dist, key=dist.get), dist
    # JEG-920: detect cycles of any length >= 2, not only mutual (2-cycle)
    # swaps.  A save-time column mix-up can be any permutation; a 3-cycle
    # (stored full→live half, stored half→live std, stored std→live full) is
    # just as real as a pair swap.  Walk the nearest map from each displaced
    # column; if the chain closes back to the start, every column on the cycle
    # is swapped.  The FC_SWAP_RATIO gate still applies per column.
    on_cycle: set[str] = set()
    visited: set[str] = set()
    for start in nearest:
        if start in visited or nearest[start] == start:
            continue
        # Walk the chain from `start`
        chain = [start]
        cur = nearest[start]
        # JEG-979: stop on any column already on this chain, not only `start`.
        # A chain can end on a column nearest itself (stored std -> live half,
        # half -> half) or run into a cycle that excludes `start` (a -> b -> c
        # -> b); checking only `start` never ended the walk (unbounded memory).
        while cur not in chain and cur not in visited and cur in nearest:
            chain.append(cur)
            cur = nearest[cur]
        if cur in chain:
            loop = chain[chain.index(cur):]
            if len(loop) >= 2:
                on_cycle.update(loop)
        visited.update(chain)

    problems = []
    for g in sorted(on_cycle):
        n = nearest[g]
        dist = dist_of[g]
        if dist.get(g, float("inf")) > FC_SWAP_RATIO * dist[n]:
            problems.append(f"stored {g} list is closest to the live {n} list "
                            f"(mean |diff| {dist[n]:.0f} vs {dist.get(g, float('nan')):.0f})")
    return problems


def stage_publisher(source: str, pub: dict, stored: dict, ident: Identity, now: datetime,
                    universe: set[int] | frozenset = frozenset()) -> tuple[dict, dict]:
    """Stage 1. Returns (stage dict, comparison)."""
    if pub.get("error"):
        return stage("unknown", f"publisher not read: {pub['error']}", url=pub.get("url")), {}
    if not stored.get("bake"):
        return stage("red", f"no stored {LABEL[source]} rows for season {SEASON}"), {}
    left, unresolved = publisher_grains(pub["rows"], ident)
    right = stored["grains"]
    cmp = compare(left, right, printed=True)
    outside = split_universe(cmp, "missing", universe)
    churn = fc_list_churn(cmp, left, right) if source == "fantasycalc" else []
    bake = stored["bake"]
    saved_at = bake["saved_at"]
    bake_age_s = (now - saved_at).total_seconds() if saved_at and now else None
    swapped = fc_grain_check(left, right, bake_age_s=bake_age_s) if source == "fantasycalc" else []
    n_bad = problem_count(cmp)
    reasons, status = [], "green"
    if swapped:
        status = "red"
        reasons.append("column check: " + "; ".join(swapped))
    revised = parse_ts((pub.get("dates") or {}).get("dateModified"))
    if source == "fantasycalc":
        systemic, rel, out_band = fc_classify(cmp)
        if cmp["missing"] or cmp["extra"] or systemic:
            status = "red"
            reasons.append(f"{len(cmp['mismatches'])} values differ, {len(out_band)} outside the movement band"
                           f"{' (systemic: more than ' + format(FC_SYSTEMIC_SHARE, '.0%') + ' of values)' if systemic else ''}; "
                           f"{players(cmp['missing'])} live players not stored, {players(cmp['extra'])} stored players not "
                           "live (above the list's churn line)")
        elif cmp["mismatches"]:
            status = worst(status, "amber")
            reasons.append(f"{len(cmp['mismatches'])} of {cmp['compared']} values moved since the save at "
                           f"{iso(saved_at)} (largest {rel:.0%}; {len(out_band)} outside the "
                           f"max({FC_DRIFT_REL:.0%}, {FC_DRIFT_ABS}) band: "
                           f"{', '.join(sorted({m['name'] for m in out_band}))[:200] or 'none'})")
        if churn:
            reasons.append(f"{len({m['player_key'] for m in churn})} players entered or left the bottom of the list "
                           "since the save (churn)")
    elif n_bad:
        after_save = revised and saved_at and revised > saved_at
        # JEG-667: when all values match and the discrepancy is just a few
        # missing/extra players (not value mismatches), downgrade to amber.
        # A single unresolved name or a player the universe excludes should
        # not hold the entire source when no values are wrong.
        values_ok = len(cmp["mismatches"]) == 0
        small_roster_gap = (players(cmp["missing"]) + players(cmp["extra"])) <= 2
        if values_ok and small_roster_gap:
            status = worst(status, "amber")
            reasons.insert(0, f"0 value mismatches, {players(cmp['missing'])} publisher players not "
                              f"stored, {players(cmp['extra'])} stored players not on the page "
                              "(small roster gap, values intact: amber)")
        elif after_save and (now - revised) <= timedelta(hours=GRACE_HOURS):
            status = worst(status, "amber")
            reasons.append(f"update available: the publisher revised the page at {iso(revised)}, after the "
                           f"save at {iso(saved_at)} (a newer article version, not bad data; stale after "
                           f"{GRACE_HOURS} h)")
        else:
            status = "red"
            if after_save:
                reasons.append(f"stale: the publisher revised the page at {iso(revised)}, after the save at "
                               f"{iso(saved_at)}, and the revision is still not stored after {GRACE_HOURS} h")
            reasons.insert(0, f"{len(cmp['mismatches'])} value mismatches, {players(cmp['missing'])} publisher players not "
                              f"stored, {players(cmp['extra'])} stored players not on the page")
    if source != "fantasycalc":
        if pub.get("week_problem"):
            status = "red"
            reasons.append(f"page week unclear: {pub['week_problem']}")
        elif pub.get("week") is not None and pub["week"] != stored.get("week"):
            status = "red"
            reasons.append(f"page is week {pub['week']}, stored rows are week {stored.get('week')}")
        stored_url = bake.get("source_url")
        if bake.get("source_urls"):
            status = "red"
            reasons.append(f"stored bake names {len(bake['source_urls'])} different articles")
        disc_url = pub.get("discovered_url")
        if disc_url and stored_url and article_key(disc_url) != article_key(stored_url):
            status = "red"
            reasons.append(f"independent discovery found {disc_url}; stored rows name {stored_url}")
    if outside:
        status = worst(status, "amber")
        reasons.append(f"{len(outside)} publisher players are not stored because the page's player universe excludes "
                       f"them ({', '.join(p['name'] for p in outside[:5])}{', ...' if len(outside) > 5 else ''})")
    if unresolved:
        status = worst(status, "amber")
        reasons.append(f"{len(unresolved)} publisher names do not resolve to a canonical player")
    if pub.get("notes"):
        reasons.append("parse notes: " + "; ".join(pub["notes"]))
    counts = {"publisher_players": len({k for g in left.values() for k in g}),
              "stored_players": len({k for g in right.values() for k in g}),
              "compared": cmp["compared"], "matched": cmp["matched"], "mismatched": len(cmp["mismatches"]),
              "missing_in_stored": players(cmp["missing"]), "extra_in_stored": players(cmp["extra"]),
              "outside_universe": len(outside), "list_churn": len({m["player_key"] for m in churn}),
              "unresolved_names": len(unresolved)}
    summary = (f"{cmp['matched']}/{cmp['compared']} values match exactly across {len(cmp['grains'])} columns"
               + (f"; {'; '.join(reasons)}" if reasons else ""))
    return stage(status, summary, counts=counts, url=pub.get("url"), page_week=pub.get("week"),
                 page_modified=(pub.get("dates") or {}).get("dateModified"),
                 bake_id=bake.get("bake_id"), bake_saved_at=iso(saved_at), grains=cmp["grains"],
                 examples=worst_examples(cmp), outside_universe=outside[:EXAMPLES * 3],
                 unresolved=unresolved[:EXAMPLES]), dict(cmp, left_grains=left, right_grains=right)


def chart_bake(bakes: list[dict], imported_at: datetime | None) -> dict | None:
    """The bake the chart was built from: the newest saved at or before the chart's import."""
    if not bakes:
        return None
    if imported_at is None:
        return bakes[-1]
    eligible = [b for b in bakes if b["saved_at"] and b["saved_at"] <= imported_at]
    return eligible[-1] if eligible else None


def stage_chart(source: str, site_doc: dict | None, site_error: str | None, store, ident: Identity,
                stored: dict) -> tuple[dict, dict]:
    """Stage 2. Returns (stage dict, comparison)."""
    if site_doc is None:
        return stage("unknown", f"live chart not read: {site_error}"), {}
    meta = site_meta(site_doc, source)
    if not site_section(site_doc, source):
        return stage("red", f"{LABEL[source]} is not in the live chart file"), {}
    week = meta["week"]
    if week is None:
        return stage("red", "live chart section names no week"), {}
    bakes = stored["bakes"] if week == stored.get("week") else group_bakes(store.rows(source, week))
    imported_at = parse_ts(meta["imported_at"])
    bake = chart_bake(bakes, imported_at)
    if bake is None:
        return stage("red", f"no stored bake for week {week} saved before the chart's import at {meta['imported_at']}"), {}
    stored_g, _bad = stored_grains(source, bake["rows"], ident)
    chart_g, unresolved = site_grains(site_doc, source, ident)
    cmp = compare(stored_g, chart_g, printed=False)
    outside = split_universe(cmp, "missing", chart_universe(site_doc))
    n_bad = problem_count(cmp)
    status = "red" if n_bad or unresolved else "green"
    reasons = []
    if n_bad:
        reasons.append(f"{len(cmp['mismatches'])} chart values differ from the stored bake, "
                       f"{players(cmp['missing'])} stored players not on the chart, {players(cmp['extra'])} chart players not stored")
    # JEG-667: when a newer bake exists and the chart-vs-stored gap is only
    # value mismatches (no missing/extra players), the chart is stale rather
    # than wrong.  The next chain run rebuilds from the newer bake.  Holding
    # here blocks the very build that would cure the staleness.
    latest_bake = stored.get("bake")
    has_newer_bake = (latest_bake and bake and latest_bake["bake_id"] != bake["bake_id"]
                      and (latest_bake.get("saved_at") or datetime.min.replace(tzinfo=timezone.utc))
                      > (bake.get("saved_at") or datetime.min.replace(tzinfo=timezone.utc)))
    only_value_drift = (len(cmp["mismatches"]) > 0
                        and players(cmp["missing"]) == 0
                        and players(cmp["extra"]) == 0)
    if status == "red" and has_newer_bake and only_value_drift:
        status = "amber"
        reasons.append("chart is stale (newer stored bake exists); the next chain build will cure this")
    if unresolved:
        reasons.append(f"{len(unresolved)} chart names have no player key")
    if outside:
        status = worst(status, "amber")
        reasons.append(f"{len(outside)} stored players are left off the chart because the page's player universe "
                       f"excludes them ({', '.join(p['name'] or str(p['player_key']) for p in outside[:5])}"
                       f"{', ...' if len(outside) > 5 else ''})")
    latest = stored.get("bake")
    floor = datetime.min.replace(tzinfo=timezone.utc)
    newer = latest if latest and latest["bake_id"] != bake["bake_id"] and (
        (stored.get("week") or 0) > week or (latest["saved_at"] or floor) > (bake["saved_at"] or floor)) else None
    behind = None
    if newer:
        newer_g, _ = stored_grains(source, newer["rows"], ident)
        diff = compare(stored_g, newer_g, printed=False)
        if problem_count(diff) or stored.get("week") != week:
            behind = {"bake_id": newer["bake_id"], "saved_at": iso(newer["saved_at"]),
                      "pulled_at": iso(newer.get("pulled_at")), "week": stored.get("week"),
                      "changed_values": len(diff["mismatches"]), "added": len(diff["extra"]),
                      "dropped": len(diff["missing"])}
            status = worst(status, "amber")
            reasons.append(f"newer stored bake {newer['bake_id']} (week {stored.get('week')}, saved "
                           f"{iso(newer['saved_at'])}) is not on the chart yet: {behind['changed_values']} values "
                           f"changed, {behind['added']} added, {behind['dropped']} dropped")
    counts = {"chart_players": len({k for g in chart_g.values() for k in g}),
              "stored_players": len({k for g in stored_g.values() for k in g}),
              "compared": cmp["compared"], "matched": cmp["matched"], "mismatched": len(cmp["mismatches"]),
              "missing_on_chart": players(cmp["missing"]), "extra_on_chart": players(cmp["extra"]),
              "outside_universe": len(outside), "unresolved_names": len(unresolved)}
    summary = (f"{cmp['matched']}/{cmp['compared']} chart values equal stored bake {bake['bake_id']}"
               + (f"; {'; '.join(reasons)}" if reasons else ""))
    return stage(status, summary, counts=counts, chart_week=week, chart_imported_at=meta["imported_at"],
                 bake_id=bake["bake_id"], bake_saved_at=iso(bake["saved_at"]), behind=behind, grains=cmp["grains"],
                 examples=worst_examples(cmp), outside_universe=outside[:EXAMPLES * 3],
                 unresolved=unresolved[:EXAMPLES]), dict(cmp, left_grains=stored_g, right_grains=chart_g)


def stage_freshness(source: str, site_doc: dict | None, disc: dict, stored: dict, now: datetime) -> dict:
    """Stage 3."""
    if site_doc is None:
        return stage("unknown", "live chart not read")
    week = site_meta(site_doc, source)["week"]
    if week is None:
        return stage("unknown", "live chart names no week")
    if source == "fantasycalc":
        from nfl_week import content_week, content_week_start  # noqa: PLC0415
        cw = content_week(now.date())
        if cw <= week:
            return stage("green", f"chart shows week {week}; content week is {cw}", chart_week=week, publisher_week=cw)
        opened = datetime.combine(content_week_start(cw), datetime.min.time(), timezone.utc) + timedelta(hours=12)
        age = (now - opened).total_seconds() / 3600
        st = "red" if age > NEW_WEEK_GRACE_HOURS else "amber"
        return stage(st, f"content week {cw} opened {age:.0f} h ago; chart still shows FantasyCalc week {week}",
                     chart_week=week, publisher_week=cw)
    by_week = disc.get("by_week") or {}
    newer = {w: v for w, v in by_week.items() if w > week}
    notes = disc.get("notes") or []
    if not newer:
        st = "unknown" if notes and not by_week else "green"
        msg = (f"publisher has no newer week than the chart's week {week}" if st == "green"
               else f"publisher discovery failed: {'; '.join(notes)}")
        return stage(st, msg, chart_week=week, publisher_week=max(by_week) if by_week else None, notes=notes)
    top = max(newer)
    pub_at = parse_ts(newer[top].get("published"))
    age = (now - pub_at).total_seconds() / 3600 if pub_at else None
    st = "red" if age is not None and age > NEW_WEEK_GRACE_HOURS else "amber"
    stored_caught_up = (stored.get("week") or 0) >= top
    # JEG-676: when the stored rows already have the publisher's week, the chart lags only because the
    # chain has not published; the next build serves fresh data. Red here would hold the source, strip it
    # from the build that would cure it, and deadlock publishing (every source at once on a new week).
    if stored_caught_up:
        st = "amber"
    stored_note = (f"; stored rows already have week {stored.get('week')}" if stored_caught_up
                   else "; not stored yet")
    return stage(st, f"publisher posted week {top} ({newer[top]['url']}"
                     f"{', ' + format(age, '.0f') + ' h ago' if age is not None else ', time unknown'}); "
                     f"chart shows week {week}{stored_note}",
                 chart_week=week, publisher_week=top, publisher_url=newer[top]["url"], notes=notes)


# --------------------------------------------------------------------------
# Stage 5: scrape-validity signals (Jeremy 2026-10-09: sudden count drops and
# rank inversions are signals that the scrape may have missed the mark; the
# adjustment-fit signals were retired with the fit, JEG-539)
# --------------------------------------------------------------------------

SITE_HISTORY = SITE + "assets/history/week-{week}.json"
RANK_GUARD_PATHS = ("output/rank-guard.json", "dist/modules/rank-guard.json")
RANK_GUARD_URL = SITE + "modules/rank-guard.json"
POSITIONS = ("QB", "RB", "WR", "TE")


def load_json_any(paths, url, fetch: Fetcher | None, what: str):
    """(doc, where) from the first local path, else the live URL, else (None, why)."""
    for p in paths:
        f = ROOT / p
        if f.is_file():
            try:
                return json.loads(f.read_text(encoding="utf-8")), str(p)
            except ValueError:
                return None, f"{p} is not valid JSON"
    if url and fetch:
        st, text, _ = fetch.get(url)
        if st == 200:
            try:
                return json.loads(text), url
            except ValueError:
                return None, f"{url} is not valid JSON"
    return None, f"not yet available: no {what} is published"


def load_extras(fetch: Fetcher, site_doc: dict | None, now: datetime, store=None) -> dict:
    """Inputs of the scrape-validity stage, read once per run."""
    from nfl_week import content_week  # noqa: PLC0415
    extras = {"history": {}}
    extras["rank_guard"], extras["rank_guard_where"] = load_json_any(
        RANK_GUARD_PATHS, RANK_GUARD_URL, fetch, "JEG-482 rank-guard report (rank-guard.json)")
    weeks = {content_week(now.date()) - 1}
    for src in TRADE_CHARTS:
        w = site_meta(site_doc, src)["week"] if site_doc else None
        if w:
            weeks.add(w - 1)
    for w in sorted(x for x in weeks if x and x > 0):
        extras["history"][w], _ = load_json_any((), SITE_HISTORY.format(week=w), fetch, f"week {w} history")
    # JEG-807: players.json data for deriving sentinel bands from other projection sources.
    extras["players_data"] = _load_players_data(store)
    return extras


def _load_players_data(store) -> list | None:
    """Load the players list from the store for sentinel band derivation.

    Returns the list of player dicts, or None if unavailable.
    """
    try:
        doc = store.players() if store else None
        if doc is None:
            doc = json.loads(PLAYERS_FIXTURE.read_text(encoding="utf-8")) if PLAYERS_FIXTURE.exists() else None
        if doc is None:
            return None
        return doc.get("players") if isinstance(doc, dict) else doc
    except (OSError, ValueError):
        return None


def count_by_position(grain: dict, ident: Identity) -> dict[str, int]:
    out = {p: 0 for p in POSITIONS}
    for k, cell in grain.items():
        pos = (ident.pos(k) or cell.get("pos") or "").upper()
        if pos in out:
            out[pos] += 1
    return out


def history_counts(doc: dict | None, source: str, ident: Identity,
                   universe: set[int] | None = None) -> dict[str, int] | None:
    entry = ((doc or {}).get("sources") or {}).get(source) or {}
    natives = entry.get("natives") or {}
    if natives:  # published charts: {scoring: {player_key: native}}
        scoring = next((k for k in natives if "half" in k), next(iter(natives)))
        keys = natives[scoring]
    else:        # projection sources: {"ppg": {player_key: ...}}
        keys = entry.get("ppg") or {}
    if not keys:
        return None
    return count_by_position({int(k): {} for k in keys if not universe or int(k) in universe}, ident)


def rank_guard_inversions(doc: dict | None, source: str) -> int | None:
    """Total inversions reported for a source, whatever the nesting (the
    JEG-482 report's schema is not fixed yet): every integer under a key named
    'inversions' inside the source's entry. None when the source is absent."""
    if not isinstance(doc, dict):
        return None
    srcs = doc.get("sources", doc)
    if isinstance(srcs, dict):
        entry = srcs.get(source)
    elif isinstance(srcs, list):
        entry = [e for e in srcs if isinstance(e, dict) and e.get("source") == source] or None
    else:
        entry = None
    if entry is None:
        return None

    def walk(x):
        if isinstance(x, dict):
            return sum((v if k == "inversions" and isinstance(v, int) else walk(v)) for k, v in x.items())
        if isinstance(x, list):
            return sum(walk(v) for v in x)
        return 0
    return walk(entry)


# JEG-592 (class of JEG-555): a projection source can print a self-consistent but wrong number (Razzball's
# Lamar Jackson 7.1 and Mahomes 10.5 against ESPN/CBS 20 to 23), which every transport check passes because
# publisher, stored row and chart all agree. Sentinels pin an expected half-PPR per-game band for stars
# (the three scorings differ only for RB/WR/TE and only by points per catch, so one band at 1/2 PPR is
# checked). A sentinel the chart carries outside its band is red and holds the source; a sentinel the chart
# does not carry is not a fault (the bake's outlier guard, JEG-555, dropped a number on purpose; it is off
# since JEG-2190, so a star far below the others is on the chart and is judged here).
#
# JEG-807 (2026-10-22, Jeremy decision): derive the floor and ceiling from the OTHER current projection
# sources' half-PPR per-game value for the same sentinel player, instead of fixed constants. Razzball QBs
# run about 0.83x ESPN as a systematic model difference (stdev 0.10); Mahomes at 0.72x is not an outlier.
# The fixed 15.0 floor (set 2026-10-12) held Razzball when the number was correct. The floor is
# SENTINEL_LOW_RATIO times the mean of the other projection sources; the ceiling is SENTINEL_HIGH_RATIO times
# the highest of them. When no other source has a value for the player, the fallback band is used.
#
# The ceiling used the mean until 2026-12-28, when Razzball's low Allen (17.5, ESPN 24.78) set it at 31.71 and
# held all of CBS for a real 31.75. A number is too high only when it is far above every other source.
#
# SENTINEL_LOW_RATIO = 0.55: Mahomes 13.7 / mean(ESPN 19.22, CBS 22.65) = 0.655, passes with margin.
# Catches: value 0, column shifts (280 total points in a PPG field), wrong player.
# Rejected: 0.70 (the original bug: Mahomes fails), 0.65 (13.7/20.9 = 0.655, too close to the edge),
# 0.50 (looser than needed, weakens detection of real scrape errors).
SENTINEL_LOW_RATIO = 0.55
SENTINEL_HIGH_RATIO = 1.50

# The projection source fields in players.json that carry half-PPR per-game values.
_PROJECTION_PPG_FIELDS = {"espn": "espn_ppg", "cbsros": "cbsros_ppg", "razzball": "rz_ppg"}

SENTINEL_PLAYERS = (
    ("Josh Allen", "QB"),
    ("Lamar Jackson", "QB"),
    ("Patrick Mahomes", "QB"),
    ("Jahmyr Gibbs", "RB"),
    ("Puka Nacua", "WR"),
    ("Brock Bowers", "TE"),
)

# JEG-1630 (2026-11-13): a sentinel the injury feed lists as out for weeks is not a scrape error when a
# source prices him BELOW his band. ESPN projects 0 rest of season for Lamar Jackson (IR, thumb) and Puka
# Nacua (IR, knee) and CBS ROS prices Lamar at 10.1/g over the games he has left; each source printed the
# number it means (publisher_vs_stored matched every value), and the engine already handles an ESPN zero
# (espn_status "ineligible", JEG-496). The band only says how a healthy star should look, so a below-band
# value for an injured sentinel is excused (listed in signals, never silently dropped). An above-band value
# still holds (a column shift is not explained by an injury), and a healthy star at 0 still holds.
# Statuses are players.json's Sleeper fields (bake_players ROSTER_FIELDS); Questionable and Doubtful are
# one-week tags that do not move a rest-of-season number, so they are not excused.
SENTINEL_EXCUSED_INJURY = frozenset({"IR", "PUP", "Out", "Sus", "NA", "DNR", "COV", "NFI"})
SENTINEL_EXCUSED_ROSTER = frozenset({"injured_reserve"})

# Used when no other projection source has a value for the sentinel player.
SENTINEL_FALLBACK_BANDS = {
    "Josh Allen":     (17.0, 30.0),
    "Lamar Jackson":  (16.0, 30.0),
    "Patrick Mahomes": (15.0, 28.0),
    "Jahmyr Gibbs":   (15.0, 30.0),
    "Puka Nacua":     (12.0, 24.0),
    "Brock Bowers":   (8.5, 18.0),
}


def _derive_sentinel_band(name: str, source: str, players_data: list | None) -> tuple[float, float] | None:
    """Derive the sentinel band for *name* from the OTHER projection sources' half-PPR PPG.

    Returns (lo, hi) or None when no other source has data for this player.
    """
    if not players_data:
        return None
    # Find the player row in players.json (by name match).
    row = None
    for p in players_data:
        if (p.get("name") or p.get("full_name", "")) == name:
            row = p
            break
    if row is None:
        return None
    # Gather half_ppr per-game values from other projection sources.
    values = []
    for src, field in _PROJECTION_PPG_FIELDS.items():
        if src == source:
            continue
        ppg = row.get(field)
        if ppg is None:
            continue
        # ppg is a dict like {"standard": 19.22, "half_ppr": 19.22, "ppr": 19.22}
        if isinstance(ppg, dict):
            v = ppg.get("half_ppr")
        else:
            v = ppg
        if v is not None and float(v) > 0:
            values.append(float(v))
    if not values:
        return None
    reference = sum(values) / len(values)
    return (round(reference * SENTINEL_LOW_RATIO, 2), round(max(values) * SENTINEL_HIGH_RATIO, 2))


def _sentinel_injury(name: str, players_data: list | None) -> str | None:
    """The injury tag that excuses a below-band sentinel (JEG-1630), or None.

    Read from players.json's Sleeper fields; a player whose row is missing or
    carries no excusing status is treated as healthy (fail closed: held)."""
    for p in players_data or ():
        if (p.get("name") or p.get("full_name", "")) == name:
            inj, roster = p.get("injury_status"), p.get("roster_status")
            if inj in SENTINEL_EXCUSED_INJURY:
                return str(inj)
            if roster in SENTINEL_EXCUSED_ROSTER:
                return str(p.get("roster_status_label") or roster)
            return None
    return None


def sentinel_failures(source: str, chart: dict | None, ident: Identity,
                      players_data: list | None = None, excused: list | None = None) -> list[dict]:
    """Sentinel players whose chart per-game value (1/2 PPR) is outside the expected band.

    JEG-807: bands are derived from other projection sources' values when available;
    falls back to SENTINEL_FALLBACK_BANDS when players_data is missing or the player
    has no coverage from other sources.

    JEG-1630: a value BELOW the band for a sentinel players.json lists as out
    (SENTINEL_EXCUSED_INJURY / SENTINEL_EXCUSED_ROSTER) is not a failure; it is
    appended to *excused* (when given) with the injury tag.
    """
    if source not in PROJECTIONS or not chart:
        return []
    grain = chart.get("half|1") or {}
    out = []
    for name, pos in SENTINEL_PLAYERS:
        key, _ = ident.resolve(name, pos)
        cell = grain.get(key) if key is not None else None
        if cell is None:
            continue
        value = float(cell["value"])
        derived = _derive_sentinel_band(name, source, players_data)
        if derived is not None:
            lo, hi = derived
            band_source = "derived"
        else:
            fb = SENTINEL_FALLBACK_BANDS.get(name)
            if fb is None:
                continue
            lo, hi = fb
            band_source = "fallback"
        if not lo <= value <= hi:
            row = {"name": name, "pos": pos, "value": value, "expected": [lo, hi],
                   "band_source": band_source}
            injury = _sentinel_injury(name, players_data) if value < lo else None
            if injury is not None:
                if excused is not None:
                    excused.append({**row, "injury": injury})
                continue
            out.append(row)
    return out


def stage_scrape_validity(source: str, extras: dict, ident: Identity, *, publisher: dict | None,
                          stored: dict | None, chart: dict | None, chart_week: int | None, now: datetime,
                          universe: set[int] | None = None, held_off: list[dict] | None = None) -> dict:
    """Signals that a scrape may have missed: sudden player-count drops per
    position (vs the prior week) and published-rank
    inversions (JEG-482). Absences from a fully loaded chart mean 0 by design;
    the absences that may be processing errors (on the publisher page, not
    stored; stored, not on the chart) are stages 1 and 2.
    held_off: stage 2's dropped_by_rule, the players our own rule leaves off the chart. One the save still lists is
    counted as on the chart: the site chose to leave them off, the scrape lost nothing (JEG-2368)."""
    from nfl_week import content_week  # noqa: PLC0415
    status, reasons, signals = "green", [], {}
    g = "half|1"
    on_chart = (chart or {}).get(g, {})
    ours = {m["player_key"]: m for m in held_off or [] if m.get("grain") == g
            and m["player_key"] in (stored or {}).get(g, {}) and m["player_key"] not in on_chart}
    counts = {"publisher": count_by_position((publisher or {}).get(g, {}), ident) if publisher else None,
              "stored": count_by_position((stored or {}).get(g, {}), ident) if stored else None,
              "chart": count_by_position({**on_chart, **ours}, ident) if chart else None}
    signals["held_off_counted"] = len(ours)
    prior_week = (chart_week - 1) if chart_week else content_week(now.date()) - 1
    prior_doc = extras.get("history", {}).get(prior_week)
    counts["prior_week"] = history_counts(prior_doc, source, ident)
    # The chart shows only the page's player universe; compare it with last
    # week's players inside the same universe (projection weeks keep every
    # stored player, the chart drops those outside it).
    counts["prior_week_in_universe"] = history_counts(prior_doc, source, ident, universe) if universe else None
    signals["position_counts"] = {"week_compared": prior_week, **counts}
    drops = []
    if counts["prior_week"]:
        for side in ("stored", "chart"):
            prior = (counts["prior_week_in_universe"] if side == "chart" and counts["prior_week_in_universe"]
                     else counts["prior_week"])
            for pos, n in (counts.get(side) or {}).items():
                base = prior.get(pos) or 0
                if base >= 5 and n < DROP_AMBER * base:
                    sev = "red" if n < DROP_RED * base else "amber"
                    listed = (counts.get("publisher") or {}).get(pos) if counts.get("publisher") else None
                    why = None
                    if sev == "red" and listed is None:
                        sev, why = "amber", "publisher list not read: drop unconfirmed"
                    elif sev == "red" and listed < DROP_RED * base:
                        sev, why = "amber", f"the publisher's own list dropped too ({listed})"
                    drops.append({"side": side, "position": pos, "now": n, "prior_week": base, "severity": sev,
                                  **({"note": why} if why else {})})
                    status = worst(status, sev)
        if drops:
            reasons.append("player count dropped vs week " + str(prior_week) + ": " + ", ".join(
                f"{d['side']} {d['position']} {d['prior_week']}->{d['now']}" + (f" ({d['note']})" if d.get("note") else "")
                for d in drops))
    else:
        reasons.append(f"no week {prior_week} history to compare position counts with")
    signals["count_drops"] = drops

    inv = rank_guard_inversions(extras.get("rank_guard"), source)
    signals["rank_inversions"] = inv
    if extras.get("rank_guard") is None:
        reasons.append(f"rank guard: {extras.get('rank_guard_where')}")
    elif inv:
        status = "red"
        reasons.append(f"rank guard: {inv} published-rank inversions (JEG-482)")
    excused: list[dict] = []
    bad = sentinel_failures(source, chart, ident, players_data=extras.get("players_data"), excused=excused)
    signals["sentinel_failures"] = bad
    signals["sentinel_excused"] = excused
    if excused:
        reasons.append("sentinel below band but listed injured, not held (JEG-1630): " + ", ".join(
            f"{e['name']} {e['value']:g} ({e['injury']})" for e in excused))
    if bad:
        # JEG-2381 (Jeremy, 2027-01-01): a low Razzball number counts (JEG-2190), so one star it cuts labels Razzball
        # and does not hold it for everyone. Two or more stars, a 0 or a number too high is a broken feed: red.
        one_low = source == "razzball" and len(bad) == 1 and 0 < bad[0]["value"] < bad[0]["expected"][0]
        if one_low:
            signals["low_star"] = {"name": bad[0]["name"], "band_source": bad[0]["band_source"]}
        status = worst(status, "amber" if one_low else "red")
        reasons.append("sentinel players outside their per-game band (JEG-592): " + ", ".join(
            f"{b['name']} {b['value']:g} (expected {b['expected'][0]:g} to {b['expected'][1]:g})" for b in bad))
    signals["note"] = ("a player absent from a fully loaded chart means 0 by design; absences that may be "
                       "processing errors are flagged in publisher_vs_stored and stored_vs_chart")
    flagged = [r for r in reasons if not r.startswith(("no week", "rank guard: not yet"))]
    summary = ("; ".join(flagged) if flagged else "no scrape-validity signal") + (
        "; " + "; ".join(r for r in reasons if r not in flagged) if len(flagged) != len(reasons) else "")
    return stage(status, summary, signals=signals)


def load_value_check(paths=VALUE_CHECK_PATHS, url: str | None = VALUE_CHECK_URL, fetch: Fetcher | None = None):
    """The JEG-479 report, or (None, why)."""
    for p in paths:
        f = ROOT / p
        if f.is_file():
            try:
                return json.loads(f.read_text(encoding="utf-8")), str(p)
            except ValueError:
                return None, f"{p} is not valid JSON"
    if url and fetch:
        st, text, _ = fetch.get(url)
        if st == 200:
            try:
                return json.loads(text), url
            except ValueError:
                return None, f"{url} is not valid JSON"
    return None, "not yet available: no JEG-479 value-check report is published (value-check.json)"


def stage_reference(source: str, report: dict | None, where: str) -> dict:
    """Stage 4."""
    if report is None:
        return stage("n/a", where)
    entry = (report.get("sources") or {}).get(source)
    if entry is None:
        return stage("n/a", f"{where}: report does not cover {source}", report_generated_at=report.get("generated_at"))
    if entry.get("status") == "disagree":
        series = entry.get("disagreeing_series") or []
        ex = [e for k in series for e in ((report.get("series") or {}).get(k) or {}).get("examples", [])][:EXAMPLES]
        return stage("red", f"engine and Python reference disagree on {', '.join(series) or source}",
                     report_generated_at=report.get("generated_at"), examples=ex)
    return stage("green", f"engine and Python reference agree ({report.get('values_compared', '?')} values compared "
                          f"in the whole report)", report_generated_at=report.get("generated_at"))


# --------------------------------------------------------------------------
# Projection sources (ESPN, CBS rest of season, Razzball)
# --------------------------------------------------------------------------
#
# Same four stages. Differences from the trade charts: a stored "bake" is a
# snapshot date (one row per player per day, all scorings in columns); the
# publisher reader and the unit conversions live in pipelines/fidelity_sources/
# <source>.py (contract in its __init__); the chart compares per-game values
# printed to the module's CHART_DECIMALS; and, because ESPN and CBS print no
# update time, "the publisher changed after our save" is read from the change
# probe (public.source_probe_state: last fingerprint != acknowledged one).

def projection_module(source: str):
    import importlib  # noqa: PLC0415
    return importlib.import_module(f"fidelity_sources.{source}")


def written_at(row: dict) -> datetime | None:
    """When a stored row's values were last written. `_written_at` is a column
    default, so an upsert re-save of the same date never moves it; the save's
    own `pulled_at` does (GAP-RAZZBALL-CHART-BEHIND-STORED: the 03:25 re-save
    read as 23:25)."""
    stamps = [parse_ts(row.get(k)) for k in ("_written_at", "pulled_at", "created_at")]
    stamps = [s for s in stamps if s is not None]
    return max(stamps) if stamps else None


def dedupe_snapshot(rows: list[dict], mod=None) -> list[dict]:
    """One row per player: the latest written (a day can be re-saved). For a
    source whose saves stamp every row with one `SAVE_STAMP`, only the newest
    save counts: rows of players dropped since are superseded (the chain's
    import drops them too, lib/latest_save.py)."""
    stamp_key = getattr(mod, "SAVE_STAMP", None)
    if stamp_key:
        from latest_save import latest_save_rows  # noqa: PLC0415
        rows = latest_save_rows(rows, stamp_key)[0]
    floor = datetime.min.replace(tzinfo=timezone.utc)
    best: dict[int, dict] = {}
    for r in rows:
        k = r.get("player_key")
        if k is None:
            continue
        k = int(k)
        if k not in best or (written_at(r) or floor) >= (written_at(best[k]) or floor):
            best[k] = r
    return list(best.values())


def carried_on(store, mod, snapshot: str, day_rows: list[dict]) -> list[dict]:
    """JEG-2174: the players `snapshot` no longer lists whose last number the chart still
    carries, by the import's own rule (lib/latest_save.py). `day_rows` = every stored row
    of the date, earlier saves included. [] for a source without the rule."""
    if not getattr(mod, "CARRIES_DROPPED", False) or store is None or not day_rows:
        return []
    from latest_save import carried_rows, latest_save_rows  # noqa: PLC0415
    listed, superseded = latest_save_rows(day_rows, mod.SAVE_STAMP)
    before = store.rows_before(mod, snapshot, listed)
    return carried_rows(listed, superseded + before, snapshot, mod.SNAPSHOT_COLUMN)


def fmt_dec(value: float, places: int, rounding=ROUND_HALF_UP) -> str:
    """`value` printed to `places`. Float storage noise is dropped first (read
    to 9 decimals, as equal_after_rounding does): (114.16 + 0.5 * 15.7) / 6 is
    20.335 but its binary form 20.334999999999997 would print 20.33 both ways, while the leg's
    PPG_DECIMALS rate (JEG-1792) prints 20.34. After the 9 dp read, half-up and
    half-down give 20.34 and 20.33, both roundings of 20.335."""
    clean = Decimal(repr(float(value))).quantize(Decimal("1e-9"), rounding=ROUND_HALF_UP)
    return str(clean.quantize(Decimal(1).scaleb(-places), rounding=rounding))


def site_copy(mod, stored: list[dict], final: final_week.FinalWeek, ident: Identity) -> tuple[list[dict], str | None]:
    """(rows, snapshot date) the site keeps from the season's cutoff on (JEG-2109). No kept rows: ([], None)."""
    return mod.site_rows(stored, ident) if mod.SOURCE == "espn" else final.stored_rows(mod.SOURCE)


def page_behind_copy(source: str, final: final_week.FinalWeek, rows: list[dict], site_doc: dict | None,
                     previous: dict | None) -> tuple[set[int] | None, datetime | None]:
    """(verified_keys, acked_at) for stage_projection_chart after the cutoff (JEG-2109). The publisher is no longer
    read, so the kept copy counts as verified: a page built before that copy was saved is waiting for its deploy
    (amber), a later page that differs is wrong (red). A page the last pulse already found wrong stays so.
    A page made after the cutoff comes from the kept copy and is never waiting, even when a section whose numbers did
    not change keeps its old build time."""
    was = previous or {}
    known_wrong = ((was.get("stages") or {}).get("stored_vs_chart") or {}).get("status") == "red" and (
        (was.get("hold") or {}).get("measured_built_at") == measured_built_at(site_doc, source))
    kept_at, page_at = final.saved_at(source), parse_ts((site_doc or {}).get("built_at"))
    if known_wrong or not kept_at or (page_at and page_at >= final.cutoff):
        return None, None
    return {int(r["player_key"]) for r in rows}, kept_at


def verified_copy(source: str, copy_id: str | None) -> dict | None:
    """The release of a source that was red at the cutoff: `verified_copy` in config/source_season_end.json, by
    someone who checked the numbers. It names the exact copy, so other numbers are not released by it."""
    try:
        doc = json.loads((ROOT / "config" / "source_season_end.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    note = ((doc.get("sources") or {}).get(source) or {}).get("verified_copy")
    good = isinstance(note, dict) and doc.get("season") == SEASON and copy_id and note.get("id") == copy_id
    return note if good and note.get("by") and note.get("evidence") else None


def carried_stage(name: str, computed: dict | None, previous: dict | None, held: dict | None, note: dict | None) -> dict:
    """A stage from the season's cutoff on (JEG-2109). The publisher now shows a week DDF Value does not count, so it
    can no longer clear or raise anything: its last verdict before the cutoff stands. `computed` is what can still be
    judged (age at the cutoff, our own rows); a red from before is never dropped for it. Only `note` releases one."""
    before = ((previous or {}).get("stages") or {}).get(name)
    # The page's own hold counts only when the last pulse gave no verdict: one it had cleared is still on a page built
    # before that, and must not come back for good.
    judged = (before or {}).get("status") in ("green", "amber", "red")
    if (held or {}).get("stage") == name and (held.get("hold_level") or "red") == "red" and not judged:
        before = stage("red", f"held on the site since {held.get('since')}")
    if note and name != "scrape_validity":
        return stage("green", f"released: copy {note['id'][:12]} verified by {note['by']} on {note.get('date')}: "
                              f"{note['evidence']}", verified_copy=note)
    if note:
        return computed or stage("unknown", "not computed")
    if before and (computed is None or (before.get("status") == "red" and computed["status"] != "red")):
        said = before.get("at_cutoff") or before.get("summary") or ""
        return {**{k: v for k, v in before.items() if k != "resync"}, "at_cutoff": said,
                "summary": f"final for the season, as last judged before the cutoff: {said}"}
    return computed or stage("unknown", "final for the season; no verdict from before the cutoff was found")


def projection_grains(rows: list[dict], fn, places: int | None = None, ident: Identity | None = None) -> dict:
    """{grain: {player_key: cell}} from a module's stored-value function. With
    `places`, the stored value is rounded half-up to the chart's printed
    decimals and carried as printed text (the chart prints rounded natives).
    `text_alt` is the half-down rounding: on an exact tie (ESPN Tyler Warren
    full PPR 141.66 / 12 games = 11.805) the chart's builder may round either
    way (Python round() on the binary 11.80499... gives 11.8), and both are
    the stored number printed to the chart's decimals. Off a tie the two are
    the same text, so the rule stays exact (JEG-480, 27 such ties on
    2026-10-09)."""
    out: dict[str, dict] = {}
    for r in rows:
        for g, v in (fn(r) or {}).items():
            if v is None:
                continue
            cell = {"value": float(v), "text": fmt_dec(v, places) if places is not None else None,
                    "text_alt": fmt_dec(v, places, ROUND_HALF_DOWN) if places is not None else None,
                    "name": (ident.name(r["player_key"]) if ident else None) or r.get("player_norm")
                            or str(r.get("player_key")),
                    "pos": r.get("pos") or r.get("position") or (ident.pos(r["player_key"]) if ident else None)}
            out.setdefault(g, {})[int(r["player_key"])] = cell
    return out


def chart_snapshot(site_doc: dict, source: str) -> str | None:
    sec = site_section(site_doc, source)
    for v in ((sec.get("lineage") or {}).get("raw_vintage"), sec.get("espn_snapshot"), sec.get("vintage")):
        if v and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)):
            return str(v)
    return None


def projection_chart_grains(site_doc: dict, source: str, ident: Identity | None,
                            field: str = "native") -> tuple[dict, list[dict]]:
    """Projection sections carry 8/10/12/14-team combos with one per-game native; read the 12-team ones.
    A combo without `field` is read by its native."""
    sec = site_section(site_doc, source)
    keys = {**((site_doc or {}).get("player_keys") or {})}
    grains, unresolved = {}, []
    for s, combo in SITE_COMBO.items():
        c = (sec.get("combos") or {}).get(combo) or {}
        ck = {**keys, **(c.get("player_keys") or {})}
        for slug, val in (c.get(field) or c.get("native") or {}).items():
            if val is None:
                continue
            key = ck.get(slug)
            if key is None and ident is not None:
                key = ident.resolve_any(slug)
            if key is None:
                unresolved.append({"slug": slug, "grain": f"{s}|1", "value": val})
                continue
            grains.setdefault(f"{s}|1", {})[int(key)] = {"value": float(val), "text": None, "name": slug, "pos": None}
    return grains, unresolved


def probe_changed(probe: dict | None) -> bool:
    """The change probe saw publisher content the last successful ingest has not acknowledged."""
    return bool(probe and probe.get("last_ok") and probe.get("last_fp") and probe.get("last_fp") != probe.get("acked_fp"))


def cap_tie_churn(cmp: dict, left: dict, right: dict, ident: Identity) -> list[dict]:
    """Rows at a capped page's cut-off: CBS lists at most 100 players per
    position, sorted by standard points, and the order among players tied at
    the last value varies between requests (2026-10-09: Audric Estime and
    Andrew Beck, both 8.8, swapped places an hour apart). A missing / extra
    player whose standard value is at or below the publisher's lowest listed
    value for that position is churn, not a fidelity fault."""
    floor: dict[str, float] = {}
    for k, cell in left.get("std|1", {}).items():
        pos = ident.pos(k) or cell.get("pos")
        floor[pos] = min(floor.get(pos, float("inf")), cell["value"])
    churn = []
    for side in ("missing", "extra"):
        keep = []
        for m in cmp[side]:
            src = left if side == "missing" else right
            std = (src.get("std|1", {}).get(m["player_key"]) or {}).get("value")
            pos = ident.pos(m["player_key"]) or m.get("pos")
            (churn if std is not None and pos in floor and std <= floor[pos] else keep).append(m)
        cmp[side] = keep
    cmp["churn"] = churn
    return churn


class StoredRowIdentity:
    """A publisher name the canonical resolver refuses resolves through the
    stored row of exactly that name and position, keyed by the saver's
    verified player_key.

    Razzball lists fullbacks and some special-teamers under another position
    (Brady Russell RB, Jackson Meeks TE): the resolver says position_conflict,
    while the saver stored them under their key. The page row and the stored
    row are then the same player with the same numbers, and reading them as
    "stored players not on the page" turned Razzball red (pulse run
    37945152207: 2040/2040 values equal, 5 such players). Only an exact
    (normalized name, position) match with one stored row is accepted.
    """

    def __init__(self, ident: "Identity", rows: list[dict]):
        from canonical_players import norm_plain  # noqa: PLC0415
        self.ident, self.norm = ident, norm_plain
        seen: dict[tuple, set] = {}
        for r in rows:
            if r.get("player_norm") and r.get("player_key") is not None:
                seen.setdefault((r["player_norm"], (r.get("pos") or "").upper()), set()).add(int(r["player_key"]))
        self.by_name = {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}
        self.stored_keys = {int(r["player_key"]) for r in rows if r.get("player_key") is not None}
        self.used: list[str] = []

    def resolve(self, name, pos):
        key, reason = self.ident.resolve(name, pos)
        if key is None:
            stored = self.by_name.get((self.norm(name), (pos or "").upper()))
            if stored is None and reason == "position_conflict":
                # Stored rows without a name or position (CBS rest of season): the name resolves to one
                # player when the position is not applied, and the saver stored exactly that key
                # (JEG-539: Connor Heyward, RB in public.players, printed in CBS's TE table as "(FB)").
                any_pos, _ = self.ident.resolve(name, None)
                stored = any_pos if any_pos in self.stored_keys else None
            if stored is not None:
                self.used.append(name)
                return stored, None
        return key, reason


def same_version(probe: dict | None, live: dict | None, saved_at: datetime | None) -> tuple[str, str]:
    """Is the publisher still serving the content the stored save read?

    ('same' | 'changed' | 'unconfirmed', detail). The save's content is named
    by the probe fingerprint acknowledged with it (source_probe_state.acked_fp,
    acked within ACK_MATCH_MINUTES of the save); `live` is a fresh
    source_probe.run_probe() result."""
    probe = probe or {}
    acked_fp, acked_at = probe.get("acked_fp"), parse_ts(probe.get("acked_at"))
    if not live or not live.get("ok") or not live.get("fingerprint"):
        why = (live or {}).get("error") or "no probe result"
        return "unconfirmed", f"the publisher's fingerprint could not be read now ({why})"
    if (not acked_fp or acked_at is None or saved_at is None
            or abs(acked_at - saved_at) > timedelta(minutes=ACK_MATCH_MINUTES)):
        return "unconfirmed", (f"no publisher fingerprint was recorded with the save at {iso(saved_at)} "
                               f"(last ack {iso(acked_at)})")
    if live["fingerprint"] == acked_fp:
        return "same", f"the publisher serves the content the save read (fingerprint {acked_fp})"
    return "changed", (f"the publisher changed since the save (fingerprint {acked_fp} at the save, "
                       f"{live['fingerprint']} now)")


def player_blocks(cmp: dict, left: dict, ident: Identity) -> list[str]:
    """Positions where the publisher and the stored copy disagree on a block of
    players (missing + extra above BLOCK_SHARE of the publisher's count, at
    least BLOCK_MIN): a truncated or padded save, never a daily update."""
    listed: dict[str, set] = {}
    for g in left.values():
        for k, cell in g.items():
            listed.setdefault(ident.pos(k) or cell.get("pos"), set()).add(k)
    off: dict[str, set] = {}
    for m in cmp["missing"] + cmp["extra"]:
        off.setdefault(ident.pos(m["player_key"]) or m.get("pos"), set()).add(m["player_key"])
    return sorted(f"{pos} {len(keys)} of {len(listed.get(pos, ()))}" for pos, keys in off.items()
                  if len(keys) >= BLOCK_MIN and len(keys) > BLOCK_SHARE * len(listed.get(pos, ())))


def negligible_absences(cmp: dict, left: dict) -> list[dict]:
    """Publisher players not stored whose every printed value is at most one printed unit (0.1 per game on
    Razzball, 0.00 on ESPN). A player absent from a fully loaded chart means 0, so serving him as absent
    differs from the publisher by at most that unit: listed (amber), never a hold. 2026-10-09 23:40Z:
    Razzball held on Scotty Miller, printed 0.1 per game in every scoring and not stored."""
    small: dict[int, bool] = {}
    for m in cmp["missing"]:
        cell = (left.get(m["grain"]) or {}).get(m["player_key"]) or {}
        text = cell.get("text")
        unit = 10 ** -decimals(text) if text else 0
        ok = text is not None and abs(cell.get("value", 0)) <= unit + 1e-9
        small[m["player_key"]] = small.get(m["player_key"], True) and ok
    keep, gone = [], []
    for m in cmp["missing"]:
        (gone if small.get(m["player_key"]) else keep).append(m)
    cmp["missing"] = keep
    return gone


def probe_dispatched_at(probe: dict | None, fingerprint: str, now: datetime) -> datetime | None:
    """When the change probe dispatched an ingest of exactly this fingerprint, if within RESYNC_RETRY_HOURS."""
    probe = probe or {}
    at = parse_ts(probe.get("dispatched_at"))
    if probe.get("dispatched_fp") == fingerprint and at and now - at < timedelta(hours=RESYNC_RETRY_HOURS):
        return at
    return None


def resync_requests(results: list[dict], previous: dict | None, now: datetime) -> dict:
    """{source: request} for sources whose stage 1 asked for a re-sync (Jeremy 2026-10-10, ESPN "Amber, then
    re-sync"). `dispatch` is False when this publisher version was already requested by the last pulse or
    dispatched by the change probe within RESYNC_RETRY_HOURS, so one edit sends one sync."""
    prev = (previous or {}).get("resyncs") or {}
    out = {}
    for r in results:
        req = ((r.get("stages") or {}).get("publisher_vs_stored") or {}).get("resync")
        if not req:
            continue
        before = prev.get(r["source"]) or {}
        asked = parse_ts(before.get("requested_at"))
        if (before.get("fingerprint") == req["fingerprint"] and asked
                and now - asked < timedelta(hours=RESYNC_RETRY_HOURS)):
            out[r["source"]] = {**req, "dispatch": False, "requested_at": before["requested_at"],
                                "note": "already requested for this publisher version"}
        elif req.get("probe_dispatched_at"):
            out[r["source"]] = {**req, "dispatch": False, "requested_at": req["probe_dispatched_at"],
                                "note": "the change probe already dispatched this version's ingest"}
        else:
            out[r["source"]] = {**req, "dispatch": True, "requested_at": iso(now)}
    return out


def stage_projection_publisher(source, mod, pub, rows, snapshot, saved_at, ident, now, universe, probe,
                               live_fingerprint: Callable[[], dict | None] | None = None):
    if pub.get("error"):
        return stage("unknown", f"publisher not read: {pub['error']}", url=pub.get("url")), {}
    if not rows:
        return stage("red", f"no stored {LABEL[source]} rows"), {}
    stored_ident = StoredRowIdentity(ident, rows)
    left, unresolved = publisher_grains(pub.get("rows") or [], stored_ident)
    try:
        import reviewed_positions  # noqa: PLC0415
        unresolved, reviewed = reviewed_positions.split(source, unresolved, ident.reg)
    except Exception as _rp_exc:  # noqa: BLE001 -- config error must not change another row's result or a red hold
        import logging as _log  # noqa: PLC0415
        _log.warning("reviewed_positions: error loading exceptions (%s): all unresolved rows kept", _rp_exc)
        reviewed = []
    right = projection_grains(rows, mod.stored_publisher_values, ident=ident)
    cmp = compare(left, right, printed=True)
    outside = split_universe(cmp, "missing", universe)
    churn = cap_tie_churn(cmp, left, right, ident)
    negligible = negligible_absences(cmp, left)
    n_bad = problem_count(cmp)
    status, reasons = "green", []
    resync_wf, resync_fp, resync = getattr(mod, "RESYNC_WORKFLOW", None), None, None
    vintage = pub.get("vintage")
    revised = parse_ts((pub.get("dates") or {}).get("dateModified"))
    if n_bad:
        reasons.append(f"{len(cmp['mismatches'])} value mismatches, {players(cmp['missing'])} publisher players not "
                       f"stored, {players(cmp['extra'])} stored players not on the page")
        newer = (vintage and str(vintage) > str(snapshot)) or (revised and saved_at and revised > saved_at)
        blocks = player_blocks(cmp, left, ident)
        stale = saved_at is None or (now - saved_at) > timedelta(hours=PROJECTION_STALE_HOURS)
        version, live = ("", ""), None
        if not blocks and not (newer and (not revised or (now - revised) <= timedelta(hours=GRACE_HOURS))) \
                and not probe_changed(probe):
            live = live_fingerprint() if live_fingerprint else None
            version = same_version(probe, live, saved_at)
        live_fp = (live or {}).get("fingerprint") if (live or {}).get("ok") else None
        update = "update available" if resync_wf else "daily update"
        if blocks:
            status = "red"
            reasons.append(f"a block of players is missing or extra ({', '.join(blocks)})")
        elif newer and (not revised or (now - revised) <= timedelta(hours=GRACE_HOURS)):
            status = "amber"
            reasons.append(f"publisher updated ({vintage or iso(revised)}) after the stored snapshot {snapshot}; "
                           f"inside the {GRACE_HOURS} h grace window")
        elif probe_changed(probe):
            status = "amber"
            reasons.append(f"{update + ': ' if resync_wf else ''}the change probe saw new publisher content at "
                           f"{probe.get('last_probe_at')} that no ingest has saved yet (ingest pending)")
            resync_fp = probe.get("last_fp")
        elif version[0] == "same":
            status = "red"
            reasons.append(f"stored values differ from the same publisher version: {version[1]}"
                           + (" (the mismatch survived a sync of this version)" if resync_wf else ""))
        elif version[0] == "changed" and not stale:
            status = "amber"
            reasons.append(f"{update}, ingest pending: {version[1]}")
            resync_fp = live_fp
        elif version[0] == "changed":
            status = "red"
            reasons.append(f"stale: {version[1]} and the save is older than {PROJECTION_STALE_HOURS} h")
            resync_fp = live_fp
        else:
            status = "amber"
            reasons.append(f"{update + ': ' if resync_wf else ''}unconfirmed: {version[1]}")
            resync_fp = live_fp
        if resync_wf and resync_fp:
            resync = {"workflow": resync_wf, "fingerprint": resync_fp, "saved_at": iso(saved_at),
                      "probe_dispatched_at": iso(probe_dispatched_at(probe, resync_fp, now))}
            reasons.append(f"re-sync requested ({resync_wf}): red only if the mismatch survives it")
    if outside:
        status = worst(status, "amber")
        reasons.append(f"{len(outside)} publisher players are not stored because the page's player universe excludes "
                       f"them ({', '.join(p['name'] for p in outside[:5])}{', ...' if len(outside) > 5 else ''})")
    if unresolved:
        status = worst(status, "amber")
        reasons.append(f"{len(unresolved)} publisher names do not resolve to a canonical player")
    if reviewed:
        reasons.append(f"{len(reviewed)} not stored, reviewed: the publisher lists them at a position we don't use "
                       f"({', '.join(u['name'] for u in reviewed[:5])})")
    if negligible:
        status = worst(status, "amber")
        reasons.append(f"{players(negligible)} publisher players not stored whose printed values are at most one "
                       f"printed unit (absent means 0): {', '.join(sorted({m['name'] for m in negligible}))[:200]}")
    if stored_ident.used:
        reasons.append(f"{len(stored_ident.used)} publisher names matched by the stored row's key (the canonical "
                       f"resolver refuses their listed position: {', '.join(stored_ident.used[:5])})")
    if churn:
        reasons.append(f"{players(churn)} players at the page's last listed value swapped in or out "
                       f"(ties at the row cap: {', '.join(sorted({m['name'] for m in churn}))[:200]})")
    if pub.get("notes"):
        reasons.append("parse notes: " + "; ".join(pub["notes"][:5]))
    counts = {"publisher_players": len({k for g in left.values() for k in g}),
              "stored_players": len({k for g in right.values() for k in g}),
              "compared": cmp["compared"], "matched": cmp["matched"], "mismatched": len(cmp["mismatches"]),
              "missing_in_stored": players(cmp["missing"]), "extra_in_stored": players(cmp["extra"]),
              "outside_universe": len(outside), "list_churn": players(churn), "unresolved_names": len(unresolved),
              "reviewed_positions": len(reviewed)}
    summary = (f"{cmp['matched']}/{cmp['compared']} values match exactly across {len(cmp['grains'])} columns"
               + (f"; {'; '.join(reasons)}" if reasons else ""))
    return stage(status, summary, counts=counts, url=pub.get("url"), publisher_vintage=vintage,
                 stored_snapshot=snapshot, stored_saved_at=iso(saved_at), grains=cmp["grains"],
                 publisher_version=(version[0] or None) if n_bad else None, resync=resync,
                 examples=worst_examples(cmp), outside_universe=outside[:EXAMPLES * 3],
                 unresolved=unresolved[:EXAMPLES], reviewed_positions=reviewed[:EXAMPLES]), dict(cmp, left_grains=left, right_grains=right)


def verified_keys(cmp: dict) -> set[int] | None:
    """Players stage 1 compared and found equal to the publisher in every column (None: stage 1 did not run)."""
    if not cmp or "left_grains" not in cmp:
        return None
    bad = {m["player_key"] for m in cmp.get("mismatches", []) + cmp.get("missing", []) + cmp.get("extra", [])}
    return {k for g in cmp["right_grains"].values() for k in g if k not in bad}


def read_projection_publisher(mod, fetch, rows: list[dict]) -> dict:
    """Call the module's reader; a reader that takes `window` gets the stored
    rows' (most common) weeks_covered so both sides sum the same weeks."""
    import inspect  # noqa: PLC0415
    if "window" in inspect.signature(mod.read_publisher).parameters:
        windows = [str(r.get("weeks_covered")) for r in rows if r.get("weeks_covered")]
        if windows:
            return mod.read_publisher(fetch, window=max(set(windows), key=windows.count))
    return mod.read_publisher(fetch)


def live_chart_drops(mod, rows: list[dict], site_doc: dict, ident: Identity | None) -> dict[int, str] | None:
    """The players the chart's own rule drops by the reference rates the live chart itself prints (JEG-2150).

    chart_drops reads main's players.json; the live chart was built from an earlier one whenever a data update has
    landed and its deploy has not. The chart prints the ESPN and CBS rates of its own build, so the same rule on
    those gives that build's hold list. None (no evidence, nothing more is explained) when a reference section is
    missing or served from an older chart."""
    refs_of = getattr(mod, "chart_guard_refs", None)
    if not callable(refs_of):
        return None
    grains = {}
    for section in mod.GUARD_REFERENCES:
        if (site_section(site_doc, section).get("validationHold") or {}).get("restored_from"):
            return None
        # JEG-2098: the guard compares with the published rate, the section's native. A chart built from 2026-12-24
        # until then was held against another ESPN rate and prints it as hold_native.
        grains[section] = projection_chart_grains(site_doc, section, ident, field="hold_native")[0]
        if not grains[section]:
            return None
    return mod.chart_drops(rows, refs=refs_of(grains))


def split_guard_lag(cmp: dict, left: dict, right: dict, now_held: dict[int, str],
                    chart_held: dict[int, str] | None) -> dict:
    """JEG-2150: separate a hold list that moved after the live chart was built from a chart that is wrong.

    now_held = the guard on main's players.json, chart_held = on the live chart's own rates. Moves the explained
    absences to cmp['dropped_by_rule'], and returns {"lifted", "newly_held", "held_on_chart"}, all amber only:
      off the chart, held by either list       explained; held only by the chart's own = lifted since (lag)
      off the chart, held by neither           stays in cmp['missing'] (red)
      on the chart, held only by main's        newly held since (lag)
      on the chart, held by both               held_on_chart: never red, the printed rates cannot prove it
    held_on_chart is not a fault by itself: ESPN's printed rate is rounded to 2 decimals, which moves a player across
    the 60% line, and the chain can keep an older Razzball section beside newer ESPN and CBS ones. A rebuilt chart
    prints main's rates, so an absence neither list explains is red. A player whose chart value differs from the
    stored one is a mismatch, never judged here. chart_held None = no evidence of the chart's own list: main's
    decides alone and no lag is claimed."""
    exempt_chart_drops(cmp, {**(chart_held or {}), **now_held})
    if chart_held is None:
        return {"lifted": [], "newly_held": [], "held_on_chart": []}
    lifted = [m for m in cmp["dropped_by_rule"] if m["player_key"] not in now_held]
    differs = {m["player_key"] for m in cmp["mismatches"]}
    newly_held, held_on_chart = [], []
    for grain, cells in right.items():
        stored = left.get(grain, {})
        for key in sorted((now_held.keys() & cells.keys() & stored.keys()) - differs):
            item = {"type": "extra", "grain": grain, "player_key": key, "name": stored[key].get("name"),
                    "pos": stored[key].get("pos"), "left": None, "right": cells[key]["value"]}
            (held_on_chart if key in chart_held else newly_held).append(item)
    return {"lifted": lifted, "newly_held": newly_held, "held_on_chart": held_on_chart}


def stage_projection_chart(source, mod, site_doc, site_error, store, ident, now, latest, latest_rows,
                           verified_keys: set[int] | None = None, acked_at: datetime | None = None,
                           latest_carried: list[dict] | None = None):
    if site_doc is None:
        return stage("unknown", f"live chart not read: {site_error}"), {}
    if not site_section(site_doc, source):
        return stage("red", f"{LABEL[source]} is not in the live chart file"), {}
    snap = chart_snapshot(site_doc, source)
    if snap is None:
        return stage("red", "live chart section names no snapshot date"), {}
    if snap == latest:
        rows, carried = latest_rows, latest_carried or []
    else:
        day_rows = store.snapshot_rows(mod, snap)
        rows, carried = dedupe_snapshot(day_rows, mod), carried_on(store, mod, snap, day_rows)
    if not rows and latest and latest_rows and snap < latest:
        # ESPN keeps one current set: a later sync re-dates it and the chart's older set is gone.
        # The chart is behind the stored set until the next chain run (2026-10-10 06:17Z: holding here
        # failed the chain's validate, so the chart could never catch up). Freshness ages it to red.
        return stage("amber", f"the chart's snapshot {snap} is no longer stored: the stored set is now {latest}; "
                              "the chart is behind until the next chain run rebuilds it",
                     chart_snapshot=snap, behind={"snapshot": latest}), {}
    if not rows:
        return stage("red", f"no stored {LABEL[source]} snapshot {snap} (the chart's vintage)"), {}
    ctx = {"ident": ident, "now": now, "season": SEASON}
    # JEG-807: the per-game divisor uses the team the chart used (ESPN: the
    # committed CSV's team), not public.players' possibly stale team.
    chart_team_of = getattr(mod, "chart_team_of", None)
    team_of = chart_team_of(rows, snap) if callable(chart_team_of) else None
    if team_of is not None:
        ctx["team_of"] = team_of
    # JEG-2192: the games the live chart itself spread a player's total over.
    chart_games = getattr(mod, "chart_games", None)
    if callable(chart_games):
        ctx["chart_games"] = chart_games(site_doc, ident)
    right, unresolved = projection_chart_grains(site_doc, source, ident)
    # JEG-2174: the chart also prices the players the save no longer lists, on their last
    # number, so the stored side holds them too: a wrong number or a lost player is red.
    # A chart built before the rule (its section has no `carried`) owes none of them.
    chart_rows = rows + carried
    if carried and "carried" not in site_section(site_doc, source):
        on_chart = {k for g in right.values() for k in g}
        chart_rows = rows + [r for r in carried if int(r["player_key"]) in on_chart]
    left = projection_grains(chart_rows, lambda r: mod.stored_chart_values(r, ctx), mod.CHART_DECIMALS, ident)
    cmp = compare(left, right, printed=True)
    # JEG-807: a stored row the chart drops by its own rule (Razzball's
    # missed-games guard, JEG-555) is not a player missing from the chart.
    drops_of = getattr(mod, "chart_drops", None)
    now_held = drops_of(chart_rows) if callable(drops_of) else {}
    lag = split_guard_lag(cmp, left, right, now_held, live_chart_drops(mod, chart_rows, site_doc, ident))
    dropped = cmp["dropped_by_rule"]
    outside = split_universe(cmp, "missing", chart_universe(site_doc))
    n_bad = problem_count(cmp)
    status = "red" if n_bad or unresolved else "green"
    reasons = []
    if len(chart_rows) > len(rows):
        reasons.append(f"{len(chart_rows) - len(rows)} players the save no longer lists are checked on their last "
                       "number (kept 3 days, JEG-2174)")
    if dropped:
        reasons.append(f"{players(dropped)} stored players are left off the chart by its own rule "
                       f"(missed-games guard, JEG-555): {player_names(dropped)}")
    # A snapshot date is re-saved in place (upsert) when the publisher updates
    # the same day; the rows the chart was built from are then overwritten.
    # Differences on rows written after the chart's raw_built_at cannot be
    # checked against what the chart used: amber until the next chain run.
    built = parse_ts((site_section(site_doc, source).get("lineage") or {}).get("raw_built_at"))
    # Exempt only rows stage 1 shows equal to the publisher now (the stored
    # value is a genuine publisher update); a row that also differs from the
    # publisher (e.g. ESPN projections stored as 0) stays red.
    # The snapshot's last write, not each row's: an upsert that changes a row's values does not move its
    # `_written_at` on every saver (2026-10-09 23:25Z CBS rest of season: Tank Dell re-saved with new values,
    # his row still stamped 11:25Z). A re-save after the build covers every row stage 1 shows equal to the
    # publisher, and chart players the snapshot no longer has (the save replaced the day's set; a player the
    # publisher still lists is missing in stage 1, red there).
    last_write = max((t for t in map(written_at, rows) if t is not None), default=None)
    # A re-save that only deletes rows (ESPN prunes the players it no longer lists, CBS rest of season replaces
    # the day's set) moves no remaining row's stamp: the probe fingerprint acknowledged with the save dates it.
    # Only for the newest snapshot, the one that save wrote.
    if acked_at and snap == latest and (last_write is None or acked_at > last_write):
        last_write = acked_at
    resaved_after_build = bool(built and verified_keys is not None and last_write and last_write > built)
    # A player an earlier save of this date listed and the newest one dropped (carried from this very date)
    # changed with the re-save too; stage 1 cannot verify him, the publisher no longer lists him.
    same_day = {int(r["player_key"]) for r in carried if r["carried_from"] == snap}
    resaved = [m for m in cmp["mismatches"] + cmp["missing"]
               if resaved_after_build and (m["player_key"] in verified_keys or m["player_key"] in same_day)]
    if resaved_after_build:
        resaved += cmp["extra"]
    if n_bad and resaved and len(resaved) == n_bad and not unresolved:
        status = "amber"
        last = last_write
        reasons.append(f"{len(resaved)} chart values differ because snapshot {snap} was re-saved at {iso(last)}, after "
                       f"the chart was built from it at {iso(built)}; the chart's version is overwritten, so these "
                       "cannot be checked until the next chain run rebuilds from the stored rows")
    elif n_bad:
        reasons.append(f"{len(cmp['mismatches'])} chart values differ from the stored snapshot, "
                       f"{players(cmp['missing'])} stored players not on the chart, "
                       f"{players(cmp['extra'])} chart players not stored")
    guard_lag = {k: sorted({m["player_key"] for m in v}) for k, v in lag.items()} if any(lag.values()) else None
    if guard_lag:
        status = worst(status, "amber")
        if lag["lifted"] or lag["newly_held"]:
            reasons.append("the missed-games guard's hold list changed after the live chart was built; the chart is "
                           "behind until the next update"
                           + (f"; no longer held, not on the chart yet: {player_names(lag['lifted'])}"
                              if lag["lifted"] else "")
                           + (f"; newly held, still on the chart: {player_names(lag['newly_held'])}"
                              if lag["newly_held"] else ""))
        if lag["held_on_chart"]:
            reasons.append("on the chart although the rates printed there would hold them (rounding, or sections from "
                           f"different builds): {player_names(lag['held_on_chart'])}")
        reasons.append("the hold list difference is a note only and hides no values")
    if unresolved:
        reasons.append(f"{len(unresolved)} chart names have no player key")
    if outside:
        status = worst(status, "amber")
        reasons.append(f"{len(outside)} stored players are left off the chart because the page's player universe "
                       f"excludes them ({', '.join(p['name'] or str(p['player_key']) for p in outside[:5])}"
                       f"{', ...' if len(outside) > 5 else ''})")
    behind = None
    if latest and latest > snap:
        newer = projection_grains(latest_rows + (latest_carried or []), lambda r: mod.stored_chart_values(r, ctx), mod.CHART_DECIMALS, ident)
        diff = compare(left, newer, printed=True)
        if problem_count(diff):
            behind = {"snapshot": latest, "changed_values": len(diff["mismatches"]),
                      "added": players(diff["extra"]), "dropped": players(diff["missing"])}
            status = worst(status, "amber")
            reasons.append(f"newer stored snapshot {latest} is not on the chart yet: {behind['changed_values']} "
                           f"values changed, {behind['added']} added, {behind['dropped']} dropped")
    # JEG-667: when a newer snapshot exists and the chart-vs-stored gap is only
    # value mismatches (no missing/extra), the chart is stale, not wrong.
    # Holding here blocks the chain run that would rebuild with fresh values.
    if (status == "red" and behind
            and len(cmp["mismatches"]) > 0
            and players(cmp["missing"]) == 0
            and players(cmp["extra"]) == 0):
        status = "amber"
        reasons.append("chart is stale (newer stored snapshot exists); the next chain build cures this")
    counts = {"chart_players": len({k for g in right.values() for k in g}),
              "stored_players": len({k for g in left.values() for k in g}),
              "compared": cmp["compared"], "matched": cmp["matched"], "mismatched": len(cmp["mismatches"]),
              "missing_on_chart": players(cmp["missing"]), "extra_on_chart": players(cmp["extra"]),
              "outside_universe": len(outside), "unresolved_names": len(unresolved),
              "carried": len(chart_rows) - len(rows),
              "dropped_by_rule": players(dropped), "guard_lag": sum(map(players, lag.values()))}
    summary = (f"{cmp['matched']}/{cmp['compared']} chart values equal stored snapshot {snap} "
               f"(per game, {mod.CHART_DECIMALS} decimals)" + (f"; {'; '.join(reasons)}" if reasons else ""))
    return stage(status, summary, counts=counts, chart_snapshot=snap, behind=behind, guard_lag=guard_lag,
                 grains=cmp["grains"], examples=worst_examples(cmp), outside_universe=outside[:EXAMPLES * 3],
                 unresolved=unresolved[:EXAMPLES]), dict(cmp, left_grains=left, right_grains=right)


def stage_projection_freshness(source, site_doc, pub, latest, now):
    if site_doc is None:
        return stage("unknown", "live chart not read")
    snap = chart_snapshot(site_doc, source)
    if snap is None:
        return stage("unknown", "live chart names no snapshot date")
    vintage = (pub or {}).get("vintage")
    stamp = parse_ts(((pub or {}).get("dates") or {}).get("dateModified"))
    if vintage and str(vintage) > snap:
        age = (now - stamp).total_seconds() / 3600 if stamp else None
        st = "red" if age is not None and age > NEW_WEEK_GRACE_HOURS else "amber"
        if latest and str(latest) >= str(vintage):
            st = "amber"  # JEG-676: stored already has it; only the publish is pending
        return stage(st, f"publisher updated {vintage}{f' ({age:.0f} h ago)' if age is not None else ''}; chart shows "
                         f"snapshot {snap}" + (f"; stored has {latest}" if latest and latest > snap else ""),
                     chart_snapshot=snap, publisher_vintage=vintage)
    if latest and latest > snap:
        # JEG-676: judge what the next build would serve; the chart only lags the chain's publish.
        snap_note = f" (stored has {latest}, not published yet)"
        snap = latest
    else:
        snap_note = ""
    days = (now.date() - date.fromisoformat(snap)).days
    st = "red" if days > PROJECTION_RED_DAYS else "amber" if days > PROJECTION_AMBER_DAYS else "green"
    return stage(st, f"chart shows snapshot {snap}{snap_note} ({days} d old)"
                     + (f"; publisher's own update date {vintage}" if vintage else "; the publisher prints no update date"),
                 chart_snapshot=snap, publisher_vintage=vintage)


def section_hold(site_doc: dict | None, source: str) -> dict | None:
    """The fidelity hold (JEG-520) the live chart's section carries, if any."""
    hold = site_section(site_doc or {}, source).get("validationHold")
    if isinstance(hold, dict) and str(hold.get("reason") or "").startswith(HOLD_PREFIX):
        return hold
    return None


def held_chart_stage(held: dict, identity: str | None) -> dict:
    """Stage 2 for a held source served from an older chart's section (restored_from): comparing it with the
    newest stored save says nothing; a held section the chain kept from this build is checked as usual. A hold caused by stage 2 stays red until a newer save exists: the chain
    would rebuild the same chart from the same save."""
    if held.get("stage") == "stored_vs_chart" and identity and held.get("identity") == identity:
        return stage("red", f"held ({held.get('reason')}) since {held.get('since')}: the chart built from stored save "
                            f"{identity} differed from it; held until a newer save", held=True)
    return stage("n/a", f"held ({held.get('reason')}) since {held.get('since')}: the chart serves the last good "
                        "section; compared again once the hold is released", held=True)


def _is_merely_lagging(stage_name: str, stage_dict: dict) -> bool:
    """JEG-726: an amber stage that represents merely lagging data, not wrong data.

    These conditions get a visible label on the page but do NOT hide the source
    from DDF Value or projection ordering.

    - stored_vs_chart: value-only drift (a newer stored bake/snapshot exists,
      the chart is stale but will be cured by the next chain build).
    - publisher_vs_stored: 0 value mismatches and at most 2 unresolved/missing
      names (small roster gap, values intact).
    """
    if stage_dict.get("status") != "amber":
        return False
    if stage_name == "stored_vs_chart" and stage_dict.get("behind"):
        # A newer stored bake/snapshot exists and the chart-vs-stored gap is
        # only value drift (no missing/extra players).  The summary contains
        # "chart is stale" but we check the structural signal (behind != None).
        counts = stage_dict.get("counts") or {}
        # When counts are absent (chart snapshot replaced entirely, line 1938),
        # the chart is simply behind the stored set => merely lagging.
        if not counts or (counts.get("missing_on_chart", 0) == 0
                          and counts.get("extra_on_chart", 0) == 0):
            return True
    if stage_name == "publisher_vs_stored":
        counts = stage_dict.get("counts") or {}
        mismatched = counts.get("mismatched", -1)
        # Published charts use "missing"/"extra"; projections use
        # "missing_in_stored"/"extra_in_stored".
        missing = counts.get("missing", counts.get("missing_in_stored", 0))
        extra = counts.get("extra", counts.get("extra_in_stored", 0))
        unresolved = counts.get("unresolved_names", 0)
        if mismatched == 0 and (missing + extra + unresolved) <= 2:
            return True
        # Also check the summary for the explicit "small roster gap" marker
        # when counts are not available.
        summary = stage_dict.get("summary") or ""
        if "values intact" in summary or "small roster gap" in summary:
            return True
    return False


SCOPE_STORED_NEWER = "stored_newer_than_site"  # == fidelity_hold.SCOPE_STORED_NEWER


def _red_is_stored_side(stage_name: str, stage_dict: dict) -> bool:
    """A red that judges the stored rows only, never the live chart.

    publisher_vs_stored compares the publisher with the latest stored save.
    scrape_validity is stored-side when every red count drop is on the
    stored side; rank inversions and sentinel failures read the chart. One
    low Razzball star (low_star, JEG-2381) is not a red, so it decides nothing here."""
    if stage_name == "publisher_vs_stored":
        return True
    if stage_name == "scrape_validity":
        signals = stage_dict.get("signals") or {}
        if signals.get("rank_inversions") or (signals.get("sentinel_failures") and not signals.get("low_star")):
            return False
        red = [d for d in signals.get("count_drops") or [] if d.get("severity") == "red"]
        return bool(red) and all(d.get("side") == "stored" for d in red)
    return False


def red_scope(stages: dict, red: list[str]) -> str | None:
    """JEG-1194: SCOPE_STORED_NEWER when every red judges only a stored save
    that is newer than the live chart (stored_vs_chart reports `behind`).

    On 10-28 the CBS week 8 save had no tight ends (scrape_validity red,
    "stored TE 10->0") while the live chart was the good week 7 one. The
    hold carried the live chart's identity as measured_site, so the chain
    held the week 7 section, hid its values and failed validate for every
    source. Such a red says nothing about the live chart; it is about any
    build made from the newer save."""
    behind = (stages.get("stored_vs_chart") or {}).get("behind")
    if behind and red and all(_red_is_stored_side(n, stages.get(n) or {}) for n in red):
        return SCOPE_STORED_NEWER
    return None


def hold_decision(result: dict, identity: str | None, held: dict | None, now: datetime,
                   measured_site: str | None = None, built_at: str | None = None) -> dict | None:
    """JEG-520: a red in a holding stage holds the source; amber and unknown never do.
    JEG-726: a merely-lagging amber stage gets an amber hold (visible label,
    but the source stays in DDF Value and projection ordering).
    JEG-2381: so does one low Razzball star. The hold names him in low_star, whatever stage it is filed under.
    JEG-799: measured_site is the identity of the live page section that the
    pulse compared (snapshot_fetched_at for charts, snapshot@saved_at for
    projections).  apply_fidelity_holds uses it to skip holds that were
    measured on a different build than the candidate.
    JEG-2152: built_at (projections) goes on a red hold as measured_built_at."""
    red = [n for n in HOLD_STAGES if (result["stages"].get(n) or {}).get("status") == "red"]
    if red:
        first = red[0]
        hold = {"stage": first, "stages": red, "hold_level": "red",
                "reason": HOLD_PREFIX + first, "identity": identity,
                "measured_site": measured_site,
                "since": (held or {}).get("since") if (held or {}).get("reason") == HOLD_PREFIX + first else iso(now),
                "summary": str(result["stages"][first].get("summary") or "")[:300]}
        if built_at:
            hold["measured_built_at"] = built_at
        scope = red_scope(result["stages"], red)
        if scope:
            hold["scope"] = scope
            # The save the red judged, as the chain names it: a chart bake's
            # pulled_at (= a section's snapshot_fetched_at) or a projection
            # snapshot. The chain then skips a build from a later save, such
            # as a fixed re-ingest, instead of holding it (JEG-1194).
            behind = result["stages"]["stored_vs_chart"]["behind"]
            judged = behind.get("snapshot") or behind.get("pulled_at")
            if judged:
                hold["judged_save"] = judged
        return hold
    # JEG-726: amber holds for merely-lagging conditions (visible label only,
    # source stays in DDF Value).
    # JEG-2381: the star whose low number still counts. The stage's other ambers (a dropped player count) get no label.
    star = ((result["stages"].get("scrape_validity") or {}).get("signals") or {}).get("low_star")
    amber = [n for n in HOLD_STAGES
             if _is_merely_lagging(n, result["stages"].get(n) or {}) or (star and n == "scrape_validity")]
    if amber:
        first = amber[0]
        return {"stage": first, "stages": amber, "hold_level": "amber",
                "reason": HOLD_PREFIX + first, "identity": identity,
                "measured_site": measured_site,
                "since": (held or {}).get("since") if (held or {}).get("reason") == HOLD_PREFIX + first else iso(now),
                "summary": str(result["stages"][first].get("summary") or "")[:300],
                **({"low_star": star} if star else {})}


def _content_week(now: datetime) -> int:
    from nfl_week import content_week  # noqa: PLC0415
    return content_week(now.date())


def check_projection(source: str, *, fetch, store, ident, site_doc, site_error, report, report_where,
                     now, extras: dict | None = None, previous: dict | None = None) -> tuple[dict, list[dict]]:
    """previous: this source's result in the last published pulse (only read from the season's cutoff on)."""
    stages: dict[str, dict] = {}
    divergences: list[dict] = []
    cmp: dict = {}
    cmp2: dict = {}
    mod = projection_module(source)
    latest, latest_rows, saved_at, probe, pub = None, [], None, None, {}
    latest_carried: list[dict] = []
    final = final_week.FinalWeek(now=now)
    try:
        latest = store.latest_snapshot(mod)
        day_rows = store.snapshot_rows(mod, latest) if latest else []
        latest_rows = dedupe_snapshot(day_rows, mod)
        latest_carried = carried_on(store, mod, latest, day_rows)
        if final.final:  # JEG-2109: what the site keeps, not what was saved since
            latest_rows, latest = site_copy(mod, latest_rows, final, ident)
            latest_carried = []
        saved_at = max((t for t in map(written_at, latest_rows) if t is not None), default=None)
        probe = store.probe_state(source)
        read_error = None
    except Exception as e:  # noqa: BLE001
        read_error = f"{type(e).__name__}: {e}"
    if read_error:
        stages["publisher_vs_stored"] = stage("unknown", f"stored rows not read: {read_error}")
    elif not final.final:
        try:
            pub = read_projection_publisher(mod, fetch, latest_rows)
            live = getattr(store, "live_fingerprint", None)
            stages["publisher_vs_stored"], cmp = stage_projection_publisher(
                source, mod, pub, latest_rows, latest, saved_at, ident, now, chart_universe(site_doc), probe,
                live_fingerprint=(lambda: live(source)) if live else None)
            divergences += [dict(d, stage="publisher_vs_stored", source_url=pub.get("url")) for d in divergence_items(cmp)]
        except Exception as e:  # noqa: BLE001
            stages["publisher_vs_stored"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")
    held = section_hold(site_doc, source)
    # A held section the chain kept (not restored from an older chart) is this build's: check it as usual.
    kept_old = bool(held and held.get("restored_from"))
    identity = f"{latest}@{iso(saved_at)}" if latest else None
    verified, acked_at = verified_keys(cmp), parse_ts((probe or {}).get("acked_at"))
    if final.final:
        verified, acked_at = page_behind_copy(source, final, latest_rows, site_doc, previous)
    try:
        if kept_old:
            stages["stored_vs_chart"] = held_chart_stage(held, identity)
        else:
            stages["stored_vs_chart"], cmp2 = stage_projection_chart(
                source, mod, site_doc, site_error, store, ident, now, latest, latest_rows, verified,
                acked_at=acked_at, latest_carried=latest_carried)
            divergences += [dict(d, stage="stored_vs_chart", source_url=SITE_FIXTURE) for d in divergence_items(cmp2)]
    except Exception as e:  # noqa: BLE001
        stages["stored_vs_chart"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")
    try:
        # A held chart serves the kept section: judge what the next build would serve (the stored snapshot).
        fresh_doc = {"sources": {source: {"lineage": {"raw_vintage": latest}}}} if kept_old and latest else site_doc
        stages["freshness"] = stage_projection_freshness(
            source, fresh_doc, pub, latest, final_week.judged_at(now))
    except Exception as e:  # noqa: BLE001
        stages["freshness"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")
    stages["reference_vs_engine"] = stage_reference(source, report, report_where)
    try:
        stages["scrape_validity"] = stage_scrape_validity(
            source, extras or {}, ident, publisher=cmp.get("left_grains"),
            stored=projection_grains(latest_rows, mod.stored_publisher_values, ident=ident) if latest_rows else None,
            chart=cmp2.get("right_grains"), chart_week=None, now=now, universe=chart_universe(site_doc),
            held_off=cmp2.get("dropped_by_rule"))
    except Exception as e:  # noqa: BLE001
        stages["scrape_validity"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")
    if final.final:
        note = verified_copy(source, final.copy_id(source))
        for name in ("publisher_vs_stored", "freshness", "scrape_validity"):
            stages[name] = carried_stage(name, stages.get(name), previous, held, note)
    status = worst(*(rollup(s["status"]) for s in stages.values()))
    examples = [{"stage": n, **ex} for n in STAGES for ex in (stages[n].get("examples") or [])]
    result = {"source": source, "label": LABEL[source], "status": status,
              "stored_week": None, "chart_week": None, "content_week": _content_week(now), "stored_snapshot": latest,
              "chart_snapshot": chart_snapshot(site_doc, source) if site_doc else None,
              "stored_bake": latest, "stages": stages, "worst_examples": examples[:EXAMPLES], "held": held}
    # JEG-799: the live page section's identity, so the hold step can skip
    # holds measured on a different build than the candidate.
    _ms = measured_site_identity(site_doc, source)
    result["hold"] = hold_decision(result, identity, held, now, measured_site=_ms,
                                   built_at=measured_built_at(site_doc, source))
    return result, divergences


# --------------------------------------------------------------------------
# Run
# --------------------------------------------------------------------------

def load_stored(source: str, store) -> dict:
    week = store.latest_week(source)
    if week is None:
        return {"week": None, "bakes": [], "bake": None, "grains": {}}
    bakes = group_bakes(store.rows(source, week))
    return {"week": week, "bakes": bakes, "bake": bakes[-1] if bakes else None,
            "source_url": bakes[-1]["source_url"] if bakes else None}


def check_source(source: str, *, fetch: Fetcher, store, ident: Identity, site_doc, site_error, report,
                 report_where, now: datetime, extras: dict | None = None,
                 previous: dict | None = None) -> tuple[dict, list[dict]]:
    """All four stages for one source. Returns (source result, divergence rows)."""
    if source in PROJECTIONS:
        return check_projection(source, fetch=fetch, store=store, ident=ident, site_doc=site_doc,
                                site_error=site_error, report=report, report_where=report_where, now=now,
                                extras=extras, previous=previous)
    stages: dict[str, dict] = {}
    divergences: list[dict] = []
    cmp1: dict = {}
    cmp2: dict = {}
    try:
        stored = load_stored(source, store)
        if stored.get("bake"):
            stored["grains"], stored["bad_rows"] = stored_grains(source, stored["bake"]["rows"], ident)
    except Exception as e:  # noqa: BLE001 - a read failure is a stage result, not a crash
        stored = {"week": None, "bakes": [], "bake": None, "grains": {}, "error": f"{type(e).__name__}: {e}"}
    site_week = site_meta(site_doc, source)["week"] if site_doc else None

    try:
        disc = discover(source, fetch, now, site_week if site_week is not None else stored.get("week"))
    except Exception as e:  # noqa: BLE001
        disc = {"by_week": {}, "notes": [f"discovery failed: {type(e).__name__}: {e}"]}

    if stored.get("error"):
        stages["publisher_vs_stored"] = stage("unknown", f"stored rows not read: {stored['error']}")
    else:
        try:
            pub = read_publisher(source, fetch, stored, disc)
            stages["publisher_vs_stored"], cmp1 = stage_publisher(source, pub, stored, ident, now,
                                                                 chart_universe(site_doc))
            divergences += [dict(d, stage="publisher_vs_stored", source_url=pub.get("url"))
                            for d in divergence_items(cmp1)]
        except Exception as e:  # noqa: BLE001
            stages["publisher_vs_stored"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")
    held = section_hold(site_doc, source)
    # A held section the chain kept (not restored from an older chart) is this build's: check it as usual.
    kept_old = bool(held and held.get("restored_from"))
    identity = (stored.get("bake") or {}).get("bake_id")
    try:
        if kept_old:
            stages["stored_vs_chart"] = held_chart_stage(held, identity)
        else:
            stages["stored_vs_chart"], cmp2 = stage_chart(source, site_doc, site_error, store, ident, stored)
            divergences += [dict(d, stage="stored_vs_chart", source_url=SITE_FIXTURE)
                            for d in divergence_items(cmp2)]
    except Exception as e:  # noqa: BLE001
        stages["stored_vs_chart"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")
    try:
        # A held chart serves the kept section: judge what the next build would serve (the stored week).
        fresh_doc = ({"sources": {source: {"source_provenance": {"week_designated": stored["week"]}}}}
                     if kept_old and stored.get("week") is not None else site_doc)
        stages["freshness"] = stage_freshness(source, fresh_doc, disc, stored, now)
    except Exception as e:  # noqa: BLE001
        stages["freshness"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")
    stages["reference_vs_engine"] = stage_reference(source, report, report_where)
    try:
        stages["scrape_validity"] = stage_scrape_validity(
            source, extras or {}, ident, publisher=cmp1.get("left_grains"), stored=stored.get("grains"),
            chart=cmp2.get("right_grains"), chart_week=site_week, now=now, universe=chart_universe(site_doc))
    except Exception as e:  # noqa: BLE001
        stages["scrape_validity"] = stage("unknown", f"check failed: {type(e).__name__}: {e}")

    status = worst(*(rollup(s["status"]) for s in stages.values()))
    examples = []
    for name in STAGES:
        for ex in stages[name].get("examples") or []:
            examples.append({"stage": name, **ex})
    result = {"source": source, "label": LABEL[source], "status": status,
              "stored_week": stored.get("week"), "chart_week": site_week,
              "stored_bake": (stored.get("bake") or {}).get("bake_id"),
              "stages": stages, "worst_examples": examples[:EXAMPLES], "held": held}
    # JEG-799: the live page section's identity, so the hold step can skip
    # holds measured on a different build than the candidate.
    _ms = measured_site_identity(site_doc, source)
    result["hold"] = hold_decision(result, identity, held, now, measured_site=_ms)
    return result, divergences


PLAYERS_FIXTURE = ROOT / "data" / "fixtures" / "current" / "players.json"


def universe_report(path: Path = PLAYERS_FIXTURE) -> dict:
    """JEG-502: the player universe the page searches (players.json rows), with
    the active NFL universe count by roster status (meta.universe.nfl_active,
    written by bake_players.py). Informational: never sets a source's status."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"status": "unknown", "summary": f"players.json unreadable: {type(e).__name__}"}
    meta = doc.get("meta") or {}
    nfl = (meta.get("universe") or {}).get("nfl_active")
    n_rows = len(doc.get("players") or [])
    if not nfl:
        return {"status": "amber", "n_rows": n_rows, "as_of": meta.get("as_of"),
                "summary": f"{n_rows} players searchable; no active NFL universe count in this bake"}
    by_status = nfl.get("by_roster_status") or {}
    parts = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in by_status.items())
    return {"status": "green", "n_rows": n_rows, "as_of": meta.get("as_of"),
            "n_nfl_active": nfl.get("n_nfl_active"), "by_roster_status": by_status,
            "n_universe_only": nfl.get("n_universe_only"),
            "n_not_on_players_table": nfl.get("n_not_on_players_table"),
            "identity_base_pulled_at": nfl.get("identity_base_pulled_at"),
            "definition": nfl.get("definition"),
            "summary": f"{n_rows} players searchable; {nfl.get('n_nfl_active')} active NFL players ({parts})"}


def last_good(sources, holds: dict, site_doc: dict | None, previous: dict | None) -> dict:
    """{source: built_at of the last chart file this source was not held on}. The chain restores a held
    published chart's sections from the fixture commit with that built_at. Carried forward while held."""
    prev = previous or {}
    prev_good = prev.get("last_good") or {}
    prev_holds = prev.get("holds") or {}
    prev_built = (prev.get("site") or {}).get("built_at")
    out = {}
    for source in sources:
        if source not in holds:
            out[source] = (site_doc or {}).get("built_at") or prev_good.get(source)
        elif source in prev_holds:
            out[source] = prev_good.get(source)
        else:  # newly held: the chart the previous run saw without a hold
            out[source] = prev_built or prev_good.get(source)
    return out


def red_on_a_later_save(before: dict | None, now: dict | None) -> bool:
    """JEG-2184: this red measured a build from a later save than the last pulse's hold did. The hold step skips a build
    from another save (fidelity_hold.apply_fidelity_holds), so the live build carries no hold until the chain runs.

    Only a strictly later save counts, so one build asks once and a chain run cannot start the next one: it builds from
    the newest save and makes none. measured_built_at must stay out of this: every rebuild moves it, and each run
    would ask for another. A hold without a measured save covers every build. A scoped hold is about the waiting save,
    not the live build. Amber is only a label."""
    from fidelity_hold import later_save  # noqa: PLC0415
    before, now = before or {}, now or {}
    if (now.get("hold_level") or "red") != "red" or now.get("scope"):
        return False
    was, measured = before.get("measured_site"), now.get("measured_site")
    return bool(was and measured and later_save(str(measured), str(was)))


def holds_changed(holds: dict, previous: dict | None, sources) -> bool:
    """Whether the chain must run again to apply these holds: one started, ended, or changed its reason, level or
    scope (JEG-2183: amber to red for the same reason takes the source out of DDF Value) or the star its label names
    (JEG-2381), or a red repeats on a build from a later save (JEG-2184). The previous pulse is the comparison, so a
    hold that stays as it is asks once, and a source that flips asks once per flip."""
    def effect(by_source: dict) -> dict:
        return {k: ((v or {}).get("reason"), (v or {}).get("hold_level") or "red", (v or {}).get("scope"),
                    (v or {}).get("low_star"))
                for k, v in by_source.items() if k in sources}
    before = (previous or {}).get("holds") or {}
    return effect(before) != effect(holds) or any(
        red_on_a_later_save(before.get(k), v) for k, v in holds.items() if k in sources)


def run(sources=SOURCES, *, fetch: Fetcher, store, ident: Identity, site_doc, site_error, report, report_where,
        now: datetime | None = None, extras: dict | None = None, universe: dict | None = None,
        previous: dict | None = None) -> tuple[dict, dict]:
    now = now or utcnow()
    results, divergences = [], {}
    for source in sources:
        res, div = check_source(source, fetch=fetch, store=store, ident=ident, site_doc=site_doc,
                                site_error=site_error, report=report, report_where=report_where, now=now,
                                extras=extras,
                                previous=next((r for r in (previous or {}).get("sources") or []
                                               if r.get("source") == source), None))
        results.append(res)
        divergences[source] = div
    doc = {
        "schema": SCHEMA, "checked_at": iso(now), "run_id": str(uuid.uuid4()),
        "overall": worst(*(r["status"] for r in results)),
        "site": {"url": SITE_FIXTURE, "built_at": (site_doc or {}).get("built_at"), "error": site_error},
        "rules": RULES,
        "holds": {r["source"]: r["hold"] for r in results if r.get("hold")},
        "sources": results,
        "not_covered": NOT_COVERED,
        "requests": len(fetch.log),
        "universe": universe if universe is not None else universe_report(),
    }
    doc["last_good"] = last_good(sources, doc["holds"], site_doc, previous)
    doc["resyncs"] = resync_requests(results, previous, now)
    doc["holds_changed"] = holds_changed(doc["holds"], previous, sources)
    return doc, divergences


# --------------------------------------------------------------------------
# History (Supabase) -- public.fidelity_runs / public.fidelity_divergences
# --------------------------------------------------------------------------

def history_rows(doc: dict, divergences: dict, ident: Identity | None = None) -> tuple[list[dict], list[dict]]:
    """One fidelity_runs row per source and up to MAX_DIVERGENCE_ROWS divergence rows per source."""
    runs, divs = [], []
    finished = doc["checked_at"]
    for r in doc["sources"]:
        run_id = str(uuid.uuid4())
        stages = r["stages"]
        compared = sum((s.get("counts") or {}).get("compared", 0) for s in stages.values())
        diverged = len(divergences.get(r["source"], []))
        blocked = sum(1 for s in stages.values() if s["status"] == "unknown")
        runs.append({
            "run_id": run_id, "pulse_id": doc["run_id"], "check_name": CHECK_NAME, "source": r["source"],
            "status": r["status"], "season": SEASON,
            "week": r.get("chart_week") or r.get("stored_week") or r.get("content_week"),
            "scoring_format": "all", "exit_code": {"green": 0, "amber": 1, "red": 2}.get(r["status"], 1),
            "n_compared": compared, "n_diverged": diverged, "n_blocked": blocked,
            "checks": {k: {kk: vv for kk, vv in v.items()
                           if kk not in ("examples", "unresolved", "reviewed_positions", "grains",
                                         "outside_universe")}
                       for k, v in stages.items()} | {"hold": r.get("hold")},
            "started_at": finished, "finished_at": finished})
        ranked = sorted(divergences.get(r["source"], []),
                        key=lambda d: -abs(d.get("delta") or 0) if d["type"] == "value_mismatch" else 0)
        for d in ranked[:MAX_DIVERGENCE_ROWS]:
            divs.append({
                "run_id": run_id, "check_name": CHECK_NAME, "source": r["source"], "stage": d["stage"],
                "season": SEASON, "week": r.get("chart_week") or r.get("stored_week") or r.get("content_week"), "scoring_format": d["grain"],
                "player_key": d["player_key"], "player_id": ident.uuid(d["player_key"]) if ident else None,
                "player_name": d.get("name"), "canonical_name": ident.name(d["player_key"]) if ident else None,
                "position": d.get("pos"),
                "live_value": _num(d.get("left")), "served_value": _num(d.get("right")),
                "diff": d.get("delta"), "divergence_type": d["type"], "source_url": d.get("source_url"),
                "checked_at": finished})
    return runs, divs


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def write_history(doc: dict, divergences: dict, ident: Identity) -> str:
    import gh_sbclient as sb  # noqa: PLC0415
    runs, divs = history_rows(doc, divergences, ident)
    sb.post("fidelity_runs", runs, prefer="return=minimal")
    for i in range(0, len(divs), 500):
        sb.post("fidelity_divergences", divs[i:i + 500], prefer="return=minimal")
    return f"wrote {len(runs)} fidelity_runs and {len(divs)} fidelity_divergences rows"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def load_site(fetch: Fetcher, path: str | None) -> tuple[dict | None, str | None]:
    if path:
        try:
            return json.loads(Path(path).read_text(encoding="utf-8")), None
        except Exception as e:  # noqa: BLE001
            return None, f"{path}: {type(e).__name__}: {e}"
    st, text, _ = fetch.get(SITE_FIXTURE + f"?pulse={int(time.time())}")
    if st != 200:
        return None, f"{SITE_FIXTURE}: HTTP {st}"
    try:
        return json.loads(text), None
    except ValueError:
        return None, f"{SITE_FIXTURE}: not valid JSON"


def summary_lines(doc: dict) -> list[str]:
    lines = [f"Fidelity pulse {doc['checked_at']}: overall {doc['overall']}"]
    if doc.get("universe"):
        lines.append(f"  Universe     {doc['universe'].get('status'):<7} {doc['universe'].get('summary')}")
    for r in doc["sources"]:
        lines.append(f"  {r['label']:<12} {r['status']:<7} stored week {r['stored_week']} / chart week {r['chart_week']}"
                     + (f"  HOLD {r['hold']['reason']}" if r.get("hold") else ""))
        for name in STAGES:
            s = r["stages"][name]
            lines.append(f"    {name:<20} {s['status']:<7} {s['summary'][:400]}")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "output" / "fidelity-pulse.json"))
    ap.add_argument("--sources", default=",".join(SOURCES))
    ap.add_argument("--site-json", help="read the chart file from disk instead of the live site")
    ap.add_argument("--offline-dir", help="stored_<source>.json + players.json instead of Supabase (local runs)")
    ap.add_argument("--write-supabase", action="store_true", help="append the run to public.fidelity_runs")
    ap.add_argument("--no-relay", action="store_true", help="do not use the USA Today relay")
    ap.add_argument("--resync-dispatches", metavar="PULSE_JSON",
                    help="print the workflows a pulse document asks to dispatch (one per line) and exit")
    ap.add_argument("--previous", default=str(ROOT / "dist" / "modules" / "fidelity-pulse.json"),
                    help="the last published pulse (carries each source's last good chart forward)")
    args = ap.parse_args(argv)
    if args.resync_dispatches:
        doc = json.loads(Path(args.resync_dispatches).read_text(encoding="utf-8"))
        for _source, req in sorted((doc.get("resyncs") or {}).items()):
            if req.get("dispatch") and req.get("workflow"):
                print(req["workflow"])
        return 0

    sources = [s for s in args.sources.split(",") if s]
    unknown = [s for s in sources if s not in SOURCES]
    if unknown:
        ap.error(f"unknown or not yet covered source(s): {unknown}")
    fetch = Fetcher(relay=None if args.no_relay else usatoday_relay)
    store = OfflineStore(Path(args.offline_dir)) if args.offline_dir else SupabaseStore()
    ident = Identity.load(store.players())
    site_doc, site_error = load_site(fetch, args.site_json)
    report, where = load_value_check(fetch=fetch)
    extras = load_extras(fetch, site_doc, utcnow(), store)
    try:
        previous = json.loads(Path(args.previous).read_text(encoding="utf-8")) if args.previous else None
    except (OSError, ValueError):
        previous = None
    doc, divergences = run(sources, fetch=fetch, store=store, ident=ident, site_doc=site_doc,
                           site_error=site_error, report=report, report_where=where, extras=extras,
                           previous=previous)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, default=str) + "\n", encoding="utf-8")
    print("\n".join(summary_lines(doc)))
    print(f"wrote {out}")
    if args.write_supabase:
        try:
            print(write_history(doc, divergences, ident))
        except Exception as e:  # noqa: BLE001 - history is best effort; the artifact is written
            print(f"::warning title=fidelity pulse history::{type(e).__name__}: {str(e)[:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
