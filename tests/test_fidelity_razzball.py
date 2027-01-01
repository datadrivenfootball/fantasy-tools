"""Hermetic tests for the Razzball fidelity-pulse reader (JEG-480)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "pipelines", ROOT / "pipelines" / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from fidelity_sources import razzball  # noqa: E402
from tests._razzball_hold import hold_on  # noqa: E402

STAMP = ('<p>Updated:  <abbr class="entry-date" title="2026-10-08 06:44:22 PM">'
         '2026-10-08 06:44:22 PM EST</abbr> | Maintained by Rudy</p>')
SIDEBAR = ("<table><tr><th>#</th><th>Name</th><th>Team</th><th>Pos</th><th>PTS/G</th></tr>"
           "<tr><td></td><td>James Houston</td><td>DAL</td><td>LB</td><td>0.7</td></tr>"
           "<tr><td></td><td>A</td><td>B</td><td>C</td><td>1</td></tr>"
           "<tr><td></td><td>D</td><td>E</td><td>F</td><td>2</td></tr></table>")


def qb_page(stamp=STAMP):
    return (f"<html><head><title>2026 QB Fantasy Football Projections &amp; Rankings | Razzball</title></head>"
            f"<body><h1>2026 QB Fantasy Football Projections</h1>{stamp}"
            "<table><tr><th>#</th><th>Name</th><th>Team</th><th>Games</th><th>STD PTS</th><th>STD PPG</th></tr>"
            "<tr><td></td><td><a href='/p/1'>Josh Allen</a></td><td>BUF</td><td>13</td><td>279.6</td><td>21.5</td></tr>"
            "<tr><td></td><td>Joe Burrow</td><td>CIN</td><td>26</td><td>452.8</td><td>17.4</td></tr>"
            "<tr><td></td><td>Hurt Guy</td><td>NYJ</td><td>0</td><td>0</td><td>-</td></tr>"
            f"</table>{SIDEBAR}</body></html>")


def skill_page(pos, rows, stamp=STAMP, year=2026):
    head = ("<tr><th>#</th><th>Name</th><th>Team</th><th>G</th><th>STD PTS</th>"
            "<th>STD PPG</th><th>1/2 PPR PPG</th><th>PPR PPG</th></tr>")
    body = "".join("<tr><td></td>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (f"<html><head><title>{year} {pos} Fantasy Football Projections | Razzball</title></head>"
            f"<body><h1>{year} {pos} Fantasy Football Projections</h1>{stamp}"
            f"<table>{head}{body}</table>{SIDEBAR}</body></html>")


PAGES = {
    "qb": qb_page(),
    "rb": skill_page("RB", [("Aaron Jones", "MIN", "13", "139.1", "10.7", "12.1", "13.4"),
                            ("Jahmyr Gibbs", "DET", "13", "256.1", "19.7", "21.9", "24.2")]),
    "wr": skill_page("WR", [("Puka Nacua", "LAR", "13", "175.4", "13.5", "17.2", "20.9"),
                            ("No Proj", "FA", "13", "0", "N/A", "", "1.0")], year=2025),
    "te": skill_page("TE", [("Brock Bowers", "LV", "13", "118.0", "9.1", "12.1", "15.2")],
                     stamp=STAMP.replace("2026-10-08 06:44:22 PM EST", "2026-10-07 11:05:00 AM EST")),
}


class FakeFetch:
    def __init__(self, pages, status=None):
        self.pages = pages
        self.status = status or {}
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        pos = url.split("projections-")[1].split("-")[0]
        return self.status.get(pos, 200), self.pages.get(pos, ""), url


def by_name(result):
    return {r.name: r for r in result["rows"]}


class ReadPublisher(unittest.TestCase):
    def test_reads_every_scoring_as_printed(self):
        res = razzball.read_publisher(FakeFetch(PAGES))
        self.assertIsNone(res["error"])
        rows = by_name(res)
        self.assertEqual(rows["Aaron Jones"].values, {"std|1": "10.7", "half|1": "12.1", "full|1": "13.4"})
        self.assertEqual((rows["Aaron Jones"].pos, rows["Aaron Jones"].team), ("RB", "MIN"))
        self.assertEqual(rows["Brock Bowers"].pos, "TE")
        self.assertEqual(rows["Puka Nacua"].values["full|1"], "20.9")

    def test_qb_page_prints_std_only_and_the_rule_fills_half_and_full(self):
        rows = by_name(razzball.read_publisher(FakeFetch(PAGES)))
        self.assertEqual(rows["Josh Allen"].values, {"std|1": "21.5", "half|1": "21.5", "full|1": "21.5"})
        self.assertEqual(rows["Josh Allen"].pos, "QB")

    def test_doubled_games_do_not_change_the_printed_ppg(self):
        # Burrow's Games (26) and STD PTS (452.8) are doubled; STD PPG 17.4 is read verbatim.
        res = razzball.read_publisher(FakeFetch(PAGES))
        self.assertEqual(by_name(res)["Joe Burrow"].values["std|1"], "17.4")
        self.assertFalse(any("disagrees" in n for n in res["notes"]))

    def test_non_numeric_cells_are_skipped_not_zeroed(self):
        res = razzball.read_publisher(FakeFetch(PAGES))
        rows = by_name(res)
        self.assertEqual(rows["Hurt Guy"].values, {})
        self.assertEqual(rows["No Proj"].values, {"full|1": "1.0"})
        self.assertTrue(any("WR: 1 rows" in n for n in res["notes"]))

    def test_sidebar_table_is_ignored(self):
        names = {r.name for r in razzball.read_publisher(FakeFetch(PAGES))["rows"]}
        self.assertNotIn("James Houston", names)
        self.assertEqual(len(names), 8)

    def test_vintage_is_oldest_stamp_and_modified_is_newest(self):
        res = razzball.read_publisher(FakeFetch(PAGES))
        self.assertEqual(res["vintage"], "2026-10-07")
        self.assertEqual(res["dates"]["dateModified"], "2026-10-08T18:44:22-05:00")
        self.assertTrue(any("different Updated stamps" in n for n in res["notes"]))

    def test_fetches_the_four_position_pages(self):
        fetch = FakeFetch(PAGES)
        razzball.read_publisher(fetch)
        self.assertEqual(fetch.urls, [razzball.URL.format(pos=p) for p in ("qb", "rb", "wr", "te")])

    def test_missing_projection_table_fails_loudly(self):
        pages = dict(PAGES, rb=f"<html><h1>2026 RB Projections</h1>{STAMP}{SIDEBAR}</html>")
        res = razzball.read_publisher(FakeFetch(pages))
        self.assertEqual(res["rows"], [])
        self.assertIn("no table with both a Name and a STD PPG column", res["error"])

    def test_missing_ppr_columns_on_a_skill_page_fails_loudly(self):
        page = PAGES["wr"].replace("<th>1/2 PPR PPG</th>", "<th>Half</th>")
        res = razzball.read_publisher(FakeFetch(dict(PAGES, wr=page)))
        self.assertEqual(res["rows"], [])
        self.assertIn("expected STD, 1/2 PPR and PPR PPG columns", res["error"])

    def test_page_for_another_position_fails_loudly(self):
        res = razzball.read_publisher(FakeFetch(dict(PAGES, te=PAGES["wr"])))
        self.assertEqual(res["rows"], [])
        self.assertIn("TE page says it lists WR", res["error"])

    def test_http_error_fails_loudly(self):
        res = razzball.read_publisher(FakeFetch(PAGES, status={"wr": 403}))
        self.assertEqual(res["rows"], [])
        self.assertIn("HTTP 403", res["error"])

    def test_missing_stamp_is_a_note_not_a_failure(self):
        pages = {k: v.replace("Updated:", "Changed") for k, v in PAGES.items()}
        res = razzball.read_publisher(FakeFetch(pages))
        self.assertIsNone(res["error"])
        self.assertIsNone(res["vintage"])
        self.assertEqual(sum("no 'Updated" in n for n in res["notes"]), 4)


class StoredValues(unittest.TestCase):
    ROW = {"player_key": 7, "pos": "RB", "per_game_standard": 10.7, "per_game_half_ppr": "12.1",
           "per_game_ppr": 13.4, "razzball_snapshot_date": "2026-10-08", "created_at": "2026-10-08T23:00:00Z"}

    def test_stage1_is_the_stored_per_game_columns(self):
        self.assertEqual(razzball.stored_publisher_values(self.ROW),
                         {"std|1": 10.7, "half|1": 12.1, "full|1": 13.4})

    def test_stage2_chart_native_is_the_same_per_game_value(self):
        self.assertEqual(razzball.stored_chart_values(self.ROW, {}),
                         {"std|1": 10.7, "half|1": 12.1, "full|1": 13.4})
        self.assertEqual(razzball.CHART_DECIMALS, 1)

    def test_returns_only_what_the_row_carries(self):
        self.assertEqual(razzball.stored_publisher_values({"per_game_standard": 21.5, "per_game_ppr": None}),
                         {"std|1": 21.5})

    def test_select_names_the_contract_columns(self):
        cols = razzball.STORED_SELECT.split(",")
        for c in ("player_key", razzball.SNAPSHOT_COLUMN, "created_at", "per_game_standard",
                  "per_game_half_ppr", "per_game_ppr"):
            self.assertIn(c, cols)


class ChartDropsTests(unittest.TestCase):
    """JEG-807 (2026-10-22): stored rows the Razzball section drops by the
    JEG-555 missed-games guard are not "stored players not on the chart".
    Pulse 39740353223 held Razzball red on 27 such rows with 1947/1947
    served values equal."""

    def setUp(self):
        self.enterContext(hold_on())   # off as shipped (JEG-2190)

    def players_json(self, espn=20.0, cbs=22.0):
        import json
        import tempfile
        p = Path(tempfile.mkdtemp()) / "players.json"
        p.write_text(json.dumps({"players": [
            {"player_key": 1743, "espn_ppg": {"standard": espn, "half_ppr": espn, "ppr": espn},
             "cbsros_ppg": {"standard": cbs, "half_ppr": cbs, "ppr": cbs}},
            {"player_key": 2, "espn_ppg": {"standard": espn, "half_ppr": espn, "ppr": espn}, "cbsros_ppg": None},
        ]}), encoding="utf-8")
        return p

    def row(self, key, ppg):
        return {"player_key": key, "player_norm": f"p{key}", "per_game_standard": ppg,
                "per_game_half_ppr": ppg, "per_game_ppr": ppg}

    def test_guard_held_row_is_a_drop_and_a_normal_row_is_not(self):
        drops = razzball.chart_drops([self.row(1743, 4.1), self.row(2, 18.0)], self.players_json())
        self.assertEqual([1743], sorted(drops))
        self.assertIn("expected-missed-games discount", drops[1743])

    def test_no_players_json_exempts_nothing(self):
        self.assertEqual({}, razzball.chart_drops([self.row(1743, 4.1)], Path("/nonexistent/players.json")))

    def test_pulse_moves_dropped_rows_out_of_missing(self):
        import fidelity_pulse as fp
        cmp = {"compared": 0, "matched": 0, "mismatches": [], "extra": [],
               "missing": [{"type": "missing", "grain": "half|1", "player_key": 1743, "name": "J.J. McCarthy"},
                           {"type": "missing", "grain": "half|1", "player_key": 9, "name": "Really Missing"}]}
        moved = fp.exempt_chart_drops(cmp, {1743: "razzball half_ppr 4.1 ppg is 20% of the ESPN/CBS mean"})
        self.assertEqual([1743], [m["player_key"] for m in moved])
        self.assertEqual([9], [m["player_key"] for m in cmp["missing"]])
        self.assertEqual(1, fp.problem_count(cmp), "only the genuinely missing player is a problem")
        # negative: with no drops the missing count is untouched
        cmp2 = {"compared": 0, "matched": 0, "mismatches": [], "extra": [],
                "missing": [{"type": "missing", "grain": "half|1", "player_key": 1743, "name": "J.J. McCarthy"}]}
        self.assertEqual([], fp.exempt_chart_drops(cmp2, {}))
        self.assertEqual(1, fp.problem_count(cmp2))

    def test_stage_uses_the_module_hook(self):
        """stage_projection_chart asks the source module which stored rows
        the chart drops by rule and reports them, not as missing."""
        import fidelity_pulse as fp
        seen = {}

        class Mod:
            CHART_DECIMALS = 1

            @staticmethod
            def stored_chart_values(row, ctx):
                return {"half|1": float(row["per_game_half_ppr"])}

            @staticmethod
            def chart_drops(rows):
                seen["rows"] = rows
                return {1743: "guard"}

        class Store:
            def snapshot_rows(self, mod, snap):
                return []

        class Ident:
            def resolve(self, name, pos):
                return None, "unmatched"

            def __getattr__(self, _attr):  # name(), pos(), ...: nothing known
                return lambda *a, **k: None

        site_doc = {"sources": {"razzball": {"vintage": "2026-10-21",
                                             "combos": {"half_12": {"native": {}}}}},
                    "player_keys": {}}
        rows = [{"player_key": 1743, "player_norm": "jj mccarthy", "name": "J.J. McCarthy",
                 "per_game_half_ppr": 4.1}]
        try:
            st, _ = fp.stage_projection_chart("razzball", Mod, site_doc, None, Store(), Ident(),
                                              fp.datetime.now(fp.timezone.utc), "2026-10-21", rows)
        except Exception as e:  # noqa: BLE001
            self.fail(f"stage raised {type(e).__name__}: {e}")
        self.assertEqual(rows, seen.get("rows"))
        self.assertEqual(1, st["counts"]["dropped_by_rule"])
        self.assertEqual(0, st["counts"]["missing_on_chart"])
        self.assertNotEqual("red", st["status"], st["summary"])


class GuardListLagTests(unittest.TestCase):
    """JEG-2150 (2026-12-24, real files): the 12:02Z pulse judged the live chart (built 11:12Z) by the hold list of
    the 12:01Z data update. CBS had dropped Mason Rudolph and Jake Ferguson, so nothing held them any more: two
    players "not on the chart", a red hold, and Razzball left DDF Value for everyone with every value equal."""

    LIFTED = [312, 3550]            # Mason Rudolph, Jake Ferguson
    NEWLY_HELD = [365, 1369, 2466]  # Josh Oliver, Davis Allen, Max Klare

    def setUp(self):
        import copy
        import json
        import fidelity_pulse as fp
        self.enterContext(hold_on())   # off as shipped (JEG-2190)
        self.fp = fp
        self.data = json.loads((ROOT / "tests" / "fixtures" / "jeg2150_guard_lag.json").read_text(encoding="utf-8"))
        self.chart = copy.deepcopy(self.data["charts"])
        self.slug = {k: s for s, k in self.chart["before"]["player_keys"].items()}

    def judge(self, site_doc, players, rows=None):
        import json
        import tempfile
        from unittest import mock
        rows = rows or [{"player_key": k, "player_norm": n, "pos": pos, "per_game_standard": std,
                         "per_game_half_ppr": half, "per_game_ppr": full, "pulled_at": "2026-12-24T07:34:45Z"}
                        for k, n, pos, std, half, full in self.data["stored"]]

        class Ident:
            reg = None

            def __getattr__(self, _attr):
                return lambda *a, **k: None

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "players.json"
            path.write_text(json.dumps(self.data["players"][players]), encoding="utf-8")
            with mock.patch.object(self.fp, "PLAYERS_FIXTURE", path):
                st, _ = self.fp.stage_projection_chart(
                    "razzball", razzball, site_doc, None, None, Ident(),
                    self.fp.parse_ts("2026-12-24T12:02:33Z"), site_doc["sources"]["razzball"]["vintage"], rows,
                    verified_keys={r["player_key"] for r in rows})
        hold = self.fp.hold_decision({"stages": {"stored_vs_chart": st}}, "2026-12-23", None,
                                     self.fp.parse_ts("2026-12-24T12:02:33Z"))
        return st, (hold or {}).get("hold_level")

    def native(self, site_doc, source="razzball"):
        return [c["native"] for c in site_doc["sources"][source]["combos"].values()]

    def test_real_case_a_chart_behind_the_hold_list_is_amber_and_not_held(self):
        st, hold = self.judge(self.chart["before"], "after")
        self.assertEqual("amber", st["status"], st["summary"])
        self.assertIsNone(hold)
        self.assertEqual({"lifted": self.LIFTED, "newly_held": self.NEWLY_HELD, "held_on_chart": []},
                         st["guard_lag"])
        self.assertEqual((0, 0, 0), tuple(st["counts"][k] for k in ("mismatched", "missing_on_chart", "extra_on_chart")))
        self.assertIn("behind until the next update", st["summary"])
        self.assertIn("hides no values", st["summary"])

    def test_a_chart_judged_by_its_own_build_is_green(self):
        for when in ("before", "after"):
            with self.subTest(when):
                st, _ = self.judge(self.chart[when], when)
                self.assertEqual("green", st["status"], st["summary"])
                self.assertIsNone(st.get("guard_lag"))

    def test_only_newly_held_players_still_on_the_chart_is_amber(self):
        rows = [r for r in self.data["stored"] if r[0] not in self.LIFTED]
        self.data["stored"] = rows
        st, hold = self.judge(self.chart["before"], "after")
        self.assertEqual("amber", st["status"], st["summary"])
        self.assertIsNone(hold)
        self.assertEqual({"lifted": [], "newly_held": self.NEWLY_HELD, "held_on_chart": []},
                         st["guard_lag"])

    def test_a_missing_player_nobody_held_stays_red_during_the_lag(self):
        for native in self.native(self.chart["before"]):
            del native[self.slug[217]]  # Bijan Robinson
        st, hold = self.judge(self.chart["before"], "after")
        self.assertEqual(("red", "red"), (st["status"], hold), st["summary"])
        self.assertEqual(1, st["counts"]["missing_on_chart"])

    def test_a_value_mismatch_stays_red_during_the_lag(self):
        for native in self.native(self.chart["before"]):
            native[self.slug[217]] += 0.1
        st, hold = self.judge(self.chart["before"], "after")
        self.assertEqual(("red", "red"), (st["status"], hold), st["summary"])
        self.assertEqual(3, st["counts"]["mismatched"])

    def rebuilt(self, keep_old=()):
        """The chart after the next update, except that these players' old Razzball state survived the rebuild."""
        for old, new in zip(self.native(self.chart["before"]), self.native(self.chart["after"])):
            for key in keep_old:
                new.pop(self.slug[key], None)
                if self.slug[key] in old:
                    new[self.slug[key]] = old[self.slug[key]]
        return self.chart["after"]

    def test_a_lifted_player_still_missing_after_the_rebuild_is_red(self):
        st, hold = self.judge(self.rebuilt(self.LIFTED), "after")
        self.assertEqual(("red", "red"), (st["status"], hold), st["summary"])
        self.assertEqual(2, st["counts"]["missing_on_chart"])
        self.assertIsNone(st["guard_lag"])

    def assert_held_on_chart_is_amber_only(self, site_doc, players, keys):
        st, hold = self.judge(site_doc, players)
        self.assertEqual(("amber", None), (st["status"], hold), st["summary"])
        self.assertEqual({"lifted": [], "newly_held": [], "held_on_chart": keys}, st["guard_lag"])
        self.assertEqual(0, st["counts"]["extra_on_chart"])
        self.assertIn("hides no values", st["summary"])

    def test_a_kept_section_beside_newer_reference_sections_is_amber(self):
        """The chain keeps the old Razzball section when only that leg fails (9d304009a beside 844e79208)."""
        self.data["stored"] = [r for r in self.data["stored"] if r[0] not in self.LIFTED]
        for source in ("espn", "cbsros"):
            self.chart["before"]["sources"][source] = self.chart["rebuilt"]["sources"][source]
        self.assert_held_on_chart_is_amber_only(self.chart["before"], "rebuilt", self.NEWLY_HELD)

    def test_a_printed_rate_rounded_across_the_line_is_amber(self):
        """KaVontae Turpin on f6dd05caa: 1.9 is 60.03% of ESPN's 3.165 (kept) but 59.9% of the printed 3.17 (held).
        Main's next rates, 1% higher, hold him too."""
        chart, now = self.chart["turpin"], self.data["players"]["turpin"]
        self.data["stored"] = [[key, name, pos, *(native[self.slug[key]] for native in self.native(chart))]
                               for key, name, pos in ((217, "Bijan Robinson", "RB"), (4542, "KaVontae Turpin", "WR"))]
        st, hold = self.judge(chart, "turpin")
        self.assertEqual(("green", None), (st["status"], hold), st["summary"])
        turpin = next(p for p in now["players"] if p["player_key"] == 4542)
        turpin["espn_ppg"] = {scoring: rate * 1.01 for scoring, rate in turpin["espn_ppg"].items()}
        self.assert_held_on_chart_is_amber_only(chart, "turpin", [4542])

    def test_without_the_chart_own_rates_nothing_more_is_explained(self):
        for source, spoil in (("espn", lambda s: s.pop("combos")),
                              ("cbsros", lambda s: s.update(validationHold={"restored_from": "older-build"}))):
            with self.subTest(source):
                self.setUp()
                spoil(self.chart["before"]["sources"][source])
                st, hold = self.judge(self.chart["before"], "after")
                self.assertEqual(("red", "red"), (st["status"], hold), st["summary"])
                self.assertEqual(2, st["counts"]["missing_on_chart"])


if __name__ == "__main__":
    unittest.main()
