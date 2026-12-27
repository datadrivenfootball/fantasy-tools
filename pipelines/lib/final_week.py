"""The season's final values: the projections from before the first Week 17 kickoff (JEG-2109).

Jeremy, 2026-12-26, "B": "Thursday's kickoff, for everyone. It's one moment for all
players, but it ignores any news from Friday on."

One cutoff for every source and team: the first kickoff of the last counted week
(games_remaining.LAST_COUNTED_WEEK), Thursday 2026-12-31 19:15 CT as scheduled. The
site keeps each projection source's last save from before it. "Before" is judged by
when we saved, never by the date a source prints (CBS overwrites one date all day,
Razzball saves an old date again days later).

- Before the cutoff every build uses the newest save, as in any week, and keeps a
  copy of it: the whole snapshot (CBS, Razzball) in STATE_PATH, ESPN in the committed
  CSV. rebuild-chain commits both with the build that used them, never when it fails.
- From the cutoff on the jobs that save these sources leave the tables alone
  (save_closed), so the last save from before it waits there until a build has used it.
- The first build after the cutoff takes a save from before it that no build had used
  yet, else the kept copy, and seals the source. From then on nothing is read or
  chosen, and players.json is not baked again (projection_identity.decide).
  ESPN is sealed only on the CSV that holds that last save. A build that does not have
  it, or cannot tell, uses the committed CSV and leaves the choice to the next build.

The kickoff comes from the NFL schedule, read at every import. The cutoff follows it
until the kickoff it had has passed; then it stays. If the schedule cannot be read, or
is not complete, the last one read stands, and with none the usual Thursday kickoff.

The dates come from nfl_week (SEASON, CONTENT_WEEK_1_START): moving that calendar to
the next season ends all of it, and a file of another season is ignored.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

for _dir in (Path(__file__).resolve().parent, Path(__file__).resolve().parents[1]):
    if str(_dir) not in sys.path:
        sys.path.append(str(_dir))
import nfl_week  # noqa: E402
from games_remaining import LAST_COUNTED_WEEK  # noqa: E402
from timestamps import parse_iso_timestamp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROJECTIONS = ("espn", "cbsros", "razzball")
# A subfolder: only data/history/*.json is copied to the site. rebuild-chain commits data/history.
STATE_PATH = ROOT / "data" / "history" / "final-week" / "kept.json"
ESPN_CSV = ROOT / "data" / "inputs" / "espn_projections.csv"
HISTORY_INDEX = ROOT / "data" / "history" / "index.json"
SEASON_END = ROOT / "config" / "source_season_end.json"
SCHEMA = "final-week-v2"
SCHEDULE_TABLE = "nflverse_schedule_snapshots"
GAMES = 16  # every team plays in the last counted week
PAGE_CUTOFF = re.compile(r"FINAL_AT = '[^']*'")


def week_start() -> date:
    """First day (Tuesday) of the last counted week."""
    return nfl_week.content_week_start(LAST_COUNTED_WEEK)


def usual_kickoff() -> datetime:
    """Thursday 20:15 New York of the last counted week: the cutoff until a schedule was read."""
    return datetime.combine(week_start() + timedelta(days=2), time(20, 15), nfl_week.NEW_YORK).astimezone(timezone.utc)


def _utc(value) -> datetime | None:
    try:
        moment = parse_iso_timestamp(str(value)) if value else None
    except ValueError:
        return None
    return moment.astimezone(timezone.utc) if moment and moment.tzinfo else None


def first_kickoff(rows: list[dict]) -> datetime | None:
    """The week's first kickoff in the newest schedule capture of `rows` (New York times), None if that is not complete."""
    newest = max((str(r.get("as_of") or "") for r in rows), default="")
    games = [r for r in rows if str(r.get("as_of") or "") == newest]
    if len(games) != GAMES or not all(r.get("gameday") for r in games):
        return None
    # No time yet: the day's first slot, so the cutoff can only be too early, never after a kickoff.
    first = min(f"{str(r['gameday'])[:10]}T{(r.get('gametime') or '09:30')[:5]}:00" for r in games)
    return parse_iso_timestamp(first).replace(tzinfo=nfl_week.NEW_YORK).astimezone(timezone.utc)


def _digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


class FinalWeek:
    """The cutoff, the kept copies and the clock of one job. Before the last counted week it changes nothing."""

    def __init__(self, path: Path | None = None, now: datetime | None = None):
        self.path = Path(path or STATE_PATH)
        self.now = (now or nfl_week.now_utc()).astimezone(timezone.utc)
        self.active = nfl_week.today_ny(self.now) >= week_start()
        self.changed = False
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8")) if self.active else {}
        except FileNotFoundError:
            doc = {}
        this = {"schema": SCHEMA, "season": nfl_week.SEASON, "week": LAST_COUNTED_WEEK}
        self.doc = doc if all(doc.get(k) == v for k, v in this.items()) else {**this, "cutoff": None, "sources": {}}

    @property
    def cutoff(self) -> datetime:
        return _utc(self.doc.get("cutoff")) or usual_kickoff()

    @property
    def final(self) -> bool:
        return self.active and self.now >= self.cutoff

    def follow_schedule(self, fetch) -> None:
        """Take the first kickoff from today's schedule, unless the one we had has passed."""
        if not self.active or self.final:
            return
        try:
            fresh = first_kickoff(fetch(
                SCHEDULE_TABLE, f"?select=as_of,gameday,gametime&season=eq.{nfl_week.SEASON}&week=eq.{LAST_COUNTED_WEEK}"
                                f"&game_type=eq.REG&order=as_of.desc&limit={GAMES}"))
        except Exception as e:  # noqa: BLE001 - any failed read keeps the last kickoff
            print(f"::warning title=final-week::schedule not read ({type(e).__name__})")
            fresh = None
        if fresh is None:
            print(f"::warning title=final-week::no complete Week {LAST_COUNTED_WEEK} schedule; the cutoff stays {self.cutoff.isoformat()}")
        else:
            self.doc["cutoff"], self.changed = fresh.isoformat(), True

    # -- the kept copies
    def entry(self, source: str) -> dict:
        return self.doc["sources"].get(source) or {}

    def sealed(self, source: str) -> tuple[dict, dict] | None:
        """(snapshot, manifest fields) the first build after the cutoff settled CBS or Razzball on, else None.
        ESPN's numbers are in the CSV; its snapshot only dates them and is imported as always."""
        kept = self.entry(source)
        return (kept["snapshot"], kept["fields"]) if self.final and kept.get("sealed") and "snapshot" in kept else None

    def settle(self, source: str, snapshot: dict, fields: dict, saved_at) -> tuple[dict, dict]:
        """The newest save in, the copy this build uses out; it is kept. saved_at: the latest stamp on the save's rows."""
        if not self.active:
            return snapshot, fields
        kept, saved = self.entry(source), _utc(saved_at)
        if self.final:
            unused = saved and saved < self.cutoff and saved > (_utc(kept.get("saved_at")) or saved - timedelta(seconds=1))
            if not unused:
                if not kept:
                    raise SystemExit(f"Fail closed: no {source} copy from before the Week {LAST_COUNTED_WEEK} kickoff "
                                     f"({self.cutoff.isoformat()}); the newest save is from {saved_at}.")
                snapshot, fields, saved_at = kept["snapshot"], kept["fields"], kept["saved_at"]
            print(f"{source}: final for the season on the save of {saved_at} (JEG-2109)")
            if not saved:
                print(f"::warning title=final-week::{source}: save time not read; the next build looks again")
        self.doc["sources"][source] = {"saved_at": saved_at, "sealed": self.final and bool(saved), "fields": fields, "snapshot": snapshot}
        self.changed = True
        return snapshot, fields

    def espn_csv(self, new: Path, committed: Path | None = None, saved_at=None, is_newest=lambda path: None) -> Path:
        """The CSV to build from: `new`, and after the cutoff the committed one, unless `new` holds the last save from
        before it. saved_at: when the newest stored save was made, or a function that reads it. is_newest(path):
        whether a CSV holds that save, None when that cannot be read."""
        committed, new = Path(committed or ESPN_CSV), Path(new)
        kept = self.entry("espn")
        if not self.active:
            return new
        # "replaces" is the CSV that the sealed one took the place of. Still there: that build did not publish its CSV.
        if self.final and kept.get("sealed") and (not kept.get("replaces") or kept["replaces"] != _digest(committed)):
            return committed
        pulled = _utc(saved_at() if callable(saved_at) else saved_at)
        entry = {"saved_at": pulled.isoformat() if pulled else kept.get("saved_at"), "sealed": self.final}
        use_new = not self.final
        if self.final:
            before = bool(pulled and pulled < self.cutoff)
            use_new = before and is_newest(new) is True
            if use_new:
                if _digest(new) != _digest(committed):
                    entry["replaces"] = _digest(committed)
            else:
                # A save from after the cutoff in the table: the one before it is gone, and there is nothing to wait for.
                entry = {"saved_at": kept.get("saved_at"), "sealed": bool(pulled) and not before}
                if not entry["sealed"]:
                    print("::warning title=final-week::ESPN: the CSV of the last save before the cutoff was not found, or "
                          "that could not be checked; the committed CSV stays and the next build looks again")
        self.doc["sources"]["espn"], self.changed = entry, True
        return new if use_new else committed

    def save(self) -> None:
        if self.changed:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.doc, indent=0, sort_keys=True, default=str) + "\n", encoding="utf-8")

    # -- for the checks
    def saved_at(self, source: str) -> datetime | None:
        """When the copy the site keeps was saved; None when that is not known."""
        return _utc(self.entry(source).get("saved_at"))

    def stored_rows(self, source: str) -> tuple[list[dict], str | None]:
        """(the kept CBS or Razzball snapshot as rows of its table, its date), for the fidelity pulse."""
        snapshot = self.entry(source).get("snapshot") or {}
        day = snapshot.get("vintage_date")
        extra = {"cbsros": {}, "razzball": {"per_game_standard": "rz_std_ppg", "per_game_half_ppr": "rz_half_ppr_ppg",
                                            "per_game_ppr": "rz_ppr_ppg"}}[source]
        label = {"cbsros": "cbs_snapshot_date", "razzball": "razzball_snapshot_date"}[source]
        return [{**r, **{col: r[key] for col, key in extra.items()}, label: day} for r in snapshot.get("rows") or []], day

    def copy_id(self, source: str, espn_csv: Path | None = None) -> str | None:
        """The identity of the numbers the site keeps for a source: what a release names (config/source_season_end.json)."""
        if source == "espn":
            return hashlib.sha256(Path(espn_csv or ESPN_CSV).read_bytes()).hexdigest()
        snapshot = self.entry(source).get("snapshot")
        return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest() if snapshot else None


# ------------------------------------------------------------------ for jobs that only need the clock

def cutoff() -> datetime:
    return FinalWeek().cutoff


def is_final(now: datetime | None = None) -> bool:
    return FinalWeek(now=now).final


def save_closed(source: str, stamp) -> bool:
    """Whether a save stamped `stamp` (its rows' pulled_at) comes too late to count. It must not be written then: it would
    take the place of the last save from before the cutoff, which a build may still have to use."""
    closed = is_final(_utc(stamp))
    if closed:
        print(f"{source}: final for the season; the save of {stamp} is not written, the last one from before the cutoff stays (JEG-2109)")
    return closed


def final_weeks(now: datetime | None = None) -> dict[str, int]:
    """{source: final week} for the projections once they are final, else {}."""
    return {s: LAST_COUNTED_WEEK for s in PROJECTIONS} if is_final(now) else {}


def judged_at(now: datetime) -> datetime:
    """The clock an age is measured on: it stops at the cutoff, so what was current then
    never turns stale, and what was stale then never stops being so."""
    final = FinalWeek(now=now)
    return min(now, final.cutoff - timedelta(seconds=1)) if final.final else now


def stopped_chart_cap(source: str) -> str:
    """After the cutoff, the PostgREST filter that keeps a trade chart that has stopped for the season on the week the
    site has. One that came back would make two current charts and move every value from the projections to them."""
    if not is_final():
        return ""
    doc = json.loads(SEASON_END.read_text(encoding="utf-8"))
    entry = (doc.get("sources") or {}).get(source) if doc.get("season") == nfl_week.SEASON else None
    if not entry or source in PROJECTIONS:
        return ""
    served = (json.loads(HISTORY_INDEX.read_text(encoding="utf-8")).get("served") or {}).get(source) or {}
    return f"&week=lte.{max(entry['final_week'], served.get('week') or 0)}"


def page_text(text: str) -> str:
    """app/next/site.js as published: its cutoff is the one in force (they differ only when the first game moved)."""
    return PAGE_CUTOFF.sub(f"FINAL_AT = '{cutoff().strftime('%Y-%m-%dT%H:%M:%SZ')}'", text)


if __name__ == "__main__":
    print("cutoff", cutoff().isoformat(), "final" if is_final() else "not yet")
    for name in PROJECTIONS:
        print(name, FinalWeek().copy_id(name))
