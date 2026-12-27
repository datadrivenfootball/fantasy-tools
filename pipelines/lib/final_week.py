"""The season's final values: Week 17 projections, kept (JEG-2109).

Jeremy, 2026-12-24, "A": "Freeze the last Week 17 values and label them final."
After the last counted week (games_remaining.LAST_COUNTED_WEEK) the three
projection sources publish Week 18 numbers only. DDF Value stays on each player's
last number from before his own team's game that week.

One rule and one cutoff:

1. Kickoff. Until a team kicks off, its players follow the newest save, as in any
   week. From kickoff they stay on the last number saved before it. Kickoffs come
   from the NFL schedule; "before" is judged by when we saved, never by the date a
   source prints (Razzball re-saves an old date days later, CBS one date all day).
2. Cutoff. From Tuesday 00:00 New York after the week (final_at) nothing is chosen
   any more: the build uses the numbers the site already has. A game still to be
   played then (postponed) is cut off here too.

The stores overwrite rows in place, so they cannot give an earlier number back.
The rows each build used are therefore kept in STATE_PATH (CBS, Razzball) and in
the committed ESPN CSV; rebuild-chain commits both with the build that used them,
and never when the build fails. So a late, failed or repeated job finds the last
published numbers, not what a source says now.

The dates come from nfl_week (SEASON, CONTENT_WEEK_1_START): moving that calendar
to the next season ends all of it, and a file of another season is ignored.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

for _dir in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(_dir) not in sys.path:
        sys.path.append(str(_dir))
import nfl_week  # noqa: E402
from games_remaining import LAST_COUNTED_WEEK, canonical_team  # noqa: E402
from timestamps import parse_iso_timestamp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROJECTIONS = ("espn", "cbsros", "razzball")
# A subfolder: only data/history/*.json is copied to the site. rebuild-chain commits data/history.
STATE_PATH = ROOT / "data" / "history" / "final-week" / "rows.json"
SCHEMA = "final-week-rows-v1"
SCHEDULE_TABLE = "nflverse_schedule_snapshots"
# Added to a kept row: the date label of the save its numbers come from.
KEPT = "kept_from"


# ------------------------------------------------------------------ calendar

def week_start() -> date:
    """First day (Tuesday) of the last counted week."""
    return nfl_week.content_week_start(LAST_COUNTED_WEEK)


def last_day() -> date:
    """Last day (Monday) of the last counted week."""
    return nfl_week.content_week_start(LAST_COUNTED_WEEK + 1) - timedelta(days=1)


def final_at() -> datetime:
    """The one cutoff: the midnight that ends last_day() in New York."""
    return datetime.combine(last_day() + timedelta(days=1), time(), nfl_week.NEW_YORK)


def is_final(today: date | None = None) -> bool:
    """True from the cutoff on (a New York day; default today)."""
    return (today or nfl_week.today_ny()) > last_day()


def final_weeks(today: date | None = None) -> dict[str, int]:
    """{source: final week} for the projections once they are final, else {}."""
    return {s: LAST_COUNTED_WEEK for s in PROJECTIONS} if is_final(today) else {}


def judged_at(now: datetime) -> datetime:
    """The clock an age is measured on: it stops at the cutoff, so what was current then
    never turns stale, and what was stale then never stops being so."""
    return min(now, final_at() - timedelta(seconds=1))


def date_cap(date_key: str) -> str:
    """The PostgREST filter that leaves out captures labelled after the last counted week."""
    return f"&{date_key}=lte.{last_day().isoformat()}"


# ------------------------------------------------------------------ kickoffs

def _utc(value) -> datetime | None:
    try:
        moment = parse_iso_timestamp(str(value)) if value else None
    except ValueError:
        return None
    return moment.astimezone(timezone.utc) if moment and moment.tzinfo else None


def kickoffs_from(rows: list[dict]) -> dict[str, str]:
    """{team: kickoff, UTC} from the newest schedule capture in `rows` (New York times)."""
    newest = max((str(r.get("as_of") or "") for r in rows), default="")
    out = {}
    for r in rows:
        if str(r.get("as_of") or "") != newest or not r.get("gameday"):
            continue
        # No time yet: the day's first slot, so a number can only be too early, never a played game's.
        local = parse_iso_timestamp(f"{str(r['gameday'])[:10]}T{(r.get('gametime') or '09:30')[:5]}:00")
        kick = local.replace(tzinfo=nfl_week.NEW_YORK).astimezone(timezone.utc).isoformat()
        out.update({canonical_team(r["home_team"]): kick, canonical_team(r["away_team"]): kick})
    return out


def read_kickoffs(fetch) -> dict[str, str]:
    return kickoffs_from(fetch(
        SCHEDULE_TABLE, f"?select=as_of,gameday,gametime,home_team,away_team&season=eq.{nfl_week.SEASON}"
                        f"&week=eq.{LAST_COUNTED_WEEK}&game_type=eq.REG&order=as_of.desc&limit=16"))


# ------------------------------------------------------------------ the rows

def _key(row: dict) -> int | None:
    try:
        return int(row.get("player_key"))
    except (TypeError, ValueError):
        return None


class FinalWeek:
    """The kept rows and the clock of one job. Outside the last counted week it changes nothing."""

    def __init__(self, path: Path | None = None, now: datetime | None = None):
        self.path = Path(path or STATE_PATH)
        self.now = (now or nfl_week.now_utc()).astimezone(timezone.utc)
        self.final = is_final(nfl_week.today_ny(self.now))
        self.active = nfl_week.today_ny(self.now) >= week_start()
        self.changed = False
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8")) if self.active else {}
        except FileNotFoundError:
            doc = {}
        self.doc = (doc if (doc.get("season"), doc.get("week")) == (nfl_week.SEASON, LAST_COUNTED_WEEK) else
                    {"schema": SCHEMA, "season": nfl_week.SEASON, "week": LAST_COUNTED_WEEK, "kickoffs": {}, "sources": {}})

    # -- when a team is done
    def cut(self, team) -> datetime:
        """When the team's numbers stop moving: its kickoff, or the cutoff if that is earlier."""
        kick = _utc(self.doc["kickoffs"].get(canonical_team(team)))
        return min(kick, final_at()) if kick else final_at()

    def locked(self, team, now: datetime | None = None) -> bool:
        return self.active and self.cut(team) <= (now or self.now)

    def load_kickoffs(self, fetch) -> None:
        """Today's schedule over the last one a build read. Neither: stop, or a played team would look unplayed.
        A game the newest capture lacks, or has without a date, keeps the kickoff we had: its teams stay done."""
        try:
            fresh = read_kickoffs(fetch)
        except Exception as e:  # noqa: BLE001 - any failed read falls back to the kept copy
            print(f"::warning title=final-week::schedule not read ({type(e).__name__}); the last kickoffs are used")
            fresh = {}
        self.doc["kickoffs"] = dict(sorted({**self.doc["kickoffs"], **fresh}.items()))
        if not self.doc["kickoffs"]:
            raise SystemExit(f"Fail closed: no Week {LAST_COUNTED_WEEK} kickoffs; cannot tell which teams have played.")

    # -- CBS and Razzball
    def entry(self, source: str) -> dict | None:
        return self.doc["sources"].get(source)

    def sealed(self, source: str) -> dict | None:
        """After the cutoff: what the site already has, {"vintage", "table_week", "rows"}. Else None."""
        return self.entry(source) if self.final else None

    def choose(self, source: str, rows: list[dict], *, team_of: dict, stamp_key: str = "pulled_at",
               earlier: list[dict] = (), date_key: str | None = None) -> tuple[list[dict], list[int]]:
        """(rows to price, player keys with no number from before kickoff).

        rows: the newest save (one stamp for the whole save: the latest on its rows), with
        carried players on their own. earlier: the week's older rows, read only when this
        source has no kept rows yet."""
        kept = {_key(r): r for r in (self.entry(source) or {}).get("rows", [])}
        if not kept:
            kept = self._from_store(earlier, team_of, stamp_key, date_key)
        whole = max((s for s in (_utc(r.get(stamp_key)) for r in rows if not r.get("carried_from")) if s), default=None)
        out, none, seen = [], [], set()
        for row in rows:
            key = _key(row)
            old = kept.get(key)
            team = old["kickoff_team"] if old else canonical_team(team_of.get(key))
            seen.add(key)
            if key is None or not self.locked(team):
                out.append(row)
                continue
            saved = _utc(row.get(stamp_key)) if row.get("carried_from") else whole
            if saved and saved < self.cut(team) and (old is None or saved > (_utc(old["saved_at"]) or saved)):
                out.append(row)
            elif old:
                out.append({**_as_kept(old, date_key), "listed": not row.get("carried_from")})
            else:
                none.append(key)
        out += [{**_as_kept(r, date_key), "listed": False} for k, r in sorted(kept.items()) if k not in seen and self.locked(r["kickoff_team"])]
        return out, sorted(none)

    def _from_store(self, earlier, team_of, stamp_key, date_key) -> dict:
        saves: dict[str, datetime] = {}
        for r in earlier:
            s = _utc(r.get(stamp_key))
            if s:
                saves[str(r.get(date_key))] = max(s, saves.get(str(r.get(date_key)), s))
        out: dict = {}
        for r in sorted(earlier, key=lambda r: str(r.get(date_key))):
            team, saved = canonical_team(team_of.get(_key(r))), saves.get(str(r.get(date_key)))
            if saved and _key(r) is not None and saved < self.cut(team):
                out[_key(r)] = {**r, "kickoff_team": team, "saved_at": saved.isoformat()}
        return out

    def keep(self, source: str, rows: list[dict], vintage: str, *, columns: tuple[str, ...], team_of: dict,
             table_week=None, stamp_key: str = "pulled_at") -> None:
        """Remember the rows this build uses. (After the cutoff they are read, not chosen: sealed().)"""
        if not self.active:
            return
        kept = {_key(r): r for r in (self.entry(source) or {}).get("rows", [])}
        whole = max((str(r[stamp_key]) for r in rows if r.get(stamp_key) and not r.get("carried_from")
                     and not r.get(KEPT)), default=None)
        out = []
        for r in rows:
            key = _key(r)
            if key is None:
                continue
            old = kept.get(key)
            if r.get(KEPT):
                out.append({**{c: r.get(c) for c in columns}, **_carried(r), "kickoff_team": r["kickoff_team"], "saved_at": r["saved_at"]})
                continue
            team = old["kickoff_team"] if old and self.locked(old["kickoff_team"]) else canonical_team(team_of.get(key))
            saved = r.get(stamp_key) if r.get("carried_from") else whole
            out.append({**{c: r.get(c) for c in columns}, **_carried(r), "kickoff_team": team, "saved_at": saved})
        self.doc["sources"][source] = {"vintage": str(vintage), "table_week": table_week,
                                       "rows": sorted(out, key=lambda r: r["player_key"])}
        self.changed = True

    def save(self) -> None:
        if self.changed:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.doc, indent=0, sort_keys=True, default=str) + "\n", encoding="utf-8")

    def copy_id(self, source: str, espn_csv: Path | None = None) -> str | None:
        """The identity of the numbers the site keeps for a source: what a release names (config/source_season_end.json)."""
        if source == "espn":
            return hashlib.sha256(Path(espn_csv or ESPN_CSV).read_bytes()).hexdigest()
        rows = (self.entry(source) or {}).get("rows")
        return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest() if rows else None

    # -- ESPN: the committed CSV is the kept copy
    def espn_csv(self, new: Path, out: Path, committed: Path | None = None, saved_at=None) -> Path:
        """The CSV to build from: `new`, with every team past its kickoff on the committed CSV's rows.

        saved_at: when `new` was pulled, or a function that reads it (unknown = now, so a doubtful pull counts as after kickoff).
        Returns `new` itself while no team is locked, and the committed CSV after the cutoff."""
        committed, new = Path(committed or ESPN_CSV), Path(new)
        if not self.active or new.resolve() == committed.resolve():
            return new
        if self.final:
            return committed
        if not self.doc["kickoffs"]:
            raise SystemExit(f"Fail closed: no Week {LAST_COUNTED_WEEK} kickoffs; cannot tell which teams have played.")
        pulled = min(_utc(saved_at() if callable(saved_at) else saved_at) or self.now, self.now)
        header, fresh = _read_csv(new)
        old_header, old = _read_csv(committed)
        if {r.get("weeks_covered") for r in old} != {r.get("weeks_covered") for r in fresh}:
            print("::warning title=final-week::the committed ESPN CSV covers other weeks; the new pull is used whole")
            return new
        done = [r for r in old if self.locked(r.get("team"), pulled)]
        if not done and not any(self.locked(r.get("team"), pulled) for r in fresh):
            return new
        names = {(r["player_norm"], r["pos"]) for r in done}
        day = fresh[0]["espn_snapshot_date"]
        rows = [r for r in fresh if not self.locked(r.get("team"), pulled) and (r["player_norm"], r["pos"]) not in names]
        # The file has one date, the newest pull's; the row says where its own numbers come from.
        rows += [{**r, "espn_snapshot_date": day, KEPT: r.get(KEPT) or r["espn_snapshot_date"]} for r in done]
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, [*[h for h in header if h != KEPT], KEPT], restval="", extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        print(f"ESPN: {len(done)} players on their last number before their team's Week {LAST_COUNTED_WEEK} game")
        return out


ESPN_CSV = ROOT / "data" / "inputs" / "espn_projections.csv"


def is_listed(row: dict) -> bool:
    """Whether the newest save lists the player. False for one on an earlier number because the source dropped
    him (Razzball's 3 days, JEG-2174, or a team past its kickoff): the table's newest rows do not hold him."""
    return row.get("listed", not row.get("carried_from"))


def _carried(row: dict) -> dict:
    return {"carried_from": row["carried_from"]} if row.get("carried_from") else {}


def _as_kept(row: dict, date_key: str | None) -> dict:
    return {**row, KEPT: str(row.get(date_key) or row["saved_at"])[:10]}


def _read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with Path(path).open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


if __name__ == "__main__":
    for name in PROJECTIONS:
        print(name, FinalWeek().copy_id(name))
