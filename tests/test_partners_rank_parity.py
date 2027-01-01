"""JEG-1560: partners.html answers "who are the best trading partners to explore?" with one ranking.

What we guard, at 3 scorings x 10/12 teams x superflex off/on (12 settings), with the seeded league of
tests.test_team_engine_parity, against an independent read in the same browser (TradeValueCurveControls rows and
TradeValueFinder.lineupValue / withChartAverage / matchNames, the published tier rules recomputed here, not through
DDF.league):
- the page's partner order equals the metric in docs/claude-log/2026-11-07-jeg1560-partners-ranking.md
  (sum over QB/RB/WR/TE, only where one side is Strong >= 1.10 and the other Weak < 0.90, of min(surplus, need) on the
  position ratios, both ways; ties by
  DDF Value / Analyst charts on starters, not judged last, then league order);
- each partner's reason names exactly the get / give positions of that metric, biggest first;
- the top 3 (with a positive score) carry "Best match"; my team and waivers are never listed or ranked.
- each partner's DDF.league.partnerRank() score equals that metric (JEG-1644).
Drift: the same check fails when ddf-league.js is served with the give side of the metric halved: on the scores
everywhere, and on the page order in a case the halved metric must reorder, and there the page order must equal the halved\ncalculation's order (JEG-1650), not merely differ. Whether halving reorders the seeded league
depends on the week's values (Week 10's rebuild of 2026-11-15 left all 12 settings in the same order, JEG-1644), so
drift_case() picks that case from the values served, over every team as "me", and fails loudly if none exists.
Render: with a league the top partner and its reason show; without one the empty state (path to connect.html) shows.
Copy: no "Player pool", no bare "Market", no demo/sample/mock/illustrative labels, no "choose"/"set up", and the old
"DDF edge" / "premium" labels are gone.
"""
from __future__ import annotations

import re
import unittest

from tests import _render_env
from tests._dist_server import DIST, serve
from tests.test_team_engine_parity import APPLY, READY, SETTINGS, _browser, _open, seeded_league

ORACLE = r"""(league) => {
  const F = window.TradeValueFinder, C = window.TradeValueCurveControls;
  const POS = ['QB', 'RB', 'WR', 'TE'], SLOTS = ['QB', 'RB', 'WR', 'TE', 'FLEX', 'SUPERFLEX'];
  const rows = C.getAllRows().filter(r => POS.includes(r.pos));
  const byKey = new Map(rows.map(r => [String(r.player_key), r]));
  const shape = C.getRosterShape();
  // JEG-1393 decision 4: a chart's fill-in estimate (row.estimated[k]) counts as 0 on the Analyst charts and Live market
  // (Jeremy, 2026-11-08: "No price is an implied 0").
  const CH = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc'];
  const listed = got => got.map(r => { const est = r.estimated || {}; if (!CH.some(k => est[k])) return r;
    const v = {...r.values}; CH.forEach(k => { if (est[k]) v[k] = 0; }); return {...r, values: v}; });
  // complete = every DDF starter has a value on that chart (a bench player without one adds nothing)
  const onChart = (t, rows, key) => t.L.starters.every(r => { const x = rows[t.rows.indexOf(r)]; return typeof x.values[key] === 'number' && isFinite(x.values[key]); });
  // JEG-1862 (Jeremy 2026-11-18, option A): the current analyst charts, none below two of three.
  const info = C.getSourceInfo();
  const on = ['cbs', 'usatoday', 'fantasypros'].filter(k => info.some(x => x.key === k && x.available));
  const current = on.length >= 2 ? on : [];
  const teams = league.teams.map((t, i) => {
    const got = [];
    t.players.forEach(e => {
      let r = e.key ? byKey.get(String(e.key)) : null;
      if (!r && e.name) r = F.matchNames([{name: e.name, pos: e.pos || ''}], rows).matched[0] || null;
      if (r && !got.includes(r)) got.push(r);
    });
    const L = F.lineupValue(got, shape, 'ddf_value');
    const chart = F.withChartAverage(listed(got), current);
    const A = F.lineupValue(chart, shape, F.MARKET_KEY);
    return {i, name: t.name, rows: got, chart, L, A};
  }).filter(t => t.rows.length);
  const med = vals => { const s = vals.slice().sort((a, b) => a - b), m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null; };
  const medians = {};
  SLOTS.forEach(p => { medians[p] = []; for (let k = 0; k < (shape[p] || 0); k++) { const v = teams.map(t => t.L.slots[p][k]).filter(Boolean).map(r => r.values.ddf_value); medians[p].push(v.length ? med(v) : null); } });
  const ratio = (t, p) => {
    let score = 0, ms = 0;
    medians[p].forEach((m, k) => { if (m === null) return; const r = t.L.slots[p][k]; const v = r ? r.values.ddf_value : 0; score += Math.min(v, 1.25 * m); ms += m; });
    return ms > 0 ? score / ms : null;
  };
  const mine = teams.find(t => t.i === league.me);
  const out = teams.filter(t => t !== mine).map(t => {
    let score = 0; const get = [], give = [];
    POS.forEach(p => {
      const m = ratio(mine, p), r = ratio(t, p);
      if (m === null || r === null) return;
      const g = r >= 1.10 && m < 0.90 ? Math.min(r - 1, 1 - m) : 0, v = m >= 1.10 && r < 0.90 ? Math.min(m - 1, 1 - r) : 0;
      if (g > 0) get.push([p, g]);
      if (v > 0) give.push([p, v]);
      score += g + v;
    });
    const big = (a, b) => b[1] - a[1] || POS.indexOf(a[0]) - POS.indexOf(b[0]);
    const an = t.A.starterValue, d = t.L.starterValue;
    const ra = onChart(t, t.chart, F.MARKET_KEY) && an > 0 ? d / an : null;
    return {i: t.i, name: t.name, score, ra, get: get.sort(big).map(x => x[0]), give: give.sort(big).map(x => x[0])};
  });
  out.sort((a, b) => (a.score !== b.score ? b.score - a.score : 0)
    || (a.ra === b.ra ? 0 : a.ra === null ? 1 : b.ra === null ? -1 : b.ra - a.ra) || a.i - b.i);
  const nTop = Math.min(3, out.filter(t => t.score > 0).length);
  return out.map((t, k) => ({name: t.name, score: t.score, get: t.get.join(' '), give: t.give.join(' '), best: k < nTop}));
}"""

READ = r"""() => [...document.querySelectorAll('#team-list .pt-row')].map(r => ({
  name: r.querySelector('.tn').textContent.trim(), rank: Number(r.dataset.rank), get: r.dataset.get, give: r.dataset.give,
  best: !!r.querySelector('.badge') && r.querySelector('.badge').textContent.trim() === 'Best match',
  why: r.querySelector('.why').textContent.trim(), waivers: r.hasAttribute('data-waivers')}))"""


ENGINE_SCORES = "() => DDF.league.partnerRank().map(r => ({name: r.name, score: r.score}))"
DRIFT_NEEDLE, DRIFT_MUTANT = "score += g + v;", "score += g + 0.5 * v;"
DRIFTED_ORACLE = ORACLE.replace(DRIFT_NEEDLE, DRIFT_MUTANT)
assert DRIFTED_ORACLE != ORACLE


def rotated_league(k: int) -> dict:
    """The seeded league with team k's roster as My Squad (and every other roster shifted along with it)."""
    league = seeded_league()
    players = [t["players"] for t in league["teams"]]
    for i, t in enumerate(league["teams"]):
        t["players"] = players[(i + k) % len(players)]
    return league


def reason_positions(why: str) -> tuple[str, str]:
    """The get / give positions a reason line names ("You could get RB and WR and give QB." ...)."""
    def names(phrase: str | None) -> str:
        return " ".join(re.findall(r"\b(QB|RB|WR|TE)\b", phrase or ""))
    first = why.split(".")[0]
    get = re.search(r"get ((?:QB|RB|WR|TE)(?:(?:, | and )(?:QB|RB|WR|TE))*)", first)
    give = re.search(r"give ((?:QB|RB|WR|TE)(?:(?:, | and )(?:QB|RB|WR|TE))*)", first)
    return names(get and get.group(1)), names(give and give.group(1))


def run_rank(overrides=None, settings=None, league=None, oracle=ORACLE) -> list[str]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
    if not all((DIST / p).exists() for p in ("partners.html", "ddf-league.js")):
        raise _render_env.unavailable("dist partners page is not built")
    league = league or seeded_league()
    errors: list[str] = []
    with serve(DIST, overrides) as base, sync_playwright() as pw:
        browser = _browser(pw)
        try:
            page, page_errors = _open(browser, base, "partners.html", league)
            page.wait_for_function(READY, timeout=30000)
            for scoring, teams, sf in settings or SETTINGS:
                label = f"{scoring}/{teams}/{'sf' if sf else 'no-sf'}"
                page.evaluate(APPLY, [scoring, teams, sf])
                want = page.evaluate(oracle, league)
                got = page.evaluate(READ)
                scores = {s["name"]: s["score"] for s in page.evaluate(ENGINE_SCORES)}
                for w in want:
                    s = scores.get(w["name"])
                    if s is None or abs(s - w["score"]) > 1e-9:
                        errors.append(f"{label}: {w['name']} score engine={s} metric={w['score']}")
                if [g["name"] for g in got] != [w["name"] for w in want]:
                    errors.append(f"{label}: order page={[g['name'] for g in got]} engine={[w['name'] for w in want]}")
                if [g["rank"] for g in got] != list(range(1, len(got) + 1)):
                    errors.append(f"{label}: ranks {[g['rank'] for g in got]}")
                for g, w in zip(got, want):
                    if (g["get"], g["give"], g["best"]) != (w["get"], w["give"], w["best"]):
                        errors.append(f"{label}: {g['name']} page get/give/best={g['get'], g['give'], g['best']} engine={w['get'], w['give'], w['best']}")
                    if reason_positions(g["why"]) != (g["get"], g["give"]):
                        errors.append(f"{label}: {g['name']} reason {g['why']!r} does not name get={g['get']!r} give={g['give']!r}")
                if any(g["name"] == "My Squad" or g["waivers"] for g in got):
                    errors.append(f"{label}: my team or waivers ranked as a partner")
                if not any(w["best"] for w in want):
                    errors.append(f"{label}: seeded league has no positive fit (test league too flat)")
            errors.extend(f"page error {e}" for e in page_errors)
            page.close()
        finally:
            browser.close()
    return errors


def drift_case() -> tuple[int, tuple]:
    """(k, setting): the first setting and seeded rotation where the halved-give metric orders partners differently.

    The oracle with the same mutation predicts it, so the order check has a premise that holds on the values served
    rather than on one week's values (JEG-1644). No such case among 12 rotations x 12 settings fails the test.
    """
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
    leagues = [rotated_league(k) for k in range(12)]
    with serve(DIST) as base, sync_playwright() as pw:
        browser = _browser(pw)
        try:
            page, _ = _open(browser, base, "partners.html", leagues[0])
            page.wait_for_function(READY, timeout=30000)
            for setting in SETTINGS:
                page.evaluate(APPLY, list(setting))
                for k, league in enumerate(leagues):
                    names = [[w["name"] for w in page.evaluate(o, league)] for o in (ORACLE, DRIFTED_ORACLE)]
                    if names[0] != names[1]:
                        return k, setting
        finally:
            browser.close()
    raise AssertionError("drift premise: halving the give side reorders no seeded rotation in any setting; "
                         "the order check cannot see this drift on these values (JEG-1644)")


VISIBLE_TEXT = r"""() => {
  document.querySelectorAll('details').forEach(d => { d.open = true; });
  const body = document.body.cloneNode(true);
  body.querySelectorAll('script, style').forEach(n => n.remove());
  const attrs = [...document.querySelectorAll('[aria-label], [title], [data-next-label], [data-disabled-reason]')]
    .flatMap(n => ['aria-label', 'title', 'data-next-label', 'data-disabled-reason'].map(a => n.getAttribute(a) || ''));
  return [document.title, body.textContent, ...attrs].join('\n');
}"""
BANNED = [r"player pool", r"(?<!Live )\bMarket\b", r"\bdemo\b", r"\bsample\b", r"\bmock", r"illustrative", r"wireframe",
          r"\bchoose\b", r"\bset up\b", r"DDF edge", r"premium"]


class PartnersRankParityTest(unittest.TestCase):
    def test_rank_and_reasons_match_engine_at_12_settings(self):
        errors = run_rank()
        self.assertEqual(errors, [], "\n".join(errors[:20]))

    def test_guard_fails_when_metric_drifts(self):
        path = DIST / "ddf-league.js"
        if not path.exists():
            raise _render_env.unavailable("dist/ddf-league.js not built")
        src = path.read_text()
        self.assertIn(DRIFT_NEEDLE, src)
        drifted = {"ddf-league.js": src.replace(DRIFT_NEEDLE, DRIFT_MUTANT).encode()}
        errors = run_rank(drifted)
        self.assertTrue(any(" score " in e for e in errors), f"metric drift not caught on scores: {errors[:5]}")
        k, setting = drift_case()
        case = dict(settings=[setting], league=rotated_league(k))
        where = f"team {k} as me, {setting}"
        errors = run_rank(drifted, **case)
        self.assertTrue(any(" order " in e for e in errors),
                        f"metric drift not caught on the page order ({where}): {errors[:5]}")
        # JEG-1650: the order must be the halved calculation's, so an unrelated reorder cannot pass this test.
        halved = [e for e in run_rank(drifted, oracle=DRIFTED_ORACLE, **case) if " order " in e]
        self.assertEqual(halved, [], f"page order is not the halved metric's order ({where}): {halved[:5]}")

    def _pages(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as exc:  # noqa: BLE001
            raise _render_env.unavailable(f"Playwright not available: {exc}") from exc
        if not (DIST / "partners.html").exists():
            raise _render_env.unavailable("dist partners page is not built")
        return sync_playwright

    def test_render_with_and_without_league(self):
        sync_playwright = self._pages()
        with serve(DIST) as base, sync_playwright() as pw:
            browser = _browser(pw)
            try:
                page, errors = _open(browser, base, "partners.html", seeded_league())
                page.wait_for_function(READY, timeout=30000)
                page.wait_for_selector("#team-list .pt-row", timeout=10000)
                first = page.locator("#team-list .pt-row").first
                self.assertTrue(first.locator(".tn").is_visible())
                self.assertEqual(first.locator(".badge").inner_text().strip(), "Best match")
                why = first.locator(".why")
                self.assertTrue(why.is_visible())
                self.assertRegex(why.inner_text(), r"You could (get|give) (QB|RB|WR|TE)")
                self.assertTrue(page.locator("main h1").inner_text().startswith("Who are the best trading partners"))
                self.assertFalse(page.locator("#no-league").is_visible())
                self.assertEqual(errors, [])
                page.close()

                page, errors = _open(browser, base, "partners.html", None)
                page.wait_for_function("() => window.DDF && DDF.league && DDF.league.ready", timeout=30000)
                page.evaluate("() => DDF.league.ready")
                page.wait_for_selector("#no-league", state="visible", timeout=10000)
                self.assertEqual(page.locator("#team-list .pt-row").count(), 0)
                self.assertEqual(page.locator("#no-league a[href='connect.html']").count(), 1)
                self.assertEqual(errors, [])
                page.close()
            finally:
                browser.close()

    def test_banned_words(self):
        sync_playwright = self._pages()
        with serve(DIST) as base, sync_playwright() as pw:
            browser = _browser(pw)
            try:
                for league in (seeded_league(), None):
                    page, _ = _open(browser, base, "partners.html", league)
                    page.wait_for_function("() => window.DDF && DDF.league && DDF.league.ready", timeout=30000)
                    page.evaluate("() => DDF.league.ready")
                    text = page.evaluate(VISIBLE_TEXT)
                    hits = [b for b in BANNED if re.search(b, text, re.I if b[0] != "(" else 0)]
                    self.assertEqual(hits, [], f"banned words on partners.html ({'league' if league else 'no league'}): {hits}")
                    page.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
