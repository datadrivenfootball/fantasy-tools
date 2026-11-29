#!/usr/bin/env bash
# ci/local/secrets.sh – export DDF runner secrets from macOS Keychain.
# Source this file; never execute it directly.
# NEVER print, log, or write any secret value.

_ddf_secret() {
  local name="$1"
  local val
  val="$(security find-generic-password -s "ddf-runner/${name}" -w 2>/dev/null)" || return 1
  export "${name}=${val}"
}

_ddf_secret SUPABASE_URL       || true
_ddf_secret SUPABASE_SERVICE_KEY || true
_ddf_secret ANTHROPIC_API_KEY  || true
_ddf_secret FIRECRAWL_API_KEY  || true
_ddf_secret LINEAR_API_KEY     || true
_ddf_secret ALERT_WEBHOOK_URL  || true
_ddf_secret CLOUDFLARE_API_TOKEN || true
_ddf_secret CLOUDFLARE_ACCOUNT_ID || true

# GITHUB_TOKEN from gh CLI
GITHUB_TOKEN="$(gh auth token 2>/dev/null)" && export GITHUB_TOKEN || true

# Postgres URL for the poller (separate service key to avoid logging the value)
_DDF_DB_URL="$(security find-generic-password -s "fantasy-tools-supabase-db-url" -w 2>/dev/null)" \
  && export _DDF_DB_URL || true

unset -f _ddf_secret
