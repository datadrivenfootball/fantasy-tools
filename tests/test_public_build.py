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
- the AI guide page (JEG-1812) holds its build's whole prompt in plain HTML, on dist/ and on the public build;
- the public league path (ddf-league.js) ranks partners on Market Consensus, with no per-chart sides (node, stub rows).
"""
from __future__ import annotations

import bisect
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
PUBLIC_ONLY = {"app/next/ddf-engine-public.js"}   # the private site never ships it (build_next_preview.PUBLIC_ONLY)
# A made-up address of the real one's form: its host is on no allowlist and carries a banned word.
VALUES_URL = "https://abcdefghijklmnopqrst.supabase.co/functions/v1/get-values-public"
# Pages that show Market Consensus (Values: Rank by, series, table, card; Learn: the glossary term; Find and Build:
# the valuation pickers; Team: Where to look; Explore: the premium strategy).
NOTICE_PAGES = ("values.html", "learn.html", "find.html", "build.html", "team.html", "explore.html")


# The public league path (ddf-league.js public fences) on stub engine rows: 4 teams, Team 1 Market Consensus at 0.8 x DDF,
# Team 2 at 1.25 x DDF, Team 3 missing one starter's Market Consensus value. Prints one JSON line. With --flat every team
# has the same DDF values, so no team has a positional fit score and partnerRank orders on the tie-break alone.
LEAGUE_HARNESS = r"""const fs = require("fs"), vm = require("vm"), path = require("path");
const out = process.argv[process.argv.length - 1], flat = process.argv.includes("--flat");
const store = () => { const m = new Map(); return {getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k)}; };
const ctx = {console, Map, Set, Promise, JSON, Math, Object, Array, Number, String, Boolean, isFinite, setTimeout, clearTimeout};
ctx.window = ctx; ctx.globalThis = ctx; ctx.localStorage = store(); ctx.sessionStorage = store();
ctx.addEventListener = () => {}; ctx.document = {addEventListener: () => {}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], readyState: "loading"}; ctx.location = {href: "http://x/", hash: "", search: ""};
vm.createContext(ctx);
const POS = ["QB", "RB", "RB", "WR", "WR", "TE", "RB", "WR"];
const recs = [];
for (let t = 0; t < 4; t++) POS.forEach((pos, i) => {
  const key = `p${t}_${i}`, ddf = 40 - 3 * i + (flat ? 0 : 4 * t), perceived = t === 3 && i === 0 ? null : ddf * (t === 1 ? 0.8 : t === 2 ? 1.25 : 1);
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
    rank: lg.partnerRank().map(p => [p.name, p.ratioPerceived, p.score, p.rank]), rules: Object.keys(lg.RULES).sort(),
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


# ---------- the private site serves the fenced sources as they are ----------
# A fence is a comment, so it must sit where a comment is a comment. Inside a JS string or template literal, or inside an
# HTML tag, it is text: the private page shows "/*<private>*/" (JEG-1908 review: tradechart caption, Build a Trade rows).
WEB_EXT = (".js", ".mjs", ".cjs", ".css", ".html", ".htm")
FENCE_TEXT = re.compile(r"<\\?/?(?:private|public)>")   # esbuild may print "</" in a string as "<\/"
JS_FENCE = re.compile(r"/\*</?(?:private|public)>|</(?:private|public)>\*/")
HTML_FENCE = re.compile(r"<!--</?(?:private|public)>|</(?:private|public)>-->")
RAW_TEXT = re.compile(r"<(script|style)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
TAG_START = re.compile(r"</?[A-Za-z]")
NEXT_MARK = re.compile(r"[</]")


def fenced_web_files() -> list[str]:
    """Every tracked JS/CSS/HTML file (build outputs aside) that carries a fence word, relative to ROOT."""
    proc = subprocess.run(["git", "grep", "-lE", r"</?(private|public)>", "--", *(f"*{e}" for e in WEB_EXT),
                           ":!dist/**", ":!dist-public/**"], cwd=ROOT, capture_output=True, text=True)
    if proc.returncode not in (0, 1):
        raise AssertionError(f"git grep failed: {proc.stderr[-300:]}")
    return sorted(proc.stdout.split())


def minified(files: dict[str, str]) -> dict[str, str]:
    """What a minifier leaves: every comment gone (the build's own esbuild pass, inline scripts and styles included) and,
    in HTML, whitespace runs collapsed, since a fence on its own line leaves one behind."""
    out = bps.strip_comments(files)
    return {rel: re.sub(r"\s+", " ", text) if rel.endswith((".html", ".htm")) else text for rel, text in out.items()}


def html_fence_misplacements(text: str) -> list[str]:
    """Fence markers an HTML file shows as text or breaks a tag with: any marker inside a tag or attribute, a JS/CSS
    marker outside <script>/<style>, an HTML marker inside one, and an HTML comment that a fence body closes early.
    (JS markers inside <script>/<style> are judged by the minifier check.)"""
    found = []
    line = lambda i: text.count("\n", 0, i) + 1  # noqa: E731
    raw = []   # (start, end) of each <script>/<style> body, in order
    for m in RAW_TEXT.finditer(text):
        raw.append((m.start(2), m.end(2)))
        for f in HTML_FENCE.finditer(text, m.start(2), m.end(2)):
            found.append(f"line {line(f.start())}: HTML fence {f.group(0)!r} inside <{m.group(1)}>")
    at = 0
    while True:
        nxt = NEXT_MARK.search(text, at)
        if not nxt:
            break
        at = nxt.start()
        k = bisect.bisect_right(raw, (at, len(text) + 1)) - 1
        if k >= 0 and raw[k][0] <= at < raw[k][1]:
            at = raw[k][1]
            continue
        if text.startswith("<!--", at):
            end = text.find("-->", at + 4)
            end = len(text) if end < 0 else end + 3
            if text.startswith("<!--<public>", at):
                close = text.find("</public>-->", at)
                if close < 0 or close + len("</public>-->") != end:
                    found.append(f"line {line(at)}: a public fence body closes its comment early (it holds -->)")
            at = end
        elif TAG_START.match(text, at):
            i, quote = at + 1, None
            while i < len(text) and (quote or text[i] != ">"):
                if quote and text[i] == quote:
                    quote = None
                elif not quote and text[i] in "\"'":
                    quote = text[i]
                i += 1
            for f in FENCE_TEXT.finditer(text, at, i + 1):
                found.append(f"line {line(f.start())}: fence word {f.group(0)!r} inside the tag at line {line(at)}")
            at = i + 1   # a <script>/<style> body after this tag is skipped next round
        else:
            js = JS_FENCE.match(text, at)
            if js:
                found.append(f"line {line(at)}: JS/CSS fence {js.group(0)!r} in HTML text (shown on the page)")
            at += 1
    return found


@unittest.skipUnless(REQUIRED or shutil.which("npx"), "npx not installed (esbuild)")
class PrivateOutputTest(unittest.TestCase):
    """The private site serves app/next and app/v2 as they are, fences included. Fences must change nothing it runs or
    shows: with comments stripped the way a minifier strips them, every fenced file equals its unfenced private text."""

    @classmethod
    def setUpClass(cls):
        cls.files = fenced_web_files()
        cls.raw = {rel: (ROOT / rel).read_text(encoding="utf-8") for rel in cls.files}
        jobs = {f"raw/{rel}": text for rel, text in cls.raw.items()}
        jobs.update({f"private/{rel}": bps.apply_fences(text, rel, public=False) for rel, text in cls.raw.items()})
        cls.min = minified(jobs)

    def test_fenced_files_found(self):
        self.assertIn("app/next/tradechart.js", self.files)
        self.assertIn("app/next/build-trade.js", self.files)
        self.assertGreater(len(self.files), 10)

    def test_fences_are_comments_in_the_private_output(self):
        for rel in self.files:
            with self.subTest(rel):
                self.assertEqual(self.min[f"raw/{rel}"], self.min[f"private/{rel}"],
                                 f"{rel}: a fence changes the private output once comments are stripped")

    def test_no_fence_marker_inside_a_literal_or_tag(self):
        # Every tracked web file with a fence word, whole tree: after the minifier no fence word may be left (it sat in a
        # JS string, template literal or regex, a CSS string, or HTML text), and in HTML none may sit inside a tag.
        findings = []
        for rel in self.files:
            text = self.min[f"raw/{rel}"]
            for m in FENCE_TEXT.finditer(text):
                findings.append(f"{rel}: {m.group(0)!r} survives minification: {text[max(0, m.start() - 60):m.end() + 20]!r}")
            if rel.endswith((".html", ".htm")):
                findings += [f"{rel}: {f}" for f in html_fence_misplacements(self.raw[rel])]
        self.assertEqual(findings, [])

    def test_checks_catch_the_review_cases(self):
        # Seeded copies of the two JEG-1908 review findings, plus the HTML forms.
        bad = {
            "a.js": "var c = '<p>From 0, /*<private>*/then the result.</p>'/*</private>*//*<public>x</public>*/;",
            "b.js": "var r = `<td>${a}</td>/*<private>*/<td>${b}</td>/*</private>*/<td>${c}</td>`;",
            "c.html": "<p>Text /*<private>*/hidden/*</private>*/</p>",
        }
        mins = minified(bad)
        privs = minified({rel: bps.apply_fences(text, rel, public=False) for rel, text in bad.items()})
        for rel in bad:
            with self.subTest(rel):
                self.assertNotEqual(mins[rel], privs[rel])
                self.assertTrue(FENCE_TEXT.search(mins[rel]))
        good = {"d.js": "var c = 'a' + /*<private>*/'b'/*</private>*//*<public>'c'</public>*/;"}
        self.assertEqual(minified(good)["d.js"], minified({"d.js": "var c = 'a' + 'b';"})["d.js"])
        for page in ('<td <!--<private>-->class="an"<!--</private>-->>1</td>',
                     '<a title="x <!--<private>-->y<!--</private>-->">z</a>',
                     "<script>var a = 1;<!--<private>-->var b;<!--</private>--></script>",
                     "<!--<public><!-- note -->x</public>-->",
                     "<p>Text /*<private>*/hidden/*</private>*/</p>"):
            with self.subTest(page):
                self.assertTrue(html_fence_misplacements(page))
        good_page = ('<div class="a"><!--<private>--><p>P</p><!--</private>--><!--<public><p>Q</p></public>-->'
                     "<script>var a = 1/*<private>*/ + 2/*</private>*/;</script></div>")
        self.assertEqual(html_fence_misplacements(good_page), [])

    @unittest.skipUnless(os.environ.get("PUBLIC_PRIVATE_BASE"), "set PUBLIC_PRIVATE_BASE=<git ref> to compare with it")
    def test_private_output_unchanged_since_base(self):
        # For a PR that must not change the private site: PUBLIC_PRIVATE_BASE=$(git merge-base origin/main HEAD). Every
        # fenced file and every changed app/ file, minified, equals the same file at the base. Not a default check:
        # a later PR may change private pages on purpose.
        base = os.environ["PUBLIC_PRIVATE_BASE"]
        # Files changed in app/ between base and HEAD (web extensions only, no dist outputs).
        diff = subprocess.run(["git", "diff", "--name-only", base, "HEAD", "--", "app/next/", "app/v2/"],
                              cwd=ROOT, capture_output=True, text=True)
        changed = [l for l in diff.stdout.splitlines() if Path(l).suffix in (".html", ".js", ".css") and l not in PUBLIC_ONLY]
        # Also include all currently fenced files even if not changed in this PR (original coverage).
        candidates = sorted(set(changed) | set(self.files))
        old = {}
        for rel in candidates:
            proc = subprocess.run(["git", "show", f"{base}:{rel}"], cwd=ROOT, capture_output=True, text=True)
            if proc.returncode == 0:
                old[f"base/{rel}"] = proc.stdout
        if not old:
            self.skipTest(f"no app/ file exists at {base}")
        for key, text in minified(old).items():
            rel = key[len("base/"):]
            with self.subTest(rel):
                private_text = bps.apply_fences(self.raw.get(rel, (ROOT / rel).read_text(encoding="utf-8")), rel, public=False)
                curr = minified({f"private/{rel}": private_text})[f"private/{rel}"]
                self.assertEqual(curr, text, f"{rel}: private output differs from {base}")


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
        self.assertEqual(m["derived"], {"ai-instructions.html": "ai.html"})
        self.assertTrue(m["noindex"])
        for rel in bps.shipped_files(m):
            self.assertFalse(rel.endswith(".md") and rel not in m["pinned"], rel)

    def test_values_address(self):
        """JEG-2161: null, or one plain https address. It is written into a JS string, so nothing else gets that far."""
        m = json.loads(bps.MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(m["placeholders"]["values_url"], "", "no address is an empty string, which the engine never asks")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "manifest.json")

            def load(url):
                path.write_text(json.dumps({**m, "addresses": {**m["addresses"], "values_url": url}}), encoding="utf-8")
                return bps.load_manifest(path)["addresses"]["values_url"]
            for url in (None, VALUES_URL, "https://values.example.test/get-values-public"):
                self.assertEqual(load(url), url)
            for bad in ("", "http://a.test/x", "https://a.test/x?op=cell", 'https://a.test/x";alert(1);"', "https://a.test/x\n",
                        "//a.test/x", "https://user@a.test/x", "https://a.test", "a.test/x", 7):
                with self.subTest(bad), self.assertRaises(bps.PublicBuildError):
                    load(bad)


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

    def test_ai_guide_reads_without_scripts(self):
        """JEG-1812: a chatbot that runs no scripts gets the whole prompt, on the private and the public site."""
        import html as html_lib
        for site, source in ((DIST, "connect.html"), (self.out, "ai.html")):
            with self.subTest(site=site.name):
                guide = (site / "ai-instructions.html").read_text(encoding="utf-8")
                page = (site / source).read_text(encoding="utf-8")
                prompt = re.search(r'<script type="text/plain" id="prompt-text">(.*?)</script>', page, re.S).group(1).strip()
                text = html_lib.unescape(re.sub(r"<[^>]+>", "", bps.SCRIPT_OR_STYLE.sub("", guide)))
                self.assertIn(prompt.splitlines()[0], text)
                self.assertIn(prompt.splitlines()[-1], text)
                self.assertIn(prompt, text)
                self.assertNotIn("{{", guide)
                self.assertNotIn("}}", text)   # the page's version script holds a plain "}}"

    def test_prompts_state_the_config_roster(self):
        """JEG-1812: every AI prompt on the two built sites, and both guides, name the roster in config/roster.json."""
        from tests.test_muse_ai_guide import AI_PAGES, PROMPT_IDS, prompt_of, stated_rosters, config_roster
        for site in (DIST, self.out):
            texts = {(name, ident): prompt_of((site / name).read_text(encoding="utf-8"), ident)
                     for name in AI_PAGES for ident in PROMPT_IDS}
            texts["ai-instructions.html", ""] = (site / "ai-instructions.html").read_text(encoding="utf-8")
            for where, text in texts.items():
                with self.subTest(site=site.name, where=where):
                    self.assertEqual(stated_rosters(text), [config_roster()])

    def test_no_engine_or_islands(self):
        for rel, text in self.pages().items():
            self.assertNotIn(bps.ENGINE_MARKER, text, rel)
            self.assertNotIn('id="players-data"', text, rel)
            self.assertNotIn('id="methodology-data"', text, rel)
            self.assertNotIn('rel="preload"', text, rel)
            self.assertNotRegex(text, r'src="ddf-engine\.js', rel)
        for rel in ("values.html", "learn.html"):
            self.assertIn('src="ddf-engine-public.js', self.pages()[rel])
        for rel, text in self.pages().items():   # JEG-2205: a data file that hangs is asked for again there too
            if 'src="ddf-engine-public.js' in text:
                shim = re.findall(r"window\.DDFFilesLoading ?=", text)
                self.assertEqual(len(shim), 1, rel)
                self.assertLess(text.index(shim[0]), text.index('src="ddf-engine-public.js'), rel)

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
        # JEG-1968: Agreement filter is hidden in the public build (no agreement server; all null empties Find).
        self.assertNotIn('id="consensus"', self.pages()["find.html"])
        # ... so the script must not read it on load: wire() threw and Find never searched.
        page, script = self.pages()["find.html"], (self.out / "find-page.js").read_text(encoding="utf-8")
        lists = re.findall(r'\[((?:"[a-z-]+",\s*)+"[a-z-]+")\]\.forEach\(function\s*\(id\)', script)
        self.assertGreaterEqual(len(lists), 2, "the filter lists in wire() were not found")
        for name in sorted({n for ids in lists for n in re.findall(r'"([a-z-]+)"', ids)}):
            self.assertIn(f'id="{name}"', page, f"find-page.js reads #{name}, which find.html does not have")
        self.assertNotIn('optText("consensus")', script)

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
        # partnerRank order: fit score high to low, then ratioPerceived high to low with null last, then team index.
        self.assertEqual([[n, r, k] for n, r, _, k in got["rank"]], [["Team 3", None, 1], ["Team 1", 1.25, 2], ["Team 2", 0.8, 3]])
        self.assertGreater(got["rank"][0][2], got["rank"][1][2])           # Team 3 leads on fit score, not the tie-break
        self.assertEqual(got["rank"][1][2], got["rank"][2][2])             # Teams 1 and 2 tie on score: 1.25 before 0.8
        # Flat rows: every score is 0, so the tie-break alone orders them, and Team 3's null ratio sorts last.
        proc = subprocess.run(["node", "-", "--flat", str(self.out)], input=LEAGUE_HARNESS, capture_output=True, text=True,
                              timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr[-500:])
        flat = json.loads(proc.stdout.strip().splitlines()[-1])["rank"]
        self.assertEqual({score for _, _, score, _ in flat}, {0})
        self.assertEqual([[n, r, k] for n, r, _, k in flat], [["Team 1", 1.25, 1], ["Team 2", 0.8, 2], ["Team 3", None, 3]])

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

    def test_values_address_in_the_build(self):
        """JEG-2161: with no address the engine carries an empty one; with one, every build check still passes and only the
        engine file changes."""
        engine = "ddf-engine-public.js"
        self.assertIsNone(self.manifest["addresses"]["values_url"], "set the address with Jeremy's yes, then update this test")
        self.assertIn('var VALUES_URL="";', (self.out / engine).read_text(encoding="utf-8"))
        path = self.tmp / "manifest.json"
        path.write_text(json.dumps({**self.manifest, "addresses": {**self.manifest["addresses"], "values_url": VALUES_URL}}),
                        encoding="utf-8")
        out = bps.build(DIST, self.tmp / "c" / "dist-public", cells=[CELL], cache=None, receipt=None, manifest=path)
        self.assertIn(f'var VALUES_URL="{VALUES_URL}";', (out / engine).read_text(encoding="utf-8"))
        before, after = tree_hash(self.out), tree_hash(out)
        self.assertEqual([f for f in after if after[f] != before.get(f)], [engine])
        # The check the publish job runs on the finished folder: clean with the address, and it needs it.
        check = [sys.executable, str(ROOT / "pipelines" / "public_privacy.py"), str(out)]
        told = subprocess.run([*check, "--values-url", VALUES_URL], capture_output=True, text=True)
        self.assertEqual((told.returncode, told.stdout.strip()), (0, "TOTAL 0"), told.stdout[-800:])
        self.assertEqual(subprocess.run(check, capture_output=True, text=True).returncode, 1)

    def test_dist_overlap_refused(self):
        with self.assertRaises(bps.PublicBuildError):
            bps.build(DIST, DIST / "public", cells=[CELL], cache=None, receipt=None)


if __name__ == "__main__":
    unittest.main()
