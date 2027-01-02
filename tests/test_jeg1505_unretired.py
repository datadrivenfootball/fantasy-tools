"""JEG-1505: a player who comes back to the NFL is already in players.json.

Jeremy, 2026-11-04: "We need a way of including all unretired players in the
universe as there will always be a few per season that reenter the picture."

The bake adds everyone with an NFL game this season or in the three before it
whom Sleeper lists at QB, RB, WR or TE, and it keeps every player it already
holds. Players are joined on ids, never on names. These run the real bake() on
small inputs.

Discrimination: without the played_recently() rows in bake_players.py the
first test fails; with PLAYED_SEASONS = 3 test_the_oldest_season_counts fails;
without the listed_clubs filter test_nobody_sleeper_does_not_list fails;
without the position check on the players table
test_nobody_at_another_position_on_the_players_table fails.
"""
from __future__ import annotations

import contextlib
import csv
import gzip
import io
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
import nfl_universe  # noqa: E402
from canonical_players import Registry  # noqa: E402
from tests import test_bake_today_unboundlocal as bake_harness  # noqa: E402

TEAM_ID = {t["abbreviation"]: t["id"] for t in bake_harness._schedule_from_bye_table()[0]}

# key, name, pos, Sleeper (club, last news) or None, last season played (0: never)
PLAYERS = [
    (1, "Priced Starter", "QB", ("BUF", "2026-10-01"), 2026),
    (2, "Long Absent", "WR", (None, "2025-01-10"), 2024),
    (3, "Oldest Season", "RB", (None, "2024-01-10"), 2023),
    (4, "Long Gone", "WR", (None, "2026-05-01"), 2022),
    (5, "Never Played", "TE", (None, "2025-08-20"), 0),
    (6, "Some Fullback", "RB", None, 2025),
    (7, "Recent Fa", "WR", (None, "2026-09-20"), 2025),
    (8, "Held From Before", "TE", (None, "2022-01-01"), 0),
    (9, "Some Linebacker", "LB", None, 2025),
]


def _write(path, header, rows, opener=open):
    with opener(path, "wt", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return str(path)


def _bake(played=True, held=()):
    """{player_key: row} from the real bake(); held is what the comparison fixture carries."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        args = bake_harness._args(tmp)
        with open(args.espn_csv, newline="", encoding="utf-8") as fh:
            template = list(csv.DictReader(fh))[1]
        with open(args.espn_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(template))
            w.writeheader()
            w.writerow({**template, "player": "Priced Starter", "pos": "QB", "team": "BUF", "eligible": "True",
                        "r_pass_yds": "3000", "r_pass_tds": "20"})
        by_id = {str(50000 + i): {"name": f"Filler Number{i}", "pos": "K", "team": "KC" if i < 700 else None,
                                  "active": True, "status": "Active"} for i in range(2500)}
        by_id.update({str(k): {"name": name, "pos": pos, "team": slp[0], "active": True, "status": "Active",
                               "last_news": slp[1]} for k, name, pos, slp, _s in PLAYERS if slp})
        (d / "base.json").write_text(json.dumps({
            "schema": "sleeper-identity-base-v2", "by_name": {}, "by_sleeper_id": by_id,
            "meta": {"pulled_at": "2026-10-08T09:17:11+00:00"}}), encoding="utf-8")
        (d / "comparison.json").write_text(json.dumps({"player_keys": {f"p{k}": k for k in held}}), encoding="utf-8")
        args.identity_base, args.raw_sources_dir = str(d / "base.json"), str(d / "raw")
        args.comparison_fixture = str(d / "comparison.json")
        if played:
            # Before 2024 by gsis id, from 2024 by player_key: the two files the bake reads.
            args.weekly_actuals = _write(d / "new.csv", ["season", "week", "player_key", "name"],
                                         [(s, 1, k, "wrong name") for k, _n, _p, _t, s in PLAYERS if s >= 2024])
            args.weekly_actuals_history = _write(
                d / "old.csv.gz", ["season", "week", "player_id", "name"],
                [(s, 1, f"00-{k}", "wrong name") for k, _n, _p, _t, s in PLAYERS if 0 < s < 2024], gzip.open)
        (d / "ids.json").write_text(json.dumps([{"player_key": k, "gsis_id": f"00-{k}"} for k, *_ in PLAYERS]),
                                    encoding="utf-8")
        registry = Registry([{"player_key": k, "full_name": name, "position": pos, "active": True,
                              "team_id": TEAM_ID["CHI"]} for k, name, pos, *_ in PLAYERS])
        (d / "snapshots").mkdir()
        (d / "current").mkdir()
        with patch.object(bake_players, "SNAPSHOT_DIR", d / "snapshots"), \
             patch.object(bake_players, "FIXTURE_DIR", d / "current"), \
             patch.object(bake_players.last_season_played, "__defaults__", (d / "ids.json",)), \
             patch.object(bake_players, "load_registry", return_value=registry), \
             patch.object(bake_players, "query_all", side_effect=bake_harness._fake_query_all), \
             patch.object(bake_players, "load_preseason_ecr_ranks",
                          return_value=({}, {"resolved": 0, "unmatched": 0})), \
             patch.object(bake_players, "annotate_rows", lambda players, ranks: None), \
             patch.object(bake_players, "build_dataset_status", side_effect=bake_harness._stub_dataset_status):
            bake_players.bake(args)
        payload = json.loads((d / "current" / "players.json").read_text(encoding="utf-8"))
        return {p["player_key"]: p for p in payload["players"]}


class UnretiredTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.rows = _bake(played=False), _bake()

    def test_a_player_out_of_the_news_who_has_played_is_added(self):
        self.assertNotIn(2, self.before)
        self.assertIn(2, self.rows)

    def test_the_oldest_season_counts_and_the_one_before_does_not(self):
        self.assertIn(3, self.rows)
        self.assertNotIn(4, self.rows)
        self.assertNotIn(5, self.rows)

    def test_nobody_sleeper_does_not_list_at_a_fantasy_position(self):
        self.assertNotIn(6, self.rows)  # his only team would be the players table's old one
        self.assertNotIn(9, self.rows)

    def test_nobody_at_another_position_on_the_players_table(self):
        # listed_clubs() leaves the linebacker out too, so it is made to list him here.
        with patch.object(nfl_universe, "listed_clubs", return_value={k: "" for k, *_ in PLAYERS}):
            rows = _bake()
        self.assertIn(6, rows)
        self.assertNotIn(9, rows)

    def test_added_with_no_number_no_team_and_no_status(self):
        for key in (2, 3):
            row = self.rows[key]
            self.assertEqual(("", "absent"), (row["team"], row["espn_status"]))
            self.assertEqual({0.0}, set(row["espn_ros"].values()))
            for field in ("espn_ppg", "rz_ppg", "cbsros_ppg", "roster_status", "roster_status_label", "sleeper_id"):
                self.assertNotIn(field, row)

    def test_every_other_row_is_the_same(self):
        self.assertEqual({1, 7}, set(self.before))
        self.assertEqual(self.before, {k: self.rows[k] for k in self.before})

    def test_a_held_player_stays_whatever_the_news_or_the_games(self):
        self.assertIn(8, _bake(held=(8,)))
        self.assertIn(2, _bake(played=False, held=(2,)))

    def test_same_row_on_the_next_bake(self):
        # The comparison fixture carries him from then on: the row must not depend on which path brought him.
        self.assertEqual(self.rows, _bake(held=tuple(self.rows)))


class GamesFilesTest(unittest.TestCase):
    def test_missing_or_broken_file_adds_nobody(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            good = _write(d / "a.csv", ["season", "player_key"], [(2026, 1)])
            bad = _write(d / "b.csv", ["season", "nope"], [(2026, 1)])
            gz = _write(d / "c.csv.gz", ["season", "player_id"], [(2023, "00-1")], gzip.open)
            self.assertEqual({}, bake_players.last_season_played(good, str(d / "none.gz")))
            self.assertEqual({}, bake_players.last_season_played(bad, gz))
            self.assertEqual({}, bake_players.last_season_played(good, good))  # not gzip
        self.assertEqual(set(), nfl_universe.played_recently({}))

    def _read(self, *paths):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            last = bake_players.last_season_played(*map(str, paths))
        return last, out.getvalue()

    def test_damaged_file_warns_and_adds_nobody(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "ids.json").write_text('[{"player_key": 1, "gsis_id": "00-1"}]', encoding="utf-8")
            good = _write(d / "a.csv", ["season", "player_key"], [(2026, 1)])
            gz = _write(d / "c.csv.gz", ["season", "player_id"], [(2023, "00-1")], gzip.open)
            too_long = _write(d / "b.csv", ["season", "player_key"], [("9" * (csv.field_size_limit() + 1), 1)])
            broken = d / "d.csv.gz"
            data = bytearray(Path(gz).read_bytes())
            data[10:20] = b"\xff" * 10  # the compressed body, after the gzip header
            broken.write_bytes(bytes(data))
            (d / "not_a_list.json").write_text('{"players": []}', encoding="utf-8")
            for paths in ((too_long, gz, d / "ids.json"), (good, broken, d / "ids.json"),
                          (good, gz, d / "not_a_list.json")):
                last, said = self._read(*paths)
                self.assertEqual({}, last)
                self.assertIn("::warning title=players-who-played::not used", said)

    def test_empty_older_file_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "ids.json").write_text('[{"player_key": 1, "gsis_id": "00-1"}]', encoding="utf-8")
            good = _write(d / "a.csv", ["season", "player_key"], [(2026, 1)])
            full = _write(d / "c.csv.gz", ["season", "player_id"], [(2023, "00-1")], gzip.open)
            empty = _write(d / "e.csv.gz", ["season", "player_id"], [], gzip.open)
            last, said = self._read(good, empty, d / "ids.json")
            self.assertEqual({1: 2026}, last)
            self.assertIn("::warning title=players-who-played::no player read", said)
            self.assertNotIn("::warning", self._read(good, full, d / "ids.json")[1])

    def test_committed_files(self):
        last = bake_players.last_season_played(bake_players.WEEKLY_ACTUALS, bake_players.WEEKLY_ACTUALS_HISTORY)
        keys = nfl_universe.played_recently(last)
        self.assertGreater(len(keys), 800)
        self.assertIn(568, keys)  # Brandon Aiyuk, last game in 2024
        self.assertNotIn(4647, keys)  # Antonio Brown, last game in 2021


if __name__ == "__main__":
    unittest.main()
