"""JEG-2083: ~/ddf-runner/data-jobs.off hands the data jobs to GitHub.

Runs the real poll-dispatches.sh, gh shim and triggers.py against a temp HOME
with fake psql, security, gh and run-workflow.sh. No network, no launches.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "ci" / "local"
sys.path.insert(0, str(LOCAL))
import triggers  # noqa: E402

SHARKS = '{"sources": "draftsharks,fantasysharks"}'
ROWS = [
    (11, "SELECT public.dispatch_gha_workflow('rebuild-chain.yml', '{\"source\": \"pg_cron\"}'::jsonb)"),
    (12, "SELECT public.dispatch_gha_workflow('pages.yml', '{}'::jsonb)"),
    (13, "SELECT public.dispatch_gha_workflow('source-probe.yml', '%s'::jsonb)" % SHARKS),
    (14, "SELECT public.dispatch_gha_workflow('source-probe.yml', '{\"sources\": \"fantasycalc\"}'::jsonb)"),
    (15, "SELECT public.dispatch_vintage_check()"),
]


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="ddf-data-jobs-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.runner = self.home / "ddf-runner"
        self.local = self.runner / "ci" / "local"
        shutil.copytree(LOCAL, self.local)
        self.calls = self.home / "calls"
        self.calls.write_text("")
        self.script(self.local / "run-workflow.sh", f'echo "local $1 $2" >> "{self.calls}"')
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.script(self.bin / "gh", f'echo "gh $*" >> "{self.calls}"')
        self.script(self.bin / "security", "echo postgres://fake")
        (self.home / "rows").write_text("".join(f"{i}|{c}\n" for i, c in ROWS))
        self.script(self.bin / "psql", f'cat "{self.home}/rows"')

    @staticmethod
    def script(path, body):
        path.write_text(f"#!/usr/bin/env bash\n{body}\n")
        path.chmod(0o755)

    def off(self):
        (self.runner / "data-jobs.off").touch()

    def run_script(self, *argv):
        env = {"HOME": str(self.home), "PATH": f"{self.bin}:{os.environ['PATH']}", "USER": "t", "LOGNAME": "t",
               "DDF_REAL_GH": str(self.bin / "gh")}
        return subprocess.run([str(a) for a in argv], env=env, cwd=self.home, text=True,
                              capture_output=True, check=True).stdout

    def recorded(self, count):
        """The launches, once `count` background ones have written their line."""
        deadline = time.time() + 20
        while time.time() < deadline and len(self.calls.read_text().splitlines()) < count:
            time.sleep(0.05)
        time.sleep(0.2)  # an extra, unwanted launch would show up here
        return sorted(self.calls.read_text().splitlines())


class Poller(Sandbox):
    def poll(self):
        state = self.home / "Library/Application Support/ddf-runner"
        state.mkdir(parents=True)
        (state / "last_runid").write_text("10\n")
        out = self.run_script("bash", self.local / "poll-dispatches.sh")
        self.assertEqual((state / "last_runid").read_text().strip(), "15")
        return out

    def test_switch_absent_runs_every_dispatch_here(self):
        self.poll()
        self.assertEqual(self.recorded(5), sorted([
            'local rebuild-chain.yml {"source": "pg_cron"}', "local pages.yml {}",
            f"local source-probe.yml {SHARKS}", 'local source-probe.yml {"sources": "fantasycalc"}',
            "local source-vintage-check.yml {}"]))

    def test_off_keeps_only_the_deploy_and_fantasy_sharks(self):
        self.off()
        out = self.poll()
        self.assertEqual(self.recorded(2), [
            "local pages.yml {}", 'local source-probe.yml {"sources": "fantasysharks"}'])
        self.assertEqual(out.count("Left to GitHub"), 3)

    def test_off_blank_sources_means_all_so_sharks_still_runs(self):
        self.off()
        for inputs in ("{}", '{"sources": ""}', '{"sources": null}'):
            with self.subTest(inputs=inputs):
                out = self.run_script("bash", "-c", 'source "$0"; mac_dispatch_inputs source-probe.yml "$1"',
                                      self.local / "data-jobs.sh", inputs)
                self.assertEqual(json.loads(out), {"sources": "fantasysharks"})


class Shim(Sandbox):
    def shim(self, *args):
        self.run_script(self.local / "gh-shim" / "gh", *args)

    def test_switch_absent_chains_locally(self):
        self.shim("workflow", "run", "rebuild-chain.yml", "-f", "source=x")
        self.assertEqual(self.recorded(1), ['local rebuild-chain.yml {"source": "x"}'])

    def test_off_chains_on_github(self):
        self.off()
        self.shim("workflow", "run", "rebuild-chain.yml", "-f", "source=x")
        self.assertEqual(self.recorded(1), [
            "gh workflow run rebuild-chain.yml -f source=x --repo datadrivenfootball/fantasy-tools"])

    def test_off_keeps_a_repo_the_caller_gave(self):
        self.off()
        self.shim("workflow", "run", "rebuild-chain.yml", "-R", "o/r", "--ref", "main")
        self.assertEqual(self.recorded(1), ["gh workflow run rebuild-chain.yml -R o/r --ref main"])

    def test_off_fantasy_sharks_sync_stays_here(self):
        self.off()
        self.shim("workflow", "run", "fantasysharks-supabase-sync.yml", "-f", "mode=write")
        self.assertEqual(self.recorded(1), ['local fantasysharks-supabase-sync.yml {"mode": "write"}'])


class Triggers(Sandbox):
    DOCS = {"pages.yml": {"on": {"push": {"branches": ["main"]}}},
            "v2-render-test.yml": {"on": {"push": {"branches": ["main"]}}},
            "full-suite.yml": {"on": {"schedule": [{"cron": "* * * * *"}]}},
            "source-lateness.yml": {"on": {"schedule": [{"cron": "* * * * *"}]}}}

    def setUp(self):
        super().setUp()
        self.started = []
        for name, value in {
            "RUNNER": self.runner, "LOCKS": self.home / "locks", "log": lambda msg: None,
            "remote_heads": lambda: {"main": "b" * 40}, "workflows_at": lambda commit: self.DOCS,
            "is_ancestor": lambda a, b: True, "has_human_commit": lambda a, b: True, "is_bot": lambda c: False,
            "git": lambda *a, **k: "app/x.js", "running": lambda w: False,
            "start_workflow": lambda w, env, why: self.started.append(w),
        }.items():
            patch = mock.patch.object(triggers, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        (self.home / "locks").mkdir()

    def push(self, **state):
        state = {"heads": {"main": "a" * 40}, **state}
        triggers.push_tick(state)
        return state

    def schedule(self):
        state = {"schedule_last": "2026-12-24T00:00:00+00:00"}
        triggers.schedule_tick(state, set())
        return state

    def test_switch_absent_starts_everything(self):
        self.push()
        self.schedule()
        self.assertEqual(sorted(self.started), ["full-suite.yml", "pages.yml", "source-lateness.yml", "v2-render-test.yml"])

    def test_off_starts_only_the_deploy(self):
        self.off()
        state = self.push(pending={"v2-render-test.yml@main": {"workflow": "v2-render-test.yml", "branch": "main"}})
        self.assertEqual(self.started, ["pages.yml"])
        self.assertEqual(state["pending"], {})

    def test_off_schedules_start_only_the_hourly_lateness_check(self):
        self.off()
        state = self.schedule()
        self.assertEqual(self.started, ["source-lateness.yml"])
        self.assertNotEqual(state["schedule_last"], "2026-12-24T00:00:00+00:00")


class OneRule(Sandbox):
    def test_shell_and_python_keep_the_same_workflows(self):
        text = (LOCAL / "data-jobs.sh").read_text()
        case = re.search(r"^    (\S+\.yml(?:\|\S+\.yml)*)\) return 0", text, re.M).group(1)
        self.assertEqual(tuple(case.split("|")), triggers.MAC_KEEPS)

    def test_github_leaves_fantasy_sharks_to_the_mac(self):
        steps = yaml.safe_load((ROOT / ".github/workflows/source-probe.yml").read_text())["jobs"]["probe"]["steps"]
        step = next(s["run"] for s in steps if s.get("name") == "Probe sources")
        self.script(self.bin / "python3", f'[ "$1" = - ] || echo "$*" >> "{self.calls}"')
        for act, skipped in (("", True), ("true", False)):
            with self.subTest(act=act):
                self.calls.write_text("")
                self.run_script("env", f"ACT={act}", "SOURCES=draftsharks,fantasysharks", "DRY=false", "bash", "-c", step)
                call = self.calls.read_text()
                self.assertIn("probe --sources draftsharks,fantasysharks", call)
                self.assertEqual("--skip fantasysharks" in call, skipped)


if __name__ == "__main__":
    unittest.main()
