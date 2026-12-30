"""JEG-1558 part 2: the team page's opportunity read matches the engine, and reads cleanly at 1440 and 390.

Seeded synthetic league (tests.test_team_engine_parity.seeded_league: a snake draft of the frozen player table, no real
league). At 3 settings the oracle recomputes, in the same browser and without ddf-opportunity.js:
- worth = TradeValueWaivers.netOf(lineupValue(my rows)) (starters in full, bench weighted);
- the best natural-fit trade = max tradeFit us.net over DDF.find.searchPartner (find.html defaults) against every other
  team (never waivers), counted only above its tau; the best pickup = max totalDelta of DDF.find.pickups on the league's
  available players, counted only above its tau;
- the tier from the published rule (3 / 6 / 10% of worth), recomputed here in Python.
The page must show that tier (data-tier), the percent truncated to one decimal, the waivers line exactly when no pickup
beats its floor, and no banned reader text. R4-CX-02: the "How this is sized" (i) prints the percent's denominator
(starters in full + bench × bench weight), its per-position breakdown and the bench weights, all equal to the oracle, and
gain ÷ denominator reproduces the percent. Phone and desktop: no horizontal overflow, the block is visible.
Discrimination: test_guard_fails_on_shifted_threshold serves ddf-opportunity.js with one tier line moved just above a
percent the page shows today, so the page must show a different tier. JEG-1609: the fixed mutant (big 10 -> 11%) only
bit while some setting landed in [10, 11)%, which the 2026-11-09 data bake (daeeb2164) ended.
"""
from __future__ import annotations

import math
import re
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import route_pinned_weeks
from tests.test_team_engine_parity import APPLY, READY, seed_script, seeded_league

SETTINGS = [("half_ppr", 12, False), ("ppr", 10, True), ("standard", 12, False)]

ORACLE = r"""() => {
  const W = window.TradeValueWaivers, F = window.TradeValueFinder, cur = DDF.league.current(), mine = DDF.league.myTeam();
  const ctx = DDF.find.context(), rows = DDF.find.rowsOf(mine);
  const worth = W.netOf(F.lineupValue(rows, ctx.shape, 'ddf_value'), 'ddf_value', ctx.weights);
  let trade = 0, tradeRaw = null, partnersChecked = 0;
  const skip = new Set(DDF.league.skipped()), held = new Set(DDF.league.held().map(String));
  cur.teams.forEach(t => {
    if (t.index === mine.index || skip.has(t.name)) return;
    const theirs = DDF.find.rowsOf(t);
    if (!theirs.length) return;
    partnersChecked++;
    DDF.find.searchPartner(ctx, rows, theirs, {your: 'DDF', their: 'Market', sizes: [1, 2], held}).trades.forEach(tr => {
      if (tr.give.some(r => held.has(String(r.player_key)))) throw new Error('held player offered');
      if (tr.cls !== 'natural') return;
      if (tradeRaw === null || tr.fit.us.net > tradeRaw) tradeRaw = tr.fit.us.net;
      if (tr.fit.us.net > tr.fit.us.tau && tr.fit.us.net > trade) trade = tr.fit.us.net;
    });
  });
  const cand = cur.waivers.map(r => ({key: r.key, name: r.n, pos: r.pos, team: r.team}));
  const pk = DDF.find.pickups(ctx, DDF.find.entriesOf(mine), cand, 'DDF');
  let waiver = 0, waiverRaw = null;
  pk.results.forEach(r => {
    if (r.totalDelta === null) return;
    if (waiverRaw === null || r.totalDelta > waiverRaw) waiverRaw = r.totalDelta;
    if (r.totalDelta > r.tau && r.totalDelta > waiver) waiver = r.totalDelta;
  });
  const L = F.lineupValue(rows, ctx.shape, 'ddf_value');
  const benchWeights = Object.fromEntries(['QB', 'RB', 'WR', 'TE'].map(p => [p, F.benchWeight(ctx.weights || {}, p)]));
  return {worth, trade, tradeRaw, waiver, waiverRaw, partnersChecked, candidates: cand.length, held: held.size,
    starters: L.starterValue, rosterShown: document.getElementById('val-roster').textContent, benchWeights};
}"""

READ = r"""async () => {
  const t0 = Date.now();
  while (!document.querySelector('#opp-tier[data-tier]') && Date.now() - t0 < 60000) await new Promise(r => setTimeout(r, 100));
  const box = document.getElementById('opportunity'), r = box.getBoundingClientRect();
  return {tier: document.getElementById('opp-tier').dataset.tier || null, headline: document.getElementById('opp-tier').textContent,
    line: document.getElementById('opp-line').textContent, look: document.getElementById('opp-look').hidden ? null : document.getElementById('opp-look').textContent,
    waivers: document.getElementById('opp-waivers').hidden ? null : document.getElementById('opp-waivers').textContent,
    visible: !box.hidden && r.width > 0 && r.height > 0, overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    text: box.innerText, denom: document.getElementById('opp-denom').textContent, caveat: (document.querySelector('[data-ddf-caveats="assessment"] .ddf-caveats__slot') || {}).textContent || ''};
}"""

RESET = "() => { const t = document.getElementById('opp-tier'); t.removeAttribute('data-tier'); }"
BANNED = [re.compile(r"(^|[\s(])-\d"), re.compile(r"(^|[\s(])[+−-]0\.0(?!\d)"), re.compile(r"\bFA\b"), re.compile(r"\bW\d{1,2}\b"),
          re.compile(r"\bguarantee|\bwill accept|\bdefinitely\b|\bdemo\b|\bsample\b", re.I), re.compile(r"\bMarket\b")]


def tier_of(pct: float) -> str:
    return "big" if pct >= 10 else "medium" if pct >= 6 else "marginal" if pct >= 3 else "none"


def shown(pct: float) -> str:
    return f"{math.floor(pct * 10 + 1e-9) / 10:.1f}%"


def ratio_rounding_bound(gain: float, total: float) -> float:
    """Most that 100 x gain ÷ total, both shown to 2 dp, can differ from the shown percent (2 dp).

    JEG-1583: the old bar, 0.006, was below this, so an exact percent failed on some data
    (2026-11-08, half PPR/12: 16.82 ÷ 178.44 x 100 = 9.4261 against a shown 9.42%).
    """
    low = total - 0.005
    return 0.005 + 100 * 0.005 * (1 / low + (gain + 0.005) / (low * low)) + 1e-9


NUM = r"(\d+\.\d+)"
DENOM = re.compile(r"counted this way: " + NUM + r" = your starters " + NUM + r" in full \+ your bench " + NUM + r" at its bench weights")
PART = re.compile(r"\b(QB|RB|WR|TE) " + NUM + r" × " + NUM + r"% = " + NUM)
RATIO = re.compile(NUM + r" ÷ " + NUM + r" × 100 = " + NUM + r"%, shown as " + NUM + r"%")


def denom_errors(text: str, want: dict, gain: float) -> list[str]:
    """R4-CX-02: the (i) shows the percent's denominator, its breakdown and the bench weights, and they recompute."""
    m = DENOM.search(text or "")
    if not m:
        return [f"best-move (i) lacks the denominator: {text[:160]!r}"]
    total, starters, bench = map(float, m.groups())
    out = []
    if abs(total - want["worth"]) > 0.006 or abs(starters - want["starters"]) > 0.006:
        out.append(f"denominator {total}/{starters} vs engine worth {want['worth']:.4f} / starters {want['starters']:.4f}")
    if abs(starters + bench - total) > 0.011:
        out.append(f"starters {starters} + bench {bench} != {total}")
    parts = PART.findall(text.split("Bench weights at these settings")[0])
    if abs(sum(float(x[3]) for x in parts) - bench) > 0.006 * max(1, len(parts)):
        out.append(f"bench parts {parts} do not sum to {bench}")
    for pos, value, weight, product in parts:
        if abs(float(value) * float(weight) / 100 - float(product)) > 0.006 + float(value) * 0.00005:
            out.append(f"{pos} {value} × {weight}% != {product}")
        if abs(float(weight) / 100 - want["benchWeights"][pos]) > 0.00005:
            out.append(f"{pos} bench weight {weight}% vs engine {want['benchWeights'][pos]:.5f}")
    for pos, w in want["benchWeights"].items():
        if f"{pos} {w * 100:.2f}%" not in text:
            out.append(f"bench weight {pos} {w * 100:.2f}% not listed")
    if f"“Your roster” total above ({want['rosterShown']}) counts every player in full" not in text:
        out.append("the (i) does not say the Your roster total counts every player in full")
    r = RATIO.search(text)
    if gain > 0:
        if not r:
            out.append(f"no gain ÷ denominator line: {text[-160:]!r}")
        else:
            g, d, pct, shown_pct = map(float, r.groups())
            if abs(100 * g / d - pct) > ratio_rounding_bound(g, d) or abs(g - gain) > 0.006 or shown(100 * gain / want["worth"]) != f"{shown_pct:.1f}%":
                out.append(f"{g} ÷ {d} = {pct}% shown {shown_pct}% does not recompute")
    elif r:
        out.append("a ratio line with no counted gain")
    return out


def run(overrides=None, settings=None, widths=(1440,), me=0, exclude=False, observed=None) -> list[str]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
    if not all((DIST / p).exists() for p in ("team.html", "ddf-opportunity.js", "find-engine.js")):
        raise _render_env.unavailable("dist workspace pages are not built")
    league, errors = seeded_league(), []
    league["me"] = me
    with serve(DIST, overrides) as base, sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
        try:
            for width in widths:
                page = browser.new_page(viewport={"width": width, "height": 900 if width > 500 else 844})
                page_errors: list[str] = []
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.route(lambda u: not u.startswith(base), lambda route: route.abort())
                route_pinned_weeks(page, DIST)   # a source on last week leaves the fit unjudged (tests/_served_weeks.py)
                page.add_init_script(seed_script(league))
                page.goto(f"{base}/team.html", wait_until="networkidle", timeout=60000)
                page.wait_for_function(READY, timeout=30000)
                if exclude:  # skip two teams and hold my two best players, as Trading Partners / Pick players would
                    page.evaluate("""() => { const c = DDF.league.current(), me = DDF.league.myTeam();
                      DDF.league.setSkipped(c.teams.filter(t => t.index !== me.index).slice(0, 2).map(t => t.name));
                      DDF.league.setHeld(DDF.find.rowsOf(me).slice().sort((a, b) => b.values.ddf_value - a.values.ddf_value).slice(0, 2).map(r => String(r.player_key))); }""")
                for scoring, teams, sf in settings or SETTINGS:
                    label = f"{width} {scoring}/{teams}/{'sf' if sf else 'no-sf'}"
                    page.evaluate(RESET)
                    page.evaluate(APPLY, [scoring, teams, sf])
                    got = page.evaluate(READ)
                    want = page.evaluate(ORACLE)
                    if want["partnersChecked"] < 1:
                        errors.append(f"{label}: oracle checked no partners")
                    gain = max(want["trade"], want["waiver"])
                    pct = 100 * gain / want["worth"]
                    tier = tier_of(pct) if gain > 0 else "none"
                    if observed is not None and gain > 0:
                        observed.append((label, pct))
                    if got["tier"] != tier:
                        errors.append(f"{label}: tier page={got['tier']} engine={tier} (gain {gain:.2f} of {want['worth']:.2f})")
                    if tier != "none" and shown(pct) not in got["line"]:
                        errors.append(f"{label}: line {got['line']!r} lacks {shown(pct)}")
                    nothing = "nothing available beats your bench" in (got["waivers"] or "")
                    if nothing != (want["waiverRaw"] is None or want["waiverRaw"] <= 0.05):
                        errors.append(f"{label}: waivers line {got['waivers']!r} with best pickup {want['waiverRaw']}")
                    if want["waiver"] <= 0 and got["waivers"] is None:
                        errors.append(f"{label}: no waivers line although no pickup beats its floor")
                    if tier == "none" and gain > 0 and "too small" not in got["line"]:
                        errors.append(f"{label}: a counted gain under 3% must say so: {got['line']!r}")
                    if exclude and "left out" not in got["line"]:
                        errors.append(f"{label}: skipped teams / held players not disclosed")
                    if "one week of three" not in got["caveat"]:
                        errors.append(f"{label}: best-move caveat missing from the caveats note: {got['caveat']!r}")
                    errors.extend(f"{label}: {e}" for e in denom_errors(got["denom"], want, gain))
                    if not got["visible"] or got["overflow"]:
                        errors.append(f"{label}: visible={got['visible']} overflow={got['overflow']}")
                    for rx in BANNED:
                        m = rx.search(got["text"])
                        if m:
                            errors.append(f"{label}: banned reader text {m.group(0)!r} in {got['text'][:200]!r}")
                errors.extend(f"{width}: page error {e}" for e in page_errors)
                page.close()
        finally:
            browser.close()
    return errors


class TeamOpportunityRenderTest(unittest.TestCase):
    def test_matches_engine_at_desktop_and_phone(self):
        errors = run(widths=(1440, 390)) + run(me=6) + run(me=11) + run(me=11, exclude=True, widths=(390,))
        self.assertEqual(errors, [], "\n".join(errors[:20]))

    def test_guard_fails_on_shifted_threshold(self):
        src = (DIST / "ddf-opportunity.js").read_text() if (DIST / "ddf-opportunity.js").exists() else None
        if src is None:
            raise _render_env.unavailable("dist workspace pages are not built")
        observed: list = []
        baseline = run(observed=observed)
        self.assertEqual(baseline, [], "\n".join(baseline[:20]))
        # JEG-1609: move the line of the highest shown tier to the next whole percent above that case's percent, so
        # the mutant changes the tier on whatever data is synced (a fixed 10 -> 11% move needs a case in [10, 11)%).
        tiered = [(label, pct) for label, pct in observed if tier_of(pct) != "none"]
        self.assertTrue(tiered, f"no setting has a tiered percent to move a line across: {observed}")
        label, pct = max(tiered, key=lambda case: case[1])
        line = {"big": 10, "medium": 6, "marginal": 3}[tier_of(pct)]
        mutant = '{id: "%s", min: %d}' % (tier_of(pct), math.floor(pct) + 1)
        bad = src.replace('{id: "%s", min: %d}' % (tier_of(pct), line), mutant)
        self.assertNotEqual(bad, src)
        errors = run({"ddf-opportunity.js": bad.encode()})
        self.assertTrue(any(e.startswith(f"{label}: tier page=") for e in errors),
                        f"the check passes with the {tier_of(pct)} line moved to {mutant} ({label} at {pct:.2f}%): {errors[:5]}")

PATCH_BASIS = r"""(basis) => {
  if (!DDF.engine._origMeta) DDF.engine._origMeta = DDF.engine.meta;
  const orig = DDF.engine._origMeta;
  DDF.engine.meta = function() {
    const m = (typeof orig === 'function' ? orig.apply(this, arguments) : {}) || {};
    return Object.assign({}, m, {ddfBasis: basis});
  };
  document.getElementById('opp-tier').removeAttribute('data-tier');
  const s = DDF.engine.settings();
  DDF.engine.apply({scoring: s.scoring, teams: s.teams, superflex: s.superflex});
}"""

READ_NOTE = r"""async () => {
  const t0 = Date.now();
  while (!document.querySelector('#opp-tier[data-tier]') && Date.now() - t0 < 30000) await new Promise(r => setTimeout(r, 100));
  const el = document.getElementById('opp-trade-note');
  if (!el) return {missing: true};
  return {hidden: el.hidden, text: el.textContent,
          overflow: document.documentElement.scrollWidth > window.innerWidth + 1};
}"""


class TeamTradeNoteRenderTest(unittest.TestCase):
    """JEG-2195: 'Your best move' card shows a note when fewer than two trade charts are current."""

    def _run_note_test(self, widths=(1440, 390)):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        if not all((DIST / p).exists() for p in ("team.html", "ddf-opportunity.js", "find-engine.js")):
            raise _render_env.unavailable("dist workspace pages are not built")
        league = seeded_league()
        league["me"] = 0
        errors: list[str] = []
        with serve(DIST) as base, sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(args=_render_env.HERMETIC_ARGS, executable_path=_render_env.chromium_executable())
            except Exception as exc:  # noqa: BLE001
                raise _render_env.unavailable(f"Chromium not available: {exc}") from exc
            try:
                for width in widths:
                    page = browser.new_page(viewport={"width": width, "height": 900 if width > 500 else 844})
                    page_errors: list[str] = []
                    page.on("pageerror", lambda e: page_errors.append(str(e)))
                    page.route(lambda u: not u.startswith(base), lambda route: route.abort())
                    route_pinned_weeks(page, DIST)
                    page.add_init_script(seed_script(league))
                    page.goto(f"{base}/team.html", wait_until="networkidle", timeout=60000)
                    page.wait_for_function(READY, timeout=30000)
                    page.evaluate(APPLY, ["half_ppr", 12, False])
                    page.wait_for_function("() => !!document.querySelector('#opp-tier[data-tier]')", timeout=30000)

                    # --- element must exist (fails on old code) ---
                    probe = page.evaluate("() => { const el = document.getElementById('opp-trade-note'); return el ? 'found' : 'missing'; }")
                    if probe == "missing":
                        errors.append(f"{width}: opp-trade-note element not in DOM")
                        page.close()
                        continue

                    # --- note hidden with charts basis (explicitly patched) ---
                    page.evaluate(PATCH_BASIS, "charts")
                    page.wait_for_function("() => !!document.querySelector('#opp-tier[data-tier]')", timeout=30000)
                    got_charts = page.evaluate(READ_NOTE)
                    if got_charts.get("missing"):
                        errors.append(f"{width} charts-basis: opp-trade-note missing after re-render")
                    elif not got_charts["hidden"]:
                        errors.append(f"{width} charts-basis: note visible when ddfBasis is 'charts': {got_charts['text']!r}")

                    # --- note shown with projections basis ---
                    page.evaluate(PATCH_BASIS, "projections")
                    page.wait_for_function("() => !!document.querySelector('#opp-tier[data-tier]')", timeout=30000)
                    got_proj = page.evaluate(READ_NOTE)
                    if got_proj.get("missing"):
                        errors.append(f"{width} projections-basis: opp-trade-note missing after re-render")
                    elif got_proj["hidden"]:
                        errors.append(f"{width} projections-basis: note hidden when ddfBasis is 'projections'")
                    elif "fewer than two trade charts" not in got_proj["text"]:
                        errors.append(f"{width} projections-basis: note text wrong: {got_proj['text']!r}")
                    if not got_proj.get("missing") and got_proj.get("overflow"):
                        errors.append(f"{width} projections-basis: horizontal overflow at {width}px with note visible")

                    errors.extend(f"{width}: page error {e}" for e in page_errors)
                    page.close()
            finally:
                browser.close()
        return errors

    def test_note_shown_fewer_than_two_charts_hidden_with_two_no_overflow(self):
        errors = self._run_note_test(widths=(1440, 390))
        self.assertEqual(errors, [], "\n".join(errors[:20]))


if __name__ == "__main__":
    unittest.main()
