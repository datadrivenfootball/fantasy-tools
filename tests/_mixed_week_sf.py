"""A Tuesday mixed week with saved superflex / 2-QB lists (JEG-1781).

During a week transition a chart can be AHEAD of the page's week view: on a
Tuesday FantasyCalc already serves Week N+1 while most sources, and so the
default view, are still on Week N. The engine then prices FantasyCalc on its
saved copy of Week N (JEG-1177). History weeks now also save the publisher's
superflex / 2-QB list beside the 1-QB list (`natives_sf`, PR #2522), and at a
superflex or 2-QB setting that saved list overlays the saved 1-QB list, as
`native_superflex` does in the current week (VP-0 "Superflex").

`ahead_documents` builds that state from the built dist/: the `ahead` chart
keeps the week it serves (N+1), every other source is moved to Week N (label
moves, values stay, as tests/_served_weeks.py pins weeks), every hold is
cleared, and the ahead chart's saved Week N entry (and Week N-1 entry, for the
prior-week check) gains `natives_sf`. Returns the published documents to
serve in place of dist's, keyed by their dist-relative path."""
from __future__ import annotations

import json
from pathlib import Path

INDEX = "assets/history/index.json"
DETAIL = "assets/comparison-sources-data.json"
SCORINGS = ("standard", "half_ppr", "ppr")
COMBO_PREFIX = {"standard": "standard", "half_ppr": "half", "ppr": "full"}


class PremiseUnavailable(Exception):
    """The built data cannot form the mixed week (no saved Week N entry)."""


def week_doc_path(week: int) -> str:
    return f"assets/history/week-{week}.json"


def detail_superflex(detail: dict, source: str, scoring: str) -> dict[str, float]:
    """{player_key: value} from the served section's `native_superflex` at the
    12-team 1-QB combo for `scoring` (slug-keyed in the section)."""
    keys = detail.get("player_keys") or {}
    combos = (detail["sources"].get(source) or {}).get("combos") or {}
    for name in (f"{COMBO_PREFIX[scoring]}_12_qb1", f"{COMBO_PREFIX[scoring]}_12"):
        sf = (combos.get(name) or {}).get("native_superflex")
        if sf:
            return {str(keys[slug]): float(v) for slug, v in sf.items() if slug in keys}
    return {}


def ahead_documents(dist: Path, ahead: str = "fantasycalc", natives_sf: dict | None = None) -> dict:
    """{"week": N, "docs": {dist path: JSON text}, "natives_sf": {scoring: {key: value}}}.

    natives_sf: the superflex lists to save in Week N, by scoring (default:
    the served section's own `native_superflex`, a stand-in of the right shape
    and size; the value-move readout passes the real Week N rows)."""
    index = json.loads((dist / INDEX).read_text(encoding="utf-8"))
    detail = json.loads((dist / DETAIL).read_text(encoding="utf-8"))
    served = index["served"].get(ahead) or {}
    if not isinstance(served.get("week"), int):
        raise PremiseUnavailable(f"{ahead} serves no saved week")
    week = served["week"] - 1
    docs = {}
    for w in (week, week - 1):
        path = dist / week_doc_path(w)
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        entry = ((doc or {}).get("sources") or {}).get(ahead)
        if not entry or entry.get("kind") != "published_chart":
            raise PremiseUnavailable(f"no saved Week {w} {ahead} chart")
        docs[w] = doc
    if natives_sf is None:
        natives_sf = {s: detail_superflex(detail, ahead, s) for s in SCORINGS}
        natives_sf = {s: v for s, v in natives_sf.items() if v}
    if not natives_sf:
        raise PremiseUnavailable(f"{ahead} publishes no superflex list")
    for w in (week, week - 1):
        docs[w]["sources"][ahead]["natives_sf"] = natives_sf
    for key, rec in index["served"].items():
        if key != ahead and isinstance(rec, dict) and isinstance(rec.get("week"), int):
            index["served"][key] = {**rec, "week": week, "label_week": week}
            if isinstance(detail["sources"].get(key), dict):
                detail["sources"][key]["week_designated"] = f"Week {week}"
    for section in detail["sources"].values():
        if isinstance(section, dict):
            for field in ("validationHold", "promotionHold"):
                section.pop(field, None)
    out = {INDEX: json.dumps(index), DETAIL: json.dumps(detail, separators=(",", ":"))}
    for w, doc in docs.items():
        out[week_doc_path(w)] = json.dumps(doc)
    return {"week": week, "docs": out, "natives_sf": natives_sf}


def write_history(dist: Path, docs: dict, target: Path) -> tuple[Path, Path]:
    """A copy of dist's history and fixture with `docs` applied, for the
    Python reference: (history dir, fixture path)."""
    import shutil
    hist = target / "history"
    shutil.copytree(dist / "assets" / "history", hist)
    for path, text in docs.items():
        if path.startswith("assets/history/"):
            (hist / Path(path).name).write_text(text, encoding="utf-8")
    fixture = target / "fixture.json"
    fixture.write_text(docs[DETAIL], encoding="utf-8")
    return hist, fixture
