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

# Substitute placeholders in the plist
sed \
  -e "s|INSTALL_PREFIX|${SCRIPT_DIR%/ci/local}|g" \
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
