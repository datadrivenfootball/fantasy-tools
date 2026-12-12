"""JEG-1730: source-name check for the public version (app/public-preview/).

Thin wrapper over pipelines/public_privacy.py (JEG-1907).  The original logic now lives there.
Kept here so test_public_preview.py and callers that use this path continue to work (PR-F removes it).

Usage: python3 tools/public_preview_denycheck.py app/public-preview [-v]
Prints one line per finding, then "TOTAL N".  Exits 0 when N == 0.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import public_privacy  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: python3 {sys.argv[0]} <dir> [-v]", file=sys.stderr)
        sys.exit(2)
    # Use the legacy (original) denycheck rules for app/public-preview/ compatibility until PR-F.
    findings = public_privacy.check_denylist_only(Path(sys.argv[1]))
    for f in findings:
        print(f)
    print(f"TOTAL {len(findings)}")
    sys.exit(0 if not findings else 1)
