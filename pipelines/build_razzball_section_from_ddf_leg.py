#!/usr/bin/env python3
"""Build the Razzball (rest-of-season projections) section of the fixture.

Razzball analog of pipelines/build_cbsros_section_from_ddf_leg.py. Takes the
freshest Razzball DDF leg (data/ddf-two-tier/*-razzball-*/ddf_leg_razzball.json)
and writes it into fixture sources.razzball as {scoring}_{teams} combos:

    standard_8/10/12/14, half_8/10/12/14, full_8/10/12/14

Each combo carries: values (norm-name -> rounded indexed value),
native (norm-name -> per-game projection), n, index_total.

Razzball-purity (mirrors the CBS-ROS rule): everywhere the pipeline labels
data as Razzball, the numbers come from Razzball's rest-of-season
projections only, never blended from experts. Players without Razzball
projections are excluded, not ECR-filled.

No `_adjusted` variant is built for Razzball: this section already applies
our DDF methodology to Razzball's own projections. A second adjustment
would duplicate that transform (JEG-58; see docs/methodology.md).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEG_DIR = ROOT / "data" / "ddf-two-tier"
LEG_FILENAME = "ddf_leg_razzball.json"
LEG_BAKE_MARK = "-razzball-"
SOURCE_KEY = "razzball"
SOURCE_URL = "https://football.razzball.com/projections-qb-restofseason/"
COMBO_KEYS = [f"{s}_{t}" for s in ("full", "half", "standard") for t in (8, 10, 12, 14)]
SCORING_LEG = {"full": "ppr", "half": "half_ppr", "standard": "standard"}
# Bench share from shared config (config/roster.json) — never hardcode.
def _load_bench_share():
    import json
    cfg = Path(__file__).resolve().parent.parent / "config" / "roster.json"
    try:
        return json.load(open(cfg))["bench_share"]
    except (OSError, json.JSONDecodeError, KeyError):
        return 0.15
DEFAULT_BENCH_SHARE = _load_bench_share()

# JEG-132 R5a: derived sections must record the raw DDF leg they were built
# from so the sibling R5b checker can detect a derived section lagging its
# input. See pipelines/lib/lineage_block.py for the schema.
sys.path.insert(0, str(Path(__file__).resolve().parents[0]))
from lib.lineage_block import (  # noqa: E402
    collect_leg_triples,
    resolve_raw_vintage,
    build_lineage_block,
)


def load_fixture(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save_fixture(path: Path, fixture: dict) -> None:
    path.write_text(json.dumps(fixture, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def find_fresh_leg(scoring: str, teams: int) -> Path | None:
    """Freshest Razzball leg for this scoring/teams pair.

    Deliberately globs ddf_leg_razzball.json (never */ddf_leg.json): the ESPN
    leg filename is shared by several ESPN-path tools.
    """
    hits = []
    for leg_path in LEG_DIR.glob(f"*/{LEG_FILENAME}"):
        try:
            doc = json.loads(leg_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        bake_id = doc.get("bake_id", "")
        if LEG_BAKE_MARK not in bake_id:
            continue
        inputs = doc.get("inputs", {})
        if inputs.get("scoring") == scoring and inputs.get("teams") == teams:
            hits.append((inputs.get("razzball_snapshot_date", ""), doc.get("generated_at", ""), leg_path))
    if not hits:
        return None
    hits.sort(reverse=True)
    return hits[0][2]


def load_slug_to_pos(fixture: dict) -> dict[str, str]:
    """slug -> position via numeric player_key (never by name string)."""
    players_path = ROOT / "data" / "fixtures" / "current" / "players.json"
    players = json.loads(players_path.read_text(encoding="utf-8")).get("players", [])
    key_to_pos = {p["player_key"]: p["pos"] for p in players
                  if p.get("player_key") is not None and p.get("pos")}
    player_keys = fixture.get("player_keys") or {}
    return {slug: key_to_pos[key] for slug, key in player_keys.items()
            if key in key_to_pos}


def section_from_leg(fixture: dict, source_url: str, combo_keys: list[str]) -> dict:
    slug_to_pos = load_slug_to_pos(fixture)
    values_by_combo = {}
    vintage = None
    # JEG-132 R5a: gather raw leg triples + provenance across all combos.
    snapshot_ids = set()
    carried: dict[str, str] = {}
    leg_triples: list = []
    leg_built_at = None
    leg_content_vintage = None
    leg_legacy_vintage = None
    leg_fetched_at = None
    for combo in combo_keys:
        scoring_prefix, _, teams_s = combo.rpartition("_")
        scoring = SCORING_LEG[scoring_prefix]
        teams = int(teams_s)
        leg_path = find_fresh_leg(scoring, teams)
        if leg_path is None:
            raise SystemExit(f"Fail closed: no Razzball leg for scoring={scoring} teams={teams}; "
                             f"run pipelines/build_razzball_ddf_leg.py first.")
        rz_leg = json.loads(leg_path.read_text(encoding="utf-8"))
        values = {v["player_norm"]: round(v["value"], 1) for v in rz_leg["values"]}
        # Full-precision ppg: the browser's live two-tier repricing rebuilds
        # the pool from native at the active share; rounding here would shift
        # tier boundaries vs the baked leg and break the 0.15 pinned repro.
        native = {v["player_norm"]: v["ppg"] for v in rz_leg["values"]}
        carried.update({v["player_norm"]: v["carried_from"] for v in rz_leg["values"] if v.get("carried_from")})
        # Fixed-pie index_total per position, measured from the FRESH data
        # (same shape as the ESPN/CBS-ROS sections; factor 1.0 = no
        # stale-pie rescale).
        index_total = {}
        for pos in ("QB", "RB", "WR", "TE"):
            pos_slugs = [s for s in values if slug_to_pos.get(s) == pos]
            pre_total = round(sum(values[s] for s in pos_slugs), 1)
            index_total[pos] = {
                "target_total": pre_total,
                "pre_total": pre_total,
                "factor": 1.0,
                "n_priced": len(pos_slugs),
            }
        values_by_combo[combo] = {
            "values": values,
            "native": native,
            "n": len(values),
            "index_total": index_total,
        }
        vintage = vintage or rz_leg.get("inputs", {}).get("razzball_snapshot_date")
        snapshot_ids.add((rz_leg.get("inputs") or {}).get("razzball_snapshot_id"))
        # First leg wins; all legs in one run should share vintage + built_at.
        if not leg_triples:
            leg_triples = collect_leg_triples(rz_leg)
            leg_built_at = rz_leg.get("generated_at")
            inputs_block = rz_leg.get("inputs") or {}
            leg_content_vintage = inputs_block.get("content_vintage")
            leg_legacy_vintage = inputs_block.get("razzball_snapshot_date")
            leg_fetched_at = rz_leg.get("fetched_at")
    # GAP-BAKE-ON-CHANGE: one section = one snapshot. The id is what the chain
    # compares with players.json rz_snapshot_id (the browser's copy).
    if len(snapshot_ids) != 1 or None in snapshot_ids:
        raise SystemExit(f"Fail closed: razzball legs disagree on snapshot id: "
                         f"{sorted(str(i) for i in snapshot_ids)}; rebuild all 12 legs from one snapshot.")
    snapshot_id = snapshot_ids.pop()
    raw_vintage, vintage_source = resolve_raw_vintage(
        content_vintage=leg_content_vintage,
        vintage=leg_legacy_vintage,
        fetched_at=leg_fetched_at,
    )
    lineage = build_lineage_block(
        triples=leg_triples,
        raw_vintage=raw_vintage,
        raw_built_at=leg_built_at,
        vintage_source=vintage_source,
    )
    return {
        "kind": "model projections, valued by our model",
        "provenance": "published",   # Razzball is source-authored; we only index it.
        "source_url": source_url,
        # Razzball is rest-of-season projections, not a week-designated trade
        # chart. The monitor's C10 rendered-output check allows exactly this
        # label (same as ESPN/CBS-ROS); a missing label reads as a bad week stamp.
        "week_designated": "rest of season",
        "method": ("Razzball rest-of-season projections (published PPG columns; "
                   "doubling-quirk safe), translated to the 0-70 scale with the "
                   "DDF two-tier value-above-waivers method. Razzball projections "
                   "only; no expert blend."),
        "method_group": "ddf-methodology",
        "combos": values_by_combo,
        "vintage": vintage,
        "snapshot_id": snapshot_id,
        # JEG-2174: {slug: date Razzball last listed him}. Always there, so the fidelity
        # pulse can tell a chart built before the rule from one that lost a player.
        "carried": carried,
        "lineage": lineage,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path,
                        default=ROOT / "data" / "fixtures" / "current" / "comparison-sources-data.json")
    parser.add_argument("--source-url", default=SOURCE_URL)
    parser.add_argument("--combo-keys", nargs="+", default=COMBO_KEYS)
    args = parser.parse_args()

    fixture = load_fixture(args.fixture)
    sources = fixture.get("sources", {})
    section = section_from_leg(fixture, args.source_url, list(args.combo_keys))
    sources[SOURCE_KEY] = section
    fixture["sources"] = sources
    # The section exists with fresh legs -> mark live (mirrors the CBS-ROS
    # builder stamping its own flags; base-source flags are fixture-maintained).
    validation = fixture.get("source_validation") or {}
    validation[SOURCE_KEY] = "live"
    fixture["source_validation"] = validation
    save_fixture(args.fixture, fixture)
    n = {c: section["combos"][c]["n"] for c in args.combo_keys}
    print(f"Wrote sources.{SOURCE_KEY} ({len(args.combo_keys)} combos): {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
