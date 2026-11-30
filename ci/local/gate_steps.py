#!/usr/bin/env python3
"""Print the required-check steps (preview, v2-render) as JSON for ci/local/pr-gate.sh.

GitHub Actions is down for the flagged org (JEG-1749), so the required checks
`preview` and `v2-render` cannot run. Jeremy, 2026-11-29: "Local gate is enough".
This reads the steps from the workflow files themselves, so the local gate
follows any change to CI instead of drifting from a copied list.

Kept: every `run:` step after the Playwright browser install in each job (the
PR-state and docs-only steps before it only decide whether CI should spend time).
Dropped: `uses:` steps (cache, artifact upload, PR comment). The `make
test-core` step stands in for preview's five test-core shards, which together
are exactly test-core (tests/test_validate_shards.py).
"""
import json
import sys
from pathlib import Path

import yaml

CHECKS = [
    # (workflow file, job id, name of the browser-install step that starts the real work)
    (".github/workflows/preview.yml", "preview-build", "Browser for the render tests"),
    (".github/workflows/v2-render-test.yml", "render-tests", "Browser for the render test"),
]


def job_steps(repo, workflow, job_id, start_after):
    doc = yaml.safe_load((repo / workflow).read_text())
    steps = doc["jobs"][job_id]["steps"]
    names = [s.get("name") for s in steps]
    if start_after not in names:
        raise SystemExit(f"gate_steps: '{start_after}' not found in {workflow}:{job_id}; update CHECKS")
    out = []
    for step in steps[names.index(start_after) + 1:]:
        if "run" not in step:
            continue
        run = step["run"]
        env = {k: str(v) for k, v in (step.get("env") or {}).items()}
        if "${{" in run or any("${{" in v for v in env.values()):
            raise SystemExit(f"gate_steps: step '{step.get('name') or run[:40]}' in {workflow} uses a "
                             "GitHub expression; teach gate_steps.py how to run it locally")
        out.append({
            "check": job_id,
            "name": step.get("name") or run.strip().splitlines()[0][:80],
            "run": run,
            "env": env,
            "blocking": not step.get("continue-on-error", False),
        })
    return out


def main():
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    preview = job_steps(repo, *CHECKS[0])
    preview.append({"check": "preview-shard", "name": "make test-core (all preview shards)",
                    "run": "make test-core", "env": {}, "blocking": True})
    print(json.dumps(preview + job_steps(repo, *CHECKS[1]), indent=1))


if __name__ == "__main__":
    main()
