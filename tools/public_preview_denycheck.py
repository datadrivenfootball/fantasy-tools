"""JEG-1730: source-name check for the public version (app/public-preview/).

Thin wrapper over pipelines/public_privacy.py (JEG-1907): the original DENY text rules plus the JEG-1907
chart rule (public_privacy.check_denylist_only).  Kept here so test_public_preview.py and callers that use
this path continue to work (PR-F removes it).

Usage: python3 tools/public_preview_denycheck.py app/public-preview [-v]
Prints one line per finding, then "TOTAL N".  Exit 0 = clean, 1 = findings (printed), 2 = did not run.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import public_privacy  # noqa: E402

if __name__ == "__main__":
    sys.exit(public_privacy.main(sys.argv[1:], legacy=True))
