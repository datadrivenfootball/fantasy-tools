"""JEG-2179: a pulse committed during a chain run voids the run only when the red
fidelity holds differ.

The hold records are real ones (pulse commits 7e6251c81 and e3fec208c,
2026-12-24) with every field, because each pulse rewrites `since` and usually
`summary`: a comparison of whole records never matched in 24 real pulses.
The last class runs the workflow's own publish step against throwaway repos.
"""
import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipelines"))

import fidelity_hold as fh  # noqa: E402
import pulse_conflict as pc  # noqa: E402
from tests.test_rebuild_chain_conflict_handoff import scenario  # noqa: E402
from tests.test_rebuild_chain_workflow import FIXTURE, WORKFLOW  # noqa: E402

PULSE = "dist/modules/fidelity-pulse.json"
FC_SAVE = "2026-12-24T15:14:38+00:00"

RAZZBALL_RED = {
    "stage": "stored_vs_chart", "stages": ["stored_vs_chart"], "hold_level": "red",
    "reason": "fidelity: stored_vs_chart", "identity": "2026-12-23@2026-12-24T07:34:45.633923Z",
    "measured_site": "2026-12-23", "since": "2026-12-24T12:02:33.876178Z",
    "summary": "1572/1572 chart values equal stored snapshot 2026-12-23 (per game, 1 decimals)"}
CBSROS_AMBER = {
    "stage": "publisher_vs_stored", "stages": ["publisher_vs_stored", "stored_vs_chart"], "hold_level": "amber",
    "reason": "fidelity: publisher_vs_stored", "identity": "2026-12-24@2026-12-24T11:26:24.644857Z",
    "measured_site": "2026-12-23", "since": "2026-12-24T07:02:15.823577Z",
    "summary": "1062/1062 values match exactly across 3 columns"}
FANTASYCALC_RED = {
    "stage": "publisher_vs_stored", "stages": ["publisher_vs_stored"], "hold_level": "red",
    "reason": "fidelity: publisher_vs_stored", "identity": "fcwk16_2026-12-24t1514_v1",
    "measured_site": FC_SAVE, "since": "2026-12-24T21:54:10.183969Z",
    "summary": "149/1116 values match exactly across 6 columns; 967 values differ"}

SECTIONS = {
    "razzball": {"vintage": "2026-12-23", "combos": {}, "lineage": {"raw_built_at": "2026-12-24T12:09:00+00:00"}},
    "cbsros": {"vintage": "2026-12-23", "combos": {}},
    "fantasycalc": {"source_provenance": {"snapshot_fetched_at": FC_SAVE}, "combos": {}}}


def later(hold, **changes):
    """The same hold as the next pulse writes it."""
    return {**hold, "since": "2026-12-24T23:59:00.000000Z", "summary": "measured again", **changes}


def built_under(holds):
    """This run's fixture: the holds it was built with, applied by the chain's own code."""
    return fh.apply_fidelity_holds({"sources": copy.deepcopy(SECTIONS)}, holds, 16)[0]


def publishes(holds_then, holds_now, fixture=None):
    with tempfile.TemporaryDirectory() as td:
        pulse, built = Path(td) / "pulse.json", Path(td) / "fixture.json"
        pulse.write_text(json.dumps({"holds": holds_now}), encoding="utf-8")
        built.write_text(json.dumps(fixture or built_under(holds_then)), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            return pc.main([str(pulse), str(built)]) == 0


class RedHoldsDecideTest(unittest.TestCase):
    def test_same_red_hold_measured_again_publishes(self):
        self.assertTrue(publishes({"razzball": RAZZBALL_RED}, {"razzball": later(RAZZBALL_RED)}))

    def test_amber_changes_publish(self):
        for then, now in (({}, {"cbsros": CBSROS_AMBER}), ({"cbsros": CBSROS_AMBER}, {}),
                          ({"cbsros": CBSROS_AMBER},
                           {"cbsros": later(CBSROS_AMBER, stage="stored_vs_chart", reason="fidelity: stored_vs_chart")})):
            with self.subTest(then=sorted(then), now=sorted(now)):
                self.assertTrue(publishes(then, now))

    def test_red_starts_ends_or_changes_level_regenerates(self):
        amber = later(RAZZBALL_RED, hold_level="amber")
        for name, then, now in (("starts", {}, {"razzball": RAZZBALL_RED}), ("ends", {"razzball": RAZZBALL_RED}, {}),
                                ("red to amber", {"razzball": RAZZBALL_RED}, {"razzball": amber}),
                                ("amber to red", {"razzball": amber}, {"razzball": RAZZBALL_RED}),
                                ("another source", {"razzball": RAZZBALL_RED}, {"fantasycalc": FANTASYCALC_RED})):
            with self.subTest(name):
                self.assertFalse(publishes(then, now))

    def test_a_hold_without_a_level_is_red(self):
        old = {k: v for k, v in RAZZBALL_RED.items() if k != "hold_level"}
        self.assertFalse(publishes({}, {"razzball": old}))
        self.assertTrue(publishes({"razzball": old}, {"razzball": later(old)}))

    def test_red_measured_on_another_build_publishes(self):
        """JEG-799: this run was built from a newer save than the pulse measured."""
        self.assertTrue(publishes({}, {"razzball": later(RAZZBALL_RED, measured_site="2026-12-22")}))

    def test_red_on_a_newer_stored_save(self):
        """JEG-1194: leaves the live chart's own save alone, holds a build from the judged save."""
        red = later(FANTASYCALC_RED, scope=fh.SCOPE_STORED_NEWER, judged_save="2026-12-24T22:10:11+00:00")
        self.assertTrue(publishes({}, {"fantasycalc": red}))
        judged = {"sources": {"fantasycalc": {"source_provenance": {"snapshot_fetched_at": red["judged_save"]}}}}
        self.assertFalse(publishes({}, {"fantasycalc": red}, judged))

    def test_a_section_the_run_cleared_regenerates_while_still_listed_red(self):
        """JEG-2152: the run re-checked a rebuilt section and cleared it. Main's pulse
        may list it red for another reason now, so the older pulse is no guide."""
        red = {"razzball": {**RAZZBALL_RED, "measured_built_at": "2026-12-24T11:00:00+00:00"}}
        cleared, _ = fh.apply_fidelity_holds({"sources": copy.deepcopy(SECTIONS)}, red, 16, lambda root, built: (True, ""))
        self.assertNotIn("validationHold", cleared["sources"]["razzball"])
        now = later(RAZZBALL_RED, stage="publisher_vs_stored", stages=["publisher_vs_stored"])
        self.assertFalse(publishes({}, {"razzball": now}, cleared))

    def test_other_holds_and_unknown_sources_do_not_count(self):
        built = built_under({})
        built["sources"]["cbsros"]["validationHold"] = {"reason": "JEG-479: value check", "hold_level": "red"}
        self.assertTrue(publishes({}, {"draftsharks": later(RAZZBALL_RED)}, built))

    def test_a_red_the_chain_already_holds_publishes(self):
        """JEG-2182: the chain's red stays in force, so the pulse's red changes nothing. Its amber neither."""
        built = {"sources": copy.deepcopy(SECTIONS)}
        built["sources"]["razzball"]["validationHold"] = {"reason": "chain hold: review hold", "root": "razzball"}
        for now in ({"razzball": RAZZBALL_RED}, {"razzball": later(RAZZBALL_RED, hold_level="amber")}, {}):
            with self.subTest(now=now.get("razzball", {}).get("hold_level")):
                self.assertTrue(publishes({}, now, built))
        self.assertFalse(publishes({}, {"fantasycalc": FANTASYCALC_RED}, built))  # another source still counts

    def test_unreadable_input_regenerates(self):
        with tempfile.TemporaryDirectory() as td:
            good_pulse, good_fixture = Path(td) / "p.json", Path(td) / "f.json"
            good_pulse.write_text('{"holds": {}}')
            good_fixture.write_text(json.dumps(built_under({})))
            bad = Path(td) / "bad.json"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(pc.main([str(good_pulse), str(good_fixture)]), 0)
                self.assertEqual(pc.main([str(Path(td) / "missing"), str(good_fixture)]), 1)
                self.assertEqual(pc.main([str(good_pulse)]), 1)
                for text in ("", "NEW", "[]", "{}", '{"holds": null}', '{"holds": []}', '{"holds": {"razzball": "red"}}'):
                    bad.write_text(text)
                    self.assertEqual(pc.main([str(bad), str(good_fixture)]), 1, text)
                    if "holds" not in text:
                        self.assertEqual(pc.main([str(good_pulse), str(bad)]), 1, text)


class PublishStepTest(unittest.TestCase):
    """The workflow's own step, with the real comparison script."""

    def run_step(self, holds_then, holds_now, other=None, fixture=None, late_holds=None):
        built = fixture if fixture is not None else json.dumps(built_under(holds_then))
        real = str(ROOT / "pipelines" / "pulse_conflict.py")
        script = f"import runpy\nrunpy.run_path({real!r}, run_name='__main__')\n"
        pushed = {PULSE: json.dumps({"holds": holds_now}), **(other or {})}
        late = None if late_holds is None else {PULSE: json.dumps({"holds": late_holds})}
        return built, late or pushed, scenario(WORKFLOW.replace("sleep 10", "sleep 0"), pushed, fixture=built,
                                               scripts={"pipelines/pulse_conflict.py": script}, late_push=late)

    def test_a_measurement_only_pulse_no_longer_voids_the_run(self):
        built, pushed, r = self.run_step({"razzball": RAZZBALL_RED},
                                         {"razzball": later(RAZZBALL_RED), "cbsros": CBSROS_AMBER})
        self.assertEqual(r["rc"], 0, r["log"])
        self.assertIsNone(r["dispatch"], r["log"])
        self.assertEqual(r["remote_fixture"], built)
        self.assertEqual(r["remote_files"][PULSE], pushed[PULSE])  # main's newer pulse stays
        self.assertIn("pushed=true", r["outputs"])

    def assert_hands_off(self, r):
        self.assertEqual(r["rc"], 0, r["log"])
        self.assertTrue(r["remote_head_is_other"], r["log"])
        self.assertIn("bake_players=true", r["dispatch"])
        self.assertIn("handoff=true", r["outputs"])

    def test_a_new_red_hands_off(self):
        self.assert_hands_off(self.run_step({}, {"razzball": RAZZBALL_RED})[2])

    def test_a_pulse_between_push_tries_is_judged_too(self):
        """The first push is rejected because a pulse landed after the fetch; the next try compares that pulse."""
        built, late, r = self.run_step({"razzball": RAZZBALL_RED}, {"razzball": RAZZBALL_RED},
                                       late_holds={"razzball": later(RAZZBALL_RED), "cbsros": CBSROS_AMBER})
        self.assertEqual(r["rc"], 0, r["log"])
        self.assertIn("rejected", r["log"])
        self.assertEqual(r["log"].count("does not void this run"), 2, r["log"])
        self.assertIsNone(r["dispatch"], r["log"])
        self.assertEqual(r["remote_fixture"], built)
        self.assertEqual(r["remote_files"][PULSE], late[PULSE])
        self.assertIn("pushed=true", r["outputs"])

    def test_a_new_red_between_push_tries_hands_off(self):
        _, _, r = self.run_step({}, {}, late_holds={"razzball": RAZZBALL_RED})
        self.assertIn("rejected", r["log"])
        self.assert_hands_off(r)

    def test_another_input_still_hands_off(self):
        self.assert_hands_off(self.run_step({}, {}, other={"config/x.json": "{}"})[2])

    def test_an_unreadable_fixture_hands_off(self):
        self.assert_hands_off(self.run_step({}, {}, fixture="NEW")[2])


if __name__ == "__main__":
    unittest.main()
