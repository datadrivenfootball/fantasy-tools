#!/usr/bin/env bash
# ci/local/check-secrets.sh – report which Keychain secrets are present or missing.
# Never prints secret values.
set -euo pipefail

RUNNER_SECRETS=(
  SUPABASE_URL
  SUPABASE_SERVICE_KEY
  ANTHROPIC_API_KEY
  FIRECRAWL_API_KEY
  LINEAR_API_KEY
  ALERT_WEBHOOK_URL
  CLOUDFLARE_API_TOKEN
  CLOUDFLARE_ACCOUNT_ID
  MAIN_WRITER_APP_ID
  MAIN_WRITER_APP_PRIVATE_KEY_B64
)

ok=0
fail=0

echo "DDF runner secret check"
echo "========================"

for name in "${RUNNER_SECRETS[@]}"; do
  if security find-generic-password -s "ddf-runner/${name}" -w >/dev/null 2>&1; then
    echo "  PRESENT  $name"
    (( ok++ )) || true
  else
    echo "  MISSING  $name"
    (( fail++ )) || true
  fi
done

# GITHUB_TOKEN via gh
if gh auth token >/dev/null 2>&1; then
  echo "  PRESENT  GITHUB_TOKEN (via gh auth)"
  (( ok++ )) || true
else
  echo "  MISSING  GITHUB_TOKEN (gh not authenticated)"
  (( fail++ )) || true
fi

# DB URL
if security find-generic-password -s "fantasy-tools-supabase-db-url" -w >/dev/null 2>&1; then
  echo "  PRESENT  DB_URL (fantasy-tools-supabase-db-url)"
  (( ok++ )) || true
else
  echo "  MISSING  DB_URL (fantasy-tools-supabase-db-url)"
  (( fail++ )) || true
fi

echo "========================"
echo "  ${ok} present, ${fail} missing"
[ "${fail}" -eq 0 ]
