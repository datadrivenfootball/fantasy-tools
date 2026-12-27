"""JEG-2109, PR 2 (Jeremy, 2026-12-24, "A"): "Freeze the last Week 17 values and label them final."

The end of the 2026 season, with every clock injected and every save made up here.

  Week 17 = Tuesday 2026-12-29 to Monday 2027-01-04. BAL plays Thursday, DET Sunday 16:25, HOU Monday 20:15 (New York).
  Kickoff: from its own kickoff a team stays on the last number SAVED before it, whatever date a source prints on a save.
  Cutoff:  from Tuesday 00:00 New York nothing is chosen any more, and only then does the site say "Final".

Every save has its own numbers, so a value also says which save it came from. No network, no Supabase, no dist. Node for
the page's own functions.
"""
from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
for p in (REPO, REPO / "pipelines", REPO / "pipelines" / "lib"):
    sys.path.insert(0, str(p))

import build_week_history as history  # noqa: E402
import check_source_vintage as vintage  # noqa: E402
import derive_lineup_parameters as lineup  # noqa: E402
import fidelity_pulse as fp  # noqa: E402
import games_remaining as gr  # noqa: E402
import import_supabase_references as importer  # noqa: E402
import monitor_alerts  # noqa: E402
import nfl_week  # noqa: E402
import record_bake_stale_fallback as fallback  # noqa: E402
import source_lateness  # noqa: E402
import verify_import_health as health  # noqa: E402
import week_state  # noqa: E402
from lib import final_week  # noqa: E402
from tests.test_egress_trims_jeg793 import Backend  # noqa: E402
from tests.test_jeg2109_week17_cap import pull, run_pull  # noqa: E402

CT = ZoneInfo("America/Chicago")
at = lambda y, m, d, h=12, mi=0: datetime(y, m, d, h, mi, tzinfo=CT)  # noqa: E731
THU_NIGHT, SUN_NIGHT = at(2026, 12, 31, 23), at(2027, 1, 3, 22)
MON_NIGHT = at(2027, 1, 4, 22, 45)          # the last game is over, still Monday in New York
TUESDAY = at(2027, 1, 5, 9)
AFTER = at(2027, 1, 13, 9)                  # Week 18 and the season are over

# player key -> (name, position, team).
MEN = {1: ("Bal One", "RB", "BAL"), 2: ("Bal Two", "WR", "BAL"), 3: ("Bal Three", "WR", "BAL"), 4: ("Bal Four", "TE", "BAL"),
       11: ("Det One", "RB", "DET"), 12: ("Det Two", "WR", "DET"), 13: ("Det Three", "WR", "DET"),
       21: ("Hou One", "RB", "HOU"), 22: ("Hou Two", "WR", "HOU"), 23: ("Hou Three", "WR", "HOU")}
SCHEDULE = [{"season": 2026, "week": 17, "game_type": "REG", "as_of": "2026-12-26T13:31:01+00:00", "gameday": d, "gametime": t,
             "away_team": a, "home_team": h} for d, t, a, h in (("2026-12-31", "20:15", "BAL", "CIN"),
                                                                ("2027-01-03", "16:25", "DET", "CHI"),
                                                                ("2027-01-04", "20:15", "HOU", "GB"))]
ALL = ("BAL", "DET", "HOU")
# (printed date, saved at (UTC), teams whose Week 17 game is out of the numbers, players left out). The number of the save
# in this list is in its rates (rate()). CBS overwrites one date all day; Razzball re-saves an old date days later.
CBS = [("2026-12-28", "2026-12-28T15:26:00+00:00", ()),
       ("2026-12-31", "2026-12-31T15:26:00+00:00", ()),
       ("2027-01-02", "2027-01-02T15:26:00+00:00", ("BAL",)),
       ("2027-01-03", "2027-01-03T15:26:00+00:00", ("BAL",)),
       ("2027-01-03", "2027-01-03T23:26:00+00:00", ("BAL", "DET")),      # the same date, over the morning's rows
       ("2027-01-04", "2027-01-04T23:26:00+00:00", ("BAL", "DET")),
       ("2027-01-05", "2027-01-05T15:26:00+00:00", ALL),
       ("2027-01-12", "2027-01-12T15:26:00+00:00", ALL)]
RAZZBALL = [("2026-12-28", "2026-12-28T15:26:00+00:00", ()),
            ("2026-12-30", "2026-12-30T15:26:00+00:00", ()),
            ("2027-01-02", "2027-01-02T15:26:00+00:00", ()),
            ("2027-01-02", "2027-01-04T07:26:00+00:00", ()),             # Saturday's date, saved after Sunday's games
            ("2027-01-04", "2027-01-05T03:26:00+00:00", ()),             # Monday's date, saved after Monday's kickoff
            ("2027-01-04", "2027-01-05T19:26:00+00:00", ()),             # Monday's date, saved Tuesday afternoon
            ("2027-01-06", "2027-01-06T15:26:00+00:00", ALL)]
SAVES = {"cbsros": CBS, "razzball": RAZZBALL}
# Which save (its number) each team ends the season on.
FINAL = {"cbsros": {"BAL": 1, "DET": 3, "HOU": 5}, "razzball": {"BAL": 1, "DET": 2, "HOU": 3}}
rate = lambda key, save, played=False: round((5.0 if played else 20.0) + key + save / 10, 1)  # noqa: E731
# The builds of the week: one after each save.
THURSDAY, SUNDAY = at(2026, 12, 31, 10), at(2027, 1, 3, 10)
BUILDS = (at(2026, 12, 29, 9), at(2026, 12, 30, 10), THURSDAY, at(2027, 1, 2, 10), SUNDAY, SUN_NIGHT, at(2027, 1, 4, 18), MON_NIGHT)
LATER = (TUESDAY, at(2027, 1, 5, 14), AFTER)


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
        for n, (day, saved, played, *left_out) in enumerate(saves or SAVES[source]):
            if datetime.fromisoformat(saved) > moment:
                continue
            if source == "cbsros":
                rows = {k: r for k, r in rows.items() if k[0] != day}
            for k, (name, pos, team) in self.men.items():
                if k in (left_out[0] if left_out else ()):
                    continue
                gone = MEN.get(k, (0, 0, team))[2] in played
                r, games = rate(k, n, gone), 1.0 if gone else 2.0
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

    def build(self, source, moment, saves=None, final=True, tables=None):
        """One build's import of a source: its snapshot. The kept rows are saved, as a build that succeeds commits them."""
        self.clock(moment)
        keeper = final_week.FinalWeek(self.path) if final else None
        tables = tables or self.tables(moment, **({source: saves} if saves else {}))
        with mock.patch.multiple(importer, fetch_supabase_rows=Backend(tables),
                                 fetch_player_names=lambda ks: {k: self.men[k][0] for k in ks},
                                 fetch_player_positions=lambda ks: {k: self.men[k][1] for k in ks},
                                 fixture_pos_team=lambda: {k: (v[1], v[2]) for k, v in self.men.items()}):
            got = {"cbsros": importer.build_cbsros_snapshot, "razzball": importer.build_razzball_snapshot}[source](keeper)[0]
        if keeper:
            keeper.save()
        return got

    def week(self, source, until=MON_NIGHT, saves=None):
        """Every build of the week up to `until`; the last one's snapshot."""
        for moment in BUILDS:
            if moment <= until:
                got = self.build(source, moment, saves)
        return got

    def final_rates(self, source):
        return {k: rate(k, FINAL[source][v[2]]) for k, v in MEN.items()}


def rates(snapshot):
    return {r["player_key"]: r.get("per_game_half_ppr", r.get("rz_half_ppr_ppg")) for r in snapshot["rows"]}


class Calendar(Clock):
    def test_the_dates_come_from_the_season_calendar(self):
        self.assertEqual((final_week.week_start(), final_week.last_day()), (date(2026, 12, 29), date(2027, 1, 4)))
        for moment, final in ((THU_NIGHT, False), (SUN_NIGHT, False), (MON_NIGHT, False), (TUESDAY, True), (AFTER, True)):
            self.clock(moment)
            self.assertEqual(final_week.is_final(), final, moment)
        self.assertEqual(final_week.final_at(), at(2027, 1, 4, 23))   # one cutoff: Monday 23:00 Central

    def test_moving_the_calendar_to_the_next_season_ends_it(self):
        self.clock(at(2027, 9, 14))
        self.assertTrue(final_week.is_final())
        with mock.patch.multiple(nfl_week, SEASON=2027, CONTENT_WEEK_1_START=date(2027, 9, 7)):
            self.assertFalse(final_week.is_final())
            self.assertFalse(final_week.FinalWeek(self.path).active)
            self.assertEqual(final_week.final_weeks(), {})
            self.assertEqual(week_state.season_end(), {})   # the config is the 2026 season's

    def test_the_config_names_the_same_week_and_sources(self):
        ends = week_state.season_end()
        self.assertEqual({s: ends.get(s) for s in final_week.PROJECTIONS},
                         {s: gr.LAST_COUNTED_WEEK for s in final_week.PROJECTIONS})


class DuringWeek17(Clock):
    def test_each_team_stays_on_the_last_save_before_its_own_kickoff(self):
        # Every build checked, not only the last: a team moves with each save until it kicks off, and never after.
        for source, saves in SAVES.items():
            self.path.unlink(missing_ok=True)
            for moment in BUILDS:
                got = rates(self.build(source, moment))
                want = {}
                for k, (_, _, team) in MEN.items():
                    done = [n for n, s in enumerate(saves) if datetime.fromisoformat(s[1]) <= moment]
                    want[k] = rate(k, min(done[-1], FINAL[source][team]))
                self.assertEqual(got, want, (source, moment))
            self.assertEqual(got, self.final_rates(source))

    def test_a_date_saved_again_after_kickoff_is_not_used(self):
        # Razzball: Saturday's date is saved again on Sunday night with new numbers. The printed date alone would take them.
        self.week("razzball", SUNDAY)
        got = self.build("razzball", at(2027, 1, 4, 10))
        self.assertEqual({r["snapshot_date"] if "snapshot_date" in r else got["vintage_date"] for r in got["rows"]}, {"2027-01-02"})
        self.assertEqual({k: v for k, v in rates(got).items() if MEN[k][2] == "DET"}, {k: rate(k, 2) for k in (11, 12, 13)})
        self.assertEqual({k: v for k, v in rates(got).items() if MEN[k][2] == "HOU"}, {k: rate(k, 3) for k in (21, 22, 23)})

    def test_before_the_first_kickoff_nothing_differs(self):
        for source in SAVES:
            for moment in (at(2026, 12, 28, 10), *BUILDS[:3]):
                self.assertEqual(self.build(source, moment)["rows"], self.build(source, moment, final=False)["rows"], (source, moment))

    def test_before_the_last_counted_week_nothing_is_read_or_kept(self):
        tables = self.tables(at(2026, 12, 28, 10))
        del tables[final_week.SCHEDULE_TABLE]    # reading the schedule would fail
        self.build("cbsros", at(2026, 12, 28, 10), tables=tables)
        self.assertFalse(self.path.exists())

    def test_a_game_the_newest_schedule_lacks_stays_played(self):
        # Sunday's capture has Thursday's game without a date, or not at all: BAL keeps its numbers from before kickoff.
        for games in ([{**g, "gameday": None} if g["home_team"] == "CIN" else g for g in SCHEDULE],
                      [g for g in SCHEDULE if g["home_team"] != "CIN"]):
            for source in SAVES:
                self.path.unlink(missing_ok=True)
                self.schedule = SCHEDULE
                self.week(source, THU_NIGHT)
                self.schedule = [{**g, "as_of": "2027-01-03T13:31:01+00:00"} for g in games]
                for moment in (SUNDAY, MON_NIGHT):
                    got = self.build(source, moment)
                    self.assertEqual({k: v for k, v in rates(got).items() if MEN[k][2] == "BAL"},
                                     {k: v for k, v in self.final_rates(source).items() if MEN[k][2] == "BAL"}, (source, moment))

    def test_a_postponed_game_follows_the_newest_save_until_the_cutoff(self):
        self.schedule = [{**g, "gameday": "2027-01-06"} if g["home_team"] == "GB" else g for g in SCHEDULE]
        self.week("razzball")
        got = self.build("razzball", MON_NIGHT)
        hou = {k: v for k, v in rates(got).items() if MEN[k][2] == "HOU"}
        self.assertEqual(hou, {k: rate(k, 4) for k in (21, 22, 23)})      # Monday night's save: the game is still to come
        for moment in LATER:                                              # and nothing after the cutoff, though not yet played
            self.assertEqual(rates(self.build("razzball", moment)), rates(got), moment)

    def test_a_game_moved_during_the_week_is_followed(self):
        self.week("cbsros", SUNDAY)
        self.schedule = [{**g, "gameday": "2027-01-04", "as_of": "2027-01-03T18:00:00+00:00"} if g["home_team"] == "CHI" else g
                         for g in SCHEDULE]
        # Sunday 22:00: DET has not played after all, so it is on the newest save.
        self.assertEqual(rates(self.build("cbsros", SUN_NIGHT, [(*s[:2], tuple(t for t in s[2] if t != "DET")) for s in CBS]))[11],
                         rate(11, 4))

    def test_a_player_dropped_after_kickoff_keeps_his_number_and_one_first_listed_after_it_has_none(self):
        self.men[5] = ("Bal New", "WR", "BAL")
        saves = [(*s[:3], ((5,) if n < 2 else (1,))) for n, s in enumerate(CBS)]    # after Thursday 5 is listed and 1 is not
        got = rates(self.week("cbsros", SUNDAY, saves))
        self.assertEqual(got[1], rate(1, 1))
        self.assertNotIn(5, got)

    def test_a_player_who_changes_team_stays_with_the_game_he_was_kept_for(self):
        self.week("cbsros", THURSDAY)
        self.men[1] = ("Bal One", "RB", "HOU")
        self.assertEqual(rates(self.build("cbsros", SUN_NIGHT))[1], rate(1, 1))

    def test_without_kept_rows_the_store_is_judged_by_save_time_too(self):
        # First build on Sunday night: Sunday morning's CBS save is already overwritten, so the last one still there counts.
        self.assertEqual(rates(self.build("cbsros", SUN_NIGHT)), {k: rate(k, {"BAL": 1, "DET": 2, "HOU": 4}[v[2]]) for k, v in MEN.items()})

    def test_the_schedule_is_needed_and_the_last_one_read_is_enough(self):
        tables = {**self.tables(SUN_NIGHT), final_week.SCHEDULE_TABLE: []}
        with self.assertRaises(SystemExit):
            self.build("cbsros", SUN_NIGHT, tables=tables)
        self.week("cbsros", SUNDAY)
        self.assertEqual(rates(self.build("cbsros", SUN_NIGHT, tables=tables)), {k: rate(k, {"BAL": 1, "DET": 3, "HOU": 4}[v[2]]) for k, v in MEN.items()})

    def test_the_pulse_checks_the_same_rows_the_import_prices(self):
        for source in SAVES:
            self.path.unlink(missing_ok=True)
            built = rates(self.week(source, SUN_NIGHT))
            mod, final = fp.projection_module(source), final_week.FinalWeek(self.path, now=SUN_NIGHT)
            stored = self.store(source, SUN_NIGHT)
            rows = [r for r in stored if r[mod.SNAPSHOT_COLUMN] == max(x[mod.SNAPSHOT_COLUMN] for x in stored)]
            with mock.patch.object(importer, "fixture_pos_team", lambda: {k: (v[1], v[2]) for k, v in MEN.items()}):
                got = fp.counted_rows(mod, rows, final, None)
            self.assertEqual({r["player_key"]: r["per_game_half_ppr"] for r in got}, built, source)


class EspnCsv(Clock):
    """The CSV the build takes: ESPN moves a played week's projection too, so the same rule holds for it."""

    def csv(self, name, value, day, weeks="17-17", men=MEN):
        path = self.dir / name
        with path.open("w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["player", "player_norm", "pos", "team", "ros_half_ppr", "weeks_covered", "espn_snapshot_date"])
            w.writerows([n, n.lower(), p, t, value + k, weeks, day] for k, (n, p, t) in men.items())
        return path

    def take(self, moment, new, committed, saved_at):
        final = final_week.FinalWeek(self.path, now=moment)
        final.doc["kickoffs"] = final_week.kickoffs_from(SCHEDULE)
        out = final.espn_csv(new, self.dir / "out.csv", committed, saved_at=saved_at)
        with out.open(newline="") as f:
            return out, {r["player"]: (float(r["ros_half_ppr"]), r.get("kept_from") or "") for r in csv.DictReader(f)}

    def test_a_team_past_its_kickoff_keeps_the_committed_rows(self):
        old, new = self.csv("old.csv", 100, "2027-01-02"), self.csv("new.csv", 200, "2027-01-03")
        _, got = self.take(SUN_NIGHT, new, old, "2027-01-04T02:00:00+00:00")
        self.assertEqual((got["Bal One"], got["Det One"], got["Hou One"]), ((101, "2027-01-02"), (111, "2027-01-02"), (221, "")))
        # Pulled Sunday morning, built Sunday night: that pull is still DET's last one before its game.
        _, got = self.take(SUN_NIGHT, new, old, "2027-01-03T15:00:00+00:00")
        self.assertEqual((got["Bal One"], got["Det One"], got["Hou One"]), ((101, "2027-01-02"), (211, ""), (221, "")))
        # A pull whose time is not known counts as after the kickoff.
        self.assertEqual(self.take(SUN_NIGHT, new, old, None)[1]["Det One"], (111, "2027-01-02"))

    def test_the_first_pull_of_the_week_and_the_pulls_before_a_kickoff_are_taken_whole(self):
        old, new = self.csv("old.csv", 100, "2026-12-28", "16-17"), self.csv("new.csv", 200, "2026-12-30")
        self.assertEqual(self.take(at(2026, 12, 30), new, old, "2026-12-30T15:00:00+00:00")[0], new)
        self.assertEqual(self.take(THURSDAY, new, self.csv("same.csv", 100, "2026-12-29"), "2026-12-31T15:00:00+00:00")[0], new)
        self.assertEqual(self.take(at(2026, 12, 28), new, old, None)[0], new)

    def test_after_the_cutoff_the_committed_csv_is_the_input(self):
        old, new = self.csv("old.csv", 100, "2027-01-03"), self.csv("new.csv", 200, "2027-01-05")
        for moment in LATER:
            self.assertEqual(self.take(moment, new, old, "2027-01-05T15:00:00+00:00")[0], old)

    def test_the_pulse_checks_espn_on_the_rows_of_the_csv(self):
        old, new = self.csv("old.csv", 100, "2027-01-02"), self.csv("new.csv", 200, "2027-01-03")
        self.take(SUN_NIGHT, new, old, "2027-01-04T02:00:00+00:00")
        text = (self.dir / "out.csv").read_text().splitlines()
        site = self.dir / "site.csv"
        site.write_text("\n".join([text[0] + ",has_espn_projection,r_receptions"] + [t + ",True,0" for t in text[1:]]) + "\n")
        mod, final = fp.projection_module("espn"), final_week.FinalWeek(self.path, now=SUN_NIGHT)
        final.doc["kickoffs"] = final_week.kickoffs_from(SCHEDULE)
        stored = [{"player_key": k, "player_norm": v[0].lower(), "ros_half_ppr": 200.0 + k} for k, v in MEN.items()]
        stored.append({"player_key": 5, "player_norm": "bal new", "ros_half_ppr": 205.0})
        # Our own team list is behind on Hou Two: it says BAL. ESPN's team, HOU, still has to play, so he is on the new pull.
        teams = {**{k: (v[1], v[2]) for k, v in MEN.items()}, 5: ("WR", "BAL"), 22: ("WR", "BAL")}
        with mock.patch.object(mod, "ESPN_CSV", site), mock.patch.object(importer, "fixture_pos_team", lambda: teams):
            got = {r["player_key"]: r["ros_half_ppr"] for r in fp.counted_rows(mod, stored, final, None)}
        self.assertEqual(got, {k: (200.0 if v[2] == "HOU" else 100.0) + k for k, v in MEN.items()})

    def test_a_kept_player_is_no_reason_to_call_the_bake_stale(self):
        old, new = self.csv("old.csv", 100, "2027-01-02"), self.csv("new.csv", 200, "2027-01-03")
        self.take(SUN_NIGHT, new, old, "2027-01-04T02:00:00+00:00")
        seen = []
        self.clock(SUN_NIGHT)
        with mock.patch.object(fallback, "supabase_rows", lambda v: [{"player_norm": v[0].lower()} for v in MEN.values()]), \
                mock.patch.object(final_week.FinalWeek, "locked", lambda self, team, now=None: team != "HOU"), \
                mock.patch.object(fallback, "content_problems", lambda rows, saved: seen.append((rows, saved)) or []):
            self.assertTrue(fallback._numbers_match(self.dir / "out.csv", "2027-01-03"))
        self.assertEqual([{r["player_norm"] for r in side} for side in seen[0]], [{"hou one", "hou two", "hou three"}] * 2)

    def test_the_stale_bake_check_after_the_cutoff(self):
        for committed, code in (("2027-01-04", None), ("2026-12-30", "STALE_FALLBACK_ESPN:anchor=2026-12-30,latest=2027-01-04,days=5")):
            said = []
            self.clock(TUESDAY)
            with mock.patch.object(fallback, "_supabase_latest", lambda: "2027-01-05"), \
                    mock.patch.object(fallback, "build_payload", lambda *a, _f=fallback.build_payload, **k: said.append(_f(*a, **k)) or said[-1]):
                fallback.run(["--owner", "t", "--chain-outcome", "success", "--dry-run", "--espn-csv", str(self.csv("c.csv", 1, committed))])
            self.assertEqual(said[0]["p_error_code"], code)


class EspnPull(Clock):
    """b, c and d for the pull that writes the CSV the site is built from."""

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

    def test_b_the_average_stays_on_week_17_once_every_game_is_played(self):
        before = self.pull(16, THU_NIGHT)[1]
        for moment in (SUN_NIGHT, MON_NIGHT):
            code, rows, _, meta = self.pull(17, moment)
            self.assertEqual(code, 0)
            self.assertEqual({r["weeks_covered"] for r in rows}, {"17-17"})
            self.assertEqual({r["hold_weeks_covered"] for r in rows}, {"17-18"})
            self.assertEqual({r["espn_snapshot_date"] for r in rows}, {moment.date().isoformat()})
            same = lambda rs: [(r["player"], r["ros_half_ppr"], r["hold_half_ppr"]) for r in rs]  # noqa: E731
            self.assertEqual(same(rows), same(before))
            self.assertEqual(meta["ros_weeks"], [17])

    def test_after_the_cutoff_the_committed_csv_is_handed_on_unchanged_whatever_its_date(self):
        for made in (MON_NIGHT, at(2027, 1, 2), at(2026, 12, 30)):    # also after a missed Monday
            final = self.pull(17 if made == MON_NIGHT else 16, made)[1]
            for moment in LATER:
                for played in (17, 18):
                    with mock.patch.object(pull, "api_get", side_effect=AssertionError("ESPN must not be read")):
                        code, rows, _, meta = self.pull(played, moment, final)
                    self.assertEqual((code, rows, meta["vintage"], meta["ros_weeks"]), (0, final, made.date().isoformat(), [17]))

    def test_a_page_that_calls_week_17_played_before_week_17_still_fails(self):
        code, rows, weekly, meta = self.pull(17, at(2026, 12, 26))
        self.assertNotEqual(code, 0)
        self.assertEqual((rows, weekly, meta), (None, None, None))

    def test_the_weekly_store_goes_on_saving(self):
        final = self.pull(17, MON_NIGHT)[1]
        for moment in (MON_NIGHT, *LATER):
            with tempfile.TemporaryDirectory() as out:
                code, rows, _, _ = self.pull(17, moment, final, WEEKLY_OUT=Path(out))
                self.assertEqual((code, rows), (0, None))
                self.assertTrue(list(Path(out).iterdir()))


class AfterWeek17(Clock):
    def test_a_kept_row_corrected_by_hand_is_used_and_stays(self):
        # A bad last save before a kickoff: someone edits the row in rows.json, during the week or after the cutoff.
        for source in SAVES:
            for edited_after in (SUNDAY, TUESDAY):
                self.path.unlink(missing_ok=True)
                for moment in (*BUILDS, *LATER):
                    got = self.build(source, moment)
                    if moment == edited_after:
                        doc = json.loads(self.path.read_text())
                        row = next(r for r in doc["sources"][source]["rows"] if r["player_key"] == 1)
                        row.update({f"per_game_{s}": 7.5 for s in ("standard", "half_ppr", "ppr")})
                        self.path.write_text(json.dumps(doc))
                    if moment > edited_after:
                        self.assertEqual(rates(got)[1], 7.5, (source, edited_after, moment))
                self.assertEqual(rates(got), {**self.final_rates(source), 1: 7.5}, (source, edited_after))

    """From the cutoff on: the numbers the site already has, whatever job runs late or twice."""

    def test_nothing_saved_later_is_used(self):
        for source in SAVES:
            self.path.unlink(missing_ok=True)
            last = self.week(source)
            kept = self.path.read_bytes()
            self.assertEqual(rates(last), self.final_rates(source))
            for moment in (*LATER, TUESDAY):
                got = self.build(source, moment)
                self.assertEqual(rates(got), rates(last), (source, moment))
                self.assertEqual(got["vintage_date"], last["vintage_date"])
                self.assertEqual(self.path.read_bytes(), kept)

    def test_a_week_of_failed_jobs_ends_on_what_the_site_has(self):
        # No build after Sunday morning: HOU stays on the Sunday number the site shows, not on one it never showed.
        shown = self.week("cbsros", SUNDAY)
        for moment in LATER:
            self.assertEqual(rates(self.build("cbsros", moment)), rates(shown))

    def test_a_first_build_after_the_cutoff_takes_what_was_saved_before_it(self):
        # Kept rows lost, and HOU's game postponed: the store's saves from before the cutoff, never Tuesday's.
        self.schedule = [{**g, "gameday": "2027-01-06"} if g["home_team"] == "GB" else g for g in SCHEDULE]
        for source, want in (("cbsros", {"BAL": 1, "DET": 2, "HOU": 5}), ("razzball", {"BAL": 1, "DET": 1, "HOU": 3})):
            self.path.unlink(missing_ok=True)
            first = self.build(source, at(2027, 1, 5, 14))
            self.assertEqual(rates(first), {k: rate(k, want[v[2]]) for k, v in MEN.items()}, source)
            for moment in (at(2027, 1, 5, 15), AFTER):
                self.assertEqual(rates(self.build(source, moment)), rates(first))

    def test_a_later_save_asks_for_no_rebuild(self):
        self.clock(TUESDAY)
        with mock.patch.object(vintage, "check_source", lambda s: {"current_vintage": "2027-01-05"}, create=True), \
                mock.patch.object(vintage, "get_current_vintage", lambda s: "2027-01-05"), \
                mock.patch.object(vintage, "get_fixture_vintage", lambda s, d: "2027-01-04"):
            got = vintage.check_all_sources()["sources"]
        self.assertEqual({s: got[s]["changed"] for s in final_week.PROJECTIONS}, {s: False for s in final_week.PROJECTIONS})
        self.assertTrue(got["fantasycalc"]["changed"])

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
        got = history.projection_entries_from_tables([raw(d) for d in ("2026-12-28", "2026-12-29", "2027-01-04", "2027-01-05")])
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
        self.assertEqual({e["state"] for e in week_state.annotate_source_weeks(weeks, MON_NIGHT).values()}, {"current"})
        for moment, other in ((TUESDAY, "lagging"), (AFTER, "stale")):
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

    def health(self, source, moment):
        with mock.patch.object(health, "fetch_table_summary", side_effect=AssertionError("later saves are not compared")):
            entry, _ = health.verify_source(source, sources_root=self.dir / "raw", nfl_week=18, check_date=moment.date(),
                                            prev_entry=None, checked_at="now")
        old = {"sources": {source: {**entry, "db_latest_arrived_at": "2027-01-04T18:00:00+00:00"}}}
        return entry, monitor_alerts.source_stuck_alerts(old, at(2027, 2, 1))

    def imported(self, source, day):
        self.clock(TUESDAY)
        espn = [{"id": k, "player_key": k, "player_norm": v[0].lower(), "week": 2, "scoring": "half_ppr", "ros_half_ppr": 20.0 + k,
                 "r_receptions": 0.0, "weeks_covered": "17-17", "espn_snapshot_date": day, "source_content_date": None,
                 "created_at": f"{day}T18:00:00+00:00", "_written_at": f"{day}T18:00:00+00:00", "pulled_at": f"{day}T18:00:00+00:00"}
                for k, v in MEN.items()]
        saves = [(day, f"{day}T15:26:00+00:00", ())]
        tabs = {**self.tables(TUESDAY, cbsros=saves, razzball=saves), "espn_season_projections": espn}
        with mock.patch.multiple(importer, fetch_supabase_rows=Backend(tabs), fetch_player_names=lambda ks: {k: MEN[k][0] for k in ks},
                                 fetch_player_positions=lambda ks: {k: MEN[k][1] for k in ks},
                                 fixture_pos_team=lambda: {k: (v[1], v[2]) for k, v in MEN.items()}):
            importer.import_source(source, output_dir=self.dir / "raw")

    def test_import_health_stays_ok_for_a_source_that_was_current_at_the_cutoff(self):
        for source in final_week.PROJECTIONS:
            self.imported(source, "2027-01-04")
            for moment in LATER:
                entry, alerts = self.health(source, moment)
                self.assertEqual((entry["status"], entry["content_vintage"], entry.get("final_week")),
                                 ("ok", "2027-01-04", 17), (source, moment, entry["failure_reason"]))
                self.assertEqual(alerts, [])

    def test_import_health_counts_the_newest_save_not_the_kept_players(self):
        # In the week: a man dropped after the game is kept, a man first listed after it is left out. The table is as saved.
        self.men[5] = ("Bal New", "WR", "BAL")
        for source in SAVES:
            saves = [(*s[:3], (5,) if n < 2 else (1, 2)) for n, s in enumerate(SAVES[source])]
            self.path.unlink(missing_ok=True)
            for moment in (THURSDAY, SUNDAY):
                self.clock(moment)
                tabs = self.tables(moment, **{source: saves})
                with mock.patch.multiple(importer, fetch_supabase_rows=Backend(tabs),
                                         fetch_player_names=lambda ks: {k: self.men[k][0] for k in ks},
                                         fetch_player_positions=lambda ks: {k: self.men[k][1] for k in ks},
                                         fixture_pos_team=lambda: {k: (v[1], v[2]) for k, v in self.men.items()}):
                    importer.import_source(source, output_dir=self.dir / moment.date().isoformat(), final=final_week.FinalWeek(self.path))
            with mock.patch.object(health, "fetch_table_summary", Backend(tabs)):
                entry, _ = health.verify_source(source, sources_root=self.dir / moment.date().isoformat(), nfl_week=17,
                                                check_date=moment.date(), prev_entry=None, checked_at="now")
            self.assertEqual((entry["status"], entry["failure_reason"]), ("ok", None), source)
        # A row saved after the import is a note. The kept back must not make it look like a position that shrank.
        rows = tabs["razzball_projections"]
        newest = max(rows, key=lambda r: (r["razzball_snapshot_date"], r["pulled_at"]))
        with mock.patch.object(health, "fetch_table_summary", Backend({**tabs, "razzball_projections": [*rows, {**newest, "player_key": 99, "pos": "TE"}]})):
            entry, _ = health.verify_source("razzball", sources_root=self.dir / SUNDAY.date().isoformat(), nfl_week=17,
                                            check_date=SUNDAY.date(), prev_entry=None, checked_at="now")
        self.assertIn("COUNT_DRIFT (non-blocking)", entry["failure_reason"])

    def test_import_health_goes_on_flagging_a_source_last_saved_on_wednesday(self):
        for source in ("espn", "razzball"):      # CBS has no age rule here, on main neither; the pulse below has one
            self.imported(source, "2026-12-30")
            for moment in LATER:
                entry, alerts = self.health(source, moment)
                self.assertNotEqual(entry["status"], "ok", (source, moment))
                self.assertIn("5", entry["failure_reason"])     # its age at the cutoff, not growing with the winter
                self.assertEqual(len(alerts), 1, (source, moment))

    def pulse(self, source, moment, previous=None, wrong=None, hold=None, store_until=None):
        """The pulse's result for a source whose chart shows the kept rows (`wrong`: one player's chart number is off)."""
        players = [{"player_key": k, "id": str(k), "full_name": n, "position": p, "active": True, "team_id": None}
                   for k, (n, p, _) in MEN.items()]
        keys = {n.lower(): k for k, (n, _, _) in MEN.items()}
        entry = json.loads(self.path.read_text())["sources"][source]
        served = {r["player_key"]: r["per_game_half_ppr"] for r in entry["rows"]}
        section = {"lineage": {"raw_vintage": entry["vintage"], "raw_built_at": "2027-01-06T00:00:00+00:00"}, "carried": [],
                   "combos": {c: {"native": {n: served[k] - (3 if k == wrong else 0) for n, k in keys.items()}}
                              for c in fp.SITE_COMBO.values()}}
        if hold:
            section["validationHold"] = hold
        with mock.patch.object(importer, "fixture_pos_team", lambda: {k: (v[1], v[2]) for k, v in MEN.items()}), \
                mock.patch.object(final_week, "STATE_PATH", self.path), \
                mock.patch.object(fp, "read_projection_publisher", side_effect=AssertionError("Week 18 is nothing to compare with")), \
                mock.patch.object(fp.projection_module(source), "chart_drops", lambda rows, *a, **k: {}, create=True):
            return fp.check_projection(source, fetch=None, store=Store(self.tables(store_until or moment)),
                                       ident=fp.Identity.load(players), site_doc={"player_keys": keys, "sources": {source: section}},
                                       site_error=None, report=None, report_where="none", now=moment, extras={}, previous=previous)[0]

    GOOD = {"stages": {n: {"status": "green", "summary": "before"} for n in ("publisher_vs_stored", "freshness", "scrape_validity")}}
    reds = staticmethod(lambda result: [n for n, s in result["stages"].items() if s["status"] == "red"])

    def test_the_pulse_raises_nothing_for_week_18_numbers_or_age_and_still_sees_a_wrong_chart(self):
        for source in SAVES:
            self.path.unlink(missing_ok=True)
            self.week(source)
            for moment in LATER:
                for wrong in (None, 11):
                    got = self.pulse(source, moment, self.GOOD, wrong)
                    self.assertEqual(self.reds(got), [] if wrong is None else ["stored_vs_chart"], (source, moment, got["stages"]))
                    self.assertIsNone(got["hold"]) if wrong is None else self.assertEqual(got["hold"]["stage"], "stored_vs_chart")

    def test_a_red_hold_goes_into_the_freeze_and_only_a_verified_copy_ends_it(self):
        self.week("cbsros")
        red = {"stages": {**self.GOOD["stages"], "publisher_vs_stored": {"status": "red", "summary": "6.0 points off"}}}
        hold = {"reason": fp.HOLD_PREFIX + "publisher_vs_stored", "stage": "publisher_vs_stored", "hold_level": "red",
                "since": "2027-01-04T20:00:00+00:00", "restored_from": "2027-01-03"}
        previous = red
        for moment in (*LATER, at(2027, 2, 1)):       # pulse after pulse, each reading the one before
            previous = self.pulse("cbsros", moment, previous, hold=hold)
            self.assertEqual(self.reds(previous), ["publisher_vs_stored"], moment)
            self.assertEqual((previous["hold"]["stage"], previous["hold"].get("hold_level", "red")), ("publisher_vs_stored", "red"))
            self.assertEqual(previous["stages"]["publisher_vs_stored"]["summary"],
                             "final for the season, as last judged before the cutoff: 6.0 points off")
        # The site's own hold is enough when the pulse before is lost or was never red.
        for lost in (None, self.GOOD):
            self.assertEqual(self.reds(self.pulse("cbsros", TUESDAY, lost, hold=hold)), ["publisher_vs_stored"])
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

    def test_a_source_last_saved_on_wednesday_stays_red_after_the_cutoff(self):
        old = [s for s in CBS if s[0] <= "2026-12-30"] + [("2026-12-30", "2026-12-30T15:26:00+00:00", ())]
        self.week("cbsros", saves=old)
        for moment in LATER:
            got = self.pulse("cbsros", moment, self.GOOD)
            self.assertEqual(self.reds(got), ["freshness"], moment)
            self.assertIn("5 d old", got["stages"]["freshness"]["summary"])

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
        self.assertEqual((int(week), datetime.fromisoformat(moment)), (gr.LAST_COUNTED_WEEK, final_week.final_at()))

    def test_final_is_said_of_data_built_after_the_cutoff_and_not_by_the_readers_clock(self):
        # A build from Monday 22:59 Central is not called final on Tuesday: the next one is, on the same numbers.
        got = node("const window={DDF:{}};" + self.label + "Date.now=()=>Date.parse('2027-03-01');const out={};for(const [w,t] of "
                   "[[17,'2027-01-05T04:59:59Z'],[17,'2027-01-05T05:00:00Z'],[17,'2027-01-04T23:30:00-06:00'],"
                   "[17,'2027-01-13T15:00:00Z'],[16,'2027-01-13T15:00:00Z'],[17,null],[17,undefined]])"
                   "out[w+' '+t]=window.DDF.weekLabel(w,t);console.log(JSON.stringify(out))")
        self.assertEqual(got, {"17 2027-01-05T04:59:59Z": "Week 17", "17 2027-01-05T05:00:00Z": "Final: Week 17",
                               "17 2027-01-04T23:30:00-06:00": "Final: Week 17", "17 2027-01-13T15:00:00Z": "Final: Week 17",
                               "16 2027-01-13T15:00:00Z": "Week 16", "17 null": "Week 17", "17 undefined": "Week 17"})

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
            got = self.summary(moment, 18)
            rows = {r["key"]: r for r in got["rows"]}
            for key, name in (("espn", "ESPN"), ("cbsros", "CBS rest-of-season"), ("razzball", "Razzball")):
                self.assertTrue(rows[key]["final"])
                self.assertFalse(rows[key]["stale"])
                self.assertEqual(rows[key]["reason"], "Final: Week 17. DDF Value counts no later week, so it keeps the last "
                                                      f"Week 17 projections from {name}.")
            self.assertIn("has stopped publishing its chart for the season", rows["cbs"]["reason"])   # JEG-1930, unchanged
            self.assertEqual((got["final"], got["dot"]),
                             (4, "All sources fresh (4 final for the season)"))

    def test_the_freshness_page_says_when_a_final_source_is_held(self):
        rows = {r["key"]: r["reason"] for r in self.summary(TUESDAY, 18, cbsros="red", razzball="amber", cbs="red")["rows"]}
        self.assertEqual(rows["cbsros"], "Final: Week 17, but held: its last numbers did not pass our checks, so DDF Value leaves it out.")
        self.assertIn("keeps the last Week 17 projections from Razzball", rows["razzball"])    # amber: still in DDF Value
        self.assertIn("has stopped publishing its chart for the season", rows["cbs"])


if __name__ == "__main__":
    unittest.main()
