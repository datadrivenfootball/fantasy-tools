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

# JEG-1923: a checkout where the PR gate put the pinned test snapshot over the
# live data must never publish it.
if [ -e data/.pr-gate-snapshot ]; then
  echo "[deploy-cloudflare] data/.pr-gate-snapshot present: this checkout holds the PR-gate data snapshot, not live data - aborting deploy" >&2
  exit 1
fi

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

# ---- deploy to Cloudflare Pages -------------------------------------------
if [ -z "${CLOUDFLARE_API_TOKEN:-}" ] || [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ]; then
  echo "[deploy-cloudflare] Missing CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID – skipping deploy" >&2
  exit 1
fi

echo "[deploy-cloudflare] Deploying dist/ to Cloudflare Pages"
# Cloudflare sometimes drops the connection on the last request ("fetch failed"). Files already uploaded are
# skipped on the next try, so a retry costs seconds; a failed run costs a whole new build.
uploaded=""
for try in 1 2 3; do
  rc=0
  npx --yes wrangler@3 pages deploy dist \
    --project-name ddf \
    --branch main || rc=$?
  if [ "${rc}" -eq 0 ]; then uploaded=1; break; fi
  echo "[deploy-cloudflare] upload failed (rc=${rc}), try ${try} of 3" >&2
  [ "${try}" -eq 3 ] || sleep "${DDF_UPLOAD_WAIT:-30}"
done
# However the loop ended, only a finished upload counts as a deploy.
if [ -z "${uploaded}" ]; then
  echo "[deploy-cloudflare] upload FAILED - the live site was not updated" >&2
  exit 1
fi

echo "[deploy-cloudflare] Deploy complete"
