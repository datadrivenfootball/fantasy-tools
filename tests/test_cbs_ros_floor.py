"""JEG-2104: CBS ROS puller rejects pages below per-position player floors.

Three scenarios per position:
  - empty page (0 players): must fail closed
  - short page (at floor - 1 players): must fail closed
  - full page (at floor players): must succeed

The tests patch fetch() so no live network call is made.
main() is exercised through its PullError/return-1 path.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "pipelines", ROOT / "pipelines" / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pull_cbs_ros_projections as pull  # noqa: E402


def _make_row(name: str, pos: str, team: str = "KC") -> str:
    """One valid TableBase-bodyTr row for the given position layout."""
    layout = pull.LAYOUTS[pos]
    cell = (
        '<td><span class="CellPlayerName--long">'
        f'<a href="/x">{name}</a>'
        f'<span class="CellPlayerName-position"> {pos} </span>'
        f'<span class="CellPlayerName-team"> {team} </span>'
        "</span></td>"
    )
    stats = {"gp": "14", "fpts": "100.0", "fppg": "7.14", "rec": "10"}
    tds = "".join(f"<td>{stats.get(k, '1')}</td>" for k in layout)
    return f'<tr class="TableBase-bodyTr">{cell}{tds}</tr>'


def _page_with_n_players(pos: str, n: int) -> str:
    rows = "".join(_make_row(f"Player {i}", pos) for i in range(n))
    return rows  # parse_position searches the whole string; no outer table needed


class FloorCheckTests(unittest.TestCase):
    """parse_position respects the ROW_FLOORS constant."""

    def test_empty_page_returns_no_rows(self):
        rows, review = pull.parse_position("QB", "")
        self.assertEqual(0, len(rows))
        self.assertEqual(0, len(review))

    def test_short_page_is_below_floor(self):
        """floor-1 players must be below the floor."""
        for pos, floor in pull.ROW_FLOORS.items():
            with self.subTest(pos=pos):
                html = _page_with_n_players(pos, floor - 1)
                rows, _ = pull.parse_position(pos, html)
                self.assertLess(
                    len(rows), floor,
                    f"{pos}: expected {floor - 1} rows < floor {floor}",
                )

    def test_full_page_is_at_or_above_floor(self):
        """Exactly floor players must not be rejected by parse_position."""
        for pos, floor in pull.ROW_FLOORS.items():
            with self.subTest(pos=pos):
                html = _page_with_n_players(pos, floor)
                rows, _ = pull.parse_position(pos, html)
                self.assertGreaterEqual(len(rows), floor)


class MainFloorGateTests(unittest.TestCase):
    """main() returns 1 on a short page; 0 and writes snapshot on a full one.

    fetch() is patched so no live HTTP is made.
    """

    def _run_main(self, fetch_side_effect, out_dir):
        orig_fetch = pull.fetch
        orig_argv = sys.argv[:]
        try:
            pull.fetch = fetch_side_effect
            sys.argv = ["pull_cbs_ros_projections.py", "--out-dir", str(out_dir)]
            return pull.main()
        finally:
            pull.fetch = orig_fetch
            sys.argv = orig_argv

    def test_short_qb_page_returns_1_before_writing(self):
        """A QB page below the floor must return 1 without writing snapshot.json."""
        floor = pull.ROW_FLOORS["QB"]

        def patched_fetch(url):
            pos = url.split("/stats/")[1].split("/")[0]
            return _page_with_n_players(pos, floor - 1)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cbsros" / "2026-12-23"
            rc = self._run_main(patched_fetch, out)
        self.assertEqual(1, rc, "expected return code 1 for short QB page")

    def test_short_page_does_not_write_snapshot(self):
        """When the floor is breached, snapshot.json must NOT be written."""
        floor = pull.ROW_FLOORS["QB"]

        def patched_fetch(url):
            pos = url.split("/stats/")[1].split("/")[0]
            return _page_with_n_players(pos, floor - 1)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cbsros" / "2026-12-23"
            self._run_main(patched_fetch, out)
            self.assertFalse(
                (out / "snapshot.json").exists(),
                "snapshot.json must not be written after a floor failure",
            )

    def test_empty_page_returns_1(self):
        """An entirely empty CBS page (0 rows) must also return 1."""
        def patched_fetch(url):
            return ""  # no players at all

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cbsros" / "2026-12-23"
            rc = self._run_main(patched_fetch, out)
        self.assertEqual(1, rc)

    def test_full_page_returns_0_and_writes_snapshot(self):
        """Pages at or above each floor must succeed and write snapshot.json."""
        # Use floor count for every position so we pass all floors.
        def patched_fetch(url):
            pos = url.split("/stats/")[1].split("/")[0]
            if pos not in pull.ROW_FLOORS:
                return ""
            return _page_with_n_players(pos, pull.ROW_FLOORS[pos])

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cbsros" / "2026-12-23"
            rc = self._run_main(patched_fetch, out)
            self.assertEqual(0, rc, "expected return code 0 for full pages")
            self.assertTrue(
                (out / "snapshot.json").exists(),
                "snapshot.json must be written on success",
            )

    def test_short_page_without_fix_would_pass(self):
        """Prove the floor catches what the old empty check would have missed.

        The old guard only rejected positions with ZERO rows.
        A page with floor-1 rows (not zero) would have passed before this fix.
        Confirm it is now caught.
        """
        floor = pull.ROW_FLOORS["RB"]
        short = floor - 1  # non-zero, but below floor

        def patched_fetch(url):
            pos = url.split("/stats/")[1].split("/")[0]
            # Return a full page for every position except RB
            n = pull.ROW_FLOORS.get(pos, 0) if pos != "RB" else short
            return _page_with_n_players(pos, n)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cbsros" / "2026-12-23"
            rc = self._run_main(patched_fetch, out)
        # Without the fix, the old empty check would have passed this (short != 0).
        # With the fix, it must return 1.
        self.assertEqual(
            1, rc,
            f"RB page with {short} rows (floor {floor}) must be rejected",
        )


if __name__ == "__main__":
    unittest.main()
