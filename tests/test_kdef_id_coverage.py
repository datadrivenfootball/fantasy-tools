"""JEG-1738: deploy-gate for K and DST external ID coverage.

Asserts:
  1. All 32 active DST players have espn + yahoo + sleeper IDs in
     public.external_id_map.
  2. For every DST with both ESPN and Yahoo IDs:
       int(yahoo_id) + int(espn_id) == 84000
     i.e. yahoo = 100000 + espn_proTeamId, where espn_id = -16000 - proTeamId.
     Verified 2026-11-30 against 18 DST from the USO league via Flaim.
  3. Every active K player that has a Sleeper external ID also has an ESPN ID,
     unless that player is on the ESPN allowlist below.
  4. Every active K player that has a Sleeper external ID also has a Yahoo ID,
     unless that player is on the Yahoo allowlist below.

Both allowlists are empty as of JEG-1738 (2026-11-30): all 39 active K
players have ESPN, Yahoo, and Sleeper IDs. The allowlists remain in the
test structure so a future gap will produce a named failure, not a silent
skip.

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

# ---------------------------------------------------------------------------
# K ESPN allowlist: players with Sleeper IDs but no ESPN ID.
# ---------------------------------------------------------------------------
# All active K players now have ESPN IDs (JEG-1738 2026-11-30). Empty.
K_NO_ESPN_ALLOWLIST: frozenset[str] = frozenset()

# ---------------------------------------------------------------------------
# K Yahoo allowlist: players with Sleeper IDs but no Yahoo ID.
# ---------------------------------------------------------------------------
# All active K players now have Yahoo IDs (JEG-1738 2026-11-30, Jeremy via
# Flaim/USO). Empty.
K_NO_YAHOO_ALLOWLIST: frozenset[str] = frozenset()

HAS_CREDENTIALS = bool(
    os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_KEY")
)


def _load_player_id_map(src_id: str) -> dict[str, str]:
    """Return entity_id -> external_id for one source (player rows)."""
    import gh_sbclient as sb
    rows = sb.get_all(
        "external_id_map",
        f"?source_id=eq.{src_id}&entity_type=eq.player&select=entity_id,external_id",
    )
    return {r["entity_id"]: r["external_id"] for r in rows}


@unittest.skipUnless(HAS_CREDENTIALS, "SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
class DSTCoverageTest(unittest.TestCase):
    """All 32 active DST players must have espn + yahoo + sleeper IDs, and the
    Yahoo ID must equal 100000 + (-espn_id - 16000)."""

    @classmethod
    def setUpClass(cls):
        import gh_sbclient as sb

        rows = sb.get("data_sources", "?name=in.(espn,yahoo,sleeper)&select=id,name")
        cls.src = {r["name"]: r["id"] for r in rows}

        dst_rows = sb.get_all(
            "players",
            "?position=eq.DST&active=eq.true&select=id,full_name",
        )
        cls.dst_players = {r["id"]: r["full_name"] for r in dst_rows}

        # entity_id -> external_id per source
        cls.espn_map = _load_player_id_map(cls.src["espn"])
        cls.yahoo_map = _load_player_id_map(cls.src["yahoo"])
        cls.sleeper_map = _load_player_id_map(cls.src["sleeper"])

    def test_all_dst_have_espn(self):
        missing = [
            name for pid, name in self.dst_players.items()
            if pid not in self.espn_map
        ]
        self.assertEqual(missing, [], f"{len(missing)} DST missing ESPN IDs: {missing}")

    def test_all_dst_have_yahoo(self):
        missing = [
            name for pid, name in self.dst_players.items()
            if pid not in self.yahoo_map
        ]
        self.assertEqual(missing, [], f"{len(missing)} DST missing Yahoo IDs: {missing}")

    def test_all_dst_have_sleeper(self):
        missing = [
            name for pid, name in self.dst_players.items()
            if pid not in self.sleeper_map
        ]
        self.assertEqual(missing, [], f"{len(missing)} DST missing Sleeper IDs: {missing}")

    def test_dst_count_is_32(self):
        self.assertEqual(
            len(self.dst_players), 32,
            f"Expected 32 active DST players, found {len(self.dst_players)}",
        )

    def test_dst_yahoo_equals_100000_plus_espn_proteamid(self):
        """yahoo_id + espn_id must equal 84000 for every DST with both IDs.

        Derivation: espn_id = -16000 - proTeamId, yahoo_id = 100000 + proTeamId
        => yahoo_id + espn_id = 100000 + proTeamId - 16000 - proTeamId = 84000.
        Verified 2026-11-30 against 18 teams from USO league via Flaim.
        """
        mismatches = []
        for pid, name in self.dst_players.items():
            espn_id = self.espn_map.get(pid)
            yahoo_id = self.yahoo_map.get(pid)
            if espn_id is None or yahoo_id is None:
                continue  # covered by the other tests
            total = int(yahoo_id) + int(espn_id)
            if total != 84000:
                mismatches.append(
                    f"{name}: yahoo={yahoo_id} espn={espn_id} sum={total} (want 84000)"
                )
        self.assertEqual(
            mismatches, [],
            "DST Yahoo/ESPN ID formula violated:\n" + "\n".join(mismatches),
        )


@unittest.skipUnless(HAS_CREDENTIALS, "SUPABASE_URL / SUPABASE_SERVICE_KEY not set")
class KCoverageTest(unittest.TestCase):
    """Every active K with a Sleeper ID must also have ESPN and Yahoo IDs,
    unless on the respective allowlist."""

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

        cls.espn_map = _load_player_id_map(cls.src["espn"])
        cls.yahoo_map = _load_player_id_map(cls.src["yahoo"])
        cls.sleeper_map = _load_player_id_map(cls.src["sleeper"])

    def test_k_with_sleeper_has_espn_or_is_allowlisted(self):
        violations = [
            name
            for pid, name in self.k_players.items()
            if pid in self.sleeper_map
            and pid not in self.espn_map
            and name not in K_NO_ESPN_ALLOWLIST
        ]
        self.assertEqual(
            violations, [],
            f"K players with Sleeper but no ESPN ID and not allowlisted: {violations}",
        )

    def test_k_with_sleeper_has_yahoo_or_is_allowlisted(self):
        violations = [
            name
            for pid, name in self.k_players.items()
            if pid in self.sleeper_map
            and pid not in self.yahoo_map
            and name not in K_NO_YAHOO_ALLOWLIST
        ]
        self.assertEqual(
            violations, [],
            f"K players with Sleeper but no Yahoo ID and not allowlisted: {violations}",
        )

    def test_espn_allowlist_is_not_stale(self):
        """Every ESPN-allowlisted K player is still active in the DB."""
        active_names = set(self.k_players.values())
        stale = [n for n in K_NO_ESPN_ALLOWLIST if n not in active_names]
        self.assertEqual(
            stale, [],
            f"ESPN allowlist entries no longer active: {stale}. Remove or rename them.",
        )

    def test_yahoo_allowlist_is_not_stale(self):
        """Every Yahoo-allowlisted K player is still active in the DB."""
        active_names = set(self.k_players.values())
        stale = [n for n in K_NO_YAHOO_ALLOWLIST if n not in active_names]
        self.assertEqual(
            stale, [],
            f"Yahoo allowlist entries no longer active: {stale}. Remove or rename them.",
        )


if __name__ == "__main__":
    unittest.main()
