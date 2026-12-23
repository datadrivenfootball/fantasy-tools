#!/usr/bin/env python3
"""Draft-only gate helper (JEG-1955).

A PR is draft-only when every changed path matches at least one of:
  app/draft/**           any file under app/draft/
  docs/draft-tool/**     any file under docs/draft-tool/
  tests/test_draft_*     files in tests/ starting with test_draft_
  tests/draft_*          files in tests/ starting with draft_
  tools/draft_*          files in tools/ starting with draft_

A draft-only PR runs the draft-lane gate (~5 min) instead of the full gate.

Usage:
  draft_gate.py --check-draft-only <file>   # file: one path per line; exits 0 if all match
  draft_gate.py --steps <repo>              # print JSON step list for the draft gate
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# A path is in the draft lane if it starts with one of these.
DRAFT_PREFIXES: tuple[str, ...] = (
    "app/draft/",
    "docs/draft-tool/",
    "tests/test_draft_",
    "tests/draft_",
    "tools/draft_",
)


def is_draft_only(changed: list[str]) -> bool:
    """Return True when every path in `changed` matches a draft-lane prefix.

    An empty list returns False: a PR with no changed files is not a valid
    draft-only gate candidate.
    """
    if not changed:
        return False
    for raw in changed:
        path = raw.strip()
        if not path:
            continue
        if not any(path.startswith(p) for p in DRAFT_PREFIXES):
            return False
    return True


def _registry_run_lines(repo: Path) -> tuple[list[str], list[str]]:
    """Return (non_publish_runs, publish_runs) from tests/registry/draft_*.txt."""
    registry = repo / "tests" / "registry"
    non_publish: list[str] = []
    publish: list[str] = []
    for entry in sorted(registry.glob("draft_*.txt")):
        lines = [
            ln.strip()
            for ln in entry.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        runs = [ln[len("run:"):].strip() for ln in lines if ln.startswith("run:")]
        if entry.name == "draft_publish.txt":
            publish.extend(runs)
        else:
            non_publish.extend(runs)
    return non_publish, publish


def draft_steps(repo: Path) -> list[dict]:
    """Return the ordered step list for the draft gate.

    Order follows the ticket (JEG-1955):
    1. Draft test suites (all draft_*.txt entries except draft_publish.txt).
    2. dist/draft/ build  (pipelines/build_draft_page.py).
    3. Page render test   (draft_publish.txt).
    """
    non_publish, publish = _registry_run_lines(repo)

    steps: list[dict] = []
    for run in non_publish:
        steps.append({"check": "draft-lane", "name": run, "run": run,
                      "env": {}, "blocking": True})
    steps.append({
        "check": "draft-lane",
        "name": "build dist/draft/",
        "run": "python3 pipelines/build_draft_page.py",
        "env": {},
        "blocking": True,
    })
    for run in publish:
        steps.append({"check": "draft-lane", "name": run, "run": run,
                      "env": {}, "blocking": True})
    return steps


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    mode = sys.argv[1]

    if mode == "--check-draft-only":
        path = sys.argv[2] if len(sys.argv) > 2 else "-"
        fh = open(path) if path != "-" else sys.stdin
        changed = [ln.strip() for ln in fh if ln.strip()]
        if path != "-":
            fh.close()
        sys.exit(0 if is_draft_only(changed) else 1)

    if mode == "--steps":
        repo = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path(".").resolve()
        print(json.dumps(draft_steps(repo), indent=1))
        return

    print(f"Unknown argument: {mode}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
