#!/usr/bin/env python3
"""JEG-1735 option E (research only): rank -> projected points per game -> the existing VP chain.

Jeremy, 2026-11-30: "If we are projecting weekly scoring composition we can build back up the same
way we build up projected ESPN value. Use the same logic once you have projected per game metrics."

For each fresh ranker, in one scoring:
  1. position rank = the player's order within his position in the ranker's list;
  2. one non-increasing isotonic curve per position of projected points per game on position rank,
     fitted on every listed player that has a projection (mean of ESPN, CBS rest of season and
     Razzball points per game at the scoring), no anchor selection, no minimum count;
  3. each ranked player gets ppg_hat = curve_position(position rank);
  4. ppg_hat is run through vr.run_pipeline as a projection source (VP-2 to VP-5), giving that
     ranker's Adjusted value on the same fixed league pie the charts use.
EDDF then averages chart Adjusted values and the rankers' Adjusted values and rescales, as shipped.
Nothing in pipelines/ changes; the route replaces eddf.implied_values only inside this process.
Output: docs/research/data/jeg1735/ppg_route.json
"""
import json
import random
import statistics as st
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eddf_evidence as E  # noqa: E402
import eddf_curve_options as C  # noqa: E402

eddf, vr, OUT = E.eddf, E.vr, E.OUT
POS = ("QB", "RB", "WR", "TE")


class PpgRoute:
    def __init__(self, inp, hist, scoring):
        self.s = vr.Setting(inp, scoring, 12, 0, hist=hist)
        st_ = self.s.state()
        cur = st_["current"]
        self.proj = {k: cur[k] for k in ("espn", "cbsros", "razzball") if k in cur}
        self.pos_of = self.s.pos_of
        self.cache = {}

    def train(self, drop=(), frac=1.0, seed=0):
        keep = [k for k in self.proj if k not in drop]
        m = {}
        for k in keep:
            for pk, v in self.proj[k].items():
                m.setdefault(pk, []).append(v)
        mean = {pk: sum(v) / len(v) for pk, v in m.items()}
        if frac < 1.0:
            rng = random.Random(seed)
            mean = {pk: v for pk, v in mean.items() if rng.random() < frac}
        return mean

    def ppg_hat(self, ranks, train):
        by_pos = {p: [] for p in POS}
        for pk, r in sorted(ranks.items(), key=lambda x: x[1]):
            p = self.pos_of.get(pk)
            if p in by_pos:
                by_pos[p].append(pk)
        out = {}
        for p, pks in by_pos.items():
            prank = {pk: i + 1 for i, pk in enumerate(pks)}
            pts = [(prank[pk], train[pk]) for pk in pks if pk in train]
            if len(pts) < 1:
                continue
            f = C.pava([x for x, _ in pts], [y for _, y in pts])
            for pk in pks:
                out[pk] = max(0.0, f(prank[pk]))
        return out

    def adjusted(self, nat):
        src = {"espn": vr.SourceInput("espn", "projection", dict(nat))}
        res = vr.run_pipeline(self.s.league, src, self.pos_of, ["espn"], self.s.selection, lineup=self.s.lineup,
                              hidden=None, promotion_model=self.s.promotion_model,
                              flex_bench_seats=self.s.flex_bench_seats, basis=self.s.basis)
        return {pk: r["adjusted"]["espn"] for pk, r in res["rows"].items() if r["adjusted"].get("espn") is not None}

    def implied(self, ranks, anchors=None, pos_of=None, cfg=None, drop=(), frac=1.0, seed=0):
        key = (id(ranks), tuple(drop), frac, seed)
        if key not in self.cache:
            nat = self.ppg_hat(ranks, self.train(drop, frac, seed))
            adj = self.adjusted(nat)
            self.cache[key] = {pk: adj[pk] for pk in ranks if pk in adj}
        return self.cache[key]


def evaluate(route_fn, cfg, wm, charts, pos_of, lists, vint, scoring, as_of, label, excl, ddf, top, extra=None):
    eddf.implied_values = route_fn
    try:
        c2 = {**cfg, "exclude_positions": excl}
        res = E.run_eddf(c2, charts, wm, lists, vint, pos_of, as_of, scoring, [12, 11, 10])
        e = {pk: v["value"] for pk, v in res["values"].items()}
        row = {"rescale_sum_error": abs(sum(e.values()) - sum(ddf.values()))}
        row["top100_bias"] = {p: (st.mean([e[x] - ddf[x] for x in top if pos_of.get(x) == p and x in e]) if
                                  [x for x in top if pos_of.get(x) == p and x in e] else None) for p in POS}
        ranked = {pk for r in res["report"]["rankers"] if r["in"] for pk in lists.get(r["id"], {})}
        loo = []
        for h in charts:
            others = [c for c in charts if c != h]
            r2 = E.run_eddf(c2, others, wm, lists, vint, pos_of, as_of, scoring, [12, 11, 10])
            dd = eddf.chart_only({c: wm[12][c] for c in others}, pos_of)
            P = [pk for pk in wm[12][h] if pk in dd and pk in r2["values"]]
            R = [pk for pk in P if pk in ranked and pos_of.get(pk) not in excl + ["QB"]]
            y = [wm[12][h][p] for p in P]
            yr = [wm[12][h][p] for p in R]
            loo.append((E.spearman([r2["values"][p]["value"] for p in P], y), E.mae([r2["values"][p]["value"] for p in P], y),
                        E.spearman([r2["values"][p]["value"] for p in R], yr)))
        row["loo_rho"], row["loo_mae"], row["loo_rho_ranked"] = (st.mean(x[i] for x in loo) for i in range(3))
        drops = []
        for h in charts:
            rest = [c for c in charts if c != h]
            r3 = E.run_eddf(c2, rest, wm, lists, vint, pos_of, as_of, scoring, [12, 11, 10])
            e3 = {pk: v["value"] for pk, v in r3["values"].items()}
            P = [pk for pk in e if pk in e3]
            drops.append(E.mae([e[p] for p in P], [e3[p] for p in P]))
        row["drop_chart_mean_abs_change"] = st.mean(drops)
        row["values"] = e
        return row
    finally:
        eddf.implied_values = C.ORIG


def main():
    as_of = date(2026, 11, 27)
    cfg = eddf.load_config()
    inp = vr.Inputs.load(vr.FIXTURE, vr.PLAYERS)
    hist = vr.History(vr.REPO / "data/history")
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=vr.REPO).stdout.strip()
    report = {"input_commit": head, "fixture_built_at": inp.fixture.get("built_at"), "scorings": {}}
    for scoring in E.SCORINGS:
        wm, charts, pos_of, _, _ = E.adjusted_by_week(inp, hist, scoring, [12, 11, 10])
        lists, vint = E.load_lists(scoring)
        ddf = eddf.chart_only({c: wm[12][c] for c in charts}, pos_of)
        top = sorted(ddf, key=lambda p: -ddf[p])[:100]
        anchors = eddf.stable_anchors([E.chart_mean({k: wm[w][k] for k in charts}) for w in (12, 11, 10)],
                                      cfg["anchor_stability"], cfg["anchor_floor_frac"])
        route = PpgRoute(inp, hist, scoring)
        sec = {}
        sec["shipped_per_position"] = evaluate(C.shipped_baseline, cfg, wm, charts, pos_of, lists, vint, scoring, as_of,
                                               "shipped", ["QB"], ddf, top)
        partial = C.make_partial(4.0, 0.05)
        sec["partial_pooling"] = evaluate(partial, cfg, wm, charts, pos_of, lists, vint, scoring, as_of, "partial", ["QB"], ddf, top)
        sec["E_ppg_route_QB_in"] = evaluate(route.implied, cfg, wm, charts, pos_of, lists, vint, scoring, as_of, "E", [], ddf, top)
        sec["E_ppg_route_QB_out"] = evaluate(route.implied, cfg, wm, charts, pos_of, lists, vint, scoring, as_of, "E", ["QB"], ddf, top)

        # ---- red team ------------------------------------------------------------------------
        fresh = [r["id"] for r in cfg["rankers"] if r["id"] in lists and eddf.ranker_status(
            r, vint.get(r["id"]), as_of, cfg["stale_days"], scoring, cfg.get("stale_weekday"))["in"]]
        rt = {"fresh_rankers": len(fresh)}
        # (a) circularity: how close is a ranker's E value to the plain projection-mean Adjusted values?
        mean_nat = route.train()
        proj_adj = route.adjusted(mean_nat)
        rhos, maes, within = [], [], []
        for rid in fresh:
            iv = route.implied(lists[rid])
            P = [pk for pk in iv if pk in proj_adj]
            rhos.append(E.spearman([iv[p] for p in P], [proj_adj[p] for p in P]))
            maes.append(E.mae([iv[p] for p in P], [proj_adj[p] for p in P]))
            # rank info that survives: does E keep the ranker's overall order in the top 100?
            top_r = sorted(lists[rid], key=lambda p: lists[rid][p])[:100]
            top_r = [p for p in top_r if p in iv]
            within.append(E.spearman([-lists[rid][p] for p in top_r], [iv[p] for p in top_r]))
        rt["E_vs_projection_mean_rho"] = st.mean(rhos)
        rt["E_vs_projection_mean_mae"] = st.mean(maes)
        rt["E_vs_ranker_overall_order_top100_rho"] = st.mean(within)
        # same two numbers for the shipped rank-to-value curve, for contrast
        sh, shr = [], []
        for rid in fresh:
            iv = C.shipped_baseline(lists[rid], anchors, pos_of, cfg)
            P = [pk for pk in iv if pk in proj_adj]
            if len(P) > 3:
                sh.append(E.spearman([iv[p] for p in P], [proj_adj[p] for p in P]))
            top_r = [p for p in sorted(lists[rid], key=lambda p: lists[rid][p])[:100] if p in iv]
            shr.append(E.spearman([-lists[rid][p] for p in top_r], [iv[p] for p in top_r]))
        rt["shipped_vs_projection_mean_rho"] = st.mean(sh)
        rt["shipped_vs_ranker_overall_order_top100_rho"] = st.mean(shr)
        # (b) stability when a projection source is removed from training
        base = {rid: route.implied(lists[rid]) for rid in fresh}
        chg = {}
        for k in route.proj:
            ds = []
            for rid in fresh:
                alt = route.implied(lists[rid], drop=(k,))
                P = [p for p in base[rid] if p in alt]
                ds.append((st.mean(abs(alt[p] - base[rid][p]) for p in P), max(abs(alt[p] - base[rid][p]) for p in P)))
            chg[k] = {"mean_abs": st.mean(x[0] for x in ds), "max": max(x[1] for x in ds)}
        rt["drop_projection_source"] = chg
        # (c) stability when 30% of training players are removed (3 draws)
        ds = []
        for seed in range(3):
            for rid in fresh[:4]:
                alt = route.implied(lists[rid], frac=0.7, seed=seed)
                P = [p for p in base[rid] if p in alt]
                ds.append((st.mean(abs(alt[p] - base[rid][p]) for p in P), max(abs(alt[p] - base[rid][p]) for p in P)))
        rt["drop_30pct_training"] = {"mean_abs": st.mean(x[0] for x in ds), "max": max(x[1] for x in ds)}
        # (d) sparse tight ends: only 3 TE with a projection in training
        te = [p for p in route.train() if pos_of.get(p) == "TE"]
        sp = []
        for draw in range(4):
            keep = set(random.Random(f"{scoring}:{draw}").sample(te, min(3, len(te))))
            thin = {p: v for p, v in route.train().items() if pos_of.get(p) != "TE" or p in keep}
            for rid in fresh[:3]:
                alt = route.adjusted(route.ppg_hat(lists[rid], thin))
                tes = [p for p in base[rid] if pos_of.get(p) == "TE" and p in alt]
                if not tes:
                    print("NO TE", scoring, rid, len(base[rid]), len(alt), flush=True)
                    continue
                sp.append(st.mean(abs(alt[p] - base[rid][p]) for p in tes))
        rt["sparse_te_3_train_mean_abs_change"] = st.mean(sp)
        # (e) monotone within position, and QB value vs the charts
        mono = True
        for rid in fresh[:4]:
            iv = base[rid]
            for p in POS:
                pts = sorted((lists[rid][pk], iv[pk]) for pk in iv if pos_of.get(pk) == p)
                mono &= all(b[1] <= a[1] + 1e-9 for a, b in zip(pts, pts[1:]))
        rt["monotone_in_rank_within_position"] = mono
        # (f) the cross-position information the rankers carry is not used: RB/WR/TE order by projections
        sec["red_team"] = rt
        for k in list(sec):
            if isinstance(sec[k], dict) and "values" in sec[k]:
                del sec[k]["values"]
        report["scorings"][scoring] = sec
        print(scoring, "done", flush=True)
    (OUT / "ppg_route.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
