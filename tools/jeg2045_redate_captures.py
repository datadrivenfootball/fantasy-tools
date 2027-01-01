#!/usr/bin/env python3
"""JEG-2045: re-file Monday-night projection captures under their New York week.

Jeremy 2026-12-22, decision "B": rewrite the Monday-night rows of
public.source_projection_captures under their correct week; do not record them as
capture exceptions. Before JEG-2044 the CBS and Razzball savers filed a capture by
the UTC day, so a pull between 20:00 EDT (19:00 EST) and midnight on a Monday took
the NEXT week's midweek slot, and the first-capture-wins rule then ignored the
week's real first capture.

Input: tools/jeg2045_capture_inventory.json, one entry per misdated batch (every
batch has a single capture_at). Each entry either
  move  source_week -> correct_week (the correct slot is empty, or is vacated by
        another entry of the same stage that runs first), or
  drop  remove it from the table: its correct slot already holds an earlier,
        correctly dated capture (`occupant`), and under first-capture-wins this row
        would never have been stored. It is never written over the occupant.
Every touched row is first copied, unchanged and with its id, into
public.source_projection_captures_jeg2045_backup (migration
supabase/migrations/jeg2045_source_projection_captures_backup_20261222.sql).

Output: SQL only. This script never connects to the database. `--sql` prints one
DO block: it runs as one transaction (any failed guard rolls back everything,
including the trigger switch), and is idempotent (a rerun copies nothing new,
deletes and moves nothing, and passes every guard). The append-only trigger is
disabled for the block and re-enabled at its end.

Usage (python3.12):
  tools/jeg2045_redate_captures.py --check            # validate the inventory
  tools/jeg2045_redate_captures.py --plan [--stage 1] # human-readable dry run
  tools/jeg2045_redate_captures.py --sql  [--stage 1] # the write (DO block)
  tools/jeg2045_redate_captures.py --verify-sql       # read-only before/after query
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
import projection_capture as pc  # noqa: E402
from timestamps import parse_iso_timestamp  # noqa: E402

INVENTORY = ROOT / "tools" / "jeg2045_capture_inventory.json"
TABLE = "public.source_projection_captures"
BACKUP = "public.source_projection_captures_jeg2045_backup"
TRIGGER = "source_projection_captures_no_change"
COLS = ("id, source, season, source_week, capture_at, capture_phase, horizon, target_week, "
        "player_key, scoring_format, points, ppg, games, basis, batch_id")


def load(path: Path = INVENTORY) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def selected(inv: dict, stage: str) -> list[dict]:
    return [e for e in inv["entries"] if stage == "all" or str(e["stage"]) == stage]


def ordered(entries: list[dict]) -> list[dict]:
    """Drops first, then moves by ascending target week: each move's target was
    vacated by a drop or by the move before it."""
    drops = [e for e in entries if e["action"] == "drop"]
    moves = sorted((e for e in entries if e["action"] == "move"), key=lambda e: (e["source"], e["correct_week"]))
    return drops + moves


def validate(inv: dict) -> list[str]:
    """Problems with the inventory; empty = every entry follows the New York rule."""
    problems, phase = [], inv["phase"]
    for stage in sorted({str(e["stage"]) for e in inv["entries"]}) + ["all"]:
        entries = selected(inv, stage)
        vacated = {(e["source"], e["stored_week"]) for e in entries}
        targets = [(e["source"], e["correct_week"]) for e in entries if e["action"] == "move"]
        if len(targets) != len(set(targets)):
            problems.append(f"stage {stage}: two moves target one slot")
        for e in entries:
            what = f"{e['source']} {e['batch_id']}"
            at = parse_iso_timestamp(e["capture_at"])
            uuid.UUID(e["batch_id"])
            if pc.capture_slot(at) != (e["correct_week"], phase):
                problems.append(f"{what}: New York slot is {pc.capture_slot(at)}, inventory says "
                                f"({e['correct_week']}, {phase!r})")
            if e["stored_week"] == e["correct_week"]:
                problems.append(f"{what}: not misdated")
            if e["action"] == "drop":
                occ = e.get("occupant") or {}
                occ_at = parse_iso_timestamp(occ["capture_at"]) if occ.get("capture_at") else None
                if occ_at is None or pc.capture_slot(occ_at) != (e["correct_week"], phase) or occ_at >= at:
                    problems.append(f"{what}: drop needs an earlier, correctly dated occupant of its slot")
                if (e["source"], e["correct_week"]) in vacated:
                    problems.append(f"{what}: drop, but its slot's occupant is itself being moved")
            elif e["action"] == "move":
                if e.get("occupant"):
                    problems.append(f"{what}: a move must not have an occupant")
            else:
                problems.append(f"{what}: unknown action {e['action']!r}")
            if sum(e["rows"].values()) <= 0:
                problems.append(f"{what}: no rows")
    return problems


def freed_slots(inv: dict, stage: str) -> list[tuple[str, int, str]]:
    """Slots the stage leaves empty: (source, week, why)."""
    entries = selected(inv, stage)
    filled = {(e["source"], e["correct_week"]) for e in entries if e["action"] == "move"}
    current = {tuple(s) for s in inv["current_week_slots"]}
    out = []
    for e in entries:
        slot = (e["source"], e["stored_week"])
        if slot not in filled:
            why = "current week: the next scheduled run fills it" if slot in current else "EMPTY: no stored capture for it"
            out.append((slot[0], slot[1], why))
    return out


def _where(e: dict, week_col_value: int) -> str:
    return (f"source = '{e['source']}' and season = {int(e.get('season', 2026))} "
            f"and source_week = {int(week_col_value)} and capture_phase = 'midweek' "
            f"and batch_id = '{uuid.UUID(e['batch_id'])}'")


def entry_sql(e: dict, season: int) -> str:
    e = {**e, "season": season}
    n = sum(e["rows"].values())
    bid = str(uuid.UUID(e["batch_id"]))
    new_week = "null" if e["action"] == "drop" else str(int(e["correct_week"]))
    tag = f"{e['source']} {bid} week {e['stored_week']} -> {e['correct_week']} ({e['action']})"
    lines = [
        f"  -- {tag}",
        f"  insert into {BACKUP} ({COLS}, jeg2045_action, jeg2045_new_week)",
        f"    select {COLS}, '{e['action']}', {new_week} from {TABLE}",
        f"    where {_where(e, e['stored_week'])}",
        "    on conflict (id) do nothing;",
        f"  select count(*) into backed from {BACKUP} where batch_id = '{bid}';",
        f"  if backed <> {n} then raise exception 'JEG-2045 {tag}: % rows backed up, expected {n}', backed; end if;",
    ]
    slot = (f"source = '{e['source']}' and season = {season} and source_week = {int(e['correct_week'])} "
            "and capture_phase = 'midweek'")
    if e["action"] == "drop":
        occ = str(uuid.UUID(e["occupant"]["batch_id"]))
        for h in pc.REQUIRED_HORIZONS[e["source"]]:
            floor = pc.MIN_ROWS[(e["source"], h)]
            lines += [
                f"  select count(*) into held from {TABLE} where {slot} and horizon = '{h}' and batch_id = '{occ}';",
                f"  if held < {floor} then raise exception 'JEG-2045 {tag}: occupant {occ} holds % {h} rows "
                f"in its slot, floor {floor}', held; end if;",
            ]
        lines += [
            f"  delete from {TABLE} where {_where(e, e['stored_week'])};",
            "  get diagnostics changed = row_count;",
            f"  select count(*) into held from {TABLE} where batch_id = '{bid}';",
            f"  if changed not in (0, {n}) or held <> 0 then",
            f"    raise exception 'JEG-2045 {tag}: deleted %, % left', changed, held; end if;",
        ]
    else:
        lines += [
            f"  select count(*) into held from {TABLE} where {slot} and batch_id <> '{bid}';",
            f"  if held > 0 then raise exception 'JEG-2045 {tag}: target slot holds % other rows; refusing to overwrite', held; end if;",
            f"  update {TABLE} set source_week = {int(e['correct_week'])} where {_where(e, e['stored_week'])};",
            "  get diagnostics changed = row_count;",
            f"  select count(*) into held from {TABLE} where {_where(e, e['correct_week'])};",
            f"  if changed not in (0, {n}) or held <> {n} then",
            f"    raise exception 'JEG-2045 {tag}: moved %, % now in week {e['correct_week']}', changed, held; end if;",
        ]
    return "\n".join(lines)


def write_sql(inv: dict, stage: str) -> str:
    problems = validate(inv)
    if problems:
        raise SystemExit("inventory invalid:\n" + "\n".join(problems))
    season = int(inv["season"])
    body = "\n".join(entry_sql(e, season) for e in ordered(selected(inv, stage)))
    return "\n".join([
        f"-- JEG-2045 stage {stage}: generated by tools/jeg2045_redate_captures.py from",
        "-- tools/jeg2045_capture_inventory.json. One DO block = one transaction; idempotent.",
        "do $jeg2045$",
        "declare backed int; held int; changed int;",
        "begin",
        f"  if to_regclass('{BACKUP}') is null then",
        "    raise exception 'JEG-2045: backup table missing; apply the migration first'; end if;",
        f"  alter table {TABLE} disable trigger {TRIGGER};",
        body,
        f"  alter table {TABLE} enable trigger {TRIGGER};",
        "end",
        "$jeg2045$;",
    ])


def verify_sql(inv: dict) -> str:
    """Read-only: who holds each midweek slot the inventory touches, and the backup."""
    slots = sorted({(e["source"], w) for e in inv["entries"] for w in (e["stored_week"], e["correct_week"])})
    vals = ", ".join(f"('{s}', {w})" for s, w in slots)
    return (
        "with s(source, wk) as (values " + vals + ")\n"
        "select s.source, s.wk, c.horizon, c.batch_id::text, count(c.id) n,\n"
        "  min(c.capture_at at time zone 'America/New_York') capture_ny\n"
        f"from s left join {TABLE} c on c.source = s.source and c.season = {int(inv['season'])}\n"
        "  and c.source_week = s.wk and c.capture_phase = 'midweek'\n"
        "group by 1, 2, 3, 4 order by 1, 2, 3;\n"
        f"-- backup: select jeg2045_action, batch_id::text, count(*) from {BACKUP} group by 1, 2 order by 2;"
    )


def plan_text(inv: dict, stage: str) -> str:
    out = [f"stage {stage}:"]
    for e in ordered(selected(inv, stage)):
        n = sum(e["rows"].values())
        at = parse_iso_timestamp(e["capture_at"])
        ny = at.astimezone(pc.NEW_YORK).strftime("%a %Y-%m-%d %H:%M")
        if e["action"] == "drop":
            how = f"DROP (week {e['correct_week']} already holds {e['occupant']['batch_id'][:8]}, earlier and correctly dated)"
        else:
            how = f"MOVE to week {e['correct_week']}"
        out.append(f"  {e['source']:8} {e['batch_id'][:8]} {at:%Y-%m-%d %H:%M}Z = {ny} NY  "
                   f"stored week {e['stored_week']:>2} -> {how}; {n} rows backed up")
    for source, wk, why in freed_slots(inv, stage):
        out.append(f"  freed: {source} week {wk} midweek -> {why}")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--inventory", type=Path, default=INVENTORY)
    ap.add_argument("--stage", default="1", choices=("1", "2", "all"))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--plan", action="store_true")
    g.add_argument("--sql", action="store_true")
    g.add_argument("--verify-sql", action="store_true")
    a = ap.parse_args(argv)
    inv = load(a.inventory)
    if a.check:
        problems = validate(inv)
        print("\n".join(problems) or f"inventory ok: {len(inv['entries'])} entries")
        return 1 if problems else 0
    if a.plan:
        print(plan_text(inv, a.stage))
    elif a.sql:
        print(write_sql(inv, a.stage))
    else:
        print(verify_sql(inv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
