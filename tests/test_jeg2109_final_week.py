"""JEG-2109, PR 2 (Jeremy, 2026-12-26, "B"): "Thursday's kickoff, for everyone. It's one moment for all players, but it
ignores any news from Friday on."

The end of the 2026 season, with every clock injected and every save made up here.

  Week 17 = Tuesday 2026-12-29 to Monday 2027-01-04. Its first game is Thursday 20:15 New York (19:15 Central): the cutoff.
  Until then the site follows the newest save. From then on it keeps the last save made before it, whatever date a source
  prints on a later one, and the first build after it says "Final".

Every save has its own numbers, so a value also says which save it came from. No network, no Supabase, no dist. Node for
the page's own functions.
"""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
for p in (REPO, REPO / "pipelines", REPO / "pipelines" / "lib"):
    sys.path.insert(0, str(p))

import build_values_explainer  # noqa: E402
import build_week_history as history  # noqa: E402
import check_espn_bake_csv as csv_check  # noqa: E402
import check_reference_freshness as reference_freshness  # noqa: E402
import check_source_vintage as vintage  # noqa: E402
import derive_lineup_parameters as lineup  # noqa: E402
import fidelity_hold as hold_step  # noqa: E402
import fidelity_pulse as fp  # noqa: E402
import games_remaining as gr  # noqa: E402
import import_supabase_references as importer  # noqa: E402
import monitor_alerts  # noqa: E402
import nfl_week  # noqa: E402
import projection_identity as identity  # noqa: E402
import record_bake_stale_fallback as fallback  # noqa: E402
import source_lateness  # noqa: E402
import verify_import_health as health  # noqa: E402
import week_state  # noqa: E402
from lib import final_week  # noqa: E402
from tests.test_egress_trims_jeg793 import Backend  # noqa: E402
from tests.test_jeg2109_week17_cap import pull, run_pull  # noqa: E402

CT = ZoneInfo("America/Chicago")
at = lambda y, m, d, h=12, mi=0: datetime(y, m, d, h, mi, tzinfo=CT)  # noqa: E731
CUTOFF = at(2026, 12, 31, 19, 15)
BEFORE, THU_NIGHT = at(2026, 12, 31, 19, 14), at(2026, 12, 31, 21, 40)     # the last minute, and the first build after it
SUNDAY, SUN_NIGHT = at(2027, 1, 3, 10), at(2027, 1, 3, 22)
TUESDAY = at(2027, 1, 5, 9)
AFTER = at(2027, 1, 13, 9)                  # Week 18 and the season are over

# player key -> (name, position, team).
MEN = {1: ("Bal One", "RB", "BAL"), 2: ("Bal Two", "WR", "BAL"), 3: ("Bal Three", "WR", "BAL"), 4: ("Bal Four", "TE", "BAL"),
       11: ("Det One", "RB", "DET"), 12: ("Det Two", "WR", "DET"), 13: ("Det Three", "WR", "DET"),
       21: ("Hou One", "RB", "HOU"), 22: ("Hou Two", "WR", "HOU"), 23: ("Hou Three", "WR", "HOU")}
game = lambda day, time, as_of="2026-12-31T13:31:01+00:00": {  # noqa: E731
    "season": 2026, "week": 17, "game_type": "REG", "as_of": as_of, "gameday": day, "gametime": time}
SCHEDULE = [game("2026-12-31", "20:15"), *[game("2027-01-03", "13:00")] * 14, game("2027-01-04", "20:15")]
# (printed date, saved at (UTC)). The number of the save in this list is in its rates (rate()). CBS overwrites one date all
# day, so Thursday 21:26 Central lands on the rows of 17:26. Razzball saves an old date again days later.
CBS = [("2026-12-28", "2026-12-28T15:26:00+00:00"),
       ("2026-12-31", "2026-12-31T15:26:00+00:00"),
       ("2026-12-31", "2026-12-31T23:26:00+00:00"),      # 2: 17:26 Central, the last one before the cutoff
       ("2026-12-31", "2027-01-01T03:26:00+00:00"),      # 3: 21:26, the same date
       ("2027-01-03", "2027-01-03T15:26:00+00:00"),
       ("2027-01-05", "2027-01-05T15:26:00+00:00"),
       ("2027-01-12", "2027-01-12T15:26:00+00:00")]
RAZZBALL = [("2026-12-28", "2026-12-28T15:26:00+00:00"),
            ("2026-12-29", "2026-12-30T15:26:00+00:00"),
            ("2026-12-30", "2026-12-31T23:26:00+00:00"),  # 2
            ("2026-12-30", "2027-01-02T15:26:00+00:00"),  # 3: Wednesday's date, saved on Saturday
            ("2027-01-02", "2027-01-04T07:26:00+00:00"),
            ("2027-01-06", "2027-01-06T15:26:00+00:00")]
SAVES = {"cbsros": CBS, "razzball": RAZZBALL}
LAST = 2                                                 # the save both end the season on
rate = lambda key, save: round(20.0 + key + save / 10, 1)  # noqa: E731
want = lambda save=LAST: {k: rate(k, save) for k in MEN}  # noqa: E731
BUILDS = (at(2026, 12, 29, 10), at(2026, 12, 31, 10), at(2026, 12, 31, 18))
LATER = (THU_NIGHT, at(2027, 1, 1, 10), SUNDAY, SUN_NIGHT, TUESDAY, at(2027, 1, 6, 12), AFTER)


class Clock(unittest.TestCase):
    def setUp(self):
        self.addCleanup(nfl_week.set_clock, None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = self.dir / "rows.json"
        self.men = dict(MEN)
        self.schedule = SCHEDULE

    def clock(self, moment):
        nfl_week.set_clock(moment)

    def store(self, source, moment, saves=None):
        """The table as the saves up to `moment` left it: one row per player and printed date."""
        table = {"cbsros": ("cbs_snapshot_date", "gp"), "razzball": ("razzball_snapshot_date", "games_reported")}[source]
        rows = {}
        for n, (day, saved) in enumerate(saves or SAVES[source]):
            if datetime.fromisoformat(saved) > moment:
                continue
            if source == "cbsros":
                rows = {k: r for k, r in rows.items() if k[0] != day}
            for k, (name, pos, team) in self.men.items():
                r, games = rate(k, n), 2.0
                rows[day, k] = {"id": f"{day}-{k:03d}", "player_key": k, "player_norm": name.lower(), "pos": pos, "team": team,
                                "week": 2, table[0]: day, "source_content_date": day, table[1]: games, "receptions": 0,
                                "pulled_at": saved, "created_at": saved, "_written_at": saved, "raw_stats": None, "health": None,
                                **{f"per_game_{s}": r for s in ("standard", "half_ppr", "ppr")},
                                **{f"ros_{s}": r * games for s in ("standard", "half_ppr", "ppr")}}
        return list(rows.values())

    def tables(self, moment, **saves):
        return {"cbs_ros_projections": self.store("cbsros", moment, saves.get("cbsros")),
                "razzball_projections": self.store("razzball", moment, saves.get("razzball")),
                final_week.SCHEDULE_TABLE: self.schedule}

    def build(self, source, moment, saves=None, tables=None):
        """One build's import of a source: its snapshot. The kept copy is saved, as a build that succeeds commits it."""
        self.clock(moment)
        with mock.patch.multiple(importer, fetch_supabase_rows=Backend(tables or self.tables(moment, **({source: saves} if saves else {}))),
                                 fetch_player_names=lambda ks: {k: self.men[k][0] for k in ks},
                                 fetch_player_positions=lambda ks: {k: self.men[k][1] for k in ks},
                                 fixture_pos_team=lambda: {k: (v[1], v[2]) for k, v in self.men.items()}), \
                tempfile.TemporaryDirectory() as out:
            got = importer.import_source(source, output_dir=Path(out), final=final_week.FinalWeek(self.path))
            return json.loads(Path(got["snapshot_path"]).read_text())

    def week(self, source, saves=None):
        """Every build before the cutoff; the last one's snapshot."""
        for moment in BUILDS:
            got = self.build(source, moment, saves)
        return got


def rates(snapshot):
    return {r["player_key"]: r.get("per_game_half_ppr", r.get("rz_half_ppr_ppg")) for r in snapshot["rows"]}


class Cutoff(Clock):
    def test_it_is_the_first_kickoff_and_one_moment_for_all(self):
        self.assertEqual((final_week.week_start(), final_week.usual_kickoff()), (date(2026, 12, 29), CUTOFF))
        for moment, final in ((BEFORE, False), (CUTOFF, True), *((m, True) for m in LATER)):
            self.clock(moment)
            self.assertEqual(final_week.is_final(), final, moment)
            self.assertEqual(final_week.final_weeks(), {s: 17 for s in final_week.PROJECTIONS} if final else {})

    def follow(self, moment, schedule):
        final = final_week.FinalWeek(self.path, now=moment)
        final.follow_schedule(schedule if callable(schedule) else lambda table, query: schedule)
        final.save()
        return final_week.FinalWeek(self.path, now=moment).cutoff

    def test_it_follows_a_moved_game_until_the_old_kickoff_has_passed(self):
        moved = lambda day, time: [game(day, time), *SCHEDULE[1:]]  # noqa: E731
        noon = at(2026, 12, 31, 12)
        self.assertEqual(self.follow(at(2026, 12, 29, 10), SCHEDULE), CUTOFF)
        self.assertEqual(self.follow(noon, moved("2026-12-31", "16:30")), at(2026, 12, 31, 15, 30))     # earlier
        self.assertEqual(self.follow(noon, moved("2027-01-01", "20:15")), at(2027, 1, 1, 19, 15))       # a day later
        self.assertEqual(self.follow(noon, moved("2027-01-05", "20:15")), at(2027, 1, 3, 12))           # another game is first
        self.assertEqual(self.follow(noon, SCHEDULE), CUTOFF)
        # Postponed that evening: the schedule we read says so on Friday morning. The values have stopped, and stay so.
        for moment in (CUTOFF, at(2027, 1, 1, 10), AFTER):
            self.assertEqual(self.follow(moment, moved("2027-01-08", "20:15")), CUTOFF)

    def test_without_a_whole_schedule_the_last_kickoff_read_stands_and_then_thursdays(self):
        def down(table, query):
            raise OSError("no route")
        noon, bad = at(2026, 12, 31, 12), (down, [], SCHEDULE[1:], [game(None, None), *SCHEDULE[1:]])
        for schedule in bad:
            self.assertEqual(self.follow(noon, schedule), CUTOFF)
        early = [game("2026-12-31", "16:30"), *SCHEDULE[1:]]
        self.follow(noon, early)
        for schedule in bad:
            self.assertEqual(self.follow(noon, schedule), at(2026, 12, 31, 15, 30))
        # Two captures: the newest one counts. A game day without a time: that day's first slot, never too late.
        old = [game("2026-12-31", "20:15", "2026-12-30T13:31:01+00:00"), *[game("2027-01-03", "13:00", "2026-12-30T13:31:01+00:00")] * 15]
        self.assertEqual(final_week.first_kickoff(early + old), at(2026, 12, 31, 15, 30))
        self.assertEqual(final_week.first_kickoff([game("2026-12-31", None), *SCHEDULE[1:]]), at(2026, 12, 31, 8, 30))

    def test_a_moved_game_moves_the_values_and_the_page(self):
        self.schedule = [game("2027-01-01", "20:15"), *SCHEDULE[1:]]
        for moment in (*BUILDS, THU_NIGHT):
            got = self.build("cbsros", moment)
        self.assertEqual(rates(got), want(3))                                      # Thursday 21:26 is before Friday's kickoff
        self.assertEqual(rates(self.build("cbsros", SUNDAY)), want(3))
        with mock.patch.object(final_week, "STATE_PATH", self.path):
            self.clock(THU_NIGHT)
            self.assertFalse(final_week.is_final())
            self.assertIn("FINAL_AT = '2027-01-02T01:15:00Z'", final_week.page_text(SITE))
        self.clock(AFTER)
        self.assertEqual(final_week.page_text(SITE), SITE)                         # as scheduled: published as it is written

    def test_moving_the_calendar_to_the_next_season_ends_it(self):
        self.clock(at(2027, 9, 14))
        self.assertTrue(final_week.is_final())
        with mock.patch.multiple(nfl_week, SEASON=2027, CONTENT_WEEK_1_START=date(2027, 9, 7)):
            self.assertFalse(final_week.is_final())
            self.assertFalse(final_week.FinalWeek(self.path).active)
            self.assertEqual(week_state.season_end(), {})   # the config is the 2026 season's

    def test_the_config_names_the_same_week_and_sources(self):
        ends = week_state.season_end()
        self.assertEqual({s: ends.get(s) for s in final_week.PROJECTIONS},
                         {s: gr.LAST_COUNTED_WEEK for s in final_week.PROJECTIONS})


class Imports(Clock):
    """CBS and Razzball: which save a build uses."""

    def test_before_week_17_nothing_is_read_or_kept(self):
        tabs = self.tables(at(2026, 12, 28, 18))
        del tabs[final_week.SCHEDULE_TABLE]
        for source in SAVES:
            self.assertEqual(rates(self.build(source, at(2026, 12, 28, 18), tables=tabs)), want(0))
        self.assertFalse(self.path.exists())

    def test_every_build_follows_the_newest_save_up_to_the_cutoff_and_none_after_it(self):
        for source in SAVES:
            self.path.unlink(missing_ok=True)
            self.assertEqual([rates(self.build(source, m)) for m in (*BUILDS, BEFORE)], [want(0), want(1), want(2), want(2)])
            last = self.build(source, BEFORE)
            for moment in (CUTOFF, *LATER, THU_NIGHT):
                self.assertEqual(self.build(source, moment), last, (source, moment))

    def test_a_late_save_with_an_early_date_is_judged_by_when_it_was_saved(self):
        # Thursday 21:26 wrote over CBS's Thursday rows; Razzball's Wednesday date came again on Saturday.
        table = {(r["player_key"]): r["per_game_ppr"] for r in self.store("cbsros", THU_NIGHT) if r["cbs_snapshot_date"] == "2026-12-31"}
        self.assertEqual(table, want(3))
        self.week("cbsros")
        self.assertEqual(rates(self.build("cbsros", THU_NIGHT)), want(2))
        self.week("razzball")
        self.assertEqual(rates(self.build("razzball", SUNDAY)), want(2))

    def test_the_last_save_before_the_cutoff_counts_when_its_own_build_failed(self):
        # No build after the 17:26 save. Still in the table at 19:40: used. Written over by 21:26: the last build's stay.
        for moment, save in ((at(2026, 12, 31, 19, 40), 2), (THU_NIGHT, 1)):
            self.path.unlink(missing_ok=True)
            self.build("cbsros", BUILDS[1])
            for later in (moment, *LATER):
                self.assertEqual(rates(self.build("cbsros", later)), want(save), later)

    def test_after_the_first_build_nothing_but_the_kept_copy_is_read(self):
        def read(*a, **k):
            raise AssertionError("read after the cutoff")
        self.week("razzball")
        last, kept = self.build("razzball", THU_NIGHT), self.path.read_bytes()
        self.men[1] = ("Bal One", "WR", "FA")                                      # cut, and another position
        for moment in LATER:
            self.clock(moment)
            with mock.patch.object(importer, "fetch_supabase_rows", read), tempfile.TemporaryDirectory() as out:
                got = importer.import_source("razzball", output_dir=Path(out), final=final_week.FinalWeek(self.path))
                self.assertEqual(json.loads(Path(got["snapshot_path"]).read_text()), last)
            self.assertEqual(self.path.read_bytes(), kept)

    def test_a_save_the_last_build_already_used_is_not_read_again(self):
        # The same rows after a roster change would give another snapshot, a bake, and moved values.
        for source, moment in (("cbsros", at(2026, 12, 31, 19, 40)), ("razzball", THU_NIGHT)):
            last = self.build(source, BEFORE)
            self.men[1] = ("Bal One", "WR", "FA")
            self.assertEqual(self.build(source, moment), last, source)
            self.men[1] = MEN[1]

    def test_no_copy_from_before_the_cutoff_stops_the_import(self):
        with self.assertRaisesRegex(SystemExit, "no cbsros copy from before"):
            self.build("cbsros", SUNDAY)
        self.assertFalse(self.path.exists())

    def test_a_copy_corrected_by_hand_is_used_and_asks_for_a_bake(self):
        self.week("cbsros")
        first = self.build("cbsros", THU_NIGHT)
        doc = json.loads(self.path.read_text())
        doc["sources"]["cbsros"]["snapshot"]["rows"][0]["per_game_half_ppr"] = 7.5
        self.path.write_text(json.dumps(doc))
        got = self.build("cbsros", SUNDAY)
        self.assertEqual(got["rows"][0]["per_game_half_ppr"], 7.5)
        self.assertNotEqual(identity.snapshot_doc_id(got), identity.snapshot_doc_id(first))


class Bake(Clock):
    """projection_identity.decide: which ESPN CSV, and whether players.json is baked again."""

    def csv(self, name, value, day="2026-12-31"):
        path = self.dir / name
        with path.open("w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["player", "player_norm", "pos", "team", "ros_half_ppr", "weeks_covered", "espn_snapshot_date"])
            w.writerows([n, n.lower(), p, t, value + k, "17-17", day] for k, (n, p, t) in MEN.items())
        return path

    def decide(self, moment, new, committed, pulled, force="true"):
        self.clock(moment)
        snapshots = {}
        for s in SAVES:
            snapshots[s] = self.dir / f"{s}.json"
            snapshots[s].write_text(json.dumps({"vintage_date": "2026-12-31", "rows": [{"player_key": 1}]}))
        players, out = self.dir / "players.json", self.dir / "github_output"
        players.write_text(json.dumps({"meta": {identity.META_KEYS["espn"]: identity.file_id(committed),
                                                **{identity.META_KEYS[s]: identity.file_id(p) for s, p in snapshots.items()}}}))
        out.write_text("")
        with mock.patch.multiple(final_week, STATE_PATH=self.path, ESPN_CSV=committed), \
                mock.patch.object(identity, "espn_saved_at", lambda: pulled), \
                mock.patch.object(csv_check, "is_newest_save", lambda path: path == new), \
                mock.patch.dict("os.environ", {"GITHUB_OUTPUT": str(out)}), mock.patch("sys.stdout", io.StringIO()) as said:
            identity.main(["decide", "--espn-csv", str(new), "--force", force, "--players", str(players),
                           "--cbsros-snapshot", str(snapshots["cbsros"]), "--razzball-snapshot", str(snapshots["razzball"])])
        got = dict(line.split("=", 1) for line in (out.read_text() + said.getvalue()).splitlines() if re.match(r"\w+=", line))
        return Path(got["espn_csv"]).name, got["bake"]

    def test_the_daily_bake_stops_at_the_cutoff_and_a_later_pull_is_not_used(self):
        old, new = self.csv("old.csv", 100), self.csv("new.csv", 200)
        self.assertEqual(self.decide(BEFORE, new, old, "2026-12-31T12:41:00+00:00"), ("new.csv", "true"))
        self.assertEqual(self.decide(BEFORE, new, old, None), ("new.csv", "true"))            # pull time not read: used all the same
        self.assertEqual(self.decide(BEFORE, old, old, "2026-12-31T12:41:00+00:00"), ("old.csv", "true"))     # forced: daily
        for moment in LATER:      # a roster, injury or position change reaches a value only through a bake
            self.assertEqual(self.decide(moment, new, old, "2027-01-01T12:41:00+00:00"), ("old.csv", "false"), moment)
        self.assertEqual(self.decide(THU_NIGHT, new, old, None), ("old.csv", "false"))
        # When the numbers it keeps were pulled: the pulse compares the live page's build with it.
        self.assertEqual(final_week.FinalWeek(self.path).saved_at("espn"), at(2026, 12, 31, 6, 41))

    def test_thursdays_pull_counts_when_its_own_build_failed_and_only_once(self):
        old, new = self.csv("old.csv", 100, "2026-12-30"), self.csv("new.csv", 200)
        self.assertEqual(self.decide(THU_NIGHT, new, old, "2026-12-31T12:41:00+00:00"), ("new.csv", "true"))
        self.assertEqual(self.decide(SUNDAY, self.csv("x.csv", 300), new, "2026-12-31T12:41:00+00:00"), ("new.csv", "false"))

    def stale_bake(self, moment, committed, latest, saved_at, numbers=None):
        """What the stale-bake check records: its error code, "ok", or "unknown" when it records nothing."""
        said = []
        self.clock(moment)
        with mock.patch.multiple(final_week, STATE_PATH=self.path), \
                mock.patch.multiple(fallback, _supabase_latest=lambda: latest, espn_saved_at=lambda: saved_at, _numbers_match=lambda *a: numbers), \
                mock.patch.dict("sys.modules", {"gh_sbclient": mock.Mock(rpc=lambda name, payload: said.append(payload))}), \
                mock.patch("sys.stdout", io.StringIO()):
            fallback.main(["--owner", "t", "--chain-outcome", "success", "--espn-csv", str(self.csv("c.csv", 1, committed))])
        return (said[0]["p_error_code"] or "ok") if said else "unknown"

    def test_the_stale_bake_check_after_the_cutoff(self):
        later = "2027-01-05T12:41:00+00:00"
        self.assertEqual(self.stale_bake(TUESDAY, "2026-12-31", "2027-01-05", later), "ok")
        self.assertEqual(self.stale_bake(TUESDAY, "2026-12-28", "2027-01-05", later),
                         "STALE_FALLBACK_ESPN:anchor=2026-12-28,latest=2026-12-31,days=3")
        # What the ESPN job saves from then on is main's own CSV again (keep_final), whatever its date.
        for moment in LATER:
            for day in ("2026-12-31", "2026-12-30"):
                self.assertEqual(self.stale_bake(moment, day, day, "2027-01-01T02:00:00+00:00"), "ok", (moment, day))

    def test_a_save_from_before_the_cutoff_must_have_reached_main(self):
        thursday = "2026-12-31T23:30:00+00:00"        # 17:30 Central
        for moment in LATER:
            self.assertEqual(self.stale_bake(moment, "2026-12-31", "2026-12-31", thursday, numbers=True), "ok", moment)
            self.assertEqual(self.stale_bake(moment, "2026-12-31", "2026-12-31", thursday, numbers=False),
                             "STALE_FALLBACK_ESPN:anchor=2026-12-31,numbers_differ=true", moment)
            self.assertEqual(self.stale_bake(moment, "2026-12-30", "2026-12-31", thursday),
                             "STALE_FALLBACK_ESPN:anchor=2026-12-30,latest=2026-12-31,days=1", moment)
        self.assertEqual(self.stale_bake(SUNDAY, "2026-12-31", "2026-12-31", None, numbers=True), "unknown")
        for latest in (None, "None", "soon"):
            for saved in (thursday, "2027-01-05T12:41:00+00:00"):
                self.assertEqual(self.stale_bake(TUESDAY, "2026-12-31", latest, saved, numbers=True), "unknown", (latest, saved))

    def test_a_final_source_nothing_new_arrives_for_raises_no_stale_bake_alert(self):
        check = {"check_id": fallback.CHECK_ID, "last_ok_at": "2026-12-31T23:50:00+00:00", "obs_ok": True, "obs_error_code": None}
        for state in ("healthy", "missed"):
            self.assertEqual(monitor_alerts.stale_bake_fallback_alerts({"checks": [{**check, "state": state}]}, AFTER), [])

    def test_the_age_of_players_json_stops_at_the_cutoff(self):
        for made, color in (("2026-12-31", "green"), ("2026-12-25", "red")):
            (self.dir / "players.json").write_text(json.dumps({"meta": {"as_of": made, "espn_snapshot": made}}))
            (self.dir / "comparison-sources-data.json").write_text(json.dumps({"built_at": "2027-01-12T10:00:00+00:00", "sources": {}}))
            self.clock(AFTER)
            got = reference_freshness.build_report(self.dir, self.dir / "out.json", AFTER.date())
            self.assertEqual({i["key"]: i["color"] for i in got["chart_inputs"]}, {"players.as_of": color})


class EspnPull(Clock):
    """The pull that writes the CSV the site is built from."""

    def pull(self, played, moment, committed=None, **patches):
        self.clock(moment)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "committed.csv"
            if committed is not None:
                with path.open("w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=list(committed[0]))
                    w.writeheader()
                    w.writerows(committed)
            with mock.patch.object(pull, "now_ct", lambda: moment):
                return run_pull(played, COMMITTED_CSV=path, **patches)

    def test_after_the_cutoff_the_committed_csv_is_handed_on_unchanged_whatever_its_date(self):
        for made in (BEFORE, at(2026, 12, 30)):
            final = self.pull(16, made)[1]
            for moment in LATER:
                for played in (16, 17, 18):
                    with mock.patch.object(pull, "api_get", side_effect=AssertionError("ESPN must not be read")):
                        code, rows, _, meta = self.pull(played, moment, final)
                    self.assertEqual((code, rows, meta["vintage"], meta["ros_weeks"]), (0, final, made.date().isoformat(), [17]))

    def test_the_weekly_store_goes_on_saving(self):
        final = self.pull(16, BEFORE)[1]
        for moment in LATER:
            with tempfile.TemporaryDirectory() as out:
                code, rows, _, _ = self.pull(17, moment, final, WEEKLY_OUT=Path(out))
                self.assertEqual((code, rows), (0, None))
                self.assertTrue(list(Path(out).iterdir()))


class Triggers(Clock):
    """What still starts a build, and what a build may still move."""

    def test_one_build_is_due_after_the_cutoff_and_later_saves_ask_for_none(self):
        fixture = self.dir / "fixture.json"
        for moment, built, due in ((BEFORE, "2026-12-31T23:40:00+00:00", True), (THU_NIGHT, "2026-12-31T23:40:00+00:00", True),
                                   (THU_NIGHT, "2027-01-01T01:40:00+00:00", False), (AFTER, "2027-01-01T01:40:00+00:00", False)):
            fixture.write_text(json.dumps({"built_at": built}))
            self.clock(moment)
            with mock.patch.object(vintage, "DEFAULT_FIXTURE_PATH", fixture), \
                    mock.patch.object(vintage, "get_current_vintage", lambda s: "2027-01-05"), \
                    mock.patch.object(vintage, "get_fixture_vintage", lambda s, d: "2027-01-04"):
                got = vintage.check_all_sources()["sources"]
            self.assertEqual({got[s]["changed"] for s in final_week.PROJECTIONS}, {due}, (moment, built))
            self.assertTrue(got["fantasycalc"]["changed"])

    def test_a_stopped_chart_that_comes_back_after_the_cutoff_stays_on_its_week(self):
        # Two current trade charts would move every DDF Value from the projections to the charts.
        index = self.dir / "index.json"
        for served, cap in ((13, "&week=lte.13"), (17, "&week=lte.17")):           # 17: it was back before the cutoff
            index.write_text(json.dumps({"served": {"cbs": {"week": served}}}))
            with mock.patch.object(final_week, "HISTORY_INDEX", index):
                for moment, wanted in ((BEFORE, ""), (THU_NIGHT, cap), (AFTER, cap)):
                    self.clock(moment)
                    self.assertEqual(final_week.stopped_chart_cap("cbs"), wanted)
                    self.assertEqual(final_week.stopped_chart_cap("fantasycalc"), "")      # still publishing: free to move on

    def test_the_sites_week_stays_17(self):
        served = {"espn": 17, "cbsros": 17, "razzball": 17}
        for analyst in (17, 18):
            state = week_state.week_state([*served.items(), ("fantasycalc", analyst)])
            self.assertEqual(state["default_week"], 17)

    def test_a_week_18_trade_chart_moves_no_value(self):
        # The lineup weights follow the newest served week; a FantasyCalc Week 18 chart must leave them on Week 17.
        config = json.loads((REPO / "config/lineup_parameters.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            path, index = Path(tmp) / "lineup.json", Path(tmp) / "index.json"
            got = []
            for analyst in (17, 18):
                path.write_text(json.dumps({**config, "content_week": 15}), encoding="utf-8")
                index.write_text(json.dumps({"served": {**{s: {"week": 17} for s in final_week.PROJECTIONS},
                                                        "fantasycalc": {"week": analyst}}}), encoding="utf-8")
                lineup.advance_content_week(index, path)
                got.append(json.loads(path.read_text(encoding="utf-8")))
        self.assertEqual(got[0], got[1])
        self.assertEqual(got[1]["resolved_default"]["window"], [17, 17])

    def test_history_takes_the_week_from_the_sites_own_build(self):
        raw = lambda day: {"src": "cbsros", "snap": day, "cd": day, "ppg": {"1": [1.0, 1.0, 1.0]}}  # noqa: E731
        got = history.projection_entries_from_tables([raw(d) for d in ("2026-12-28", "2026-12-29", "2027-01-01", "2027-01-05")])
        self.assertEqual([e["snapshot_date"] for e in got], ["2026-12-28"])


class Store:
    """The pulse's store over the made-up tables."""

    def __init__(self, tabs):
        self.tabs = tabs

    def latest_snapshot(self, mod):
        return max(r[mod.SNAPSHOT_COLUMN] for r in self.tabs[mod.STORED_TABLE])

    def snapshot_rows(self, mod, snapshot):
        return [dict(r) for r in self.tabs[mod.STORED_TABLE] if r[mod.SNAPSHOT_COLUMN] == snapshot]

    def rows_before(self, mod, snapshot, listed):
        return []

    def probe_state(self, source):
        return None


class Checks(Clock):
    """c and d: what the scheduled checks say."""

    def test_the_week_state_is_final_and_an_analyst_chart_keeps_its_rule(self):
        weeks = {s: {"served_week": 17} for s in (*final_week.PROJECTIONS, "fantasycalc")}
        self.assertEqual({e["state"] for e in week_state.annotate_source_weeks(weeks, BEFORE).values()}, {"current"})
        behind = week_state.annotate_source_weeks({"espn": {"served_week": 16}}, SUNDAY)
        self.assertEqual(behind["espn"]["state"], "stale")                          # not on the final week: a fault, not final
        for moment, other in ((THU_NIGHT, "current"), (SUN_NIGHT, "current"), (TUESDAY, "lagging"), (AFTER, "stale")):
            got = week_state.annotate_source_weeks(weeks, moment)
            self.assertEqual({s: e["state"] for s, e in got.items()},
                             {"espn": "final", "cbsros": "final", "razzball": "final", "fantasycalc": other})

    def test_lateness_is_quiet_about_the_week_only(self):
        wednesday = at(2027, 1, 6, 13)
        ok = {"last_probe_at": wednesday.isoformat(), "acked_at": wednesday.isoformat()}
        for source in final_week.PROJECTIONS:
            self.assertEqual(source_lateness.judge(source, ok, 17, wednesday)["reasons"], [])
            self.assertTrue(source_lateness.judge(source, ok, 16, wednesday)["late"])   # not the final week: a fault
            self.assertTrue(source_lateness.judge(source, {}, 17, wednesday)["late"])   # its saves stopped: a fault
        self.assertTrue(source_lateness.judge("fantasycalc", ok, 17, wednesday)["late"])

    def health(self, source, moment, zone=timezone.utc):
        with mock.patch.object(health, "fetch_table_summary", side_effect=AssertionError("later saves are not compared")):
            entry, _ = health.verify_source(source, sources_root=self.dir / "raw", nfl_week=nfl_week.content_week(moment.date()), check_date=moment.astimezone(zone).date(),
                                            prev_entry=None, checked_at="now")
        old = {"sources": {source: {**entry, "db_latest_arrived_at": "2026-12-31T18:00:00+00:00"}}}
        return entry, monitor_alerts.source_stuck_alerts(old, at(2027, 2, 1))

    def imported(self, source, day):
        self.clock(THU_NIGHT)
        espn = [{"id": k, "player_key": k, "player_norm": v[0].lower(), "week": 2, "scoring": "half_ppr", "ros_half_ppr": 20.0 + k,
                 "r_receptions": 0.0, "weeks_covered": "17-17", "espn_snapshot_date": day, "source_content_date": None,
                 "created_at": f"{day}T18:00:00+00:00", "_written_at": f"{day}T18:00:00+00:00", "pulled_at": f"{day}T18:00:00+00:00"}
                for k, v in MEN.items()]
        saves = [(day, f"{day}T15:26:00+00:00")]
        tabs = {**self.tables(THU_NIGHT, cbsros=saves, razzball=saves), "espn_season_projections": espn}
        with mock.patch.multiple(importer, fetch_supabase_rows=Backend(tabs), fetch_player_names=lambda ks: {k: MEN[k][0] for k in ks},
                                 fetch_player_positions=lambda ks: {k: MEN[k][1] for k in ks},
                                 fixture_pos_team=lambda: {k: (v[1], v[2]) for k, v in MEN.items()}):
            importer.import_source(source, output_dir=self.dir / "raw", final=final_week.FinalWeek(self.path))

    def test_import_health_stays_ok_for_a_source_that_was_current_at_the_cutoff(self):
        for source in final_week.PROJECTIONS:
            self.path.unlink(missing_ok=True)
            self.imported(source, "2026-12-31")
            if source == "espn":        # the first build has settled it (decide): the next one imports it all the same
                final = final_week.FinalWeek(self.path, now=THU_NIGHT)
                final.espn_csv(Path("new.csv"), Path("old.csv"), None)
                final.save()
                self.imported(source, "2026-12-31")
            for moment in LATER:
                entry, alerts = self.health(source, moment)
                self.assertEqual((entry["status"], entry["content_vintage"], entry.get("final_week")),
                                 ("ok", "2026-12-31", 17), (source, moment, entry["failure_reason"]))
                self.assertEqual(alerts, [])
                # On Thursday evening it is already Friday in UTC; a check dated in New York must say the same.
                self.assertEqual(self.health(source, moment, nfl_week.NEW_YORK)[0]["status"], "ok", (source, moment))

    def test_import_health_goes_on_flagging_a_source_that_had_stopped_before_it(self):
        for source in ("espn", "razzball"):      # CBS has no age rule here, on main neither; the pulse below has one
            self.imported(source, "2026-12-24")
            for moment in LATER:
                entry, alerts = self.health(source, moment)
                self.assertNotEqual(entry["status"], "ok", (source, moment))
                self.assertRegex(entry["failure_reason"], r"\b7 ?d")     # its age at the cutoff, not growing with the winter
                self.assertEqual(len(alerts), 1, (source, moment))

    def pulse(self, source, moment, previous=None, wrong=None, hold=None, store_until=None, page=None, built="2027-01-06T00:00:00+00:00", page_built=None):
        """The pulse's result for a source whose chart shows the kept rows (`wrong`: one player's chart number is off), or
        a `page` with other numbers ({player key: rate}). built: when the page's section was made; page_built: the page."""
        players = [{"player_key": k, "id": str(k), "full_name": n, "position": p, "active": True, "team_id": None}
                   for k, (n, p, _) in MEN.items()]
        keys = {n.lower(): k for k, (n, _, _) in MEN.items()}
        entry = json.loads(self.path.read_text())["sources"][source]
        served = page or rates(entry["snapshot"])
        section = {"lineage": {"raw_vintage": self.vintage(source), "raw_built_at": built}, "carried": [],
                   "combos": {c: {"native": {n: served[k] - (3 if k == wrong else 0) for n, k in keys.items()}}
                              for c in fp.SITE_COMBO.values()}}
        if hold:
            section["validationHold"] = hold
        self.site_doc = {"built_at": page_built or built, "player_keys": keys, "sources": {source: section}}
        with mock.patch.object(importer, "fixture_pos_team", lambda: {k: (v[1], v[2]) for k, v in MEN.items()}), \
                mock.patch.object(final_week, "STATE_PATH", self.path), \
                self.espn(), \
                mock.patch.object(fp, "read_projection_publisher", side_effect=AssertionError("a later page is nothing to compare with")), \
                mock.patch.object(fp.projection_module(source), "chart_drops", lambda rows, *a, **k: {}, create=True):
            self.pulse_store = Store({**self.tables(store_until or moment, **self.saves), "espn_season_projections": self.espn_table})
            self.ident = fp.Identity.load(players)
            return fp.check_projection(source, fetch=None, store=self.pulse_store, ident=self.ident, site_doc=self.site_doc,
                                       site_error=None, report=None, report_where="none", now=moment, extras={}, previous=previous)[0]

    saves, espn_table = {}, ()

    def espn(self):
        """The ESPN module on this test's committed CSV."""
        mod, path = fp.projection_module("espn"), self.dir / "committed.csv"
        return mock.patch.multiple(mod, ESPN_CSV=path, chart_team_of=lambda rows, day, _f=mod.chart_team_of: _f(rows, day, path))

    def vintage(self, source):
        if source == "espn":
            return "2026-12-31"
        return json.loads(self.path.read_text())["sources"][source]["snapshot"]["vintage_date"]

    GOOD = {"stages": {n: {"status": "green", "summary": "before"} for n in ("publisher_vs_stored", "freshness", "scrape_validity")}}
    reds = staticmethod(lambda result: [n for n, s in result["stages"].items() if s["status"] == "red"])

    def test_the_pulse_raises_nothing_for_later_numbers_or_age_and_still_sees_a_wrong_chart(self):
        for source in SAVES:
            self.path.unlink(missing_ok=True)
            self.week(source)
            for moment in LATER:
                for wrong in (None, 11):
                    got = self.pulse(source, moment, self.GOOD, wrong)
                    self.assertEqual(self.reds(got), [] if wrong is None else ["stored_vs_chart"], (source, moment, got["stages"]))
                    self.assertIsNone(got["hold"]) if wrong is None else self.assertEqual(got["hold"]["stage"], "stored_vs_chart")

    def last_save_built_only_after_the_cutoff(self, source):
        """The builds between 17:26 and the cutoff failed: the live page has the 13:26 numbers of the same date (returned),
        the first final build has taken those of 17:26, and 21:26 has written over both."""
        day = "2026-12-31"
        self.path.unlink(missing_ok=True)
        self.saves = {source: [(day, "2026-12-31T19:26:00+00:00"), (day, "2026-12-31T23:26:00+00:00"), (day, "2027-01-01T03:26:00+00:00")]}
        if source != "espn":
            for moment in (at(2026, 12, 31, 14), at(2026, 12, 31, 19, 40)):
                self.build(source, moment, self.saves[source])
            return want(0)
        def rows(save):
            return [{"player": n, "player_norm": n.lower(), "pos": p, "team": t, "has_espn_projection": "True", "ros_half_ppr": rate(k, save),
                     "r_receptions": 0.0, "weeks_covered": "17-17", "espn_snapshot_date": day} for k, (n, p, t) in MEN.items()]
        self.espn_table = [{**r, "player_key": k, "scoring": "half_ppr", "pulled_at": self.saves[source][2][1]} for k, r in zip(MEN, rows(2))]
        with (self.dir / "committed.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows(1)[0]))
            w.writeheader()
            w.writerows(rows(1))
        final = final_week.FinalWeek(self.path, now=at(2026, 12, 31, 19, 40))
        self.assertEqual(final.espn_csv(Path("new.csv"), Path("old.csv"), self.saves[source][1][1], lambda path: True), Path("new.csv"))
        final.save()
        return want(0)

    def test_a_page_older_than_the_kept_save_waits_for_its_deploy_and_a_wrong_page_is_red(self):
        before, after = "2026-12-31T20:05:00+00:00", "2027-01-01T01:45:00+00:00"      # the page's build: 14:05, and 19:45
        good = {"stages": {**self.GOOD["stages"], "stored_vs_chart": {"status": "green", "summary": "equal"}}, "hold": None}
        for source in final_week.PROJECTIONS:
            page = self.last_save_built_only_after_the_cutoff(source)
            got = self.pulse(source, THU_NIGHT, good, page=page, built=before)
            self.assertEqual((self.reds(got), got["stages"]["stored_vs_chart"]["status"]), ([], "amber"), (source, got["stages"]))
            self.assertNotEqual((got["hold"] or {}).get("hold_level"), "red", source)
            self.assertEqual(got["stages"]["stored_vs_chart"]["counts"]["compared"], got["stages"]["stored_vs_chart"]["counts"]["mismatched"])
            # Built after the kept save, and still not equal to it: wrong. So is a page the last pulse had found wrong.
            wrong = self.pulse(source, THU_NIGHT, good, page=page, built=after)
            self.assertEqual((self.reds(wrong), wrong["hold"]["hold_level"]), (["stored_vs_chart"], "red"), source)
            same = self.pulse(source, THU_NIGHT, good, page=page, built=before, page_built=after)      # its section was not made again
            self.assertEqual(self.reds(same), ["stored_vs_chart"], source)
            # The save landed while the page's build ran: the page is stamped later and still does not have it.
            during = self.pulse(source, THU_NIGHT, good, page=page, built=before, page_built="2026-12-31T23:40:00+00:00")
            self.assertEqual(self.reds(during), [], source)
            known = {"stages": {**good["stages"], "stored_vs_chart": {"status": "red", "summary": "x"}}, "hold": {"measured_built_at": before}}
            self.assertEqual(self.reds(self.pulse(source, THU_NIGHT, known, page=page, built=before)), ["stored_vs_chart"], source)
            known["hold"]["measured_built_at"] = "2026-12-31T16:00:00+00:00"          # it judged the page before this one
            self.assertEqual(self.reds(self.pulse(source, THU_NIGHT, known, page=page, built=before)), [], source)
            self.assertEqual(self.reds(self.pulse(source, THU_NIGHT, good, page=want(1), built=after)), [], source)

    def test_a_rebuild_is_judged_by_the_kept_save_and_not_by_a_later_one(self):
        for source in final_week.PROJECTIONS:
            self.last_save_built_only_after_the_cutoff(source)
            for save, clean in ((1, True), (2, False), (0, False)):                   # 2: what the table holds now
                self.pulse(source, THU_NIGHT, page=want(save), built="2027-01-01T01:45:00+00:00")
                self.clock(THU_NIGHT)
                with mock.patch.object(final_week, "STATE_PATH", self.path), self.espn(), \
                        mock.patch.object(fp.projection_module(source), "chart_drops", lambda rows, *a, **k: {}, create=True):
                    got = hold_step.judge_section(source, self.site_doc, self.pulse_store, self.ident)
                self.assertEqual(got[0], clean, (source, save, got))

    def test_a_hold_released_before_the_cutoff_does_not_come_back_from_an_old_page(self):
        self.week("cbsros")
        for name in ("publisher_vs_stored", "scrape_validity", "freshness"):
            hold = {"reason": fp.HOLD_PREFIX + name, "stage": name, "hold_level": "red", "since": "2026-12-31T20:00:00+00:00"}
            for verdict in ("green", "amber"):                                        # 18:40: cleared. The page still has the hold.
                previous = {"stages": {**self.GOOD["stages"], name: {"status": verdict, "summary": "read again"}}, "hold": None}
                for moment in LATER:
                    previous = self.pulse("cbsros", moment, previous, hold=hold)
                    self.assertEqual((self.reds(previous), previous["hold"]), ([], None), (name, verdict, moment))
            for verdict in ("red", "unknown", None):                                  # active, or nothing said it was over
                stages = {**self.GOOD["stages"], name: {"status": verdict, "summary": "x"}}
                previous = {"stages": stages} if verdict else None
                for moment in LATER:
                    previous = self.pulse("cbsros", moment, previous, hold=hold)
                    self.assertEqual(self.reds(previous), [name], (name, verdict, moment))

    def test_a_red_hold_at_the_cutoff_stays_and_only_a_verified_copy_ends_it(self):
        self.week("cbsros")
        red = {"stages": {**self.GOOD["stages"], "publisher_vs_stored": {"status": "red", "summary": "6.0 points off"}}}
        hold = {"reason": fp.HOLD_PREFIX + "publisher_vs_stored", "stage": "publisher_vs_stored", "hold_level": "red",
                "since": "2026-12-31T20:00:00+00:00", "restored_from": "2026-12-30"}
        previous = red
        for moment in (*LATER, at(2027, 2, 1)):       # pulse after pulse, each reading the one before
            previous = self.pulse("cbsros", moment, previous, hold=hold)
            self.assertEqual(self.reds(previous), ["publisher_vs_stored"], moment)
            self.assertEqual((previous["hold"]["stage"], previous["hold"].get("hold_level", "red")), ("publisher_vs_stored", "red"))
            self.assertEqual(previous["stages"]["publisher_vs_stored"]["summary"],
                             "final for the season, as last judged before the cutoff: 6.0 points off")
        # The site's own hold is enough when the pulse before is lost.
        self.assertEqual(self.reds(self.pulse("cbsros", TUESDAY, None, hold=hold)), ["publisher_vs_stored"])
        copy = final_week.FinalWeek(self.path, now=TUESDAY).copy_id("cbsros")
        config = self.dir / "config" / "source_season_end.json"
        config.parent.mkdir()
        for note, reds in (({"id": copy, "by": "Jeremy", "date": "2027-01-06", "evidence": "read against the page"}, []),
                           ({"id": "other", "by": "Jeremy", "date": "2027-01-06", "evidence": "x"}, ["publisher_vs_stored"]),
                           ({"id": copy}, ["publisher_vs_stored"])):
            config.write_text(json.dumps({"season": 2026, "sources": {"cbsros": {"verified_copy": note}}}))
            with mock.patch.object(fp, "ROOT", self.dir):
                got = self.pulse("cbsros", at(2027, 1, 6), red, hold=hold)
            self.assertEqual(self.reds(got), reds, note)
            self.assertEqual(got["hold"] is None, not reds)

    def test_a_source_that_had_stopped_before_the_cutoff_stays_red(self):
        old = CBS[:1]
        self.week("cbsros", saves=old)
        for moment in LATER:
            got = self.pulse("cbsros", moment, self.GOOD)
            self.assertEqual(self.reds(got), ["freshness"], moment)
            self.assertIn("4 d old", got["stages"]["freshness"]["summary"])

    def test_nothing_known_from_before_the_cutoff_is_never_green(self):
        self.week("cbsros")
        self.assertEqual(self.pulse("cbsros", TUESDAY)["stages"]["publisher_vs_stored"]["status"], "unknown")


def node(script):
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, cwd=REPO)
    if out.returncode:
        raise AssertionError(out.stderr[-2000:])
    return json.loads(out.stdout)


SITE = (REPO / "app" / "next" / "site.js").read_text(encoding="utf-8")


class Page(Clock):
    """The words a reader sees. The public build names no source and has no freshness page."""

    @property
    def label(self):
        return SITE[SITE.index("  var LAST_WEEK = "):SITE.index("  if(window.DDF.track) return;")]

    def test_the_page_uses_the_pipelines_week_and_cutoff(self):
        week, moment = re.search(r"LAST_WEEK = (\d+), FINAL_AT = '([^']+)'", self.label).groups()
        self.assertEqual((int(week), datetime.fromisoformat(moment)), (gr.LAST_COUNTED_WEEK, final_week.usual_kickoff()))

    def test_final_is_said_of_data_built_after_the_cutoff_and_not_by_the_readers_clock(self):
        # Built Thursday 19:14 Central: not called final on Sunday. The next build is, on the same numbers.
        got = node("const window={DDF:{}};" + self.label + "Date.now=()=>Date.parse('2027-03-01');const out={};for(const [w,t] of "
                   "[[17,'2027-01-01T01:14:59Z'],[17,'2027-01-01T01:15:00Z'],[17,'2026-12-31T19:40:00-06:00'],"
                   "[17,'2027-01-13T15:00:00Z'],[16,'2027-01-13T15:00:00Z'],[17,null],[17,undefined]])"
                   "out[w+' '+t]=window.DDF.weekLabel(w,t);console.log(JSON.stringify(out))")
        self.assertEqual(got, {"17 2027-01-01T01:14:59Z": "Week 17", "17 2027-01-01T01:15:00Z": "Final: Week 17",
                               "17 2026-12-31T19:40:00-06:00": "Final: Week 17", "17 2027-01-13T15:00:00Z": "Final: Week 17",
                               "16 2027-01-13T15:00:00Z": "Week 16", "17 null": "Week 17", "17 undefined": "Week 17"})

    def test_the_full_value_logic_tab_calls_values_final_on_the_same_data(self):
        for week, built, final in ((17, "2027-01-01T01:14:59Z", False), (17, "2027-01-01T01:15:00Z", True), (17, "2027-01-13T15:00:00Z", True),
                                   (16, "2027-01-13T15:00:00Z", False), (17, None, False), (None, "2027-01-13T15:00:00Z", False)):
            got = build_values_explainer.final_values({"viewWeek": week, "dataBuiltAt": built})
            self.assertEqual(got, {"week": 17, "cutoff": "2027-01-01T01:15:00+00:00"} if final else None, (week, built))

    def test_every_published_copy_of_the_page_gets_the_cutoff_in_force(self):
        for builder in ("build_next_preview", "build_root_pages", "build_public_site"):
            self.assertEqual((REPO / "pipelines" / f"{builder}.py").read_text(encoding="utf-8").count("final_week.page_text("), 1, builder)

    def test_every_place_that_states_the_week_says_it(self):
        chart = (REPO / "app/next/values-chart.js").read_text(encoding="utf-8")
        numbers = (REPO / "app/next/learn/numbers/numbers.js").read_text(encoding="utf-8")
        self.assertIn("DDF.weekLabel(m.week,m.builtAt).toUpperCase()", chart)
        self.assertIn("DDF.weekLabel(m.week, m.builtAt)", numbers)
        self.assertIn("DDF.weekLabel(m.week, m.builtAt)", SITE)
        # The numbers page reads its own snapshot: both of its builders must hand the data's time on.
        engine = (REPO / "app/next/learn/numbers/learn-engine.js").read_text(encoding="utf-8")
        self.assertEqual(engine.count("builtAt: meta.builtAt || null"), engine.count("build: meta.buildTag || null"))

    def summary(self, moment, chart_week, **held):
        weeks = {s: {"served_week": 17} for s in final_week.PROJECTIONS} | {
            "fantasycalc": {"served_week": chart_week}, "cbs": {"served_week": 13}}
        status = {"nfl_week": 18, "source_weeks": week_state.annotate_source_weeks(weeks, moment), "held": list(held),
                  "held_detail": {k: {"hold_severity": v} for k, v in held.items()}}
        body = SITE[SITE.index("  var ORDER = ['cbs'"):SITE.index("  var pending = null;")]
        return node(body + f"const s=summarize({json.dumps(status)},new Date({json.dumps(moment.isoformat())}));"
                           "s.dot=dotLabel(s);console.log(JSON.stringify(s))")

    def test_the_freshness_page_calls_projections_final_and_never_stale(self):
        for moment in LATER:
            got = self.summary(moment, nfl_week.content_week(moment.date()))
            rows = {r["key"]: r for r in got["rows"]}
            for key, name in (("espn", "ESPN"), ("cbsros", "CBS rest-of-season"), ("razzball", "Razzball")):
                self.assertTrue(rows[key]["final"])
                self.assertFalse(rows[key]["stale"])
                self.assertEqual(rows[key]["reason"], f"Final: Week 17. DDF Value keeps the projections from {name} "
                                                      "saved before the first Week 17 kickoff.")
            self.assertIn("has stopped publishing its chart for the season", rows["cbs"]["reason"])   # JEG-1930, unchanged
            self.assertEqual((got["final"], got["dot"]),
                             (4, "All sources fresh (4 final for the season)"))

    def test_the_freshness_page_says_when_a_final_source_is_held(self):
        rows = {r["key"]: r["reason"] for r in self.summary(TUESDAY, 18, cbsros="red", razzball="amber", cbs="red")["rows"]}
        self.assertEqual(rows["cbsros"], "Final: Week 17, but held: its last numbers did not pass our checks, so DDF Value leaves it out.")
        self.assertIn("keeps the projections from Razzball", rows["razzball"])    # amber: still in DDF Value
        self.assertIn("has stopped publishing its chart for the season", rows["cbs"])


if __name__ == "__main__":
    unittest.main()
