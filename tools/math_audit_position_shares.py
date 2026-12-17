#!/usr/bin/env python3.12
"""Math audit check 1 (JEG-2001, part of JEG-1575): DDF position shares
against each published chart's own split, at every league setting.

Read-only research. It changes no value, curve, config or fixture. It runs
the Python reference (pipelines/value_reference.py) on the pinned build
inputs (data/fixtures/current/ plus the week history in dist/assets/history,
so build dist/ first with `make sync`) and writes
docs/research/math-audit-position-shares.md.

Three numbers per position (QB/RB/WR/TE) and setting, each as a share of the
four-position total:

  native  The chart's own published values (its 12-team list at the scoring;
          its superflex / 2-QB list where the roster uses one, JEG-1365),
          summed over the league's rosterable set R. This is "the chart's own
          split" in the plainest sense; it includes replacement-level value.
  above   The chart's own split above the waiver line: its VP-3 implied
          weights w_s (starter + bench groups), on the same allocation and
          waiver lines DDF uses. This is what DDF averages (VP-4.6).
  DDF     The live DDF Value (blended version, what the page shows), summed
          over R, and the live DDF weights W (starter + bench).

R = for each position, the top `rostered` players in the league's
projected-points order (VP-2.2, heaviest fractional-seat vertex). DDF Value
and the native sums both use R, so both sides count the same players.

Two runs per setting:
  live      Setting(...).result(): the included set the page uses today
            (lagging charts left out, JEG-1177 week view). Matches the engine
            (`--engine-dump` checks it).
  all4      the same setting with every chart that has a published list put
            in the included set at its latest list, so each chart's own
            above-waiver split exists on the same allocation. Its DDF W is
            "DDF Value if all four charts were current" (a counterfactual,
            not a live number).

A departure is DDF outside the min-max range of the four charts, in
percentage points (pp) beyond the nearer edge; below TOL_PP it is not
counted.

Usage:
  python3.12 tools/math_audit_position_shares.py            # writes the doc
  python3.12 tools/math_audit_position_shares.py --json out.json
  python3.12 tools/math_audit_position_shares.py --engine-dump engine.json
      (engine.json from tools/engine_dump.py; checks live DDF W against the
      browser engine at the settings it holds)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
sys.path.insert(0, str(ROOT))

import value_reference as vr  # noqa: E402

POS = vr.POSITIONS
CHARTS = vr.PUBLISHED
OUT = ROOT / "docs" / "research" / "math-audit-position-shares.md"
TOL_PP = 0.05
ROSTERS = (("1QB", 0, 1), ("SF", 1, 1), ("2QB", 0, 2))  # (label, superflex slots, dedicated QB slots)
CHART_LABEL = {"usatoday": "USA Today", "fantasycalc": "FantasyCalc", "fantasypros": "FantasyPros", "cbs": "CBS"}


def pos_shares(groups: dict | None) -> dict | None:
    """{'QB|starter': w, ...} -> {'QB': share} (starter + bench), renormalized."""
    if not groups:
        return None
    tot = {p: (groups.get(f"{p}|starter") or 0.0) + (groups.get(f"{p}|bench") or 0.0) for p in POS}
    s = sum(tot.values())
    return {p: tot[p] / s for p in POS} if s > 0 else None


def sums_to_shares(sums: dict) -> dict | None:
    s = sum(sums.values())
    return {p: sums[p] / s for p in POS} if s > 0 else None


def rosterable(res: dict, pos_of: dict) -> dict:
    """R per position: top `rostered` in the projected-points order."""
    m = res["mean_ppg"]
    alloc = res["allocation"]
    out = {}
    for p in POS:
        order = sorted((i for i in m if pos_of.get(i) == p), key=lambda i: (-m[i], i))
        out[p] = order[: int(alloc[p]["rostered"])]
    return out


def run_all4(s: vr.Setting) -> tuple[dict, list]:
    """The setting with every chart that has a list in the included set."""
    st = s.state()
    natives = {k: s.natives(k) for k in vr.SOURCES}
    for k in vr.SOURCES:  # keep projections exactly as live (held ones stay out)
        if vr.FAMILY[k] == "projection":
            natives[k] = st["current"][k]
    charts = [k for k in CHARTS if natives[k]]
    included = [k for k in vr.SOURCES if k in set(st["included"]) | set(charts)]
    res = vr.run_pipeline(s.league, s._sources(natives), s.pos_of, included, s.selection,
                          lineup=s.lineup, hidden=st.get("hidden"),
                          promotion_model=s.promotion_model,
                          flex_bench_seats=s.flex_bench_seats, basis=s.basis)
    return res, charts, natives


def one_setting(inp, hist, scoring: str, teams: int, label: str, sf: int, qb: int) -> dict:
    s = vr.Setting(inp, scoring, teams, sf, hist=hist, qb=qb)
    st = s.state()
    live = s.result()
    pos_of = s.pos_of
    R = rosterable(live, pos_of)
    ddf_val = {p: sum((live["rows"].get(i, {}).get("ddf", {}).get("blended", {}).get("value") or 0.0)
                      for i in R[p]) for p in POS}
    ddf_all_rows = {p: sum((r["ddf"]["blended"]["value"] or 0.0) for i, r in live["rows"].items()
                           if pos_of.get(i) == p) for p in POS}
    all4, charts, natives = run_all4(s)
    R4 = rosterable(all4, pos_of)
    # The live included set, with the chart sigma the four charts give (ES-15.3).
    # With one live chart the sigma band is empty and falls back to 0.2; this
    # run isolates that fallback from the averaging.
    sig4 = all4.get("chart_sigma")
    orig = vr.chart_sigma
    vr.chart_sigma = lambda *_a, **_k: sig4
    try:
        live_sig4 = vr.Setting(inp, scoring, teams, sf, hist=hist, qb=qb).result()
    finally:
        vr.chart_sigma = orig
    sig = lambda res: ({p: res["chart_sigma"][p]["sigma_rel"] for p in POS} if res.get("chart_sigma") else None)
    chart = {}
    for c in CHARTS:
        nat = natives.get(c) or {}
        nsum = {p: sum(nat.get(i, 0.0) for i in R[p]) for p in POS}
        listed = {p: sum(1 for i in R[p] if i in nat) for p in POS}
        det = all4["sources"].get(c) or {}
        chart[c] = {
            "live": c in live["included"],
            "native": sums_to_shares(nsum),
            "above": pos_shares(det.get("weights")),
            "listed": listed,
            "served_week": None,
        }
        if c in st["excluded"]:
            chart[c]["excluded"] = st["excluded"][c]
    return {
        "id": f"{scoring}/{teams}/{label}", "scoring": scoring, "teams": teams, "roster": label,
        "sf": sf, "qb": qb, "R": {p: len(R[p]) for p in POS}, "R_same_all4": all(R[p] == R4[p] for p in POS),
        "included": live["included"], "live_charts": [c for c in CHARTS if c in live["included"]],
        "ddf_split": live.get("ddf_split"),
        "ddf_value": sums_to_shares(ddf_val), "ddf_value_all_rows": sums_to_shares(ddf_all_rows),
        "ddf_w": pos_shares(live["ddf_weights"]),
        "ddf_bench_applied": live["bench_share_applied"],
        "ddf_w_all4": pos_shares(all4["ddf_weights"]),
        "ddf_w_live_sig4": pos_shares(live_sig4["ddf_weights"]),
        "sigma_live": sig(live), "sigma_all4": sig(all4),
        "charts": chart, "all4_charts": charts,
    }


def departure(x: float, vals: list[float]) -> float:
    """pp outside [min, max] (signed: + above max, - below min), 0 inside."""
    lo, hi = min(vals), max(vals)
    if x > hi:
        return 100 * (x - hi)
    if x < lo:
        return 100 * (x - lo)
    return 0.0


def analyse(row: dict) -> list[dict]:
    """Departures of live DDF Value from the chart range, per measure, with
    the mechanical explanation (see the doc's 'How a departure is explained')."""
    out = []
    ch = row["charts"]
    for p in POS:
        nat = [ch[c]["native"][p] for c in CHARTS if ch[c]["native"]]
        abv = [ch[c]["above"][p] for c in CHARTS if ch[c]["above"]]
        x = row["ddf_value"][p]
        d_nat = departure(x, nat) if nat else 0.0
        d_abv = departure(x, abv) if abv else 0.0
        d_w4 = departure(row["ddf_w_all4"][p], abv) if abv and row["ddf_w_all4"] else 0.0
        d_sig = departure(row["ddf_w_live_sig4"][p], abv) if abv else 0.0
        # DDF Value vs DDF W: the part of DDF Value outside R (and rounding).
        gap = abs(100 * (x - row["ddf_w"][p]))
        for measure, d in (("native", d_nat), ("above", d_abv)):
            if abs(d) < TOL_PP:
                continue
            if measure == "native" and abs(d_abv) < TOL_PP:
                why, code = ("inside the charts' above-waiver range: the gap is the replacement level "
                             "DDF subtracts (VP-2.6, VORP) and the charts' published values keep"), "E1"
            elif abs(d_sig) < TOL_PP + gap:
                why, code = ("chart-sigma fallback: with one live chart the ES-15.3 band is empty and sigma is "
                             "0.2; with the four charts' sigma, the live split is inside the range"), "E2"
            elif abs(d_w4) < TOL_PP + gap:
                why, code = ("DDF averages only the live charts (VP-1, JEG-1177 week view, no carry-forward); "
                             "with all four charts in, W is inside the range"), "E3"
            else:
                why, code = "unexplained", "U"
            out.append({"setting": row["id"], "pos": p, "measure": measure, "ddf": 100 * x,
                        "lo": 100 * min(nat if measure == "native" else abv),
                        "hi": 100 * max(nat if measure == "native" else abv),
                        "pp": d, "code": code, "why": why})
    return out


def headline(rows: list[dict], deps: list[dict]) -> tuple[list[str], list[str]]:
    """Summary lines and candidate risk-register rows, computed from the run."""
    n = len(rows)
    by = lambda code: [d for d in deps if d["code"] == code]
    hit = {d["setting"] for d in deps}
    lives = sorted({", ".join(CHART_LABEL[c] for c in r["live_charts"]) or "none" for r in rows})
    one_chart = [r for r in rows if len(r["live_charts"]) == 1]
    lines = [
        f"Settings checked: {n}. Live charts in DDF Value: {'; '.join(lives)}. The other charts are left out "
        "as lagging (JEG-1177) and enter this comparison on their latest published list.",
        f"Departures: {len(deps)} in {len(hit)} settings. Explained: {len(by('E1'))} replacement level (E1), "
        f"{len(by('E2'))} chart-sigma fallback (E2), {len(by('E3'))} included set (E3). "
        f"**Unexplained: {len(by('U'))}.**",
    ]
    e1 = by("E1")
    if e1:
        top = max(e1, key=lambda d: abs(d["pp"]))
        lines.append(f"E1 (native only) is the design: DDF prices value above the waiver line. Largest: "
                     f"{top['pos']} at {top['setting']}, DDF {top['ddf']:.1f}% against the charts' native "
                     f"{top['lo']:.1f}–{top['hi']:.1f}% ({top['pp']:+.1f} pp); above the waiver line it is inside.")
    shift = {p: [100 * (r["ddf_w"][p] - r["ddf_w_live_sig4"][p]) for r in one_chart] for p in POS}
    risks = []
    if one_chart:
        lines.append(
            f"E2 is one mechanism. With one live chart ({len(one_chart)} of {n} settings), no player is listed "
            "by two included charts, the ES-15.3 band is empty and the chart sigma is 0.2 at every position; "
            "the four charts give " + f"{min(min(r['sigma_all4'].values()) for r in one_chart):.2f}–"
            f"{max(max(r['sigma_all4'].values()) for r in one_chart):.2f}. That alone moves DDF's position "
            "split by " + ", ".join(f"{p} {min(shift[p]):+.1f} to {max(shift[p]):+.1f} pp" for p in POS)
            + ", which takes it outside the four charts' above-waiver range.")
        e2 = by("E2")
        risks.append(
            "**GAP-CHART-SIGMA-ONE-CHART** (candidate, Medium). When one chart is in the included set, ES-15.3 "
            "falls back to sigma 0.2 at every position, below every four-chart sigma on this data "
            f"({min(min(r['sigma_all4'].values()) for r in one_chart):.2f}–"
            f"{max(max(r['sigma_all4'].values()) for r in one_chart):.2f}). The fallback is documented "
            "but uncalibrated, and it moves the position split (TE "
            f"{min(shift['TE']):+.1f} to {max(shift['TE']):+.1f} pp, RB {min(shift['RB']):+.1f} to "
            f"{max(shift['RB']):+.1f} pp) so DDF leaves the four charts' range in {len({d['setting'] for d in e2})} "
            f"of {n} settings ({len(e2)} position-measure cells). Next action for Jeremy: keep 0.2, use the "
            "last week with two or more charts, or use the projections' spread. Evidence: this doc, E2 rows.")
        risks.append(
            "**GAP-DDF-ONE-CHART-WEEK** (candidate, Low). DDF Value's position split is one chart's "
            f"({'; '.join(lives)}) in every setting this week, because the other three lag (JEG-1177, no "
            "carry-forward). Working as decided; worth a label check that the page says DDF rests on one chart. "
            "Next action: confirm the label on live, no math change.")
    if by("U"):
        for d in by("U"):
            risks.append(f"**Unexplained** {d['pos']} {d['measure']} at {d['setting']}: {d['pp']:+.1f} pp.")
    return lines, risks


def notes(rows: list[dict]) -> list[str]:
    out = []
    same = [r for r in rows if r["roster"] == "SF"]
    twin = {(r["scoring"], r["teams"]): r for r in rows if r["roster"] == "2QB"}
    eq = sum(1 for r in same if max(abs(r["ddf_value"][p] - twin[(r["scoring"], r["teams"])]["ddf_value"][p])
                                    for p in POS) < 1e-9)
    out.append(f"Superflex and 2QB give the same DDF Value shares in {eq} of {len(same)} scoring × team "
               "combos: both read the charts' superflex lists (JEG-1365), and on the charts-only split the 2-QB "
               "projection rule (VP-4 3a) does not run (VP-4.6).")
    fp = []
    for r in rows:
        ab = r["charts"]["fantasypros"]["above"]
        others = [r["charts"][c]["above"] for c in CHARTS if c != "fantasypros" and r["charts"][c]["above"]]
        if ab and others and ab["RB"] > max(o["RB"] for o in others) and ab["WR"] < min(o["WR"] for o in others):
            fp.append(r["id"])
    out.append(f"FantasyPros sets the range's RB top and WR bottom above the waiver line in {len(fp)} of "
               f"{len(rows)} settings, so the four-chart range is wide mostly because of one chart.")
    out.append("Charts publish 12-team lists only (VP-0, `SAVED_TEAMS`); at 8, 10 and 14 teams a chart's native "
               "share is its 12-team list summed over that league's R.")
    import re
    lag = sorted({f"{CHART_LABEL[c]} Week {m.group(1)}" for r in rows for c, v in r["charts"].items()
                  if (m := re.search(r"serves Week (\d+)", v.get("excluded") or ""))})
    if lag:
        out.append("Lagging charts enter the range on their latest list: " + ", ".join(lag) + ".")
    out.append("Native departures coded E2 are also partly replacement level; the code is the first test that "
               "explains the whole gap above the waiver line.")
    return out


def pct(x):
    return "–" if x is None else f"{100 * x:.1f}"


def render(rows: list[dict], deps: list[dict], parity: list | None, meta: dict) -> str:
    L = []
    a = L.append
    a("# Math audit check 1: DDF position shares against each chart's own split")
    a("")
    a("JEG-2001 (part of JEG-1575; gap G3 of the JEG-1997 inventory, "
      "`docs/research/math-audit-inventory.md` on PR #2678). Read-only.")
    a("")
    a("> **Research on pinned data, not quotable copy (AGENTS.md, Accurate values rule 5).** Every number "
      "below comes from the pinned fixtures in `data/fixtures/current/` "
      f"(as of {meta['as_of']}, content week {meta['week']}) and the week history the build wrote to "
      "`dist/assets/history/`. None goes into copy or a research post until the inputs are confirmed live "
      "and the readout is re-run.")
    a("")
    a("Regenerate: `make sync` (python3.12), then `python3.12 tools/math_audit_position_shares.py`. "
      "The script docstring defines every column.")
    a("")
    a("## What is compared")
    a("")
    a("For each setting (3 scorings × 8/10/12/14 teams × 1QB, superflex and 2QB rosters; default roster "
      "QB1 RB2 WR2 TE1 FLEX1 BENCH7) and each position, as a share of the QB+RB+WR+TE total:")
    a("")
    a("- **DDF**: the live DDF Value (the blended version the page shows) summed over the rosterable set R. "
      "R is the top `rostered` players per position in the league's projected-points order (VP-2.2), the "
      "set fill-in and pricing use.")
    a("- **Native**: each chart's own published values (12-team list at the scoring; its superflex/2-QB "
      "list where the roster uses one, JEG-1365) summed over the same R. This is the chart's split as "
      "published. It includes replacement-level value.")
    a("- **Above**: each chart's own split above the waiver line: its VP-3 weights `w_s` (starter + "
      "bench), on the same allocation and waiver lines. This is the quantity DDF averages "
      "(VP-4.6 charts-only split).")
    a("")
    a("The chart range is min–max over all four charts (USA Today, FantasyCalc, FantasyPros, CBS), each "
      "on its latest published list. A departure is DDF outside that range, in percentage points (pp) "
      f"past the nearer edge; under {TOL_PP} pp is not counted.")
    a("")
    a("## Headline")
    a("")
    for line in meta["headline"]:
        a(f"- {line}")
    a("")
    a("## Candidate risk-register rows (for Jeremy; not added to `docs/risk-register.md`)")
    a("")
    for line in meta["risks"] or ["None."]:
        a(f"- {line}")
    a("")
    a("## Other observations")
    a("")
    for line in meta["notes"]:
        a(f"- {line}")
    a("")
    a("## How a departure is explained")
    a("")
    a("Each departure gets one code, tested in this order by the script:")
    a("")
    a("| Code | Meaning | Methodology |")
    a("| --- | --- | --- |")
    a("| E1 | Outside the charts' native range but inside their above-waiver range. DDF prices value above "
      "the waiver line; a chart's published number also carries the replacement level every rostered player "
      "at the position shares. Deep or flat positions lose the most. | VP-2.6 (value above waivers), "
      "VP-2.2d bench and waiver line, OC-3 |")
    a("| E2 | Chart-sigma fallback. Today one chart is live, so the ES-15.3 band (players at least two "
      "charts list) is empty and the chart sigma falls back to 0.2 at every position. Re-running the live "
      "included set with the sigma the four charts give puts DDF inside the range. | ES-15.3 "
      "(\"0.2 when that band is empty\"), ES-1, ES-6 |")
    a("| E3 | Included set. DDF averages only the live charts; re-running with all four charts puts W "
      "inside the range, but the sigma alone does not. | VP-1, JEG-1177 week view (no carry-forward), "
      "VP-4.6 |")
    a("| U | None of the above: unexplained. Candidate risk-register row. | — |")
    a("")
    a("## Departures")
    a("")
    by = {}
    for d in deps:
        by.setdefault(d["code"], []).append(d)
    a("| Code | Count | Settings |")
    a("| --- | ---: | --- |")
    for code in ("E1", "E2", "E3", "U"):
        ds = by.get(code, [])
        a(f"| {code} | {len(ds)} | {len({d['setting'] for d in ds})} |")
    a("")
    a("| Setting | Pos | Measure | DDF % | Chart range % | Outside (pp) | Code |")
    a("| --- | --- | --- | ---: | --- | ---: | --- |")
    for d in sorted(deps, key=lambda d: (-abs(d["pp"]), d["setting"], d["pos"]))[:meta["max_rows"]]:
        a(f"| {d['setting']} | {d['pos']} | {d['measure']} | {d['ddf']:.1f} | {d['lo']:.1f}–{d['hi']:.1f} | "
          f"{d['pp']:+.1f} | {d['code']} |")
    if len(deps) > meta["max_rows"]:
        a("")
        a(f"Largest {meta['max_rows']} of {len(deps)} shown; `--json` writes them all.")
    a("")
    a("### Largest departure per position and measure")
    a("")
    a("| Roster | Pos | Measure | Departures | Max outside (pp) | At | Codes |")
    a("| --- | --- | --- | ---: | ---: | --- | --- |")
    for lab, _sf, _qb in ROSTERS:
        for p in POS:
            for m in ("native", "above"):
                ds = [d for d in deps if d["pos"] == p and d["measure"] == m and d["setting"].endswith("/" + lab)]
                if not ds:
                    continue
                top = max(ds, key=lambda d: abs(d["pp"]))
                codes = ", ".join(sorted({d["code"] for d in ds}))
                a(f"| {lab} | {p} | {m} | {len(ds)} | {top['pp']:+.1f} | {top['setting']} | {codes} |")
    a("")
    if parity is not None:
        a("## Engine parity (live DDF W)")
        a("")
        worst = max((x["max_abs"] for x in parity), default=0.0)
        fp = sum(1 for x in parity if x.get("fixedPieIndexed")) 
        ok = sum(1 for x in parity if x.get("indexedOrderOk"))
        a(f"`tools/engine_dump.py` (browser engine, built `dist/`) against this script's Python reference at "
          f"{len(parity)} settings (1QB and superflex; the dump has no 2QB control): the largest per-position "
          f"difference in DDF W is {worst:.1e}. `TradeValueCurveDiagnostics.fixedPieIndexed` is true at {fp} "
          f"and the Indexed order check passes at {ok} of {len(parity)}.")
        a("")
    a("## Tables per setting")
    a("")
    a("Shares in %. `live` marks the charts in today's DDF; the others are left out as lagging "
      "(their latest list is still used for their own native and above-waiver split). "
      "DDF W is the live position weight (starter + bench); DDF W (all 4) is the counterfactual with all four "
      "charts current.")
    for lab, _sf, _qb in ROSTERS:
        a("")
        a(f"### {lab}")
        for r in [r for r in rows if r["roster"] == lab]:
            a("")
            ch = r["charts"]
            live = ", ".join(CHART_LABEL[c] for c in r["live_charts"]) or "none"
            a(f"#### {r['id']}")
            a("")
            sl, s4 = r["sigma_live"] or {}, r["sigma_all4"] or {}
            a(f"R = QB {r['R']['QB']}, RB {r['R']['RB']}, WR {r['R']['WR']}, TE {r['R']['TE']}. "
              f"Live charts: {live}. Bench share applied: {100 * r['ddf_bench_applied']:.1f}%. "
              "Chart sigma live / four charts: " + ", ".join(
                  f"{p} {sl.get(p, 0):.2f}/{s4.get(p, 0):.2f}" for p in POS) + ".")
            a("")
            a("| Series | " + " | ".join(POS) + " |")
            a("| --- | " + " | ".join("---:" for _ in POS) + " |")
            a("| **DDF Value** | " + " | ".join(pct(r["ddf_value"][p]) for p in POS) + " |")
            a("| DDF W | " + " | ".join(pct(r["ddf_w"][p]) for p in POS) + " |")
            a("| DDF W (live, four-chart sigma) | " + " | ".join(pct(r["ddf_w_live_sig4"][p]) for p in POS) + " |")
            a("| DDF W (all 4) | " + " | ".join(pct((r["ddf_w_all4"] or {}).get(p)) for p in POS) + " |")
            for c in CHARTS:
                tag = " (live)" if ch[c]["live"] else ""
                n, ab = ch[c]["native"], ch[c]["above"]
                a(f"| {CHART_LABEL[c]}{tag}, native | " + " | ".join(pct(n and n[p]) for p in POS) + " |")
                a(f"| {CHART_LABEL[c]}{tag}, above | " + " | ".join(pct(ab and ab[p]) for p in POS) + " |")
            ds = [d for d in deps if d["setting"] == r["id"]]
            if ds:
                a("")
                a("Departures: " + "; ".join(f"{d['pos']} {d['measure']} {d['pp']:+.1f} pp ({d['code']})"
                                             for d in ds) + ".")
    a("")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--json", type=Path, help="also write every row and departure as JSON")
    ap.add_argument("--engine-dump", type=Path, help="tools/engine_dump.py output to check live DDF W against")
    ap.add_argument("--max-rows", type=int, default=40)
    args = ap.parse_args(argv)

    inp = vr.Inputs.load()
    hist = vr.History()
    rows = []
    for lab, sf, qb in ROSTERS:
        for scoring in vr.SCORINGS:
            for teams in vr.TEAM_COUNTS:
                rows.append(one_setting(inp, hist, scoring, teams, lab, sf, qb))
    deps = [d for r in rows for d in analyse(r)]

    parity = None
    if args.engine_dump:
        doc = json.loads(args.engine_dump.read_text())
        parity = []
        by_id = {(r["scoring"], r["teams"], r["sf"], r["qb"]): r for r in rows}
        for e in doc["settings"]:
            st = e["setting"]
            r = by_id.get((st["scoring"], st["teams"], st["superflex"], 1))
            if r is None:
                continue
            ew = pos_shares(e["ddfWeights"])
            parity.append({"setting": r["id"], "max_abs": max(abs(ew[p] - r["ddf_w"][p]) for p in POS),
                           "fixedPieIndexed": e.get("fixedPieIndexed"), "indexedOrderOk": e.get("indexedOrderOk")})

    as_of = json.loads((ROOT / "data/fixtures/current/players.json").read_text())["meta"].get("as_of")
    week = vr.Setting(inp, "ppr", 12, 0, hist=hist).state().get("current_week")
    lines, risks = headline(rows, deps)
    meta = {"as_of": as_of, "week": week, "max_rows": args.max_rows, "headline": lines, "risks": risks,
            "notes": notes(rows)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(rows, deps, parity, meta))
    print(f"wrote {args.out} ({len(rows)} settings, {len(deps)} departures)", file=sys.stderr)
    if args.json:
        args.json.write_text(json.dumps({"rows": rows, "departures": deps, "parity": parity}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
