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


def node(script: str, arg: str):
    out = subprocess.run(["node", "-e", script, str(WORKSPACE), arg], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def round_trip(saved: list[dict]) -> list[dict]:
    return node(ROUND_TRIP, json.dumps(saved))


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

    def test_numeric_team_ids_keep_viewing_as(self):
        """A hand-edited import with numeric team IDs keeps "Viewing as", as it keeps "my team"."""
        saved = {"id": "lg1", "name": "USO", "myTeamId": 2, "ownTeamId": 1,
                 "teams": [{**team("x", "A"), "id": 1}, {**team("y", "B"), "id": 2}]}
        [result] = round_trip([saved])
        self.assertEqual(result["second"]["ownTeamId"], "1")

    def test_export_leaves_league_id_on_this_device(self):
        """JEG-1564: leagueId stays on this device, so the downloaded file drops it; import keeps the other two."""
        script = ("const W = require(process.argv[1]); const ws = W.normalizeWorkspace(JSON.parse(process.argv[2]));"
                  "const text = W.exportJson(ws); const back = W.importJson(text).workspace;"
                  "console.log(JSON.stringify([JSON.parse(text).leagueId === undefined, back.ownTeamId, back.enteredAt, 'leagueId' in back, ws.leagueId]));")
        saved = json.dumps(league(ownTeamId="t1", enteredAt="2026-11-28", leagueId="848938"))
        self.assertEqual(node(script, saved), [True, "t1", "2026-11-28", False, "848938"])

    def test_store_ops_keep_the_fields_consistent(self):
        """Marking a team moves "Viewing as" with it; removing that team or clearing the league drops what described it."""
        script = """
const W = require(process.argv[1]); const o = W.ops; const ws = W.normalizeWorkspace(JSON.parse(process.argv[2]));
const keys = w => ({me: w.myTeamId, own: w.ownTeamId === undefined ? "absent" : w.ownTeamId,
  date: w.enteredAt === undefined ? "absent" : w.enteredAt, id: w.leagueId === undefined ? "absent" : w.leagueId});
console.log(JSON.stringify({
  mark: keys(o.setMyTeam(ws, "t2")), unmark: keys(o.setMyTeam(ws, null)), unknown: keys(o.setMyTeam(ws, "nope")),
  removeOwn: keys(o.removeTeam(ws, "t1")), removeOther: keys(o.removeTeam(ws, "t2")), clear: keys(o.clearLeague(ws))}));
"""
        saved = json.dumps(league(ownTeamId="t1", enteredAt="2026-11-28", leagueId="848938"))
        out = node(script, saved)
        self.assertEqual(out["mark"], {"me": "t2", "own": "t2", "date": "2026-11-28", "id": "848938"})
        self.assertEqual(out["unmark"], {"me": None, "own": "absent", "date": "2026-11-28", "id": "848938"})
        self.assertEqual(out["unknown"], {"me": "t2", "own": "t1", "date": "2026-11-28", "id": "848938"})
        self.assertEqual(out["removeOwn"], {"me": "t2", "own": "absent", "date": "2026-11-28", "id": "848938"})
        self.assertEqual(out["removeOther"], {"me": None, "own": "t1", "date": "2026-11-28", "id": "848938"})
        self.assertEqual(out["clear"], {"me": None, "own": "absent", "date": "absent", "id": "absent"})


if __name__ == "__main__":
    unittest.main()
