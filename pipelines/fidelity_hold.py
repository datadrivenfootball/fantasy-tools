#!/usr/bin/env python3
"""A fidelity pulse red holds that source (JEG-520).

Jeremy, 2026-10-09: a red in the fidelity pulse should hold that source,
"though with some tolerance". The tolerance lives in the pulse
(pipelines/fidelity_pulse.py RULES["tolerance"], docs/fidelity-tolerances.md):
only a red that survives it reaches `holds` in dist/modules/fidelity-pulse.json.

    python3 pipelines/fidelity_hold.py apply [--pulse P] [--week N]

Runs in the rebuild chain after the JEG-479 value-check hold, before
`make validate`. For every source the latest published pulse holds, the
source and every series derived from it (value_check.SOURCE_DERIVED) are
marked `validationHold: {reason: "fidelity: <stage>", ...}`, the same field
the page reads for JEG-479 holds: labelled, and kept out of DDF Value.

Gray out (Jeremy, 2026-10-12, JEG-569 part 2): a held source is grayed
out with no values shown, but its combos are KEPT in the fixture so the
engine can include the source in the pipeline (weights, pie, universe).
Removing a source from the pipeline would renormalize every other
source's values. The page hides a held source's curves via the
validationHold flag.

A held build must pass `make validate` (JEG-569): checks that need an
unheld baseline read tests/_holds.without_held_sources, and
tests/test_seeded_hold_build.py seeds holds and runs those checks.

A hold lasts while the pulse reports it: a section whose fidelity hold the
latest pulse no longer lists is released (its validationHold removed).
JEG-479 holds (no "fidelity: " reason) are never touched here, and
value_check.release_holds leaves fidelity holds alone.

The strictest hold on a section stands, whoever set it (JEG-2182). This step
runs last, after the chain ("chain hold: ") and the value check have decided
their own holds for this run, so it only has to leave a hold of theirs in
place unless the pulse's is stricter. They write red holds only, so nothing of
theirs is ever covered by a fidelity hold, and a later release loses nothing.

The pulse measures the live page, this step holds the build that replaces it.
When the only red is stored_vs_chart and the projection section was rebuilt
since, the same check runs on the rebuilt section and decides (JEG-2152,
judge_section). Every other red, and any doubt, holds by snapshot date.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import date, datetime, timezone
import sys as _sys  # noqa: E402
from pathlib import Path as _Path  # noqa: E402
# `lib` lives in pipelines/; make it importable whatever the CWD, checkout path or
# import order (tests import this module as pipelines.X without pipelines/ on sys.path).
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from lib.timestamps import parse_iso_timestamp  # noqa: E402
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pipelines"))

import value_check as vc  # noqa: E402
import value_reference as ref  # noqa: E402

PULSE = REPO / "dist" / "modules" / "fidelity-pulse.json"
HOLD_PREFIX = "fidelity: "
STALE_PULSE_HOURS = 24
# JEG-1194: the pulse stamps this scope on a red that judges only a stored
# save newer than the live chart (fidelity_pulse.red_scope).
SCOPE_STORED_NEWER = "stored_newer_than_site"


def is_fidelity_hold(hold) -> bool:
    return isinstance(hold, dict) and str(hold.get("reason") or "").startswith(HOLD_PREFIX)


def is_red(hold) -> bool:
    """Red takes the source out of DDF Value; only an explicit amber is a label."""
    return not isinstance(hold, dict) or (hold.get("hold_level") or "red") != "amber"


def outranks(standing, hold: dict) -> bool:
    """True when another owner's hold on a section stays against this fidelity hold (JEG-2182).
    An equal one stays too: its owner may not run next time, the pulse's is asked for again."""
    return bool(standing) and not is_fidelity_hold(standing) and (is_red(standing) or not is_red(hold))


def low_star(hold: dict) -> dict:
    """{"low_star": {name, band_source}} on an amber that labels one low star (JEG-2381), else {}. The pages word their
    label from it: the other ambers are about a source that is behind."""
    star = hold.get("low_star")
    return {"low_star": star} if star and not is_red(hold) else {}


def pulse_holds(pulse: dict | None) -> dict:
    """{root: hold} for the sources the pulse holds (roots the chain knows only)."""
    return {root: h for root, h in ((pulse or {}).get("holds") or {}).items()
            if root in vc.SOURCE_DERIVED and isinstance(h, dict) and h.get("stage")}


def _held_sections(root: str) -> list[str]:
    """The fixture sections to strip when holding a source: its own sections
    plus any derivative sections (e.g. *_adjusted for published charts)."""
    base = list(vc.SOURCE_DERIVED[root]["sections"])
    # _adjusted sections are derivatives of published charts that live in the
    # fixture but aren't tracked in SOURCE_DERIVED (retired by JEG-508).
    for sec in list(base):
        adj = f"{sec}_adjusted"
        if adj not in base:
            base.append(adj)
    return base


def section_identity(section: dict) -> str | None:
    """The build identity of a fixture section, for hold matching (JEG-799 B2).

    The pulse stamps a hold with measured_site = this value read off the live
    page; apply_fidelity_holds compares it with the candidate's. Both sides
    use this one function so they cannot drift.

    Charts: source_provenance.snapshot_fetched_at (the save the section was
    built from). Projections (JEG-807, 2026-10-22): the snapshot date, espn's
    `espn_snapshot` or cbsros/razzball's `vintage`. Before this the projection
    sections had no identity on either side (`fetched_at` is the ESPN build
    time, absent on cbsros/razzball), so a razzball hold measured on the
    10-19 chart was applied to the 10-21 candidate. `fetched_at` is the last
    resort for a chart without provenance."""
    if not isinstance(section, dict):
        return None
    prov = section.get("source_provenance") or {}
    for value in (prov.get("snapshot_fetched_at"), section.get("espn_snapshot"),
                  section.get("vintage"), section.get("fetched_at")):
        if value:
            return str(value)
    return None


_candidate_identity = section_identity


def section_built_at(section: dict) -> str | None:
    """When a projection section was built (JEG-2152). The pulse stamps a red
    hold with measured_built_at = this value read off the live page. Published
    charts carry none, so their holds always apply by date. The page's own
    built_at cannot stand in: a chain stamps it before it builds the
    sections (12:08:41 against 12:09:00 on 2026-12-24)."""
    return ((section or {}).get("lineage") or {}).get("raw_built_at")


def rebuilt_since(hold: dict, section: dict) -> bool:
    """True only when a red says nothing certain about this section: the chart
    comparison is its sole reason and the section was built later than the one
    it measured. The other reasons judge the save, which a rebuild repeats. A
    missing or unreadable stamp, or a kept or restored section (same or older
    stamp), is False, so the hold applies."""
    if hold.get("hold_level", "red") != "red" or hold.get("stages") != ["stored_vs_chart"]:
        return False
    try:
        return (parse_iso_timestamp(section_built_at(section))
                > parse_iso_timestamp(hold.get("measured_built_at")))
    except (TypeError, ValueError):
        return False


def judge_section(source: str, fixture: dict, store=None, ident=None) -> tuple[bool, str]:
    """(clean, why): the pulse's own stored_vs_chart check on the fixture being
    built (JEG-2152). Reads Supabase only. Stricter than the pulse: clean means
    values were compared and none differs, no player is missing or extra. An
    amber the pulse grants a live page for re-saved or superseded rows is not
    clean here, and neither is a check that could not run."""
    try:
        import fidelity_pulse as fp  # noqa: PLC0415
        store = store or fp.SupabaseStore()
        ident = ident or fp.Identity.load(store.players())
        mod = fp.projection_module(source)
        latest = store.latest_snapshot(mod)
        day_rows = store.snapshot_rows(mod, latest) if latest else []
        # JEG-2174: the section also prices the players Razzball dropped in the last 3 days. Without them here each
        # would count as extra, and a good rebuild would stay held.
        rows, carried = fp.dedupe_snapshot(day_rows, mod), fp.carried_on(store, mod, latest, day_rows)
        final = fp.final_week.FinalWeek()
        if final.final:  # JEG-2109: the build is made from the kept copy, not from a save made since
            (rows, latest), carried = fp.site_copy(mod, rows, final, ident), []
        result, _ = fp.stage_projection_chart(source, mod, fixture, None, store, ident, fp.utcnow(), latest,
                                              rows, latest_carried=carried)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - a check that cannot run releases nothing
        return False, f"the check did not run: {type(e).__name__}: {str(e)[:200]}"
    counts = result.get("counts") or {}
    if not counts.get("compared"):
        return False, f"nothing was compared: {result['summary'][:200]}"
    faults = {k: counts.get(k) for k in ("mismatched", "missing_on_chart", "extra_on_chart", "unresolved_names")}
    clean = result["status"] in ("green", "amber") and all(v == 0 for v in faults.values())
    return clean, (f"{result['status']}, {counts.get('matched')}/{counts['compared']} values equal the stored snapshot, "
                   + ", ".join(f"{k} {v}" for k, v in faults.items()))


def later_save(candidate_id: str, judged: str) -> bool:
    """True only when a section identity is clearly from a save after the one
    a hold judged: both timestamps (a chart's pulled_at) or both dates (a
    projection snapshot) and strictly later. Anything unclear is False, so
    the hold applies."""
    both_times = "T" in candidate_id and "T" in judged
    if both_times:
        try:
            return parse_iso_timestamp(candidate_id) > parse_iso_timestamp(judged)
        except (TypeError, ValueError):
            return False
    if "T" in candidate_id or "T" in judged:
        return False
    try:
        return date.fromisoformat(candidate_id) > date.fromisoformat(judged)
    except ValueError:
        return False


def apply_fidelity_holds(fixture: dict, holds: dict, week: int | None, judge=None) -> tuple[dict, dict]:
    """Return (fixture with holds applied, {root: {sections}}).

    JEG-569 part 2 (Jeremy, 2026-10-12): a held source is grayed out on the
    page.  Its combos are KEPT so the engine can still include the source in
    the pipeline (weights, pie, universe) -- otherwise removing a source
    renormalizes every other source's values.  The page hides a held source's
    curves and values; the validationHold flag is the signal.

    JEG-799 (B2): a hold applies only to the build the pulse measured.  If the
    hold's measured_site differs from the candidate section's
    source_provenance.snapshot_fetched_at, the candidate has newer data and the
    hold is skipped.

    JEG-1194: a hold scoped SCOPE_STORED_NEWER is about a stored save newer
    than the live chart, so the match is reversed: it holds a candidate built
    from that save (or any save not clearly later than its judged_save) and
    skips the live chart's own section and a build from a later save, such
    as a fixed re-ingest.

    JEG-2152: judge(root, fixture) -> (clean, why) checks a section of the same
    save that was rebuilt since the measurement (rebuilt_since); clean skips
    the hold. Without a judge the hold applies.

    JEG-2182: a hold of another owner that is at least as strict stays. The
    report lists it under "standing" ({section: hold}), not in "sections"."""
    out = copy.deepcopy(fixture)
    sources = out.setdefault("sources", {})
    report = {}
    for root, hold in holds.items():
        sections = _held_sections(root)
        hold_level = hold.get("hold_level", "red")
        measured = hold.get("measured_site")
        applied_sections = []
        skipped_sections = []
        standing = {}
        for sec in sections:
            target = sources.get(sec)
            if isinstance(target, dict):
                # JEG-799: skip this hold when the candidate section has a
                # different identity than the build the pulse measured.
                if measured is not None:
                    candidate_id = _candidate_identity(target)
                    # JEG-1194: a red about a stored save newer than the live
                    # chart is the reverse case: it holds a build made from
                    # the save it judged and leaves the live chart (same
                    # identity) and a build from a later save unheld.
                    other_build = candidate_id is not None and candidate_id != measured
                    if hold.get("scope") == SCOPE_STORED_NEWER:
                        judged = hold.get("judged_save")
                        skip = candidate_id == measured or bool(
                            judged and other_build and later_save(candidate_id, str(judged)))
                    else:
                        skip = other_build
                        if candidate_id == measured and sec == root and judge and rebuilt_since(hold, target):
                            skip = judge(root, fixture)[0]
                    if skip:
                        # JEG-807 (2026-10-22): the skip must not leave an
                        # older fidelity hold on the candidate. The 04:08Z
                        # chain skipped fantasycalc's and espn's holds this
                        # way and shipped their week-6 red holds on Week 7
                        # sections. A hold this pulse measured on another
                        # build says nothing about this one.
                        if is_fidelity_hold(target.get("validationHold")):
                            del target["validationHold"]
                        skipped_sections.append(sec)
                        continue
                if outranks(target.get("validationHold"), hold):
                    standing[sec] = target["validationHold"]
                    continue
                # Keep combos intact so the engine can compute with them.
                target.pop("validationHold", None)
                target["validationHold"] = {
                    "reason": hold.get("reason") or HOLD_PREFIX + hold["stage"], "week": week, "root": root,
                    "stage": hold["stage"], "identity": hold.get("identity"),
                    "since": hold.get("since"),
                    "hold_level": hold_level, **low_star(hold)}
                applied_sections.append(sec)
        if measured is not None and not applied_sections and not standing:
            # Nothing on this build carries the hold: it is not held.
            continue
        report[root] = {"sections": applied_sections if measured is not None or standing else sections,
                        "skipped": skipped_sections,
                        "standing": standing,
                        "hold_level": hold_level,
                        "reason": hold.get("reason"), "summary": hold.get("summary"), **low_star(hold)}
    return out, report


def release_fidelity_holds(fixture: dict, holds: dict) -> list[str]:
    """Remove (in place) fidelity holds whose root the pulse no longer holds."""
    released = []
    for sec, section in (fixture.get("sources") or {}).items():
        if not isinstance(section, dict) or not is_fidelity_hold(section.get("validationHold")):
            continue
        root = section["validationHold"].get("root") or vc.ROOT_OF.get(sec)
        if root not in holds:
            del section["validationHold"]
            released.append(sec)
    return sorted(released)


def update_chain_status(status: dict, report: dict, week: int | None) -> dict:
    status = copy.deepcopy(status or {})
    held = set(status.get("held") or [])
    detail = dict(status.get("held_detail") or {})
    for root, r in report.items():
        held.add(root)
        if r["standing"]:
            # JEG-2182: another owner's hold is the one in force, so its reason stays. The chain's severity is the age
            # of the kept section (per-source-promotion-001), so an amber pulse leaves it and a red one raises it.
            hold = next(iter(r["standing"].values()))
            hold = hold if isinstance(hold, dict) else {"reason": str(hold)}
            detail[root] = dict(detail.get(root) or {
                "reason": hold.get("reason"), "held_series": vc.derived_series(root), "sections": sorted(r["standing"]),
                "hold_severity": "red" if is_red(hold) else "amber", "week": hold.get("week")})
            if r["hold_level"] != "amber":
                detail[root]["hold_severity"] = "red"
            continue
        # JEG-807 (2026-10-22): the severity is the pulse's hold_level. This
        # used to say "amber" for every fidelity hold while the fixture carried
        # hold_level "red" (hidden from DDF Value), so the status page said
        # "labelled only" about sources the engine had dropped.
        detail[root] = {"reason": r["reason"], "held_series": vc.derived_series(root), "sections": r["sections"],
                        "detail": r["summary"], "hold_severity": r.get("hold_level") or "red", "week": week,
                        **low_star(r)}
        # JEG-2381: the label says the source still counts, which a divergence review can make untrue.
        if low_star(r) and root in ref.load_divergence_exclusions(week=week):
            detail[root]["excluded"] = True
    status["held"] = sorted(held)
    status["held_detail"] = detail
    status["fidelity_holds"] = {root: r["reason"] for root, r in report.items() if not r["standing"]}
    severities = [d.get("hold_severity") for d in detail.values() if d.get("hold_severity")]
    status["hold_severity"] = ("red" if "red" in severities else "amber") if severities else "none"
    for key in ("status", "outcome"):
        if held and status.get(key) == "green":
            status[key] = "published_with_holds"
    return status


def pulse_age_hours(pulse: dict, now: datetime) -> float | None:
    try:
        checked = parse_iso_timestamp(str(pulse.get("checked_at")))
    except ValueError:
        return None
    return (now - checked).total_seconds() / 3600


def cmd_apply(args) -> int:
    try:
        pulse = json.loads(Path(args.pulse).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"::warning title=fidelity hold::no pulse read ({type(e).__name__}); nothing held or released")
        return 0
    age = pulse_age_hours(pulse, datetime.now(timezone.utc))
    if age is None or age > STALE_PULSE_HOURS:
        print(f"::warning title=fidelity hold::the pulse is {age if age is None else round(age)} h old; "
              "its holds still apply until a newer pulse")
    holds = pulse_holds(pulse)
    fixture_path = REPO / vc.FIXTURE_REL
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    released = release_fidelity_holds(fixture, holds)
    for sec in released:
        print(f"fidelity hold: released {sec} (the pulse no longer holds it)")
    from nfl_week import current_nfl_week, today_ny  # noqa: PLC0415
    week = args.week or current_nfl_week(today_ny())
    rechecked = []

    def judge(root: str, built: dict) -> tuple[bool, str]:
        clean, why = judge_section(root, built)
        rechecked.append(root)
        print(f"fidelity hold: {root} was rebuilt at {section_built_at(built['sources'][root])}, after the chart the "
              f"pulse measured ({holds[root]['measured_built_at']}); checked again, "
              f"{'the hold is not applied' if clean else 'still held'}: {why}")
        return clean, why

    held, report = apply_fidelity_holds(fixture, holds, week, judge)
    if released or report or rechecked:
        fixture_path.write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8")
    if report:
        try:
            status = json.loads(vc.STATUS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            status = {}
        vc.STATUS.parent.mkdir(parents=True, exist_ok=True)
        vc.STATUS.write_text(json.dumps(update_chain_status(status, report, week), indent=2) + "\n", encoding="utf-8")
    for root, r in report.items():
        for sec, hold in r["standing"].items():
            print(f"fidelity hold: {sec} keeps its hold ({hold.get('reason') if isinstance(hold, dict) else hold}); "
                  f"the pulse's {r['hold_level']} {r['reason']} is not stricter")
        if not r["sections"]:
            continue
        # An amber hold is a label: the values stay (Jeremy, 2026-10-19; JEG-2149).
        effect = ("labelled, values kept (amber)" if r["hold_level"] == "amber"
                  else "held, values stripped (no computation on old data)")
        print(f"::warning title=Fidelity hold ({root})::{r['reason']}: {', '.join(r['sections'])} {effect}; "
              f"{(r['summary'] or '')[:200]}")
    if not report:
        print("fidelity hold: the pulse holds no source")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--pulse", default=str(PULSE))
    a.add_argument("--week", type=int, default=None)
    a.set_defaults(func=cmd_apply)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
