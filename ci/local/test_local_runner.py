#!/usr/bin/env python3
"""Offline checks for the local runner's trigger logic (JEG-1754).

Run: ~/ddf-runner/gates/venv/bin/python ci/local/test_local_runner.py
Not part of make test-core: ci/local/ only exists while the org is flagged.
"""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ghglob  # noqa: E402
import triggers  # noqa: E402

UTC = dt.timezone.utc


class CronTest(unittest.TestCase):
    def check(self, expr, when, expected):
        self.assertEqual(triggers.cron_matches(expr, dt.datetime(*when, tzinfo=UTC)), expected, (expr, when))

    def test_crons_in_use(self):
        self.check("50 * * * *", (2026, 11, 30, 13, 50), True)
        self.check("50 * * * *", (2026, 11, 30, 13, 51), False)
        self.check("17 7 * * *", (2026, 11, 30, 7, 17), True)
        self.check("40 12 * * *", (2026, 11, 30, 12, 41), False)

    def test_lists_ranges_steps_and_weekdays(self):
        self.check("10,30,50 0-5 * * 3", (2026, 12, 2, 4, 30), True)   # Wednesday
        self.check("10,30,50 0-5 * * 3", (2026, 12, 1, 4, 30), False)  # Tuesday
        self.check("25 3-23/4 * * *", (2026, 11, 30, 7, 25), True)
        self.check("25 3-23/4 * * *", (2026, 11, 30, 8, 25), False)
        self.check("40 */3 * * *", (2026, 11, 30, 21, 40), True)
        self.check("0 0 * * 7", (2026, 11, 29, 0, 0), True)             # 7 is Sunday too

    def test_day_of_month_or_weekday(self):
        # Both restricted: either may match (standard cron).
        self.check("0 0 1 * 1", (2026, 11, 30, 0, 0), True)   # a Monday, not the 1st
        self.check("0 0 1 * 1", (2026, 12, 1, 0, 0), True)    # the 1st, a Tuesday
        self.check("0 0 1 * 1", (2026, 12, 2, 0, 0), False)


class GlobTest(unittest.TestCase):
    def test_star_stops_at_slash(self):
        self.assertTrue(ghglob.matches("fcsave/write-*", "fcsave/write-x"))
        self.assertFalse(ghglob.matches("fcsave/write-*", "fcsave/write-x/y"))
        self.assertTrue(ghglob.matches("bake/**", "bake/a/b"))
        self.assertTrue(ghglob.matches("tests/test_main_writer*.py", "tests/test_main_writer_x.py"))

    def test_branch_filters(self):
        self.assertTrue(ghglob.branch_selected({"branches": ["main"]}, "main"))
        self.assertFalse(ghglob.branch_selected({"branches": ["main"]}, "be/x"))
        self.assertTrue(ghglob.branch_selected(None, "anything"))
        self.assertFalse(ghglob.branch_selected({"branches-ignore": ["tmp/**"]}, "tmp/a/b"))
        self.assertFalse(ghglob.filter_allows(["a/*", "!a/b"], "a/b"))
        self.assertTrue(ghglob.filter_allows(["a/*", "!a/b"], "a/c"))

    def test_path_filters(self):
        data = {"paths": ["data/inputs/**", "config/lineup_parameters.json"]}
        self.assertTrue(ghglob.paths_selected(data, ["app/x.js", "data/inputs/a.csv"]))
        self.assertFalse(ghglob.paths_selected(data, ["app/x.js"]))
        self.assertFalse(ghglob.paths_selected(data, []))
        ignore = {"paths-ignore": ["docs/**"]}
        self.assertTrue(ghglob.paths_selected(ignore, ["docs/a.md", "app/b.js"]))
        self.assertFalse(ghglob.paths_selected(ignore, ["docs/a.md"]))
        self.assertTrue(ghglob.paths_selected(None, []))

    def test_on_block_forms(self):
        self.assertEqual(ghglob.workflow_triggers({True: "push"}), {"push": None})
        self.assertEqual(ghglob.workflow_triggers({True: ["push", "schedule"]}), {"push": None, "schedule": None})


if __name__ == "__main__":
    unittest.main()
