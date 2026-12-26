"""JEG-2109, PR 2 (Jeremy, 2026-12-24, "A"): "Freeze the last Week 17 values and label them final."

The end of the 2026 season, one class per moment. Every clock is injected and every capture is made up here.

  Week 17 = Tuesday 2026-12-29 to Monday 2027-01-04. BAL-CIN play Thursday, most teams by Sunday, HOU-GB last (Monday).
  a  some games played: a team whose game is over keeps its last number from before the game
  b  the last game is over: ESPN's average stays on Week 17, nothing fails
  c  the Tuesday after: later captures are saved and never used, the site's week stays 17, every check calls it final
  d  after Week 18 and the season: the same numbers, from any late or repeated job

No network, no Supabase, no dist. Node for the page's own functions.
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
import source_lateness  # noqa: E402
import verify_import_health as health  # noqa: E402
import week_state  # noqa: E402
from lib import final_week  # noqa: E402
from tests.test_egress_trims_jeg793 import Backend  # noqa: E402
from tests.test_jeg2109_week17_cap import pull, run_pull  # noqa: E402

CT = ZoneInfo("America/Chicago")
at = lambda y, m, d, h=12, mi=0: datetime(y, m, d, h, mi, tzinfo=CT)  # noqa: E731
THU_NIGHT, SUN_NIGHT = at(2026, 12, 31, 23), at(2027, 1, 3, 22)
MON_NIGHT = at(2027, 1, 4, 22, 45)          # b: HOU-GB is over, still Monday in New York
TUESDAY = at(2027, 1, 5, 9)                 # c
AFTER = at(2027, 1, 13, 9)                  # d: Week 18 and the season are over
LATER = (TUESDAY, AFTER)

# player key -> (name, position, team). Half PPR is 20 + key while Week 17 counts, 5 + key on Week 18 alone.
MEN = {1: ("Bal One", "RB", "BAL"), 2: ("Bal Two", "WR", "BAL"), 3: ("Bal Three", "WR", "BAL"), 4: ("Bal Four", "TE", "BAL"),
       11: ("Det One", "RB", "DET"), 12: ("Det Two", "WR", "DET"), 13: ("Det Three", "WR", "DET"),
       21: ("Hou One", "RB", "HOU"), 22: ("Hou Two", "WR", "HOU"), 23: ("Hou Three", "WR", "HOU")}
TEAM_OF = {k: v[2] for k, v in MEN.items()}
BOTH = lambda k: 20.0 + k    # noqa: E731
ONLY_18 = lambda k: 5.0 + k  # noqa: E731


class Clock(unittest.TestCase):
    def setUp(self):
        self.addCleanup(nfl_week.set_clock, None)

    def clock(self, moment):
        nfl_week.set_clock(moment)


def capture(source, day, played=(), without=()):
    """One saved capture: every man, on Week 18 alone when his team is in `played`."""
    table = {"cbsros": ("cbs_snapshot_date", "gp"), "razzball": ("razzball_snapshot_date", "games_reported")}[source]
    out = []
    for k, (name, pos, team) in MEN.items():
        if k in without:
            continue
        gone = team in played
        rate, games = (ONLY_18 if gone else BOTH)(k), 1.0 if gone else 2.0
        out.append({"id": f"{day}-{k:03d}", "player_key": k, "player_norm": name.lower(), "pos": pos, "team": team,
                    "week": 2, table[0]: day, "source_content_date": day, table[1]: games, "receptions": 0,
                    "pulled_at": f"{day}T18:00:00+00:00", "created_at": f"{day}T18:00:00+00:00",
                    "_written_at": f"{day}T18:00:00+00:00", "raw_stats": None, "health": None,
                    **{f"per_game_{s}": rate for s in ("standard", "half_ppr", "ppr")},
                    **{f"ros_{s}": rate * games for s in ("standard", "half_ppr", "ppr")}})
    return out


SUNDAY_PLAYED = ("BAL", "DET")
ALL_PLAYED = ("BAL", "DET", "HOU")
# What CBS and Razzball leave in the store. CBS drops a game within hours; Razzball only with its next week's label.
CBS = (capture("cbsros", "2026-12-28") + capture("cbsros", "2026-12-30") + capture("cbsros", "2026-12-31")
       + capture("cbsros", "2027-01-02", ("BAL",)) + capture("cbsros", "2027-01-04", SUNDAY_PLAYED)
       + capture("cbsros", "2027-01-05", ALL_PLAYED) + capture("cbsros", "2027-01-12", ALL_PLAYED))
RAZZBALL = (capture("razzball", "2027-01-03") + capture("razzball", "2027-01-04")
            + capture("razzball", "2027-01-05", ALL_PLAYED) + capture("razzball", "2027-01-08", ALL_PLAYED))
ESPN = [{"id": k, "player_key": k, "player_norm": v[0].lower(), "week": 2, "scoring": "half_ppr", "ros_half_ppr": BOTH(k),
         "r_receptions": 0.0, "weeks_covered": "17-17", "espn_snapshot_date": "2027-01-04",
         "source_content_date": None, "created_at": "2027-01-04T18:00:00+00:00",
         "_written_at": "2027-01-04T18:00:00+00:00", "pulled_at": "2027-01-04T18:00:00+00:00"} for k, v in MEN.items()]


def tables(until="9999"):
    upto = lambda rows, c: [r for r in rows if r[c] <= until]  # noqa: E731
    return {"cbs_ros_projections": upto(CBS, "cbs_snapshot_date"),
            "razzball_projections": upto(RAZZBALL, "razzball_snapshot_date"), "espn_season_projections": ESPN}


def build(source, until="9999"):
    """The import's own snapshot of what the store holds."""
    with mock.patch.multiple(importer, fetch_supabase_rows=Backend(tables(until)),
                             fetch_player_names=lambda ks: {k: MEN[k][0] for k in ks},
                             fetch_player_positions=lambda ks: {k: MEN[k][1] for k in ks},
                             fixture_pos_team=lambda: {k: (v[1], v[2]) for k, v in MEN.items()}):
        return {"cbsros": importer.build_cbsros_snapshot, "razzball": importer.build_razzball_snapshot}[source]()[0]


def rates(snapshot):
    return {r["player_key"]: r.get("per_game_half_ppr", r.get("rz_half_ppr_ppg")) for r in snapshot["rows"]}


class Calendar(Clock):
    def test_the_dates_come_from_the_season_calendar(self):
        self.assertEqual((final_week.week_start(), final_week.last_day()), (date(2026, 12, 29), date(2027, 1, 4)))
        for moment, final in ((THU_NIGHT, False), (SUN_NIGHT, False), (MON_NIGHT, False), (TUESDAY, True), (AFTER, True)):
            self.clock(moment)
            self.assertEqual(final_week.is_final(), final, moment)

    def test_moving_the_calendar_to_the_next_season_ends_it(self):
        self.clock(at(2027, 9, 14))
        self.assertTrue(final_week.is_final())
        with mock.patch.multiple(nfl_week, SEASON=2027, CONTENT_WEEK_1_START=date(2027, 9, 7)):
            self.assertFalse(final_week.is_final())
            self.assertTrue(final_week.usable("2027-09-14"))
            self.assertEqual(final_week.final_weeks(), {})
            self.assertEqual(week_state.season_end(), {})   # the config is the 2026 season's

    def test_the_config_names_the_same_week_and_sources(self):
        ends = week_state.season_end()
        self.assertEqual({s: ends.get(s) for s in final_week.PROJECTIONS},
                         {s: gr.LAST_COUNTED_WEEK for s in final_week.PROJECTIONS})


class DuringWeek17(Clock):
    """a: some games are played."""

    def test_a_played_team_keeps_its_last_number_from_before_its_game(self):
        got = build("cbsros", "2027-01-04")
        self.assertEqual(got["vintage_date"], "2027-01-04")
        self.assertEqual(rates(got), {k: BOTH(k) for k in MEN})
        self.assertEqual({r["player_key"]: r.get("kept_from") for r in got["rows"]},
                         {k: {"BAL": "2026-12-31", "DET": "2027-01-02", "HOU": None}[TEAM_OF[k]] for k in MEN})

    def test_before_the_week_and_before_any_game_nothing_changes_and_nothing_more_is_read(self):
        for until in ("2026-12-28", "2026-12-31"):
            store = Backend(tables(until))
            with mock.patch.object(importer, "fetch_supabase_rows", store):
                rows = [r for r in CBS if r["cbs_snapshot_date"] == until]
                got = importer.keep_counted_week(rows, until, table="cbs_ros_projections", date_key="cbs_snapshot_date",
                                                 games_key="gp", columns=importer.CBSROS_KEEP_COLS, team_of=TEAM_OF)
            self.assertIs(got, rows)
            self.assertEqual(store.rows_read, 0)

    def test_the_switch(self):
        with mock.patch.object(final_week, "KEEP_PLAYED_TEAMS", False):
            got = rates(build("cbsros", "2027-01-04"))
        self.assertEqual(got, {k: (ONLY_18 if TEAM_OF[k] in SUNDAY_PLAYED else BOTH)(k) for k in MEN})

    def test_a_game_dropped_player_by_player_is_not_taken_half_way(self):
        # 01-02 still counts the game for most of BAL, but three men have already lost it.
        team = {k: "BAL" for k in range(1, 11)}
        full = {k: 2 for k in team}
        half = {**full, 1: 1, 2: 1, 3: 1}
        done = {k: 1 for k in team}
        days = {"2026-12-31": full, "2027-01-02": half, "2027-01-03": done}
        self.assertEqual(set(final_week.held_days(days, "2027-01-03", team).values()), {"2026-12-31"})
        # Two injured men are not the source dropping the game.
        days["2027-01-02"] = {**full, 1: 1, 2: 1}
        self.assertEqual(set(final_week.held_days(days, "2027-01-03", team).values()), {"2027-01-02"})

    def test_a_team_never_seen_with_the_game_keeps_the_newest_capture(self):
        got = final_week.held_days({"2027-01-03": {1: 1, 2: 1}}, "2027-01-03", {1: "BAL", 2: "BAL"})
        self.assertEqual(got, {1: "2027-01-03", 2: "2027-01-03"})

    def test_the_pulse_checks_the_same_rows_the_import_prices(self):
        mod = fp.projection_module("cbsros")
        with mock.patch.object(importer, "fixture_pos_team", lambda: {k: (v[1], v[2]) for k, v in MEN.items()}):
            store = Store(tables("2027-01-04"))
            kept = fp.counted_rows(store, mod, "2027-01-04", store.snapshot_rows(mod, "2027-01-04"))
        self.assertEqual({r["player_key"]: r["per_game_half_ppr"] for r in kept}, rates(build("cbsros", "2027-01-04")))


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

    def test_c_and_d_the_final_csv_is_handed_on_unchanged(self):
        final = self.pull(17, MON_NIGHT)[1]
        for moment in LATER:
            for played in (17, 18):
                with mock.patch.object(pull, "api_get", side_effect=AssertionError("ESPN must not be read")):
                    code, rows, _, meta = self.pull(played, moment, final)
                self.assertEqual((code, rows, meta["vintage"]), (0, final, "2027-01-04"))

    def test_a_missed_monday_is_made_up_on_the_same_week_and_day(self):
        saturday = self.pull(16, at(2027, 1, 2))[1]
        for committed in (None, saturday):
            code, rows, _, _ = self.pull(17, TUESDAY, committed)
            self.assertEqual(code, 0)
            self.assertEqual({(r["weeks_covered"], r["espn_snapshot_date"]) for r in rows}, {("17-17", "2027-01-04")})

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
    """c and d: the values, whatever job runs late or twice."""

    def test_later_captures_are_never_used(self):
        for source in ("cbsros", "razzball"):
            want = build(source, "2027-01-04")
            for until in ("2027-01-05", "9999"):
                got = build(source, until)
                self.assertEqual(got["vintage_date"], "2027-01-04")
                self.assertEqual(got["rows"], want["rows"], (source, until))
                self.assertEqual(rates(got), {k: BOTH(k) for k in MEN})

    def test_a_later_capture_asks_for_no_rebuild(self):
        store = Backend(tables())
        with mock.patch.multiple(vintage, _get_supabase_rows=store, _get_supabase_page=store):
            for source, day in (("cbsros", "2027-01-04"), ("razzball", "2027-01-04"), ("espn", "2027-01-04")):
                self.assertEqual(vintage.get_current_vintage(source), day)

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

    def test_import_health_is_ok_on_the_final_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.multiple(importer, fetch_supabase_rows=Backend(tables()),
                                     fetch_player_names=lambda ks: {k: MEN[k][0] for k in ks},
                                     fetch_player_positions=lambda ks: {k: MEN[k][1] for k in ks},
                                     fixture_pos_team=lambda: {k: (v[1], v[2]) for k, v in MEN.items()}):
                for source in final_week.PROJECTIONS:
                    importer.import_source(source, output_dir=root)
            for moment in LATER:
                for source in final_week.PROJECTIONS:
                    with mock.patch.object(health, "fetch_table_summary", Backend(tables())):
                        entry, _ = health.verify_source(source, sources_root=root, nfl_week=18, check_date=moment.date(),
                                                        prev_entry=None, checked_at="now")
                    self.assertEqual((entry["status"], entry["content_vintage"], entry.get("final_week")),
                                     ("ok", "2027-01-04", 17), (source, moment, entry["failure_reason"]))
                    old = {"sources": {source: {**entry, "db_latest_arrived_at": "2027-01-04T18:00:00+00:00"}}}
                    self.assertEqual(monitor_alerts.source_stuck_alerts(old, at(2027, 2, 1)), [])

    def test_the_pulse_holds_nothing_for_age_or_for_week_18_numbers(self):
        players = [{"player_key": k, "id": str(k), "full_name": n, "position": p, "active": True, "team_id": None}
                   for k, (n, p, _) in MEN.items()]
        ident = fp.Identity.load(players)
        keys = {n.lower(): k for k, (n, _, _) in MEN.items()}
        fixture = {k: (v[1], v[2]) for k, v in MEN.items()}
        with mock.patch.object(importer, "fixture_pos_team", lambda: fixture), \
                mock.patch.object(fp, "read_projection_publisher", side_effect=AssertionError("nothing to compare")):
            for source in ("cbsros", "razzball"):
                served = rates(build(source))
                for wrong in (None, 11):
                    native = {n: served[k] - (3 if k == wrong else 0) for n, k in keys.items()}
                    doc = {"player_keys": keys, "sources": {source: {
                        "lineage": {"raw_vintage": "2027-01-04", "raw_built_at": "2027-01-06T00:00:00+00:00"}, "carried": [],
                        "combos": {c: {"native": native} for c in fp.SITE_COMBO.values()}}}}
                    for moment in LATER:
                        with mock.patch.object(fp.projection_module(source), "chart_drops", lambda rows, *a, **k: {}, create=True):
                            result, _ = fp.check_projection(
                                source, fetch=None, store=Store(tables()), ident=ident, site_doc=doc, site_error=None,
                                report=None, report_where="none", now=moment, extras={})
                        reds = [n for n, s in result["stages"].items() if s["status"] == "red"]
                        # Age and the publisher's Week 18 numbers hold nothing; a wrong number on the chart still does.
                        self.assertEqual(reds, [] if wrong is None else ["stored_vs_chart"], (source, moment, result["stages"]))
                        self.assertEqual(result["stored_snapshot"], "2027-01-04")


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

    def test_the_page_uses_the_pipelines_week_and_day(self):
        week, day = re.search(r"LAST_WEEK = (\d+), LAST_DAY = '([\d-]+)'", self.label).groups()
        self.assertEqual((int(week), day), (gr.LAST_COUNTED_WEEK, final_week.last_day().isoformat()))

    def test_final_from_the_tuesday_and_not_before(self):
        got = node("const window={DDF:{}};" + self.label + "const out={};for(const [d,w] of "
                   "[['2026-12-26',16],['2027-01-04',17],['2027-01-05',17],['2027-01-13',17],['2027-01-13',16]])"
                   "{window.TRADE_VALUE_TODAY=d;out[d+' '+w]=window.DDF.weekLabel(w)}console.log(JSON.stringify(out))")
        self.assertEqual(got, {"2026-12-26 16": "Week 16", "2027-01-04 17": "Week 17", "2027-01-05 17": "Final: Week 17",
                               "2027-01-13 17": "Final: Week 17", "2027-01-13 16": "Week 16"})

    def test_every_place_that_states_the_week_says_it(self):
        chart = (REPO / "app/next/values-chart.js").read_text(encoding="utf-8")
        numbers = (REPO / "app/next/learn/numbers/numbers.js").read_text(encoding="utf-8")
        self.assertIn("DDF.weekLabel(m.week).toUpperCase()", chart)
        self.assertIn("DDF.weekLabel(m.week)", numbers)
        self.assertIn("DDF.weekLabel(week)", SITE)

    def summary(self, moment, chart_week):
        weeks = {s: {"served_week": 17} for s in final_week.PROJECTIONS} | {
            "fantasycalc": {"served_week": chart_week}, "cbs": {"served_week": 13}}
        status = {"nfl_week": 18, "source_weeks": week_state.annotate_source_weeks(weeks, moment), "held": []}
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
            self.assertEqual((got["final"], got["finalProjections"], got["dot"]),
                             (4, 3, "All sources fresh (4 final for the season)"))


if __name__ == "__main__":
    unittest.main()
