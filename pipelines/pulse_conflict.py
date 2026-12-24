#!/usr/bin/env python3
"""May a finished chain run publish beside a newer fidelity pulse? (JEG-2179)

    python3 pipelines/pulse_conflict.py <main's pulse> <this run's fixture>

Every successful chain run triggers the pulse, which commits
dist/modules/fidelity-pulse.json 3 to 27 minutes later. When another run was
waiting, that commit lands during it, and the publish step used to drop the
whole run for it.

The run may publish when the red fidelity holds its fixture carries are exactly
the ones main's pulse now asks for on that fixture. Red takes a source out of
DDF Value. Amber is only a label, and a changed hold reason dispatches its own
chain run (fidelity-pulse.yml), so amber differences do not count. A section
that the chain or the value check holds red is out either way: the pulse's red
does not replace that hold (JEG-2182), so it counts on neither side.

Comparing with what the fixture carries, not with the older pulse, also covers a
section the run re-checked and cleared (JEG-2152): if main's pulse still lists
it red, for any reason, the run regenerates.

Exit 0: publish. Exit 1: regenerate, also when anything cannot be read.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fidelity_hold as fh  # noqa: E402


def red_sections(fixture: dict) -> set[str]:
    """Sections that carry a red fidelity hold. No level means red, as in fidelity_hold."""
    return {name for name, section in fixture["sources"].items()
            if isinstance(section, dict) and fh.is_fidelity_hold(section.get("validationHold"))
            and section["validationHold"].get("hold_level", "red") != "amber"}


def required_red_sections(fixture: dict, pulse: dict) -> set[str]:
    """Sections the pulse would hold red on this fixture, by fidelity_hold's own
    rules. No judge is passed, so a red that a re-check might clear still counts."""
    if not isinstance(pulse["holds"], dict) or not all(isinstance(h, dict) for h in pulse["holds"].values()):
        raise ValueError("the pulse's holds are not {source: hold}")
    holds = fh.pulse_holds(pulse)
    held, _ = fh.apply_fidelity_holds(fixture, holds, week=None)  # works on a copy
    fh.release_fidelity_holds(held, holds)
    return red_sections(held)


def main(argv: list[str]) -> int:
    try:
        pulse, fixture = (json.loads(Path(p).read_text(encoding="utf-8")) for p in argv)
        carried, required = red_sections(fixture), required_red_sections(fixture, pulse)
    except Exception as e:  # noqa: BLE001 - whatever cannot be compared regenerates
        print(f"fidelity pulse: could not compare the red holds ({type(e).__name__}: {e})")
        return 1
    if carried != required:
        print(f"fidelity pulse: red holds differ; this run has {sorted(carried)}, main's pulse asks for {sorted(required)}")
        return 1
    print(f"fidelity pulse: same red holds {sorted(carried)}; main's newer pulse does not void this run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
