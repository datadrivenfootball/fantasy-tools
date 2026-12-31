"""JEG-2368: a player our own rule leaves off the chart is not a player the scrape lost.

2026-12-31: the 60% hold left 19 receivers off Razzball's chart (229 on it, 255 in Week 16). The count check read that
as a loss of more than 10% and held Razzball out of DDF Value for everyone, while every stored value matched the
publisher.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import fidelity_pulse as fp  # noqa: E402
from nfl_week import content_week  # noqa: E402

NOW = datetime(2026, 12, 31, 18, 40, tzinfo=timezone.utc)
G = "half|1"
KEYS = range(1000, 1255)      # 255 receivers last week, as in Week 16
HELD = range(1000, 1019)      # the 19 our rule leaves off
IDENT = fp.Identity.load([{"player_key": k, "full_name": f"Receiver {k}", "position": "WR", "active": True} for k in KEYS])
HISTORY = {content_week(NOW.date()) - 1: {"sources": {"razzball": {"natives": {"half_ppr": {str(k): 5.0 for k in KEYS}}}}}}


def grain(keys):
    return {G: {k: {"value": 5.0, "text": "5.0", "name": f"Receiver {k}", "pos": "WR"} for k in keys}}


def dropped(keys, g=G):
    return [{"player_key": k, "grain": g, "name": f"Receiver {k}", "pos": "WR", "reason": "held"} for k in keys]


def check(chart, held_off, stored=range(1000, 1242), publisher=None):
    return fp.stage_scrape_validity(
        "razzball", {"history": HISTORY}, IDENT, publisher=grain(stored if publisher is None else publisher),
        stored=grain(stored), chart=grain(chart), chart_week=None, now=NOW, held_off=held_off)


def chart_drops(s):
    return [d for d in s["signals"]["count_drops"] if d["side"] == "chart"]


class HeldPlayersCounted(unittest.TestCase):
    # 242 stored; 19 held; 6 more kept from an earlier save: 229 on the chart, as on 2026-12-31.
    CHART = [*range(1019, 1242), *range(1242, 1248)]

    def test_the_real_case_is_not_held(self):
        self.assertEqual(229, len(self.CHART))
        before = check(self.CHART, None)
        self.assertEqual("red", before["status"], "without the held list the case must be the red one we saw")
        after = check(self.CHART, dropped(HELD))
        self.assertNotEqual("red", after["status"], after["summary"])
        self.assertEqual([], chart_drops(after))
        self.assertEqual(19, after["signals"]["held_off_counted"])

    def test_players_lost_for_another_reason_are_still_red(self):
        lost = [k for k in self.CHART if k not in range(1100, 1120)]
        s = check(lost, dropped(HELD))
        self.assertEqual("red", s["status"], s["summary"])
        self.assertEqual("red", chart_drops(s)[0]["severity"])

    def test_a_held_player_the_save_no_longer_lists_is_not_counted(self):
        s = check(range(1019, 1242), dropped(range(1242, 1255)))
        self.assertEqual(0, s["signals"]["held_off_counted"])

    def test_a_held_player_still_on_the_chart_is_counted_once(self):
        s = check(range(1000, 1242), dropped(HELD))
        self.assertEqual(0, s["signals"]["held_off_counted"])
        self.assertEqual(242, s["signals"]["position_counts"]["chart"]["WR"])

    def test_other_scorings_do_not_add_to_the_count(self):
        s = check(self.CHART, dropped(HELD) + dropped(HELD, "full|1") + dropped(range(1100, 1110), "std|1"))
        self.assertEqual(19, s["signals"]["held_off_counted"])

    def test_the_pulse_passes_the_held_list(self):
        """The projection check hands stage 2's own list over; without it the fix does nothing."""
        src = (ROOT / "pipelines" / "fidelity_pulse.py").read_text(encoding="utf-8")
        body = src[src.index("def check_projection("):src.index("def check_source(")]
        self.assertIn('held_off=cmp2.get("dropped_by_rule")', body)


if __name__ == "__main__":
    unittest.main()
