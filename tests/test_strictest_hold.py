"""JEG-2182: the strictest hold on a source stands, whoever set it. JEG-2183: a hold's new level starts a chain run.

Red takes a source out of DDF Value, amber is only a label. On 2026-12-13 (01:04Z) and 2026-12-14 (16:12Z) the chain
held FantasyCalc red and the pulse's amber hold replaced it, so the held chart counted in DDF Value until the next
update.

The holds are set and released by each owner's own code, in the order the chain step runs them:
rebuild_comparison_chain (isolate_hold), value_check.py hold, fidelity_hold.py apply.
"""
import argparse
import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipelines"))

import fidelity_hold as fh  # noqa: E402
import fidelity_pulse as fp  # noqa: E402
import rebuild_comparison_chain as chain  # noqa: E402
import value_check as vc  # noqa: E402

SAVE = "2026-12-12T18:05:44+00:00"
SRC = "fantasycalc"
CHAIN = "chain hold: failed at stage 'promote'"
VALUE = f"engine and Python reference disagree on {SRC}"
PULSE = "fidelity: stored_vs_chart"


def pulse_hold(level):
    """A pulse hold on the live section. level None: a record from before hold_level."""
    hold = {"stage": "stored_vs_chart", "stages": ["stored_vs_chart"], "reason": PULSE, "measured_site": SAVE,
            "identity": "fcwk14", "since": "2026-12-13T00:40:00Z", "summary": "990 values changed"}
    return hold if level is None else {**hold, "hold_level": level}


def fixture(hold=None):
    section = {"week_designated": "Week 14", "combos": {"ppr_12": {"native": {"a": 1.0}}},
               "source_provenance": {"snapshot_fetched_at": SAVE}}
    return {"sources": {SRC: {**section, **({"validationHold": hold} if hold else {})}, "espn": {"combos": {}}}}


def level(hold):
    return None if not hold else "amber" if hold.get("hold_level") == "amber" else "red"


class EveryOwnerAndLevel(unittest.TestCase):
    OTHERS = {"chain": {"reason": CHAIN, "root": SRC, "stage": "promote", "week": 14},
              "value check": {"reason": VALUE, "root": SRC, "week": 14}}

    def apply(self, standing, pulse_level):
        out, report = fh.apply_fidelity_holds(fixture(standing), {SRC: pulse_hold(pulse_level)}, 14)
        return out["sources"][SRC]["validationHold"], report[SRC]

    def test_a_fidelity_hold_on_top_of_another_owners(self):
        for owner, base in self.OTHERS.items():
            for other_level in ("red", None, "amber"):
                standing = base if other_level is None else {**base, "hold_level": other_level}
                for pulse_level in ("red", None, "amber"):
                    with self.subTest(owner=owner, other=other_level, pulse=pulse_level):
                        hold, report = self.apply(standing, pulse_level)
                        stricter = other_level == "amber" and pulse_level != "amber"
                        self.assertEqual("amber" if other_level == pulse_level == "amber" else "red", level(hold))
                        self.assertEqual(PULSE if stricter else base["reason"], hold["reason"])
                        self.assertEqual([SRC] if stricter else [], report["sections"])
                        self.assertEqual({} if stricter else {SRC: standing}, report["standing"])

    def test_another_owners_red_on_top_of_a_fidelity_hold(self):
        for pulse_level in ("red", None, "amber"):
            with self.subTest(pulse=pulse_level):
                carried = fh.apply_fidelity_holds(fixture(), {SRC: pulse_hold(pulse_level)}, 14)[0]
                held = vc.apply_holds(carried, None, {SRC: [SRC]}, 14)
                self.assertEqual(VALUE, held["sources"][SRC]["validationHold"]["reason"])
                self.assertEqual("red", level(held["sources"][SRC]["validationHold"]))

    def test_the_pulses_own_hold_is_always_replaced(self):
        for before in ("red", None, "amber"):
            for now in ("red", None, "amber"):
                with self.subTest(before=before, now=now):
                    old = {"reason": PULSE, "root": SRC, "week": 13, **({"hold_level": before} if before else {})}
                    hold, _ = self.apply(old, now)
                    self.assertEqual((14, now or "red"), (hold["week"], hold["hold_level"]))

    def test_release_and_skip_leave_another_owners_hold(self):
        for owner, standing in self.OTHERS.items():
            with self.subTest(owner=owner):
                fx, _ = fh.apply_fidelity_holds(fixture(standing), {SRC: pulse_hold("red")}, 14)
                self.assertEqual([], fh.release_fidelity_holds(fx, {}))
                self.assertEqual(standing, fx["sources"][SRC]["validationHold"])
                other_build = {**pulse_hold("red"), "measured_site": "2026-12-01T00:00:00+00:00"}
                fx, report = fh.apply_fidelity_holds(fixture(standing), {SRC: other_build}, 14)
                self.assertEqual(({}, standing), (report, fx["sources"][SRC]["validationHold"]))


class TheChainStep(unittest.TestCase):
    """One repo, several runs. Each run is the chain step's own order with its own commands."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.fixture, self.status = self.repo / vc.FIXTURE_REL, self.repo / "output" / "comparison-chain-status.json"
        self.fixture.parent.mkdir(parents=True)
        self.fixture.write_text(json.dumps(fixture()), encoding="utf-8")
        for target, value in ((fh, {"REPO": self.repo}), (vc, {"REPO": self.repo, "STATUS": self.status})):
            for name, v in value.items():
                patch = mock.patch.object(target, name, v)
                patch.start()
                self.addCleanup(patch.stop)

    def run_chain(self, pulse, chain_fails=False, weeks_behind=0, value_check="agree"):
        """(hold on the section, status, log) after one run. pulse: the level it holds SRC at, or False."""
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            held, detail = [], {}
            if chain_fails:
                result = chain.isolate_hold(self.repo, SRC, chain.snapshot_source_state(self.repo, SRC),
                                            {"status": "failed", "stage": "promote", "detail": "refused"},
                                            14 + weeks_behind)
                self.assertEqual("held", result["status"], result)
                held = [SRC]
                detail = {SRC: {"reason": result["held_reason"], "detail": result["detail"],
                                "hold_severity": result["hold_severity"]}}
            else:
                chain.release_post_validate_hold(self.repo, SRC)
            severity = detail[SRC]["hold_severity"] if held else "none"
            self.write(self.status, {"outcome": "published_with_holds" if held else "green", "held": held,
                                     "held_detail": detail, "hold_severity": severity})
            bad = [SRC] if value_check == "disagree" else []
            self.write(self.repo / "report.json", {"verdict": value_check, "disagreeing_sources": bad,
                                                   "hold": {s: [s] for s in bad}})
            vc.cmd_hold(argparse.Namespace(report=str(self.repo / "report.json"), week=14))
            self.write(self.repo / "pulse.json", {"checked_at": "2026-12-13T00:40:00Z",
                                                  "holds": {} if pulse is False else {SRC: pulse_hold(pulse)}})
            fh.cmd_apply(argparse.Namespace(pulse=str(self.repo / "pulse.json"), week=14))
        section = json.loads(self.fixture.read_text(encoding="utf-8"))["sources"][SRC]
        self.assertEqual(fixture()["sources"][SRC]["combos"], section["combos"])
        return section.get("validationHold"), json.loads(self.status.read_text(encoding="utf-8")), log.getvalue()

    @staticmethod
    def write(path, doc):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def test_the_2026_12_13_update(self):
        hold, status, log = self.run_chain("amber", chain_fails=True)
        self.assertEqual((CHAIN, "red"), (hold["reason"], level(hold)))
        self.assertEqual([SRC], status["held"])
        self.assertEqual("failed at stage 'promote'", status["held_detail"][SRC]["reason"])
        self.assertEqual("amber", status["held_detail"][SRC]["hold_severity"])  # the kept section's age, as before
        self.assertEqual({}, status["fidelity_holds"])
        self.assertIn(f"{SRC} keeps its hold ({CHAIN})", log)
        self.assertNotIn("values kept (amber)", log)

    def test_a_red_pulse_is_red_in_the_status_too(self):
        hold, status, _ = self.run_chain("red", chain_fails=True)
        self.assertEqual(CHAIN, hold["reason"])
        self.assertEqual(("red", "red"), (status["hold_severity"], status["held_detail"][SRC]["hold_severity"]))
        self.assertEqual("failed at stage 'promote'", status["held_detail"][SRC]["reason"])

    def test_an_old_kept_section_stays_red_in_the_status(self):
        _, status, _ = self.run_chain("amber", chain_fails=True, weeks_behind=3)
        self.assertEqual(("red", "red"), (status["hold_severity"], status["held_detail"][SRC]["hold_severity"]))

    def test_the_chain_hold_outlives_the_pulses(self):
        for first in ("red", "amber"):
            with self.subTest(first=first):
                self.run_chain(first, chain_fails=True)
                hold, status, _ = self.run_chain(False, chain_fails=True)
                self.assertEqual((CHAIN, [SRC]), (hold["reason"], status["held"]))

    def test_the_pulses_hold_outlives_the_chains(self):
        for now in ("red", "amber"):
            with self.subTest(now=now):
                self.run_chain(now, chain_fails=True)
                hold, status, _ = self.run_chain(now)
                self.assertEqual((PULSE, now), (hold["reason"], hold["hold_level"]))
                self.assertEqual((PULSE, now), (status["held_detail"][SRC]["reason"], status["hold_severity"]))
                self.assertEqual({SRC: PULSE}, status["fidelity_holds"])

    def test_a_chain_failure_replaces_the_pulses_hold_from_the_last_run(self):
        for before in ("red", "amber"):
            with self.subTest(before=before):
                self.assertEqual(PULSE, self.run_chain(before)[0]["reason"])
                self.assertEqual(CHAIN, self.run_chain(before, chain_fails=True)[0]["reason"])

    def test_a_value_check_that_cannot_run_keeps_its_hold(self):
        """Its hold persists between runs ("holds left as they are"), so a pulse hold must never have replaced it."""
        for pulse in ("red", "amber"):
            with self.subTest(pulse=pulse):
                self.assertEqual(VALUE, self.run_chain(pulse, value_check="disagree")[0]["reason"])
                hold, status, _ = self.run_chain(pulse, value_check="incomparable")
                self.assertEqual(VALUE, hold["reason"])
                self.assertEqual((VALUE, "red"), (status["held_detail"][SRC]["reason"], status["hold_severity"]))
                self.assertEqual(VALUE, self.run_chain(False, value_check="incomparable")[0]["reason"])
                self.assertIsNone(self.run_chain(False)[0])


class ADispatchPerChange(unittest.TestCase):
    """JEG-2183: the pulse compares with the pulse before it."""

    @staticmethod
    def asks(*pulses):
        docs = [{"holds": {} if h is None else {SRC: h}} for h in pulses]
        return [fp.holds_changed(now["holds"], before, [SRC]) for before, now in zip(docs, docs[1:])]

    def test_level_and_scope_count(self):
        red, amber, scoped = pulse_hold("red"), pulse_hold("amber"), {**pulse_hold("red"), "scope": fp.SCOPE_STORED_NEWER}
        self.assertEqual([True, True, True, True], self.asks(amber, red, amber, None, red))
        self.assertEqual([True, True], self.asks(red, scoped, red))

    def test_a_hold_that_stays_asks_once(self):
        """The chain run a flip starts ends in a pulse that sees the same hold: no second run."""
        red, amber = pulse_hold("red"), pulse_hold("amber")
        again = {**red, "since": "2026-12-14T00:00:00Z", "summary": "measured again", "identity": "fcwk14b"}
        self.assertEqual([True, False, False, True, False], self.asks(amber, red, again, red, amber, amber))
        self.assertEqual([False], self.asks(pulse_hold(None), red))

    def test_the_pulse_writes_it(self):
        def doc(previous):
            result = {"source": SRC, "status": "red", "stages": {}, "hold": pulse_hold("red")}
            with mock.patch.object(fp, "check_source", return_value=(copy.deepcopy(result), [])):
                return fp.run([SRC], fetch=mock.Mock(log=[]), store=None, ident=None, site_doc=None, site_error=None,
                              report=None, report_where="n/a", universe={}, previous=previous)[0]
        first = doc({"holds": {SRC: pulse_hold("amber")}})
        self.assertTrue(first["holds_changed"])
        self.assertFalse(doc(first)["holds_changed"])


if __name__ == "__main__":
    unittest.main()
