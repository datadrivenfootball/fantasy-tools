"""JEG-2047: the newest-week lookup answers from an index and picks the week it always did.

The three readers of source_trade_values asked for `source=eq.X&order=week.desc&limit=1`.
No index has week right after source, so Postgres read the source's whole range and the
REST read was cancelled at 8 s (57014). Each request must now name source, season and
scoring in the order of source_trade_values_lookup_idx.

  A. the requests: a filter and an order the index can follow, one row each.
  B. the week: equal to the old single request over generated tables.
  C. errors and odd replies stop the read; they never leave an older week.

No network and no saved data: rows are generated, the PostgREST stand-in answers them.
"""
import random
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _dir in (ROOT, ROOT / "pipelines"):
    sys.path.insert(0, str(_dir))

import check_source_vintage as vintage  # noqa: E402
import fidelity_pulse as pulse  # noqa: E402
import import_supabase_references as importer  # noqa: E402
import nfl_week  # noqa: E402
from tests.test_egress_trims_jeg793 import query  # noqa: E402

STV, CBS, SEASON = "source_trade_values", "cbs_trade_values", nfl_week.SEASON
SCORINGS = ("full", "half", "std")
ONE_QB = "&or=(qb_slots.is.null,qb_slots.eq.1)"


def row(week, scoring="half", qb_slots=1, source="fantasycalc", variant="as_published", season=SEASON):
    return {"source": source, "variant": variant, "season": season, "scoring": scoring,
            "week": week, "qb_slots": qb_slots, "bake_id": "b"}


def filters(source, cap=""):
    return f"&source=eq.{source}&variant=eq.as_published{cap}"


class Reads:
    """The three readers' lookups over one table of rows; `calls` keeps every request."""

    def __init__(self, rows, answer=None):
        self.tables, self.calls = {STV: rows, CBS: rows}, []
        self.answer = answer or (lambda table, params: query(self.tables, table, params))

    def __call__(self, table, params="", schema=None):
        self.calls.append(params)
        return self.answer(table, params)

    def importer(self, source, cap=""):
        with mock.patch.object(importer, "fetch_supabase_rows", self):
            return importer.latest_week_param(self.table(source), "?select=*" + filters(source, cap))

    def vintage(self, source, cap=""):
        params = f"?select={vintage.VINTAGE_COLUMNS}{filters(source, cap)}&qb_slots=eq.1"
        with mock.patch.object(vintage, "_get_supabase_page", self):
            return vintage._latest_week_param(self.table(source), params)

    def pulse(self, source, cap=""):
        store = pulse.SupabaseStore.__new__(pulse.SupabaseStore)
        store.sb = mock.Mock(get=self)
        week = store.latest_week(source)
        return "" if week is None else f"&week=eq.{week}"

    @staticmethod
    def table(source):
        return CBS if source == "cbs" else STV


def old_week(rows, source, slots=ONE_QB, cap="", season=""):
    """The request all three readers sent before JEG-2047, on the same rows."""
    top = query({STV: rows}, STV, f"?select=week{filters(source, cap)}{season}{slots}"
                                  "&week=not.is.null&order=week.desc&limit=1")
    return f"&week=eq.{top[0]['week']}" if top else ""


READERS = {"importer": ONE_QB, "vintage": "&qb_slots=eq.1", "pulse": ONE_QB}


class RequestTest(unittest.TestCase):
    def check_requests(self, calls, source):
        """source and season by equality, scoring next in the order: what the index can follow."""
        for params in calls:
            self.assertIn(f"&source=eq.{source}&", params)
            self.assertIn(f"&season=eq.{SEASON}", params)
            self.assertTrue(params.endswith("&order=scoring.desc,week.desc&limit=1"), params)
            self.assertRegex(params, r"^\?select=week,scoring[,&]")
        # After the first, each request also starts below the scoring just answered.
        bounds = [re.search(r"&scoring=lt\.(\w+)", p) for p in calls]
        self.assertEqual([b and b.group(1) for b in bounds], [None, "std", "half", "full"])

    def test_each_request_names_source_season_and_scoring(self):
        rows = [row(week, scoring) for week in (2, 3, 4) for scoring in SCORINGS]
        for reader in READERS:
            with self.subTest(reader=reader):
                reads = Reads(rows)
                self.assertEqual(getattr(reads, reader)("fantasycalc"), "&week=eq.4")
                self.check_requests(reads.calls, "fantasycalc")

    def test_the_check_catches_the_old_request(self):
        with self.assertRaises(AssertionError):
            self.check_requests([f"?select=week{filters('fantasycalc')}{ONE_QB}"
                                 "&week=not.is.null&order=week.desc&limit=1"], "fantasycalc")

    def test_the_charts_cap_and_variant_stay_in_every_request(self):
        reads = Reads([row(week, scoring) for week in (12, 18) for scoring in SCORINGS])
        self.assertEqual(reads.importer("fantasycalc", "&week=lte.13"), "&week=eq.12")
        for params in reads.calls:
            self.assertIn("&variant=eq.as_published&week=lte.13&", params)
            self.assertIn(ONE_QB, params)

    def test_cbs_keeps_its_one_request(self):
        # cbs_trade_values has no such index and is small; its scorings are named differently too.
        rows = [row(week, scoring, source="cbs") for week in (3, 4) for scoring in ("ppr", "standard")]
        for reader in READERS:
            with self.subTest(reader=reader):
                reads = Reads(rows)
                self.assertEqual(getattr(reads, reader)("cbs"), "&week=eq.4")
                self.assertEqual(len(reads.calls), 1)
                self.assertTrue(reads.calls[0].endswith("&order=week.desc&limit=1"))


class SameWeekTest(unittest.TestCase):
    def generated(self, rng):
        scorings = rng.choice([SCORINGS, SCORINGS, ("half",), (*SCORINGS, "te_premium"), (*SCORINGS, None),
                               ("a,b", "x&y=z", "Full", "full", None)])
        return [row(rng.choice([None, *range(1, rng.choice((3, 19)))]), rng.choice(scorings), rng.choice([None, 1, 1, 2]),
                    rng.choice(["fantasycalc", "usatoday"]), rng.choice(["as_published", "as_published", "bias_adjusted"]))
                for _ in range(rng.randrange(14))]

    def test_same_week_as_the_old_request(self):
        rng, weeks = random.Random(2047), 0
        for case in range(1500):
            rows = self.generated(rng)
            cap = rng.choice(["", "", "&week=lte.2", "&week=lte.13"])
            for reader, slots in READERS.items():
                used = "" if reader == "pulse" else cap  # the pulse has no cap
                want = old_week(rows, "fantasycalc", slots, used)
                weeks += bool(want)
                self.assertEqual(getattr(Reads(rows), reader)("fantasycalc", used), want, (case, reader, used, rows))
        self.assertGreater(weeks, 2000)  # most tables do hold a week

    def test_the_newest_week_in_any_one_scoring_wins(self):
        for newest in (*SCORINGS, "aaa", "te_premium", "zzz", "x&y=z", None):
            rows = [row(8, s) for s in SCORINGS] + [row(9, newest)]
            for reader in READERS:
                with self.subTest(newest=newest, reader=reader):
                    self.assertEqual(getattr(Reads(rows), reader)("fantasycalc"), "&week=eq.9")

    def test_superflex_never_picks_the_week_and_null_slots_count_as_one(self):
        rows = [row(5), row(6, qb_slots=None), row(7, qb_slots=2), row(8, variant="bias_adjusted")]
        self.assertEqual(Reads(rows).importer("fantasycalc"), "&week=eq.6")
        self.assertEqual(Reads(rows).pulse("fantasycalc"), "&week=eq.6")
        self.assertEqual(Reads(rows).vintage("fantasycalc"), "&week=eq.5")  # it asks for qb_slots = 1, as before

    def test_no_week_gives_no_filter(self):
        for rows in ([], [row(None)], [row(4, qb_slots=2)], [row(4, source="usatoday")]):
            for reader in READERS:
                with self.subTest(reader=reader, rows=rows):
                    self.assertEqual(getattr(Reads(rows), reader)("fantasycalc"), "")

    def test_seasons(self):
        last = [row(17, season=SEASON - 1)]
        for reader in ("importer", "vintage"):
            # Before a season's first save the last season's rows still answer, as before.
            self.assertEqual(getattr(Reads(last), reader)("fantasycalc"), "&week=eq.17")
            # On purpose not the old answer (17): last season's week is not this season's newest.
            self.assertEqual(getattr(Reads(last + [row(2)]), reader)("fantasycalc"), "&week=eq.2")
        self.assertEqual(Reads(last).pulse("fantasycalc"), "")  # it always asked for this season only


class FailClosedTest(unittest.TestCase):
    ROWS = [row(9, "full"), row(8, "half"), row(8, "std")]  # the newest week is in the last scoring read

    def test_an_error_on_any_request_is_raised(self):
        for reader in READERS:
            for failing in range(1, 5):
                with self.subTest(reader=reader, failing=failing):
                    def answer(table, params):
                        if len(reads.calls) == failing:
                            raise RuntimeError("57014")
                        return query({STV: self.ROWS}, table, params)
                    reads = Reads(self.ROWS, answer)
                    with self.assertRaisesRegex(RuntimeError, "57014"):
                        getattr(reads, reader)("fantasycalc")
                    self.assertEqual(len(reads.calls), failing)

    def test_a_reply_that_names_no_new_scoring_stops_the_read(self):
        for reply in ({"week": 8, "scoring": "std"}, {"week": 8, "scoring": None}, {"week": 8}):
            for reader in READERS:
                with self.subTest(reader=reader, reply=reply), self.assertRaisesRegex(SystemExit, "Fail closed"):
                    getattr(Reads([], lambda table, params: [dict(reply)]), reader)("fantasycalc")


if __name__ == "__main__":
    unittest.main()
