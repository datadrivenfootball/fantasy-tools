"""JEG-1757: a kicker's stale players.metadata.team is refreshed from Sleeper."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
import sync_sleeper_players as ssp  # noqa: E402

BASE = {"by_sleeper_id": {
    "11058": {"name": "Blake Grupe", "pos": "K", "team": "LAR"},
    "10937": {"name": "Jake Moody", "pos": "K", "team": "ATL"},
    "8258": {"name": "Cade York", "pos": "K", "team": None},
    "1": {"name": "Some Back", "pos": "RB", "team": "DAL"},
}}
TEAMS = {"LA": "t-la", "ATL": "t-atl"}


def row(key, name, pos, sid, team):
    return {"player_key": key, "full_name": name, "position": pos,
            "metadata": {"sleeper_id": sid, "team": team, "source": "x"}}


class TeamRefresh(unittest.TestCase):
    def test_stale_kickers_patched(self):
        players = [row(1, "Blake Grupe", "K", "11058", "NO"),
                   row(2, "Jake Moody", "K", "10937", "BAL")]
        out = ssp.plan_team_refresh(BASE, players, TEAMS)
        self.assertEqual([(u["player_key"], u["new_team"]) for u in out], [(1, "LA"), (2, "ATL")])
        self.assertEqual(out[0]["patch"]["metadata"], {"sleeper_id": "11058", "team": "LA", "source": "x"})
        self.assertEqual(out[1]["patch"]["team_id"], "t-atl")

    def test_no_change_cases(self):
        players = [row(1, "Jake Moody", "K", "10937", "ATL"),        # already current
                   row(3, "Cade York", "K", "8258", "CIN"),           # Sleeper has no team: keep
                   row(4, "Some Back", "RB", "1", "NYG")]             # not a refreshed position
        self.assertEqual(ssp.plan_team_refresh(BASE, players, TEAMS), [])


if __name__ == "__main__":
    unittest.main()
