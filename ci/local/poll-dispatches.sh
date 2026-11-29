#!/usr/bin/env bash
# ci/local/poll-dispatches.sh
# Polls cron.job_run_details for new pg_cron rows that dispatch a GHA workflow,
# then launches run-workflow.sh in the background for each.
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
mkdir -p "${STATE_DIR}" "${LOG_DIR}"

DRY_RUN=0
for arg in "$@"; do
  case "${arg}" in
    --dry-run) DRY_RUN=1 ;;
    *) echo "Unknown argument: ${arg}" >&2; exit 1 ;;
  esac
done

log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] poll-dispatches: $*" | tee -a "${LOG_DIR}/poller.log"; }
log_err() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] poll-dispatches ERROR: $*" | tee -a "${LOG_DIR}/poller.log" >&2; }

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
