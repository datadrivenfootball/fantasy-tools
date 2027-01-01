"""JEG-2258: a trade-chart save counts only when all of its rows are there.

A FantasyCalc save is about 1,130 rows in three requests, so three transactions. Two of the
season's saves lost their connection in between and stayed half-written: on 2026-12-24 a
rebuild took 124 of 189 full-PPR players as the newest save, and FantasyCalc was held and
hidden for about four hours. A read during any save sees the same thing for a few seconds.

The saver now ends the bake_id with the save's row counts, and the readers leave out a save
that holds fewer.

  A. the real saver writes, the real importer reads, at every way the two can overlap.
  B. a save that died: every reader keeps to the save before it.
  C. good saves of any size count, and a save without counts is read as before.
  D. the importer's filters and the readers' errors, which no test covered.

No network and no saved data: rows are generated, the PostgREST stand-in answers them.
"""
import contextlib
import io
import itertools
import sys
import types
import unittest
import uuid
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _dir in (ROOT, ROOT / "pipelines"):
    sys.path.insert(0, str(_dir))

import build_week_history as history  # noqa: E402
import check_source_vintage as vintage  # noqa: E402
import fidelity_pulse as pulse  # noqa: E402
import import_supabase_references as importer  # noqa: E402
import nfl_week  # noqa: E402
import save_fantasycalc_references as saver  # noqa: E402
import verify_import_health as health  # noqa: E402
from lib import final_week, trade_value_reads  # noqa: E402
from tests.test_egress_trims_jeg793 import query  # noqa: E402

STV, SEASON = "source_trade_values", nfl_week.SEASON
GRAINS = [(s, qb) for qb in (1, 2) for s in ("std", "half", "full")]  # the saver's own order


def published(week, size, value):
    """What the saver has after matching names: `size` players on each of the six lists."""
    return [{"source": "fantasycalc", "variant": "as_published", "player_key": 1000 + i, "player_norm": f"player {i}",
             "scoring": scoring, "league_teams": 12, "qb_slots": qb, "season": SEASON, "week": week,
             "position": ("QB", "RB", "WR", "TE")[i % 4], "team": None, "value": value + i if qb == 1 else None,
             "native_value": value + i, "source_content_date": None, "pulled_at": f"2026-12-29T00:{value:02d}:00+00:00"}
            for scoring, qb in GRAINS for i in range(size)]


def requests_of_a_save(base_id, week, size, value):
    """The real saver's requests, each with the rows it commits."""
    posted = []

    def post(table, rows, params, prefer):
        stamp = f"2026-12-29T00:{value:02d}:{len(posted):02d}+00:00"  # now() of its transaction
        posted.append([dict(r, id=str(uuid.uuid5(uuid.NAMESPACE_OID, f"{r['bake_id']}{r['scoring']}{r['qb_slots']}{r['player_key']}")),
                            created_at=stamp) for r in rows])

    def build(week, bake_id, *, reindex):
        return [dict(r, bake_id=bake_id) for r in published(week, size, value)], [], "t"

    client = types.SimpleNamespace(post=post, get_all=lambda table, params: query({table: sum(posted, [])}, table, params))
    with mock.patch("save_espn_cbs_references._sb", lambda: client), \
            mock.patch.object(saver, "build_fantasycalc_rows_final", build):
        saver.save_fantasycalc(dry_run=False, week=week, bake_id=base_id)
    return posted


def imported(answer):
    """The values the importer takes and its lists' sizes, or the error it stopped with."""
    with mock.patch.multiple(importer, fetch_supabase_rows=answer, fetch_player_names=lambda keys: {k: f"P{k}" for k in keys}), \
            contextlib.redirect_stderr(io.StringIO()):
        try:
            snapshot = importer.build_source_trade_values_snapshot("fantasycalc")[0]
        except SystemExit as stop:
            return str(stop)
    rows = snapshot["rows"] + snapshot.get("superflex_rows", [])
    return ({r["native_value"] - r["source_player_id"] + 1000 for r in rows},
            sorted(Counter((r["scoring"], r.get("qb_slots", 1)) for r in rows).items()))


def whole(value, size):
    return {float(value)}, sorted(((s, qb), size) for s in ("half_ppr", "ppr", "standard") for qb in (1, 2))


def one_qb(rows):
    return [r for r in rows if r["qb_slots"] == 1]


class OverlapTest(unittest.TestCase):
    """A. every way the saver's three requests can fall between the importer's own."""

    def replay(self, before, save, page):
        """{what the importer took: number of overlaps}. `before` is stored, `save` arrives meanwhile."""
        answers, taken = {}, Counter()

        def read(arrivals):
            asked = []

            def answer(table, params):
                asked.append(params)
                there = sum(at < len(asked) for at in arrivals)
                if (there, params) not in answers:
                    answers[there, params] = query({STV: before + sum(save[:there], [])}, table, params)
                return answers[there, params]
            return imported(answer), len(asked)

        with mock.patch.object(trade_value_reads, "PAGE", page):
            _, requests = read((99, 99, 99))
            for arrivals in itertools.combinations_with_replacement(range(requests + 4), 3):
                got = read(arrivals)[0]
                taken[got if isinstance(got, str) else (min(got[0]), len(got[0]), tuple(got[1]))] += 1
        return taken

    def test_the_importer_takes_a_whole_save_or_the_one_before(self):
        before = sum(requests_of_a_save("fcwk17_a_v1", 17, 188, 1), [])
        save = requests_of_a_save("fcwk17_b_v1", 17, 190, 2)
        self.assertEqual([len(r) for r in save], [500, 500, 140])
        for page in (300, 1000):
            with self.subTest(page=page):
                taken = self.replay(before, save, page)
                self.assertEqual(set(taken), {(v, 1, tuple(whole(v, n)[1])) for v, n in ((1, 188), (2, 190))})
                self.assertGreater(min(taken.values()), 10)

    def test_a_weeks_first_save_is_taken_whole_or_not_at_all(self):
        before = sum(requests_of_a_save("fcwk16_a_v1", 16, 188, 1), [])
        taken = self.replay(before, requests_of_a_save("fcwk17_b_v1", 17, 190, 2), 300)
        full = {(v, 1, tuple(whole(v, n)[1])) for v, n in ((1, 188), (2, 190))}
        self.assertLess(full, set(taken))
        for stopped in set(taken) - full:
            self.assertRegex(stopped, "Fail closed: the week's only save is unfinished|resolved to zero usable rows")


class DeadSaveTest(unittest.TestCase):
    """B. a save whose connection broke: each reader keeps to the whole save before it."""

    def setUp(self):
        self.before = sum(requests_of_a_save("fcwk17_a_v1", 17, 188, 1), [])
        self.save = requests_of_a_save("fcwk17_b_v1", 17, 188, 2)

    def test_every_reader_skips_it(self):
        for there, newest in ((0, "a"), (1, "a"), (2, "a"), (3, "b")):
            rows = self.before + sum(self.save[:there], [])
            name = f"fcwk17_{newest}_v1_n564"
            with self.subTest(requests_that_arrived=there):
                self.assertEqual(imported(lambda t, p: query({STV: rows}, t, p)), whole(1 if newest == "a" else 2, 188))
                with contextlib.redirect_stderr(io.StringIO()):
                    _, checked = health.latest_vintage_rows(one_qb(rows), date_col="source_content_date")
                self.assertEqual(({r["bake_id"] for r in checked}, len(checked)), ({name}, 564))
                self.assertEqual(pulse.group_bakes(rows)[-1]["bake_id"], name)
                self.assertEqual({b for e in history.published_entries_from_rows(rows) for b in e["bake_ids"]},
                                 {"fcwk17_a_v1_n564", name})

    def test_with_no_other_save_the_week_is_not_read(self):
        half = sum(self.save[:2], [])
        self.assertIn("the week's only save is unfinished", imported(lambda t, p: query({STV: half}, t, p)))
        self.assertEqual(pulse.group_bakes(half), [])
        self.assertEqual(history.published_entries_from_rows(half), [])


class GoodSaveTest(unittest.TestCase):
    """C. nothing about its size or shape keeps a finished save out."""

    def test_any_size_counts_once_it_is_whole(self):
        before = sum(requests_of_a_save("fcwk17_a_v1", 17, 188, 1), [])
        for size in (1, 40, 83, 125, 149, 150, 166, 167, 250):  # 125 and 250 fill their last request
            with self.subTest(size=size):
                rows = before + sum(requests_of_a_save("fcwk17_b_v1", 17, size, 2), [])
                self.assertEqual(imported(lambda t, p: query({STV: rows}, t, p)), whole(2, size))

    def test_uneven_lists_and_a_save_without_superflex_count(self):
        rows = [r for r in published(17, 188, 2) if r["qb_slots"] == 1 and (r["scoring"] != "full" or r["player_key"] < 1090)]
        name = trade_value_reads.sized_bake_id("fcwk17_b_v1", rows)
        self.assertEqual(name, "fcwk17_b_v1_n466")
        self.assertFalse(trade_value_reads.is_unfinished(name, rows))
        self.assertTrue(trade_value_reads.is_unfinished(name, rows[1:]))

    def test_a_save_without_a_count_is_read_as_before(self):
        for name in (None, "fitwk2_2026-09-17_v3", "fcwk16_2026-12-24t0318_v1", "cbswk4_legacy", "usatwk12_2026-11-25t1235_v1"):
            with self.subTest(name=name):
                rows = [{"bake_id": name, "created_at": "2"}]
                self.assertIs(importer._select_latest_bake(rows)[0], rows)
                older = [{"bake_id": "x_v1", "created_at": "1"}]
                self.assertEqual(importer._select_latest_bake(older + rows), (rows, name))


class ImporterReadTest(unittest.TestCase):
    """D. the filters of the importer's own request, and its errors."""

    def test_the_week_cap_and_the_published_variant_reach_every_request(self):
        rows = sum(requests_of_a_save("fcwk16_a_v1", 16, 5, 1) + requests_of_a_save("fcwk17_b_v1", 17, 5, 2), [])
        other = [dict(r, variant="bias_adjusted", bake_id="fit", native_value=99, id=f"x{r['id']}", created_at="9") for r in rows]
        for cap, value in (("", 2), ("&week=lte.16", 1)):
            asked = []

            def answer(table, params):
                asked.append(params)
                return query({STV: rows + other}, table, params)
            with self.subTest(cap=cap), mock.patch.object(final_week, "stopped_chart_cap", lambda source: cap):
                self.assertEqual(imported(answer), whole(value, 5))
                for params in asked:
                    self.assertIn(f"&source=eq.fantasycalc&variant=eq.as_published{cap}&", params)

    def test_a_failed_request_stops_the_import_and_the_vintage_check(self):
        rows = sum(requests_of_a_save("fcwk17_b_v1", 17, 5, 2), [])
        readers = {"import": lambda: importer.build_source_trade_values_snapshot("fantasycalc"),
                   "vintage check": lambda: vintage.get_current_vintage("fantasycalc")}
        for (name, read), failing in itertools.product(readers.items(), range(1, 6)):  # four lookups and the page
            asked = []

            def get(table, params):
                asked.append(params)
                if len(asked) == failing:
                    raise RuntimeError("57014")
                return query({STV: rows}, table, params)
            with self.subTest(reader=name, failing=failing), \
                    mock.patch.dict(sys.modules, sbclient=types.SimpleNamespace(get=get, get_all=get)):
                with self.assertRaisesRegex(RuntimeError, "57014"):
                    read()
                self.assertEqual(len(asked), failing)


if __name__ == "__main__":
    unittest.main()
