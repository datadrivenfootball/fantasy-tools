"""JEG-2109: tests that need two comparable weeks, in a week when the live data has none.

When the history index records a window change (build_week_history.window_changes: a projection's average ends at another
NFL week than the week before's), every reader of the prior week shows no change on purpose. A test of what the page does
WITH a prior week then has nothing to look at. It takes the record out of its own copy of the built index and keeps every
check it has. The blank itself is checked on the live data by tests/test_week_history.py and
tests/test_public_engine_parity.py, and on fixtures by tests/test_jeg2109_week17_cap.py."""
from __future__ import annotations

import atexit
import contextlib
import functools
import json
import shutil
import tempfile
from pathlib import Path

INDEX = Path("assets") / "history" / "index.json"


def recorded(dist: Path) -> dict:
    """The window changes in a built history index ({} most weeks)."""
    path = Path(dist) / INDEX
    return (json.loads(path.read_text(encoding="utf-8")).get("window_changes") or {}) if path.exists() else {}


def make_comparable(dist: Path) -> None:
    """Take the record out of a COPY of dist/ (never the built one)."""
    text = comparable_index(dist)
    if text is not None:
        (Path(dist) / INDEX).write_text(text, encoding="utf-8")


def comparable_index(dist: Path) -> str | None:
    """The built index without the record as text, or None when nothing is recorded."""
    if not recorded(dist):
        return None
    index = json.loads((Path(dist) / INDEX).read_text(encoding="utf-8"))
    del index["window_changes"]
    return json.dumps(index)


@functools.cache
def comparable_history(dist: Path) -> Path:
    """dist's history folder, or once per run a copy without the record: for a check that takes that folder."""
    source, text = Path(dist) / INDEX.parent, comparable_index(dist)
    if text is None:
        return source
    out = Path(tempfile.mkdtemp(prefix="comparable-history-"))
    atexit.register(shutil.rmtree, out, True)
    shutil.copytree(source, out, dirs_exist_ok=True)
    (out / INDEX.name).write_text(text, encoding="utf-8")
    return out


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
