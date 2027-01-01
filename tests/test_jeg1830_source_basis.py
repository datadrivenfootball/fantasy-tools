"""JEG-1830: what "points per game" means for each projection source.

- ESPN: its total over the weeks left through Week 17 / the team's games in those weeks.
- CBS rest of season: its total / all the games the team has left, Week 18 counted (JEG-2192).
- Razzball: its own per-game number, unchanged. Since JEG-2190 it always counts. The hold it had (under 60% of the mean
  of the ESPN and CBS rates above, JEG-555, JEG-2098) is off; one test still runs it, so it can be turned back on.

One real bake on fixed inputs: the morning of 2026-10-14, Week 6, no network. Every player is a Buffalo receiver with a
bye still ahead (Week 7) who is expected to miss games. Buffalo then has 11 games in 12 weeks through Week 17, and 12
games in 13 weeks through Week 18. The four numbers a source could be read as (per team game, per game played, per
calendar week, and the other source's last week) all differ, so a switch to any of them fails here.
"""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for _dir in ("pipelines", "pipelines/lib", "tests"):
    sys.path.insert(0, str(ROOT / _dir))

import bake_players  # noqa: E402
import test_bake_today_unboundlocal as harness  # noqa: E402
from _razzball_hold import hold_on  # noqa: E402
from canonical_players import Registry  # noqa: E402

DAY = "2026-10-14"
SCORINGS = ("standard", "half_ppr", "ppr")
TEAM_GAMES_17, WEEKS_17 = 11, 12      # Weeks 6-17, bye in Week 7
TEAM_GAMES_18, WEEKS_18 = 12, 13      # Weeks 6-18

# ESPN and CBS: (points before receptions, receptions, games the source expects the player in).
# `espn_18` is ESPN with Week 18 added, which no rate reads (Razzball's hold did until JEG-2098).
HURT, HELD, KEPT = 1, 2, 3
PLAYERS = {
    HURT: {"name": "Hurt Receiver", "espn": (112.0, 44, 8), "espn_18": (126.0, 49, 9), "cbs": (108.0, 45, 9),
           "razzball": (10.5, 12.8, 15.1)},
    # The hold's mean is (88 / 11 + 60 / 12) / 2 = 6.5 a game, so its line is 3.9.
    HELD: {"name": "Held Receiver", "espn": (88.0, 0, 4), "espn_18": (100.0, 0, 5), "cbs": (60.0, 0, 6),
           "razzball": (3.8, 3.8, 3.8)},
    KEPT: {"name": "Kept Receiver", "espn": (88.0, 0, 4), "espn_18": (100.0, 0, 5), "cbs": (60.0, 0, 6),
           "razzball": (3.95, 3.95, 3.95)},
}
HEALTHY = {k: f"Healthy {k}" for k in range(11, 16)}    # CBS expects them in every game: they show it the team's count


def by_scoring(points, receptions):
    return {"standard": points, "half_ppr": points + receptions / 2, "ppr": points + receptions}


def per(total, games):
    return {s: round(v / games, bake_players.PPG_DECIMALS) for s, v in total.items()}


def times(rates, factor):
    return {s: round(v * factor, bake_players.PPG_DECIMALS) for s, v in rates.items()}


def write_espn(path, players):
    rows = []
    for p in players.values():
        (points, rec, games), (points_18, rec_18, games_18) = p["espn"], p["espn_18"]
        rows.append({"player": p["name"], "pos": "WR", "team": "BUF", "eligible": str(points > 0), "espn_snapshot_date": DAY,
                     "r_rec_yds": points * 10, "r_receptions": rec, "weeks_covered": "6-17",
                     "ros_half_ppr": points + rec / 2, "espn_projected_games": games, "has_espn_projection": "True",
                     "hold_half_ppr": points_18 + rec_18 / 2, "hold_receptions": rec_18,
                     "hold_projected_games": games_18, "hold_weeks_covered": "6-18"})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["r_pass_yds", "r_pass_tds", "r_rush_yds", "r_rush_tds", "r_rec_tds", *rows[0]])
        w.writeheader()
        w.writerows(rows)


def cbs_row(key, name, points, rec, games):
    total = by_scoring(points, rec)
    return {"player_key": key, "player_name": name, "player_norm": name.lower(), "pos": "WR", "team": "BUF",
            "gp": float(games), "receptions": rec, "cbs_snapshot_date": DAY,
            **{f"ros_{s}": v for s, v in total.items()},
            **{f"per_game_{s}": round(v / games, 3) for s, v in total.items()}}


def bake_rows(players):
    """{player_key: players.json row}: the real bake, on these players and fixed files only."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for name in ("snapshots", "current", "raw"):
            (d / name).mkdir()
        args = harness._args(tmp)
        write_espn(args.espn_csv, players)
        cbs = [cbs_row(k, p["name"], *p["cbs"]) for k, p in players.items() if p["cbs"]]
        cbs += [cbs_row(k, name, 120.0, 0, TEAM_GAMES_18) for k, name in HEALTHY.items()]
        razzball = [{"player_key": k, "player_name": p["name"], "player_norm": p["name"].lower(), "pos": "WR",
                     "team": "BUF", **dict(zip(("rz_std_ppg", "rz_half_ppr_ppg", "rz_ppr_ppg"), p["razzball"]))}
                    for k, p in players.items()]
        # The bake's other inputs, fixed too: no charts, nobody else in the league, no charted player list.
        files = {"cbsros_snapshot": {"vintage_date": DAY, "rows": cbs},
                 "razzball_snapshot": {"vintage_date": DAY, "rows": razzball},
                 "identity_base": {"schema": "sleeper-identity-base-v2", "meta": {"pulled_at": f"{DAY}T09:00:00Z"},
                                   "by_sleeper_id": {"0": {"team": "BUF"}}},
                 "comparison_fixture": {"player_keys": {}, "sources": {}}}
        for name, doc in files.items():
            (d / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")
            setattr(args, name, str(d / f"{name}.json"))
        args.raw_sources_dir = str(d / "raw")
        names = {**{k: p["name"] for k, p in players.items()}, **HEALTHY}
        buffalo = next(t["id"] for t in harness._schedule_from_bye_table()[0] if t["abbreviation"] == "BUF")
        registry = Registry([{"player_key": k, "full_name": n, "position": "WR", "active": True, "team_id": buffalo}
                             for k, n in names.items()])
        with patch.object(bake_players, "SNAPSHOT_DIR", d / "snapshots"), \
             patch.object(bake_players, "FIXTURE_DIR", d / "current"), \
             patch.object(bake_players, "load_registry", return_value=registry), \
             patch.object(bake_players, "query_all", side_effect=harness._fake_query_all), \
             patch.object(bake_players, "load_preseason_ecr_ranks",
                          return_value=({}, {"resolved": 0, "unmatched": 0})), \
             patch.object(bake_players, "annotate_rows", lambda players, ranks: None), \
             patch.object(bake_players, "build_dataset_status", side_effect=harness._stub_dataset_status):
            bake_players.bake(args)
        doc = json.loads((d / "current" / "players.json").read_text(encoding="utf-8"))
        return {p["player_key"]: p for p in doc["players"]}


class SourceBasis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = bake_rows(PLAYERS)

    def assert_basis(self, published, documented, others):
        self.assertEqual(documented, published)
        for basis, rates in others.items():
            for s in SCORINGS:
                self.assertGreater(abs(rates[s] - published[s]), 0.1, f"{basis} is the same number at {s}")

    def test_espn_is_the_total_through_week_17_per_team_game(self):
        points, rec, played = PLAYERS[HURT]["espn"]
        total = by_scoring(points, rec)
        points_18, rec_18, _ = PLAYERS[HURT]["espn_18"]
        self.assert_basis(self.rows[HURT]["espn_ppg"], per(total, TEAM_GAMES_17), {
            "per game played": per(total, played),
            "per calendar week": per(total, WEEKS_17),
            "Week 18 in the total only": per(by_scoring(points_18, rec_18), TEAM_GAMES_17),
            "Week 18 in the games only": per(total, TEAM_GAMES_18)})

    def test_cbs_is_the_total_per_game_the_team_has_left(self):
        points, rec, played = PLAYERS[HURT]["cbs"]
        total = by_scoring(points, rec)
        self.assert_basis(self.rows[HURT]["cbsros_ppg"], per(total, TEAM_GAMES_18), {
            "per game played": per(total, played),
            "per calendar week": per(total, WEEKS_18),
            "ESPN's games, without Week 18": per(total, TEAM_GAMES_17)})

    def test_razzball_is_its_own_number(self):
        own = dict(zip(SCORINGS, PLAYERS[HURT]["razzball"]))
        played = PLAYERS[HURT]["espn_18"][2]
        self.assert_basis(self.rows[HURT]["rz_ppg"], own, {
            "per team game": times(own, played / TEAM_GAMES_18),
            "per calendar week": times(own, played / WEEKS_18)})

    def test_razzball_is_held_under_60_percent_of_the_other_two(self):
        """3.8 is under the line of 3.9 and 3.95 is over it. The line moves past one of them on any other reading:
        7.5 with ESPN per game played through Week 18 (the rule until JEG-2098), 4.0 with ESPN per team game through
        Week 18, 5.4 with CBS per game played."""
        with hold_on():
            rows = bake_rows(PLAYERS)
        held, kept = rows[HELD], rows[KEPT]
        self.assertIn("58% of the ESPN/CBS mean 6.5", held["rz_held"])
        self.assertNotIn("rz_ppg", held)
        self.assertIsNone(kept["rz_held"])
        self.assertEqual({s: 3.95 for s in SCORINGS}, kept["rz_ppg"])


if __name__ == "__main__":
    unittest.main()
