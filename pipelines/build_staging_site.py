"""JEG-1824: the DDF staging site at /staging/ on the DDF address, kept out of search.

Jeremy, 2026-12-02: a staging site "accessible through essentially a ... slash staging type of
link", not part of the site's index, where the sign-in and the features after it are built and
audited before they move to the main site; and (relayed from the same call) "I want a staging
site for DDF so that as we make changes, we're able to audit them first before we push them to
the main site." Jeremy, 2026-12-02 12:28 UTC: a plain name like arc or draft, no random slug.

How it works (docs/staging-site.md):
  - The `staging` git branch is main plus whatever is waiting for audit. Work that should be seen
    before it ships merges into `staging`; once audited it goes to main through the normal gates.
  - `make sync` on that branch, with DDF_STAGING_BUILD=1, builds the whole site as usual. The
    signed-in app at account/ arrives with PR #1681 on the staging branch, not in this PR.
    Main's own build leaves it out.
  - The deploy builds main into dist/ and passes its gate, then runs
    `python3 pipelines/build_staging_site.py build --ref origin/staging`, which builds `staging`
    in a throwaway worktree and copies it to dist/staging/, kept out of search:
      * every page under /staging/ carries <meta name="robots" content="noindex, nofollow">,
        whatever site_noindex.SITE_NOINDEX says for the rest of the site;
      * dist/_headers sends X-Robots-Tag: noindex, nofollow for /staging/* (Cloudflare Pages reads
        _headers from the output folder), which also covers scripts, data and the zip;
      * the staging copy's robots.txt, sitemaps and _headers are dropped, and nothing lists the
        folder (a robots Disallow would stop crawlers from seeing the noindex, so it is not used).
One deploy publishes both, so /staging/ is never more than one deploy behind its branch.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from site_noindex import noindex_html  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "staging"
STAGING_BUILD_ENV = "DDF_STAGING_BUILD"
# Never copied into /staging/: only the host root's robots.txt and sitemaps are read, and the
# staging copy's own _headers would not apply under a sub-folder anyway.
DROP = re.compile(r"^(robots\.txt|sitemap[^/]*\.xml|_headers|_redirects)$")

HEADERS_BEGIN = "# staging (JEG-1824): begin"
HEADERS_END = "# staging (JEG-1824): end"
HEADERS_BLOCK = f"""{HEADERS_BEGIN}
/{PREFIX}/*
  X-Robots-Tag: noindex, nofollow
  Cache-Control: no-cache
{HEADERS_END}
"""


def write_headers(dist: Path) -> None:
    """Add (or replace) the staging block in dist/_headers, keeping anything else in it."""
    path = dist / "_headers"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    text = re.sub(rf"{re.escape(HEADERS_BEGIN)}.*?{re.escape(HEADERS_END)}\n?", "", text, flags=re.S)
    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text + HEADERS_BLOCK, encoding="utf-8")


def assemble(staging_dist: Path, dist: Path) -> Path:
    """Copy the staging branch's built site to dist/staging/, every page noindex, and mark the folder in _headers."""
    staging_dist, dist = Path(staging_dist).resolve(), Path(dist).resolve()
    if not (staging_dist / "index.html").exists():
        raise SystemExit(f"staging build has no index.html: {staging_dist}")
    if staging_dist == dist or dist in staging_dist.parents or staging_dist in dist.parents:
        raise SystemExit("the staging build and the site build must be separate folders")
    out = dist / PREFIX
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(staging_dist, out, ignore=lambda d, names: [n for n in names if Path(d) == staging_dist and DROP.match(n)])
    for page in out.rglob("*.html"):
        rel = page.relative_to(dist).as_posix()
        page.write_text(noindex_html(page.read_text(encoding="utf-8"), rel), encoding="utf-8")
    write_headers(dist)
    return out


def build_branch(ref: str, dist: Path, repo: Path = ROOT, run=subprocess.run) -> Path:
    """Build `ref` (normally origin/staging) in its own throwaway checkout and assemble it into dist/staging/.

    The checkout is a detached git worktree, so the main checkout and its dist/ are never touched
    until the finished staging build is copied in. The worktree is removed afterwards either way.
    """
    work = Path(tempfile.mkdtemp(prefix="ddf-staging-"))
    tree = work / "repo"
    try:
        run(["git", "-C", str(repo), "worktree", "add", "--detach", str(tree), ref], check=True)
        env = dict(os.environ, **{STAGING_BUILD_ENV: "1"})
        run(["make", "sync"], cwd=str(tree), env=env, check=True)
        return assemble(tree / "dist", dist)
    finally:
        run(["git", "-C", str(repo), "worktree", "remove", "--force", str(tree)], check=False)
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("assemble", help="copy a built staging site into <dist>/staging/")
    a.add_argument("--staging-dist", required=True, type=Path)
    a.add_argument("--into", default=ROOT / "dist", type=Path)
    b = sub.add_parser("build", help="build a branch in its own checkout, then assemble it")
    b.add_argument("--ref", default="origin/staging")
    b.add_argument("--into", default=ROOT / "dist", type=Path)
    args = ap.parse_args(argv)
    out = assemble(args.staging_dist, args.into) if args.cmd == "assemble" else build_branch(args.ref, args.into)
    print(f"staging: {sum(1 for _ in out.rglob('*.html'))} pages at {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
