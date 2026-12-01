"""JEG-1768: the warehouse freshness check said ESPN was 49.7 h stale on
2026-11-30 although the ESPN weekly store "ran at 12:40".

12:40 was only the dispatch time. On the local runner the ESPN job waited for
the run lock until 14:23:32, after the warehouse job (dispatched 13:30, lock at
14:22:20) had already run its freshness step at 14:23:20. The ESPN run row
(as_of 14:24:25) did not exist yet, and nothing had run on 2026-11-29, so the
check was right. These tests pin that the ESPN save writes the row the check
reads (same table, source key and as_of field) and replay the real 11-30 rows.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import check_projection_warehouse as chk  # noqa: E402
import projection_warehouse as pw  # noqa: E402
import save_espn_weekly as sew  # noqa: E402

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


class RunStore:
    """Fake sbclient that keeps posted source_projection_runs rows and answers
    the check's newest-per-source query from them."""

    def __init__(self, runs: dict[str, dict]):
        self.runs = [dict(r, source=s) for s, r in runs.items()]

    def post(self, table, rows, params="", prefer=""):
        if table == "source_projection_runs":
            self.runs += rows

    def get(self, table, params=""):
        assert table == "source_projection_runs"
        source = params.split("source=eq.")[1].split("&")[0]
        mine = sorted((r for r in self.runs if r["source"] == source),
                      key=lambda r: chk._ts(r["as_of"]), reverse=True)
        return [{"as_of": r["as_of"], "rows_written": r["rows_written"]} for r in mine[:1]]

    def rpc(self, fn, payload):
        return []


def espn_rows(n=300, week=13):
    return [pw.projection_row(source="espn", target_week=week, source_player_id=str(i), player_key=None,
                              sleeper_id=None, full_name="p", position="WR", points_std=1.0,
                              content_week=12, run_id="r1", as_of=ESPN_SAVE_AT, season=2026)
            for i in range(n)]


class WarehouseEspnFreshness(unittest.TestCase):
    def test_check_before_espn_lock_reports_real_age(self):
        rep = chk.judge(*chk.load(RunStore(BEFORE_ESPN_RUN)), WAREHOUSE_CHECK_AT)
        self.assertEqual(rep["stale"], ["espn"])
        self.assertEqual(rep["sources"]["espn"]["as_of"], "2026-11-28T12:40:48+00:00")
        self.assertEqual(rep["sources"]["espn"]["age_hours"], 49.7)

    def test_espn_save_writes_the_row_the_check_reads(self):
        sb, rep = RunStore(BEFORE_ESPN_RUN), {}
        self.assertFalse(sew.write_warehouse(sb, espn_rows(), rep, 2026, 12, ESPN_SAVE_AT))
        espn = [r for r in sb.runs if r["source"] == "espn"]
        self.assertEqual(espn[-1]["as_of"], ESPN_SAVE_AT)
        self.assertEqual(espn[-1]["rows_written"], 300)
        later = datetime(2026, 11, 30, 15, 24, tzinfo=UTC)
        rep = chk.judge(*chk.load(sb), later)
        self.assertEqual(rep["stale"], [])
        self.assertEqual(rep["sources"]["espn"]["as_of"], ESPN_SAVE_AT)
        self.assertEqual(rep["sources"]["espn"]["age_hours"], 1.0)

    def test_one_day_late_espn_still_fresh_next_day(self):
        # Next daily warehouse check on time: the 11-30 14:24 ESPN row is 23.1 h old.
        sb = RunStore(dict(BEFORE_ESPN_RUN, espn={"as_of": ESPN_SAVE_AT, "rows_written": 4415}))
        rep = chk.judge(*chk.load(sb), datetime(2026, 12, 1, 13, 30, tzinfo=UTC))
        self.assertNotIn("espn", rep["stale"])


if __name__ == "__main__":
    unittest.main()
