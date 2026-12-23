"""Did a projection source itself leave a player off its list? (JEG-2081)

Jeremy, 2026-12-23, "Everyone unlisted": a projection that prices the position but does not itself list the player
counts as 0. A number we hold back, failed to fetch or failed to match never does. The site's null cannot tell these
apart; the source's own saved lists can. Nothing imports this yet.

genuinely_unlisted answers for one player at one source. It says False whenever we cannot tell, so he stays missing.

Evidence, 2026 season, every saved list to 2026-12-23 (cbs_ros_projections from 09-30, 77 list dates;
razzball_projections from 10-01, 67 list dates):

  CONFIRM_LISTS = 2   One list is weak evidence. Of the players a list newly left out, the very next list had back 154
                      of 550 (28%) at CBS and 76 of 448 (17%) at Razzball; on 10-19 Razzball left out 15 and had 14
                      back. Of those still out on a second list, the third had back 66 of 388 (17%) and 20 of 357 (6%).
                      The cost: a real drop counts one list later.
  WHOLE_SHARE = 0.90, WHOLE_WINDOW = 5
                      A partial fetch is short. No CBS list fell under 0.956 of the median of the 5 before it, at any
                      position. Razzball fell under 0.90 for about 3 days in early November (WR 262 to 199, 0.76), and
                      was then the new normal: real or not, nobody new counts as unlisted until the median catches up.
                      So this catches a sudden short list, not one that stays short for a week.
  LIST_FLOOR = 1.0    A list shows absence only where it runs down to about nothing (half PPR points a game). CBS's
                      page stops at 100 players a position. Its last QB, RB and TE had 0.00 to 0.85, but its last WR
                      had 2.67 to 4.29 on all 77 lists. So a WR missing from CBS may only be below the cut, and is
                      never called unlisted here. Razzball's lists end at 0.00 to 0.10 at every position.

ESPN is not a saved list of this kind: it lists players it does not project at 0 (JEG-496).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from statistics import median
from typing import Any, Iterable

try:
    from .canonical_players import norm_player_name
    from .latest_save import latest_save_rows
except ImportError:  # pipelines/lib itself on sys.path (flat import)
    from canonical_players import norm_player_name
    from latest_save import latest_save_rows

CONFIRM_LISTS = 2
WHOLE_SHARE = 0.90
WHOLE_WINDOW = 5
LIST_FLOOR = 1.0
RATE_COLUMN = "per_game_half_ppr"
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


@dataclass(frozen=True)
class SavedList:
    """One saved copy of a source's list: {player_key: half PPR points a game}. A listed player whose number did not
    read is None: still listed."""
    day: date
    rates: dict[int, float | None] = field(default_factory=dict)


def saved_lists(rows: list[dict], day_column: str) -> list[SavedList]:
    """Saved table rows -> lists, oldest first. A re-saved day is its newest save only (latest_save_rows)."""
    by_day: dict[date, list[dict[str, Any]]] = {}
    for r in rows:
        by_day.setdefault(date.fromisoformat(str(r[day_column])[:10]), []).append(r)
    out = []
    for day in sorted(by_day):
        newest, _superseded = latest_save_rows(by_day[day])
        out.append(SavedList(day, {int(r["player_key"]): None if r.get(RATE_COLUMN) is None else float(r[RATE_COLUMN])
                                   for r in newest if r.get("player_key") is not None}))
    return out


def _surname(name: str) -> str:
    parts = [p for p in norm_player_name(name or "").split() if p not in SUFFIXES]
    return parts[-1] if parts else ""


def list_is_whole(lists: list[SavedList], index: int, pos: str, pos_of: dict[int, str]) -> bool:
    """False for a short list (a partial fetch), one that stops well above 0 at this position (a cut-off page), or one
    with no earlier list to compare with."""
    rates = [v for k, v in lists[index].rates.items() if pos_of.get(k) == pos]
    if min((v for v in rates if v is not None), default=LIST_FLOOR + 1) > LIST_FLOOR:
        return False
    before = [sum(1 for k in x.rates if pos_of.get(k) == pos)
              for x in lists[max(0, index - WHOLE_WINDOW):index]]
    return bool(before) and len(rates) >= WHOLE_SHARE * median(before)


def genuinely_unlisted(lists: list[SavedList], key: int, pos: str, pos_of: dict[int, str], *, name: str = "",
                       unmatched: Iterable[str] = (), held: bool = False) -> bool:
    """True when the source itself does not list him. `lists` is its saved lists, oldest first.

    False (he is missing, never 0) when he is on one of the newest CONFIRM_LISTS lists, or when we cannot tell:
      held       we hold the source's number back (rz_held, JEG-555), so it does list him;
      unmatched  a name on the source's list that our import could not store shares his surname. The caller supplies
                 the names. The savers' queue (player_name_aliases) is not enough by itself: a position conflict whose
                 row is already verified is refused on every save and leaves no new record there;
      fetch      no list before the newest CONFIRM_LISTS, or one of those is short or cut off (list_is_whole).
    """
    if held or len(lists) <= CONFIRM_LISTS:
        return False
    newest = range(len(lists) - CONFIRM_LISTS, len(lists))
    if any(key in lists[i].rates for i in newest):
        return False
    if _surname(name) and _surname(name) in {_surname(n) for n in unmatched}:
        return False
    return all(list_is_whole(lists, i, pos, pos_of) for i in newest)
