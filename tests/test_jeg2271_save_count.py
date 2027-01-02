"""JEG-2271: FantasyCalc's saver counts its rows back with a read an index answers.

After writing, the saver counts the save's rows and fails the job when any are missing. It
asked by bake_id alone, for which Postgres walked FantasyCalc's whole season. A timeout there
would turn a good save red. The read now also names the lists, the index's first columns.

  A. the request names every column in front of season and week in the index, and the real
     lists the saver builds all fall inside it.
  B. the count: a whole save passes; a save with any row missing, or one too many, fails.
  C. a read that fails stops the save; it never counts as a match.

No network and no saved data: the PostgREST stand-in answers the real saver.
"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _dir in (ROOT, ROOT / "pipelines"):
    sys.path.insert(0, str(_dir))

import save_fantasycalc_references as saver  # noqa: E402
from lib.trade_value_reads import sized_bake_id  # noqa: E402
from tests.test_egress_trims_jeg793 import query  # noqa: E402

STV = "source_trade_values"
LISTS = [(s, qb) for qb in (1, 2) for s in ("std", "half", "full")]


def built(week, bake_id, lists=LISTS, players=30, **changes):
    return [dict({"source": "fantasycalc", "variant": "as_published", "player_key": 1000 + i, "scoring": s, "league_teams": 12,
                  "qb_slots": qb, "season": saver.SEASON, "week": week, "native_value": 5, "bake_id": bake_id}, **changes)
            for s, qb in lists for i in range(players)]


class SaveCase(unittest.TestCase):
    def save(self, rows, stored=(), lose=0, read=None):
        """The real save over a table that keeps all but `lose` of the rows it is sent."""
        table, asked = list(stored), []

        def post(name, chunk, params, prefer):
            table.extend(dict(r, id=f"{len(table) + i:06d}") for i, r in enumerate(chunk))

        def get_all(name, params):
            asked.append(params)
            return (read or query)({STV: table[:len(table) - lose]}, name, params)

        client = types.SimpleNamespace(post=post, get_all=get_all)
        with mock.patch("save_espn_cbs_references._sb", lambda: client), \
                mock.patch.object(saver, "build_fantasycalc_rows_final", lambda week, bake_id, *, reindex: (rows, [], "t")):
            return saver.save_fantasycalc(dry_run=False, week=17, bake_id="fcwk17_b_v1"), asked


class RequestTest(SaveCase):
    """A. what is asked."""

    def test_the_index_can_start_from_its_first_columns(self):
        _, asked = self.save(built(17, "x"))
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0].split("&"), [
            "?select=player_key", "source=eq.fantasycalc", "variant=eq.as_published", "scoring=in.(std,half,full)",
            "league_teams=eq.12", "qb_slots=in.(1,2)", f"season=eq.{saver.SEASON}", "week=eq.17", "bake_id=eq.fcwk17_b_v1_n90"])

    def test_every_list_the_saver_builds_is_counted(self):
        """The real builder over real cache files: a list the request forgot would be missing here."""
        with tempfile.TemporaryDirectory() as folder:
            for stem in (*saver.FC_COMBOS, *saver.FC_SUPERFLEX_COMBOS):
                (Path(folder) / f"{stem}.json").write_text(json.dumps(
                    {"fetched_at": "t", "rows": [{"name": "Some Player", "position": "WR", "value": 9}]}), encoding="utf-8")
            with mock.patch.object(saver, "CACHE_DIR", Path(folder)), \
                    mock.patch.object(saver, "fetch_players", lambda: []), mock.patch.object(saver, "build_registry", lambda p: {}), \
                    mock.patch.object(saver, "resolve_canonical", lambda *a, **k: self.found()):
                rows, review, _ = saver.build_fantasycalc_rows(17, "b")
        self.assertEqual(sorted((r["scoring"], r["qb_slots"]) for r in rows), sorted(LISTS), review)
        self.assertEqual(len(query({STV: rows}, STV, saver.saved_rows_params(17, "b"))), len(LISTS))

    @staticmethod
    def found():
        return 1, None, "WR"


class CountTest(SaveCase):
    """B. the count decides as before."""

    def test_a_whole_save_passes(self):
        others = [dict(r, id=f"o{i}") for i, r in enumerate(
            built(17, "fcwk17_a_v1_n90") + built(16, "fcwk17_b_v1_n90") + built(17, "fcwk17_b_v1_n90", source="usatoday"))]
        for lists in (LISTS, LISTS[:3]):  # superflex is optional
            with self.subTest(lists=len(lists)):
                self.assertEqual(self.save(built(17, "x", lists), others)[0]["written"], 30 * len(lists))

    def test_a_save_with_rows_missing_fails(self):
        for lose in (1, 30, 90, 180):
            with self.subTest(lose=lose), self.assertRaisesRegex(SystemExit, f"holds {180 - lose} rows .* expected 180"):
                self.save(built(17, "x"), lose=lose)

    def test_a_row_too_many_fails(self):
        rows = built(17, "x", LISTS[:3])
        extra = built(17, sized_bake_id("fcwk17_b_v1", rows), LISTS[5:], 1, id="extra")  # a list this run did not write
        with self.assertRaisesRegex(SystemExit, "holds 91 rows .* expected 90"):
            self.save(rows, extra)


class FailedReadTest(SaveCase):
    """C. no answer is not a match."""

    def test_it_stops_the_save(self):
        def timeout(tables, name, params):
            raise RuntimeError("57014")
        with self.assertRaisesRegex(RuntimeError, "57014"):
            self.save(built(17, "x"), read=timeout)


if __name__ == "__main__":
    unittest.main()
