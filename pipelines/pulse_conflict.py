#!/usr/bin/env python3
"""Exit 0 when a fidelity-pulse.json commit is chain-neutral, 1 otherwise.

The rebuild chain (fidelity_hold.py) reads exactly the ``holds`` field from
dist/modules/fidelity-pulse.json.  A pulse commit that changes other fields
(freshness timestamps, staleness counts, sources detail) but leaves ``holds``
intact does not affect the chain's output and must not force a regeneration.

JEG-2179: compare the ``holds`` field at two git refs (base and tip) so the
publish step can keep main's newer pulse file and publish this run's output
on top when the holds are equal.

Usage:
    python3 pipelines/pulse_conflict.py <base-json-path> <tip-json-path>

Both paths are ordinary files (use ``git show ref:path > tmpfile``).
Exits 0 (equal / chain-neutral) or 1 (different or unreadable / regenerate).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def holds_equal(base_path: str, tip_path: str) -> bool:
    """True when the holds field is identical in both pulse files.

    Fail-safe: returns False on any read error, missing file, wrong type, or
    unexpected shape.  The chain must regenerate when unsure.
    """
    try:
        base = json.loads(Path(base_path).read_bytes())
        tip = json.loads(Path(tip_path).read_bytes())
    except Exception:
        return False  # unreadable: regenerate
    if not isinstance(base, dict) or not isinstance(tip, dict):
        return False
    # ``holds`` is {source_root: hold_dict}.  Compare the entire dict: any
    # field change (stage, hold_level, reason, scope) affects fidelity_hold.py.
    # An absent ``holds`` key is treated as an empty dict.
    return (base.get("holds") or {}) == (tip.get("holds") or {})


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(f"usage: {sys.argv[0]} <base-path> <tip-path>", file=sys.stderr)
        return 2
    equal = holds_equal(args[0], args[1])
    if not equal:
        print("pulse holds changed: regenerating")
    return 0 if equal else 1


if __name__ == "__main__":
    sys.exit(main())
