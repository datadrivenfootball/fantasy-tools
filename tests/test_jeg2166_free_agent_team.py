"""JEG-2166: a row's team comes from the same place as its roster status.

On 2026-12-24, 17 of the 79 free agents in players.json still showed their old
club (Aaron Rodgers PIT, Tua Tagovailoa ATL, Najee Harris NYG) and 33 more
players showed a club they had left. ESPN listed them with no team, and the
bake then took players.team_id, which no code here updates after the insert,
before it looked at Sleeper, where the status on the same row comes from.

These run the real bake() on small inputs whose players table is out of date
on purpose. They do not read the committed players.json: that file changes
only when the chain bakes.

Discrimination: with the old order (players table before Sleeper)
test_free_agent_has_no_team and test_player_who_changed_clubs fail; dropping
the free_agent half of the rule fails test_free_agent_espn_still_lists_on_a_club.
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
sys.path.insert(0, str(ROOT))

import bake_players  # noqa: E402
from canonical_players import Registry  # noqa: E402
from tests import test_bake_today_unboundlocal as bake_harness  # noqa: E402

TEAM_ID = {t["abbreviation"]: t["id"] for t in bake_harness._schedule_from_bye_table()[0]}

# key, name, pos, players-table team (never updated), ESPN team (None: no ESPN row),
# ESPN eligible, Sleeper team (False: not in Sleeper's universe)
PLAYERS = [
    (1, "Priced Starter", "QB", "BUF", "BUF", True, "BUF"),
    (2, "Released Passer", "QB", "PIT", "", False, None),
    (3, "Moved Runner", "RB", "HOU", "", True, "SEA"),
    (4, "Late Release", "WR", "BUF", "BUF", True, None),
    (5, "Two Clubs", "RB", "GB", "PHI", True, "CHI"),
    (6, "Old Timer", "TE", "CHI", "", False, False),
    (7, "Unlisted Fa", "WR", "KC", None, False, None),
]


def _sleeper(name, pos, team):
    return {"name": name, "pos": pos, "team": team, "active": True, "status": "Active",
            "last_news": "2026-10-01", "depth_chart_position": pos if team else None,
            "depth_chart_order": 1 if team else None}


class FreeAgentTeamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        d = Path(tmp.name)
        args = bake_harness._args(tmp.name)
        with open(args.espn_csv, newline="", encoding="utf-8") as fh:
            template = list(csv.DictReader(fh))[1]
        with open(args.espn_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(template))
            w.writeheader()
            for _k, name, pos, _table, espn, eligible, _slp in PLAYERS:
                if espn is not None:
                    w.writerow({**template, "player": name, "pos": pos, "team": espn, "eligible": str(eligible),
                                "r_pass_yds": "3000", "r_pass_tds": "20"})
        base = d / "base.json"
        base.write_text(json.dumps({
            "schema": "sleeper-identity-base-v2", "by_name": {},
            "meta": {"pulled_at": "2026-10-08T09:17:11+00:00"},
            "by_sleeper_id": {str(k): _sleeper(name, pos, slp)
                              for k, name, pos, _t, _e, _el, slp in PLAYERS if slp is not False}}), encoding="utf-8")
        args.identity_base, args.raw_sources_dir, args.comparison_fixture = str(base), str(d / "raw"), None
        registry = Registry([{"player_key": k, "full_name": name, "position": pos, "active": True,
                              "team_id": TEAM_ID[table]} for k, name, pos, table, _e, _el, _s in PLAYERS])
        (d / "snapshots").mkdir()
        (d / "current").mkdir()
        with patch.object(bake_players, "SNAPSHOT_DIR", d / "snapshots"), \
             patch.object(bake_players, "FIXTURE_DIR", d / "current"), \
             patch.object(bake_players, "load_registry", return_value=registry), \
             patch.object(bake_players, "query_all", side_effect=bake_harness._fake_query_all), \
             patch.object(bake_players, "load_preseason_ecr_ranks",
                          return_value=({}, {"resolved": 0, "unmatched": 0})), \
             patch.object(bake_players, "annotate_rows", lambda players, ranks: None), \
             patch.object(bake_players, "build_dataset_status", side_effect=bake_harness._stub_dataset_status):
            bake_players.bake(args)
        payload = json.loads((d / "current" / "players.json").read_text(encoding="utf-8"))
        cls.rows = {p["player_key"]: p for p in payload["players"]}

    def test_free_agent_has_no_team(self):
        known = [p for p in self.rows.values()
                 if p.get("roster_status") == "free_agent" and not p.get("roster_status_inferred")]
        self.assertEqual({2, 4, 7}, {p["player_key"] for p in known})
        self.assertEqual([], [(p["name"], p["team"]) for p in known if p["team"]])

    def test_player_who_changed_clubs(self):
        self.assertEqual("SEA", self.rows[3]["team"])

    def test_free_agent_espn_still_lists_on_a_club(self):
        # The team goes, the per-game rate stays: ESPN's total covers BUF's 13 games in weeks 5-18
        # (bye 7), the divisor the DDF leg uses (load_espn_lists).
        row = self.rows[4]
        self.assertEqual("", row["team"])
        self.assertAlmostEqual(row["espn_ros"]["ppr"] / 13, row["espn_ppg"]["ppr"], places=2)

    def test_espn_team_still_wins_for_a_player_on_a_club(self):
        self.assertEqual("BUF", self.rows[1]["team"])
        self.assertEqual("PHI", self.rows[5]["team"])

    def test_players_table_still_fills_a_player_sleeper_does_not_cover(self):
        self.assertNotIn("roster_status", self.rows[6])
        self.assertEqual("CHI", self.rows[6]["team"])


if __name__ == "__main__":
    unittest.main()
