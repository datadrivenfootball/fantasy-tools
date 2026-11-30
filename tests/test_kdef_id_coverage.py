"""JEG-1738: deploy-gate for K and DST external ID coverage.

Asserts:
  1. All 32 active DST players have espn + yahoo + sleeper IDs in
     public.external_id_map.
  2. Every active K player that has a Sleeper external ID also has ESPN and
     Yahoo IDs, unless that player is on the justified allowlist below.

Allowlist justification: Sleeper's /v1/players/nfl endpoint does not carry
espn_id or yahoo_id cross-references for the 17 players named here. Their IDs
are not available from any source this backfill can resolve without a manual
ESPN/Yahoo roster scrape (JEG-1738).  Blake Grupe has no Sleeper ID in the DB
at all, so the K gate does not apply to him; he is listed for visibility only.

Requires SUPABASE_URL and SUPABASE_SERVICE_KEY in the environment.
Skipped when those vars are absent (CI without DB credentials).
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

# Players with Sleeper IDs for which Sleeper has no espn_id / yahoo_id.
# Adding a player here requires a comment explaining why it cannot be resolved.
K_NO_ESPN_YAHOO_ALLOWLIST: frozenset[str] = frozenset({
    # Sleeper cross-reference fields (espn_id / yahoo_id) are absent for these
    # players as of JEG-1738 (2026-11-30). No other public source provides a
    # cross-walk without an authenticated ESPN / Yahoo scrape.
    "Andy Borregales",    # sleeper=12713
    "Ben Sauls",          # sleeper=13066
    "Brandon Aubrey",     # sleeper=11533
    "Cade York",          # sleeper=8258
    "Cam Little",         # sleeper=11786
    "Cameron Dicker",     # sleeper=8259
    "Chad Ryland",        # sleeper=10955
    "Dominic Zvada",      # sleeper=13833
    "Drew Stevens",       # sleeper=13968
    "Jake Bates",         # sleeper=11539
    "Jake Moody",         # sleeper=10937
    "Joshua Karty",       # sleeper=11789
    "Riley Patterson",    # sleeper=7922
    "Ryan Fitzgerald",    # sleeper=12961
    "Trey Smack",         # sleeper=13545
    "Tyler Loop",         # sleeper=12711
    "Will Reichard",      # sleeper=11792
})

# Visible-only: no Sleeper ID, so the K gate does not apply.
K_NO_SLEEPER_ID: frozenset[str] = frozenset({
    "Blake Grupe",
})

HAS_CREDENTIALS = bool(
    os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_KEY")
)


@unittest.skipUnless(HAS_CREDENTIALS, "SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
class DSTCoverageTest(unittest.TestCase):
    """All 32 active DST players must have espn + yahoo + sleeper IDs."""

    @classmethod
    def setUpClass(cls):
        import gh_sbclient as sb

        # Source IDs
        rows = sb.get("data_sources", "?name=in.(espn,yahoo,sleeper)&select=id,name")
        cls.src = {r["name"]: r["id"] for r in rows}

        # DST players
        dst_rows = sb.get_all(
            "players",
            "?position=eq.DST&active=eq.true&select=id,full_name",
        )
        cls.dst_players = {r["id"]: r["full_name"] for r in dst_rows}

        # Existing IDs for each source
        cls.existing: dict[str, set[str]] = {}
        for name, sid in cls.src.items():
            id_rows = sb.get_all(
                "external_id_map",
                f"?source_id=eq.{sid}&entity_type=eq.player&select=entity_id",
            )
            cls.existing[name] = {r["entity_id"] for r in id_rows}

    def test_all_dst_have_espn(self):
        missing = [
            name
            for pid, name in self.dst_players.items()
            if pid not in self.existing.get("espn", set())
        ]
        self.assertEqual(
            missing, [],
            f"{len(missing)} DST missing ESPN IDs: {missing}",
        )

    def test_all_dst_have_yahoo(self):
        missing = [
            name
            for pid, name in self.dst_players.items()
            if pid not in self.existing.get("yahoo", set())
        ]
        self.assertEqual(
            missing, [],
            f"{len(missing)} DST missing Yahoo IDs: {missing}",
        )

    def test_all_dst_have_sleeper(self):
        missing = [
            name
            for pid, name in self.dst_players.items()
            if pid not in self.existing.get("sleeper", set())
        ]
        self.assertEqual(
            missing, [],
            f"{len(missing)} DST missing Sleeper IDs: {missing}",
        )

    def test_dst_count_is_32(self):
        self.assertEqual(
            len(self.dst_players),
            32,
            f"Expected 32 active DST players, found {len(self.dst_players)}",
        )


@unittest.skipUnless(HAS_CREDENTIALS, "SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
class KCoverageTest(unittest.TestCase):
    """Every active K with a Sleeper ID must also have ESPN and Yahoo IDs,
    unless it is on the explicit allowlist."""

    @classmethod
    def setUpClass(cls):
        import gh_sbclient as sb

        rows = sb.get("data_sources", "?name=in.(espn,yahoo,sleeper)&select=id,name")
        cls.src = {r["name"]: r["id"] for r in rows}

        k_rows = sb.get_all(
            "players",
            "?position=eq.K&active=eq.true&select=id,full_name",
        )
        cls.k_players = {r["id"]: r["full_name"] for r in k_rows}

        cls.existing: dict[str, set[str]] = {}
        for name, sid in cls.src.items():
            id_rows = sb.get_all(
                "external_id_map",
                f"?source_id=eq.{sid}&entity_type=eq.player&select=entity_id",
            )
            cls.existing[name] = {r["entity_id"] for r in id_rows}

    def test_k_with_sleeper_id_also_has_espn_or_is_allowlisted(self):
        sleeper_set = self.existing.get("sleeper", set())
        espn_set = self.existing.get("espn", set())
        violations = [
            name
            for pid, name in self.k_players.items()
            if pid in sleeper_set
            and pid not in espn_set
            and name not in K_NO_ESPN_YAHOO_ALLOWLIST
        ]
        self.assertEqual(
            violations, [],
            f"K players with Sleeper but no ESPN ID and not allowlisted: "
            f"{violations}",
        )

    def test_k_with_sleeper_id_also_has_yahoo_or_is_allowlisted(self):
        sleeper_set = self.existing.get("sleeper", set())
        yahoo_set = self.existing.get("yahoo", set())
        violations = [
            name
            for pid, name in self.k_players.items()
            if pid in sleeper_set
            and pid not in yahoo_set
            and name not in K_NO_ESPN_YAHOO_ALLOWLIST
        ]
        self.assertEqual(
            violations, [],
            f"K players with Sleeper but no Yahoo ID and not allowlisted: "
            f"{violations}",
        )

    def test_allowlist_is_not_stale(self):
        """Every name in the allowlist is still an active K player in the DB.

        Fails if a player was removed or renamed, prompting a cleanup of the
        allowlist.
        """
        active_names = set(self.k_players.values())
        stale = [n for n in K_NO_ESPN_YAHOO_ALLOWLIST if n not in active_names]
        self.assertEqual(
            stale, [],
            f"Allowlist entries no longer active: {stale}. Remove them or "
            f"update the name.",
        )


if __name__ == "__main__":
    unittest.main()
