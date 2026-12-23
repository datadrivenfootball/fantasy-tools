"""JEG-2102: every page says it while DDF Value is based on projections, and stops by itself.

Jeremy, 2026-12-23: "site needs to make it clear throughout that DDF is based on projections at this point in the
season." DDF Value is the projections' average while fewer than two trade charts are current (JEG-2063). The sentences
live in the engines' meta() (ddf-engine.js / ddf-engine-public.js basisText); site.js puts them on the page.

1. meta(): the page line, the label and the exceptions on the projections; nothing on the charts basis. The two cases
   that used to hide the notice: a saved basis whose sources all stopped (the engine shows our method), and no week view
   (the history index did not load). A basis nobody knows claims neither. The public copy names no source.
2. site.js fills each hook by kind, hides an empty one with its wrapper, and swaps the one word that is false.
3. Every page carries its hook, no page works the basis out, and the sentences that cannot follow the live basis
   (AI prompt, connector, llms.txt, skill, freshness) are true on both.

The rendered pages on both bases, and Learn's arithmetic: tests/test_jeg2102_basis_text_render.py.
Node, no dist. About 2 s.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "pipelines"))

from tests import test_jeg2063_ddf_projection_fallback as jeg2063  # noqa: E402

NEXT = REPO / "app" / "next"
PRIVATE_ENGINE = NEXT / "ddf-engine.js"
SITE_JS = NEXT / "site.js"
PAGE_LINE = "DDF Value is based on projections right now. Too few trade charts are still publishing."
SHOWN = ("page", "label", "buysell", "movers", "assumes")          # about the value shown: gone on a reader's basis
METHOD = ("exception", "method", "pie", "weights", "nochart", "same", "missing", "basis", "learn")
BOTH = "of the projections when fewer than two charts are publishing"

META = r"""
const fs = require("fs"), vm = require("vm");
const [enginePath, casesJson] = process.argv.slice(1);
const store = () => { const m = new Map(); return {getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k)}; };
(async () => {
  const out = {};
  for (const [name, st] of Object.entries(JSON.parse(casesJson))) {
    const ctx = {console: {log() {}, error() {}, warn() {}}, Promise, Map, Set, JSON, Math, Object, Number, String, Array, Error, Date,
      isFinite, URLSearchParams, setTimeout, clearTimeout, localStorage: store(), sessionStorage: store(),
      location: {hash: "", pathname: "/values.html", search: ""}, history: {state: null, replaceState() {}},
      document: {addEventListener() {}, querySelector() { return null; }, getElementById() { return null; }},
      addEventListener() {}, dispatchEvent() { return true; }, CustomEvent: class {}};
    ctx.window = ctx;
    ctx.TradeValueCurveControls = {isReady: () => true, getReferenceWeek: () => 16, getBasis: () => st.basis || null,
      getWeekState: () => st.view === undefined ? null : st.view,
      getInspection: () => { if (!st.pipeline) throw new Error("no pipeline"); return {valuePipeline: {ddfBasis: st.pipeline}}; },
      getCompositeInputs: (v) => ({series: v === "ddf_value_projections" ? st.projections || [] : st.charts || []})};
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(enginePath, "utf8"), ctx, {filename: "ddf-engine.js"});
    await new Promise((r) => setTimeout(r, 30));
    out[name] = ctx.DDF.engine.meta();
  }
  process.stdout.write(JSON.stringify(out));
})();
"""
ALL3 = ["espn", "cbsros", "razzball"]
CASES = {
    "on": {"view": {"week": 16, "ddf_basis": "projections"}, "projections": ALL3, "charts": ["fantasycalc"]},
    "on, two projections, no chart": {"view": {"week": 16, "ddf_basis": "projections"}, "projections": ALL3[:2]},
    "off": {"view": {"week": 16, "ddf_basis": "charts"}, "projections": ALL3, "charts": ["fantasycalc", "cbs"]},
    "reader basis": {"view": {"week": 16, "ddf_basis": "projections"}, "projections": ALL3, "charts": ["fantasycalc"],
                     "basis": {"isDefault": False, "mode": "single", "source": "fantasycalc"}},
    "reader basis on a stopped source": {"view": {"week": 16, "ddf_basis": "projections"}, "projections": ALL3,
                                         "basis": {"isDefault": False, "mode": "single", "source": "cbs", "fellBackToDefault": True}},
    "no week view": {"pipeline": "projections", "projections": ALL3},
    "no week view, charts": {"pipeline": "charts", "charts": ["fantasycalc", "cbs"]},
    "unknown": {},
    "earlier week picked": {"view": {"week": 15, "default_week": 16, "ddf_basis": "projections"}, "projections": ALL3},
}

SYNC = r"""
const fs = require("fs"), vm = require("vm");
const [sitePath, metasJson] = process.argv.slice(1);
const src = fs.readFileSync(sitePath, "utf8"), block = src.slice(src.indexOf("/* ===== DDF Value basis notice (JEG-2063"));
const el = (tagName, attrs, text, wrap) => ({tagName, textContent: text || "", hidden: true, _w: wrap || null,
  getAttribute: (k) => (k in attrs ? attrs[k] : null), hasAttribute: (k) => k in attrs, closest() { return this._w; }});
const out = [];
for (const meta of JSON.parse(metasJson)) {
  const wrap = {hidden: true};
  const hooks = {plain: el("P", {"data-ddf-basis-notice": ""}), page: el("P", {"data-ddf-basis-notice": "page"}),
    span: el("SPAN", {"data-ddf-basis-notice": "exception"}), nokind: el("SPAN", {"data-ddf-basis-notice": "nope"}),
    wrapped: el("SPAN", {"data-ddf-basis-notice": "assumes"}, "", wrap)};
  const alt = el("SPAN", {"data-ddf-basis-alt": "projections"}, "charts");
  const ctx = {Array, document: {readyState: "complete", querySelector: () => hooks.plain,
    querySelectorAll: (q) => (q.indexOf("notice") >= 0 ? Object.values(hooks) : [alt]), addEventListener() {}}, addEventListener() {}};
  ctx.window = ctx;
  ctx.DDF = {engine: {meta: () => meta, ready: {then(f) { f(); }}, on() {}}};
  vm.createContext(ctx);
  vm.runInContext(block, ctx);
  const first = alt.textContent;
  ctx.DDF.engine.meta = () => ({});
  ctx.DDF.syncDdfBasisNotice();   // back at two charts: everything goes back by itself
  const after = Object.values(hooks).map((e) => [e.textContent, e.hidden]).concat([[alt.textContent, wrap.hidden]]);
  ctx.DDF.engine.meta = () => meta;
  ctx.DDF.syncDdfBasisNotice();
  out.push({hooks: Object.fromEntries(Object.entries(hooks).map(([k, e]) => [k, [e.textContent, e.hidden]])), alt: first, wrapHidden: wrap.hidden, after});
}
process.stdout.write(JSON.stringify(out));
"""


def _run(script: str, *args: str):
    proc = subprocess.run([jeg2063._node(), "-e", script, *args], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr[-2000:])
    return json.loads(proc.stdout)


def page(name: str) -> str:
    return (NEXT / name).read_text(encoding="utf-8")


class PrivateMeta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = _run(META, str(PRIVATE_ENGINE), json.dumps(CASES))

    def test_on_projections(self):
        m = self.meta["on"]
        self.assertEqual((m["ddfBasis"], m["ddfNotice"], m["ddfLabel"]), ("projections", PAGE_LINE, "projection-based"))
        self.assertEqual(sorted(m["ddfText"]), sorted(SHOWN + METHOD))
        self.assertIn("(ESPN, CBS rest of season, Razzball)", m["ddfText"]["method"])
        self.assertIn("still publishing: FantasyCalc.", m["ddfText"]["buysell"])

    def test_names_only_the_projections_in_use_and_no_empty_list(self):
        t = self.meta["on, two projections, no chart"]["ddfText"]
        self.assertIn("(ESPN, CBS rest of season)", t["method"])
        self.assertNotIn("Razzball", json.dumps(t))
        self.assertIn("no trade chart is still publishing", t["buysell"])
        for text in t.values():
            self.assertNotRegex(text, r"\(\s*\)|: \.|undefined|NaN|\b0 charts")

    def test_charts_basis_says_nothing(self):
        for name in ("off", "no week view, charts"):
            m = self.meta[name]
            self.assertEqual((m["ddfBasis"], m["ddfNotice"], m["ddfLabel"], m["ddfText"]), ("charts", None, None, {}), name)

    def test_a_readers_own_basis_keeps_only_the_sentences_about_our_method(self):
        m = self.meta["reader basis"]
        self.assertEqual((m["ddfNotice"], m["ddfLabel"]), (None, None))
        self.assertEqual(sorted(m["ddfText"]), sorted(METHOD))
        self.assertIn("the default is the average of the projections", m["ddfText"]["exception"])

    def test_hidden_case_1_saved_basis_on_a_stopped_source(self):
        m = self.meta["reader basis on a stopped source"]
        self.assertEqual((m["ddfNotice"], m["ddfLabel"]), (PAGE_LINE, "projection-based"))

    def test_hidden_case_2_no_week_view(self):
        m = self.meta["no week view"]
        self.assertEqual((m["ddfBasis"], m["ddfNotice"]), ("projections", PAGE_LINE))

    def test_unknown_basis_claims_neither(self):
        m = self.meta["unknown"]
        self.assertEqual((m["ddfBasis"], m["ddfNotice"], m["ddfLabel"]), (None, None, None))
        self.assertEqual(sorted(m["ddfText"]), ["exception", "method"])
        for text in m["ddfText"].values():
            self.assertIn("When fewer than two trade charts are publishing", text)
            self.assertNotIn("ight now", text)


    def test_an_earlier_week_says_nothing_about_unlisted_players(self):
        # That week's view can skip a projection that does not list a player, so no sentence claims it counts 0.
        m = self.meta["earlier week picked"]
        self.assertTrue(m["earlierWeek"])
        self.assertFalse(self.meta["on"]["earlierWeek"])
        self.assertEqual(sorted(m["ddfText"]), sorted(k for k in SHOWN + METHOD if k != "missing"))
        self.assertNotRegex(json.dumps(m), r"does not project|counts as 0|hold")


class PublicMeta(unittest.TestCase):
    def test_public_sentences(self):
        import public_privacy as pp
        helper = jeg2063.SiteNotice()
        on, off = helper._public_meta("projections"), helper._public_meta("charts")
        self.assertEqual(on["ddfLabel"], "projection-based")
        self.assertTrue(on["ddfNotice"].startswith("DDF Value is based on projections right now."))
        self.assertEqual((off["ddfNotice"], off["ddfLabel"], off["ddfText"]), (None, None, {}))
        for kind, text in on["ddfText"].items():
            with self.subTest(kind):
                self.assertEqual(pp.banned_findings(kind, text), [])
                self.assertIsNone(pp.PLATFORM_RE.search(text), text)
                self.assertNotIn("chart", text.lower())


class SiteHooks(unittest.TestCase):
    def test_fill_by_kind_and_back(self):
        text = {"page": "Page line.", "exception": "Right now it differs.", "assumes": "Assumed."}
        on, off = _run(SYNC, str(SITE_JS), json.dumps([{"ddfNotice": "Page line.", "ddfText": text}, {}]))
        self.assertEqual(on["hooks"], {"plain": ["Page line.", False], "page": ["Page line.", False],
                                       "span": [" Right now it differs.", False], "nokind": ["", True],
                                       "wrapped": [" Assumed.", False]})
        self.assertEqual((on["alt"], on["wrapHidden"]), ("projections", False))
        cleared = [["", True]] * 5 + [["charts", True]]
        self.assertEqual(on["after"], cleared)
        self.assertEqual(off["after"], cleared)
        self.assertEqual(off["alt"], "charts")


class PageHooks(unittest.TestCase):
    """The hook on each page (hidden in the source, so the charts basis shows nothing new)."""

    HOOKS = {
        "values.html": {"": 1, "page": 1, "buysell": 1, "movers": 1, "method": 1},
        "explore.html": {"page": 1}, "partners.html": {"page": 1}, "team.html": {"page": 1},
        "waivers.html": {"page": 1}, "build.html": {"page": 1},
        "find.html": {"page": 1, "exception": 1, "same": 2},
        "learn.html": {"": 1, "learn": 1, "exception": 1, "pie": 1, "weights": 1, "same": 1, "nochart": 1, "missing": 1, "basis": 1},
        "caveats.js": {"assumes": 1},
    }

    def test_hooks(self):
        for name, want in self.HOOKS.items():
            tags = re.findall(r'<(?:p|span)[^>]*\bdata-ddf-basis-notice(?:="([a-z]*)")?([^>]*)>', page(name))
            got: dict = {}
            for kind, rest in tags:
                got[kind] = got.get(kind, 0) + 1
                self.assertIn("hidden", rest, f"{name} {kind}")
            self.assertEqual(got, want, name)

    def test_no_page_works_the_basis_out(self):
        # The week view's ddf_basis is read by the engines and the explainer only; pages take meta().
        allowed = {"ddf-engine.js", "ddf-engine-public.js", "freshness-page.js"}
        for path in NEXT.rglob("*.js"):
            if path.name not in allowed:
                self.assertNotIn("ddf_basis", path.read_text(encoding="utf-8"), path.name)

    def test_the_false_sentences_are_gone(self):
        fresh = page("freshness.html")
        self.assertNotIn("averages seven sources", fresh)
        self.assertNotIn("seven sources behind DDF Value", fresh)
        self.assertIn("DDF Value averages four trade charts, or the projections when fewer than two charts are publishing.", fresh)


class TrueOnBoth(unittest.TestCase):
    """Text that cannot follow the live basis is worded to be true on both."""

    def test_ai_text(self):
        files = [NEXT / f"{n}.html" for n in ("ai", "connect", "find", "index", "values")]
        files += [REPO / "app/llm/llms.txt", REPO / "app/llm/skill/SKILL.md", REPO / "supabase/functions/mcp/rpc.ts",
                  REPO / "supabase/functions/mcp/tools.ts"]
        for path in files:
            text = path.read_text(encoding="utf-8")
            with self.subTest(str(path.relative_to(REPO))):
                self.assertIn(BOTH, text)
                self.assertNotRegex(text, r"(mean|average) of the four adjusted|average of the four published")
                self.assertNotIn("in risers_fallers it is DDF Value", text)

    def test_public_prompt_names_no_source(self):
        text = (REPO / "config/public_build/prompts/ai-prompt.txt").read_text(encoding="utf-8")
        line = next(x for x in text.splitlines() if "is the one value per player" in x)
        self.assertIn("The tool result says when it is based on projections.", line)
        self.assertNotIn("chart", line.lower())

    def test_explainer_follows_the_basis(self):
        text = (REPO / "app/values-explainer/template.html").read_text(encoding="utf-8")
        self.assertIn("Right now DDF Value is the average of the projections, because too few trade charts are still publishing.", text)
        self.assertIn('id="basisMap"', text)
        self.assertNotIn("a projection that does not project the player is left out", text)   # JEG-2081: it counts as 0


if __name__ == "__main__":
    unittest.main()
