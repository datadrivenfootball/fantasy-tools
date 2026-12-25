# ci/local/run-lock.sh: the global run lock, granted in arrival order (JEG-1771).
# shellcheck shell=bash
# Sourced by run-workflow.sh, pr-gate.sh (for the gate lock, JEG-2017) and
# tests/test_local_runner_run_queue.py.
# bash 3.2 (macOS); no flock, so it relies on mkdir and rename being atomic.
#
# Workflows hard-code shared /tmp paths (/tmp/gh_shim, /tmp/dispatches.jsonl, ...).
# On GitHub each job has its own VM; on this Mac they would collide, so act runs
# hold ${LOCK_DIR}/run.lock.d (with a pid file) one at a time.
#
# Waiters used to loop on `mkdir run.lock.d`, so whichever polled first won. On
# 2026-11-30 an ESPN run queued at 12:40 UTC started at 14:23, after a warehouse
# run queued at 13:30. Now each waiter drops a ticket in ${LOCK_DIR}/run-queue.d,
# named <arrival-ns>.<pid> and holding its process start time, and only the
# oldest live ticket may take the lock. A ticket is dead when its pid is gone or
# now belongs to another process (start time differs, e.g. after a reboot); the
# head waiter deletes dead tickets as it passes them.
#
# The caller sets LOCK_DIR and defines log(). Functions:
#   run_queue_join     add this run's ticket (run_lock_acquire calls it if needed)
#   run_lock_acquire   wait until this run is the oldest live waiter, take the lock
#   run_queue_leave    drop this run's ticket; safe to call more than once
#   run_lock_release   remove run.lock.d if this run holds it; safe to call twice
# RUN_QUEUE_FRONT=1, set before joining, puts this ticket ahead of every ordinary
# one and behind earlier front tickets (pr-gate.sh, draft-only gates, JEG-2142).
# DDF_RUN_LOCK_POLL_S sets the poll interval in seconds (default 5).
#
# A second queue reuses these functions by setting RUN_LOCK, RUN_QUEUE,
# RUN_LOCK_POLL_S and RUN_LOCK_LABEL after sourcing (pr-gate.sh does this for
# gate.lock.d and gate-queue.d). Set them after, not before: sourcing resets them.

RUN_LOCK="${LOCK_DIR}/run.lock.d"
RUN_QUEUE="${LOCK_DIR}/run-queue.d"
RUN_TICKET=""
RUN_QUEUE_HEAD=""
HOLD_RUN_LOCK=0
RUN_QUEUE_FRONT=0
RUN_LOCK_POLL_S="${DDF_RUN_LOCK_POLL_S:-5}"
RUN_LOCK_LABEL="run lock"

# Process start time, used to tell a live waiter from a reused pid.
_run_proc_start() {
  LC_ALL=C ps -p "$1" -o lstart= 2>/dev/null | awk '{$1=$1; print}'
}

# Writes the ticket under a dot name, then renames it into place, so a reader
# never sees a half-written ticket (the glob below skips dot files).
_run_ticket_write() {
  local tmp="${RUN_QUEUE}/.new.$$"
  mkdir -p "${RUN_QUEUE}"
  _run_proc_start "$$" > "${tmp}"
  mv -f "${tmp}" "$1"
}

run_queue_join() {
  local key
  key="$(python3 -c 'import time; print("%020d" % time.time_ns())' 2>/dev/null || true)"
  # Without python3, fall back to whole seconds (same 20-digit width).
  [ -n "${key}" ] || key="$(printf '%011d000000000' "$(date +%s)")"
  # Front tickets: the arrival key minus 10^18 ns (about 32 years). Still 20
  # digits, so waiters running an older copy of this file sort them the same way.
  if [ "${RUN_QUEUE_FRONT}" = "1" ]; then
    key="$(printf '%020d' "$((10#${key} - 1000000000000000000))")"
  fi
  RUN_TICKET="${RUN_QUEUE}/${key}.$$"
  _run_ticket_write "${RUN_TICKET}"
}

run_queue_leave() {
  if [ -n "${RUN_TICKET}" ]; then rm -f "${RUN_TICKET}"; fi
  rm -f "${RUN_QUEUE}/.new.$$"
  RUN_TICKET=""
}

# 0 if the ticket's waiter is alive, 1 if it is dead.
_run_ticket_live() {
  local name pid want have
  name="${1##*/}"
  pid="${name##*.}"
  [ "${pid}" = "$$" ] && return 0
  case "${pid}" in ''|*[!0-9]*) return 1 ;; esac
  kill -0 "${pid}" 2>/dev/null || return 1
  want="$(cat "$1" 2>/dev/null || true)"
  [ -z "${want}" ] && return 0
  have="$(_run_proc_start "${pid}")"
  [ "${have}" = "${want}" ]
}

# Sets RUN_QUEUE_HEAD to the oldest live ticket and deletes dead ones before it.
# Also removes .new.<pid> temp files left by SIGKILLed waiters (JEG-2036):
# the shell glob * skips dot files, so they would otherwise accumulate.
# Never removes a .new.<pid> whose pid is still alive (owner may be mid-rename).
_run_queue_head() {
  # Byte order: names are a 20-digit arrival key, so this is arrival order
  # (front tickets first, see run_queue_join).
  local LC_ALL=C t pid
  RUN_QUEUE_HEAD=""
  # Sweep .new.<pid> temp files whose pid is dead before scanning tickets.
  for t in "${RUN_QUEUE}"/.new.*; do
    [ -e "${t}" ] || continue
    pid="${t##*/.new.}"
    case "${pid}" in ''|*[!0-9]*) continue ;; esac
    kill -0 "${pid}" 2>/dev/null || rm -f "${t}"
  done
  for t in "${RUN_QUEUE}"/*; do
    [ -e "${t}" ] || continue
    if _run_ticket_live "${t}"; then
      RUN_QUEUE_HEAD="${t}"
      return 0
    fi
    log "Queue for the ${RUN_LOCK_LABEL}: skipping dead waiter ${t##*/}"
    rm -f "${t}"
  done
  return 0
}

run_lock_acquire() {
  local holder ahead=0 t started
  [ -n "${RUN_TICKET}" ] || run_queue_join
  for t in "${RUN_QUEUE}"/*; do
    if [ -e "${t}" ] && [ "${t}" \< "${RUN_TICKET}" ]; then ahead=$((ahead + 1)); fi
  done
  log "Queued for the ${RUN_LOCK_LABEL} as ${RUN_TICKET##*/} (${ahead} ticket(s) ahead)"
  started="$(date +%s)"
  while :; do
    # Someone removed our ticket by hand: put it back in the same place.
    [ -e "${RUN_TICKET}" ] || _run_ticket_write "${RUN_TICKET}"
    _run_queue_head
    if [ "${RUN_QUEUE_HEAD}" = "${RUN_TICKET}" ]; then
      if mkdir "${RUN_LOCK}" 2>/dev/null; then
        HOLD_RUN_LOCK=1
        break
      fi
      # Only the head clears a stale lock, so two waiters never race to do it.
      holder="$(cat "${RUN_LOCK}/pid" 2>/dev/null || echo "")"
      if [ -z "${holder}" ] && [ -n "$(find "${RUN_LOCK}" -maxdepth 0 -mmin +2 2>/dev/null)" ]; then
        # Taken but no pid for 2+ minutes: the taker died between mkdir and writing it.
        # An empty pid file (from an older, non-atomic write) counts as no pid. On
        # failure fall through to the sleep, so this never spins.
        log "Removing stale ${RUN_LOCK_LABEL} (no pid for 2+ minutes)"
        rm -f "${RUN_LOCK}/pid"
        if rmdir "${RUN_LOCK}" 2>/dev/null; then continue; fi
      fi
      if [ -n "${holder}" ] && ! kill -0 "${holder}" 2>/dev/null; then
        log "Removing stale ${RUN_LOCK_LABEL} (pid ${holder} is gone)"
        rm -rf "${RUN_LOCK}"
        continue
      fi
    fi
    sleep "${RUN_LOCK_POLL_S}"
  done
  # Atomic: the pid file is either missing or complete, never empty.
  echo $$ > "${RUN_LOCK}.pid.$$"
  mv -f "${RUN_LOCK}.pid.$$" "${RUN_LOCK}/pid"
  run_queue_leave
  log "Acquired ${RUN_LOCK_LABEL} (waited $(( $(date +%s) - started )) s)"
}

run_lock_release() {
  if [ "${HOLD_RUN_LOCK}" -eq 1 ]; then
    # Remove the lock only while its pid is ours. On 2026-12-01 a second
    # release deleted a lock another run had just taken, and four act runs then
    # ran at once (the warehouse lost its CBS import). A lock left without a pid
    # is cleared by the stale-lock rule above after 2 minutes.
    if [ "$(cat "${RUN_LOCK}/pid" 2>/dev/null || echo "")" = "$$" ]; then
      rm -rf "${RUN_LOCK}"
    else
      log "Not removing the ${RUN_LOCK_LABEL}: it is no longer ours"
    fi
    HOLD_RUN_LOCK=0
  fi
}
