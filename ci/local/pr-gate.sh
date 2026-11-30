#!/usr/bin/env bash
# ci/local/pr-gate.sh – local stand-in for the required PR checks `preview` and `v2-render`.
#
# GitHub Actions is down for the flagged org (JEG-1749). Jeremy, 2026-11-29: "Local
# gate is enough" – an agent may `gh pr merge --admin` once this gate passes at the
# PR's head commit. Steps are read from the workflow files by gate_steps.py.
#
# Usage (from a checkout of the PR branch, rebased onto origin/main):
#   bash ci/local/pr-gate.sh            # gates HEAD
#   bash ci/local/pr-gate.sh <commit>   # gates another commit
# Exit 0 only when every blocking step passed. Prints "PR GATE PASSED <sha>" last.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REF="${1:-HEAD}"
SHA="$(git rev-parse --verify "${REF}^{commit}")"
SHORT="${SHA:0:9}"
GATE_HOME="${HOME}/ddf-runner/gates"
VENV="${GATE_HOME}/venv"
WT="${GATE_HOME}/wt-${SHORT}-$$"
LOG_DIR="${HOME}/Library/Logs/ddf-runner"
LOG="${LOG_DIR}/$(date -u '+%Y%m%dT%H%M%SZ')-pr-gate-${SHORT}.log"
PY="${DDF_PYTHON:-/opt/homebrew/bin/python3.12}"

mkdir -p "${GATE_HOME}/results" "${LOG_DIR}"

if [ -n "$(git status --porcelain --untracked-files=no)" ] && [ "${REF}" = "HEAD" ]; then
  echo "pr-gate: note – uncommitted changes are NOT gated; the gate runs on commit ${SHORT}" >&2
fi
# Like main's ruleset (strict status checks off), an up-to-date base is not required:
# runner jobs push data commits to main every few minutes. Warn when the base is behind.
if git fetch -q origin main 2>/dev/null && ! git merge-base --is-ancestor origin/main "${SHA}"; then
  behind="$(git rev-list --count "${SHA}..origin/main")"
  echo "pr-gate: note – ${SHORT} is ${behind} commit(s) behind origin/main; merge or rebase first if they touch code" >&2
fi

# One venv for the gate: Python 3.12 + the Playwright build CI pins (1.49.1) + PyYAML.
if [ ! -x "${VENV}/bin/python" ]; then
  "${PY}" -m venv "${VENV}"
fi
"${VENV}/bin/python" -m pip install --quiet --disable-pip-version-check playwright==1.49.1 pyyaml
"${VENV}/bin/python" -m playwright install chromium >/dev/null

cleanup() { git worktree remove --force "${WT}" >/dev/null 2>&1 || rm -rf "${WT}"; }
trap cleanup EXIT
git worktree add -q --detach "${WT}" "${SHA}"

STEPS_JSON="$("${VENV}/bin/python" "${SCRIPT_DIR}/gate_steps.py" "${WT}")"
COUNT="$(printf '%s' "${STEPS_JSON}" | "${VENV}/bin/python" -c 'import json,sys; print(len(json.load(sys.stdin)))')"

export PATH="${VENV}/bin:${PATH}"
export RENDER_TESTS_REQUIRED=1 CI=true
GH_FILES="$(mktemp -d)"
export GITHUB_OUTPUT="${GH_FILES}/output" GITHUB_ENV="${GH_FILES}/env" GITHUB_STEP_SUMMARY="${GH_FILES}/summary"

echo "PR gate for ${SHA} (${COUNT} steps). Full log: ${LOG}" | tee -a "${LOG}"
failed=()
for i in $(seq 0 $((COUNT - 1))); do
  step="$(printf '%s' "${STEPS_JSON}" | python -c "import json,sys; print(json.dumps(json.load(sys.stdin)[${i}]))")"
  name="$(printf '%s' "${step}" | python -c 'import json,sys; s=json.load(sys.stdin); print(s["check"] + ": " + s["name"])')"
  blocking="$(printf '%s' "${step}" | python -c 'import json,sys; print(json.load(sys.stdin)["blocking"])')"
  script="${GH_FILES}/step-${i}.sh"
  printf '%s' "${step}" | python -c '
import json, shlex, sys
s = json.load(sys.stdin)
lines = ["set -eo pipefail"] + [f"export {k}={shlex.quote(v)}" for k, v in s["env"].items()] + [s["run"]]
print("\n".join(lines))' > "${script}"
  start=$(date +%s)
  echo "=== ${name}" >> "${LOG}"
  if (cd "${WT}" && bash "${script}") >> "${LOG}" 2>&1; then
    printf 'PASS  %4ss  %s\n' "$(( $(date +%s) - start ))" "${name}" | tee -a "${LOG}"
  elif [ "${blocking}" = "True" ]; then
    printf 'FAIL  %4ss  %s\n' "$(( $(date +%s) - start ))" "${name}" | tee -a "${LOG}"
    failed+=("${name}")
  else
    printf 'WARN  %4ss  %s (continue-on-error in CI)\n' "$(( $(date +%s) - start ))" "${name}" | tee -a "${LOG}"
  fi
done
rm -rf "${GH_FILES}"

if [ "${#failed[@]}" -gt 0 ]; then
  echo "PR GATE FAILED ${SHA}: ${#failed[@]} blocking step(s) failed. See ${LOG}" | tee -a "${LOG}"
  echo "failed ${SHA} $(date -u '+%Y-%m-%dT%H:%M:%SZ') ${LOG}" > "${GATE_HOME}/results/${SHA}"
  exit 1
fi
echo "passed ${SHA} $(date -u '+%Y-%m-%dT%H:%M:%SZ') ${LOG}" > "${GATE_HOME}/results/${SHA}"
echo "PR GATE PASSED ${SHA}" | tee -a "${LOG}"
