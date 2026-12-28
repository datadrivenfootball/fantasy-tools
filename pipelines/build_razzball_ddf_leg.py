#!/usr/bin/env python3
"""Build the DDF two-tier value-above-waivers leg from Razzball rest-of-season projections.

Razzball-ROS analog of pipelines/build_cbsros_ddf_leg.py. The two-tier
MATH is not duplicated here -- every pricing function is imported from
build_ddf_two_tier_leg (softplus, slice_exposures, solve_tier_prices,
build_position_tiers, calibrate_position, price_for_projection,
bench_mix_for_teams). Only the INPUT layer differs:

  - CBS reads data/raw/sources/cbsros/<date>/snapshot.json (ROS totals +
    per-player gp; per-game = ROS / the games the team has left,
    lib/cbsros_games.py, JEG-2192). Razzball reads
    data/raw/sources/razzball/<date>/snapshot.json, which already carries
    published per-game PPG columns (rz_std_ppg / rz_half_ppr_ppg /
    rz_ppr_ppg) -- the leg uses the published PPG directly (the doubling
    quirk: Razzball's Games column and counting totals are 2x; the PPG
    columns are the canonical per-game values).
  - Pies are measured from the current Razzball data (tier surplus), never
    from a stale file.

Razzball-purity: every number labeled Razzball comes from Razzball's ROS
projections only. Identity is numeric player_key via the fixture's
player_keys map (same verified aliases as every resolver, data/inputs/player_aliases.json). Unresolvable
identities go to review_rows, never guessed.

Output: data/ddf-two-tier/<bake_id>/ddf_leg_razzball.json
  bake_id = ddf-<YYYYMMDD>-razzball-<scoring>-<teams>t-0p15
The filename is deliberately NOT ddf_leg.json: several ESPN-path tools glob
*/ddf_leg.json. A Razzball leg named ddf_leg.json would poison those globs.

Fail-closed: infeasible calibration at the requested bench share falls back
to the max feasible share per position (same as the ESPN/CBS legs and the
UI's bounded slider); a non-positive pie, a position with no surplus, or no
positive raw value publishes NO leg.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import projection_identity  # noqa: E402
from build_ddf_two_tier_leg import (  # noqa: E402 -- the shared math, not duplicated
    FixtureIdentity,
    write_leg_json,
    drop_duplicate_keys,
    identity_review_row,
    DEFAULT_BENCH_SHARE,
    POSITIONS,
    REF_FLEX_COUNT,
    REF_FLEX_ELIGIBLE,
    REF_SLOTS,
    bench_mix_for_teams,
    build_position_tiers,
    calibrate_feasible,
    calibrate_position,
    price_for_projection,
)

SCHEMA = "trade-value-ddf-leg-v1"
SOURCE_TAG = "razzball"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "ddf-two-tier"

SCORING_PG = {
    "standard": "rz_std_ppg",
    "half_ppr": "rz_half_ppr_ppg",
    "ppr": "rz_ppr_ppg",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def baked_references(players_path: Path) -> dict[int, dict]:
    """players.json rows by player_key: the ESPN and CBS ROS rates the bake held against.

    players.json is baked from this snapshot (razzball_bake_mismatch gates the
    chain). No players.json: no references, nothing held.
    """
    if not players_path.is_file():
        return {}
    return {p["player_key"]: p for p in
            json.loads(players_path.read_text(encoding="utf-8")).get("players", [])
            if isinstance(p.get("player_key"), int)}


def hold_reason(row: dict, ref: dict | None) -> str | None:
    """Why the bake holds this Razzball row (JEG-555), or None.

    The bake's own rule (bake_players.razzball_outlier_reason) on the row's
    three per-game rates against the ESPN (through Week 18, JEG-2109) and CBS
    ROS rates baked on the player's row, so the main table (this leg -> the chain's Razzball section)
    and the chart (players.json rz_ppg) drop the same players (JEG-611).
    """
    if ref is None:
        return None
    z = {s: row.get(col) for s, col in SCORING_PG.items()}
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in z.values()):
        return None
    import bake_players  # lazy: only the rule is needed
    return bake_players.razzball_outlier_reason(z, bake_players.hold_espn_ppg(ref), ref.get("cbsros_ppg"))


def load_razzball_lists(snapshot_path: Path, scoring: str, fixture_path: Path,
                        players_path: Path | None = None):
    """Return (resolved, review_rows, aliases_used, meta).

    resolved: {pos: [{player_key, player_norm, player, pos, team, x: per-game}]}.
    Identity join is fixture player_keys on the snapshot's normalized name,
    with the shared verified aliases (lib/player_aliases) and suffix/nickname normalization
    (build_ddf_two_tier_leg.FixtureIdentity). Unresolvable or ambiguous ->
    review, never guessed.
    x is the snapshot's published PPG column (doubling-quirk safe).
    """
    if scoring not in SCORING_PG:
        raise SystemExit(f"Unknown scoring '{scoring}'")
    snap = json.loads(snapshot_path.read_text(encoding="utf-8"))
    vintage = snap.get("vintage_date")
    if not vintage:
        raise SystemExit("Fail closed: Razzball snapshot has no vintage_date.")
    pg_key = SCORING_PG[scoring]
    ident = FixtureIdentity.from_fixture(fixture_path)
    # JEG-611: the bake's missed-games hold (JEG-555) applies here too, so the
    # main table does not carry the discounted rates the chart no longer uses.
    refs = baked_references(
        players_path if players_path is not None else fixture_path.parent / "players.json")

    resolved: dict[str, list[dict[str, Any]]] = {pos: [] for pos in POSITIONS}
    review: list[dict[str, Any]] = []
    aliases_used: list[dict[str, Any]] = []
    for row in snap.get("rows", []):
        name = str(row.get("player_name") or "").strip()
        norm = str(row.get("player_norm") or "").strip()
        pos = str(row.get("pos") or "").strip()
        if not name or not norm:
            review.append({"reason": "missing_name", "row": {k: row.get(k) for k in ("pos", "team")}})
            continue
        if pos not in POSITIONS:
            review.append({"reason": "non_skill_position", "player": name, "pos": pos})
            continue
        x = row.get(pg_key)
        if not isinstance(x, (int, float)) or not math.isfinite(x):
            review.append({"reason": "missing_per_game", "player": name, "pos": pos})
            continue
        key, how, alias = ident.resolve(norm, pos)
        if key is None:
            review.append(identity_review_row(how, name, norm, pos))
            continue
        held = hold_reason(row, refs.get(key))
        if held:
            # Held, not zeroed or filled; listed so the exclusion is visible.
            review.append({"reason": "rz_held", "player": name, "pos": pos,
                           "player_key": key, "detail": held})
            continue
        if alias:
            aliases_used.append({"razzball_norm": norm, "canonical_id": alias,
                                 "player_key": key})
        resolved[pos].append({
            "player_key": key,
            # The fixture slug for the resolved key, so sections and leg checks
            # join on the canonical id; the source's own spelling is kept.
            "player_norm": ident.slug_for(key),
            "source_norm": norm,
            "player": name,
            "pos": pos,
            "team": str(row.get("team") or "").strip() or None,
            "x": float(x),
            # JEG-2174: Razzball dropped him; this is his number from that date.
            **({"carried_from": row["carried_from"]} if row.get("carried_from") else {}),
        })
    drop_duplicate_keys(resolved, review, "player")
    meta = {"razzball_vintage_date": vintage,
            "snapshot_rows": len(snap.get("rows", [])),
            "snapshot_review_rows": len(snap.get("review_rows", []))}
    return resolved, review, aliases_used, meta


def build_leg(snapshot_path: Path, fixture_path: Path,
              scoring: str, teams: int, bench_share: float) -> dict[str, Any]:
    resolved, review_rows, aliases_used, snap_meta = load_razzball_lists(
        snapshot_path, scoring, fixture_path)

    # JEG-67 (reverts JEG-52 pool cap): the cap was a value no-op. Discrimination
    # test (2026-10-02) on real snapshots proved capping the pool at 3x starters
    # changed zero of 252 shared values and left calibration byte-identical in
    # all 4 positions, while dropping 217 players from leg outputs (469 -> 252).
    # The surplus sums only players above the waiver line, and the waiver line
    # is set by the fixed roster shape -- deep tails below it never inflated
    # anything. Every resolved player is priced (tails below the line price to
    # exactly 0.0).

    pool_lists = {pos: [{"id": d["player_key"], "x": d["x"]} for d in resolved[pos]]
                  for pos in POSITIONS}
    pool = build_position_tiers(pool_lists, teams, dict(REF_SLOTS), REF_FLEX_COUNT,
                                list(REF_FLEX_ELIGIBLE), bench_mix_for_teams(teams))
    calibration: dict[str, Any] = {}
    calibration_notes = []
    for pos in POSITIONS:
        tier = pool["tiers"][pos]
        # Pies are measured from the current Razzball data (tier surplus),
        # never a stale file.
        pie = tier["surplus"] if tier else 0
        # One rule for every leg (and the browser): calibrate_feasible in
        # build_ddf_two_tier_leg.py, incl. GAP-STEPUP-EDGE-PB0's step inside
        # the window when the request sits below it.
        feasible_share, calibration[pos], note = calibrate_feasible(tier, pie, bench_share)
        if note:
            calibration_notes.append(f"{pos}: {note}")

    raw: dict[int, float] = {}
    for pos in POSITIONS:
        cal = calibration[pos]
        for d in resolved[pos]:
            raw[d["player_key"]] = price_for_projection(d["x"], cal)
    mx = max(raw.values()) if raw else 0.0
    if not (mx > 0):
        raise SystemExit("Fail closed: Razzball leg has no positive raw value; nothing to normalize.")
    scale = 70.0 / mx

    # 85/15 pie identity, verified pre-rounding (the locked guarantee).
    for pos in POSITIONS:
        cal = calibration[pos]
        pie = cal.get("pie_used")
        share_used = cal.get("bench_share_used", bench_share)
        if abs(cal["bench_raw"] - share_used * pie) > 1e-9 * pie or \
           abs(cal["starter_raw"] - (1 - share_used) * pie) > 1e-9 * pie:
            raise SystemExit(f"Fail closed: {pos} pie identity broken pre-rounding.")

    values = []
    for pos in POSITIONS:
        for d in resolved[pos]:
            key = d["player_key"]
            tier = ("starter" if key in pool["starters"]
                    else ("bench" if key in pool["bench"] else "waiver"))
            values.append({
                "player_key": key,
                "player_norm": d["player_norm"],
                "player": d["player"],
                "pos": pos,
                "team": d["team"],
                "ppg": d["x"],
                "tier": tier,
                "raw_value": raw[key],
                "value": raw[key] * scale,
                **({"carried_from": d["carried_from"]} if d.get("carried_from") else {}),
            })
    values.sort(key=lambda v: (-v["value"], v["player_key"]))

    bake_id = (f"ddf-{snap_meta['razzball_vintage_date'].replace('-', '')}-{SOURCE_TAG}-"
               f"{scoring}-{teams}t-{str(bench_share).replace('.', 'p')}")
    return {
        "schema": SCHEMA,
        "bake_id": bake_id,
        "generated_at": utc_now(),
        "inputs": {
            "razzball_snapshot": str(snapshot_path),
            "razzball_snapshot_sha256": sha256_file(snapshot_path),
            # GAP-BAKE-ON-CHANGE: the id players.json records for the same
            # input (pipelines/projection_identity.py); the section carries it.
            "razzball_snapshot_id": projection_identity.file_id(snapshot_path),
            "razzball_snapshot_date": snap_meta["razzball_vintage_date"],
            "razzball_snapshot_rows": snap_meta["snapshot_rows"],
            "per_game_note": ("per-game = Razzball's published PPG columns "
                              "(rz_std_ppg / rz_half_ppr_ppg / rz_ppr_ppg). "
                              "Doubling-quirk safe: the Games column and counting "
                              "totals are 2x; the PPG columns are canonical. "
                              "Arithmetic on Razzball components only; no expert blending."),
            "pies_note": ("Positional pies measured from the current Razzball data "
                          "(tier surplus). No pies file: a static file goes stale "
                          "when the player pool changes."),
            "scoring": scoring,
            "teams": teams,
            "bench_share": bench_share,
            "source_tag": SOURCE_TAG,
        },
        "reference_shape": {
            "slots": REF_SLOTS, "flex_count": REF_FLEX_COUNT,
            "flex_eligible": REF_FLEX_ELIGIBLE,
            "bench_mix": bench_mix_for_teams(teams),
        },
        "calibration": {
            pos: {
                "rw": c["rw"], "rs": c["rs"], "tau": c["tau"], "pie": c.get("pie_used"),
                "pb": c["pb"], "ps": c["ps"],
                "bench_share_used": c.get("bench_share_used", bench_share),
                "n_starters": sum(1 for d in resolved[pos] if d["player_key"] in pool["starters"]),
                "n_bench": sum(1 for d in resolved[pos] if d["player_key"] in pool["bench"]),
                "n_pool": len(resolved[pos]),
                "bench_raw": c["bench_raw"], "starter_raw": c["starter_raw"],
            } for pos, c in calibration.items()
        },
        "scale_70_over_max": scale,
        "max_raw_value": mx,
        "identity": {
            "aliases_used": aliases_used,
            "alias_note": ("Shared verified alias map with the ESPN DDF leg "
                           "(data/inputs/player_aliases.json); suffix, punctuation "
                           "and nickname spellings match through "
                           "norm_player_name (FixtureIdentity). Unresolvable "
                           "identities are excluded, never guessed."),
        },
        "values": values,
        "review_rows": review_rows,
        "summary": {
            "n_values": len(values),
            "n_review": len(review_rows),
            "n_starters": sum(1 for v in values if v["tier"] == "starter"),
            "n_bench": sum(1 for v in values if v["tier"] == "bench"),
            "n_waiver": sum(1 for v in values if v["tier"] == "waiver"),
            "calibration_notes": calibration_notes,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True,
                        help="data/raw/sources/razzball/<date>/snapshot.json")
    parser.add_argument("--fixture", type=Path,
                        default=ROOT / "data" / "fixtures" / "current" / "comparison-sources-data.json")
    parser.add_argument("--scoring", default="ppr", help="standard | half_ppr | ppr")
    parser.add_argument("--teams", type=int, default=12)
    parser.add_argument("--bench-share", type=float, default=DEFAULT_BENCH_SHARE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    for path in (args.snapshot, args.fixture):
        if not path.is_file():
            raise SystemExit(f"Input not found: {path}")

    leg = build_leg(args.snapshot, args.fixture, args.scoring, args.teams, args.bench_share)
    out_dir = args.output_dir / leg["bake_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "ddf_leg_razzball.json"
    leg = write_leg_json(out_path, leg)
    summary = leg["summary"]
    print(f"Built Razzball DDF leg {leg['bake_id']}: {summary['n_values']} values "
          f"({summary['n_starters']} starters / {summary['n_bench']} bench / "
          f"{summary['n_waiver']} waiver), {summary['n_review']} review -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
