"""FantasyPros chart parse + saver inputs (2026-10-07).

The lottery puller that wrote fantasypros_trade_chart.csv is gone, so
ops/watchdog/pull_fantasypros.py now parses the chart itself. These pin the
parts that decide which numbers land in Supabase.
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ops" / "watchdog"))
sys.path.insert(0, str(ROOT / "pipelines"))

import pull_fantasypros as fp  # noqa: E402


def _table(rows, extra=()):
    head = ["Name", "Team", "Value", "Change", *extra]
    out = "<table><tr>" + "".join(f"<td>{h}</td>" for h in head) + "</tr>"
    for r in rows:
        out += "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>"
    return out + "</table>"


def _page(positions=("Quarterback", "Running Back", "Wide Receiver", "Tight End")):
    body = {
        "Quarterback": _table([["Josh Allen", "BUF", "29.1", "0", "69.5", "0"]],
                              extra=("2QB Value", "2QB Change")),
        "Running Back": _table([["D&#8217;Andre Swift", "CHI", "41.6", "0"]]),
        "Wide Receiver": _table([["Ja’Marr Chase", "CIN", "57.1", "0"]]),
        "Tight End": _table([["Brock Bowers", "LV", "28.0", "0", "33.1", "0.0"]],
                            extra=("TEP Value", "TEP Change")),
    }
    html = ('<meta property="article:published_time" content="2026-10-06 16:27:55">'
            "<h1>Fantasy Football Trade Value Chart: Week 5</h1>")
    for p in positions:
        html += f"<h2>{p} Fantasy Football Trade Value Chart</h2>" + body[p]
    return html + "<h2>More Articles</h2>"


PLAYERS = [
    {"player_key": 869, "full_name": "Josh Allen", "position": "QB"},
    {"player_key": 2606, "full_name": "D'Andre Swift", "position": "RB"},
    {"player_key": 2730, "full_name": "Ja'Marr Chase", "position": "WR"},
    {"player_key": 1, "full_name": "Brock Bowers", "position": "TE"},
]

# JEG-1700: the real blank <h3> on the live Week 12 2026 page (between the QB
# heading and the QB table): a pasted Google Sheets fragment holding a <style> block.
WEEK12_STYLE_H3 = '<h3><google-sheets-html-origin></google-sheets-html-origin></p>\n<style type="text/css"><!--td {border: 1px solid #cccccc;overflow: hidden;padding: 2px 3px 2px 3px;vertical-align: bottom;}br {mso-data-placement:same-cell;}--></style>\n</h3>'
STYLE_H3_VARIANTS = (
    WEEK12_STYLE_H3,
    WEEK12_STYLE_H3.replace("br {", "td > br {"),  # CSS containing ">"
    "<h3><script>var x = 1 > 0;</script><!-- note > here --></h3>",
)


class ParseTablesTest(unittest.TestCase):
    def test_positions_from_headings_and_1qb_value(self):
        rows = fp.parse_tables(_page())
        self.assertEqual(rows[0], ("QB", "Josh Allen", "BUF", 29.1))  # not the 2QB 69.5
        self.assertEqual(rows[-1], ("TE", "Brock Bowers", "LV", 28.0))  # not TEP 33.1
        self.assertEqual([r[0] for r in rows], ["QB", "RB", "WR", "TE"])

    def test_missing_position_table_fails_closed(self):
        with self.assertRaises(RuntimeError):
            fp.parse_tables(_page(positions=("Quarterback", "Running Back", "Wide Receiver")))

    def test_empty_heading_between_qb_heading_and_table(self):
        """JEG-1700: the Week 12 2026 page (run 45539703581's outline) has an
        empty <h3></h3> between the QB heading and the QB table. It reset the
        position, the QB table was skipped, and four ingests failed closed
        with "found ['RB', 'WR', 'TE']". An empty heading keeps the position;
        a heading with text still resets it."""
        page = _page().replace("Quarterback Fantasy Football Trade Value Chart</h2>",
                               'Quarterback Fantasy Football Trade Value Chart</h2>'
                               '<h3 class="sr"> <span></span>\u00a0</h3>')
        rows = fp.parse_tables(page)
        self.assertEqual([r[0] for r in rows], ["QB", "RB", "WR", "TE"])
        self.assertEqual(rows[0], ("QB", "Josh Allen", "BUF", 29.1))
        self.assertEqual(fp.parse_superflex(page), {("Josh Allen", "BUF"): 69.5})
        reset = _page().replace("Quarterback Fantasy Football Trade Value Chart</h2>",
                                "Quarterback Fantasy Football Trade Value Chart</h2><h3>Sponsored</h3>")
        with self.assertRaises(RuntimeError):
            fp.parse_tables(reset)

    def test_week12_style_block_heading_keeps_the_position(self):
        """JEG-1700: the live Week 12 page's blank <h3> holds a <style> block.
        Style, script and comment text is not heading text, even when it
        contains ">"."""
        for blank in STYLE_H3_VARIANTS:
            page = _page().replace("Quarterback Fantasy Football Trade Value Chart</h2>",
                                   "Quarterback Fantasy Football Trade Value Chart</h2>" + blank)
            rows = fp.parse_tables(page)
            self.assertEqual([r[0] for r in rows], ["QB", "RB", "WR", "TE"], blank)
            self.assertEqual(fp.parse_superflex(page), {("Josh Allen", "BUF"): 69.5}, blank)

    def test_custom_table_element_does_not_swallow_the_qb_section(self):
        """Hardening: a tag that starts with "table" (a table of contents, a
        TablePress wrapper) must not open a lazy <table...</table> match that
        runs on to the QB table's close and swallows the QB heading."""
        page = _page().replace(
            "<h2>Quarterback",
            '<table-of-contents class="toc"><a href="#qb">QB</a></table-of-contents>'
            "<h2>Quarterback")
        rows = fp.parse_tables(page)
        self.assertEqual([r[0] for r in rows], ["QB", "RB", "WR", "TE"])
        self.assertEqual(fp.parse_superflex(page), {("Josh Allen", "BUF"): 69.5})

    def test_h3_headings_and_invisible_characters(self):
        """The Week 12 page puts the position headings in h3 under an h2;
        a soft hyphen or zero-width space inside a heading word must not
        hide the position."""
        page = _page().replace("<h2>Quarterback", "<h3>Quarter\u00adback").replace(
            "Quarterback Fantasy Football Trade Value Chart</h2>", "")
        page = page.replace("<h3>Quarter\u00adback Fantasy Football Trade Value Chart</h2>",
                            "<h3>Quarter\u00adback Fantasy Football Trade Value Chart</h3>")
        page = page.replace("<h2>Running Back", "<h3>Running\u200b Back").replace(
            "Running\u200b Back Fantasy Football Trade Value Chart</h2>",
            "Running\u200b Back Fantasy Football Trade Value Chart</h3>")
        rows = fp.parse_tables(page)
        self.assertEqual([r[0] for r in rows], ["QB", "RB", "WR", "TE"])

    def test_failure_names_the_page_layout(self):
        page = _page(positions=("Running Back", "Wide Receiver", "Tight End"))
        with self.assertRaises(RuntimeError) as cm:
            fp.parse_tables(page)
        msg = str(cm.exception)
        self.assertIn("page outline:", msg)
        self.assertIn("h2 'Running Back Fantasy Football Trade Value Chart'", msg)

    def test_published_date(self):
        self.assertEqual(fp.published_date(_page()), "2026-10-06")


class SaverInputsTest(unittest.TestCase):
    def test_curly_apostrophes_resolve(self):
        """Defect: FantasyPros prints D’Andre / Ja’Marr with curly quotes,
        which normalize differently from the players table's straight ones,
        so Swift (RB 41.6) and Chase (WR 57.1) silently dropped."""
        with tempfile.TemporaryDirectory() as d:
            clean, review = fp.write_saver_inputs(
                "u", _page(), 5, f"{d}/fp.csv", f"{d}/log.jsonl", players=PLAYERS)
            self.assertEqual(review, [])
            keys = {r["player_key"] for r in clean}
            self.assertIn(2606, keys)
            self.assertIn(2730, keys)
            with open(f"{d}/fp.csv", newline="", encoding="utf-8") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 4)
            log = [json.loads(l) for l in open(f"{d}/log.jsonl")]
            self.assertEqual(log[-1]["week"], 5)
            self.assertEqual(log[-1]["published"], "2026-10-06")

    def test_unknown_player_goes_to_review_not_guessed(self):
        with tempfile.TemporaryDirectory() as d:
            clean, review = fp.write_saver_inputs(
                "u", _page(), 5, f"{d}/fp.csv", f"{d}/log.jsonl", players=PLAYERS[:3])
            self.assertEqual([r[1] for r in review], ["Brock Bowers"])
            self.assertNotIn(1, {r["player_key"] for r in clean})


if __name__ == "__main__":
    unittest.main()
