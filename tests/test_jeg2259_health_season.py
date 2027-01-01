"""JEG-2259: import health compares the import with this season's rows (nfl_week.SEASON).

The check read a chart's rows over every season. CBS and FantasyCalc carry no content
date, so the highest week number won: 2026's Week 17 over 2027's Week 1, and the first
import of a new season was refused. USA Today and FantasyPros are ordered by date, so
they were right before; they are tested with the others.

The calendar is moved to 2027 here and the clock is pinned. No network, no saved data:
the PostgREST stand-in answers the check's own request over generated rows.
"""
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _dir in (ROOT, ROOT / "pipelines", ROOT / "tests"):
    sys.path.insert(0, str(_dir))

import import_supabase_references as importer  # noqa: E402
import nfl_week  # noqa: E402
import verify_import_health as health  # noqa: E402
from test_import_health import make_snapshot  # noqa: E402
from tests.test_egress_trims_jeg793 import query  # noqa: E402

# chart: (its last 2026 week, that save's content date, its 2027 Week 1 content date)
CHARTS = {
    "cbs": (13, None, None),
    "usatoday": (12, "2026-11-25", "2027-09-08"),
    "fantasypros": (12, "2026-11-24", "2027-09-07"),
    "fantasycalc": (17, None, None),
}
UNDATED = {"cbs", "fantasycalc"}
LAST_ROWS, NEW_ROWS = 50, 40
WEEK_1_START = date(2027, 9, 7)
JANUARY = (datetime(2027, 1, 1, 1, 14, tzinfo=timezone.utc), datetime(2027, 1, 1, 1, 16, tzinfo=timezone.utc))
QUIET = datetime(2027, 8, 1, 12, tzinfo=timezone.utc)
SEPTEMBER = datetime(2027, 9, 9, 12, tzinfo=timezone.utc)


def save(source, season, week, content_date, n):
    return [{"player_key": i, "source": source, "variant": "as_published", "qb_slots": 1, "position": "RB",
             "season": season, "week": week, "source_content_date": content_date,
             "bake_id": f"{season}-{week}", "created_at": f"{season}-{week:02d}"} for i in range(n)]


class HealthSeasonTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.addCleanup(nfl_week.set_clock, None)

    def season(self, year, week_1_start):
        patch = mock.patch.multiple(nfl_week, SEASON=year, CONTENT_WEEK_1_START=week_1_start)
        patch.start()
        self.addCleanup(patch.stop)

    def rows(self, source, *seasons):
        last_week, last_date, new_date = CHARTS[source]
        stored = {2026: save(source, 2026, 2, last_date and "2026-09-15", LAST_ROWS)
                  + save(source, 2026, last_week, last_date, LAST_ROWS),
                  2027: save(source, 2027, 1, new_date, NEW_ROWS)}
        return [r for s in seasons for r in stored[s]]

    def check(self, source, rows, now, *, imported):
        """The health entry for `rows` in the table and the `imported` season's newest save on disk."""
        last_week, last_date, new_date = CHARTS[source]
        week, content_date, n = ((last_week, last_date, LAST_ROWS) if imported == 2026 else (1, new_date, NEW_ROWS))
        make_snapshot(self.root / f"{source}-{now:%m%d%H%M}", source, f"week-{week}", row_count=n,
                      content_vintage=content_date or f"Week {week}", week_designated=week)
        nfl_week.set_clock(now)
        today = nfl_week.today_ny()
        with mock.patch.object(health, "fetch_table_summary", lambda table, params: query({table: rows}, table, params)):
            entry, _ = health.verify_source(
                source, sources_root=self.root / f"{source}-{now:%m%d%H%M}", nfl_week=nfl_week.content_week(today),
                check_date=today, prev_entry=None, checked_at="2027-01-01T00:00:00Z")
        return entry

    def test_the_new_seasons_first_week_passes_with_last_season_stored(self):
        self.season(2027, WEEK_1_START)
        for source in CHARTS:
            with self.subTest(source=source):
                rows = self.rows(source, 2026, 2027)
                entry = self.check(source, rows, SEPTEMBER, imported=2027)
                self.assertEqual((entry["status"], entry["failure_reason"]), ("ok", None))
                self.assertEqual(entry["db_latest_vintage"], CHARTS[source][2] or "Week 1")
                self.assertEqual(entry["db_latest_rows"], NEW_ROWS)
                self.assertEqual(entry["ignored_older_rows"], 2 * LAST_ROWS)  # last season's are counted here

    def test_last_seasons_import_is_refused_once_the_new_season_has_rows(self):
        # The CBS import still asks for the highest week of any season, so this is what the check meets then.
        self.season(2027, WEEK_1_START)
        for source in UNDATED:
            with self.subTest(source=source):
                entry = self.check(source, self.rows(source, 2026, 2027), SEPTEMBER, imported=2026)
                self.assertEqual(entry["status"], "failed")
                self.assertIn("TABLE_DRIFT", entry["failure_reason"])
                self.assertTrue(health.entry_is_blocking(source, entry))

    def test_before_the_new_seasons_first_row_last_seasons_save_passes_as_before(self):
        """Unchanged by JEG-2259, and not a claim that "ok" is right: the check knows a week number, not its
        season, so 2026's last week counts as ahead of 2027's Week 1. It is the save the import reads."""
        self.season(2027, WEEK_1_START)
        for now in (QUIET, SEPTEMBER):
            for source, (last_week, last_date, _) in CHARTS.items():
                with self.subTest(source=source, now=now):
                    rows = self.rows(source, 2026)
                    entry = self.check(source, rows, now, imported=2026)
                    self.assertEqual((entry["status"], entry["content_week"]), ("ok", last_week))
                    self.assertEqual(entry["db_latest_vintage"], last_date or f"Week {last_week}")
                    with mock.patch.object(importer, "fetch_supabase_rows",
                                           lambda table, params: query({table: rows}, table, params)):
                        table = health.SOURCE_CONFIGS[source]["api_table"]
                        self.assertEqual(importer.latest_week_param(
                            table, f"?select=*&source=eq.{source}&variant=eq.as_published"), f"&week=eq.{last_week}")

    def test_with_only_2026_stored_nothing_changes(self):
        """The state around 2027-01-01, when the season is still 2026. Passes without JEG-2259 too."""
        self.season(2026, date(2026, 9, 8))
        status = {"cbs": "stale", "usatoday": "red", "fantasypros": "stale", "fantasycalc": "ok"}
        for now in JANUARY:
            for source, (last_week, last_date, _) in CHARTS.items():
                with self.subTest(source=source, now=now):
                    entry = self.check(source, self.rows(source, 2026), now, imported=2026)
                    self.assertEqual((entry["status"], entry["db_latest_vintage"]),
                                     (status[source], last_date or f"Week {last_week}"))
                    self.assertEqual((entry["db_latest_rows"], entry["ignored_older_rows"]), (LAST_ROWS, LAST_ROWS))


if __name__ == "__main__":
    unittest.main()
