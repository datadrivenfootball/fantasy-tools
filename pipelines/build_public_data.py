"""JEG-1905: write and check the public build's data files (dist-public/data/), spec docs/public-build-spec.md section 4.

One pipeline path with the answers tables (Q4 A, Jeremy 2026-12-10): pipelines/answer_tables.cjs --profile public
--prior 1 runs get-values' own pipeline over this build's dist/ for every grid cell, plus the week before through
analysis.ts priorBlock. The files are checked by public_data_schema.check_data_dir (allowlist, precision, source text,
fingerprints against the same build's source bundle); any finding raises PublicDataError and removes the output.

The checked files are cached in build/public-cache/, keyed like build_answers_pages.cache_key (build tag, the dist
files the tables are made from, the day, node's version, the code), so a second run on the same build copies them.

This step only reads dist/. PR-C's build_public_site.py calls build(dist, out=<dist-public>/data). On its own:
    python3.12 pipelines/build_public_data.py            (writes dist-public/data; PUBLIC_CELLS=a,b limits the cells)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
OUT = ROOT / "dist-public" / "data"
CACHE = ROOT / "build" / "public-cache"
sys.path.insert(0, str(ROOT / "pipelines"))
from answers_privacy import source_columns  # noqa: E402
from build_answers_pages import NODE, TABLES, build_tag, cache_key  # noqa: E402
from public_data_schema import check_data_dir  # noqa: E402

PROFILE = "public"
CODE_INPUTS = ("pipelines/build_public_data.py", "pipelines/public_data_schema.py",
               "supabase/functions/get-values/analysis.ts", "config/public_build/market_basis.json")


class PublicDataError(RuntimeError):
    pass


def write_data(dist: Path, out: Path, cells: list[str] | None = None) -> None:
    cmd = [*NODE, str(TABLES), "--profile", PROFILE, "--prior", "1", "--dist", str(dist), "--out", str(out)]
    if cells:
        cmd += ["--cells", ",".join(cells)]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=2400)  # a slow build on a busy Mac is not a hung one (JEG-2114)
    if proc.returncode != 0:
        raise PublicDataError(f"answer_tables --profile public failed (rc={proc.returncode}): {proc.stderr[-1500:]}")
    print(proc.stderr.strip())


def complete(data: Path) -> bool:
    """Every cell grid.json lists has its file, plus players.json."""
    try:
        cells = json.loads((data / "grid.json").read_text(encoding="utf-8"))["cells"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return (data / "players.json").exists() and all((data / f"{c}.json").exists() for c in cells)


def build(dist: Path = DIST, out: Path = OUT, cells: list[str] | None = None, cache: Path | None = CACHE) -> Path:
    if out.exists():
        shutil.rmtree(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tag = build_tag(dist)
    key = cache_key(dist, tag, cells, profile=PROFILE, extra_code=CODE_INPUTS) if cache else None
    hit = cache / key if key else None
    if hit and (hit / "checked").exists() and not complete(hit / "data"):
        shutil.rmtree(hit, ignore_errors=True)   # a partial cache is rebuilt, never published
    reused = bool(hit and (hit / "checked").exists())
    if reused:
        shutil.copytree(hit / "data", out)
        print(f"answer_tables (public): reused the checked data ({key})")
    else:
        out.mkdir()
        write_data(dist, out, cells)
    bundle = json.loads((dist / "assets" / "comparison-sources-data.json").read_text(encoding="utf-8"))
    findings = check_data_dir(out, source_columns(bundle), fingerprint_every=0 if reused else 1,
                              raw_columns=source_columns(bundle, digits=None))
    if findings:
        shutil.rmtree(out, ignore_errors=True)
        raise PublicDataError("public data check failed:\n  " + "\n  ".join(findings[:40]))
    if hit and not reused:
        shutil.rmtree(cache, ignore_errors=True)   # keep only the current data
        shutil.copytree(out, hit / "data")
        (hit / "checked").write_text("ok\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    only = os.environ.get("PUBLIC_CELLS")
    print(f"Wrote {build(cells=only.split(',') if only else None)}")
