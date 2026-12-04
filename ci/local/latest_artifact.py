#!/usr/bin/env python3
"""Print the artifact zips the local runner kept for one workflow, newest first.

JEG-1780. On the local runner (docs/local-runner.md) a workflow's
actions/upload-artifact goes to act's artifact server, which writes it under
~/ddf-runner/artifacts/<UTC ts>[-<pid>]-<workflow file>/<run>/<name>/<name>.zip.
GitHub's artifact API never sees those files, so rebuild-chain.yml's lookup of
the latest `espn-projections` artifact kept finding the last GitHub-hosted
scrape (2026-11-28) and the ESPN leg stayed on that snapshot after Actions
went off. The chain now asks this script first and validates each candidate
(pipelines/check_espn_bake_csv.py) before it uses one.

Prints nothing (exit 0) when the root does not exist, e.g. on a GitHub-hosted
runner, so the caller falls back to the GitHub artifact API.

Usage:
  python3 ci/local/latest_artifact.py --workflow espn-supabase-sync.yml \
      --name espn-projections [--root ~/ddf-runner/artifacts] [--limit 3]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

# run-workflow.sh names each run ${UTC_TS}-$$-${WORKFLOW_NAME} since JEG-1771
# (#1639); older runs are ${UTC_TS}-${WORKFLOW_NAME}. Match both, or every run
# after the rename is skipped and the chain keeps re-reading an old scrape.
RUN_DIR = re.compile(r"^(\d{8}T\d{6}Z)(?:-\d+)?-(.+)$")
DEFAULT_ROOT = Path(os.environ.get("HOME", "~")) / "ddf-runner" / "artifacts"


def artifact_zips(root: Path, workflow: str, name: str) -> list[Path]:
    """Every <name>.zip a run of `workflow` uploaded under `root`, newest run first."""
    if not root.is_dir():
        return []
    found = []
    for run in root.iterdir():
        m = RUN_DIR.match(run.name)
        if not m or m.group(2) != workflow or not run.is_dir():
            continue
        for path in run.glob(f"*/{name}/{name}.zip"):
            if path.is_file():
                found.append((m.group(1), str(path), path))
    return [path for _, _, path in sorted(found, reverse=True)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--workflow", required=True, help="workflow file name, e.g. espn-supabase-sync.yml")
    ap.add_argument("--name", required=True, help="artifact name, e.g. espn-projections")
    ap.add_argument("--limit", type=int, default=3)
    args = ap.parse_args(argv)
    for path in artifact_zips(args.root.expanduser(), args.workflow, args.name)[:max(args.limit, 0)]:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
