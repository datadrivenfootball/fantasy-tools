"""JEG-2047: reads of source_trade_values follow an index and return what they always did.

The readers looked up the newest week with `source=eq.X&order=week.desc&limit=1` and then
read that week with `order=id`. No index has week right after source, and the ids are
random, so both read thousands of other rows and the REST read was cancelled at 8 s
(57014). Each request must now follow source_trade_values_lookup_idx: scoring first.

  A. the lookup's requests: a filter and an order the index can follow, one row each.
  B. the week: equal to the old single request over generated tables.
  C. errors and odd replies stop the read; they never leave an older week or fewer rows.
  D. the rows: same rows in the same order as `order=id`, at every page border.

No network and no saved data: rows are generated, the PostgREST stand-in answers them.
"""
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
import fidelity_pulse as pulse  # noqa: E402
import gh_sbclient  # noqa: E402
import import_supabase_references as importer  # noqa: E402
import nfl_week  # noqa: E402
import verify_import_health as health  # noqa: E402
from lib import trade_value_reads  # noqa: E402
from tests.test_egress_trims_jeg793 import query  # noqa: E402

STV, CBS, SEASON = "source_trade_values", "cbs_trade_values", nfl_week.SEASON
THIS = f"&season=eq.{SEASON}"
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
        return "" if week is None else f"{THIS}&week=eq.{week}"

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
            self.assertRegex(params, r"^\?select=[a-z_,]*\bscoring\b")
        # After the first, each request also starts below the scoring just answered.
        bounds = [re.search(r"&scoring=lt\.(\w+)", p) for p in calls]
        self.assertEqual([b and b.group(1) for b in bounds], [None, "std", "half", "full"])

    def test_each_request_names_source_season_and_scoring(self):
        rows = [row(week, scoring) for week in (2, 3, 4) for scoring in SCORINGS]
        for reader in READERS:
            with self.subTest(reader=reader):
                reads = Reads(rows)
                self.assertEqual(getattr(reads, reader)("fantasycalc"), THIS + "&week=eq.4")
                self.check_requests(reads.calls, "fantasycalc")

    def test_the_check_catches_the_old_request(self):
        with self.assertRaises(AssertionError):
            self.check_requests([f"?select=week{filters('fantasycalc')}{ONE_QB}"
                                 "&week=not.is.null&order=week.desc&limit=1"], "fantasycalc")

    def test_the_charts_cap_and_variant_stay_in_every_request(self):
        reads = Reads([row(week, scoring) for week in (12, 18) for scoring in SCORINGS])
        self.assertEqual(reads.importer("fantasycalc", "&week=lte.13"), THIS + "&week=eq.12")
        for params in reads.calls:
            self.assertIn("&variant=eq.as_published&week=lte.13&", params)
            self.assertIn(ONE_QB, params)

    def test_cbs_keeps_its_one_request(self):
        # cbs_trade_values has no such index and is small; its scorings are named differently too.
        rows = [row(week, scoring, source="cbs") for week in (3, 4) for scoring in ("ppr", "standard")]
        for reader in READERS:
            with self.subTest(reader=reader):
                reads = Reads(rows)
                self.assertTrue(getattr(reads, reader)("cbs").endswith("&week=eq.4"))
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
                self.assertEqual(getattr(Reads(rows), reader)("fantasycalc", used), want and THIS + want, (case, reader, used, rows))
        self.assertGreater(weeks, 2000)  # most tables do hold a week

    def test_the_newest_week_in_any_one_scoring_wins(self):
        for newest in (*SCORINGS, "aaa", "te_premium", "zzz", "x&y=z", None):
            rows = [row(8, s) for s in SCORINGS] + [row(9, newest)]
            for reader in READERS:
                with self.subTest(newest=newest, reader=reader):
                    self.assertEqual(getattr(Reads(rows), reader)("fantasycalc"), THIS + "&week=eq.9")

    def test_superflex_never_picks_the_week_and_null_slots_count_as_one(self):
        rows = [row(5), row(6, qb_slots=None), row(7, qb_slots=2), row(8, variant="bias_adjusted")]
        self.assertEqual(Reads(rows).importer("fantasycalc"), THIS + "&week=eq.6")
        self.assertEqual(Reads(rows).pulse("fantasycalc"), THIS + "&week=eq.6")
        self.assertEqual(Reads(rows).vintage("fantasycalc"), THIS + "&week=eq.5")  # it asks for qb_slots = 1, as before

    def test_no_week_gives_no_filter(self):
        for rows in ([], [row(None)], [row(4, qb_slots=2)], [row(4, source="usatoday")]):
            for reader in READERS:
                with self.subTest(reader=reader, rows=rows):
                    self.assertEqual(getattr(Reads(rows), reader)("fantasycalc"), "")

    def test_seasons(self):
        last = [row(17, s, season=SEASON - 1) for s in SCORINGS]
        for reader in ("importer", "vintage"):
            # Before a season's first save the last season's rows still answer, as before.
            self.assertEqual(getattr(Reads(last), reader)("fantasycalc"), "&week=eq.17")
            # On purpose not the old answer (17): last season's week is not this season's newest.
            self.assertEqual(getattr(Reads(last + [row(2)]), reader)("fantasycalc"), THIS + "&week=eq.2")
            # The new season's scorings can arrive at different times: the first one does not end the lookup.
            for first in SCORINGS:
                rows = last + [row(1, first)] + [row(2, s) for s in SCORINGS if s != first]
                self.assertEqual(getattr(Reads(rows), reader)("fantasycalc"), THIS + "&week=eq.2")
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


class RowsTest(unittest.TestCase):
    """D. trade_value_reads.read_rows against gh_sbclient.get_all, the read it replaces."""

    def table(self, rng, size, scorings=(*SCORINGS, "a,b", 'say "hi" (\\)', "te_premium", None)):
        rows = [dict(row(rng.choice([4, 5]), rng.choice(scorings), rng.choice([None, 1, 2]),
                         rng.choice(["usatoday", "usatoday", "fantasypros"])),
                     id=str(uuid.UUID(int=rng.getrandbits(128))), created_at=f"t{rng.random()}") for _ in range(size)]
        return rows

    def both(self, rows, params, page):
        reads = Reads(rows)
        with mock.patch.object(gh_sbclient, "_request", lambda method, path, params, prefer: query({STV: rows}, STV, params)):
            old = gh_sbclient.get_all(STV, params, batch=page)
        with mock.patch.object(trade_value_reads, "PAGE", page):
            new = trade_value_reads.read_rows(lambda p: reads(STV, p), params)
        return old, new, reads.calls

    def test_same_rows_in_the_same_order_at_every_page_border(self):
        rng, pages = random.Random(57014), 0
        for case in range(400):
            rows = self.table(rng, rng.randrange(40))
            params = f"?select=*{filters('usatoday')}&week=eq.5"
            for page in (1, 2, 3, 7, 50):
                old, new, calls = self.both(rows, params, page)
                self.assertEqual(new, old, (case, page))
                pages = max(pages, len(calls))
        self.assertGreater(pages, 10)

    def test_a_page_that_ends_exactly_on_a_scorings_last_row(self):
        rows = [dict(row(5, s, source="usatoday"), id=f"{i}{s}") for s in (*SCORINGS, None) for i in range(4)]
        old, new, calls = self.both(rows, f"?select=*{filters('usatoday')}", 4)
        self.assertEqual((len(new), new), (16, old))
        self.assertEqual(len(calls), 5)  # four full pages and the empty one that ends it

    def test_no_request_can_walk_the_primary_key(self):
        rows = self.table(random.Random(1), 60)
        _, _, calls = self.both(rows, f"?select=week{filters('usatoday')}", 7)
        for params in calls:
            self.assertTrue(params.endswith("&order=scoring.desc,id&limit=7"), params)
            self.assertTrue(params.startswith("?select=id,scoring,week&source=eq.usatoday&"), params)

    def test_all_four_readers_use_it(self):
        rows = [dict(row(w, s, source="usatoday"), id=f"{w}{s}", created_at="t") for w in (4, 5) for s in SCORINGS]
        reads = Reads(rows)
        with mock.patch.multiple(importer, fetch_supabase_rows=reads, fetch_player_names=lambda keys: {}), \
                self.assertRaises(SystemExit):  # these rows hold no player or value; only the reads matter
            importer.build_source_trade_values_snapshot("usatoday")
        with mock.patch.object(vintage, "_get_supabase_page", reads):
            self.assertEqual(vintage.get_current_vintage("usatoday"), "Week 5")
        store = pulse.SupabaseStore.__new__(pulse.SupabaseStore)
        store.sb = mock.Mock(get=reads)
        self.assertEqual({r["week"] for r in store.rows("usatoday", 5)}, {5})
        client = mock.Mock(get=reads, get_all=mock.Mock(side_effect=AssertionError("walks the primary key")))
        with mock.patch.dict(sys.modules, sbclient=client):
            got = health._default_table_summary(STV, health.SOURCE_CONFIGS["usatoday"]["params"])
        self.assertEqual(len(got), 6)
        full = [c for c in reads.calls if not c.endswith("limit=1")]
        self.assertEqual(len(full), 4)
        for params in full:
            self.assertTrue(params.endswith("&order=scoring.desc,id&limit=1000"), params)
        for params in full[:3]:  # these three read one week, of one season
            self.assertIn(THIS + "&week=eq.5", params)

    def test_a_new_seasons_week_is_read_without_last_seasons_rows(self):
        rows = [dict(row(1, s, source="usatoday", season=y), id=f"{y}{s}") for y in (SEASON - 1, SEASON) for s in SCORINGS]
        reads = Reads(rows)
        params = "?select=*" + filters("usatoday")
        params += reads.importer("usatoday")
        got = trade_value_reads.read_rows(lambda p: reads(STV, p), params)
        self.assertEqual([(r["season"], r["scoring"]) for r in got], [(SEASON, s) for s in SCORINGS])

    def test_an_error_or_a_repeated_page_is_raised(self):
        rows = self.table(random.Random(2), 90, SCORINGS)
        params = f"?select=*{filters('usatoday')}"
        def failing(p, calls=[]):  # noqa: B006
            calls.append(p)
            if len(calls) == 3:
                raise RuntimeError("57014")
            return query({STV: rows}, STV, p)
        with mock.patch.object(trade_value_reads, "PAGE", 7):
            with self.assertRaisesRegex(RuntimeError, "57014"):
                trade_value_reads.read_rows(failing, params)
            with self.assertRaisesRegex(SystemExit, "repeats rows"):  # a server that ignores the cursor
                trade_value_reads.read_rows(lambda p: query({STV: rows}, STV, params + "&order=id&limit=7"), params)


if __name__ == "__main__":
    unittest.main()
