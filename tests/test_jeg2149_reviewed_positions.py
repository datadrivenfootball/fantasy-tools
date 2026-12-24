"""JEG-2149: CBS prints fullbacks Connor Heyward and Max Bredeson in its TE table (RB here, at ESPN and at Sleeper).

That conflict is reviewed: the pulse lists it, not amber, and the row is still never stored.
"""
from __future__ import annotations

import json
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import canonical_players  # noqa: E402
import fidelity_pulse as fp  # noqa: E402

HEYWARD = {"player_key": 914, "full_name": "Connor Heyward", "position": "RB", "active": True}
BREDESON = {"player_key": 2271, "full_name": "Max Bredeson", "position": "RB", "active": True}
ISMAIL = {"player_key": 1721, "full_name": "Qadir Ismail", "position": "WR", "active": True}
KELCE = {"player_key": 7, "full_name": "Travis Kelce", "position": "TE", "active": True}
NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
CBS = "cbsros"
# The pinned copy: a later change at Sleeper must not fail the deploy gate (sync_players_position.py warns).
SLEEPER = ROOT / "tests" / "data-snapshot" / "inputs" / "sleeper_identity_base.json"


def cells(value):
    return {"std|1": value, "half|1": value, "full|1": value}


def pulse_stage(source, rows, players=(HEYWARD, BREDESON, ISMAIL, KELCE), gp="3"):
    """publisher_vs_stored for `rows` plus Travis Kelce, the one stored player."""
    pub = {"rows": [fp.PubRow("Travis Kelce", "TE", "KC", cells("30.0")),
                    *(fp.PubRow(n, p, "X", cells(v), gp) for n, p, v in rows)]}
    mod = types.SimpleNamespace(stored_publisher_values=lambda r: r["cells"])
    stored = [{"player_key": 7, "cells": {g: 30.0 for g in cells("")}}]
    st, _ = fp.stage_projection_publisher(
        source, mod, pub, stored, "2026-12-24", NOW, fp.Identity(canonical_players.Registry(list(players))),
        NOW, frozenset(), None)
    return st


class ReviewedPositionConflicts(unittest.TestCase):
    def unresolved(self, source, rows, **kw):
        return [u["name"] for u in pulse_stage(source, rows, **kw)["unresolved"]]

    def test_the_two_fullbacks_in_cbs_te_table_are_listed_and_not_amber(self):
        st = pulse_stage(CBS, [("Connor Heyward", "TE", "2.1"), ("Max Bredeson", "TE", "0")])
        self.assertEqual("green", st["status"], st["summary"])
        self.assertEqual([], st["unresolved"])
        self.assertEqual(["Connor Heyward", "Max Bredeson"], [u["name"] for u in st["reviewed_positions"]])
        self.assertEqual(2, st["counts"]["reviewed_positions"])
        self.assertIn("Connor Heyward, Max Bredeson", st["summary"])
        self.assertIsNone(fp.hold_decision({"stages": {"publisher_vs_stored": st}}, "x", None, NOW))

    def test_any_other_conflict_is_still_amber(self):
        for label, source, rows in (
                ("another player", CBS, [("Qadir Ismail", "TE", "1.2")]),
                ("another source", "razzball", [("Connor Heyward", "TE", "2.1")]),
                ("another listed position", CBS, [("Connor Heyward", "WR", "2.1")]),
                ("an unknown name", CBS, [("Connor Heywood", "TE", "2.1")]),
                ("over 1 point a game", CBS, [("Connor Heyward", "TE", "3.1")])):
            with self.subTest(label):
                st = pulse_stage(source, rows)
                self.assertEqual("amber", st["status"])
                self.assertEqual([rows[0][0]], [u["name"] for u in st["unresolved"]])

    def test_the_review_lapses_when_our_player_changes(self):
        row = [("Connor Heyward", "TE", "2.1")]
        self.assertEqual(["Connor Heyward"], self.unresolved(CBS, row, players=(HEYWARD | {"position": "WR"}, KELCE)))
        namesake = {"player_key": 9001, "full_name": "Connor Heyward", "position": "WR", "active": True}
        self.assertEqual(["Connor Heyward"], self.unresolved(CBS, row, players=(HEYWARD, namesake, KELCE)))

    def test_the_limit_is_per_game_so_it_does_not_loosen_as_games_run_out(self):
        row = [("Connor Heyward", "TE", "2.1")]
        self.assertEqual([], self.unresolved(CBS, row, gp="3"))
        self.assertEqual(["Connor Heyward"], self.unresolved(CBS, row, gp="1"))
        self.assertEqual(["Connor Heyward"], self.unresolved(CBS, row, gp=None))

    def test_the_cbs_page_reader_passes_the_games_on(self):
        from fidelity_sources import cbsros  # noqa: PLC0415
        page = ("<h4>Tight Ends</h4><table><tr><th>Player</th><th>gp</th><th>rec</th><th>fpts</th></tr>"
                "<tr><td>C. Heyward TE LV Connor Heyward TE LV</td><td>3</td><td>2</td><td>0.1</td></tr></table>")
        rows, notes = cbsros.parse_position_page("TE", page)
        self.assertEqual([("Connor Heyward", "3")], [(r.name, r.gp) for r in rows], notes)

    def test_the_resolver_still_refuses_them(self):
        reg = canonical_players.Registry([HEYWARD, BREDESON])
        for p in (HEYWARD, BREDESON):
            self.assertEqual((None, "position_conflict"),
                             canonical_players.resolve_with_reason(p["full_name"], "TE", registry=reg))

    def test_every_entry_uses_sleepers_position(self):
        import reviewed_positions  # noqa: PLC0415
        base = json.loads(SLEEPER.read_text(encoding="utf-8"))
        for e in reviewed_positions.load():
            with self.subTest(e["name"]):
                ids = base["by_name"][e["name"].lower()]
                self.assertEqual(1, len(ids))
                self.assertEqual(e["our_position"], base["by_sleeper_id"][ids[0]]["pos"])
                self.assertNotEqual(e["our_position"], e["listed_position"])


if __name__ == "__main__":
    unittest.main()
