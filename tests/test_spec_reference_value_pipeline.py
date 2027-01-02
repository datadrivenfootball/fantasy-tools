"""Clean-room source-neutral value pipeline (pipelines/spec_reference, JEG-508).

VP-12: every implementation must reproduce
tests/fixtures/value_pipeline_worked_example.json (schema /2) to 1e-6, every
intermediate and expected value, including variant_bench_share_0_10. The
negative tests prove the leaf walk catches a perturbed expected value and a
simulated broken pipeline (median read as mean, uncapped estimates, bench
share 35%, flex by a chart's own values), so a green run means agreement,
not a comparator that checks nothing.
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "pipelines"))

from spec_reference import value_pipeline as vp  # noqa: E402
from spec_reference import worked_example as we  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "value_pipeline_worked_example.json"


def _fx():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class WorkedExample(unittest.TestCase):
    def test_fixture_schema_is_v2(self):
        self.assertEqual(_fx()["schema"], "value-pipeline-worked-example/2")

    def test_reproduces_every_pinned_value(self):
        res = we.compare_fixture(_fx())
        self.assertGreater(res["compared"], 4000)
        self.assertEqual(res["mismatches"], [], res["mismatches"][:10])

    def test_variant_bench_share_is_walked(self):
        fx = _fx()
        res = we.compare_fixture(fx)
        n_var = sum(len(v) if isinstance(v, dict) else 1
                    for k, v in fx["variant_bench_share_0_10"].items() if k != "rows_ddf_blended")
        self.assertGreater(n_var, 0)
        var = fx["variant_bench_share_0_10"]
        self.assertAlmostEqual(sum(v for k, v in var["ddf_weights"].items() if k.endswith("|bench")), 0.10, 5)
        self.assertEqual(res["mismatches"], [])

    def test_hand_check_rb_delta(self):
        out = we.run_fixture(_fx())
        # JEG-1121 stable: new VORP bench method (WR 1, TE 1 instead of WR 2, TE 0).
        # JEG-1047 (rule changed by Jeremy): projection waiver line is the 7-player band.
        # JEG-1569 flip: the projections are priced on their own split (was 51.498107 on the all-source split).
        self.assertAlmostEqual(out["sources"]["p1"]["players"][201]["adjusted"], 42.874996, 6)
        # JEG-1073: blended DDF = charts average; JEG-1121: updated for new bench allocation.
        # JEG-1569 flip: the charts-only split (was 52.165616 on the all-source split).
        self.assertAlmostEqual(out["rows"][201]["ddf_blended"]["value"], 56.584455, 6)
        self.assertEqual(out["pie"], 280.0)


class WalkCatchesBreakage(unittest.TestCase):
    """Each guard is run against a simulated broken state and must go red."""

    def _mismatches(self, fx=None):
        return we.compare_fixture(fx or _fx())["mismatches"]

    def test_perturbed_expected_value_is_caught(self):
        fx = _fx()
        fx["expected"]["rows"]["201"]["ddf_blended"]["value"] += 2e-6
        bad = self._mismatches(fx)
        self.assertEqual([m["path"] for m in bad], ["expected.rows.201.ddf_blended.value"])

    def test_perturbed_variant_value_is_caught(self):
        fx = _fx()
        fx["variant_bench_share_0_10"]["ddf_weights"]["RB|bench"] += 1e-5
        self.assertEqual(len(self._mismatches(fx)), 1)

    def test_missing_key_is_caught(self):
        fx = _fx()
        fx["expected"]["sources"]["c4"]["not_a_field"] = 1.0
        self.assertEqual(len(self._mismatches(fx)), 1)

    def test_median_read_as_mean_is_caught(self):
        with mock.patch.object(vp, "median", lambda v: sum(v) / len(v)):
            self.assertTrue(self._mismatches())

    def test_uncapped_estimate_is_caught(self):
        real = vp.estimate_player

        def uncapped(*a, **k):
            rec = real(*a, **k)
            rec["value"] = max(rec["raw"], 0.0)
            return rec

        with mock.patch.object(vp, "estimate_player", uncapped):
            self.assertTrue(self._mismatches())

    def test_bench_share_35_is_caught(self):
        fx = _fx()
        broken = copy.deepcopy(fx)
        broken["setting"]["bench_share"] = 0.35
        out = we.run_fixture(broken)
        res = {"compared": 0, "mismatches": []}
        we.walk(fx["expected"]["ddf_weights"], out["ddf_weights"], "w", res)
        self.assertTrue(res["mismatches"])

    def test_flex_by_own_values_is_caught(self):
        # The superseded OC-4 rule: allocate on c1's own natives, not on m.
        fx = _fx()
        c1 = {int(k): float(v) for k, v in fx["inputs"]["c1"]["values"].items()}
        real = vp.allocate

        def own_values(setting, order, scores, **kwargs):
            pos_of = {int(k): v["pos"] for k, v in fx["players"].items()}
            if scores is not c1:
                return real(setting, vp.score_order(c1, pos_of), c1, **kwargs)
            return real(setting, order, scores, **kwargs)

        with mock.patch.object(vp, "allocate", own_values):
            self.assertTrue(self._mismatches())


class Invariants(unittest.TestCase):
    def test_every_included_source_totals_the_pie(self):
        out = we.run_fixture(_fx())
        for s in out["included"]:
            tot = sum(p["adjusted"] for p in out["sources"][s]["players"].values())
            self.assertAlmostEqual(tot, out["pie"], 9, s)
            vtot = sum(p["vorp_display"] for p in out["sources"][s]["players"].values())
            self.assertAlmostEqual(vtot, out["pie"], 9, s)

    def test_scaling_a_chart_changes_nothing(self):
        fx = _fx()
        base = we.run_fixture(fx)
        scaled = copy.deepcopy(fx)
        scaled["inputs"]["c5"]["values"] = {k: v * 7.0 for k, v in fx["inputs"]["c5"]["values"].items()}
        out = we.run_fixture(scaled)
        for k, row in base["rows"].items():
            self.assertAlmostEqual(row["adjusted"]["c5"] or 0.0, out["rows"][k]["adjusted"]["c5"] or 0.0, 9)


class NoChartFallback(unittest.TestCase):
    """JEG-1073 (Jeremy, 2026-10-25): DDF Value is the Adjusted trade charts,
    with no fallback to projections (the mirror of JEG-863's option B).
    JEG-2063 (Jeremy, 2026-12-22, "Under 2 charts") narrows that to weeks with
    MIN_CURRENT_CHARTS current charts: with no chart in I (and projections
    current) DDF blended is the projections version for every player, and
    ddf_basis says "projections". With the charts in I it is the charts."""

    def _run_projections_only(self):
        fx = _fx()
        # Remove all chart sources, keep only projections.
        fx["inputs"] = {k: v for k, v in fx["inputs"].items() if v["family"] == "projection"}
        inp = we.fixture_inputs(fx)
        s = copy.deepcopy(fx["setting"])
        setting = vp.Setting.from_fixture(s)
        return vp.run_week(setting, inp["pos_of"], inp["sources"], inp["included"], names=inp["names"])

    def test_projections_only_gives_the_projections_version(self):
        out = self._run_projections_only()
        self.assertEqual(out["ddf_basis"], "projections")
        for k, row in out["rows"].items():
            self.assertEqual(row["ddf_blended"]["value"], row["ddf_projections"]["value"],
                             f"DDF blended must be the projections version with no charts (player {k})")
        proj_ok = any(row["ddf_projections"]["value"] is not None for row in out["rows"].values())
        self.assertTrue(proj_ok, "projections version should be populated even with no charts")

    def test_charts_are_the_blend(self):
        """DDF blended equals the charts version and differs from the projections version."""
        out = we.run_fixture(_fx())
        self.assertEqual(out["ddf_basis"], "charts")
        rows = out["rows"].values()
        self.assertTrue(all(r["ddf_blended"]["value"] == r["ddf_charts"]["value"] for r in rows))
        self.assertTrue(any(r["ddf_blended"]["value"] != r["ddf_projections"]["value"] for r in rows))

    def test_guard_catches_the_old_null_rule(self):
        """If the JEG-1073 null rule came back (blended null with no chart), the check above would see it."""
        out = self._run_projections_only()
        self.assertTrue(any(row["ddf_blended"]["value"] is not None for row in out["rows"].values()))
        broken = copy.deepcopy(out)
        for row in broken["rows"].values():
            row["ddf_blended"]["value"] = None
        caught = any(row["ddf_blended"]["value"] != row["ddf_projections"]["value"] for row in broken["rows"].values())
        self.assertTrue(caught, "the old null rule must differ from the projections version")


class Rulings(unittest.TestCase):
    """Lead's spec rulings 2026-10-09 (methodology.md "Spec rulings")."""

    def test_null_indexed_factor_nulls_whole_chart(self):
        # A held chart whose only listed player has native 0 has a native sum
        # of 0 (VP-6.4 null case): every value on it is null, below-depth too.
        fx = _fx()
        fx["players"]["299"] = {"name": "RB Nobody", "pos": "RB"}
        fx["inputs"]["c6"] = {"family": "chart", "status": "held", "values": {"299": 0.0}}
        out = we.run_fixture(fx)
        self.assertIsNone(out["indexed"]["c6"]["factor"])
        self.assertTrue(all(v is None for v in out["indexed"]["c6"]["values"].values()))
        # 201 is an RB c6 neither lists nor estimates (old reading gave 0).
        self.assertIsNone(out["rows"][201]["indexed"]["c6"])
        self.assertEqual(out["rows"][201]["adjusted"]["c6"], 0.0)

    def test_live_projection_natives_and_overlay(self):
        from spec_reference import pipeline_live as pl
        data = pl.load(pl.default_paths())
        espn = pl.current_natives(data, "espn", "ppr", 12, 0, {})
        players = {int(p["player_key"]): p for p in data["players"]}
        ineligible = [k for k, p in players.items()
                      if p.get("espn_status") == "ineligible" and not p.get("espn_ppg") and k in data["pos_of"]]
        self.assertTrue(ineligible)
        self.assertTrue(all(espn.get(k) == 0.0 for k in ineligible))
        full = [k for k, p in players.items() if (p.get("espn_ppg") or {}).get("ppr") is not None]
        self.assertTrue(all(espn[k] == float(players[k]["espn_ppg"]["ppr"]) for k in full))
        # CBS's superflex list adds QBs its 1-QB list lacks.
        one_qb = pl.current_natives(data, "cbs", "ppr", 12, 0, {})
        sf = pl.current_natives(data, "cbs", "ppr", 12, 1, {})
        self.assertTrue(set(sf) - set(one_qb))


class LiveDump(unittest.TestCase):
    """The live entry point runs on the committed snapshot and keeps VP-5's
    invariant: every included source's Adjusted values total the pie."""

    def test_ppr12_and_superflex(self):
        from spec_reference import pipeline_live as pl
        self._check_live(pl.build(only=["ppr/12/sf0", "ppr/12/sf1"]))

    def test_ppr12_and_superflex_per_team_basis(self):
        # JEG-1745 (Jeremy, 2026-12-09, the default): pie = 200 x 12 = 2400 on
        # both the 7-slot and the 8-slot (superflex) roster, every included
        # source's Adjusted values total it, and each value is the per_slot_28
        # option's times one factor (2400/2352 and 2400/2688).
        from spec_reference import pipeline_live as pl
        only = ["ppr/12/sf0", "ppr/12/sf1"]
        base = pl.build(only=only, setting_extra={"pie_basis": "per_slot_28"})
        on = pl.build(only=only)
        for sid, default_pie in (("ppr/12/sf0", 2352.0), ("ppr/12/sf1", 2688.0)):
            s, b = on["settings"][sid], base["settings"][sid]
            self.assertEqual(b["pie"], default_pie)
            self.assertEqual(s["pie"], 2400.0)
            self.assertEqual(s["included"], b["included"])
            self.assertEqual(s["ddf_weights"], b["ddf_weights"])
            ratio = 2400.0 / default_pie
            for src in s["included"]:
                tot = sum(v for v in s["values"]["adjusted"][src].values() if v)
                self.assertAlmostEqual(tot, 2400.0, 6, f"{sid} {src}")
                for k, v in s["values"]["adjusted"][src].items():
                    bv = b["values"]["adjusted"][src][k]
                    self.assertEqual(v is None, bv is None)
                    if v is not None:
                        self.assertAlmostEqual(v, bv * ratio, 9, f"{sid} {src} {k}")
            # On the projections basis (JEG-2063) a projection held for a player is skipped, not counted 0
            # (JEG-2081); putting it back as 0 gives the pie exactly. Every DDF Value scales by the factor.
            used = {k: r["ddf"]["blended"] for k, r in s["rows"].items() if r["ddf"]["blended"]["value"] is not None}
            projections = any(set(d["sources"]) & set(pl.PROJECTIONS) for d in used.values())
            full = max(d["count"] for d in used.values())
            ddf = sum(d["value"] * (d["count"] / full if projections else 1.0) for d in used.values())
            self.assertAlmostEqual(ddf, 2400.0, 6, sid)
            for k, d in used.items():
                self.assertAlmostEqual(d["value"], b["rows"][k]["ddf"]["blended"]["value"] * ratio, 9, f"{sid} {k}")

    def test_every_projection_held_is_a_degenerate_week(self):
        # Chain run 573 (2026-10-17, JEG-chain573): the fidelity pulse held
        # espn, cbsros and razzball, so no projection was in I. VP-2.2 f (no
        # projection in I) has no projected-points order, so no bench tier
        # and no ES-14 readout (bench_share_readout is None, the same rule as
        # pipelines/value_reference.py). The live dump must still keep VP-5's
        # pie invariant on that data instead of crashing on the readout.
        #
        # Seeded: builds its own all-held fixture so the guard is
        # data-independent.  JEG-787: red holds no longer exclude -- the
        # sources are eligible but hidden. All sources in `included` but all
        # hidden from the DDF blend, so every DDF value is null.
        import fidelity_hold as fh
        from spec_reference import pipeline_live as pl
        paths = pl.default_paths()
        fixture = json.loads(Path(paths["fixture"]).read_text(encoding="utf-8"))
        all_roots = {root: {"stage": "stored_vs_chart",
                            "reason": "fidelity: stored_vs_chart"}
                     for root in pl.SOURCE_ORDER}
        held, _ = fh.apply_fidelity_holds(fixture, all_roots, 6)
        with tempfile.TemporaryDirectory() as tmp:
            fx_path = Path(tmp) / "comparison-sources-data.json"
            fx_path.write_text(json.dumps(held), encoding="utf-8")
            # JEG-787: pin the history index's content_week to the fixture's
            # served week so the pipeline never sees a newer week than the data
            # (the real index may have advanced past the fixture when Supabase
            # imports are blocked). Copy the history dir with a patched index.
            hist_dir = Path(tmp) / "history"
            hist_dir.mkdir()
            real_hist = Path(paths["history"])
            index = json.loads((real_hist / "index.json").read_text(encoding="utf-8"))
            served_weeks = [s["week"] for s in index.get("served", {}).values()
                            if isinstance(s.get("week"), int)]
            if served_weeks:
                index["content_week"] = max(served_weeks)
            (hist_dir / "index.json").write_text(json.dumps(index), encoding="utf-8")
            for p in real_hist.glob("week-*.json"):
                (hist_dir / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            rep = pl.build({"fixture": fx_path, "history": hist_dir,
                            "out": Path(tmp) / "out.json"},
                           only=["ppr/12/sf0", "ppr/12/sf1"])
        for sid in ("ppr/12/sf0", "ppr/12/sf1"):
            s = rep["settings"][sid]
            excluded = {e["key"]: e["reason"] for e in s["excluded"]}
            # JEG-787: red-held sources are NOT excluded; they are eligible
            # but hidden.  No source should be excluded for "held".
            for root in pl.SOURCE_ORDER:
                self.assertNotEqual(excluded.get(root), "held",
                                    f"{root} should not be excluded for 'held' ({sid})")
            # All DDF blended values must be null (all sources hidden).
            for k, row in s["rows"].items():
                self.assertIsNone(row["ddf"]["blended"]["value"],
                                  f"DDF blended should be null when all hidden ({sid})")

    def test_amber_hold_stays_eligible_and_visible(self):
        """amber-hold-001 / JEG-726: amber holds are eligible and NOT hidden."""
        import fidelity_hold as fh
        from spec_reference import pipeline_live as pl
        paths = pl.default_paths()
        fixture = json.loads(Path(paths["fixture"]).read_text(encoding="utf-8"))
        # Amber-hold all projections: they should remain eligible and visible.
        amber_holds = {root: {"stage": "stored_vs_chart",
                              "reason": "fidelity: stored_vs_chart",
                              "hold_level": "amber"}
                       for root in pl.PROJECTIONS}
        for root in pl.PROJECTIONS:  # a red chain hold in this week's data would stay red (JEG-2182)
            fixture["sources"][root].pop("validationHold", None)
        held, _ = fh.apply_fidelity_holds(fixture, amber_holds, 6)
        with tempfile.TemporaryDirectory() as tmp:
            fx_path = Path(tmp) / "comparison-sources-data.json"
            fx_path.write_text(json.dumps(held), encoding="utf-8")
            rep = pl.build({"fixture": fx_path, "out": Path(tmp) / "out.json"},
                           only=["ppr/12/sf0"])
        s = rep["settings"]["ppr/12/sf0"]
        # Amber-held projections must not be excluded for "held".
        for root in pl.PROJECTIONS:
            held_exclusions = [e for e in s["excluded"] if e["key"] == root and e["reason"] == "held"]
            self.assertEqual(held_exclusions, [],
                             f"amber-held {root} should not be excluded for 'held'")
        # Any amber-held projection that made it into included must NOT be
        # hidden from the DDF projections version (the alternate since
        # JEG-1073; DDF Value itself is the charts): it must appear in at
        # least one row's sources -- players that source prices.
        for root in pl.PROJECTIONS:
            if root not in s["included"]:
                continue  # excluded for another reason (e.g. no prior week)
            found = any(root in row["ddf"]["projections"]["sources"]
                        for row in s["rows"].values())
            self.assertTrue(
                found,
                f"amber-held {root} in included but never appears in DDF projections sources")

    def test_red_hold_eligible_but_hidden(self):
        """JEG-569 / JEG-787: red holds are eligible (in pipeline for weights
        and pie) but hidden from the DDF Value blend and Indexed basis."""
        import fidelity_hold as fh
        from spec_reference import pipeline_live as pl
        paths = pl.default_paths()
        fixture = json.loads(Path(paths["fixture"]).read_text(encoding="utf-8"))
        red_holds = {root: {"stage": "stored_vs_chart",
                            "reason": "fidelity: stored_vs_chart",
                            "hold_level": "red"}
                     for root in pl.PROJECTIONS}
        held_r, _ = fh.apply_fidelity_holds(fixture, red_holds, 6)
        with tempfile.TemporaryDirectory() as tmp:
            fx_path = Path(tmp) / "comparison-sources-data.json"
            fx_path.write_text(json.dumps(held_r), encoding="utf-8")
            rep_r = pl.build({"fixture": fx_path, "out": Path(tmp) / "out.json"},
                             only=["ppr/12/sf0"])
        sr = rep_r["settings"]["ppr/12/sf0"]
        excluded_keys = {e["key"] for e in sr["excluded"]}
        # Red-held projections must NOT be excluded (they are eligible).
        for root in pl.PROJECTIONS:
            self.assertNotIn(root, excluded_keys,
                             f"red-held {root} should be eligible, not excluded")
        # Red-held projections must be in included (for weights/pie).
        for root in pl.PROJECTIONS:
            self.assertIn(root, sr["included"],
                          f"red-held {root} should be in the included set")
        # Red-held projections must be hidden from DDF blend.
        for root in pl.PROJECTIONS:
            for k, row in sr["rows"].items():
                ddf = row["ddf"]["blended"]
                if ddf["count"] > 0:
                    self.assertNotIn(
                        root, ddf["sources"],
                        f"red-held {root} should be hidden from DDF blend")
                    break

    def _check_live(self, rep):
        # JEG-1745 (Jeremy, 2026-12-09): pie = 200 x 12 teams = 2400 on either
        # roster (was 28 x 12 x starting slots: 2352 on 7 slots, 2688 on 8).
        from spec_reference import pipeline_live as pl
        self.assertEqual(rep["schema"], "spec-reference-pipeline/1")
        for sid, pie in (("ppr/12/sf0", 2400.0), ("ppr/12/sf1", 2400.0)):
            s = rep["settings"][sid]
            self.assertEqual(s["pie"], pie)
            self.assertTrue(s["included"])
            # es-value-001 (Jeremy, 2026-10-09; JEG-536): the bench share is an
            # output of the league settings, no longer fixed at 15%.
            bench = sum(v for k, v in s["ddf_weights"].items() if k.endswith("|bench"))
            self.assertAlmostEqual(bench, s["bench_share_applied"], 12)
            projections_in = [src for src in s["included"] if src in pl.PROJECTIONS]
            if projections_in:
                self.assertAlmostEqual(bench, s["bench_share_readout"]["fill_in_share"], 12)
                self.assertFalse(s["bench_share_readout"]["override"])
            else:
                # VP-2.2 f: a degenerate week has no ES-14 readout.
                self.assertIsNone(s["bench_share_readout"], sid)
            # Live inputs vary with the eligible charts and lineup window.
            # The computed share must be a finite fraction, not a fixed band.
            self.assertTrue(0 <= bench <= 1, (sid, bench))
            for src in s["included"]:
                tot = sum(v for v in s["values"]["adjusted"][src].values() if v)
                self.assertAlmostEqual(tot, pie, 6, f"{sid} {src}")
            n_rows = len(s["rows"])
            for view in s["values"].values():
                for series in view.values():
                    self.assertEqual(len(series), n_rows)



class ExpectedStartsVariant(unittest.TestCase):
    """JEG-536 (ES-11): the clean-room reference reproduces the worked
    example's expected-starts variants to 1e-6."""

    def run_variant(self, name: str, fx=None):
        sys.path.insert(0, str(REPO))
        from tests import _es_worked_example as esx
        fx = fx or _fx()
        var = fx[name]
        inp = we.fixture_inputs(fx)
        s = copy.deepcopy(fx["setting"])
        s.update(var["setting_change"])
        res = vp.run_week(vp.Setting.from_fixture(s), inp["pos_of"], inp["sources"], inp["included"],
                          names=inp["names"], lineup=var["lineup"])
        return esx.variant_problems(fx, name, res)

    def test_variants_reproduced(self):
        for name in ("variant_expected_starts", "variant_expected_starts_override"):
            self.assertEqual(self.run_variant(name), [])

    def test_calibrated_bench_share_and_partial_rollover(self):
        fx = _fx()
        v = fx["variant_expected_starts"]
        inp = we.fixture_inputs(fx)
        setting = vp.Setting.from_fixture({**fx["setting"], **v["setting_change"]})

        def price(included, lineup):
            return vp.run_week(setting, inp["pos_of"], inp["sources"], included,
                               names=inp["names"], lineup=lineup)

        calibration = price(inp["included"], v["lineup"])
        bench = sum(w for k, w in calibration["ddf_weights"].items() if k.endswith("|bench"))
        self.assertTrue(0.02 < bench < 0.15, bench)
        self.assertAlmostEqual(bench, calibration["bench_share_applied"], places=12)
        self.assertAlmostEqual(bench, calibration["bench_share_readout"]["fill_in_share"], places=12)
        self.assertFalse(calibration["bench_share_readout"]["override"])

        # A short remaining window and one available chart can yield a
        # genuine share below the example's calibration range.
        short_window = copy.deepcopy(v["lineup"])
        short_window["bye"] /= 4
        for params in short_window["positions"].values():
            params["m"] /= 4
        available = ["p1", "p2", "c2"]
        rollover = price(available, short_window)
        share = sum(w for k, w in rollover["ddf_weights"].items() if k.endswith("|bench"))
        self.assertEqual(rollover["included"], available)
        self.assertAlmostEqual(share, 0.019514273079271914, places=12)
        self.assertAlmostEqual(share, rollover["bench_share_applied"], places=12)
        self.assertAlmostEqual(share, rollover["bench_share_readout"]["fill_in_share"], places=12)
        self.assertFalse(rollover["bench_share_readout"]["override"])
        self.assertEqual(rollover["pie"], calibration["pie"])

    def test_perturbed_variant_is_caught(self):
        fx = _fx()
        fx["variant_expected_starts"]["expected"]["rows"]["201"]["lineup_share"] += 2e-6
        self.assertEqual(len(self.run_variant("variant_expected_starts", fx)), 1)

    def test_point_mass_level_is_caught(self):
        # sigma ignored (a level is known exactly): the parts change.
        real = vp.es_parts
        with mock.patch.object(vp, "es_parts", lambda *a: real(*a[:7], 0.0, 0.0)):
            self.assertNotEqual(self.run_variant("variant_expected_starts"), [])

    def test_resolve_matches_the_python_reference(self):
        import derive_lineup_parameters as dl
        cfg = json.loads((REPO / "config" / "lineup_parameters.json").read_text(encoding="utf-8"))
        for kw in ({}, {"objective": "playoffs"}, {"objective": "regular", "injury_history": "all"},
                   {"projection_confidence": 1.5},
                   {"league_weeks": {"regular_season_end": 13, "playoff_weeks": [14, 16]}}):
            a, b = vp.resolve_lineup(cfg, **kw), dl.resolve(cfg, **kw)
            self.assertAlmostEqual(a["bye"], b["bye"], places=15)
            for p in vp.POSITIONS:
                for k in ("m", "sigma_rel", "sigma_floor"):
                    self.assertAlmostEqual(a["positions"][p][k], b["positions"][p][k], places=14)

if __name__ == "__main__":
    unittest.main()
