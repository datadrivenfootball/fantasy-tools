"""JEG-2149: the log line for an amber hold said "values stripped", though an amber hold keeps the values."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import fidelity_hold as fh  # noqa: E402


class HoldLogLine(unittest.TestCase):
    def line(self, level):
        fixture = {"sources": {"espn": {"espn_snapshot": "2026-12-24", "combos": {"half_12": {"native": {"a": 1}}}}}}
        pulse = {"checked_at": datetime.now(timezone.utc).isoformat(),
                 "holds": {"espn": {"stage": "publisher_vs_stored", "reason": "fidelity: publisher_vs_stored",
                                    "hold_level": level, "measured_site": "2026-12-24", "summary": "1 name"}}}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "pulse.json").write_text(json.dumps(pulse), encoding="utf-8")
            (tmp / "fixture.json").write_text(json.dumps(fixture), encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(fh, "REPO", tmp), mock.patch.object(fh.vc, "FIXTURE_REL", "fixture.json"), \
                    mock.patch.object(fh.vc, "STATUS", tmp / "status.json"), contextlib.redirect_stdout(out):
                fh.cmd_apply(argparse.Namespace(pulse=str(tmp / "pulse.json"), week=16))
            held = json.loads((tmp / "fixture.json").read_text(encoding="utf-8"))["sources"]["espn"]
        self.assertEqual(fixture["sources"]["espn"]["combos"], held["combos"])
        return next(ln for ln in out.getvalue().splitlines() if "Fidelity hold (espn)" in ln)

    def test_an_amber_hold_says_the_values_are_kept(self):
        line = self.line("amber")
        self.assertIn("espn labelled, values kept (amber); 1 name", line)
        self.assertNotIn("stripped", line)

    def test_a_red_hold_keeps_its_text(self):
        self.assertIn("espn held, values stripped (no computation on old data); 1 name", self.line("red"))


if __name__ == "__main__":
    unittest.main()
