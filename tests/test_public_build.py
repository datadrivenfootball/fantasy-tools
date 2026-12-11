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
- Find and Build offer DDF and Market Consensus only, with no chart picker, chart counts or per-source column.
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
# the valuation pickers).
NOTICE_PAGES = ("values.html", "learn.html", "find.html", "build.html")
LATER_LANES = frozenset({"C2", "C3"})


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


class ManifestTest(unittest.TestCase):
    def test_manifest_rules(self):
        m = bps.load_manifest()
        self.assertEqual(set(m["pending"]) - LATER_LANES, set(), "pending lanes are C2 and C3 only")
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

    def test_dist_overlap_refused(self):
        with self.assertRaises(bps.PublicBuildError):
            bps.build(DIST, DIST / "public", cells=[CELL], cache=None, receipt=None)


if __name__ == "__main__":
    unittest.main()
