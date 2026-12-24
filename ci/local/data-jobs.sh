#!/usr/bin/env bash
# ci/local/data-jobs.sh – who runs the data jobs, this Mac or GitHub? (JEG-2083)
# Sourced by poll-dispatches.sh and gh-shim/gh; triggers.py applies the same rule.
#
# Jeremy, 2026-12-24 (option A): GitHub runs them. The switch is a file:
#   touch ~/ddf-runner/data-jobs.off   GitHub runs the data jobs
#   rm    ~/ddf-runner/data-jobs.off   this Mac runs them too (Actions is down)
# With the file present this Mac still runs what GitHub can't or doesn't:
#   pages.yml                          the live-site deploy
#   fantasysharks-supabase-sync.yml    the source answers GitHub's servers with 403
#   source-probe.yml, fantasysharks only, which starts that sync
#   source-lateness.yml, hourly        triggers.py; GitHub starts it every 5-6 hours

data_jobs_off() { [ -e "${DDF_RUNNER_HOME:-${HOME}/ddf-runner}/data-jobs.off" ]; }

# mac_keeps <workflow.yml>: does this Mac run it even while data jobs are off?
mac_keeps() {
  case "$1" in
    pages.yml|fantasysharks-supabase-sync.yml) return 0 ;;
    *) return 1 ;;
  esac
}

# mac_dispatch_inputs <workflow.yml> <inputs-json>: print the inputs to run a
# dispatch with, or return 1 when GitHub runs it and this Mac must not.
mac_dispatch_inputs() {
  if ! data_jobs_off || mac_keeps "$1"; then
    printf '%s\n' "$2"
    return 0
  fi
  [ "$1" = "source-probe.yml" ] || return 1
  python3 - "$2" <<'PY'
import json, sys
inputs = json.loads(sys.argv[1])
sources = [s.strip() for s in (inputs.get("sources") or "").split(",") if s.strip()]
if sources and "fantasysharks" not in sources:
    sys.exit(1)
print(json.dumps({**inputs, "sources": "fantasysharks"}))
PY
}
