"""JEG-2109: tests that need two comparable weeks, in a week when the live data has none.

When the history index records a window change (build_week_history.window_changes: a projection's average ends at another
NFL week than the week before's), every reader of the prior week shows no change on purpose. A test of what the page does
WITH a prior week then has nothing to look at. It takes the record out of its own copy of the built index and keeps every
check it has. The blank itself is checked on the live data by tests/test_week_history.py and
tests/test_public_engine_parity.py, and on fixtures by tests/test_jeg2109_week17_cap.py."""
from __future__ import annotations

import contextlib
import json
import tempfile
from pathlib import Path

INDEX = Path("assets") / "history" / "index.json"


def recorded(dist: Path) -> dict:
    """The window changes in a built history index ({} most weeks)."""
    path = Path(dist) / INDEX
    return (json.loads(path.read_text(encoding="utf-8")).get("window_changes") or {}) if path.exists() else {}


def make_comparable(dist: Path) -> None:
    """Take the record out of a COPY of dist/ (never the built one)."""
    if recorded(dist):
        path = Path(dist) / INDEX
        index = json.loads(path.read_text(encoding="utf-8"))
        del index["window_changes"]
        path.write_text(json.dumps(index), encoding="utf-8")


@contextlib.contextmanager
def comparable_dist(dist: Path):
    """`dist` as links, with its own index without the record: for a check that takes a dist folder."""
    dist = Path(dist).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "dist"
        parts = INDEX.parts                       # assets, history, index.json: real here, every other entry is a link
        for depth, own in enumerate(parts):
            here = Path(*parts[:depth])
            (out / here).mkdir()
            for item in (dist / here).iterdir():
                if item.name != own:
                    (out / here / item.name).symlink_to(item)
        (out / INDEX).write_text((dist / INDEX).read_text(encoding="utf-8"), encoding="utf-8")
        make_comparable(out)
        yield out
