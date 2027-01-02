"""JEG-1728: every DDF.engine name a page uses exists in both engines (read from the sources, no browser).

The private site loads app/next/ddf-engine.js and the public one app/next/ddf-engine-public.js. They keep the same names by
hand. A name missing from one fails there only, and a caller that checks for it first (`DDF.engine.x && ...`) just does
nothing: the public build once kept a dropped league's settings that way. So a checked name counts as used too.

Each site's sources are read as its build makes them (<private>/<public> fences applied), the public one only for the files
in its manifest. A local name for the engine (`var eng = DDF.engine`, `const E = () => DDF.engine`) is followed to the end of
its block.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines"))

import build_public_site as bps  # noqa: E402

NEXT = ROOT / "app" / "next"
ENGINES = {"private": "ddf-engine.js", "public": "ddf-engine-public.js"}
ENGINE = r"(?:window\.)?DDF\.engine\b"
# name = DDF.engine | name = () => DDF.engine | name = E(), each after any "window.DDF &&" check
ALIAS = re.compile(r"\b(?P<name>[A-Za-z_$][\w$]*)\s*=\s*(?P<fn>\(\)\s*=>\s*)?(?:(?:window\.)?DDF\s*&&\s*)*(?:" + ENGINE + r"|(?P<via>[A-Za-z_$][\w$]*)\(\))(?=\s*[;,\n])")


def source(name: str, site: str) -> str:
    text = bps.apply_fences((NEXT / name).read_text(encoding="utf-8"), name, public=site == "public")
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def block_end(text: str, at: int) -> int:
    depth = 0
    for i in range(at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth < 0:
            return i
    return len(text)


def used(text: str) -> set[str]:
    names = set(re.findall(ENGINE + r"\.([A-Za-z]\w*)", text))
    getters = {"E"} if re.search(r"\bE\s*=\s*\(\)\s*=>[^;\n]*DDF\.engine\b", text) else set()
    for m in ALIAS.finditer(text):
        if m["via"] and m["via"] not in getters:
            continue
        call = r"\(\)" if m["fn"] else ""
        names |= set(re.findall(r"(?<![\w$.])" + re.escape(m["name"]) + call + r"\.([A-Za-z]\w*)", text[m.end():block_end(text, m.end())]))
    return names


def exported(site: str) -> set[str]:
    text = source(ENGINES[site], site)
    start = text.index("DDF.engine = {") + len("DDF.engine = {")
    body, depth, top = text[start:block_end(text, start)], 0, ""
    for ch in re.sub(r'"[^"\n]*"|//[^\n]*', "", body):
        depth -= ch in ")}]"
        top += ch if depth == 0 else ""
        depth += ch in "({["
    return set(re.findall(r"(?:^|[,\n])\s*(\w+)\s*:", top))


def pages(site: str) -> list[str]:
    names = sorted(p.name for p in NEXT.iterdir() if p.suffix in (".js", ".html"))
    if site == "public":
        listed = str(bps.load_manifest())
        names = [n for n in names if f"'{n}'" in listed]
    return [n for n in names if n not in ENGINES.values()]


class EngineExports(unittest.TestCase):
    def test_every_engine_name_a_page_uses_is_in_that_sites_engine(self):
        for site in ENGINES:
            have = exported(site)
            self.assertLess({"ready", "settings", "apply", "applyVisit", "SOURCES"}, have, f"{site}: the export list is read")
            calls = {n: used(source(n, site)) for n in pages(site)}
            self.assertLess({"settings", "applyVisit", "reload"}, calls["connect-entry.js"], f"{site}: a local name is followed")
            self.assertLess({"settings", "apply", "meta"}, calls["values-chart.js"], f"{site}: so is a getter")
            missing = {n: sorted(c - have) for n, c in calls.items() if c - have}
            self.assertEqual(missing, {}, f"names {ENGINES[site]} does not export")


if __name__ == "__main__":
    unittest.main()
