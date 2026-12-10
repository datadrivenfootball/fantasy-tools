#!/usr/bin/env python3
"""NEW FantasyPros trade-value-chart pull (repo replacement, stage 2).

Sits alongside ops/watchdog/pull_usatoday.py and pull_cbs.py — the only
existing repo puller that touches a FantasyPros article is the goal-workspace
lottery/bin/pull_fantasypros_chart.py (outside this repo). The CSVs in
weekly_vegas/data/fantasypros/ are its output.

JEG-86 / Jeremy 2026-10-02 directive: "We need to codify elements of the page
such as the headline to the dataset, so that we do not have these errors,
along with rules on how weeks get coded to datasets." The week on the dataset
must come from the page itself (URL slug + headline/H1), not from the request.

Usage:
  pull_fantasypros.py [--week N] [--write] [--url URL]

--write stores ops/watchdog/pulls/fantasypros-<date>.json (repo-local,
provisional — NOT wired into any live path). Default is a dry run that
prints the discovered URL, headline week, and table counts.
"""
from __future__ import annotations

import argparse
import csv
import html as htmllib
import json
import os
import re
import sys
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import article_discovery as ad
from _common import content_week, fetch, today_ct, REPO

# Auto-discovery: FantasyPros trade-value-chart article slug embeds the week.
# Candidate template (newest week first); discovery walks week N, N-1, N-2
# and returns the first whose page carries a parseable H1/title AND that
# headline's week matches the URL's week. Discovery never silently reuses
# a stale pinned URL.
SECTION_SLUG = ("https://www.fantasypros.com/2026/09/"
                "fantasy-football-trade-value-chart-week-%d-2026/")


# Listings read before falling back to older weeks (GAP-CBS-DISCOVERY-SLUG,
# 2026-10-08): the week-5 article lives under /2026/10/ while the template
# above hard-codes /2026/09/ (WordPress still resolves it today, by slug).
ARTICLES_SITEMAP = "https://www.fantasypros.com/sitemaps/articles-sitemap.php"
_CHART_RE = re.compile(r"trade[- ]value[- ]charts?", re.I)


class DiscoveryFailed(RuntimeError):
    quiet = True


def candidate_urls(week=None):
    week = week or content_week()
    return [SECTION_SLUG % w for w in (week, week - 1, week - 2) if w >= 1]


def _page_matches(url, html, week):
    """The page is the week-`week` chart: its title says a trade value chart
    for that week, and the slug week (when the slug has one) agrees."""
    title = _extract_title_text(html or "")
    if not title or not _CHART_RE.search(title):
        return False
    title_week = extract_week_from_title(title)
    slug_week = extract_week_from_url(url)
    if slug_week is None:
        slug_week = ad.week_in_slug(url)
    return title_week == week and (slug_week is None or slug_week == week)


def _listing_candidates(week, fetch_fn):
    """Trade-value-chart links from the articles news sitemap (titles) and
    the current/previous monthly archives, week-N first."""
    links = []
    st, body = fetch_fn(ARTICLES_SITEMAP)
    if st == 200 and body:
        links += ad.sitemap_entries(body)
    today = today_ct()
    for y, m in ((today.year, today.month),
                 (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)):
        base = "https://www.fantasypros.com/%04d/%02d/" % (y, m)
        st, body = fetch_fn(base)
        if st == 200 and body:
            links += [(u, t) for u, t in ad.links_from_html(body, base)
                      if u.startswith("https://www.fantasypros.com/20")]
    ranked, _ = ad.rank_candidates(
        links, week, lambda u, t: bool(_CHART_RE.search(u) or _CHART_RE.search(t)))
    return ranked, links


def discover_url(week=None, fetch_fn=fetch, llm_fn=None):
    """Week-N chart URL whose page title names a week-N trade value chart.

    Order: the slug template for week N; trade-value-chart links on the
    articles sitemap and monthly archives; the LLM fallback (no-op without
    ANTHROPIC_API_KEY), whose pick must pass the same page check; then the
    template for weeks N-1, N-2 (main() treats an older week as "not
    published yet", loud once the week is overdue). Raises DiscoveryFailed
    when nothing resolves -- never silently reuses a stale pinned URL.
    """
    week = week or content_week()
    tried = []

    def ok(url, w):
        st, html = fetch_fn(url)
        tried.append((url, st))
        return st == 200 and bool(html) and _page_matches(url, html, w)

    if ok(SECTION_SLUG % week, week):
        return SECTION_SLUG % week
    ranked, links = _listing_candidates(week, fetch_fn)
    seen = {ad.url_key(SECTION_SLUG % week)}
    for url in ranked:
        if ad.url_key(url) in seen:
            continue
        seen.add(ad.url_key(url))
        if ok(url, week):
            print("[fantasypros] discovered week %d chart on a listing: %s" % (week, url),
                  flush=True)
            return url
    pool = [(u, t) for u, t in links if ad.url_key(u) not in seen]
    pick = (llm_fn or (lambda w, ls: ad.llm_pick("FantasyPros", w, ls)))(week, pool)
    if pick and ok(pick, week):
        print("[fantasypros] LLM fallback nominated %s: accepted" % pick, flush=True)
        return pick
    for w in (week - 1, week - 2):
        if w >= 1 and ok(SECTION_SLUG % w, w):
            return SECTION_SLUG % w
    raise DiscoveryFailed(
        "no FantasyPros trade chart page found (tried: %s)"
        % [(u.rsplit("/", 2)[-2][:60], s) for u, s in tried])


def _extract_title_text(html):
    """Return the trimmed <title>...</title> text, or the <h1>...</h1> text
    if <title> is absent. Returns None if neither is found.

    Page-title is the more durable evidence: the article publishes with
    "Week N" in the <title> even when the H1 is more verbose. Falls back
    to H1 so a CMS rewrite that drops the <title> still leaves us
    fail-closed evidence instead of silently accepting a non-week page.
    """
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if m:
        t = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        if t:
            return t
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.I | re.S)
    if m:
        t = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        if t:
            return t
    return None


def extract_week_from_url(url: str) -> int | None:
    """Extract week number from the FantasyPros article URL slug.

    URL pattern: .../fantasy-football-trade-value-chart-week-N-2026/
    Returns None if no week found.
    """
    m = re.search(r"trade-value-chart-week-(\d+)-", url)
    return int(m.group(1)) if m else None


def extract_week_from_title(title: str) -> int | None:
    """Extract week number from the article headline / H1 / page title.

    Title pattern: "Week N fantasy football trade value chart" (or any text
    containing "Week N" as a standalone word). e.g. "Week 4 fantasy
    football trade value chart" -> 4. Returns None if no week found.
    """
    m = re.search(r"\bweek\s+(\d+)\b", title, re.I)
    return int(m.group(1)) if m else None


def validate_week_consistency(url: str, title: str,
                              requested_week: int | None) -> dict:
    """Validate that URL week, headline week, and requested week all agree.

    JEG-86 / Jeremy 2026-10-02: the dataset must carry evidence of what week
    it represents, derived from the page headline/title, not just the
    request. Fail-closed: raises RuntimeError on any mismatch. Returns a
    dict with the validated week and the evidence.
    """
    url_week = extract_week_from_url(url)
    title_week = extract_week_from_title(title) if title else None

    if url_week is None:
        raise RuntimeError(
            "FantasyPros URL has no week slug (url=%s). "
            "Refusing to label dataset without week evidence." % url)
    if title_week is None:
        raise RuntimeError(
            "FantasyPros page title contains no 'Week N' (url=%s, "
            "title=%r). Refusing to label dataset without week evidence."
            % (url, (title or "")[:80]))
    if url_week != title_week:
        raise RuntimeError(
            "FantasyPros URL week (%d) != page title week (%d) (url=%s, "
            "title=%r). Page content does not match slug; refusing to label "
            "dataset." % (url_week, title_week, url, (title or "")[:80]))
    if requested_week is not None and url_week != requested_week:
        raise RuntimeError(
            "FantasyPros requested week (%d) != page week (%d) (url=%s). "
            "Page content does not match request; refusing to label dataset."
            % (requested_week, url_week, url))

    return {
        "week": url_week,
        "week_url": url_week,
        "week_titles": [title_week],
        "week_requested": requested_week,
        "title": title,
    }


def pull(url, fetch_fn=fetch):
    """Fetch + extract the page headline (URL slug + <title>/<h1> evidence).

    The FantasyPros chart page embeds its player-by-player values as a
    structured <table>; this stub returns the page-level week evidence
    that JEG-86 demands. The downstream consumer (FantasyPros saver) reads
    the existing fantasypros_trade_chart.csv — JEG-86 is about the week
    label on that dataset, not about re-implementing the table parser
    that already lives in lottery/bin/pull_fantasypros_chart.py.
    """
    st, html = fetch_fn(url)
    if st != 200 or not html:
        raise RuntimeError("fetch failed: status=%r url=%s" % (st, url))
    title = _extract_title_text(html)
    if title is None:
        raise RuntimeError(
            "FantasyPros page has no <title> or <h1> at %s" % url)
    return title


POSITION_HEADINGS = (("quarterback", "QB"), ("running back", "RB"),
                     ("wide receiver", "WR"), ("tight end", "TE"))


def _cell_text(raw):
    return htmllib.unescape(re.sub(r"<[^>]+>", "", raw)).strip()


def published_date(html):
    """Article publication date (YYYY-MM-DD) from article:published_time."""
    m = re.search(r'article:published_time"\s+content="(\d{4}-\d{2}-\d{2})', html)
    return m.group(1) if m else None


# A position heading, or a real <table> element. A heading must close at its
# own level. A table opens only on `<table` followed by whitespace or `>`
# (not `\b`, which also matches before a hyphen), so a custom element such as
# <table-of-contents> cannot open a lazy match that runs on to the next real
# table's close and swallows the heading in between.
_SECTION_RE = re.compile(r"<(h[23])(?=[\s>])[^>]*>(.*?)</\1\s*>|<table(?=[\s>])[^>]*>.*?</table\s*>",
                         re.S | re.I)
# Characters that split a word without showing: soft hyphen, zero-width
# space/joiners, word joiner, BOM.
_INVISIBLE_RE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")


# Markup whose content is not visible text: style and script blocks, comments.
# The Week 12 2026 page's blank <h3> holds a pasted Google Sheets <style> block.
_NON_TEXT_RE = re.compile(r"<(style|script)(?=[\s>])[^>]*>.*?</\1\s*>|<!--.*?-->", re.S | re.I)


def _heading_text(raw):
    visible = _cell_text(_NON_TEXT_RE.sub("", raw))
    return re.sub(r"\s+", " ", _INVISIBLE_RE.sub("", visible)).strip().lower()


def _position_tables(html):
    """-> [(position, table_html)]: each real table that follows a position
    heading. Another heading with text in between resets the position; an
    empty heading does not. The Week 12 2026 page (JEG-1700) puts an empty
    <h3> between "Quarterback ... Trade Value Chart" and the QB table, which
    reset the position, so the QB table was skipped and the ingest failed
    closed four times with "found ['RB', 'WR', 'TE']"."""
    out, pos = [], None
    for m in _SECTION_RE.finditer(html):
        if m.group(1) is not None:
            head = _heading_text(m.group(2))
            if head:
                pos = next((p for k, p in POSITION_HEADINGS if k in head), None)
            continue
        if pos is not None:
            out.append((pos, m.group(0)))
            pos = None
    return out


def _table_cells(table_html):
    trs = re.findall(r"<tr(?=[\s>]).*?</tr\s*>", table_html, re.S | re.I)
    return [[_cell_text(c) for c in re.findall(r"<t[dh](?=[\s>])[^>]*>(.*?)</t[dh]\s*>", tr, re.S | re.I)]
            for tr in trs]


def parse_tables(html):
    """-> [(position, name, team, value)] from the four position tables.

    Each table follows a "<Position> ... Trade Value Chart" heading; the
    position comes from that heading, never guessed from the player. Uses
    the 1QB "Value" column (the saver writes 1QB rows). Fails closed unless
    exactly QB, RB, WR and TE are each found once with rows.
    """
    rows, seen = [], []
    for pos, table in _position_tables(html):
        cells = _table_cells(table)
        header = cells[0] if cells else []
        if "Name" not in header or "Value" not in header:
            raise RuntimeError("FantasyPros %s table has no Name/Value header: %r" % (pos, header))
        i_name, i_team, i_val = header.index("Name"), header.index("Team"), header.index("Value")
        n = 0
        for c in cells[1:]:
            if len(c) <= i_val or not c[i_name]:
                continue
            rows.append((pos, c[i_name], c[i_team], float(c[i_val])))
            n += 1
        if n == 0:
            raise RuntimeError("FantasyPros %s table is empty" % pos)
        seen.append(pos)
    if sorted(seen) != ["QB", "RB", "TE", "WR"]:
        raise RuntimeError("FantasyPros position tables found: %s (need QB, RB, WR, TE once each)\n%s"
                           % (seen, page_outline(html)))
    return rows


# GAP-SUPERFLEX-PUBLISHER-VALUES: the QB table also publishes "2QB Value"
# (FantasyPros' superflex / 2-QB price). QB only: the RB/WR/TE tables have no
# 2-QB column. Saved as qb_slots = 2 rows by save_fantasypros_references.py.
SUPERFLEX_COLUMN = "2QB Value"


def parse_superflex(html):
    """-> {(name, team): 2QB value} from the QB table; {} when the chart has
    no "2QB Value" column (never guessed)."""
    out = {}
    for pos, table in _position_tables(html):
        if pos != "QB":
            continue
        cells = _table_cells(table)
        header = cells[0] if cells else []
        if SUPERFLEX_COLUMN not in header or "Name" not in header:
            return {}
        i_name, i_team, i_sf = header.index("Name"), header.index("Team"), header.index(SUPERFLEX_COLUMN)
        for c in cells[1:]:
            if len(c) <= i_sf or not c[i_name]:
                continue
            try:
                out[(c[i_name], c[i_team])] = float(c[i_sf])
            except ValueError:
                continue
        return out
    return out


def page_outline(html, limit=60):
    """Headings and table tags in page order, for a parse failure's log:
    a changed layout is then diagnosable from the run log alone (JEG-1700,
    Week 12 2026 lost the QB table and the log could not say why)."""
    out = []
    for m in re.finditer(r"<(h[1-6])\b[^>]*>(.*?)</\1\s*>|<(/?table[^\s>]*)[^>]*>", html, re.S | re.I):
        if m.group(1):
            out.append("  %s %r" % (m.group(1).lower(), _cell_text(m.group(2))[:80]))
        else:
            out.append("  <%s> at %d" % (m.group(3), m.start()))
        if len(out) >= limit:
            out.append("  ...")
            break
    return "page outline:\n" + "\n".join(out)


def write_saver_inputs(url, html, week, csv_path, log_path, players=None):
    """Resolve names to player_key and write the CSV + fetch-log entry that
    pipelines/save_fantasypros_references.py reads. Unresolved or ambiguous
    names are left out and reported, never guessed."""
    sys.path.insert(0, os.path.join(REPO, "pipelines"))
    from save_espn_cbs_references import build_registry, fetch_players, resolve_canonical
    published = published_date(html)
    if not published:
        raise RuntimeError("FantasyPros page has no article:published_time at %s" % url)
    registry = build_registry(players if players is not None else fetch_players())
    superflex = parse_superflex(html)
    clean, review = [], []
    for pos, name, team, value in parse_tables(html):
        # FantasyPros prints curly apostrophes (D’Andre); the players table uses straight ones.
        key, rec, _ = resolve_canonical(name.replace("‘", "'"), pos, registry)
        if key is None:
            review.append((pos, name, team, value))
            continue
        sf_value = superflex.get((name, team)) if pos == "QB" else None
        clean.append({"player_key": key, "name": rec["full_name"], "team": team,
                      "value_1": value, "source_name": name, "position": pos,
                      "value_2qb": "" if sf_value is None else sf_value})
    if not clean:
        raise RuntimeError("FantasyPros resolved zero players; not writing")
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["player_key", "name", "team", "value_1",
                                           "source_name", "position", "value_2qb"])
        w.writeheader()
        w.writerows(clean)
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "ok": True, "published": published, "review_count": len(review),
                             "rows": len(clean), "url": url, "week": week}) + "\n")
    return clean, review


def pull_bake_id(week, now=None):
    """fpwk<week>_<UTC date>t<HHMM>_v1: one bake per pull. A date-only id let a
    second save on the same day upsert over the first (bake_id is in the
    unique grain)."""
    now = now or datetime.now(timezone.utc)
    return "fpwk%d_%st%s_v1" % (week, now.strftime("%Y-%m-%d"), now.strftime("%H%M"))


def latest_saved_values(sb, week):
    """{player_key: native_value} of the week's newest saved bake (standard
    scoring; FantasyPros publishes one scoring-agnostic Value column)."""
    rows = sb.get_all(
        "source_trade_values",
        params="?select=player_key,native_value,bake_id,created_at&source=eq.fantasypros"
               "&variant=eq.as_published&season=eq.2026&scoring=eq.standard&qb_slots=eq.1"
               "&week=eq.%d" % week)
    return values_of_latest_bake(rows)


def values_of_latest_bake(rows):
    bakes = {}
    for r in rows or []:
        bakes.setdefault(r.get("bake_id"), []).append(r)
    if not bakes:
        return {}
    newest = max(bakes, key=lambda b: (max(str(r.get("created_at") or "") for r in bakes[b]),
                                       str(b or "")))
    return {int(r["player_key"]): float(r["native_value"]) for r in bakes[newest]
            if r.get("player_key") is not None and r.get("native_value") is not None}


def csv_values(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return {int(r["player_key"]): float(r["value_1"]) for r in csv.DictReader(fh)
                if (r.get("player_key") or "").strip() and (r.get("value_1") or "").strip()}


def content_diff(saved, new):
    """None when identical, else a short description of what moved."""
    added, removed = set(new) - set(saved), set(saved) - set(new)
    changed = [k for k in set(new) & set(saved) if abs(new[k] - saved[k]) > 1e-9]
    if not (added or removed or changed):
        return None
    return "%d added, %d removed, %d changed" % (len(added), len(removed), len(changed))

OVERDUE_AFTER_DAYS = 2


def _not_published(week, detail, save):
    """Quiet skip while the week is young; DISCOVERY_OVERDUE (exit 1) once
    the current content week is OVERDUE_AFTER_DAYS old (a discovery miss
    must not look like "not published yet" forever)."""
    if save and ad.is_overdue(week, content_week, OVERDUE_AFTER_DAYS, today_ct()):
        print("[fantasypros] DISCOVERY_OVERDUE: no week %d chart found %d+ days into "
              "week %d; discovery is probably missing a published article (%s). "
              "Find the URL and re-run with --url, then fix discovery."
              % (week, OVERDUE_AFTER_DAYS, week, detail), file=sys.stderr, flush=True)
        return 1
    print("week %d chart not published yet; skipping (%s)" % (week, detail), flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", type=int, default=None)
    ap.add_argument("--url", default=None,
                    help="explicit article URL (manual override; skips discovery)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--save", action="store_true",
                    help="--saver-inputs, then write the week to Supabase via "
                         "save_fantasypros_references (skips a week already saved)")
    ap.add_argument("--dry-run", action="store_true", help="with --save: no DB write")
    ap.add_argument("--force", action="store_true", help="with --save: save even if the week is in the DB")
    ap.add_argument("--saver-inputs", action="store_true",
                    help="parse the chart, resolve players, and write the CSV + "
                         "fetch log that save_fantasypros_references.py reads")
    args = ap.parse_args()

    want = args.week or content_week()
    try:
        url = args.url or discover_url(want)
    except DiscoveryFailed as e:
        return _not_published(want, str(e), args.save)
    print("url:", url, flush=True)
    found = extract_week_from_url(url) or ad.week_in_slug(url)
    if args.save and not args.url and found is not None and found < want:
        return _not_published(want, "newest is week %s (%s)" % (found, url), args.save)
    title = pull(url)
    print("title:", title, flush=True)

    # JEG-86 / Jeremy 2026-10-02: codify the week from page elements.
    # The dataset must carry evidence of what week it represents,
    # derived from the page headline/title, not just the request.
    week_info = validate_week_consistency(url, title, args.week)
    print("week validated: %d (url=%d, titles=%s, requested=%s)" % (
        week_info["week"], week_info["week_url"],
        week_info["week_titles"], week_info["week_requested"]), flush=True)

    if args.write:
        outdir = os.path.join(REPO, "ops", "watchdog", "pulls")
        os.makedirs(outdir, exist_ok=True)
        outp = os.path.join(outdir, "fantasypros-%s.json" % date.today().isoformat())
        with open(outp, "w") as f:
            json.dump({"url": url, "fetched_at": date.today().isoformat(),
                       "week": week_info["week"],
                       "week_evidence": week_info,
                       "title": title}, f)
        print("wrote", outp)

    if args.save:
        sys.path.insert(0, os.path.join(REPO, "pipelines"))
        import save_fantasypros_references as saver
        wk = week_info["week"]
        have = saver.count_rows(
            "source_trade_values",
            "?select=player_key&source=eq.fantasypros&variant=eq.as_published"
            "&season=eq.2026&week=eq.%d" % wk)
        # A saved week is no longer a skip by itself (refresh-cadence,
        # 2026-10-08): FantasyPros edits the article mid-week, so the new pull
        # is compared with the week's latest saved bake below and saved as a
        # new bake only when the published values differ, or when the week was
        # saved without its 2QB Value column (GAP-SUPERFLEX-PUBLISHER-VALUES).
        compare_with_saved = have > 0 and not args.force
        have_sf = saver.count_rows(
            "source_trade_values",
            "?select=player_key&source=eq.fantasypros&variant=eq.as_published"
            "&season=eq.2026&week=eq.%d&qb_slots=eq.2" % wk) if compare_with_saved else 0
        args.saver_inputs = True

    if args.saver_inputs:
        sys.path.insert(0, os.path.join(REPO, "pipelines"))
        import save_fantasypros_references as saver
        st, html = fetch(url)
        if st != 200 or not html:
            raise RuntimeError("fetch failed: status=%r url=%s" % (st, url))
        clean, review = write_saver_inputs(url, html, week_info["week"],
                                           str(saver.FP_CSV), str(saver.FP_FETCH_LOG))
        print("saver inputs: %d players -> %s, %d unresolved: %s" % (
            len(clean), saver.FP_CSV, len(review),
            ["%s %s" % (r[0], r[1]) for r in review]))

    if args.save:
        if compare_with_saved:
            from save_espn_cbs_references import _sb
            saved = latest_saved_values(_sb(), week_info["week"])
            diff = content_diff(saved, csv_values(saver.FP_CSV))
            if diff is None and have_sf == 0 and parse_superflex(html):
                diff = "saved without its 2QB Value column"
            if diff is None:
                print("week %d unchanged since the latest saved bake (%d players); skipping"
                      % (week_info["week"], len(saved)), flush=True)
                return 0
            print("week %d revised since the latest saved bake: %s; saving a new bake"
                  % (week_info["week"], diff), flush=True)
        res = saver.save_fantasypros(saver.FP_CSV, dry_run=args.dry_run, week=week_info["week"],
                                     bake_id=pull_bake_id(week_info["week"]))
        print("INGEST OK fantasypros week=%d written=%d review=%d bake_id=%s" % (
            week_info["week"], res["written"], res["review_count"], res["bake_id"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())