"""JEG-2272: a dist whose seven sources all serve the newest week, whatever the day's data holds.

A connector check that needs a trade chart to compare, or a source to move back a week, cannot take it from the day's
data: on 2026-12-27 one of the four charts was current, and the pinned test data has two late charts and a held
projection. Here each source's own last three saved weeks are put on the newest saved week and the two before it (the
label moves, the numbers stay), and every hold, exclusion and recorded window change is taken out. `behind` and `held`
then make a source late or held on purpose. A source with fewer than three saved weeks is an error, never a skip."""
from __future__ import annotations

import atexit
import functools
import json
import shutil
import tempfile
from pathlib import Path

from tests._holds import without_holds

SOURCES = ("espn", "cbsros", "razzball", "fantasycalc", "usatoday", "fantasypros", "cbs")
INDEX = "assets/history/index.json"
DETAIL = "assets/comparison-sources-data.json"


def current_documents(dist: Path, behind: dict[str, int], held: tuple[str, ...]) -> dict[str, str]:
    """{published path: JSON text} of the files that differ from `dist`."""
    index = json.loads((dist / INDEX).read_text(encoding="utf-8"))
    detail = without_holds(json.loads((dist / DETAIL).read_text(encoding="utf-8")))
    index.pop("window_changes", None)
    for field in ("source_validation", "divergence_exclusions"):
        detail.pop(field, None)
    (detail.get("snapshot") or {}).pop("divergence_exclusions", None)
    index["fixture_built_at"] = detail["built_at"]
    newest = max(map(int, index["weeks"]))
    docs = {week: json.loads((dist / rec["file"]).read_text(encoding="utf-8")) for week, rec in index["weeks"].items()}
    for source in SOURCES:
        last = newest - behind.get(source, 0)
        saved = sorted((int(w) for w, doc in docs.items() if source in doc["sources"]), reverse=True)
        kept = [w for w in saved if w <= last][:3]
        assert len(kept) == 3, f"{source} has {len(kept)} saved weeks up to Week {last}; the build needs three"
        moved = {last - n: (docs[str(w)]["sources"][source], index["weeks"][str(w)]["sources"][source])
                 for n, w in enumerate(kept)}
        for week in range(last - 2, newest + 1):
            docs[str(week)]["sources"].pop(source, None)
            index["weeks"][str(week)]["sources"].pop(source, None)
        for week, (entry, record) in moved.items():
            docs[str(week)]["sources"][source] = {**entry, "week": week}
            index["weeks"][str(week)]["sources"][source] = record
        index["served"][source] = {"week": last, "version": "snapshot", "fingerprint": moved[last][0]["fingerprint"],
                                   "label_week": last}
        detail["sources"][source]["week_designated"] = f"Week {last}"
    for source in held:
        detail["sources"][source]["validationHold"] = {"reason": "test hold", "root": source, "hold_level": "red"}
    return {INDEX: json.dumps(index), DETAIL: json.dumps(detail),
            **{index["weeks"][week]["file"]: json.dumps(doc) for week, doc in docs.items()}}


@functools.cache
def _build(dist: Path, behind: tuple, held: tuple) -> Path:
    out = Path(tempfile.mkdtemp(prefix="current-sources-"))
    atexit.register(shutil.rmtree, out, True)
    documents = current_documents(dist, dict(behind), held)
    (out / INDEX).parent.mkdir(parents=True)
    for path, text in documents.items():
        (out / path).write_text(text, encoding="utf-8")
    for here in (Path("."), Path("assets"), Path("assets/history")):   # everything else is a link to `dist`
        for item in (dist / here).iterdir():
            if not (out / here / item.name).exists():
                (out / here / item.name).symlink_to(item)
    return out


def current_dist(dist: Path, behind: dict[str, int] | None = None, held: tuple[str, ...] = ()) -> Path:
    """The built folder, made once per run. behind: {source: weeks before the newest}; held: sources on a red hold."""
    return _build(Path(dist).resolve(), tuple(sorted((behind or {}).items())), tuple(held))
