#!/usr/bin/env bash
# ci/local/run-workflow.sh <file.yml> [json-inputs]
# Run a GitHub Actions workflow locally using act (host mode).
# Special case: pages.yml delegates to ci/local/deploy-cloudflare.sh.
#
# Event (JEG-1754; set by ci/local/triggers.py, default workflow_dispatch on main):
#   DDF_EVENT=push|schedule   act event name
#   DDF_REF=<branch>          branch the run belongs to (github.ref), default main
#   DDF_SHA=<commit>          commit to run, default the tip of origin/<branch>
#   DDF_BEFORE=<commit>       push only: the branch's previous tip
#   DDF_CRON="<cron>"         schedule only: the matching cron line
#
# Locks: one act run at a time, started in arrival order (ci/local/run-lock.sh); an
#        identical dispatch (same file and inputs; pages.yml: same file) is skipped.
# Logs:  ~/Library/Logs/ddf-runner/<UTC-ts>-<pid>-<file>.log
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
EVENT="${DDF_EVENT:-workflow_dispatch}"
REF_NAME="${DDF_REF:-main}"
TARGET="${DDF_SHA:-origin/${REF_NAME}}"
# pages.yml runs deploy-cloudflare.sh, not act: it uses no shared /tmp paths and no
# act workspace, so it skips the global run lock and can deploy while a job runs.
IS_PAGES=0
[ "${WORKFLOW_NAME}" = "pages.yml" ] && IS_PAGES=1

# ---- directories -----------------------------------------------------------
RUNNER_REPO="${HOME}/ddf-runner/repo"
LOCK_DIR="${HOME}/ddf-runner/locks"
LOG_DIR="${HOME}/Library/Logs/ddf-runner"
ARTIFACT_DIR="${HOME}/ddf-runner/artifacts"
mkdir -p "${LOCK_DIR}" "${LOG_DIR}" "${ARTIFACT_DIR}"

# ---- log file --------------------------------------------------------------
UTC_TS="$(date -u '+%Y%m%dT%H%M%SZ')"
# The pid keeps two dispatches started in the same second apart (the source probe
# does this); the name still ends in -<file>.log, so *-<file>.log globs keep working.
RUN_ID="${UTC_TS}-$$-${WORKFLOW_NAME}"
LOG_FILE="${LOG_DIR}/${RUN_ID}.log"

log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*" | tee -a "${LOG_FILE}"; }
log_err() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] ERROR: $*" | tee -a "${LOG_FILE}" >&2; }

log "run-workflow.sh starting: ${WORKFLOW_FILE}  inputs=${INPUTS_JSON}  event=${EVENT} ref=${REF_NAME} target=${TARGET}"

# ---- lock ------------------------------------------------------------------
# One lock per workflow AND inputs (JEG-1700). The source probe starts one
# trade-chart-ingest per source in the same second (source=cbs, source=usatoday,
# ...). On GitHub the workflow's concurrency group runs one and keeps the
# newest waiting (an older waiting run is cancelled). Here a lock on the file
# name alone made every one but the first exit "already running", so the USA
# Today ingest was dropped while the probe counted it as a failed attempt.
# Runs with different inputs now wait for the run lock below; an identical
# dispatch (same file, same inputs) still skips.
# pages.yml locks on the file name only (JEG-1771): it skips the run lock below,
# so a dispatch with inputs (e.g. retry_of) must not deploy beside a {} deploy.
INPUTS_KEY="$(python3 -c 'import hashlib, json, sys
try:
    d = json.dumps(json.loads(sys.argv[1] or "{}"), sort_keys=True)
except ValueError:
    d = sys.argv[1]
print(hashlib.sha256(d.encode()).hexdigest()[:12])' "${INPUTS_JSON}")"
LOCK_FILE="${LOCK_DIR}/${WORKFLOW_NAME}.${INPUTS_KEY}.lock"
if [ "${IS_PAGES}" -eq 1 ]; then LOCK_FILE="${LOCK_DIR}/${WORKFLOW_NAME}.lock"; fi

SHARED_REPO="${RUNNER_REPO}"
RUN_DIR=""
# The global run lock and its arrival-order queue (run.lock.d, run-queue.d).
# shellcheck source=ci/local/run-lock.sh
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/run-lock.sh"

cleanup_lock() {
  # Empty once publish_public has let it go: by then it can belong to the next run.
  if [ -n "${LOCK_FILE}" ]; then rm -f "${LOCK_FILE}"; fi
  run_queue_leave
  if [ "${HOLD_RUN_LOCK}" -eq 1 ]; then
    # Still holding the run lock, so no act job is using ~/.cache/act: reclaim disk. A pages.yml run never holds that
    # one, only the public site's.
    if [ "${IS_PAGES}" -eq 0 ]; then
      DDF_RUN_LOCK_PID=$$ DDF_RUN_DIR="${RUN_DIR}" bash "${SCRIPT_DIR}/cleanup.sh" >> "${LOG_FILE}" 2>&1 || true
    fi
    run_lock_release
  fi
  [ -n "${RUN_DIR}" ] && rm -f "${RUN_DIR}.event.json"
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

# Wait for any other workflow run to finish (one at a time, in arrival order).
if [ "${IS_PAGES}" -eq 1 ]; then
  if [ "$(df -m "${HOME}" | awk 'NR==2 {print $4}')" -lt 2048 ]; then
    log_err "under 2 GB free; refusing to deploy"
    exit 1
  fi
else
run_lock_acquire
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
fi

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
       && git -C "${SHARED_REPO}" worktree add --detach "${RUN_DIR}" "${TARGET}"; } >> "${LOG_FILE}" 2>&1; then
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

# JEG-2401: the public site, after the private one is live, from the same checkout. It can never hold up, stop or change
# the result of a private deploy: the pages.yml lock is released first, and this has its own queue and time limit. It
# joins the queue before that release, so public publishes keep the order of the private ones and an older one never
# lands on top of a newer one. Of several waiting, only the newest publishes.
publish_public() {
  local rc=0
  [ -x "${RUN_DIR}/ci/local/deploy-public.sh" ] || return 0
  # Read by run-lock.sh, sourced above.
  # shellcheck disable=SC2034
  RUN_LOCK="${LOCK_DIR}/public-site.lock.d" RUN_QUEUE="${LOCK_DIR}/public-site-queue.d" RUN_LOCK_LABEL="public site lock"
  run_queue_join
  rm -f "${LOCK_FILE}"
  LOCK_FILE=""
  run_lock_acquire
  _run_queue_head
  if [ -n "${RUN_QUEUE_HEAD}" ]; then
    log "A newer run is waiting to publish the public site; leaving it to that one"
    run_lock_release
    return 0
  fi
  log "Publishing the public site (deploy-public.sh)"
  nice -n 10 timeout -k 30 "${DDF_PUBLIC_LIMIT_S:-1800}" "${RUN_DIR}/ci/local/deploy-public.sh" >> "${LOG_FILE}" 2>&1 || rc=$?
  run_lock_release
  if [ "${rc}" -eq 0 ]; then
    log "deploy-public.sh succeeded"
  else
    log_err "deploy-public.sh failed (rc=${rc}; 124 means it ran out of time); the private site is live, the public site was not updated"
    WORKFLOW_NAME="public-site" alert_on_failure "${rc}"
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
    publish_public || log_err "the public site step stopped early; the private site is live"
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

# ---- ref ---------------------------------------------------------------------
# JEG-1793: act names github.ref after a local branch at the checked-out commit.
# The run is a detached worktree, and pages.yml (which skips the run lock)
# moves the shared clone's main to origin/main while other runs are going, so
# a merge mid-run left act with no branch at HEAD: GITHUB_REF fell back to
# refs/heads/master, rebuild-chain read it as a branch run and skipped publishing (3 green runs
# lost on 2026-12-02). The act call below passes GITHUB_REF explicitly; act
# then sets both $GITHUB_REF and ${{ github.ref }} from it for every event.

# ---- event payload ---------------------------------------------------------
# act takes github.ref from the payload's "ref" for push events; schedule runs read
# github.event.schedule. workflow_dispatch keeps act's own payload (inputs above).
EVENT_ARGS=()
if [ "${EVENT}" != "workflow_dispatch" ]; then
  EVENT_FILE="${RUN_DIR}.event.json"
  python3 - "${EVENT}" "${REF_NAME}" "$(git -C "${RUN_DIR}" rev-parse HEAD)" "${DDF_BEFORE:-}" "${DDF_CRON:-}" \
    > "${EVENT_FILE}" <<'PYEOF'
import json, sys
event, ref, sha, before, cron = sys.argv[1:6]
repo = {"full_name": "datadrivenfootball/fantasy-tools", "name": "fantasy-tools", "default_branch": "main"}
if event == "push":
    payload = {"ref": f"refs/heads/{ref}", "before": before or "0" * 40, "after": sha,
               "repository": repo, "head_commit": {"id": sha}}
else:
    payload = {"schedule": cron, "repository": repo}
print(json.dumps(payload))
PYEOF
  EVENT_ARGS=( -e "${EVENT_FILE}" )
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

ARTIFACT_RUN_DIR="${ARTIFACT_DIR}/${RUN_ID}"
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
  act "${EVENT}" \
  -W ".github/workflows/${WORKFLOW_NAME}" \
  -P ubuntu-latest=-self-hosted \
  --artifact-server-path "${ARTIFACT_RUN_DIR}" \
  --artifact-server-addr 127.0.0.1 \
  --artifact-server-port "${ARTIFACT_PORT}" \
  --env SUPABASE_FOOTBALL_SIGNAL_BIN=/tmp/gh_shim \
  --env "GITHUB_REF=refs/heads/${REF_NAME}" \
  "${SECRET_ARGS[@]}" \
  ${LOCAL_REPO_ARGS[@]+"${LOCAL_REPO_ARGS[@]}"} \
  ${EVENT_ARGS[@]+"${EVENT_ARGS[@]}"} \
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
