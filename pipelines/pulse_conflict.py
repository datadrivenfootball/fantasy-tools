#!/usr/bin/env python3
"""Exit 0 when a fidelity-pulse.json commit is chain-neutral, 1 otherwise.

JEG-2179: A pulse commit that only updates freshness timestamps (``since``,
``summary``) without changing which sections carry a **red** hold must not
force a chain regeneration.  Amber-only differences are also chain-neutral:
they label sources but do not strip them from DDF Value.

The comparison uses fidelity_hold.py's own logic -- pulse_holds,
release_fidelity_holds, apply_fidelity_holds -- on a copy of this run's
committed comparison fixture.  The comparison is symmetric:

  base_red = {root: frozenset(sections)} for red-held sources under base pulse
  tip_red  = {root: frozenset(sections)} for red-held sources under tip  pulse

  base_red == tip_red  →  chain-neutral (exit 0)
  otherwise            →  regenerate    (exit 1)

``sections`` comes from apply_fidelity_holds's report, which respects the
JEG-799 measured_site / section_identity logic.  A source whose measured_site
changed in a way that would hold/skip different fixture sections therefore
causes regeneration.

Usage:
    python3 pipelines/pulse_conflict.py <base-json> <tip-json> <fixture-json>

All three paths are ordinary files (use ``git show ref:path > tmpfile``).
Exits 0 (chain-neutral) or 1 (different or unreadable / regenerate).
Exits 2 on bad arguments.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

# fidelity_hold lives in the same pipelines/ directory; add it to sys.path
# so its own value_check / lib.timestamps imports resolve correctly.
_PIPELINES = str(Path(__file__).resolve().parent)
if _PIPELINES not in sys.path:
    sys.path.insert(0, _PIPELINES)


def _red_root_sections(fixture_dict: dict, pulse_dict: dict) -> dict | None:
    """Return {root: frozenset(sections)} for every red-held source under this pulse.

    Applies the pulse to a deep copy of the fixture using fidelity_hold's own
    code (pulse_holds, release_fidelity_holds, apply_fidelity_holds) so the
    JEG-799 measured_site / section_identity logic is respected exactly.

    week=None is passed to apply_fidelity_holds because the week field is only
    stamped onto the hold, not used to decide which sections are held.

    Returns None on any import or runtime error (fail-safe: regenerate).
    """
    try:
        import fidelity_hold as fh  # noqa: PLC0415
    except ImportError:
        return None

    try:
        holds = fh.pulse_holds(pulse_dict)
        fc = copy.deepcopy(fixture_dict)
        # Remove stale holds that the base run applied but this pulse no longer
        # lists (mirrors what the next chain run would do with release_fidelity_holds).
        fh.release_fidelity_holds(fc, holds)
        _, report = fh.apply_fidelity_holds(fc, holds, week=None)
        return {
            root: frozenset(r.get("sections") or ())
            for root, r in report.items()
            if r.get("hold_level") == "red"
        }
    except Exception:
        return None


def chain_neutral(base_path: str, tip_path: str, fixture_path: str) -> bool:
    """True when switching from base to tip pulse would not change which fixture
    sections carry a red hold.

    Fail-safe: returns False on any read error, wrong type, or fidelity_hold
    import failure so the chain always regenerates when unsure.
    """
    try:
        base_pulse = json.loads(Path(base_path).read_bytes())
        tip_pulse = json.loads(Path(tip_path).read_bytes())
        fixture = json.loads(Path(fixture_path).read_bytes())
    except Exception:
        return False

    if not all(isinstance(x, dict) for x in (base_pulse, tip_pulse, fixture)):
        return False

    base_red = _red_root_sections(fixture, base_pulse)
    tip_red = _red_root_sections(fixture, tip_pulse)

    if base_red is None or tip_red is None:
        return False  # import or runtime error: regenerate

    return base_red == tip_red


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        print(
            f"usage: {sys.argv[0]} <base-pulse-path> <tip-pulse-path> <fixture-path>",
            file=sys.stderr,
        )
        return 2
    equal = chain_neutral(args[0], args[1], args[2])
    if not equal:
        print("pulse red-hold effect changed: regenerating")
    return 0 if equal else 1


if __name__ == "__main__":
    sys.exit(main())
