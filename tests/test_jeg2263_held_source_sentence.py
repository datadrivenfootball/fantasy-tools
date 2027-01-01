"""JEG-2263: a held source's note names what it still counts in.

statusNote(status, chart) in learn/numbers/numbers.js:
- held trade chart (chart=true): "but still counted in the DDF weights and the pie."
- held projection (chart=false) + ddfSplit='charts': "but still counted in the
  league allocation and the projections' own weights."
- held projection (chart=false) + ddfSplit!='charts' or absent: "but still
  counted in the league allocation and the DDF weights."

Decided by reading app/values-explainer/template.html heldNote() (PR 2868):
trade charts always say "the DDF weights and the pie", regardless of ddfSplit.

Node, no dist, no browser. About 1 s.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NUMBERS = REPO / "app" / "next" / "learn" / "numbers" / "numbers.js"


def _node() -> str:
    return "node"


def _extract_function(src: str, name: str) -> str:
    """Two-space-indented function body, closed by its own '  }' line."""
    m = re.search(rf"^  function {name}\(.*?^  }}$", src, re.S | re.M)
    if not m:
        raise AssertionError(f"function {name!r} not found in numbers.js")
    return m.group(0)


def _extract_var_block(src: str, name: str) -> str:
    """Two-space-indented 'var NAME = { ... };' block."""
    m = re.search(rf"^  var {name} = \{{[^}}]*\}};$", src, re.M | re.S)
    if not m:
        raise AssertionError(f"var {name!r} not found in numbers.js")
    return m.group(0)


# Node.js driver: receives extracted code fragments + cases JSON via argv.
_DRIVER = r"""
// argv[2] = JSON: {hw_code, sn_code, cases}
const {hw_code, sn_code, cases} = JSON.parse(process.argv[2]);
const results = {};
for (const [key, cfg] of Object.entries(cases)) {
  const snap = {
    family: cfg.family,
    inspection: cfg.ddfSplit !== undefined
      ? { valuePipeline: { ddfSplit: cfg.ddfSplit } }
      : {}
  };
  const onProj = () => snap.family === "projection";
  // Build and call a function that has access to snap/onProj and returns statusNote.
  const makeNote = new Function("snap", "onProj", hw_code + "\n" + sn_code + "\nreturn statusNote;");
  const statusNote = makeNote(snap, onProj);
  results[key] = statusNote(cfg.status, cfg.chart);
}
process.stdout.write(JSON.stringify(results));
"""

HELD = "held: fidelity: freshness"
NON_HELD = "source validation failed"

CASES = {
    "chart_any_split": {
        "family": "chart", "ddfSplit": "charts", "chart": True, "status": HELD
    },
    "chart_no_split": {
        "family": "chart", "ddfSplit": "all", "chart": True, "status": HELD
    },
    "chart_no_vp": {
        "family": "chart", "chart": True, "status": HELD
    },
    "proj_charts_split": {
        "family": "projection", "ddfSplit": "charts", "chart": False, "status": HELD
    },
    "proj_all_split": {
        "family": "projection", "ddfSplit": "all", "chart": False, "status": HELD
    },
    "proj_no_vp": {
        "family": "projection", "chart": False, "status": HELD
    },
    "non_held": {
        "family": "chart", "ddfSplit": "charts", "chart": True, "status": NON_HELD
    },
}


def _code_fragments() -> dict:
    """Extract HOLD_WORDS + holdWords + statusNote from numbers.js (without 2-space indent)."""
    src = NUMBERS.read_text(encoding="utf-8")
    hw_var = re.search(r"^  (var HOLD_WORDS = \{.*?^\  \};)", src, re.S | re.M)
    if not hw_var:
        raise AssertionError("HOLD_WORDS not found")
    hw_fn = re.search(r"^  (function holdWords\(.*?^  \})", src, re.S | re.M)
    if not hw_fn:
        raise AssertionError("holdWords not found")
    sn_fn = re.search(r"^  (function statusNote\(.*?^  \})", src, re.S | re.M)
    if not sn_fn:
        raise AssertionError("statusNote not found")
    # Combine into one code block: HOLD_WORDS var + holdWords + statusNote
    hw_code = hw_var.group(1) + "\n" + hw_fn.group(1)
    sn_code = sn_fn.group(1)
    return {"hw_code": hw_code, "sn_code": sn_code, "cases": CASES}


def _run() -> dict:
    import os, tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(_DRIVER)
        script = f.name
    try:
        proc = subprocess.run(
            [_node(), script, json.dumps(_code_fragments())],
            capture_output=True, text=True, timeout=30
        )
        if proc.returncode != 0:
            raise AssertionError(proc.stderr[-2000:])
        return json.loads(proc.stdout)
    finally:
        os.unlink(script)


class HeldSourceSentence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = _run()

    # --- trade charts: always "the DDF weights and the pie" ---

    def test_held_chart_on_charts_split_says_ddf_weights_and_pie(self):
        self.assertIn("the DDF weights and the pie", self.results["chart_any_split"])
        self.assertNotIn("league allocation", self.results["chart_any_split"])

    def test_held_chart_on_other_split_says_ddf_weights_and_pie(self):
        self.assertIn("the DDF weights and the pie", self.results["chart_no_split"])

    def test_held_chart_with_no_vp_says_ddf_weights_and_pie(self):
        self.assertIn("the DDF weights and the pie", self.results["chart_no_vp"])

    # --- projections: branch on ddfSplit ---

    def test_held_proj_charts_split_says_projections_own_weights(self):
        r = self.results["proj_charts_split"]
        self.assertIn("league allocation", r)
        self.assertIn("projections\u2019 own weights", r)
        self.assertNotIn("DDF weights and the pie", r)

    def test_held_proj_other_split_says_ddf_weights(self):
        r = self.results["proj_all_split"]
        self.assertIn("league allocation", r)
        self.assertIn("the DDF weights", r)
        self.assertNotIn("pie", r)
        self.assertNotIn("projections\u2019 own", r)

    def test_held_proj_no_vp_says_ddf_weights(self):
        r = self.results["proj_no_vp"]
        self.assertIn("league allocation", r)
        self.assertIn("the DDF weights", r)

    # --- non-held status is unchanged ---

    def test_non_held_status_says_left_out(self):
        self.assertIn("Left out of", self.results["non_held"])
        self.assertNotIn("Held this week", self.results["non_held"])


if __name__ == "__main__":
    unittest.main()
