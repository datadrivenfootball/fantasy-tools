import copy
import json
import math
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests._holds import held_source_roots, without_held_charts, without_holds


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "trade-value-chart"
FIXTURES = ROOT / "data" / "fixtures" / "current"
# JEG-569: tests/test_seeded_hold_build.py runs this module on a fixture with
# seeded holds (a temp file) to prove a held build passes the gate.
COMPARISON = Path(os.environ.get("STATIC_EXPORT_COMPARISON") or FIXTURES / "comparison-sources-data.json")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


# Every source the fixture may carry. ESPN is the anchor and must be present;
# any other source may be absent (the page drops a missing non-ESPN section,
# so a fixture without one must not fail validate), but a section that IS
# present is checked in full (2026-10-08).
ANCHOR_SOURCE = "espn"
KNOWN_SOURCES = (
    "usatoday", "fantasycalc", "fantasypros", "cbs", "cbsros", "razzball", "espn",
)
# JEG-539 (Jeremy 2026-10-12): the *_adjusted sections and the fit behind them
# are retired; the fixture must not carry them.
RETIRED_SECTION_SUFFIX = "_adjusted"


def present_sources(comparison, candidates, require_anchor=True):
    """The candidates the fixture carries with non-empty combos. Fails if the
    ESPN anchor is gone unless require_anchor is False (for tests on an unheld
    fixture where the anchor itself may be held, JEG-569 part 2)."""
    sources = comparison.get("sources") or {}
    if require_anchor and ANCHOR_SOURCE not in sources:
        raise AssertionError("the ESPN anchor section is missing from the fixture")
    return [source for source in candidates if source in sources
            and isinstance(sources[source], dict) and sources[source].get("combos")]


def all_source_keys(comparison):
    """Every source key in the fixture, including held ones with empty combos."""
    return [k for k, v in (comparison.get("sources") or {}).items()
            if isinstance(v, dict)]

def overall_scale_problems(comparison):
    """Each chart's top full_12 Indexed value against the index scale.

    JEG-1700 (2026-11-24): the 38 floor applies to charts on the anchor's own
    scale (ESPN, CBS ROS, Razzball: top 70). A chart indexed by one factor
    (order_preserving_rescale) gets its scale from the ESPN pie over its own
    players, and test_published_indexed_is_one_factor_on_the_anchor_pie
    checks that exactly (every value is native x factor, and the indexed
    total equals the anchor's total over the same players), so a scale
    collapse there fails that test. Its top value is the chart's own shape:
    USA Today's flat Nov 17 board (top native 81 over a 4710 total) sat at
    38.6, then 37.4, 36.6 and 35.8 as ESPN's values over its players fell from
    2242.7 to 2080.8, while its pie still matched exactly. Such a chart must
    reproduce its top from its factor instead. A chart is one-factor by its
    own fit, held or not: a review hold is a warning (AGENTS.md) and must not
    move a chart under the anchor floor.

    2026-10-08: each chart's top value, not Jahmyr Gibbs's (GAP-DATA-SNAPSHOT-PINS).
    2026-10-16 JEG-667: min 45 -> 38 when fidelity holds gray out sources.
    The overall max (68) catches a collapse of the whole scale.
    """
    problems = []
    anchor_scale_tops = {}
    all_tops = {}
    held = held_source_roots(comparison)
    for source, source_data in (comparison.get("sources") or {}).items():
        if not isinstance(source_data, dict):
            continue
        combos = source_data.get("combos") or {}
        combo_name = "full_12" if combos.get("full_12") else "full_12_qb1"
        combo = combos.get(combo_name)
        if not combo:
            continue
        values = combo.get("values") or combo.get("reindexed") or {}
        priced = [v for v in values.values() if isinstance(v, (int, float))]
        if not priced:
            continue
        top = max(priced)
        all_tops[source] = top
        fit = (combo.get("fit") or {}).get("order_preserving_rescale")
        if fit:
            native = [float(v) for v in (combo.get("native") or {}).values() if isinstance(v, (int, float))]
            if not native:
                problems.append(f"{source}: one-factor chart with no native values")
            elif abs(top - max(native) * fit["factor"]) > 1e-6 * max(1.0, top):
                problems.append(f"{source}: top Indexed {top:.4f} is not its top native x factor")
            elif top <= 0:
                problems.append(f"{source}: one-factor chart collapsed to zero")
            elif source in held:
                problems.extend(held_pie_problems(comparison, source, combo_name, combo))
            continue
        anchor_scale_tops[source] = top
    if not anchor_scale_tops:
        problems.append("no anchor-scale chart left to check")
    else:
        low = min(anchor_scale_tops, key=anchor_scale_tops.get)
        if anchor_scale_tops[low] < 38:
            problems.append(f"{low} top Indexed {anchor_scale_tops[low]:.2f} below 38 ({anchor_scale_tops})")
    if all_tops and max(all_tops.values()) < 68:
        problems.append(f"overall scale collapsed ({all_tops})")
    return problems


def scale_recorded_totals(combo, ratio):
    """Test helper: scale a combo's recorded index_total (and its fit's anchor_total) as if it was indexed
    against an anchor `ratio` times the one it recorded."""
    for t in (combo.get("index_total") or {}).values():
        if isinstance(t, dict):
            for key in ("target_total", "post_total"):
                if isinstance(t.get(key), (int, float)):
                    t[key] *= ratio
    fit = (combo.get("fit") or {}).get("order_preserving_rescale") or {}
    if isinstance(fit.get("anchor_total"), (int, float)):
        fit["anchor_total"] *= ratio


HELD_ANCHOR_BAND = 0.25   # JEG-1700 A1: Week 11 -> 12 the ESPN total over USA Today's players moved about 7%


def held_pie_problems(comparison, source, combo_name, combo):
    """JEG-1700 (Jeremy, 2026-11-24, option A1): the scale of a held one-factor
    chart. test_published_indexed_is_one_factor_on_the_anchor_pie reads the
    fixture without held charts, and a held section can be its last promoted
    one, indexed on the previous ESPN anchor (JEG-1583), so it is not held to
    today's anchor exactly. Two checks instead:
    - consistency: its full_12 Indexed total over the players ESPN priced when
      it was indexed (chart-only players, not_on_espn, take the factor and stay
      out) equals the anchor total it recorded then (index_total target_total,
      summed over positions), within 0.05;
    - sanity: that recorded total is within HELD_ANCHOR_BAND of today's ESPN
      total over the same players."""
    totals = combo.get("index_total") or {}
    recorded = sum(float(t.get("target_total") or 0.0) for t in totals.values() if isinstance(t, dict))
    if recorded <= 0:
        return [f"{source} {combo_name}: held one-factor chart with no recorded index_total"]
    chart_only = set(combo.get("not_on_espn") or [])
    matched = {slug: v for slug, v in (combo.get("reindexed") or {}).items()
               if slug not in chart_only and isinstance(v, (int, float))}
    indexed_total = sum(matched.values())
    if abs(indexed_total - recorded) > 0.05:
        return [f"{source} {combo_name}: held chart's Indexed total {indexed_total:.2f} != "
                f"its recorded anchor total {recorded:.2f}"]
    espn_combos = ((comparison.get("sources") or {}).get("espn") or {}).get("combos") or {}
    espn = espn_combos.get(combo_name) or espn_combos.get(re.sub(r"_qb[12]$", "", combo_name))
    if not espn:
        return [f"{source} {combo_name}: held one-factor chart with no ESPN {combo_name} to check its scale against"]
    fixture_keys = comparison.get("player_keys") or {}
    combo_keys = combo.get("player_keys") or {}
    anchor = {fixture_keys[s]: v for s, v in (espn.get("values") or {}).items() if s in fixture_keys}
    today = sum(max(0.0, float(anchor[k])) for k in (combo_keys.get(s, fixture_keys.get(s)) for s in matched)
                if k in anchor and isinstance(anchor[k], (int, float)))
    if today <= 0 or abs(recorded / today - 1) > HELD_ANCHOR_BAND:
        return [f"{source} {combo_name}: held chart's recorded anchor total {recorded:.2f} is not within "
                f"{HELD_ANCHOR_BAND:.0%} of today's ESPN total {today:.2f} over the same players"]
    return []

PUBLISHED_TOP_QB_COMBOS = {"usatoday": "full_12", "fantasycalc": "full_12_qb1",
                           "fantasypros": "full_12", "cbs": "full_12"}


def top_qb_problems(comparison, players):
    """Each present published chart's top-native QB holds its top QB value.

    JEG-482 (Jeremy, 2026-10-08) removed the second rule -- every chart
    landing its top QB on one shared translated QB maximum -- with the
    value-above-waivers translation it described: Indexed is the chart's
    natives times one factor, so each chart keeps its own top QB value."""
    pos = {p["player_key"]: p.get("pos") for p in players["players"]}
    keys = comparison.get("player_keys") or {}
    problems, tops = [], {}
    for source in present_sources(comparison, PUBLISHED_TOP_QB_COMBOS):
        combo = comparison["sources"][source]["combos"].get(PUBLISHED_TOP_QB_COMBOS[source])
        if combo is None:
            problems.append(f"{source}: {PUBLISHED_TOP_QB_COMBOS[source]} combo missing")
            continue
        values = combo.get("values") or combo.get("reindexed") or {}
        native = combo.get("native") or {}
        qbs = [slug for slug in values if pos.get(keys.get(slug)) == "QB"
               and isinstance(values[slug], (int, float)) and isinstance(native.get(slug), (int, float))]
        if not qbs:
            problems.append(f"{source}: no priced QBs")
            continue
        top_native = max(native[slug] for slug in qbs)
        top_value = max(values[slug] for slug in qbs)
        leaders = [slug for slug in qbs if native[slug] == top_native]
        if not any(values[slug] == top_value for slug in leaders):
            problems.append(f"{source}: top-native QB {leaders} is not at the top QB value {top_value}")
        tops[source] = top_value
    return problems


# --- User-visible copy scanning (JEG-25) -------------------------------------
# The old-branding guard used to `assertNotIn("DDF", <whole JS/CSS source>)`, so an
# internal code comment ("the DDF-native ESPN anchor") blocked a deploy. It now scans
# code with comments removed and only flags what a user could actually see.
#
# GAP-020 (2026-10-08): "DDF methodology" used to be allowed as the source badge and
# health-panel role text. The copy rules name the brand Data Driven Football only and
# allow no abbreviations in user-facing copy, so the label now reads "Data Driven
# Football methodology" and no visible "DDF" is allowed at all.
# JEG-455 (Jeremy, 2026-10-08) names the blended value "DDF Composite Value",
# "DDF Value" for short, in user-facing copy: those two phrases, and only they, are allowed.
APPROVED_VISIBLE_PHRASES = ("DDF Composite Value", "DDF Value")

_REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_KEYWORDS = {"return", "typeof", "case", "do", "else", "in", "of", "void",
                   "delete", "throw", "new", "instanceof", "yield", "await"}


def _starts_regex(out):
    tail = "".join(out[-40:]).rstrip()
    if not tail:
        return True
    if tail[-1] in _REGEX_PRECEDERS:
        return True
    word = re.search(r"([A-Za-z_$][\w$]*)$", tail)
    return bool(word and word.group(1) in _REGEX_KEYWORDS)


def _scan_template(src, i):
    """Scan a template literal starting at the backtick; return (text, next_index)."""
    n, j, text = len(src), i + 1, ["`"]
    while j < n:
        ch = src[j]
        if ch == "\\":
            text.append(src[j:j + 2])
            j += 2
        elif ch == "`":
            text.append("`")
            return "".join(text), j + 1
        elif ch == "$" and src[j + 1:j + 2] == "{":
            inner, j = _scan_js(src, j + 2, True)
            text.append("${" + inner + "}")
            j += 1
        else:
            text.append(ch)
            j += 1
    return "".join(text), j


def _scan_js(src, i, nested):
    """Return (source with comments removed, index). Aware of strings, template
    literals (with nested expressions) and regex literals, which is what a naive
    `//`-to-end-of-line strip gets wrong."""
    out, n, depth = [], len(src), 0
    while i < n:
        c, nx = src[i], src[i + 1:i + 2]
        if c in "\"'":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            out.append(src[i:j + 1])
            i = j + 1
        elif c == "`":
            text, i = _scan_template(src, i)
            out.append(text)
        elif c == "/" and nx == "/":
            j = src.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
        elif c == "/" and nx == "*":
            j = src.find("*/", i + 2)
            end = n if j < 0 else j + 2
            out.append("\n" * src.count("\n", i, end) or " ")
            i = end
        elif c == "/" and _starts_regex(out):
            j, in_class = i + 1, False
            while j < n and src[j] != "\n":
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                j += 1
            j += 1
            while j < n and src[j].isalpha():
                j += 1
            out.append(src[i:j])
            i = j
        elif nested and c == "{":
            depth += 1
            out.append(c)
            i += 1
        elif nested and c == "}":
            if depth == 0:
                return "".join(out), i
            depth -= 1
            out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out), i


def strip_comments(name, text):
    if name.endswith(".css"):
        return re.sub(r"(\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')|/\*.*?\*/",
                      lambda m: m.group(1) or " ", text, flags=re.S)
    return _scan_js(text, 0, False)[0]


def visible_ddf_lines(name, text):
    """Lines that still contain "DDF" once comments and approved phrases are removed."""
    code = strip_comments(name, text)
    for phrase in APPROVED_VISIBLE_PHRASES:
        code = code.replace(phrase, "")
    return [line.strip()[:140] for line in code.splitlines() if "DDF" in line]


# --- ESPN anchor checks that survive a data refresh (2026-10-07) ---
# The daily ESPN anchor bake (rebuild-chain.yml, bake_players=true) refreshes
# data/inputs/espn_projections.csv, players.json and the ESPN section in one
# validated commit. Hand pins on those numbers (Allen's ESPN full_12 value,
# the count of ESPN-zeroed players) failed `make validate` on every refresh
# and froze the anchor -- the same class as GAP-MAIN-STATIC-PIN. They are
# replaced by checks re-derived from the committed inputs.
ESPN_CSV = ROOT / "data" / "inputs" / "espn_projections.csv"
# Per-game divisor: the games each team plays inside ESPN's ROS window
# (weeks_covered, bye excluded), the leg's and players.json's shared count
# (pipelines/lib/games_remaining.py). Was a flat 16 until 2026-10-08
# (GAP-GAMES-REMAINING-STALE).
ESPN_NATIVE_COMBOS = {"full_12": 0.5, "half_12": 0.0, "standard_12": -0.5}


def load_espn_csv():
    import csv
    with ESPN_CSV.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def espn_anchor_problems(players_doc, comparison, csv_rows):
    """The ESPN anchor is one vintage everywhere, and the section's per-game
    natives are the committed CSV's rest-of-season points / espn_projected_games
    (falling back to team games in ESPN's ROS window when the column is absent)."""
    import sys
    sys.path.insert(0, str(ROOT / "pipelines" / "lib"))
    import player_aliases
    from canonical_players import norm_plain
    from games_remaining import load_byes, window_from_rows, games_in_window
    byes, _ = load_byes()
    window = window_from_rows(csv_rows)
    problems = []
    section = comparison["sources"]["espn"]
    csv_dates = {r.get("espn_snapshot_date") for r in csv_rows}
    vintages = {"csv": ",".join(sorted(d or "" for d in csv_dates)),
                "players.json meta.espn_snapshot": players_doc["meta"].get("espn_snapshot"),
                "espn section espn_snapshot": section.get("espn_snapshot")}
    if len(set(vintages.values())) != 1:
        problems.append(f"ESPN anchor vintages disagree: {vintages}")
    def slug(norm):
        hit = player_aliases.lookup(norm)
        return norm_plain(hit["full_name"]) if hit else norm
    by_slug = {slug(r["player_norm"]): r for r in csv_rows}
    for combo, rec_weight in ESPN_NATIVE_COMBOS.items():
        native = section["combos"][combo]["native"]
        for slug, value in native.items():
            row = by_slug.get(slug)
            if row is None:
                problems.append(f"espn/{combo}: {slug} has a native but no CSV row")
                continue
            team = (row.get("team") or "").strip()
            # JEG-702 (Jeremy 2026-10-16, "Undo ESPN only"): per team game
            # again, matching bake_players.py and build_ddf_two_tier_leg.py.
            games = (games_in_window(team, window, byes) if team
                     else window[1] - window[0] + 1)
            expected = (float(row["ros_half_ppr"])
                        + rec_weight * float(row["r_receptions"])) / games
            # The native is a 2 dp rounding of the rate: within half a cent.
            # Not round(expected, 2) == value: at an exact half-cent rate
            # (122.01 / 6 = 20.335) the raw float sums to 20.33499... and
            # rounds down, while the leg's PPG_DECIMALS rate (JEG-1792)
            # rounds up to 20.34. Both are valid roundings of 20.335.
            if abs(expected - value) > 0.005 + 1e-6:
                problems.append(f"espn/{combo}: {slug} native {value} != CSV {expected:.4f}")
    return problems


def universe_problems(players_doc, comparison):
    """JEG-392: the board carries every comparison-keyed player (ESPN-ineligible
    or ESPN-absent ones at ESPN 0); dropping them orphaned 185 identities."""
    problems = []
    players = players_doc["players"]
    keys = [p.get("player_key") for p in players]
    if len(keys) != len(set(keys)):
        problems.append("duplicate player_key in players.json")
    orphans = sorted({k for k in (comparison.get("player_keys") or {}).values()
                      if isinstance(k, int)} - set(keys))
    if orphans:
        problems.append(f"{len(orphans)} comparison player_keys missing from "
                        f"players.json: {orphans[:5]}")
    for p in players:
        if p.get("espn_zeroed") and p.get("espn_status") not in ("ineligible", "absent"):
            problems.append(f"{p['name']}: espn_zeroed without an ineligible/absent status")
    return problems


class StaticExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = (APP / "index.html").read_text(encoding="utf-8")
        cls.players = load_json(FIXTURES / "players.json")
        cls.comparison = load_json(COMPARISON)
        # JEG-569: a held chart is served from its last good build, so the
        # checks that tie a chart to THIS build's anchor and fit cells read a
        # copy without held charts (the chain checked them when they were built).
        cls.unheld = without_held_charts(cls.comparison)

    def test_inline_players_match_fixture(self):
        match = re.search(
            r"<script[^>]*id=[\"']players-data[\"'][^>]*>(.*?)</script>",
            self.index,
            re.S,
        )
        self.assertIsNotNone(match, "index.html must contain players-data")
        self.assertEqual(json.loads(match.group(1)), self.players)

    def test_reference_build_command_validates_finished_artifacts(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "reference-build-report.json"
            freshness = Path(tmp) / "reference-freshness.json"
            subprocess.run(
                [
                    sys.executable,
                    "pipelines/build_reference_data.py",
                    "--output",
                    str(output),
                    "--freshness-output",
                    str(freshness),
                    "--today",
                    "2026-09-20",
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
            report = load_json(output)
            self.assertEqual("ok", report["status"])
            # JEG-ECR-EXIT (2026-10-05): universe is ESPN's priced set
            # (348 skill) + K/DST (77) = 425, down from the 610-player ECR
            # universe. Verified genuine from the rebuilt fixture.
            # JEG-392 (2026-10-05): the board again carries ESPN-zeroed
            # (146) and comparison-keyed ESPN-absent (42) skill players at
            # ESPN 0 -> 613. Verified from the GitHub Actions bake
            # (bake-players.yml); the 425 priced rows are byte-identical.
            # 2026-10-08: the 613-player / 11-source pins are recomputed from
            # the committed fixtures (GAP-DATA-SNAPSHOT-PINS): the report must
            # describe exactly the artifacts it validated.
            self.assertEqual(len(self.players["players"]), report["players"]["player_count"])
            self.assertEqual(len(self.comparison["sources"]), report["comparison"]["source_count"])
            self.assertIn("artifact_hashes", report)

    def test_expected_player_universe_and_identity(self):
        players = self.players["players"]
        # JEG-ECR-EXIT (2026-10-05): ESPN-primary universe = 425
        # (348 ESPN-priced skill + 45 K + 32 DST). Verified genuine from
        # the rebuilt fixture; replaces the 610-player ECR-era pin.
        # JEG-392 (2026-10-05): + 146 ESPN-ineligible + 42 ESPN-absent
        # comparison-keyed skill players at ESPN 0 = 613. The 425 rows above
        # are unchanged; dropping the rest orphaned 185 comparison keys.
        # 2026-10-07: the 613 / 188 counts were data-snapshot pins (ESPN's
        # eligible list moves weekly: 188 -> 197 zeroed on the 2026-10-07
        # pull), so they blocked every anchor refresh. The rule they stood
        # for -- no comparison-keyed player dropped, every zero explained --
        # is checked directly (negative-tested below).
        self.assertEqual([], universe_problems(self.players, self.comparison))
        zeroed = [p for p in players if p.get("espn_zeroed")]
        self.assertTrue(zeroed, "ESPN-ineligible/absent players must stay on the board at 0")
        # ESPN-zeroed rows must never feed the chart's ESPN pools.
        self.assertFalse([p["name"] for p in zeroed if "espn_ppg" in p or "blend_ppg" in p])
        by_name = {player["name"]: player for player in players}
        self.assertEqual(869, by_name["Josh Allen"]["player_key"])
        self.assertEqual("QB", by_name["Josh Allen"]["pos"])
        self.assertEqual("BUF", by_name["Josh Allen"]["team"])
        self.assertEqual(1, by_name["Josh Allen"]["preseason_ecr_rank"])
        # JEG-ECR-EXIT: pricing is uniform espn_only (was experts_only).
        self.assertEqual("espn_only", by_name["Josh Allen"]["pricing"])

    def test_known_player_values_are_preserved(self):
        by_name = {player["name"]: player for player in self.players["players"]}
        # JEG-ECR-EXIT (2026-10-05): ecr_ros removed; blend_ros now equals
        # espn_ros for all skill positions (ESPN is the primary leg). The
        # historical Josh Allen/Bijan Robinson ECR pins retired with the
        # field -- verified by the espn_ros pin below against the rebuilt
        # leg.
        self.assertNotIn("ecr_ros", by_name["Josh Allen"],
            "ecr_ros field retired by JEG-ECR-EXIT (2026-10-05)")
        # ESPN is the primary leg; blend_ros equals espn_ros for skill positions.
        self.assertEqual(
            by_name["Josh Allen"]["blend_ros"]["ppr"],
            by_name["Josh Allen"]["espn_ros"]["ppr"],
            "blend_ros must equal espn_ros for skill positions (ESPN primary)")
        self.assertIsNone(by_name["Kyle Juszczyk"].get("pm_ros"))

    def test_comparison_sources_contract(self):
        # Only known sources; ESPN required; any other may be absent, and
        # every present unheld one must validate live.
        all_keys = all_source_keys(self.comparison)
        self.assertEqual(set(all_keys), set(self.comparison["sources"]),
                         "fixture carries a source this contract does not know")
        # Known sources: every key must be in the known set.
        for key in all_keys:
            self.assertIn(key, KNOWN_SOURCES, f"unknown source {key}")
        # Unheld sources must validate live.
        for source in present_sources(self.comparison, KNOWN_SOURCES):
            self.assertEqual("live", self.comparison["source_validation"][source])
        self.assertEqual("stale", self.comparison["source_validation"]["ecr"])

    def test_known_full_ppr_12_team_source_values(self):
        # 2026-10-08: recompute-based, and tolerant of an absent chart.
        # This pinned Josh Allen at 25.0 in each published chart's Full PPR
        # 12-team combo (and before that at a new hand value after every
        # refresh -- the history is in git). The rule those pins stood for:
        # a published chart's top QB by its own native value takes the top
        # QB value (JEG-482 dropped "on one shared translated QB maximum").
        # The values themselves are re-derived from the saved natives by
        # tests/test_rank_guard.py (native x one factor, order kept); the
        # ESPN and CBS ROS values by test_espn_anchor_* and
        # tests/test_suffix_identity.py; the _adjusted values by
        # test_adjusted_sections_recompute_from_fit_cells.
        self.assertEqual([], top_qb_problems(self.comparison, self.players))

    def test_top_qb_check_catches_a_broken_chart(self):
        broken = copy.deepcopy(self.comparison)
        source = present_sources(broken, PUBLISHED_TOP_QB_COMBOS)[0]
        combo = broken["sources"][source]["combos"][PUBLISHED_TOP_QB_COMBOS[source]]
        values = combo.get("values") or combo.get("reindexed")
        native = combo.get("native") or {}
        pos = {p["player_key"]: p.get("pos") for p in self.players["players"]}
        qbs = [slug for slug in values if pos.get(broken["player_keys"].get(slug)) == "QB"
               and isinstance(native.get(slug), (int, float)) and isinstance(values[slug], (int, float))]
        top = max(qbs, key=lambda slug: native[slug])
        runner_up = max(values[slug] for slug in qbs if slug != top)
        values[top] = runner_up - 1.0  # an export bug drops the chart's QB1 below its QB2
        problems = top_qb_problems(broken, self.players)
        self.assertTrue(any(source in p for p in problems), problems)

    def test_missing_espn_section_fails(self):
        broken = copy.deepcopy(self.comparison)
        del broken["sources"]["espn"]
        with self.assertRaisesRegex(AssertionError, "ESPN anchor section is missing"):
            top_qb_problems(broken, self.players)

    def test_espn_anchor_matches_committed_inputs(self):
        self.assertEqual([], espn_anchor_problems(
            self.players, self.comparison, load_espn_csv()))

    def test_espn_anchor_check_catches_a_stale_section(self):
        # Simulated 2026-10-07 state: CSV + players.json re-baked, ESPN
        # section still on the previous vintage with the old natives.
        rows = load_espn_csv()
        fresh = [{**r, "espn_snapshot_date": "2099-01-01",
                  "ros_half_ppr": str(float(r["ros_half_ppr"]) + 16.0)} for r in rows]
        players = copy.deepcopy(self.players)
        players["meta"]["espn_snapshot"] = "2099-01-01"
        problems = espn_anchor_problems(players, self.comparison, fresh)
        self.assertTrue(any("vintages disagree" in p for p in problems), problems)
        self.assertTrue(any("josh allen native" in p for p in problems), problems[:3])

    def test_universe_check_catches_a_dropped_player(self):
        players = copy.deepcopy(self.players)
        dropped = next(p for p in players["players"] if p.get("espn_zeroed"))
        players["players"].remove(dropped)
        problems = universe_problems(players, self.comparison)
        self.assertTrue(any("missing from players.json" in p for p in problems), problems)

    def test_fixture_carries_no_retired_adjusted_sections(self):
        """JEG-539: the fit and the *_adjusted sections are gone from published data."""
        sources = self.comparison.get("sources") or {}
        self.assertEqual([], sorted(k for k in sources if k.endswith(RETIRED_SECTION_SUFFIX)))
        validation = self.comparison.get("source_validation") or {}
        self.assertEqual([], sorted(k for k in validation if k.endswith(RETIRED_SECTION_SUFFIX)))
        self.assertFalse((APP / "assets" / "adjustment-inputs.json").exists(),
                         "the fit's adjustment-inputs.json must not be published")

    def test_published_indexed_is_one_factor_on_the_anchor_pie(self):
        # JEG-482 (Jeremy, 2026-10-08): a published chart's Indexed values are
        # its natives times ONE factor per combo, and that factor makes the
        # chart's total over its priced players equal the ESPN anchor's total
        # over the same players (the fixture's leg for that combo). Replaces
        # test_flex_aware_bucket_totals_match_anchor, which pinned the
        # per-(position, role) bucket scaling this rule removed.
        # JEG-569 part 2: skip when the ESPN anchor is held (no values to check against).
        espn_section = self.unheld.get("sources", {}).get("espn")
        if not isinstance(espn_section, dict) or not espn_section.get("combos"):
            return  # ESPN held; no anchor to check against
        players = load_json(FIXTURES / "players.json")["players"]
        position_by_numkey = {p["player_key"]: p["pos"] for p in players}
        fixture_keys = self.unheld.get("player_keys", {})
        espn_combos = espn_section["combos"]
        qb_suffix = re.compile(r"_qb[12]$")

        def anchor_by_numkey(combo_name):
            name = combo_name if combo_name in espn_combos else qb_suffix.sub("", combo_name)
            vals = espn_combos[name].get("values") or {}
            return {fixture_keys[s]: v for s, v in vals.items() if s in fixture_keys}

        checked = 0
        charts = present_sources(self.unheld, ("fantasycalc", "usatoday", "fantasypros", "cbs"),
                                require_anchor=False)
        # Every unheld chart this build made; at least one must be left to check.
        self.assertTrue(charts)
        for source in charts:
            for combo_name, combo in self.unheld["sources"][source]["combos"].items():
                fit = (combo.get("fit") or {}).get("order_preserving_rescale")
                self.assertIsNotNone(fit, f"{source} {combo_name}: no order_preserving_rescale fit")
                factor = fit["factor"]
                native = combo["native"]
                reindexed = combo["reindexed"]
                combo_keys = combo.get("player_keys") or {}
                anchor = anchor_by_numkey(combo_name)
                chart_only = set(combo.get("not_on_espn") or [])
                anchor_total = 0.0
                calibrated_total = 0.0
                for slug, value in reindexed.items():
                    self.assertAlmostEqual(value, float(native[slug]) * factor,
                                           delta=1e-9 * max(1.0, value), msg=f"{source} {combo_name} {slug}")
                    numkey = combo_keys.get(slug, fixture_keys.get(slug))
                    self.assertIn(position_by_numkey.get(numkey), ("QB", "RB", "WR", "TE"))
                    if slug in chart_only:
                        # JEG-486: not on ESPN's list; takes the factor, not in it.
                        self.assertNotIn(numkey, anchor)
                        continue
                    self.assertIn(numkey, anchor, f"{source} {combo_name} {slug}: indexed without an anchor value")
                    anchor_total += max(0.0, float(anchor[numkey]))
                    calibrated_total += value
                self.assertAlmostEqual(calibrated_total, anchor_total, delta=0.05,
                                       msg=f"{source} {combo_name}: Indexed pie != anchor pie over the same players")
                checked += 1
        self.assertGreaterEqual(checked, 3 * len(charts))

    def test_legacy_fixed_pie_totals_match_source_metadata(self):
        # Non-flex-aware combos (legacy per-position methods) keep the old
        # fixed-pie invariant: per-position totals match the recorded target.
        players = load_json(FIXTURES / "players.json")["players"]
        position_by_key = {player["player_key"]: player["pos"] for player in players}

        def combo_key(source, scoring):
            if source in {"fantasycalc", "fantasycalc_adjusted"}:
                return f"{scoring}_12_qb1"
            return f"{scoring}_12"

        combos = {
            "full": "full",
            "half": "half",
            "standard": "std",
        }
        tolerance = 2.0
        for source, source_data in self.comparison["sources"].items():
            for scoring, adjusted_scoring in combos.items():
                key = combo_key(source, adjusted_scoring if source.endswith("_adjusted") else scoring)
                combo = source_data["combos"].get(key)
                if combo is None:
                    continue
                if (combo.get("fit") or {}).get("order_preserving_rescale"):
                    # JEG-482: one factor per chart, so per-position totals
                    # keep the chart's own split (post_total), not the
                    # anchor's (target_total); covered by
                    # test_published_indexed_is_one_factor_on_the_anchor_pie.
                    continue
                values = combo.get("values") or combo.get("reindexed") or {}
                for pos, target_data in combo.get("index_total", {}).items():
                    target = target_data["target_total"]
                    total = 0
                    # As-published sources calibrate on the VORP>0 overlap set;
                    # only those players' indexed values sum to the target.
                    # _adjusted combos carry no overlap list in fit: their
                    # global target is the whole-pie total, so no filtering.
                    # (2026-10-01: the _adjusted builder now rescales "global"
                    # combos to the pie; before that they sat 1.4x too high.)
                    overlap_slugs = None
                    if pos == "global":
                        overlap_slugs = set(combo.get("fit", {}).get("global", {}).get("overlap_slugs", [])) or None
                    for source_id, value in values.items():
                        player_key = self.comparison["player_keys"].get(source_id)
                        if pos == "global":
                            if overlap_slugs is not None and source_id not in overlap_slugs:
                                continue
                            if isinstance(value, (int, float)):
                                total += value
                        elif position_by_key.get(player_key) == pos and isinstance(value, (int, float)):
                            total += value
                    self.assertLessEqual(
                        abs(total - target),
                        tolerance,
                        f"{source} {key} {pos} total {total:.1f} should match fixed-pie target {target}",
                    )

    def test_nulls_are_not_silently_zero_filled(self):
        by_name = {player["name"]: player for player in self.players["players"]}
        self.assertIsNone(by_name["Kyle Juszczyk"].get("pm_ros"))
        self.assertNotEqual(0, by_name["Kyle Juszczyk"].get("pm_ros"))
        text = (APP / "assets" / "curve-widget.js").read_text(encoding="utf-8")
        self.assertIn("return null", text)
        self.assertRegex(text, r"drawing\s*=\s*false")

    def test_roster_lines_are_two_transitions(self):
        text = (APP / "assets" / "curve-widget.js").read_text(encoding="utf-8")
        self.assertIn("Starter → Bench", text)
        self.assertIn("Bench → Waiver", text)
        # JEG-508: the footnote names the fixed league pie, not an ESPN leg.
        self.assertIn("totals the league pie", text)
        self.assertNotIn("ESPN leg’s pie", text)
        self.assertIn("fixedPieDiagnostics", text)
        self.assertIn("window.TradeValueCurveDiagnostics", text)

    def test_curve_defaults_are_grouped_and_include_raw_value_above_waivers(self):
        text = (APP / "assets" / "curve-widget.js").read_text(encoding="utf-8")
        html = (APP / "index.html").read_text(encoding="utf-8")
        # JEG-508 (VP-6.4 / OC-7 / VP-10): the Indexed tab opens on the four
        # published charts (projections off by default); every series comes
        # from the value pipeline; the ESPN anchor builders are retired.
        self.assertIn("Projections (Adjusted values)", text)
        self.assertIn("Trade charts (Adjusted values)", text)
        self.assertIn("Trade charts (rescaled)", text)
        self.assertIn("Projections (value above waivers)", text)
        self.assertIn('DEFAULT_INDEXED_SOURCES = ["usatoday", "fantasycalc", "fantasypros", "cbs"]', text)
        self.assertIn("ValueModel.runValuePipeline", text)
        for retired in ("buildCbsAdjustedMap", "buildEspnIndexedMap", "buildEspnRows", "buildPublishedSourceMap"):
            self.assertNotIn(f"function {retired}(", text)
        self.assertIn("DEFAULT_BENCH_SHARE = 0.15", text)
        self.assertIn("setBenchShare", text)
        self.assertIn("Bench %", text)
        self.assertIn("espn_vorp", text)
        self.assertIn("visiblePlayersList", html)
        self.assertIn("curvePlayerSearch", html)
        self.assertIn("yslider", html)
        self.assertNotIn("Legacy projection comparison", html)
        self.assertIn('let position = "ALL"', text)
        # VP-7.4: the default lock is the blended DDF Value.
        self.assertIn('let lockOrder = "ddf_value"', text)

    def test_dashboard_copy_does_not_surface_old_branding(self):
        html = (APP / "index.html").read_text(encoding="utf-8")
        names = ["curve-widget.js", "comparison-dashboard.js", "comparison-dashboard.css"]
        sources = {name: (APP / "assets" / name).read_text(encoding="utf-8") for name in names}
        # Jeremy 2026-10-08 (launch): the brand is Data Driven Football on the
        # main page too, matching v2. The old rule forbade the name here.
        self.assertIn("<title>Trade Value · Data Driven Football</title>", html)
        self.assertNotIn("Trade Value Dashboard</title>", html)
        self.assertNotIn("legacy model", html.lower())
        self.assertNotIn('"key":"ddf"', html)
        # The page itself too (its inline scripts and markup), minus HTML
        # comments and the embedded players-data JSON, which is data the page
        # never prints (its meta.method_note is not rendered).
        page = re.sub(r"<!--.*?-->", "", html, flags=re.S)
        page = re.sub(r'(<script id="players-data" type="application/json">).*?(</script>)',
                      r"\1\2", page, flags=re.S)
        sources["index.html"] = page
        for name, text in sources.items():
            self.assertEqual([], visible_ddf_lines(name if name != "index.html" else "index.js", text),
                             f"user-visible 'DDF' in {name} (only comments may say DDF)")
        self.assertNotIn("sourcePicker", "\n".join(sources.values()))

    def test_source_compatibility_uses_selected_league_shape(self):
        curve = (APP / "assets" / "curve-widget.js").read_text(encoding="utf-8")
        comparison = (APP / "assets" / "comparison-dashboard.js").read_text(encoding="utf-8")
        self.assertIn("sourceComboExists", curve)
        self.assertIn('ValueModel.sourceComboKey(key, scoring, teams, 1)', curve)
        self.assertIn("Not available for", comparison)
        self.assertIn('ValueModel.sourceComboKey(key, state.scoring, state.teams, 1)', comparison)
        self.assertIn("activeReferenceWeek", comparison)
        self.assertIn("isWeekCurrent", comparison)
        self.assertIn("sourceAvailable", comparison)
        self.assertIn("sourceIsStale", comparison)
        self.assertIn("stale", comparison)

    def test_kdst_not_carried_and_excluded_from_chart(self):
        # JEG-211 (Jeremy 2026-10-03) excluded K/DST from the chart; GAP-029
        # (Jeremy 2026-10-08) stopped carrying them at all: no K/DST rows.
        text = (APP / "assets" / "curve-widget.js").read_text(encoding="utf-8")
        players = load_json(FIXTURES / "players.json")["players"]
        specialists = [player["name"] for player in players if player.get("pos") in {"K", "DST"}]
        self.assertEqual([], specialists[:5])
        # Chart surfaces exclude K/DST: CHART_POSITIONS is the skill-position
        # order only, and rows outside it are dropped before render.
        self.assertIn("const CHART_POSITIONS = [...POSITION_ORDER];", text)
        self.assertIn("if (!Number.isInteger(playerKey) || !name || !CHART_POSITIONS.includes(player.pos)) return;", text)
        self.assertNotIn("K/DST projection artifact", text)

    def test_all_position_order_and_y_axis_use_visible_window(self):
        text = (APP / "assets" / "curve-widget.js").read_text(encoding="utf-8")
        # Lock order default is the blended DDF Value (JEG-508 VP-7.4; was
        # "espn"); ALL-position handling uses the current lockOrder value.
        self.assertIn('position === "ALL"', text)
        self.assertIn('let lockOrder = "ddf_value"', text)
        self.assertIn("selectedRankSourceKey", text)
        self.assertIn("every curve shares", text)
        self.assertIn("sharedPlayerAxis", text)
        # 2026-10-03 (c1cc0b8): variable renamed sourceKey -> key in refactor;
        # the visible-window logic still reads row values per key.
        self.assertIn("row.values[key]", text)
        # 2026-10-03 (heartbeat): orderComparator was refactored to (a, b)
        # params using values[lockOrder] (was row.values[sourceKey]); the
        # ALL-position ordering still keys off the current lockOrder value.
        self.assertIn("a.values[lockOrder]", text)
        self.assertIn("b.values[lockOrder]", text)
        self.assertIn("slice(Math.max(0, zoomLow - 1), Math.max(zoomLow, zoomHigh))", text)
        self.assertIn("syncYAxis", text)
        self.assertIn("yAxisAuto", text)

    def test_top_indexed_values_preserve_high_overall_scale(self):
        self.assertEqual([], overall_scale_problems(self.comparison))

    def test_scale_floor_follows_chart_type_not_hold_or_drift(self):
        """JEG-1700: a one-factor chart whose top falls under 38 with its pie
        intact (USA Today, Week 12) passes, held or not; anchor-scale charts
        under 38 still fail. The build's own holds are cleared so USA Today is the
        only held chart (test_seeded_hold_build holds FantasyCalc, which shares
        ESPN's full_12 combo with it)."""
        drift = without_holds(self.comparison)
        usatoday = drift["sources"].get("usatoday") or {}
        espn_combos = (drift["sources"].get("espn") or {}).get("combos") or {}
        for name, combo in (usatoday.get("combos") or {}).items():
            fit = (combo.get("fit") or {}).get("order_preserving_rescale")
            if not fit:
                continue
            # The Week 12 drift: ESPN's values over these players fall, so the factor
            # and the top fall with them and the pie stays exact (held_pie_problems).
            ratio = 35.78445859872612 / (max(float(v) for v in combo["native"].values()) * fit["factor"])
            fit["factor"] *= ratio
            combo["reindexed"] = {k: float(combo["native"][k]) * fit["factor"] for k in combo["reindexed"]}
            scale_recorded_totals(combo, ratio)
            espn = espn_combos.get(name) or espn_combos.get(re.sub(r"_qb[12]$", "", name)) or {}
            for key in ("values", "reindexed"):
                if espn.get(key):
                    espn[key] = {k: (v * ratio if isinstance(v, (int, float)) else v) for k, v in espn[key].items()}
        if not usatoday.get("combos"):
            self.skipTest("no USA Today chart in this build")
        self.assertEqual([], overall_scale_problems(drift))
        drift["sources"]["usatoday"]["validationHold"] = {"reason": "JEG-1700 seeded hold"}
        self.assertEqual([], overall_scale_problems(drift))

        low = copy.deepcopy(self.comparison)
        for source in ("espn", "cbsros", "razzball"):
            for combo in ((low["sources"].get(source) or {}).get("combos") or {}).values():
                key = "values" if combo.get("values") else "reindexed"
                combo[key] = {k: (v * 0.4 if isinstance(v, (int, float)) else v)
                              for k, v in (combo.get(key) or {}).items()}
        self.assertTrue(any("below 38" in p for p in overall_scale_problems(low)))

    def test_held_one_factor_chart_keeps_its_scale(self):
        """JEG-1700 (Jeremy, 2026-11-24, option A1): a held one-factor chart must match
        its own recorded anchor total and stay within the band of today's ESPN total."""
        base = without_holds(self.comparison)
        if not ((base["sources"].get("usatoday") or {}).get("combos")):
            self.skipTest("no USA Today chart in this build")

        def held(chart_ratio=1.0, recorded_ratio=1.0, espn_ratio=1.0):
            doc = copy.deepcopy(base)
            usatoday = doc["sources"]["usatoday"]
            usatoday["validationHold"] = {"reason": "JEG-1700 seeded hold"}
            for combo in usatoday["combos"].values():
                fit = (combo.get("fit") or {}).get("order_preserving_rescale")
                if fit:
                    fit["factor"] *= chart_ratio
                    combo["reindexed"] = {k: v * chart_ratio for k, v in combo["reindexed"].items()}
                    scale_recorded_totals(combo, recorded_ratio)
            for combo in ((doc["sources"].get("espn") or {}).get("combos") or {}).values():
                for key in ("values", "reindexed"):
                    if combo.get(key):
                        combo[key] = {k: (v * espn_ratio if isinstance(v, (int, float)) else v)
                                      for k, v in combo[key].items()}
            return [p for p in overall_scale_problems(doc) if p.startswith("usatoday")]

        self.assertEqual([], held())
        # Halved and held: the Indexed total no longer equals its recorded anchor total.
        self.assertTrue(any("recorded anchor total" in p for p in held(chart_ratio=0.5)), held(chart_ratio=0.5))
        # Held on a previous ESPN anchor (JEG-1583): indexed and recorded 7% higher, consistent.
        self.assertEqual([], held(chart_ratio=1.07, recorded_ratio=1.07))
        # Held while ESPN's total moved 7% (the Week 11 -> 12 drift).
        self.assertEqual([], held(espn_ratio=0.93))
        # ESPN's total moved 40% with the held chart unchanged: outside the band.
        self.assertTrue(any("within 25%" in p for p in held(espn_ratio=0.6)), held(espn_ratio=0.6))
        # A coherent collapse (values and recorded total halved together) is caught by the band.
        self.assertTrue(any("within 25%" in p for p in held(chart_ratio=0.5, recorded_ratio=0.5)))

    def test_player_table_supports_configurable_fields(self):
        text = (APP / "assets" / "comparison-dashboard.js").read_text(encoding="utf-8")
        self.assertNotIn('key:"latest_news"', text)
        self.assertIn("visibleColumns()", text)
        self.assertIn("setTableSort", text)
        # Player news (and its expandable per-player rows) was retired
        # 2026-10-08 (chore/retire-extras): no producer since 2026-09-20.
        self.assertNotIn("renderExpandedRow", text)
        self.assertNotIn("TradeValuePlayerNews", text)
        # GAP-MAIN-TABLE-ESPN-DRIFT (2026-10-08): the table renders the chart
        # engine's rows; it no longer carries its own ESPN / roster-shape math
        # (buildEspnIndexedMap, buildEspnVorpMap, normalizeRosterShape,
        # buildEspnRows), which had drifted from the chart.
        self.assertIn("getAllRows()", text)
        self.assertIn('"trade-value-rows-change"', text)
        self.assertIn("DEFAULT_BENCH_SHARE = 0.15", text)
        self.assertIn('key:"espn_role"', text)
        self.assertIn("ESPN value above waivers, raw", text)

    def test_data_health_has_no_retired_player_news_card(self):
        # chore/retire-extras (2026-10-08): the player-news artifact had no
        # producer (inputs only in a local raw folder; last built 2026-09-20)
        # and showed only as a permanently stale card. It is gone from the
        # build, the page and the published assets.
        html = (APP / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("player-news.json", html)
        self.assertNotIn("Player news pipeline", html)
        self.assertNotIn("news matches", html)
        for root in (APP / "assets", ROOT / "dist" / "assets", FIXTURES):
            self.assertFalse((root / "player-news.json").exists(), root)
        sync = (ROOT / "pipelines" / "sync_dashboard_artifacts.py").read_text(encoding="utf-8")
        self.assertNotIn("player-news.json", sync)
        product_data = (APP / "assets" / "product-data.js").read_text(encoding="utf-8")
        self.assertNotIn("player-news.json", product_data)
        self.assertIn('fetch("assets/reference-freshness.json")', html)
        self.assertIn("Reference freshness pipe", html)
        self.assertTrue((APP / "assets" / "reference-freshness.json").exists())

    def test_default_qb_waiver_transition_is_zero_value_boundary(self):
        players = load_json(FIXTURES / "players.json")["players"]
        by_key = {
            player["player_key"]: player
            for player in players
            if player.get("pos") in {"QB", "RB", "WR", "TE"}
        }
        sources = self.comparison["sources"]
        source_keys = present_sources(self.comparison, [
            "usatoday",
            "fantasycalc",
            "fantasypros",
            "cbs",
            "espn",
            "fantasycalc_adjusted",
            "usatoday_adjusted",
            "fantasypros_adjusted",
        ])

        def combo_key(source):
            return "full_12_qb1" if source in {"fantasycalc", "fantasycalc_adjusted"} else "full_12"

        source_maps = {}
        for source in source_keys:
            combo = sources[source]["combos"][combo_key(source)]
            values = combo.get("values") or combo.get("reindexed") or {}
            native = combo.get("native") or {}
            source_maps[source] = {}
            for source_id, value in values.items():
                if source in {"fantasypros", "fantasypros_adjusted"} and source_id not in native:
                    continue
                player_key = self.comparison["player_keys"].get(source_id)
                if player_key in by_key and isinstance(value, (int, float)):
                    source_maps[source][player_key] = max(0, value)

        all_keys = set().union(*[set(values) for values in source_maps.values()])
        rows = []
        for player_key in all_keys:
            player = by_key[player_key]
            if player["pos"] != "QB":
                continue
            rank = player.get("preseason_ecr_rank")
            row_values = {source: source_maps[source].get(player_key) for source in source_keys}
            rows.append((rank if isinstance(rank, int) else 9999, player["name"], row_values))
        rows.sort(key=lambda item: (item[0], item[1]))

        last_positive = 0
        for index, (_, _, values) in enumerate(rows, 1):
            max_value = max([value for value in values.values() if isinstance(value, (int, float))], default=0)
            if max_value > 0:
                last_positive = index

        # 2026-10-01 (JEG-13): ESPN section rebuilt from the explicit-zero
        # DDF leg (492 players, 76 priced QBs). The last positive is now at
        # 45 (Mariota, last positive-QB boundary in the rebuilt section);
        # the 35 boundary reflected the old 353-player stale-pie section.
        # 2026-10-04: FantasyCalc's refreshed snapshot (Jeremy-approved)
        # newly prices Tyson Bagent (native 3.0 -> 0.0135; absent from the
        # pre-refresh fixture), moving the last-positive QB boundary to 48.
        # Verified against the pipeline-built fixture, not a hand edit.
        # 2026-10-05 (JEG-ECR-EXIT): ESPN-primary universe has 37 QBs
        # (vs 76 in the ECR era); the last-positive boundary moves to 36.
        # Verified against the rebuilt fixture.
        # JEG-392 (2026-10-05): with the ESPN-zeroed / comparison-keyed QBs
        # back on the board the boundary returns to 48 (the pre-ECR-exit
        # value) -- the 36 pin was an artifact of the 425-row universe.
        # 2026-10-07 (JEG332-STORED-DRIFT): published charts now save 0 for
        # players at/below the waiver line instead of the pie fallback. Rows
        # 36-48 were positive only through those fallbacks (Jameis Winston
        # USA Today 0.7 / FantasyCalc 0.13, Marcus Mariota FantasyPros 1.22 /
        # FantasyCalc 0.23, Tyson Bagent FantasyCalc 0.014), so the last
        # positive QB is #35 Deshaun Watson (ESPN 0.6). Verified against the
        # rebuilt fixture and the pre-fix fixture.
        # 2026-10-08: the boundary pin (35, re-pinned six times as data
        # moved) is retired (GAP-DATA-SNAPSHOT-PINS). JEG-482 (same day)
        # retired the saved-value rule behind it: a published chart's Indexed
        # values are its natives times one factor (tests/test_rank_guard.py),
        # so it no longer pays 0 at its waiver line; the VORP vs waivers view
        # does (tests/test_short_chart_waiver.py). What stays here: the
        # default QB list does reach zero-value rows.
        self.assertGreater(last_positive, 0, "no positive QB on the default board")
        self.assertLess(last_positive, len(rows), "every QB is positive: no waiver transition")


class BrandingScanTest(unittest.TestCase):
    """The scanner behind the old-branding guard, tested against synthetic sources so
    each rule is shown to catch the defect it names (JEG-25)."""

    def hits(self, src, name="x.js"):
        return visible_ddf_lines(name, src)

    def test_ddf_in_a_line_comment_is_ignored(self):
        self.assertEqual([], self.hits("const a = 1; // the DDF-native anchor\n"))

    def test_ddf_in_a_block_comment_is_ignored(self):
        self.assertEqual([], self.hits("/* DDF tiers\n   more DDF */\nconst a = 1;\n"))

    def test_a_visible_ddf_string_is_caught(self):
        self.assertEqual(1, len(self.hits('const label = "DDF Rankings";\n')))

    def test_the_old_methodology_label_is_caught(self):
        # GAP-020: the abbreviation is not allowed even in the methodology label.
        self.assertEqual(1, len(self.hits('return "DDF methodology";\n')))
        self.assertEqual([], self.hits('return "Data Driven Football methodology";\n'))

    def test_slashes_inside_a_string_do_not_hide_a_visible_ddf(self):
        src = 'const u = "https://x.test/a"; const l = "DDF Rankings";\n'
        self.assertEqual(1, len(self.hits(src)))

    def test_a_regex_literal_with_a_quote_does_not_hide_a_following_comment(self):
        # Without regex-literal detection the quote inside /"/ opens a "string" that
        # swallows the trailing comment, which then counts as a visible DDF.
        self.assertEqual([], self.hits('const re = /"/; // DDF note\n'))
        # And real code after the regex must still be scanned.
        self.assertEqual(1, len(self.hits('const re = /"/; const l = "DDF Rankings";\n')))

    def test_a_regex_after_a_keyword_is_still_a_regex(self):
        # `return /"/` has a word, not punctuation, before the slash.
        self.assertEqual([], self.hits('function f(s) { return /"/.test(s); } // DDF note\n'))

    def test_template_literals_are_scanned_including_expressions(self):
        self.assertEqual(1, len(self.hits("const t = `DDF ${v}`;\n")))
        self.assertEqual([], self.hits("const t = `x ${a /* DDF */} y`;\n"))
        # `//` inside a template literal is text, not a comment: without template
        # handling it would hide the visible string that follows on the same line.
        src = 'const t = `https://x.test/${v}`; const l = "DDF Rankings";\n'
        self.assertEqual(1, len(self.hits(src)))

    def test_css_comment_is_ignored_but_a_content_string_is_caught(self):
        self.assertEqual([], self.hits("/* DDF */ .a { color: red; }", "x.css"))
        self.assertEqual(1, len(self.hits('.a::after { content: "DDF"; }', "x.css")))

    def test_css_is_not_scanned_as_javascript(self):
        # `//` is not a comment in CSS: the JS scanner would treat url(//cdn...) as one
        # and hide the visible content string after it.
        css = '.a{background:url(//cdn.test/a.png)} .b::after{content:"DDF"}'
        self.assertEqual(1, len(self.hits(css, "x.css")))

    def test_the_real_assets_have_no_unterminated_scan_state(self):
        # A scan that went wrong (e.g. swallowed the rest of a file as one string or
        # comment) would drop most of the source; the stripped code must stay large.
        for name in ("curve-widget.js", "comparison-dashboard.js"):
            text = (APP / "assets" / name).read_text(encoding="utf-8")
            stripped = strip_comments(name, text)
            self.assertGreater(len(stripped), 0.7 * len(text), name)


if __name__ == "__main__":
    unittest.main()
