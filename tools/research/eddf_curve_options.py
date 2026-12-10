#!/usr/bin/env python3
"""JEG-1735: continuous curve formulations for EDDF's rank-to-value step (research only).

Jeremy, 2026-11-30: "I never want mathematical exceptions, the mechanics should always be robust and
able to be fluid." So no minimum anchor count, no per-position branch, no cutoff. Each formulation
here is one rule applied to every position and every anchor count and range, with smoothing that is
a continuous function of how much information a position's anchors carry. They are compared with the
two baselines that exist: the pooled curve and the shipped per-position curve with its 6-anchor
fallback. Nothing in pipelines/ changes; the formulations replace eddf.implied_values only inside this
process.

  partial   (i)   position curve = a blend of the position's own isotonic curve and the pooled curve,
                  weight m/(m+k) where m is the kernel mass of the position's anchors that are at or
                  better than the rank in question: continuous in count and in rank range, and the
                  blend is projected to a monotone curve.
  scaled    (ii)  one global monotone curve f(rank) shared by all positions and a ridge-shrunk scale
                  per position, v = s_p f(rank), s_p = (sum v f + k c) / (sum f^2 + k c); monotone by
                  construction, scale information grows with count and with the size of f.
  family    (iii) v = A_p exp(-(rank/tau_p)^beta), shared beta, (A_p, tau_p) shrunk toward the shared
                  fit in log space with one unit-information pseudo-observation; monotone by construction.

Each has one smoothing scale (k, and h for (i)); (i) and (ii) choose theirs by 5-fold cross-validation
of anchor values (no look at any held-out chart). Output: docs/research/data/jeg1735/curve_options.json.
"""
import json
import math
import random
import statistics as st
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eddf_evidence as E  # noqa: E402

eddf, vr, OUT = E.eddf, E.vr, E.OUT


# ---------------------------------------------------------------- weighted PAVA ---------------
def pava(xs, ys, ws=None):
    """Non-increasing weighted isotonic fit; returns f(x) with linear interpolation, clipped outside."""
    ws = ws or [1.0] * len(xs)
    groups = []  # [x, wy, w]
    for x, y, w in sorted(zip(xs, ys, ws)):
        if groups and groups[-1][0] == x:
            groups[-1][1] += w * y
            groups[-1][2] += w
        else:
            groups.append([x, w * y, w])
    blocks = []
    for x, wy, w in groups:
        blocks.append([x, x, wy, w])
        while len(blocks) > 1 and blocks[-2][2] / blocks[-2][3] < blocks[-1][2] / blocks[-1][3]:
            a, b = blocks[-2], blocks[-1]
            blocks[-2:] = [[a[0], b[1], a[2] + b[2], a[3] + b[3]]]
    knots = []
    for f0, l0, wy, w in blocks:
        knots.append((f0, wy / w))
        if l0 != f0:
            knots.append((l0, wy / w))

    def f(x):
        if x <= knots[0][0]:
            return knots[0][1]
        if x >= knots[-1][0]:
            return knots[-1][1]
        for (x0, y0), (x1, y1) in zip(knots, knots[1:]):
            if x0 <= x <= x1:
                return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
        return knots[-1][1]
    return f


# ---------------------------------------------------------------- formulations ----------------
def _fit_points(ranks, anchors, pos_of, excl):
    return [(pk, ranks[pk], v) for pk, v in anchors.items() if pk in ranks and pos_of.get(pk) not in excl]


def make_partial(k=1.0, hfrac=0.1):
    def implied(ranks, anchors, pos_of, cfg):
        excl = set(cfg["exclude_positions"])
        fit = _fit_points(ranks, anchors, pos_of, excl)
        if not fit:
            return {}
        pooled = pava([r for _, r, _ in fit], [v for _, _, v in fit])
        span = max(r for _, r, _ in fit) - min(r for _, r, _ in fit) or 1.0
        h = hfrac * span
        by = {}
        for pk, r, v in fit:
            by.setdefault(pos_of[pk], []).append((r, v))
        curves = {p: pava([r for r, _ in pts], [v for _, v in pts]) for p, pts in by.items()}
        grid = sorted({r for r in ranks.values()})
        out = {}
        proj = {}
        for p in by:
            # kernel mass of the position's anchors at or better than rank r (cumulative, smooth)
            raw = []
            for r in grid:
                m = sum(0.5 * (1 + math.erf((r - ri) / (h * math.sqrt(2)))) for ri, _ in by[p])
                w = m / (m + k)
                raw.append(w * curves[p](r) + (1 - w) * pooled(r))
            # the blend can bend monotonicity where the weight moves; project it back (minimal change)
            proj[p] = pava(grid, raw)
        for pk, r in ranks.items():
            p = pos_of.get(pk)
            if p in excl:
                continue
            out[pk] = proj[p](r) if p in proj else pooled(r)
        return out
    implied.__name__ = f"partial(k={k},h={hfrac})"
    return implied


def make_scaled(k=1.0, iters=12):
    def implied(ranks, anchors, pos_of, cfg):
        excl = set(cfg["exclude_positions"])
        fit = _fit_points(ranks, anchors, pos_of, excl)
        if not fit:
            return {}
        s = {}
        f = pava([r for _, r, _ in fit], [v for _, _, v in fit])
        for _ in range(iters):
            fv = {pk: f(r) for pk, r, _ in fit}
            c = st.mean(x * x for x in fv.values()) or 1.0
            for p in {pos_of[pk] for pk, _, _ in fit}:
                pts = [(fv[pk], v) for pk, r, v in fit if pos_of[pk] == p]
                s[p] = (sum(a * v for a, v in pts) + k * c) / (sum(a * a for a, _ in pts) + k * c)
            # refit the shared monotone curve on scale-normalised anchors, weighted by s^2
            f = pava([r for _, r, _ in fit], [v / s[pos_of[pk]] for pk, _, v in fit],
                     [s[pos_of[pk]] ** 2 for pk, _, _ in fit])
        return {pk: s.get(pos_of.get(pk), 1.0) * f(r) for pk, r in ranks.items() if pos_of.get(pk) not in excl}
    implied.__name__ = f"scaled(k={k})"
    return implied


def _sse(pts, A, tau, beta):
    return sum((v - A * math.exp(-((r / tau) ** beta))) ** 2 for r, v in pts)


def _golden(fn, lo, hi, n=22):
    g = (math.sqrt(5) - 1) / 2
    a, b = lo, hi
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = fn(c), fn(d)
    for _ in range(n):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = fn(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = fn(d)
    return (a + b) / 2


def _fit_family(pts, beta, prior=None, lam=0.0, scale=1.0, sweeps=3):
    """Minimise SSE + lam*scale*((lnA-lnA0)^2+(ln tau - ln tau0)^2) by coordinate golden-section."""
    lnA = math.log(max(max(v for _, v in pts), 1e-3))
    lnT = math.log(max(st.mean(r for r, _ in pts), 1.0))
    a0, t0 = prior if prior else (lnA, lnT)

    def obj(la, lt):
        return _sse(pts, math.exp(la), math.exp(lt), beta) + lam * scale * ((la - a0) ** 2 + (lt - t0) ** 2)
    for _ in range(sweeps):
        lnA = _golden(lambda x: obj(x, lnT), math.log(0.5), math.log(400.0))
        lnT = _golden(lambda x: obj(lnA, x), math.log(3.0), math.log(2000.0))
    return lnA, lnT


def make_family(k=1.0, betas=(0.6, 0.9, 1.3, 1.8)):
    def implied(ranks, anchors, pos_of, cfg):
        excl = set(cfg["exclude_positions"])
        fit = _fit_points(ranks, anchors, pos_of, excl)
        if len(fit) < 2:
            return {}
        allpts = [(r, v) for _, r, v in fit]
        best = None
        for beta in betas:
            la, lt = _fit_family(allpts, beta)
            sse = _sse(allpts, math.exp(la), math.exp(lt), beta)
            if best is None or sse < best[0]:
                best = (sse, beta, la, lt)
        _, beta, la, lt = best
        scale = st.mean(v * v for _, v in allpts) or 1.0
        par = {}
        for p in {pos_of[pk] for pk, _, _ in fit}:
            pts = [(r, v) for pk, r, v in fit if pos_of[pk] == p]
            par[p] = _fit_family(pts, beta, prior=(la, lt), lam=k, scale=scale)
        out = {}
        for pk, r in ranks.items():
            p = pos_of.get(pk)
            if p in excl:
                continue
            a, t = par.get(p, (la, lt))
            out[pk] = math.exp(a) * math.exp(-((r / math.exp(t)) ** beta))
        return out
    implied.__name__ = f"family(k={k})"
    return implied


def pooled_baseline(ranks, anchors, pos_of, cfg):
    return ORIG(ranks, anchors, pos_of, {**cfg, "curve_mode": "pooled"})


def shipped_baseline(ranks, anchors, pos_of, cfg):
    return ORIG(ranks, anchors, pos_of, {**cfg, "curve_mode": "per_position"})


ORIG = eddf.implied_values


# ---------------------------------------------------------------- selection by CV --------------
def cv_error(impl, data, folds=5, seed=3):
    """5-fold error of predicting held-out anchors' values (no chart is held out here): mean squared
    error over anchors of positions RB, WR, TE, averaged over the given (ranks, anchors, pos_of, cfg)."""
    errs = []
    for ranks, anchors, pos_of, cfg in data:
        keys = [pk for pk in anchors if pk in ranks and pos_of.get(pk) not in cfg["exclude_positions"]]
        rng = random.Random(seed)
        rng.shuffle(keys)
        for f in range(folds):
            test = set(keys[f::folds])
            train = {pk: v for pk, v in anchors.items() if pk not in test}
            pred = impl(ranks, train, pos_of, cfg)
            for pk in test:
                if pk in pred:
                    errs.append((pred[pk] - anchors[pk]) ** 2)
    return st.mean(errs)


def main():
    as_of = date(2026, 11, 27)
    cfg = eddf.load_config()
    inp = vr.Inputs.load(vr.FIXTURE, vr.PLAYERS)
    hist = vr.History(vr.REPO / "data/history")
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=vr.REPO).stdout.strip()
    report = {"input_commit": head, "fixture_built_at": inp.fixture.get("built_at"), "as_of": as_of.isoformat(),
              "scorings": {}}
    per = {}
    for scoring in E.SCORINGS:
        weeks = [12, 11, 10]
        wm, charts, pos_of, _, excluded = E.adjusted_by_week(inp, hist, scoring, weeks)
        lists, vint = E.load_lists(scoring)
        per[scoring] = (wm, charts, pos_of, lists, vint, excluded)
    report["charts_by_scoring"] = {s: per[s][1] for s in per}
    report["charts_excluded_by_scoring"] = {s: per[s][5] for s in per}

    # ---- choose smoothing scales by cross-validation on Half PPR anchors (no chart held out)
    wm, charts, pos_of, lists, vint, _ = per["half_ppr"]
    anchors = eddf.stable_anchors([E.chart_mean({k: wm[w][k] for k in charts}) for w in (12, 11, 10)],
                                  cfg["anchor_stability"], cfg["anchor_floor_frac"])
    fresh = [r["id"] for r in cfg["rankers"] if eddf.ranker_status(r, vint.get(r["id"]), as_of, cfg["stale_days"], "half_ppr",
                                                                 cfg.get("stale_weekday"))["in"]]
    cvdata = [(lists[r], anchors, pos_of, cfg) for r in fresh[:4]]
    grids = {"partial": [make_partial(k, h) for k in (0.5, 1.0, 2.0, 4.0) for h in (0.05, 0.1, 0.2)],
             "scaled": [make_scaled(k) for k in (0.25, 1.0, 4.0, 16.0)]}
    chosen, cv_table = {}, {}
    for name, cands in grids.items():
        scored = [(cv_error(c, cvdata), c) for c in cands]
        cv_table[name] = [{"setting": c.__name__, "cv_mse": e} for e, c in scored]
        chosen[name] = min(scored, key=lambda x: x[0])[1]
    chosen["family"] = make_family(1.0)
    cv_table["family"] = [{"setting": chosen["family"].__name__, "cv_mse": cv_error(chosen["family"], cvdata[:2])}]
    cv_table["baselines"] = [{"setting": "pooled", "cv_mse": cv_error(pooled_baseline, cvdata)},
                             {"setting": "shipped per-position", "cv_mse": cv_error(shipped_baseline, cvdata)}]
    report["cv"] = cv_table
    report["chosen"] = {n: f.__name__ for n, f in chosen.items()}
    forms = {"pooled": pooled_baseline, "shipped_per_position": shipped_baseline, **chosen}

    top_n = 100
    for scoring in E.SCORINGS:
        wm, charts, pos_of, lists, vint, _ = per[scoring]
        sec = {}
        ddf = eddf.chart_only({c: wm[12][c] for c in charts}, pos_of)
        top = sorted(ddf, key=lambda p: -ddf[p])[:top_n]
        anchors = eddf.stable_anchors([E.chart_mean({k: wm[w][k] for k in charts}) for w in (12, 11, 10)],
                                      cfg["anchor_stability"], cfg["anchor_floor_frac"])
        for name, fn in forms.items():
            eddf.implied_values = fn
            try:
                for variant_label, excl in (("QB excluded", ["QB"]), ("QB in the rule", [])):
                    c2 = {**cfg, "exclude_positions": excl}
                    res = E.run_eddf(c2, charts, wm, lists, vint, pos_of, as_of, scoring, [12, 11, 10])
                    e = {pk: v["value"] for pk, v in res["values"].items()}
                    row = {"rescale_sum_error": abs(sum(e.values()) - sum(ddf.values()))}
                    bias = {}
                    for pos in ("RB", "WR", "TE", "QB"):
                        d = [e[p] - ddf[p] for p in top if pos_of.get(p) == pos and p in e]
                        bias[pos] = st.mean(d) if d else None
                    row["top100_bias"] = bias
                    ranked = {pk for r in res["report"]["rankers"] if r["in"] for pk in lists.get(r["id"], {})}
                    loo = []
                    for h in charts:
                        others = [c for c in charts if c != h]
                        r2 = E.run_eddf(c2, others, wm, lists, vint, pos_of, as_of, scoring, [12, 11, 10])
                        dd = eddf.chart_only({c: wm[12][c] for c in others}, pos_of)
                        P = [pk for pk in wm[12][h] if pk in dd and pk in r2["values"]]
                        R = [pk for pk in P if pk in ranked and pos_of.get(pk) != "QB"]
                        y = [wm[12][h][p] for p in P]
                        yr = [wm[12][h][p] for p in R]
                        loo.append((E.spearman([r2["values"][p]["value"] for p in P], y), E.mae([r2["values"][p]["value"] for p in P], y),
                                    E.spearman([r2["values"][p]["value"] for p in R], yr)))
                        # drop-each-chart stability is the change against the full run
                    row["loo_rho"], row["loo_mae"], row["loo_rho_ranked"] = (st.mean(x[i] for x in loo) for i in range(3))
                    drops = []
                    for h in charts:
                        rest = [c for c in charts if c != h]
                        r3 = E.run_eddf(c2, rest, wm, lists, vint, pos_of, as_of, scoring, [12, 11, 10])
                        e3 = {pk: v["value"] for pk, v in r3["values"].items()}
                        P = [pk for pk in e if pk in e3]
                        drops.append(E.mae([e[p] for p in P], [e3[p] for p in P]))
                    row["drop_chart_mean_abs_change"] = st.mean(drops)
                    sec.setdefault(name, {})[variant_label] = row
                # anchor-removal stability and sparse-position behaviour, on the shipped QB-excluded rule
                rid = [r["id"] for r in cfg["rankers"] if r["id"] in lists][:3]
                rng = random.Random(f"{scoring}:{name}")
                top_anchor = sorted(anchors, key=lambda p: -anchors[p])[:5]
                rand_anchor = rng.sample(sorted(anchors), 5)
                ch = []
                for r_id in rid:
                    base = fn(lists[r_id], anchors, pos_of, cfg)
                    for a in top_anchor + rand_anchor:
                        sub = fn(lists[r_id], {k: v for k, v in anchors.items() if k != a}, pos_of, cfg)
                        d = [abs(sub[p] - base[p]) for p in base if p in sub]
                        ch.append((st.mean(d), max(d)))
                sec[name]["drop_one_anchor"] = {"mean_abs_change": st.mean(x[0] for x in ch), "max_change": max(x[1] for x in ch),
                                                "removed": "5 highest-value and 5 random anchors, 3 rankers"}
                te = [p for p in anchors if pos_of.get(p) == "TE"]
                sp = []
                for r_id in rid:
                    base = fn(lists[r_id], anchors, pos_of, cfg)
                    tes = [p for p in base if pos_of.get(p) == "TE"]
                    for draw in range(4):
                        keep = set(random.Random(f"{scoring}:{name}:{draw}").sample(te, 3))
                        thin = {k: v for k, v in anchors.items() if pos_of.get(k) != "TE" or k in keep}
                        sub = fn(lists[r_id], thin, pos_of, cfg)
                        sp.append(st.mean(abs(sub[p] - base[p]) for p in tes if p in sub))
                sec[name]["sparse_te_3_anchors_mean_abs_change"] = st.mean(sp)
                # monotone within each position?
                mono = True
                for r_id in rid:
                    out = fn(lists[r_id], anchors, pos_of, cfg)
                    for pos in ("RB", "WR", "TE"):
                        pts = sorted((lists[r_id][p], out[p]) for p in out if pos_of.get(p) == pos)
                        mono &= all(b[1] <= a[1] + 1e-9 for a, b in zip(pts, pts[1:]))
                sec[name]["monotone_in_rank_within_position"] = mono
            finally:
                eddf.implied_values = ORIG
            print(scoring, name, "done", flush=True)
        report["scorings"][scoring] = sec
    (OUT / "curve_options.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
