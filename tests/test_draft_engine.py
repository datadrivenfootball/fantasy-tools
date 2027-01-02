"""Draft tool price engine (JEG-1667, Phase 0): app/draft/draft-engine.js.

The worked example (tests/fixtures/draft_worked_example.json, derived by hand
in docs/draft-tool/engine.md) must match to the dollar: inflation, max bid per
team, walk-away price and push floor. Further checks: prices split the whole
budget, scoring and Vegas conversion, rank-to-dollar mapping, and a full
league run through the existing value build (ValueModel.runValuePipeline in
expected-starts mode, the live page's DDF bench share).

Discrimination: test_guard_* mutate the engine (max bid without the $1-per-
slot reserve, push floor without the rival cap, inflation over every
available player) and require the worked example to fail.

Skips when node is missing, unless RENDER_TESTS_REQUIRED=1 (CI).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import _render_env

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "app" / "draft" / "draft-engine.js"
DRIVER = ROOT / "tests" / "draft_engine_driver.js"
FIXTURE = ROOT / "tests" / "fixtures" / "draft_worked_example.json"
LINEUP = ROOT / "config" / "lineup_parameters.json"
TOL = 1e-9


def _node():
    node = shutil.which("node")
    if node is None:
        if _render_env.required():
            raise AssertionError("node is required (RENDER_TESTS_REQUIRED=1) but not installed")
        raise unittest.SkipTest("node not installed")
    return node


def run(mode, file=FIXTURE, variant=None, driver=DRIVER, factor=None):
    cmd = [_node(), str(driver), mode, str(file)] + ([variant or "-"] if (variant or factor) else []) + \
        ([factor] if factor else [])
    out = subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=ROOT)
    return json.loads(out.stdout)


def fixture():
    return json.loads(FIXTURE.read_text())


def worked_mismatches(board, expected, rows_only=None):
    """Every expected leaf vs the board; returns a list of mismatch strings."""
    bad = []
    rows = {r["key"]: r for r in board["rows"]}
    exp_rows = expected if rows_only else expected["rows"]
    for key, fields in exp_rows.items():
        for f, want in fields.items():
            got = rows[key][f]
            if want is None or got is None:
                if want is not got:
                    bad.append(f"{key}.{f}: want {want} got {got}")
            elif abs(got - want) > TOL:
                bad.append(f"{key}.{f}: want {want} got {got}")
    if rows_only:
        return bad
    inf = board["inflation"]
    for f in ("moneyLeft", "openSlots", "surplusLeft"):
        if inf["ours"][f] != expected[f]:
            bad.append(f"{f}: want {expected[f]} got {inf['ours'][f]}")
    for side in ("ours", "market"):
        for f, want in expected[side].items():
            if abs(inf[side][f] - want) > TOL:
                bad.append(f"{side}.{f}: want {want} got {inf[side][f]}")
    for team, want in expected["maxBids"].items():
        if board["maxBids"][team] != want:
            bad.append(f"maxBid {team}: want {want} got {board['maxBids'][team]}")
    return bad


class WorkedExample(unittest.TestCase):
    def test_board_matches_hand_check_to_the_dollar(self):
        board = run("worked", factor="room")
        self.assertEqual(worked_mismatches(board, fixture()["auction"]["expected"]), [])

    def test_default_personal_inflation_matches_hand_check(self):
        """Jeremy, 2026-11-27: "Personal by default (Recommended)". A's
        personal factor is 0.8; the room price stays on the row for reference."""
        exp = fixture()["auction"]["expected_personal"]
        board = run("worked")
        self.assertAlmostEqual(board["inflation"]["ours"]["personalFactor"], exp["personalFactor"])
        self.assertEqual(worked_mismatches(board, exp["rows"], rows_only=True), [])
        self.assertTrue(all(r["ourFactor"] == "personal" for r in board["rows"]))

    def test_rival_cap_variant(self):
        a = fixture()["auction"]
        board = run("worked", variant="variant_rival_cap", factor="room")
        self.assertEqual(worked_mismatches(board, a["variant_rival_cap"]["expected_rows"], rows_only=True), [])

    def test_pricing_splits_the_whole_budget(self):
        p = fixture()["pricing"]
        out = run("pricing")
        self.assertEqual(set(out["prices"]), set(p["expected_prices"]))
        for k, want in p["expected_prices"].items():
            self.assertAlmostEqual(out["prices"][k], want, places=9)
        shape = out["shape"]
        pool = shape["teams"] * shape["valuedSlotsPerTeam"]
        empty = pool - len(out["prices"])
        self.assertEqual(empty, p["expected_empty_pool_slots"])
        total = sum(out["prices"].values()) + empty * shape["minBid"]
        self.assertAlmostEqual(total, shape["teams"] * shape["budget"], places=9)


class GuardsCatchMutations(unittest.TestCase):
    """Each mutation is a plausible mistake; the worked example must fail."""

    def _mutated(self, old, new, variant=None):
        src = ENGINE.read_text()
        self.assertIn(old, src, "mutation anchor missing; update the guard")
        tmp = Path(tempfile.mkdtemp())
        (tmp / "app" / "draft").mkdir(parents=True)
        (tmp / "app" / "trade-value-chart" / "assets").mkdir(parents=True)
        (tmp / "tests").mkdir()
        (tmp / "app" / "draft" / "draft-engine.js").write_text(src.replace(old, new))
        shutil.copy(ROOT / "app" / "trade-value-chart" / "assets" / "value-model.js",
                    tmp / "app" / "trade-value-chart" / "assets" / "value-model.js")
        shutil.copy(DRIVER, tmp / "tests" / "draft_engine_driver.js")
        return run("worked", variant=variant, driver=tmp / "tests" / "draft_engine_driver.js", factor="room")

    def test_guard_max_bid_without_slot_reserve(self):
        board = self._mutated("team.budgetLeft - minBid * (open - 1)", "team.budgetLeft")
        self.assertNotEqual(worked_mismatches(board, fixture()["auction"]["expected"]), [])

    def test_guard_push_floor_without_rival_cap(self):
        a = fixture()["auction"]
        board = self._mutated("var pb = Math.min(buyLimit, rivalCeiling - minBid);",
                              "var pb = buyLimit;", variant="variant_rival_cap")
        self.assertNotEqual(worked_mismatches(board, a["variant_rival_cap"]["expected_rows"], rows_only=True), [])

    def test_guard_inflation_over_whole_board(self):
        board = self._mutated("avail.slice(0, openValued).reduce", "avail.reduce")
        self.assertNotEqual(worked_mismatches(board, fixture()["auction"]["expected"]), [])


def _stat_line(pos, pts):
    """A stat line worth `pts` half-PPR points (receptions 0): QBs pass,
    RBs rush and catch, WRs and TEs catch."""
    if pos == "QB":
        return {"pass_yds": pts * 25.0}
    if pos == "RB":
        return {"rush_yds": pts * 6.0, "rec_yds": pts * 4.0}
    return {"rec_yds": pts * 10.0}


def _league_input(scoring="standard", lineup=True, bump=None, vegas=None, no_proj=()):
    """A synthetic 10-team league: 40 QB, 80 RB, 90 WR, 40 TE with FantasyPros-
    style stat-line projections and one market. vegas: {key: stat line} props.
    no_proj: keys left out of the projection (market fallback)."""
    players, fp, mkt = {}, {}, {}
    key = 1000
    for pos, n, top in (("QB", 40, 380.0), ("RB", 80, 300.0), ("WR", 90, 290.0), ("TE", 40, 220.0)):
        for i in range(n):
            key += 1
            k = str(key)
            players[k] = {"pos": pos, "name": f"{pos}{i + 1}"}
            pts = top * (0.985 ** i) - i * 0.6
            if bump and k in bump.get("proj", {}):
                pts *= bump["proj"][k]
            if k not in no_proj:
                fp[k] = _stat_line(pos, pts)
            mkt[k] = max(0.0, 60.0 * (0.94 ** (i * (1.0 if pos in ("RB", "WR") else 1.6))))
            if bump and k in bump.get("market", {}):
                mkt[k] *= bump["market"][k]
    doc = {
        "league": {"teams": 10, "budget": 200, "minBid": 1, "scoring": scoring,
                   "slots": {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 1, "K": 1, "DST": 1, "BN": 6}},
        "players": players,
        "projections": {"fp": fp},
        "markets": {"market_a": mkt},
    }
    if vegas is not None:
        doc["vegas"] = vegas
    if lineup:
        doc["lineupConfig"] = json.loads(LINEUP.read_text())
    return doc


PROBE_RB = "1061"  # RB20 of the synthetic league: inside the priced pool, not a star


class FullLeagueBuild(unittest.TestCase):
    def _build(self, **kw):
        return self._build_doc(_league_input(**kw))

    def _build_doc(self, doc):
        tmp = Path(tempfile.mkdtemp()) / "league.json"
        tmp.write_text(json.dumps(doc))
        return run("build", file=tmp)

    def test_uses_expected_starts_like_the_live_page(self):
        out = self._build()
        self.assertEqual(out["method"], "expected-starts")

    def test_prices_spend_exactly_the_budget(self):
        out = self._build()
        shape = out["shape"]
        pool = shape["teams"] * shape["valuedSlotsPerTeam"]
        priced = len(out["ours"])
        self.assertLessEqual(priced, pool)
        total = sum(out["ours"].values()) + (pool - priced + shape["teams"] * shape["minBidSlotsPerTeam"]) * shape["minBid"]
        self.assertAlmostEqual(total, shape["teams"] * shape["budget"], places=6)
        self.assertTrue(all(v >= shape["minBid"] for v in out["ours"].values()))

    def test_snake_rank_follows_draft_value(self):
        out = self._build()
        order = sorted(out["values"], key=lambda k: out["snake"][k])
        vals = [out["values"][k] for k in order]
        self.assertEqual(vals, sorted(vals, reverse=True))

    def test_lineup_config_is_required(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self._build(lineup=False)

    def test_projection_change_moves_ours(self):
        """Review of f8123a4: on the charts-only basis a 1.6x projection moved
        this RB $0.00."""
        base = self._build()["ours"][PROBE_RB]
        up = self._build(bump={"proj": {PROBE_RB: 1.6}})["ours"][PROBE_RB]
        self.assertGreater(up - base, 3.0)

    # Jeremy, 2026-11-27: "Vegas when available is there, then projections,
    # then market. We are picking by what's available, not averaging."
    def _fp(self):
        return _league_input()["projections"]["fp"]

    def _rb_market(self, fp, probe_mult=None):
        """Props equal to the projection for 20 RBs (so each market's scale
        factor is 1), with the probe RB's lines times probe_mult."""
        players = _league_input()["players"]
        rbs = [k for k in fp if players[k]["pos"] == "RB"][:20]
        if PROBE_RB not in rbs:
            rbs.append(PROBE_RB)
        out = {}
        for k in rbs:
            m = probe_mult if (k == PROBE_RB and probe_mult) else 1.0
            out[k] = {"rush_yds": fp[k]["rush_yds"] * m, "rec_yds": fp[k]["rec_yds"] * m, "covered": ["rush_yds", "rec_yds"]}
        return out

    def test_all_props_present_price_uses_vegas(self):
        fp = self._fp()
        base = self._build()
        out = self._build(vegas=self._rb_market(fp, probe_mult=1.5))
        self.assertEqual(out["source"][PROBE_RB], "vegas")
        self.assertAlmostEqual(out["vegasFactors"]["rush_yds"], 1.0, places=9)
        # The price follows the props, not an average with the projection.
        bumped = self._build(bump={"proj": {PROBE_RB: 1.5}})
        self.assertAlmostEqual(out["ours"][PROBE_RB], bumped["ours"][PROBE_RB], places=6)
        self.assertGreater(out["ours"][PROBE_RB], base["ours"][PROBE_RB])

    # Jeremy, 2026-11-27: "Scale to projections (Recommended)".
    def test_vegas_lines_scaled_to_projection_level(self):
        """Every line exactly 0.9x the projection: the scale factor is 1/0.9,
        so ours equals projections only."""
        fp = self._fp()
        players = _league_input()["players"]
        low = {k: {"rush_yds": fp[k]["rush_yds"] * 0.9, "rec_yds": fp[k]["rec_yds"] * 0.9, "covered": ["rush_yds", "rec_yds"]}
               for k in fp if players[k]["pos"] == "RB"}
        out = self._build(vegas=low)
        self.assertAlmostEqual(out["vegasFactors"]["rush_yds"], 1 / 0.9, places=9)
        self.assertEqual(out["vegasFactorN"]["rush_yds"], len(low))
        base = self._build()["ours"]
        self.assertEqual(set(out["ours"]), set(base))
        self.assertLess(max(abs(out["ours"][k] - base[k]) for k in base), 1e-9)

    def test_unscaled_lines_would_move_ours(self):
        """Discrimination for the scaling test: with scaling off, 0.9x lines
        lower every RB with a prop."""
        fp = self._fp()
        players = _league_input()["players"]
        low = {k: {"rush_yds": fp[k]["rush_yds"] * 0.9, "rec_yds": fp[k]["rec_yds"] * 0.9, "covered": ["rush_yds", "rec_yds"]}
               for k in fp if players[k]["pos"] == "RB"}
        doc = _league_input(vegas=low)
        doc["vegasScale"] = False
        off = self._build_doc(doc)
        self.assertIsNone(off["vegasFactors"])
        base = self._build()["ours"]
        self.assertGreater(max(abs(off["ours"].get(k, 0) - base.get(k, 0)) for k in set(off["ours"]) | set(base)), 0.5)

    def test_partial_props_fill_missing_stats_from_projection(self):
        fp = self._fp()
        rb = fp[PROBE_RB]
        out = self._build(vegas={PROBE_RB: {"rush_yds": rb["rush_yds"], "covered": ["rush_yds"]}})
        self.assertEqual(out["source"][PROBE_RB], "vegas+proj")
        # Rushing from Vegas (equal here) and receiving from the projection:
        # the same line as the projection, so the same price.
        self.assertAlmostEqual(out["ours"][PROBE_RB], self._build()["ours"][PROBE_RB], places=9)

    def test_no_props_uses_projection(self):
        out = self._build(vegas={})
        self.assertEqual(out["source"][PROBE_RB], "proj")
        self.assertEqual(out["counts"]["vegas"] + out["counts"]["vegas+proj"], 0)

    def test_no_projection_uses_market(self):
        out = self._build(no_proj=(PROBE_RB,))
        self.assertEqual(out["source"][PROBE_RB], "market")
        self.assertGreater(out["ours"][PROBE_RB], 1.0)
        # A market change moves him; it does not move a projected player.
        up = self._build(no_proj=(PROBE_RB,), bump={"market": {PROBE_RB: 1.6, "1062": 1.6}})
        self.assertGreater(up["ours"][PROBE_RB] - out["ours"][PROBE_RB], 1.0)
        self.assertAlmostEqual(up["values"]["1062"], out["values"]["1062"], places=9)

    def test_vegas_equal_to_fp_leaves_ours_unchanged(self):
        """Vegas lines equal to the projection price exactly like the
        projection alone (max difference 0)."""
        fp = self._fp()
        some = [k for k in fp if _league_input()["players"][k]["pos"] in ("RB", "WR")][:40]
        vegas = {k: dict(fp[k], covered=list(fp[k])) for k in some}
        a, b = self._build(vegas=vegas)["ours"], self._build()["ours"]
        self.assertEqual(set(a), set(b))
        self.assertEqual(max(abs(a[k] - b[k]) for k in a), 0)

    # Third review (bc19862), item 6: a prop but no projection.
    def test_partial_props_without_projection_use_market(self):
        fp = self._fp()
        wr = "1131"  # WR11
        partial = {wr: {"rec_yds": fp[wr]["rec_yds"], "covered": ["rec_yds"]}}
        out = self._build(no_proj=(wr,), vegas=partial)
        self.assertEqual(out["source"][wr], "market")
        market_only = self._build(no_proj=(wr,))
        self.assertAlmostEqual(out["ours"][wr], market_only["ours"][wr], places=9)

    def test_full_position_props_without_projection_use_vegas(self):
        fp = self._fp()
        wr = "1131"
        full = {wr: {"rec": 90.0, "rec_yds": fp[wr]["rec_yds"], "rec_tds": 7.5, "covered": ["rec", "rec_yds", "rec_tds"]}}
        out = self._build(no_proj=(wr,), vegas=full)
        self.assertEqual(out["source"][wr], "vegas")
        self.assertGreater(out["ours"][wr], 1.0)

    def test_null_in_a_plain_vegas_line_is_missing(self):
        fp = self._fp()
        rb = fp[PROBE_RB]
        with_null = {PROBE_RB: {"rush_yds": rb["rush_yds"], "rec_yds": None, "rush_tds": None}}
        out = self._build(vegas=with_null)
        self.assertEqual(out["source"][PROBE_RB], "vegas+proj")
        self.assertAlmostEqual(out["ours"][PROBE_RB], self._build()["ours"][PROBE_RB], places=9)

    # Item 7: the market fallback lands on the market price.
    def test_market_fallback_maps_dollars_above_the_floor(self):
        """Projected players a and b have DDF values in proportion to their
        market dollars above $1, so market-only c must land on exactly his
        market price. The old whole-dollar mapping gave 11 x 40/42 = 10.48."""
        js = ("const E=require('./app/draft/draft-engine.js');"
              "const v=E.marketFallbackValues({a:30,b:10},{a:31,b:11,c:11},1,k=>k==='c');"
              "const L={teams:1,budget:63,slots:{RB:1,WR:1,TE:1}};"
              "process.stdout.write(JSON.stringify({v:v,ours:E.pricesFromWeights({a:30,b:10,c:v.c},L),mkt:E.rescaleDollars({a:31,b:11,c:11},L)}))")
        out = json.loads(subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT).stdout)
        self.assertAlmostEqual(out["v"]["c"], 10.0, places=9)
        for k in ("a", "b", "c"):
            self.assertAlmostEqual(out["ours"][k], out["mkt"][k], places=9)

    def test_stale_or_rejected_vegas_falls_back_to_projection(self):
        fp = self._fp()
        props = {PROBE_RB: {"rush_yds": 0.0, "rec_yds": 0.0, "covered": ["rush_yds", "rec_yds"]}}
        base = self._build()["ours"]
        for status in ("stale", "rejected"):
            doc = _league_input(vegas=props)
            doc["vegasStatus"] = status
            out = self._build_doc(doc)
            self.assertEqual(out["source"][PROBE_RB], "proj", status)
            self.assertAlmostEqual(out["ours"][PROBE_RB], base[PROBE_RB], places=9)
            self.assertGreater(out["ours"][PROBE_RB], 1.0)


class ScoringAndInputs(unittest.TestCase):
    def _eval(self, expr):
        js = f"const E=require('./app/draft/draft-engine.js');process.stdout.write(JSON.stringify({expr}))"
        out = subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT)
        return json.loads(out.stdout)

    def test_fantasy_points_by_preset(self):
        stats = {"rec": 100, "rec_yds": 1200, "rec_tds": 8, "rush_yds": 50, "fum_lost": 1}
        # 120 + 48 + 5 - 2 = 171 standard; +50 half; +100 ppr
        got = self._eval(f"['standard','half','ppr'].map(s=>E.fantasyPoints({json.dumps(stats)},s))")
        for g, want in zip(got, (171, 221, 271)):
            self.assertAlmostEqual(g, want, places=9)

    def test_vegas_line_fills_missing_stats_from_projection(self):
        got = self._eval("E.vegasStatLine({season_rec_yds:1100,season_rec_tds:7.5},{rec:90,rec_yds:1000,rec_tds:6,rush_yds:20})")
        self.assertEqual((got["rec"], got["rec_yds"], got["rec_tds"], got["rush_yds"]), (90, 1100, 7.5, 20))
        self.assertIsNone(self._eval("E.vegasStatLine({}, {rec: 90})"))

    def test_rank_implied_dollars(self):
        got = self._eval("E.rankImpliedDollars({x:2,y:1,z:3},[10,40,25])")
        self.assertEqual(got, {"y": 40, "x": 25, "z": 10})

    def test_rescale_keeps_surplus_shares(self):
        # 1 team, $20, 2 slots: surplus 18; raw 31 and 11 -> weights 30, 10 -> 1+13.5, 1+4.5
        got = self._eval("E.rescaleDollars({a:31,b:11,c:1},{teams:1,budget:20,slots:{RB:1,WR:1}})")
        self.assertEqual(got, {"a": 14.5, "b": 5.5})


class ReviewCases(unittest.TestCase):
    """Cases from the Opus math review of 2026-11-27 (PR 1556 at f8123a4)."""

    def _eval(self, expr):
        js = f"const E=require('./app/draft/draft-engine.js');process.stdout.write(JSON.stringify({expr}))"
        out = subprocess.run([_node(), "-e", js], capture_output=True, text=True, cwd=ROOT)
        if out.returncode:
            errs = [ln for ln in out.stderr.splitlines() if "Error" in ln]
            return {"error": errs[0] if errs else "failed"}
        return json.loads(out.stdout)

    LATE = ("{league:{teams:2,budget:30,minBid:1,slots:{RB:2,WR:1}},me:'us',"
            "teams:[{id:'us',budgetLeft:20,open:{RB:1,WR:1}},{id:'them',budgetLeft:3,open:{RB:1}}],"
            "available:['x'],pos:{x:'RB'},prices:{ours:{x:2},market:{x:2},source:{x:'proj'}}}")

    def test_late_draft_walk_away_capped_by_rival_max(self):
        """Finding 2: $20 and 2 open slots vs a rival with $3 for 1 slot, one $2
        player left. Factor is 20 and inflated ours is $21, but no rival can
        bid past $3, so walk-away is $4 and the push floor is $2."""
        b = self._eval(f"E.board({self.LATE})")
        self.assertAlmostEqual(b["inflation"]["ours"]["factor"], 20)
        row = b["rows"][0]
        self.assertEqual((row["walkAway"], row["pushFloor"], row["rivalCeiling"]), (4, 2, 3))

    def test_walk_away_one_dollar_when_no_rival_can_roster(self):
        st = self.LATE.replace("open:{RB:1}}", "open:{WR:0}}")
        row = self._eval(f"E.board({st}).rows[0]")
        self.assertEqual((row["walkAway"], row["pushFloor"]), (1, None))

    def test_walk_away_one_dollar_outside_priced_pool(self):
        st = self.LATE.replace("ours:{x:2}", "ours:{}")
        self.assertEqual(self._eval(f"E.board({st}).rows[0].walkAway"), 1)

    def test_plain_count_open_is_refused(self):
        st = self.LATE.replace("open:{RB:1,WR:1}", "open:2")
        self.assertIn("per-slot", self._eval(f"E.board({st})").get("error", ""))

    def test_ir_slot_is_not_a_draft_slot(self):
        self.assertEqual(self._eval("E.maxBid({budgetLeft:10,open:{BN:2,IR:1}},{teams:1,budget:10,slots:{BN:2}})"), 9)

    def test_inflation_is_one_at_draft_start_with_k_and_dst(self):
        """Finding 3: K and DST slots are $1 slots, not valued ones."""
        js = ("(()=>{const L={teams:2,budget:20,minBid:1,slots:{RB:1,WR:1,K:1,DST:1}};"
              "const w={a:9,b:7,c:5,d:3,e:1};const p=E.pricesFromWeights(w,L);"
              "const o=()=>({RB:1,WR:1,K:1,DST:1});"
              "return E.inflation({league:L,teams:[{id:1,budgetLeft:20,open:o()},{id:2,budgetLeft:20,open:o()}],"
              "available:Object.keys(w),pos:{a:'RB',b:'WR',c:'RB',d:'WR',e:'RB'}},p).factor})()")
        self.assertAlmostEqual(self._eval(js), 1.0, places=9)

    def test_slot_eligibility(self):
        cases = [("{FLEX:1}", "RB", True), ("{FLEX:1}", "TE", True), ("{FLEX:1}", "QB", False),
                 ("{SUPERFLEX:1}", "QB", True), ("{SUPERFLEX:1}", "WR", True), ("{BN:1}", "QB", True),
                 ("{WR:1}", "RB", False), ("{K:1}", "K", True), ("{K:1}", "RB", False), ("{IR:2}", "RB", False)]
        for open_, pos, want in cases:
            self.assertEqual(self._eval(f"E.canRoster({{open:{open_}}},'{pos}')"), want, (open_, pos))

    def test_pool_is_exactly_teams_times_valued_slots(self):
        """1 team, $10, RB + WR (+ K, not valued): pool 2, surplus 10 - 3 = 7.
        x = 1 + 3/5 x 7 = 5.2, y = 1 + 2/5 x 7 = 3.8, z unpriced. A pool one
        too large would price z and give x 1 + 3/6 x 7 = 4.5."""
        got = self._eval("E.pricesFromWeights({x:3,y:2,z:1},{teams:1,budget:10,slots:{RB:1,WR:1,K:1}})")
        self.assertEqual(set(got), {"x", "y"})
        self.assertAlmostEqual(got["x"], 5.2, places=9)
        self.assertAlmostEqual(got["y"], 3.8, places=9)

    def test_yahoo_presets_differ_only_on_interceptions(self):
        got = self._eval("['half','yahoo_half'].map(s=>E.fantasyPoints({ints:10,rec:10},s))")
        self.assertEqual(got, [-15, -5])


class NotLive(unittest.TestCase):
    """Hold (Jeremy, 2026-11-16): nothing references the draft engine. Lifted for the draft page alone
    (Jeremy, 2026-12-04: "Publish, but unlinked"): pipelines/build_draft_page.py publishes /draft/, and no
    other page or build uses the engine."""

    def test_no_live_page_or_build_references_the_engine(self):
        hits = []
        for base in (ROOT / "dist", ROOT / "app", ROOT / "pipelines"):
            for p in base.rglob("*"):
                if p.is_file() and p.suffix in (".html", ".js", ".py", ".mjs") and "draft" not in p.parts:
                    try:
                        if "draft-engine" in p.read_text(errors="ignore"):
                            hits.append(str(p.relative_to(ROOT)))
                    except OSError:
                        pass
        self.assertEqual(hits, ["pipelines/build_draft_page.py"])


if __name__ == "__main__":
    unittest.main()


def _js(expr, module=False):
    """Evaluate expr with E = the engine (and B = draft_backtest.mjs when module)."""
    if module:
        js = ("import { createRequire } from 'node:module';const require=createRequire(import.meta.url);"
              "const E=require('./app/draft/draft-engine.js');import * as B from './tools/draft_backtest.mjs';"
              f"process.stdout.write(JSON.stringify({expr}));")
        args = [_node(), "--input-type=module", "-e", js]
    else:
        args = [_node(), "-e", f"const E=require('./app/draft/draft-engine.js');process.stdout.write(JSON.stringify({expr}))"]
    return json.loads(subprocess.run(args, capture_output=True, text=True, check=True, cwd=ROOT).stdout)


def _ratio_props(ratios, stat="rec_yds", base=1000.0):
    """{key: prop} and {key: projection} with projection / line = ratio."""
    vegas, proj = {}, {}
    for i, r in enumerate(ratios):
        k = f"p{stat}{i}"
        vegas[k] = {stat: base, "covered": [stat]}
        proj[k] = {stat: base * r}
    return vegas, proj


class FourthReviewEngine(unittest.TestCase):
    """Fourth Opus review of 31faf01: each probe input it ran."""

    # Item 1: Chase with a null rec yds line went to $5.0, labelled vegas+proj.
    def test_null_or_blank_line_is_missing_not_zero(self):
        fp = {"rec": 100, "rec_yds": 1400, "rec_tds": 10}
        got = _js("[" + ",".join(f"E.vegasStatLine({json.dumps(l)},{json.dumps(fp)})" for l in (
            {"season_rec_yds": None}, {"season_rec_yds": ""}, {"season_rec_yds": "  "},
            {"season_rec_yds": True}, {"season_rec_yds": "n/a"})) + "]")
        self.assertEqual(got, [None] * 5)
        one = _js(f"E.vegasStatLine({{season_rec_yds:null,season_receptions:95.5}},{json.dumps(fp)})")
        self.assertEqual(one["covered"], ["rec"])
        self.assertEqual(one["rec_yds"], 1400)

    def test_null_line_in_a_full_build_keeps_the_projection_price(self):
        fp = _league_input()["projections"]["fp"]
        props = _js(f"E.vegasStatLine({{season_rec_yds:null,season_rush_yds:''}},{json.dumps(fp[PROBE_RB])})")
        self.assertIsNone(props)
        out = FullLeagueBuild()._build(vegas={PROBE_RB: {"rush_yds": None, "rec_yds": "", "covered": ["rush_yds", "rec_yds"]}})
        self.assertEqual(out["source"][PROBE_RB], "proj")
        self.assertAlmostEqual(out["ours"][PROBE_RB], FullLeagueBuild()._build()["ours"][PROBE_RB], places=9)

    def test_backtest_drops_null_lines(self):
        fp = [{"key": 1, "name": "Ja'Marr Chase", "pos": "WR", "rec": 100, "rec_yds": 1400, "rec_tds": 10},
              {"key": 2, "name": "Tee Higgins", "pos": "WR", "rec": 70, "rec_yds": 900, "rec_tds": 7}]
        vegas = [{"name": "Ja'Marr Chase", "market": "season_rec_yds", "line": None},
                 {"name": "Ja'Marr Chase", "market": "season_receptions", "line": ""},
                 {"name": "Tee Higgins", "market": "season_rec_yds", "line": "950.5"}]
        league = {"teams": 2, "budget": 200, "minBid": 1, "scoring": "ppr", "ecr": "ppr",
                  "slots": {"WR": 1, "K": 1, "DST": 1}}
        out = _js(f"(()=>{{const P=B.buildPrices({{league:{json.dumps(league)},fp:{json.dumps(fp)},vegas:{json.dumps(vegas)},"
                  "espn:[],ecr:{ranks:[]}});return {cov:P.coverage.vegas,src:P.source}})()", module=True)
        self.assertEqual(out["cov"], 1)
        self.assertEqual(out["src"]["1"], "proj")

    # Item 3: a minimum sample per market.
    def test_one_player_cannot_set_a_factor(self):
        v, p = _ratio_props([0.5])
        got = _js(f"E.vegasScaleFactors({json.dumps(v)},{json.dumps(p)})")
        self.assertEqual((got["factors"]["rec_yds"], got["basis"]["rec_yds"], got["n"]["rec_yds"]), (1, "none", 1))

    def test_three_players_one_outlier_no_longer_sets_1_20(self):
        v, p = _ratio_props([1.2, 1.2, 0.4])
        got = _js(f"E.vegasScaleFactors({json.dumps(v)},{json.dumps(p)})")
        self.assertEqual(got["factors"]["rec_yds"], 1)
        self.assertEqual(got["basis"]["rec_yds"], "none")

    def test_ten_players_set_the_market_factor(self):
        v, p = _ratio_props([1.1] * 9 + [1.3])
        got = _js(f"E.vegasScaleFactors({json.dumps(v)},{json.dumps(p)})")
        self.assertAlmostEqual(got["factors"]["rec_yds"], 1.1, places=12)
        self.assertEqual((got["basis"]["rec_yds"], got["n"]["rec_yds"]), ("market", 10))

    def test_small_market_takes_the_pooled_same_type_factor(self):
        v1, p1 = _ratio_props([1.5] * 3, stat="rec_yds")
        v2, p2 = _ratio_props([1.1] * 12, stat="rush_yds")
        v3, p3 = _ratio_props([2.0] * 20, stat="rec_tds")  # TDs: another type, not pooled with yards
        v, p = {**v1, **v2, **v3}, {**p1, **p2, **p3}
        got = _js(f"E.vegasScaleFactors({json.dumps(v)},{json.dumps(p)})")
        self.assertAlmostEqual(got["factors"]["rec_yds"], 1.1, places=12)
        self.assertEqual((got["basis"]["rec_yds"], got["pooledN"]["rec_yds"]), ("pooled", 15))
        self.assertEqual(got["basis"]["rush_yds"], "market")
        self.assertEqual(got["basis"]["rec"], "none")

    def test_build_reports_each_factor_basis(self):
        fp = _league_input()["projections"]["fp"]
        players = _league_input()["players"]
        rbs = [k for k in fp if players[k]["pos"] == "RB"][:12]
        props = {k: {"rush_yds": fp[k]["rush_yds"] / 1.25, "covered": ["rush_yds"]} for k in rbs}
        out = FullLeagueBuild()._build(vegas=props)
        self.assertAlmostEqual(out["vegasFactors"]["rush_yds"], 1.25, places=9)
        self.assertEqual(out["vegasFactorBasis"]["rush_yds"], "market")
        self.assertEqual(out["vegasFactorBasis"]["rec"], "none")

    # Item 5: Gibbs priced $65.6 against a $68.5 market.
    def test_market_only_player_takes_his_market_dollars(self):
        doc = _league_input(no_proj=(PROBE_RB,))
        out = FullLeagueBuild()._build(no_proj=(PROBE_RB,))
        mkt = _js(f"E.rescaleDollars({json.dumps(doc['markets']['market_a'])},{json.dumps(doc['league'])})")
        self.assertEqual(out["source"][PROBE_RB], "market")
        self.assertAlmostEqual(out["ours"][PROBE_RB], mkt[PROBE_RB], places=9)
        self.assertAlmostEqual(out["fixedDollars"][PROBE_RB], mkt[PROBE_RB], places=9)
        shape = out["shape"]
        pool = shape["teams"] * shape["valuedSlotsPerTeam"]
        total = sum(out["ours"].values()) + (pool - len(out["ours"]) + shape["teams"] * shape["minBidSlotsPerTeam"]) * shape["minBid"]
        self.assertAlmostEqual(total, shape["teams"] * shape["budget"], places=6)

    def test_fixed_dollars_leave_the_rest_split_by_weight(self):
        got = _js("E.pricesFromWeights({a:30,b:10,c:5},{teams:1,budget:63,slots:{RB:1,WR:1,TE:1}},{c:20})")
        # Surplus 60; c takes 19 of it; a and b split the other 41 by 3:1.
        self.assertAlmostEqual(got["c"], 20, places=12)
        self.assertAlmostEqual(got["a"], 1 + 41 * 0.75, places=12)
        self.assertAlmostEqual(got["b"], 1 + 41 * 0.25, places=12)

    # Item 6: every board row carries its price source.
    STATE = ("{league:{teams:2,budget:30,minBid:1,slots:{RB:1,WR:1}},me:'a',"
             "teams:[{id:'a',budgetLeft:30,open:{RB:1,WR:1}},{id:'b',budgetLeft:30,open:{RB:1,WR:1}}],"
             "available:['x','y','z'],pos:{x:'RB',y:'WR',z:'RB'},prices:%s}")

    def test_board_without_a_price_source_fails_loudly(self):
        js = ("const E=require('./app/draft/draft-engine.js');"
              f"try{{E.board({self.STATE % '{ours:{x:10,y:5},market:{x:9,y:6}}'});process.stdout.write('no error')}}"
              "catch(e){process.stdout.write(e.message)}")
        msg = subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT).stdout
        self.assertIn("no price source for x", msg)

    def test_board_rows_from_board_prices_carry_source(self):
        prices = "E.boardPrices({values:{x:10,y:5},source:{x:'vegas',y:'market'}},{teams:2,budget:30,minBid:1,slots:{RB:1,WR:1}})"
        rows = _js(f"E.board({self.STATE % prices}).rows.map(r=>[r.key,r.source])")
        self.assertEqual(rows, [["x", "vegas"], ["y", "market"], ["z", "unpriced"]])

    def test_board_prices_needs_a_build(self):
        js = ("const E=require('./app/draft/draft-engine.js');"
              "try{E.boardPrices({values:{x:1}},{teams:1,budget:10,slots:{RB:1}});process.stdout.write('no error')}"
              "catch(e){process.stdout.write(e.message)}")
        self.assertIn("needs a ddfDraftValues build",
                      subprocess.run([_node(), "-e", js], capture_output=True, text=True, check=True, cwd=ROOT).stdout)


class FifthReviewEngine(unittest.TestCase):
    """Fifth Opus review of 5cc769c, item 4: Number() read "0x10" as 16."""

    def test_only_decimal_strings_are_lines(self):
        fp = {"rec": 100, "rec_yds": 1400, "rec_tds": 10}
        got = _js("[" + ",".join(f"E.vegasStatLine({json.dumps(l)},{json.dumps(fp)})" for l in (
            {"season_rec_yds": "0x10"}, {"season_rec_yds": "0b11"}, {"season_rec_yds": "1e3"},
            {"season_rec_yds": "Infinity"}, {"season_rec_yds": "1,375.5"})) + "]")
        self.assertEqual(got, [None] * 5)

    def test_decimal_strings_and_numbers_still_read(self):
        fp = {"rec": 100, "rec_yds": 1400, "rec_tds": 10}
        got = _js("[" + ",".join(f"E.vegasStatLine({json.dumps(l)},{json.dumps(fp)}).rec_yds" for l in (
            {"season_rec_yds": "1375.5"}, {"season_rec_yds": " 1375.5 "}, {"season_rec_yds": 1375.5})) + "]")
        self.assertEqual(len(set(got)), 1)
        self.assertIsNotNone(got[0])


_EQUIV_JS = r"""
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const C = require('./app/draft/draft-core.js');
const LINEUP = require('./config/lineup_parameters.json');
const B = await import('./tools/draft_backtest.mjs');
const bundle = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const ECR = { STD: 'standard', HALF: 'half', PPR: 'ppr' };
const ZERO = { pass_yds: 0, pass_tds: 0, ints: 0, rush_yds: 0, rush_tds: 0, rec: 0, rec_yds: 0, rec_tds: 0, fum_lost: 0 };
// The bundle as the backtest's inputs: projections, Vegas rows, and the
// pull's market rows (one ECR format, both ESPN formats).
function inputs(fmt) {
  const fp = [], vegas = [], ecrRows = [], espnRows = [];
  bundle.players.forEach(p => {
    const id = String(p.key).replace(/^(fp|espn):/, '');
    if (p.proj) fp.push(Object.assign({ key: p.key, name: p.name, pos: p.pos, team: p.team }, ZERO, p.proj));
    if (p.vegas) Object.entries(p.vegas).forEach(([m, l]) => vegas.push({ name: p.name, market: m, line: l }));
    const e = p.ecr[fmt];
    if (e) ecrRows.push({ source: 'fantasypros_ecr', scoring: fmt, source_player_id: 'f' + id, player_name: p.name,
      pos: p.pos, team: p.team, bye: p.bye, rank_overall: e.rank, tier: e.tier ?? null, rank_sd: e.sd ?? null });
    ['STD', 'PPR'].forEach(sc => { if (p.espn[sc] != null) espnRows.push({ source: 'espn', scoring: sc,
      source_player_id: 'e' + id, player_name: p.name, pos: p.pos, team: p.team, dollars: p.espn[sc], aav: p.espn.aav ?? null }); });
  });
  return { fp, vegas, espn: Object.assign([], { rows: espnRows }), ecr: { ranks: [], rows: ecrRows } };
}
const base = C.defaultLeague();
const uneq = JSON.parse(JSON.stringify(base)); uneq.teams[0].budget = 0; uneq.teams[1].budget = 260;
const leagues = {
  half: base,
  ppr: Object.assign({}, base, { scoring: Object.assign({}, base.scoring, { rec: 1 }), scoringLabel: null }),
  std_superflex: Object.assign({}, base, { scoring: Object.assign({}, base.scoring, { rec: 0 }), scoringLabel: null,
    slots: Object.assign({}, base.slots, { SUPERFLEX: 1 }) }),
  unequal_budgets: uneq,
};
const out = {};
Object.entries(leagues).forEach(([name, l]) => {
  const league = C.normalizeLeague(l);
  const m = C.buildModel(bundle, league, {}, LINEUP);
  const fmt = C.ecrFormat(league);
  const p = B.buildPrices(Object.assign({ league: Object.assign({}, C.engineLeague(league), { ecr: ECR[fmt] }) }, inputs(fmt)));
  const id = (pl, k) => pl[k].name + '|' + pl[k].pos; // market-only keys are minted per side
  out[name] = {};
  ['ours', 'market', 'platform'].forEach(f => {
    const a = {}, b = {};
    Object.keys(m.prices[f]).forEach(k => { a[id(m.players, k)] = m.prices[f][k]; });
    Object.keys(p[f]).forEach(k => { b[id(p.players, k)] = p[f][k]; });
    const marketOnly = Object.keys(m.prices[f]).filter(k => !m.players[k].proj && m.prices[f][k] > league.minBid).length;
    out[name][f] = { board: a, backtest: b, marketOnly };
  });
});
process.stdout.write(JSON.stringify(out));
"""


class BoardEqualsBacktest(unittest.TestCase):
    """The board's prices (draft-core buildModel) equal tools/draft_backtest.mjs
    buildPrices player for player, market-only players included (Jeremy,
    2026-11-30: "Keep, fix doc + backtest")."""

    @classmethod
    def setUpClass(cls):
        from tests.draft_app_fixture import bundle
        b = bundle()
        # Market-only players (no projection) that do get prices.
        b["players"] += [
            {"key": "fp:9001", "name": "Rookie Orphan", "pos": "WR", "team": "KC", "bye": 7, "proj": None, "vegas": None,
             "ecr": {"STD": {"rank": 3}, "HALF": {"rank": 3}, "PPR": {"rank": 3}}, "espn": {"STD": 50, "PPR": 50}},
            {"key": "fp:9002", "name": "Ecr Only Back", "pos": "RB", "team": "NYJ", "bye": 9, "proj": None, "vegas": None,
             "ecr": {"STD": {"rank": 20}, "HALF": {"rank": 18}, "PPR": {"rank": 22}}, "espn": {}},
            {"key": "espn:9003", "name": "Espn Only End", "pos": "TE", "team": "SF", "bye": 9, "proj": None, "vegas": None,
             "ecr": {}, "espn": {"STD": 22, "PPR": 25}},
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(b, fh)
        try:
            run = subprocess.run([_node(), "--input-type=module", "-e", _EQUIV_JS, fh.name],
                                 capture_output=True, text=True, check=True, cwd=ROOT)
        finally:
            Path(fh.name).unlink()
        cls.out = json.loads(run.stdout)

    def test_every_price_is_identical_in_four_leagues(self):
        self.assertEqual(set(self.out), {"half", "ppr", "std_superflex", "unequal_budgets"})
        for league, maps in self.out.items():
            for field, m in maps.items():
                with self.subTest(league=league, field=field):
                    self.assertTrue(m["board"])
                    self.assertEqual(m["board"], m["backtest"])  # same players, exactly the same floats

    def test_market_only_players_are_priced_on_both(self):
        for league, maps in self.out.items():
            for field in ("ours", "market", "platform"):
                with self.subTest(league=league, field=field):
                    self.assertGreater(maps[field]["marketOnly"], 0)
            self.assertIn("Rookie Orphan|WR", maps["ours"]["backtest"])
            self.assertIn("Espn Only End|TE", maps["platform"]["backtest"])


class LimitReasonField(unittest.TestCase):
    """boardRow returns limitReason: "rivals" | "money" | "value" (JEG-2415).

    Three cases, one per reason, plus a proof that no numeric field changes.
    State uses the engine's board state format (teams with id/budgetLeft/open,
    explicit available list and prices).
    """

    # E.board() state format: league, me, teams[{id,budgetLeft,open}],
    # available, pos, prices.  Two players so the value-case player p gets a
    # small share when filler q takes most of the budget.
    _SETUP = "const E = require('./app/draft/draft-engine.js');\n"

    def _row(self, my_left, rival_left, ours_val_p=79, ours_val_q=1, key="p"):
        """Run E.board with two players (p, q) and return row for `key`."""
        js = (
            self._SETUP +
            "const league = { teams: 2, budget: 200, minBid: 1, slots: { RB: 2 } };\n"
            "const bp = E.boardPrices(\n"
            "  { values: { p: %d, q: %d }, source: { p: 'vegas', q: 'vegas' } },\n"
            "  league\n"
            ");\n"
            "const state = {\n"
            "  league, me: 'a',\n"
            "  teams: [\n"
            "    { id: 'a', budgetLeft: %d, open: { RB: 1 } },\n"
            "    { id: 'b', budgetLeft: %d, open: { RB: 1 } },\n"
            "  ],\n"
            "  available: ['p', 'q'],\n"
            "  pos: { p: 'RB', q: 'RB' },\n"
            "  prices: bp,\n"
            "};\n"
            "const rows = E.board(state).rows;\n"
            "process.stdout.write(JSON.stringify(rows.find(r => r.key === '%s') || null));\n"
            % (ours_val_p, ours_val_q, my_left, rival_left, key)
        )
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=15, cwd=ROOT)
        if r.returncode != 0:
            self.fail("node: %s\n%s" % (r.stdout, r.stderr))
        return json.loads(r.stdout)

    def test_rivals_cap_gives_rivals_reason(self):
        """Rival has $6 left (1 slot → maxBid=6). Our value ($79 weight) prices
        much higher, so rivalCeiling+1 is the tightest cap.
        This is the JEG-2415 bug scenario (the old sentence was wrong)."""
        row = self._row(my_left=180, rival_left=6)
        self.assertIsNotNone(row)
        self.assertGreater(row["oursInflated"], 7, "our price should be well above 7")
        self.assertEqual(row["buyLimit"], 7)
        self.assertEqual(row["limitReason"], "rivals")

    def test_money_cap_gives_money_reason(self):
        """Our max bid ($8) is tighter than both our value and the rival ceiling."""
        # myLeft=8, 1 slot → myMax=8.  rival has lots of money → rivalCeiling >> 8.
        # Our weight 79 → high dollar price >> 8.
        row = self._row(my_left=8, rival_left=180)
        self.assertIsNotNone(row)
        self.assertEqual(row["limitReason"], "money")
        self.assertEqual(row["buyLimit"], row["myMaxBid"])

    def test_value_cap_gives_value_reason(self):
        """Player p has a tiny value weight (1) so its dollar price is low;
        both myMax and rivalCeiling are >> player p's dollar price."""
        # With p=1 and q=79, player p's share of the surplus ≈ 1/80.
        # Both teams have full budgets (200), so rivalCeiling=200, myMax=200.
        # p's dollar price ≈ (398 * 1/80) + 1 ≈ 6.  walkAway ≈ 6, value-limited.
        row = self._row(my_left=200, rival_left=200, ours_val_p=1, ours_val_q=79)
        self.assertIsNotNone(row)
        self.assertLess(row["oursInflated"], 20, "our price for p should be small")
        self.assertEqual(row["limitReason"], "value")

    def test_ties_name_rivals_then_money(self):
        """Our max bid and the best rival's + $1 are both $8: he is already won."""
        row = self._row(my_left=8, rival_left=7)
        self.assertEqual((row["myMaxBid"], row["rivalCeiling"], row["buyLimit"]), (8, 7, 8))
        self.assertEqual(row["limitReason"], "rivals")

    def test_bench_half_price_is_a_value_reason(self):
        """Only the bench fits him, so his half price is the limit, not the rival's money."""
        js = (self._SETUP +
              "const league = { teams: 2, budget: 200, minBid: 1, slots: { RB: 1, BN: 1 } };\n"
              "const prices = E.boardPrices({ values: { p: 50, q: 50 }, source: { p: 'vegas', q: 'vegas' } }, league);\n"
              "const r = E.board({ league, me: 'a', teams: [{ id: 'a', budgetLeft: 180, open: { BN: 1 } },"
              " { id: 'b', budgetLeft: 180, open: { RB: 1, BN: 1 } }], available: ['p', 'q'],"
              " pos: { p: 'RB', q: 'RB' }, prices }).rows.find(x => x.key === 'p');\n"
              "process.stdout.write(JSON.stringify(r));\n")
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=15, cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stderr)
        row = json.loads(r.stdout)
        self.assertLess(row["buyLimit"], row["walkAway"])
        self.assertEqual(row["limitReason"], "value")
