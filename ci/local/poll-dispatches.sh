#!/usr/bin/env bash
# ci/local/poll-dispatches.sh
# Polls cron.job_run_details for new pg_cron rows that dispatch a GHA workflow,
# then launches run-workflow.sh in the background for each. Every poll ends with
# ci/local/triggers.py tick: push, schedule and PR-gate triggers (JEG-1754).
#
# State: last-seen runid in
#   ~/Library/Application Support/ddf-runner/last_runid
#   (initialised to current max on first run so old rows aren't replayed)
#
# Flags:
#   --dry-run   report what would be dispatched without launching anything
#
# DB URL: read from Keychain service "fantasy-tools-supabase-db-url".
# Never echoes the URL.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="${HOME}/Library/Application Support/ddf-runner"
STATE_FILE="${STATE_DIR}/last_runid"
LOG_DIR="${HOME}/Library/Logs/ddf-runner"
# shellcheck source=ci/local/data-jobs.sh
source "${SCRIPT_DIR}/data-jobs.sh"
mkdir -p "${STATE_DIR}" "${LOG_DIR}"

DRY_RUN=0
for arg in "$@"; do
  case "${arg}" in
    --dry-run) DRY_RUN=1 ;;
    *) echo "Unknown argument: ${arg}" >&2; exit 1 ;;
  esac
done

# launchd sends stdout and stderr to poller.log, so print only; also writing the
# file doubled every line. By hand, output goes to the terminal.
log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] poll-dispatches: $*"; }
log_err() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] poll-dispatches ERROR: $*" >&2; }

# ---- DB URL from Keychain (never echoed) -----------------------------------
_DDF_DB_URL="$(security find-generic-password -s "fantasy-tools-supabase-db-url" -w 2>/dev/null)" || {
  log_err "Keychain entry 'fantasy-tools-supabase-db-url' not found – cannot poll"
  exit 1
}

# ---- psql helper (URL never in args, passed via env) -----------------------
run_psql() {
  PGPASSWORD="" DATABASE_URL="${_DDF_DB_URL}" \
    psql "${_DDF_DB_URL}" --no-password -qAt "$@" 2>/dev/null
}

# ---- GitHub-style triggers (push, schedule, PR gate; JEG-1754) ---------------
# Runs on every exit path. Schedules are skipped when the pg_cron list can't be
# read, so a workflow pg_cron already dispatches is never started twice.
PGCRON_SQL="SELECT string_agg(DISTINCT (regexp_match(command, 'dispatch_gha_workflow\(\s*.([a-z0-9_.-]+\.ya?ml)'))[1], ',') FROM cron.job WHERE active AND command LIKE '%dispatch_gha_workflow%';"
run_triggers() {
  [ "${DRY_RUN}" -eq 1 ] && return 0
  local py="${HOME}/ddf-runner/gates/venv/bin/python" pgcron=""
  if [ ! -x "${py}" ]; then
    log "triggers: ${py} missing (run ci/local/pr-gate.sh once to create it); skipped"
    return 0
  fi
  local args=()
  pgcron="$(run_psql -c "${PGCRON_SQL}" || true)"
  # dispatch_vintage_check() dispatches source-vintage-check.yml.
  [ -n "${pgcron}" ] && args=( --pgcron "${pgcron},source-vintage-check.yml" )
  "${py}" "${SCRIPT_DIR}/triggers.py" tick ${args[@]+"${args[@]}"} || log_err "triggers.py tick failed"
}
trap run_triggers EXIT

# ---- initialise last_runid -------------------------------------------------
if [ ! -f "${STATE_FILE}" ]; then
  CURRENT_MAX="$(run_psql -c 'SELECT COALESCE(MAX(runid),0) FROM cron.job_run_details;' 2>/dev/null || echo 0)"
  echo "${CURRENT_MAX}" > "${STATE_FILE}"
  log "Initialised last_runid=${CURRENT_MAX} (skipping existing rows)"
  if [ "${DRY_RUN}" -eq 1 ]; then
    echo "[dry-run] No prior state; initialised to runid=${CURRENT_MAX}. Nothing to dispatch."
    exit 0
  fi
  exit 0
fi

LAST_RUNID="$(cat "${STATE_FILE}")"
log "Polling runid > ${LAST_RUNID}"

# ---- query new rows --------------------------------------------------------
# Rows that call dispatch_gha_workflow('<file>', '<inputs>'::jsonb)
# or dispatch_vintage_check() (which equals dispatch_gha_workflow('source-vintage-check.yml','{}'))
QUERY="
SELECT runid, command
FROM cron.job_run_details
WHERE runid > ${LAST_RUNID}
  AND status = 'succeeded'
  AND (
    command LIKE '%dispatch_gha_workflow%'
    OR command LIKE '%dispatch_vintage_check%'
  )
ORDER BY runid ASC;
"

ROWS="$(run_psql -c "${QUERY}" 2>/dev/null || echo "")"

if [ -z "${ROWS}" ]; then
  log "No new dispatch rows"
  exit 0
fi

NEW_MAX="${LAST_RUNID}"

while IFS='|' read -r runid command; do
  [ -z "${runid}" ] && continue

  # Parse workflow file and inputs from the command text
  WORKFLOW_FILE=""
  INPUTS_JSON="{}"

  if echo "${command}" | grep -q "dispatch_vintage_check"; then
    WORKFLOW_FILE="source-vintage-check.yml"
    INPUTS_JSON="{}"
  elif echo "${command}" | grep -q "dispatch_gha_workflow"; then
    # Extract first argument (workflow file) and second argument (inputs JSON)
    WORKFLOW_FILE="$(echo "${command}" | python3 -c "
import sys, re
m = re.search(r\"dispatch_gha_workflow\s*\(\s*'([^']+)'\", sys.stdin.read())
print(m.group(1) if m else '')
" 2>/dev/null)"
    INPUTS_JSON="$(echo "${command}" | python3 -c "
import sys, re, json
text = sys.stdin.read()
m = re.search(r\"dispatch_gha_workflow\s*\(\s*'[^']+'\s*,\s*'([^']+)'\", text)
if m:
    try:
        json.loads(m.group(1))
        print(m.group(1))
    except Exception:
        print('{}')
else:
    print('{}')
" 2>/dev/null)"
  fi

  if [ -z "${WORKFLOW_FILE}" ]; then
    log "Could not parse workflow from runid=${runid}: ${command}"
    NEW_MAX="${runid}"
    continue
  fi

  # Data jobs off (JEG-2083): GitHub got this dispatch too and runs it. The row
  # still counts as seen, so turning the switch back on replays nothing.
  if ! RUN_INPUTS="$(mac_dispatch_inputs "${WORKFLOW_FILE}" "${INPUTS_JSON}")"; then
    log "Left to GitHub: ${WORKFLOW_FILE} inputs=${INPUTS_JSON} (runid=${runid})"
    NEW_MAX="${runid}"
    continue
  fi
  INPUTS_JSON="${RUN_INPUTS}"

  if [ "${DRY_RUN}" -eq 1 ]; then
    echo "[dry-run] runid=${runid} → ${WORKFLOW_FILE} inputs=${INPUTS_JSON}"
  else
    log "Dispatching ${WORKFLOW_FILE} inputs=${INPUTS_JSON} (runid=${runid})"
    nohup "${SCRIPT_DIR}/run-workflow.sh" "${WORKFLOW_FILE}" "${INPUTS_JSON}" \
      >> "${LOG_DIR}/$(date -u '+%Y%m%dT%H%M%SZ')-poller-${WORKFLOW_FILE}.log" 2>&1 &
    log "Launched ${WORKFLOW_FILE} in background (pid=$!)"
  fi

  NEW_MAX="${runid}"
done <<< "${ROWS}"

if [ "${DRY_RUN}" -eq 0 ] && [ "${NEW_MAX}" != "${LAST_RUNID}" ]; then
  echo "${NEW_MAX}" > "${STATE_FILE}"
  log "Updated last_runid=${NEW_MAX}"
fi
