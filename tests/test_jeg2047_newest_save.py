"""JEG-2047, second step: a reader of the newest save reads that save, not the whole week.

FantasyCalc is saved several times a day, about 1,130 rows each. The importer and the hourly
vintage check read all of the week's saves to use one. The check also filtered on
qb_slots=eq.1, for which Postgres walked the source's whole season for every page (21,337
pages), and that ran into the 8 s limit (57014).

  A. the same answer as from the whole week, over generated weeks with every odd save.
  B. the requests: a form the index can follow, and no more of them with 60 saves than with 3.
  C. unfinished saves, ties the database orders its own way, errors and odd replies.

No network and no saved data: rows are generated, the PostgREST stand-in answers them.
"""
import contextlib
import io
import random
import re
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _dir in (ROOT, ROOT / "pipelines"):
    sys.path.insert(0, str(_dir))

import check_source_vintage as vintage  # noqa: E402
import import_supabase_references as importer  # noqa: E402
import nfl_week  # noqa: E402
from lib import trade_value_reads  # noqa: E402
from tests.test_egress_trims_jeg793 import query  # noqa: E402

STV, SEASON = "source_trade_values", nfl_week.SEASON
SCORINGS = ("std", "half", "full")
FILTER = "&source=eq.fantasycalc&variant=eq.as_published"
WEEK = f"{FILTER}&season=eq.{SEASON}&week=eq.7"


def save(rng, bake_id, stamps, players=3, missing=0, superflex=True, week=7, source="fantasycalc"):
    """One save: `players` on each list, superflex first, the last `missing` rows never arrived."""
    grains = [(s, qb) for qb in ((2, 1) if superflex else (1,)) for s in SCORINGS]
    rows = [{"id": str(uuid.UUID(int=rng.getrandbits(128))), "source": source, "variant": "as_published", "season": SEASON,
             "week": week, "scoring": s, "qb_slots": qb, "bake_id": bake_id, "player_key": 1000 + i, "position": "RB",
             "league_teams": 12, "value": 10.0 + i, "native_value": 10.0 + i, "source_content_date": None, "pulled_at": "t"}
            for s, qb in grains for i in range(players)]
    rows = rows[:len(rows) - missing]
    for i, r in enumerate(rows):  # one stamp per request
        r["created_at"] = stamps[i * len(stamps) // len(rows)]
    return rows


def stamp(minute, second=0):
    return f"2026-10-20T{minute // 60:02d}:{minute % 60:02d}:{second:02d}.123456+00:00"


class Table:
    """Answers requests over `rows` and keeps them."""

    def __init__(self, rows, answer=None):
        self.rows, self.asked, self.returned = rows, [], 0
        self.answer = answer or (lambda table, params: query({STV: self.rows}, table, params))

    def __call__(self, table, params):
        self.asked.append(params)
        got = self.answer(table, params)
        self.returned += len(got)
        return got

    def one(self, params):
        return self(STV, params)


def chosen(rows):
    """What the importer makes of `rows`: the save's 1-QB and superflex rows, or its error."""
    one_qb, superflex = importer.split_qb_slots(rows)
    if not one_qb:
        return "no 1-QB rows"
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            picked, bake_id = importer._select_latest_bake(one_qb)
        except SystemExit as stop:
            return str(stop)
    return picked, bake_id, importer.scope_superflex_rows(superflex, week=picked[0]["week"], bake_id=picked[0]["bake_id"])


def imported(table):
    with mock.patch.multiple(importer, fetch_supabase_rows=table, fetch_player_names=lambda keys: {k: f"P{k}" for k in keys}):
        return importer.build_source_trade_values_snapshot("fantasycalc")


def checked(table, source="fantasycalc"):
    with mock.patch.object(vintage, "_get_supabase_page", table):
        return vintage.get_current_vintage(source)


class SameAnswerTest(unittest.TestCase):
    """A. against the read of the whole week that it replaces."""

    def week(self, rng):
        rows = []
        for n in range(rng.randrange(6)):
            players, superflex = rng.randrange(1, 4), rng.random() < .8
            count = f"_n{3 * players}" if rng.random() < .7 else ""
            name = rng.choice([f"fcwk7_v{n}{count}", f"fcwk7_v{n}{count}", f"FC wk7,{n} \"a\"&+(b){count}", None])
            first = rng.choice([0, 0, 5, 9, 9]) + n * rng.choice([0, 1])  # overlapping and equal saves too
            stamps = [stamp(first, s) for s in range(rng.randrange(1, 4))]
            if rng.random() < .05:
                stamps = [None]
            missing = rng.choice([0, 0, 0, 1, 2, 3 * players - 1, 3 * players, 3 * players + 1])
            rows += save(rng, name, stamps, players, missing if missing < 3 * players * (1 + superflex) else 0, superflex)
        rng.shuffle(rows)
        return rows + save(rng, "older_week", [stamp(99)], week=6) + save(rng, "other", [stamp(99)], source="usatoday")

    def test_every_generated_week(self):
        rng, seen = random.Random(2047), {"fewer rows": 0, "stopped": 0, "unfinished newest": 0}
        for case in range(1000):
            rows, page = self.week(rng), rng.choice([2, 5, 1000])
            with mock.patch.object(trade_value_reads, "PAGE", page):
                everything = trade_value_reads.read_rows(Table(rows).one, "?select=*" + WEEK)
                got = trade_value_reads.newest_save_rows(Table(rows).one, "?select=*" + WEEK)
            want = chosen(everything)
            self.assertEqual(chosen(got), want, (case, page))
            seen["fewer rows"] += len(got) < len(everything)
            seen["stopped"] += "Fail closed" in want
            seen["unfinished newest"] += len({r["bake_id"] for r in got}) > 1 and len(got) < len(everything)
        for what, times in seen.items():
            self.assertGreater(times, 30, what)

    def test_the_vintage_check_names_the_newest_saves_date(self):
        rng = random.Random(1)
        rows = []
        for n, day in enumerate(("2026-10-13", "2026-10-15", "2026-10-14")):  # the newest save, not the latest date
            rows += [dict(r, source_content_date=day) for r in save(rng, f"us_v{n}", [stamp(n)], source="usatoday")]
        self.assertEqual(checked(Table(rows), "usatoday"), "2026-10-14")
        self.assertEqual(checked(Table(save(rng, "a", [stamp(1)]))), "Week 7")


class RequestTest(unittest.TestCase):
    """B. what is asked for, and how much of it."""

    READERS = {"importer": imported, "vintage check": checked}

    def saves(self, count, players=19):
        rng = random.Random(count)
        return sum((save(rng, f"fcwk7_{n:02d}_v1_n{3 * players}", [stamp(n, s) for s in range(3)], players)
                    for n in range(count)), [])

    def test_sixty_saves_cost_no_more_requests_or_rows_than_three(self):
        for name, read in self.READERS.items():
            few, many = Table(self.saves(3)), Table(self.saves(60))
            with mock.patch.object(trade_value_reads, "PAGE", 100):  # a save is one page and a bit, as the real ones are
                read(few), read(many)
            with self.subTest(reader=name):
                self.assertEqual((len(few.asked), few.returned), (len(many.asked), many.returned))
                self.assertLessEqual(len(many.asked), 7)  # 4 for the week, 1 for the save, its page or two
                self.assertLess(many.returned, 120)

    def test_no_request_lets_the_plan_leave_the_index(self):
        """An equality on qb_slots or bake_id outside or=() is what walked the whole season."""
        for name, read in self.READERS.items():
            table = Table(self.saves(3) + save(random.Random(9), "fcwk7_dead_v1_n57", [stamp(50)], 19, missing=9))
            with contextlib.redirect_stderr(io.StringIO()):
                read(table)
            lookups = [p for p in table.asked if "&order=created_at.desc,bake_id.desc&limit=1" in p]
            with self.subTest(reader=name):
                self.assertEqual(len(lookups), 2)
                for params in table.asked:
                    self.assertNotRegex(params, r"[?&](qb_slots|bake_id)=(eq|in|is)\.")
                    self.assertIn(f"&season=eq.{SEASON}", params)
                for params in lookups:
                    self.assertTrue(params.startswith("?select=bake_id,created_at&"), params)
                    self.assertIn(trade_value_reads.ONE_QB, params)


class EdgeTest(unittest.TestCase):
    """C. what the whole week used to settle."""

    def setUp(self):
        rng = random.Random(3)
        self.good = save(rng, "a_v1_n9", [stamp(1)])
        self.dead = [save(rng, f"{n}_v1_n9", [stamp(m)], missing=2) for n, m in (("b", 2), ("c", 3))]

    def read(self, rows, answer=None):
        table = Table(rows, answer)
        return trade_value_reads.newest_save_rows(table.one, "?select=*" + WEEK), table

    def test_dead_saves_are_passed_over_and_still_reported(self):
        table, said = Table(self.good + sum(self.dead, [])), io.StringIO()
        with contextlib.redirect_stderr(said):
            _, manifest = imported(table)
        self.assertIn("bake_id=a_v1_n9)", manifest["filter"])
        self.assertEqual(sorted(re.findall(r"unfinished save skipped::(\w+)", said.getvalue())), ["b_v1_n9", "c_v1_n9"])
        with self.assertRaisesRegex(SystemExit, "the week's only save is unfinished"), contextlib.redirect_stderr(io.StringIO()):
            imported(Table(self.dead[0]))

    def test_an_old_id_without_a_count_is_taken_as_it_is(self):
        half = save(random.Random(4), "b_v1", [stamp(2)], missing=5)
        rows, _ = self.read(self.good + half)
        self.assertEqual({r["bake_id"] for r in rows}, {"b_v1"})
        self.assertEqual(len(rows), len(half))

    def test_two_saves_at_the_same_instant_do_not_depend_on_the_databases_order(self):
        """The database sorts text by language rules, Python by code point: "a_" and "B_" differ."""
        rng = random.Random(5)
        rows = save(rng, "B_v1", [stamp(2)]) + save(rng, "a_v1", [stamp(2)])
        want = chosen(sorted(rows, key=lambda r: r["id"]))
        self.assertEqual(want[1], "a_v1")
        for order in ("bake_id.desc", "bake_id"):
            got, _ = self.read(rows, lambda t, p: query({STV: rows}, t, p.replace("bake_id.desc", order)))
            self.assertEqual(chosen(got), want)

    def test_every_failed_request_stops_the_read(self):
        rows = self.good + self.dead[0]
        _, table = self.read(rows)
        self.assertEqual(len(table.asked), 4)
        for failing in range(1, 5):
            asked = []

            def answer(t, p):
                asked.append(p)
                if len(asked) == failing:
                    raise RuntimeError("57014")
                return query({STV: rows}, t, p)
            with self.subTest(failing=failing), self.assertRaisesRegex(RuntimeError, "57014"):
                self.read(rows, answer)

    def test_a_server_that_ignores_the_skip_stops_the_read(self):
        rows = self.good + self.dead[0]
        with self.assertRaisesRegex(SystemExit, "again after it was skipped"):
            self.read(rows, lambda t, p: query({STV: rows}, t, p.split("&bake_id=isdistinct.")[0] + "&order=created_at.desc&limit=1"
                                               if "isdistinct" in p else p))


if __name__ == "__main__":
    unittest.main()
