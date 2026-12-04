#!/usr/bin/env python3
"""Print the PR-check steps as JSON for ci/local/pr-gate.sh.

GitHub Actions is down for the flagged org (JEG-1749), so no PR check runs.
Jeremy, 2026-11-29: "Local gate is enough". This reads the steps from the
workflow files themselves, so the local gate follows any change to CI instead
of drifting from a copied list.

Covered (JEG-1754): the required checks `preview` and `v2-render`, plus every
other workflow GitHub ran on pull requests: waivers-mutation-offline on every
PR, and main-writer-checks, jeg1140-settings-render and
jeg1265-values-fieldnotes when the PR touches their `paths:`.

Kept: `run:` steps (after the browser install where one is named; the steps
before it only decide whether CI should spend time). Dropped: `uses:` steps
(checkout, setup, cache, artifact upload, PR comment). The test-core step
stands in for preview's five test-core shards, which together are exactly
test-core (tests/test_validate_shards.py). It runs through tests/run_suite.py,
which runs every test-core line and lists every failure, because `make
test-core` stops at the first one and hid about 40 failures behind it (JEG-1791).

Usage: gate_steps.py <worktree> [changed-files-file]
Without a changed-files list every path-filtered workflow is included.
"""
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ghglob import paths_selected, workflow_triggers  # noqa: E402

CHECKS = [
    # (workflow file, job id, name of the step after which the real work starts, or None)
    (".github/workflows/preview.yml", "preview-build", "Browser for the render tests"),
    (".github/workflows/v2-render-test.yml", "render-tests", "Browser for the render test"),
    (".github/workflows/waivers-mutation-offline.yml", "waivers-mutation-offline", None),
    (".github/workflows/main-writer-checks.yml", "security-contracts", None),
    (".github/workflows/jeg1140-settings-render.yml", "settings-render", None),
    (".github/workflows/jeg1265-values-fieldnotes.yml", "values-fieldnotes", None),
]

# GitHub expressions with a local meaning. pr-gate.sh exports RUNNER_TEMP.
EXPRESSIONS = {"${{ runner.temp }}": "${RUNNER_TEMP}"}


def localize(text, where):
    for expr, local in EXPRESSIONS.items():
        text = text.replace(expr, local)
    if "${{" in text:
        raise SystemExit(f"gate_steps: {where} uses a GitHub expression; teach gate_steps.py how to run it locally")
    return text


def job_steps(repo, workflow, job_id, start_after):
    doc = yaml.safe_load((repo / workflow).read_text())
    steps = doc["jobs"][job_id]["steps"]
    if start_after is not None:
        names = [s.get("name") for s in steps]
        if start_after not in names:
            raise SystemExit(f"gate_steps: '{start_after}' not found in {workflow}:{job_id}; update CHECKS")
        steps = steps[names.index(start_after) + 1:]
    out = []
    for step in steps:
        if "run" not in step:
            continue
        label = step.get("name") or step["run"].strip().splitlines()[0][:80]
        where = f"step '{label}' in {workflow}"
        out.append({
            "check": job_id,
            "name": label,
            "run": localize(step["run"], where),
            "env": {k: localize(str(v), where) for k, v in (step.get("env") or {}).items()},
            "blocking": not step.get("continue-on-error", False),
        })
    return out


def selected(repo, workflow, changed):
    if changed is None:
        return True
    trigger = workflow_triggers(yaml.safe_load((repo / workflow).read_text())).get("pull_request")
    return paths_selected(trigger if isinstance(trigger, dict) else None, changed)


def main():
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    changed = None
    if len(sys.argv) > 2:
        changed = [line for line in Path(sys.argv[2]).read_text().splitlines() if line]
    steps = []
    for workflow, job_id, start_after in CHECKS:
        if not (repo / workflow).exists() or not selected(repo, workflow, changed):
            continue
        steps += job_steps(repo, workflow, job_id, start_after)
        if job_id == "preview-build":
            steps.append({"check": "preview-shard", "name": "test-core, every failure (all preview shards)",
                          "run": "python3 tests/run_suite.py test-core", "env": {}, "blocking": True})
    print(json.dumps(steps, indent=1))


if __name__ == "__main__":
    main()
