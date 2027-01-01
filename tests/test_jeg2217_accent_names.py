"""JEG-2217: a name matches with or without its accents.

Sleeper spells player 13356 "Trebor Peña"; public.players had 3224 "Trebor Pena". The
refresh found no row for the accented name and inserted a second one (4704, merged into
3224 on 2027-01-01). The bake ties Sleeper's players to rows by the same resolver, so
after the merge it could not place the player at all.

Rows and records here are synthetic copies: the committed players.json keeps both rows
until next season's first bake.
"""
from __future__ import annotations

import sys
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _dir in (ROOT / "pipelines" / "lib", ROOT / "pipelines", ROOT):
    sys.path.insert(0, str(_dir))

import bake_players  # noqa: E402
import legacy_identity  # noqa: E402
import player_aliases  # noqa: E402
import sync_sleeper_players  # noqa: E402
from build_ddf_two_tier_leg import FixtureIdentity  # noqa: E402
from canonical_players import Registry, norm_player_name, resolve, resolve_skill, resolve_with_reason  # noqa: E402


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

    def test_the_resolver_finds_3224_for_each_way_to_write_the_name(self):
        reg = Registry([PENA])
        for name in ("Trebor Peña", unicodedata.normalize("NFD", "Trebor Peña"), "TREBOR PEÑA", "Trebor Peña Jr.",
                     "Trebor Pena"):
            with self.subTest(name=ascii(name)):
                self.assertEqual((3224, "ok"), resolve_with_reason(name, "WR", reg))
                self.assertEqual(3224, resolve_skill(name, reg))
        self.assertEqual((None, "position_conflict"), resolve_with_reason("Trebor Peña", "QB", reg))
        self.assertEqual((None, "unmatched"), resolve_with_reason("Trebor Peñas", "WR", reg))

    def test_an_accented_row_is_found_by_the_plain_spelling(self):
        self.assertEqual(3224, resolve("Trebor Pena", "WR", Registry([row(3224, "Trebor Peña")])))

    def test_an_accent_does_not_hide_a_nickname_or_an_alias(self):
        self.addCleanup(player_aliases._reset_for_tests)
        player_aliases._reset_for_tests({norm_player_name("Trebbie Pena"): {
            "alias": "Trebbie Pena", "player_key": 3224, "full_name": "Trebor Peña", "pos": "WR"}})
        self.assertEqual(3224, resolve("Trebbie Peña", "WR", Registry([row(3224, "Trebor Peña")])))
        self.assertEqual(7, resolve("Kénny Example", "RB", Registry([row(7, "Kenneth Example", "RB")])))

    def test_the_insert_step_adds_no_second_row(self):
        out = plan(SLEEPER, [PENA])
        self.assertEqual(([], [], 0), (out["insert"], out["skipped"], out["n_missing"]))

    def test_the_bake_ties_sleepers_record_to_3224(self):
        keys, unkeyed = bake_players.nfl_universe_keys(SLEEPER, Registry([PENA]))
        self.assertEqual([], unkeyed)
        self.assertEqual({3224}, set(keys))
        self.assertEqual(("Trebor Peña", "13356", "practice_squad"),
                         tuple(keys[3224][k] for k in ("name", "sleeper_id", "roster_status")))

    def test_the_legacy_key_keeps_the_letter(self):
        self.assertEqual("trebor pena", legacy_identity.norm_name("Trebor Peña"))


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
