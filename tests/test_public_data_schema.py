"""JEG-1905: the public data allowlist (pipelines/public_data_schema.py; spec docs/public-build-spec.md section 4, Q8 A).

Self-contained (no build, no node): a small valid data directory passes, and each seeded bad variant fails:
- any key not on the section 4 lists (grid, players, cell, alloc, bench_share) and any extra row field;
- a source or league-platform name anywhere in the data;
- a 3-dp number outside the exempt columns (ddf and prior ship at full precision);
- a file outside the allowlist, a cell grid.json does not list, a row with no players.json entry;
- a column equal to a source column on 40% or more of rows (fingerprint), or a per-position linear transform of one
  (JEG-1992).
JEG-1907's public_privacy.py wraps check_data_dir.
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKET_BASIS = json.loads((ROOT / "config" / "public_build" / "market_basis.json").read_text(encoding="utf-8"))
sys.path.insert(0, str(ROOT / "pipelines"))
import public_data_schema as ps  # noqa: E402

CELL = "ppr-12-sf0-q1w2f1-b7"
N = 30


def valid_docs() -> dict[str, dict]:
    alloc = {pos: {"direct": 12, "flex": 0.5, "superflex": 0, "bench": 8.3, "lineup": 12.5, "rostered": 20.8}
             for pos in ("QB", "RB", "WR", "TE")}
    rows = [[1000 + i, 70.123456789 - i, "starter" if i < 10 else "bench", 69.98765432 - i, "hml"[i % 3],
             55.4 - i, 60.2 - i, 3.1, i % 2, 1.2] for i in range(N)]
    rows.append([2000, -0.004321, "waiver", None, "m", 0, None, None, 0, 0])
    return {
        "grid": {"v": 1, "build": "tv-20261210-1430-263c06202", "as_of": "2026-12-10T18:58:01+00:00", "week": 14,
                 "prior_week": 13, "held": False, "stamp": None, "cells": [CELL],
                 "mkt_basis": MARKET_BASIS["basis"], "notice": MARKET_BASIS["notice"], "ddf_basis": "projections",
                 "prior_note": None},
        "players": {"v": 1, "build": "tv-20261210-1430-263c06202", "fields": ["key", "name", "pos", "team", "status"],
                    "rows": [[1000 + i, f"Player {i}", "WR", "DET", "Injured reserve" if i == 3 else None] for i in range(N)]
                    + [[2000, "Late Pick", "TE", "", "Free agent"]]},
        CELL: {"v": 1, "cell": CELL, "build": "tv-20261210-1430-263c06202", "as_of": "2026-12-10T18:58:01+00:00",
               "week": 14, "fields": list(ps.ROW_FIELDS), "alloc": alloc,
               "bench_share": {"QB": 8.0, "RB": 7.9, "WR": 6.5, "TE": 3.4, "overall": 6.9}, "rows": rows},
    }


class SchemaTest(unittest.TestCase):
    def check(self, docs: dict, extra_files: dict[str, str] | None = None, columns=None) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            for name, doc in docs.items():
                (data / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")
            for name, text in (extra_files or {}).items():
                (data / name).parent.mkdir(parents=True, exist_ok=True)
                (data / name).write_text(text, encoding="utf-8")
            return ps.check_data_dir(data, columns)

    def mutated(self, fn) -> list[str]:
        docs = copy.deepcopy(valid_docs())
        fn(docs)
        return self.check(docs)

    def test_valid_data_passes(self):
        self.assertEqual([], self.check(valid_docs()))

    def test_section4_lists_are_exact(self):
        # Section 4's grid keys, then the Market Consensus basis and its site notice (Jeremy, 2026-12-11), then
        # DDF Value's basis (JEG-2063, Jeremy 2026-12-22).
        self.assertEqual(ps.GRID_KEYS, ["v", "build", "as_of", "week", "prior_week", "held", "stamp", "cells",
                                        "mkt_basis", "notice", "ddf_basis", "prior_note"])
        self.assertEqual(ps.PLAYERS_KEYS, ["v", "build", "fields", "rows"])
        # Section 4's player fields, then the roster status a card may name (JEG-1814).
        self.assertEqual(ps.PLAYER_FIELDS, ["key", "name", "pos", "team", "status"])
        self.assertEqual(ps.TABLE_KEYS, ["v", "cell", "build", "as_of", "week", "fields", "alloc", "bench_share", "rows"])
        # Section 4's row fields in order, then Q7 A's market noise column.
        self.assertEqual(ps.ROW_FIELDS[:9], ["key", "ddf", "tier", "prior", "agr", "mkt", "vaw", "sd", "low"])
        self.assertEqual(ps.ROW_FIELDS[9:], ["mkt_sd"])

    def test_any_key_off_the_lists_fails(self):
        cases = {
            "grid key": lambda d: d["grid"].update(sources=["x"]),
            "players key": lambda d: d["players"].update(meta={}),
            "cell key": lambda d: d[CELL].update(count=3),
            "alloc position": lambda d: d[CELL]["alloc"].update(K={}),
            "alloc field": lambda d: d[CELL]["alloc"]["QB"].update(starters=12),
            "bench_share key": lambda d: d[CELL]["bench_share"].update(input=7.0),
            "row field": lambda d: d[CELL].update(fields=list(ps.ROW_FIELDS) + ["vawN"]),
            "row length": lambda d: d[CELL]["rows"][0].append(4),
            "key order": lambda d: d.__setitem__("grid", dict(reversed(list(d["grid"].items())))),
            "player field": lambda d: d["players"].update(fields=["key", "name", "pos", "team", "source"]),
            "player status": lambda d: d["players"]["rows"][0].__setitem__(4, "Practice squad (inferred)"),
            "player without status": lambda d: d["players"]["rows"][0].pop(),
            "agreement value": lambda d: d[CELL]["rows"][0].__setitem__(4, "high"),
            "market basis": lambda d: d["grid"].update(mkt_basis="charts"),
            "ddf basis": lambda d: d["grid"].update(ddf_basis="blend"),
        }
        for name, fn in cases.items():
            with self.subTest(name):
                self.assertTrue(self.mutated(fn), name)

    def test_source_names_fail(self):
        for bad in ["CBS", "FantasyPros", "fantasycalc", "USA Today", "Razzball", "ESPN", "Yahoo", "Sleeper", "KTC",
                    "chart_indexed"]:
            with self.subTest(bad):
                found = self.mutated(lambda d: d["players"]["rows"][0].__setitem__(1, f"Player ({bad})"))
                self.assertTrue(any("source text" in f for f in found), found)
        self.assertTrue(self.mutated(lambda d: d["grid"].update(stamp="Charts updated Tuesday; espn Wednesday")))
        for notice in ("Market Consensus now averages ESPN and Razzball.", "The trade charts stopped publishing."):
            with self.subTest(notice):
                self.assertTrue(self.mutated(lambda d: d["grid"].update(notice=notice)), notice)

    def test_the_configured_notice_names_no_source(self):
        self.assertEqual("projections", MARKET_BASIS["basis"])
        self.assertTrue(MARKET_BASIS["notice"])
        self.assertEqual([], ps.text_findings("notice", MARKET_BASIS["notice"]))

    def test_three_dp_outside_the_exempt_columns_fails(self):
        for col in ("mkt", "vaw", "sd", "mkt_sd"):
            with self.subTest(col):
                i = ps.ROW_FIELDS.index(col)
                self.assertTrue(self.mutated(lambda d: d[CELL]["rows"][0].__setitem__(i, 12.345)), col)
        self.assertTrue(self.mutated(lambda d: d[CELL]["bench_share"].update(overall=0.069)))
        self.assertTrue(self.mutated(lambda d: d[CELL]["alloc"]["RB"].update(flex=5.25)))
        # ddf and prior are exempt (Q8 A): the valid data already carries 9 decimals in both.
        self.assertEqual([], self.mutated(lambda d: d[CELL]["rows"][1].__setitem__(1, 1.123456789012)))

    def test_files_outside_the_allowlist_fail(self):
        self.assertTrue(self.check(valid_docs(), {"notes.md": "x"}))
        self.assertTrue(self.check(valid_docs(), {"sub/grid.json": "{}"}))
        docs = valid_docs()
        docs["half_ppr-12-sf0-q1w2f1-b7"] = copy.deepcopy(docs[CELL])   # a cell grid.json does not list
        self.assertTrue(self.check(docs))
        self.assertTrue(self.mutated(lambda d: d["grid"].update(cells=[CELL, "standard-8-sf0-q1w2f1-b5"])))
        self.assertTrue(self.mutated(lambda d: d[CELL]["rows"].append([99, 1.0, None, None, "m", 0, 0, 0, 0, 0])))

    def test_fingerprinted_column_fails(self):
        rows = valid_docs()[CELL]["rows"]
        mkt = ps.ROW_FIELDS.index("mkt")
        source = {"x.combos.full_12.reindexed": {r[0]: r[mkt] for r in rows[:25]}}
        found = self.check(valid_docs(), columns=source)
        self.assertTrue(any("column mkt matches source column" in f for f in found), found)
        # An offset copy is no exact match, but since JEG-1992 it is a linear transform, so it fails on the fit.
        offset = {"x.combos.full_12.reindexed": {r[0]: r[mkt] + 3 for r in rows[:25]}}
        found = self.check(valid_docs(), columns=offset)
        self.assertFalse(any("matches source column" in f for f in found), found)
        self.assertTrue(any("column mkt at WR is a linear transform" in f for f in found), found)
        unrelated = {"x.combos.full_12.reindexed": {r[0]: float((r[0] * 7919) % 23) for r in rows[:25]}}
        self.assertEqual([], self.check(valid_docs(), columns=unrelated))


if __name__ == "__main__":
    unittest.main()
