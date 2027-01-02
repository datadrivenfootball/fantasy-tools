"""JEG-2149: CBS prints fullbacks Connor Heyward, Max Bredeson and Riley Nowakowski in its TE table (RB here, at ESPN and at Sleeper).

That conflict is reviewed: the pulse lists it, not amber, and the row is still never stored.
Config errors must never silence a hold: a missing/malformed file or a bad entry leaves the row amber.
"""
from __future__ import annotations

import json
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import canonical_players  # noqa: E402
import fidelity_pulse as fp  # noqa: E402

HEYWARD = {"player_key": 914, "full_name": "Connor Heyward", "position": "RB", "active": True}
BREDESON = {"player_key": 2271, "full_name": "Max Bredeson", "position": "RB", "active": True}
NOWAKOWSKI = {"player_key": 3963, "full_name": "Riley Nowakowski", "position": "RB", "active": True}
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

    def test_nowakowski_in_cbs_te_table_is_listed_and_not_amber(self):
        players = (NOWAKOWSKI, KELCE)
        st = pulse_stage(CBS, [("Riley Nowakowski", "TE", "0")], players=players, gp="2")
        self.assertEqual("green", st["status"], st["summary"])
        self.assertEqual(["Riley Nowakowski"], [u["name"] for u in st["reviewed_positions"]])
        for label, source, value in (("another source", "razzball", "0"), ("over 1 point a game", CBS, "2.1")):
            with self.subTest(label):
                self.assertEqual(["Riley Nowakowski"], self.unresolved(
                    source, [("Riley Nowakowski", "TE", value)], players=players, gp="2"))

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


class CommittedFileIsValid(unittest.TestCase):
    """Every entry in the committed file must have all required keys and sane values."""

    def test_every_entry_has_all_required_keys(self):
        import reviewed_positions  # noqa: PLC0415
        required = reviewed_positions._REQUIRED_KEYS
        for entry in json.loads(
                (ROOT / "config" / "reviewed_position_exceptions.json").read_text(encoding="utf-8")
        )["exceptions"]:
            with self.subTest(entry.get("name", entry)):
                self.assertEqual(set(), required - set(entry), f"missing keys in {entry}")

    def test_only_the_players_jeremy_approved(self):
        """Heyward and Bredeson (2026-12-29) and Nowakowski (2027-01-02), at CBS only."""
        data = json.loads(
            (ROOT / "config" / "reviewed_position_exceptions.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            [(CBS, "Connor Heyward"), (CBS, "Max Bredeson"), (CBS, "Riley Nowakowski")],
            sorted((e["source"], e["name"]) for e in data["exceptions"]))


class ConfigErrorsNeverSilenceAHold(unittest.TestCase):
    """When the config file is broken, unresolved rows stay unresolved and red stays red."""

    def _heyward_row(self):
        return {"name": "Connor Heyward", "pos": "TE", "reason": "position_conflict",
                "gp": "3", "values": {"std|1": "2.1"}}

    def _split(self, entries_or_path, row=None):
        """Call reviewed_positions.split() with a mock registry (one active Heyward at RB)."""
        import reviewed_positions  # noqa: PLC0415
        reg = canonical_players.Registry([HEYWARD])
        row = row or self._heyward_row()
        if isinstance(entries_or_path, Path):
            with mock.patch.object(reviewed_positions, "PATH", entries_or_path):
                return reviewed_positions.split(CBS, [row], reg)
        return reviewed_positions.split(CBS, [row], reg, entries=entries_or_path)

    # --- load() path errors ---

    def test_missing_file_means_no_exceptions(self):
        import reviewed_positions  # noqa: PLC0415
        with mock.patch.object(reviewed_positions, "PATH", Path("/no/such/file.json")):
            still, reviewed = reviewed_positions.split(CBS, [self._heyward_row()],
                                                       canonical_players.Registry([HEYWARD]))
        self.assertEqual(1, len(still))
        self.assertEqual([], reviewed)

    def test_invalid_json_means_no_exceptions(self):
        import tempfile, reviewed_positions  # noqa: PLC0415,E401
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
            f.write("not json {{{")
            bad = Path(f.name)
        still, reviewed = self._split(bad)
        self.assertEqual(1, len(still))
        self.assertEqual([], reviewed)

    def test_wrong_top_level_type_means_no_exceptions(self):
        import tempfile, reviewed_positions  # noqa: PLC0415,E401
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
            f.write('["not", "a", "dict"]')
            bad = Path(f.name)
        still, reviewed = self._split(bad)
        self.assertEqual(1, len(still))
        self.assertEqual([], reviewed)

    def test_entry_missing_each_required_key_is_skipped(self):
        import reviewed_positions  # noqa: PLC0415
        required = reviewed_positions._REQUIRED_KEYS
        good_entry = {"source": "cbsros", "name": "Connor Heyward", "listed_position": "TE",
                      "player_key": 914, "our_position": "RB", "max_points_per_game": 1.0}
        for missing_key in sorted(required):
            with self.subTest(missing_key=missing_key):
                bad_entry = {k: v for k, v in good_entry.items() if k != missing_key}
                still, reviewed = self._split([bad_entry])
                self.assertEqual(1, len(still), f"row was wrongly reviewed when {missing_key!r} was missing")
                self.assertEqual([], reviewed)

    # --- config error must not move a row from unresolved to reviewed ---

    def _stage_with_heyward(self, entries_path):
        """stage_projection_publisher with Heyward in the publisher rows and a broken config."""
        import reviewed_positions  # noqa: PLC0415
        with mock.patch.object(reviewed_positions, "PATH", entries_path):
            st = pulse_stage(CBS, [("Connor Heyward", "TE", "2.1")])
        return st

    def test_broken_config_does_not_move_heyward_to_reviewed_file_missing(self):
        st = self._stage_with_heyward(Path("/no/such/file.json"))
        self.assertNotEqual("green", st["status"], "broken config must not green-light a conflict")
        self.assertEqual(["Connor Heyward"], [u["name"] for u in st.get("unresolved", [])],
                         "Heyward must stay in unresolved, not reviewed")
        self.assertEqual([], st.get("reviewed_positions", []))

    def test_broken_config_does_not_move_heyward_to_reviewed_bad_json(self):
        import tempfile  # noqa: PLC0415
        with tempfile.NamedTemporaryFile(suffix=".json", mode="w", delete=False) as f:
            f.write("not json at all")
            bad = Path(f.name)
        st = self._stage_with_heyward(bad)
        self.assertNotEqual("green", st["status"], "broken config must not green-light a conflict")
        self.assertEqual(["Connor Heyward"], [u["name"] for u in st.get("unresolved", [])],
                         "Heyward must stay in unresolved, not reviewed")
        self.assertEqual([], st.get("reviewed_positions", []))


if __name__ == "__main__":
    unittest.main()
