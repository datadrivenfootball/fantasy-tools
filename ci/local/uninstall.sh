#!/usr/bin/env bash
# ci/local/uninstall.sh
# Unload and remove the DDF runner launchd agent.
# Run this when GitHub Actions is restored and the local runner is no longer needed.

set -euo pipefail

LAUNCH_AGENTS_DIR="${HOME}/Library/LaunchAgents"
PLIST_DEST="${LAUNCH_AGENTS_DIR}/com.ddf.runner.poll.plist"

if [ -f "${PLIST_DEST}" ]; then
  echo "Unloading com.ddf.runner.poll..."
  launchctl unload "${PLIST_DEST}" 2>/dev/null || true
  rm -f "${PLIST_DEST}"
  echo "Removed: ${PLIST_DEST}"
else
  echo "Plist not found at ${PLIST_DEST} – nothing to remove."
fi

echo ""
echo "The DDF local runner has been uninstalled."
echo "Logs remain at: ${HOME}/Library/Logs/ddf-runner/"
echo "Runner clone remains at: ${HOME}/ddf-runner/repo  (delete manually if desired)"
