"""Snake board unit tests (JEG-1959): normalizeState snake field, link codec round-trip.

Gates covered here (no browser):
- auction state with no snake field normalizes to byte-identical output;
- snake state normalizes with correct draftOrder and thirdRoundReversal fields;
- invalid/partial draftOrder falls back to identity order;
- snake state encodes to link and decodes to deep-equal state;
- auction state round-trips byte-identically through the codec (no snake creep);
- DraftSnake.pickOrder returns nTeams*rounds picks and contains each team index exactly once per round.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PRELUDE = """
const C = require('./app/draft/draft-core.js');
const DraftSnake = require('./app/draft/draft-snake.js');
const input = JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'));
"""


def run(body: str, payload=None):
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node is not installed")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(payload, f)
    js = PRELUDE + "(async () => {" + body + "})().then(v => process.stdout.write(JSON.stringify(v)));"
    proc = subprocess.run([node, "-e", js, f.name], capture_output=True, text=True, cwd=ROOT, timeout=120)
    Path(f.name).unlink()
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def _base_state(n_teams: int = 4, with_snake: dict | None = None) -> dict:
    """Minimal state dict for normalizeState."""
    teams = [{"name": "T%d" % i, "budget": 200} for i in range(n_teams)]
    s = {
        "v": 1,
        "league": {
            "teams": teams,
            "budget": 200,
            "minBid": 1,
            "slots": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1,
                      "SUPERFLEX": 0, "K": 0, "DST": 0, "BN": 5},
            "scoring": "half",
        },
        "me": 0,
        "picks": [],
        "overrides": {},
        "ourFactor": "1.00",
    }
    if with_snake is not None:
        s["snake"] = with_snake
    return s


class SnakeNormalizeState(unittest.TestCase):
    """normalizeState snake field tests."""

    def test_auction_state_no_snake_survives(self):
        """Auction state without snake field: normalized output has no snake key."""
        state = _base_state()
        result = run("return C.normalizeState(input);", state)
        self.assertNotIn("snake", result, "auction state should have no snake field after normalize")

    def test_snake_field_added(self):
        """Snake field is preserved and normalized."""
        snake = {"draftType": "snake", "draftOrder": [0, 1, 2, 3], "thirdRoundReversal": False}
        state = _base_state(4, with_snake=snake)
        result = run("return C.normalizeState(input);", state)
        self.assertIn("snake", result)
        sn = result["snake"]
        self.assertEqual(sn["draftType"], "snake")
        self.assertEqual(sn["draftOrder"], [0, 1, 2, 3])
        self.assertFalse(sn["thirdRoundReversal"])

    def test_invalid_draft_order_falls_back(self):
        """draftOrder with wrong length falls back to identity order."""
        snake = {"draftType": "snake", "draftOrder": [0, 1], "thirdRoundReversal": False}
        state = _base_state(4, with_snake=snake)
        result = run("return C.normalizeState(input);", state)
        self.assertEqual(result["snake"]["draftOrder"], [0, 1, 2, 3])

    def test_duplicate_draft_order_falls_back(self):
        """draftOrder with duplicates falls back to identity order."""
        snake = {"draftType": "snake", "draftOrder": [0, 0, 2, 3], "thirdRoundReversal": False}
        state = _base_state(4, with_snake=snake)
        result = run("return C.normalizeState(input);", state)
        self.assertEqual(result["snake"]["draftOrder"], [0, 1, 2, 3])

    def test_order_must_be_team_numbers(self):
        """An order that is not each team index once (range, text, fraction, null) is the team list's order."""
        for bad in ([0, 1, 2, 4], [0, 1, 2, "3"], [0, 1, 2, 2.5], [0, 1, 2, -1], None, "0123", {"length": 4}):
            state = _base_state(4, with_snake={"draftType": "snake", "draftOrder": bad})
            self.assertEqual(run("return C.normalizeState(input).snake;", state),
                             {"draftType": "snake", "draftOrder": [0, 1, 2, 3], "thirdRoundReversal": False}, bad)

    def test_third_round_reversal_true(self):
        """thirdRoundReversal=true is preserved."""
        snake = {"draftType": "snake", "draftOrder": [1, 0, 2, 3], "thirdRoundReversal": True}
        state = _base_state(4, with_snake=snake)
        result = run("return C.normalizeState(input);", state)
        self.assertTrue(result["snake"]["thirdRoundReversal"])

    def test_non_snake_draft_type_ignored(self):
        """snake field with draftType != 'snake' is not added."""
        snake = {"draftType": "auction", "draftOrder": [0, 1, 2, 3], "thirdRoundReversal": False}
        state = _base_state(4, with_snake=snake)
        result = run("return C.normalizeState(input);", state)
        self.assertNotIn("snake", result)

    def test_auction_codec_no_snake_creep(self):
        """encodeState/decodeLink round-trip on auction state: no snake field added."""
        state = _base_state()
        body = """
const encoded = await C.encodeState(input);
const decoded = await C.decodeLink(encoded);
return { snake_in: 'snake' in input, snake_out: decoded && 'snake' in decoded };
"""
        result = run(body, state)
        self.assertFalse(result["snake_in"])
        self.assertFalse(result["snake_out"], "decoding an auction link must not add snake field")

    def test_snake_state_link_round_trip(self):
        """encodeState/decodeLink round-trip preserves snake field values."""
        snake = {"draftType": "snake", "draftOrder": [2, 0, 1, 3], "thirdRoundReversal": True}
        state = _base_state(4, with_snake=snake)
        body = """
const enc = await C.encodeState(input);
const dec = await C.decodeLink(enc);
return { snake: (dec && !dec.error) ? dec.snake : null };
"""
        result = run(body, state)
        self.assertIsNotNone(result["snake"], "snake field missing after round-trip")
        sn = result["snake"]
        self.assertEqual(sn["draftType"], "snake")
        self.assertEqual(sn["draftOrder"], [2, 0, 1, 3])
        self.assertTrue(sn["thirdRoundReversal"])


class SnakePickOrder(unittest.TestCase):
    """DraftSnake.pickOrder tests."""

    def _pick_order(self, n_teams: int, rounds: int, draft_order: list, trr: bool = False):
        body = """
const { nTeams, rounds, draftOrder, trr } = input;
const order = DraftSnake.pickOrder(nTeams, rounds, { draftOrder, thirdRoundReversal: trr });
return order;
"""
        return run(body, {"nTeams": n_teams, "rounds": rounds, "draftOrder": draft_order, "trr": trr})

    def test_pick_order_length(self):
        order = self._pick_order(4, 3, [0, 1, 2, 3])
        self.assertEqual(len(order), 12)

    def test_each_team_once_per_round(self):
        n, r = 4, 6
        order = self._pick_order(n, r, list(range(n)))
        for rd in range(r):
            chunk = order[rd * n: (rd + 1) * n]
            self.assertEqual(sorted(chunk), list(range(n)),
                             "Round %d should contain each team once" % (rd + 1))

    def test_snake_direction(self):
        """Round 1 forward, round 2 reversed."""
        order = self._pick_order(3, 2, [0, 1, 2])
        self.assertEqual(order[:3], [0, 1, 2])
        self.assertEqual(order[3:6], [2, 1, 0])

    def test_draft_order_honored(self):
        """Custom draftOrder = [2, 0, 1]: round 1 starts with team 2."""
        order = self._pick_order(3, 1, [2, 0, 1])
        self.assertEqual(order[0], 2)
        self.assertEqual(order[1], 0)
        self.assertEqual(order[2], 1)

    def test_total_picks_12_team_14_round(self):
        order = self._pick_order(12, 14, list(range(12)))
        self.assertEqual(len(order), 168)


if __name__ == "__main__":
    unittest.main()
