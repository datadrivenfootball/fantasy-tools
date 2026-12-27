#!/usr/bin/env python3
"""Derive the expected-starts parameters from the project's own data (JEG-521 G2, G3).

The expected-starts value (docs/methodology.md "Expected-starts value", ES-*)
needs, per position:

  m_pos        the per-game missed-game hazard of a healthy rostered player
               (injury, benching, rest) over the rest-of-season window;
  bye share    the fraction of remaining team-weeks that are byes;
  sigma_rel    the relative uncertainty of a player's rest-of-season per-game
               level, with an absolute floor sigma_floor (points per game).

Nothing here is assumed. Every number is measured from files in the repo:

  data/inputs/weekly_actuals_2024_2026.csv   realized fantasy points per
      player-game, 2024, 2025 and 2026 weeks 1-4 (QB/RB/WR/TE). Exported
      2026-10-09 from Supabase public.v_player_game_actuals joined to
      public.games / public.players / public.teams (the SQL is in
      docs/methodology.md ES-A). A row exists when the player recorded a stat
      line; no row in a week his team played is a missed game.
  data/inputs/nfl_schedule_2024_2026.json    the weeks each team plays, per
      season (public.games). The missing week is the bye.
  data/inputs/weekly_actuals_nflverse_2015_2025.csv.gz and
  data/inputs/nfl_schedule_2015_2025.json    the same two things for 2015-2025
      from nflverse's public weekly stats (stats_player_week_<year>.csv and
      games.csv, 2026-10-09; MR-24). Keyed by nflverse player id, not
      player_key, so they serve the hazard and noise estimates only. A
      played-but-scoreless game is a 0-point row there, so it counts as
      played. The hazard is pooled over these eleven seasons; the Supabase
      file's 2024-2025 is reported beside it as a cross-check.
  data/inputs/nfl_byes_2026.json             the 2026 bye table (cross-checked
      against the schedule by tests/test_derive_lineup_parameters.py).
  data/fixtures/current/players.json         this week's per-game projections
      from ESPN, CBS rest of season and Razzball (espn_ppg, cbsros_ppg,
      rz_ppg) and the Sleeper injury status.
  data/history/week-N.json                   the per-game projections each
      source served in earlier content weeks.

Estimators
----------
m_pos (G3). For each past season and each selection window W_sel = weeks
1..k, rank players at a position by mean points per game over W_sel (at least
MIN_GAMES games), keeping only players who played their team's last game in
W_sel ("healthy at valuation"; a player already out is priced by the
projections, not by m). The top S_p are the starters and the next b_p the
bench, where S_p / b_p are the 12-team allocation counts (ES-2). Over the
measurement window weeks k+1 to the season's last week minus one (the final
week is excluded: contenders rest starters), a team game with no stat line is
a missed game. m_pos = missed / team games, pooled
over seasons and windows, with a normal-approximation 95% interval. The
split into temporary (he played again later) and season-ending absences is
reported. Selecting on the past and measuring on the future avoids survivor
bias (a season-total ranking only picks players who stayed healthy).

Bye share. Over the rest-of-season window (content week + 1 .. 18), the
fraction of team-weeks that are byes, league-wide: 30 of 32 teams have a bye
after week 5 in 2026, so 30 / (32 x 13).

sigma (G2). Two estimates, documented as stand-ins until realized projection
error can be measured (G4):
  (a) cross-source spread: for every healthy player at least two of ESPN, CBS
      rest of season and Razzball project, the sample standard deviation of
      the three per-game projections over their mean, at the league's
      scoring. Reported by level bucket. sigma_rel is the median over the
      players ranked between S_p / 2 and N_p (the band the start-worthy
      question is about); sigma_floor is the median absolute spread below
      the starter count (deep players, where a relative sigma vanishes).
  (b) week-to-week movement: for each projection source and consecutive pair
      of content weeks in data/history, the relative change of each player's
      per-game projection, demeaned by the position median (ESPN's history
      carries a known level shift, GAP-GAMES-REMAINING-STALE), robust scale
      1.4826 x MAD. That is one week's drift of the level; the drift over the
      remaining window grows with the square root of the weeks left to
      resolve, reported at h = weeks remaining / 2.
  Also reported, for context only: the realized weekly noise of starters
  (standard deviation of weekly points over their mean, 2024-2025), which is
  what a manager faces when setting a lineup and is much larger than either
  sigma above.

Usage
-----
    python3 pipelines/derive_lineup_parameters.py [--out output/lineup-parameters.json]
        [--report output/lineup-parameters.md] [--teams 12] [--scoring ppr]
        [--content-week N]

Exit 0 always; this is analysis, not a gate.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ACTUALS = REPO / "data" / "inputs" / "weekly_actuals_2024_2026.csv"
SCHEDULE = REPO / "data" / "inputs" / "nfl_schedule_2024_2026.json"
HISTORY_ACTUALS = REPO / "data" / "inputs" / "weekly_actuals_nflverse_2015_2025.csv.gz"
HISTORY_SCHEDULE = REPO / "data" / "inputs" / "nfl_schedule_2015_2025.json"
BYES = REPO / "data" / "inputs" / "nfl_byes_2026.json"
# JEG-540: weekly projections, 2018-2026 (internal measurement source only).
SLEEPER_WEEKLY = REPO / "data" / "inputs" / "weekly_projections_sleeper.csv.gz"
PLAYERS = REPO / "data" / "fixtures" / "current" / "players.json"
HISTORY = REPO / "data" / "history"
OUT = REPO / "output" / "lineup-parameters.json"
REPORT = REPO / "output" / "lineup-parameters.md"
CONFIG = REPO / "config" / "lineup_parameters.json"
SCHEMA = "lineup-parameters/1"

POSITIONS = ("QB", "RB", "WR", "TE")
SCORINGS = ("standard", "half_ppr", "ppr")
PPG_FIELDS = {"espn": "espn_ppg", "cbsros": "cbsros_ppg", "razzball": "rz_ppg"}
# Sleeper statuses that mean the player is not available this week.
UNAVAILABLE = frozenset({"Out", "IR", "Doubtful", "PUP", "Sus", "NA", "DNR"})
# Roster constants: 1 QB / 2 RB / 2 WR / 1 TE / 1 FLEX / K / DEF, 7 bench
# (JEG-563, the shared convention default from JEG-559 roster_convention.py).
# Bench weights = dedicated starters x backups_per_starter (market_bench.json).
DEDICATED = {"QB": 1, "RB": 2, "WR": 2, "TE": 1}
FLEX = 1
BENCH = 7
BENCH_MIX_12 = {"QB": 88, "RB": 166, "WR": 206, "TE": 40}
MIN_GAMES = 3
LAST_MEASURED_WEEK = 17  # week 18: contenders rest starters (18-week seasons)
SELECTION_WINDOWS = ((1, 5), (1, 9))
SEASONS = (2024, 2025)
HISTORY_SEASONS = tuple(range(2015, 2026))
MAD_TO_SD = 1.4826
# es-value-001 (Jeremy, JEG-533, 2026-10-09): injury history weighted toward
# recent seasons by default (half-life 5 seasons, MR-25); "all" = equal weight.
RECENCY_HALF_LIFE = 5.0
INJURY_HISTORY = ("recent", "all")
OBJECTIVES = ("season", "regular", "playoffs")
DEFAULT_LEAGUE_WEEKS = {"regular_season_end": 14, "playoff_weeks": [15, 17]}
LATE_WEEKS = 3
MIN_PPG_FOR_MOVEMENT = 5.0


# --------------------------------------------------------------------------- roster


def dhondt(seats: int, weights: dict, order=POSITIONS) -> dict:
    alloc = {p: 0 for p in weights}
    for _ in range(max(0, seats)):
        best, best_q = None, -1.0
        for p in order:
            if p not in weights:
                continue
            q = weights[p] / (alloc[p] + 1)
            if q > best_q + 1e-15:
                best, best_q = p, q
        alloc[best] += 1
    return alloc


def pool_sizes(teams: int) -> dict:
    """Starter and rostered counts per position at `teams` on the default
    roster. The flex slots are split evenly between RB and WR here (the live
    engine fills them by each source's own values, VP-2.2c; for a historical
    pool the even split is the neutral choice and is reported)."""
    bench = dhondt(round(teams * BENCH), dict(BENCH_MIX_12))
    starters = {p: teams * DEDICATED[p] for p in POSITIONS}
    flex = teams * FLEX
    starters["RB"] += flex // 2
    starters["WR"] += flex - flex // 2
    return {p: {"starters": starters[p], "bench": bench[p], "rostered": starters[p] + bench[p]}
            for p in POSITIONS}


# --------------------------------------------------------------------------- inputs


def load_actuals(path=ACTUALS) -> list:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for r in rows:
        out.append({"season": int(r["season"]), "week": int(r["week"]), "player_key": int(r["player_key"]),
                    "pos": r["pos"], "team": r["team"],
                    "pts": {"standard": float(r["std"]), "half_ppr": float(r["half_ppr"]), "ppr": float(r["ppr"])}})
    return out


def load_actuals_nflverse(path=HISTORY_ACTUALS) -> list:
    """The 2015-2025 nflverse export (gzip CSV: season, week, player_id, name,
    pos, team, std, half_ppr, ppr). player_key is the nflverse id (a string)."""
    import gzip
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [{"season": int(r["season"]), "week": int(r["week"]), "player_key": r["player_id"],
             "pos": r["pos"], "team": r["team"],
             "pts": {"standard": float(r["std"]), "half_ppr": float(r["half_ppr"]), "ppr": float(r["ppr"])}}
            for r in rows]


def last_measured_week(schedule: dict, season: int) -> int:
    """The season's final week minus one (16 for 2015-2020, 17 from 2021)."""
    return max(w for weeks in schedule[season].values() for w in weeks) - 1


def load_schedule(path=SCHEDULE) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return {int(season): {team: [int(w) for w in weeks] for team, weeks in teams.items()}
            for season, teams in doc["seasons"].items()}


def load_history(root=HISTORY) -> dict:
    """{week: {source: {player_key: [std, half, ppr]}}} for the projection sources."""
    docs = {}
    for path in sorted(Path(root).glob("week-*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        week = int(doc["week"])
        docs[week] = {k: v["ppg"] for k, v in doc["sources"].items() if v.get("kind") == "projection"}
    return docs


# --------------------------------------------------------------------------- m_pos


def _player_weeks(actuals, season, lo, hi, scoring):
    pts = defaultdict(dict)
    teams = defaultdict(Counter)
    for r in actuals:
        if r["season"] == season and lo <= r["week"] <= hi:
            key = (r["player_key"], r["pos"])
            pts[key][r["week"]] = r["pts"][scoring]
            teams[key][r["team"]] += 1
    return pts, teams


def missed_game_rates(actuals, schedule, season, select_window, measure_window, sizes,
                      scoring="ppr", healthy_at_valuation=True, min_games=MIN_GAMES) -> dict:
    """Per position: {starters|bench|rostered: {missed, games, temporary, season_ending, players}}.

    Selection: rank by mean points per game over select_window (>= min_games
    games); with healthy_at_valuation, the player must have played his team's
    last game inside the selection window. Measurement: over measure_window,
    each team game with no stat line is a missed game."""
    s_lo, s_hi = select_window
    m_lo, m_hi = measure_window
    sel, sel_teams = _player_weeks(actuals, season, s_lo, s_hi, scoring)
    meas, _ = _player_weeks(actuals, season, m_lo, m_hi, scoring)
    sched = schedule[season]
    out = {}
    for pos in POSITIONS:
        cands = []
        for key, weeks in sel.items():
            if key[1] != pos or len(weeks) < min_games:
                continue
            team = sel_teams[key].most_common(1)[0][0]
            if team not in sched:
                continue
            if healthy_at_valuation:
                team_weeks = [w for w in sched[team] if w <= s_hi]
                if not team_weeks or team_weeks[-1] not in weeks:
                    continue
            cands.append((key, team, statistics.mean(weeks.values())))
        cands.sort(key=lambda c: (-c[2], c[0][0]))
        n_s, n_b = sizes[pos]["starters"], sizes[pos]["bench"]
        groups = {"starters": cands[:n_s], "bench": cands[n_s:n_s + n_b], "rostered": cands[:n_s + n_b]}
        res = {}
        for name, group in groups.items():
            missed = games = temporary = season_ending = 0
            for key, team, _ in group:
                team_games = [w for w in sched[team] if m_lo <= w <= m_hi]
                played = [w for w in team_games if w in meas.get(key, {})]
                miss = [w for w in team_games if w not in meas.get(key, {})]
                games += len(team_games)
                missed += len(miss)
                if miss:
                    if played and max(played) > max(miss):
                        temporary += len(miss)
                    else:
                        season_ending += len(miss)
            res[name] = {"missed": missed, "games": games, "temporary": temporary,
                         "season_ending": season_ending, "players": len(group),
                         "rate": (missed / games) if games else None}
        out[pos] = res
    return out


def recency_weights(seasons, half_life=RECENCY_HALF_LIFE) -> dict:
    """Weight of each season's team games: 0.5 ** (age / half_life), age 0 =
    the latest season (es-value-001, MR-25: five-season half-life)."""
    last = max(seasons)
    return {s: 0.5 ** ((last - s) / half_life) for s in seasons}


def late_window(schedule, season, weeks=LATE_WEEKS) -> tuple:
    """The season's fantasy-playoff weeks: the `weeks` weeks before the final
    week (15-17 in an 18-week season, 14-16 in a 17-week one)."""
    final = max(w for ws in schedule[season].values() for w in ws)
    return (final - weeks, final - 1)


def pooled_rates(actuals, schedule, sizes, seasons=SEASONS, windows=SELECTION_WINDOWS,
                 last_week=None, scoring="ppr", season_weights=None, late=False) -> dict:
    """m_pos pooled over seasons and selection windows, per group, with a
    normal-approximation 95% interval and the per-cell detail. last_week None
    = each season's final week minus one (last_measured_week). late=True
    measures in the season's fantasy-playoff weeks (late_window) instead of
    weeks k+1 to the end. season_weights {season: w} gives `weighted_rate`
    = sum w x missed / sum w x games beside the equal-weight `rate` (the
    interval is the equal-weight one)."""
    cells = []
    acc = {pos: {g: Counter() for g in ("starters", "bench", "rostered")} for pos in POSITIONS}
    wacc = {pos: {g: [0.0, 0.0] for g in ("starters", "bench", "rostered")} for pos in POSITIONS}
    for season in seasons:
        if season not in schedule:
            continue
        last = last_week if last_week is not None else last_measured_week(schedule, season)
        w = (season_weights or {}).get(season, 1.0)
        for lo, hi in windows:
            measure = late_window(schedule, season) if late else (hi + 1, last)
            r = missed_game_rates(actuals, schedule, season, (lo, hi), measure, sizes, scoring)
            cells.append({"season": season, "select": [lo, hi], "measure": list(measure),
                          "rates": {pos: {g: r[pos][g]["rate"] for g in r[pos]} for pos in POSITIONS}})
            for pos in POSITIONS:
                for g in acc[pos]:
                    for k in ("missed", "games", "temporary", "season_ending"):
                        acc[pos][g][k] += r[pos][g][k]
                    wacc[pos][g][0] += w * r[pos][g]["missed"]
                    wacc[pos][g][1] += w * r[pos][g]["games"]
    pooled = {}
    for pos in POSITIONS:
        pooled[pos] = {}
        for g, c in acc[pos].items():
            n = c["games"]
            m = c["missed"] / n if n else None
            half = 1.96 * math.sqrt(m * (1 - m) / n) if n and m is not None else None
            wm, wn = wacc[pos][g]
            pooled[pos][g] = {"rate": m, "games": n, "missed": c["missed"],
                              "weighted_rate": (wm / wn) if wn else None,
                              "temporary_rate": (c["temporary"] / n) if n else None,
                              "season_ending_rate": (c["season_ending"] / n) if n else None,
                              "ci95": [max(0.0, m - half), min(1.0, m + half)] if half is not None else None}
    return {"pooled": pooled, "cells": cells}


def bye_share(byes: dict, first_week: int, last_week: int) -> dict:
    """League-wide share of team-weeks in [first_week, last_week] that are byes."""
    weeks = last_week - first_week + 1
    teams_with_bye = sum(1 for w in byes.values() if first_week <= w <= last_week)
    return {"first_week": first_week, "last_week": last_week, "weeks": weeks,
            "teams_with_bye_in_window": teams_with_bye, "teams": len(byes),
            "share": (teams_with_bye / (len(byes) * weeks)) if weeks > 0 and byes else 0.0}


# --------------------------------------------------------------------------- league weeks (ES-12, ES-14)


def objective_window(objective: str, content_week: int, league_weeks: dict | None = None) -> tuple:
    """The weeks the value is computed over (ES-12): "season" = the week after
    the content week to the last playoff week; "regular" = to the last
    regular-season week; "playoffs" = the playoff weeks only. lo > hi means
    the window is empty (for example a regular-season objective after the
    regular season ends)."""
    lw = {**DEFAULT_LEAGUE_WEEKS, **(league_weeks or {})}
    p_lo, p_hi = lw["playoff_weeks"]
    if objective == "season":
        return (content_week + 1, p_hi)
    if objective == "regular":
        return (content_week + 1, lw["regular_season_end"])
    if objective == "playoffs":
        return (max(p_lo, content_week + 1), p_hi)
    raise ValueError(f"unknown objective {objective!r}")


def drift_horizon(window: tuple, content_week: int) -> float:
    """Weeks of projection drift to the window's middle: the gap before the
    window starts plus half its length (ES-1 used half the remaining weeks,
    which is the same thing for a window that starts next week)."""
    lo, hi = window
    if hi < lo:
        return 0.0
    return max(0, lo - content_week - 1) + (hi - lo + 1) / 2.0


def resolve(cfg: dict, objective: str | None = None, injury_history: str | None = None,
            league_weeks: dict | None = None, content_week: int | None = None,
            projection_confidence: float | None = None) -> dict:
    """The expected-starts parameters for one set of reader settings, from the
    building blocks in config/lineup_parameters.json (schema /2). This is the
    Python reference the engine and the bench-share readout mirror (ES-14).

    projection_confidence scales the uncertainty (sigma and its floor):
    1 = as measured, 0.5 = projections trusted twice as much."""
    d = cfg["defaults"]
    objective = objective or d["objective"]
    injury_history = injury_history or d["injury_history"]
    league_weeks = {**d["league_weeks"], **(league_weeks or {})}
    content_week = cfg["content_week"] if content_week is None else content_week
    scale = d["projection_confidence"] if projection_confidence is None else projection_confidence
    if injury_history not in INJURY_HISTORY:
        raise ValueError(f"unknown injury history {injury_history!r}")
    window = objective_window(objective, content_week, league_weeks)
    lo, hi = window
    bye = bye_share(cfg["byes"], lo, hi)["share"] if hi >= lo else 0.0
    h = drift_horizon(window, content_week)
    out = {"objective": objective, "injury_history": injury_history, "league_weeks": league_weeks,
           "content_week": content_week, "projection_confidence": scale, "window": [lo, hi],
           "bye": bye, "horizon_weeks": h, "positions": {}}
    for p in POSITIONS:
        b = cfg["positions"][p]
        m = (b["m_late"] if objective == "playoffs" else b["m"])[injury_history]
        sig = math.sqrt(b["sigma_now"] ** 2 + (b["sigma_weekly"] * math.sqrt(h)) ** 2)
        out["positions"][p] = {"m": m, "sigma_rel": sig * scale, "sigma_floor": b["sigma_floor"] * scale}
    return out


def build_config(doc: dict, byes: dict) -> dict:
    """config/lineup_parameters.json, schema /2: the building blocks per
    position plus the defaults (es-value-001, Jeremy 2026-10-09)."""
    m_eq = doc["missed_games_history"] or doc["missed_games"]
    late = doc["missed_games_late"]
    pos = {}
    for p in POSITIONS:
        st, lt = m_eq["pooled"][p]["starters"], late["pooled"][p]["starters"]
        pos[p] = {"m": {"recent": st["weighted_rate"], "all": st["rate"]},
                  "m_late": {"recent": lt["weighted_rate"], "all": lt["rate"]},
                  "sigma_now": doc["recommended"][p]["sigma_rel_now"],
                  "sigma_weekly": ((doc.get("measured_drift") or {}).get(p) or {}).get("drift_sd_per_week")
                                  or (doc["week_to_week_summary"].get(p) or {}).get("weekly_rel_sd") or 0.0,
                  "sigma_weekly_source": ("measured: Sleeper weekly projections 2018-2025 (JEG-540)"
                                          if ((doc.get("measured_drift") or {}).get(p)) else
                                          "stand-in: week-to-week movement in data/history"),
                  "sigma_floor": doc["recommended"][p]["sigma_floor"]}
    cfg = {"schema": "lineup-parameters-config/2", "content_week": doc["content_week"],
           "source": "pipelines/derive_lineup_parameters.py (docs/methodology.md ES-1, ES-12, ES-14); generated, do not edit",
           "defaults": {"objective": "season", "injury_history": "recent",
                        "league_weeks": dict(DEFAULT_LEAGUE_WEEKS), "projection_confidence": 1.0},
           "recency_half_life_seasons": RECENCY_HALF_LIFE,
           "byes": dict(byes), "positions": pos}
    cfg["resolved_default"] = resolve(cfg)
    return cfg


def advance_content_week(index_path: Path = HISTORY / "index.json", config_path: Path = CONFIG) -> int | None:
    """JEG-1034: keep the config's content_week (the last week with completed
    games) in step with the data. A "Week N" chart is posted after week N-1's
    games, so the newest served content week N means content_week N-1. Only
    ever advances; rewrites content_week and resolved_default in the config's
    own format. Returns the content_week in effect, or None when nothing is
    served.

    JEG-2109: never past the season window's last week. A Week 18 chart would
    leave no counted week, and the final values would move with it."""
    served = [s.get("week") for s in json.loads(index_path.read_text(encoding="utf-8")).get("served", {}).values()]
    served = [w for w in served if isinstance(w, int)]
    if not served:
        return None
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    last_week = objective_window("season", 0, cfg["defaults"]["league_weeks"])[1]
    target = min(max(served), last_week) - 1
    if target > cfg["content_week"]:
        cfg["content_week"] = target
        cfg["resolved_default"] = resolve(cfg)
        config_path.write_text(json.dumps(cfg, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return cfg["content_week"]


# --------------------------------------------------------------------------- sigma


def _sample_sd(values):
    if len(values) < 2:
        return None
    return statistics.stdev(values)


def cross_source_sigma(players: list, sizes: dict, scoring="ppr") -> dict:
    """Relative spread of the per-game projections across sources, per position.

    Players with an unavailable Sleeper status are excluded (ESPN's per-game
    number for them is per team game, so their spread is absence, not
    disagreement). Buckets are by rank on the mean projection."""
    out = {}
    for pos in POSITIONS:
        rows = []
        for p in players:
            if p.get("pos") != pos:
                continue
            vals = [p.get(f, {}).get(scoring) for f in PPG_FIELDS.values()]
            vals = [v for v in vals if isinstance(v, (int, float)) and v > 0]
            if len(vals) < 2:
                continue
            mean = statistics.mean(vals)
            sd = _sample_sd(vals)
            rows.append({"key": p.get("player_key"), "mean": mean, "sd": sd, "rel": sd / mean,
                         "unavailable": p.get("injury_status") in UNAVAILABLE})
        rows.sort(key=lambda r: -r["mean"])
        healthy = [r for r in rows if not r["unavailable"]]
        n_s, n_r = sizes[pos]["starters"], sizes[pos]["rostered"]
        buckets = []
        edges = [(0, n_s // 2, "top half of starters"), (n_s // 2, n_s, "lower half of starters"),
                 (n_s, n_r, "bench"), (n_r, len(healthy), "below the roster")]
        for lo, hi, label in edges:
            seg = healthy[lo:hi]
            if not seg:
                continue
            buckets.append({"label": label, "ranks": [lo + 1, hi], "players": len(seg),
                            "median_rel": statistics.median(r["rel"] for r in seg),
                            "mean_rel": statistics.mean(r["rel"] for r in seg),
                            "median_abs_sd": statistics.median(r["sd"] for r in seg),
                            "mean_ppg": statistics.mean(r["mean"] for r in seg)})
        band = healthy[n_s // 2:n_r]
        deep = healthy[n_s:]
        out[pos] = {
            "players_with_two_sources": len(rows), "healthy": len(healthy),
            "buckets": buckets,
            "sigma_rel": statistics.median(r["rel"] for r in band) if band else None,
            "sigma_floor": statistics.median(r["sd"] for r in deep) if deep else None,
            "unavailable_median_rel": (statistics.median(r["rel"] for r in rows if r["unavailable"])
                                       if any(r["unavailable"] for r in rows) else None),
        }
    return out


def week_to_week_sigma(history: dict, pos_of: dict, scoring_index=2, min_ppg=MIN_PPG_FOR_MOVEMENT) -> dict:
    """Robust relative weekly movement of each source's per-game projection,
    demeaned by the position median of that pair of weeks. {source: {pos: {...}}}"""
    out = defaultdict(dict)
    weeks = sorted(history)
    for a, b in zip(weeks, weeks[1:]):
        for src in PPG_FIELDS:
            if src not in history[a] or src not in history[b]:
                continue
            A, B = history[a][src], history[b][src]
            rel = defaultdict(list)
            for key, va in A.items():
                vb = B.get(key)
                if vb is None:
                    continue
                x, y = va[scoring_index], vb[scoring_index]
                if x >= min_ppg and y > 0:
                    rel[pos_of.get(int(key))].append((y - x) / x)
            for pos in POSITIONS:
                r = rel.get(pos) or []
                if len(r) < 5:
                    continue
                med = statistics.median(r)
                mad = statistics.median(abs(v - med) for v in r)
                out[src].setdefault(pos, []).append({"weeks": [a, b], "players": len(r), "median_shift": med,
                                                     "robust_sd": MAD_TO_SD * mad})
    return dict(out)


def summarize_movement(movement: dict, horizon_weeks: float) -> dict:
    """Per position: the mean weekly robust sd across sources and week pairs,
    and the same scaled to half the remaining window (random-walk drift)."""
    out = {}
    for pos in POSITIONS:
        vals = [c["robust_sd"] for src in movement.values() for c in src.get(pos, [])]
        if not vals:
            out[pos] = None
            continue
        weekly = statistics.mean(vals)
        out[pos] = {"weekly_rel_sd": weekly, "cells": len(vals),
                    "horizon_weeks": horizon_weeks,
                    "horizon_rel_sd": weekly * math.sqrt(max(horizon_weeks, 0.0))}
    return out


def weekly_noise(actuals, schedule, sizes, seasons=SEASONS, scoring="ppr") -> dict:
    """Realized weekly noise of starters: median over players of sd / mean of
    weekly points (weeks 1-17, >= 6 games), per position."""
    out = {}
    for pos in POSITIONS:
        cvs = []
        for season in seasons:
            if season not in schedule:
                continue
            pts, _ = _player_weeks(actuals, season, 1, last_measured_week(schedule, season), scoring)
            cands = sorted(((k, v) for k, v in pts.items() if k[1] == pos and len(v) >= 6),
                           key=lambda kv: -statistics.mean(kv[1].values()))[:sizes[pos]["starters"]]
            for _, v in cands:
                vals = list(v.values())
                mean = statistics.mean(vals)
                if mean > 0:
                    cvs.append(statistics.stdev(vals) / mean)
        out[pos] = {"median_cv": statistics.median(cvs) if cvs else None, "players": len(cvs)}
    return out


def measured_drift(path=SLEEPER_WEEKLY, sizes=None, seasons=range(2018, 2026), max_h=8) -> dict | None:
    """Level drift of a player's projection per week, per position, measured
    on stored weekly projections (JEG-540): for players at or above the
    12-team rostered line in week t and projected again in week t+h, the
    robust variance of the relative change grows as 2 x matchup noise +
    drift x h; the slope over h = 1..8 is the drift. Replaces the three-week
    stand-in (ES-1: "stand-in until G4 can measure"). None without the file."""
    import gzip
    if not Path(path).exists():
        return None
    sizes = sizes or pool_sizes(12)
    players = defaultdict(dict)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["pos"] in POSITIONS and int(r["season"]) in seasons:
                players[(int(r["season"]), r["sleeper_id"])][int(r["week"])] = (float(r["pts_ppr"] or 0), r["pos"])
    by = defaultdict(lambda: defaultdict(list))
    for (s, sid), wk in players.items():
        for w, (p, pos) in wk.items():
            by[(s, w)][pos].append((p, sid))
    elig = {k: {sid for pos, lst in v.items() for _, sid in sorted(lst, reverse=True)[:sizes[pos]["rostered"]]}
            for k, v in by.items()}
    ch = {pos: defaultdict(list) for pos in POSITIONS}
    for (s, sid), wk in players.items():
        for t, (p, pos) in wk.items():
            if p <= 0 or sid not in elig.get((s, t), ()):
                continue
            for h in range(1, max_h + 1):
                nxt = wk.get(t + h)
                if nxt and nxt[0] > 0 and t + h <= 17:
                    ch[pos][h].append((nxt[0] - p) / p)
    out = {}
    for pos in POSITIONS:
        hs, vs = [], []
        for h in range(1, max_h + 1):
            x = ch[pos][h]
            if len(x) > 50:
                med = statistics.median(x)
                vs.append((MAD_TO_SD * statistics.median(abs(v - med) for v in x)) ** 2)
                hs.append(h)
        if len(hs) < 3:
            out[pos] = None
            continue
        mh, mv = statistics.mean(hs), statistics.mean(vs)
        b = sum((h - mh) * (v - mv) for h, v in zip(hs, vs)) / sum((h - mh) ** 2 for h in hs)
        a = mv - b * mh
        out[pos] = {"drift_sd_per_week": math.sqrt(max(b, 0.0)), "matchup_sd": math.sqrt(max(a, 0.0) / 2),
                    "player_weeks_h1": len(ch[pos][1])}
    return out


# --------------------------------------------------------------------------- recommend


def recommend(m: dict, cross: dict, movement_summary: dict, byes: dict, m_history: dict | None = None) -> dict:
    """The parameters the spec uses, each with its source named. With
    m_history (the 2015-2025 pooled rates) the hazard comes from it and the
    recent two seasons are reported as m_recent."""
    rec = {}
    for pos in POSITIONS:
        recent = m["pooled"][pos]["starters"]
        use = (m_history or m)["pooled"][pos]
        starters, rostered = use["starters"], use["rostered"]
        cs = cross[pos]
        mv = movement_summary.get(pos) or {}
        rec[pos] = {
            "m": starters["rate"],
            "m_source": ("healthy starters, 2015-2025 (nflverse), selection weeks 1-5 and 1-9, measured to the "
                         "season's last week minus one" if m_history else
                         "healthy starters, 2024-2025 (Supabase), selection weeks 1-5 and 1-9, measured to week 17"),
            "m_ci95": starters["ci95"],
            "m_games": starters["games"],
            "m_recent": recent["rate"],
            "m_rostered": rostered["rate"],
            "sigma_rel_now": cs["sigma_rel"],
            "sigma_rel_drift": mv.get("horizon_rel_sd"),
            "sigma_rel": (math.sqrt((cs["sigma_rel"] or 0) ** 2 + (mv.get("horizon_rel_sd") or 0) ** 2)
                          if cs["sigma_rel"] is not None else None),
            "sigma_rel_source": "sqrt(cross-source spread^2 + weekly drift^2 x half the remaining weeks)",
            "sigma_floor": cs["sigma_floor"],
            "sigma_floor_source": "median absolute spread across sources below the starter count",
        }
    rec["bye_share"] = byes["share"]
    return rec


# --------------------------------------------------------------------------- report


def _pct(x, d=1):
    return "n/a" if x is None else f"{100 * x:.{d}f}%"


def render_report(doc: dict) -> str:
    rec = doc["recommended"]
    L = []
    L.append("# Expected-starts parameters, derived from repo data")
    L.append("")
    L.append(f"Content week {doc['content_week']}, {doc['scoring']} scoring, {doc['teams']} teams. "
             f"Schema `{doc['schema']}`. Produced by `pipelines/derive_lineup_parameters.py`.")
    L.append("")
    L.append("## Recommended parameters")
    L.append("")
    L.append("| Position | m (healthy starters) | 95% interval, equal weight | team games | m, 2024-2025 only | m, all rostered | "
             "sigma now (spread) | sigma drift (to mid-window) | sigma used | sigma floor (ppg) |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for pos in POSITIONS:
        r = rec[pos]
        ci = r["m_ci95"]
        L.append(f"| {pos} | {_pct(r['m'])} | {_pct(ci[0])} to {_pct(ci[1])} | {r['m_games']:,} | {_pct(r['m_recent'])} | "
                 f"{_pct(r['m_rostered'])} | {_pct(r['sigma_rel_now'])} | {_pct(r['sigma_rel_drift'])} | "
                 f"{_pct(r['sigma_rel'])} | {r['sigma_floor']:.2f} |")
    L.append("")
    L.append(f"m source: {rec['QB']['m_source']}.")
    cfg = doc.get("config")
    if cfg:
        res = cfg["resolved_default"]
        L.append("")
        L.append(f"## Defaults and the settings readers can change (es-value-001, ES-14)")
        L.append("")
        L.append(f"Default: objective `{res['objective']}` (weeks {res['window'][0]}-{res['window'][1]}), injury history "
                 f"`{res['injury_history']}` (half-life {cfg['recency_half_life_seasons']:g} seasons), playoff weeks "
                 f"{res['league_weeks']['playoff_weeks'][0]}-{res['league_weeks']['playoff_weeks'][1]}, "
                 f"projection confidence {res['projection_confidence']:g}. Bye share {_pct(res['bye'])}, "
                 f"drift horizon {res['horizon_weeks']:g} weeks.")
        L.append("")
        L.append("| Position | m, recent seasons | m, all seasons equal | m in the playoff weeks, recent | m in the playoff weeks, all |")
        L.append("| --- | --- | --- | --- | --- |")
        for p in POSITIONS:
            b = cfg["positions"][p]
            L.append(f"| {p} | {_pct(b['m']['recent'])} | {_pct(b['m']['all'])} | {_pct(b['m_late']['recent'])} | "
                     f"{_pct(b['m_late']['all'])} |")
    if doc.get("missed_games_history"):
        L.append("")
        L.append("## Missed-game hazard of healthy starters by season (nflverse, 2015-2025)")
        L.append("")
        L.append("| Season | Selected on | Measured | QB | RB | WR | TE |")
        L.append("| --- | --- | --- | --- | --- | --- | --- |")
        for c in doc["missed_games_history"]["cells"]:
            s_ = c["rates"]
            L.append(f"| {c['season']} | weeks {c['select'][0]}-{c['select'][1]} | weeks {c['measure'][0]}-{c['measure'][1]} | "
                     + " | ".join(_pct(s_[p]["starters"]) for p in POSITIONS) + " |")
    b = doc["bye_share"]
    L.append("")
    L.append(f"Bye share of remaining team-weeks: {_pct(b['share'])} "
             f"({b['teams_with_bye_in_window']} of {b['teams']} teams have a bye in weeks "
             f"{b['first_week']}-{b['last_week']}, {b['weeks']} weeks).")
    L.append("")
    L.append("## Missed-game hazard by cell, 2024-2025 Supabase export (rate of team games with no stat line)")
    L.append("")
    L.append("| Season | Selected on | Measured | QB starters | RB starters | WR starters | TE starters "
             "| QB rostered | RB rostered | WR rostered | TE rostered |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for c in doc["missed_games"]["cells"]:
        s = c["rates"]
        L.append(f"| {c['season']} | weeks {c['select'][0]}-{c['select'][1]} | weeks {c['measure'][0]}-{c['measure'][1]} | "
                 + " | ".join(_pct(s[p]["starters"]) for p in POSITIONS) + " | "
                 + " | ".join(_pct(s[p]["rostered"]) for p in POSITIONS) + " |")
    L.append("")
    L.append("Pooled, with the split into temporary absences (the player returned) and season-ending ones:")
    L.append("")
    L.append("| Position | Group | Team games | Missed | Rate | Temporary | Season-ending |")
    L.append("| --- | --- | --- | --- | --- | --- | --- |")
    for pos in POSITIONS:
        for g in ("starters", "bench", "rostered"):
            c = doc["missed_games"]["pooled"][pos][g]
            L.append(f"| {pos} | {g} | {c['games']} | {c['missed']} | {_pct(c['rate'])} | "
                     f"{_pct(c['temporary_rate'])} | {_pct(c['season_ending_rate'])} |")
    L.append("")
    L.append("## Cross-source spread this week (sample sd over mean of ESPN, CBS rest of season, Razzball)")
    L.append("")
    L.append("| Position | Bucket | Ranks | Players | Median relative | Mean relative | Median absolute (ppg) | Mean ppg |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for pos in POSITIONS:
        for bkt in doc["cross_source"][pos]["buckets"]:
            L.append(f"| {pos} | {bkt['label']} | {bkt['ranks'][0]}-{bkt['ranks'][1]} | {bkt['players']} | "
                     f"{_pct(bkt['median_rel'])} | {_pct(bkt['mean_rel'])} | {bkt['median_abs_sd']:.2f} | "
                     f"{bkt['mean_ppg']:.1f} |")
    L.append("")
    L.append("Players with an unavailable Sleeper status are excluded above. Their median relative spread: "
             + ", ".join(f"{pos} {_pct(doc['cross_source'][pos]['unavailable_median_rel'])}" for pos in POSITIONS)
             + ". That spread is absence (ESPN's per-game number is per team game), not disagreement.")
    L.append("")
    L.append("## Week-to-week movement of the per-game projections (relative, demeaned, robust sd)")
    L.append("")
    L.append("| Source | Weeks | Position | Players | Median shift | Robust sd |")
    L.append("| --- | --- | --- | --- | --- | --- |")
    for src, by_pos in doc["week_to_week"].items():
        for pos in POSITIONS:
            for c in by_pos.get(pos, []):
                L.append(f"| {src} | {c['weeks'][0]} to {c['weeks'][1]} | {pos} | {c['players']} | "
                         f"{_pct(c['median_shift'])} | {_pct(c['robust_sd'])} |")
    L.append("")
    L.append("The ESPN median shifts of about 20% between weeks 3, 4 and 5 are the GAP-GAMES-REMAINING-STALE "
             "denominator, not projection changes; demeaning removes them.")
    L.append("")
    L.append("## Realized weekly noise of starters (sd over mean of weekly points; 2015-2025 when the history file is present)")
    L.append("")
    L.append("| Position | Median | Players |")
    L.append("| --- | --- | --- |")
    for pos in POSITIONS:
        c = doc["weekly_noise"][pos]
        L.append(f"| {pos} | {_pct(c['median_cv'], 0)} | {c['players']} |")
    L.append("")
    L.append("Weekly noise is what a manager faces on Sunday. It is several times the level uncertainty "
             "above and is not what sigma in the spec measures (ES-5).")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- main


def derive(actuals, schedule, byes_doc, players, history, teams=12, scoring="ppr", content_week=None,
           history_actuals=None, history_schedule=None) -> dict:
    sizes = pool_sizes(teams)
    if content_week is None:
        content_week = max(history) if history else 5
    first_ros = content_week + 1
    last_week = byes_doc["regular_season_weeks"][1]
    byes = bye_share(byes_doc["byes"], first_ros, last_week)
    m = pooled_rates(actuals, schedule, sizes, scoring=scoring, season_weights=recency_weights(SEASONS))
    m_history = None
    if history_actuals is not None and history_schedule is not None:
        m_history = pooled_rates(history_actuals, history_schedule, sizes, seasons=HISTORY_SEASONS, scoring=scoring,
                                 season_weights=recency_weights(HISTORY_SEASONS))
        m_late = pooled_rates(history_actuals, history_schedule, sizes, seasons=HISTORY_SEASONS, scoring=scoring,
                              season_weights=recency_weights(HISTORY_SEASONS), late=True)
    else:
        m_late = pooled_rates(actuals, schedule, sizes, scoring=scoring, season_weights=recency_weights(SEASONS),
                              late=True)
    cross = cross_source_sigma(players, sizes, scoring)
    pos_of = {p["player_key"]: p["pos"] for p in players}
    movement = week_to_week_sigma(history, pos_of, SCORINGS.index(scoring))
    horizon = (last_week - first_ros + 1) / 2.0
    movement_summary = summarize_movement(movement, horizon)
    if history_actuals is not None and history_schedule is not None:
        noise = weekly_noise(history_actuals, history_schedule, sizes, seasons=HISTORY_SEASONS, scoring=scoring)
    else:
        noise = weekly_noise(actuals, schedule, sizes, scoring=scoring)
    rec = recommend(m, cross, movement_summary, byes, m_history)
    doc = {"schema": SCHEMA, "content_week": content_week, "teams": teams, "scoring": scoring,
           "pool_sizes": sizes, "recommended": rec, "bye_share": byes, "missed_games": m,
           "missed_games_history": m_history, "missed_games_late": m_late,
           "week_to_week_summary": movement_summary, "measured_drift": measured_drift(sizes=sizes)}
    # es-value-001 defaults (season objective, recent-weighted injury history,
    # playoff weeks 15-17): the recommended parameters are the resolved ones.
    cfg = build_config(doc, byes_doc["byes"])
    res = cfg["resolved_default"]
    for p in POSITIONS:
        rec[p]["m_equal_weight"] = rec[p]["m"]
        rec[p]["m"] = res["positions"][p]["m"]
        rec[p]["m_source"] += "; weighted toward recent seasons (half-life 5 seasons, es-value-001)"
        rec[p]["sigma_rel"] = res["positions"][p]["sigma_rel"]
        rec[p]["sigma_rel_drift"] = math.sqrt(max(0.0, rec[p]["sigma_rel"] ** 2 - (rec[p]["sigma_rel_now"] or 0) ** 2))
        rec[p]["m_late"] = cfg["positions"][p]["m_late"]
    rec["bye_share"] = res["bye"]
    byes = bye_share(byes_doc["byes"], *res["window"])
    return {"schema": SCHEMA, "content_week": content_week, "teams": teams, "scoring": scoring,
            "pool_sizes": sizes, "recommended": rec, "bye_share": byes, "missed_games": m,
            "missed_games_history": m_history, "missed_games_late": m_late, "config": cfg,
            "measured_drift": doc["measured_drift"],
            "cross_source": cross, "week_to_week": movement, "week_to_week_summary": movement_summary,
            "weekly_noise": noise,
            "inputs": {"actuals": str(ACTUALS.relative_to(REPO)), "schedule": str(SCHEDULE.relative_to(REPO)),
                       "history_actuals": str(HISTORY_ACTUALS.relative_to(REPO)) if history_actuals is not None else None,
                       "players": str(PLAYERS.relative_to(REPO)), "history_weeks": sorted(history)}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--report", type=Path, default=REPORT)
    ap.add_argument("--teams", type=int, default=12)
    ap.add_argument("--scoring", choices=SCORINGS, default="ppr")
    ap.add_argument("--content-week", type=int, default=None)
    ap.add_argument("--config-out", type=Path, default=CONFIG,
                    help="the committed parameters file the engine reads (ES-1); '' to skip")
    args = ap.parse_args(argv)
    actuals = load_actuals()
    schedule = load_schedule()
    byes_doc = json.loads(BYES.read_text(encoding="utf-8"))
    players = json.loads(PLAYERS.read_text(encoding="utf-8"))["players"]
    history = load_history()
    hist_act = hist_sched = None
    if HISTORY_ACTUALS.exists() and HISTORY_SCHEDULE.exists():
        hist_act, hist_sched = load_actuals_nflverse(), load_schedule(HISTORY_SCHEDULE)
    doc = derive(actuals, schedule, byes_doc, players, history, args.teams, args.scoring, args.content_week,
                 hist_act, hist_sched)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(render_report(doc), encoding="utf-8")
    if str(args.config_out):
        Path(args.config_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.config_out).write_text(json.dumps(doc["config"], indent=1, sort_keys=True) + "\n", encoding="utf-8")
    for pos in POSITIONS:
        r = doc["recommended"][pos]
        print(f"{pos}: m={r['m']:.3f} sigma_rel={r['sigma_rel']:.3f} (now {r['sigma_rel_now']:.3f}, "
              f"drift {r['sigma_rel_drift']:.3f}) floor={r['sigma_floor']:.2f}")
    print(f"bye share {doc['bye_share']['share']:.4f}; wrote {args.out} and {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
