#!/usr/bin/env bash
# ci/local/cleanup.sh – keep the local runner's disk use bounded (JEG-1749).
#
# Jeremy, 2026-11-29: keep computer space clear while these processes run.
# run-workflow.sh calls this at the end of every run while it still holds the
# global run lock. That lock covers DDF's own act jobs only: other runners on
# this Mac (ARC) also run act in host mode inside ~/.cache/act/<16 hex>, so the
# act-cache step skips while any act process runs and keeps any workspace
# touched in the last ACT_FRESH_MIN minutes (JEG-1929). Safe to run by hand:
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
# An act workspace with nothing modified in this many minutes is no longer in use.
ACT_FRESH_MIN="${DDF_ACT_FRESH_MIN:-120}"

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

# Is any act process running, ours or another runner's (ARC)? act runs as a
# process named "act" (Homebrew binary), or "gh-act" under `gh act`.
# Returns 0 = running, 1 = none, 2 = cannot tell (treated as running).
act_running() {
  command -v pgrep >/dev/null 2>&1 || return 2
  local name rc
  for name in act gh-act; do
    pgrep -x "${name}" >/dev/null 2>&1
    rc=$?
    [ "${rc}" -eq 0 ] && return 0
    [ "${rc}" -ne 1 ] && return 2
  done
  return 1
}

# 1. act per-run workspaces (16-hex folders, 300-600 MB each). act never deletes them.
# JEG-1929: the run lock alone let this delete an ARC act job's workspace mid-run.
# 16 hex digits. A glob, not -regex: GNU find reads \{16\} differently from BSD find.
ACT_WS_GLOB="$(printf '[0-9a-f]%.0s' 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16)"
act_cache="cleared"; act_removed=0; act_kept=0
if [ "${act_busy}" -eq 1 ]; then
  act_cache="skipped-lock"
  log "act cache skipped: run lock held by live pid ${lock_holder}"
elif [ -d "${ACT_CACHE}" ]; then
  act_running; act_rc=$?
  if [ "${act_rc}" -eq 0 ]; then
    act_cache="skipped-act-running"
    log "act cache skipped: an act process is running (pgrep -x act/gh-act), possibly another runner's"
  elif [ "${act_rc}" -ne 1 ]; then
    act_cache="skipped-unknown"
    log "act cache skipped: cannot check for running act processes (pgrep missing or failed)"
  else
    kept_names=""
    while IFS= read -r dir; do
      [ -n "${dir}" ] || continue
      # Anything inside modified recently means a job may still be using it.
      if [ -n "$(find "${dir}" -mmin -"${ACT_FRESH_MIN}" -print -quit 2>/dev/null)" ]; then
        act_kept=$((act_kept + 1)); kept_names="${kept_names} ${dir##*/}"
        continue
      fi
      # Re-check right before each delete: an act job may have started meanwhile.
      act_running; act_rc=$?
      if [ "${act_rc}" -ne 1 ]; then
        act_cache="stopped-act-started"
        log "act cache stopped after ${act_removed} removed: an act process started (or pgrep failed)"
        break
      fi
      rm -rf "${dir}" 2>/dev/null && act_removed=$((act_removed + 1))
    done < <(find "${ACT_CACHE}" -mindepth 1 -maxdepth 1 -type d -name "${ACT_WS_GLOB}" 2>/dev/null)
    [ "${act_kept}" -gt 0 ] && log "act cache kept ${act_kept} workspace(s) modified within ${ACT_FRESH_MIN} min:${kept_names}"
  fi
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
log "free ${before} MB -> ${after} MB (aggressive=${AGGRESSIVE}, act_busy=${act_busy}, act_cache=${act_cache}, act_removed=${act_removed}, act_kept=${act_kept})"
echo "cleanup: free ${before} MB -> ${after} MB"
