#!/usr/bin/env python3
"""ESPN projections pull -> files/espn_projections.csv (+ weekly file).

WHAT THIS IS: ESPN's own season/weekly fantasy projections (Mike Clay's
model powers the ESPN fantasy game, per ESPN). These are EXPERT/MODEL
numbers, NOT market money. Labeled "ESPN projections" everywhere -- never
Vegas, never market, never consensus.

SNAPSHOT MODEL (same as pull_sharplineup_ros.py): this scheduled script is
the ONLY thing that touches the network. It persists everything to our
CSVs. Nothing reads ESPN live. A dead API -> FAILED log line + nonzero
exit; snapshot preserved.

WIRED 2026-09-16 (user decision): this leg feeds the trade-value chart's
ESPN leg and the compare dashboard. The leg is ESPN's fantasy
projections (Mike Clay model per ESPN) -- explicitly NOT
sportsbook/market money; label "ESPN projections" everywhere, never
Vegas, never market, never consensus.

CADENCE: daily 06:10 CT, CONDITIONAL. ESPN exposes no timestamp, so the
script hashes the normalized parsed payload and compares it to the stored
hash:
  - hash unchanged (and not --force) -> log "no update, snapshot current",
    exit 0, CSVs untouched
  - hash changed or --force -> full pull + snapshot rewrite

METHODOLOGY (empirically determined 2026-09-16, see pull log):
  - Stat IDs calibrated against nflverse 2026 week-1 actuals (never the
    stale community doc):
      3=pass_yds, 4=pass_tds, 24=rush_yds, 25=rush_tds,
      53=receptions, 42=rec_yds, 43=rec_tds
    (id 23 = rush attempts, unscored; id 58 = targets, unscored)
  - Blocks filtered to seasonId=2026 ONLY. ESPN's feed mixes 2025 blocks
    into the same stats array with no other discriminator (caught: Josh
    Allen's 2025 week-1 394-yd game sitting beside his 2026 334-yd game).
  - ROS semantics: ESPN's season block (source=1, period=0, split=0) is a
    full-season forecast built on PROJECTED (not actual) week 1 -- it is
    neither clean ROS nor banked+ROS (Gibbs rush: season block 1429 vs
    wk1proj+rest 1678, 15% drift). The unambiguous ROS leg is therefore
    SUM of weekly projection blocks (source=1, split=1, seasonId=2026)
    over weeks not yet played, through Week 17 (LAST_COUNTED_WEEK, JEG-2109:
    fantasy seasons end there). The stored weekly rows still run through Week
    18, and the hold_* columns carry the sum through Week 18 for the Razzball
    hold only. Played weeks are detected empirically from
    actuals blocks (source=0); the season block is stored as the
    season_block_half_ppr diagnostic column so drift stays auditable.
  - No duplicate (source, period, split, seasonId) blocks observed for
    2026 projections; duplicates would be logged, first wins.

IDENTITY: resolved through the shared Supabase IdentityMap snapshot
(lottery/bin/identity.py). FAIL CLOSED: unknown names, ambiguous heuristic
matches, and position mismatches are logged and EXCLUDED -- never written
under a guessed identity.
"""
import csv
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BIN = Path(__file__).resolve().parent
# Support --out and --meta args for GitHub Actions (defaults to goal dir paths)
_args = sys.argv[1:]
_out_idx = _args.index("--out") if "--out" in _args else -1
_meta_idx = _args.index("--meta") if "--meta" in _args else -1

REPO = BIN.parent
GOAL = BIN.parent.parent                      # football-signal-database-and-app
if not (GOAL / "files").is_dir():
    # JEG-102: repo / CI layout. There is no goal workspace beside the repo; keep
    # working files inside the repo's gitignored output/ instead of beside it.
    GOAL = REPO / "output" / "espn_pull"
FILES = GOAL / "files"
HIDDEN = GOAL / "hidden_files"
LOG = HIDDEN / "espn_projections_runs.log"
# The CSV the site is built from; the season's final one once Week 17 is over (JEG-2109).
COMMITTED_CSV = REPO / "data" / "inputs" / "espn_projections.csv"
SEASON_CSV = Path(_args[_out_idx + 1]) if _out_idx >= 0 and _out_idx + 1 < len(_args) else FILES / "espn_projections.csv"
WEEKLY_CSV = FILES / "espn_weekly_projections.csv"
META = Path(_args[_meta_idx + 1]) if _meta_idx >= 0 and _meta_idx + 1 < len(_args) else HIDDEN / "espn_projections_meta.json"
SIDECAR = HIDDEN / "espn_ros_ppg.json"
FORCE = "--force" in _args  # bypass the hash no-op (backfills only)
# JEG-521 G4 (a)/(b): also write the weekly actual and projection blocks the
# pull already fetches, as JSON rows, for save_espn_weekly.py to store.
_wk_idx = _args.index("--weekly-out") if "--weekly-out" in _args else -1
WEEKLY_OUT = (Path(_args[_wk_idx + 1])
              if _wk_idx >= 0 and _wk_idx + 1 < len(_args) else None)

sys.path.insert(0, str(BIN))
from check_espn_bake_csv import ROW_FLOORS as ESPN_ROW_FLOORS  # noqa: E402
# Migrated from waiver_wire/pipeline/bin/identity (archived 2026-10-07).
# The legacy shim in pipelines/lib/ preserves the identical public API
# (norm_name, IdentityMap, SNAP). New identity work uses layered_identity.
sys.path.insert(0, str(REPO / "pipelines" / "lib"))
import legacy_identity as ident  # noqa: E402  (shared Supabase IdentityMap snapshot)
from games_remaining import LAST_COUNTED_WEEK, LAST_NFL_WEEK  # noqa: E402
from lib import final_week  # noqa: E402
import nfl_week  # noqa: E402

# SNAP now points at data/inputs/ directly; the fallback path is kept for
# any layout that still has an alternate snapshot.
IDENTITY_SNAPSHOT = (Path(ident.SNAP) if Path(ident.SNAP).exists()
                     else REPO / "data" / "inputs" / "player_identity_map.json")

API = ("https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2026/"
       "segments/0/leaguedefaults/3?scoringPeriodId=0&view=kona_player_info")
TEAMS_API = ("https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/126.0 Safari/537.36",
      "X-Fantasy-Source": "kona",
      "X-Fantasy-Platform": "kona-web"}
SEASON_ID = 2026
# slotId -> position (ESPN defaultPositionId uses the same codes)
SLOTS = ((0, "QB"), (2, "RB"), (4, "WR"), (6, "TE"))
POSITIONS = ("QB", "RB", "WR", "TE")
POS_IDS = {"QB": 1, "RB": 2, "WR": 3, "TE": 4}

# ESPN stat id -> our ROS column (calibrated 2026-09-16 vs nflverse wk1)
STATMAP = (("3", "r_pass_yds"), ("4", "r_pass_tds"),
           ("24", "r_rush_yds"), ("25", "r_rush_tds"),
           ("53", "r_receptions"), ("42", "r_rec_yds"), ("43", "r_rec_tds"))
# half-PPR weights (same as the vegas leg: no INT/fumbles, books don't price)
W = {"r_pass_yds": 0.04, "r_pass_tds": 4.0, "r_rush_yds": 0.10,
     "r_rush_tds": 6.0, "r_receptions": 0.5, "r_rec_yds": 0.10,
     "r_rec_tds": 6.0}

# Fallback team map (fetched live each run; this is 2026-09-16's copy)
TEAM_FALLBACK = {
    1: "ATL", 2: "BUF", 3: "CHI", 4: "CIN", 5: "CLE", 6: "DAL", 7: "DEN",
    8: "DET", 9: "GB", 10: "TEN", 11: "IND", 12: "KC", 13: "LV", 14: "LAR",
    15: "MIA", 16: "MIN", 17: "NE", 18: "NO", 19: "NYG", 20: "NYJ",
    21: "PHI", 22: "ARI", 23: "PIT", 24: "LAC", 25: "SF", 26: "SEA",
    27: "TB", 28: "WSH", 29: "CAR", 30: "JAX", 33: "BAL", 34: "HOU",
}


def now_ct():
    return datetime.now(ZoneInfo("America/Chicago"))


def ensure_output_dirs():
    """JEG-102: the goal workspace had files/ and hidden_files/; a CI checkout does not.
    The atomic writers below put their temp files in these directories."""
    for d in (FILES, HIDDEN):
        d.mkdir(parents=True, exist_ok=True)


def log_line(status, detail):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{now_ct().strftime('%Y-%m-%d %H:%M %Z')} | "
                f"espn-projections-pull | {status}: {detail}\n")


def api_get(url, xfilter=None):
    h = dict(UA)
    if xfilter is not None:
        h["X-Fantasy-Filter"] = json.dumps(xfilter)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def fetch_position(slot, source):
    """One polite request per (position, source). No split-type filter so
    each player carries season + weekly blocks in one response."""
    filt = {"players": {
        "filterSlotIds": {"value": [slot]},
        "filterStatsForSourceIds": {"value": [source]},
        "sortAppliedStatTotal": {"sortAsc": False, "sortPriority": 3,
                                "value": "1120260"},
        "limit": 400, "offset": 0}}
    return api_get(API, filt)["players"]


def _validate_team_map(m):
    """Integrity contract for the team map (live or fallback): exactly 32
    teams, unique integer ids, unique uppercase abbreviations. Raises on
    failure — a corrupt map would silently misattribute teams (fail-closed)."""
    ids = list(m.keys())
    abbrs = list(m.values())
    assert len(m) == 32, f"team map has {len(m)} teams, expected 32"
    assert len(set(ids)) == 32, "duplicate team ids in team map"
    assert len(set(abbrs)) == 32, "duplicate abbreviations in team map"
    assert all(isinstance(i, int) for i in ids), "non-integer team id"
    assert all(isinstance(a, str) and a.isupper() and a.isalpha()
               and 2 <= len(a) <= 3 for a in abbrs), \
        f"bad abbreviation in team map: {abbrs}"
    return m


def load_team_map(problems):
    try:
        d = api_get(TEAMS_API)
        m = {int(t["team"]["id"]): t["team"]["abbreviation"]
             for t in d["sports"][0]["leagues"][0]["teams"]}
        return _validate_team_map(m)  # raises unless exactly 32 valid teams
    except AssertionError as e:
        problems.append(f"team-map-invalid ({e}); using baked fallback")
    except Exception as e:  # noqa: BLE001
        problems.append(f"team-map-fetch-failed ({e}); using baked fallback")
    problems.append("team-map-verified-fallback: 32/32 teams, ids+abbrs unique")
    return _validate_team_map(dict(TEAM_FALLBACK))


def espn_eligible(ros):
    """True when ESPN projects any scoring stat for the rest of the season.

    GAP-ESPN-ZEROED-STORED (JEG-480): the old rule was per position (an RB
    needed rushing yards, a WR receptions or receiving yards), so fullbacks
    ESPN projects only as receivers (Alec Ingold 12.82 half PPR) and a WR
    projected only on rushes (Barion Brown) were flagged ineligible, and the
    saver stored their projection as 0 while the chart priced ESPN's number."""
    return any(float(v or 0) != 0 for v in ros.values())


# JEG-574: a game counts as played for a team when ESPN holds actual-stat
# blocks for at least this many of that team's players in the week.
MIN_TEAM_BLOCKS = 3
# A week is played league-wide when this many teams have played it. Thursday
# night alone (2 teams) never qualifies; a full slate (32 minus byes) does.
MIN_PLAYED_TEAMS = 20


def team_played_weeks(acts, team_map):
    """JEG-574: ({team: {weeks that team's game was played}}, [league-wide
    played weeks]) from the 2026 actual-stat blocks.

    The old rule counted blocks per week (>= 20 means played), so Thursday
    night's 20-35 skill-player blocks marked the whole week played for all 32
    teams until the Tuesday pull. Played is now decided per team: a team has
    played a week once ESPN holds actuals for MIN_TEAM_BLOCKS of its players.
    The league-wide list (weeks MIN_PLAYED_TEAMS or more teams have played)
    only labels the pull; ros windows are per team."""
    counts = {}
    for pos in POSITIONS:
        for p in acts.get(pos, []):
            if not isinstance(p, dict):
                continue
            pl = p.get("player", {})
            team = team_map.get(int(pl.get("proTeamId") or 0), "")
            if not team:
                continue
            for s in pl.get("stats", []):
                wk = s.get("scoringPeriodId")
                if (s.get("seasonId") == SEASON_ID
                        and s.get("statSourceId") == 0
                        and s.get("statSplitTypeId") == 1
                        and isinstance(wk, int) and 1 <= wk <= 18
                        and (s.get("stats") or {})):
                    key = (team, wk)
                    counts[key] = counts.get(key, 0) + 1
    by_team = {}
    for (team, wk), c in counts.items():
        if c >= MIN_TEAM_BLOCKS:
            by_team.setdefault(team, set()).add(wk)
    n_teams = {}
    for wks in by_team.values():
        for wk in wks:
            n_teams[wk] = n_teams.get(wk, 0) + 1
    league = sorted(wk for wk, n in n_teams.items() if n >= MIN_PLAYED_TEAMS)
    return by_team, league


def team_ros_weeks(played_by_team, league_played, wk_pts):
    """JEG-574: the weeks still to play for one team. A week is out when the
    team played it. A week the league has played that the team did not is a
    bye (nothing projected) and is out too; with a projection it is a game
    not yet played (a late game when the pull ran) and stays in.
    `wk_pts` is the team's best projected player points by week."""
    return [w for w in range(1, 19)
            if w not in played_by_team
            and not (w in league_played and wk_pts.get(w, 0.0) == 0.0)]


def unresolved_ros_half_ppr(pl, ros_weeks):
    """Half-PPR points ESPN projects for a player over `ros_weeks` (sum of
    the 2026 weekly projection blocks, first block per week), so an
    unresolved name is reported only when ESPN actually projects him."""
    seen_weeks, pts = set(), 0.0
    for s in pl.get("stats", []):
        if (s.get("seasonId") != SEASON_ID or s.get("statSourceId") != 1
                or s.get("statSplitTypeId") != 1):
            continue
        wk = s.get("scoringPeriodId")
        if wk not in ros_weeks or wk in seen_weeks:
            continue
        seen_weeks.add(wk)
        st = s.get("stats") or {}
        pts += sum(float(st.get(sid, 0) or 0) * W[col] for sid, col in STATMAP)
    return round(pts, 2)


def canonical_registry(problems):
    """The canonical players registry (lib/canonical_players, public.players),
    or None when Supabase is not reachable (local runs without credentials).
    A miss is noted, never fatal: names then resolve through the snapshot
    only, as before."""
    try:
        import canonical_players  # noqa: PLC0415 -- pipelines/lib on sys.path
        return canonical_players.load_registry()
    except Exception as e:  # noqa: BLE001
        problems.append(f"canonical-registry-unavailable ({type(e).__name__}: {e}); "
                        "names the identity snapshot misses stay unresolved")
        return None


def resolve_identity(imap, name, pos, problems, registry=None):
    """ESPN name -> (canonical_key, display) or None (fail closed).

    The identity snapshot first (its keys are the CSV's player_norm labels
    the ESPN leg joins on); a name the snapshot does not carry resolves
    through the canonical players table (JEG-438 single resolver,
    lib/canonical_players.resolve_with_reason, position-checked) -- the
    snapshot is a static file and missed active players ESPN projects
    (Joshua Palmer, Tyler Goodson, Austin Ekeler: GAP-USAT-SAVER-LEGACY-
    RESOLVER / JEG-480). The row is then labelled with the players table's
    full_name, so every downstream resolver finds the same player_key, and
    its player_norm is canonical_players.norm_plain(full_name), the label
    convention the snapshot keys and the fixture slugs follow (suffix
    dropped: "Anthony Tyus III" -> "anthony tyus"; the legacy norm_name kept
    "iii" and broke tests.test_static_export's anchor join, chain run
    37944395121)."""
    key = ident.norm_name(ident.shared_alias_spelling(name))
    canon = None
    if key in imap.alias_to_canonical:
        canon = imap.alias_to_canonical[key]
    elif key in imap.chart_keys:
        canon = key
    else:
        h = imap.heuristic(key)
        if h:
            canon = h
            problems.append(f"heuristic-identity: {name!r} -> {canon!r} "
                            f"(add to registry)")
    if canon is None and registry is not None:
        import canonical_players  # noqa: PLC0415
        pkey, why = canonical_players.resolve_with_reason(
            name, position=pos, registry=registry)
        if pkey is not None:
            full = registry.by_key[pkey]["full_name"]
            problems.append(f"canonical-identity: {name!r} ({pos}) -> "
                            f"player_key {pkey} {full!r}")
            return canonical_players.norm_plain(full), full
        problems.append(f"identity-unresolved: {name!r} ({pos}; canonical: {why})")
        return None
    if canon is None:
        problems.append(f"identity-unresolved: {name!r} ({pos})")
        return None
    entry = imap.canonical.get(canon, {})
    if entry.get("pos") and entry["pos"] != pos:
        problems.append(f"identity-pos-mismatch: {name!r} ESPN={pos} "
                        f"registry={entry['pos']}")
        return None
    display = (entry.get("name") or
               " ".join(w.capitalize() for w in canon.split(" ")))
    if registry is not None:
        # One identity rule for the CSV and the stored rows (JEG-480): a
        # snapshot match the canonical resolver rejects (the saver then
        # leaves it out) would put a player on the chart that Supabase does
        # not hold. 2026-10-09: Riley Nowakowski (ESPN RB, players TE) and
        # Jackson Meeks (ESPN TE, players WR).
        import canonical_players  # noqa: PLC0415
        if (canonical_players.resolve(display, position=pos, registry=registry) is None
                and canonical_players.resolve(name, position=pos, registry=registry) is None):
            _key, why = canonical_players.resolve_with_reason(display, position=pos, registry=registry)
            problems.append(f"identity-unresolved: {name!r} ({pos}; snapshot "
                            f"{canon!r}, canonical: {why})")
            return None
    return canon, display


def write_weekly_blocks(out_dir, proj, acts, team_map, played, ros_weeks):
    """JEG-521 G4: every 2026 weekly actual and projection block, one row per
    ESPN player per week (pipelines/lib/espn_weekly.py), written before the
    payload-hash no-op so a run with unchanged projections still stores new
    actuals. Identity is resolved by the saver, not here."""
    import espn_weekly  # noqa: PLC0415 -- pipelines/lib on sys.path
    out_dir.mkdir(parents=True, exist_ok=True)
    pulled_at = datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds")
    for name, payload, source in (("espn_weekly_actuals.json", acts, espn_weekly.ACTUAL),
                                  ("espn_weekly_projections.json", proj, espn_weekly.PROJECTION)):
        rows, notes = espn_weekly.weekly_rows(payload, source, team_map, SEASON_ID)
        doc = {"source": "espn", "stat_source": source, "season": SEASON_ID,
               "pulled_at": pulled_at, "played_weeks": played,
               "ros_weeks": ros_weeks, "basis": espn_weekly.BASIS,
               "notes": notes, "rows": rows}
        with tempfile.NamedTemporaryFile("w", dir=str(out_dir), delete=False) as tf:
            json.dump(doc, tf)
            tmp = tf.name
        os.replace(tmp, out_dir / name)
        print(f"weekly blocks: {name} {len(rows)} rows", flush=True)


def final_vintage(path):
    """The date of a CSV that is the season's final one (every row covers only the
    last counted week, from a pull inside that week), or None."""
    try:
        with open(path, newline="", encoding="utf-8") as f:
            seen = {(r.get("weeks_covered"), (r.get("espn_snapshot_date") or "")[:10]) for r in csv.DictReader(f)}
    except OSError:
        return None
    week, day = next(iter(seen)) if len(seen) == 1 else (None, "")
    inside = final_week.week_start().isoformat() <= day <= final_week.last_day().isoformat()
    return day if inside and week == f"{LAST_COUNTED_WEEK}-{LAST_COUNTED_WEEK}" else None


def keep_final():
    """JEG-2109: after the last counted week the season's final CSV is handed on as it
    is, so a later pull never changes a final value (ESPN moves and drops players after
    the season). False while the site has no CSV of the week's last day: the pull then
    runs, on the same week and stamped with that day, so a missed Monday is made up."""
    day = final_vintage(COMMITTED_CSV)
    if day != final_week.last_day().isoformat():
        return False
    ensure_output_dirs()
    if SEASON_CSV.resolve() != COMMITTED_CSV.resolve():
        shutil.copyfile(COMMITTED_CSV, SEASON_CSV)
    META.write_text(json.dumps({"source": "espn", "vintage": day, "season_id": SEASON_ID,
                                "ros_weeks": [LAST_COUNTED_WEEK], "final": True, "identity_unresolved": []}, indent=1))
    log_line("SUCCESS", f"source=espn; Week {LAST_COUNTED_WEEK} is over; the final CSV of {day} is kept")
    print(f"Week {LAST_COUNTED_WEEK} is over: the season's final projections ({day}) are kept")
    return True


from content_observations import acquired, acquisition_entry


@acquisition_entry('espn')
def main():
    if WEEKLY_OUT is None and final_week.is_final() and keep_final():
        return 0
    problems = []
    t0 = time.time()

    # ---- 0. fetch: 4 positions x (projections + actuals) ----
    proj, acts = {}, {}
    try:
        for slot, pos in SLOTS:
            proj[pos] = fetch_position(slot, 1)
            time.sleep(0.5)
            acts[pos] = fetch_position(slot, 0)
            time.sleep(0.5)
    except Exception as e:  # noqa: BLE001
        log_line("FAILED", f"source=espn; pull failed ({e}). "
                           f"0 rows written; snapshot preserved")
        print(f"FAILED: pull: {e}", file=sys.stderr)
        return 1
    n_players = sum(len(v) for v in proj.values())
    print(f"fetched {n_players} player payloads "
          f"({time.time()-t0:.1f}s)", flush=True)

    team_map = load_team_map(problems)
    imap = ident.IdentityMap(
        chart_keys=json.load(open(IDENTITY_SNAPSHOT))["canonical"].keys(),
        snapshot_path=IDENTITY_SNAPSHOT)

    # ---- 1. played weeks, detected empirically from 2026 actuals ----
    team_played, played = team_played_weeks(acts, team_map)
    ros_weeks = [w for w in range(1, 19) if w not in played]
    print(f"played weeks (league-wide, per-team detection): {played}; "
          f"unplayed weeks: {ros_weeks[0] if ros_weeks else '-'}-"
          f"{ros_weeks[-1] if ros_weeks else '-'}", flush=True)
    if WEEKLY_OUT is not None:
        write_weekly_blocks(WEEKLY_OUT, proj, acts, team_map, played, ros_weeks)

    # JEG-2109 (Jeremy, 2026-12-24, "A"): the average ends at the last counted
    # week. ros_weeks stays every unplayed week: the stored weekly rows above
    # and the Razzball hold's reference (hold_*) still run through Week 18.
    counted_weeks = [w for w in ros_weeks if w <= LAST_COUNTED_WEEK]
    hold_weeks, counted_out = ros_weeks, not counted_weeks
    if counted_out and nfl_week.today_ny() >= final_week.week_start():
        # The last counted week is the season's final one. ESPN keeps a played
        # week's projection as it was, so the average stays on it: the same
        # numbers on every later pull, and a game still to come (Monday night)
        # keeps its updates.
        counted_weeks = [LAST_COUNTED_WEEK]
        hold_weeks = list(range(LAST_COUNTED_WEEK, LAST_NFL_WEEK + 1))

    # ---- 2. parse + identity (fail closed) ----
    registry = canonical_registry(problems)
    # Players ESPN projects that no resolver could name: written to the meta
    # so the saver reports them as identity misses (identity_queue, the
    # identity-unmatched monitor) instead of dropping them silently.
    unresolved = []
    priced, seen = [], set()
    dup_blocks = 0
    for pos in POSITIONS:
        for p in proj[pos]:
            if not isinstance(p, dict):
                continue
            pl = p.get("player", {})
            name = pl.get("fullName", "")
            dpid = pl.get("defaultPositionId")
            if dpid != POS_IDS[pos]:
                # slot filter is positional; a mismatch is a data oddity
                problems.append(f"pos-slot-mismatch: {name!r} slot={pos} "
                                f"defaultPositionId={dpid}; skipped")
                continue
            res = resolve_identity(imap, name, pos, problems, registry)
            if res is None:
                ros_pts = unresolved_ros_half_ppr(pl, counted_weeks)
                if ros_pts:
                    unresolved.append({
                        "player": name, "pos": pos,
                        "team": team_map.get(int(pl.get("proTeamId") or 0), ""),
                        "ros_half_ppr": ros_pts})
                continue
            canon, display = res
            if canon in seen:
                problems.append(f"identity-collision: {name!r} -> "
                                f"{canon!r} already priced; excluded")
                continue
            # collect 2026 projection blocks
            weekly, season_blk = {}, None
            n_dup = 0
            for s in pl.get("stats", []):
                if s.get("seasonId") != SEASON_ID or s.get("statSourceId") != 1:
                    continue
                sp, splt = s.get("scoringPeriodId"), s.get("statSplitTypeId")
                if splt == 1 and isinstance(sp, int) and 1 <= sp <= 18:
                    if sp in weekly:
                        n_dup += 1
                        continue  # first wins; logged below
                    weekly[sp] = {str(k): v
                                  for k, v in (s.get("stats") or {}).items()}
                elif sp == 0 and splt == 0 and season_blk is None:
                    season_blk = {str(k): v
                                  for k, v in (s.get("stats") or {}).items()}
            if n_dup:
                dup_blocks += n_dup
                problems.append(f"dup-weekly-block: {display} "
                                f"{n_dup} duplicate 2026 weekly blocks; "
                                f"first kept")
            if not weekly:
                problems.append(f"no-weekly-blocks: {display} ({pos}); "
                                f"excluded")
                continue
            tid = pl.get("proTeamId") or 0
            team = team_map.get(int(tid), "")
            seen.add(canon)
            priced.append({"canon": canon, "display": display, "pos": pos,
                           "team": team, "weekly": weekly,
                           "season_blk": season_blk or {}})

    print(f"identity-resolved: {len(priced)} players", flush=True)

    # Fail closed if any position is below its per-position floor.
    # A short page would silently zero every missing player (JEG-2104).
    for pos, floor in ESPN_ROW_FLOORS.items():
        n = sum(1 for p in priced if p["pos"] == pos)
        if n < floor:
            log_line("FAILED", f"source=espn; {pos} only {n} players (floor {floor}); "
                               "0 rows written; snapshot preserved")
            print(f"FAILED: {pos} only {n} players (floor {floor})", file=sys.stderr)
            return 1

    # ---- 3. weekly components -> ROS sums, scoring ----
    rcols = [c for _, c in STATMAP]
    for p in priced:
        # per-week component dicts (all 18 weeks, for the weekly file)
        p["weeks"] = {}
        for w in range(1, 19):
            st = p["weekly"].get(w, {})
            p["weeks"][w] = {col: float(st.get(sid, 0) or 0)
                             for sid, col in STATMAP}
    # JEG-574: per-team best projected points by week (all 18 weeks), so a
    # team's rest-of-season window starts at its own next game and a past bye
    # is told from a game not yet played.
    team_wk_max = {}
    for p in priced:
        if not p["team"]:
            continue
        d = team_wk_max.setdefault(p["team"], {})
        for wk in range(1, 19):
            pts = sum(p["weeks"][wk][c] * W[c] for c in rcols)
            if pts > d.get(wk, 0.0):
                d[wk] = pts
    # JEG-624: every row sums the one league window (counted_weeks). JEG-574's
    # per-team window put "5-18" and "6-18" in one CSV and the bake failed
    # closed; a team that played Thursday keeps that game in its ROS until the
    # league rolls over (MIN_PLAYED_TEAMS), then the whole CSV moves together.
    for p in priced:
        p["ros_weeks"] = counted_weeks
        ros = {c: round(sum(p["weeks"][w][c] for w in p["ros_weeks"]), 1)
               for c in rcols}
        p["ros"] = ros
        p["ros_half_ppr"] = round(sum(ros[c] * W[c] for c in rcols), 2)
        # JEG-2109: ESPN over every unplayed week, summed the same way. Only
        # the Razzball hold (JEG-555) reads it: Razzball's rate still covers
        # Week 18, so it is compared with an ESPN rate that does too.
        hold = {c: round(sum(p["weeks"][w][c] for w in hold_weeks), 1) for c in rcols}
        p["hold_half_ppr"] = round(sum(hold[c] * W[c] for c in rcols), 2)
        p["hold_receptions"] = hold["r_receptions"]
        p["hold_projected_games"] = sum(
            1 for w in hold_weeks if any(p["weeks"][w][c] != 0 for c in rcols))
        sb = p["season_blk"]
        sb_pts = sum(float(sb.get(sid, 0) or 0) * W[col]
                     for sid, col in STATMAP)
        p["season_block_half_ppr"] = round(sb_pts, 2)
        p["eligible"] = espn_eligible(ros)
        # JEG-535 (MR-20 option a): count of ROS weeks where ESPN projects
        # any scoring stat. This is the number of games ESPN expects the
        # player to play -- the per-game-played denominator.
        p["espn_projected_games"] = sum(
            1 for w in p["ros_weeks"]
            if any(p["weeks"][w][c] != 0 for c in rcols))

    priced.sort(key=lambda p: -p["ros_half_ppr"])

    acquired('espn', [dict(canon=p['canon'], pos=p['pos'], weeks=p['weekly'])
                      for p in priced], complete=not problems)

    # JEG-2109: the weekly store asked only for the weekly blocks (written above)
    # and goes on saving after the last counted week (Week 17 results, Week 18
    # projections, then Week 18 results). Here, after the row floors, so a short
    # ESPN page still stops it. Every counted week played before the calendar
    # reaches the last one is a bad page: no CSV, the last good one stays.
    if counted_out:
        none_left = f"no unplayed week through Week {LAST_COUNTED_WEEK}"
        if WEEKLY_OUT is not None:
            log_line("SUCCESS", f"source=espn; {none_left}; weekly blocks written, no average")
            print(f"{none_left}: weekly blocks written, no rest-of-season average")
            return 0
        if not counted_weeks:
            log_line("FAILED", f"source=espn; {none_left}; 0 rows written; snapshot preserved")
            print(f"FAILED: {none_left}", file=sys.stderr)
            return 1

    # ---- 4. change detection: hash of normalized payload ----
    h = hashlib.sha256()
    # JEG-2109: the counted weeks are part of the content. The same blocks
    # summed over another window are other numbers.
    h.update(f"weeks:{counted_weeks[0]}-{counted_weeks[-1]}|".encode())
    for p in priced:
        h.update(p["canon"].encode())
        h.update(p["pos"].encode())
        for w in range(1, 19):
            for c in rcols:
                h.update(f"{w}:{c}:{p['weeks'][w][c]:.4f}|".encode())
    digest = h.hexdigest()[:32]
    # A first pull after the last counted week is still that week's capture.
    vintage = min(now_ct().date(), final_week.last_day()).isoformat()

    prev = {}
    try:
        prev = json.load(open(META))
    except Exception:  # noqa: BLE001
        pass
    if not FORCE and prev.get("payload_hash") == digest:
        log_line("SUCCESS",
                 f"source=espn projections; no update, snapshot current "
                 f"(payload hash {digest} unchanged since "
                 f"{prev.get('vintage', '?')}); CSVs untouched")
        print(f"no update: payload hash unchanged ({digest}); CSVs untouched")
        return 0

    # ---- 5. atomic writes ----
    ensure_output_dirs()
    def fmt1(x):
        return f"{x:.1f}"

    def fmt2(x):
        return f"{x:.2f}"

    season_cols = (["player", "player_norm", "pos", "team",
                   "has_espn_projection", "eligible"] + rcols +
                   ["ros_half_ppr", "weeks_covered", "espn_projected_games",
                    "season_block_half_ppr", "espn_snapshot_date",
                    "hold_half_ppr", "hold_receptions",
                    "hold_projected_games", "hold_weeks_covered"])
    with tempfile.NamedTemporaryFile("w", dir=str(FILES), delete=False,
                                     newline="") as tf:
        w = csv.writer(tf)
        w.writerow(season_cols)
        for p in priced:
            w.writerow([p["display"], p["canon"], p["pos"], p["team"],
                        "True", "True" if p["eligible"] else "False"] +
                       [fmt1(p["ros"][c]) for c in rcols] +
                       [fmt2(p["ros_half_ppr"]),
                        f"{p['ros_weeks'][0]}-{p['ros_weeks'][-1]}",
                        str(p["espn_projected_games"]),
                        fmt2(p["season_block_half_ppr"]), vintage,
                        fmt2(p["hold_half_ppr"]), fmt1(p["hold_receptions"]),
                        str(p["hold_projected_games"]),
                        f"{hold_weeks[0]}-{hold_weeks[-1]}"])
        tmp_season = tf.name
    weekly_cols = (["player", "pos", "team", "week"] + rcols +
                   ["half_ppr", "espn_snapshot_date"])
    with tempfile.NamedTemporaryFile("w", dir=str(FILES), delete=False,
                                     newline="") as tf:
        w = csv.writer(tf)
        w.writerow(weekly_cols)
        for p in priced:
            for wk in range(1, 19):
                wk_pts = sum(p["weeks"][wk][c] * W[c] for c in rcols)
                w.writerow([p["display"], p["pos"], p["team"], wk] +
                           [fmt1(p["weeks"][wk][c]) for c in rcols] +
                           [fmt2(wk_pts), vintage])
        tmp_weekly = tf.name
    meta = {"source": "espn", "leg_label": "ESPN projections",
            "model": "Mike Clay (per ESPN: powers the ESPN fantasy game)",
            "vintage": vintage, "payload_hash": digest,
            "season_id": SEASON_ID, "played_weeks": played,
            "ros_weeks": counted_weeks,
            "stat_keys": {sid: col for sid, col in STATMAP},
            "stat_key_calibration": "nflverse 2026 week-1 actuals, 2026-09-16",
            "ros_method": "sum of weekly projection blocks over unplayed "
                          f"weeks through Week {LAST_COUNTED_WEEK}; ESPN season block is a full-season "
                          "forecast on projected (not actual) week 1, "
                          "stored as season_block_half_ppr diagnostic",
            "coverage": {pos: sum(1 for p in priced if p["pos"] == pos)
                         for pos in POSITIONS},
            "n_priced": len(priced),
            "identity_unresolved": unresolved,
            "n_problems": len(problems)}
    with tempfile.NamedTemporaryFile("w", dir=str(HIDDEN), delete=False) as tf:
        json.dump(meta, tf, indent=1)
        tmp_meta = tf.name
    # ROS ppg sidecar (per-scoring legs): team bye = the ROS week where
    # the MAX weekly half_ppr across that team's priced players is 0
    # (team-level, so injured players can't fake a bye);
    # games_remaining = len(team ros weeks) - (1 if bye in them else 0), per team (JEG-574).
    # standard/full-PPR legs derive from receptions (verified 2026-09-16:
    # PPR - Standard equals receptions exactly):
    #   standard = half - 0.5*receptions; ppr = half + 0.5*receptions.
    team_bye = {}
    for tm, d in team_wk_max.items():
        zero = [wk for wk in counted_weeks if d.get(wk, 0.0) == 0.0]
        team_bye[tm] = zero[0] if zero else None
    side_players = {}
    for p in priced:
        bye = team_bye.get(p["team"])
        tros = p["ros_weeks"]
        gr = len(tros) - (1 if bye in tros else 0)
        # JEG-535 (MR-20a): the count of ROS weeks where ESPN projects any
        # scoring stat for this player (games played). Recorded only: since
        # JEG-702 the ppg below divides by team games (gr).
        eg = p["espn_projected_games"]
        half = p["ros_half_ppr"]
        rec = p["ros"]["r_receptions"]
        ros_std = round(half - 0.5 * rec, 2)
        ros_ppr = round(half + 0.5 * rec, 2)
        side_players[p["canon"]] = {
            "display": p["display"], "pos": p["pos"], "team": p["team"],
            "player_norm": p["canon"],
            "games_remaining": gr, "espn_expected_games": eg,
            "bye_week": bye,
            "ros_weeks": tros,
            "espn_complete": bool(p["eligible"]),
            "ros": {"standard": ros_std, "half_ppr": half, "ppr": ros_ppr},
            # JEG-702 (Jeremy 2026-10-16, "Undo ESPN only"): ppg is per
            # team game (games_remaining, bye excluded), the pre-JEG-535
            # basis, matching bake_players.py and the DDF leg.
            "ppg": {
                "standard": round(ros_std / gr, 2) if gr else 0.0,
                "half_ppr": round(half / gr, 2) if gr else 0.0,
                "ppr": round(ros_ppr / gr, 2) if gr else 0.0},
        }
    sidecar = {"source": "espn", "leg_label": "ESPN projections",
               "vintage": vintage, "payload_hash": digest,
               "ros_weeks": counted_weeks, "players": side_players}
    with tempfile.NamedTemporaryFile("w", dir=str(HIDDEN), delete=False) as tf:
        json.dump(sidecar, tf, indent=1)
        tmp_side = tf.name
    # shutil.move handles cross-device moves (CI writes to /tmp via --out).
    shutil.move(tmp_season, SEASON_CSV)
    shutil.move(tmp_weekly, WEEKLY_CSV)
    shutil.move(tmp_meta, META)
    os.replace(tmp_side, SIDECAR)

    # ---- 6. log ----
    excl = [x for x in problems
            if x.startswith(("identity-unresolved", "identity-pos-mismatch",
                             "identity-collision", "no-weekly-blocks",
                             "pos-slot-mismatch"))]
    n_elig = sum(1 for p in priced if p["eligible"])
    detail = (f"source=espn projections (Mike Clay model); vintage={vintage}; "
              f"hash={digest}; {len(priced)} priced ({n_elig} eligible) / "
              f"{len(excl)} excluded"
              + (f" ({'; '.join(excl[:12])}"
                 + ("; ..." if len(excl) > 12 else "") + ")" if excl else "") +
              f"; ROS=weeks {counted_weeks[0]}-{counted_weeks[-1]} weekly-sum "
              f"(played weeks detected: {played}); "
              f"stat keys 3/4/24/25/53/42/43 calibrated vs nflverse wk1; "
              f"season_block stored as diagnostic; "
              f"weekly file: {len(priced) * 18} player-weeks")
    log_line("SUCCESS", detail)
    for x in problems:
        print("  note: " + x, file=sys.stderr)
    print(f"wrote {len(priced)} season rows + {len(priced) * 18} weekly rows "
          f"(vintage {vintage}, hash {digest})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
