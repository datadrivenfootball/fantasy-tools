"""JEG-2217: a Sleeper record's name matches a row with or without its accents.

Sleeper spells player 13356 "Trebor Peña"; public.players had 3224 "Trebor Pena". The
refresh found no row for the accented name and inserted a second one (4704, merged into
3224 on 2027-01-01). The bake ties Sleeper's players to rows by the same rule, so
after the merge it could not place the player at all.

Rows and records here are synthetic copies: the committed players.json keeps both rows
until next season's first bake.
"""
from __future__ import annotations

import sys
import unicodedata
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for _dir in (ROOT / "pipelines" / "lib", ROOT / "pipelines", ROOT):
    sys.path.insert(0, str(_dir))

import bake_players  # noqa: E402
import nfl_universe  # noqa: E402
import player_aliases  # noqa: E402
import sync_players_active  # noqa: E402
import sync_sleeper_players  # noqa: E402
from build_ddf_two_tier_leg import FixtureIdentity  # noqa: E402
from canonical_players import (  # noqa: E402
    Registry, norm_player_name, resolve, resolve_skill, resolve_with_reason, sleeper_key,
)
from player_key_index import PlayerIndex  # noqa: E402


def row(key, name, pos="WR", active=True):
    return {"player_key": key, "full_name": name, "position": pos, "active": active}


def base(**players):
    """A Sleeper identity base: p13356=("Trebor Peña", "WR", "JAX") -> id 13356."""
    return {"schema": "sleeper-identity-base-v2", "meta": {"pulled_at": "2026-12-31T09:17:11+00:00"}, "by_name": {},
            "by_sleeper_id": {k[1:]: {"name": n, "pos": p, "team": t, "active": True, "status": "Active",
                                      "last_news": "2026-12-20"} for k, (n, p, t) in players.items()}}


PENA = row(3224, "Trebor Pena")
SLEEPER = base(p13356=("Trebor Peña", "WR", "JAX"))


def plan(players, rows, known=()):
    return sync_sleeper_players.plan(players, Registry(rows), set(known), {"JAX": "team-jax"})


class OneRowTest(unittest.TestCase):
    """The table after the merge: 3224 only."""

    def test_a_sleeper_record_reaches_3224_for_each_way_to_write_the_name(self):
        reg = Registry([PENA])
        for name in ("Trebor Peña", unicodedata.normalize("NFD", "Trebor Peña"), "TREBOR PEÑA", "Trebor Peña Jr.",
                     "Trebor Pena"):
            with self.subTest(name=ascii(name)):
                self.assertEqual(3224, sleeper_key(name, "WR", reg))
        self.assertIsNone(sleeper_key("Trebor Peña", "QB", reg))
        self.assertIsNone(sleeper_key("Trebor Peñas", "WR", reg))
        self.assertEqual(3224, sleeper_key("Trebor Pena", "WR", Registry([row(3224, "Trebor Peña")])))

    def test_an_accent_does_not_hide_a_nickname_or_an_alias(self):
        self.addCleanup(player_aliases._reset_for_tests)
        player_aliases._reset_for_tests({norm_player_name("Trebbie Pena"): {
            "alias": "Trebbie Pena", "player_key": 3224, "full_name": "Trebor Peña", "pos": "WR"}})
        self.assertEqual(3224, sleeper_key("Trebbie Peña", "WR", Registry([row(3224, "Trebor Peña")])))
        self.assertEqual(7, sleeper_key("Kénny Example", "RB", Registry([row(7, "Kenneth Example", "RB")])))

    def test_a_feed_with_only_a_name_goes_to_review(self):
        """ESPN, CBS and Razzball give no Sleeper id, so nothing shows who the name is."""
        for feed, table in (("Trebor Peña", "Trebor Pena"), ("Trebor Pena", "Trebor Peña")):
            with self.subTest(feed=ascii(feed)):
                reg = Registry([row(3224, table)])
                self.assertEqual((None, "unmatched"), resolve_with_reason(feed, "WR", reg))
                self.assertIsNone(resolve_skill(feed, reg))
                index = PlayerIndex([row(3224, table)], SLEEPER)
                self.assertEqual((None, "name: unmatched"), index.resolve_name(feed, "WR"))
                self.assertEqual((None, "name: unmatched"), index.resolve_espn("77", feed, "WR"))

    def test_the_id_index_places_sleepers_record(self):
        entry, how = PlayerIndex([PENA], SLEEPER).resolve_sleeper("13356", "Trebor Peña", "WR")
        self.assertEqual((3224, "name"), (entry["player_key"], how))

    def test_the_insert_step_adds_no_second_row(self):
        out = plan(SLEEPER, [PENA])
        self.assertEqual(([], [], 0), (out["insert"], out["skipped"], out["n_missing"]))

    def test_the_bake_ties_sleepers_record_to_3224(self):
        keys, unkeyed = bake_players.nfl_universe_keys(SLEEPER, Registry([PENA]))
        self.assertEqual([], unkeyed)
        self.assertEqual({3224}, set(keys))
        self.assertEqual(("Trebor Peña", "13356", "practice_squad"),
                         tuple(keys[3224][k] for k in ("name", "sleeper_id", "roster_status")))


class NeverASecondRowTest(unittest.TestCase):
    """Names the resolver leaves open are listed for review, as same-spelled ones are."""

    def test_the_name_is_on_two_rows(self):
        out = plan(SLEEPER, [PENA, row(9001, "Trebor Pena")])
        self.assertEqual([], out["insert"])
        self.assertEqual(["13356"], [s["sleeper_id"] for s in out["skipped"]])

    def test_two_new_players_differ_only_by_an_accent(self):
        out = plan(base(p1=("José Example", "WR", "JAX"), p2=("Jose Example", "WR", "JAX"),
                        p3=("Someone Else", "WR", "JAX")), [PENA])
        self.assertEqual(["Someone Else"], [r["full_name"] for r in out["insert"]])
        self.assertEqual(["1", "2"], [s["sleeper_id"] for s in out["skipped"]])


class TwoPeopleTest(unittest.TestCase):
    PAIR = base(p1=("Jose Example", "WR", "JAX"), p2=("José Example", "WR", "KC"))

    def test_each_has_a_row(self):
        rows = [row(11, "Jose Example"), row(12, "José Example")]
        reg = Registry(rows)
        self.assertEqual([11, 12], [resolve(n, "WR", reg) for n in ("Jose Example", "José Example")])
        keys, unkeyed = bake_players.nfl_universe_keys(self.PAIR, reg)
        self.assertEqual(({11: "1", 12: "2"}, []), ({k: r["sleeper_id"] for k, r in keys.items()}, unkeyed))
        self.assertEqual(0, plan(self.PAIR, rows)["n_missing"])

    def test_one_has_a_row_and_the_other_does_not_take_it(self):
        for name, own, other in (("Jose Example", "1", "2"), ("José Example", "2", "1")):
            with self.subTest(row=name):
                keys, unkeyed = bake_players.nfl_universe_keys(self.PAIR, Registry([row(11, name)]))
                self.assertEqual({11: own}, {k: r["sleeper_id"] for k, r in keys.items()})
                self.assertEqual([other], [r["sleeper_id"] for r in unkeyed])
                out = plan(self.PAIR, [row(11, name)])
                self.assertEqual(([], [other]), (out["insert"], [s["sleeper_id"] for s in out["skipped"]]))


class AccentOnlyTieTest(unittest.TestCase):
    """A new Sleeper player reaches a row only without accents. Unless the row is active, at
    his position, free of another Sleeper id and claimed by him alone, he is someone else until
    reviewed: no row in the bake, no insert, and listed by the insert step."""

    NEW = {"p2": ("José Example", "WR", "KC")}
    OLD_LEFT = ("Jose Example", "WR", None)  # no club and no news: outside the active universe

    def base_with_old(self):
        out = base(p1=self.OLD_LEFT, **self.NEW)
        out["by_sleeper_id"]["1"].update(active=False, status="Inactive", last_news="2024-01-01")
        self.assertEqual({"2"}, set(nfl_universe.active_universe(out)))
        return out

    def assert_reviewed(self, players, rows, sids=("2",), why=""):
        keys, unkeyed = bake_players.nfl_universe_keys(players, Registry(rows))
        self.assertEqual(({}, list(sids)), (keys, [r["sleeper_id"] for r in unkeyed]))
        out = plan(players, rows)
        self.assertEqual(([], list(sids)), (out["insert"], [s["sleeper_id"] for s in out["skipped"]]))
        for s in out["skipped"]:
            self.assertIn(why, s["reason"])

    def test_the_row_is_inactive(self):
        self.assert_reviewed(base(**self.NEW), [row(9011, "Jose Example", active=False)], why="active at his position")

    def test_the_row_has_another_skill_position(self):
        self.assert_reviewed(base(**self.NEW), [row(9011, "Jose Example", "RB")], why="active at his position")

    def test_the_rows_player_left_the_active_list(self):
        self.assert_reviewed(self.base_with_old(), [row(9011, "Jose Example")], why="Sleeper id 1 also claims")

    def test_the_row_holds_another_sleeper_id(self):
        rows = [{**row(9011, "Jose Example"), "sleeper_id": "1"}]
        self.assert_reviewed(base(**self.NEW), rows, why="belongs to Sleeper id 1")

    def test_the_idmap_ties_the_row_to_another_sleeper_id(self):
        reg, players = Registry([row(9011, "Jose Example")]), base(**self.NEW)
        refused = nfl_universe.refused_accent_ties(players, reg, {"1": 9011})
        self.assertEqual({}, bake_players.nfl_universe_keys(players, reg, refused)[0])
        out = sync_sleeper_players.plan(players, reg, set(), {}, {"1": 9011})
        self.assertEqual(([], ["2"]), (out["insert"], [s["sleeper_id"] for s in out["skipped"]]))

    def test_two_new_players_and_one_plain_row(self):
        self.assert_reviewed(base(p2=("Josè Example", "WR", "JAX"), p3=("José Example", "WR", "KC")),
                             [row(9011, "Jose Example")], ("2", "3"), "also claims the row")

    def test_his_id_is_on_another_row(self):
        self.assert_reviewed(base(**self.NEW), [row(9011, "Jose Example"), {**row(9012, "Joe Other"), "sleeper_id": "2"}],
                             why="his Sleeper id is on player_key 9012")

    def test_a_refused_player_with_a_known_id_is_still_listed(self):
        out = plan(base(**self.NEW), [row(9011, "Jose Example", active=False)], known={"2"})
        self.assertEqual(([], ["2"]), (out["insert"], [s["sleeper_id"] for s in out["skipped"]]))

    def test_the_row_that_meets_every_condition_is_his(self):
        for own_id in (None, "2"):
            with self.subTest(sleeper_id=own_id):
                rows = [{**row(9011, "Jose Example"), "sleeper_id": own_id}]
                keys, unkeyed = bake_players.nfl_universe_keys(base(**self.NEW), Registry(rows))
                self.assertEqual(({9011}, []), (set(keys), unkeyed))
                out = plan(base(**self.NEW), rows)
                self.assertEqual(([], []), (out["insert"], out["skipped"]))

    def test_his_club_is_not_given_to_the_old_players_row(self):
        players, reg = self.base_with_old(), Registry([row(9011, "Jose Example")])
        with patch.object(nfl_universe, "lost_its_clubs", return_value=False):
            clubs = nfl_universe.listed_clubs(
                players, None, lambda n, p: nfl_universe.sleeper_key(n, p, reg), 1,
                nfl_universe.refused_accent_ties(players, reg))
        self.assertEqual({9011: ""}, clubs)

    def test_a_record_outside_the_skill_positions_needs_no_name(self):
        players = {"by_sleeper_id": {"1": {"pos": "K"}, "2": {"pos": None}}}
        self.assertEqual({}, nfl_universe.refused_accent_ties(players, Registry([PENA])))

    def test_the_active_flag_follows_the_rows_own_player(self):
        """sync_players_active writes players.active: an inactive row isn't turned on for the
        new player, and the old player's row is still turned off."""
        players = self.base_with_old()
        out = sync_players_active.plan(players, [row(9011, "Jose Example", active=False)])
        self.assertEqual([], out["activate"])
        out = sync_players_active.plan(players, [{**row(9011, "Jose Example"), "metadata": {"sleeper_id": "1"}}])
        self.assertEqual([9011], [r["player_key"] for r in out["deactivate"]])
        out = sync_players_active.plan(SLEEPER, [PENA])
        self.assertEqual(1, out["n_universe_resolved"])


class ExactNameTest(unittest.TestCase):
    """The same spelling is matched as before: none of the conditions above apply to it."""

    def test_an_exact_match_keeps_the_row(self):
        for name in ("Jose Example", "José Example"):
            players = base(p2=(name, "WR", "KC"))
            for change in ({}, {"active": False}, {"position": "RB"}, {"sleeper_id": "1"}):
                with self.subTest(name=ascii(name), **change):
                    rows = [{**row(9011, name), **change}]
                    self.assertEqual({9011}, set(bake_players.nfl_universe_keys(players, Registry(rows))[0]))
                    out = plan(players, rows)
                    self.assertEqual(([], [], 0), (out["insert"], out["skipped"], out["n_missing"]))

    def test_two_players_with_one_spelling_go_to_the_one_on_a_club(self):
        players = base(p1=("Jose Example", "WR", None), p2=("Jose Example", "WR", "KC"))
        keys, _ = bake_players.nfl_universe_keys(players, Registry([row(9011, "Jose Example")]))
        self.assertEqual({9011: "2"}, {k: r["sleeper_id"] for k, r in keys.items()})


class SealedPlayersJsonTest(unittest.TestCase):
    """players.json keeps 3224 and 4704 until next season's first bake. Dropping accents
    inside norm_player_name would make both ambiguous and take Razzball's row off 3224."""

    ROWS = [PENA, row(4704, "Trebor Peña")]

    def test_each_row_keeps_its_own_name(self):
        reg = Registry(self.ROWS)
        for name, key in (("Trebor Pena", 3224), ("Trebor Peña", 4704)):
            self.assertEqual((key, "ok"), resolve_with_reason(name, "WR", reg))
            self.assertEqual(key, resolve_skill(name, reg))
        self.assertEqual({4704}, set(bake_players.nfl_universe_keys(SLEEPER, reg)[0]))

    def test_the_legs_still_price_3224(self):
        fixture = FixtureIdentity({"trebor pena": 3224, "trebor peña": 4704}, {3224: "WR", 4704: "WR"})
        self.assertEqual({}, fixture.ambiguous_forms())
        self.assertEqual((3224, "exact", None), fixture.resolve("trebor pena", "WR"))


if __name__ == "__main__":
    unittest.main()
