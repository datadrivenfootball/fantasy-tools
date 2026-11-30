#!/usr/bin/env bash
# ci/local/run-workflow.sh <file.yml> [json-inputs]
# Run a GitHub Actions workflow locally using act (host mode).
# Special case: pages.yml delegates to ci/local/deploy-cloudflare.sh.
#
# Locks: one act run at a time; an identical dispatch (same file and inputs) is skipped.
# Logs:  ~/Library/Logs/ddf-runner/<UTC-ts>-<file>.log
# Alert: POSTs to ALERT_WEBHOOK_URL on failure (if set).
# Exit:  act's (or the sub-script's) exit code.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Never depend on the caller's folder (a chained run's caller worktree gets deleted).
cd "${HOME}"

usage() {
  echo "Usage: $0 <workflow-file.yml> [json-inputs]" >&2
  echo "  json-inputs: JSON object of workflow_dispatch inputs, e.g. '{\"source\":\"manual\"}'" >&2
  exit 1
}

[ $# -ge 1 ] || usage
WORKFLOW_FILE="$1"
if [ $# -ge 2 ]; then INPUTS_JSON="$2"; else INPUTS_JSON="{}"; fi

WORKFLOW_NAME="$(basename "${WORKFLOW_FILE}")"

# ---- directories -----------------------------------------------------------
RUNNER_REPO="${HOME}/ddf-runner/repo"
LOCK_DIR="${HOME}/ddf-runner/locks"
LOG_DIR="${HOME}/Library/Logs/ddf-runner"
ARTIFACT_DIR="${HOME}/ddf-runner/artifacts"
mkdir -p "${LOCK_DIR}" "${LOG_DIR}" "${ARTIFACT_DIR}"

# ---- log file --------------------------------------------------------------
UTC_TS="$(date -u '+%Y%m%dT%H%M%SZ')"
LOG_FILE="${LOG_DIR}/${UTC_TS}-${WORKFLOW_NAME}.log"

log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*" | tee -a "${LOG_FILE}"; }
log_err() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] ERROR: $*" | tee -a "${LOG_FILE}" >&2; }

log "run-workflow.sh starting: ${WORKFLOW_FILE}  inputs=${INPUTS_JSON}"

# ---- lock ------------------------------------------------------------------
# One lock per workflow AND inputs (JEG-1700). The source probe starts one
# trade-chart-ingest per source in the same second (source=cbs, source=usatoday,
# ...). On GitHub the workflow's concurrency group runs one and keeps the
# newest waiting (an older waiting run is cancelled). Here a lock on the file
# name alone made every one but the first exit "already running", so the USA
# Today ingest was dropped while the probe counted it as a failed attempt.
# Runs with different inputs now wait for the run lock below; an identical
# dispatch (same file, same inputs) still skips.
INPUTS_KEY="$(python3 -c 'import hashlib, json, sys
try:
    d = json.dumps(json.loads(sys.argv[1] or "{}"), sort_keys=True)
except ValueError:
    d = sys.argv[1]
print(hashlib.sha256(d.encode()).hexdigest()[:12])' "${INPUTS_JSON}")"
LOCK_FILE="${LOCK_DIR}/${WORKFLOW_NAME}.${INPUTS_KEY}.lock"

SHARED_REPO="${RUNNER_REPO}"
RUN_DIR=""
# Workflows hard-code shared /tmp paths (/tmp/gh_shim, /tmp/dispatches.jsonl, ...).
# On GitHub each job has its own VM; on this Mac they would collide, so runs are serialized.
RUN_LOCK="${LOCK_DIR}/run.lock.d"
HOLD_RUN_LOCK=0

cleanup_lock() {
  rm -f "${LOCK_FILE}"
  if [ "${HOLD_RUN_LOCK}" -eq 1 ]; then
    # Still holding the run lock, so no act job is using ~/.cache/act: reclaim disk.
    DDF_RUN_LOCK_PID=$$ DDF_RUN_DIR="${RUN_DIR}" bash "${SCRIPT_DIR}/cleanup.sh" >> "${LOG_FILE}" 2>&1 || true
    rm -rf "${RUN_LOCK}"
  fi
  if [ -n "${RUN_DIR}" ] && [ -d "${RUN_DIR}" ]; then
    git -C "${SHARED_REPO}" worktree remove --force "${RUN_DIR}" >/dev/null 2>&1 || rm -rf "${RUN_DIR}"
  fi
}

if ! ( set -C; echo $$ > "${LOCK_FILE}" ) 2>/dev/null; then
  LOCKED_PID="$(cat "${LOCK_FILE}" 2>/dev/null || echo unknown)"
  if [ "${LOCKED_PID}" != "unknown" ] && ! kill -0 "${LOCKED_PID}" 2>/dev/null; then
    log "Removing stale lock for ${WORKFLOW_NAME} (pid ${LOCKED_PID} is gone)"
    rm -f "${LOCK_FILE}"
    ( set -C; echo $$ > "${LOCK_FILE}" ) 2>/dev/null || { log_err "could not take lock"; exit 1; }
  else
    log_err "workflow ${WORKFLOW_NAME} is already running (pid ${LOCKED_PID}); skipping."
    exit 1
  fi
fi
trap cleanup_lock EXIT

# Wait for any other workflow run to finish (one at a time; see RUN_LOCK above).
until mkdir "${RUN_LOCK}" 2>/dev/null; do
  holder="$(cat "${RUN_LOCK}/pid" 2>/dev/null || echo "")"
  if [ -n "${holder}" ] && ! kill -0 "${holder}" 2>/dev/null; then
    log "Removing stale run lock (pid ${holder} is gone)"
    rm -rf "${RUN_LOCK}"
    continue
  fi
  sleep 5
done
HOLD_RUN_LOCK=1
echo $$ > "${RUN_LOCK}/pid"
log "Acquired run lock"
# Low-disk guard: a run needs room for act's workspace (up to ~1 GB). Clear space
# first; refuse to run below 2 GB free rather than fill the disk.
if [ "$(df -m "${HOME}" | awk 'NR==2 {print $4}')" -lt 2048 ]; then
  DDF_RUN_LOCK_PID=$$ bash "${SCRIPT_DIR}/cleanup.sh" --aggressive >> "${LOG_FILE}" 2>&1 || true
  free_now="$(df -m "${HOME}" | awk 'NR==2 {print $4}')"
  if [ "${free_now}" -lt 2048 ]; then
    log_err "only ${free_now} MB free after cleanup; refusing to run ${WORKFLOW_NAME}"
    exit 1
  fi
fi
# A GitHub job starts with a clean /tmp; clear the shared paths workflows write to.
rm -rf /tmp/gh_shim /tmp/dispatches.jsonl /tmp/resyncs.txt

# ---- source secrets --------------------------------------------------------
# shellcheck source=ci/local/secrets.sh
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/secrets.sh"

# ---- update runner clone ---------------------------------------------------
if [ ! -d "${RUNNER_REPO}/.git" ]; then
  log "Cloning repo into ${RUNNER_REPO}"
  mkdir -p "$(dirname "${RUNNER_REPO}")"
  CLONE_URL="$(git -C "${SCRIPT_DIR}" remote get-url origin 2>/dev/null || echo "")"
  if [ -z "${CLONE_URL}" ]; then
    # Fall back to GitHub URL if we can't determine from the worktree
    CLONE_URL="https://github.com/datadrivenfootball/fantasy-tools.git"
  fi
  git clone "${CLONE_URL}" "${RUNNER_REPO}" >> "${LOG_FILE}" 2>&1
fi

# Concurrent runs must not share a working tree. Update the shared clone under a
# global lock, then give this run its own detached worktree of origin/main.
CLONE_LOCK="${LOCK_DIR}/clone.lock.d"
waited=0
until mkdir "${CLONE_LOCK}" 2>/dev/null; do
  sleep 1
  waited=$((waited + 1))
  if [ "${waited}" -ge 300 ]; then
    log "Clone lock held for 300 s; treating it as stale"
    rm -rf "${CLONE_LOCK}"
  fi
done
# act names github.ref after a local branch at the checked-out commit. Keep the
# clone's local main on origin/main, or act falls back to "master" once main moves.
RUN_DIR="${HOME}/ddf-runner/runs/${UTC_TS}-${WORKFLOW_NAME}-$$"
mkdir -p "$(dirname "${RUN_DIR}")"
log "Preparing run checkout ${RUN_DIR}"
if ! { git -C "${SHARED_REPO}" fetch origin \
       && git -C "${SHARED_REPO}" worktree prune \
       && git -C "${SHARED_REPO}" update-ref refs/heads/main refs/remotes/origin/main \
       && git -C "${SHARED_REPO}" worktree add --detach "${RUN_DIR}" origin/main; } >> "${LOG_FILE}" 2>&1; then
  rmdir "${CLONE_LOCK}" 2>/dev/null || true
  log_err "could not prepare run checkout"
  exit 1
fi
rmdir "${CLONE_LOCK}" 2>/dev/null || true
RUNNER_REPO="${RUN_DIR}"
export DDF_RUN_DIR="${RUN_DIR}"

# ---- dispatch --------------------------------------------------------------
alert_on_failure() {
  local rc="$1"
  if [ "${rc}" -ne 0 ] && [ -n "${ALERT_WEBHOOK_URL:-}" ]; then
    local payload
    payload="$(printf '{"workflow":"%s","status":"failed","log":"%s"}' \
      "${WORKFLOW_NAME}" "${LOG_FILE}")"
    curl -sf -X POST -H 'Content-Type: application/json' \
      -d "${payload}" "${ALERT_WEBHOOK_URL}" >/dev/null 2>&1 || true
  fi
}

# Special case: pages.yml uses Cloudflare Pages instead of act
if [ "${WORKFLOW_NAME}" = "pages.yml" ]; then
  log "Delegating to deploy-cloudflare.sh"
  set +e
  "${SCRIPT_DIR}/deploy-cloudflare.sh" >> "${LOG_FILE}" 2>&1
  RC=$?
  set -e
  alert_on_failure "${RC}"
  if [ "${RC}" -eq 0 ]; then
    log "deploy-cloudflare.sh succeeded"
    # Follow-on: record-pages-deploy.yml just records a monitoring check.
    # Run the pipeline script directly with the conclusion (no GHA run context needed).
    if [ -n "${SUPABASE_URL:-}" ] && [ -n "${SUPABASE_SERVICE_KEY:-}" ]; then
      log "Recording pages deploy monitoring check"
      (
        cd "${RUNNER_REPO}"
        python3 pipelines/record_monitor_check.py \
          --check-id site_deploy --owner pages.yml --outcome success \
          >> "${LOG_FILE}" 2>&1
      ) || log "Warning: record_monitor_check.py failed (non-fatal)"
    else
      log "Skipping record_monitor_check.py (secrets missing)"
    fi
  else
    log_err "deploy-cloudflare.sh failed (rc=${RC})"
    if [ -n "${SUPABASE_URL:-}" ] && [ -n "${SUPABASE_SERVICE_KEY:-}" ]; then
      (
        cd "${RUNNER_REPO}"
        python3 pipelines/record_monitor_check.py \
          --check-id site_deploy --owner pages.yml --outcome failure \
          >> "${LOG_FILE}" 2>&1
      ) || true
    fi
  fi
  log "run-workflow.sh done: ${WORKFLOW_FILE} rc=${RC}"
  exit "${RC}"
fi

# ---- parse JSON inputs into act --input flags ------------------------------
# Requires python3; produces "key1=val1 key2=val2 ..."
INPUT_ARGS=()
if command -v python3 >/dev/null 2>&1 && [ "${INPUTS_JSON}" != "{}" ] && [ -n "${INPUTS_JSON}" ]; then
  while IFS= read -r pair; do
    INPUT_ARGS+=( "--input" "${pair}" )
  done < <(python3 - "${INPUTS_JSON}" <<'PYEOF'
import json, sys
d = json.loads(sys.argv[1])
for k, v in d.items():
    print(f"{k}={v}")
PYEOF
  )
fi

# ---- secrets flags for act -------------------------------------------------
# Pass `-s NAME` so act reads each value from the environment. Values never appear
# on the command line (visible in `ps`), and multi-line values like PEM keys work.
# act prompts for a `-s NAME` whose value is empty, so only set secrets are passed;
# the rest resolve to "" in the workflow, as on GitHub.
SECRET_ARGS=()
_add_secret() {
  local name="$1"
  if [ -n "${!name:-}" ]; then
    export "${name?}"
    SECRET_ARGS+=( "-s" "${name}" )
  fi
}
_add_secret SUPABASE_URL
_add_secret SUPABASE_SERVICE_KEY
_add_secret ANTHROPIC_API_KEY
_add_secret FIRECRAWL_API_KEY
_add_secret LINEAR_API_KEY
_add_secret ALERT_WEBHOOK_URL
_add_secret CLOUDFLARE_API_TOKEN
_add_secret CLOUDFLARE_ACCOUNT_ID
_add_secret MAIN_WRITER_APP_ID
_add_secret MAIN_WRITER_APP_PRIVATE_KEY
_add_secret GITHUB_TOKEN
unset -f _add_secret

ARTIFACT_RUN_DIR="${ARTIFACT_DIR}/${UTC_TS}-${WORKFLOW_NAME}"
mkdir -p "${ARTIFACT_RUN_DIR}"

log "Running act for ${WORKFLOW_FILE}"
RUNNER_TOOL_CACHE="${HOME}/ddf-runner/tool-cache"
RUNNER_TEMP="${HOME}/ddf-runner/tmp"
mkdir -p "${RUNNER_TOOL_CACHE}" "${RUNNER_TEMP}"

# Temporary bypass (JEG-1749, Jeremy 2026-11-29): the flagged org's App tokens get 403,
# so swap actions/create-github-app-token for a local action that returns the gh token.
# Set DDF_USE_APP_TOKEN=1 to use the real App again once the appeal clears.
APP_TOKEN_ACTION="actions/create-github-app-token@fee1f7d63c2ff003460e3d139729b119787bc349"
LOCAL_REPO_ARGS=()
if [ "${DDF_USE_APP_TOKEN:-0}" != "1" ]; then
  LOCAL_REPO_ARGS=( --local-repository "${APP_TOKEN_ACTION}=${SCRIPT_DIR}/app-token-override" )
fi

# act's artifact server defaults to a fixed port (34567), so a second concurrent
# run fails with "address already in use". Give each run its own free localhost port.
ARTIFACT_PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"

set +e
( cd "${RUNNER_REPO}" && \
  RUNNER_TOOL_CACHE="${RUNNER_TOOL_CACHE}" \
  RUNNER_TEMP="${RUNNER_TEMP}" \
  act workflow_dispatch \
  -W ".github/workflows/${WORKFLOW_NAME}" \
  -P ubuntu-latest=-self-hosted \
  --artifact-server-path "${ARTIFACT_RUN_DIR}" \
  --artifact-server-addr 127.0.0.1 \
  --artifact-server-port "${ARTIFACT_PORT}" \
  --env SUPABASE_FOOTBALL_SIGNAL_BIN=/tmp/gh_shim \
  "${SECRET_ARGS[@]}" \
  ${LOCAL_REPO_ARGS[@]+"${LOCAL_REPO_ARGS[@]}"} \
  ${INPUT_ARGS[@]+"${INPUT_ARGS[@]}"} ) \
  >> "${LOG_FILE}" 2>&1
RC=$?
set -e

alert_on_failure "${RC}"

if [ "${RC}" -eq 0 ]; then
  log "act succeeded for ${WORKFLOW_FILE}"
  # Follow-on chain: after rebuild-chain.yml succeeds, run fidelity-pulse.yml
  if [ "${WORKFLOW_NAME}" = "rebuild-chain.yml" ]; then
    log "Triggering follow-on: fidelity-pulse.yml"
    # Run in background; remove our lock first so fidelity-pulse can't be blocked by rebuild-chain's lock
    cleanup_lock
    trap - EXIT
    nohup "${SCRIPT_DIR}/run-workflow.sh" fidelity-pulse.yml '{}' \
      >> "${LOG_DIR}/${UTC_TS}-fidelity-pulse-followon.log" 2>&1 &
    log "fidelity-pulse.yml launched in background (pid $!)"
    trap cleanup_lock EXIT  # re-arm for the remaining EXIT path (cleanup already done)
    exit 0
  fi
else
  log_err "act failed for ${WORKFLOW_FILE} (rc=${RC})"
fi

log "run-workflow.sh done: ${WORKFLOW_FILE} rc=${RC}"
exit "${RC}"
