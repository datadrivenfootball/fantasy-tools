"""The season's final values: Week 17 projections, kept (JEG-2109).

Jeremy, 2026-12-24, "A": "Freeze the last Week 17 values and label them final."
After the last counted week (games_remaining.LAST_COUNTED_WEEK) the three
projection sources publish Week 18 numbers only. DDF Value then stays on the
season's last captures that still count the last counted week, and every job
that reads "the newest capture" asks this module which one that is.

Two rules, both read from the saved captures and the calendar, so a late, failed
or repeated job always arrives at the same numbers:

1. No capture dated after the last day of the last counted week is used (date_cap).
   A capture's date is the source's own label. Razzball keeps Week N in its
   numbers until the label passes the Tuesday; ESPN's label is the pull's day.
2. Inside that week a source can drop a team's game once it is played (CBS does,
   within hours). That team's players then keep the source's last capture that
   still counted the game (held_days). A player's final value is therefore the
   last projection before his own team's game, not a Week 18 number.

Nothing here writes: later captures are saved as before and never used. The dates
come from nfl_week (SEASON, CONTENT_WEEK_1_START), so moving that calendar to the
next season ends the freeze; nothing else has to be undone.
"""
from __future__ import annotations

import math
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

for _dir in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(_dir) not in sys.path:
        sys.path.append(str(_dir))
import nfl_week  # noqa: E402
from games_remaining import (LAST_COUNTED_WEEK, LAST_NFL_WEEK, canonical_team, games_in_window,  # noqa: E402
                             load_byes)

PROJECTIONS = ("espn", "cbsros", "razzball")
# The switch for rule 2. False = a source's last capture of the week as it is, so a team
# whose game is over is priced on its Week 18 number.
KEEP_PLAYED_TEAMS = True
# This many players of one team losing a game between two captures, while most of the team
# still carries it, is the source dropping a finished game player by player, not injuries.
PARTIAL_DROP = 3


def week_start() -> date:
    """First day (Tuesday) of the last counted week."""
    return nfl_week.content_week_start(LAST_COUNTED_WEEK)


def last_day() -> date:
    """Last day (Monday) of the last counted week: the newest capture date DDF Value uses."""
    return nfl_week.content_week_start(LAST_COUNTED_WEEK + 1) - timedelta(days=1)


def is_final(today: date | None = None) -> bool:
    """True once the last counted week is over on the New York calendar."""
    return (today or nfl_week.today_ny()) > last_day()


def final_weeks(today: date | None = None) -> dict[str, int]:
    """{source: final week} for the projections once they are final, else {}."""
    return {s: LAST_COUNTED_WEEK for s in PROJECTIONS} if is_final(today) else {}


def usable(day) -> bool:
    """False for a capture dated after the last counted week."""
    return str(day)[:10] <= last_day().isoformat()


def days_to(day) -> list[str]:
    """The days of the last counted week before `day`, newest first."""
    n = (date.fromisoformat(str(day)[:10]) - week_start()).days
    return [(week_start() + timedelta(days=i)).isoformat() for i in reversed(range(max(n, 0)))]


def date_cap(date_key: str) -> str:
    """The PostgREST filter that leaves later captures out."""
    return f"&{date_key}=lte.{last_day().isoformat()}"


def week_filter(date_key: str, day: str) -> str:
    """The filter for the captures of the last counted week up to `day`."""
    return f"&{date_key}=gte.{week_start().isoformat()}&{date_key}=lte.{str(day)[:10]}"


def _games(value) -> int:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return 0
    return int(n) if math.isfinite(n) and n > 0 else 0


def _after(team: str, byes: dict) -> int:
    """Games the team plays after the last counted week."""
    n = games_in_window(team, (LAST_COUNTED_WEEK + 1, LAST_NFL_WEEK), byes) if team else None
    return LAST_NFL_WEEK - LAST_COUNTED_WEEK if n is None else n


def held_days(captures: dict[str, dict], day: str, team_of: dict, byes: dict | None = None) -> dict:
    """{player key: the capture date his numbers come from} for the capture dated `day`.

    captures: {date: {player key: games the source still counts for him}}, every capture
    of the last counted week up to `day` (others are ignored). team_of: {key: team}.
    A team whose game the source has dropped (most of its players carry no more games
    than the team has after the week; a tie counts as not dropped) is read from its
    newest capture that still counted it, whole. One caught half way, PARTIAL_DROP
    players short, is passed over for the one before. A player without a team is judged
    by his own games. With no such capture, `day` itself is used: nobody goes missing."""
    day = str(day)[:10]
    now = captures.get(day) or {}
    if not KEEP_PLAYED_TEAMS or not week_start().isoformat() <= day:
        return {k: day for k in now}
    byes = load_byes()[0] if byes is None else byes
    days = sorted((d for d in captures if week_start().isoformat() <= d <= day), reverse=True)
    teams: dict[str, dict[str, dict]] = {}
    for d in days:
        for key, games in captures[d].items():
            teams.setdefault(canonical_team(team_of.get(key)), {}).setdefault(d, {})[key] = _games(games)
    out: dict = {}
    for team, by_day in teams.items():
        after = _after(team, byes)
        if not team:
            for key in {k for rows in by_day.values() for k in rows}:
                use = next((d for d in days if by_day.get(d, {}).get(key, 0) > after), day)
                if key in by_day.get(use, {}):
                    out[key] = use
            continue
        counted = [d for d in days if _counts(by_day.get(d), after)]
        use = counted[0] if counted else day
        if len(counted) > 1 and _short(by_day[counted[0]], by_day[counted[1]], after) >= PARTIAL_DROP:
            use = counted[1]
        out.update({key: use for key in by_day.get(use, {})})
    return out


def _counts(rows: dict | None, after: int) -> bool:
    if not rows:
        return False
    seen = Counter(rows.values())
    return max(seen, key=lambda g: (seen[g], g)) > after


def _short(rows: dict, before: dict, after: int) -> int:
    """How many players counted the week in `before` and no longer do in `rows`."""
    return sum(1 for k, g in before.items() if g > after and rows.get(k, 0) <= after)


def kept_rows(rows: list[dict], earlier: list[dict], day: str, *, date_key: str, games_key: str,
              team_of: dict, stamp_key: str | None = None) -> list[dict]:
    """The rows of the capture dated `day` with rule 2 applied. `earlier`: the week's other
    saved rows. A row taken from an earlier capture says so in ``kept_from``."""
    day = str(day)[:10]
    by_day: dict[str, dict] = {day: {_key(r): r for r in rows if _key(r) is not None}}
    groups: dict[str, list[dict]] = {}
    for r in earlier:
        d = str(r.get(date_key) or "")[:10]
        if d and d < day and _key(r) is not None:
            groups.setdefault(d, []).append(r)
    for d, group in groups.items():
        if stamp_key:
            from latest_save import latest_save_rows  # noqa: PLC0415
            group = latest_save_rows(group, stamp_key)[0]
        by_day[d] = {_key(r): r for r in group}
    use = held_days({d: {k: r.get(games_key) for k, r in rs.items()} for d, rs in by_day.items()}, day, team_of)
    out = [r for r in rows if _key(r) is None or use.get(_key(r)) == day]
    out += [{**by_day[d][k], "kept_from": d} for k, d in sorted(use.items(), key=lambda kv: str(kv[0])) if d != day]
    return out


def played_out(rows: list[dict], day: str, *, games_key: str, team_of: dict) -> bool:
    """True when the capture dated `day` has dropped the last counted week for some player,
    so the week's earlier captures must be read too (one extra query, only then)."""
    if not KEEP_PLAYED_TEAMS or not week_start().isoformat() <= str(day)[:10]:
        return False
    byes = load_byes()[0]
    return any(_games(r.get(games_key)) <= _after(canonical_team(team_of.get(_key(r))), byes) for r in rows)


def _key(row: dict) -> int | None:
    try:
        return int(row.get("player_key"))
    except (TypeError, ValueError):
        return None
