"""JEG-1377: the Sunday pre-kickoff projection capture fires before kickoff on both sides
of the US DST change, retries, alerts before kickoff, and has a dry run that proves it.

Pins (no network, no database):
  - pg_cron runs in GMT; the capture (15:30 UTC) and the ESPN Sunday run (16:20 UTC) fall
    in the Sunday morning, Central time, before the noon CT main slate on 2026-10-25 (CDT),
    2026-11-01 (the day DST ends) and 2026-11-08 (CST), and in that order around the
    pre-kickoff due time;
  - with --pre-kickoff the current week's Sunday copy is due from Sunday 16:00 UTC, so the
    16:20 UTC run fails on a missing copy; the default (Monday 12:00 UTC) is unchanged;
  - the dry run builds both sources' rows, writes nothing, and fails under a row floor;
  - a refused source never costs the other its copy (JEG-2137), run on the workflows' own scripts;
  - the regular CBS and Razzball syncs never save the Sunday copy (JEG-2270);
  - the capture workflow retries, and the ESPN Sunday run re-runs a missing capture and
    then checks with --pre-kickoff.
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT / "pipelines" / "lib"))

import yaml  # noqa: E402

import capture_projections_only as cap  # noqa: E402
import check_projection_captures as chk  # noqa: E402
import projection_capture as pc  # noqa: E402
import save_cbsros_references as sc  # noqa: E402
import save_razzball_references as sr  # noqa: E402

CT = ZoneInfo("America/Chicago")
WORKFLOWS = ROOT / ".github" / "workflows"
CAPTURE_SQL = ROOT / "supabase/migrations/jeg944_source_projection_captures_20261023.sql"
ESPN_SQL = ROOT / "supabase/migrations/jeg521_g4_weekly_store_20261009.sql"
SUNDAYS = ("2026-10-25", "2026-11-01", "2026-11-08")  # CDT, DST ends, CST
MAIN_SLATE_CT = time(12, 0)


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def sunday_utc_time(sql: Path, job: str) -> time:
    """The UTC time of a weekly Sunday pg_cron job, read from its migration."""
    m = re.search(rf"'{re.escape(job)}',\s*'(\d+) (\d+) \* \* 0'", sql.read_text())
    assert m, f"{job} schedule not found in {sql.name}"
    return time(int(m.group(2)), int(m.group(1)))


class ScheduleAcrossDstTests(unittest.TestCase):
    capture = sunday_utc_time(CAPTURE_SQL, "projection-capture-sunday")
    espn = sunday_utc_time(ESPN_SQL, "espn-weekly-store-sunday")

    def test_both_runs_are_sunday_morning_ct_before_the_main_slate(self):
        for day in SUNDAYS:
            for t in (self.capture, self.espn):
                local = datetime.combine(datetime.fromisoformat(day).date(), t, tzinfo=timezone.utc).astimezone(CT)
                self.assertEqual(local.date().isoformat(), day, (day, t))
                self.assertGreaterEqual(local.time(), time(8, 0), (day, t, local))
                self.assertLess(local.time(), MAIN_SLATE_CT, (day, t, local))

    def test_dst_moves_the_capture_an_hour_earlier_in_ct_not_later(self):
        before = datetime.combine(datetime(2026, 10, 25).date(), self.capture, tzinfo=timezone.utc).astimezone(CT)
        after = datetime.combine(datetime(2026, 11, 1).date(), self.capture, tzinfo=timezone.utc).astimezone(CT)
        self.assertEqual((before.hour, before.minute), (10, 30))
        self.assertEqual((after.hour, after.minute), (9, 30))

    def test_capture_then_due_time_then_espn_check(self):
        due = (datetime.min + pc.SUNDAY_DUE_PRE_KICKOFF - timedelta(days=5)).time()
        self.assertLess(self.capture, due)
        self.assertLess(due, self.espn)


class PreKickoffDueTests(unittest.TestCase):
    # content week 8 opens Tuesday 2026-10-27; its Sunday is 2026-11-01

    def test_pre_kickoff_requires_this_sundays_copy_from_16_utc(self):
        due = pc.SUNDAY_DUE_PRE_KICKOFF
        self.assertNotIn((8, "sunday"), pc.required_cells(utc("2026-11-01T15:45"), sunday_due=due))
        self.assertIn((8, "sunday"), pc.required_cells(utc("2026-11-01T16:20"), sunday_due=due))

    def test_default_still_waits_for_monday(self):
        self.assertNotIn((8, "sunday"), pc.required_cells(utc("2026-11-01T16:20")))
        self.assertIn((8, "sunday"), pc.required_cells(utc("2026-11-02T12:00")))

    def test_cli_fails_on_a_missing_sunday_copy_at_the_1620_run(self):
        seen = {}
        def fake_counts(_sb, _season, cells):
            seen["cells"] = cells
            return {s: {(wk, ph, h): pc.min_rows(s, h, wk)
                        for wk, ph in cells if ph == "midweek" for h in pc.REQUIRED_HORIZONS[s]}
                    for s in pc.SOURCES}
        saved = pc.fetch_capture_counts
        pc.fetch_capture_counts = fake_counts
        sys.modules.setdefault("sbclient", type(sys)("sbclient"))
        try:
            self.assertEqual(chk.main(["--now", "2026-11-01T16:20:00+00:00"]), 0)
            self.assertEqual(chk.main(["--pre-kickoff", "--now", "2026-11-01T16:20:00+00:00"]), 1)
            self.assertIn((8, "sunday"), seen["cells"])
        finally:
            pc.fetch_capture_counts = saved


class DryRunTests(unittest.TestCase):
    def setUp(self):
        self.saved = (sc.save_captures, sr.save_captures, sr.build_razzball_rows, cap._cbs_registry,
                      sc.resolve_name)
        def boom(*a, **k):
            raise AssertionError("a dry run must not write")
        sc.save_captures = sr.save_captures = boom
        # JEG-1386: the dry run resolves through the save's own sc.capture_rows, so the
        # stub sits on the registry fetch and on resolve_name, not on a dry-run resolver.
        cap._cbs_registry = lambda: None
        sc.resolve_name = lambda name, pos, registry, norm=None: (abs(hash(name)) % 10**6 + 1, None)

    def tearDown(self):
        (sc.save_captures, sr.save_captures, sr.build_razzball_rows, cap._cbs_registry,
         sc.resolve_name) = self.saved

    def run_dry(self, n_players, *, weekly=True):
        clean = [{"player_key": i + 1, "per_game_standard": 10, "per_game_half_ppr": 11, "per_game_ppr": 12,
                  "games_reported": 9} for i in range(n_players)]
        sr.build_razzball_rows = lambda path: (clean, [], "2026-11-01")
        ros = [{"player_name": f"P{i}", "pos": "RB", "player_norm": f"p{i}", "gp": 9,
                "ros_standard": 90, "ros_half_ppr": 99, "ros_ppr": 108,
                "per_game_standard": 10, "per_game_half_ppr": 11, "per_game_ppr": 12}
               for i in range(n_players)]
        wk = {"weeks": {"9": [{"player_name": f"P{i}", "pos": "RB", "player_norm": f"p{i}", "gp": 1,
                                "points_standard": 9, "points_half_ppr": 10, "points_ppr": 11}
                               for i in range(n_players)]}, "not_offered_weeks": [], "errors": []}
        with tempfile.TemporaryDirectory() as t:
            cbs, rz = Path(t) / "cbs", Path(t) / "rz"
            cbs.mkdir(); rz.mkdir()
            (cbs / "snapshot.json").write_text(json.dumps({"vintage_date": "2026-11-01", "rows": ros}))
            if weekly:
                (cbs / "weekly_snapshot.json").write_text(json.dumps(wk))
            (rz / "snapshot.json").write_text("{}")
            return cap.main(["--cbs", str(cbs), "--razzball", str(rz), "--dry-run"])

    def test_full_pull_passes_and_writes_nothing(self):
        self.assertEqual(self.run_dry(200), 0)  # 200 players x 3 formats = 600 rows a horizon

    def test_short_pull_fails(self):
        self.assertEqual(self.run_dry(50), 1)  # 150 rows, under the floor of 300

    def test_missing_cbs_week_pages_fail(self):
        self.assertEqual(self.run_dry(200, weekly=False), 1)


class OneSourceMissingTests(unittest.TestCase):
    """JEG-2137: capture_projections_only saves the source that arrived and still fails."""

    def capture(self, present, *flags, unreadable=()):
        saved = []

        def razzball_rows(path):
            json.loads(path.read_text())
            return [], [], "2026-11-01"

        with tempfile.TemporaryDirectory() as t, \
                mock.patch.object(sc, "save_captures", lambda *a, **k: saved.append("cbs")), \
                mock.patch.object(sr, "save_captures", lambda *a, **k: saved.append("razzball")), \
                mock.patch.object(sr, "build_razzball_rows", razzball_rows), \
                mock.patch.object(cap, "_cbs_registry", lambda: None), \
                redirect_stdout(io.StringIO()) as out:
            for name in ("cbs", "razzball"):
                (Path(t) / name).mkdir()
                if name in present:
                    text = '{"vintage_date": "2026-11-01", "rows": []}'
                    (Path(t) / name / "snapshot.json").write_text(text[:20] if name in unreadable else text)
            rc = cap.main(["--cbs", f"{t}/cbs", "--razzball", f"{t}/razzball", *flags])
        return rc, saved, out.getvalue()

    def test_the_source_that_arrived_is_saved_and_the_run_fails(self):
        for here, gone in (("cbs", "razzball"), ("razzball", "cbs")):
            with self.subTest(gone=gone):
                rc, saved, out = self.capture({here})
                self.assertEqual((rc, saved), (1, [here]))
                self.assertIn(f"::error title=projection capture {gone}::", out)
                self.assertNotIn(f"::error title=projection capture {here}::", out)

    def test_a_source_that_cannot_be_read_does_not_stop_the_other(self):
        for gone, here in (("cbs", "razzball"), ("razzball", "cbs")):
            with self.subTest(gone=gone):
                rc, saved, out = self.capture({"cbs", "razzball"}, unreadable={gone})
                self.assertEqual((rc, saved), (1, [here]))
                self.assertIn(f"::error title=projection capture {gone}::", out)

    def test_both_or_neither(self):
        self.assertEqual(self.capture({"cbs", "razzball"})[:2], (0, ["cbs", "razzball"]))
        self.assertEqual(self.capture(set())[:2], (1, []))

    def test_a_dry_run_names_the_missing_source_and_writes_nothing(self):
        rc, saved, out = self.capture({"razzball"}, "--dry-run")
        self.assertEqual((rc, saved), (1, []))
        self.assertIn("::error title=projection capture cbs::", out)
        self.assertIn("[dry-run] razzball ros:", out)


class SundayCopyOwnerTests(unittest.TestCase):
    """JEG-2270 (Jeremy 2026-12-29, "Use 9:30 AM copy"): on a New York Sunday only
    capture_projections_only.py saves CBS and Razzball. Both savers' real code, a stand-in
    database that keeps rows, and a set clock."""

    SATURDAY_NIGHT, OVERNIGHT = "2027-01-03T03:25", "2027-01-03T07:25"
    CAPTURE, BACKSTOP, AFTER_KICKOFF = "2027-01-03T15:30", "2027-01-03T16:20", "2027-01-03T19:25"
    TUESDAY = "2027-01-05T15:25"

    def setUp(self):
        self.rows = []
        db = mock.Mock()
        db.get = lambda _table, params: [r for r in self.rows if all(
            f"{k}=eq.{r[k]}" in params for k in ("source", "source_week", "capture_phase", "horizon"))][:1]
        db.post = lambda _table, body, **_k: self.rows.extend(body)
        men = [{"player_key": i, "full_name": f"P{i}"} for i in range(120)]  # 360 rows, floor 300
        self.clean = [{**m, "per_game_standard": 10, "per_game_half_ppr": 11, "per_game_ppr": 12,
                       "games_reported": 1} for m in men]
        cbs = [{"player_name": m["full_name"], "pos": "RB", "player_norm": str(m["player_key"]), "gp": 1,
                **{f"{k}_{f}": 9 for k in ("ros", "per_game", "points") for f in ("standard", "half_ppr", "ppr")}}
               for m in men]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name in ("cbs", "razzball"):
            (self.dir / name).mkdir()
            (self.dir / name / "snapshot.json").write_text(json.dumps({"vintage_date": "2027-01-03", "rows": cbs}))
        (self.dir / "cbs" / "weekly_snapshot.json").write_text(json.dumps({"weeks": {"18": cbs}}))
        for target, name, new in (
                (sc, "_sb", lambda: db), (sr, "_sb", lambda: db), (sc, "fetch_players", lambda: []),
                (sc, "build_registry", lambda _players: None),
                (sc, "resolve_name", lambda _n, _p, _r, norm=None: (int(norm), None)),
                (sr, "build_razzball_rows", lambda _path: (self.clean, [], "2027-01-03"))):
            patcher = mock.patch.object(target, name, new)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_at(self, moment, job):
        """Runs one job at a UTC time. -> {(source, phase, horizon)} it stored."""
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return utc(moment).astimezone(tz)
        before = len(self.rows)
        with mock.patch.object(sc, "datetime", Clock), mock.patch.object(sr, "datetime", Clock), \
                redirect_stdout(io.StringIO()) as out:
            if job == "sync":
                sc.save_captures(self.dir / "cbs" / "snapshot.json", "2027-01-03")
                sr.save_captures(self.clean, "2027-01-03")
            else:
                self.assertEqual(cap.main(["--cbs", f"{self.dir}/cbs", "--razzball", f"{self.dir}/razzball"]), 0)
        self.assertNotIn("::error", out.getvalue())
        return {(r["source"], r["capture_phase"], r["horizon"]) for r in self.rows[before:]}

    @staticmethod
    def every(phase):
        return {("cbs", phase, "ros"), ("cbs", phase, "week"), ("razzball", phase, "ros")}

    def test_an_overnight_sync_leaves_the_sunday_copy_to_the_morning_job(self):
        self.assertEqual(self.run_at(self.OVERNIGHT, "sync"), set())
        self.assertEqual(self.run_at(self.CAPTURE, "capture"), self.every("sunday"))
        self.assertEqual(self.run_at(self.BACKSTOP, "capture"), set())  # first one wins

    def test_the_backstop_fills_a_missed_morning_job(self):
        self.assertEqual(self.run_at(self.OVERNIGHT, "sync"), set())
        self.assertEqual(self.run_at(self.BACKSTOP, "capture"), self.every("sunday"))

    def test_a_sync_after_kickoff_never_fills_the_sunday_copy(self):
        self.assertEqual(self.run_at(self.AFTER_KICKOFF, "sync"), set())

    def test_every_other_day_the_syncs_save_as_before(self):
        for moment in (self.SATURDAY_NIGHT, self.TUESDAY):
            with self.subTest(moment=moment):
                self.assertEqual(self.run_at(moment, "sync"), self.every("midweek"))


class RefusedSourceWorkflowTests(unittest.TestCase):
    """JEG-2137: each workflow's own script, run with a stand-in python3, date and sleep."""

    STUB = """#!/bin/bash
case "$1" in
  *check_projection_captures.py) exit 1 ;;
  *pull_*) src=cbs; [[ "$1" == *razzball* ]] && src=razzball
    n=$(cat "$T/tries_$src" 2>/dev/null || echo 0); echo $((n + 1)) > "$T/tries_$src"
    [ "$n" -lt "$(cat "$T/refuse_$src" 2>/dev/null || echo 0)" ] && { echo "refused $src"; exit 1; }
    mkdir -p "$3" && echo "{}" > "$3/snapshot.json" ;;
  *capture_projections_only.py) rc=0; echo "$6" >> "$T/flags"; [ -f "$T/capture_fails" ] && exit 1
    for i in 3 5; do [ -f "${!i}/snapshot.json" ] && echo "$i" >> "$T/captured" || rc=1; done; exit $rc ;;
  *) echo "unexpected $1"; exit 9 ;;
esac
"""

    def run_step(self, workflow, step, refuse, *, mode="write", capture_fails=False):
        """-> (exit code, sources captured) with refuse[source] refused pulls before one succeeds."""
        jobs = yaml.safe_load((WORKFLOWS / workflow).read_text())["jobs"]
        body = next(s["run"] for j in jobs.values() for s in j["steps"] if s.get("name", "").startswith(step))
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            stubs = {"python3": self.STUB, "sleep": "#!/bin/bash\n",
                     "date": '#!/bin/bash\n[ "$2" = +%u ] && echo 7 || echo 16\n'}
            for name, text in stubs.items():
                (tmp / name).write_text(text)
                (tmp / name).chmod(0o755)
            for source, n in refuse.items():
                (tmp / f"refuse_{source}").write_text(str(n))
            if capture_fails:
                (tmp / "capture_fails").touch()
            env = {**os.environ, "PATH": f"{t}:{os.environ['PATH']}", "T": t, "TMPDIR": t, "EVENT_MODE": mode}
            # GitHub runs a step's script with bash -e
            done = subprocess.run(["bash", "-e", "-c", body], env=env, capture_output=True, text=True, timeout=60)
            got = (tmp / "captured").read_text().split() if (tmp / "captured").exists() else []
            flags = set((tmp / "flags").read_text().splitlines())
        self.assertNotIn("unexpected", done.stdout)
        self.assertEqual(flags, {"" if mode == "write" else "--dry-run"}, f"{workflow}: mode {mode}")
        return done.returncode, {{"3": "cbs", "5": "razzball"}[i] for i in got}

    STEPS = (("projection-capture-sunday.yml", "Pull CBS and Razzball, then capture"),
             ("espn-weekly-store.yml", "Sunday backstop"))

    def test_a_refused_source_does_not_stop_the_other(self):
        for workflow, step in self.STEPS:
            for gone, here in (("cbs", "razzball"), ("razzball", "cbs")):
                with self.subTest(workflow=workflow, gone=gone):
                    self.assertEqual(self.run_step(workflow, step, {gone: 9}), (1, {here}))

    def test_both_arrive(self):
        for workflow, step in self.STEPS:
            with self.subTest(workflow=workflow):
                self.assertEqual(self.run_step(workflow, step, {}), (0, {"cbs", "razzball"}))

    def test_only_write_mode_writes(self):
        for mode in ("dry", ""):
            with self.subTest(mode=mode):
                self.assertEqual(self.run_step(*self.STEPS[0], {}, mode=mode)[0], 0)  # run_step checks the flag

    def test_a_failed_capture_fails_the_step(self):
        for workflow, step in self.STEPS:
            with self.subTest(workflow=workflow):
                self.assertEqual(self.run_step(workflow, step, {}, capture_fails=True), (1, set()))

    def test_a_retry_that_gets_the_refused_source_ends_green(self):
        self.assertEqual(self.run_step(*self.STEPS[0], {"cbs": 1}), (0, {"cbs", "razzball"}))


class WorkflowTests(unittest.TestCase):
    def test_capture_workflow_retries(self):
        wf = (WORKFLOWS / "projection-capture-sunday.yml").read_text()
        self.assertIn("until pull_and_capture; do", wf)
        self.assertIn('if [ "$attempt" -ge 3 ]', wf)

    def test_espn_sunday_run_backstops_then_checks_pre_kickoff(self):
        wf = (WORKFLOWS / "espn-weekly-store.yml").read_text()
        back = wf.index("Sunday backstop, CBS and Razzball pre-kickoff capture")
        check = wf.index("- name: Check projection captures (JEG-944)")
        self.assertLess(back, check)
        backstop = wf[back:check]
        self.assertIn('"$(date -u +%H)" -lt 16', backstop)
        self.assertIn("capture_projections_only.py", backstop)
        self.assertNotIn("save_cbsros_references.py", backstop)
        self.assertNotIn("save_razzball_references.py", backstop)
        self.assertIn("run: python3 pipelines/check_projection_captures.py --pre-kickoff", wf[check:])


if __name__ == "__main__":
    unittest.main()
