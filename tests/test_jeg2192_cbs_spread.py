"""JEG-2192: CBS's rest-of-season total is spread over the games the player's team has left.

Jeremy, 2026-12-24, "A": "Spread CBS's total over all the remaining weeks, as we do for ESPN. Adams would drop from
14.4 to about 0.5." CBS projected Davante Adams for 1 of 3 games, and the old rate (total / CBS's own games) priced
them as if they played every week.

Captures reads 9 real CBS captures (tests/fixtures/jeg2192_cbs_captures.json): a Thursday, Friday, Saturday, Sunday
evening, Monday and Tuesday of a bye week, a Wednesday with traded players, and 2026-12-24. The rest run the real
bake, leg, section, fidelity pulse and saved weeks on small inputs.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "pipelines" / "lib", ROOT / "pipelines", ROOT):
    sys.path.insert(0, str(_p))

import annotate_cbsros_ppg  # noqa: E402
import bake_players  # noqa: E402
import build_cbsros_ddf_leg as cbs_leg  # noqa: E402
import build_cbsros_section_from_ddf_leg as cbs_section  # noqa: E402
import build_razzball_ddf_leg as rz_leg  # noqa: E402
import build_source_fidelity as bsf  # noqa: E402
import build_week_history as history  # noqa: E402
import cbsros_games as cg  # noqa: E402
import fidelity_pulse as fp  # noqa: E402
from canonical_players import Registry  # noqa: E402
from fidelity_sources import cbsros as pulse_module  # noqa: E402
from games_remaining import games_in_window, load_byes  # noqa: E402
from nfl_week import current_nfl_week  # noqa: E402
from tests import test_bake_today_unboundlocal as bake_harness  # noqa: E402
from tests._razzball_hold import hold_on  # noqa: E402

SCORINGS = ("standard", "half_ppr", "ppr")
BYES = load_byes()[0]
CAPTURES = json.loads((ROOT / "tests" / "fixtures" / "jeg2192_cbs_captures.json").read_text(encoding="utf-8"))
DAY = "2026-12-24"  # Thursday of Week 16: every team has 3 games left (Weeks 16, 17 and 18)


def schedule_left(day: str) -> tuple[dict[str, int], set[str]]:
    """From the kickoff times alone: ({team: games not over at the capture}, teams playing or just finished)."""
    at = datetime.fromisoformat(CAPTURES["captures"][day]["pulled_at"].replace("+00", "+00:00"))
    left, playing = dict.fromkeys(BYES, 0), set()
    for _week, kickoff, home, away in CAPTURES["games"]:
        start = datetime.fromisoformat(kickoff.replace("Z", "+00:00")).astimezone(timezone.utc)
        for team in (home, away):
            left[team] += at < start + timedelta(hours=3, minutes=30)
            if start <= at < start + timedelta(hours=8):
                playing.add(team)
    return left, playing


class Captures(unittest.TestCase):
    def spread(self, day):
        rows = CAPTURES["captures"][day]["rows"]
        return rows, *cg.spread_players(
            {k: {"ppr": pg} for k, _t, _gp, _total, pg in rows},
            {k: {"gp": gp, "ros": {"ppr": total}} for k, _t, gp, total, _pg in rows},
            {k: t for k, t, *_ in rows}, day, BYES)

    def test_the_count_is_the_schedules_on_every_day_of_the_week(self):
        for day in CAPTURES["captures"]:
            with self.subTest(day):
                _rows, _rates, _games, counts, problems = self.spread(day)
                left, playing = schedule_left(day)
                self.assertEqual([], problems)
                self.assertEqual(set(BYES), set(counts))
                self.assertEqual({}, {t: (n, left[t]) for t, n in counts.items() if n != left[t] and t not in playing})
                self.assertEqual({}, {t: (n, left[t]) for t, n in counts.items() if abs(n - left[t]) > 1})

    def test_a_player_projected_for_every_team_game_never_moves(self):
        for day in CAPTURES["captures"]:
            with self.subTest(day):
                rows, rates, games, counts, _problems = self.spread(day)
                full = [r for r in rows if r[2] >= counts[r[1]]]
                self.assertGreater(len(full), 300)
                self.assertEqual([], [r for r in full if rates[r[0]]["ppr"] != r[4] or r[0] in games])

    def test_nobodys_rate_is_ever_raised(self):
        for day in CAPTURES["captures"]:
            rows, rates, _games, _counts, _problems = self.spread(day)
            self.assertEqual([], [r for r in rows if r[4] >= 0 and rates[r[0]]["ppr"] > r[4]], day)

    def test_our_own_calendar_would_have_moved_healthy_players(self):
        """Why the count comes from the capture. On Friday 2026-11-20 CBS has dropped Thursday's game; the content
        week still counts it."""
        rows, rates, _games, counts, _problems = self.spread("2026-11-20")
        week = current_nfl_week(date(2026, 11, 20))
        wrong = {t for t in counts if games_in_window(t, (week, 18), BYES) != counts[t]}
        self.assertTrue(wrong)
        moved = [r for r in rows if r[1] in wrong and r[2] == counts[r[1]]]
        self.assertGreater(len(moved), 10)
        self.assertEqual([], [r for r in moved if rates[r[0]]["ppr"] != r[4]])

    def test_sunday_evening_counts_differ_by_team(self):
        _rows, _rates, _games, counts, _problems = self.spread("2026-11-22")
        week = current_nfl_week(date(2026, 11, 22))
        dropped = {t for t in counts if counts[t] == games_in_window(t, (week + 1, 18), BYES)
                   and games_in_window(t, (week, 18), BYES) != counts[t]}
        still = {t for t in counts if counts[t] == games_in_window(t, (week, 18), BYES) and BYES[t] != week}
        self.assertTrue(dropped)
        self.assertTrue(still)

    def test_december_24_spreads_the_players_cbs_projects_for_fewer_games(self):
        rows, rates, games, counts, _problems = self.spread(DAY)
        self.assertEqual({3}, set(counts.values()))
        self.assertEqual({r[0] for r in rows if r[2] < 3}, set(games))
        for key, _team, gp, total, _pg in rows:
            if gp < 3:
                self.assertAlmostEqual(total / 3, rates[key]["ppr"], places=6)


class Rule(unittest.TestCase):
    def one(self, gp, mates=(3,) * 8, team="LA", day=DAY, total=14.4):
        rates = {1: {"ppr": round(total / gp, 3)}}
        details = {1: {"gp": gp, "ros": {"ppr": total}}}
        teams = {1: team}
        for i, g in enumerate(mates, 2):
            rates[i], details[i], teams[i] = {"ppr": 5.0}, {"gp": g, "ros": {"ppr": 5.0 * g}}, "LA"
        return cg.spread_players(rates, details, teams, day, BYES)

    def test_one_of_three_games(self):
        rates, games, _counts, _problems = self.one(1)
        self.assertEqual(4.8, rates[1]["ppr"])
        self.assertEqual({1: {"projected": 1, "team": 3}}, games)

    def test_all_the_teams_games_keeps_cbs_own_digits(self):
        rates, games, _counts, _problems = self.one(3, total=20.0)
        self.assertEqual(6.667, rates[1]["ppr"])
        self.assertEqual({}, games)

    def test_more_games_than_the_team_never_raises_the_rate(self):
        rates, games, counts, _problems = self.one(4, total=20.0)
        self.assertEqual(3, counts["LA"])
        self.assertEqual(5.0, rates[1]["ppr"])
        self.assertEqual({}, games)

    def test_a_week_after_which_most_of_the_team_was_traded_or_hurt(self):
        """The larger count wins a tie, so a team half out this week still counts this week's game."""
        _rates, _games, counts, _problems = self.one(3, mates=(2, 2, 2, 3, 3))
        self.assertEqual(3, counts["LA"])

    def test_a_count_the_schedule_does_not_allow_is_not_used(self):
        rates, games, counts, problems = self.one(1, mates=(9,) * 8)
        self.assertNotIn("LA", counts)
        self.assertEqual(14.4, rates[1]["ppr"])
        self.assertEqual({}, games)
        self.assertEqual(1, len(problems))

    def test_no_team_keeps_cbs_own_number(self):
        for team in ("", None, "FA"):
            rates, games, _counts, _problems = self.one(1, team=team)
            self.assertEqual((14.4, {}), (rates[1]["ppr"], games))

    def test_week_18_is_counted(self):
        self.assertEqual((2, 4), cg.schedule_range("LA", DAY, BYES))
        self.assertEqual((0, 2), cg.schedule_range("LA", "2027-01-07", BYES))

    def test_a_snapshot_without_totals_gives_the_same_rate(self):
        games = {"projected": 2, "team": 3}
        self.assertEqual(cg.spread_rate(12.3, 24.6, games), cg.spread_rate(12.3, None, games))


# key, name, pos, team, ESPN eligible, CBS (gp, standard total, receptions), Razzball full PPR per game
PLAYERS = [(66, "Davante Adams", "WR", "LA", 1, 10.4, 4.0, (5.0, 6.6, 8.1)),
           (2, "Healthy Receiver", "WR", "LA", 3, 30.0, 12.0, (10.0, 12.0, 14.0)),
           (3, "Healthy Runner", "RB", "LA", 3, 40.0, 6.0, (13.0, 14.0, 15.0)),
           (4, "Healthy Passer", "QB", "LA", 3, 50.0, 0.0, (17.0, 17.0, 17.0)),
           (5, "Stale Count", "TE", "LA", 4, 20.0, 8.0, (5.0, 6.0, 7.0))]
SLUG = {k: n.lower().replace(" ", "-") for k, n, *_ in PLAYERS}


class ChartIdentity:
    """The chart's own names, for the leg."""
    slug_for = staticmethod(SLUG.get)

    @staticmethod
    def resolve(norm, pos):
        return next(((k, "exact", None) for k, n, *_ in PLAYERS if norm == n.lower()), (None, "unmatched", None))


def cbs_rows():
    out = []
    for k, name, pos, team, gp, std, rec, _rz in PLAYERS:
        ros = {"standard": std, "half_ppr": std + rec / 2, "ppr": std + rec}
        out.append({"player_key": k, "player_name": name, "player_norm": name.lower(), "pos": pos, "team": team,
                    "gp": float(gp), "receptions": rec, "cbs_snapshot_date": DAY,
                    **{f"ros_{s}": ros[s] for s in SCORINGS}, **{f"per_game_{s}": round(ros[s] / gp, 3) for s in SCORINGS}})
    return out


class EndToEnd(unittest.TestCase):
    """The bake, then everything that reads the same capture."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = d = Path(tmp.name)
        args = bake_harness._args(tmp.name)
        with open(args.espn_csv, newline="", encoding="utf-8") as fh:
            template = list(csv.DictReader(fh))[1]
        with open(args.espn_csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(template))
            w.writeheader()
            for _k, name, pos, team, *_ in PLAYERS:
                w.writerow({**template, "player": name, "pos": pos, "team": team, "eligible": "True"})
        cls.cbs, cls.rz = d / "cbs.json", d / "rz.json"
        cls.cbs.write_text(json.dumps({"vintage_date": DAY, "rows": cbs_rows()}), encoding="utf-8")
        cls.rz.write_text(json.dumps({"vintage_date": DAY, "rows": [
            {"player_key": k, "player_name": n, "player_norm": n.lower(), "pos": pos, "team": team,
             "rz_std_ppg": rz[0], "rz_half_ppr_ppg": rz[1], "rz_ppr_ppg": rz[2]}
            for k, n, pos, team, *_x, rz in PLAYERS]}), encoding="utf-8")
        args.cbsros_snapshot, args.razzball_snapshot = str(cls.cbs), str(cls.rz)
        args.raw_sources_dir, args.comparison_fixture = str(d / "raw"), None
        teams = {t["abbreviation"]: t["id"] for t in bake_harness._schedule_from_bye_table()[0]}
        cls.registry = Registry([{"player_key": k, "full_name": n, "position": pos, "active": True,
                                  "team_id": teams[team]} for k, n, pos, team, *_ in PLAYERS])
        (d / "snapshots").mkdir()
        (d / "current").mkdir()
        with patch.object(bake_players, "SNAPSHOT_DIR", d / "snapshots"), \
             patch.object(bake_players, "FIXTURE_DIR", d / "current"), \
             patch.object(bake_players, "load_registry", return_value=cls.registry), \
             patch.object(bake_players, "query_all", side_effect=bake_harness._fake_query_all), \
             patch.object(bake_players, "load_preseason_ecr_ranks",
                          return_value=({}, {"resolved": 0, "unmatched": 0})), \
             patch.object(bake_players, "annotate_rows", lambda players, ranks: None), \
             patch.object(bake_players, "build_dataset_status", side_effect=bake_harness._stub_dataset_status):
            bake_players.bake(args)
        cls.players = d / "current" / "players.json"
        cls.doc = json.loads(cls.players.read_text(encoding="utf-8"))
        cls.rows = {p["player_key"]: p for p in cls.doc["players"]}
        cls.fixture = d / "current" / "comparison-sources-data.json"
        cls.fixture.write_text(json.dumps({"player_keys": {s: k for k, s in SLUG.items()}, "sources": {}}),
                               encoding="utf-8")
        with patch.object(cbs_leg.FixtureIdentity, "from_fixture", return_value=ChartIdentity):
            cls.lists = {s: cbs_leg.load_cbsros_lists(cls.cbs, s, cls.fixture)[0] for s in SCORINGS}

    def leg(self, scoring):
        return {r["player_key"]: r for rows in self.lists[scoring].values() for r in rows}

    def site(self, with_games=True):
        combos = {f"{short}_12": {"native": {SLUG[k]: round(r["x"], 6) for k, r in self.leg(s).items()}}
                  for s, short in (("standard", "standard"), ("half_ppr", "half"), ("ppr", "full"))}
        section = {"vintage": DAY, "combos": combos}
        if with_games:
            section["team_games"] = {SLUG[k]: r["team_games"] for k, r in self.leg("ppr").items() if r["team_games"]}
        return {"player_keys": {s: k for k, s in SLUG.items()}, "sources": {"cbsros": section}}

    def pulse(self, site_doc, rows=None):
        class Ident:
            reg = None

            def __getattr__(self, _attr):
                return lambda *a, **k: None
        store = type("Store", (), {"snapshot_rows": lambda self, mod, snap: []})()
        return fp.stage_projection_chart("cbsros", pulse_module, site_doc, None, store, Ident(),
                                         datetime(2026, 12, 25, tzinfo=timezone.utc), DAY, rows or cbs_rows())[0]

    def test_the_bake_divides_by_the_teams_games(self):
        adams = self.rows[66]
        self.assertEqual({"standard": 3.466667, "half_ppr": 4.133333, "ppr": 4.8}, adams["cbsros_ppg"])
        self.assertEqual({"projected": 1, "team": 3}, adams["cbsros_games"])
        self.assertEqual({"LA": 3}, self.doc["meta"]["cbsros_team_games"])
        for k in (2, 3, 4, 5):  # every team game, and one more than the team has
            row = next(r for r in cbs_rows() if r["player_key"] == k)
            self.assertEqual({s: row[f"per_game_{s}"] for s in SCORINGS}, self.rows[k]["cbsros_ppg"])
            self.assertNotIn("cbsros_games", self.rows[k])

    def test_the_razzball_hold_compares_with_the_published_cbs_rate(self):
        """Razzball's 5.0 / 6.6 / 8.1 was held as "54% of the ESPN/CBS mean" while CBS's rate was 10.4 to 14.4."""
        self.enterContext(hold_on())   # off as shipped (JEG-2190)
        espn = {"standard": 8.28, "half_ppr": 10.28, "ppr": 12.28}  # per game ESPN projects them to play
        rz = dict(zip(SCORINGS, (5.0, 6.6, 8.1)))
        own = {s: next(r for r in cbs_rows() if r["player_key"] == 66)[f"per_game_{s}"] for s in SCORINGS}
        self.assertIn("54% of the ESPN/CBS mean 9.3", bake_players.razzball_outlier_reason(rz, espn, own))
        self.assertIsNone(bake_players.razzball_outlier_reason(rz, espn, self.rows[66]["cbsros_ppg"]))
        row = {"rz_std_ppg": 5.0, "rz_half_ppr_ppg": 6.6, "rz_ppr_ppg": 8.1}
        self.assertIsNone(rz_leg.hold_reason(row, {"espn_ppg": espn, "cbsros_ppg": self.rows[66]["cbsros_ppg"]}))

    def test_the_chart_leg_prices_the_bakes_rate(self):
        for s in SCORINGS:
            self.assertEqual({k: self.rows[k]["cbsros_ppg"][s] for k in SLUG}, {k: r["x"] for k, r in self.leg(s).items()})

    def test_the_leg_follows_a_players_file_baked_before_the_rule(self):
        doc = json.loads(self.players.read_text(encoding="utf-8"))
        for p in doc["players"]:
            p.pop("cbsros_games", None)
        self.assertEqual({}, cg.baked_games(doc, DAY))
        self.assertEqual({}, cg.baked_games(self.doc, "2026-12-25"), "another capture's counts are never used")

    def test_the_leg_refuses_another_save_of_the_same_day(self):
        rows = [dict(r, gp=2.0) if r["player_key"] == 66 else r for r in cbs_rows()]
        other = self.dir / "other.json"
        other.write_text(json.dumps({"vintage_date": DAY, "rows": rows}), encoding="utf-8")
        with patch.object(cbs_leg.FixtureIdentity, "from_fixture", return_value=ChartIdentity), \
             self.assertRaisesRegex(SystemExit, "Davante Adams"):
            cbs_leg.load_cbsros_lists(other, "ppr", self.fixture)

    def test_the_pulse_stays_green_on_a_new_chart_and_on_an_old_one(self):
        self.assertEqual({"davante-adams": 3}, self.site()["sources"]["cbsros"]["team_games"])
        st = self.pulse(self.site())
        self.assertEqual("green", st["status"], st["summary"])
        old = self.site(with_games=False)
        for s, short in (("standard", "standard"), ("half_ppr", "half"), ("ppr", "full")):
            old["sources"]["cbsros"]["combos"][f"{short}_12"]["native"] = {
                SLUG[r["player_key"]]: r[f"per_game_{s}"] for r in cbs_rows()}
        st = self.pulse(old)
        self.assertEqual("green", st["status"], st["summary"])

    def test_the_pulse_is_red_when_the_chart_is_wrong(self):
        self.assertEqual("red", self.pulse(self.site(with_games=False))["status"], "spread with no count given")
        wrong = self.site()
        wrong["sources"]["cbsros"]["team_games"]["davante-adams"] = 9  # no team has 9 games left
        for combo, total in (("standard_12", 10.4), ("half_12", 12.4), ("full_12", 14.4)):
            wrong["sources"]["cbsros"]["combos"][combo]["native"]["davante-adams"] = round(total / 9, 6)
        self.assertEqual("red", self.pulse(wrong)["status"])

    def test_the_source_check_page_uses_the_same_rate(self):
        class Client:
            def get_all(self, table, params=""):
                return [{"cbs_snapshot_date": DAY}] if "&order" in params else cbs_rows()
        repo = self.dir / "repo"
        (repo / "data" / "fixtures" / "current").mkdir(parents=True, exist_ok=True)
        (repo / "pipelines").mkdir(exist_ok=True)
        (repo / "data" / "fixtures" / "current" / "players.json").write_text(self.players.read_text(encoding="utf-8"),
                                                                             encoding="utf-8")
        with patch.object(bsf, "REPO", repo):
            natives, _vintage = bsf.load_cbsros_db_natives(sbclient=Client())
        self.assertEqual({k: self.rows[k]["cbsros_ppg"]["ppr"] for k in SLUG},
                         {k: natives[(n.lower(), "ppr")] for k, n, *_ in PLAYERS})

    def test_the_saved_week_is_one_version(self):
        """The table read of the served capture gives the numbers players.json serves."""
        snap = {"src": "cbsros", "snap": DAY, "cd": DAY, "pulled_at": DAY + "T23:35:00Z",
                "ppg": {str(r["player_key"]): [r[f"per_game_{s}"] for s in SCORINGS] for r in cbs_rows()},
                "cbs": {str(r["player_key"]): {"gp": r["gp"], "ros": {s: r[f"ros_{s}"] for s in SCORINGS}}
                        for r in cbs_rows()}}
        served = next(e for e in history.projection_entries_from_players(self.doc, "players.json")
                      if e["source"] == "cbsros")
        with patch.object(history, "CBS_SPREAD_SINCE", DAY):
            entry = history.projection_entries_from_tables(history.spread_cbs_snapshots([snap], self.doc))[0]
        self.assertEqual(history.fingerprint(served), history.fingerprint(entry))
        # A capture from before the rule keeps what it was priced on.
        with patch.object(history, "CBS_SPREAD_SINCE", "2026-12-25"):
            entry = history.projection_entries_from_tables(history.spread_cbs_snapshots([snap], self.doc))[0]
        self.assertEqual([10.4, 12.4, 14.4], entry["ppg"]["66"])

    def test_the_manual_annotation_gives_the_same_rows(self):
        doc = json.loads(self.players.read_text(encoding="utf-8"))
        for p in doc["players"]:
            p.pop("cbsros_games", None)
            p["cbsros_ppg"] = {s: 1.0 for s in SCORINGS}
        path = self.dir / "annotate.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        with patch.object(annotate_cbsros_ppg, "load_registry", return_value=self.registry), \
             patch.object(annotate_cbsros_ppg, "_latest_cbsros_snapshot", return_value=self.cbs), \
             patch.object(annotate_cbsros_ppg, "FIXTURE", path), \
             patch.object(annotate_cbsros_ppg, "SNAPSHOT_DIR", self.dir / "snapshots"):
            annotate_cbsros_ppg.main()
        got = {p["player_key"]: p for p in json.loads(path.read_text(encoding="utf-8"))["players"]}
        for k in SLUG:
            self.assertEqual((self.rows[k]["cbsros_ppg"], self.rows[k].get("cbsros_games")),
                             (got[k]["cbsros_ppg"], got[k].get("cbsros_games")))


class Texts(unittest.TestCase):
    """No reader text or current doc says CBS's total is divided by CBS's own games."""

    #: "divides by CBS's games", "total / gp", "ROS/gp", "CBS uses player games".
    OLD_RULE = re.compile(
        r"divide[sd]? (?:[\w' ]+ )?by (?:CBS(?:'s|\u2019s)?|its|their|the player's|the player\u2019s) (?:own )?(?:projected )?(?:games|gp)\b"
        r"|(?:total|totals|ROS|points) ?(?:/|\u00f7) ?(?:CBS's |its own |its )?(?:gp|games)\b", re.I)
    READER = ("app/v2", "app/next", "app/public-preview", "app/values-explainer", "app/trade-value-chart/assets",
              "supabase/functions/mcp", "supabase/functions/get-values", "config/public_build")
    SUFFIXES = {".js", ".mjs", ".ts", ".html", ".md", ".json"}

    def test_the_source_trace_states_the_new_rule(self):
        js = (ROOT / "app" / "v2" / "audit-source.js").read_text(encoding="utf-8")
        step = js[js.index('step("What CBS publishes"'):js.index("JEG-2174", js.index('step("What CBS publishes"'))]
        self.assertIn("divides by the games the player's team has left", step)
        self.assertIsNone(self.OLD_RULE.search(step))

    def test_no_reader_text_states_the_old_rule(self):
        found, read = [], 0
        for folder in self.READER:
            for path in sorted((ROOT / folder).rglob("*")):
                # Data files carry the last build's own note until the next rebuild rewrites it.
                if path.suffix not in self.SUFFIXES or path.name in ("comparison-sources-data.json", "players.json"):
                    continue
                read += 1
                for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    hit = self.OLD_RULE.search(line)
                    if hit and re.search(r"\bCBS\b|cbsros", line):
                        found.append(f"{path.relative_to(ROOT)}:{n}: {hit.group(0)}")
        self.assertGreater(read, 50)
        self.assertEqual([], found)

    def test_the_scan_knows_the_old_sentences(self):
        for old in ("per projected reception, then divides by CBS's games to get points per game",
                    "per game = total / gp", "per-game = ROS/gp"):
            self.assertIsNotNone(self.OLD_RULE.search(old), old)

    def test_the_public_build_leaves_the_source_trace_out(self):
        manifest = json.loads((ROOT / "config" / "public_build" / "manifest.json").read_text(encoding="utf-8"))
        self.assertIn("v2/audit-source.js", manifest["dropped"])


if __name__ == "__main__":
    unittest.main()
