"""JEG-1768: the warehouse freshness check said ESPN was 49.7 h stale on
2026-11-30 although the ESPN weekly store "ran at 12:40".

12:40 was only the dispatch time. On the local runner the ESPN job waited for
the run lock until 14:23:32, after the warehouse job (dispatched 13:30, lock at
14:22:20) had already run its freshness step at 14:23:20. The ESPN run row
(as_of 14:24:25) did not exist yet. Jeremy 2026-11-30, "Drop ESPN
(Recommended)": the warehouse run's step (--warehouse-run) judges only the
sources that run writes; ESPN stays in the hourly --alert at 26 h.
"""
from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import check_projection_warehouse as chk  # noqa: E402
import projection_warehouse as pw  # noqa: E402
import save_espn_weekly as sew  # noqa: E402
import save_projection_warehouse as spw  # noqa: E402

UTC = timezone.utc
# Newest source_projection_runs rows per source when the 2026-11-30 warehouse
# freshness step ran (14:23:20 UTC); read from Supabase for JEG-1768.
BEFORE_ESPN_RUN = {
    "espn": {"as_of": "2026-11-28T12:40:48+00:00", "rows_written": 4396},
    "sleeper": {"as_of": "2026-11-30T14:22:26+00:00", "rows_written": 3049},
    "cbs": {"as_of": "2026-11-30T14:22:57+00:00", "rows_written": 1},
    "nflverse_schedule": {"as_of": "2026-11-30T14:23:17+00:00", "rows_written": 1},
    "nflverse_injuries": {"as_of": "2026-11-30T14:23:18+00:00", "rows_written": 1},
}
WAREHOUSE_CHECK_AT = datetime(2026, 11, 30, 14, 23, 20, tzinfo=UTC)
ESPN_SAVE_AT = "2026-11-30T14:24:25+00:00"
WORKFLOW = ROOT / ".github" / "workflows"


class RunStore:
    """Fake sbclient that keeps posted source_projection_runs rows and answers
    the check's newest-per-source query from them."""

    def __init__(self, runs: dict[str, dict]):
        self.runs = [dict(r, source=s) for s, r in runs.items()]
        self.asked = []

    def post(self, table, rows, params="", prefer=""):
        if table == "source_projection_runs":
            self.runs += rows

    def get(self, table, params=""):
        assert table == "source_projection_runs"
        source = params.split("source=eq.")[1].split("&")[0]
        self.asked.append(source)
        mine = sorted((r for r in self.runs if r["source"] == source),
                      key=lambda r: chk._ts(r["as_of"]), reverse=True)
        return [{"as_of": r["as_of"], "rows_written": r["rows_written"]} for r in mine[:1]]

    def rpc(self, fn, payload):
        return [{"relation": "database", "bytes": 1}]


def espn_rows(n=300, week=13):
    return [pw.projection_row(source="espn", target_week=week, source_player_id=str(i), player_key=None,
                              sleeper_id=None, full_name="p", position="WR", points_std=1.0,
                              content_week=12, run_id="r1", as_of=ESPN_SAVE_AT, season=2026)
            for i in range(n)]


def run_main(sb, now, *args):
    with mock.patch.dict(sys.modules, {"sbclient": sb}), \
            mock.patch.object(chk, "datetime", wraps=datetime) as dt, redirect_stdout(io.StringIO()) as out:
        dt.now.return_value = now
        return chk.main(list(args)), out.getvalue()


class WarehouseRunScope(unittest.TestCase):
    def test_nov30_replay_passes_the_warehouse_run_check(self):
        sb = RunStore(BEFORE_ESPN_RUN)
        rc, out = run_main(sb, WAREHOUSE_CHECK_AT, "--warehouse-run")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("espn", sb.asked)

    def test_nov30_replay_still_stale_for_the_hourly_alert(self):
        rep = chk.judge(*chk.load(RunStore(BEFORE_ESPN_RUN)), WAREHOUSE_CHECK_AT)
        self.assertEqual(rep["stale"], ["espn"])
        self.assertEqual(rep["sources"]["espn"]["age_hours"], 49.7)
        rc, _ = run_main(RunStore(BEFORE_ESPN_RUN), WAREHOUSE_CHECK_AT)
        self.assertEqual(rc, 1)

    def test_stale_sleeper_or_cbs_still_fails_the_warehouse_run(self):
        for source in ("sleeper", "cbs"):
            with self.subTest(source=source):
                runs = dict(BEFORE_ESPN_RUN, **{source: {"as_of": "2026-11-29T12:00:00+00:00",
                                                         "rows_written": 1}})
                rc, out = run_main(RunStore(runs), WAREHOUSE_CHECK_AT, "--warehouse-run")
                self.assertEqual(rc, 1)
                self.assertIn(f"warehouse stale::{source} newest", out)
                self.assertNotIn("warehouse stale::espn", out)

    def test_missing_own_source_fails_the_warehouse_run(self):
        runs = {s: r for s, r in BEFORE_ESPN_RUN.items() if s != "nflverse_injuries"}
        rc, _ = run_main(RunStore(runs), WAREHOUSE_CHECK_AT, "--warehouse-run")
        self.assertEqual(rc, 1)

    def test_warehouse_run_sources_are_what_the_run_writes(self):
        self.assertEqual(set(chk.WAREHOUSE_RUN_SOURCES), set(spw.SOURCES))
        self.assertEqual(set(chk.RULES) - set(chk.WAREHOUSE_RUN_SOURCES), {"espn"})

    def test_alert_and_warehouse_run_are_exclusive(self):
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
            chk.main(["--alert", "--warehouse-run"])

    def test_workflows_call_the_right_scope(self):
        wh = (WORKFLOW / "weekly-projection-warehouse.yml").read_text()
        self.assertIn("run: python3 pipelines/check_projection_warehouse.py --warehouse-run\n", wh)
        hourly = (WORKFLOW / "source-lateness.yml").read_text()
        self.assertIn("run: python3 pipelines/check_projection_warehouse.py --alert\n", hourly)


class EspnSaveFeedsTheHourlyCheck(unittest.TestCase):
    def test_espn_save_writes_the_row_the_check_reads(self):
        sb, rep = RunStore(BEFORE_ESPN_RUN), {}
        self.assertFalse(sew.write_warehouse(sb, espn_rows(), rep, 2026, 12, ESPN_SAVE_AT))
        espn = [r for r in sb.runs if r["source"] == "espn"]
        self.assertEqual((espn[-1]["as_of"], espn[-1]["rows_written"]), (ESPN_SAVE_AT, 300))
        rep = chk.judge(*chk.load(sb), datetime(2026, 11, 30, 15, 24, tzinfo=UTC))
        self.assertEqual(rep["stale"], [])
        self.assertEqual(rep["sources"]["espn"]["age_hours"], 1.0)


if __name__ == "__main__":
    unittest.main()
