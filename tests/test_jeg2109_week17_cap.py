"""JEG-2109 (Jeremy, 2026-12-24, "A"): ESPN's rest-of-season average ends at Week 17. CBS and Razzball stay as they are.

1. The pull averages the unplayed weeks through LAST_COUNTED_WEEK and labels them so; the stored weekly rows still run
   through Week 18, and hold_* columns carry ESPN over every unplayed week.
2. The bake divides by that window's games, and holds Razzball (JEG-555) against ESPN through Week 18.
3. Two weeks whose averages end at different NFL weeks are never compared, by the saved window labels: every engine
   gives a reason instead of values, DDF Value itself does not move, and nothing is hidden once both weeks end alike.

No network, no Supabase, no dist.
"""
from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from datetime import datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
for p in (REPO, REPO / "pipelines", REPO / "pipelines" / "lib"):
    sys.path.insert(0, str(p))

import bake_players  # noqa: E402
import build_espn_section_from_ddf_leg as section  # noqa: E402
import build_razzball_ddf_leg as rz_leg  # noqa: E402
import build_week_history as history  # noqa: E402
import fidelity_pulse as fp  # noqa: E402
import games_remaining as gr  # noqa: E402
import nfl_week  # noqa: E402
import public_data_schema as ps  # noqa: E402
import save_espn_weekly as store  # noqa: E402
from canonical_players import Registry  # noqa: E402
from tests import test_bake_today_unboundlocal as harness  # noqa: E402
from tests import test_espn_pull_team_played_jeg574 as pulltest  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import PUBLIC_META, _node  # noqa: E402
from tests.test_jeg2098_missing_projection_text import widget_function  # noqa: E402
from tests.test_jeg2100_prior_week_holds import ANALYSIS, VALUE_MODEL, PriorWeek  # noqa: E402

pull = pulltest.pull
TEAM_IDS = pulltest.TEAM_IDS
# Rush yards ESPN projects per week: 50 (5 points), except Week 18's 200 (20 points).
YARDS = {w: 50.0 for w in range(1, 18)} | {18: 200.0}


def run_pull(played_through: int, yards=None, **patches):
    """pull.main() with every team's games through `played_through` played: (exit code, season rows, weekly rows, meta)."""
    yards = yards or (lambda tid, k: YARDS)

    def players(kind):
        out = []
        for tid in TEAM_IDS:
            for k in range(pulltest.PER_TEAM):
                p = pulltest._player(tid * 100 + k, tid, range(1, played_through + 1) if kind == "acts" else [], [])
                p["id"] = tid * 100 + k
                p["player"]["stats"] += [{"seasonId": 2026, "statSourceId": 1, "statSplitTypeId": 1, "scoringPeriodId": w,
                                          "stats": {"24": y}} for w, y in yards(tid, k).items()]
                out.append(p)
        return out

    data = {0: players("acts"), 1: players("proj")}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "files").mkdir()
        (d / "hidden").mkdir()
        paths = {"FILES": d / "files", "HIDDEN": d / "hidden", "LOG": d / "hidden" / "runs.log",
                 "SEASON_CSV": d / "files" / "season.csv", "WEEKLY_CSV": d / "files" / "weekly.csv",
                 "META": d / "hidden" / "meta.json", "SIDECAR": d / "hidden" / "side.json", "WEEKLY_OUT": None,
                 "FORCE": True, "ESPN_ROW_FLOORS": {}}
        with mock.patch.multiple(pull, **{**paths, **patches}), \
                mock.patch.object(pull, "fetch_position",
                                  lambda slot, source: data[source] if dict(pull.SLOTS)[slot] == "RB" else []), \
                mock.patch.object(pull, "load_team_map", lambda problems: dict(pulltest.TEAMS)), \
                mock.patch.object(pull, "canonical_registry", lambda problems: None), \
                mock.patch.object(pull, "resolve_identity",
                                  lambda imap, name, pos, problems, registry=None: (name.lower(), name)), \
                mock.patch.object(pull.time, "sleep", lambda s: None):
            code = pull.main()
        read = lambda f: list(csv.DictReader(io.StringIO(f.read_text()))) if f.exists() else None
        meta = d / "hidden" / "meta.json"
        return (code, read(paths["SEASON_CSV"]), read(paths["WEEKLY_CSV"]),
                json.loads(meta.read_text()) if meta.exists() else None)


class Pull(unittest.TestCase):
    def test_the_last_counted_week_is_the_seasons_own(self):
        cfg = json.loads((REPO / "config" / "lineup_parameters.json").read_text())
        self.assertEqual(gr.LAST_COUNTED_WEEK, cfg["defaults"]["league_weeks"]["playoff_weeks"][1])
        self.assertEqual(gr.LAST_COUNTED_WEEK, 17)

    def test_average_and_label_end_at_week_17(self):
        for played, label, games in ((15, "16-17", 2), (16, "17-17", 1)):
            code, rows, _, _ = run_pull(played)
            with self.subTest(label):
                self.assertEqual(code, 0)
                self.assertEqual({r["weeks_covered"] for r in rows}, {label})
                self.assertEqual({float(r["ros_half_ppr"]) for r in rows}, {5.0 * games})
                self.assertEqual({r["espn_projected_games"] for r in rows}, {str(games)})
                window = gr.window_from_rows(rows)
                self.assertEqual(set(gr.games_by_team(window, gr.load_byes()[0]).values()), {games})

    def test_stored_weekly_rows_still_run_through_week_18(self):
        _, _, weekly, _ = run_pull(15)
        self.assertEqual({int(r["week"]) for r in weekly}, set(range(1, 19)))

    def test_hold_columns_cover_week_18(self):
        _, rows, _, _ = run_pull(15)
        self.assertEqual({(float(r["hold_half_ppr"]), r["hold_projected_games"], r["hold_weeks_covered"]) for r in rows},
                         {(30.0, "3", "16-18")})

    def test_a_week_18_only_player_is_not_eligible_but_keeps_his_hold_reference(self):
        code, rows, _, _ = run_pull(15, lambda tid, k: {18: 200.0} if k == 0 else YARDS)
        only = [r for r in rows if float(r["ros_half_ppr"]) == 0]
        self.assertEqual((code, len(only)), (0, len(TEAM_IDS)))
        self.assertEqual({(r["eligible"], r["espn_projected_games"], float(r["hold_half_ppr"])) for r in only},
                         {("False", "0", 20.0)})

    def test_nothing_left_to_count_fails_and_writes_nothing(self):
        # A page that calls Week 17 played before Week 17 has begun is broken. The last good files stay. From Week 17 on
        # it is true, and the average stays on Week 17 (tests/test_jeg2109_final_week.py), so the clock is fixed here.
        early = datetime(2026, 12, 26, 12, tzinfo=ZoneInfo("America/Chicago"))
        nfl_week.set_clock(early)
        self.addCleanup(nfl_week.set_clock, None)
        for played in (17, 18):
            with self.subTest(played=played), mock.patch.object(pull, "now_ct", lambda: early):
                code, rows, weekly, meta = run_pull(played)
                self.assertNotEqual(code, 0)
                self.assertEqual((rows, weekly, meta), (None, None, None))

    def test_the_same_numbers_over_another_window_are_new_content(self):
        same = lambda tid, k: {w: 50.0 for w in range(1, 18)}      # Week 18 projects 0: equal totals either way
        hashes = {json.dumps(run_pull(15, same, LAST_COUNTED_WEEK=last)[3]["payload_hash"]) for last in (17, 18)}
        self.assertEqual(len(hashes), 2)


ESPN_COLS = ["player", "pos", "team", "eligible", "espn_snapshot_date", "r_pass_yds", "r_pass_tds", "r_rush_yds",
             "r_rush_tds", "r_receptions", "r_rec_yds", "r_rec_tds", "weeks_covered", "ros_half_ppr",
             "espn_projected_games", "has_espn_projection"]
HOLD_COLS = ["hold_half_ppr", "hold_receptions", "hold_projected_games", "hold_weeks_covered"]


class StoreSb:
    """Supabase for save_espn_weekly.main: the pull's own players on every team's 18 games; keeps what is posted."""

    def __init__(self, captured):
        self.captured, self.posts = captured, {}

    def get_all(self, table, params=""):
        if table == "players":
            return [{"id": f"u{tid}-{k}", "player_key": tid * 100 + k, "full_name": f"Back {tid * 100 + k}", "position": "RB",
                     "active": True, "metadata": {}} for tid in TEAM_IDS for k in range(pulltest.PER_TEAM)]
        if table == "teams":
            return [{"id": tid, "abbreviation": pulltest.TEAMS[tid]} for tid in TEAM_IDS]
        if table == "games":
            return [{"id": f"g{w}-{home}", "week": w, "home_team_id": home, "away_team_id": away, "starts_at": None}
                    for w in range(1, 19) for home, away in zip(TEAM_IDS[::2], TEAM_IDS[1::2])]
        return []

    def get(self, table, params=""):
        return [{"id": 1}] if self.captured else []

    def post(self, table, rows, params="", prefer=""):
        self.posts.setdefault(table, []).extend(rows)


class WeeklyStore(unittest.TestCase):
    """espn-weekly-store.yml: `pull --weekly-out DIR && save` at the end of the season, against the real row floors.
    640 players, as many as ESPN's Week 18 has (1,935 rows in 3 scoring formats)."""

    PER_TEAM = 20
    # (now, games played through, week the capture is filed under). Week 17's last game is Sunday 2027-01-03.
    CLOCKS = {"week 17, played": ("2027-01-04T12:40:00+00:00", 17, 17),
              "week 18": ("2027-01-07T12:40:00+00:00", 17, 18),
              "after the season": ("2027-01-12T12:40:00+00:00", 18, 18)}
    # Weeks left to store: the first daily run of content weeks 16, 17 and 18.
    WEEKS_LEFT = {3: ("2026-12-23T12:40:00+00:00", 15, 16), 2: ("2026-12-30T12:40:00+00:00", 16, 17),
                  1: ("2027-01-06T12:40:00+00:00", 17, 18)}

    def setUp(self):
        patch = mock.patch.object(pulltest, "PER_TEAM", self.PER_TEAM)
        patch.start()
        self.addCleanup(patch.stop)

    def store(self, now, played, yards=None, captured=None, **patches):
        """The two commands as the workflow chains them: (pull exit, season CSV, saver exit or None, what was posted)."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"DDF_NOW": now}):
            code, rows, weekly, meta = run_pull(played, yards, WEEKLY_OUT=Path(tmp) / "weekly", **patches)
            if played >= 17:
                self.assertEqual((rows, weekly, meta), (None, None, None))      # never an average
            if code:
                return code, None, {}
            # After the season Week 18's copies are stored already.
            sb = StoreSb(captured=played == 18 if captured is None else captured)
            clock = mock.Mock(wraps=datetime, now=lambda tz=None: datetime.fromisoformat(now))
            with mock.patch.object(store, "_sb", return_value=sb), \
                    mock.patch.object(store, "datetime", clock):
                saved = store.main(["--in", str(Path(tmp) / "weekly"), "--summary", str(Path(tmp) / "s.json")])
            self.report = json.loads((Path(tmp) / "s.json").read_text())["captures"]
            return code, saved, sb.posts

    @staticmethod
    def rows_by_week(posts):
        return dict(Counter(r["target_week"] for r in posts.get("source_projection_captures", [])))

    def test_a_full_copy_is_stored_with_3_2_and_1_weeks_left(self):
        for left, (now, played, week) in self.WEEKS_LEFT.items():
            with self.subTest(left=left):
                code, saved, posts = self.store(now, played)
                self.assertEqual((code, saved), (0, 0))
                stored = self.rows_by_week(posts)
                self.assertEqual(stored, dict.fromkeys(range(19 - left, 19), 1920))
                self.assertGreaterEqual(sum(stored.values()), store.pc.min_rows("espn", "week", week))   # the later check

    def test_a_short_copy_fails_with_3_2_and_1_weeks_left(self):
        # 15 of 20 players a team: 1,440 rows a week, 4,320 for three weeks. The other floors still pass.
        missing = lambda gone: lambda tid, k: {w: y for w, y in YARDS.items() if k < 15 or w not in gone}
        for left, (now, played, week) in self.WEEKS_LEFT.items():
            weeks = range(19 - left, 19)
            for gone in (set(weeks), {18}):                    # every week short; the last week alone
                with self.subTest(left=left, short=sorted(gone)):
                    code, saved, posts = self.store(now, played, missing(gone))
                    self.assertEqual((code, saved), (0, 1))
                    self.assertEqual(self.rows_by_week(posts), {})
                    self.assertIn(str(dict.fromkeys(sorted(gone), 1440)), self.report["error"])
                    self.assertTrue(posts["player_game_stats"] and posts["source_weekly_projections"])   # the rest is kept

    def test_a_pull_that_drops_a_week_cannot_lower_its_own_floor(self):
        row = lambda w, n: [{"target_week": w}] * n
        self.assertEqual(store.pc.espn_short_weeks(row(17, 1920), [17], 16), {18: 0})
        self.assertEqual(store.pc.espn_short_weeks([], [], 16), {17: 0, 18: 0})
        self.assertEqual(store.pc.espn_short_weeks(row(18, 1499), [18], 17), {18: 1499})
        self.assertEqual(store.pc.espn_short_weeks(row(18, 1500), [18], 17), {})

    def test_no_weeks_left_is_not_a_failure(self):
        # Week 18's copy was never stored, and its games are over: nothing to store. The capture check still reports it.
        now, played, week = self.CLOCKS["after the season"]
        code, saved, posts = self.store(now, played, captured=False)
        self.assertEqual((code, saved, self.rows_by_week(posts)), (0, 0, {}))
        self.assertIn("nothing left to capture", self.report["note"])
        cells = store.pc.required_cells(datetime.fromisoformat(now))
        self.assertIn((18, "sunday"), cells)
        self.assertIn("espn week sunday capture for content week 18: MISSING", store.pc.missing_captures({}, cells))

    def test_the_stored_copies_floor_follows_the_weeks_left(self):
        # Rows saved for content weeks 7 and 16 (12 and 3 weeks), and one week left.
        for week, real in ((7, 21312), (16, 5778), (17, 1935), (18, 1935)):
            floor = store.pc.min_rows("espn", "week", week)
            count = lambda n: {"espn": {(week, "midweek", "week"): n}}
            bad = lambda n: [p for p in store.pc.missing_captures(count(n), [(week, "midweek")]) if p.startswith("espn")]
            with self.subTest(week=week):
                self.assertEqual(floor, 1500 * max(1, 18 - week))
                self.assertEqual((bad(real), len(bad(floor - 1))), ([], 1))

    def test_results_and_projections_are_still_stored(self):
        players = len(TEAM_IDS) * self.PER_TEAM
        for name, (now, played, week) in self.CLOCKS.items():
            with self.subTest(name):
                code, saved, posts = self.store(now, played)
                self.assertEqual((code, saved), (0, 0))
                results = [r["game_id"].split("-")[0] for r in posts["player_game_stats"]]
                self.assertEqual((results.count(f"g{played}"), results.count(f"g{played + 1}")), (players, 0))
                week_18 = [r["projected_points"] for r in posts["projection_snapshots"] if r["week"] == 18]
                self.assertEqual(week_18, [20.0] * players * 3)                 # ESPN's own number, not an average
                captures = {(r["source_week"], r["target_week"]) for r in posts.get("source_projection_captures", [])}
                self.assertEqual(captures, set() if played == 18 else {(week, 18)})
                daily = [r["target_week"] for r in posts.get("source_weekly_projections", [])]
                self.assertEqual(daily.count(18), 0 if played == 18 else players)

    def test_a_short_espn_page_still_stores_nothing(self):
        code, saved, posts = self.store("2027-01-04T12:40:00+00:00", 17, ESPN_ROW_FLOORS={"RB": 10_000})
        self.assertNotEqual(code, 0)
        self.assertEqual((saved, posts), (None, {}))

    def test_the_workflow_chains_the_two_and_the_publishing_pull_does_not_ask_for_the_blocks(self):
        flows = REPO / ".github" / "workflows"
        self.assertRegex((flows / "espn-weekly-store.yml").read_text(encoding="utf-8"),
                         r"--weekly-out /tmp/espn_weekly &&\s+python3 pipelines/save_espn_weekly.py")
        self.assertNotIn("--weekly-out", (flows / "espn-supabase-sync.yml").read_text(encoding="utf-8"))


class Bake(harness.BakeTodayUnboundLocalTest):
    """The hermetic bake: weeks 16-17 counted, two backs shaped like Bucky Irving."""

    def rows(self, cols=ESPN_COLS + HOLD_COLS, window="16-17"):
        args = harness._args(self.tmpdir)
        today = harness._real_date.today().isoformat()
        base = {"pos": "RB", "espn_snapshot_date": today, "weeks_covered": window, "hold_weeks_covered": "16-18",
                "hold_receptions": "0.0", "has_espn_projection": "True"}
        data = [
            # Plays Week 17 (8 points) and Week 18 (20): 14 a game played. Razzball's 8 is 57% of that, and 100% of
            # his counted week alone.
            {**base, "player": "Test Player", "pos": "QB", "team": "BUF", "eligible": "True", "r_pass_yds": "200.0",
             "ros_half_ppr": "8.00", "espn_projected_games": "1", "hold_half_ppr": "28.00", "hold_projected_games": "2"},
            # ESPN projects him only in Week 18.
            {**base, "player": "Other Player", "team": "LA", "eligible": "False", "r_rush_yds": "0.0",
             "ros_half_ppr": "0.00", "espn_projected_games": "0", "hold_half_ppr": "20.00", "hold_projected_games": "1"},
            {**base, "player": "Free Agent RB", "team": "", "eligible": "True", "r_rush_yds": "200.0",
             "ros_half_ppr": "20.00", "espn_projected_games": "2", "hold_half_ppr": "30.00", "hold_projected_games": "3"},
        ]
        with open(args.espn_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(data)
        with open(args.razzball_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["player", "pos", "team", "rz_std_ppg", "rz_half_ppr_ppg", "rz_ppr_ppg"])
            w.writerows([["Test Player", "QB", "BUF", 8, 8, 8], ["Other Player", "RB", "LA", 8, 8, 8],
                         ["Free Agent RB", "RB", "", 8, 8, 8]])
        reg = Registry([
            {"player_key": k, "id": f"u{k}", "full_name": n, "position": p, "active": True, "team_id": t}
            for k, n, p, t in ((777, "Test Player", "QB", 10), (888, "Other Player", "RB", 20),
                               (999, "Free Agent RB", "RB", None))])
        with mock.patch.object(bake_players, "load_registry", return_value=reg), \
                mock.patch.object(bake_players, "query_all", side_effect=harness._fake_query_all), \
                mock.patch.object(bake_players, "load_preseason_ecr_ranks",
                                  return_value=({}, {"resolved": 0, "unmatched": 0})), \
                mock.patch.object(bake_players, "annotate_rows", lambda players, ranks: None), \
                mock.patch.object(bake_players, "build_dataset_status", side_effect=harness._stub_dataset_status):
            bake_players.bake(args)
        doc = json.loads((bake_players.FIXTURE_DIR / "players.json").read_text(encoding="utf-8"))
        self.meta = doc["meta"]
        return {p["name"]: p for p in doc["players"]}

    def test_rate_divides_by_the_counted_games(self):
        rows = self.rows()
        self.assertEqual(self.meta["ros_weeks"], "16-17")
        self.assertEqual(rows["Test Player"]["games_remaining"], 2)
        self.assertEqual(rows["Test Player"]["espn_ppg"]["half_ppr"], 4.0)       # 8 / 2, not 8 / 3
        self.assertEqual(rows["Free Agent RB"]["espn_ppg"]["half_ppr"], 10.0)    # 20 / 2, the window's length

    def test_razzball_is_held_against_espn_through_week_18(self):
        rows = self.rows()
        self.assertIn("57% of the ESPN/CBS mean 14.0", rows["Test Player"]["rz_held"])
        self.assertIsNone(rows["Test Player"].get("rz_ppg"))
        self.assertIn("40% of the ESPN/CBS mean 20.0", rows["Other Player"]["rz_held"])   # ESPN counts him 0
        self.assertNotIn("rz_held", rows["Free Agent RB"])                       # 8 against 30 / 3
        self.assertEqual(rows["Test Player"]["espn_hold_ppg"]["half_ppr"], 14.0)   # 28 / 2 played

    def test_the_leg_and_the_pulse_hold_the_players_the_bake_holds(self):
        """JEG-2181: Test Player's 8 is under 60% of ESPN per game played (14) and over it per team game (28 / 3)."""
        rows = self.rows()
        by_key = {p["player_key"]: p for p in rows.values()}
        eight = dict.fromkeys(("standard", "half_ppr", "ppr"), 8.0)
        self.assertIsNone(bake_players.razzball_outlier_reason(eight, dict.fromkeys(eight, 28 / 3), None))
        columns = [*rz_leg.SCORING_PG.values(), *fp.projection_module("razzball").GUARD_SCORINGS.values()]
        stored = [{"player_key": k, **dict.fromkeys(columns, 8.0)} for k in by_key]
        want = {k: p["rz_held"] for k, p in by_key.items() if p.get("rz_held")}
        self.assertEqual(set(want), {777, 888})
        leg = {r["player_key"]: rz_leg.hold_reason(r, by_key[r["player_key"]]) for r in stored}
        self.assertEqual({k: why for k, why in leg.items() if why}, want)
        self.assertEqual(fp.projection_module("razzball").chart_drops(stored, refs=by_key), want)

    def test_the_leg_reads_the_same_reference(self):
        # Per game played: 28 / 2 = 14, of which 5 is 36%. ESPN's counted rate (4.0) would release him.
        ref = self.rows()["Test Player"]
        self.assertEqual(bake_players.hold_espn_ppg(ref), ref["espn_hold_ppg"])
        self.assertEqual(bake_players.hold_espn_ppg({"espn_ppg": {"ppr": 3.0}}), {"ppr": 3.0})   # an older bake
        five = dict.fromkeys(("standard", "half_ppr", "ppr"), 5.0)
        self.assertIsNotNone(bake_players.razzball_outlier_reason(five, bake_players.hold_espn_ppg(ref), None))
        self.assertIsNone(bake_players.razzball_outlier_reason(five, ref["espn_ppg"], None))
        for path in (rz_leg.__file__, fp.projection_module("razzball").__file__):
            self.assertIn("hold_espn_ppg(ref)", Path(path).read_text(encoding="utf-8"))

    def test_a_shorter_window_without_hold_columns_fails_closed(self):
        with self.assertRaises(SystemExit) as cm:
            self.rows(cols=ESPN_COLS)
        self.assertIn("hold_", str(cm.exception))

    def test_an_older_csv_is_its_own_hold_reference(self):
        row = self.rows(cols=ESPN_COLS, window="16-18")["Test Player"]
        self.assertEqual(row["espn_hold_ppg"], row["espn_ros"])      # one projected game: his total is the rate


class Pulse(unittest.TestCase):
    def test_guard_reads_the_charts_own_hold_reference(self):
        class Ident:
            @staticmethod
            def resolve(name, pos):
                return 777, "exact"

            @staticmethod
            def resolve_any(name):
                return 777
        combo = lambda **extra: {"native": {"test-player": 4.0}, **extra}
        doc = lambda **extra: {"player_keys": {"test-player": 777},
                               "sources": {"espn": {"combos": {"half_12": combo(**extra)}}}}
        read = lambda d, **kw: [v for g in fp.projection_chart_grains(d, "espn", Ident(), **kw)[0].values()
                                for v in g.values()]
        number = lambda vals: [float(v if not isinstance(v, dict) else v["value"]) for v in vals]
        self.assertEqual(number(read(doc(hold_native={"test-player": 9.33}), field="hold_native")), [9.33])
        self.assertEqual(number(read(doc(hold_native={"test-player": 9.33}))), [4.0])      # the page's own numbers
        self.assertEqual(number(read(doc(), field="hold_native")), [4.0])                  # an older chart


class Windows(unittest.TestCase):
    ENTRY = staticmethod(lambda label=None: {"sources": {"espn": {"complete": True, **({"weeks_covered": label} if label else {})},
                                             "razzball": {"complete": True}}})

    def changes(self, before, now, served=None, week=16):
        return history.window_changes({week - 1: self.ENTRY(before), week: self.ENTRY(now)},
                                      {"espn": served} if served else {})

    def test_only_a_changed_last_week_is_a_change(self):
        self.assertEqual(self.changes(None, "16-17"), {"16": {"espn": {"from": 18, "to": 17}}})
        self.assertEqual(self.changes("15-18", "16-17"), {"16": {"espn": {"from": 18, "to": 17}}})
        for before, now in ((None, None), (None, "16-18"), ("15-18", "16-18"), ("16-17", "17-17")):
            self.assertEqual(self.changes(before, now, week=17), {}, (before, now))

    def test_the_served_week_is_judged_by_what_the_page_serves(self):
        served = {"week": 16, "weeks_covered": "16-17"}
        self.assertEqual(self.changes(None, "16-18", served), {"16": {"espn": {"from": 18, "to": 17}}})

    def test_history_saves_the_label_outside_the_fingerprint(self):
        doc = lambda label: {"meta": {"espn_snapshot": "2026-12-24", **({"ros_weeks": label} if label else {})}, "players": [
            {"player_key": 1, "espn_ppg": {"standard": 10.0, "half_ppr": 11.0, "ppr": 12.0}}]}
        entry = lambda label: next(e for e in history.projection_entries_from_players(doc(label), "t") if e["source"] == "espn")
        self.assertEqual(entry("16-17")["weeks_covered"], "16-17")
        self.assertNotIn("weeks_covered", entry(None))
        self.assertEqual(history.fingerprint(entry("16-17")), history.fingerprint(entry(None)))
        week = history.week_of_day("2026-12-24")
        docs = history.merge({}, [entry(None)], week, log=lambda *_: None)
        docs = history.merge(docs, [entry("16-17")], week, log=lambda *_: None)
        self.assertEqual(docs[week]["sources"]["espn"]["weeks_covered"], "16-17")
        frozen = history.merge(docs, [], week + 1, log=lambda *_: None)
        frozen = history.merge(frozen, [entry("16-18")], week + 1, log=lambda *_: None)
        self.assertEqual(frozen[week]["sources"]["espn"]["weeks_covered"], "16-17")

    def test_the_reason_names_no_source(self):
        index = {"window_changes": {"16": {"espn": {"from": 18, "to": 17}}}}
        text = history.window_change_reason(index, 16, ["espn", "razzball"])
        self.assertIn("Week 17", text)
        self.assertNotRegex(text, r"(?i)espn|cbs|razzball")
        for args in ((index, 17, ["espn"]), (index, 16, ["razzball"]), ({}, 16, ["espn"]), (None, 16, ["espn"])):
            self.assertIsNone(history.window_change_reason(*args))


ENGINE = r"""
const fs = require("fs");
const [modelPath, analysisPath] = process.argv.slice(1);
const V = require(modelPath), {priorBlock, windowChangeReason: edgeReason} = require(analysisPath);
const {base, changes} = JSON.parse(fs.readFileSync(0, "utf8"));
const PIPELINE_SOURCE_KEYS = ["usatoday", "fantasycalc", "fantasypros", "cbs", "espn", "cbsros", "razzball"];
let index = null;
const historyNow = () => { if (!index) throw new Error("no history"); return index; };
/* windowChangeReason */
const out = changes.map((window_changes) => {
  index = {served: {}, ...(window_changes ? {window_changes} : {})};
  const bundle = {ValueModel: V, detail: {}, players: base.players,
    history: {index, docs: {[base.week - 1]: {week: base.week - 1, sources: base.saved}}}};
  const players = Object.fromEntries(base.players.map((p) => [p.player_key, {pos: p.pos, name: ""}]));
  const input = {setting: base.setting, players, sources: base.sources, included: Object.keys(base.sources), hidden: []};
  const now = V.runValuePipeline(input), block = priorBlock(bundle, input, now, base.week, {}, "ppr");
  return {reason: block.reason || null, series: Object.keys(block.series || {}),
    prior: ((block.series || {}).ddf_value || {}).values || null, edge: edgeReason(bundle, base.week, input.included),
    page: windowChangeReason(base.week, input.included), pageCharts: windowChangeReason(base.week, ["fantasycalc"]),
    now: Object.fromEntries(Object.entries(now.rows).map(([k, r]) => [k, r.ddfByVersion.blended.value]))};
});
index = null;
process.stdout.write(JSON.stringify({out, noHistory: windowChangeReason(base.week, ["espn"])}));
"""


class Movers(unittest.TestCase):
    """The worked example priced as Weeks 14 and 15 on the site's engine, through get-values' priorBlock."""

    @classmethod
    def setUpClass(cls):
        PriorWeek.setUpClass()
        base = PriorWeek.js_case(True, [], True, [])
        cls.week = base["week"]
        cls.changed = {str(cls.week): {"espn": {"from": 18, "to": 17}}}
        other = {str(cls.week - 1): cls.changed[str(cls.week)]}
        proc = subprocess.run([_node(), "--experimental-strip-types", "--no-warnings", "-e",
                               ENGINE.replace("/* windowChangeReason */", widget_function("windowChangeReason")), str(VALUE_MODEL),
                               str(ANALYSIS)], input=json.dumps({"base": base, "changes": [cls.changed, {}, None, other]}),
                              capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            raise AssertionError(proc.stderr[-2000:])
        doc = json.loads(proc.stdout)
        cls.differ, cls.same, cls.old_index, cls.other_week = doc["out"]
        cls.no_history = doc["noHistory"]

    def test_no_change_is_shown_and_the_reason_is_one_text(self):
        want = history.window_change_reason({"window_changes": self.changed}, self.week, ["espn", "razzball"])
        self.assertFalse(self.differ["prior"])
        self.assertEqual([self.differ[k] for k in ("reason", "edge", "page")], [want] * 3)
        self.assertIsNone(self.differ["pageCharts"])
        self.assertIsNone(self.no_history)

    def test_nothing_is_hidden_when_both_weeks_end_alike(self):
        for got in (self.same, self.old_index, self.other_week):
            self.assertTrue(got["prior"])
            self.assertEqual((got["reason"], got["edge"], got["page"]), (None, None, None))
            self.assertEqual(got["prior"], self.same["prior"])

    def test_ddf_value_is_the_same_either_way(self):
        self.assertTrue(self.differ["now"])
        self.assertEqual(self.differ["now"], self.same["now"])


class Public(unittest.TestCase):
    NOTE = "some projections behind the Week 16 values end at Week 17, but for Week 15 they ended at Week 18, so a change " \
           "would not be player news"

    def prior(self, note):
        cell = "ppr-12-sf0-q1w2f1-b7"
        alloc = {p: {"direct": 1, "flex": 0, "superflex": 0, "bench": 1, "lineup": 1, "rostered": 2}
                 for p in ("QB", "RB", "WR", "TE")}
        docs = {
            "grid.json": {"v": 1, "build": "t", "as_of": "2026-12-24T12:00:00+00:00", "week": 16,
                          "prior_week": None if note else 15, "held": False, "stamp": None, "cells": [cell],
                          "mkt_basis": "projections", "notice": None, "ddf_basis": "projections", "prior_note": note},
            "players.json": {"v": 1, "build": "t", "fields": ["key", "name", "pos", "team"],
                             "rows": [[1, "Player One", "WR", "DET"]]},
            # As a deployed endpoint that does not know the rule answers: the prior is there.
            f"{cell}.json": {"v": 1, "cell": cell, "build": "t", "as_of": "2026-12-24T12:00:00+00:00", "week": 16,
                             "fields": ["key", "ddf", "tier", "prior", "agr", "mkt", "vaw", "sd", "low", "mkt_sd"],
                             "alloc": alloc, "bench_share": {"QB": 1.0, "RB": 1.0, "WR": 1.0, "TE": 1.0, "overall": 1.0},
                             "rows": [[1, 40.0, 1, 30.0, None, 40.0, 10.0, 1.0, 0, 1.0]]},
        }
        code = PUBLIC_META.replace("ctx.DDF.engine.meta()", "await ctx.DDF.engine.priorWeek()")
        self.assertNotEqual(code, PUBLIC_META)
        with tempfile.TemporaryDirectory() as d:
            for name, doc in docs.items():
                Path(d, name).write_text(json.dumps(doc))
            proc = subprocess.run([_node(), "-e", code, str(REPO / "app/next/ddf-engine-public.js"), d],
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        return json.loads(proc.stdout)

    def test_the_public_page_says_why_and_shows_no_change(self):
        got = self.prior(self.NOTE)
        self.assertFalse(got["available"])
        self.assertEqual(got["reason"], self.NOTE)
        self.assertEqual(got["values"], {})
        got = self.prior(None)
        self.assertTrue(got["available"])
        self.assertEqual(got["values"], {"1": 30.0})

    def test_grid_carries_the_note(self):
        self.assertIn("prior_note", ps.GRID_KEYS)


class Text(unittest.TestCase):
    def test_audit_names_the_weeks_from_the_data(self):
        self.assertIn("We count ESPN's Weeks ${rec.espn_weeks}.",
                      (REPO / "app/v2/audit-source.js").read_text(encoding="utf-8"))
        self.assertIn("espn_weeks: playersPayload?.meta?.ros_weeks",
                      (REPO / "app/trade-value-chart/assets/product-data.js").read_text(encoding="utf-8"))

    def test_the_section_writes_the_hold_reference_on_12_team_combos_only(self):
        src = Path(section.__file__).read_text(encoding="utf-8")
        self.assertIn('if teams == 12 and hold_ppg:', src)


if __name__ == "__main__":
    unittest.main()
