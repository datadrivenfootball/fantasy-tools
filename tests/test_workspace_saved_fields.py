"""JEG-1744: the live v2 store keeps the saved league's ownTeamId, enteredAt and leagueId.

app/next/setup-entry.js writes these three fields onto the saved league (ddf.v2.workspaces). Every live v2 page
re-saves that league through app/v2/workspace.js normalizeWorkspace, which used to rebuild it from a fixed field list
and drop them: a returning visitor lost "Viewing as", the roster date and the league ID. These tests run the real
module in node and round-trip a saved league through parseStored and serialize, as a page load and save do.
"""
from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "app" / "v2" / "workspace.js"

# Reads a JSON list of saved leagues from argv[2]; prints, for each, the three fields after one load + save + load.
ROUND_TRIP = """
const W = require(process.argv[1]);
const pick = ws => ws && ({ownTeamId: ws.ownTeamId, enteredAt: ws.enteredAt, leagueId: ws.leagueId,
  has: ["ownTeamId", "enteredAt", "leagueId"].filter(k => k in ws)});
const out = JSON.parse(process.argv[2]).map(saved => {
  const first = W.parseStored(JSON.stringify({v: W.VERSION, workspaces: [saved], activeId: saved.id})).workspace;
  const second = W.parseStored(W.serialize(first)).workspace;
  return {first: pick(first), second: pick(second)};
});
console.log(JSON.stringify(out));
"""


def team(team_id: str, name: str) -> dict:
    return {"id": team_id, "name": name, "entries": [{"key": "4034", "name": "Player", "pos": "WR"}]}


def league(**extra) -> dict:
    return {"id": "lg1", "name": "USO", "teams": [team("t1", "Tiny Hands"), team("t2", "Fear Boners")], "myTeamId": "t2", **extra}


def round_trip(saved: list[dict]) -> list[dict]:
    out = subprocess.run(["node", "-e", ROUND_TRIP, str(WORKSPACE), json.dumps(saved)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class SavedLeagueFieldsTest(unittest.TestCase):
    def test_valid_fields_survive_load_and_save(self):
        [result] = round_trip([league(ownTeamId="t1", enteredAt="2026-11-28", leagueId="848938")])
        expected = {"ownTeamId": "t1", "enteredAt": "2026-11-28", "leagueId": "848938", "has": ["ownTeamId", "enteredAt", "leagueId"]}
        self.assertEqual(result["first"], expected)
        self.assertEqual(result["second"], expected)

    def test_numeric_league_id_is_kept_as_text(self):
        [result] = round_trip([league(leagueId=848938)])
        self.assertEqual(result["second"]["leagueId"], "848938")

    def test_missing_fields_stay_absent(self):
        """An older save without them reads as before: site.js treats a missing ownTeamId as 'not set', not null."""
        [result] = round_trip([league()])
        self.assertEqual(result["second"]["has"], [])

    def test_invalid_values_are_dropped(self):
        cases = [
            league(ownTeamId="gone", enteredAt="2026-02-30", leagueId=""),
            league(ownTeamId=None, enteredAt="11/28/2026", leagueId="12 34"),
            league(ownTeamId=["t1"], enteredAt=20261128, leagueId={"id": 1}),
        ]
        for result in round_trip(cases):
            self.assertEqual(result["first"]["has"], [], result)
            self.assertEqual(result["second"]["has"], [], result)

    def test_import_keeps_the_fields(self):
        script = ("const W = require(process.argv[1]); const r = W.importJson(process.argv[2]);"
                  "console.log(JSON.stringify([r.workspace.ownTeamId, r.workspace.enteredAt, r.workspace.leagueId]));")
        saved = json.dumps(league(ownTeamId="t1", enteredAt="2026-11-28", leagueId="848938"))
        out = subprocess.run(["node", "-e", script, str(WORKSPACE), saved], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), ["t1", "2026-11-28", "848938"])


if __name__ == "__main__":
    unittest.main()
