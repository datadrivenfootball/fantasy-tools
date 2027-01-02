"""JEG-1908: build the public site (dist-public/) from the live page sources. Spec: docs/public-build-spec.md sections 1-3
and 5 (approved 2026-12-10, Jeremy picked A on Q1-Q8); how-to: docs/public-build.md.

The public pages are a build-time transform of the same sources the private root pages use (app/next/, app/v2/, and
three generated dist/v2/ files). They never come from app/public-preview/, which is only the look-and-copy reference.
Steps, in order (each a pure text transform; the whole build is idempotent for the same tag):

 1. Collect the files config/public_build/manifest.json lists (pages, files, v2_files, generated, dist_files).
 2. Fences: <!--<private>-->...<!--</private>--> and /*<private>*/.../*</private>*/ are removed; <!--<public>...</public>-->
    and /*<public>...</public>*/ are unwrapped. Balanced, never nested, or the build fails. In the private build a fence
    is a comment, so the private output changes only in comment text.
 3. String table (config/public_build/strings.json), longest `find` first. Every entry pins its match count per file
    (a file it does not name pins 0); any other count fails the build.
 4. Engine swap: the <!-- ddf-engine --> marker becomes FETCH_SHARE_SHIM alone (no engine block, no players-data island, no preloads) and
    ddf-engine.js becomes ddf-engine-public.js.
 5. Shared root-page steps from build_root_pages: links, icon, ?v=<tag> stamps, the data version shim, the build meta.
 6. Addresses: {{public.site_url}}, {{public.tool_url}}, {{public.skill_url}}, {{public.values_url}} from the manifest (the bracket placeholder
    while null); {{public.market_notice}} is grid.json's `notice` (Jeremy, 2026-12-11), HTML-escaped.
    {{DEFAULT_ROSTER}} in the prompts is the standard roster from config/roster.json, as on the private site.
    Then the `derived` pages: ai-instructions.html is static HTML written from the prompt ai.html now carries (JEG-1812).
 7. Comments: HTML comments outside <script>/<style> are removed; JS and CSS (inline ones too) go through pinned esbuild
    run by npx (Q1 A); every output .js passes node --check.
 8. noindex on every page while the manifest says so, plus _headers with X-Robots-Tag.
 9. Data: build_public_data.build() writes and checks data/ (JEG-1905).
10. Check: file allowlist, no engine marker or islands, relative links only, no placeholder left unrendered, and the
    source-name scan (tools/public_preview_denycheck.py) over every shipped file a later lane does not still own. Any
    finding raises PublicBuildError and removes the output. A receipt goes to build/public-check.json (never uploaded).

dist/ is only read, never written. Usage:
    python3.12 pipelines/build_public_site.py [--dist dist] [--out dist-public] [--cells a,b] [--no-cache]
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
OUT = ROOT / "dist-public"
APP_NEXT = ROOT / "app" / "next"
APP_V2 = ROOT / "app" / "v2"
CONFIG = ROOT / "config" / "public_build"
MANIFEST = CONFIG / "manifest.json"
STRINGS = CONFIG / "strings.json"
RECEIPT = ROOT / "build" / "public-check.json"
DENYCHECK = ROOT / "tools" / "public_preview_denycheck.py"
# Pinned (Q1 A). --minify-whitespace is what drops every comment: esbuild's plain printer keeps comments that sit inside
# object literals, arrays and call arguments. Identifiers are not mangled.
ESBUILD = "esbuild@0.28.2"
TEXT_EXT = (".html", ".js", ".css", ".json", ".md", ".txt")

sys.path.insert(0, str(ROOT / "pipelines"))
from build_answers_pages import build_tag  # noqa: E402
from build_next_preview import DATA_VERSION, LOCAL_ASSET, data_version_script  # noqa: E402
from build_v2_page import FETCH_SHARE_SHIM  # noqa: E402
from build_root_pages import BUILD_META, ENGINE_MARKER, ICON_BLANK, ICON_SITE, NO_REWRITE, ai_guide_html, fill_roster, rewrite_links  # noqa: E402
from lib import final_week  # noqa: E402
from site_noindex import noindex_html  # noqa: E402


class PublicBuildError(RuntimeError):
    pass


# ---------- fences ----------
FENCES = (  # (open, close, keep content in the public build)
    ("<!--<private>-->", "<!--</private>-->", False),
    ("<!--<public>", "</public>-->", True),
    ("/*<private>*/", "/*</private>*/", False),
    ("/*<public>", "</public>*/", True),
)
_FENCE_TOKEN = re.compile("|".join(re.escape(t) for f in FENCES for t in f[:2]))
_FENCE_WORD = re.compile(r"</?(?:private|public)>")


def fence_spans(text: str, name: str = "file") -> list[tuple[int, int, int, int, bool]]:
    """[(open_start, content_start, content_end, close_end, public)] for every fence, or PublicBuildError when a fence
    is unbalanced, nested, or a fence word stands outside a recognised marker."""
    spans, opened = [], None
    tokens = list(_FENCE_TOKEN.finditer(text))
    covered = set()
    for m in tokens:
        covered.update(range(m.start(), m.end()))
    for w in _FENCE_WORD.finditer(text):
        if w.start() not in covered:
            line = text.count("\n", 0, w.start()) + 1
            raise PublicBuildError(f"{name}:{line}: fence word {w.group(0)} outside a recognised marker")
    for m in tokens:
        tok = m.group(0)
        line = text.count("\n", 0, m.start()) + 1
        fence = next(f for f in FENCES if tok in f[:2])
        if tok == fence[0]:
            if opened is not None:
                raise PublicBuildError(f"{name}:{line}: nested fence {tok} inside {opened[1][0]}")
            opened = (m, fence)
        else:
            if opened is None or opened[1] is not fence:
                raise PublicBuildError(f"{name}:{line}: {tok} closes no open fence")
            o = opened[0]
            spans.append((o.start(), o.end(), m.start(), m.end(), fence[2]))
            opened = None
    if opened is not None:
        line = text.count("\n", 0, opened[0].start()) + 1
        raise PublicBuildError(f"{name}:{line}: unclosed fence {opened[1][0]}")
    return spans


def apply_fences(text: str, name: str = "file", public: bool = True) -> str:
    """public=True: the public text (private blocks removed, public blocks unwrapped). public=False: the private text
    with the fences taken out (public blocks removed, private blocks unwrapped), which is the file before it was fenced."""
    out, at = [], 0
    for o_start, c_start, c_end, close_end, is_public in fence_spans(text, name):
        out.append(text[at:o_start])
        if is_public == public:
            out.append(text[c_start:c_end])
        at = close_end
    out.append(text[at:])
    return "".join(out)


# ---------- string table ----------
def load_strings(path: Path | list[Path] = STRINGS) -> list[dict]:
    paths = path if isinstance(path, (list, tuple)) else [path]
    entries, seen = [], set()
    for p in paths:
        doc = json.loads(Path(p).read_text(encoding="utf-8"))
        if doc.get("v") != 1:
            raise PublicBuildError(f"{Path(p).name}: v must be 1")
        entries += doc.get("entries") or []
    path = Path(paths[0])
    for e in entries:
        eid = e.get("id")
        if not eid or eid in seen:
            raise PublicBuildError(f"{path.name}: missing or duplicate id {eid!r}")
        seen.add(eid)
        if not e.get("decision"):
            raise PublicBuildError(f"{path.name}: {eid} has no decision")
        if not isinstance(e.get("count"), dict) or not all(isinstance(v, int) and v >= 0 for v in e["count"].values()):
            raise PublicBuildError(f"{path.name}: {eid} needs count {{file: n}}")
        kind = e.get("kind", "text")
        if kind == "text":
            if not e.get("find") or "replace" not in e:
                raise PublicBuildError(f"{path.name}: {eid} needs find and replace")
        elif kind == "block":
            shas = e.get("private_sha256", "")
            shas = list(shas.values()) if isinstance(shas, dict) and shas else [shas]
            if not re.fullmatch(r"[a-z]+#[\w-]+", e.get("selector", "")) or not e.get("replace_file") \
                    or not all(isinstance(x, str) and re.fullmatch(r"[0-9a-f]{64}", x) for x in shas):
                raise PublicBuildError(f"{path.name}: {eid} needs selector tag#id, replace_file and private_sha256 "
                                       "(one sha, or {file: sha} where pages carry different private text)")
        else:
            raise PublicBuildError(f"{path.name}: {eid} has unknown kind {kind!r}")
    # longest find first (spec section 1 step 3); blocks first of all, they replace whole elements
    return sorted(entries, key=lambda e: (e.get("kind", "text") != "block", -len(e.get("find", ""))))


def _block_re(selector: str) -> re.Pattern:
    tag, ident = selector.split("#", 1)
    return re.compile(rf'(<{tag}\b[^>]*\bid="{re.escape(ident)}"[^>]*>)(.*?)(</{tag}>)', re.S)


def apply_strings(text: str, rel: str, entries: list[dict], config: Path = CONFIG) -> tuple[str, list[str]]:
    """Apply every entry to one file. Returns (text, count findings)."""
    findings = []
    for e in entries:
        want = e["count"].get(rel, 0)
        if e.get("kind", "text") == "block":
            pat = _block_re(e["selector"])
            matches = list(pat.finditer(text))
            if len(matches) != want:
                findings.append(f"{e['id']}: {rel} has {len(matches)} {e['selector']}, pinned {want}")
                continue
            for m in matches:
                sha = hashlib.sha256(m.group(2).encode("utf-8")).hexdigest()
                pin = e["private_sha256"]
                if sha != (pin.get(rel) if isinstance(pin, dict) else pin):
                    findings.append(f"{e['id']}: {rel} {e['selector']} changed (sha {sha[:12]}), re-check "
                                    f"{e['replace_file']} against it and pin the new sha")
            if findings and findings[-1].startswith(f"{e['id']}: {rel}"):
                continue
            body = (config / e["replace_file"]).read_text(encoding="utf-8")
            text = pat.sub(lambda m: m.group(1) + body + m.group(3), text)
        else:
            got = text.count(e["find"])
            if got != want:
                findings.append(f"{e['id']}: {rel} has {got} of {e['find'][:60]!r}, pinned {want}")
                continue
            if got:
                text = text.replace(e["find"], e["replace"])
    return text, findings


# ---------- manifest ----------
def load_manifest(path: Path = MANIFEST) -> dict:
    m = json.loads(path.read_text(encoding="utf-8"))
    for key in ("pages", "derived", "files", "v2_files", "generated", "dist_files", "pending", "dropped", "addresses",
                "placeholders", "noindex"):
        if key not in m:
            raise PublicBuildError(f"{path.name}: missing {key}")
    values_url = m["addresses"].get("values_url")
    if values_url is not None and not VALUES_URL.fullmatch(str(values_url)):
        raise PublicBuildError(f"{path.name}: addresses.values_url must be null or a plain https address (no query)")
    shipped = shipped_files(m)
    if len(set(shipped)) != len(shipped):
        raise PublicBuildError(f"{path.name}: a file is listed twice")
    for rel in shipped:
        if any(rel == d or rel.startswith(d.rstrip("/") + "/") for d in m["dropped"]):
            raise PublicBuildError(f"{path.name}: {rel} is both shipped and dropped")
    for rel in pending_files(m):
        if rel in m["pages"]:
            raise PublicBuildError(f"{path.name}: page {rel} is pending, so it cannot ship yet")
    for rel, src in m["derived"].items():
        if rel not in m["pages"] or src not in m["pages"] or src in m["derived"]:
            raise PublicBuildError(f"{path.name}: derived {rel} needs to be a page written from a sourced page, not {src}")
    for rel, sha in m.get("pinned", {}).items():
        if rel not in shipped:
            raise PublicBuildError(f"{path.name}: pinned {rel} is not shipped")
    return m


def shipped_files(m: dict) -> list[str]:
    return [*m["pages"], *m["files"], *(f"v2/{f}" for f in m["v2_files"]), *m["generated"], *m["dist_files"]]


def pending_files(m: dict) -> list[str]:
    return [f for lane in sorted(m["pending"]) for f in m["pending"][lane]]


def public_routes(m: dict) -> tuple[str, ...]:
    """Every page the public site has or will have (shipped plus a later lane's), so no link is rewritten to a private
    hash route."""
    return tuple(m["pages"]) + tuple(f for f in pending_files(m) if f.endswith(".html"))


def source_path(m: dict, rel: str, dist: Path) -> Path:
    if rel in m["generated"] or rel in m["dist_files"]:
        return dist / rel
    if rel.startswith("v2/"):
        return APP_V2 / rel[3:]
    return APP_NEXT / rel


# ---------- page steps ----------
ENGINE_SCRIPT = re.compile(r'<script src="ddf-engine\.js"')
SCRIPT_OR_STYLE = re.compile(r"(<script\b[^>]*>)(.*?)(</script>)|(<style\b[^>]*>)(.*?)(</style>)", re.S | re.I)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
INLINE_JS_TYPE = re.compile(r'\btype="(?!text/javascript"|module")[^"]*"', re.I)
# The public endpoint op=cell answers from (docs/public-endpoint.md). It lands inside a JS string, so it is a plain address.
VALUES_URL = re.compile(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[A-Za-z0-9._~-]+)+")
PLACEHOLDER = re.compile(r"\{\{public\.([a-z_]+)\}\}")


def engine_swap(html: str, name: str) -> str:
    if html.count(ENGINE_MARKER) > 1:
        raise PublicBuildError(f"{name}: more than one {ENGINE_MARKER}")
    # JEG-2205: the shim alone, where the private build puts it before the engine: a data file that hangs is asked for again.
    html = html.replace(ENGINE_MARKER, FETCH_SHARE_SHIM)
    return ENGINE_SCRIPT.sub('<script src="ddf-engine-public.js"', html)


def page_steps(html: str, name: str, tag: str | None, routes: tuple[str, ...]) -> str:
    html = rewrite_links(html, routes).replace(ICON_BLANK, ICON_SITE)
    if tag:
        html = LOCAL_ASSET.sub(lambda m: f"{m.group(1)}{m.group(2)}?v={tag}{m.group(3)}", html)
        html = DATA_VERSION.sub("", html)
        head = re.search(r'<meta charset="[^"]*">', html, re.I) or re.search(r"<head(?:\s[^>]*)?>", html, re.I)
        if not head:
            raise PublicBuildError(f"{name}: no <head> to carry the build tag")
        html = html[:head.end()] + BUILD_META.format(tag=html_lib.escape(tag)) + data_version_script(tag) + html[head.end():]
    return html


def render_placeholders(text: str, name: str, m: dict, notice: str | None) -> str:
    def sub(mm: re.Match) -> str:
        key = mm.group(1)
        if key == "market_notice":
            if not notice:
                raise PublicBuildError(f"{name}: {{{{public.market_notice}}}} but grid.json has no notice")
            return html_lib.escape(notice, quote=True)
        if key not in m["placeholders"]:
            raise PublicBuildError(f"{name}: unknown placeholder {mm.group(0)}")
        return m["addresses"].get(key) or m["placeholders"][key]
    return PLACEHOLDER.sub(sub, fill_roster(text))


def guide_page(page: str, name: str) -> str:
    """JEG-1812: the guide the short "Copy AI prompt" line links to, as static HTML, because a chatbot reads a page
    without running its scripts. `page` is the finished public page whose prompt it carries, so there is no second copy."""
    block = _block_re("script#prompt-text").search(page)
    if not block or not block.group(2).strip():
        raise PublicBuildError(f"{name}: no script#prompt-text to write the AI guide from")
    prompt = block.group(2).strip()
    if "{{" in prompt:
        raise PublicBuildError(f"{name}: the prompt still has a {{{{token}}}}, which no script fills in on the static AI guide")
    return ai_guide_html(prompt)


def strip_html_comments(html: str) -> str:
    out, at = [], 0
    for mm in SCRIPT_OR_STYLE.finditer(html):
        out.append(HTML_COMMENT.sub("", html[at:mm.start()]))
        out.append(mm.group(0))
        at = mm.end()
    out.append(HTML_COMMENT.sub("", html[at:]))
    return "".join(out)


def esbuild_strip(texts: dict[str, str]) -> dict[str, str]:
    """{relative name ending .js/.css: source} -> the same with every comment removed (pinned esbuild via npx)."""
    if not texts:
        return {}
    with tempfile.TemporaryDirectory(prefix="public-esbuild-") as tmp:
        src, dst = Path(tmp) / "in", Path(tmp) / "out"
        for rel, text in texts.items():
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            (src / rel).write_text(text, encoding="utf-8")
        cmd = ["npx", "--yes", ESBUILD, *sorted(texts), f"--outdir={dst}", "--outbase=.",
               "--minify-whitespace", "--legal-comments=none", "--charset=utf8", "--log-level=error"]
        proc = subprocess.run(cmd, cwd=src, capture_output=True, text=True, timeout=600)
        if proc.returncode != 0:
            raise PublicBuildError(f"esbuild failed (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-2000:]}")
        return {rel: (dst / rel).read_text(encoding="utf-8") for rel in texts}


def strip_comments(files: dict[str, str]) -> dict[str, str]:
    """Every comment out of the JS, CSS and HTML texts (inline scripts and styles included)."""
    jobs, inline = {}, {}
    for rel, text in files.items():
        if rel.endswith((".js", ".css")):
            jobs[rel] = text
        elif rel.endswith(".html"):
            for i, mm in enumerate(SCRIPT_OR_STYLE.finditer(text)):
                if mm.group(1) is not None:
                    if "src=" in mm.group(1) or INLINE_JS_TYPE.search(mm.group(1)) or not mm.group(2).strip():
                        continue
                    key = f"__inline__/{rel}.{i}.js"
                else:
                    if not mm.group(5).strip():
                        continue
                    key = f"__inline__/{rel}.{i}.css"
                jobs[key] = mm.group(2) if mm.group(1) is not None else mm.group(5)
                inline.setdefault(rel, {})[i] = key
    done = esbuild_strip(jobs)
    out = {}
    for rel, text in files.items():
        if rel.endswith((".js", ".css")):
            out[rel] = done[rel]
        elif rel.endswith(".html"):
            keys = inline.get(rel, {})
            parts, at = [], 0
            for i, mm in enumerate(SCRIPT_OR_STYLE.finditer(text)):
                if i not in keys:
                    continue
                body = done[keys[i]].strip("\n")
                if re.search(r"</(?:script|style)", body, re.I):
                    raise PublicBuildError(f"{rel}: an inline block would close its element early after esbuild")
                start, end = (mm.start(2), mm.end(2)) if mm.group(1) is not None else (mm.start(5), mm.end(5))
                parts.append(text[at:start])
                parts.append(body)
                at = end
            parts.append(text[at:])
            out[rel] = strip_html_comments("".join(parts))
        else:
            out[rel] = text
    return out


def node_check(out: Path, files: list[str]) -> list[str]:
    findings = []
    for rel in files:
        if rel.endswith(".js"):
            proc = subprocess.run(["node", "--check", str(out / rel)], capture_output=True, text=True, timeout=60)
            if proc.returncode != 0:
                findings.append(f"node --check {rel}: {proc.stderr.strip()[-300:]}")
    return findings


# ---------- checks ----------
ENGINE_TEXT = (ENGINE_MARKER, "legacyEngine", 'id="players-data"', 'id="methodology-data"', "TradeValueModel",
               "window.ValueModel", "ddf-engine.js", "comparison-sources", "assets/history/", "modules/")
ABS_URL = re.compile(r"""(?:href|src|action)\s*=\s*["']?\s*(?:https?:)?//([^/"'\s>]+)|url\(\s*["']?(?:https?:)?//([^/"')\s]+)""", re.I)
ALLOWED_HOSTS = frozenset({"fonts.googleapis.com", "fonts.gstatic.com"})


def structure_findings(out: Path, m: dict) -> list[str]:
    findings = []
    expected = set(shipped_files(m)) | {"_headers", *SKILL_FILES}
    for p in sorted(out.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(out).as_posix()
        if rel.startswith("data/"):
            continue   # data/ is checked by public_data_schema.check_data_dir (build_public_data)
        if rel not in expected:
            findings.append(f"allowlist: {rel} is not in the manifest")
            continue
        if not rel.endswith(TEXT_EXT) or rel.endswith(".md"):
            continue
        text = p.read_text(encoding="utf-8")
        for t in ENGINE_TEXT:
            if t in text:
                findings.append(f"engine: {rel} carries {t!r}")
        for mm in ABS_URL.finditer(text):
            host = (mm.group(1) or mm.group(2) or "").lower()
            if host not in ALLOWED_HOSTS:
                findings.append(f"absolute link: {rel} -> {host}")
        left = PLACEHOLDER.search(text)
        if left:
            findings.append(f"placeholder: {rel} still has {left.group(0)}")
        if rel.endswith(".html") and m["noindex"] and 'name="robots" content="noindex' not in text:
            findings.append(f"noindex: {rel} has no robots noindex")
    for rel in sorted(expected - {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}):
        findings.append(f"allowlist: {rel} is in the manifest but was not written")
    return findings


def denylist_findings(out: Path, m: dict) -> list[str]:
    """tools/public_preview_denycheck.py over every shipped text file except Markdown (the sha-pinned manifesto) and the
    files a later lane still owns (manifest `pending`). data/ is scanned by public_data_schema."""
    skip = set(pending_files(m))
    with tempfile.TemporaryDirectory(prefix="public-scan-") as tmp:
        n = 0
        for rel in [*shipped_files(m), "skill.txt"]:
            if rel in skip or rel.endswith(".md") or not rel.endswith(TEXT_EXT):
                continue
            src = out / rel
            if src.is_dir() or not src.exists():
                continue
            (Path(tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, Path(tmp) / rel)
            n += 1
        # The one address the pages may carry that the denylist would stop: this build's own endpoint, where the engine names it.
        allow = ["--values-url", m["addresses"]["values_url"]] if m["addresses"].get("values_url") else []
        proc = subprocess.run([sys.executable, str(DENYCHECK), tmp, *allow], capture_output=True, text=True, timeout=600)
    # Exit 0 = clean, 1 = findings (the JEG-1907 wrapper; the legacy checker exits 0 either way), else it did not run.
    total = re.search(r"^TOTAL (\d+)", proc.stdout, re.M)
    if proc.returncode not in (0, 1) or not total:
        return [f"denycheck did not run (rc={proc.returncode}): {(proc.stderr or proc.stdout)[-500:]}"]
    if int(total.group(1)) == 0:
        return []
    findings, current = [], None
    for line in proc.stdout.splitlines():
        if line.startswith("== "):                        # legacy: "== file:line" then "  HIT ..."
            current = line[3:].rsplit(":", 1)[0]
        elif line.strip().startswith("HIT"):
            findings.append(f"denylist: {current}: {line.strip()[4:][:200]}")
        elif re.match(r"[^\s:][^:]*: ", line) and not line.startswith(("TOTAL", "public_privacy:")):
            findings.append(f"denylist: {line[:200]}")     # JEG-1907: "file: finding"
    return findings or [f"denylist: TOTAL {total.group(1)}"]


# ---------- AI skill ----------
SKILL = CONFIG / "skill" / "SKILL.md"
SKILL_FILES = ("skill.txt", "skill.zip")   # the same text twice: .txt is what the source-name scans read


def write_skill(out: Path, m: dict) -> None:
    """The public "Data Driven Football" AI skill the prompt links to (addresses.skill_url)."""
    text = render_placeholders(SKILL.read_text(encoding="utf-8"), "skill", m, None)
    (out / "skill.txt").write_text(text, encoding="utf-8")
    # A skill zip holds one folder with SKILL.md. Fixed timestamp, so the file changes only when the text does.
    info = zipfile.ZipInfo("data-driven-football/SKILL.md", date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
    with zipfile.ZipFile(out / "skill.zip", "w") as zf:
        zf.writestr(info, text)


def tree_hashes(out: Path) -> dict[str, str]:
    return {p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.rglob("*")) if p.is_file()}


# ---------- build ----------
def transform(m: dict, entries: list[dict], dist: Path, tag: str | None, notice: str | None,
              strict: bool = True) -> tuple[dict, dict, list]:
    """Steps 1-7 in memory: ({rel: text}, {rel: source path of a binary or a folder copy}, string-count findings)."""
    routes = public_routes(m)
    texts, raw, findings = {}, {}, []
    for rel in shipped_files(m):
        if rel in m["derived"]:
            continue
        src = source_path(m, rel, dist)
        if not src.exists():
            raise PublicBuildError(f"{rel}: missing at {src}")
        if rel.endswith(".md"):
            sha = hashlib.sha256(src.read_bytes()).hexdigest()
            if m.get("pinned", {}).get(rel) != sha:
                raise PublicBuildError(f"{rel}: Markdown ships only sha-pinned (manifest `pinned`), this copy is {sha}")
        if src.is_dir() or not rel.endswith(TEXT_EXT) or rel.endswith(".md"):
            raw[rel] = src   # images, the sha-pinned manifesto: copied as they are
            continue
        text = apply_fences(src.read_text(encoding="utf-8"), rel)
        if rel == "site.js":
            text = final_week.page_text(text)
        text, f = apply_strings(text, rel, entries)
        findings += f
        if rel.endswith(".html"):
            text = engine_swap(text, rel)
            text = page_steps(text, rel, tag, routes)
        elif rel.endswith(".js") and rel not in NO_REWRITE:
            text = rewrite_links(text, routes)
        texts[rel] = render_placeholders(text, rel, m, notice)
    # pages named by a string-table count that this lane does not ship are a stale pin
    for e in entries:
        for rel in e["count"]:
            if rel not in texts:
                findings.append(f"{e['id']}: pins {rel}, which this build does not ship from a source")
    for rel, src in m["derived"].items():
        texts[rel] = page_steps(guide_page(texts[src], src), rel, tag, routes)
    if findings or not strict:
        return texts, raw, findings
    texts = strip_comments(texts)
    if m["noindex"]:
        texts = {rel: noindex_html(t, rel) if rel.endswith(".html") else t for rel, t in texts.items()}
    return texts, raw, findings


def build(dist: Path = DIST, out: Path = OUT, tag: str | None = None, cells: list[str] | None = None,
          cache: Path | None = None, receipt: Path | None = RECEIPT, manifest: Path = MANIFEST,
          strings: Path = STRINGS) -> Path:
    dist, out = Path(dist).resolve(), Path(out).resolve()
    if out == dist or dist in out.parents or out in dist.parents:
        raise PublicBuildError(f"out {out} overlaps dist {dist}; the public build never writes dist/")
    if not (dist / "index.html").exists():
        raise PublicBuildError(f"{dist} is not a built site (run make sync first)")
    from build_public_data import PublicDataError, build as build_public_data
    m = load_manifest(manifest)
    entries = load_strings(strings)
    tag = tag or build_tag(dist)
    tmp = out.parent / f".{out.name}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        try:
            build_public_data(dist, tmp / "data", cells=cells, cache=cache)
        except PublicDataError as exc:
            raise PublicBuildError(str(exc)) from exc
        notice = json.loads((tmp / "data" / "grid.json").read_text(encoding="utf-8")).get("notice")
        texts, raw, findings = transform(m, entries, dist, tag, notice)
        if findings:
            raise PublicBuildError("string table:\n  " + "\n  ".join(findings[:60]))
        for rel, text in texts.items():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(text, encoding="utf-8")
        for rel, src in raw.items():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, tmp / rel, ignore=shutil.ignore_patterns("README.md", ".DS_Store"))
            else:
                shutil.copy2(src, tmp / rel)
        write_skill(tmp, m)
        if m["noindex"]:
            (tmp / "_headers").write_text("/*\n  X-Robots-Tag: noindex\n", encoding="utf-8")
        else:
            (tmp / "_headers").write_text("", encoding="utf-8")
        findings = node_check(tmp, list(texts)) + structure_findings(tmp, m) + denylist_findings(tmp, m)
        if findings:
            raise PublicBuildError(f"public check: {len(findings)} findings\n  " + "\n  ".join(findings[:80]))
        if out.exists():
            shutil.rmtree(out)
        tmp.rename(out)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(out, ignore_errors=True)
        raise
    if receipt is not None:
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(json.dumps({"build": tag, "lane": m.get("lane"), "findings": 0,
                                       "pending": m["pending"], "files": tree_hashes(out)},
                                      indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return out


def check_files(rels: list[str], dist: Path = DIST, manifest: Path = MANIFEST, strings=STRINGS) -> list[str]:
    """Author's check for a few files, without data or output: steps 1-8 in memory for every shipped file, then the
    string-table counts, node --check and the source-name scan for `rels` only. Returns the findings."""
    m, entries = load_manifest(manifest), load_strings(strings)
    notice = json.loads((CONFIG / "market_basis.json").read_text(encoding="utf-8")).get("notice")
    texts, raw, findings = transform(m, entries, dist, build_tag(dist), notice, strict=False)
    findings = [f for f in findings if any(f": {r} " in f for r in rels)]
    texts = {r: t for r, t in strip_comments({r: texts[r] for r in rels if r in texts}).items()}
    with tempfile.TemporaryDirectory(prefix="public-check-") as tmp:
        for rel, text in texts.items():
            (Path(tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(tmp) / rel).write_text(text, encoding="utf-8")
        findings += node_check(Path(tmp), list(texts))
        only = dict(m, files=[r for r in m["files"] if r in texts], pages=[r for r in m["pages"] if r in texts],
                    v2_files=[r for r in m["v2_files"] if f"v2/{r}" in texts],
                    generated=[r for r in m["generated"] if r in texts], dist_files=[], pending={})
        findings += denylist_findings(Path(tmp), only)
    return findings


def counts_report(dist: Path = DIST, manifest: Path = MANIFEST, strings=STRINGS) -> list[str]:
    """Each entry's actual match count per shipped file (after fences, in table order) next to its pin, for authors
    updating strings.json. Only lines that differ from the pin are returned."""
    m, entries = load_manifest(manifest), load_strings(strings)
    lines = []
    for rel in shipped_files(m):
        if rel in m["derived"]:
            continue
        src = source_path(m, rel, dist)
        if not src.is_file() or not rel.endswith(TEXT_EXT) or rel.endswith(".md"):
            continue
        text = apply_fences(src.read_text(encoding="utf-8"), rel)
        for e in entries:
            if e.get("kind", "text") == "block":
                got = len(_block_re(e["selector"]).findall(text))
            else:
                got = text.count(e["find"])
                text = text.replace(e["find"], e["replace"])
            if got != e["count"].get(rel, 0):
                lines.append(f"{e['id']}\t{rel}\tactual {got}\tpinned {e['count'].get(rel, 0)}")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--dist", type=Path, default=DIST)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--cells", help="only these grid cells (comma separated); default the whole grid")
    ap.add_argument("--no-cache", action="store_true", help="rebuild the data instead of reusing build/public-cache")
    ap.add_argument("--counts", action="store_true", help="print string-table counts that differ from their pins, build nothing")
    ap.add_argument("--check", nargs="+", metavar="REL", help="check only these shipped files (counts, node --check, "
                    "source-name scan), build nothing")
    ap.add_argument("--strings", type=Path, action="append", help="string table(s) to use (default config/public_build/strings.json)")
    args = ap.parse_args(argv)
    strings = args.strings or STRINGS
    if args.check:
        findings = check_files(args.check, args.dist, strings=strings)
        print("\n".join(findings) or f"{len(args.check)} files: no findings")
        return 1 if findings else 0
    if args.counts:
        lines = counts_report(args.dist, strings=strings)
        print("\n".join(lines) or "every string-table count matches its pin")
        return 1 if lines else 0
    from build_public_data import CACHE as DATA_CACHE
    try:
        out = build(args.dist, args.out, cells=args.cells.split(",") if args.cells else None,
                    cache=None if args.no_cache else DATA_CACHE, strings=strings,
                    receipt=RECEIPT if args.out.resolve() == OUT.resolve() else None)
    except PublicBuildError as exc:
        print(f"build_public_site: FAILED\n{exc}", file=sys.stderr)
        return 1
    print(f"Wrote {out} ({sum(1 for p in out.rglob('*') if p.is_file())} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
