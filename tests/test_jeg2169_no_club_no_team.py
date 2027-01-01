"""JEG-2169: no club at ESPN and none at Sleeper means no team on the row.

On 2026-12-25, 224 of 1,165 rows in players.json showed the club in the players
table (Tyler Lockett LV, Nelson Agholor BAL) although ESPN listed none and
Sleeper listed the player with none. They are outside the bake's active list
(no news in 90 days), so JEG-2166's rule did not reach them. No page shows
them, but the public players file does.

A Sleeper file that is short, or that lost its clubs, must not blank anybody:
BadPullTest. These run the real bake() on small inputs, as JEG-2166's do.

Discrimination: without listed_clubs() in bake_players.py, NoClubTest's first
two tests fail; without the club-share guard, test_a_pull_without_clubs fails;
without the size guard, test_a_short_pull fails; without the newer-than check in
listed_clubs(), test_released_since_the_status_file fails.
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
from pull_sleeper_identity import MIN_FANTASY_PLAYERS  # noqa: E402
from tests import test_bake_today_unboundlocal as bake_harness  # noqa: E402

TEAM_ID = {t["abbreviation"]: t["id"] for t in bake_harness._schedule_from_bye_table()[0]}
PULLED = "2026-10-08T09:17:11+00:00"
NEWER, OLDER = "2026-10-09T13:10:00+00:00", "2026-10-07T13:10:00+00:00"
OLD_NEWS, NEWS = "2026-05-01", "2026-10-01"  # outside and inside the 90-day window

# key, name, pos, players-table team, ESPN team, Sleeper records [(pos, team, last news)]
PLAYERS = [
    (1, "Priced Starter", "QB", "BUF", "BUF", [("QB", "BUF", NEWS)]),
    (2, "Quiet Veteran", "WR", "LV", "", [("WR", None, OLD_NEWS)]),
    (3, "Moved Position", "TE", "CLE", "", [("WR", None, OLD_NEWS)]),
    (4, "Not At Sleeper", "RB", "NYG", "", []),
    (5, "Two Records", "WR", "KC", "", [("WR", None, OLD_NEWS), ("WR", "PIT", "2022-01-01")]),
    (6, "Espn Has Him", "QB", "DET", "DET", [("QB", None, OLD_NEWS)]),
    (7, "Known Fa", "RB", "SEA", "", [("RB", None, NEWS)]),
    (8, "Stale At Espn", "WR", "MIA", "MIA", [("WR", None, NEWS)]),
    (9, "Squad Runner", "RB", "GB", "", [("RB", "CHI", NEWS)]),
]


def _entry(name, pos, team, news):
    return {"name": name, "pos": pos, "team": team, "active": True, "status": "Active", "last_news": news,
            "depth_chart_position": pos if team else None, "depth_chart_order": 1 if team else None}


def _base(filler=MIN_FANTASY_PLAYERS, filler_clubs=700):
    """A Sleeper base the size of a real one: filler_clubs of the filler players are on a club."""
    by_id = {str(50000 + i): _entry(f"Filler Number{i}", "K", "KC" if i < filler_clubs else None, OLD_NEWS)
             for i in range(filler)}
    for key, name, _p, _t, _e, records in PLAYERS:
        for n, (pos, team, news) in enumerate(records):
            by_id[str(key + 100 * n)] = _entry(name, pos, team, news)
    return {"schema": "sleeper-identity-base-v2", "by_name": {}, "meta": {"pulled_at": PULLED},
            "by_sleeper_id": by_id}


def _bake(base, signed=None, as_of=NEWER):
    """{player_key: row} from the real bake(); signed is {sleeper id: (club, pos)} in a status file of as_of."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        args = bake_harness._args(tmp)
        if signed is not None:
            clubs = {**{str(90000 + i): ("KC", "WR") for i in range(700)}, **signed}
            args.player_status = str(d / "status.json")
            Path(args.player_status).write_text(json.dumps({
                "schema": "sleeper-player-status-v1", "as_of": as_of, "by_sleeper_id": {
                    k: {"team": t, "pos": p, "injury_status": None} for k, (t, p) in clubs.items()}}),
                encoding="utf-8")
        with open(args.espn_csv, newline="", encoding="utf-8") as fh:
            template = list(csv.DictReader(fh))[1]
        with open(args.espn_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(template))
            w.writeheader()
            for _k, name, pos, _table, espn, _s in PLAYERS:
                w.writerow({**template, "player": name, "pos": pos, "team": espn, "eligible": str(bool(espn)),
                            "r_pass_yds": "3000", "r_pass_tds": "20"})
        path = d / "base.json"
        path.write_text(json.dumps(base), encoding="utf-8")
        args.identity_base, args.raw_sources_dir, args.comparison_fixture = str(path), str(d / "raw"), None
        registry = Registry([{"player_key": k, "full_name": name, "position": pos, "active": True,
                              "team_id": TEAM_ID[table]} for k, name, pos, table, _e, _s in PLAYERS])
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
        return {p["player_key"]: p for p in payload["players"]}


def _teams(rows):
    return {k: r["team"] for k, r in rows.items()}


class NoClubTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = _bake(_base())

    def test_no_club_at_espn_or_sleeper_is_no_team(self):
        self.assertEqual("", self.rows[2]["team"])

    def test_same_player_at_another_position(self):
        self.assertEqual("", self.rows[3]["team"])

    def test_nobody_is_called_a_free_agent_without_a_status(self):
        for key in (2, 3):
            for field in ("roster_status", "roster_status_label", "sleeper_id"):
                self.assertNotIn(field, self.rows[key])

    def test_no_record_or_two_that_disagree_keep_the_players_table(self):
        self.assertEqual(("NYG", "KC"), (self.rows[4]["team"], self.rows[5]["team"]))

    def test_espn_club_still_wins(self):
        self.assertEqual(("BUF", "DET"), (self.rows[1]["team"], self.rows[6]["team"]))

    def test_active_list_is_as_before(self):
        self.assertEqual(("", "", "CHI"), tuple(self.rows[k]["team"] for k in (7, 8, 9)))
        self.assertEqual("free_agent", self.rows[7]["roster_status"])

    def test_signed_since_the_identity_pull(self):
        rows = _bake(_base(), signed={"2": ("LAR", "WR")})
        self.assertEqual("LA", rows[2]["team"])
        # Not in the newer file, which holds only players on a club: the base still says none.
        self.assertEqual("", rows[3]["team"])

    def test_released_since_the_status_file(self):
        # The identity base is the newer file and has no club for him: the older club is not used.
        self.assertEqual("", _bake(_base(), signed={"2": ("LAR", "WR")}, as_of=OLDER)[2]["team"])


class BadPullTest(unittest.TestCase):
    TABLE = {1: "BUF", 2: "LV", 3: "CLE", 4: "NYG", 5: "KC", 6: "DET", 7: "SEA", 8: "MIA"}

    def test_a_pull_without_clubs(self):
        base = _base()
        for entry in base["by_sleeper_id"].values():
            entry["team"] = None
        rows = _bake(base)
        self.assertEqual({**self.TABLE, 9: "GB"}, _teams(rows))
        self.assertEqual([], [r["name"] for r in rows.values() if r.get("roster_status")])

    def test_a_pull_that_lost_most_clubs(self):
        rows = _bake(_base(filler_clubs=100))
        self.assertEqual({**self.TABLE, 9: "CHI"}, _teams(rows))
        self.assertEqual([9, 1], sorted((k for k, r in rows.items() if r.get("roster_status")), reverse=True))

    def test_a_short_pull(self):
        rows = _bake(_base(filler=1000, filler_clubs=250))
        self.assertEqual(("LV", "CLE"), (rows[2]["team"], rows[3]["team"]))

    def test_bad_pull_moves_no_projection(self):
        good, bad = _bake(_base()), _bake(_base(filler_clubs=0))
        self.assertEqual(list(good), list(bad))
        for key, row in good.items():
            for field in ("espn_ros", "espn_ppg", "blend_ppg"):
                self.assertEqual(row.get(field), bad[key].get(field), (row["name"], field))


class CommittedBaseTest(unittest.TestCase):
    def test_todays_file_passes_the_guard(self):
        base = json.loads((ROOT / "data/inputs/sleeper_identity_base.json").read_text(encoding="utf-8"))
        self.assertFalse(bake_players.nfl_universe.lost_its_clubs(base))
        self.assertGreaterEqual(len(base["by_sleeper_id"]), MIN_FANTASY_PLAYERS)


if __name__ == "__main__":
    unittest.main()
