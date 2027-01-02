"""JEG-2110, rendered: Learn's "Full value logic" says what the engine does, in every state the season can be in.

Each state is a real build: the served weeks and holds are changed in a copy of dist, the page builder runs the engine
on it, and the text is read in a browser. What a sentence should say is worked out here from each source's own weights
and from the state itself, never from the values the builder passes for that sentence.

  one     the projections and one chart: DDF Value is on the projections
  none    the projections only (a new week, before any chart has it), so the page stays on the week before
  two     two charts: DDF Value is on the trade charts
  moved   as `one`, and the chart already serves the next week, so it is priced on its saved copy of this one
  held    as `one`, one projection on a red hold
  held2   as `two`, one projection on a red hold
  chart   three charts, one of them on a red hold
  none2   as `none`, one projection on a red hold

Needs `make sync` and Chromium. About 1 min.
"""
from __future__ import annotations

import functools
import json
import re
import tempfile
import unittest
from pathlib import Path

import pipelines.build_values_explainer as bve
from tests import _render_env
from tests._dist_server import DIST, serve
from tests._served_weeks import DETAIL, INDEX, newest_served_week
from tests.test_jeg2102_basis_text_render import CHARTS, PROJECTIONS, documents

GROUPS = [f"{p}|{r}" for p in ("QB", "RB", "WR", "TE") for r in ("starter", "bench")]
NAMES = {"usatoday": "USA Today", "fantasycalc": "FantasyCalc", "fantasypros": "FantasyPros", "cbs": "CBS",
         "espn": "ESPN", "cbsros": "CBS rest of season", "razzball": "Razzball"}
STATES = {  # charts on this week, the source on a red hold
    "one": (("fantasycalc",), None), "none": ((), None), "two": (("fantasycalc", "cbs"), None),
    "moved": (("fantasycalc",), None), "held": (("fantasycalc",), "razzball"),
    "held2": (("fantasycalc", "cbs"), "razzball"), "chart": (("fantasycalc", "cbs", "usatoday"), "usatoday"),
    "none2": ((), "razzball"),
}
RATE = re.compile(r"([\d.]+)% × \(([\d,]+) × ([\d.]+)% ÷ ([\d,.]+) = ([\d,.]+)\)")
READ = """() => {
  document.querySelectorAll('details').forEach(d => d.open = true);
  const text = e => e ? e.innerText : '', all = (q, f) => [...document.querySelectorAll(q)].map(f);
  const out = {page: text(document.querySelector('.wrap')), chips: all('#weeks .chip', text),
    steps: Object.fromEntries(all('#pipeSteps > li', li => [li.querySelector('b').innerText, li.innerText])),
    map: all('#mapTable tbody tr', text), weightsHead: text(document.querySelector('#weights h2')),
    weights: all('#weightTable tbody tr', tr => [...tr.cells].map(c => c.innerText)), strip: text(document.querySelector('#strip')),
    tints: all('#weightTable tbody tr', tr => [...tr.cells].map(c => c.title)),
    obs: all('#obsList .item', e => [e.querySelector('b').innerText, e.querySelector('p').innerText]), cards: {}, trace: {}};
  document.querySelectorAll('#srcNav button').forEach(b => { b.click();
    document.querySelectorAll('#srcBody details').forEach(d => d.open = true);
    const tables = [...document.querySelectorAll('#srcBody table')];
    const mix = tables.find(t => t.innerText.includes('DDF starter group share'));
    out.cards[b.dataset.k] = {text: text(document.querySelector('#srcBody')), rates: all('#srcBody details.rates > .formula', text),
      versions: b.dataset.k === 'ddf' ? [...tables.find(t => t.innerText.includes('Version')).tBodies[0].rows].map(r => r.innerText) : [],
      mix: mix ? [...mix.tBodies[0].rows].map(r => [...r.cells].map(c => c.innerText)) : []}; });
  return out; }"""
FINAL = "() => { const p = document.getElementById('finalNote'); return p.offsetParent === null ? null : p.innerText; }"
TRACE = """names => names.map(n => {
  const o = [...document.querySelectorAll('#playerList option')].find(o => o.value.startsWith(n + ' ('));
  const i = document.querySelector('#playerSearch'); i.value = o.value; i.dispatchEvent(new Event('change'));
  const panels = [...document.querySelectorAll('#traceBody > .panel')];
  const steps = [...panels[panels.length - 2].querySelectorAll('.step')].map(s => [s.querySelector('.k').innerText, s.querySelector('.v').innerText]);
  return {name: n, head: panels[0].innerText, steps, last: panels[panels.length - 1].innerText, text: document.querySelector('#traceBody').innerText}; })"""


def named(text: str) -> list[str]:
    """The sources a text names ("CBS rest of season" is not also CBS)."""
    found = []
    for key in sorted(NAMES, key=lambda k: -len(NAMES[k])):
        if NAMES[key] in text:
            found.append(key)
            text = text.replace(NAMES[key], "")
    return sorted(found)


def each_state(test):
    """Run the test on every state, each reported on its own."""
    @functools.wraps(test)
    def run(self):
        for state in STATES:
            with self.subTest(state=state):
                test(self, state, self.data[state], self.read[state])
    return run


def number(text: str) -> float:
    return float(text.replace(",", "").rstrip("%"))


def strip_commit_subject(text: str, subject: str) -> str:
    """Remove the first (and only) occurrence of the printed commit subject from text.

    The Provenance section wraps the commit subject in parentheses:
    "from commit <hash> (<subject>). Every value..."
    A subject that contains "NaN", "undefined" or "()" should not fail the check, so
    the whole "(subject)" unit is removed at once — its exact rendered form.  Every
    other occurrence of those strings in the page (chart sentences, other Provenance
    text) is unaffected.
    """
    return text.replace(f"({subject})", "", 1)


class ValueLogicStates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _render_env.ensure_built()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise _render_env.unavailable(f"playwright not installed: {error}")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root, cls.data, cls.read, cls.trace, cls.final = Path(tmp.name), {}, {}, {}, {}
        cls.week = newest_served_week(json.loads((DIST / INDEX).read_text(encoding="utf-8")))
        for state in STATES:
            cls.data[state] = cls.build(state)
        with serve(cls.root / "pages") as base, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=_render_env.chromium_executable(pw), args=_render_env.HERMETIC_ARGS)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            for state in STATES:
                # The page sends a reader who opens it directly to Learn, so it is read framed, as Learn shows it.
                page.goto(f"{base.rstrip('/')}/host-{state}.html")
                frame = page.wait_for_selector("iframe").content_frame()
                frame.wait_for_selector("#prov p")
                cls.read[state] = frame.evaluate(READ)
                cls.trace[state] = frame.evaluate(TRACE, cls.players(state))
                cls.final[state] = frame.evaluate(FINAL)
            # JEG-2109: the same page once the values are final (when that is: tests/test_jeg2109_final_week.py).
            pages = cls.root / "pages"
            text, n = re.subn(r'"final":(null|\{[^}]*\})', '"final":{"week":17,"cutoff":"2027-01-01T01:15:00+00:00"}', (pages / "one.html").read_text(encoding="utf-8"))
            assert n == 1
            (pages / "final.html").write_text(text, encoding="utf-8")
            (pages / "host-final.html").write_text((pages / "host-one.html").read_text(encoding="utf-8").replace("one.html", "final.html"),
                                                   encoding="utf-8")
            page.goto(f"{base.rstrip('/')}/host-final.html")
            frame = page.wait_for_selector("iframe").content_frame()
            frame.wait_for_selector("#prov p")
            cls.final["final"] = frame.evaluate(FINAL)
            browser.close()
        assert not errors, errors

    @classmethod
    def build(cls, state: str) -> dict:
        charts, held = STATES[state]
        docs = documents("projections", charts)
        if state == "moved":
            index = json.loads(docs[INDEX])
            last = json.loads((DIST / INDEX).read_text(encoding="utf-8"))["served"]["fantasycalc"]["week"]
            if last < cls.week:   # it has not posted this week yet: its last saved week stands in for its copy of this one
                name = f"assets/history/week-{cls.week}.json"
                saved, now = (json.loads((DIST / f"assets/history/week-{w}.json").read_text(encoding="utf-8")) for w in (last, cls.week))
                now["sources"]["fantasycalc"] = {**saved["sources"]["fantasycalc"], "week": cls.week}
                index["weeks"][str(cls.week)]["sources"]["fantasycalc"] = index["weeks"][str(last)]["sources"]["fantasycalc"]
                docs[name] = json.dumps(now)
            index["served"]["fantasycalc"].update(week=cls.week + 1, label_week=cls.week + 1)
            docs[INDEX] = json.dumps(index)
        if held:
            detail = json.loads(docs[DETAIL])
            detail["sources"][held]["validationHold"] = {"reason": "fidelity: scrape_validity", "root": held}
            docs[DETAIL] = json.dumps(detail)
        dist = cls.root / state
        for folder in (Path(), Path("assets"), Path("assets/history")):  # links to dist, except the changed files
            (dist / folder).mkdir(parents=True)
            for item in (DIST / folder).iterdir():
                name = (folder / item.name).as_posix()
                if name in docs:
                    (dist / name).write_text(docs[name], encoding="utf-8")
                elif name not in ("assets", "assets/history"):
                    (dist / name).symlink_to(item.resolve())
        pages = cls.root / "pages"
        pages.mkdir(exist_ok=True)
        (pages / f"host-{state}.html").write_text(  # the page declares no charset: like on Learn, it takes the host's
            f'<!doctype html><meta charset="utf-8"><iframe src="{state}.html" width="1200" height="900"></iframe>', encoding="utf-8")
        was, bve.DIST = bve.DIST, dist
        try:
            bve.main(["--skip-sync", "--out", str(pages / f"{state}.html"), "--data-out", str(cls.root / f"{state}.json")])
        finally:
            bve.DIST = was
        return json.loads((cls.root / f"{state}.json").read_text(encoding="utf-8"))

    # What is true in a state, from the state and each source's own weights.
    @classmethod
    def counted(cls, state: str, chart: bool) -> list[str]:
        """The sources DDF Value's trade chart (or projection) version averages."""
        charts, held = STATES[state]
        return [k for k in (CHARTS if chart else PROJECTIONS) if (not chart or k in charts) and k != held]

    @classmethod
    def view_week(cls, state: str) -> int:
        """The page's own rule: the newest week once more than half of the sources that are not held have it, else the one before."""
        charts, held = STATES[state]
        newest = cls.week + (state == "moved")
        on_newest = 1 if state == "moved" else len(charts) + len(PROJECTIONS) - bool(held)
        return newest if on_newest * 2 > len(CHARTS) + len(PROJECTIONS) - bool(held) else newest - 1

    @classmethod
    def on_projections(cls, state: str) -> bool:
        return len(cls.counted(state, True)) < 2

    def paid_on(self, state: str, source: str) -> dict:
        """The mean of the source's family's own weights (held ones too): what its values are paid on."""
        charts = STATES[state][0]
        family = [k for k in charts] if source in CHARTS else list(PROJECTIONS)
        sources = self.data[state]["vp"]["sources"]
        return {g: sum(sources[k]["weights"][g] for k in family) / len(family) for g in GROUPS}

    @classmethod
    def players(cls, state: str) -> list[str]:
        """The best three players, plus the best a counted source does not list and the best with a held-back number."""
        rows = sorted(cls.data[state]["players"].values(), key=lambda p: -(p["ddf"]["blended"][0] or 0))
        rows = [p for p in rows if p["p"] in ("QB", "RB", "WR", "TE")]
        names = [p["n"] for p in rows[:3]]
        names += cls.unlisted(state)[:1]
        names += [p["n"] for p in rows if any("hold its number back" in str(w) for w in p["why"].values())][:1]
        return list(dict.fromkeys(names))

    @classmethod
    def unlisted(cls, state: str) -> list[str]:
        """Players a projection that counts does not project, best first. Some weeks have none."""
        rows = sorted(cls.data[state]["players"].values(), key=lambda p: -(p["ddf"]["blended"][0] or 0))
        return [p["n"] for p in rows if p["p"] in ("QB", "RB", "WR", "TE")
                and any("doesn't project" in str(p["why"].get(k)) for k in cls.counted(state, False))]

    def assertShows(self, pattern: str, values: list[float], text: str, msg: str = ""):
        """`text` has the pattern, and each {} in it is the value to one decimal. Python and the browser round a last 5
        differently (58.25: "58.2" and "58.3"), so the numbers are compared as numbers."""
        found = re.search(re.escape(pattern).replace(r"\{\}", r"([\d,.]+?)"), text)
        self.assertIsNotNone(found, f"{msg} {pattern!r} is not in: {text[:600]}")
        for shown, value in zip(found.groups(), values, strict=True):
            self.assertAlmostEqual(number(shown), value, delta=0.051, msg=msg)

    @each_state
    def test_the_states_are_what_they_say(self, state, data, read):
        self.assertEqual(data["vp"]["ddfBasis"], "projections" if self.on_projections(state) else "charts")
        self.assertEqual({k for k in data["vp"]["sources"] if k in CHARTS}, set(STATES[state][0]))
        self.assertEqual([h["key"] for h in data["hidden"]], [STATES[state][1]] if STATES[state][1] else [])

    def test_the_final_sentence_shows_only_once_the_values_are_final(self):
        shown = self.final.pop("final")
        self.assertEqual(shown, "DDF Value is final for the season. It uses the projections saved before the first Week 17 kickoff "
                                "(Thursday, December 31, 7:15 PM CT).")
        for state in STATES:
            if not self.data[state]["final"]:
                self.assertIsNone(self.final[state], state)

    @each_state
    def test_every_projection_rate_shows_its_division(self, state, data, read):
        shown = 0
        for source in PROJECTIONS:
            if len(data["vp"]["allocationMix"]) < 2:
                self.fail("one allocation: this data cannot test the rates")
            want = self.paid_on(state, source)
            for group, block in zip(GROUPS, read["cards"][source]["rates"]):
                runs = RATE.findall(block)
                self.assertEqual(len(runs), len(data["vp"]["allocationMix"]), f"{source} {group}: {block[:200]}")
                for _, pie, weight, total, rate in runs:
                    got = number(pie) * number(weight) / 100 / number(total)
                    self.assertAlmostEqual(got / number(rate), 1, delta=0.01, msg=f"{source} {group}")
                mean = sum(number(w) * number(x) for w, _, x, _, _ in runs) / sum(number(w) for w, *_ in runs)
                self.assertAlmostEqual(mean, want[group] * 100, delta=0.002, msg=f"{source} {group}")
                shown += 1
        self.assertEqual(shown, 24)

    @each_state
    def test_cards_and_table_compare_with_the_weights_a_source_is_paid_on(self, state, data, read):
        for source in data["vp"]["sources"]:
            want = self.paid_on(state, source)
            for pos, _, _, _, starter, _, bench in read["cards"][source]["mix"]:
                for shown, group in ((starter, "starter"), (bench, "bench")):
                    self.assertAlmostEqual(number(shown), want[f"{pos}|{group}"] * 100, delta=0.051, msg=f"{source} {pos} {group}")
            row = next(i for i, cells in enumerate(read["weights"]) if cells[0].strip().startswith(NAMES[source]) and
                       (source != "cbs" or "rest" not in cells[0]))
            for group, title in zip(GROUPS, read["tints"][row][1:]):
                gap = (data["vp"]["sources"][source]["weights"][group] - want[group]) * 100
                self.assertAlmostEqual(float(title.split(" ")[0]), gap, delta=0.051, msg=f"{source} {group}: {title}")

    @each_state
    def test_weights_heading_matches_the_gaps(self, state, data, read):
        gaps = [(abs(data["vp"]["sources"][k]["weights"][g] - self.paid_on(state, k)[g]), k, g)
                for k in data["vp"]["sources"] for g in GROUPS]
        want = ("Some sources' own weights sit far from the weights they are paid on" if max(gaps)[0] >= 0.05
                else "Every source's own weights are within 5 points of the weights it is paid on")
        titles = dict(read["obs"])
        self.assertIn(want, titles)
        _, source, group = max(gaps)
        self.assertShows(f"{NAMES[source]} {group.replace('|', ' ')} {{}}% vs {{}}%",
                         [data["vp"]["sources"][source]["weights"][group] * 100, self.paid_on(state, source)[group] * 100], titles[want])
        self.assertFalse([t for t in titles if "within 5 points of the DDF weights" in t or "far from the DDF weights" in t])
        self.assertEqual(read["weightsHead"].endswith("the averages that do"), bool(STATES[state][0]))

    @each_state
    def test_bench_share_names_both_families(self, state, data, read):
        charts, held = STATES[state]
        share = {k: sum(w for g, w in self.paid_on(state, k).items() if g.endswith("bench")) * 100 for k in ("espn", "fantasycalc")
                 if k == "espn" or charts}
        if charts:
            self.assertShows("{}% for the trade charts, {}% for the projections", [share["fantasycalc"], share["espn"]], read["strip"])
        else:
            self.assertShows("bench groups' share of the pie {}%", [share["espn"]], read["strip"])
        note = re.search(r"\(the header's .*?Each source card below", read["page"], re.S)[0]
        self.assertIn("every included trade chart, hidden ones too" if charts else "every included source, hidden ones too", note)
        averaged = re.search(r"hidden ones too(?: \((.*?)\))?\.", note)[1] or ""
        self.assertEqual(named(averaged), [held] if held and (held in CHARTS or not charts) else [])
        self.assertEqual("The projections have their own average" in note, bool(charts))
        if charts:
            self.assertShows("with bench at {}%", [share["espn"]], note)
        paid = bool(charts) and self.on_projections(state)
        self.assertEqual("DDF Value is paid on that one right now" in note, paid)
        self.assertEqual("That is the one DDF Value is paid on right now." in
                         next(t for k, t in read["steps"].items() if k.startswith("DDF weights")), paid)

    @each_state
    def test_the_page_says_who_is_paid_on_what(self, state, data, read):
        charts = STATES[state][0]
        title, step = next((k, t) for k, t in read["steps"].items() if k.startswith("Fixed league pie"))
        self.assertEqual(title, "Fixed league pie, paid on the DDF weights" + (" (projections: on their own average)" if charts else ""))
        both = "a trade chart by the charts' average, a projection by the projections' average"
        self.assertIn(f"split exactly by the weights it is paid on: {both}." if charts else "split exactly by the DDF weights.", step)
        gaps = next(t for k, t in read["obs"] if "own weights" in k)
        self.assertIn("Adjusted values pay every " + ("trade chart on the charts' average and every projection on the projections' average"
                      if charts else "source on the DDF weights"), gaps)
        self.assertIn("The projections' Adjusted values are paid out on the projections' own average" if charts else
                      "Every source's Adjusted values are paid out on the DDF weights", read["page"])
        for source in data["vp"]["sources"]:
            card, own = read["cards"][source]["text"], bool(charts) and source in PROJECTIONS
            self.assertIn("Pay the pie on the DDF weights" + (" (the projections' own average)\n" if own else "\n"), card, source)
            self.assertIn(f"rate[group] = pie × {'W_proj' if own else 'W'}[group] ÷ group total", card, source)
            self.assertIn("(the DDF ones are " + ("the projections' average, W_proj, which pays this source)" if own else
                          "the DDF weights W)"), card, source)
        families = next((t for k, t in read["obs"] if k.startswith("Trade charts and projections disagree")), None)
        if charts and families:   # shown when the two are 3 points apart
            lists = re.search(r"In the DDF weights: (.*?)\. In the projections' own: (.*?)\.", families)
            self.assertEqual([named(x) for x in lists.groups()], [sorted(charts), sorted(PROJECTIONS)])

    @each_state
    def test_the_sources_in_use_and_held_back(self, state, data, read):
        held, on = STATES[state][1], self.on_projections(state)
        use = {chart: self.counted(state, chart) for chart in (True, False)}
        back = {chart: [held] if held and (held in CHARTS) == chart else [] for chart in (True, False)}
        text = read["cards"]["ddf"]["text"]
        line = re.search(r"Trade charts in use: (.*?)\.(?: Held back: (.*?)\.)? Projections in use: (.*?)\.(?: Held back: (.*?)\.)?\n\n", text, re.S)
        self.assertEqual([named(x or "") for x in line.groups()], [sorted(x) for x in (use[True], back[True], use[False], back[False])])
        for row, chart in zip(read["cards"]["ddf"]["versions"], (not on, True, False), strict=True):
            counted, _, hidden = row.partition("(held back:")
            self.assertEqual((named(counted), named(hidden)), (sorted(use[chart]), sorted(back[chart])), row)
        self.assertEqual("held back" in read["strip"], bool(held))
        if held:
            source = "DDF Value" if held in CHARTS or on else "DDF Value · projections"
            self.assertRegex(read["strip"], rf"held back: {NAMES[held]} from {source}(?: \(|$|\n)")
            self.assertRegex(read["cards"][held]["text"], rf"held back from {source} \(")
            traced = "".join(t["text"] for t in self.trace[state])
            self.assertRegex(traced, rf"held back from {source}\n")
            self.assertIn(f"{NAMES[held]} held back this week, not counted", traced)
        else:
            self.assertNotIn("held back", "".join(t["text"] for t in self.trace[state]))

    @each_state
    def test_the_table_of_views_and_the_step_follow_the_basis(self, state, data, read):
        on = self.on_projections(state)
        row = next(r for r in read["map"] if "three versions" in r)
        self.assertIn("Mean of the projections' Adjusted values" if on else "Mean of the trade charts' Adjusted values", row)
        self.assertNotIn("Mean of the trade charts' Adjusted values" if on else "Mean of the projections' Adjusted values", row)
        self.assertEqual("Right now DDF Value is the average of the projections" in read["steps"]["DDF Value"], on)
        title = next(t for t in read["steps"] if t.startswith("DDF weights"))
        self.assertEqual(title, "DDF weights = the charts' average" if STATES[state][0] else "DDF weights = the average")
        for text in (read["steps"]["DDF Value"], read["cards"]["ddf"]["text"]):
            self.assertEqual("With two or more current trade charts: DDF Value = mean(" in text, on)
        self.assertEqual("Right now: DDF Value = mean(Adjusted over included, non-hidden projections" in read["steps"]["DDF Value"], on)
        self.assertNotIn("old all-source split", read["page"])

    @each_state
    def test_the_trace_names_and_averages_what_ddf_value_does(self, state, data, read):
        on = self.on_projections(state)
        family = self.counted(state, not on)
        by_name = {p["n"]: p for p in data["players"].values()}
        unlisted = 0
        for shown in self.trace[state]:
            value, count = by_name[shown["name"]]["ddf"]["blended"][:2]
            noun = "projection" if on else "trade chart"
            self.assertShows(f"DDF Value {{}} from {count} {noun}{'' if count == 1 else 's'}", [value], shown["head"])
            parts, result = shown["steps"][:-1], shown["steps"][-1]
            self.assertEqual(len(parts), count, shown)
            self.assertLessEqual({k for k, _ in parts}, {NAMES[k] for k in family})
            self.assertAlmostEqual(sum(number(v) for _, v in parts) / count, number(result[1]), delta=0.11, msg=shown["name"])
            self.assertAlmostEqual(number(result[1]), value, delta=0.051)
            self.assertNotIn("engine shows", shown["text"])
            unlisted += "Counts 0 in the average." in shown["text"]
            self.assertEqual("the same trade charts as DDF Value" in shown["last"], not on)
        if on and self.unlisted(state):
            self.assertGreater(unlisted, 0)

    @each_state
    def test_each_source_shows_the_week_it_is_priced_on(self, state, data, read):
        self.assertEqual(data["viewWeek"], self.view_week(state))
        for chart in STATES[state][0]:
            chip = next(c for c in read["chips"] if c.strip().split("\n")[0].strip() == NAMES[chart])
            self.assertIn(f"Week {self.view_week(state)}", chip)
            self.assertIn(f"Week {self.view_week(state)} ·", read["cards"][chart]["text"])
        older = [NAMES[k] for k in CHARTS if k not in STATES[state][0]]
        step = read["steps"]["Which sources count"]
        listed = re.search(r"On an older week now: (.*?)\. Two cases", step)
        self.assertEqual(sorted(re.sub(r" \(Week \d+\)", "", listed[1]).split(", ")) if listed else [], sorted(older))

    @each_state
    def test_a_held_source_is_left_out_of_what_the_page_says(self, state, data, read):
        held, on = STATES[state][1], self.on_projections(state)
        step = read["steps"]["Which sources count"]
        self.assertIn("a hidden projection is left out of " + ("DDF Value and DDF Value · projections, and" if on else
                      "DDF Value · projections only (projections never feed DDF Value while two trade charts are current)"), step)
        uses = re.search(r"So DDF Value averages (.*?)(?: \((.*?) held back\))?, and DDF Value · projections averages", step)
        self.assertEqual(sorted(uses[1].split(", ")), sorted(NAMES[k] for k in self.counted(state, not on)))
        moves = "the allocation" + ("" if not on else " and the projections' own weights" if STATES[state][0] else " and the DDF weights")
        self.assertIn(f"since it still helps set {moves} it still moves DDF Value", step)
        titles = dict(read["obs"])
        self.assertEqual("Hidden sources this week" in titles, bool(held))
        if not held:
            return
        left_out = "DDF Value" if held in CHARTS or on else "DDF Value · projections"
        card = read["cards"][held]["text"]
        self.assertIn(f"left out of {left_out}" + (", the Indexed basis" if held in CHARTS else " (projections" if not on else ", but"), card)
        self.assertIn("counted in the DDF weights and the pie" if held in CHARTS else
                      "counted in the league allocation and " + ("the projections' own weights" if STATES[state][0] else "the DDF weights"), card)
        self.assertIn("a hidden projection from " + ("DDF Value and DDF Value · projections" if on else "DDF Value · projections only"),
                      titles["Hidden sources this week"])
        self.assertIn(f"since it still helps set {moves} it still moves DDF Value", titles["Hidden sources this week"])

    @each_state
    def test_chart_sentences_count_the_charts_there_are(self, state, data, read):
        n = len(STATES[state][0])
        order = dict(read["obs"]).get("Indexed keeps every publisher's order")
        if n:
            self.assertIn("across " + ("the one chart" if n == 1 else f"the {n} charts") + " in this week's values", order)
        else:
            self.assertIsNone(order)
            self.assertNotIn("Indexed charts match", dict(read["obs"])["Deploy gate on the pie holds"])
        everything = read["page"] + "".join(c["text"] for c in read["cards"].values()) + "".join(t["text"] for t in self.trace[state])
        clean = strip_commit_subject(everything, self.data[state]["meta"]["commit_subject"])
        self.assertNotRegex(clean, r"NaN|undefined|\b0 charts|\b0 ranked pairs|\(\s*\)")


    # JEG-2110 Q2: the weights every projection is paid on have their own row whenever a trade chart is shown.
    @each_state
    def test_projections_own_average_row_in_weights(self, state, data, read):
        rows = [r for r in read["weights"] if r[0].startswith("Projections' own average")]
        if not STATES[state][0]:  # no chart: the DDF weights row already is the projections' average
            self.assertEqual(rows, [])
            return
        self.assertEqual(len(rows), 1, [r[0] for r in read["weights"]])
        want = self.paid_on(state, "espn")
        self.assertEqual(len(rows[0]) - 1, len(GROUPS))
        for group, cell in zip(GROUPS, rows[0][1:], strict=True):
            self.assertAlmostEqual(number(cell.rstrip("%")), want[group] * 100, delta=0.051, msg=group)

    # JEG-2110 Q3: DDF Value fallback text (no ticket numbers, correct new wording).
    @each_state
    def test_ddf_value_fallback_text(self, state, data, read):
        step = read["steps"]["DDF Value"]
        self.assertIn("fewer than two current trade charts, DDF Value is the average of the projections", step)
        self.assertNotIn("JEG-2063", step)
        self.assertNotIn("never a projection fallback", step)

    # JEG-2110 Q4+Q5: Projection source step says what each per-game number is, and that Razzball's always counts (JEG-2190).
    @each_state
    def test_per_game_projection_step_descriptions(self, state, data, read):
        for k in ("espn", "cbsros", "razzball"):
            card_text = read["cards"][k]["text"]
            self.assertIn("ESPN: the average of its weekly projections through Week 17", card_text,
                          f"state {state}, source {k}")
            self.assertIn("CBS: its rest-of-season total spread over all the games the team has left", card_text,
                          f"state {state}, source {k}")
            self.assertIn("Razzball: its own per-game number, which can include Week 18", card_text,
                          f"state {state}, source {k}")
            self.assertIn("Every Razzball number counts, even one far below the other projections", card_text,
                          f"state {state}, source {k}")
            self.assertIn("The final 2026 values are the exception: they were set before this rule", card_text,
                          f"state {state}, source {k}")

    # JEG-2110 Q6: Fixed league pie step mentions DD and the dollar amount.
    @each_state
    def test_fixed_league_pie_step_mentions_dd(self, state, data, read):
        pie_key = next((k for k in read["steps"] if k.startswith("Fixed league pie")), None)
        self.assertIsNotNone(pie_key, f"state {state}: no Fixed league pie step found")
        step = read["steps"][pie_key]
        self.assertIn("Values are in DD: $200 per team, 2,400 in a 12-team league", step)


class OpenMathReviewQuestions(unittest.TestCase):
    """JEG-2110 Q7: the page lists only the questions the agenda's status table has not closed or decided."""

    def test_only_open_questions_are_listed(self):
        ids = {item["id"] for item in bve.math_review_items()}
        self.assertTrue({"MR-20", "MR-26", "MR-27", "MR-28", "MR-31", "MR-32", "MR-34"} <= ids, ids)
        self.assertFalse({f"MR-{n:02d}" for n in (*range(1, 20), 21, 22, 23, 24, 25, 29, 30)} & ids, ids)

    def test_the_status_table_decides(self):
        text = ("## Disposition of every item\n\n| Item | Disposition | Where |\n| --- | --- | --- |\n"
                "| MR-01 to MR-03, MR-05 | Closed as questions | x |\n| MR-06 (a) | Decided 2026-10-16 | x |\n"
                "| MR-07 | Carried | closed later, see MR-08 |\n\n## Next\n| MR-09 | Closed | x |\n")
        self.assertEqual(bve.closed_math_review_ids(text), {"MR-01", "MR-02", "MR-03", "MR-05", "MR-06"})


class CommitSubjectStrippingTests(unittest.TestCase):
    """Offline tests for strip_commit_subject (JEG-2430).

    No browser or dist build required; each runs in under a second.
    """

    _PATTERN = r"NaN|undefined|\b0 charts|\b0 ranked pairs|\(\s*\)"

    def test_subject_with_parens_passes_after_stripping(self):
        # The Provenance section wraps the commit subject in (): "from commit abc1234 (add real main() tests)."
        # That "()" inside the subject must not fail the check after the whole "(subject)" is stripped.
        subject = "add real main() tests"
        page = f"from commit abc1234 ({subject}). Every value is read from the chart engine."
        # Old assertion (without stripping) rejects it — the "()" inside the subject is still visible:
        self.assertRegex(page, self._PATTERN)
        # New assertion (with stripping) accepts it — the whole "(subject)" unit is removed at once:
        clean = strip_commit_subject(page, subject)
        self.assertNotRegex(clean, self._PATTERN)

    def test_empty_parens_in_chart_sentence_still_fails_after_stripping(self):
        # "()" that is NOT the commit subject must still be caught, even after the subject is stripped.
        subject = "add real main() tests"
        page = f"across the () charts in this week's values\nfrom commit abc1234 ({subject})."
        clean = strip_commit_subject(page, subject)
        self.assertRegex(clean, self._PATTERN)

    def test_empty_parens_elsewhere_in_provenance_still_fails_after_stripping(self):
        # A bare "()" elsewhere in the Provenance section (not the commit subject wrapper) must still be caught.
        subject = "add real main() tests"
        page = f"from commit abc1234 ({subject}). Built by pipeline.py () at 2027-01-01."
        clean = strip_commit_subject(page, subject)
        self.assertRegex(clean, self._PATTERN)


if __name__ == "__main__":
    unittest.main()
