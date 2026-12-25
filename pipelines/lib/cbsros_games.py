"""CBS rest-of-season: per game means per game the player's team has left (JEG-2192).

Jeremy, 2026-12-24, "A": "Spread CBS's total over all the remaining weeks, as we
do for ESPN." CBS publishes a rest-of-season total and its own number of games
for the player (gp). Dividing by gp priced a player CBS projects for 1 of 3
games as if they played every week. The published rate is now
CBS's total / the games the team has left.

The team's games come from the same CBS capture, never from our own calendar:
CBS drops a game team by team, hours after it ends, and ESPN's window
(games_remaining) moves on another clock. The count is the gp most of the team's
players carry in that capture. On all 78 captures saved from 2026-09-30 to
2026-12-24 it exists for every team and equals the schedule, apart from the
hours around a game (docs/methodology.md, "CBS's total is spread over the
team's games"). It is accepted only when the schedule allows it for the
capture's week; otherwise the team has no count and its players keep CBS's own
per-game number.

Known limit, right after a game: CBS drops the finished game player by player,
so for some hours most of a team can still carry it while a few no longer do.
The count is then one game too many, and those few are spread over that extra
game until the next save. In 78 daily saves this touched three Giants on one
day (2026-11-22: Tyrone Tracy 4.2 instead of 4.7, two others by 0.1); with 2
games left the same delay would weigh more. gp alone cannot tell such a player
from one CBS expects to miss a game, so a fix needs kickoff times and the
save's own time, which the snapshot does not carry.

A player whose gp is the team's count keeps CBS's own number unchanged, digit
for digit. A gp above the team's count (a traded player's old schedule, a row
CBS updates later) also keeps CBS's own number: the rate is never raised.

bake_players.py decides, and writes `cbsros_games` {"projected", "team"} on the
players.json row of each player whose rate it changed. Every other reader of the
same capture (the CBS leg and section, the fidelity checks) uses that record.
"""
from __future__ import annotations

import math
import sys
from collections import Counter
from datetime import date
from pathlib import Path

for _dir in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(_dir) not in sys.path:
        sys.path.append(str(_dir))
from games_remaining import PPG_DECIMALS, canonical_team, games_in_window, load_byes  # noqa: E402
from nfl_week import current_nfl_week  # noqa: E402

NOTE = ("cbsros_ppg = CBS's rest-of-season total / the games the player's team "
        "has left, counted in CBS's own capture (JEG-2192). It is CBS's own "
        "per-game number unless CBS projects the player for fewer games than "
        "the team has left; those rows carry cbsros_games {projected, team}. "
        "CBS publishes nonppr totals only; half_ppr/ppr add 0.5/1.0 per "
        "reception. The curve re-prices live from cbsros_ppg through the shared "
        "two-tier value-above-waivers math (source's own pool and pies, never "
        "ESPN's).")
LAST_WEEK = 18  # CBS counts Week 18 (Jeremy, 2026-12-24, JEG-2109: only ESPN ends at Week 17)


def whole_games(value) -> int | None:
    """CBS's gp as a whole number of games (1 or more), or None."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return int(n) if math.isfinite(n) and n >= 1 and n == int(n) else None


def schedule_range(team: str, vintage: str, byes: dict) -> tuple[int, int] | None:
    """(fewest, most) games CBS can still count for `team` in a capture dated `vintage`; None for an unknown team.

    Fewest: this week's game is over and dropped. Most: last week's game is
    still counted (CBS drops a Monday night game some hours after it ends, when
    the capture's date is already Tuesday, the next week)."""
    if canonical_team(team) not in byes:
        return None
    week = current_nfl_week(date.fromisoformat(str(vintage)[:10]))

    def left(first):
        return games_in_window(team, (max(first, 1), LAST_WEEK), byes) if first <= LAST_WEEK else 0
    return left(week + 1), left(week - 1)


def team_games_left(rows, vintage: str, byes: dict | None = None) -> tuple[dict[str, int], list[str]]:
    """({team: games CBS still counts}, [teams without a usable count, and why]).

    `rows` = (team, gp) of every player in one CBS capture. The gp most players
    of the team carry, among those the schedule allows; on a tie the larger,
    so half a team CBS expects to miss a game does not hide that game."""
    byes = load_byes()[0] if byes is None else byes
    seen: dict[str, Counter] = {}
    for team, gp in rows:
        team, gp = canonical_team(team), whole_games(gp)
        if team and gp:
            seen.setdefault(team, Counter())[gp] += 1
    out, problems = {}, []
    for team, counts in sorted(seen.items()):
        bounds = schedule_range(team, vintage, byes)
        fits = {g: n for g, n in counts.items() if bounds and bounds[0] <= g <= bounds[1]}
        if fits:
            out[team] = max(fits, key=lambda g: (fits[g], g))
        else:
            problems.append(f"{team}: CBS counts {dict(counts)}, the schedule allows "
                            + (f"{bounds[0]} to {bounds[1]}" if bounds else "nothing (unknown team)"))
    return out, problems


def spread_games(gp, team_games: int | None) -> dict | None:
    """{"projected": gp, "team": team_games} when the total must be spread over more games than CBS's own, else None."""
    gp = whole_games(gp)
    return {"projected": gp, "team": team_games} if gp and team_games and team_games > gp else None


def spread_rate(per_game: float, total, games: dict | None) -> float:
    """The per-game rate DDF Value uses: total / team games, or CBS's own number when `games` is None.

    `total` is CBS's rest-of-season points; a snapshot without it (an export of
    the per-game columns) gives per game x gp."""
    if not games:
        return float(per_game)
    points = float(total) if total is not None else float(per_game) * games["projected"]
    return round(points / games["team"], PPG_DECIMALS)


def spread_players(rates: dict, details: dict, team_of: dict, vintage: str, byes: dict | None = None):
    """Spread one capture. Returns ({key: rates}, {key: games}, {team: games}, problems).

    rates:   {player_key: {scoring: CBS's per-game number}}
    details: {player_key: {"gp": gp, "ros": {scoring: total or None}}}
    team_of: {player_key: team} (no team: CBS's own number stays)."""
    counts, problems = team_games_left(((team_of.get(k), d.get("gp")) for k, d in details.items()), vintage, byes)
    out, games = {}, {}
    for key, ppg in rates.items():
        d = details.get(key) or {}
        g = spread_games(d.get("gp"), counts.get(canonical_team(team_of.get(key))))
        if g:
            games[key] = g
        out[key] = {s: spread_rate(v, (d.get("ros") or {}).get(s), g) for s, v in ppg.items()}
    return out, games, counts, problems


def baked_games(players_doc: dict, vintage) -> dict[int, dict]:
    """{player_key: {"projected", "team"}} players.json records for the capture dated `vintage`.

    {} when players.json was baked from another date: its counts belong to that capture."""
    if str((players_doc.get("meta") or {}).get("cbsros_snapshot") or "") != str(vintage or "")[:10]:
        return {}
    return {p["player_key"]: p["cbsros_games"] for p in players_doc.get("players") or []
            if p.get("cbsros_games") and isinstance(p.get("player_key"), int)}
