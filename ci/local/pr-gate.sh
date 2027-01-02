#!/usr/bin/env bash
# ci/local/pr-gate.sh – local stand-in for the required PR checks `preview` and `v2-render`.
#
# GitHub Actions is down for the flagged org (JEG-1749). Jeremy, 2026-11-29: "Local
# gate is enough" – an agent may `gh pr merge --admin` once this gate passes at the
# PR's head commit. Steps are read from the workflow files by gate_steps.py.
#
# Usage (from a checkout of the PR branch, with recent origin/main merged in):
#   bash ci/local/pr-gate.sh                    # gates HEAD
#   bash ci/local/pr-gate.sh <commit>           # gates another commit
#   bash ci/local/pr-gate.sh --pr 123 <commit>  # also comments the result on PR 123
# Exit 0 only when every blocking step passed. Prints "PR GATE PASSED <sha>" last.
# Exit 1 on a failed blocking step, 3 for a duplicate submission, 4 for INFRA
# (a Chromium launch abort that came back on its one retry; JEG-2005).
#
# JEG-1754: also runs the non-required PR workflows (see gate_steps.py), posts a
# `local-gate` commit status (pending, then success/failure) so the PR page shows
# the result, and runs one gate at a time (manual and automatic gates share a lock).
# The poller starts gates on open PRs by itself (ci/local/triggers.py).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PR=""
if [ "${1:-}" = "--pr" ]; then PR="${2:?--pr needs a number}"; shift 2; fi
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
REPO_SLUG="$(git remote get-url origin | sed -E 's#(\.git)?$##; s#^.*github\.com[:/]##')"

# `local-gate` commit status. A posted status cannot satisfy the required checks
# (they are pinned to the GitHub Actions app), so merges still use --admin.
post_status() {
  gh api -X POST "repos/${REPO_SLUG}/statuses/${SHA}" -f state="$1" -f context=local-gate \
    -f description="$2" >/dev/null 2>&1 || echo "pr-gate: note – could not post the local-gate status" >&2
}

# One gate at a time: a gate is CPU-heavy for about an hour and the Mac is shared
# with the runner. Gates hold ${GATE_HOME}/gate.lock.d (with a pid file).
#
# JEG-2017: waiters used to poll `mkdir gate.lock.d` every 15 s, so whichever
# polled first after a release won. On 2026-12-20/21 gates queued 7 hours were
# passed again and again by gates queued minutes earlier. The gate lock now uses
# run-lock.sh's arrival-order tickets (JEG-1771) in its own queue, gate-queue.d:
# only the first live ticket may take gate.lock.d, dead tickets are skipped,
# and only the head clears a stale holder. The lock is still gate.lock.d, so a
# waiter from an older pr-gate.sh (a plain mkdir loop, no ticket) is excluded
# by the same mkdir, but it can still jump the queue until it has run. One
# narrow race remains while old waiters exist: if a holder dies and an old
# waiter and the new head both clear its stale lock at the same moment, one can
# delete the lock the other just took, and two gates run at once. The deploy
# avoids this by re-queueing or draining old waiters (JEG-2017 deploy plan).
LOCK_DIR="${GATE_HOME}"
log() { echo "pr-gate: $*" >&2; }
# shellcheck source=run-lock.sh
source "${SCRIPT_DIR}/run-lock.sh"
GATE_LOCK="${GATE_HOME}/gate.lock.d"
RUN_LOCK="${GATE_LOCK}"
RUN_QUEUE="${GATE_HOME}/gate-queue.d"
RUN_LOCK_POLL_S="${DDF_GATE_LOCK_POLL_S:-15}"
RUN_LOCK_LABEL="gate lock"

# JEG-2017: one gate per (PR, sha). A second submission while a gate for the same
# PR and commit is waiting or running exits 3 instead of queueing twice (#2658
# and #2660 each had two gates queued on 2026-12-21). The claim is a directory
# gate-claims.d/pr<N>-<sha> (mkdir is atomic) whose `owner` file holds
# "<pid> <process start time>"; a claim whose owner is gone, or whose pid now
# belongs to another process, is stale and taken over.
GATE_CLAIM="${GATE_HOME}/gate-claims.d/pr${PR:-none}-${SHA}"
HOLD_CLAIM=0
claim_gate() {
  local owner pid
  mkdir -p "${GATE_CLAIM%/*}"
  until mkdir "${GATE_CLAIM}" 2>/dev/null; do
    owner="$(cat "${GATE_CLAIM}/owner" 2>/dev/null || true)"
    pid="${owner%% *}"
    if [ -n "${owner}" ] && kill -0 "${pid}" 2>/dev/null \
        && [ "$(_run_proc_start "${pid}")" = "${owner#* }" ]; then
      echo "pr-gate: a gate for PR ${PR:-(none)} at ${SHORT} is already waiting or running as pid ${pid}; not queueing it twice." >&2
      echo "pr-gate: its result will be in ${GATE_HOME}/results/${SHA}" >&2
      exit 3
    fi
    if [ -z "${owner}" ] && [ -z "$(find "${GATE_CLAIM}" -maxdepth 0 -mmin +2 2>/dev/null)" ]; then
      # Just claimed, owner not written yet: treat it as live.
      echo "pr-gate: a gate for PR ${PR:-(none)} at ${SHORT} is being queued right now; not queueing it twice." >&2
      exit 3
    fi
    log "Taking over a stale claim for PR ${PR:-(none)} at ${SHORT} (owner ${owner:-unknown} is gone)"
    rm -rf "${GATE_CLAIM}"
  done
  HOLD_CLAIM=1
  # Atomic: the owner file is either missing or complete.
  echo "$$ $(_run_proc_start "$$")" > "${GATE_CLAIM}/.owner.$$"
  mv -f "${GATE_CLAIM}/.owner.$$" "${GATE_CLAIM}/owner"
}
release_claim() {
  [ "${HOLD_CLAIM}" -eq 1 ] || return 0
  local owner
  owner="$(cat "${GATE_CLAIM}/owner" 2>/dev/null || true)"
  [ "${owner%% *}" = "$$" ] && rm -rf "${GATE_CLAIM}"
  HOLD_CLAIM=0
}

FINISHED=0
# Release the ticket, lock and claim first, and let no step fail the trap: under
# set -e (bash 3.2) a failing `rm -rf` here used to end the trap before the
# release, leaving gate.lock.d for the next head to clear as stale.
cleanup() {
  local held="${HOLD_RUN_LOCK}"
  run_queue_leave || true
  # Removes gate.lock.d only while its pid is ours (run-lock.sh).
  run_lock_release || true
  release_claim || true
  if [ "${held}" -eq 1 ]; then
    [ "${FINISHED}" -eq 1 ] || post_status error "Local gate stopped before it finished" || true
    git worktree remove --force "${WT}" >/dev/null 2>&1 || rm -rf "${WT}" || true
    [ -z "${MAIN_WT:-}" ] || git worktree remove --force "${MAIN_WT}" >/dev/null 2>&1 || rm -rf "${MAIN_WT}" || true
  fi
}
trap cleanup EXIT
claim_gate

# changed_files <out>: the paths this PR changes since it left main. Returns 1
# when there is no common base.
# --no-renames lists both sides of a move, so a file moved into a draft path
# still counts as a change to its old (non-draft) path (Codex P1 on PR 2646).
changed_files() {
  local base
  base="$(git merge-base origin/main "${SHA}" 2>/dev/null)" || return 1
  git diff --no-renames --name-only "${base}" "${SHA}" > "$1"
}

# JEG-2142 (Jeremy, 2026-12-24: "A"): a draft-only gate takes about 2 minutes, a
# full gate over an hour, so draft-only gates go to the front of the queue. They
# never interrupt a running gate, and each group keeps its arrival order. This
# only picks the place in the queue: the steps are chosen again below, with the
# lock held. If anything here fails, the gate queues in arrival order.
queue_front_if_draft_only() {
  local list
  list="$(mktemp)" || return 0
  git fetch -q origin main 2>/dev/null || true
  if changed_files "${list}" && python3 "${SCRIPT_DIR}/draft_gate.py" --check-draft-only "${list}" >/dev/null 2>&1; then
    RUN_QUEUE_FRONT=1
    log "Draft-only PR: queueing ahead of full gates"
  fi
  rm -f "${list}" || true
}
queue_front_if_draft_only || RUN_QUEUE_FRONT=0
run_lock_acquire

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

git worktree add -q --detach "${WT}" "${SHA}"
post_status pending "Local gate running on this Mac"

# Path-filtered PR workflows run only when the PR touches their paths, as on GitHub.
# A PR that touches only draft paths runs the fast draft gate (~5 min) instead of
# the full gate (~80 min) and records a "draft-lane" result (JEG-1955).
CHANGED="$(mktemp)"
DRAFT_LANE=0
if changed_files "${CHANGED}"; then
  if "${VENV}/bin/python" "${SCRIPT_DIR}/draft_gate.py" --check-draft-only "${CHANGED}" 2>>"${LOG}"; then
    DRAFT_LANE=1
    STEPS_JSON="$("${VENV}/bin/python" "${SCRIPT_DIR}/draft_gate.py" --steps "${WT}")"
  else
    STEPS_JSON="$("${VENV}/bin/python" "${SCRIPT_DIR}/gate_steps.py" "${WT}" "${CHANGED}")"
  fi
else
  STEPS_JSON="$("${VENV}/bin/python" "${SCRIPT_DIR}/gate_steps.py" "${WT}")"
fi
rm -f "${CHANGED}"
COUNT="$(printf '%s' "${STEPS_JSON}" | "${VENV}/bin/python" -c 'import json,sys; print(len(json.load(sys.stdin)))')"

export PATH="${VENV}/bin:${PATH}"
export RENDER_TESTS_REQUIRED=1 CI=true
GH_FILES="$(mktemp -d)"
export GITHUB_OUTPUT="${GH_FILES}/output" GITHUB_ENV="${GH_FILES}/env" GITHUB_STEP_SUMMARY="${GH_FILES}/summary"
export RUNNER_TEMP="${GH_FILES}/runner-temp"
mkdir -p "${RUNNER_TEMP}"
SUMMARY="${GATE_HOME}/summary-${SHORT}-$$.txt"

MAIN_SHA="$(git rev-parse origin/main)"
MAIN_WT=""
MAIN_READY=0
# The main comparison uses the PR's pinned data snapshot (JEG-1923), so "fails on
# main" means main's code fails on the same data. The cache key holds both.
SNAP_TREE="$(git rev-parse -q --verify "${SHA}:tests/data-snapshot" 2>/dev/null || echo live)"
MAIN_TESTS_CACHE="${GATE_HOME}/results/main-${MAIN_SHA:0:12}-${SNAP_TREE:0:12}-tests.json"

# A main worktree. The registry and baseline_reds.py are read from it, never from
# the PR, so a PR cannot excuse its own failures by adding a registry entry.
ensure_main_wt() {
  [ -z "${MAIN_WT}" ] || return 0
  MAIN_WT="${GATE_HOME}/wt-main-${MAIN_SHA:0:9}-$$"
  git worktree add -q --detach "${MAIN_WT}" "${MAIN_SHA}" 2>>"${LOG}" || { MAIN_WT=""; return 1; }
}

# Build main the way the PR's steps were built: the PR's data snapshot, then make sync.
prepare_main_build() {
  [ "${MAIN_READY}" -eq 0 ] || return 0
  ensure_main_wt || return 1
  echo "=== main comparison: building ${MAIN_SHA:0:9} on the PR's data snapshot" >> "${LOG}"
  if [ -f "${WT}/tests/use_data_snapshot.py" ]; then
    rm -rf "${MAIN_WT}/tests/data-snapshot"
    cp -R "${WT}/tests/data-snapshot" "${MAIN_WT}/tests/data-snapshot" || return 1
    "${VENV}/bin/python" "${WT}/tests/use_data_snapshot.py" --apply --force --root "${MAIN_WT}" >> "${LOG}" 2>&1 || return 1
  fi
  (cd "${MAIN_WT}" && make sync) >> "${LOG}" 2>&1 || return 1
  MAIN_READY=1
}

# verify_on_main test1 test2 ...
# Returns 0 only if every test also fails on origin/main (cached or run now).
verify_on_main() {
  local tests=("$@")
  local cached="{}"
  [ -f "${MAIN_TESTS_CACHE}" ] && cached="$(cat "${MAIN_TESTS_CACHE}")"

  local uncached
  uncached="$("${VENV}/bin/python" -c "
import json, sys
d = json.loads(sys.argv[1])
print('\n'.join(t for t in sys.argv[2:] if t not in d))
" "${cached}" "${tests[@]}")"

  if [ -n "${uncached}" ]; then
    prepare_main_build || return 1
    local run_log
    run_log="$(mktemp)"
    (cd "${MAIN_WT}" && "${VENV}/bin/python" -m unittest -v ${uncached} 2>&1) > "${run_log}" || true
    cat "${run_log}" >> "${LOG}"
    local new_results
    new_results="$(cd "${MAIN_WT}" && "${VENV}/bin/python" -c "
import json, sys
from pipelines.baseline_reds import results
r = results(open(sys.argv[1]).read())
print(json.dumps({t: ('fail' if o == 'red' else 'pass') for t, o in r.items()}))
" "${run_log}")" || { rm -f "${run_log}"; return 1; }
    rm -f "${run_log}"
    cached="$("${VENV}/bin/python" -c "
import json, sys
existing = json.loads(sys.argv[1])
existing.update(json.loads(sys.argv[2]))
print(json.dumps(existing))
" "${cached}" "${new_results}")"
    printf '%s' "${cached}" > "${MAIN_TESTS_CACHE}"
  fi

  "${VENV}/bin/python" -c "
import json, sys
d = json.loads(sys.argv[1])
tests = sys.argv[2:]
sys.exit(0 if tests and all(d.get(t) == 'fail' for t in tests) else 1)
" "${cached}" "${tests[@]}"
}

# check_step_inherited <step_log_content>
# Returns 0 and sets INHERIT_TICKETS if every failure in the step log has an entry
# in main's registry AND also fails on current origin/main.
INHERIT_TICKETS=""
check_step_inherited() {
  local step_log="$1"
  ensure_main_wt || return 1
  local check_json
  check_json="$(printf '%s' "${step_log}" | (cd "${MAIN_WT}" && \
    "${VENV}/bin/python" -m pipelines.baseline_reds --check-inherited --context local \
      --registry "${MAIN_WT}/docs/baseline-reds/registry.json") 2>>"${LOG}")" \
    || return 1

  local all_known failing_tests
  all_known="$("${VENV}/bin/python" -c "import json,sys; print(json.load(sys.stdin)['all_known'])" \
    <<< "${check_json}")"
  [ "${all_known}" = "True" ] || return 1

  failing_tests=($("${VENV}/bin/python" -c "
import json, sys
print(' '.join(json.load(sys.stdin)['failing_tests']))
" <<< "${check_json}"))
  [ "${#failing_tests[@]}" -gt 0 ] || return 1

  verify_on_main "${failing_tests[@]}" || return 1

  INHERIT_TICKETS="$("${VENV}/bin/python" -c "
import json, sys
d = json.load(sys.stdin)
print(', '.join(sorted(set(d['entries'].values()))))
" <<< "${check_json}")"
}

# JEG-2005 (Jeremy, 2026-12-22, option A): headless Chromium sometimes aborts at
# launch when it cannot register its mach port (FATAL:mach_port_rendezvous.cc /
# bootstrap_check_in). On 2026-12-17 that failed 24 heads that had nothing wrong.
# It is INFRA, not a PR failure: a blocking step whose own log shows it is run
# once more, and if it aborts again the gate records `infra`, never `failed`.
is_chromium_launch_abort() {
  # Here-string, not a pipe: with pipefail, grep -q exiting on an early match
  # would SIGPIPE the writer and make a found marker read as "not found".
  grep -qE 'mach_port_rendezvous|bootstrap_check_in' <<<"$1"
}
INFRA_RETRY_DELAY_S="${DDF_GATE_INFRA_RETRY_DELAY_S:-30}"

# run_step <name> <script>: appends the step's output to ${LOG}; sets STEP_LOG
# to that output (with its header line) and returns the step's exit status.
STEP_LOG=""
run_step() {
  local before rc=0
  before="$(wc -c < "${LOG}" 2>/dev/null || echo 0)"
  echo "=== $1" >> "${LOG}"
  (cd "${WT}" && bash "$2") >> "${LOG}" 2>&1 || rc=$?
  STEP_LOG="$(tail -c "+$((before + 1))" "${LOG}")"
  return "${rc}"
}

[ "${DRAFT_LANE}" -eq 1 ] && GATE_TYPE="draft-lane" || GATE_TYPE="full"
echo "PR gate for ${SHA} (${GATE_TYPE}, ${COUNT} steps). Full log: ${LOG}" | tee -a "${LOG}"
failed=()
inherited=()
infra=()
for i in $(seq 0 $((COUNT - 1))); do
  step="$(printf '%s' "${STEPS_JSON}" | python -c "import json,sys; print(json.dumps(json.load(sys.stdin)[${i}]))")"
  name="$(printf '%s' "${step}" | python -c 'import json,sys; s=json.load(sys.stdin); print(s["check"] + ": " + s["name"])')"
  blocking="$(printf '%s' "${step}" | python -c 'import json,sys; print(json.load(sys.stdin)["blocking"])')"
  script="${GH_FILES}/step-${i}.sh"
  printf '%s' "${step}" | python -c '
import json, shlex, sys
s = json.load(sys.stdin)
def value(v):  # ${RUNNER_TEMP} from gate_steps.py must expand; everything else is literal
    return chr(34) + v + chr(34) if "${RUNNER_TEMP}" in v else shlex.quote(v)  # chr(34): no quotes inside this bash string
lines = ["set -eo pipefail"] + [f"export {k}={value(v)}" for k, v in s["env"].items()] + [s["run"]]
print("\n".join(lines))' > "${script}"
  start=$(date +%s)
  step_ok=0
  run_step "${name}" "${script}" && step_ok=1
  if [ "${step_ok}" -eq 0 ] && [ "${blocking}" = "True" ] && is_chromium_launch_abort "${STEP_LOG}"; then
    printf 'INFRA %4ss  %s (Chromium launch abort; retrying once in %ss)\n' \
      "$(( $(date +%s) - start ))" "${name}" "${INFRA_RETRY_DELAY_S}" | tee -a "${LOG}"
    sleep "${INFRA_RETRY_DELAY_S}"
    start=$(date +%s)
    run_step "${name} (retry after Chromium launch abort)" "${script}" && step_ok=1
    if [ "${step_ok}" -eq 0 ] && is_chromium_launch_abort "${STEP_LOG}"; then
      printf 'INFRA %4ss  %s (Chromium launch abort again; not a PR failure)\n' \
        "$(( $(date +%s) - start ))" "${name}" | tee -a "${LOG}" "${SUMMARY}"
      infra+=("${name}")
      continue
    fi
  fi
  if [ "${step_ok}" -eq 1 ]; then
    printf 'PASS  %4ss  %s\n' "$(( $(date +%s) - start ))" "${name}" | tee -a "${LOG}" "${SUMMARY}"
  elif [ "${blocking}" = "True" ]; then
    printf 'FAIL  %4ss  %s\n' "$(( $(date +%s) - start ))" "${name}" | tee -a "${LOG}"
    if check_step_inherited "${STEP_LOG}"; then
      printf 'INHERITED  %s (baseline red on main; %s)\n' "${name}" "${INHERIT_TICKETS}" | tee -a "${LOG}" "${SUMMARY}"
      inherited+=("${name}")
    else
      failed+=("${name}")
      printf 'FAIL  %s\n' "${name}" >> "${SUMMARY}"
    fi
  else
    printf 'WARN  %4ss  %s (continue-on-error in CI)\n' "$(( $(date +%s) - start ))" "${name}" | tee -a "${LOG}" "${SUMMARY}"
  fi
done
rm -rf "${GH_FILES}"

comment_pr() {
  [ -n "${PR}" ] || return 0
  { echo "Local gate (Jeremy, 2026-11-29: \"Local gate is enough\") on \`${SHA}\`: **$1**"
    echo; echo '```'; cat "${SUMMARY}"; echo '```'; echo "Log on the runner Mac: \`${LOG}\`"
  } | gh pr comment "${PR}" --repo "${REPO_SLUG}" --body-file - >/dev/null 2>&1 \
    || echo "pr-gate: note – could not comment on PR ${PR}" >&2
}

FINISHED=1
if [ "${#inherited[@]}" -gt 0 ]; then
  echo "PR gate: ${#inherited[@]} step(s) inherited from main baseline reds (not blocking): ${inherited[*]}" | tee -a "${LOG}"
fi
if [ "${#failed[@]}" -gt 0 ]; then
  echo "PR GATE FAILED ${SHA}: ${#failed[@]} blocking step(s) failed. See ${LOG}" | tee -a "${LOG}"
  echo "failed ${SHA} $(date -u '+%Y-%m-%dT%H:%M:%SZ') ${LOG}" > "${GATE_HOME}/results/${SHA}"
  post_status failure "${#failed[@]} blocking step(s) failed: ${failed[0]:0:90}"
  comment_pr "FAILED"
  rm -f "${SUMMARY}"
  exit 1
fi
# JEG-2005: only Chromium launch aborts and no real failure: `infra`, never
# `failed`. merge-pr.sh refuses it and the poller may gate the head once more.
if [ "${#infra[@]}" -gt 0 ]; then
  echo "PR GATE INFRA ${SHA}: ${#infra[@]} blocking step(s) hit the Chromium launch abort twice (not a PR failure). See ${LOG}" | tee -a "${LOG}"
  echo "infra ${SHA} $(date -u '+%Y-%m-%dT%H:%M:%SZ') ${LOG}" > "${GATE_HOME}/results/${SHA}"
  post_status error "INFRA: Chromium launch abort in ${#infra[@]} step(s); not a PR failure, re-gate"
  comment_pr "INFRA (Chromium launch abort, not a PR failure; re-gate this head)"
  rm -f "${SUMMARY}"
  exit 4
fi
INHERIT_NOTE=""
[ "${#inherited[@]}" -eq 0 ] || INHERIT_NOTE="; ${#inherited[@]} inherited from main"
LANE_NOTE=""
[ "${DRAFT_LANE}" -eq 0 ] || LANE_NOTE=" draft-lane"
echo "passed${LANE_NOTE}${INHERIT_NOTE} ${SHA} $(date -u '+%Y-%m-%dT%H:%M:%SZ') ${LOG}" > "${GATE_HOME}/results/${SHA}"
post_status success "PR GATE PASSED (${GATE_TYPE}, ${COUNT} steps${INHERIT_NOTE})"
comment_pr "PASSED"
rm -f "${SUMMARY}"
echo "PR GATE PASSED ${SHA}${LANE_NOTE}${INHERIT_NOTE}" | tee -a "${LOG}"
