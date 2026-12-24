"""JEG-2149: three tight ends kept an amber hold on the CBS, ESPN and Razzball projections.

- Connor Heyward and Max Bredeson are fullbacks (RB here, at ESPN and at Sleeper) that CBS prints
  in its TE table. That conflict is reviewed: listed by the pulse, not amber, and never stored.
- Qadir Ismail is a TE; public.players still said WR because nothing refreshed the column.
- The log line for an amber hold said "values stripped", though an amber hold keeps the values.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import canonical_players  # noqa: E402
import fidelity_hold as fh  # noqa: E402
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


def pulse_stage(source, rows, players=(HEYWARD, BREDESON, ISMAIL, KELCE)):
    """publisher_vs_stored for `rows` plus Travis Kelce, the one stored player."""
    pub = {"rows": [fp.PubRow("Travis Kelce", "TE", "KC", cells("30.0")),
                    *(fp.PubRow(n, p, "X", cells(v)) for n, p, v in rows)]}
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
                ("a number that could move a value", CBS, [("Connor Heyward", "TE", "10.1")])):
            with self.subTest(label):
                st = pulse_stage(source, rows)
                self.assertEqual("amber", st["status"])
                self.assertEqual([rows[0][0]], [u["name"] for u in st["unresolved"]])

    def test_the_review_lapses_when_our_player_changes(self):
        row = [("Connor Heyward", "TE", "2.1")]
        self.assertEqual(["Connor Heyward"], self.unresolved(CBS, row, players=(HEYWARD | {"position": "WR"}, KELCE)))
        namesake = {"player_key": 9001, "full_name": "Connor Heyward", "position": "WR", "active": True}
        self.assertEqual(["Connor Heyward"], self.unresolved(CBS, row, players=(HEYWARD, namesake, KELCE)))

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


def sleeper(name, pos, team):
    return {"name": name, "pos": pos, "team": team, "active": True, "status": "Active", "last_news": "2026-12-15",
            "depth_chart_position": pos, "depth_chart_order": 4}


def player(row, gsis):
    return row | {"metadata": {"gsis_id": gsis, "team": "OLD"}}


class OutOfDatePositions(unittest.TestCase):
    BASE = {"meta": {"pulled_at": "2026-12-24T09:17:40+00:00"}, "by_sleeper_id": {
        "12267": sleeper("Qadir Ismail", "TE", "CHI"), "8223": sleeper("Velus Jones Jr.", "WR", "SEA"),
        "9489": sleeper("Justin Shorter", "WR", None), "8181": sleeper("Connor Heyward", "RB", "LV")}}
    ROSTER = [{"gsis_id": "g-ismail", "sleeper_id": "12267", "position": "TE"},
              {"gsis_id": "g-velus", "sleeper_id": "8223", "position": "RB"},
              {"gsis_id": "g-shorter", "sleeper_id": "9489", "position": "WR"},
              {"gsis_id": "g-heyward", "sleeper_id": "8181", "position": "RB"}]
    PLAYERS = [player(ISMAIL, "g-ismail"), player(HEYWARD, "g-heyward"),
               player({"player_key": 1011, "full_name": "Velus Jones Jr.", "position": "RB", "active": False}, "g-velus"),
               player({"player_key": 3837, "full_name": "Justin Shorter", "position": "TE", "active": True}, "g-shorter")]

    def plan(self, players=None):
        import sync_players_position as spp  # noqa: PLC0415
        return spp.plan(self.BASE, self.ROSTER, players or self.PLAYERS)

    def test_only_the_position_both_sources_agree_on_changes(self):
        # Velus Jones: Sleeper alone says WR, the NFL roster says RB. Shorter has no team.
        self.assertEqual([(1721, "WR", "TE")], [(r["player_key"], r["from"], r["to"]) for r in self.plan()["change"]])

    def test_a_row_without_the_id_is_never_changed_by_name(self):
        self.assertEqual([], self.plan([ISMAIL | {"metadata": {}}])["change"])

    def test_a_shared_id_or_a_namesake_at_the_new_position_is_skipped(self):
        twin = {"player_key": 9002, "full_name": "Qadir Ismail", "position": "TE", "active": True}
        for other in (player(twin, "g-other"), player(twin | {"full_name": "Someone Else"}, "g-ismail")):
            result = self.plan([self.PLAYERS[0], other])
            self.assertEqual([], result["change"])
            self.assertIn(1721, [r["player_key"] for r in result["skipped"]])

    def run_main(self, *flags, players=None, roster="gsis_id,sleeper_id,position\ng-ismail,12267,TE\n"):
        import sync_players_position as spp  # noqa: PLC0415
        sb = mock.Mock()
        sb.get_all.return_value = players or self.PLAYERS
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {"sbclient": sb}):
            (Path(tmp) / "base.json").write_text(json.dumps(self.BASE), encoding="utf-8")
            (Path(tmp) / "roster.csv").write_text(roster, encoding="utf-8")
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = spp.main(["--base", f"{tmp}/base.json", "--roster", f"{tmp}/roster.csv", *flags])
        return code, sb, out.getvalue()

    def test_dry_run_warns_and_writes_nothing(self):
        code, sb, out = self.run_main()
        self.assertEqual(0, code)
        self.assertIn("::warning title=Player position out of date::1721 Qadir Ismail (CHI): ours WR", out)
        sb.patch.assert_not_called()

    def test_a_write_matches_the_old_position_and_keeps_the_metadata(self):
        _, sb, _ = self.run_main("--write")
        (table, body, params), _ = sb.patch.call_args
        self.assertEqual(("players", "?player_key=eq.1721&position=eq.WR"), (table, params))
        self.assertEqual("TE", body["position"])
        self.assertEqual("g-ismail", body["metadata"]["gsis_id"])
        self.assertEqual("WR", body["metadata"]["position_corrected"]["from"])

    def test_too_many_changes_writes_nothing(self):
        import sync_players_position as spp  # noqa: PLC0415
        with mock.patch.object(spp, "MAX_CHANGES", 0):
            code, sb, _ = self.run_main("--write")
        self.assertEqual(1, code)
        sb.patch.assert_not_called()

    def test_an_unreadable_roster_does_not_fail_the_refresh(self):
        code, sb, out = self.run_main("--write", roster="Not Found\n")
        self.assertEqual(0, code)
        self.assertIn("::warning title=Player positions not checked", out)
        sb.patch.assert_not_called()

    def test_the_workflow_writes_only_with_the_repository_variable(self):
        text = (ROOT / ".github/workflows/sleeper-identity-refresh.yml").read_text(encoding="utf-8")
        self.assertIn('[ "${GITHUB_REF}" = "refs/heads/main" ] && [ "${PLAYERS_POSITION_SYNC}" = "write" ] '
                      '&& flag="--write"\n          PYTHONPATH=/tmp/gh_shim python3 pipelines/sync_players_position.py $flag',
                      text)


class ProposedMigration(unittest.TestCase):
    def test_it_changes_ismail_only_and_his_name_then_resolves_at_te(self):
        sql = (ROOT / "supabase/migrations/players_position_jeg2149_20261224.sql").read_text(encoding="utf-8")
        body = sql[sql.index("BEGIN;"):sql.index("COMMIT;")]
        self.assertEqual(["1721", "1721"], re.findall(r"player_key = (\d+)", body))
        new = re.search(r"SET position = '([A-Z]+)'", body).group(1)
        for pos, want in (("WR", (None, "position_conflict")), (new, (1721, "ok"))):
            reg = canonical_players.Registry([ISMAIL | {"position": pos}])
            self.assertEqual(want, canonical_players.resolve_with_reason("Qadir Ismail", "TE", registry=reg))


class HoldLogLine(unittest.TestCase):
    def line(self, level):
        fixture = {"sources": {"espn": {"espn_snapshot": "2026-12-24", "combos": {"half_12": {"native": {"a": 1}}}}}}
        pulse = {"checked_at": datetime.now(timezone.utc).isoformat(),
                 "holds": {"espn": {"stage": "publisher_vs_stored", "reason": "fidelity: publisher_vs_stored",
                                    "hold_level": level, "measured_site": "2026-12-24", "summary": "1 name"}}}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "pulse.json").write_text(json.dumps(pulse), encoding="utf-8")
            (tmp / "fixture.json").write_text(json.dumps(fixture), encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(fh, "REPO", tmp), mock.patch.object(fh.vc, "FIXTURE_REL", "fixture.json"), \
                    mock.patch.object(fh.vc, "STATUS", tmp / "status.json"), contextlib.redirect_stdout(out):
                fh.cmd_apply(argparse.Namespace(pulse=str(tmp / "pulse.json"), week=16))
            held = json.loads((tmp / "fixture.json").read_text(encoding="utf-8"))["sources"]["espn"]
        self.assertEqual(fixture["sources"]["espn"]["combos"], held["combos"])
        return next(ln for ln in out.getvalue().splitlines() if "Fidelity hold (espn)" in ln)

    def test_an_amber_hold_says_the_values_are_kept(self):
        line = self.line("amber")
        self.assertIn("espn labelled, values kept (amber); 1 name", line)
        self.assertNotIn("stripped", line)

    def test_a_red_hold_keeps_its_text(self):
        self.assertIn("espn held, values stripped (no computation on old data); 1 name", self.line("red"))


if __name__ == "__main__":
    unittest.main()
