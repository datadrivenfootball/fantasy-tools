#!/usr/bin/env python3
"""Sync finished fixture artifacts into the static dashboard and dist output."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from check_reference_freshness import build_report
from lib.repository import REPOSITORY, SITE_URL


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "trade-value-chart"
FIXTURES = ROOT / "data" / "fixtures" / "current"
MODULES = ROOT / "modules"
WEEKLY_VEGAS = ROOT / "weekly_vegas" / "dashboard"
WAIVER_WIRE = ROOT / "waiver_wire" / "dashboard"
DIST = ROOT / "dist"
REFERENCE_FRESHNESS = ROOT / "output" / "reference-freshness.json"
RUNTIME_IMPORT_HEALTH = ROOT / "output" / "source-import-health.json"
FIXTURE_IMPORT_HEALTH = FIXTURES / "source-import-health.json"


def module_dashboard_html(html: str) -> str:
    """Fill the monitor's live links from the same identity as the site build."""
    return html.replace("{{DDF_SITE_URL}}", SITE_URL).replace("{{DDF_GITHUB_REPOSITORY}}", REPOSITORY)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def replace_inline_players(index_html: str, players: dict) -> str:
    start_marker = '<script id="players-data" type="application/json">'
    end_marker = "</script>"
    start = index_html.index(start_marker) + len(start_marker)
    end = index_html.index(end_marker, start)
    payload = json.dumps(players, separators=(",", ":"), ensure_ascii=False)
    return index_html[:start] + payload + index_html[end:]


METHODOLOGY_SCORINGS = ["standard", "half", "full"]
METHODOLOGY_SCORING_LABELS = {
    "standard": "Standard",
    "half": "Half PPR",
    "full": "Full PPR",
}
METHODOLOGY_TEAMS = [8, 10, 12, 14]
METHODOLOGY_POSITION_SOURCES = [
    ("usatoday", "USA Today"),
    ("fantasycalc", "FantasyCalc"),
    ("fantasypros", "FantasyPros"),
    ("cbs", "CBS"),
    ("espn", "ESPN"),
]
# The two-tier value model behind the adjusted view. Baked here so the
# methodology section can describe the actual bench/starter split.
METHODOLOGY_BENCH_SHARE = 0.15
METHODOLOGY_ROSTER = {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "BENCH": 7}


def _methodology_combo(source: str, scoring: str, teams: int) -> str:
    # FantasyCalc variants take the _qb1 combo; every other source uses the
    # plain scoring_teams combo.
    suffix = "_qb1" if source.startswith("fantasycalc") else ""
    return f"{scoring}_{teams}{suffix}"


def build_methodology_payload(fixtures: Path, players_data: dict) -> dict:
    """Bake the numbers behind the 'How we make the charts comparable' section.

    Baked per (scoring x teams) combo so the section follows the chart's
    league settings instead of being pinned to Full PPR / 12 teams.

    combos[<scoring>_<teams>]:
      position_shares: per-position share of each source's fixed pie -- the
        'same pie, different slicing' visual. Sources without that combo
        (e.g. USA Today only ships 12-team) are omitted from that combo.
      adjustments: empty since JEG-539 (the *_adjusted sections are retired).
    Derived from the same fixture the curves render, so the section can
    never drift from the chart.
    """
    comp = read_json(fixtures / "comparison-sources-data.json")
    name2key = comp.get("player_keys", {})
    by_key = {p["player_key"]: p for p in players_data.get("players", [])}

    def pos_of(name: str) -> str:
        return (by_key.get(name2key.get(name)) or {}).get("pos", "?")

    def display_name(name: str) -> str:
        return (by_key.get(name2key.get(name)) or {}).get("name") or name.title()

    def series_values(source: str, combo: str) -> dict:
        series = comp["sources"].get(source, {}).get("combos", {}).get(combo, {})
        # ESPN's DDF-methodology leg is stored under "values" (never reindexed);
        # as-published series use "reindexed".
        return series.get("reindexed") or series.get("values") or {}

    combos = {}
    for scoring in METHODOLOGY_SCORINGS:
        for teams in METHODOLOGY_TEAMS:
            combo_key = f"{scoring}_{teams}"
            position_shares = {}
            for src, label in METHODOLOGY_POSITION_SOURCES:
                vals = series_values(src, _methodology_combo(src, scoring, teams))
                if not vals:
                    continue
                total = sum(vals.values())
                shares = {"QB": 0.0, "RB": 0.0, "WR": 0.0, "TE": 0.0}
                for name, value in vals.items():
                    pos = pos_of(name)
                    if pos in shares:
                        shares[pos] += value
                position_shares[src] = {
                    "label": label,
                    "shares": (
                        {p: round(s / total * 100) for p, s in shares.items()}
                        if total
                        else shares
                    ),
                    "n": len(vals),
                }
            # Only keep combos that have at least one source; an empty combo
            # would render a blank methodology section.
            if position_shares:
                combos[combo_key] = {
                    "scoring": scoring,
                    "scoring_label": METHODOLOGY_SCORING_LABELS[scoring],
                    "teams": teams,
                    "position_shares": position_shares,
                    # The *_adjusted sections and the fit behind the movers were
                    # retired (JEG-539), so the movers/recalibration lab is empty.
                    "adjustments": {},
                }

    return {
        "combos": combos,
        "default_combo": "full_12",
        "bench_share": METHODOLOGY_BENCH_SHARE,
        "roster": METHODOLOGY_ROSTER,
    }


def replace_inline_methodology(index_html: str, payload: dict) -> str:
    start_marker = '<script id="methodology-data" type="application/json">'
    end_marker = "</script>"
    start = index_html.index(start_marker) + len(start_marker)
    end = index_html.index(end_marker, start)
    baked = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return index_html[:start] + baked + index_html[end:]


# Launch 2026-10-08 (Jeremy): the v2 page is the front door at the site root.
# JEG-453 (2026-10-08): the old chart dashboard is no longer published. Its page
# is still built, as the engine page v2 runs hidden: build_v2_page and
# build_inspector_page read it from build/engine/index.html (gitignored, never
# uploaded to Pages), and the render harnesses serve it at /classic/ on their
# own local servers. The published /classic/ redirects to the root, so old
# links keep working.
CLASSIC_DIR = "classic"


def classic_page_html(index_html: str) -> str:
    """The engine page: the old chart dashboard, as the harnesses serve it at /classic/.

    Build-only since JEG-453 (written to build/engine/index.html, never to
    dist/). Laid out for one directory below a site root, so a
    <base href="../"> keeps every relative asset, fetch and data path pointing
    where it always has. A base also re-targets in-page "#x" links at the base
    URL, so those are rewritten to "classic/#x", this same document wherever a
    harness serves it. v2 and the inspector strip the canonical and noindex;
    the body goes into v2 (hidden) unchanged.
    """
    if "<head>" not in index_html or "</title>" not in index_html:
        raise SystemExit("classic page: <head> or <title> missing from app/trade-value-chart/index.html")
    html = index_html.replace("<head>", '<head>\n  <base href="../">', 1)
    html = html.replace('href="#', f'href="{CLASSIC_DIR}/#')
    head_extra = (
        f'\n  <link rel="canonical" href="{SITE_URL}{CLASSIC_DIR}/">'
        '\n  <meta name="robots" content="noindex, follow">'
    )
    title_end = html.index("</title>") + len("</title>")
    return html[:title_end] + head_extra + html[title_end:]


def classic_redirect_html() -> str:
    """dist/classic/index.html since JEG-453: old /classic/ links land on the root.

    Pages has no server-side redirects, so: a meta refresh, a script that
    replaces this history entry, and a plain link. Canonical to the root and
    noindex, so search engines drop /classic/.
    """
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        "  <title>Data Driven Football</title>\n"
        '  <meta name="robots" content="noindex">\n'
        f'  <link rel="canonical" href="{SITE_URL}">\n'
        '  <meta http-equiv="refresh" content="0; url=../">\n'
        '  <script>location.replace("../");</script>\n'
        "</head>\n"
        "<body>\n"
        '  <p>This page has moved to <a href="../">Data Driven Football</a>.</p>\n'
        "</body>\n"
        "</html>\n"
    )


def copy_tree(source: Path, target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)


def build_tag() -> str | None:
    """Identity of the commit this build came from: tv-YYYYMMDD-HHMM-<sha>.

    Derived from HEAD's own commit time, not from now(), so re-running sync on
    the same commit produces the same tag. deploy.sh used to stamp this from
    the wall clock at deploy time; folding it in here keeps `make sync` the
    single publish path without making every sync dirty index.html.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "show", "-s", "--format=%cd-%h", "--date=format:%Y%m%d-%H%M", "HEAD"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    tag = out.stdout.strip()
    return f"tv-{tag}" if out.returncode == 0 and tag else None


def stamp_build_tag(index_html: str, tag: str) -> str:
    stamped = re.sub(
        r'(<meta name="trade-chart-build" content=")[^"]*(">)',
        lambda m: m.group(1) + tag + m.group(2),
        index_html,
    )
    stamped = re.sub(
        r'(<span id="buildStamp">)Build [^<]*(</span>)',
        lambda m: m.group(1) + "Build " + tag + m.group(2),
        stamped,
    )
    # Cache-bust every local asset with the SAME build tag.
    #
    # These ?v= tokens used to be hand-written strings ("20260920-curve-all-
    # scale"). They were never bumped, so the asset URL stayed byte-identical
    # across deploys and returning browsers kept serving the cached file. A
    # deploy that fixed a blank chart therefore left the chart blank for
    # anyone who had loaded the page before -- the server had the fix and the
    # browser would not ask for it. Tying the token to the build tag means a
    # new commit always produces a new URL.
    return re.sub(
        r'(<script src="assets/[A-Za-z0-9._-]+\.js)(\?v=[^"]*)?(")',
        lambda m: m.group(1) + "?v=" + tag + m.group(3),
        stamped,
    )


def import_health_source(root: Path = ROOT) -> Path:
    """Use the freshest valid import-health file.

    The 30-min cron pushes a fresh dist/modules/source-import-health.json with
    every health run, but the gitignored output/ runtime file never exists in
    CI (Pages deploy). A fixture-only fallback silently overwrote the fresh
    pushed dist copy with the stale committed fixture -- on 2026-10-01 the
    served health JSON read 08:37Z while main held 10:07Z. Picking the
    freshest valid candidate keeps the deployed file honest.
    """
    runtime = root / "output" / "source-import-health.json"
    dist_copy = root / "dist" / "modules" / "source-import-health.json"
    fixture = root / "data" / "fixtures" / "current" / "source-import-health.json"
    best, best_ts = fixture, None
    for cand in (runtime, dist_copy, fixture):
        ts = _health_checked_at(cand)
        if ts and (best_ts is None or ts > best_ts):
            best, best_ts = cand, ts
    return best


def _health_checked_at(path: Path):
    """checked_at of a valid health payload, or None (fail-closed skip)."""
    try:
        payload = read_json(path)
    except (OSError, json.JSONDecodeError):
        return None
    if payload.get("schema") != "trade-value-import-health-v1":
        return None
    ts = payload.get("checked_at")
    return ts if isinstance(ts, str) and ts else None


def sync_monitor_fixture(fixtures_dir, modules_dir):
    """Copy the comparison fixture into dist/modules/ (JEG-8).

    The module monitor serves its fixture copy from dist/modules/; make sync
    maintains it from the canonical fixture on every run, like the app copy,
    so a red (fail-closed) rebuild-chain run can't leave it stale. A missing
    fixture fails loudly instead of leaving a stale copy behind.
    """
    from pathlib import Path
    fixtures_dir = Path(fixtures_dir)
    modules_dir = Path(modules_dir)
    src = fixtures_dir / "comparison-sources-data.json"
    if not src.exists():
        raise FileNotFoundError(f"comparison fixture missing: {src}")
    modules_dir.mkdir(parents=True, exist_ok=True)
    dst = modules_dir / "comparison-sources-data.json"
    dst.write_bytes(src.read_bytes())
    return dst


def write_consolidated_export(fixture_path: Path, out_path: Path) -> dict:
    """Write the consolidation watcher's JSON (JEG-424). Fails closed."""
    import hashlib
    from build_consolidated_values import build_rows, reconcile
    from export_consolidated_json import build_export_doc
    raw = fixture_path.read_bytes()
    detail = json.loads(raw)
    rows, diagnostics = build_rows(detail)
    # Cells whose player has no fixture player_key are left out (review), the
    # same rule as the Supabase write (JEG-324 / JEG-380).
    errors = reconcile(rows, detail, diagnostics.get("review_no_player_key", ()))
    if errors:
        raise SystemExit(f"consolidated export: reconciliation failed ({len(errors)} errors), "
                         f"e.g. {errors[:3]}; not publishing")
    doc = build_export_doc(rows, hashlib.sha256(raw).hexdigest())
    out_path.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote consolidation export -> {out_path} ({len(rows)} rows, "
          f"{out_path.stat().st_size} bytes)")
    return doc


def sync_week_history(target: Path) -> None:
    """Per-week source history (pipelines/build_week_history.py): save the
    projection inputs players.json serves (append-only; no Supabase), rebuild
    the index against the fixture being published (which saved week each
    source serves) and copy the week files beside the page. Every week file
    is validated (no-relabel guard); a bad file stops the sync."""
    from build_week_history import HISTORY_DIR, load_weeks, main as build_history
    if not HISTORY_DIR.exists():
        return
    build_history(["--served-only"])
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for path in sorted(HISTORY_DIR.glob("*.json")):
        shutil.copy2(path, target / path.name)
    # The served version of a week when it is not that week's snapshot.
    from build_week_history import load_superseded, write_served_versions
    write_served_versions(json.loads((HISTORY_DIR / "index.json").read_text()), load_superseded(HISTORY_DIR),
                          target / "served.json", load_weeks(HISTORY_DIR))


def publish_ddf_basis(fixture_dest: Path) -> dict:
    """JEG-1886: config/ddf_basis.json's `ddf_basis` block in the published
    fixture copy (the engine and the Python reference read it there). The
    canonical fixture in data/fixtures/ is not modified."""
    from ddf_basis import published_block
    block = published_block()
    doc = read_json(fixture_dest)
    doc["ddf_basis"] = block
    fixture_dest.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    return block


def publish_week_state(fixture_dest: Path, history_root: Path) -> None:
    """JEG-1177: every served source's served_week and published_at, and per
    league setting the week views (default week, sources, missing_sources),
    in the published fixture copy (`week_state`). The canonical fixture in
    data/fixtures/ is not modified. Without a history there is no week view;
    the per-source weeks then come from the section labels."""
    from week_state import published_week_state
    doc = read_json(fixture_dest)
    doc["week_state"] = published_week_state(fixture_dest, history_root, FIXTURES / "players.json")
    fixture_dest.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def publish_draft_page(dist: Path) -> str | None:
    """Build dist/draft/ (JEG-1672). A failure never stops the site sync: dist/draft is removed, a warning is
    printed, and the reason returned, as for answers/ below. tests/test_draft_publish.py covers both paths."""
    try:
        from build_draft_page import build as build_draft_page
        build_draft_page(dist)
        return None
    except (Exception, SystemExit) as exc:  # SystemExit: build_draft_page refuses a page it no longer matches
        reason = str(exc) or type(exc).__name__
        shutil.rmtree(dist / "draft", ignore_errors=True)
        print(f"sync: WARNING draft/ not published: {reason[:2000]}")
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning title=draft/ not published::{reason.splitlines()[0][:300]}")
        return reason


def main() -> int:
    players = read_json(FIXTURES / "players.json")
    import_health = import_health_source()
    # Match the current fixture to saved weeks before judging freshness.
    # A promotion changes built_at, invalidating the previous index; reading
    # it first would fall back to labels and disagree with the page this sync
    # publishes (for example, kept Week 7 inputs labelled Week 8).
    sync_week_history(APP / "assets" / "history")
    # UTC, like every timestamp the report reads: a local date ran a day
    # behind them each evening in Chicago, so fresh inputs read as -1 days
    # old ("unknown") on a locally built monitor.
    # JEG-1180: each source's served week from the week history index.
    freshness = build_report(FIXTURES, REFERENCE_FRESHNESS, datetime.now(timezone.utc).date(),
                             import_health_path=import_health,
                             history_index=ROOT / "data" / "history" / "index.json")
    # JEG-460: source divergence soft check. A warning, never a gate: errors
    # land in the report (status "error") and the build carries on. The
    # per-source status rides in the health report for the dashboard chip.
    from check_source_divergence import freshness_summary, run_soft as run_source_divergence
    divergence = run_source_divergence(ROOT / "output" / "source-divergence.json",
                                       [DIST / "modules" / "source-divergence.json"],
                                       fixture_path=FIXTURES / "comparison-sources-data.json",
                                       players_path=FIXTURES / "players.json")
    freshness["source_divergence"] = freshness_summary(divergence)
    REFERENCE_FRESHNESS.parent.mkdir(parents=True, exist_ok=True)
    REFERENCE_FRESHNESS.write_text(json.dumps(freshness, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # JEG-610 item 2: inject divergence exclusions into the fixture copy so the
    # browser engine can read them at init time (like source_validation). The
    # canonical fixture in data/fixtures/ is not modified.
    divergence_excluded = divergence.get("summary", {}).get("excluded", [])
    fixture_dest = APP / "assets" / "comparison-sources-data.json"
    (APP / "assets").mkdir(parents=True, exist_ok=True)
    if divergence_excluded:
        fixture_data = read_json(FIXTURES / "comparison-sources-data.json")
        fixture_data["divergence_exclusions"] = divergence_excluded
        fixture_dest.write_text(json.dumps(fixture_data, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    else:
        shutil.copy2(FIXTURES / "comparison-sources-data.json", fixture_dest)
    shutil.copy2(REFERENCE_FRESHNESS, APP / "assets" / "reference-freshness.json")
    ddf_basis_block = publish_ddf_basis(fixture_dest)
    print(f"ddf_basis: DDF Value averages the {ddf_basis_block['basis']} (config/ddf_basis.json)")
    publish_week_state(fixture_dest, APP / "assets" / "history")
    # JEG-536 (ES-1, ES-14): the expected-starts building blocks the engine
    # resolves the reader's league weeks and advanced settings against.
    # JEG-1034: content_week first follows the served data (the index above).
    from derive_lineup_parameters import advance_content_week
    history_index = ROOT / "data" / "history" / "index.json"
    if history_index.exists():
        advance_content_week(history_index, ROOT / "config" / "lineup_parameters.json")
    shutil.copy2(ROOT / "config" / "lineup_parameters.json", APP / "assets" / "lineup-parameters.json")
    # JEG-534 MR-23 option (a): lineup signal (display only).
    lineup_signal = ROOT / "config" / "lineup_signal.json"
    if lineup_signal.exists():
        shutil.copy2(lineup_signal, APP / "assets" / "lineup-signal.json")
    # JEG-137 R10: the per-source dataset cards read assets/deadline-checker.json
    # for the slip measurement behind the Grace/Slip rows. Only copied when a
    # checker run has produced it -- the page falls back to the 6h default
    # (unmeasured) when the asset is absent.
    deadline_checker = ROOT / "output" / "deadline-checker.json"
    if deadline_checker.exists():
        shutil.copy2(deadline_checker, APP / "assets" / "deadline-checker.json")

    index_path = APP / "index.html"
    index_html = replace_inline_players(index_path.read_text(encoding="utf-8"), players)
    methodology = build_methodology_payload(FIXTURES, players)
    index_html = replace_inline_methodology(index_html, methodology)
    tag = build_tag()
    if tag:
        index_html = stamp_build_tag(index_html, tag)
    index_path.write_text(index_html, encoding="utf-8")

    # dist/ is exactly what GitHub Pages publishes -- nothing else.
    #
    # This used to also write dist/static/ (a byte-identical second copy of
    # the whole site, which doubled the deployed payload for nothing) and
    # dist/server/index.js (a Cloudflare-style worker stub that Pages never
    # executes). Both were Muse hosting leftovers, as was space.json.
    DIST.mkdir(parents=True, exist_ok=True)
    for name in ("icon.jpg", "404.html"):
        shutil.copy2(APP / name, DIST / name)
    # JEG-1028: what an AI assistant needs to find and use the tools (llms.txt, skill, server card).
    from build_llm_surfaces import build as build_llm_surfaces
    build_llm_surfaces(DIST, SITE_URL)
    # JEG-453: the engine page is build-only; /classic/ publishes a redirect.
    from build_v2_page import ENGINE_PAGE
    ENGINE_PAGE.parent.mkdir(parents=True, exist_ok=True)
    ENGINE_PAGE.write_text(classic_page_html(index_html), encoding="utf-8")
    (DIST / CLASSIC_DIR).mkdir(parents=True, exist_ok=True)
    (DIST / CLASSIC_DIR / "index.html").write_text(classic_redirect_html(), encoding="utf-8")
    copy_tree(APP / "assets", DIST / "assets")

    # The module monitor and the health artifact it reads. Previously both
    # were hand-copied into dist/, so dist/modules/ silently drifted from
    # modules/; generating them here is what keeps the monitor honest.
    dist_modules = DIST / "modules"
    dist_modules.mkdir(parents=True, exist_ok=True)
    (dist_modules / "dashboard.html").write_text(
        module_dashboard_html((MODULES / "dashboard.html").read_text(encoding="utf-8")),
        encoding="utf-8")
    # The consolidation watcher is a modules/ page too — copy it on every sync
    # (JEG-328, 2026-10-03: dist/modules/consolidation.html silently served a
    # stale copy because only dashboard.html was synced here).
    shutil.copy2(MODULES / "consolidation.html", dist_modules / "consolidation.html")
    # JEG-424: live status page for every backend -> frontend surface, and the
    # spec it (and tests/test_published_surfaces.py) reads.
    shutil.copy2(MODULES / "status.html", dist_modules / "status.html")
    shutil.copy2(MODULES / "surfaces.json", dist_modules / "surfaces.json")
    # import_health_source() may resolve to the checked-in dist copy itself
    # (CI picks the freshest valid candidate, which is usually the pushed dist
    # file) -- never copy a file onto itself.
    if import_health.resolve() != (dist_modules / "source-import-health.json").resolve():
        shutil.copy2(import_health, dist_modules / "source-import-health.json")
    # The monitor's fixture copy: kept equal to the canonical fixture on every
    # sync (JEG-8), so it can never silently go stale behind the app copy.
    sync_monitor_fixture(FIXTURES, dist_modules)

    # JEG-482: rank guard. Every published chart's Indexed order must equal
    # its native order in the fixture this build publishes. Fail closed (the
    # deploy gate): the order is the data the page promises. The result is
    # machine-readable for the JEG-480 fidelity pulse.
    from check_rank_guard import run as run_rank_guard
    rank_guard = run_rank_guard(FIXTURES / "comparison-sources-data.json",
                                ROOT / "output" / "rank-guard.json",
                                [dist_modules / "rank-guard.json"])
    if rank_guard["status"] != "pass":
        bad = [f"{c['source']}/{c['combo']} ({c['inversions']})"
               for c in rank_guard["checks"] if not c["ok"]]
        raise SystemExit("rank guard failed: published chart order broken in " + ", ".join(bad))

    # JEG-424: the consolidation watcher's data. Built here, from the same
    # fixture `make validate` checks, so the page only ever shows validated
    # values (public.consolidated_values holds every bake, including ones
    # that never published, and anon cannot read it). Gitignored: Pages runs
    # `make sync` before deploying, so it is regenerated on every deploy.
    # Fail closed: a reconciliation error stops the sync, and so the deploy.
    write_consolidated_export(FIXTURES / "comparison-sources-data.json",
                              DIST / "consolidated-values.json")

    # JEG-206: 8-group VORP totals (position x starter/bench) rewritten on every
    # sync from the freshest DDF two-tier leg. Fails closed (SystemExit) if the
    # leg is missing or the 8 groups do not sum to the overall VORP pie. The
    # bake's existing sync step drives this -- no standalone cron.
    from build_ddf_groups import build_groups_from_leg, find_latest_leg
    try:
        groups_artifact = build_groups_from_leg(
            find_latest_leg(), dist_modules / "ddf-group-vorps.json")
        print(f"Wrote 8-group VORP totals -> {dist_modules / 'ddf-group-vorps.json'} "
              f"(total_vorp={groups_artifact['totals']['total_vorp']})")
    except SystemExit as e:
        # No leg yet (CI may run sync before a bake has happened). Skip with a
        # warning rather than failing the entire sync -- the leg artifact is
        # optional from the dashboard's perspective and the sync step is shared
        # by every deploy. The module is regenerated on the next sync that has
        # a leg to read.
        print(f"WARNING: skipping ddf-group-vorps.json rebuild: {e}", file=sys.stderr)


    # Each dashboard publishes from its own segmented source tree:
    # weekly_vegas/ (Vegas-vs-ECR signals) and waiver_wire/ (waiver board).
    # The published dist/ slugs are unchanged.
    for slug, source_dir in (("weekly-signals", WEEKLY_VEGAS), ("waiver-dashboard", WAIVER_WIRE)):
        source = source_dir / "index.html"
        target = DIST / slug
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target / "index.html")

    # v2 front end: the new layout over the same engine and data (app/v2/).
    # It is the site's front door: written to dist/index.html (root) and
    # dist/v2/index.html (old links), both from the build-only engine page.
    from build_v2_page import build as build_v2_page
    build_v2_page(DIST, site=True)   # JEG-1539: v2 retired from the site (stub at /v2/, build-only shell)

    # Internal math inspector (noindex, linked from no public page): the same
    # engine off-screen, every input and intermediate of the value math shown.
    from build_inspector_page import build as build_inspector_page
    build_inspector_page(DIST)

    # JEG-1534: private preview of the redesigned pages at /next/ (noindex,
    # linked from no public page). Never replaces a live route.
    from build_next_preview import build as build_next_preview
    build_next_preview(DIST, tag)
    # JEG-1730: the source-neutral public version at /public-preview/ (noindex, linked from no page).
    build_next_preview(DIST, tag, source=ROOT / "app" / "public-preview", output="public-preview")

    # JEG-1535: redesign pages that have swapped in, at the root beside the v2 front door (the live engine injected,
    # links to pages not live yet pointed at their live routes); their /next/ copies redirect to the root.
    from build_root_pages import build as build_root_pages
    build_root_pages(DIST, tag)

    # JEG-1672: the draft tool at /draft/ (Jeremy, 2026-12-04: "Publish, but unlinked"; noindex, no page links it).
    publish_draft_page(DIST)

    # DDF Value Logic (JEG-1086, JEG-1107): the values explainer, shown inside
    # Writing > How values work (a frame of this page; opened alone it redirects there). It reads the engine headless from the dist/ built above,
    # so it needs Playwright; without a browser it is skipped locally and a
    # hard error where RENDER_TESTS_REQUIRED=1 (CI).
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        if os.environ.get("RENDER_TESTS_REQUIRED") == "1":
            raise SystemExit("sync: Playwright is required to build value-logic/index.html")
        print("sync: Playwright not installed; skipping value-logic/index.html")
    else:
        from build_values_explainer import main as build_values_explainer
        build_values_explainer(["--skip-sync", "--out", str(DIST / "value-logic" / "index.html")])

    # JEG-1543: the answers version (/answers/, noindex, linked from no public page): DDF outputs only, from the
    # pre-built grid of answer tables, checked by the privacy check. It never stops the full site: on any failure
    # (a privacy finding, or node that cannot run the edge function's .ts modules) dist/answers is removed, so nothing
    # unchecked is published, and tests/test_answers_site.py fails in CI where the tree is required.
    from build_answers_pages import AnswersBuildError, build as build_answers_pages, node_ready
    reason = node_ready()
    if reason is None:
        try:
            build_answers_pages(DIST, tag)
        except AnswersBuildError as exc:
            reason = str(exc)
    if reason is not None:
        shutil.rmtree(DIST / "answers", ignore_errors=True)
        print(f"sync: WARNING answers/ not published: {reason[:2000]}")
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning title=answers/ not published::{reason.splitlines()[0][:300]}")

    # JEG-1886: the projections-cutover announcement on every engine page
    # (removed again when config/ddf_basis.json is switched off).
    from ddf_basis import apply_notice
    noticed = apply_notice(DIST)
    print(f"ddf_basis: announcement on {len(noticed)} html files changed")

    # JEG-1567: last step, after every page (including value-logic) is written.
    from site_noindex import apply_site_noindex
    noindexed = apply_site_noindex(DIST)
    print(f"noindex: {len(noindexed)} html files marked (site_noindex.SITE_NOINDEX)")

    print(f"Dashboard artifacts synced to app/trade-value-chart and dist{f' (build {tag})' if tag else ''}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
