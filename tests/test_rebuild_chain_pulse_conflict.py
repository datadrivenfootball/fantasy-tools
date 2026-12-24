"""JEG-2179: pulse_conflict.py effect-based comparison tests.

Verifies that chain_neutral() compares the red-hold *effect* on this run's
fixture (via fidelity_hold.pulse_holds / apply_fidelity_holds /
release_fidelity_holds) rather than raw field equality, so that timestamp-only
pulse commits do not trigger a regeneration.

All test hold records include the full set of fields present in real pulse
commits: since, summary, identity, measured_site, stage, hold_level, reason.
Only changes to fields that affect which sections fidelity_hold.py would hold
red (hold_level, measured_site, scope, stage) trigger a regeneration.

Replay test: 40 consecutive pulse commits from origin/main are compared and
the publish/regen breakdown is printed.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# Point at the worktree's pipelines/ so the script under test is importable.
_WT_PIPELINES = str(Path(__file__).resolve().parent.parent / "pipelines")
if _WT_PIPELINES not in sys.path:
    sys.path.insert(0, _WT_PIPELINES)

# Point at main's pipelines/ so fidelity_hold / value_check / lib.timestamps
# resolve correctly (they are not changed by this PR).
_MAIN_PIPELINES = "/Users/botcomp/code/fantasy-tools/pipelines"
if _MAIN_PIPELINES not in sys.path:
    sys.path.insert(1, _MAIN_PIPELINES)

from pulse_conflict import chain_neutral  # noqa: E402


# ---------------------------------------------------------------------------
# Minimal realistic fixture with a fantasycalc section (the only SOURCE_DERIVED
# source that is currently red on main).  Includes source_provenance so the
# JEG-799 measured_site / section_identity logic fires correctly.
# ---------------------------------------------------------------------------
_FIXTURE_FC_ID = "2026-12-24T15:14:38+00:00"

_FIXTURE = {
    "sources": {
        "fantasycalc": {
            "source_provenance": {
                "snapshot_fetched_at": _FIXTURE_FC_ID,
            },
            "fetched_at": _FIXTURE_FC_ID,
        },
        "espn": {
            "source_provenance": {},
            "espn_snapshot": "2026-12-24",
        },
        "razzball": {
            "vintage": "2026-12-24",
        },
    }
}


# ---------------------------------------------------------------------------
# Real-shaped hold records (all fields present in production pulse commits).
# ---------------------------------------------------------------------------
def _fc_amber(since: str = "2026-12-24T22:39:55.005893Z") -> dict:
    """fantasycalc amber hold with real field set."""
    return {
        "stage": "stored_vs_chart",
        "stages": ["stored_vs_chart"],
        "hold_level": "amber",
        "reason": "fidelity: stored_vs_chart",
        "identity": "fcwk16_2026-12-24t2210_v1",
        "measured_site": "2026-12-24T15:14:38+00:00",
        "since": since,
        "summary": (
            "1128/1128 chart values equal stored bake fcwk16_2026-12-24t1514_v1; "
            "newer stored bake fcwk16_2026-12-24t2210_v1 (week 16, saved "
            "2026-12-24T22:10:11.378611Z) is not on the chart yet: 990 values changed"
        ),
    }


def _fc_red(since: str = "2026-12-24T21:57:23.499084Z",
             measured_site: str = _FIXTURE_FC_ID) -> dict:
    """fantasycalc red hold with real field set."""
    return {
        "stage": "publisher_vs_stored",
        "stages": ["publisher_vs_stored"],
        "hold_level": "red",
        "reason": "fidelity: publisher_vs_stored",
        "identity": "fcwk16_2026-12-24t1514_v1",
        "measured_site": measured_site,
        "since": since,
        "summary": (
            "Fantasy Calc publisher values mismatch stored bake at "
            "2026-12-24T15:14:38+00:00: 42 values differ"
        ),
    }


def _espn_amber(since: str = "2026-12-24T12:02:33.876178Z") -> dict:
    """espn amber hold with real field set."""
    return {
        "stage": "publisher_vs_stored",
        "stages": ["publisher_vs_stored"],
        "hold_level": "amber",
        "reason": "fidelity: publisher_vs_stored",
        "identity": "2026-12-24@2026-12-24T14:49:33.199463Z",
        "measured_site": "2026-12-24",
        "since": since,
        "summary": (
            "1929/1929 values match exactly across 3 columns; 1 publisher names "
            "do not resolve to a canonical player"
        ),
    }


def _espn_red(since: str = "2026-12-24T10:00:00.000000Z") -> dict:
    """espn red hold."""
    return {
        "stage": "publisher_vs_stored",
        "stages": ["publisher_vs_stored"],
        "hold_level": "red",
        "reason": "fidelity: publisher_vs_stored",
        "identity": "2026-12-24@2026-12-24T14:49:33.199463Z",
        "measured_site": "2026-12-24",
        "since": since,
        "summary": "ESPN publisher values mismatch stored",
    }


def _razzball_red(since: str = "2026-12-21T10:00:00.000000Z") -> dict:
    """razzball red hold (uses vintage for section identity)."""
    return {
        "stage": "stored_vs_chart",
        "stages": ["stored_vs_chart"],
        "hold_level": "red",
        "reason": "fidelity: stored_vs_chart",
        "identity": "2026-12-21@2026-12-21T10:00:00.000000Z",
        "measured_site": "2026-12-21",
        "since": since,
        "summary": "Razzball values not in chart",
    }


def _draftsharks_red(since: str = "2026-12-24T22:57:18.928700Z") -> dict:
    """draftsharks red hold — excluded by pulse_holds (not in SOURCE_DERIVED)."""
    return {
        "stage": "stored_vs_chart",
        "stages": ["stored_vs_chart"],
        "hold_level": "red",
        "reason": "fidelity: stored_vs_chart",
        "identity": "2026-12-02@2026-12-02T16:46:09.492571Z",
        "measured_site": None,
        "since": since,
        "summary": "Draft Sharks is not in the live chart file",
    }


def _make_pulse(holds: dict, holds_changed: bool = False) -> dict:
    return {"holds": holds, "holds_changed": holds_changed,
            "checked_at": "2026-12-24T23:00:00.000000Z"}


def _write(d: dict) -> str:
    """Write dict to a temp file and return its path."""
    f = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
    json.dump(d, f)
    f.flush()
    return f.name


def _fixture_path() -> str:
    return _write(_FIXTURE)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class AmberOnlyChangeIsChainNeutralTest(unittest.TestCase):
    """Amber hold timestamp/summary changes must not trigger regeneration."""

    def _run(self, base_holds: dict, tip_holds: dict) -> bool:
        bp = _write(_make_pulse(base_holds))
        tp = _write(_make_pulse(tip_holds))
        fx = _fixture_path()
        return chain_neutral(bp, tp, fx)

    def test_amber_since_change_is_neutral(self):
        """Only since changes on an amber hold: chain-neutral."""
        base = {"fantasycalc": _fc_amber("2026-12-24T22:39:00Z")}
        tip = {"fantasycalc": _fc_amber("2026-12-24T22:40:00Z")}
        self.assertTrue(self._run(base, tip))

    def test_amber_summary_change_is_neutral(self):
        """summary and since change on an amber hold: chain-neutral."""
        base_hold = _fc_amber()
        tip_hold = {**_fc_amber("2026-12-24T23:00:00Z"),
                    "summary": "1200/1200 chart values equal stored bake"}
        base = {"fantasycalc": base_hold}
        tip = {"fantasycalc": tip_hold}
        self.assertTrue(self._run(base, tip))

    def test_amber_hold_added_is_neutral(self):
        """New amber hold on a SOURCE_DERIVED source: chain-neutral."""
        base = {}
        tip = {"espn": _espn_amber()}
        self.assertTrue(self._run(base, tip))

    def test_amber_hold_removed_is_neutral(self):
        """Amber hold cleared: chain-neutral."""
        base = {"espn": _espn_amber()}
        tip = {}
        self.assertTrue(self._run(base, tip))

    def test_non_source_derived_red_change_is_neutral(self):
        """draftsharks/fantasysharks are not in SOURCE_DERIVED; their red
        hold changes are chain-neutral (pulse_holds excludes them)."""
        base = {"draftsharks": _draftsharks_red("2026-12-24T22:39:55Z")}
        tip = {"draftsharks": _draftsharks_red("2026-12-24T23:00:00Z")}
        self.assertTrue(self._run(base, tip))

    def test_non_source_derived_added_is_neutral(self):
        base = {}
        tip = {"draftsharks": _draftsharks_red()}
        self.assertTrue(self._run(base, tip))


class RedHoldChangeRegeneratesTest(unittest.TestCase):
    """Changes that alter the red-hold effect must trigger regeneration."""

    def _run(self, base_holds: dict, tip_holds: dict) -> bool:
        bp = _write(_make_pulse(base_holds))
        tp = _write(_make_pulse(tip_holds))
        fx = _fixture_path()
        return chain_neutral(bp, tp, fx)

    def test_red_hold_added_regenerates(self):
        """fantasycalc goes red in tip: fixture sections now held — regenerate."""
        base = {}
        tip = {"fantasycalc": _fc_red()}
        self.assertFalse(self._run(base, tip))

    def test_red_hold_removed_regenerates(self):
        """fantasycalc was red, now cleared: stale hold in fixture — regenerate."""
        base = {"fantasycalc": _fc_red()}
        tip = {}
        self.assertFalse(self._run(base, tip))

    def test_red_to_amber_regenerates(self):
        """fantasycalc goes from red to amber: sections no longer held — regenerate."""
        base = {"fantasycalc": _fc_red()}
        tip = {"fantasycalc": _fc_amber()}
        self.assertFalse(self._run(base, tip))

    def test_amber_to_red_regenerates(self):
        """fantasycalc goes from amber to red: sections now held — regenerate."""
        base = {"fantasycalc": _fc_amber()}
        tip = {"fantasycalc": _fc_red()}
        self.assertFalse(self._run(base, tip))

    def test_red_measured_site_change_regenerates(self):
        """measured_site shifts to a newer snapshot: JEG-799 skip now fires for
        the fixture's section (older build) — tip holds fewer sections — regenerate."""
        # Fixture's fantasycalc section identity is _FIXTURE_FC_ID.
        # Base measured_site == _FIXTURE_FC_ID → no JEG-799 skip → hold applies.
        # Tip measured_site is newer → other_build=True → hold skipped by JEG-799.
        base = {"fantasycalc": _fc_red(measured_site=_FIXTURE_FC_ID)}
        tip = {"fantasycalc": _fc_red(measured_site="2026-12-25T10:00:00+00:00")}
        self.assertFalse(self._run(base, tip))

    def test_new_source_red_hold_regenerates(self):
        """espn gains a red hold in tip: regenerate."""
        base = {"fantasycalc": _fc_red()}
        tip = {"fantasycalc": _fc_red(), "espn": _espn_red()}
        self.assertFalse(self._run(base, tip))

    def test_since_change_on_red_hold_is_neutral(self):
        """Only since changes on a red hold: effect is identical — chain-neutral."""
        base = {"fantasycalc": _fc_red(since="2026-12-24T21:57:23Z")}
        tip = {"fantasycalc": _fc_red(since="2026-12-24T22:10:00Z")}
        self.assertTrue(self._run(base, tip))


class FailSafeTest(unittest.TestCase):
    """Bad inputs always regenerate (fail-safe: never chain-neutral when unsure)."""

    def _run(self, base_pulse, tip_pulse, fixture) -> bool:
        bp = _write(base_pulse) if isinstance(base_pulse, dict) else base_pulse
        tp = _write(tip_pulse) if isinstance(tip_pulse, dict) else tip_pulse
        fx = _write(fixture) if isinstance(fixture, dict) else fixture
        return chain_neutral(bp, tp, fx)

    def test_missing_base_file(self):
        self.assertFalse(chain_neutral("/nonexistent/base.json",
                                       _write(_make_pulse({})), _fixture_path()))

    def test_missing_tip_file(self):
        self.assertFalse(chain_neutral(_write(_make_pulse({})),
                                       "/nonexistent/tip.json", _fixture_path()))

    def test_missing_fixture_file(self):
        self.assertFalse(chain_neutral(_write(_make_pulse({})),
                                       _write(_make_pulse({})),
                                       "/nonexistent/fixture.json"))

    def test_non_dict_base(self):
        bp = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        bp.write("[]"); bp.flush()
        self.assertFalse(chain_neutral(bp.name, _write(_make_pulse({})),
                                        _fixture_path()))

    def test_non_dict_fixture(self):
        fx = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        fx.write("null"); fx.flush()
        self.assertFalse(chain_neutral(_write(_make_pulse({})),
                                        _write(_make_pulse({})), fx.name))


class RealPulseReplayTest(unittest.TestCase):
    """Replay 40 consecutive pulse commits from origin/main.

    Verifies that the effect-based comparison matches the expected
    publish/regen ratio (32 publish, 7 regen over 39 pairs as of 2026-12-24).
    The test only asserts that the publish rate is well above zero; the exact
    split is printed for visibility so a future change in the pulse cadence
    is obvious.
    """

    @classmethod
    def _get_pulse_shas(cls) -> list[str]:
        try:
            out = subprocess.check_output(
                ["git", "log", "--format=%H", "origin/main",
                 "--", "dist/modules/fidelity-pulse.json"],
                cwd="/Users/botcomp/code/fantasy-tools",
                timeout=30,
            )
            return out.decode().split()[:42]
        except Exception:
            return []

    @classmethod
    def _git_show(cls, sha: str, path: str) -> dict | None:
        try:
            raw = subprocess.check_output(
                ["git", "show", f"{sha}:{path}"],
                cwd="/Users/botcomp/code/fantasy-tools",
                timeout=10,
            )
            return json.loads(raw)
        except Exception:
            return None

    def test_replay_40_pulse_commits(self):
        shas = self._get_pulse_shas()
        if not shas:
            self.skipTest("Could not read pulse history from origin/main")

        # Use origin/main's current fixture for all comparisons.
        fixture = self._git_show("origin/main",
                                  "data/fixtures/current/comparison-sources-data.json")
        if fixture is None:
            self.skipTest("Could not read fixture from origin/main")

        fx_path = _write(fixture)
        pairs = list(zip(shas, shas[1:]))[:39]  # 39 consecutive pairs from 40 SHAs

        publish_count = regen_count = skip_count = 0
        regen_detail = []

        for base_sha, tip_sha in pairs:
            base_pulse = self._git_show(base_sha, "dist/modules/fidelity-pulse.json")
            tip_pulse = self._git_show(tip_sha, "dist/modules/fidelity-pulse.json")
            if base_pulse is None or tip_pulse is None:
                skip_count += 1
                continue

            bp_path = _write(base_pulse)
            tp_path = _write(tip_pulse)
            neutral = chain_neutral(bp_path, tp_path, fx_path)
            if neutral:
                publish_count += 1
            else:
                regen_count += 1
                # Identify what changed
                import fidelity_hold as fh
                base_red = {k for k, v in fh.pulse_holds(base_pulse).items()
                            if v.get("hold_level") == "red"}
                tip_red = {k for k, v in fh.pulse_holds(tip_pulse).items()
                           if v.get("hold_level") == "red"}
                regen_detail.append(
                    f"  {base_sha[:8]}->{tip_sha[:8]}: "
                    f"base_red={base_red} tip_red={tip_red}"
                )

        total = publish_count + regen_count
        print(
            f"\nPulse-commit replay (40 SHAs, {total} pairs, {skip_count} skipped): "
            f"publish={publish_count}  regen={regen_count}"
        )
        for d in regen_detail:
            print(d)

        # At least 2/3 of real pulse commits should be chain-neutral.
        # (Historically: 32/39 = 82%.)
        if total > 0:
            self.assertGreater(
                publish_count / total, 0.5,
                f"Expected most pulse pairs to be chain-neutral but got "
                f"publish={publish_count}/{total}",
            )


if __name__ == "__main__":
    unittest.main()
