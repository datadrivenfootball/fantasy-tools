"""JEG-1853: float noise around a DDF Value of 0 must not split a tier.

VP-7.3 makes a DDF Value of 0 waiver wherever the player ranks. On
2026-12-04 the week-transition sentinel (tests/test_week_history.py) failed on
every PR gate: for one 12-team PPR player the engine computed a DDF Value of
1.2e-18 and value_reference.py computed 0.0, so the engine called him bench
(Hold) and the reference waiver (Drop). All three implementations now treat a
value within 1e-9 of 0 (the engine/reference parity bound) as 0; the spec
reference joined in JEG-1854.

The engine (value-model.js under node), the Python reference and the spec
reference (pipelines/spec_reference/value_pipeline.py) run the same rows:
inside the seats, a 1.2e-18 value, a -1e-12 value and an exact 0 are waiver,
and 1e-6 (a real, tiny value) stays bench.

Discrimination: with the old `v === 0` / `v == 0` test, the 1.2e-18 player is
bench and test_noise_is_waiver_in_reference, _in_engine and _in_spec_reference
fail for that implementation.

Skips the engine part when node is missing, unless RENDER_TESTS_REQUIRED=1.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import value_reference as R  # noqa: E402
from spec_reference import value_pipeline as S  # noqa: E402

VALUE_MODEL = ROOT / "app" / "trade-value-chart" / "assets" / "value-model.js"

# RB: 2 starters, 6 rostered seats. Every player ranks inside the seats.
VALUES = {"1": 30.0, "2": 12.0, "3": 1e-6, "4": 1.2085756176068124e-18, "5": -1e-12, "6": 0.0}
EXPECTED = {"1": "starter", "2": "starter", "3": "bench", "4": "waiver", "5": "waiver", "6": "waiver"}
SLOTS = {p: {"starters": 0, "rostered": 0} for p in R.POSITIONS}
SLOTS["RB"] = {"starters": 2, "rostered": 6}

ENGINE = """
const VM = require(process.argv[1]);
const values = JSON.parse(process.argv[2]), slots = JSON.parse(process.argv[3]);
const rows = {};
Object.keys(values).forEach(k => {
  rows[k] = {pos: "RB", meanPpg: null, ddfByVersion: {blended: {value: values[k]}}};
});
VM.assignTiers(rows, Object.keys(rows), slots);
const out = {};
Object.keys(rows).forEach(k => { out[k] = rows[k].tier; });
process.stdout.write(JSON.stringify({tiers: out, zero: VM.TIER_ZERO}));
"""


def reference_tiers() -> dict:
    rows = {k: {"pos": "RB", "ddf": {"blended": {"value": v}}} for k, v in VALUES.items()}
    R._tiers(rows, SLOTS, {})
    return {k: r["ddf_tier"] for k, r in rows.items()}


def spec_reference_tiers() -> dict:
    rows = {k: {"ddf_blended": {"value": v}} for k, v in VALUES.items()}
    S.assign_tiers(rows, {k: "RB" for k in rows}, SLOTS, {})
    return {k: r["ddf_tier"] for k, r in rows.items()}


def engine_result() -> dict | None:
    node = shutil.which("node")
    if node is None:
        if os.environ.get("RENDER_TESTS_REQUIRED") == "1":
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1)")
        return None
    out = subprocess.run([node, "-e", ENGINE, str(VALUE_MODEL), json.dumps(VALUES), json.dumps(SLOTS)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class TierZeroNoise(unittest.TestCase):
    def test_noise_is_waiver_in_reference(self):
        self.assertEqual(reference_tiers(), EXPECTED)

    def test_noise_is_waiver_in_spec_reference(self):
        self.assertEqual(spec_reference_tiers(), EXPECTED)

    def test_noise_is_waiver_in_engine(self):
        res = engine_result()
        if res is None:
            self.skipTest("node not found")
        self.assertEqual(res["tiers"], EXPECTED)

    def test_same_bound_in_references(self):
        self.assertEqual(R.TIER_ZERO, 1e-9)
        self.assertEqual(S.TIER_ZERO, R.TIER_ZERO)

    def test_same_bound_in_engine(self):
        res = engine_result()
        if res is None:
            self.skipTest("node not found")
        self.assertEqual(res["zero"], R.TIER_ZERO)


if __name__ == "__main__":
    unittest.main()
