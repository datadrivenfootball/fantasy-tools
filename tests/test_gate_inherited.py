"""Gate inheritance check: failures that also fail on main do not block PRs (JEG-1913).

Tests that the gate PASSES when:
  - a blocking step's only failure is registry-known for 'local' context
  - AND that test also fails on origin/main (simulated here via verify logic)

Tests that the gate FAILS (not inherited) when:
  - the failure has no registry entry
  - OR the test passes on main

Run: python3 -m unittest tests.test_gate_inherited
"""
import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pipelines'))
from baseline_reds import pr_gate_inherited, load_registry  # noqa: E402


FAKE_LOG_TEMPLATE = """\
test_something (tests.test_example.ExampleTest) ... FAIL

======================================================================
FAIL: test_something (tests.test_example.ExampleTest)
----------------------------------------------------------------------
AssertionError: Expected True

----------------------------------------------------------------------
Ran 1 test in 0.001s

FAILED (failures=1)
"""


class PrGateInheritedTest(unittest.TestCase):

    def _make_entries(self, test_id='tests.test_example.ExampleTest.test_something',
                      ticket='JEG-9999', context='local', signature=None, expires=None):
        entry = {
            'test_id': test_id,
            'where': [context],
            'first_seen_main_sha': 'abc123',
            'ticket': ticket,
            'reason': 'test entry',
        }
        if signature:
            entry['signature'] = signature
        if expires:
            entry['expires'] = expires
        return [entry]

    def test_all_known_when_registry_covers_failure(self):
        entries = self._make_entries()
        all_known, failing, entry_map = pr_gate_inherited(FAKE_LOG_TEMPLATE, entries)
        self.assertTrue(all_known, "registry-covered failure should be all_known")
        self.assertEqual(failing, ['tests.test_example.ExampleTest.test_something'])
        self.assertEqual(entry_map, {'tests.test_example.ExampleTest.test_something': 'JEG-9999'})

    def test_not_all_known_when_no_registry_entry(self):
        all_known, failing, entry_map = pr_gate_inherited(FAKE_LOG_TEMPLATE, [])
        self.assertFalse(all_known, "unregistered failure must not be all_known")
        self.assertEqual(failing, ['tests.test_example.ExampleTest.test_something'])
        self.assertEqual(entry_map, {})

    def test_not_all_known_when_wrong_context(self):
        entries = self._make_entries(context='CI')
        all_known, failing, _ = pr_gate_inherited(FAKE_LOG_TEMPLATE, entries, context='local')
        self.assertFalse(all_known, "entry for CI context should not count for local")

    def test_not_all_known_when_signature_mismatch(self):
        entries = self._make_entries(signature='DIFFERENT SIGNATURE')
        all_known, failing, _ = pr_gate_inherited(FAKE_LOG_TEMPLATE, entries)
        self.assertFalse(all_known, "signature mismatch should not be all_known")

    def test_all_known_when_signature_matches(self):
        entries = self._make_entries(signature='AssertionError: Expected True')
        all_known, _, _ = pr_gate_inherited(FAKE_LOG_TEMPLATE, entries)
        self.assertTrue(all_known, "matching signature should be all_known")

    def test_not_all_known_when_expired(self):
        entries = self._make_entries(expires='2020-01-01')
        all_known, _, _ = pr_gate_inherited(FAKE_LOG_TEMPLATE, entries, today=None)
        # expired in 2020, today is well past
        import datetime
        all_known, _, _ = pr_gate_inherited(FAKE_LOG_TEMPLATE, entries, today=datetime.date(2026, 12, 10))
        self.assertFalse(all_known, "expired entry should not be all_known")

    def test_no_failures_returns_empty(self):
        log = "Ran 1 test in 0.001s\n\nOK\n"
        all_known, failing, entry_map = pr_gate_inherited(log, [])
        self.assertFalse(all_known, "no failures: all_known should be False (empty)")
        self.assertEqual(failing, [])
        self.assertEqual(entry_map, {})

    def test_partial_coverage_not_all_known(self):
        """Two failures; only one is in the registry."""
        log = """\
test_a (tests.test_example.ExampleTest) ... FAIL
test_b (tests.test_example.ExampleTest) ... FAIL

FAIL: test_a (tests.test_example.ExampleTest)
----------------------------------------------------------------------
AssertionError: a failed

FAIL: test_b (tests.test_example.ExampleTest)
----------------------------------------------------------------------
AssertionError: b failed

FAILED (failures=2)
"""
        entries = self._make_entries(test_id='tests.test_example.ExampleTest.test_a')
        all_known, failing, entry_map = pr_gate_inherited(log, entries)
        self.assertFalse(all_known, "partial coverage must not be all_known")
        self.assertEqual(len(failing), 2)
        self.assertIn('tests.test_example.ExampleTest.test_a', entry_map)
        self.assertNotIn('tests.test_example.ExampleTest.test_b', entry_map)

    def test_real_registry_loads(self):
        registry_path = Path(__file__).resolve().parents[1] / 'docs/baseline-reds/registry.json'
        entries = load_registry(registry_path)
        self.assertIsInstance(entries, list)
        self.assertGreater(len(entries), 0)


ROOT = Path(__file__).resolve().parents[1]
GATE = (ROOT / 'ci/local/pr-gate.sh').read_text()


class CheckInheritedCliTest(unittest.TestCase):
    """The command pr-gate.sh runs, end to end (it once hit a NameError)."""

    def run_cli(self, entries):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / 'registry.json'
            registry.write_text(json.dumps(entries))
            return subprocess.run(
                [sys.executable, '-m', 'pipelines.baseline_reds', '--check-inherited',
                 '--context', 'local', '--registry', str(registry)],
                input=FAKE_LOG_TEMPLATE, capture_output=True, text=True, cwd=ROOT)

    def test_known_failure_is_reported_inherited(self):
        done = self.run_cli([{
            'test_id': 'tests.test_example.ExampleTest.test_something', 'where': ['local'],
            'first_seen_main_sha': 'a' * 40, 'ticket': 'JEG-9999', 'reason': 'test'}])
        self.assertEqual(0, done.returncode, done.stderr)
        out = json.loads(done.stdout)
        self.assertTrue(out['all_known'])
        self.assertEqual({'tests.test_example.ExampleTest.test_something': 'JEG-9999'}, out['entries'])

    def test_unknown_failure_exits_nonzero(self):
        done = self.run_cli([])
        self.assertEqual(1, done.returncode, done.stderr)
        self.assertFalse(json.loads(done.stdout)['all_known'])


class GateScriptRulesTest(unittest.TestCase):
    """Rules pr-gate.sh must keep so a PR fails only for its own changes."""

    def test_registry_and_checker_come_from_main_not_the_pr(self):
        self.assertIn('--registry "${MAIN_WT}/docs/baseline-reds/registry.json"', GATE)
        check = GATE[GATE.index('check_step_inherited() {'):]
        self.assertIn('cd "${MAIN_WT}"', check[:check.index('verify_on_main "${failing_tests')])
        self.assertNotIn('SCRIPT_DIR}/../pipelines', GATE)

    def test_main_is_built_on_the_prs_snapshot_before_its_tests_run(self):
        build = GATE[GATE.index('prepare_main_build() {'):GATE.index('verify_on_main() {')]
        self.assertLess(build.index('use_data_snapshot.py" --apply'), build.index('make sync'))
        verify = GATE[GATE.index('verify_on_main() {'):GATE.index('check_step_inherited() {')]
        self.assertLess(verify.index('prepare_main_build'), verify.index('-m unittest'))

    def test_main_results_cache_is_keyed_by_snapshot(self):
        self.assertIn('MAIN_TESTS_CACHE="${GATE_HOME}/results/main-${MAIN_SHA:0:12}-${SNAP_TREE:0:12}-tests.json"', GATE)


if __name__ == '__main__':
    unittest.main()
