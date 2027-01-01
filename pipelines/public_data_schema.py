"""JEG-1905: the allowlist for the public build's data files (dist-public/data/), spec docs/public-build-spec.md section 4.

Self-contained (standard library only), so JEG-1907's pipelines/public_privacy.py can wrap it. Checks, per file:

1. File allowlist: grid.json, players.json and one <cell>.json per cell grid.json lists. Nothing else.
2. Exact keys in order, exact row fields in order, exact row shapes and types. Any key not on the section 4 lists fails.
3. Precision (Q8 A, Jeremy 2026-12-10): ddf and prior at full precision; every other number at 1 dp or fewer.
4. Source text: no source, publisher or league-platform name and no per-source field name anywhere in the text.
5. Fingerprints (optional, the caller passes the bundle's per-player source columns at 1 dp): no numeric cell column
   equals one source column on 40% or more of the rows both carry (the answers rule, answers_privacy.py).
6. Linear-fit fingerprints (JEG-1992, with the same columns, at full precision when the caller passes raw_columns):
   no derived 1-dp column (mkt, vaw, sd, mkt_sd) is, at one position, a near-exact linear transform of one source
   column (R^2 >= 0.9999 over 10 or more players).

check_data_dir(path) returns a list of findings (empty = pass). docs/public-data.md describes the files.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# Section 4, then mkt_basis and notice (Jeremy, 2026-12-11: Market Consensus from projections, the switch said on the site).
# Then ddf_basis (JEG-2063, Jeremy 2026-12-22: DDF Value on the projections under 2 current trade charts).
GRID_KEYS = ["v", "build", "as_of", "week", "prior_week", "held", "stamp", "cells", "mkt_basis", "notice", "ddf_basis",
             "prior_note"]
MARKET_BASES = frozenset({"projections"})
DDF_BASES = frozenset({"charts", "projections"})
PLAYERS_KEYS = ["v", "build", "fields", "rows"]
# Then status (JEG-1814): the roster status a card may name, or null for an active or unknown one. Never an inferred one.
PLAYER_FIELDS = ["key", "name", "pos", "team", "status"]
PLAYER_STATUSES = frozenset({"Practice squad", "Injured reserve", "Physically unable to perform list", "Reserve list", "Free agent"})
TABLE_KEYS = ["v", "cell", "build", "as_of", "week", "fields", "alloc", "bench_share", "rows"]
# Section 4's row fields, then Q7 A's market noise column (docs/public-data.md, "Market noise").
ROW_FIELDS = ["key", "ddf", "tier", "prior", "agr", "mkt", "vaw", "sd", "low", "mkt_sd"]
ALLOC_POSITIONS = ["QB", "RB", "WR", "TE"]
ALLOC_FIELDS = ["direct", "flex", "superflex", "bench", "lineup", "rostered"]
BENCH_SHARE_KEYS = ["QB", "RB", "WR", "TE", "overall"]
FULL_PRECISION = frozenset({"ddf", "prior"})
NUMERIC_COLUMNS = ("ddf", "prior", "mkt", "vaw", "sd", "mkt_sd")
TIERS = frozenset({"starter", "bench", "waiver"})
AGREEMENT = frozenset({"h", "m", "l"})
POSITIONS = frozenset({"QB", "RB", "WR", "TE"})
CELL_ID = re.compile(r"^(standard|half_ppr|ppr)-\d+-sf\d-q\dw\df\d-b\d+$")
# The public endpoint's op=cell (JEG-2161) also names RB and TE spots when they are not the grid's 2 and 1.
SERVED_CELL_ID = re.compile(r"^(standard|half_ppr|ppr)-\d+-sf\d-q\d(r\dw\dt\d|w\d)f\d-b\d+$")

# Source and publisher names, league platforms (banned in data/*, spec section 7) and per-source field names.
SOURCE_TERMS = [
    r"cbs", r"usa\s*today", r"usatoday", r"fantasy\s*pros", r"fantasypros", r"fantasy\s*calc", r"fantasycalc",
    r"razzball", r"keep\s*trade\s*cut", r"ktc", r"mike\s+clay", r"dave\s+richard", r"espn", r"yahoo", r"sleeper",
    r"chart_values", r"chart_indexed", r"sources?_", r"_sources?\b", r'"vawN"', r'"count"', r'"est"', r'"basis"',
    r"analyst", r"live\s+market", r"trade\s+charts?", r"indexed", r"rescaled", r"published",
]
SOURCE_RE = re.compile("|".join(f"(?:{p})" for p in SOURCE_TERMS), re.I)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _one_dp(v) -> bool:
    return _num(v) and abs(v * 10 - round(v * 10)) < 1e-6


def _opt_one_dp(v) -> bool:
    return v is None or _one_dp(v)


def _keys(name: str, doc, want: list[str]) -> list[str]:
    if not isinstance(doc, dict):
        return [f"{name}: not an object"]
    if list(doc) != want:
        extra = [k for k in doc if k not in want]
        return [f"{name}: keys {list(doc)} != {want}" + (f" (not allowed: {extra})" if extra else "")]
    return []


def text_findings(name: str, text: str) -> list[str]:
    return [f"{name}: source text {m.group(0)!r} at {m.start()}" for m in SOURCE_RE.finditer(text)]


def grid_findings(name: str, doc) -> list[str]:
    out = _keys(name, doc, GRID_KEYS)
    if out:
        return out
    if doc["v"] != 1 or not isinstance(doc["held"], bool):
        out.append(f"{name}: bad v or held")
    for k in ("week", "prior_week"):
        if not (doc[k] is None or isinstance(doc[k], int)):
            out.append(f"{name}: {k} is not a week")
    for k in ("stamp", "notice", "prior_note"):
        if not (doc[k] is None or isinstance(doc[k], str)):
            out.append(f"{name}: {k} is not text")
    if doc["mkt_basis"] not in MARKET_BASES:
        out.append(f"{name}: mkt_basis {doc['mkt_basis']!r} not in {sorted(MARKET_BASES)}")
    if doc["ddf_basis"] not in DDF_BASES:
        out.append(f"{name}: ddf_basis {doc['ddf_basis']!r} not in {sorted(DDF_BASES)}")
    cells = doc["cells"]
    if not (isinstance(cells, list) and cells and all(isinstance(c, str) and CELL_ID.match(c) for c in cells)):
        out.append(f"{name}: cells must be a list of cell ids")
    return out


def players_findings(name: str, doc) -> list[str]:
    out = _keys(name, doc, PLAYERS_KEYS)
    if out:
        return out
    if doc["fields"] != PLAYER_FIELDS:
        return [f"{name}: fields {doc['fields']} != {PLAYER_FIELDS}"]
    for r in doc["rows"]:
        if not (isinstance(r, list) and len(r) == 5 and isinstance(r[0], int) and not isinstance(r[0], bool)
                and isinstance(r[1], str) and r[2] in POSITIONS and isinstance(r[3], str)
                and (r[4] is None or r[4] in PLAYER_STATUSES)):
            return [f"{name}: bad player row {r!r}"]
    return out


def _row_problem(r) -> str | None:
    if not isinstance(r, list) or len(r) != len(ROW_FIELDS):
        return "wrong length"
    row = dict(zip(ROW_FIELDS, r))
    if not isinstance(row["key"], int) or isinstance(row["key"], bool):
        return "key"
    if not _num(row["ddf"]):
        return "ddf"
    if not (row["prior"] is None or _num(row["prior"])):
        return "prior"
    if not (row["tier"] is None or row["tier"] in TIERS):
        return "tier"
    if row["agr"] not in AGREEMENT:
        return "agr"
    if row["low"] not in (0, 1) or isinstance(row["low"], bool):
        return "low"
    for f in ("mkt", "vaw", "sd", "mkt_sd"):
        if not _opt_one_dp(row[f]):
            return f"{f} is not a number at 1 dp"
    return None


def table_findings(name: str, doc, cell: str | None = None, cell_id: re.Pattern = CELL_ID) -> list[str]:
    out = _keys(name, doc, TABLE_KEYS)
    if out:
        return out
    if doc["fields"] != ROW_FIELDS:
        out.append(f"{name}: fields {doc['fields']} != {ROW_FIELDS}")
    if not isinstance(doc["cell"], str) or not cell_id.match(doc["cell"]) or (cell and doc["cell"] != cell):
        out.append(f"{name}: bad cell id {doc['cell']!r}")
    if not (doc["week"] is None or isinstance(doc["week"], int)):
        out.append(f"{name}: week is not a week")
    alloc = doc["alloc"]
    out += _keys(f"{name} alloc", alloc, ALLOC_POSITIONS)
    if not out:
        for pos in ALLOC_POSITIONS:
            bad = _keys(f"{name} alloc.{pos}", alloc[pos], ALLOC_FIELDS)
            if not bad and not all(_opt_one_dp(v) for v in alloc[pos].values()):
                bad = [f"{name} alloc.{pos}: a number is not at 1 dp"]
            out += bad
    share = doc["bench_share"]
    bad = _keys(f"{name} bench_share", share, BENCH_SHARE_KEYS)
    if not bad and not all(_opt_one_dp(v) for v in share.values()):
        bad = [f"{name} bench_share: a number is not at 1 dp"]
    out += bad
    if not isinstance(doc["rows"], list):
        return out + [f"{name}: rows is not a list"]
    for r in doc["rows"]:
        problem = _row_problem(r)
        if problem:
            out.append(f"{name}: bad row ({problem}) {r!r}")
            break
    return out


def fingerprint_findings(name: str, doc, columns: dict[str, dict[int, float]], share: float = 0.4,
                         min_rows: int = 20, index: dict | None = None) -> list[str]:
    """columns = {label: {player_key: value at 1 dp}} from the same build's source bundle. index (optional) =
    column_index(columns), for speed over many tables."""
    index = index if index is not None else column_index(columns)
    key_sets, by_pair = index["keys"], index["pairs"]
    out = []
    rows = doc.get("rows") or []
    for field in NUMERIC_COLUMNS:
        i = ROW_FIELDS.index(field)
        vals = {r[0]: round(float(r[i]), 1) for r in rows if _num(r[i])}
        if len(vals) < min_rows:
            continue
        same: dict[str, int] = {}
        for k, v in vals.items():
            if v == 0:
                continue
            for label in by_pair.get((k, v), ()):
                same[label] = same.get(label, 0) + 1
        mine = vals.keys()
        for label, n in same.items():
            both = len(key_sets[label] & mine)
            if both >= min_rows and n / both >= share:
                out.append(f"{name}: column {field} matches source column {label} on {n}/{both} rows")
    return out


# JEG-1992 option A (Jeremy, 2026-12-22): the exact-match test above misses a column that is a source column times a
# factor plus an offset (Value above waivers is max(0, native - waiver line) x one factor per source), which gives that
# source's list back however it is rounded. So a derived 1-dp column also fails when, at one position, it is a near
# exact linear transform of one source column: R^2 >= LINEAR_FIT_R2 over LINEAR_FIT_MIN_ROWS or more players both
# price (zeros left out, as above: a 0 is the clamp at the waiver line). ddf and prior are not fitted: DDF Value is
# piecewise in a source (starter and bench rates), and its thin-week risk is the accepted one (spec decision 1).
LINEAR_FIT_COLUMNS = ("mkt", "vaw", "sd", "mkt_sd")
LINEAR_FIT_R2 = 0.9999
LINEAR_FIT_MIN_ROWS = 10


def _r2(pairs: list[tuple[float, float]]) -> float | None:
    """Squared correlation of the pairs (the R^2 of the least-squares line), None when either side is constant."""
    n = len(pairs)
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    sxx = sum((x - mx) ** 2 for x, _ in pairs)
    syy = sum((y - my) ** 2 for _, y in pairs)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    return sxy * sxy / (sxx * syy)


def linear_index(columns: dict[str, dict[int, float]], pos_of: dict[int, str],
                 min_rows: int = LINEAR_FIT_MIN_ROWS) -> dict:
    """{pos: [(label, {player_key: value})]} over the nonzero values of players with a known position. A column
    identical at a position to an earlier one (a list repeated per team count) is kept once, under the first label."""
    out: dict[str, list[tuple[str, dict[int, float]]]] = {}
    seen: set[tuple[str, frozenset]] = set()
    for label, col in columns.items():
        by_pos: dict[str, dict[int, float]] = {}
        for k, v in col.items():
            pos = pos_of.get(k)
            if pos is not None and _num(v) and v != 0:
                by_pos.setdefault(pos, {})[k] = float(v)
        for pos, vals in by_pos.items():
            sig = (pos, frozenset(vals.items()))
            if len(vals) >= min_rows and sig not in seen:
                seen.add(sig)
                out.setdefault(pos, []).append((label, vals))
    return out


def linear_fit_findings(name: str, doc, columns: dict[str, dict[int, float]], pos_of: dict[int, str],
                        r2: float = LINEAR_FIT_R2, min_rows: int = LINEAR_FIT_MIN_ROWS,
                        index: dict | None = None) -> list[str]:
    """columns = {label: {player_key: value}} from the same build's source bundle (full precision is best: a column
    rounded to 1 dp hides a transform of a points-per-game list); pos_of = {player_key: position} (players.json).
    index (optional) = linear_index(columns, pos_of), for speed over many tables."""
    index = index if index is not None else linear_index(columns, pos_of, min_rows)
    out = []
    rows = doc.get("rows") or []
    for field in LINEAR_FIT_COLUMNS:
        i = ROW_FIELDS.index(field)
        by_pos: dict[str, dict[int, float]] = {}
        for r in rows:
            pos = pos_of.get(r[0])
            if pos is not None and _num(r[i]) and r[i] != 0:
                by_pos.setdefault(pos, {})[r[0]] = float(r[i])
        for pos, ys in sorted(by_pos.items()):
            if len(ys) < min_rows:
                continue
            for label, col in index.get(pos, ()):
                pairs = [(col[k], y) for k, y in ys.items() if k in col]
                if len(pairs) < min_rows:
                    continue
                fit = _r2(pairs)
                if fit is not None and fit >= r2:
                    out.append(f"{name}: column {field} at {pos} is a linear transform of source column {label} "
                               f"(R^2 {fit:.6f} on {len(pairs)} rows)")
    return out


def column_index(columns: dict[str, dict[int, float]]) -> dict:
    pairs: dict[tuple[int, float], list[str]] = {}
    for label, col in columns.items():
        for k, v in col.items():
            if v != 0:
                pairs.setdefault((k, v), []).append(label)
    return {"keys": {label: frozenset(col) for label, col in columns.items()}, "pairs": pairs}


def check_data_dir(data: Path, columns: dict[str, dict[int, float]] | None = None, fingerprint_every: int = 1,
                   raw_columns: dict[str, dict[int, float]] | None = None) -> list[str]:
    """All findings for a public data directory (dist-public/data). columns = the source columns at 1 dp (exact
    fingerprints); raw_columns = the same at full precision for the linear-fit fingerprint (JEG-1992; columns when
    not given)."""
    data = Path(data)
    findings: list[str] = []
    docs: dict[str, object] = {}
    for path in sorted(p for p in data.rglob("*") if p.is_file()):
        rel = path.relative_to(data).as_posix()
        text = path.read_text(encoding="utf-8")
        findings += text_findings(rel, text)
        if "/" in rel or not rel.endswith(".json"):
            findings.append(f"{rel}: not a public data file")
            continue
        try:
            docs[rel[:-len(".json")]] = json.loads(text)
        except ValueError as exc:
            findings.append(f"{rel}: not JSON ({exc})")
    grid, players = docs.pop("grid", None), docs.pop("players", None)
    if grid is None or players is None:
        return findings + ["grid.json and players.json are both required"]
    findings += grid_findings("grid.json", grid)
    findings += players_findings("players.json", players)
    cells = grid.get("cells") if isinstance(grid, dict) and isinstance(grid.get("cells"), list) else []
    known = {r[0] for r in players.get("rows", [])} if isinstance(players, dict) else set()
    listed = set(cells)
    index = column_index(columns) if columns and fingerprint_every else None
    fit_columns = raw_columns if raw_columns is not None else columns
    pos_of = {r[0]: r[2] for r in players.get("rows", []) if isinstance(r, list) and len(r) == len(PLAYER_FIELDS)} \
        if isinstance(players, dict) else {}
    fit_index = linear_index(fit_columns, pos_of) if fit_columns and fingerprint_every else None
    for n, (base, doc) in enumerate(sorted(docs.items())):
        name = f"{base}.json"
        if base not in listed:
            findings.append(f"{name}: not a cell grid.json lists")
            continue
        found = table_findings(name, doc, base)
        findings += found
        if not found:
            unnamed = [r[0] for r in doc["rows"] if r[0] not in known]
            if unnamed:
                findings.append(f"{name}: rows with no players.json entry {unnamed[:5]}")
            if index is not None and n % fingerprint_every == 0:
                findings += fingerprint_findings(name, doc, columns, index=index)
            if fit_index is not None and n % fingerprint_every == 0:
                findings += linear_fit_findings(name, doc, fit_columns, pos_of, index=fit_index)
    missing = sorted(listed - set(docs))
    if missing:
        findings.append(f"grid.json lists {len(missing)} cells with no file, e.g. {missing[:3]}")
    return findings
