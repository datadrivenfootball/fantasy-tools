#!/usr/bin/env bash
# ci/local/deploy-public.sh
# Publishes the public site (JEG-2401, Jeremy 2027-01-01: "A. Yes, set it up") to its own Cloudflare Pages project.
# run-workflow.sh runs it after deploy-cloudflare.sh has published the private site, in the same checkout, so it uses
# the dist/ that just passed validate-base and data-gate. A failure here never changes the private site's result.
# Env: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID must be exported (via secrets.sh).

set -euo pipefail

cd "${DDF_RUN_DIR:?DDF_RUN_DIR is not set}"

if [ -e data/.pr-gate-snapshot ]; then
  echo "[deploy-public] data/.pr-gate-snapshot present: this checkout holds test data - aborting" >&2
  exit 1
fi
if [ -z "${CLOUDFLARE_API_TOKEN:-}" ] || [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ]; then
  echo "[deploy-public] Missing CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID - not published" >&2
  exit 1
fi

echo "[deploy-public] make sync-public"
make sync-public
echo "[deploy-public] source-name and launch check"
python3 pipelines/public_privacy.py dist-public --launch

# wrangler also publishes the functions/ folder of the folder it runs in. The repo root's is the private site's, so
# this runs in public-host/, which holds only the public site's own.
SITE="${PWD}/dist-public"
cd public-host
for try in 1 2 3; do
  rc=0
  npx --yes wrangler@3 pages deploy "${SITE}" --project-name ddf-public --branch main || rc=$?
  if [ "${rc}" -eq 0 ]; then
    echo "[deploy-public] Deploy complete"
    exit 0
  fi
  echo "[deploy-public] upload failed (rc=${rc}), try ${try} of 3" >&2
  [ "${try}" -eq 3 ] || sleep "${DDF_UPLOAD_WAIT:-30}"
done
echo "[deploy-public] upload FAILED - the public site was not updated" >&2
exit 1
