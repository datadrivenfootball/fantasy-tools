"""Build tests/fixtures/value_pipeline_worked_example_per_team.json (JEG-1745).

The per-team total basis twin of the VP-12 worked example: the same inputs
and setting at the default pie_basis "per_team" (pie = 200 x teams = 400 at
the fixture's 2 teams, against the base fixture's declared "per_slot_28",
28 x 2 x 5 = 280). Every money leaf (the pie, the
group budgets, each row's Adjusted, VORP, Indexed and DDF values, each Indexed
factor and total) is the hand-checked base fixture's value times 400 / 280;
nothing here is computed by a pipeline. Order-only and point leaves (the
allocation, weights, waiver lines, ranking) are the base fixture's, unchanged.

Run: python3 tests/build_per_team_worked_example.py (rewrites the fixture).
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "tests" / "fixtures" / "value_pipeline_worked_example.json"
OUT = ROOT / "tests" / "fixtures" / "value_pipeline_worked_example_per_team.json"
BUDGET_PER_TEAM = 200.0
ROW_MONEY = ("adjusted", "vorp_vs_waivers", "indexed")
ROW_DDF = ("ddf_blended", "ddf_charts", "ddf_projections")


def _scale(d, r):
    return {k: (None if v is None else v * r) for k, v in d.items()}


def build(base: dict) -> dict:
    exp = base["expected"]
    pie = BUDGET_PER_TEAM * base["setting"]["teams"]
    r = pie / exp["pie"]
    rows = {}
    for key, row in exp["rows"].items():
        out = {f: _scale(row[f], r) for f in ROW_MONEY if f in row}
        for f in ROW_DDF:
            if f in row:
                v = row[f]["value"]
                out[f] = {**row[f], "value": None if v is None else v * r}
        rows[key] = out
    indexed = {}
    for src, ix in exp["indexed"].items():
        indexed[src] = {"factor": None if ix["factor"] is None else ix["factor"] * r,
                        "ddf_total": ix["ddf_total"] * r, "values": _scale(ix["values"], r)}
    return {
        "schema": "value-pipeline-worked-example-per-team/1",
        "base": BASE.name,
        "note": ("Per-team total basis, the default since Jeremy, 2026-12-09: pie = 200 x teams. "
                 "Money leaves are the base fixture's times pie / base pie; built by "
                 "tests/build_per_team_worked_example.py, never by a pipeline."),
        "setting_change": {"pie_basis": "per_team", "budget_per_team": BUDGET_PER_TEAM},
        "scale": r,
        "expected": {
            "pie": pie,
            "group_budgets": _scale(exp["group_budgets"], r),
            "indexed": indexed,
            "rows": rows,
        },
        "unchanged": {k: exp[k] for k in ("allocation", "ddf_weights", "default_ranking", "fill_sets")},
    }


def main() -> None:
    doc = build(json.loads(BASE.read_text(encoding="utf-8")))
    OUT.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} (scale {doc['scale']:.12f})")


if __name__ == "__main__":
    main()
