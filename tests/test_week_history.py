"""Week history (docs/v2-design-notes.md "Back-end contract: history").

Three guards, each run against a simulated broken state as well as the real
one:

1. Schema + no-relabel (hermetic). Every committed data/history/week-<N>.json
   validates, and the validator refuses: a Week 4 file carrying Week 3 content
   (an entry moved between files, an entry relabelled, a pull whose content
   date is another week, a FantasyCalc pull made in a later week), a wrong
   fingerprint, a non-numeric native.
2. Append-only (hermetic). A frozen week keeps its entry when a different
   candidate for the same source and week arrives; the open week takes the
   newer one.
3. Δ recompute (browser, built dist/). With the reader at Full PPR, 12 teams,
   standard roster:
   * the engine's prior-week values for FantasyCalc (Week 4, the week before
     the Week 5 it serves) and CBS (Week 3, before its Week 4) equal an
     independent price of the saved natives: Indexed is the natives times one
     factor against the page's live anchor (JEG-482; tests/
     test_published_league_settings_engine.one_factor), player for player;
     the known player (Bijan Robinson) has
     a prior value equal to that independent price, and Δ = current - prior
     (Week 4 -> 5 FantasyCalc, Week 3 -> 4 CBS) is printed;
   * feeding each source's SERVED saved week back through getWeekValues
     reproduces the chart's current values exactly at a non-default setting
     (10 teams, Half PPR, an extra bench spot), so the accessor is the
     engine's own math and not a second model.
   Discrimination (test_delta_guard_fails_on_broken_states): the same checks
   fail when the Week 4 file is served relabelled as Week 3, when the
   accessor substitutes the served (current) natives for the saved week, and
   when getPriorWeek pairs the served week with itself.
   * JEG-714: every saved week in the index (not only the served/prior pair)
     loads through getWeekValues under its own label, and a published chart's
     week prices the store's natives for that week times one factor, so a
     mislabelled week file is caught whichever week the charts serve.

JEG-508 (docs/methodology.md "Value Pipeline", VP-6.4 / VP-8 / VP-10): a
saved week is one value-pipeline run on that week's inputs (same league,
included set and pie). The independent check of a chart's prior Indexed
values is now that they are the saved week's natives times ONE factor (the
factor is set against that week's blended DDF Value, which value_check
verifies against the Python reference); the anchor-based price, the ESPN
prior leg (espn_legs_for_week) and the ESPN/VORP/list-order mutations are
retired with the anchor and the two-tier leg.
"""
from __future__ import annotations

import contextlib
import copy
import functools
import http.server
import json
import socketserver
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import build_week_history as H  # noqa: E402
from tests._dist_server import engine_path  # noqa: E402
from tests._holds import with_pinned_holds, without_holds  # noqa: E402
from tests import _render_env  # noqa: E402
from tests._window_change import recorded  # noqa: E402
from tests._week_view import has_view, lagging_week, note_lagging  # noqa: E402


def setUpModule():
    # Build app/ and dist/ from the committed fixtures first, so the
    # test never reads a stale committed build (GAP-APP-ASSETS-LAG).
    _render_env.ensure_built()


HISTORY = ROOT / "data" / "history"
DIST = ROOT / "dist"
WIDGET = ROOT / "app" / "trade-value-chart" / "assets" / "curve-widget.js"
BIJAN = 217
DELTAS = {}  # source -> Bijan Robinson Δ at Full PPR / 12 (printed by the test)
PRIORS = {}  # series -> (the week before the one it serves, the engine's values for it), for reference_failures
BLANK_CHECKED = set()  # series with no week view, checked to be priced nowhere (stale_shown)
ZERO_ONLY = {}  # series -> players priced 0.0 on one side only (printed)
UNMATCHED = {}  # base source -> why its served inputs match no saved week (warned)
WEEK_STATE = {}  # the default week view the page resolved (JEG-1177; getWeekState)
FIXTURE_ASSET = "assets/comparison-sources-data.json"


def _fixture_today(fixture=None):
    """A date in the content week of the served data.  Tests pin
    window.TRADE_VALUE_TODAY to this so the page's content-week clock matches
    the data it serves -- otherwise the real clock (or a built_at that lands
    in a newer week than the data) breaks eligibility (JEG-675, JEG-787,
    JEG-791).

    When the chain builds in week N+1 but the published charts are still week
    N, built_at is in week N+1 while the data is week N.  The pin must be in
    the data's own week so the page never claims a newer week than exists."""
    from nfl_week import content_week_start, section_content_week, content_week
    from datetime import date as _date
    if fixture is None:
        fixture = json.loads((DIST / FIXTURE_ASSET).read_text(encoding="utf-8"))
    built_at = fixture["built_at"][:10]
    # The data's content week is the max content week of the fixture's source
    # sections (what the page would label each source).
    data_weeks = [w for s in (fixture.get("sources") or {}).values()
                  if (w := section_content_week(s)) is not None]
    if not data_weeks:
        return built_at
    data_week = max(data_weeks)
    build_week = content_week(_date.fromisoformat(built_at))
    if build_week <= data_week:
        return built_at  # built_at is in (or before) the data's week: use it
    # built_at is in a newer week: pin to the last day of the data's week
    # (the Monday before the next Tuesday flip).
    next_week_start = content_week_start(data_week + 1)
    return (next_week_start - __import__("datetime").timedelta(days=1)).isoformat()


def index_problems(index, docs):
    """Where the history index disagrees with the saved week files."""
    problems = []
    saved = {str(w): sorted(d["sources"]) for w, d in docs.items()}
    listed = {w: sorted(d["sources"]) for w, d in index["weeks"].items()}
    if listed != saved:
        problems.append(f"index lists {listed}, the saved weeks hold {saved}")
    want = H.window_changes(docs, index["served"])
    if (index.get("window_changes") or {}) != want:
        problems.append(f"index records window changes {index.get('window_changes')}, the saved weeks give {want}")
    return problems


def _week(n):
    return json.loads((HISTORY / f"week-{n}.json").read_text(encoding="utf-8"))


class WeekFileSchemaTest(unittest.TestCase):
    def test_committed_weeks_validate(self):
        docs = H.load_weeks(HISTORY)
        self.assertTrue({2, 3, 4, 5} <= set(docs), sorted(docs))
        for week in (3, 4):
            self.assertTrue(docs[week]["frozen"], f"week {week} should be frozen")
            for source in ("usatoday", "fantasycalc", "fantasypros", "cbs"):
                entry = docs[week]["sources"][source]
                self.assertTrue(entry["complete"], f"{source} week {week} incomplete")
                self.assertEqual(set(entry["natives"]), set(H.SCORINGS))

    def test_week_four_file_cannot_carry_week_three(self):
        w3, w4 = _week(3), _week(4)
        H.validate_week_doc(w4, 4)
        # Week 3 FantasyCalc content placed in the Week 4 file.
        moved = copy.deepcopy(w4)
        moved["sources"]["fantasycalc"] = copy.deepcopy(w3["sources"]["fantasycalc"])
        with self.assertRaises(H.HistoryError):
            H.validate_week_doc(moved, 4)
        # The same content relabelled week 4.
        moved["sources"]["fantasycalc"]["week"] = 4
        with self.assertRaises(H.HistoryError):
            H.validate_week_doc(moved, 4)
        # USA Today's content date moved into Week 3 under a Week 4 label.
        relabel = copy.deepcopy(w4)
        relabel["sources"]["usatoday"]["week_evidence"]["content_date"] = "2026-09-23"
        with self.assertRaises(H.HistoryError):
            H.validate_week_doc(relabel, 4)
        # A whole Week 3 document saved as week-4.json.
        with self.assertRaises(H.HistoryError):
            H.validate_week_doc(w3, 4)

    def test_rows_are_dated_by_content_not_label(self):
        base = {"season": 2026, "scoring": "full", "player_key": 217, "native_value": 70.0,
                "bake_id": None}
        ok = [dict(base, source="usatoday", week=3, source_content_date="2026-09-23",
                   pulled_at="2026-10-01 00:00:00+00")]
        self.assertEqual(H.published_entries_from_rows(ok)[0]["week"], 3)
        wrong = [dict(base, source="usatoday", week=4, source_content_date="2026-09-23",
                      pulled_at="2026-10-01 00:00:00+00")]
        with self.assertRaises(H.HistoryError):
            H.published_entries_from_rows(wrong)
        late_fc = [dict(base, source="fantasycalc", week=4, source_content_date=None,
                        pulled_at="2026-10-06 14:20:24+00")]
        with self.assertRaises(H.HistoryError):
            H.published_entries_from_rows(late_fc)
        early_cbs = [dict(base, source="cbs", week=4, source_content_date=None,
                          pulled_at="2026-09-25 22:23:54+00")]
        with self.assertRaises(H.HistoryError):
            H.published_entries_from_rows(early_cbs)

    def test_fingerprint_and_values_are_checked(self):
        w4 = _week(4)
        tampered = copy.deepcopy(w4)
        cells = tampered["sources"]["cbs"]["natives"]["ppr"]
        first = next(iter(cells))
        cells[first] = cells[first] + 1
        with self.assertRaises(H.HistoryError):
            H.validate_week_doc(tampered, 4)
        bad = copy.deepcopy(w4)
        bad["sources"]["cbs"]["natives"]["ppr"][first] = "9"
        bad["sources"]["cbs"]["fingerprint"] = "x"
        with self.assertRaises(H.HistoryError):
            H.validate_week_doc(bad, 4)

    def test_served_copy_matches_store(self):
        served = DIST / "assets" / "history"
        if not served.exists():
            raise _render_env.unavailable("dist/ not built")
        for path in HISTORY.glob("week-*.json"):
            self.assertEqual((served / path.name).read_bytes(), path.read_bytes(), path.name)
        index = json.loads((served / "index.json").read_text(encoding="utf-8"))
        fixture = json.loads((ROOT / "data/fixtures/current/comparison-sources-data.json").read_text(encoding="utf-8"))
        self.assertEqual(index["fixture_built_at"], fixture["built_at"])

    def test_index_lists_every_saved_week_source_and_window_change(self):
        """JEG-2109: a saved week or source the index leaves out shows as no history, and a wrong window_changes hides a
        real change or shows the change of window as player movement."""
        path = DIST / "assets" / "history" / "index.json"
        if not path.exists():
            raise _render_env.unavailable("dist/ not built")
        index, docs = json.loads(path.read_text(encoding="utf-8")), H.load_weeks(HISTORY)
        # A new week can open with one trade chart alone (Week 13 of 2026, from 2026-11-30 23:33 Central).
        chart_only = str(max(docs) + 1)
        chart_docs = {**docs, int(chart_only): {"sources": {"fantasycalc": {}}}}
        chart_index = {**index, "weeks": {**index["weeks"], chart_only: {"sources": {"fantasycalc": {}}}}}
        for state, (index, docs) in {"as saved": (index, docs), "a new week with one chart": (chart_index, chart_docs)}.items():
            before, week = sorted(docs)[-2:]
            source = next(iter(docs[week]["sources"]))
            without = copy.deepcopy(index)
            del without["weeks"][str(week)]["sources"][source]
            wrong = {**(index.get("window_changes") or {}), str(week): {source: {"from": 1, "to": 2}}}
            with self.subTest(state):
                self.assertEqual(index_problems(index, docs), [])
            for name, broken in {
                    "a week": {**index, "weeks": {w: d for w, d in index["weeks"].items() if w != str(before)}},
                    "a source": without,
                    "a change that did not happen": {**index, "window_changes": wrong}}.items():
                with self.subTest(state, broken=name):
                    self.assertEqual(len(index_problems(broken, docs)), 1)
        # The windows end differently and nothing is recorded, on whatever the live weeks hold.
        ends = {15: "15-18", 16: "16-17"}
        two = {w: {"sources": {"espn": {"weeks_covered": c}}} for w, c in ends.items()}
        none = {"weeks": {str(w): {"sources": {"espn": {}}} for w in two}, "served": {}, "window_changes": {}}
        self.assertEqual(len(index_problems(none, two)), 1)
        self.assertEqual(index_problems({**none, "window_changes": {"16": {"espn": {"from": 18, "to": 17}}}}, two), [])


class AppendOnlyTest(unittest.TestCase):
    def _candidate(self, week, value, pulled):
        return {"source": "fantasycalc", "kind": "published_chart", "week": week,
                "week_evidence": {"rule": "week_column_pull", "week_column": week, "pulled_at": pulled},
                "origin": "test", "pulled_at": pulled, "bake_ids": [], "complete": True,
                "natives": {s: {"217": value} for s in H.SCORINGS}, "sort_key": [pulled, 1]}

    def test_frozen_week_keeps_its_entry(self):
        docs = H.merge({}, [self._candidate(4, 100.0, "2026-10-01 00:00:00+00")], content_week=5, log=lambda *_: None)
        self.assertTrue(docs[4]["frozen"])
        before = docs[4]["sources"]["fantasycalc"]["fingerprint"]
        docs = H.merge(docs, [self._candidate(4, 999.0, "2026-10-05 00:00:00+00")], content_week=5, log=lambda *_: None)
        self.assertEqual(docs[4]["sources"]["fantasycalc"]["fingerprint"], before)
        self.assertEqual(docs[4]["sources"]["fantasycalc"]["natives"]["ppr"]["217"], 100.0)
        H.validate_week_doc(docs[4], 4)

    def _projection(self, values, snapshot="2026-10-02"):
        return H.projection_entry("cbsros", {"217": values}, snapshot, "test", "players.json")

    def test_frozen_projection_rebases_only_to_finer_same_content(self):
        quiet = lambda *_: None
        docs = H.merge({}, [self._projection([17.53, 19.67, 21.81])], content_week=5, log=quiet)
        self.assertTrue(docs[4]["frozen"])
        # The same 10-02 content at bake_players' finer precision replaces it,
        # so the served week stays matched after a precision change.
        docs = H.merge(docs, [self._projection([17.529, 19.671, 21.814])], content_week=5, log=quiet)
        self.assertEqual(docs[4]["sources"]["cbsros"]["ppg"]["217"], [17.529, 19.671, 21.814])
        # Different content (a value that does not round to the saved one, or
        # another snapshot date) never replaces a frozen entry.
        for cand in (self._projection([17.6011, 19.671, 21.814]),
                     self._projection([17.5291, 19.6711, 21.8141], snapshot="2026-10-01")):
            before = copy.deepcopy(docs[4]["sources"]["cbsros"])
            docs = H.merge(docs, [cand], content_week=5, log=quiet)
            self.assertEqual(docs[4]["sources"]["cbsros"]["ppg"], before["ppg"])
        # Coarser values are not "finer".
        docs = H.merge(docs, [self._projection([17.53, 19.67, 21.81])], content_week=5, log=quiet)
        self.assertEqual(docs[4]["sources"]["cbsros"]["ppg"]["217"], [17.529, 19.671, 21.814])
        H.validate_week_doc(docs[4], 4)

    def test_open_week_takes_the_newer_pull(self):
        docs = H.merge({}, [self._candidate(5, 100.0, "2026-10-06 00:00:00+00")], content_week=5, log=lambda *_: None)
        self.assertFalse(docs[5]["frozen"])
        docs = H.merge(docs, [self._candidate(5, 120.0, "2026-10-07 00:00:00+00")], content_week=5, log=lambda *_: None)
        self.assertEqual(docs[5]["sources"]["fantasycalc"]["natives"]["ppr"]["217"], 120.0)
        docs = H.merge(docs, [self._candidate(5, 90.0, "2026-10-05 00:00:00+00")], content_week=5, log=lambda *_: None)
        self.assertEqual(docs[5]["sources"]["fantasycalc"]["natives"]["ppr"]["217"], 120.0)


class WeekSnapshotRuleTest(unittest.TestCase):
    """The week-over-week rule (docs/v2-design-notes.md "Which snapshot is a
    source's week") and HISTORY-WEEK-CAPTURE: one snapshot per source and
    week, every other version kept, never lost."""
    quiet = staticmethod(lambda *_: None)

    def _chart(self, source, week, value, pulled, content_date=None):
        if content_date:
            ev = {"rule": "content_date", "content_date": content_date, "week_column": week, "pulled_at": pulled}
        elif source == "cbs":
            ev = {"rule": "week_column_article", "week_column": week, "pulled_at": pulled}
        else:
            ev = {"rule": "week_column_pull", "week_column": week, "pulled_at": pulled}
        return {"source": source, "kind": "published_chart", "week": week, "week_evidence": ev,
                "origin": f"test {pulled}", "pulled_at": pulled, "bake_ids": [], "complete": True,
                "natives": {s: {"217": value} for s in H.SCORINGS}, "sort_key": [pulled, 1]}

    def test_fantasycalc_takes_the_first_pull_after_the_tuesday_cut(self):
        # Week 5 cut = Tue 2026-10-06 12:00 UTC. Hourly pulls around it, in any order.
        pulls = ["2026-10-06 03:00:00+00", "2026-10-06 11:59:00+00", "2026-10-06 12:05:00+00",
                 "2026-10-06 13:00:00+00", "2026-10-08 09:00:00+00"]
        for order in (pulls, list(reversed(pulls))):
            sup = {}
            docs = H.merge({}, [self._chart("fantasycalc", 5, 100.0 + i, p) for i, p in
                                enumerate(order)], content_week=5, log=self.quiet, superseded=sup)
            entry = docs[5]["sources"]["fantasycalc"]
            self.assertEqual(entry["pulled_at"], "2026-10-06 12:05:00+00")
            self.assertEqual(entry["cut"], "after")
            self.assertEqual(len(sup[5]["versions"]["fantasycalc"]), 4)  # the rest are kept
        # No pull after the cut in the week: the week's latest, flagged.
        docs = H.merge({}, [self._chart("fantasycalc", 5, 1.0, "2026-10-06 03:00:00+00"),
                            self._chart("fantasycalc", 5, 2.0, "2026-10-06 11:00:00+00")],
                       content_week=5, log=self.quiet)
        self.assertEqual(docs[5]["sources"]["fantasycalc"]["pulled_at"], "2026-10-06 11:00:00+00")
        self.assertEqual(docs[5]["sources"]["fantasycalc"]["cut"], "missed")

    def test_article_revision_keeps_both_and_frozen_week_never_swaps(self):
        sup = {}
        first = self._chart("usatoday", 4, 66.0, "2026-09-29 00:00:00+00", "2026-09-29")
        revised = self._chart("usatoday", 4, 68.0, "2026-10-02 00:00:00+00", "2026-09-29")
        docs = H.merge({}, [first], content_week=4, log=self.quiet, superseded=sup)
        docs = H.merge(docs, [revised], content_week=4, log=self.quiet, superseded=sup)
        self.assertEqual(docs[4]["sources"]["usatoday"]["natives"]["ppr"]["217"], 68.0)  # latest revision
        self.assertEqual([v["natives"]["ppr"]["217"] for v in sup[4]["versions"]["usatoday"]], [66.0])
        # Week 5 opens and the first capture freezes week 4; a Week-4 revision
        # saved after that is kept, not swapped in.
        docs = H.merge(docs, [], content_week=5, log=self.quiet, superseded=sup)
        late = self._chart("usatoday", 4, 70.0, "2026-10-07 00:00:00+00", "2026-09-29")
        docs = H.merge(docs, [late], content_week=5, log=self.quiet, superseded=sup)
        self.assertTrue(docs[4]["frozen"])
        self.assertEqual(docs[4]["sources"]["usatoday"]["natives"]["ppr"]["217"], 68.0)
        self.assertEqual(sorted(v["natives"]["ppr"]["217"] for v in sup[4]["versions"]["usatoday"]), [66.0, 70.0])
        # Superseded files go through the same no-relabel guard.
        with tempfile.TemporaryDirectory() as tmp:
            H.write_superseded(sup, Path(tmp))
            self.assertEqual(set(H.load_superseded(Path(tmp))), {4})
            self.assertEqual(sorted(p.name for p in Path(tmp).glob("week-*.json")), [])  # not served
            bad = json.loads((Path(tmp) / "superseded" / "week-4.json").read_text(encoding="utf-8"))
            bad["versions"]["usatoday"][0]["week_evidence"]["content_date"] = "2026-09-23"
            with self.assertRaises(H.HistoryError):
                H.validate_superseded_doc(bad, 4)

    def test_every_bake_is_a_version_and_overwrite_leftovers_are_not(self):
        base = {"season": 2026, "scoring": "ppr", "source_content_date": "2026-09-29", "week": 4,
                "source": "usatoday"}
        rows = [dict(base, player_key=217, native_value=66.0, pulled_at="2026-09-29 00:00:00+00", bake_id="b1"),
                dict(base, player_key=1, native_value=5.0, pulled_at="2026-09-29 00:00:00+00", bake_id="b1"),
                dict(base, player_key=217, native_value=68.0, pulled_at="2026-10-02 00:00:00+00", bake_id="b2"),
                # b2 overwritten in place on 10-03: player 1 dropped, left behind at 10-02.
                dict(base, player_key=1, native_value=4.0, pulled_at="2026-10-02 00:00:00+00", bake_id="b3"),
                dict(base, player_key=217, native_value=69.0, pulled_at="2026-10-03 00:00:00+00", bake_id="b3")]
        entries = H.published_entries_from_rows(rows)
        got = sorted((e["bake_ids"][0], sorted(e["natives"]["ppr"].items())) for e in entries)
        self.assertEqual(got, [("b1", [("1", 5.0), ("217", 66.0)]), ("b2", [("217", 68.0)]),
                               ("b3", [("217", 69.0)])])

    def test_cbs_rows_before_and_after_the_bake_migration_are_one_version(self):
        # Before cbs_bakes_source_urls_20261008: bake_id NULL and the week
        # overwritten in place (leftover rows keep the older pulled_at). After
        # it: the same rows labelled cbswk5_legacy. Same content either way.
        base = {"season": 2026, "scoring": "ppr", "source_content_date": None, "week": 5, "source": "cbs"}
        rows = [dict(base, player_key=217, native_value=47.0, pulled_at="2026-10-08T11:36:55+00:00"),
                dict(base, player_key=1, native_value=3.0, pulled_at="2026-10-08T11:36:55+00:00"),
                dict(base, player_key=9, native_value=1.0, pulled_at="2026-10-06T11:00:00+00:00")]  # leftover
        before = H.published_entries_from_rows([dict(r, bake_id=None) for r in rows])
        after = H.published_entries_from_rows([dict(r, bake_id="cbswk5_legacy") for r in rows])
        self.assertEqual(len(before), 1)
        self.assertEqual(sorted(before[0]["natives"]["ppr"]), ["1", "217"])
        self.assertEqual(H.fingerprint(before[0]), H.fingerprint(after[0]))

    def test_served_match_ignores_players_outside_the_page_universe(self):
        # CBS Week 5 (2026-10-08) saved Tyreek Hill (3081), whom the page's
        # universe lacks; the served section is the same content without him.
        saved = self._chart("cbs", 5, 47.0, "2026-10-08 11:36:55+00")
        for sc in H.SCORINGS:
            saved["natives"][sc]["3081"] = 7.0
        docs = H.merge({}, [saved], content_week=5, log=self.quiet)
        fixture = {"player_keys": {"bijan": 217}, "sources": {"cbs": {"week_designated": "Week 5", "combos": {
            c: {"native": {"bijan": 47.0}} for c in H.FIXTURE_COMBO.values()}}}}
        index = H.build_index(docs, fixture, {"players": [], "meta": {}}, 5)
        self.assertEqual(index["served"]["cbs"]["week"], 5)
        # A real difference among universe players still matches nothing.
        fixture["sources"]["cbs"]["combos"]["full_12"]["native"]["bijan"] = 46.0
        self.assertIsNone(H.build_index(docs, fixture, {"players": [], "meta": {}}, 5)["served"]["cbs"]["week"])

    def _held_cbs(self):
        """Chain run 37877126939 (2026-10-09): the CBS candidate was held
        (review hold), so the page kept the last promoted Week 5 section,
        built when Tyreek Hill (3081) was outside the universe. The same run
        added him to player_keys, so the saved Week 5 now prices a universe
        player the kept section does not carry."""
        saved = self._chart("cbs", 5, 47.0, "2026-10-08 11:36:55+00")
        for sc in H.SCORINGS:
            saved["natives"][sc]["3081"] = 7.0
        docs = H.merge({}, [saved], content_week=5, log=self.quiet)
        fixture = {"player_keys": {"bijan": 217, "tyreek hill": 3081},
                   "sources": {"cbs": {"week_designated": "Week 5", "combos": {
                       c: {"native": {"bijan": 47.0}} for c in H.FIXTURE_COMBO.values()}}}}
        return docs, fixture

    def test_held_section_built_on_an_older_universe_serves_its_kept_week(self):
        docs, fixture = self._held_cbs()
        index = H.build_index(docs, fixture, {"players": [], "meta": {}}, 5)
        rec = index["served"]["cbs"]
        self.assertEqual(rec["week"], 5, rec.get("reason"))
        self.assertEqual(rec["version"], "superseded")  # not the snapshot as saved
        self.assertEqual(rec["served_from"]["dropped_players"], ["3081"])
        self.assertIn("does not carry", rec["note"])
        # make sync serves exactly the kept section's content as "this week".
        with tempfile.TemporaryDirectory() as tmp:
            served = H.write_served_versions(index, {}, Path(tmp) / "served.json", docs)
        entry = served["sources"]["cbs"]
        self.assertEqual(entry["fingerprint"], rec["entry_fingerprint"])
        self.assertEqual(entry["week"], 5)
        for sc in H.SCORINGS:
            self.assertEqual(entry["natives"][sc], {"217": 47.0})
        H.validate_week_doc({"schema": H.SCHEMA, "season": H.SEASON, "week": 5, "frozen": True,
                             "sources": {"cbs": entry}}, 5)

    def test_held_section_with_a_different_value_still_matches_nothing(self):
        docs, fixture = self._held_cbs()
        fixture["sources"]["cbs"]["combos"]["full_12"]["native"]["bijan"] = 46.0
        rec = H.build_index(docs, fixture, {"players": [], "meta": {}}, 5)["served"]["cbs"]
        self.assertIsNone(rec["week"])
        # A served player the saved week lacks is not a subset either.
        docs, fixture = self._held_cbs()
        fixture["player_keys"]["new guy"] = 9999
        for cell in fixture["sources"]["cbs"]["combos"].values():
            cell["native"]["new guy"] = 3.0
        self.assertIsNone(H.build_index(docs, fixture, {"players": [], "meta": {}}, 5)["served"]["cbs"]["week"])

    def test_gate_warns_on_an_unmatched_source_instead_of_crashing(self):
        index = {"served": {"cbs": {"week": None, "reason": "the served inputs match no saved week"},
                            "espn": {"week": 5}}}
        unmatched = {}
        self.assertIsNone(served_week(index, "cbs_adjusted", unmatched))
        self.assertEqual(served_week(index, "espn_vorp", unmatched), 5)
        self.assertEqual(list(unmatched), ["cbs"])
        self.assertIn("match no saved week", unmatched["cbs"])

    def test_two_qb_rows_in_the_same_bake_are_ignored(self):
        # FantasyCalc saves qb_slots=2 rows in the same bake (superflex
        # publisher values); history is the 1-QB natives only.
        base = {"season": 2026, "scoring": "ppr", "source_content_date": None, "week": 5,
                "source": "fantasycalc", "bake_id": "fcwk5_2026-10-08t1259_v1",
                "pulled_at": "2026-10-08T12:59:15+00:00", "league_teams": 12}
        rows = [dict(base, player_key=217, native_value=9000.0, qb_slots=1),
                dict(base, player_key=217, native_value=7000.0, qb_slots=2),
                dict(base, player_key=1, native_value=500.0, qb_slots=2)]
        [entry] = H.published_entries_from_rows(rows)
        self.assertEqual(entry["natives"]["ppr"], {"217": 9000.0})

    def test_served_superseded_version_is_served_for_its_week(self):
        # The chart serves a FantasyCalc pull newer than the week's Tuesday
        # cut: the index names it and make sync serves it (served.json), so
        # "this week" is exactly what the chart shows.
        sup = {}
        cut = self._chart("fantasycalc", 5, 100.0, "2026-10-06 14:20:24+00")
        newer = self._chart("fantasycalc", 5, 104.0, "2026-10-08 12:59:15+00")
        docs = H.merge({}, [cut, newer], content_week=5, log=self.quiet, superseded=sup)
        self.assertEqual(docs[5]["sources"]["fantasycalc"]["natives"]["ppr"]["217"], 100.0)
        fixture = {"player_keys": {"bijan": 217}, "sources": {"fantasycalc": {"week_designated": "Week 5", "combos": {
            c: {"native": {"bijan": 104.0}} for c in H.FIXTURE_COMBO.values()}}}}
        index = H.build_index(docs, fixture, {"players": [], "meta": {}}, 5, sup)
        rec = index["served"]["fantasycalc"]
        self.assertEqual((rec["week"], rec["version"]), (5, "superseded"))
        with tempfile.TemporaryDirectory() as tmp:
            served = H.write_served_versions(index, sup, Path(tmp) / "served.json")
        self.assertEqual(served["sources"]["fantasycalc"]["natives"]["ppr"]["217"], 104.0)

    def test_timestamp_formats_compare_as_times(self):
        # The base tables return ISO 'T' timestamps, the old view a space: a
        # raw string compare ranks any 'T' stamp above any same-day space one.
        later = self._chart("usatoday", 5, 62.0, "2026-10-07 21:00:00+00", "2026-10-06")
        earlier = self._chart("usatoday", 5, 60.0, "2026-10-07T09:00:00+00:00", "2026-10-06")
        docs = H.merge({}, [later, earlier], content_week=5, log=self.quiet)
        self.assertEqual(docs[5]["sources"]["usatoday"]["natives"]["ppr"]["217"], 62.0)

    def test_index_matches_a_served_superseded_version(self):
        sup = {}
        older = self._chart("usatoday", 5, 60.0, "2026-10-06 00:00:00+00", "2026-10-06")
        newer = self._chart("usatoday", 5, 62.0, "2026-10-07 00:00:00+00", "2026-10-06")
        docs = H.merge({}, [older, newer], content_week=5, log=self.quiet, superseded=sup)
        fixture = {"player_keys": {"bijan": 217}, "sources": {"usatoday": {"week_designated": "Week 5", "combos": {
            c: {"native": {"bijan": 60.0}} for c in H.FIXTURE_COMBO.values()}}}}
        index = H.build_index(docs, fixture, {"players": [], "meta": {}}, 5, sup)
        self.assertEqual(index["served"]["usatoday"]["week"], 5)
        self.assertEqual(index["served"]["usatoday"]["version"], "superseded")
        # Without the kept versions (the old behaviour) the served week is lost.
        self.assertIsNone(H.build_index(docs, fixture, {"players": [], "meta": {}}, 5)["served"]["usatoday"]["week"])


class ChainCaptureOrderTest(unittest.TestCase):
    def test_history_is_captured_after_promotion_and_before_the_commit(self):
        # 2026-10-08: CBS Week 5 promoted at 12:11 while the only capture ran
        # before the chain, so the committed index was built against the old
        # fixture. A capture after the chain step must exist.
        text = (ROOT / ".github/workflows/rebuild-chain.yml").read_text(encoding="utf-8")
        names = [line.split("- name:", 1)[1].strip() for line in text.splitlines() if "- name:" in line]
        chain = names.index("Rebuild comparison chain (if fixture stale)")
        commit = names.index("Commit and push if changed")
        after = [i for i, n in enumerate(names) if n.startswith("Capture week history") and chain < i < commit]
        self.assertTrue(after, "no week-history capture between the chain and the commit")


class EspnLegsRetiredTest(unittest.TestCase):
    """GAP-508-DEAD-BAKES (JEG-539): assets/history/espn-legs.json, the prior
    ESPN two-tier legs rebuilt at `make sync`, has no reader since JEG-508
    (the page prices a saved ESPN week from its saved espn_ppg through the
    value pipeline). The bake and its writer are retired."""

    def test_week_history_has_no_espn_leg_writer(self):
        self.assertFalse(hasattr(H, "espn_legs_for_week"))
        self.assertFalse(hasattr(H, "write_espn_legs"))

    def test_sync_does_not_write_espn_legs(self):
        text = (ROOT / "pipelines/sync_dashboard_artifacts.py").read_text(encoding="utf-8")
        self.assertNotIn("espn-legs", text)
        self.assertNotIn("write_espn_legs", text)

    def test_no_page_asset_reads_espn_legs(self):
        assets = ROOT / "app/trade-value-chart"
        readers = [str(p.relative_to(ROOT)) for p in [*assets.glob("assets/*.js"), assets / "index.html"]
                   if "espn-legs" in p.read_text(encoding="utf-8")]
        self.assertEqual(readers, [])


# ------------------------------------------------------------------ browser

READY = "() => window.TradeValueCurveControls && window.TradeValueCurveControls.isReady()"
# JEG-1177: every check runs in the week view of the week the series serves
# (setWeek; null = the default view). During a transition a lagging source is
# priced only in its own week's view, never against the other week's blend.
SET_WEEK = "(c, week) => { if (c.setWeek) c.setWeek(week); }"
PRIOR = """async ([keys, week]) => {
  const c = window.TradeValueCurveControls;
  (""" + SET_WEEK + """)(c, week);
  c.setScoring('ppr'); c.setTeams(12);
  const out = {};
  for (const k of keys) {
    const prior = await c.getPriorWeek(k);
    const row = c.getAllRows().find(r => r.player_key === 217);
    out[k] = {prior, current: row ? row.values[k] : null};
  }
  return out;
}"""
SELF = """async ([keys, week]) => {
  const c = window.TradeValueCurveControls;
  (""" + SET_WEEK + """)(c, week);
  // One extra bench spot over the saved setup, however many week groups run.
  if (window.__selfBench === undefined) window.__selfBench = c.getRosterShape().BENCH + 1;
  c.setScoring('half'); c.setTeams(10); c.setRosterSpot('BENCH', window.__selfBench);
  const index = await (await fetch('assets/history/index.json')).json();
  const rows = c.getAllRows();
  const base = k => k.endsWith('_vorp') ? k.slice(0, -5) : k.endsWith('_adjusted') ? k.replace(/_adjusted$/, '') : k;
  const out = {};
  for (const k of keys) {
    const week = index.served[base(k)].week;
    const r = await c.getWeekValues(k, week);
    const errors = [], zeroOnly = [];
    if (!r.available) { out[k] = {errors: [`week ${week}: ${r.reason}`], zeroOnly}; continue; }
    let compared = 0;
    rows.forEach(row => {
      const v = row.values[k];
      const p = r.values[row.player_key];
      if (v == null && p == null) return;
      compared += 1;
      if (v != null && p != null && Math.abs(v - p) <= 1e-9) return;
      // ESPN only: a player one side prices at 0.0 and the other lacks is the
      // leg/players.json identity edge (reported, GAP-ESPN-LEG-STATUS-EDGE).
      if (k === 'espn' && (v == null ? p : v) === 0) { zeroOnly.push(row.name); return; }
      // JEG-479 row rules (Jeremy 2026-10-08/09): the row shows 0 for a player
      // below a fully loaded chart's floor whom the saved week does not price,
      // and blanks an identity-fallback adjustment cell the week still prices.
      // The history accessor returns the saved week as priced.
      const chartSeries = ['usatoday', 'fantasycalc', 'fantasypros', 'cbs'].includes(base(k));
      if (chartSeries && v === 0 && p == null) return;
      const why = (row.missingReasons || {})[k] || '';
      if (chartSeries && v == null && (why.startsWith('Not enough players') || why.startsWith('Adjustment fit refused'))) return;
      errors.push(`${row.name}: chart ${v}, week ${week} ${p}`);
    });
    if (!compared) errors.push('no player compared');
    out[k] = {errors, zeroOnly};
  }
  return out;
}"""
# JEG-479 "Build prior week": the charts' VORP vs waivers / Adjusted values
# for a saved week are derivePublishedViews on that week's saved natives.
# Run after SELF (Half PPR, 10 teams, an extra bench spot: off the saved
# setup, so the tabs derive their views): the served week fed back through
# getWeekValues reproduces each chart's tab values exactly.
VIEW_SELF = """async ([keys, week]) => {
  const c = window.TradeValueCurveControls;
  (""" + SET_WEEK + """)(c, week);
  const view = v => document.querySelector(`#viewModeTabs [data-view-mode=${v}]`).click();
  const index = await (await fetch('assets/history/index.json')).json();
  const out = {};
  for (const v of ['vorp', 'adj']) {
    view(v);
    const rows = c.getAllRows();
    for (const k of keys) {
      const week = index.served[k].week;
      const r = await c.getWeekValues(k, week);
      const errors = [];
      if (!r.available) { out[`${k} (${v})`] = {errors: [`week ${week}: ${r.reason}`], zeroOnly: []}; continue; }
      let compared = 0;
      rows.forEach(row => {
        const a = row.values[k], b = r.values[row.player_key];
        if (a == null && b == null) return;
        compared += 1;
        if (a != null && b != null && Math.abs(a - b) <= 1e-9) return;
        // The JEG-479 row rules, as in SELF: the row shows 0 for a player a
        // fully loaded chart does not price; the accessor returns the week as priced.
        if (a === 0 && b == null) return;
        const why = (row.missingReasons || {})[k] || '';
        if (a == null && why.startsWith('Not enough players')) return;
        errors.push(`${row.name}: tab ${a}, week ${week} ${b}`);
      });
      if (!compared) errors.push('no player compared');
      out[`${k} (${v})`] = {errors, zeroOnly: []};
    }
  }
  view('indexed');
  return out;
}"""
ESPN_PRIOR_KEYS = ('espn', 'espn_vorp', 'cbsros_vorp', 'razzball_vorp',
                   'usatoday_adjusted', 'fantasycalc_adjusted', 'fantasypros_adjusted', 'cbs_adjusted')
ESPN_PRIOR = """async ([keys, week]) => {
  const c = window.TradeValueCurveControls;
  (""" + SET_WEEK + """)(c, week);
  c.setScoring('ppr'); c.setTeams(12);
  const at = async (k, w) => {
    const r = Number.isInteger(week) ? await c.getWeekValues(k, w) : {};
    return r.available ? r.values : null;
  };
  // Players two sets of values disagree on (one side missing counts); null when a set is missing.
  const differ = (a, b) => a && b && [...new Set([...Object.keys(a), ...Object.keys(b)])]
    .filter(id => !(Math.abs(a[id] - b[id]) <= 1e-9)).length;
  const out = {};
  for (const k of keys) {
    const r = await c.getPriorWeek(k);
    const [weekBefore, ownWeek] = [await at(k, week - 1), await at(k, week)];
    let changed = 0, shown = 0;
    c.getAllRows().forEach(row => {
      const now = row.values[k], before = r.values?.[row.player_key];
      if (now != null) shown += 1;
      if (now != null && before != null && Math.abs(now - before) > 1e-9) changed += 1;
    });
    out[k] = {available: r.available, reason: r.reason || null, week: r.week, priorWeek: r.priorWeek,
              n: r.values ? Object.keys(r.values).length : 0, shown, changed,
              offPrior: differ(r.values, weekBefore), offServed: differ(r.values, ownWeek), values: r.values || null};
  }
  return out;
}"""
# JEG-714: every saved week the page serves (index.weeks), not only the
# served/prior pair. Run 568 (2026-10-17): once every chart served Week 6,
# no chart's prior was Week 4, so a relabelled week-4.json went unread by
# the guard although the page still serves it to getWeekValues.
ALL_WEEKS = """async ([pairs, view]) => {
  const c = window.TradeValueCurveControls;
  (""" + SET_WEEK + """)(c, view);
  c.setScoring('ppr'); c.setTeams(12);
  const out = {};
  for (const [k, week] of pairs) {
    const r = await c.getWeekValues(k, week);
    out[`${k}@${week}`] = {available: r.available, reason: r.reason || null, week: r.week,
                           values: r.available ? r.values : null};
  }
  return out;
}"""


@functools.cache
def _positions():
    from tests.test_published_league_settings_engine import browser_players
    return browser_players()


def _saved_natives(source, week, index=None):
    """A saved week's natives at Full PPR over the charted players. In a
    transition replay the index can say a chart's week is a copy of an older
    saved one ("replay_of", transition_overrides): the store's own natives for
    that older week are what the page must price."""
    pos_of = _positions()
    rec = (((index or {}).get("weeks") or {}).get(str(week)) or {}).get("sources", {}).get(source) or {}
    natives = _week(rec.get("replay_of", week))["sources"][source]["natives"]["ppr"]
    return {int(k): float(v) for k, v in natives.items() if int(k) in pos_of}


@contextlib.contextmanager
def _server(overrides):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def translate_path(self, path):
            # JEG-453: /classic/ is the build-only engine page here.
            return engine_path(path) or super().translate_path(path)

        def do_GET(self):
            path = self.path.split("?")[0].lstrip("/")
            body = overrides.get(path)
            if body is not None:
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json" if path.endswith(".json") else "text/javascript")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            super().do_GET()

    handler = functools.partial(Handler, directory=str(DIST))
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}/classic/"
        finally:
            server.shutdown()


SERVED_WEEK_SOURCES = ("usatoday", "fantasycalc", "fantasypros", "cbs", "cbsros", "razzball", "espn",
                       "espn_vorp", "cbsros_vorp", "razzball_vorp",
                       "usatoday_adjusted", "fantasycalc_adjusted", "fantasypros_adjusted", "cbs_adjusted")


def _base(key):
    """The fixture section a served series comes from (same rule as SELF's base())."""
    for suffix in ("_vorp", "_adjusted"):
        if key.endswith(suffix):
            return key[: -len(suffix)]
    return key


def served_sources(held=None):
    """The served-week check's sources that the fixture carries (2026-10-08).

    A chart absent from the fixture is dropped by the page, so it has no
    served week to check; a present chart is checked in full. The ESPN anchor
    must be present. held: the held roots the page saw (default: the
    committed fixture's)."""
    sources = json.loads((ROOT / "data" / "fixtures" / "current" /
                          "comparison-sources-data.json").read_text(encoding="utf-8"))["sources"]
    if "espn" not in sources:
        raise AssertionError("the ESPN anchor section is missing from the fixture")
    # JEG-569 part 2: a held section is dropped from the output (no computation on
    # old data), so it has no served week or prior week to check.
    held = held_roots(sources) if held is None else held
    return [k for k in SERVED_WEEK_SOURCES if _base(k) in sources and _base(k) not in held]


def held_roots(sources=None):
    sources = sources or json.loads((ROOT / "data" / "fixtures" / "current" /
                                     "comparison-sources-data.json").read_text(encoding="utf-8"))["sources"]
    # JEG-2140: only a red hold hides a source. An amber one is a label (Jeremy,
    # 2026-10-19), so the page still shows it and it is checked here.
    holds = {k: v["validationHold"] for k, v in sources.items() if isinstance(v, dict) and v.get("validationHold")}
    return {k for k, hold in holds.items() if hold.get("hold_level", "red") != "amber"}


def served_week(index, series, unmatched):
    """The saved week a series' base source serves (index served.week), or
    None, recorded in `unmatched`. A held source serves its kept section's
    week (JEG-479 holds). A source whose served inputs match no saved week
    (a fresh bake not saved yet, or a history bug like JEG-492) is a warning,
    not a gate failure (Jeremy, 2026-10-09, JEG-507): the page shows that
    series' prior week as unavailable with the reason."""
    base = series.split("_")[0]
    rec = (index.get("served") or {}).get(base) or {}
    if isinstance(rec.get("week"), int):
        return rec["week"]
    unmatched[base] = (f"the served {base} inputs have no saved week "
                       f"({rec.get('reason') or 'not in the history index'})")
    return None


def by_served_week(index, keys):
    """{served week (None for an unmatched source): [series]} in key order,
    so each group is checked in the week view of the week it serves."""
    groups = {}
    for key in keys:
        rec = (index.get("served") or {}).get(key.split("_")[0]) or {}
        week = rec.get("week") if isinstance(rec.get("week"), int) else None
        groups.setdefault(week, []).append(key)
    return groups


# A chart more than one week behind has no week view (the page offers the newest
# week and the one before), so the page must leave it blank in every view it
# offers. Run after SELF / VIEW_SELF; per tab, the players each series prices.
SHOWN = """([keys, weeks]) => {
  const c = window.TradeValueCurveControls;
  const view = v => document.querySelector(`#viewModeTabs [data-view-mode=${v}]`).click();
  const out = Object.fromEntries(keys.map(k => [k, {}]));
  for (const week of weeks) {
    (""" + SET_WEEK + """)(c, week);
    for (const v of ['indexed', 'vorp', 'adj']) {
      view(v);
      const rows = c.getAllRows();
      for (const k of keys) out[k][`Week ${week} ${v}`] = rows.filter(row => row.values[k] != null).length;
    }
  }
  view('indexed');
  (""" + SET_WEEK + """)(c, null);
  return out;
}"""


def no_view_week(series):
    """The week a series' chart serves when the page offers no view for it
    (it lags by more than one week), else None."""
    lag = lagging_week(WEEK_STATE, _base(series))
    return lag if lag is not None and not has_view(WEEK_STATE, lag) else None


def stale_shown(page, keys):
    """JEG-1910: a chart with no week view cannot be compared with its served
    week on the page; what is checked instead is that the page prices nobody
    from it. A stale chart priced in a newer week's view is the carry-forward
    Jeremy ruled out (2026-10-27)."""
    if not keys:
        return []
    failures = []
    for series, shown in page.evaluate(SHOWN, [keys, WEEK_STATE.get("weeks") or []]).items():
        priced = {view: n for view, n in shown.items() if n}
        if priced or not shown:
            failures.append(f"{series}: still on Week {no_view_week(series)} with no week view, "
                            f"but the page prices it ({priced or 'no view read'})")
    return failures


def unmatched_prior(series, res):
    """A series whose served week the index could not match has no prior
    week: the engine must say so with a reason, never price one."""
    if res.get("available") or not res.get("reason"):
        return [f"{series}: the served week is unmatched but the engine reported "
                f"available={res.get('available')} reason={res.get('reason')!r}"]
    return []


def view_of(state, served):
    """The week view a series serving Week `served` is read in: its own week's, else the default one."""
    return served if has_view(state, served) else (state or {}).get("week") or served


def counted_sources(index, view):
    """I in the view of Week `view` (VP-1), from the history index: every source that serves that week, or a later one
    and has that week saved (JEG-2116: a chart still on Week 16 is priced beside projections already on Week 17), held
    ones included (VP-1, held sources). When any of them has the week before, only those that do (VP-1.2)."""
    def has(source, week):
        return source in (index["weeks"].get(str(week)) or {}).get("sources", {})
    served = {s: (rec or {}).get("week") for s, rec in (index.get("served") or {}).items()}
    eligible = [s for s, week in served.items()
                if isinstance(week, int) and (week == view or (week > view and has(s, view)))]
    return [s for s in eligible if has(s, view - 1)] or eligible


def indexable(index, view, week, held):
    """Can a published chart show Indexed values for a saved week in the view of Week `view`? That takes one open source
    of the view with the week saved, for the chart to be put on the scale of (VP-6.4)."""
    return any(s not in held for s in counted_sources(index, view)
               if s in (index["weeks"].get(str(week)) or {}).get("sources", {}))


def unindexed_failures(chart, week, view, res):
    """JEG-2116: a chart that cannot be indexed is blank there, and says so."""
    if not res["available"] and (res["reason"] or "").startswith(f"no Full PPR values for Week {week}"):
        return []
    return [f"{chart} Week {week}: no open source of the Week {view} view has it saved to index it by, but the page says "
            f"available={res['available']}, reason={res.get('reason')!r}"]


def recorded_window_change(index, served, state=None, source=None):
    """JEG-2109: why the history index says Week `served` shows no change (a projection that counts ended its average at
    another NFL week the week before), or None. state: the page's getWeekState(); without it, Week `served` has a view.
    source: the series' own source, which always counts for its own change, also when no view has it in I."""
    return H.window_change_reason(index, served, {*counted_sources(index, view_of(state or {"weeks": [served]}, served)), source})


def blank_prior(series, res, served, reason):
    """The recorded window change's blank, and nothing else: the pair's own week, the index's reason, no values. Any
    other blank fails, and so does a change shown across the two windows."""
    if not res.get("available") and res.get("priorWeek") == served - 1 and res.get("reason") == reason \
            and not res.get("values") and not res.get("n"):
        return []
    return [f"{series}: prior week for Week {served} is available={res.get('available')} "
            f"priorWeek={res.get('priorWeek')} reason={res.get('reason')!r}; the index records a window change, "
            f"so it must be blank with {reason!r}"]


def without_window_changes(overrides=None):
    """The same data with the recorded window changes taken out of the index, so the prior week under the blank is
    still checked as engine math on saved inputs."""
    overrides = dict(overrides or {})
    index = json.loads(overrides.get("assets/history/index.json") or
                       (DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8"))
    index.pop("window_changes", None)
    return {**overrides, "assets/history/index.json": json.dumps(index)}


def keep_prior(series, served, res):
    if res.get("available"):
        PRIORS[series] = (served - 1, view_of(WEEK_STATE, served), {int(k): v for k, v in res["values"].items()})


def reference_setting(fixture, history, week=None):
    """The Python reference (pipelines/value_reference.py) at the page's opening setting on a served fixture (a path) and
    a history folder, as the chain's own comparison sets it up (value_check.run_reference). week: the view to price."""
    import value_reference as R
    from datetime import date as _date
    inputs = R.Inputs.load(fixture, today=_date.fromisoformat(_fixture_today(json.loads(Path(fixture).read_text("utf-8")))))
    excluded = R.load_divergence_exclusions(week=R.freshness(inputs)["current_week"])
    return R.Setting(inputs, "ppr", 12, hist=R.History(history), week=week, divergence_exclusions=excluded)


def reference_failures(overrides):
    """JEG-2116: the prior weeks the last collect(overrides) read, against the Python reference, which prices the same
    saved files with its own code. The page's two readers of a saved week share one function, so comparing them with each
    other, or an Indexed column with the saved natives times ANY one factor, cannot see a value that is wrong by the same
    share in both. The I, the weights and the holds are those of the view the series was read in (VP-8)."""
    import value_reference as R

    def priced(setting, week):
        """{player: row} with every source that has Week `week` saved."""
        state, natives, held = setting.state(), {}, {}
        now = setting._sources(state["current"], state["saved_held"])
        for source in R.SOURCES:
            entry, _ = R.history_entry(setting.hist, source, week)
            if entry and setting.inp.section(source) is not None:
                natives[source] = R.snapshot_natives(setting.inp, source, entry, setting.scoring)
                if R.FAMILY[source] == "projection":
                    held[source] = R.saved_projection_holds(source, entry.get("held"), now.get(source))
        return R.run_pipeline(setting.league, setting._sources(natives, held), setting.pos_of,
                              [k for k in state["included"] if k in natives], setting.selection, lineup=setting.lineup,
                              hidden=state["hidden"], promotion_model=setting.promotion_model,
                              flex_bench_seats=setting.flex_bench_seats, basis=setting.basis)["rows"]

    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        history, fixture = Path(tmp) / "history", Path(tmp) / "fixture.json"
        write_replay_history(overrides, history)
        fixture.write_text(overrides.get(FIXTURE_ASSET) or (DIST / FIXTURE_ASSET).read_text("utf-8"), encoding="utf-8")
        rows = {pair: priced(reference_setting(fixture, history, week=pair[1]), pair[0])
                for pair in {(week, view) for week, view, _ in PRIORS.values()}}
    for series, (week, view, values) in PRIORS.items():
        field = "vorp_vs_waivers" if series.endswith("_vorp") else "indexed" if series in H.PUBLISHED else "adjusted"
        want = {k: row[field][_base(series)] for k, row in rows[week, view].items()
                if row[field].get(_base(series)) is not None}
        off = [k for k in {*want, *values} if k not in want or k not in values or abs(want[k] - values[k]) > 1e-6]
        if off or not want:
            failures.append(f"{series}: prior Week {week} is not the Python reference's ({len(off)} of {len(want)} "
                            f"players differ, e.g. {[(k, values.get(k), want.get(k)) for k in off[:2]]})")
    return failures


def saved_week_failures(page, index, held):
    """JEG-714: every saved week in the index, read through the engine's
    getWeekValues at Full PPR / 12, must load under its own label and, for a
    published chart, price the STORE's natives for that week (data/history,
    not the served copy) times one factor (VP-6.4). A served week file that is
    relabelled or carries another week's content fails here whichever week the
    charts serve now.

    A chart's Indexed values need one open source of the week view with the saved week too (VP-6.4). When the default
    view has none, the page must price nobody there and say so, and the chart is read in the other view (JEG-2116:
    projections on Week 17, FantasyCalc on 16 and ESPN held; of the projections only ESPN has Week 2)."""
    charted = json.loads((ROOT / "data" / "fixtures" / "current" /
                          "comparison-sources-data.json").read_text(encoding="utf-8"))["sources"]
    pairs = sorted((src, int(week)) for week, rec in (index.get("weeks") or {}).items()
                   for src in (rec.get("sources") or {})
                   if src in charted and src not in held)
    if not pairs:
        return ["no saved week to check"]
    failures, results, left = [], {}, pairs
    for view in sorted(WEEK_STATE.get("weeks") or [None], key=lambda w: w != WEEK_STATE.get("week")):  # the default first
        read = page.evaluate(ALL_WEEKS, [[list(pair) for pair in left], view])
        blank = [(src, week) for src, week in left
                 if view and src in H.PUBLISHED and not indexable(index, view, week, held)]
        for src, week in blank:
            failures += unindexed_failures(src, week, view, read[f"{src}@{week}"])
        results.update({pair: read["{}@{}".format(*pair)] for pair in left if pair not in blank})
        left = blank
        if not left:
            break
    if left:
        print(f"week history: no week view has an open source to index {left} by; checked blank", file=sys.stderr)
    for (src, week), res in results.items():
        if not res["available"]:
            failures.append(f"{src} Week {week}: saved week unavailable ({res['reason']})")
            continue
        served = (index.get("served") or {}).get(src) or {}
        if src not in H.PUBLISHED or (served.get("week") == week and served.get("version") == "superseded"):
            continue  # projections: availability only; a served kept version is SELF's check
        native = _saved_natives(src, week, index)
        values = {int(k): v for k, v in (res["values"] or {}).items()}
        ratios = [values[k] / v for k, v in native.items() if v > 0 and k in values]
        missing = [k for k, v in native.items() if v > 0 and k not in values]
        if not ratios or missing or max(ratios) - min(ratios) > 1e-9 * max(ratios):
            failures.append(f"{src} Week {week}: values are not one factor on the saved Week {week} "
                            f"natives ({len(missing)} saved players missing)")
    return failures


def collect(overrides=None, read=None, prior_only=False):
    """Failures of the Δ checks against the built dist/ (with optional
    served-file overrides that simulate a broken state).
    read: return read(page) from the ready page instead, for a check that needs
    no other. prior_only: stop after the prior weeks, for a planted break that
    only those checks look for."""
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except Exception as exc:
        raise _render_env.unavailable(f"Playwright is not available: {exc}") from exc
    if not (DIST / "assets" / "history" / "index.json").exists():
        raise _render_env.unavailable("dist/ is not built with history")
    # Every published chart whose week before the served one is saved (on
    # 2026-10-08: USA Today / FantasyCalc / FantasyPros Week 4, CBS Week 3).
    # The page and this check read the same index (an override included).
    index = json.loads((overrides or {}).get("assets/history/index.json") or
                       (DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8"))
    expected, failures = {}, []
    fixture_override = (overrides or {}).get(FIXTURE_ASSET)
    UNMATCHED.clear()
    BLANK_CHECKED.clear()
    PRIORS.clear()
    for source in H.PUBLISHED:
        served = served_week(index, source, UNMATCHED)
        if served and source in (index["weeks"].get(str(served - 1)) or {}).get("sources", {}):
            expected[source] = served - 1
    if not expected:
        failures.append("no published chart has a saved prior week")
    with _server(overrides or {}) as url, sync_playwright() as playwright:
        exe = _render_env.chromium_executable(playwright)
        try:
            browser = playwright.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=exe)
        except PlaywrightError as exc:
            raise _render_env.unavailable(f"Chromium is not available: {exc}") from exc
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            # Pin the content-week clock to the fixture's own week so the
            # page never sees a newer week than the data it serves (JEG-787).
            today = _fixture_today(json.loads(fixture_override) if fixture_override else None)
            page.add_init_script(f"window.TRADE_VALUE_TODAY = {json.dumps(today)};")
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(lambda u: not u.startswith("http://127.0.0.1"), lambda route: route.abort())
            page.goto(url, wait_until="networkidle", timeout=120000)
            page.wait_for_function(READY, timeout=30000)
            # JEG-787: verify the pin puts the page in the data's own content
            # week -- the bug this guards is the real clock advancing past it.
            page_week = page.evaluate(
                "() => window.TradeValueProductData?.getSourceFreshness?.()?.current_content_week")
            # A source whose served inputs match no saved week counts by its own label: it can be the only one on the new
            # week (JEG-2116).
            from nfl_week import section_content_week
            sections = (json.loads(fixture_override) if fixture_override else
                        json.loads((DIST / FIXTURE_ASSET).read_text(encoding="utf-8")))["sources"]
            served_weeks = {rec.get("week") or section_content_week(sections.get(source) or {})
                            for source, rec in index.get("served", {}).items()} - {None}
            if page_week and served_weeks and page_week > max(served_weeks):
                failures.append(
                    f"content-week pin failed: page sees week {page_week} "
                    f"but data only has week {max(served_weeks)}")
            WEEK_STATE.clear()
            WEEK_STATE.update(page.evaluate("() => window.TradeValueCurveControls.getWeekState?.() || {}") or {})
            if read:
                return read(page)
            # The holds the page saw: a served fixture override's, else the committed fixture's.
            held = held_roots(json.loads(fixture_override)["sources"]) if fixture_override else held_roots()
            prior = {}
            for week, keys in by_served_week(index, H.PUBLISHED).items():
                prior.update(page.evaluate(PRIOR, [keys, week]))
            for source in sorted(set(H.PUBLISHED) & set(UNMATCHED)):
                failures += unmatched_prior(source, prior[source]["prior"])
            for source, week in expected.items():
                native = _saved_natives(source, week, index)
                got = prior[source]["prior"]
                keep_prior(source, week + 1, got)
                changed = recorded_window_change(index, week + 1, WEEK_STATE, source)
                if changed:
                    failures += blank_prior(source, got, week + 1, changed)
                    continue
                view = view_of(WEEK_STATE, week + 1)
                if not indexable(index, view, week, held):
                    failures += unindexed_failures(source, week, view, got)
                    continue
                if not got.get("available"):
                    failures.append(f"{source}: prior week unavailable ({got.get('reason')})")
                    continue
                if got.get("priorWeek") != week or got.get("week") != week:
                    failures.append(f"{source}: prior week {got.get('priorWeek')}, want {week}")
                values = {int(k): v for k, v in got["values"].items()}
                missing = [k for k in native if k not in values]
                if missing:
                    failures.append(f"{source}: {len(missing)} saved-week players not priced")
                # VP-6.4: Indexed = the saved natives times one factor.
                ratios = [values[k] / v for k, v in native.items() if v > 0 and k in values]
                factor = ratios[0] if ratios else None
                if not ratios or max(ratios) - min(ratios) > 1e-9 * max(ratios):
                    failures.append(f"{source}: prior Indexed is not one factor on the Week {week} natives")
                want = {k: v * factor for k, v in native.items()} if factor else {}
                # The known player: Δ is the chart's current value minus the
                # saved week priced at the same setting.
                current = prior[source]["current"]
                # JEG-1176: a chart lagging the default view is read in its
                # served week's view (PRIOR sets it); when the page offers no
                # view for that week (chain run 40624176718: CBS a week behind
                # and red-held, so no transition) it has no current value.
                # That is lagging, not a failure: noted, its prior week still
                # checked, only the Δ left out.
                lag = lagging_week(WEEK_STATE, source)
                no_view = current is None and lag is not None and not has_view(WEEK_STATE, lag)
                if no_view:
                    note_lagging("week history", [source], lag, WEEK_STATE, "its Δ is not checked in the browser")
                if BIJAN not in values or (current is None and not no_view):
                    failures.append(f"{source}: Bijan Robinson missing (prior {values.get(BIJAN)}, current {current})")
                elif BIJAN not in want or abs(values[BIJAN] - want[BIJAN]) > 1e-9:
                    failures.append(f"{source}: Bijan prior {values[BIJAN]}, natives x factor {want.get(BIJAN)}")
                elif not no_view:
                    DELTAS[source] = round(current - values[BIJAN], 1)
            # (Runs before SELF, which changes the roster.) Prior weeks for ESPN, VORP vs waivers and Adjusted (HISTORY-ESPN-PRIOR).
            espn_prior = {}
            for week, keys in by_served_week(index, ESPN_PRIOR_KEYS).items():
                espn_prior.update(page.evaluate(ESPN_PRIOR, [keys, week]))
            for source, res in espn_prior.items():
                if _base(source) in held:
                    continue
                # Published charts were reported above; report a projection once.
                served = served_week(index, source, UNMATCHED)
                if served is None:
                    failures += unmatched_prior(source, res)
                    continue
                keep_prior(source, served, res)
                changed = recorded_window_change(index, served, WEEK_STATE, source.split("_")[0])
                if changed:
                    if source.split("_")[0] in index["weeks"].get(str(served - 1), {}).get("sources", {}):
                        failures += blank_prior(source, res, served, changed)
                    continue
                if not res["available"]:
                    if (source.split("_")[0] in index["weeks"].get(str(served - 1), {}).get("sources", {})):
                        failures.append(f"{source}: prior week unavailable ({res['reason']})")
                    continue
                if res["priorWeek"] != served - 1 or res["n"] == 0:
                    failures.append(f"{source}: prior week {res['priorWeek']} with {res['n']} values")
                # JEG-2116: whatever label it carries, it is the week before's
                # values, and not the served week's.
                if res["offPrior"] != 0:
                    failures.append(f"{source}: prior week is not the saved Week {served - 1} "
                                    f"({res['offPrior']} players differ)")
                if not res["offServed"]:
                    failures.append(f"{source}: prior week is the served Week {served}, or Week {served} is not priced")
                # JEG-1910: with no week view the row is blank (stale_shown checks
                # it), so there is no current value to tell the prior week from.
                if no_view_week(source) is not None and res["shown"] == 0:
                    continue
                if res["changed"] == 0:  # the served week passed off as the prior one
                    failures.append(f"{source}: prior week identical to the served values")

            if prior_only:
                return failures
            failures += saved_week_failures(page, index, held)

            # An unmatched source has no served week to reproduce.
            # JEG-1177: each source is checked in the view of its OWN served
            # week, so a source still on Week N while others serve N+1 is
            # checked against Week N (lag is not a failure), and its served
            # file must still equal its saved Week N exactly.
            # The holds the page saw (a replay can clear a lagging chart's
            # hold, transition_overrides), so a served chart is checked.
            served = [k for k in served_sources(held) if k.split("_")[0] not in UNMATCHED]
            no_view = [k for k in served if no_view_week(k) is not None]
            served = [k for k in served if k not in no_view]
            self_results = {}
            for week, keys in by_served_week(index, served).items():
                self_results.update(page.evaluate(SELF, [keys, week]))
                self_results.update(page.evaluate(VIEW_SELF, [[k for k in keys if k in H.PUBLISHED], week]))
            for source, res in self_results.items():
                if res["errors"]:
                    failures.append(f"{source} served week != chart: {res['errors'][:2]} ({len(res['errors'])} players)")
                if len(res["zeroOnly"]) > 5:
                    failures.append(f"{source}: {len(res['zeroOnly'])} zero-only membership differences")
                elif res["zeroOnly"]:
                    ZERO_ONLY[source] = res["zeroOnly"]
            failures += stale_shown(page, no_view)
            BLANK_CHECKED.update(no_view)
            failures += [f"page error: {e}" for e in errors]
            page.close()
        finally:
            browser.close()
    return failures


class HeldRootsTest(unittest.TestCase):
    def test_only_a_red_hold_counts_as_held(self):
        """JEG-2140 (chain run of 2026-12-24): three charts and FantasyCalc were
        red and all three projections amber, which left no saved week to check."""
        hold = {"reason": "fidelity: publisher_vs_stored"}
        sources = {"cbs": {"validationHold": hold},
                   "fantasycalc": {"validationHold": dict(hold, hold_level="red")},
                   "cbsros": {"validationHold": dict(hold, hold_level="amber")},
                   "espn": {"combos": {}}}
        self.assertEqual(held_roots(sources), {"cbs", "fantasycalc"})


class DeltaRecomputeTest(unittest.TestCase):
    def test_prior_week_is_engine_math_on_saved_inputs(self):
        self.assertEqual(collect(), [])
        self.assertEqual(reference_failures({}), [])
        print(f"Bijan Robinson Δ (Full PPR, 12 teams): {DELTAS}")
        if ZERO_ONLY:
            print(f"0.0-only membership differences (reported): {ZERO_ONLY}")
        for base, why in UNMATCHED.items():
            print(f"::warning title=week history::{base}: {why}; its prior week shows as unavailable")
        # JEG-2109: a recorded window change blanks the prior week, as checked above. The numbers under the blank are
        # still the engine's math on the saved inputs.
        if recorded(DIST):
            comparable = without_window_changes()
            self.assertEqual(collect(comparable), [])
            self.assertEqual(reference_failures(comparable), [])

    def test_a_blank_prior_week_needs_the_recorded_window_change(self):
        """JEG-2109, whatever the live data holds: the index records that ESPN's average ended elsewhere the week before."""
        index = json.loads((DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8"))
        fixture = without_holds(json.loads((DIST / FIXTURE_ASSET).read_text(encoding="utf-8")))
        week = (index["served"].get("espn") or {}).get("week")
        if not isinstance(week, int):
            self.skipTest("ESPN's served inputs match no saved week, so it has no pair of weeks to blank")
        change = {str(week): {"espn": {"from": 18, "to": 17}}}
        serve = {FIXTURE_ASSET: json.dumps(fixture, separators=(",", ":")),
                 "assets/history/index.json": json.dumps(dict(index, window_changes=change))}
        self.assertEqual(collect(serve), [])
        widget = WIDGET.read_text(encoding="utf-8")
        call = "const windowChange = windowChangeReason(served.week, "
        self.assertEqual(widget.count(call), 1)
        broken = {
            "blank with another reason":
                widget.replace(call, call.replace("= ", "= 'history is unavailable' || ")),
            "no blank although a change is recorded":
                widget.replace(call, call.replace("= ", "= null && ")),
        }
        for name, body in broken.items():
            with self.subTest(name):
                failures = collect({**serve, "assets/curve-widget.js": body}, prior_only=True)
                self.assertTrue([f for f in failures if "the index records a window change" in f], failures[:3])
        with self.subTest("blank although nothing is recorded"):
            failures = collect({**without_window_changes(serve),
                                "assets/curve-widget.js": broken["blank with another reason"]}, prior_only=True)
            self.assertTrue([f for f in failures if "prior week unavailable (history is unavailable)" in f], failures[:3])

    def test_delta_guard_fails_on_broken_states(self):
        widget = WIDGET.read_text(encoding="utf-8")
        relabelled = _week(3)
        relabelled_doc = json.dumps(dict(_week(4), week=3))
        substitute = widget.replace(
            'const values = familyOf(key) === "projection" ? historyPpg(found.entry) : historyNatives(found.entry);',
            "const values = currentNatives(key);")
        self.assertNotEqual(substitute, widget)
        same_week = widget.replace("const prior = served.week - 1;", "const prior = served.week;")
        self.assertNotEqual(same_week, widget)
        served_ignored = widget.replace('if (servedRec?.week === week && servedRec?.version === "superseded") {',
                                        'if (false) {')
        self.assertNotEqual(served_ignored, widget)
        cases = {
            "week-4 file served relabelled as week 3": {"assets/history/week-4.json": relabelled_doc},
            "week-4 file served with week-3 content": {"assets/history/week-4.json": json.dumps(dict(relabelled, week=4))},
            "accessor substitutes the served natives": {"assets/curve-widget.js": substitute},
            "prior paired with the served week": {"assets/curve-widget.js": same_week},
        }
        index = json.loads((DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8")) \
            if (DIST / "assets" / "history" / "index.json").exists() else {}
        if any(r.get("version") == "superseded" for r in (index.get("served") or {}).values()):
            cases["served week read from the week's snapshot, not the served version"] = {
                "assets/curve-widget.js": served_ignored}
        # JEG-714 (chain runs 552-568): once every chart serves Week 6, no
        # chart's prior is Week 4, yet week-4.json is still served. The same
        # broken files must be caught then too. The index marks any chart
        # serving Week 5 unmatched (a warning), the state of run 568.
        if index:
            rolled = copy.deepcopy(index)
            for base, rec in rolled["served"].items():
                if rec.get("week") == 5:
                    rolled["served"][base] = {"week": None, "reason": "the served inputs match no saved week"}
            rolled_doc = json.dumps(rolled)
            self.assertEqual(collect({"assets/history/index.json": rolled_doc}), [])
            cases["week-4 file relabelled as week 3, no chart's prior is Week 4"] = {
                "assets/history/index.json": rolled_doc, "assets/history/week-4.json": relabelled_doc}
            cases["week-4 file with week-3 content, no chart's prior is Week 4"] = {
                "assets/history/index.json": rolled_doc,
                "assets/history/week-4.json": json.dumps(dict(relabelled, week=4))}
        for name, overrides in cases.items():
            with self.subTest(name):
                # JEG-2109: caught by the prior-week math itself, not hidden by a recorded window change's blank.
                self.assertNotEqual(collect(without_window_changes(overrides)), [], f"{name} was not caught")

    def _unmatched_index(self):
        # Run 37877126939 (2026-10-09): the index could not match the served
        # ESPN inputs (and so espn_vorp) to a saved week; the gate crashed on
        # None - 1. Same for a published chart.
        index = json.loads((DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8"))
        for base in ("espn", "usatoday"):
            index["served"][base] = {"week": None, "reason": "the served inputs match no saved week"}
        return json.dumps(index)

    def _unmatched_overrides(self):
        # Held-proof (JEG-675, Jeremy 2026-10-16: "Give the tests a fixed,
        # held-proof fixture"): the premise needs ESPN and USA Today unheld,
        # so serve the pinned holds (tests/_holds.py). Chain run 573
        # (JEG-chain573) held ESPN and this test went red on the data.
        fixture = json.loads((DIST / FIXTURE_ASSET).read_text(encoding="utf-8"))
        return {"assets/history/index.json": self._unmatched_index(),
                FIXTURE_ASSET: json.dumps(with_pinned_holds(fixture), separators=(",", ":"))}

    def test_unmatched_served_week_is_a_warning_not_a_crash(self):
        # Jeremy, 2026-10-09 (JEG-507): warn, don't block, as long as the
        # engine reports the prior week unavailable with a reason.
        self.assertEqual(collect(self._unmatched_overrides()), [])
        self.assertEqual(sorted(UNMATCHED), ["espn", "usatoday"])
        self.assertTrue(all("match no saved week" in why for why in UNMATCHED.values()), UNMATCHED)

    def test_unmatched_guard_fails_when_the_engine_guesses_a_week(self):
        widget = WIDGET.read_text(encoding="utf-8")
        # The engine guesses the newest week saved for an unmatched source (its own: with FantasyCalc on Week 18 and ESPN
        # on 16, a guess of 18 finds nothing saved to show and is no break, JEG-2116).
        guesses = widget.replace(
            "if (!served || !Number.isInteger(served.week)) {",
            "if (served && !Number.isInteger(served.week)) "
            "return {served: {...served, week: Math.max(...Object.keys(index.weeks || {}).filter(w => "
            "index.weeks[w].sources?.[seriesSource(source) || source]).map(Number))}}; "
            "if (!served) {")
        self.assertNotEqual(guesses, widget)
        # Without a recorded window change (JEG-2109): its blank would hide the guess, so the guess must be caught without it.
        failures = collect({**without_window_changes(self._unmatched_overrides()), "assets/curve-widget.js": guesses})
        self.assertTrue([f for f in failures if "the served week is unmatched but" in f], failures)


SCORING_PREFIX = {"ppr": "full", "half_ppr": "half", "standard": "standard"}


def newest_week(exclude=("cbs", "usatoday")):
    """The week the transition replay treats as newest: the week most of the
    charts not in `exclude` serve in the built dist/ (ties: the newer week).
    Committed data and a chain rebuild differ here (on 2026-10-28 the chain
    built Week 8 while the committed dist/ served Week 7), so the replay is set
    relative to it, not to a fixed week.

    Not the max (JEG-1618): on Tuesday 2026-11-10 CBS ROS alone served Week 10
    while everything else served Week 9, the max made the replay lag CBS and USA
    Today to Week 9 (their real week, so no lag), the page defaulted to Week 9
    and every transition sentinel failed (chain runs 42765640563, 42769574724).
    transition_overrides hides the charts off this week."""
    from collections import Counter
    index = json.loads((DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8"))
    weeks = Counter(v["week"] for k, v in index["served"].items()
                    if k not in exclude and isinstance(v.get("week"), int))
    return max(weeks, key=lambda w: (weeks[w], w))


class ReplayPremiseUnavailable(unittest.SkipTest):
    """The current data cannot form the scenario a replay names (JEG-1628).

    Replays are code tests (test-core: PRs and the nightly deploy), never
    data-gate checks: a week's data must not hold the week on a replay's
    premise. When the live data has no shape the replay can be built from
    (e.g. Tuesday, with fewer than three charts on the newest week), the
    replay skips with this reason instead of failing; it runs again once the
    data can form it."""


def replay_entries(source, week):
    """{week - 1, week: (the store week it copies, entry)} for a source the
    replay puts on `week`: its two newest saved weeks up to `week`.

    A source really on `week` gets its own entries back. One that has not
    published since an older week (JEG-1910: on 2026-12-23 USA Today and
    FantasyPros stopped at Week 12 and CBS at Week 13, and the replay needs
    Week 15) has nothing saved for `week`, so its last two saved weeks slide
    forward: the label moves, the values stay, as pin_newest does. The replay
    tests how the code handles a chart one week behind, not what that chart
    says that week, and one source or another is usually late: skipping would
    leave the check off for weeks."""
    store = {int(p.stem.split("-")[1]): json.loads(p.read_text(encoding="utf-8"))["sources"]
             for p in HISTORY.glob("week-*.json")}
    saved = sorted(w for w in store if w <= week and source in store[w])[-2:]
    if not saved:
        raise AssertionError(f"transition replay: {source} has no saved week up to Week {week} in {HISTORY}")
    return {at: (of, {**store[of][source], "week": at}) for at, of in zip((week, week - 1), reversed(saved))}


def slide_history(index, docs, source, week):
    """Put replay_entries(source, week) in the replay's index and week files
    (`docs`: week -> document, filled as needed). Returns the entry on `week`."""
    entries = replay_entries(source, week)
    for at, (of, entry) in entries.items():
        if of == at or str(at) not in index["weeks"]:
            continue
        if at not in docs:
            docs[at] = json.loads((DIST / "assets" / "history" / f"week-{at}.json").read_text(encoding="utf-8"))
        docs[at]["sources"][source] = entry
        index["weeks"][str(at)]["sources"][source] = {
            "origin": entry["origin"], "complete": entry["complete"], "fingerprint": entry["fingerprint"],
            "replay_of": of}
    return entries[week][1]


def write_replay_history(overrides, dest):
    """A replay's history as files, for the Python reference: the built
    history with the replay's own index and week files over it."""
    import shutil
    shutil.copytree(DIST / "assets" / "history", dest)
    for path, body in overrides.items():
        if path.startswith("assets/history/"):
            (Path(dest) / Path(path).name).write_text(body, encoding="utf-8")


def slugs_by_key(fixture):
    slugs = {}
    for slug, key in sorted((fixture.get("player_keys") or {}).items()):
        slugs.setdefault(int(key), slug)
    return slugs


def serve_saved_week(index, fixture, source, week, entry, slug_of, corrupt=False):
    """Make a replay's chart serve exactly `entry`, its saved Week `week`, with no hold."""
    index["served"][source] = {"week": week, "version": "snapshot", "fingerprint": entry["fingerprint"],
                               "label_week": week}
    section = fixture["sources"][source]
    section["week_designated"] = section["content_vintage"] = f"Week {week}"
    for field in ("validationHold", "promotionHold"):
        section.pop(field, None)
    for scoring, prefix in SCORING_PREFIX.items():
        natives = {slug_of[int(k)]: v for k, v in entry["natives"][scoring].items() if int(k) in slug_of}
        if corrupt:
            slug = slug_of.get(BIJAN) or sorted(natives)[0]
            natives[slug] = natives[slug] * 1.07
        combos = [k for k in section["combos"] if k.startswith(f"{prefix}_12")]
        assert combos, f"{source} has no {prefix} 12-team combo"
        for combo in combos:
            section["combos"][combo]["native"] = dict(natives)


def transition_overrides(lagging=("cbs", "usatoday"), week=None, corrupt=None, fixture=None,
                         keep_holds=False, pin_newest=()):
    """JEG-1177 sentinel: replay a week transition from committed data. The
    `lagging` charts serve Week `week` (default: the week before newest_week();
    the served fixture carries exactly the natives saved for it, or the chart's
    last saved week moved there when it is further behind, replay_entries, and
    the index and week files say so) while every other source serves the newer week, as on
    2026-10-27 (USA Today and CBS on Week 7, the rest on Week 8). Any hold on
    a lagging chart is cleared: the replay serves its saved week, and a red
    hold would hide it from the view lists (a test that wants one adds it).
    Holds on the other charts are cleared too (2026-11-09, chain runs
    42704839004 / 42720406111): a red hold hides a chart from DDF Value, so
    with ESPN, CBS ROS and Razzball held only 2 of 4 counted charts served
    the newest week, the default view fell back to the previous week and the
    replay was no longer a transition. A held section keeps its values
    (fidelity_hold sets the flag only), so the replay is the 5-of-7
    transition whatever the live data holds; live holds are the fidelity
    gate's job, not this sentinel's.
    corrupt: a source whose served file has one player's value changed, so it
    no longer equals its own saved week.
    fixture: the built fixture document to replay (default: the one in dist/),
    for a test that replays a chain state the committed data does not have.
    keep_holds: keep the other charts' holds (only the lagging charts' are
    cleared), to replay a chain state where the holds tip the default view.
    pin_newest: charts the scenario names as already on the newest week. One
    that really serves an older week (2026-11-24: FantasyPros still on Week 11
    at the Week 12 rollover) is pinned to the newest week the way
    tests/_served_weeks.py pins it (label moves, values stay), instead of
    being hidden, so the replay is the scenario it names (JEG-1700). Its saved
    weeks slide with it, so the previous week's view can price it (JEG-1910)."""
    if week is None:
        week = newest_week(lagging) - 1
    index = json.loads((DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8"))
    fixture = (json.loads(json.dumps(fixture)) if fixture is not None
               else json.loads((DIST / FIXTURE_ASSET).read_text(encoding="utf-8")))
    slug_of = slugs_by_key(fixture)
    docs = {}
    for key in pin_newest:
        served = index["served"].get(key)
        if isinstance(served, dict) and isinstance(served.get("week"), int):
            slide_history(index, docs, key, week + 1)
        if isinstance(served, dict) and isinstance(served.get("week"), int) and served["week"] != week + 1:
            index["served"][key] = {**served, "week": week + 1, "label_week": week + 1}
            if isinstance(fixture["sources"].get(key), dict):
                fixture["sources"][key]["week_designated"] = f"Week {week + 1}"
    for section in ([] if keep_holds else fixture["sources"].values()):
        if isinstance(section, dict):
            for field in ("validationHold", "promotionHold"):
                section.pop(field, None)
    # JEG-1618: a chart serving another week than the replay's newest (one
    # source already on the next week, or still a week behind) is hidden with a
    # red hold, so the replay is exactly "the rest on week+1, the lagging charts
    # on week". A red hold takes a chart out of DDF Value and the week lists.
    on_newest = 0
    for key, served in index["served"].items():
        if key in lagging or not isinstance(served.get("week"), int):
            continue
        if served["week"] == week + 1:
            on_newest += 1
            continue
        for sec in (key, f"{key}_adjusted", f"{key}_vorp"):
            if isinstance(fixture["sources"].get(sec), dict):
                fixture["sources"][sec]["validationHold"] = {
                    "reason": f"transition replay: serves Week {served['week']}, not the replay's Week {week + 1}",
                    "hold_level": "red", "root": key}
    if not 2 * on_newest > on_newest + len(lagging):
        why = (f"transition replay: only {on_newest} chart(s) serve Week {week + 1} against {len(lagging)} lagging; "
               "the current data cannot form a transition with the newest week as the default view")
        print(f"::warning title=replay skipped::{why}")  # visible in CI, not a silent skip
        raise ReplayPremiseUnavailable(why)
    for src in lagging:
        entry = slide_history(index, docs, src, week)
        serve_saved_week(index, fixture, src, week, entry, slug_of, corrupt=src == corrupt)
    return {"assets/history/index.json": json.dumps(index),
            **{f"assets/history/week-{at}.json": json.dumps(doc) for at, doc in docs.items()},
            FIXTURE_ASSET: json.dumps(fixture, separators=(",", ":"))}


def late_overrides(late):
    """JEG-2116: the built data with the `late` charts weeks late and nothing held, whatever the data itself holds: each
    serves its last saved week the page has no view for (two or more before the newest week any other source serves).
    Real saved weeks at their real numbers, so it can be built from any data with a few weeks of history, the PR gate's
    pinned copy included. Returns (overrides, {chart: the week it serves})."""
    index = json.loads((DIST / "assets" / "history" / "index.json").read_text(encoding="utf-8"))
    fixture = without_holds(json.loads((DIST / FIXTURE_ASSET).read_text(encoding="utf-8")))
    slug_of, weeks = slugs_by_key(fixture), {}
    newest = max(rec["week"] for key, rec in index["served"].items()
                 if key not in late and isinstance(rec.get("week"), int))
    for source in late:
        saved = {int(w) for w, rec in index["weeks"].items() if source in rec["sources"]}
        weeks[source] = max(w for w in saved if w <= newest - 2 and w - 1 in saved)
        for w in saved:
            if w > weeks[source]:
                del index["weeks"][str(w)]["sources"][source]   # a late chart has nothing saved since
        serve_saved_week(index, fixture, source, weeks[source], _week(weeks[source])["sources"][source], slug_of)
    return {"assets/history/index.json": json.dumps(index),
            FIXTURE_ASSET: json.dumps(fixture, separators=(",", ":"))}, weeks


class ReplayEntriesTest(unittest.TestCase):
    """JEG-1910: the replay runs however far behind a lagging chart really is.
    Hermetic: these hold when every chart is current too, so the shift stays
    tested in a week whose own data does not need it."""

    def test_a_chart_on_the_week_gets_its_own_entries(self):
        for source in ("cbs", "usatoday"):
            got = replay_entries(source, 8)
            self.assertEqual({at: of for at, (of, _) in got.items()}, {7: 7, 8: 8}, source)
            self.assertEqual(got[8][1], _week(8)["sources"][source], source)

    def test_a_chart_further_behind_slides_its_last_two_weeks(self):
        saved = {s: [int(p.stem.split("-")[1]) for p in HISTORY.glob("week-*.json")
                     if s in json.loads(p.read_text(encoding="utf-8"))["sources"]]
                 for s in ("cbs", "usatoday", "fantasypros")}
        for source, weeks in saved.items():
            before, newest = sorted(weeks)[-2:]
            for at in (newest + 1, newest + 3):  # one week late, and several
                got = replay_entries(source, at)
                self.assertEqual({w: of for w, (of, _) in got.items()}, {at - 1: before, at: newest}, source)
                for week, (of, entry) in got.items():
                    self.assertEqual(entry["week"], week, source)
                    self.assertEqual(entry["natives"], _week(of)["sources"][source]["natives"], source)

    def test_a_chart_with_no_history_is_an_error_not_a_skip(self):
        with self.assertRaisesRegex(AssertionError, "no saved week"):
            replay_entries("not_a_chart", 8)

    def test_a_stale_chart_the_page_prices_is_a_failure(self):
        class Page:
            def __init__(self, count):
                self.count = count

            def evaluate(self, _script, args):
                keys, weeks = args
                return {k: {f"Week {w} indexed": self.count for w in weeks} for k in keys}

        kept = dict(WEEK_STATE)
        self.addCleanup(lambda: (WEEK_STATE.clear(), WEEK_STATE.update(kept)))
        WEEK_STATE.clear()
        WEEK_STATE.update({"week": 16, "weeks": [16, 15], "servedWeeks": {"fantasypros": 12, "cbs": 15},
                           "views": {"16": {"sources": ["fantasycalc"], "missing_sources": ["cbs", "fantasypros"]}}})
        self.assertEqual((no_view_week("fantasypros_adjusted"), no_view_week("cbs")), (12, None))
        self.assertEqual(stale_shown(Page(0), ["fantasypros"]), [])
        self.assertIn("still on Week 12", stale_shown(Page(691), ["fantasypros"])[0])


class WindowChangeCountsTest(unittest.TestCase):
    """JEG-2116, hermetic: which projections make a recorded window change blank a series' prior week."""

    STATE = {"week": 17, "weeks": [17, 16]}

    def reason(self, espn, week=16, state=STATE, saved=True, source=None):
        index = {"served": {"espn": {"week": espn}, "fantasycalc": {"week": 16}},
                 "weeks": {str(w): {"sources": {"espn": {}} if saved else {}} for w in (12, 15, 16, 17)},
                 "window_changes": {str(week): {"espn": {"from": 18, "to": 17}}}}
        return recorded_window_change(index, week, state, source)

    def test_who_counts(self):
        self.assertIn("Week 16", self.reason(16))
        self.assertIn("Week 16", self.reason(17), "ESPN moved on; a chart still on Week 16 is priced with its saved copy")
        self.assertIsNone(self.reason(17, saved=False), "nothing of ESPN's to price in the Week 16 view")
        self.assertIsNone(self.reason(15), "ESPN is not in the Week 16 view yet")
        self.assertIsNone(self.reason(None), "ESPN's served inputs match no saved week")
        self.assertIn("Week 12", self.reason(17, week=12), "no Week 12 view: read in the default one, with ESPN in it")
        self.assertIsNone(self.reason(15, week=12), "no Week 12 view, and ESPN is not in the default one")
        self.assertIn("Week 16", self.reason(16, state={"week": 17, "weeks": [18, 17]}, source="espn"),
                      "FantasyCalc on 18, ESPN still on 16: no view has ESPN in it, and its own change still counts")
        self.assertIsNone(self.reason(16, state={"week": 17, "weeks": [18, 17]}, source="cbsros"))


class LateChartsTest(unittest.TestCase):
    """JEG-2116: charts that are weeks late, built from saved weeks so the checks run on any data. On the PR gate's
    pinned copy no chart is far enough behind to have no week view, and on live data such a chart is usually held, so
    neither looked at one. With every chart late, no published chart is on the newest week."""

    EDITORIAL = ("usatoday", "fantasypros", "cbs")

    def broken(self, old, new):
        widget = WIDGET.read_text(encoding="utf-8")
        self.assertEqual(widget.count(old), 1, old)
        return {"assets/curve-widget.js": widget.replace(old, new)}

    def test_late_charts_are_blank_and_keep_their_own_prior_week(self):
        for late in (self.EDITORIAL, H.PUBLISHED):
            with self.subTest(late=late):
                overrides, weeks = late_overrides(late)
                self.assertEqual(collect(overrides), [])
                self.assertEqual(reference_failures(overrides), [])
                self.assertEqual({k: no_view_week(k) for k in late}, weeks, WEEK_STATE)
                # A source of the data's own can be that late too (ESPN on Week 16 with FantasyCalc on 18).
                served = json.loads(overrides["assets/history/index.json"])["served"]
                behind = {k for k, rec in served.items() if rec.get("week") not in (None, *WEEK_STATE["weeks"])}
                self.assertLessEqual({*late}, behind)
                self.assertEqual(BLANK_CHECKED, {k for k in served_sources(set()) if k.split("_")[0] in behind})

    def test_a_prior_week_2_percent_too_high_in_both_history_readers_is_caught(self):
        """getPriorWeek and getWeekValues share the function broken here, so they agree with each other."""
        overrides = without_window_changes(late_overrides(self.EDITORIAL)[0])
        right = "const values = mapToValues(seriesValuesFrom(run.result, source, view));"
        collect({**overrides, **self.broken(
            right, right + " Object.keys(values).forEach(k => { values[k] *= 1.02; });")}, prior_only=True)
        self.assertLessEqual({*H.PUBLISHED, *(f"{k}_adjusted" for k in self.EDITORIAL), "espn", "espn_vorp"}, {*PRIORS})
        self.assertEqual({f.split(":")[0] for f in reference_failures(overrides)}, {*PRIORS})

    def test_one_late_chart_priced_anywhere_is_caught(self):
        overrides, _ = late_overrides(H.PUBLISHED)
        late = [f"{k}{end}" for k in H.PUBLISHED for end in ("", "_adjusted")]
        for chart in H.PUBLISHED:
            with self.subTest(chart):
                failures = collect({**overrides, **self.broken(
                    "if (weekView && Number.isInteger(served) && served !== weekView.week) {",
                    f'if (weekView && key !== "{chart}" && Number.isInteger(served) && served !== weekView.week) {{')},
                    read=lambda page: stale_shown(page, late))
                stale = [f for f in failures if "with no week view, but the page prices it" in f]
                self.assertEqual({f.split(":")[0].split("_")[0] for f in stale}, {chart}, failures[:3])

    def test_a_wrong_prior_week_under_the_right_label_is_caught(self):
        overrides = without_window_changes(late_overrides(H.PUBLISHED)[0])
        answer = "return priorWeekSync(source, week, viewMode);"
        for name, week, said in (("the served week", "found.served.week", "prior week is the served Week"),
                                 ("two weeks before", "found.served.week - 2", "prior week is not the saved Week")):
            with self.subTest(name):
                failures = collect({**overrides, **self.broken(
                    answer, 'if (source.endsWith("_adjusted")) return {...priorWeekSync(source, week, viewMode), '
                            f"values: (await getWeekValues(source, {week})).values}}; {answer}")}, prior_only=True)
                self.assertEqual({f.split(":")[0] for f in failures if said in f},
                                 {f"{k}_adjusted" for k in H.PUBLISHED}, failures[:3])


class WeekTransitionSentinelTest(unittest.TestCase):
    """JEG-1175 / JEG-1177: chain runs 40546427066 and 40555873437 failed
    post-rebuild validation ("cbs served week != chart", "usatoday served week
    != chart") because USA Today and CBS still served Week 7 while the rest
    served Week 8, and the page priced the Week 7 charts against the Week 8
    blend (one constant factor off, 0.99946). A lagging source is not a
    failure; a source whose served file is not its own saved week is."""

    def test_mixed_transition_passes(self):
        failures = collect(transition_overrides())
        self.assertEqual(failures, [])
        # 5 of 7 DDF Value sources serve week N (Week 7 in committed data):
        # more than half, so it is the default view and the two week N-1
        # charts are its missing sources.
        n = newest_week()
        self.assertEqual(WEEK_STATE.get("week"), n, WEEK_STATE)
        self.assertEqual(WEEK_STATE.get("weeks"), [n, n - 1], WEEK_STATE)
        self.assertEqual(WEEK_STATE["views"][str(n)]["missing_sources"], ["cbs", "usatoday"], WEEK_STATE)
        self.assertEqual(WEEK_STATE["views"][str(n - 1)]["missing_sources"], [], WEEK_STATE)

    def test_a_window_change_counts_for_a_chart_a_week_behind(self):
        """JEG-2116: the projections are on the newest week and the record is on the week before, the one a late chart
        serves. The page prices that chart beside the projections' saved copy of that week, so it blanks its prior
        week too. A red hold on that projection changes nothing: held, it still counts (VP-1, held sources). Only CBS
        is late, so two sources on the newest week are enough: the replay forms with FantasyCalc and ESPN on any week."""
        overrides = transition_overrides(lagging=("cbs",))
        index = json.loads(overrides["assets/history/index.json"])
        lag = index["served"]["cbs"]["week"]
        moved = next(p for p in H.PROJECTION_FIELDS if index["served"][p]["week"] == lag + 1)
        index["window_changes"] = {str(lag): {moved: {"from": 18, "to": 17}}}
        overrides["assets/history/index.json"] = json.dumps(index)
        fixture = json.loads(overrides[FIXTURE_ASSET])
        fixture["sources"][moved]["validationHold"] = {"reason": "test", "hold_level": "red", "root": moved}
        held = {**overrides, FIXTURE_ASSET: json.dumps(fixture, separators=(",", ":"))}
        call = "const windowChange = windowChangeReason(served.week, "
        widget = WIDGET.read_text(encoding="utf-8")
        self.assertEqual(widget.count(call), 1)
        shown = {"assets/curve-widget.js": widget.replace(call, call.replace("= ", "= null && "))}
        for name, serve in ((f"{moved} open", overrides), (f"{moved} held", held)):
            with self.subTest(name):
                self.assertEqual(collect(serve), [])
                failures = collect({**serve, **shown}, prior_only=True)
                caught = {f.split(":")[0] for f in failures if "the index records a window change" in f}
                self.assertLessEqual({"cbs", "cbs_adjusted"}, caught, failures[:3])

    def test_corrupted_single_source_file_still_fails(self):
        failures = collect(transition_overrides(corrupt="cbs"))
        self.assertTrue([f for f in failures if f.startswith("cbs served week != chart")], failures)

    def test_carry_forward_pricing_fails(self):
        """The pre-fix engine (no week view: the Week 6 charts priced against
        the Week 7 blend) is what the chain saw; the guard must still catch it."""
        widget = WIDGET.read_text(encoding="utf-8")
        no_view = widget.replace("    weekView = resolveWeekView();\n", "    weekView = null;\n")
        self.assertNotEqual(no_view, widget)
        failures = collect({**transition_overrides(), "assets/curve-widget.js": no_view})
        self.assertTrue([f for f in failures if " served week != chart" in f
                         and f.split()[0] in ("cbs", "usatoday", "cbs_adjusted", "usatoday_adjusted")], failures)


    def test_engine_and_python_reference_agree_in_the_transition(self):
        """value_check compare (the chain's other gate) on the same replay:
        the page and value_reference.py price the default Week 7 view value
        for value, with the Week 6 charts out of DDF Value and named."""
        from datetime import date as _date
        import value_check as vc
        overrides = transition_overrides()
        settings = [{"scoring": "ppr", "teams": 12, "superflex": 0},
                    {"scoring": "half_ppr", "teams": 10, "superflex": 1},
                    {"scoring": "standard", "teams": 12, "superflex": 0}]
        today = _date.fromisoformat(_fixture_today())
        engine = vc.run_engine(settings, today, overrides={k: v.encode("utf-8") for k, v in overrides.items()})
        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "history"
            write_replay_history(overrides, hist)
            fixture = Path(tmp) / "fixture.json"
            fixture.write_text(overrides[FIXTURE_ASSET], encoding="utf-8")
            reference = vc.run_reference(settings, today, fixture=fixture, history=hist)
            import value_reference as R
            lag = newest_week() - 1
            lagged = R.Setting(R.Inputs.load(fixture), "ppr", 12, hist=R.History(hist), week=lag)
            self.assertEqual(lagged.week_view()["week"], lag)
            self.assertIn("cbs", lagged.state()["included"])
            self.assertEqual(lagged.state()["current_week"], lag)
        report = vc.compare(engine["settings"], reference)
        bad = {k: a["examples"][:2] for k, a in report["series"].items() if a["mismatches"]}
        self.assertEqual(bad, {})
        # Every source on the newest week (or past it) counts, every one behind it is out and named. JEG-2116: not
        # FantasyCalc by name, which can be a week behind the projections itself.
        served = {k: rec["week"] for k, rec in json.loads(overrides["assets/history/index.json"])["served"].items()
                  if isinstance(rec.get("week"), int)}
        self.assertEqual((served["cbs"], served["usatoday"]), (lag, lag))
        for sid, r in reference.items():
            for source, week in served.items():
                if week > lag:
                    self.assertIn(source, r["composite_inputs"], sid)
                    continue
                self.assertNotIn(source, r["composite_inputs"], sid)
                self.assertTrue(r["composite_excluded"][source].startswith(f"not yet published for Week {lag + 1}"),
                                f"{sid} {source}: {r['composite_excluded'][source]}")


class FixtureTodayPinTest(unittest.TestCase):
    """JEG-791: _fixture_today must return a date in the data's content week,
    not the build week.  When the chain builds in week N+1 but the served
    charts are still week N, pinning to built_at puts the page in week N+1
    and the content-week check fails."""

    def test_pin_uses_data_week_not_build_week(self):
        """Negative-tests the old behaviour: using built_at as the pin date
        fails when built_at is in a newer week than the data.  Writes a
        temporary fixture with a future built_at, calls _fixture_today on
        it, and verifies the pin is in the data's week."""
        from nfl_week import REGULAR_SEASON_WEEKS, content_week, content_week_start, section_content_week
        from datetime import date as _date, timedelta
        fixture_path = DIST / FIXTURE_ASSET
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        data_weeks = [w for s in (fixture.get("sources") or {}).values()
                      if (w := section_content_week(s)) is not None]
        if not data_weeks:
            self.skipTest("no dated source sections")
        data_week = max(data_weeks)
        if data_week == REGULAR_SEASON_WEEKS:   # JEG-2116: no week follows it, so stand on the week before
            data_week -= 1
            fixture["sources"] = {"fantasycalc": {"week_designated": f"Week {data_week}"}}
        original = fixture_path.read_text(encoding="utf-8")
        try:
            # Simulate a built_at one week ahead of the data.
            next_tuesday = content_week_start(data_week + 1)
            future_date = next_tuesday + timedelta(days=1)
            fixture["built_at"] = future_date.isoformat() + "T00:00:00+00:00"
            fixture_path.write_text(json.dumps(fixture, separators=(",", ":")))
            build_week = content_week(future_date)
            self.assertEqual(build_week, data_week + 1,
                             "simulated built_at should be in the next week")
            # The OLD code would return built_at[:10] in week data_week+1.
            old_pin_week = content_week(future_date)
            self.assertGreater(old_pin_week, data_week,
                               "the old pin (built_at) is in a newer week than the data")
            # The NEW code uses the data's content week.
            pin = _fixture_today()
            pin_week = content_week(_date.fromisoformat(pin))
            self.assertEqual(pin_week, data_week,
                             f"_fixture_today pin {pin} should be in data week {data_week}, "
                             f"got week {pin_week}")
        finally:
            fixture_path.write_text(original)

    def test_override_fixture_controls_the_pin_without_rewriting_dist(self):
        from nfl_week import content_week, content_week_start
        from datetime import date as _date
        fixture_path = DIST / FIXTURE_ASSET
        original = fixture_path.read_bytes()
        fixture = {"built_at": content_week_start(8).isoformat() + "T00:00:00Z",
                   "sources": {"fantasycalc": {"week_designated": "Week 6"}}}
        self.assertEqual(content_week(_date.fromisoformat(_fixture_today(fixture))), 6)
        self.assertEqual(fixture_path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
