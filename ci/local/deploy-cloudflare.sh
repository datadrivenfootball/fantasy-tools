#!/usr/bin/env bash
# ci/local/deploy-cloudflare.sh
# Mirrors pages.yml: sync, validate gate, then deploy to Cloudflare Pages.
# Called by run-workflow.sh when pages.yml is dispatched.
# Must be run from ~/ddf-runner/repo (run-workflow.sh does this via its cd).
# Env: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID must be exported (via secrets.sh).
#
# Block rule (same as pages.yml): deploy is skipped if validate-base or
# data-gate fails. The dist/ directory is built only when validation passes.

set -euo pipefail

RUNNER_REPO="${DDF_RUN_DIR:-${HOME}/ddf-runner/repo}"

cd "${RUNNER_REPO}"

echo "[deploy-cloudflare] Starting in $(pwd)"

# ---- sync reference artifacts ----------------------------------------------
echo "[deploy-cloudflare] make sync"
make sync

# ---- validate gate ---------------------------------------------------------
echo "[deploy-cloudflare] make validate-base"
if ! make validate-base; then
  echo "[deploy-cloudflare] validate-base FAILED – aborting deploy" >&2
  exit 1
fi

echo "[deploy-cloudflare] make data-gate"
if ! make data-gate; then
  echo "[deploy-cloudflare] data-gate FAILED – aborting deploy" >&2
  exit 1
fi

# ---- lineage check (warning only, mirrors rebuild-chain behaviour) ---------
echo "[deploy-cloudflare] check input lineage (warning only)"
python3 pipelines/check_input_lineage.py \
  || echo "[deploy-cloudflare] WARNING: input-lineage check failed (non-blocking)"

# ---- staging copy at /staging/ (JEG-1824); never holds main -----------------
if git fetch -q origin staging && git rev-parse --verify -q origin/staging >/dev/null; then
  python3 pipelines/build_staging_site.py build --ref origin/staging \
    || echo "[deploy-cloudflare] WARNING: staging build failed; this deploy has no /staging/" >&2
fi

# ---- deploy to Cloudflare Pages -------------------------------------------
if [ -z "${CLOUDFLARE_API_TOKEN:-}" ] || [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ]; then
  echo "[deploy-cloudflare] Missing CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID – skipping deploy" >&2
  exit 1
fi

echo "[deploy-cloudflare] Deploying dist/ to Cloudflare Pages"
npx --yes wrangler@3 pages deploy dist \
  --project-name ddf \
  --branch main

echo "[deploy-cloudflare] Deploy complete"
