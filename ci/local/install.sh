#!/usr/bin/env bash
# ci/local/install.sh
# Install and load the DDF runner launchd agent.
# After running this, Jeremy should run:
#   launchctl load ~/Library/LaunchAgents/com.ddf.runner.poll.plist
# to activate the poller (or the script prompts to load it).
#
# NOTE: Per AGENTS.md, Mac launchd changes need Jeremy's explicit yes.
# This script installs the plist but does NOT load it; Jeremy loads it.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLIST_SRC="${SCRIPT_DIR}/com.ddf.runner.poll.plist"
LAUNCH_AGENTS_DIR="${HOME}/Library/LaunchAgents"
PLIST_DEST="${LAUNCH_AGENTS_DIR}/com.ddf.runner.poll.plist"
LOG_DIR="${HOME}/Library/Logs/ddf-runner"

mkdir -p "${LAUNCH_AGENTS_DIR}" "${LOG_DIR}"

# Seed the act tool cache with a Python 3.12 venv. Without it, actions/setup-python
# in host mode runs `sudo installer -pkg ...` and hangs on a password prompt.
# /Users/runner must exist and be owned by this user (one-time sudo, see docs).
PY_SRC="${DDF_PYTHON:-/opt/homebrew/bin/python3.12}"
if [ -x "${PY_SRC}" ] && [ -w /Users/runner ]; then
  PY_VER="$("${PY_SRC}" -c 'import platform; print(platform.python_version())')"
  PY_DIR="/Users/runner/hostedtoolcache/Python/${PY_VER}/arm64"
  if [ ! -f "${PY_DIR}.complete" ]; then
    mkdir -p "$(dirname "${PY_DIR}")"
    "${PY_SRC}" -m venv "${PY_DIR}"
    touch "${PY_DIR}.complete"
  fi
  echo "Tool cache Python: ${PY_DIR}"
else
  echo "WARNING: could not seed the Python tool cache (need ${PY_SRC} and a writable /Users/runner)" >&2
fi

# Copy the scripts to a stable location so the poller does not depend on a git worktree.
INSTALL_ROOT="${HOME}/ddf-runner"
mkdir -p "${INSTALL_ROOT}/ci/local"
# Replace each file with a rename, never in place: bash reads a running script
# incrementally, so overwriting run-workflow.sh while a run waits for the lock
# makes that run resume at a stale offset and die mid-command (JEG-1754,
# 2026-11-30: it left an empty run lock that stalled 13 runs for 90 minutes).
for src in "${SCRIPT_DIR}"/*.sh "${SCRIPT_DIR}"/*.py "${SCRIPT_DIR}"/*.plist; do
  dest="${INSTALL_ROOT}/ci/local/$(basename "${src}")"
  cp -p "${src}" "${dest}.new.$$" && mv -f "${dest}.new.$$" "${dest}"
done
mkdir -p "${INSTALL_ROOT}/ci/local/gh-shim"
cp "${SCRIPT_DIR}/gh-shim/gh" "${INSTALL_ROOT}/ci/local/gh-shim/gh"
chmod +x "${INSTALL_ROOT}/ci/local/gh-shim/gh"
mkdir -p "${INSTALL_ROOT}/ci/local/app-token-override"
cp "${SCRIPT_DIR}/app-token-override/action.yml" "${INSTALL_ROOT}/ci/local/app-token-override/action.yml"

# Substitute placeholders in the plist
sed \
  -e "s|INSTALL_PREFIX|${INSTALL_ROOT}|g" \
  -e "s|HOME_PLACEHOLDER|${HOME}|g" \
  "${PLIST_SRC}" > "${PLIST_DEST}"

echo "Installed: ${PLIST_DEST}"
echo ""
echo "The poller is NOT loaded yet."
echo "To start it, run:"
echo "  launchctl load ${PLIST_DEST}"
echo ""
echo "To verify it loaded:"
echo "  launchctl list com.ddf.runner.poll"
echo ""
echo "Logs: ${LOG_DIR}/poller.log"
