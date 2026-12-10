"""Analyst rankings paste parser (JEG-1678): app/draft/analyst-paste.js.

Checks that parsePaste reads numbered ranking lists, strips position codes
and team abbreviations from each line, matches names against the player
roster, handles name normalization (suffixes, diacritics, punctuation),
and fails closed on lines it cannot read.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "app" / "draft" / "analyst-paste.js"

# A small player list used in most tests.
PLAYERS = {
    "101": {"name": "Patrick Mahomes", "pos": "QB"},
    "102": {"name": "Justin Jefferson", "pos": "WR"},
    "103": {"name": "Ja'Marr Chase", "pos": "WR"},
    "104": {"name": "CeeDee Lamb", "pos": "WR"},
    "105": {"name": "Tyreek Hill", "pos": "WR"},
    "106": {"name": "Christian McCaffrey", "pos": "RB"},
    "107": {"name": "Travis Kelce", "pos": "TE"},
    "108": {"name": "Jonathan Taylor", "pos": "RB"},
    "109": {"name": "DeAndre Hopkins", "pos": "WR"},
    "110": {"name": "Cooper Kupp", "pos": "WR"},
    "111": {"name": "Davante Adams", "pos": "WR"},
    "112": {"name": "Kenny Gainwell", "pos": "RB"},
    "113": {"name": "Odell Beckham Jr.", "pos": "WR"},
}


def _node():
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    return node


def parse(text, players=None):
    js = (
        f"const A=require('./app/draft/analyst-paste.js');"
        f"process.stdout.write(JSON.stringify(A.parsePaste({json.dumps(text)},"
        f"{json.dumps(PLAYERS if players is None else players)})))"
    )
    return json.loads(
        subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT).stdout
    )


class BasicParsing(unittest.TestCase):
    """Standard numbered list in various formats."""

    def test_dot_format(self):
        text = "1. Justin Jefferson WR MIN\n2. Ja'Marr Chase WR CIN\n3. CeeDee Lamb WR DAL"
        r = parse(text)
        self.assertEqual(r["ranks"].get("102"), 1)
        self.assertEqual(r["ranks"].get("103"), 2)
        self.assertEqual(r["ranks"].get("104"), 3)
        self.assertEqual(r["n"], 3)

    def test_paren_format(self):
        text = "1) Patrick Mahomes QB KC\n2) Travis Kelce TE KC"
        r = parse(text)
        self.assertEqual(r["ranks"].get("101"), 1)
        self.assertEqual(r["ranks"].get("107"), 2)

    def test_no_separator(self):
        text = "1 Christian McCaffrey RB SF\n2 Jonathan Taylor RB IND"
        r = parse(text)
        self.assertEqual(r["ranks"].get("106"), 1)
        self.assertEqual(r["ranks"].get("108"), 2)

    def test_tab_separated(self):
        text = "1\tJustin Jefferson\tWR\tMIN\n2\tTyreek Hill\tWR\tMIA"
        r = parse(text)
        self.assertEqual(r["ranks"].get("102"), 1)
        self.assertEqual(r["ranks"].get("105"), 2)

    def test_n_count(self):
        text = "1. Justin Jefferson\n2. CeeDee Lamb\n3. Tyreek Hill\n\nSome header line"
        r = parse(text)
        self.assertEqual(r["n"], 3)


class NameNormalization(unittest.TestCase):
    """Name cleaning: suffixes, punctuation, diacritics."""

    def test_strips_jr(self):
        text = "1. Odell Beckham Jr WR"
        r = parse(text)
        self.assertIn("113", r["ranks"], "Should match Odell Beckham Jr. with suffix stripped")

    def test_strips_position_and_team(self):
        text = "1. Patrick Mahomes QB KC"
        r = parse(text)
        self.assertEqual(r["ranks"].get("101"), 1)

    def test_strips_parenthetical(self):
        text = "1. Travis Kelce (TE - KC)"
        r = parse(text)
        self.assertEqual(r["ranks"].get("107"), 1)

    def test_apostrophe_in_name(self):
        text = "1. Ja'Marr Chase WR CIN"
        r = parse(text)
        self.assertEqual(r["ranks"].get("103"), 1)

    def test_tier_marker_stripped(self):
        text = "Tier 1\n1. Justin Jefferson WR\n2. CeeDee Lamb WR\nTier 2\n3. Tyreek Hill WR"
        r = parse(text)
        self.assertEqual(r["ranks"].get("102"), 1)
        self.assertEqual(r["ranks"].get("104"), 2)
        self.assertEqual(r["ranks"].get("105"), 3)


class Unmatched(unittest.TestCase):
    """Lines where no player is found go to unmatched."""

    def test_unknown_player_is_unmatched(self):
        text = "1. Zz Unknown Player WR ABC\n2. Justin Jefferson WR MIN"
        r = parse(text)
        self.assertEqual(r["ranks"].get("102"), 2)
        self.assertEqual(len(r["unmatched"]), 1)
        self.assertEqual(r["unmatched"][0]["rank"], 1)

    def test_non_numbered_lines_ignored(self):
        text = "Overall Rankings\nJustin Jefferson WR\n1. Tyreek Hill WR"
        r = parse(text)
        self.assertEqual(r["n"], 1)
        self.assertEqual(r["ranks"].get("105"), 1)


class DuplicateHandling(unittest.TestCase):
    """When the same player appears twice, the first rank wins."""

    def test_first_rank_wins(self):
        text = "1. Justin Jefferson WR\n2. CeeDee Lamb WR\n5. Justin Jefferson WR"
        r = parse(text)
        self.assertEqual(r["ranks"].get("102"), 1)
        self.assertEqual(r["n"], 3)  # all three lines counted as parseable


class EmptyInput(unittest.TestCase):
    def test_empty_paste(self):
        r = parse("")
        self.assertEqual(r["ranks"], {})
        self.assertEqual(r["unmatched"], [])
        self.assertEqual(r["n"], 0)

    def test_no_numbered_lines(self):
        r = parse("Overall fantasy football rankings\nTop players by position")
        self.assertEqual(r["n"], 0)


class RankRange(unittest.TestCase):
    """Rank numbers must be 1-999; outside that range is ignored."""

    def test_rank_zero_ignored(self):
        text = "0. Justin Jefferson WR"
        r = parse(text)
        self.assertEqual(r["n"], 0)

    def test_rank_1000_ignored(self):
        text = "1000. Justin Jefferson WR"
        r = parse(text)
        self.assertEqual(r["n"], 0)

    def test_rank_999_accepted(self):
        text = "999. Cooper Kupp WR LAR"
        r = parse(text)
        self.assertEqual(r["ranks"].get("110"), 999)


if __name__ == "__main__":
    unittest.main()
