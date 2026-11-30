#!/usr/bin/env bash
# ci/local/secrets.sh – export DDF runner secrets from macOS Keychain.
# Source this file; never execute it directly.
# NEVER print, log, or write any secret value.

# Pipelines need Python 3.11+ (fromisoformat with "+00" offsets); macOS ships 3.9.
# Put a python3 -> Homebrew python3.12 shim first on PATH for make and scripts.
_ddf_py="${DDF_PYTHON:-/opt/homebrew/bin/python3.12}"
if [ -x "${_ddf_py}" ]; then
  mkdir -p "${HOME}/ddf-runner/bin"
  # Concurrent runs can race here: create each link under a temp name, then rename it into place.
  for _ddf_name in python3 python; do
    if [ "$(readlink "${HOME}/ddf-runner/bin/${_ddf_name}" 2>/dev/null)" != "${_ddf_py}" ]; then
      _ddf_tmp="${HOME}/ddf-runner/bin/.${_ddf_name}.$$"
      ln -sf "${_ddf_py}" "${_ddf_tmp}" && mv -f "${_ddf_tmp}" "${HOME}/ddf-runner/bin/${_ddf_name}" || true
    fi
  done
  export PATH="${HOME}/ddf-runner/bin:${PATH}"
fi

# While GitHub Actions is down, `gh workflow run` must start workflows locally (see gh-shim/gh).
_ddf_shim_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/gh-shim"
if [ -x "${_ddf_shim_dir}/gh" ]; then
  export PATH="${_ddf_shim_dir}:${PATH}"
fi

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
_ddf_secret MAIN_WRITER_APP_ID || true
# The App private key is a multi-line PEM; `security -w` hex-encodes values with
# newlines, so it is stored base64-encoded on one line and decoded here.
_ddf_pem_b64="$(security find-generic-password -s "ddf-runner/MAIN_WRITER_APP_PRIVATE_KEY_B64" -w 2>/dev/null || true)"
if [ -n "${_ddf_pem_b64}" ]; then
  MAIN_WRITER_APP_PRIVATE_KEY="$(printf '%s' "${_ddf_pem_b64}" | base64 -D)"
  export MAIN_WRITER_APP_PRIVATE_KEY
fi
unset _ddf_pem_b64

# GITHUB_TOKEN for act jobs (checkout, gh calls, and main publications through
# app-token-override). Use the fine-grained token limited to fantasy-tools
# (Contents/Issues/Actions write), not the broad gh CLI token (JEG-1749, Jeremy
# 2026-11-29 "Tighten both"). Fails closed: without it, jobs get no token unless
# DDF_ALLOW_GH_TOKEN=1 is set for a one-off run.
if GITHUB_TOKEN="$(security find-generic-password -s "ddf-runner/RUNNER_GITHUB_TOKEN" -w 2>/dev/null)" \
    && [ -n "${GITHUB_TOKEN}" ]; then
  export GITHUB_TOKEN
elif [ "${DDF_ALLOW_GH_TOKEN:-0}" = "1" ]; then
  GITHUB_TOKEN="$(gh auth token 2>/dev/null)" && export GITHUB_TOKEN || true
else
  unset GITHUB_TOKEN
  echo "secrets.sh: ddf-runner/RUNNER_GITHUB_TOKEN missing; act jobs get no GitHub token" >&2
fi

# Postgres URL for the poller (separate service key to avoid logging the value)
_DDF_DB_URL="$(security find-generic-password -s "fantasy-tools-supabase-db-url" -w 2>/dev/null)" \
  && export _DDF_DB_URL || true

unset -f _ddf_secret
