"""More league settings in the draft tool (JEG-2305): RB/WR and WR/TE flex, IR."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.draft_app_fixture import bundle

ROOT = Path(__file__).resolve().parents[1]


class RosterMath(unittest.TestCase):
    def test_flex_slots_and_ir(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not found")
        with tempfile.TemporaryDirectory() as tmp:
            players = Path(tmp) / "players.json"
            players.write_text(json.dumps(bundle()))
            res = subprocess.run([node, "tests/draft_flex_slots.js", str(players)], capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(res.returncode, 0, res.stderr[-3000:])
        self.assertIn("flex slots ok", res.stdout)


if __name__ == "__main__":
    unittest.main()
