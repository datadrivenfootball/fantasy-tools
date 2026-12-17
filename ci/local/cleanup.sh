#!/usr/bin/env bash
# ci/local/cleanup.sh – keep the local runner's disk use bounded (JEG-1749).
#
# Jeremy, 2026-11-29: keep computer space clear while these processes run.
# run-workflow.sh calls this at the end of every run while it still holds the
# global run lock, so no act job is using ~/.cache/act. Safe to run by hand:
#   bash ~/ddf-runner/ci/local/cleanup.sh            # normal retention
#   bash ~/ddf-runner/ci/local/cleanup.sh --aggressive
# Only touches runner-owned paths. Never touches the repo clone's history, the
# action caches act reuses, Playwright browsers, or anything outside ddf-runner.

set -uo pipefail

AGGRESSIVE=0
[ "${1:-}" = "--aggressive" ] && AGGRESSIVE=1

RUNNER_HOME="${HOME}/ddf-runner"
ACT_CACHE="${HOME}/.cache/act"
LOG_DIR="${HOME}/Library/Logs/ddf-runner"
RUN_LOCK="${RUNNER_HOME}/locks/run.lock.d"
KEEP_RUN_DIR="${DDF_RUN_DIR:-}"   # the calling run's own worktree, removed by its trap

free_mb() { df -m "${HOME}" | awk 'NR==2 {print $4}'; }
log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] cleanup: $*" >> "${LOG_DIR}/cleanup.log"; }

before="$(free_mb)"
# Free space under 5 GB switches to short retention.
[ "${before}" -lt 5120 ] && AGGRESSIVE=1
ARTIFACT_DAYS=14; LOG_DAYS=14
[ "${AGGRESSIVE}" -eq 1 ] && { ARTIFACT_DAYS=2; LOG_DAYS=3; }

# Is another act job running? Only the caller may hold the run lock while we clear act workspaces.
lock_holder="$(cat "${RUN_LOCK}/pid" 2>/dev/null || true)"
act_busy=0
if [ -n "${lock_holder}" ] && [ "${lock_holder}" != "${DDF_RUN_LOCK_PID:-}" ] && kill -0 "${lock_holder}" 2>/dev/null; then
  act_busy=1
fi

# 1. act per-run workspaces (16-hex folders, 300-600 MB each). act never deletes them.
if [ "${act_busy}" -eq 0 ]; then
  find "${ACT_CACHE}" -mindepth 1 -maxdepth 1 -type d -regex '.*/[0-9a-f]\{16\}' -exec rm -rf {} + 2>/dev/null
fi

# 2. Leftover run worktrees (normally removed by run-workflow.sh's trap).
if [ -d "${RUNNER_HOME}/runs" ]; then
  find "${RUNNER_HOME}/runs" -mindepth 1 -maxdepth 1 -type d -mmin +120 | while read -r dir; do
    [ "${dir}" = "${KEEP_RUN_DIR}" ] && continue
    git -C "${RUNNER_HOME}/repo" worktree remove --force "${dir}" >/dev/null 2>&1 || rm -rf "${dir}"
  done
fi
# 3. Leftover PR-gate worktrees (a live gate refreshes its folder; 6 h means abandoned).
find "${RUNNER_HOME}/gates" -mindepth 1 -maxdepth 1 -type d -name 'wt-*' -mmin +360 2>/dev/null | while read -r dir; do
  git -C "${RUNNER_HOME}/repo" worktree remove --force "${dir}" >/dev/null 2>&1 || rm -rf "${dir}"
done
git -C "${RUNNER_HOME}/repo" worktree prune >/dev/null 2>&1
find "${RUNNER_HOME}/gates/results" -type f -mtime +30 -delete 2>/dev/null

# 4. Artifacts (GitHub keeps these 14 days) and logs.
find "${RUNNER_HOME}/artifacts" -mindepth 1 -maxdepth 1 -mtime +"${ARTIFACT_DAYS}" -exec rm -rf {} + 2>/dev/null
find "${LOG_DIR}" -type f \( -name '*.log' -o -name '*.out' \) ! -name poller.log ! -name cleanup.log \
  -mtime +"${LOG_DAYS}" -delete 2>/dev/null
for f in "${LOG_DIR}/poller.log" "${LOG_DIR}/cleanup.log"; do
  if [ -f "${f}" ] && [ "$(wc -c < "${f}")" -gt 5242880 ]; then
    tail -c 1048576 "${f}" > "${f}.tmp" && mv -f "${f}.tmp" "${f}"
  fi
done

# 5. Runner scratch space and the shared clone's loose objects.
find "${RUNNER_HOME}/tmp" "${RUNNER_HOME}/tool-cache" -mindepth 1 -mtime +1 -exec rm -rf {} + 2>/dev/null
git -C "${RUNNER_HOME}/repo" gc --auto --quiet >/dev/null 2>&1

after="$(free_mb)"
log "free ${before} MB -> ${after} MB (aggressive=${AGGRESSIVE}, act_busy=${act_busy})"
echo "cleanup: free ${before} MB -> ${after} MB"
