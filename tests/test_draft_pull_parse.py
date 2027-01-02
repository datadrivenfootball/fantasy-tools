"""Draft tool daily pull parsers (JEG-1667): supabase/functions/draft-pull/parse.js.

Synthetic pages only (no third-party content in the repo). The parsers must
keep the season the source states and fail closed on another season, another
format, or a short table, so 2026 data is never labeled anything else.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]


def _node():
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    return node


def _run(js):
    code = ("import * as P from './supabase/functions/draft-pull/parse.js';"
            "const out = (() => { try { return {ok: " + js + "}; } catch (e) { return {error: String(e.message)}; } })();"
            "process.stdout.write(JSON.stringify(out));")
    res = subprocess.run([_node(), "--input-type=module", "-e", code], capture_output=True, text=True,
                         check=True, cwd=ROOT)
    return json.loads(res.stdout)


def _page(year=2026, scoring="STD", n=160, rtype="draft"):
    players = [{"player_id": i, "player_name": f"Player {i}", "player_position_id": "RB", "player_team_id": "DET",
                "player_bye_week": "6", "rank_ecr": i, "pos_rank": f"RB{i}", "tier": 1, "rank_std": "1.5"}
               for i in range(1, n + 1)]
    d = {"year": str(year), "scoring": scoring, "ranking_type_name": rtype, "last_updated_ts": 1788999551,
         "note": "brace } and quote \" inside a string", "players": players}
    return "<script>var ecrData = " + json.dumps(d) + ";\nvar other = {};</script>"


class FantasyProsEcr(unittest.TestCase):
    def test_parses_rows_with_stated_season(self):
        out = _run(f"P.parseFpEcr({json.dumps(_page())}, 'STD', 2026)")["ok"]
        self.assertEqual(out["season"], 2026)
        self.assertEqual(len(out["rows"]), 160)
        row = out["rows"][0]
        self.assertEqual((row["season"], row["scoring"], row["rank_overall"], row["bye"]), (2026, "STD", 1, 6))
        self.assertEqual(out["sourceUpdatedAt"], "2026-09-10T00:19:11.000Z")

    def test_fails_closed(self):
        for page, why in ((_page(year=2027), "season 2027"), (_page(scoring="PPR"), "scoring PPR"),
                          (_page(n=20), "only 20"), (_page(rtype="weekly"), "ranking type weekly"),
                          ("<html></html>", "ecrData not found")):
            out = _run(f"P.parseFpEcr({json.dumps(page)}, 'STD', 2026)")
            self.assertIn(why, out.get("error", ""), why)


class Espn(unittest.TestCase):
    def test_two_formats_per_player(self):
        players = [{"player": {"id": i, "fullName": f"P{i}", "defaultPositionId": 3, "proTeamId": 8,
                               "draftRanksByRankType": {"STANDARD": {"rank": i, "auctionValue": 40},
                                                        "PPR": {"rank": i, "auctionValue": 42}},
                               "ownership": {"auctionValueAverage": 38.5, "averageDraftPosition": 12.1}}}
                   for i in range(1, 161)]
        out = _run(f"P.parseEspn({json.dumps({'players': players})}, 2026)")["ok"]
        self.assertEqual(len(out["rows"]), 320)
        std = [r for r in out["rows"] if r["scoring"] == "STD"][0]
        self.assertEqual((std["season"], std["dollars"], std["aav"], std["team"], std["pos"]), (2026, 40, 38.5, "DET", "WR"))

    def test_short_list_fails(self):
        self.assertIn("only", _run("P.parseEspn({players: []}, 2026)")["error"])


def _ffc(kind="Half-PPR", teams=12, start="2026-09-08", end="2026-09-13", n=120, status="Success"):
    players = [{"player_id": i, "name": f"Player {i}", "position": "RB", "team": "DET", "adp": i + 0.4,
                "times_drafted": 47, "high": max(1, i - 3), "low": i + 5, "stdev": 2.5, "bye": 6} for i in range(1, n + 1)]
    return {"status": status, "players": players,
            "meta": {"type": kind, "teams": teams, "rounds": 15, "total_drafts": 357, "start_date": start, "end_date": end}}


class FfcAdp(unittest.TestCase):
    """JEG-2156: Fantasy Football Calculator average draft position."""

    def test_rows_carry_adp_spread_dates_and_credit(self):
        doc = _ffc()
        doc["players"][1].update(position="PK", team="FA")
        doc["players"][2].update(position="DEF")
        doc["players"][3].update(position="LB")  # not a position the draft tool uses
        doc["players"][4].update(adp=None)
        out = _run(f"P.parseFfcAdp({json.dumps(doc)}, 'HALF', 2026)")["ok"]
        self.assertEqual((len(out["rows"]), out["drafts"], out["sourceUpdatedAt"]), (118, 357, "2026-09-13T00:00:00.000Z"))
        self.assertEqual(out["rows"][0], {
            "source": "ffc_adp", "credit": "ADP: Fantasy Football Calculator (fantasyfootballcalculator.com)",
            "season": 2026, "scoring": "HALF", "teams": 12, "source_player_id": "1", "player_name": "Player 1",
            "pos": "RB", "team": "DET", "bye": 6, "adp": 1.4, "adp_sd": 2.5, "pick_high": 1, "pick_low": 6,
            "times_drafted": 47, "drafts_from": "2026-09-08", "drafts_to": "2026-09-13"})
        self.assertEqual([(r["pos"], r["team"]) for r in out["rows"][1:3]], [("K", None), ("DST", "DET")])

    def test_fails_closed(self):
        for doc, scoring, why in (
                (_ffc(start="2025-09-01", end="2025-09-07"), "HALF", "expected season 2026"),
                (_ffc(start="2025-12-30", end="2026-01-02"), "HALF", "expected season 2026"),
                (_ffc(start=None, end=None), "HALF", "expected season 2026"),
                (_ffc(kind="PPR"), "HALF", "format PPR, expected Half-PPR"),
                (_ffc(teams=10), "HALF", "10 teams, expected 12"), (_ffc(n=20), "HALF", "only 20"),
                (_ffc(status="Error"), "HALF", "status Error"), (None, "HALF", "status null"),
                (_ffc(), "TWO_QB", "unknown scoring")):
            with self.subTest(why=why):
                self.assertIn(why, _run(f"P.parseFfcAdp({json.dumps(doc)}, '{scoring}', 2026)").get("error", ""))

    def _pull(self, docs):
        js = ("import * as P from './supabase/functions/draft-pull/parse.js';"
              f"const docs = {json.dumps(docs)}, asked = [], waits = [];"
              "const get = async (u) => { asked.push(u); return docs[/adp\\/([a-z-]+)/.exec(u)[1]]; };"
              "P.pullFfcAdp(get, async (ms) => { waits.push(ms); }, 2026).then((r) => ({ ok: { n: r.rows.length, detail: r.detail, at: r.sourceUpdatedAt } }),"
              " (e) => ({ error: e.message })).then((o) => process.stdout.write(JSON.stringify({ ...o, asked, waits })));")
        res = subprocess.run([_node(), "--input-type=module", "-e", js], capture_output=True, text=True, check=True, cwd=ROOT)
        return json.loads(res.stdout)

    def test_pull_takes_three_formats_or_nothing(self):
        docs = {"standard": _ffc("Non-PPR"), "half-ppr": _ffc(), "ppr": _ffc("PPR", end="2026-09-15")}
        out = self._pull(docs)
        self.assertEqual((out["ok"]["n"], out["ok"]["at"]), (360, "2026-09-15T00:00:00.000Z"))
        self.assertEqual(out["ok"]["detail"], {"drafts": {"STD": 357, "HALF": 357, "PPR": 357}})
        self.assertEqual(len(out["asked"]), 3)
        self.assertEqual(len(out["waits"]), 2)  # a pause between requests
        docs["ppr"] = _ffc("PPR", n=5)
        self.assertIn("only 5", self._pull(docs)["error"])


class AdpMigration(unittest.TestCase):
    """The ADP table is new objects only, read-only to the public, with a rollback."""

    def test_new_objects_only(self):
        sql = (ROOT / "supabase/migrations/draft_adp_20261224.sql").read_text()
        code = "\n".join(line.split("--")[0] for line in sql.splitlines()).lower()
        self.assertIn("create table if not exists public.draft_adp (", code)
        self.assertIn("enable row level security", code)
        for word in ("drop table", "drop view", "drop constraint", "draft_market_values", "draft_pulls", "cron.", "grant all", "grant insert"):
            self.assertNotIn(word, code)
        cols = set(re.findall(r"^  (\w+) (?:date|text|integer|numeric|timestamptz)", code, re.M)) - {"pull_date", "pulled_at"}
        row = _run(f"P.parseFfcAdp({json.dumps(_ffc())}, 'HALF', 2026)")["ok"]["rows"][0]
        self.assertEqual(cols, set(row))  # what the pull writes is what the table holds

    def test_rollback_drops_only_the_new_objects(self):
        sql = (ROOT / "supabase/rollbacks/draft_adp_20261224.sql").read_text()
        self.assertEqual(re.findall(r"^drop (\w+) if exists public\.(\w+);", sql, re.M), [("view", "draft_adp_latest"), ("table", "draft_adp")])


if __name__ == "__main__":
    unittest.main()
