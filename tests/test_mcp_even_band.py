"""JEG-1412: the AI connector's compare_trade uses the site's one "even" band (trade.js evenBand, JEG-1125)."""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class McpEvenBandTest(unittest.TestCase):
    @unittest.skipIf(shutil.which("node") is None, "node not installed")
    def test_compare_trade_is_even_when_the_site_is(self):
        out = subprocess.run(
            ["node", "--experimental-strip-types", "--no-warnings", str(ROOT / "tests/node/mcp_even_band_check.mjs")],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertTrue(out.stdout.strip().endswith("ok"))


if __name__ == "__main__":
    unittest.main()
