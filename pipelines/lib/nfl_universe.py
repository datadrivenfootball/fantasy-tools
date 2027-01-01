"""JEG-502: the active NFL player universe (QB/RB/WR/TE) for players.json.

Jeremy, 2026-10-09 (GL-20): "All players in the active NFL universe should be
available in the search; even if they are not rostered, on practice squads,
etc. The user knowing they are a 0 is better than the user questioning why
they aren't in the tool."

Source: the Sleeper identity base (data/inputs/sleeper_identity_base.json,
refreshed Tue + Thu by sleeper-identity-refresh.yml from Sleeper
/players/nfl). Dates are measured from the base's own meta.pulled_at, so the
same base always gives the same universe.

Definition of "active" (a QB/RB/WR/TE is in the universe when either holds):
  1. On an NFL team: Sleeper `team` is set (53-man roster, practice squad,
     injured reserve, PUP and the other reserve lists: Sleeper keeps the team
     on all of them) AND a sign of life: a Sleeper news item within
     RECENT_NEWS_DAYS of the pull (`last_news`) or Sleeper status "Practice
     Squad". Sleeper never clears a retired
     player's team (Ben Roethlisberger is still PIT, last news 2022).
  2. Free agent: no team, Sleeper `active` is true, and a news item within
     RECENT_NEWS_DAYS of the pull. This keeps players released or unsigned
     this year and drops long-retired players Sleeper still flags active.

Roster status (one code per player, first match wins):
  practice_squad   Sleeper status "Practice Squad"; or on a team, status
                   Active, with no depth-chart slot (inferred: Sleeper lists
                   practice-squad players this way; roster_status_inferred)
  injured_reserve  on a team, injury_status "IR" (or status Injured Reserve)
  pup              on a team, injury_status "PUP" and status Inactive (or
                   status Physically Unable to Perform)
  reserve          on a team, status Inactive for another reason
                   (suspended, non-football injury, exempt)
  active_roster    on a team, status Active, with a depth-chart slot
  free_agent       no team (rule 2)
  (none)           player_status.json, pulled after the base, has him on
                   another club (with_newer_clubs): the club is known, his
                   place on its roster is not
"""

from __future__ import annotations

from datetime import date

try:
    from .canonical_players import name_rows, sleeper_key  # any package path: lib.x or pipelines.lib.x
    from .timestamps import parse_iso_timestamp
except ImportError:  # pipelines/lib itself on sys.path (flat import)
    from canonical_players import name_rows, sleeper_key
    from timestamps import parse_iso_timestamp

UNIVERSE_POSITIONS = ("QB", "RB", "WR", "TE")
RECENT_NEWS_DAYS = 365
# Jeremy 2026-10-09 (JEG-502): free agents need news in the last 90 days, so
# long-gone names (Antonio Brown, T.Y. Hilton) drop out of search.
FREE_AGENT_NEWS_DAYS = 90
PLACEHOLDER_NAMES = {"duplicate player"}
# JEG-1505 (Jeremy, 2026-11-04): "including all unretired players in the
# universe as there will always be a few per season that reenter the picture."
# Sleeper marks almost nobody retired, so the evidence is an NFL game this
# season or in the three before it. That covers 142 of the 145 players who came
# back in 2024-2026 after more than a year between games.
PLAYED_SEASONS = 4
# JEG-2169: 21% of Sleeper's fantasy-position players were on a club in every
# pull from November to Christmas 2026. Well below that, the pull lost its teams.
MIN_CLUB_SHARE = 0.15

# Sleeper team codes that differ from the board's (games_remaining aliases).
_TEAM_FIX = {"LAR": "LA", "JAC": "JAX", "WSH": "WAS"}

STATUS_LABELS = {
    "active_roster": "Active roster",
    "practice_squad": "Practice squad",
    "injured_reserve": "Injured reserve",
    "pup": "Physically unable to perform list",
    "reserve": "Reserve list",
    "free_agent": "Free agent",
}
STATUS_ORDER = tuple(STATUS_LABELS)

DEFINITION = (
    "Every QB/RB/WR/TE Sleeper lists on an NFL team (active roster, practice "
    "squad, injured reserve, PUP and other reserve lists), plus free agents "
    f"Sleeper flags active. A rostered player needs a Sleeper news item in the {RECENT_NEWS_DAYS} "
    f"days before the identity pull, a free agent one in the {FREE_AGENT_NEWS_DAYS} days "
    "(a rostered player may instead carry "
    "Sleeper's practice-squad status), which drops "
    "retired players Sleeper still lists on a team. Practice squad is "
    "Sleeper's status, or inferred for a rostered player with no depth-chart slot.")

def board_team(team: str | None) -> str:
    t = (team or "").strip().upper()
    return _TEAM_FIX.get(t, t)


def roster_status(entry: dict) -> tuple[str, bool]:
    """(status code, inferred?) for one Sleeper base entry already in the universe."""
    status = (entry.get("status") or "").strip()
    injury = (entry.get("injury_status") or "").strip().upper()
    if not entry.get("team"):
        return "free_agent", False
    if status == "Practice Squad":
        return "practice_squad", False
    if injury == "IR" or status == "Injured Reserve":
        return "injured_reserve", False
    if status == "Physically Unable to Perform" or (injury == "PUP" and status != "Active"):
        return "pup", False
    if status != "Active":
        return "reserve", False
    if entry.get("depth_chart_order") in (None, ""):
        return "practice_squad", True
    return "active_roster", False


def _pulled_on(base: dict) -> date:
    pulled = ((base.get("meta") or {}).get("pulled_at") or "")[:10]
    return date.fromisoformat(pulled)


def _recent_news(entry: dict, pulled_on: date, window: int = RECENT_NEWS_DAYS) -> bool:
    try:
        news = date.fromisoformat(entry.get("last_news") or "")
    except ValueError:
        return False
    return (pulled_on - news).days <= window


def in_universe(entry: dict, pulled_on: date) -> bool:
    if entry.get("pos") not in UNIVERSE_POSITIONS:
        return False
    if (entry.get("name") or "").strip().lower() in PLACEHOLDER_NAMES:
        return False
    if entry.get("team"):
        # Sleeper never clears the team of a retired player (Ben
        # Roethlisberger: PIT, last news 2022), so a team needs a sign of
        # life: news this year or Sleeper's own practice-squad status. (An
        # injury designation is not one: Sleeper keeps stale ones, e.g. a
        # 2021 "Questionable" on a player with no news since.)
        return _recent_news(entry, pulled_on) or entry.get("status") == "Practice Squad"
    return bool(entry.get("active")) and _recent_news(entry, pulled_on, FREE_AGENT_NEWS_DAYS)


def active_universe(base: dict) -> dict[str, dict]:
    """{sleeper_id: record} for every player in the universe.

    record: name, pos, team (board code, "" for a free agent), roster_status,
    roster_status_label, roster_status_inferred, injury_status,
    depth_chart_position, depth_chart_order, sleeper_id.
    """
    pulled_on = _pulled_on(base)
    out = {}
    for sid, entry in (base.get("by_sleeper_id") or {}).items():
        if not in_universe(entry, pulled_on):
            continue
        code, inferred = roster_status(entry)
        out[sid] = {
            "sleeper_id": sid,
            "name": entry["name"],
            "pos": entry["pos"],
            "team": board_team(entry.get("team")),
            "roster_status": code,
            "roster_status_label": STATUS_LABELS[code],
            "roster_status_inferred": inferred,
            "injury_status": entry.get("injury_status"),
            "depth_chart_position": entry.get("depth_chart_position"),
            "depth_chart_order": entry.get("depth_chart_order"),
        }
    return out


def with_newer_clubs(universe: dict, base: dict, status: dict | None) -> dict:
    """The universe's records, on the club player_status.json gives when it is newer.

    The base is pulled Tuesday and Thursday, player_status.json twice a day,
    both from Sleeper /players/nfl (JEG-2166: Darius Slayton signed with MIN and
    was still a free agent in the base). The status file holds only players on a
    club, so a player missing from it proves nothing and keeps the base's club
    and status. A player on a new club drops the base's roster status and depth
    slot, which describe the old one. Who is in the universe, and each player's
    key, come from the base alone.
    """
    if not status or parse_iso_timestamp(status["as_of"]) <= parse_iso_timestamp(
            base["meta"]["pulled_at"]):
        return dict(universe)
    out = {}
    for key, rec in universe.items():
        entry = status["by_sleeper_id"].get(rec["sleeper_id"]) or {}
        club = board_team(entry.get("team"))
        if club and club != rec["team"]:
            rec = {**rec, "team": club, "roster_status": None, "roster_status_label": None,
                   "roster_status_inferred": False, "injury_status": entry.get("injury_status"),
                   "depth_chart_position": None, "depth_chart_order": None}
        out[key] = rec
    return out


def lost_its_clubs(base: dict) -> bool:
    """True when too few players in the base are on a club for "no club" to mean released."""
    entries = (base.get("by_sleeper_id") or {}).values()
    return sum(1 for e in entries if e.get("team")) < MIN_CLUB_SHARE * len(entries)


def without_free_agents(universe: dict, table_team) -> dict:
    """The universe when the base lost its clubs: nobody is a free agent on its
    word. table_team(key) fills the club; the roster status is unknown."""
    return {key: rec if rec["team"] else {
        **rec, "team": table_team(key), "roster_status": None,
        "roster_status_label": None, "roster_status_inferred": False}
        for key, rec in universe.items()}


def listed_clubs(base: dict, status: dict | None, resolve_key, min_players: int, refused=()) -> dict[int, str]:
    """{player_key: Sleeper's club, "" when Sleeper lists him with none}, for
    every QB/RB/WR/TE in the base, also those outside the universe (JEG-2169:
    Tyler Lockett, LV on the players table, no club at Sleeper, last news in July).

    A player Sleeper does not list is left out: that is no proof either way. So
    is a key whose Sleeper records disagree, and a record in refused
    (refused_accent_ties), which may be another person's. The club in player_status.json wins
    when that file is newer. {} when the base is too small or lost its clubs.
    """
    entries = base.get("by_sleeper_id") or {}
    if len(entries) < min_players or lost_its_clubs(base):
        return {}
    newer = status["by_sleeper_id"] if status and parse_iso_timestamp(
        status["as_of"]) > parse_iso_timestamp(base["meta"]["pulled_at"]) else {}
    clubs: dict[int, set[str]] = {}
    for sid, entry in entries.items():
        if entry.get("pos") not in UNIVERSE_POSITIONS or sid in refused:
            continue
        key = resolve_key(entry["name"], entry["pos"])
        if key is not None:
            club = (newer.get(sid) or {}).get("team") or entry.get("team")
            clubs.setdefault(int(key), set()).add(board_team(club))
    return {key: found.pop() for key, found in clubs.items() if len(found) == 1}


def played_recently(last_season: dict[int, int]) -> set[int]:
    """The player_keys with a game in the last PLAYED_SEASONS seasons, counted
    from the newest season in the data. last_season is {player_key: season}."""
    newest = max(last_season.values(), default=0)
    return {key for key, season in last_season.items() if season > newest - PLAYED_SEASONS}


def refused_accent_ties(base: dict, registry, id_keys: dict[str, int] | None = None) -> dict[str, str]:
    """{sleeper_id: reason} for each Sleeper player who reaches a players-table row
    only once accents are removed, and may not take it (JEG-2217).

    The one rule for the insert step, the bake and the id index. Such a tie holds
    only when the row is active, has his position, carries no other Sleeper id, no
    other row carries his, and no other Sleeper player claims it. Claims are counted over the whole base: the
    row's own player may have left the active universe. Every other tie is a case
    for review. An exact spelling is never refused here.

    id_keys: {sleeper_id: player_key} known from ids, beside the rows' own sleeper_id.
    """
    row_ids: dict[int, set[str]] = {}
    for sid, key in (id_keys or {}).items():
        row_ids.setdefault(int(key), set()).add(str(sid))
    for key, row in registry.by_key.items():
        if row["sleeper_id"]:
            row_ids.setdefault(key, set()).add(str(row["sleeper_id"]))

    claims: dict[int, set[str]] = {}
    ties: dict[str, tuple[list[dict], list[dict]]] = {}
    for sid, entry in (base.get("by_sleeper_id") or {}).items():
        pos = entry.get("pos")
        if pos not in UNIVERSE_POSITIONS:
            continue
        name = entry["name"]
        rows, by_accent = name_rows(name, registry)
        rows = [r for r in rows if r["position"] in UNIVERSE_POSITIONS]
        if by_accent and rows:
            fit = [r for r in rows if r["active"] and r["position"] == pos]
            ties[sid] = rows, fit
            claimed = [r["player_key"] for r in fit or rows]
        else:
            key = sleeper_key(name, pos, registry)
            claimed = [r["player_key"] for r in rows] if key is None else [key]
        for key in claimed:
            claims.setdefault(key, set()).add(sid)

    refused = {}
    for sid, (rows, fit) in ties.items():
        why = None
        if not fit:
            why = "no such row is active at his position"
        elif len(fit) > 1:
            why = "more than one row fits"
        else:
            key = fit[0]["player_key"]
            ids, rivals = row_ids.get(key, set()) - {sid}, claims[key] - {sid}
            own = sorted(k for k, held in row_ids.items() if sid in held and k != key)
            if own:
                why = f"his Sleeper id is on player_key {own[0]}"
            elif ids:
                why = f"the row belongs to Sleeper id {', '.join(sorted(ids))}"
            elif rivals:
                why = f"Sleeper id {', '.join(sorted(rivals))} also claims the row"
        if why:
            named = ", ".join(f"{r['player_key']} {r['full_name']} ({r['position']})" for r in fit or rows)
            refused[sid] = f"the name matches {named} only without accents, and {why}"
    return refused


def assign_keys(universe: dict[str, dict], resolve_key, refused=()) -> dict[str, int]:
    """{sleeper_id: player_key}.

    resolve_key(name, pos) -> canonical player_key or None (fail-closed, the
    bake's own resolver). A canonical key two universe players both resolve to
    stays with the one on a team when exactly one is. A player with no key, or
    in refused (refused_accent_ties), is left out (every row ties back to the
    players table, JEG-438): the Sleeper identity refresh inserts the missing
    ones or lists them for review (sync_sleeper_players.py).
    """
    claims: dict[int, list[str]] = {}
    for sid, rec in universe.items():
        key = None if sid in refused else resolve_key(rec["name"], rec["pos"])
        if key is not None:
            claims.setdefault(int(key), []).append(sid)
    keys: dict[str, int] = {}
    for key, sids in claims.items():
        if len(sids) == 1:
            keys[sids[0]] = key
            continue
        rostered = [s for s in sids if universe[s]["team"]]
        if len(rostered) == 1:
            keys[rostered[0]] = key
    return keys


def unpriced_reason(rec: dict) -> str:
    """Why a universe player has a row but no source prices him."""
    if not rec["roster_status_label"]:
        return "No chart or projection prices this player."
    where = f" ({rec['team']})" if rec.get("team") else ""
    return f"{rec['roster_status_label']}{where}. No chart or projection prices this player."


def summary(players: list[dict], base: dict, unkeyed: list[dict] | None = None) -> dict:
    """meta.universe counts for players.json and the fidelity pulse."""
    by_status = {code: 0 for code in STATUS_ORDER}
    n_unknown = n_new_club = 0
    for p in players:
        code = p.get("roster_status")
        if code in by_status:
            by_status[code] += 1
        elif p.get("sleeper_id"):  # in the universe, on a club newer than the base
            n_new_club += 1
        else:
            n_unknown += 1
    return {
        "definition": DEFINITION,
        "identity_base_pulled_at": (base.get("meta") or {}).get("pulled_at"),
        "n_rows": len(players),
        "n_nfl_active": sum(by_status.values()),
        "by_roster_status": by_status,
        "n_not_in_nfl_active": n_unknown,
        "n_new_club_since_identity_pull": n_new_club,
        "n_practice_squad_inferred": sum(1 for p in players if p.get("roster_status_inferred")),
        "n_universe_only": sum(1 for p in players if p.get("universe_only")),
        # Universe players with no players-table row yet (no row this bake).
        "n_not_on_players_table": len(unkeyed or []),
        "not_on_players_table": sorted(f"{u['name']} ({u['pos']}, {u['team'] or 'free agent'})"
                                       for u in (unkeyed or []))[:50],
    }
