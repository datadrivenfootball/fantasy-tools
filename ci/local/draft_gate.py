#!/usr/bin/env python3
"""Draft-only gate helper (JEG-1955).

A PR is draft-only when it changes at least one draft path and nothing outside
the draft and support paths.

Draft paths:
  app/draft/**           any file under app/draft/
  docs/draft-tool/**     any file under docs/draft-tool/
  tests/test_draft_*     files in tests/ starting with test_draft_
  tests/draft_*          files in tests/ starting with draft_
  tools/draft_*          files in tools/ starting with draft_
Support paths, accepted only next to a draft path (Jeremy, 2026-12-23):
  docs/claude-log/**     session logs
  tests/registry/draft_* registry entries for draft suites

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

# Accepted alongside a draft path, never on their own: a log-only PR says
# nothing about the draft tool, so it takes the full gate.
SUPPORT_PREFIXES: tuple[str, ...] = (
    "docs/claude-log/",
    "tests/registry/draft_",
)

# A malformed or duplicate entry stops every shard on main, so the draft gate
# checks the whole registry, not only the draft entries it runs.
REGISTRY_CHECK = (
    "python3 -c \"import sys; sys.path.insert(0, 'tests/registry'); import run; "
    "run.check_duplicates(run.load_entries(run.REGISTRY_DIR), run.MAKEFILE)\""
)


def is_draft_only(changed: list[str]) -> bool:
    """Return True when `changed` has a draft path and only draft or support paths.

    An empty list returns False: a PR with no changed files is not a valid
    draft-only gate candidate.
    """
    paths = [p for p in (raw.strip() for raw in changed) if p]
    if not any(p.startswith(DRAFT_PREFIXES) for p in paths):
        return False
    return all(p.startswith(DRAFT_PREFIXES + SUPPORT_PREFIXES) for p in paths)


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
    1. Registry check      (every entry parses, none repeats a Makefile command).
    2. Draft test suites   (all draft_*.txt entries except draft_publish.txt).
    3. dist/draft/ build   (pipelines/build_draft_page.py).
    4. Page render test    (draft_publish.txt).
    """
    non_publish, publish = _registry_run_lines(repo)

    steps: list[dict] = [{"check": "draft-lane", "name": "registry check",
                          "run": REGISTRY_CHECK, "env": {}, "blocking": True}]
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
