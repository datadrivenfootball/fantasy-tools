"""JEG-1522: terminal reports survive absent jobs and partial step timings."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from pipelines.chain_run_feedback import report, markdown

ROOT = Path(__file__).resolve().parents[1]

# Stands in for GitHub's CLI, including its refusal to combine --slurp with --jq.
FAKE_GH = '''
import json, os, sys
args = sys.argv[1:]
if '--slurp' in args and ('--jq' in args or '-q' in args):
    sys.exit('the `--slurp` option is not supported with `--jq` or `--template`')
jobs = any('/jobs?' in a for a in args)
if os.environ.get('FAIL') == ('jobs' if jobs else 'run'):
    sys.exit('HTTP 502')
job = lambda name: dict(name=name, conclusion='success', steps=[])
print(json.dumps([dict(jobs=[job('rebuild')]), dict(jobs=[job('second page')])] if jobs else
                 dict(id=42, run_attempt=2, head_sha='exact-head', status='completed',
                      conclusion='success', created_at='2026-11-05T00:00:00Z')))
'''


class FeedbackTest(unittest.TestCase):
    def run_data(self, conclusion='success'):
        return dict(id=42, run_attempt=2, head_sha='exact-head', status='completed',
                    conclusion=conclusion, created_at='2026-11-05T00:00:00Z')

    def test_pending_cancellation_is_terminal_without_claiming_replacement(self):
        data = report(self.run_data('cancelled'), [])
        self.assertEqual(data['conclusion'], 'cancelled')
        self.assertEqual(data['jobs'], [])
        self.assertIn('unknown', data['replacement'])
        self.assertIn('completed / cancelled', markdown(data))
        self.assertIn('exact-head', markdown(data))

    def test_timeout_and_queue_are_separate_from_execution(self):
        jobs = [dict(name='rebuild', conclusion='timed_out',
                     started_at='2026-11-05T00:30:00Z', completed_at='2026-11-05T02:30:00Z',
                     steps=[dict(name='validate', conclusion='cancelled',
                                 started_at='2026-11-05T01:00:00Z')])]
        data = report(self.run_data('timed_out'), jobs)
        self.assertEqual(data['jobs'][0]['queue_seconds'], 1800)
        self.assertEqual(data['jobs'][0]['execution_seconds'], 7200)
        self.assertIsNone(data['jobs'][0]['steps'][0]['seconds'])
        self.assertIn('timed_out', markdown(data))

    def test_step_duration(self):
        data = report(self.run_data(), [dict(name='rebuild', steps=[dict(
            name='import', started_at='2026-11-05T00:00:00Z', completed_at='2026-11-05T00:02:00Z')])])
        self.assertEqual(data['jobs'][0]['steps'][0]['seconds'], 120)

    def test_workflow_bounds_and_separates_proofs(self):
        workflow = (ROOT / '.github/workflows/rebuild-chain.yml').read_text()
        self.assertIn('group: rebuild-chain-${{ github.ref }}', workflow)
        self.assertEqual(workflow.count('timeout-minutes: 120'), 2)
        self.assertIn('cancel-in-progress: false', workflow)
        self.assertIn('JOB_STATUS_FOR_RECORD: ${{ job.status }}', workflow)
        self.assertIn('STATUS="$JOB_STATUS_FOR_RECORD"', workflow)
        self.assertIn('pending runs may be replaced', workflow)
        for marker in ('initial_validate_start', 'initial_validate_end', 'isolation_start',
                       'isolation_end_retry_validate_start', 'retry_validate_end'):
            self.assertIn(marker, workflow)

    def test_observer_runs_outside_publication_slot_on_trusted_code(self):
        workflow = (ROOT / '.github/workflows/chain-run-feedback.yml').read_text()
        self.assertIn('types: [completed]', workflow)
        self.assertNotIn('concurrency:', workflow)
        self.assertIn('github.event.repository.default_branch', workflow)
        self.assertIn('/attempts/$RUN_ATTEMPT/jobs?per_page=100', workflow)
        self.assertNotIn('secrets.', workflow)

    def run_step(self, fail=''):
        """Run the workflow's own shell step with a stand-in `gh`."""
        workflow = (ROOT / '.github/workflows/chain-run-feedback.yml').read_text()
        step = workflow.split('- name: Attribute completed run latency')[1].split('      - uses:')[0]
        self.assertIn('shell: bash', step)
        script = textwrap.dedent(step.split('run: |\n')[1])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name, body in (('gh', FAKE_GH), ('python3', None)):
                exe = tmp / 'bin' / name
                exe.parent.mkdir(exist_ok=True)
                if body is None:
                    exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
                else:
                    exe.write_text(f'#!{sys.executable}\n{body}')
                exe.chmod(0o755)
            env = dict(os.environ, PATH=f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", FAIL=fail,
                       PYTHONPATH=str(ROOT), GITHUB_REPOSITORY='o/r', RUN_ID='42', RUN_ATTEMPT='2',
                       GITHUB_STEP_SUMMARY=str(tmp / 'summary.md'))
            # The flags GitHub uses for `shell: bash`.
            done = subprocess.run(['bash', '--noprofile', '--norc', '-eo', 'pipefail', '-c', script],
                                  cwd=tmp, env=env, capture_output=True, text=True)
            out = tmp / 'output/chain-run-feedback.json'
            return done, json.loads(out.read_text()) if out.exists() else None

    @unittest.skipUnless(shutil.which('jq'), 'jq is not installed')
    def test_the_step_runs_and_reads_every_page_of_jobs(self):
        done, data = self.run_step()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([j['name'] for j in data['jobs']], ['rebuild', 'second page'])

    @unittest.skipUnless(shutil.which('jq'), 'jq is not installed')
    def test_the_step_fails_when_github_cannot_be_read(self):
        for call in ('run', 'jobs'):
            with self.subTest(call):
                done, data = self.run_step(fail=call)
                self.assertNotEqual(done.returncode, 0)
                self.assertIsNone(data)
