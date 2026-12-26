"""Behaviour tests for .github/workflows/live-page-synthetic.yml's monitor-bridge.

Defect (found on the 2026-10-03 05:53 CDT scheduled run 37117867195): the
`live-gate` job PASSED but the run reported failure, because the
`monitor-bridge` step `Validate and prepare monitor artifact` died with
`KeyError: 'generated_at'`. Root cause: producer/consumer schema mismatch --
`tests/rendered_gate/live.mjs` writes camelCase `generatedAt`, the bridge read
snake_case `generated_at`. Net effect: the daily live-page check showed RED on
the monitor while the page was fine, and the monitor never received fresh
synthetic-gate results.

These tests do not just read the YAML: they extract the real `run:` script and
execute it against producer-shaped reports. Every rule is negative-tested,
including a discrimination run proving the pre-fix script fails on the same
input the fixed script handles.
"""
import json
import re
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github/workflows/live-page-synthetic.yml").read_text(encoding="utf-8")

STEP = "Validate and prepare monitor artifact"

# What GitHub's runner interpolates before bash sees the script.
GH_INTERPOLATION = {
    "${{ github.server_url }}": "https://github.com",
    "${{ github.repository }}": "o/r",
    "${{ github.run_id }}": "123",
}

# The exact pre-fix reader line, reintroduced for the discrimination test.
BUGGY_READER = "generated_at = datetime.fromisoformat(data['generated_at'].replace('Z', '+00:00'))"


def step_blocks(text):
    blocks, current = [], None
    for line in text.splitlines():
        if re.match(r"^      - ", line):
            if current is not None:
                blocks.append("\n".join(current))
            current = [line]
        elif current is not None and (line.startswith("        ") or not line.strip()):
            current.append(line)
        elif current is not None:
            blocks.append("\n".join(current))
            current = None
    if current is not None:
        blocks.append("\n".join(current))
    return blocks


def find_step(text, name):
    for block in step_blocks(text):
        if re.search(rf"^\s*(- )?name:\s*{re.escape(name)}\s*$", block, re.M):
            return block
    return None


def script_of(block):
    lines = block.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s+)run:\s*\|\s*$", line)
        if m:
            indent = len(m.group(1)) + 2
            body = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and len(nxt) - len(nxt.lstrip()) < indent:
                    break
                body.append(nxt[indent:] if len(nxt) >= indent else "")
            return "\n".join(body).rstrip() + "\n"
    return None


def interpolated(script):
    for expr, value in GH_INTERPOLATION.items():
        script = script.replace(expr, value)
    assert "${{" not in script, "uninterpolated GitHub expression left in script"
    return script


def run_bridge(script, report):
    """Run the bridge script in a temp dir holding the given report. Returns (rc, json)."""
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "output"
        out.mkdir()
        if report is not None:
            (out / "live-page-synthetic.json").write_text(json.dumps(report))
        env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": td}
        r = subprocess.run(["bash", "-e", "-c", script], cwd=td, env=env,
                           capture_output=True, text=True)
        result_path = out / "live-page-synthetic.json"
        data = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else None
        return r, data


def producer_report(**overrides):
    """A report shaped exactly like tests/rendered_gate/live.mjs emits."""
    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "url": "https://example.invalid/",
        "expectedBuilds": ["tv-20261003-0000-abcdef12"],
        "liveTag": "tv-20261003-0000-abcdef12",
        "buildStamp": "tv-20261003-0000-abcdef12",
        "httpStatus": 200,
        "pageErrors": [],
        "problems": [],
        "passed": True,
    }
    report.update(overrides)
    return report


class LivePageSyntheticBridgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        block = find_step(WORKFLOW, STEP)
        assert block is not None, f"step {STEP!r} missing from workflow"
        cls.script = interpolated(script_of(block))
        assert cls.script, f"step {STEP!r} has no run block"

    def test_camelcase_report_is_accepted_and_green(self):
        """The real producer shape (generatedAt): exit 0, monitor green, run metadata set."""
        r, data = run_bridge(self.script, producer_report())
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(data["monitor"]["status"], "green")
        self.assertTrue(data["monitor"]["freshness"]["is_fresh"])
        self.assertEqual(data["run_id"], "123")
        self.assertEqual(data["run_url"], "https://github.com/o/r/actions/runs/123")

    def test_snake_case_report_still_accepted(self):
        """Legacy fallback paths write generated_at; the reader tolerates both."""
        report = producer_report()
        del report["generatedAt"]
        report["generated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        r, data = run_bridge(self.script, report)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(data["monitor"]["status"], "green")

    def test_stale_report_is_marked_stale(self):
        """A 40-hour-old report keeps the freshness math working: status stale."""
        old = (datetime.now(timezone.utc) - timedelta(hours=40)).isoformat().replace("+00:00", "Z")
        r, data = run_bridge(self.script, producer_report(generatedAt=old))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(data["monitor"]["status"], "stale")
        self.assertFalse(data["monitor"]["freshness"]["is_fresh"])

    def test_missing_timestamp_fails_closed(self):
        """No timestamp at all is a corrupt artifact: fail, never guess a status."""
        report = producer_report()
        del report["generatedAt"]
        r, _ = run_bridge(self.script, report)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("neither generatedAt nor generated_at", r.stderr)

    def test_prefixed_script_fails_on_producer_shape(self):
        """Discrimination: the pre-fix reader raises KeyError on the producer's
        camelCase report -- the exact failure from run 37117867195."""
        fixed_reader = (
            "raw_ts = data.get('generatedAt', data.get('generated_at'))\n"
            "if not raw_ts:\n"
            "    raise SystemExit('live-page-synthetic.json has neither generatedAt nor generated_at')\n"
            "generated_at = datetime.fromisoformat(str(raw_ts).replace('Z', '+00:00'))"
        )
        self.assertIn(fixed_reader, self.script, "fixed reader block not found in extracted script")
        buggy = self.script.replace(fixed_reader, BUGGY_READER)
        r, _ = run_bridge(buggy, producer_report())
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("KeyError", r.stderr)



class ExpectedBuildTagsTest(unittest.TestCase):
    """JEG-1604: the gate failed on all 14 runs from 2026-12-12 while the live build was current on 11. It wanted
    HEAD or HEAD~1 only, but the Mac publishes minutes after a push and several commits land meanwhile. Runs the
    real step in a repo whose commits have known ages."""

    def tags(self, ages_in_minutes):
        block = find_step(WORKFLOW, "Compute expected build tag(s) from HEAD")
        script = script_of(block).replace("${{ github.event.inputs.expected_build }}", "")
        self.assertNotIn("${{", script)
        with tempfile.TemporaryDirectory() as td:
            env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": td, "GITHUB_OUTPUT": f"{td}/out",
                   "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
            subprocess.run(["git", "init", "-q", td], env=env, check=True)
            shas = {}
            for age in ages_in_minutes:
                at = (datetime.now(timezone.utc) - timedelta(minutes=age)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
                subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", str(age)], cwd=td, check=True,
                               env={**env, "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at})
                shas[subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=td, env=env, text=True).strip()] = age
            subprocess.run(["bash", "-e", "-c", script], cwd=td, env=env, check=True, capture_output=True)
            lines = Path(f"{td}/out").read_text(encoding="utf-8").splitlines()
        self.assertEqual(("tags<<EOF", "EOF"), (lines[0], lines[-1]))
        return [next(age for sha, age in shas.items() if sha.startswith(t.rsplit("-", 1)[1])) for t in lines[1:-1]]

    def test_every_tip_of_the_last_two_hours_is_accepted_newest_first(self):
        # 300 was still the tip two hours ago (until 90 landed); 400 was not.
        self.assertEqual([5, 20, 40, 90, 300], self.tags([400, 300, 90, 40, 20, 5]))

    def test_a_quiet_main_accepts_only_its_head(self):
        self.assertEqual([300], self.tags([500, 400, 300]))


class LiveMatchTest(unittest.TestCase):
    """tests/rendered_gate/live_match.mjs: the same build and the same page, spelled two ways."""

    def match(self, fn, *args):
        js = f"import({json.dumps((ROOT / 'tests/rendered_gate/live_match.mjs').as_uri())})" \
             f".then(m => console.log(JSON.stringify(m.{fn}(...{json.dumps(args)}))))"
        return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)

    def test_a_longer_commit_id_is_the_same_build(self):
        # Run 51783443829: the shallow CI clone wrote 7 characters, the Mac's full clone 9.
        self.assertTrue(self.match("sameBuild", "tv-20261225-1203-982993e", "tv-20261225-1203-982993e4b"))
        self.assertTrue(self.match("sameBuild", "tv-20261225-1203-982993e4b", "tv-20261225-1203-982993e"))

    def test_another_commit_time_or_no_tag_is_not(self):
        live = "tv-20261225-1203-982993e4b"
        for other in ("tv-20261225-1203-982993f", "tv-20261225-1204-982993e", "tv-20261225-1203-9829", "tv-19700101-0000-deadbee",
                      "", None):
            self.assertFalse(self.match("sameBuild", other, live), other)

    def test_html_suffix_does_not_make_another_page(self):
        site = "https://example.invalid/"
        self.assertTrue(self.match("samePage", site + "connect#s=AAAA", site + "connect.html"))
        self.assertTrue(self.match("samePage", site + "values.html?x=1", site + "values.html"))
        for landed in ("", "find", "values/", "classic/values"):
            self.assertFalse(self.match("samePage", site + landed, site + "values.html"), landed)
        self.assertFalse(self.match("samePage", "https://other.invalid/values", site + "values.html"))

    def test_the_gate_uses_both(self):
        live = (ROOT / "tests/rendered_gate/live.mjs").read_text(encoding="utf-8")
        self.assertIn("expectedBuilds.some((tag) => sameBuild(tag, report.liveTag))", live)
        self.assertIn("const landed = (u) => samePage(u, want);", live)


if __name__ == "__main__":
    unittest.main()
