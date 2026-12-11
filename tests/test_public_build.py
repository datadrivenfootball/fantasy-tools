"""JEG-1908: the public page build (pipelines/build_public_site.py; spec docs/public-build-spec.md section 8, lane C1).

No browser. Self-contained checks (always run):
- fences are balanced and never nested in every live page source (app/next, app/v2), and the fence parser rejects
  seeded bad variants (unbalanced, nested, a stray fence word);
- the string table: a count that differs from its pin fails, a changed private block fails;
- the manifest: pending pages do not ship, nothing shipped is also dropped, Markdown ships only sha-pinned.

Checks on a real build (need a built dist/; skipped without one unless PUBLIC_BUILD_REQUIRED=1):
- every string-table entry matches its pinned counts on today's live source;
- build() into a temp folder (one grid cell, no cache) twice: identical trees (idempotent);
- dist/ is byte-identical before and after build();
- the file allowlist holds; no engine marker, engine globals or data islands; relative links only, and every local
  link or script resolves to a shipped file or a later lane's page; placeholders rendered; noindex on every page and
  in _headers;
- the source-name scan (tools/public_preview_denycheck.py) finds nothing outside the files a later lane still owns;
- the Market Consensus notice (Jeremy, 2026-12-11) from grid.json is on every page that shows Market Consensus;
- Find and Build offer DDF and Market Consensus only, with no chart picker, chart counts or per-source column;
- the public league path (ddf-league.js) ranks partners on Market Consensus, with no per-chart sides (node, stub rows).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))
import build_public_site as bps  # noqa: E402

DIST = ROOT / "dist"
REQUIRED = os.environ.get("PUBLIC_BUILD_REQUIRED") == "1"
CELL = "ppr-12-sf0-q1w2f1-b7"
# Pages that show Market Consensus (Values: Rank by, series, table, card; Learn: the glossary term; Find and Build:
# the valuation pickers; Team: Where to look; Explore: the premium strategy).
NOTICE_PAGES = ("values.html", "learn.html", "find.html", "build.html", "team.html", "explore.html")


# The public league path (ddf-league.js public fences) on stub engine rows: 4 teams, Team 1 Market Consensus at 0.8 x DDF,
# Team 2 at 1.25 x DDF, Team 3 missing one starter's Market Consensus value. Prints one JSON line.
LEAGUE_HARNESS = r"""const fs = require("fs"), vm = require("vm"), path = require("path");
const out = process.argv[process.argv.length - 1];
const store = () => { const m = new Map(); return {getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k)}; };
const ctx = {console, Map, Set, Promise, JSON, Math, Object, Array, Number, String, Boolean, isFinite, setTimeout, clearTimeout};
ctx.window = ctx; ctx.globalThis = ctx; ctx.localStorage = store(); ctx.sessionStorage = store();
ctx.addEventListener = () => {}; ctx.document = {addEventListener: () => {}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], readyState: "loading"}; ctx.location = {href: "http://x/", hash: "", search: ""};
vm.createContext(ctx);
const POS = ["QB", "RB", "RB", "WR", "WR", "TE", "RB", "WR"];
const recs = [];
for (let t = 0; t < 4; t++) POS.forEach((pos, i) => {
  const key = `p${t}_${i}`, ddf = 40 - 3 * i + 4 * t, perceived = t === 3 && i === 0 ? null : ddf * (t === 1 ? 0.8 : t === 2 ? 1.25 : 1);
  recs.push({key, name: `Player ${t} ${i}`, pos, ddf, perceived, row: {player_key: key, name: `Player ${t} ${i}`, pos, values: {ddf_value: ddf, perceived}}});
});
const byKey = new Map(recs.map(r => [r.key, r]));
const shape = {QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, BENCH: 5, K: 0, DST: 0};
ctx.DDF = {engine: {ready: Promise.resolve(), players: () => recs, player: k => byKey.get(String(k)) || null, settings: () => ({scoring: "ppr", teams: 4, roster: shape}),
  on: () => () => {}, apply: () => {}, applyVisit: () => {}}, state: {get: (k, d) => d, set: () => {}}};
ctx.localStorage.setItem("ddf.v2.workspaces", JSON.stringify({v: 1, activeId: "w", workspaces: [{id: "w", name: "L", myTeamId: "t0",
  teams: [0, 1, 2, 3].map(t => ({id: "t" + t, name: "Team " + t, entries: POS.map((_, i) => ({key: `p${t}_${i}`}))}))}]}));
for (const f of ["v2/finder.js", "v2/team-summary.js", "ddf-league.js"]) { try { vm.runInContext(fs.readFileSync(path.join(out, f), "utf8"), ctx, {filename: f}); } catch (e) { console.error("LOAD " + f + ": " + e.message); process.exit(1); } }
ctx.DDF.league.ready.then(() => {
  const lg = ctx.DDF.league;
  const tags = lg.opponents().map(t => ({name: t.name, ...pick(lg.partnerTags(t))}));
  function pick(p) { return {ddf: p.ddf, perceived: p.perceived, ratioPerceived: p.ratioPerceived, complete: p.perceivedComplete, keys: Object.keys(p).sort()}; }
  console.log(JSON.stringify({table: lg.leagueTable().map(r => Object.keys(r).sort()), tags,
    rank: lg.partnerRank().map(p => [p.name, p.ratioPerceived]), rules: Object.keys(lg.RULES).sort(),
    api: {perceivedRows: typeof lg.perceivedRows, chartRows: typeof lg.chartRows}}));
}).catch(e => { console.error(e); process.exit(1); });
"""


def tree_hash(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def built_site_ready() -> str | None:
    if not (DIST / "index.html").exists():
        return "dist/ is not built (make sync)"
    if not (DIST / "assets" / "comparison-sources-data.json").exists():
        return "dist/ has no source bundle (make sync)"
    if shutil.which("node") is None or shutil.which("npx") is None:
        return "node/npx not installed"
    return None


class FenceTest(unittest.TestCase):
    def test_live_sources_have_balanced_fences(self):
        files = [p for d in (bps.APP_NEXT, bps.APP_V2) for p in d.rglob("*")
                 if p.suffix in (".html", ".js", ".css") and p.is_file()]
        self.assertGreater(len(files), 50)
        fenced = 0
        for p in files:
            text = p.read_text(encoding="utf-8")
            spans = bps.fence_spans(text, str(p.relative_to(ROOT)))   # raises on any bad fence
            fenced += bool(spans)
        self.assertGreater(fenced, 0, "no live file carries a fence")

    def test_fence_forms(self):
        html = "a<!--<private>-->P<!--</private>-->b<!--<public>Q</public>-->c"
        js = "a/*<private>*/P/*</private>*/b/*<public>Q</public>*/c"
        for text in (html, js):
            self.assertEqual(bps.apply_fences(text), "abQc")
            self.assertEqual(bps.apply_fences(text, public=False), "aPbc")

    def test_bad_fences_fail(self):
        bad = {
            "unclosed": "a/*<private>*/b",
            "unopened": "a/*</private>*/b",
            "nested": "/*<private>*/a/*<public>b</public>*//*</private>*/",
            "mismatched": "<!--<private>-->a/*</private>*/",
            "stray word": "a <private> b",
        }
        for label, text in bad.items():
            with self.subTest(label), self.assertRaises(bps.PublicBuildError):
                bps.apply_fences(text, label)


class StringTableTest(unittest.TestCase):
    def test_entries_are_valid(self):
        entries = bps.load_strings()
        self.assertTrue(entries)
        for e in entries:
            self.assertTrue(e["decision"], e["id"])
            if e.get("kind") == "block":
                self.assertTrue((bps.CONFIG / e["replace_file"]).exists(), e["id"])

    def test_count_mismatch_fails(self):
        e = {"id": "t", "find": "Buy / Sell", "replace": "Watchlist", "count": {"a.html": 2}, "decision": "test"}
        text, findings = bps.apply_strings("x Buy / Sell y", "a.html", [e])
        self.assertTrue(findings)
        text, findings = bps.apply_strings("Buy / Sell, Buy / Sell", "a.html", [e])
        self.assertEqual((text, findings), ("Watchlist, Watchlist", []))
        # a file the entry does not name pins 0
        _, findings = bps.apply_strings("Buy / Sell", "b.js", [e])
        self.assertTrue(findings)

    def test_changed_private_block_fails(self):
        body = "private prompt"
        e = {"id": "b", "kind": "block", "selector": "script#prompt-text", "replace_file": "prompts/ai-prompt.txt",
             "private_sha256": hashlib.sha256(body.encode()).hexdigest(), "count": {"a.html": 1}, "decision": "test"}
        page = '<script type="text/plain" id="prompt-text">{}</script>'
        text, findings = bps.apply_strings(page.format(body), "a.html", [e])
        self.assertEqual(findings, [])
        self.assertNotIn(body, text)
        _, findings = bps.apply_strings(page.format(body + " edited"), "a.html", [e])
        self.assertTrue(findings)


    def test_block_sha_per_file(self):
        body = "private prompt text"
        page = '<html><script type="text/plain" id="prompt-text">{}</script></html>'
        sha = hashlib.sha256(body.encode()).hexdigest()
        other = hashlib.sha256(b"another page's text").hexdigest()
        e = {"id": "t", "kind": "block", "selector": "script#prompt-text", "replace_file": "prompts/ai-prompt.txt",
             "private_sha256": {"a.html": sha, "b.html": other}, "count": {"a.html": 1, "b.html": 1}, "decision": "test"}
        self.assertEqual(bps.apply_strings(page.format(body), "a.html", [e])[1], [])
        self.assertTrue(bps.apply_strings(page.format(body), "b.html", [e])[1])


class ManifestTest(unittest.TestCase):
    def test_manifest_rules(self):
        m = bps.load_manifest()
        self.assertEqual(bps.pending_files(m), [], "every lane has shipped (JEG-1908 C3)")
        for page in m["pages"]:
            self.assertTrue(page.endswith(".html"))
        self.assertTrue(m["noindex"])
        for rel in bps.shipped_files(m):
            self.assertFalse(rel.endswith(".md") and rel not in m["pinned"], rel)


@unittest.skipUnless(REQUIRED or built_site_ready() is None, built_site_ready() or "")
class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        reason = built_site_ready()
        if reason:
            raise AssertionError(f"PUBLIC_BUILD_REQUIRED=1 but {reason}")
        cls.tmp = Path(tempfile.mkdtemp(prefix="public-build-test-"))
        cls.manifest = bps.load_manifest()
        cls.dist_before = tree_hash(DIST)
        cls.out = bps.build(DIST, cls.tmp / "a" / "dist-public", cells=[CELL], cache=None, receipt=None)
        cls.out2 = bps.build(DIST, cls.tmp / "b" / "dist-public", cells=[CELL], cache=None, receipt=None)
        cls.dist_after = tree_hash(DIST)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def pages(self):
        return {p: (self.out / p).read_text(encoding="utf-8") for p in self.manifest["pages"]}

    def test_string_counts_match_pins(self):
        self.assertEqual(bps.counts_report(DIST), [])

    def test_dist_untouched(self):
        self.assertEqual(self.dist_before, self.dist_after)

    def test_idempotent(self):
        self.assertEqual(tree_hash(self.out), tree_hash(self.out2))

    def test_allowlist_engine_links_placeholders_noindex(self):
        self.assertEqual(bps.structure_findings(self.out, self.manifest), [])

    def test_no_engine_or_islands(self):
        for rel, text in self.pages().items():
            self.assertNotIn(bps.ENGINE_MARKER, text, rel)
            self.assertNotIn('id="players-data"', text, rel)
            self.assertNotIn('id="methodology-data"', text, rel)
            self.assertNotIn('rel="preload"', text, rel)
            self.assertNotRegex(text, r'src="ddf-engine\.js', rel)
        for rel in ("values.html", "learn.html"):
            self.assertIn('src="ddf-engine-public.js', self.pages()[rel])

    def test_local_links_resolve(self):
        shipped = set(bps.shipped_files(self.manifest))
        later = {f for f in bps.pending_files(self.manifest) if f.endswith(".html")}
        dropped = tuple(self.manifest["dropped"])
        for rel, text in self.pages().items():
            for m in re.finditer(r'(?:href|src)="([^"]*)"', text):
                url = m.group(1)
                if not url or url.startswith(("#", "data:", "mailto:", "javascript:")) or "//" in url:
                    continue
                if re.search(r"['`+]|\$\{", url):   # an address built in an inline script (connect.html), not a static link
                    continue
                path = re.split(r"[?#]", url, 1)[0]
                if path in ("", "./"):
                    continue
                with self.subTest(page=rel, url=url):
                    self.assertFalse(path.startswith("/"), "root-relative link")
                    self.assertFalse(any(path == d or path.startswith(d + "/") for d in dropped), "link to a dropped route")
                    self.assertTrue(path in shipped or path in later, "link to a file the public site does not have")

    def test_noindex(self):
        for rel, text in self.pages().items():
            self.assertIn('<meta name="robots" content="noindex, nofollow">', text, rel)
        self.assertIn("X-Robots-Tag: noindex", (self.out / "_headers").read_text(encoding="utf-8"))

    def test_source_scan_clean(self):
        self.assertEqual(bps.denylist_findings(self.out, self.manifest), [])

    def test_no_html_comments_left(self):
        for rel, text in self.pages().items():
            outside = bps.SCRIPT_OR_STYLE.sub("", text)
            self.assertNotIn("<!--", outside, rel)

    def test_market_notice_shown(self):
        notice = json.loads((self.out / "data" / "grid.json").read_text(encoding="utf-8"))["notice"]
        self.assertTrue(notice)
        import html as html_lib
        for rel in NOTICE_PAGES:
            self.assertIn(html_lib.escape(notice, quote=True), self.pages()[rel], rel)

    def test_valuation_pickers_ddf_and_market_only(self):
        # spec section 2 row 19 (v5, 2026-11-30): the pickers offer DDF and Market Consensus only.
        for rel in ("find.html", "build.html"):
            for side in ("your-valuation", "their-valuation"):
                with self.subTest(page=rel, picker=side):
                    m = re.search(r'<select id="%s">(.*?)</select>' % side, self.pages()[rel], re.S)
                    self.assertIsNotNone(m)
                    labels = sorted(re.findall(r">([^<>]+)</option>", m.group(1)))
                    self.assertEqual(labels, ["DDF", "Market Consensus"])

    def test_build_page_has_no_chart_picker_or_market_column(self):
        # spec section 3 build: no reference-chart picker, no per-source column, no chart claim in the message.
        page = self.pages()["build.html"]
        for gone in ('id="ref-chart"', 'id="chart-warn"', 'id="chart-live"', ">ANALYST<", 'data-check="coverage"'):
            self.assertNotIn(gone, page)
        js = (self.out / "build-trade.js").read_text(encoding="utf-8")
        self.assertIn("perceived", js)
        for gone in ("chartEval", "claimFor(", "inspection()", "chart_avg"):
            self.assertNotIn(gone, js)

    def test_find_page_uses_agreement_not_chart_counts(self):
        js = (self.out / "find-page.js").read_text(encoding="utf-8")
        for gone in ("min-charts", "analyst-note", "chartAgreement", "meetsChartMin", "chartNames"):
            self.assertNotIn(gone, js)
        self.assertIn("meetsConsensus", js)
        self.assertIn('id="consensus"', self.pages()["find.html"])

    def test_public_league_path(self):
        # The public league path: no Analyst charts / Live market sides; the partner tie-break is DDF starters / Market
        # Consensus starters (ratioPerceived), null when a starter has no Market Consensus value.
        js = (self.out / "ddf-league.js").read_text(encoding="utf-8")
        for gone in ("chartRows", "ratioAnalyst", "ratioLive", "analystStarter", "fantasycalc", "ANALYST", "LIVE:"):
            self.assertNotIn(gone, js)
        proc = subprocess.run(["node", "-", str(self.out)], input=LEAGUE_HARNESS, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-500:])
        got = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(got["api"], {"perceivedRows": "function", "chartRows": "undefined"})
        self.assertEqual(got["rules"], ["AVERAGE", "CAP", "EDGE", "STRONG", "VALUE_KEY"])
        for cols in got["table"]:
            self.assertEqual(cols, ["index", "mine", "name", "ranks", "roster", "starter", "tiers"])
        tags = {t["name"]: t for t in got["tags"]}
        self.assertEqual(tags["Team 1"]["keys"], ["ddf", "lineup", "perceived", "perceivedComplete", "ratioPerceived", "tags"])
        self.assertAlmostEqual(tags["Team 1"]["ratioPerceived"], 1.25)
        self.assertAlmostEqual(tags["Team 2"]["ratioPerceived"], 0.8)
        self.assertIsNone(tags["Team 3"]["ratioPerceived"])
        self.assertFalse(tags["Team 3"]["complete"])
        self.assertEqual({name: ratio for name, ratio in got["rank"]}, {"Team 1": 1.25, "Team 2": 0.8, "Team 3": None})

    def test_c3_pages_drop_per_source_parts(self):
        # spec section 3: Team, Explore, Partners and AI drop the per-source parts; the rest of each page stays.
        pages = self.pages()
        drops = {
            "team.html": ('data-sort="analystStarter"', 'data-sort="analystRoster"', 'id="analyst-zero"'),
            "explore.html": ('class="num mkt"', 'class="prem"', 'colspan="6"'),
            "partners.html": ('class="zero-note"', 'class="explain"', 'data-v="analyst"', 'data-v="live"'),
            "ai.html": ('id="connect"', 'class="tools"', "The link holds your league"),
        }
        keeps = {
            "team.html": ('id="league-rows"', "Where to look"),
            "explore.html": ('id="roster-rows"', 'colspan="5"'),
            "partners.html": ('data-v="ddf"',),
            "ai.html": ('id="copy-prompt"', 'id="tools"', 'id="handoff"', 'id="paste-mode"', "Link got mangled? Paste it"),
        }
        for rel, gone in drops.items():
            for g in gone:
                with self.subTest(page=rel, gone=g):
                    self.assertNotIn(g, pages[rel])
        for rel, kept in keeps.items():
            for k in kept:
                with self.subTest(page=rel, kept=k):
                    self.assertIn(k, pages[rel])

    def test_trade_chart_is_verdict_only(self):
        # spec section 3 build (tradechart.js): no "Difference by source" table or agreement line; DDF is the only row.
        js = (self.out / "tradechart.js").read_text(encoding="utf-8")
        for gone in ("Difference by source", "Every source agrees", "Sources split", "One source shown"):
            self.assertNotIn(gone, js)

    def test_dist_overlap_refused(self):
        with self.assertRaises(bps.PublicBuildError):
            bps.build(DIST, DIST / "public", cells=[CELL], cache=None, receipt=None)


if __name__ == "__main__":
    unittest.main()
