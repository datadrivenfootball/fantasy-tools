"""JEG-2174: a player Razzball drops keeps his last number for 3 days, then counts 0.

Jeremy, 2026-12-24, "Razzball only". Two frozen inputs: the stored rows of 2026-12-19 to 12-24 for a few real
players (tests/fixtures/jeg2174_razzball_wait.json; Razzball dropped Barkley, Milton, Rudolph and Ferguson after
12-23, Lance after 12-22, Carter after 12-21), and the pinned gate data (tests/data-snapshot) for the leg, the
section and the fidelity pulse.

No network, no dist, no browser. About 10 s.
"""
from __future__ import annotations

import copy
import csv
import json
import re
import subprocess
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
for p in (REPO / "pipelines" / "lib", REPO / "pipelines", REPO):
    sys.path.insert(0, str(p))

import bake_players  # noqa: E402
import build_razzball_ddf_leg as leg  # noqa: E402
import build_razzball_section_from_ddf_leg as section  # noqa: E402
import build_week_history as history  # noqa: E402
import fidelity_pulse as pulse  # noqa: E402
import import_supabase_references as importer  # noqa: E402
import latest_save  # noqa: E402
import projection_identity  # noqa: E402
import save_razzball_references as saver  # noqa: E402
import verify_import_health as health  # noqa: E402
from canonical_players import Registry  # noqa: E402
from fidelity_sources import razzball as reader  # noqa: E402
from tests import test_bake_today_unboundlocal as bake_harness  # noqa: E402
from tests._razzball_hold import hold_on  # noqa: E402
from tests.test_jeg2063_ddf_projection_fallback import _node  # noqa: E402
from tests.test_jeg2098_missing_projection_text import widget_reason  # noqa: E402

FX = json.loads((REPO / "tests" / "fixtures" / "jeg2174_razzball_wait.json").read_text(encoding="utf-8"))
PINNED = REPO / "tests" / "data-snapshot" / "fixtures" / "current"
NAMES = {int(k): v for k, v in FX["names"].items()}
RUDOLPH, BARKLEY, MILTON, CARTER, LANCE, FERGUSON, BROWN = 312, 313, 1465, 2978, 3162, 3550, 3524
GIBBS, GOFF, IRVING, MCBRIDE = 2227, 306, 337, 3133
LISTED = {GIBBS, GOFF, IRVING, MCBRIDE, BROWN}


def table(rows=None, **extra) -> list[dict]:
    """The stored rows as PostgREST gives them."""
    return [{"id": f"{i:06d}", **dict(zip(FX["columns"], r)), "source_content_date": r[7], "raw_stats": {},
             "health": "", "games_reported": 6.0, **extra} for i, r in enumerate(rows or FX["rows"])]


def fake_fetch(rows: list[dict]):
    """The importer's reads against `rows`. Any filter it does not know fails the test."""
    calls = []

    def fetch(name, params):
        assert name == "razzball_projections", name
        calls.append(params)
        out, cols, limit = list(rows), None, None
        for part in params.lstrip("?").split("&"):
            col, _, test = part.partition("=")
            if col == "select":
                cols = None if test == "*" else test.split(",")
            elif col == "order":
                out.sort(key=lambda r: str(r[test.split(".")[0]]), reverse=test.endswith(".desc"))
            elif col == "limit":
                limit = int(test)      # last, as PostgREST does: the page's filter can come after it
            elif test == "not.is.null":
                out = [r for r in out if r[col] is not None]
            elif test.startswith("not.in.("):
                drop = set(test[len("not.in.("):-1].split(","))
                out = [r for r in out if str(r[col]) not in drop]
            else:
                op, _, want = test.partition(".")
                keep = {"eq": str.__eq__, "gte": str.__ge__, "lt": str.__lt__, "gt": str.__gt__}[op]
                out = [r for r in out if keep(str(r[col]), want)]
        return [{c: r[c] for c in (cols or r)} for r in out[:limit]]
    fetch.calls = calls
    return fetch


def build(rows: list[dict], fetch=None):
    """build_razzball_snapshot() on stored rows -> (snapshot, manifest fields)."""
    fetch = fetch or fake_fetch(rows)
    pos = {r["player_key"]: r["pos"] for r in rows}
    with mock.patch.object(importer, "fetch_supabase_rows", fetch), \
            mock.patch.object(importer, "fetch_player_names", lambda keys: {k: NAMES.get(k, f"P {k}") for k in keys}), \
            mock.patch.object(importer, "fetch_player_positions", lambda keys: {k: pos[k] for k in keys}), \
            mock.patch.object(importer, "fixture_pos_team", lambda: {}):
        return importer.build_razzball_snapshot()


def at(day: str, rows=None, gone=()) -> list[dict]:
    """The table as it stood when `day` was the newest date; the listed players but `gone` are saved that day."""
    rows = [r for r in (rows or table()) if r["razzball_snapshot_date"] <= day]
    if not any(r["razzball_snapshot_date"] == day for r in rows):
        rows += [dict(r, id="z" + r["id"], razzball_snapshot_date=day, source_content_date=day,
                      pulled_at=f"{day}T20:00:00Z")
                 for r in table() if r["razzball_snapshot_date"] == "2026-12-24" and r["player_key"] not in gone]
    return rows


def carried(snapshot: dict) -> dict:
    return {r["player_key"]: r["carried_from"] for r in snapshot["rows"] if r.get("carried_from")}


class TheImport(unittest.TestCase):
    def test_today(self):
        snap, _ = build(table())
        self.assertEqual({BARKLEY: "2026-12-23", MILTON: "2026-12-23", RUDOLPH: "2026-12-23", FERGUSON: "2026-12-23",
                          LANCE: "2026-12-22", CARTER: "2026-12-21"}, carried(snap))
        rows = {r["player_key"]: r for r in snap["rows"]}
        self.assertEqual((6.7, 7.3, 7.9), tuple(rows[BARKLEY][c] for c in ("rz_std_ppg", "rz_half_ppr_ppg", "rz_ppr_ppg")))
        self.assertEqual(LISTED | set(carried(snap)), set(rows))

    def test_days_after_the_last_listing(self):
        # Barkley, last listed 2026-12-23.
        for days, kept in ((1, True), (2, True), (3, True), (4, False)):
            day = (date(2026, 12, 23) + timedelta(days=days)).isoformat()
            with self.subTest(days=days):
                self.assertEqual(kept, BARKLEY in carried(build(at(day))[0]))

    def test_day_0_dropped_between_two_saves_of_one_date(self):
        rows = table() + [dict(table()[0], id="a", player_key=9001, player_norm="day zero",
                               razzball_snapshot_date="2026-12-24", pulled_at="2026-12-24T07:00:00Z")]
        snap, _ = build(rows)
        self.assertEqual("2026-12-24", carried(snap)[9001])

    def test_a_player_who_came_back_has_his_current_number(self):
        # Barion Brown: listed 12-21, not on 12-22, back 12-23 at a lower number.
        self.assertEqual("2026-12-21", carried(build(at("2026-12-22"))[0])[BROWN])
        row = next(r for r in build(at("2026-12-23"))[0]["rows"] if r["player_key"] == BROWN)
        self.assertNotIn("carried_from", row)
        self.assertEqual(0.4, row["rz_ppr_ppg"])

    def test_a_listed_player_with_an_unreadable_number_is_not_carried(self):
        rows = [dict(r, per_game_ppr=None) if (r["player_key"], r["razzball_snapshot_date"]) == (BROWN, "2026-12-24")
                else r for r in table()]
        snap, _ = build(rows)
        self.assertNotIn(BROWN, {r["player_key"] for r in snap["rows"]})
        self.assertEqual([BROWN], [r["player_key"] for r in snap["review_rows"]])

    def test_one_man_under_a_new_key_is_not_carried_twice(self):
        # Ben VanSumeren, 2026-10-08: the date's first save has him as 1155, its newest as 4661.
        snap, _ = build(table(FX["rekeyed"]))
        self.assertEqual([4661], [r["player_key"] for r in snap["rows"]])
        self.assertEqual({}, carried(snap))

    def test_one_man_re_keyed_and_then_dropped_is_kept_once(self):
        # The day after: neither key is listed. His last row is the newest save's, 4661.
        listed = [r for r in table() if r["player_key"] == GIBBS]
        gibbs = dict(listed[0], razzball_snapshot_date="2026-10-09", source_content_date="2026-10-09",
                     pulled_at="2026-10-10T00:30:00Z")
        both = [r for r in FX["rekeyed"] if r[7] == "2026-10-08"]
        self.assertEqual({1155, 4661}, {r[0] for r in both})
        for order in (both, both[::-1], FX["rekeyed"], FX["rekeyed"][::-1]):
            self.assertEqual({4661: "2026-10-08"}, carried(build(table(order) + [gibbs])[0]))
        # Re-keyed between two dates: the later date wins, whichever key it has.
        for old, new in ((1155, 4661), (4661, 1155)):
            rows = [dict(r, player_key=new if r["razzball_snapshot_date"] == "2026-10-08" else old)
                    for r in table([r for r in FX["rekeyed"] if r[0] == 1155])]
            self.assertEqual({new: "2026-10-08"}, carried(build(rows + [gibbs])[0]))

    def test_a_listed_player_keeps_his_current_number_when_his_name_changes(self):
        # Only the key says he is listed: Razzball spells his name another way than yesterday.
        old = next(r for r in table() if r["player_key"] == GOFF)
        old = dict(old, id="b", player_norm="j goff", per_game_ppr=20.0, razzball_snapshot_date="2026-12-24",
                   pulled_at="2026-12-24T07:00:00Z")
        rows = [r for r in build(table() + [old])[0]["rows"] if r["player_key"] == GOFF]
        self.assertEqual([13.1], [r["rz_ppr_ppg"] for r in rows])

    def test_counts_hold_the_listed_players_only(self):
        snap, _ = build(table())
        self.assertEqual((5, 6), (snap["row_count"], snap["carried_count"]))
        self.assertEqual(5, snap["summary"]["n_rows"])
        self.assertEqual(5, sum(snap["summary"]["by_pos"].values()))

    def test_a_carried_row_never_dates_the_snapshot(self):
        snap, manifest = build(table())
        self.assertEqual("2026-12-24", snap["vintage_date"])
        self.assertEqual("2026-12-24", manifest["content_vintage"])

    def test_the_id_changes_with_the_carried_set(self):
        ids = {projection_identity.snapshot_doc_id(build(rows)[0]) for rows in (
            table(), [r for r in table() if r["player_key"] != BARKLEY],
            [r for r in table() if (r["player_key"], r["razzball_snapshot_date"]) != (BARKLEY, "2026-12-23")])}
        self.assertEqual(3, len(ids))
        self.assertEqual(*(projection_identity.snapshot_doc_id(build(table())[0]) for _ in range(2)))

    def test_the_second_read_asks_only_for_players_who_may_be_carried(self):
        fetch = fake_fetch(table())
        build(table(), fetch)
        self.assertEqual(3, len(fetch.calls))
        self.assertNotIn("limit=", fetch.calls[2])       # no limit: get_all pages past 1000 rows
        self.assertNotIn("raw_stats", fetch.calls[2])
        self.assertIn("razzball_snapshot_date=gte.2026-12-21&razzball_snapshot_date=lt.2026-12-24", fetch.calls[2])
        self.assertIn(f"player_key=not.in.({','.join(map(str, sorted(LISTED)))})", fetch.calls[2])

    def test_a_failed_second_read_stops_the_import(self):
        good = fake_fetch(table())

        def fetch(name, params):
            if "not.in." in params:
                raise RuntimeError("HTTP 500")
            return good(name, params)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(importer, "fetch_supabase_rows", fetch):
            with self.assertRaises(RuntimeError):
                importer.import_source("razzball", output_dir=Path(tmp))
            self.assertEqual([], list(Path(tmp).rglob("*.json")))

    def test_only_razzball_has_the_rule(self):
        for name in ("build_espn_snapshot", "build_cbsros_snapshot"):
            body = re.search(rf"^def {name}\(.*?(?=^def )", Path(importer.__file__).read_text(), re.S | re.M).group(0)
            self.assertNotIn("carried_", body)
        for name in ("espn", "cbsros"):
            self.assertFalse(getattr(pulse.projection_module(name), "CARRIES_DROPPED", False))


class TheSave(unittest.TestCase):
    def test_a_carried_row_is_never_saved_as_new_data(self):
        # Marked by hand, so this also fails on a saver without the rule.
        rows = [{"player_name": NAMES[r["player_key"]], "player_norm": r["player_norm"], "pos": r["pos"], "team": r["team"],
                 "rz_std_ppg": 1.0, "rz_half_ppr_ppg": 1.0, "rz_ppr_ppg": 1.0,
                 **({} if r["player_key"] in LISTED else {"carried_from": "2026-12-23"})}
                for r in {r["player_key"]: r for r in table()}.values()]
        snap = {"vintage_date": "2026-12-24", "rows": rows}
        players = [{"player_key": k, "full_name": n, "position": next(r["pos"] for r in table() if r["player_key"] == k)}
                   for k, n in NAMES.items() if k not in (1155, 4661)]
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(saver, "fetch_players", lambda: players):
            path = Path(tmp) / "snapshot.json"
            path.write_text(json.dumps(snap), encoding="utf-8")
            clean, review, _ = saver.build_razzball_rows(path)
        self.assertEqual(LISTED, {r["player_key"] for r in clean})
        self.assertEqual([], review)


class ImportHealth(unittest.TestCase):
    def test_a_carried_row_hides_no_drop_and_makes_none(self):
        """The gate compares the table's newest save with the snapshot's listed rows, position by position."""
        from tests import test_import_health as ih
        listed = [{"player_key": 1000 + i, "pos": "RB"} for i in range(20)]
        extra = [{"player_key": 5000 + i, "pos": "RB", "carried_from": "2026-09-20"} for i in range(8)]
        for in_table, held in ((19, False), (10, True)):
            with self.subTest(in_table=in_table), tempfile.TemporaryDirectory() as tmp:
                ih.make_snapshot(Path(tmp), "razzball", "2026-09-21", content_vintage="2026-09-21", week_designated=None,
                                 supabase_table="public.razzball_projections", row_count=20)
                snap = next(Path(tmp).rglob("snapshot.json"))
                body = json.dumps({**json.loads(snap.read_text()), "rows": listed + extra}).encode()
                snap.write_bytes(body)
                manifest = snap.with_name("snapshot-manifest.json")
                import hashlib
                manifest.write_text(json.dumps({**json.loads(manifest.read_text()),
                                                "snapshot_sha256": hashlib.sha256(body).hexdigest()}))
                rows = [dict(r, razzball_snapshot_date="2026-09-21", pulled_at="2026-09-21T03:00:00Z")
                        for r in listed[:in_table]]
                with mock.patch.object(health, "fetch_table_summary", lambda *_: rows):
                    entry, _ = health.verify_source("razzball", sources_root=Path(tmp), nfl_week=3,
                                                    check_date=date(2026, 9, 21), prev_entry=None, checked_at="t")
                self.assertEqual(held, str(entry.get("failure_reason")).startswith("TABLE_DRIFT"), entry)


# ESPN's rest-of-season yards for a player, and in how many games it projects him (None = all his team has left).
ESPN = {GIBBS: (3000, None), RUDOLPH: (9000, None), BARKLEY: None, GOFF: None}


def bake(snapshot: dict, espn=None) -> dict:
    """players.json from the real bake(). ESPN projects Gibbs, and Rudolph far above his Razzball number."""
    who = list((espn or ESPN).items())
    rows = {r["player_key"]: r for r in table()}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        args = bake_harness._args(tmp)
        with open(args.espn_csv, newline="", encoding="utf-8") as fh:
            template = list(csv.DictReader(fh))[0]
        with open(args.espn_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=[*template, "espn_projected_games"])
            w.writeheader()
            for key, line in who:
                if line:
                    w.writerow({**template, "player": NAMES[key], "pos": rows[key]["pos"], "team": rows[key]["team"],
                                "r_pass_yds": str(line[0]), "r_pass_tds": "0",
                                "espn_projected_games": str(line[1] or "")})
        args.razzball_snapshot = str(d / "razzball.json")
        Path(args.razzball_snapshot).write_text(json.dumps(snapshot), encoding="utf-8")
        args.raw_sources_dir, args.comparison_fixture = str(d / "raw"), None
        teams = {t["abbreviation"]: t["id"] for t in bake_harness._schedule_from_bye_table()[0]}
        registry = Registry([{"player_key": k, "full_name": NAMES[k], "position": rows[k]["pos"], "active": True,
                              "team_id": teams[rows[k]["team"]]} for k, _ in who])
        (d / "snapshots").mkdir()
        (d / "current").mkdir()
        with mock.patch.object(bake_players, "SNAPSHOT_DIR", d / "snapshots"), \
                mock.patch.object(bake_players, "FIXTURE_DIR", d / "current"), \
                mock.patch.object(bake_players, "load_registry", return_value=registry), \
                mock.patch.object(bake_players, "query_all", side_effect=bake_harness._fake_query_all), \
                mock.patch.object(bake_players, "load_preseason_ecr_ranks", return_value=({}, {"resolved": 0, "unmatched": 0})), \
                mock.patch.object(bake_players, "annotate_rows", lambda players, ranks: None), \
                mock.patch.object(bake_players, "build_dataset_status", side_effect=bake_harness._stub_dataset_status):
            bake_players.bake(args)
        return json.loads((d / "current" / "players.json").read_text(encoding="utf-8"))


class TheBake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(hold_on())   # off as shipped (JEG-2190)
        cls.doc = bake(build(table())[0])
        cls.rows = {p["player_key"]: p for p in cls.doc["players"]}

    def test_a_carried_player_is_priced_and_marked(self):
        self.assertEqual(7.9, self.rows[BARKLEY]["rz_ppg"]["ppr"])
        self.assertEqual("2026-12-23", self.rows[BARKLEY]["rz_carried_from"])

    def test_the_hold_still_applies_to_a_carried_number(self):
        row = self.rows[RUDOLPH]
        self.assertTrue(row["rz_held"])
        self.assertNotIn("rz_ppg", row)
        self.assertEqual("2026-12-23", row["rz_carried_from"])

    def test_a_listed_player_has_no_mark(self):
        for key in (GIBBS, GOFF):
            self.assertNotIn("rz_carried_from", self.rows[key])
        self.assertEqual(2, self.doc["meta"]["n_rz_carried"])

    def test_the_other_projections_are_the_same_with_and_without_carried_rows(self):
        snap = build(table())[0]
        plain = {p["player_key"]: p for p in bake(dict(snap, rows=[r for r in snap["rows"] if not r.get("carried_from")]))["players"]}
        for key, row in plain.items():
            for field in ("espn_ppg", "espn_ros", "espn_status", "cbsros_ppg"):
                self.assertEqual(row.get(field), self.rows[key].get(field), (key, field))


def leg_verdicts(snapshot: dict, players: dict) -> dict:
    """{player_key: "priced" or the review reason} from the DDF leg's own intake, against the baked players.json."""
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
        (d / "players.json").write_text(json.dumps(players), encoding="utf-8")
        (d / "site.json").write_text(json.dumps({"player_keys": {r["player_norm"]: r["player_key"] for r in table()}}))
        got = [leg.load_razzball_lists(d / "snapshot.json", s, d / "site.json")[:2] for s in ("standard", "half_ppr", "ppr")]
    out = [{**{r["player_key"]: r["reason"] for r in review if r.get("player_key")},
            **{r["player_key"]: "priced" for rows in resolved.values() for r in rows}} for resolved, review in got]
    assert out[0] == out[1] == out[2], out
    return out[0]


def bake_verdict(players: dict, key: int) -> str | None:
    row = next(p for p in players["players"] if p["player_key"] == key)
    assert not (row.get("rz_held") and row.get("rz_ppg")), row
    return "rz_held" if row.get("rz_held") else "priced" if row.get("rz_ppg") else None


class TheHoldOnACarriedNumber(unittest.TestCase):
    """razzball_outlier_reason judges a carried number against the day's own ESPN and CBS rates, as it does a listed one."""

    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(hold_on())   # off as shipped (JEG-2190)

    def day(self, day, key, yards, rows=None, games=None):
        """(bake, leg, the row's mark, whether the engine skips him) on the table as it stood on `day`."""
        snap, _ = build(at(day, rows, gone={key}) if day > "2026-12-24" else at(day, rows))
        doc = bake(snap, {GIBBS: (3000, None), GOFF: (500, None), RUDOLPH: (20000, None), key: (yards, games)})
        code = ("const V=require(process.argv[1]);process.stdout.write(JSON.stringify("
                "V.projectionHolds('razzball',JSON.parse(require('fs').readFileSync(0)))||[]))")
        held = json.loads(subprocess.run([_node(), "-e", code, str(REPO / "app/trade-value-chart/assets/value-model.js")],
                                         input=json.dumps(doc["players"]), capture_output=True, text=True, check=True).stdout)
        row = next(p for p in doc["players"] if p["player_key"] == key)
        return bake_verdict(doc, key), leg_verdicts(snap, doc).get(key), row.get("rz_carried_from"), key in held

    def test_held_while_listed_stays_held_until_he_is_unlisted(self):
        # Bucky Irving: listed 12-24 at 9.0 a game, ESPN near 17; Razzball then drops him.
        self.assertEqual(("rz_held", "rz_held", None, True), self.day("2026-12-24", IRVING, 5500))
        for day in ("2026-12-25", "2026-12-26", "2026-12-27"):
            with self.subTest(day):
                self.assertEqual(("rz_held", "rz_held", "2026-12-24", True), self.day(day, IRVING, 5500))
        # Day 4: on nobody's hold list and without a number, which is what the engine counts 0 (JEG-2081).
        self.assertEqual((None, None, None, False), self.day("2026-12-28", IRVING, 5500))

    def test_todays_rates_decide_not_those_of_his_last_listing(self):
        # Barkley: 6.7 a game on 12-23. ESPN near 7 then; near 15 or still 7 while he is carried.
        self.assertEqual(("priced", "priced", None, False), self.day("2026-12-23", BARKLEY, 2300))
        self.assertEqual(("rz_held", "rz_held", "2026-12-23", True), self.day("2026-12-24", BARKLEY, 5000))
        self.assertEqual(("priced", "priced", "2026-12-23", False), self.day("2026-12-24", BARKLEY, 2300))

    def test_the_same_number_gets_the_same_verdict_carried_or_listed(self):
        """Also when ESPN projects only some of his team's games, where the bake and the leg read different ESPN rates."""
        dropped, _ = build(at("2026-12-25", gone={IRVING}))
        listed = copy.deepcopy(dropped)
        self.assertEqual("2026-12-24", next(r for r in listed["rows"] if r["player_key"] == IRVING).pop("carried_from"))
        for yards, games in ((5500, None), (850, 2), (2500, None)):
            with self.subTest(yards=yards, games=games):
                got = []
                for snap in (dropped, listed):
                    doc = bake(snap, {GIBBS: (3000, None), IRVING: (yards, games)})
                    got.append((bake_verdict(doc, IRVING), leg_verdicts(snap, doc).get(IRVING)))
                self.assertEqual(got[0], got[1])

    def test_an_incomplete_last_row_is_never_a_number_and_no_older_row_stands_in(self):
        # Barkley's last row, 12-23, without one rate or with an unreadable one; 12-22 and 12-21 are complete.
        for bad in (None, "n/a"):
            rows = [dict(r, per_game_half_ppr=bad) if (r["player_key"], r["razzball_snapshot_date"]) == (BARKLEY, "2026-12-23")
                    else r for r in table()]
            with self.subTest(bad):
                snap, _ = build(rows)
                self.assertNotIn(BARKLEY, {r["player_key"] for r in snap["rows"]})
                self.assertEqual([("missing_or_non_numeric_per_game", BARKLEY)],
                                 [(r["reason"], r["player_key"]) for r in snap["review_rows"]])
                doc = bake(snap)
                self.assertEqual((None, None), (bake_verdict(doc, BARKLEY), leg_verdicts(snap, doc).get(BARKLEY)))


class SavedWeeks(unittest.TestCase):
    ROWS = table()

    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(hold_on())   # off as shipped (JEG-2190)

    def entries(self, rows) -> dict:
        self.fetch = fake_fetch(rows)      # it honors every filter, so the two Razzball reads don't overlap

        def get(name, params="", schema=None):
            return copy.deepcopy(self.fetch(name, params)) if name == "razzball_projections" else []
        with mock.patch.dict(sys.modules, {"sbclient": types.SimpleNamespace(get=get)}):
            _, snaps = history.fetch_supabase()
        return {e["snapshot_date"]: e for e in history.projection_entries_from_tables(snaps)}

    def same_as_the_import(self, rows, day) -> set[str]:
        """The players of `day`, after checking the import has the same ones on the same numbers."""
        got = self.entries(rows)[day]["ppg"]
        snap = build([r for r in rows if r["razzball_snapshot_date"] <= day])[0]
        self.assertEqual({str(r["player_key"]): [r["rz_std_ppg"], r["rz_half_ppr_ppg"], r["rz_ppr_ppg"]]
                          for r in snap["rows"]}, got)
        return set(got)

    def test_a_player_moved_to_a_new_id_is_saved_once(self):
        """JEG-2186. Barkley is listed on 12-23 as 313 and from 12-24 under a new ID."""
        new = 990313
        listed = next(r for r in self.ROWS if (r["player_key"], r["razzball_snapshot_date"]) == (BARKLEY, "2026-12-23"))
        moved = [dict(listed, id=f"m{d}", player_key=new, razzball_snapshot_date=d, source_content_date=d,
                      pulled_at=next(r["pulled_at"] for r in at(d) if r["razzball_snapshot_date"] == d), per_game_ppr=8.4)
                 for d in ("2026-12-24", "2026-12-26")]
        for day in ("2026-12-24", "2026-12-26"):
            with self.subTest(day):
                rows = at(day) + [r for r in moved if r["razzball_snapshot_date"] <= day]
                saved = self.same_as_the_import(rows, day)
                self.assertIn(str(new), saved)
                self.assertNotIn(str(BARKLEY), saved)

    def test_a_player_moved_between_two_saves_of_one_date_is_saved_once(self):
        # Ben VanSumeren's own rows (1155, then 4661), on a date the rule covers.
        rows = [dict(r, razzball_snapshot_date="2026-12-26", source_content_date="2026-12-26")
                for r in table(FX["rekeyed"]) if r["razzball_snapshot_date"] == "2026-10-08"]
        self.assertEqual({1155, 4661}, {r["player_key"] for r in rows})
        self.assertEqual({"4661"}, self.same_as_the_import(rows, "2026-12-26"))

    def test_a_player_dropped_between_two_saves_of_one_date_is_kept(self):
        # No new ID: Barkley is in the date's first save and missing from its newest.
        first = dict(next(r for r in self.ROWS if r["player_key"] == BARKLEY), id="f", pulled_at="2026-12-24T07:00:00Z",
                     razzball_snapshot_date="2026-12-24", source_content_date="2026-12-24")
        rows = [r for r in self.ROWS if r["player_key"] != BARKLEY] + [first]
        self.assertIn(str(BARKLEY), self.same_as_the_import(rows, "2026-12-24"))

    def test_every_page_of_both_reads_is_kept(self):
        """1,200 players on a date without the rule and on one with it: two pages in each read."""
        row = self.ROWS[0]
        rows = [dict(row, id=f"{d}-{k:05d}", player_key=k, player_norm=f"p {k}", razzball_snapshot_date=d,
                     source_content_date=d, pulled_at=d + "T20:00:00Z")
                for d in ("2026-12-19", "2026-12-26") for k in range(1, 1201)]
        entries = self.entries(rows)
        self.assertEqual({"2026-12-19": 1200, "2026-12-26": 1200}, {d: len(e["ppg"]) for d, e in entries.items()})
        pages = [c for c in self.fetch.calls if "id=gt." in c]
        self.assertEqual(["lt.2026-12-21", "gte.2026-12-21"],
                         [re.search(r"razzball_snapshot_date=([^&]+)", c).group(1) for c in pages])

    def test_two_players_with_one_name_are_both_saved(self):
        # Same name, other position: not one player under two IDs.
        rows = [dict(r, player_norm="same name", pos="RB" if r["player_key"] == BARKLEY else "WR")
                if r["player_key"] in (BARKLEY, BROWN) else r for r in self.ROWS]
        self.assertLessEqual({str(BARKLEY), str(BROWN)}, self.same_as_the_import(rows, "2026-12-24"))

    def test_names_are_read_only_for_the_days_the_rule_needs(self):
        self.entries(self.ROWS)
        first, second = self.fetch.calls
        self.assertIn("&razzball_snapshot_date=lt.2026-12-21&", first)
        self.assertNotIn("player_norm", first)
        self.assertIn("&razzball_snapshot_date=gte.2026-12-21&", second)
        self.assertIn(",player_norm,pos&", second)

    def test_the_table_path_carries_the_same_players_as_the_import(self):
        entries = self.entries(self.ROWS)
        self.assertEqual({str(r["player_key"]) for r in build(table())[0]["rows"]}, set(entries["2026-12-24"]["ppg"]))
        self.assertEqual([6.7, 7.3, 7.9], entries["2026-12-24"]["ppg"][str(BARKLEY)])
        self.assertEqual("2026-12-24T19:30:03Z", entries["2026-12-24"]["week_evidence"]["pulled_at"])

    def test_a_listed_player_never_gets_an_older_number(self):
        yesterday = [dict(r, id="x" + r["id"], razzball_snapshot_date="2026-12-23", source_content_date="2026-12-23",
                          pulled_at="2026-12-24T07:34:45Z", per_game_ppr=r["per_game_ppr"] + 2)
                     for r in self.ROWS if r["razzball_snapshot_date"] == "2026-12-24" and r["player_key"] != BROWN]
        self.assertEqual(4, len(yesterday))
        self.assertEqual(self.entries(self.ROWS)["2026-12-24"]["ppg"], self.entries(self.ROWS + yesterday)["2026-12-24"]["ppg"])

    def test_gone_on_the_fourth_day(self):
        later = [dict(r, id="y" + r["id"], razzball_snapshot_date=d, source_content_date=d, pulled_at=d + "T19:00:00Z")
                 for d in ("2026-12-26", "2026-12-27") for r in self.ROWS if r["razzball_snapshot_date"] == "2026-12-24"]
        entries = self.entries(self.ROWS + later)
        self.assertIn(str(BARKLEY), entries["2026-12-26"]["ppg"])
        self.assertNotIn(str(BARKLEY), entries["2026-12-27"]["ppg"])

    def test_an_incomplete_last_row_is_left_out(self):
        rows = [dict(r, per_game_ppr=None) if (r["player_key"], r["razzball_snapshot_date"]) == (BARKLEY, "2026-12-23")
                else r for r in self.ROWS]
        self.assertNotIn(str(BARKLEY), self.entries(rows)["2026-12-24"]["ppg"])

    def test_a_week_with_a_held_carried_player_says_held_until_he_is_unlisted(self):
        # Bucky Irving again. The entry's `held` is what a later week reads him from: skipped, not 0 (JEG-2100, JEG-2105).
        for day, held in (("2026-12-24", True), ("2026-12-27", True), ("2026-12-28", False)):
            with self.subTest(day):
                snap = build(at(day, gone={IRVING} if day > "2026-12-24" else ()))[0]
                doc = bake(snap, {GIBBS: (3000, None), GOFF: (500, None), IRVING: (5500, None)})
                week = next(e for e in history.projection_entries_from_players(doc, "t") if e["source"] == "razzball")
                self.assertEqual(held, IRVING in week["held"])
                self.assertNotIn(str(IRVING), week["ppg"])

    def test_dates_saved_before_the_rule_are_not_rederived(self):
        # Barion Brown was missing on 2026-12-22, and that week's kept versions were saved without him.
        self.assertNotIn(str(BROWN), self.entries(self.ROWS)["2026-12-22"]["ppg"])

    def test_a_dropped_player_shows_no_move_between_weeks(self):
        """Last week listed, this week carried on the same number: the saved entries are equal for him."""
        now = bake(build(table())[0])
        then = copy.deepcopy(now)
        then["meta"]["rz_snapshot"] = "2026-12-21"
        next(p for p in then["players"] if p["player_key"] == BARKLEY).pop("rz_carried_from")
        week = lambda doc: next(e for e in history.projection_entries_from_players(doc, "t") if e["source"] == "razzball")
        self.assertEqual((15, 16), (week(then)["week"], week(now)["week"]))
        self.assertEqual(week(then)["ppg"][str(BARKLEY)], week(now)["ppg"][str(BARKLEY)])
        self.assertEqual([RUDOLPH], week(now)["held"])     # held is still held, not unlisted


class TheChartAndThePulse(unittest.TestCase):
    """The real leg, section and pulse stage on the pinned gate data. Two players are dropped from its newest date:
    Trey McBride (last listed 2 days before) and one the hold rule keeps off the chart."""
    DAY, BEFORE = "2026-12-06", "2026-12-04"

    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(hold_on())   # off as shipped (JEG-2190)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.players = json.loads((PINNED / "players.json").read_text(encoding="utf-8"))
        cls.site = json.loads((PINNED / "comparison-sources-data.json").read_text(encoding="utf-8"))
        cls.site["sources"] = {k: cls.site["sources"][k] for k in ("espn", "cbsros", "razzball")}
        slug = {k: s for s, k in cls.site["player_keys"].items()}
        cls.slug = slug
        listed = [p for p in cls.players["players"] if p.get("rz_ppg") and p["player_key"] in slug]
        cls.held = next(p["player_key"] for p in listed if (p.get("espn_ppg") or {}).get("ppr", 0) > 12 and p["pos"] == "WR")
        cls.stored = []
        for p in listed:
            z, key = dict(p["rz_ppg"]), p["player_key"]
            if key == cls.held:
                z = {s: round(v * 0.3, 1) for s, v in z.items()}
            day = cls.BEFORE if key in (MCBRIDE, cls.held) else cls.DAY
            cls.stored.append({"id": f"{key:06d}", "player_key": key, "player_norm": slug[key], "pos": p["pos"],
                               "team": p.get("team"), "per_game_standard": z["standard"], "per_game_half_ppr": z["half_ppr"],
                               "per_game_ppr": z["ppr"], "razzball_snapshot_date": day, "source_content_date": day,
                               "pulled_at": day + "T19:30:00Z", "_written_at": day + "T19:30:00Z", "raw_stats": {},
                               "health": "", "games_reported": 6.0})
        with mock.patch.dict(NAMES, {p["player_key"]: p["name"] for p in listed}):
            cls.snapshot = build(cls.stored)[0]
        cls.chart = cls.chart_from(cls.snapshot, "with")
        cls.old_chart = cls.chart_from(dict(cls.snapshot, rows=[r for r in cls.snapshot["rows"] if not r.get("carried_from")]), "without")
        cls.old_chart["sources"]["razzball"].pop("carried")

    @classmethod
    def chart_from(cls, snapshot: dict, name: str) -> dict:
        root = Path(cls.tmp.name) / name
        root.mkdir()
        (root / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
        for scoring in ("standard", "half_ppr", "ppr"):
            doc = leg.build_leg(root / "snapshot.json", PINNED / "comparison-sources-data.json", scoring, 12, 0.15)
            (root / scoring).mkdir()
            (root / scoring / section.LEG_FILENAME).write_text(json.dumps(doc), encoding="utf-8")
        site = copy.deepcopy(cls.site)
        with mock.patch.object(section, "LEG_DIR", root):
            site["sources"]["razzball"] = section.section_from_leg(site, "u", ["standard_12", "half_12", "full_12"])
        return site

    def judge(self, chart: dict, stored: list[dict] | None = None, newest: str = DAY) -> dict:
        stored = self.stored if stored is None else stored

        class Store:
            def snapshot_rows(self, mod, snap):
                return [r for r in stored if r["razzball_snapshot_date"] == snap]

            def rows_before(self, mod, snap, listed):
                return [r for r in stored if r["razzball_snapshot_date"] < snap]

        class Ident:
            reg = None

            def __getattr__(self, _name):
                return lambda *a, **k: None
        store, day = Store(), newest
        rows = store.snapshot_rows(reader, day)
        newest_save = pulse.dedupe_snapshot(rows, reader)
        with mock.patch.object(pulse, "PLAYERS_FIXTURE", PINNED / "players.json"):
            return pulse.stage_projection_chart(
                "razzball", reader, chart, None, store, Ident(), datetime(2026, 12, 7, tzinfo=timezone.utc), day,
                newest_save, verified_keys={r["player_key"] for r in newest_save},   # stage 1: whom Razzball lists now
                latest_carried=pulse.carried_on(store, reader, day, rows))[0]

    def test_the_section_prices_and_dates_him(self):
        sec = self.chart["sources"]["razzball"]
        self.assertEqual({self.slug[MCBRIDE]: self.BEFORE}, sec["carried"])
        self.assertGreater(sec["combos"]["full_12"]["values"][self.slug[MCBRIDE]], 0)
        self.assertNotIn(self.slug[self.held], sec["combos"]["full_12"]["values"])

    def test_a_carried_player_is_not_a_fault(self):
        st = self.judge(self.chart)
        self.assertNotEqual("red", st["status"], st["summary"])
        self.assertEqual((0, 0, 0), tuple(st["counts"][k] for k in ("mismatched", "missing_on_chart", "extra_on_chart")))
        self.assertEqual(2, st["counts"]["carried"])
        self.assertGreaterEqual(st["counts"]["dropped_by_rule"], 1)

    def test_a_wrong_carried_number_is_red(self):
        chart = copy.deepcopy(self.chart)
        chart["sources"]["razzball"]["combos"]["full_12"]["native"][self.slug[MCBRIDE]] += 1
        self.assertEqual(("red", 1), (self.judge(chart)["status"], self.judge(chart)["counts"]["mismatched"]))

    def test_a_wrong_listed_number_is_still_red(self):
        chart = copy.deepcopy(self.chart)
        chart["sources"]["razzball"]["combos"]["full_12"]["native"][self.slug[GIBBS]] += 1
        self.assertEqual("red", self.judge(chart)["status"])

    def test_a_carried_player_the_chart_lost_is_red(self):
        chart = copy.deepcopy(self.chart)
        for combo in chart["sources"]["razzball"]["combos"].values():
            combo["native"].pop(self.slug[MCBRIDE])
        st = self.judge(chart)
        self.assertEqual(("red", 1), (st["status"], st["counts"]["missing_on_chart"]))

    def test_a_player_kept_past_3_days_is_red(self):
        stored = [dict(r, razzball_snapshot_date="2026-12-02") if r["player_key"] == MCBRIDE else r for r in self.stored]
        st = self.judge(self.chart, stored)
        self.assertEqual(("red", 1), (st["status"], st["counts"]["extra_on_chart"]))

    def test_a_chart_built_before_the_rule_is_not_red(self):
        st = self.judge(self.old_chart)
        self.assertNotEqual("red", st["status"], st["summary"])
        self.assertEqual(0, st["counts"]["missing_on_chart"])

    def test_a_whole_pulse_run_reads_the_days_before(self):
        reads = []

        class Sb:
            @staticmethod
            def get(name, params):
                return [{"razzball_snapshot_date": TheChartAndThePulse.DAY}] if name == "razzball_projections" else []

            @staticmethod
            def get_all(name, params):
                reads.append(params)
                return [r for r in TheChartAndThePulse.stored
                        if (r["razzball_snapshot_date"] == TheChartAndThePulse.DAY) == ("=lt." not in params)]
        store = pulse.SupabaseStore.__new__(pulse.SupabaseStore)
        store.sb = Sb
        ident = pulse.Identity.load([{"player_key": p["player_key"], "full_name": p["name"], "position": p["pos"]}
                                     for p in self.players["players"]])
        with mock.patch.object(pulse, "PLAYERS_FIXTURE", PINNED / "players.json"), \
                mock.patch.object(pulse, "read_projection_publisher", side_effect=RuntimeError("no network")):
            res, _ = pulse.check_projection("razzball", fetch=None, store=store, ident=ident, site_doc=self.chart, site_error=None,
                                            report=None, report_where="n/a", now=datetime(2026, 12, 7, tzinfo=timezone.utc))
        st = res["stages"]["stored_vs_chart"]
        self.assertNotEqual("red", st["status"], st["summary"])
        self.assertEqual(2, st["counts"]["carried"])
        self.assertEqual(2, len(reads))
        self.assertIn("razzball_snapshot_date=gte.2026-12-03&razzball_snapshot_date=lt.2026-12-06&player_key=not.in.(", reads[1])

    NEXT = "2026-12-07"

    def next_save(self, day=NEXT) -> list[dict]:
        """A later save with the same list: McBride, last listed 12-04, is still off it (day 3 on 12-07)."""
        return self.stored + [dict(r, id="n" + r["id"], razzball_snapshot_date=day, pulled_at=day + "T19:30:00Z",
                                   _written_at=day + "T19:30:00Z")
                              for r in self.stored if r["razzball_snapshot_date"] == self.DAY]

    def test_a_chart_a_save_behind_is_checked_with_its_own_dropped_players(self):
        st = self.judge(self.chart, self.next_save(), self.NEXT)
        self.assertEqual("green", st["status"], st["summary"])
        self.assertEqual((2, 0), (st["counts"]["carried"], st["counts"]["extra_on_chart"]))
        # The next save changes nothing: McBride and the held player are on their last numbers there too.
        self.assertIsNone(st["behind"])

    def test_a_chart_behind_owes_the_players_of_its_own_date(self):
        # On 12-08 McBride has run out, but the chart of 12-06 was right to have him.
        st = self.judge(self.chart, self.next_save("2026-12-08"), "2026-12-08")
        self.assertEqual("amber", st["status"], st["summary"])
        self.assertEqual((2, 0), (st["counts"]["carried"], st["counts"]["extra_on_chart"]))
        self.assertEqual((0, 0), (st["behind"]["changed_values"], st["behind"]["added"]))
        self.assertGreaterEqual(st["behind"]["dropped"], 1)

    def test_a_chart_a_save_behind_that_lost_a_dropped_player_is_red(self):
        chart = copy.deepcopy(self.chart)
        for combo in chart["sources"]["razzball"]["combos"].values():
            combo["native"].pop(self.slug[MCBRIDE])
        self.assertEqual("red", self.judge(chart, self.next_save(), self.NEXT)["status"])

    def test_dropped_by_a_later_save_of_the_same_day(self):
        """The chart was built at noon. A 15:00 save changed McBride's number and the 19:30 save dropped him, so nothing
        can check the number the chart has: amber, not red. A chart built after 19:30 has no such excuse."""
        stored = [dict(r, razzball_snapshot_date=self.DAY, pulled_at=self.DAY + "T15:00:00Z", per_game_ppr=r["per_game_ppr"] + 1)
                  if r["player_key"] == MCBRIDE else r for r in self.stored]
        for built, status in (("T12:00:00Z", "amber"), ("T20:00:00Z", "red")):
            with self.subTest(built):
                chart = copy.deepcopy(self.chart)
                chart["sources"]["razzball"].setdefault("lineage", {})["raw_built_at"] = self.DAY + built
                st = self.judge(chart, stored)
                self.assertEqual((status, 1), (st["status"], st["counts"]["mismatched"]), st["summary"])

    def test_a_re_save_does_not_excuse_a_player_dropped_on_an_earlier_day(self):
        chart = copy.deepcopy(self.chart)
        chart["sources"]["razzball"].setdefault("lineage", {})["raw_built_at"] = self.DAY + "T12:00:00Z"
        chart["sources"]["razzball"]["combos"]["full_12"]["native"][self.slug[MCBRIDE]] += 1
        self.assertEqual("red", self.judge(chart)["status"])

    def test_the_publisher_stage_sees_the_newest_save_only(self):
        rows = pulse.dedupe_snapshot([r for r in self.stored if r["razzball_snapshot_date"] == self.DAY], reader)
        self.assertNotIn(MCBRIDE, {r["player_key"] for r in rows})


class TheText(unittest.TestCase):
    LEARN = REPO / "app" / "next" / "learn" / "numbers"

    def node(self, code: str):
        out = subprocess.run([_node(), "-e", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(0, out.returncode, out.stderr[-1500:])
        return json.loads(out.stdout)

    def test_learn_dates_a_carried_number_and_no_other(self):
        engine = (self.LEARN / "learn-engine.js").read_text(encoding="utf-8")
        parts = re.search(r"^  function projectionParts\(.*?^  }$", engine, re.S | re.M).group(0)
        projects = re.search(r"^  function projects\(.*$", (self.LEARN / "numbers.js").read_text(encoding="utf-8"), re.M).group(0)
        got = self.node("const PROJECTIONS = ['espn', 'cbsros', 'razzball'];" + parts + projects + """
          const run = (row, earlier) => projectionParts(PROJECTIONS, [], PROJECTIONS, {espn: {adjusted: 2}, razzball: {adjusted: 1}}, row, earlier)
            .map((x) => x.state === 'value' ? projects(x, '7.90') : x.state);
          process.stdout.write(JSON.stringify([run({rz_carried_from: '2026-12-23'}, false), run({}, false), run({rz_carried_from: '2026-12-23'}, true)]));""")
        plain = [" projects 7.90 points a game", "zero", " projects 7.90 points a game"]
        self.assertEqual([[plain[0], "zero", " last projected this player on 2026-12-23, at 7.90 points a game"], plain, plain], got)

    def test_a_held_number_kept_after_the_drop_is_dated(self):
        held = {"player_key": RUDOLPH, "rz_held": "under 60%"}
        self.assertIn("Razzball projects this player, but we hold its number back", widget_reason(held, [RUDOLPH]))
        text = widget_reason({**held, "rz_carried_from": "2026-12-23"}, [RUDOLPH])
        self.assertIn("Razzball last projected this player on 2026-12-23, but we hold that number back", text)

    def test_the_pages_get_the_date(self):
        for name in ("product-data.js", "curve-widget.js"):
            src = (REPO / "app" / "trade-value-chart" / "assets" / name).read_text(encoding="utf-8")
            self.assertIn("rz_carried_from: player.rz_carried_from || null", src)


if __name__ == "__main__":
    unittest.main()
