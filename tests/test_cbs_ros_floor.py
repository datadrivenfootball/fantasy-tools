"""JEG-2104: the CBS rest-of-season puller refuses a short position page.

A page that loads only partly used to be saved as normal. Every missing player would then count 0 in DDF Value
(JEG-2081). These run the puller's real main() on stand-in pages: no network.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_cbsros_sync_workflow import _page, _puller_result, puller

FLOORS = puller.ROW_FLOORS


class CbsShortPageTest(unittest.TestCase):
    def pull(self, counts):
        """main()'s exit code, its stderr and whether it wrote the snapshot, with counts[pos] players per page."""
        with tempfile.TemporaryDirectory() as tmp:
            rc, err = _puller_result(Path(tmp), {pos: _page(pos, n) for pos, n in counts.items()})
            return rc, err, (Path(tmp) / "snapshot.json").exists()

    def test_every_position_has_a_floor(self):
        self.assertEqual(set(FLOORS), set(puller.POSITIONS))
        self.assertGreater(min(FLOORS.values()), 0)

    def test_every_page_at_its_floor_is_written(self):
        rc, err, wrote = self.pull(FLOORS)
        self.assertEqual((rc, wrote), (0, True), err)

    def test_one_short_or_empty_page_writes_nothing(self):
        for pos, floor in FLOORS.items():
            for n in (floor - 1, 0):
                with self.subTest(pos=pos, n=n):
                    rc, err, wrote = self.pull({**FLOORS, pos: n})
                    self.assertEqual((rc, wrote), (1, False))
                    self.assertIn(f"CBS ROS PULL FAILED [SOURCE_TRUNCATED]: {pos}: only {n} players (floor {floor})", err)

    def test_without_the_floors_a_short_page_was_written(self):
        with mock.patch.object(puller, "ROW_FLOORS", dict.fromkeys(FLOORS, 1)):
            rc, _, wrote = self.pull({**FLOORS, "TE": 5})
        self.assertEqual((rc, wrote), (0, True))


if __name__ == "__main__":
    unittest.main()
