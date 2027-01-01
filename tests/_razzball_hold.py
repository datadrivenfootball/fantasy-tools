"""The Razzball missed-games hold (JEG-555) is off since JEG-2190 (Jeremy, 2026-12-30): the bake's RZ_OUTLIER_RATIO is 0.
It can be turned back on, so its tests keep running with the ratio it had."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipelines"))

import bake_players  # noqa: E402

RATIO = 0.60


def hold_on():
    return mock.patch.object(bake_players, "RZ_OUTLIER_RATIO", RATIO)
