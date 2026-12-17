#!/usr/bin/env bash
# ci/local/pr-overlap.sh [branch-or-commit] – which open PRs touch the same files as yours? (JEG-1754)
#
# Run it before starting work on a file set and again before asking for a merge.
# Any overlap means two PRs will conflict or need a re-gate: sequence the tickets
# in Linear (blocked-by) or coordinate with that PR's owner instead of racing.
# With no argument it compares HEAD of the current checkout.

set -euo pipefail

REF="${1:-HEAD}"
SLUG="datadrivenfootball/fantasy-tools"
git fetch -q origin main
base="$(git merge-base origin/main "${REF}")"
mine="$(git diff --name-only "${base}" "${REF}" | sort -u)"
[ -n "${mine}" ] || { echo "pr-overlap: ${REF} changes no files relative to origin/main"; exit 0; }
self_sha="$(git rev-parse "${REF}")"

# REST, not `gh pr list`: GitHub search hides the flagged org's PRs.
gh api --paginate "repos/${SLUG}/pulls?state=open&per_page=100" --jq '.[] | "\(.number)\t\(.head.sha)\t\(.head.ref)\t\(.title)"' \
  | while IFS=$'\t' read -r number sha ref title; do
      [ "${sha}" = "${self_sha}" ] && continue
      shared="$(gh api --paginate "repos/${SLUG}/pulls/${number}/files?per_page=100" --jq '.[].filename' \
        | sort -u | comm -12 - <(printf '%s\n' "${mine}"))"
      [ -n "${shared}" ] || continue
      echo "#${number} ${ref}: ${title:0:70}"
      printf '%s\n' "${shared}" | head -15 | sed 's/^/    /'
    done | tee "${TMPDIR:-/tmp}/pr-overlap.$$"
[ -s "${TMPDIR:-/tmp}/pr-overlap.$$" ] || echo "pr-overlap: no open PR touches your files"
rm -f "${TMPDIR:-/tmp}/pr-overlap.$$"
