"""JEG-2149: Qadir Ismail is a TE; public.players still said WR because nothing refreshed the column."""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import canonical_players  # noqa: E402

HEYWARD = {"player_key": 914, "full_name": "Connor Heyward", "position": "RB", "active": True}
ISMAIL = {"player_key": 1721, "full_name": "Qadir Ismail", "position": "WR", "active": True}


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
            code, sb, out = self.run_main("--write")
        self.assertEqual(0, code)
        self.assertIn("::warning title=Player positions not written::1 positions differ", out)
        sb.patch.assert_not_called()

    def test_an_unreadable_roster_does_not_fail_the_refresh(self):
        code, sb, out = self.run_main("--write", roster="Not Found\n")
        self.assertEqual(0, code)
        self.assertIn("::warning title=Player positions not checked", out)
        sb.patch.assert_not_called()

    def test_incomplete_read_from_supabase_does_not_fail_the_refresh(self):
        from http.client import IncompleteRead  # noqa: PLC0415
        import sync_players_position as spp  # noqa: PLC0415
        sb = mock.Mock()
        sb.get_all.side_effect = IncompleteRead(b"")
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {"sbclient": sb}):
            (Path(tmp) / "base.json").write_text(json.dumps(self.BASE), encoding="utf-8")
            (Path(tmp) / "roster.csv").write_text("gsis_id,sleeper_id,position\ng-ismail,12267,TE\n", encoding="utf-8")
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = spp.main(["--base", f"{tmp}/base.json", "--roster", f"{tmp}/roster.csv"])
        self.assertEqual(0, code)
        self.assertIn("::warning title=Player positions not checked", out.getvalue())
        sb.patch.assert_not_called()

    def test_a_truncated_roster_download_does_not_fail_the_refresh(self):
        from http.client import IncompleteRead  # noqa: PLC0415
        import sync_players_position as spp  # noqa: PLC0415
        sb, resp, out = mock.Mock(), mock.MagicMock(), io.StringIO()
        resp.__enter__.return_value.read.side_effect = IncompleteRead(b"gsis_id")
        with mock.patch.dict(sys.modules, {"sbclient": sb}), \
                mock.patch.object(spp.urllib.request, "urlopen", return_value=resp), \
                contextlib.redirect_stdout(out):
            code = spp.main([])
        self.assertEqual(0, code)
        self.assertIn("::warning title=Player positions not checked::IncompleteRead", out.getvalue())
        sb.patch.assert_not_called()

    def test_supabase_500_does_not_fail_the_refresh(self):
        from urllib.error import HTTPError  # noqa: PLC0415
        import sync_players_position as spp  # noqa: PLC0415
        sb = mock.Mock()
        sb.get_all.side_effect = HTTPError("url", 500, "Internal Server Error", {}, None)
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {"sbclient": sb}):
            (Path(tmp) / "base.json").write_text(json.dumps(self.BASE), encoding="utf-8")
            (Path(tmp) / "roster.csv").write_text("gsis_id,sleeper_id,position\ng-ismail,12267,TE\n", encoding="utf-8")
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = spp.main(["--base", f"{tmp}/base.json", "--roster", f"{tmp}/roster.csv"])
        self.assertEqual(0, code)
        self.assertIn("::warning title=Player positions not checked", out.getvalue())
        sb.patch.assert_not_called()

    def test_the_workflow_writes_only_with_the_repository_variable(self):
        text = (ROOT / ".github/workflows/sleeper-identity-refresh.yml").read_text(encoding="utf-8")
        self.assertIn('[ "${GITHUB_REF}" = "refs/heads/main" ] && [ "${PLAYERS_POSITION_SYNC}" = "write" ] '
                      '&& flag="--write"\n          PYTHONPATH=/tmp/gh_shim python3 pipelines/sync_players_position.py $flag',
                      text)

    def test_the_check_cannot_skip_the_players_active_refresh(self):
        """A failed step skips the ones after it, so the check runs after the live write."""
        text = (ROOT / ".github/workflows/sleeper-identity-refresh.yml").read_text(encoding="utf-8")
        self.assertLess(text.index("pipelines/sync_players_active.py $flag"),
                        text.index("pipelines/sync_players_position.py $flag"))


class ProposedMigration(unittest.TestCase):
    def test_it_changes_ismail_only_and_his_name_then_resolves_at_te(self):
        sql = (ROOT / "supabase/migrations/players_position_jeg2149_20261224.sql").read_text(encoding="utf-8")
        body = sql[sql.index("BEGIN;"):sql.index("COMMIT;")]
        self.assertEqual(["1721", "1721"], re.findall(r"player_key = (\d+)", body))
        new = re.search(r"SET position = '([A-Z]+)'", body).group(1)
        for pos, want in (("WR", (None, "position_conflict")), (new, (1721, "ok"))):
            reg = canonical_players.Registry([ISMAIL | {"position": pos}])
            self.assertEqual(want, canonical_players.resolve_with_reason("Qadir Ismail", "TE", registry=reg))


if __name__ == "__main__":
    unittest.main()
