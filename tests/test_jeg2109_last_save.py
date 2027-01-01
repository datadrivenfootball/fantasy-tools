"""JEG-2109: the newest save from before the season's cutoff wins, whether main or Supabase has it, and none after it does.

The real jobs run here in the order a test gives them, over storage that is made up: a table store (Db), the ESPN files the
runs uploaded, and main's CSV and kept.json. An ESPN job is pull, save, upload; a rebuild is the workflow's look at the
newest 3 files, the bake decision and what the run then publishes. Every pull has its own numbers, so a CSV says which it is.

  The cutoff is Thursday 2026-12-31 19:15 Central, 2027-01-01T01:15Z: already the next day in UTC, the same one in New York.
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
import sys
import unittest
from datetime import timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

REPO = Path(__file__).resolve().parents[1]
for p in (REPO, REPO / "pipelines", REPO / "pipelines" / "lib", REPO / "tests"):
    sys.path.insert(0, str(p))

import check_espn_bake_csv as csv_check  # noqa: E402
import projection_identity as identity  # noqa: E402
import save_cbsros_references as save_cbsros  # noqa: E402
import save_espn_cbs_references as save_espn  # noqa: E402
import save_razzball_references as save_razzball  # noqa: E402
from lib import final_week  # noqa: E402
from tests.test_egress_trims_jeg793 import query  # noqa: E402
from tests.test_jeg2109_final_week import CUTOFF, MEN, SCHEDULE, THU_NIGHT, Clock, at, rates  # noqa: E402
from tests.test_jeg2109_week17_cap import pull  # noqa: E402
from tests.test_rebuild_chain_workflow import find_step, script_of, step_blocks  # noqa: E402

ESPN_WORKFLOW = (REPO / ".github" / "workflows" / "espn-supabase-sync.yml").read_text(encoding="utf-8")
MORNING, LAST, LATE = at(2026, 12, 31, 6, 42), at(2026, 12, 31, 18, 42), at(2026, 12, 31, 19, 20)
PROBE = at(2026, 12, 31, 21, 25)
DAYS = [at(2027, 1, 1, 7) + timedelta(days=n) for n in range(13)]              # every morning, 1-1 to 1-13
stamp = lambda moment: moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731


class Db:
    """The Supabase client over tables in memory: reads, upserts and deletes as the savers send them."""

    def __init__(self):
        self.tables = {t: [] for t in ("espn_season_projections", "cbs_ros_projections", "razzball_projections")}
        self.tables[final_week.SCHEDULE_TABLE] = SCHEDULE
        self.tables["players"] = [{"player_key": k, "full_name": n, "position": p, "active": True} for k, (n, p, _) in MEN.items()]
        self.down = False

    def get(self, table, params=""):
        if self.down:
            raise OSError("no route")
        return query(self.tables, table, params)

    get_all = get

    def post(self, table, rows, params="", prefer=""):
        keys = params.partition("on_conflict=")[2].split(",")
        have = {tuple(str(r.get(k)) for k in keys): r for r in self.tables.setdefault(table, [])}
        have.update({tuple(str(r.get(k)) for k in keys): dict(r) for r in rows})
        self.tables[table] = list(have.values())

    def delete(self, table, params):
        gone = self.tables[table]
        for part in params.lstrip("?").split("&"):
            col, _, want = unquote(part).partition("=")
            values = want[4:-1].split(",") if want.startswith("in.(") else [want.removeprefix("eq.")]
            gone = [r for r in gone if str(r.get(col)) in values]
        self.tables[table] = [r for r in self.tables[table] if r not in gone]

    def rpc(self, *a, **k):
        return []

    _request = rpc                                                                 # the writer audit's own table


class Season(Clock):
    def setUp(self):
        super().setUp()
        self.db = Db()
        self.main, self.kept = self.dir / "main.csv", self.path
        self.uploads, self.players = [], {}
        for patch in (mock.patch.dict(sys.modules, {"sbclient": self.db}),
                      mock.patch.multiple(final_week, STATE_PATH=self.kept, ESPN_CSV=self.main),
                      mock.patch.multiple(csv_check, MIN_ROWS=1, ROW_FLOORS={}),
                      mock.patch.multiple(pull, COMMITTED_CSV=self.main, SEASON_CSV=self.dir / "pulled.csv", META=self.dir / "meta.json",
                                          LOG=self.dir / "runs.log", FILES=self.dir, HIDDEN=self.dir, WEEKLY_OUT=None),
                      mock.patch.object(pull, "api_get", side_effect=AssertionError("ESPN must not be read"))):
            patch.start()
            self.addCleanup(patch.stop)

    # -- ESPN
    def espn_csv(self, path, value, day):
        numbers = dict.fromkeys(csv_check.NUMBER_COLUMNS, 0.0)
        rows = [{"player": n, "player_norm": n.lower(), "pos": p, "team": t, "has_espn_projection": "True", "eligible": "True",
                 **numbers, "ros_half_ppr": value + k, "weeks_covered": "17-17", "espn_snapshot_date": day} for k, (n, p, t) in MEN.items()]
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        return path

    def espn_job(self, moment, value=None, saved=None):
        """espn-supabase-sync.yml. value: what ESPN shows, None when it must not be asked. saved: when the save is made."""
        self.clock(moment)
        out = self.dir / "github_output"
        out.write_text("")
        with mock.patch.dict("os.environ", {"GITHUB_OUTPUT": str(out)}), mock.patch("sys.stdout", io.StringIO()):
            if value is None:
                self.assertEqual(pull.main(), 0)
            else:
                self.espn_csv(pull.SEASON_CSV, value, moment.date().isoformat())
                pull.META.unlink(missing_ok=True)
            self.clock(saved or moment)
            with mock.patch.object(save_espn, "utc_now", lambda: stamp(saved or moment)), \
                    mock.patch("sys.argv", ["save", "--source", "espn", "--espn-csv", str(pull.SEASON_CSV), "--espn-meta", str(pull.META)]):
                self.assertEqual(save_espn.main(), 0)
        condition = next(line for line in find_step(ESPN_WORKFLOW, "Upload saved ESPN CSV for the anchor bake").splitlines() if "if:" in line)
        if not ("steps.scrape.outputs.final != 'true'" in condition and "final=true" in out.read_text()):
            self.uploads.insert(0, shutil.copy(pull.SEASON_CSV, self.dir / f"upload-{len(self.uploads)}.csv"))

    def rebuild(self, moment, ends="published", sees_uploads=True):
        """rebuild-chain.yml. ends: published, "failed" or "cancelled" (nothing reaches main), "bake failed" or "held" (main's
        CSV is put back and the rest is published). Returns the number of the CSV on main."""
        self.clock(moment)
        found = next((u for u in (self.uploads[:3] if sees_uploads else []) if self.usable(u)), self.main)
        before = {p: p.read_bytes() if p.exists() else None for p in (self.main, self.kept)}
        other = self.dir / "other.json"
        other.write_text(json.dumps({"vintage_date": "2026-12-31", "rows": []}))
        self.players = {identity.META_KEYS["espn"]: identity.file_id(self.main),
                        **{identity.META_KEYS[s]: identity.file_id(other) for s in ("cbsros", "razzball")}}
        (self.dir / "players.json").write_text(json.dumps({"meta": self.players}))
        out = self.dir / "decided"
        out.write_text("")
        with mock.patch.dict("os.environ", {"GITHUB_OUTPUT": str(out)}):
            self.quiet(identity.main, ["decide", "--espn-csv", str(found), "--force", "true", "--players", str(self.dir / "players.json"),
                                       "--cbsros-snapshot", str(other), "--razzball-snapshot", str(other)])
        said = dict(line.split("=", 1) for line in out.read_text().splitlines())
        self.baked = said["bake"] == "true"
        if self.baked and Path(said["espn_csv"]) != self.main:
            shutil.copy(said["espn_csv"], self.main)
        restore = {"published": (), "bake failed": (self.main,), "held": (self.main,)}.get(ends, (self.main, self.kept))
        for path in restore:
            path.write_bytes(before[path]) if before[path] is not None else path.unlink(missing_ok=True)
        return self.on(self.main)

    def usable(self, upload):
        try:
            return self.quiet(csv_check.main, ["", str(upload)]) == 0
        except OSError:                                                            # the script ends with an error: not used
            return False

    def quiet(self, fn, *args):
        with mock.patch("sys.stdout", io.StringIO()) as out, mock.patch("sys.stderr", io.StringIO()) as err:
            got = fn(*args)
        self.said = out.getvalue() + err.getvalue()
        return got

    @staticmethod
    def on(path):
        with Path(path).open() as f:
            return round(float(next(csv.DictReader(f))["ros_half_ppr"])) - 1      # the first man's key is 1

    def stored(self):
        return round(self.db.tables["espn_season_projections"][0]["ros_half_ppr"]) - 1

    def sealed(self):
        return json.loads(self.kept.read_text())["sources"]["espn"]["sealed"]

    def before_the_cutoff(self):
        """Main has the morning's pull (100). The one of 18:42 (200) is saved and its rebuild has not published."""
        self.espn_csv(self.main, 100, "2026-12-31")
        self.espn_job(MORNING, 100)
        self.assertEqual(self.rebuild(at(2026, 12, 31, 7)), 100)
        self.espn_job(LAST, 200)


class Espn(Season):
    def test_the_last_save_waits_for_a_rebuild_through_any_number_of_later_jobs(self):
        for jobs in ([PROBE], [PROBE, at(2027, 1, 1, 1, 25)], [PROBE, *DAYS[:5]]):
            for failed in ("failed", "cancelled", None):
                with self.subTest(jobs=len(jobs), first_rebuild=failed):
                    self.setUp()
                    self.before_the_cutoff()
                    if failed:
                        self.assertEqual(self.rebuild(at(2026, 12, 31, 18, 45), failed), 100)
                    for moment in jobs:
                        self.espn_job(moment)
                        self.assertEqual(self.stored(), 200, moment)
                        if failed:
                            self.assertEqual(self.rebuild(moment + timedelta(minutes=5), failed), 100)
                    late = jobs[-1] + timedelta(hours=1)
                    self.assertEqual((self.rebuild(late), self.sealed()), (200, True))
                    for day in (d for d in DAYS if d > late):
                        self.espn_job(day)
                        self.assertEqual((self.rebuild(day), self.baked, self.stored()), (200, False, 200), day)

    def test_a_rebuild_that_was_running_at_the_cutoff_publishes_the_last_save(self):
        self.before_the_cutoff()
        self.assertEqual(self.rebuild(at(2026, 12, 31, 19, 14)), 200)
        self.espn_job(PROBE)
        self.assertEqual((self.rebuild(THU_NIGHT), self.baked, self.sealed()), (200, False, True))

    def test_a_rebuild_without_the_file_does_not_seal_the_older_csv(self):
        # The other runner has the file, or it could not be downloaded.
        self.before_the_cutoff()
        for moment in (THU_NIGHT, DAYS[0]):
            self.assertEqual((self.rebuild(moment, sees_uploads=False), self.baked, self.sealed()), (100, False, False))
            self.assertIn("::warning title=final-week::ESPN: the CSV of the last save", self.said)
        self.assertEqual((self.rebuild(DAYS[1]), self.sealed()), (200, True))
        self.assertEqual((self.rebuild(DAYS[2], sees_uploads=False), self.sealed()), (200, True))

    def test_a_csv_that_was_chosen_and_not_published_is_chosen_again(self):
        for ends in ("bake failed", "held"):
            self.setUp()
            self.before_the_cutoff()
            self.assertEqual(self.rebuild(THU_NIGHT, ends), 100, ends)
            self.assertEqual((self.rebuild(DAYS[0]), self.sealed()), (200, True), ends)
            self.assertEqual((self.rebuild(DAYS[1]), self.baked), (200, False), ends)

    def test_a_save_after_the_cutoff_never_counts(self):
        self.before_the_cutoff()
        self.espn_job(at(2026, 12, 31, 19, 14), 300, saved=LATE)                     # pulled a minute before, saved after
        self.assertEqual(self.stored(), 200)
        for moment in (THU_NIGHT, *DAYS):
            self.assertEqual(self.rebuild(moment), 200, moment)

    def test_a_save_that_got_into_the_table_after_the_cutoff_is_not_used_either(self):
        # Written by hand, or by a job on older code: the kept CSV is final, as before this change.
        self.before_the_cutoff()
        with mock.patch.object(final_week, "save_closed", lambda *a: False, create=True):
            self.espn_job(at(2026, 12, 31, 19, 14), 300, saved=LATE)
        self.assertEqual((self.stored(), self.rebuild(THU_NIGHT), self.sealed()), (300, 100, True))

    def test_when_the_save_or_its_time_cannot_be_read_nothing_is_written_or_sealed(self):
        self.before_the_cutoff()
        for row in self.db.tables["espn_season_projections"]:
            row["pulled_at"] = None
        self.assertEqual((self.rebuild(THU_NIGHT), self.sealed()), (100, False))
        self.db.down = True
        self.assertEqual((self.rebuild(DAYS[0]), self.sealed()), (100, False))
        self.assertIn("::warning title=final-week", self.said)
        self.db.down = False
        self.assertEqual(self.stored(), 200)
        for row in self.db.tables["espn_season_projections"]:
            row["pulled_at"] = stamp(LAST)
        self.assertEqual((self.rebuild(DAYS[1]), self.sealed()), (200, True))

    def test_when_the_csv_cannot_be_compared_with_the_last_save_nothing_is_sealed(self):
        # The save and its time are known. Only its rows, or its date, cannot be read: main's CSV must not pass for it.
        def down(*a):
            raise OSError("no route")
        for reads in ({"supabase_rows": down}, {"supabase_latest_vintage": down}, {"supabase_latest_vintage": lambda: None}):
            self.setUp()
            self.before_the_cutoff()
            with mock.patch.multiple(csv_check, **reads):
                self.assertIsNone(self.quiet(csv_check.is_newest_save, self.main))
                self.assertEqual((self.rebuild(THU_NIGHT, sees_uploads=False), self.sealed()), (100, False), reads)
            self.assertEqual((self.rebuild(DAYS[0]), self.sealed()), (200, True), reads)

    def test_the_upload_condition_reads_the_step_that_pulls(self):
        # An id that names no step, or another one, is an empty output on the runner: the condition would always hold.
        condition = re.search(r"^\s*if: (.+)$", find_step(ESPN_WORKFLOW, "Upload saved ESPN CSV for the anchor bake"), re.M).group(1)
        named = re.search(r"steps\.([\w-]+)\.outputs\.final != 'true'", condition).group(1)
        steps = [b for b in step_blocks(ESPN_WORKFLOW) if re.search(rf"^\s*(- )?id:\s*{re.escape(named)}\s*$", b, re.M)]
        self.assertEqual(len(steps), 1, named)
        self.assertIn("python3 pipelines/pull_espn_projections.py", script_of(steps[0]))

    def test_cbss_trade_chart_is_saved_after_the_cutoff_too(self):
        # The same script saves it. A trade chart is no projection and goes on into Week 18.
        chart = self.dir / "cbs.json"
        chart.write_text(json.dumps({"url": "https://example.com/week-18", "tables": [
            {"title": "Running back trade values", "headers": ["Player", "Team", "Non", "0.5", "PPR"],
             "rows": [[n, t, "20", "21", "22"] for n, p, t in MEN.values() if p == "RB"]}]}))
        backs = sum(p == "RB" for _, p, _ in MEN.values())
        for n, moment in enumerate((LAST, LATE, *DAYS), 1):
            self.clock(moment)
            with mock.patch.object(save_espn, "utc_now", lambda: stamp(moment)), \
                    mock.patch.object(save_espn, "cbs_bake_id", lambda week: f"bake-{n}"), \
                    mock.patch("sys.argv", ["save", "--source", "cbs", "--week", "18", "--cbs-json", str(chart)]):
                self.assertEqual(self.quiet(save_espn.main), 0)
            saved = [r for r in self.db.tables["cbs_trade_values"] if r["bake_id"] == f"bake-{n}"]
            self.assertEqual((len(saved), {r["pulled_at"] for r in saved}), (3 * backs, {stamp(moment)}), moment)

    def test_a_csv_corrected_by_hand_after_the_cutoff_stays(self):
        self.before_the_cutoff()
        self.rebuild(THU_NIGHT)
        self.espn_csv(self.main, 250, "2026-12-31")
        for day in DAYS:
            self.assertEqual(self.rebuild(day), 250)

    def test_the_border_is_one_second_and_not_a_date(self):
        # 19:14:59 Central is 01:14:59 UTC of the next day.
        for moment, last in ((CUTOFF - timedelta(seconds=1), 300), (CUTOFF, 200), (CUTOFF + timedelta(seconds=1), 200)):
            self.setUp()
            self.before_the_cutoff()
            self.espn_job(at(2026, 12, 31, 19, 14), 300, saved=moment)
            self.assertEqual((self.stored(), self.rebuild(THU_NIGHT)), (last, last), moment)

    def test_before_the_cutoff_every_save_is_written_and_used(self):
        self.espn_csv(self.main, 1, "2026-12-26")
        for n, moment in enumerate((at(2026, 12, 27), at(2026, 12, 28, 23, 30), at(2026, 12, 29, 0, 30), at(2026, 12, 31, 19, 14)), 2):
            self.espn_job(moment, n)
            self.assertEqual((self.stored(), len(self.uploads), self.rebuild(moment), self.baked), (n, n - 1, n, True))
        self.assertEqual(set(json.loads(self.kept.read_text())["sources"]["espn"]), {"saved_at", "sealed"})


class CbsAndRazzball(Season):
    """Their numbers are in the table only: a build imports them, and kept.json holds the copy it used."""

    SOURCES = {"cbsros": (save_cbsros, "cbs_ros_projections"), "razzball": (save_razzball, "razzball_projections")}

    def job(self, source, moment, value, day=None):
        self.clock(moment)
        rows = [{"player_name": n, "player_norm": n.lower(), "pos": p, "team": t, "gp": 2.0, "games_reported": 2.0, "receptions": 0, "health": "",
                 **{f"per_game_{s}": value + k for s in ("standard", "half_ppr", "ppr")}, **{f"ros_{s}": 2 * (value + k) for s in ("standard", "half_ppr", "ppr")},
                 **{f"rz_{s}_ppg": value + k for s in ("std", "half_ppr", "ppr")}} for k, (n, p, t) in MEN.items()]
        snapshot = self.dir / "snapshot.json"
        snapshot.write_text(json.dumps({"vintage_date": day or moment.date().isoformat(), "rows": rows}))
        saver = self.SOURCES[source][0]
        with mock.patch.object(saver, "utc_now", lambda: stamp(moment)), mock.patch("sys.argv", ["save", "--snapshot", str(snapshot)]):
            self.quiet(saver.main)

    def value(self, source, moment, fails=False):
        before = self.path.read_bytes() if self.path.exists() else None
        got = rates(self.build(source, moment, tables=self.db.tables))
        if fails:
            self.path.write_bytes(before) if before else self.path.unlink()
        self.assertEqual(got, {k: got[1] - 1 + k for k in MEN})                    # one save, not a mix of two
        return got[1] - 1

    def test_the_last_save_waits_for_a_rebuild(self):
        # CBS prints Thursday's date all day; Razzball prints a new date, or an old one again.
        for source, days in (("cbsros", ("2026-12-31",)), ("cbsros", ("2027-01-01",)), ("razzball", ("2026-12-31", "2027-01-01")), ("razzball", ("2026-12-30",))):
            with self.subTest(source=source, days=days):
                self.setUp()
                self.job(source, MORNING, 100)
                self.assertEqual(self.value(source, at(2026, 12, 31, 7)), 100)
                self.job(source, LAST, 200)
                self.value(source, at(2026, 12, 31, 18, 45), fails=True)
                for moment in (LATE, PROBE, *DAYS[:2]):
                    self.job(source, moment, 300, days[0] if moment < DAYS[0] else days[-1])
                    self.assertEqual(self.value(source, moment + timedelta(minutes=5), fails=True), 200, moment)
                for day in DAYS[2:]:
                    self.job(source, day, 400)
                    self.assertEqual(self.value(source, day), 200, day)

    def test_the_history_of_projections_goes_on(self):
        for source in self.SOURCES:
            with mock.patch.object(self.SOURCES[source][0], "save_captures") as captured:
                for n, moment in enumerate((LAST, LATE, *DAYS), 1):
                    self.job(source, moment, 100)
                    self.assertEqual(captured.call_count, n, (source, moment))

    def test_a_save_without_a_time_is_not_used_and_the_source_is_not_sealed(self):
        for source, (_, table) in self.SOURCES.items():
            self.setUp()
            self.job(source, MORNING, 100)
            self.value(source, at(2026, 12, 31, 7))
            self.job(source, LAST, 200)
            for row in self.db.tables[table]:
                row["pulled_at"] = None
            self.assertEqual(self.value(source, THU_NIGHT), 100)
            for row in self.db.tables[table]:
                row["pulled_at"] = stamp(LAST)
            self.assertEqual([self.value(source, day) for day in DAYS], [200] * len(DAYS))

    def test_before_the_cutoff_every_save_is_written(self):
        for source, (_, table) in self.SOURCES.items():
            for n, moment in enumerate((at(2026, 12, 27), at(2026, 12, 31, 19, 14)), 1):
                self.job(source, moment, 100 * n)
                self.assertEqual({r["pulled_at"] for r in self.db.tables[table] if r["source_content_date"] == moment.date().isoformat()}, {stamp(moment)})
                self.assertEqual(self.value(source, moment), 100 * n)


if __name__ == "__main__":
    unittest.main()
