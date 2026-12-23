#!/usr/bin/env bash
# ci/local/merge-pr.sh <pr-number> – merge a PR while GitHub Actions is down (JEG-1754).
#
# Jeremy, 2026-11-29: "Local gate is enough." This is the only way agents should
# merge code while the org is flagged. It refuses unless:
#   - the PR is open, not a draft, targets main and GitHub says it merges cleanly;
#   - ci/local/pr-gate.sh passed at the PR's current head commit (the automatic
#     gate in ci/local/triggers.py or a manual run; result in ~/ddf-runner/gates/results),
#     and the result line names that commit;
#   - a COMMENTED or APPROVED review exists on that same head commit (JEG-1987).
# Then it squash-merges with --admin (the required checks are pinned to the GitHub
# Actions app, so nothing we post can satisfy them), pinned to the gated commit.
# Merges run one at a time. A merged PR is a human commit on main, so the poller
# deploys the site (ci/local/triggers.py), in about 5 to 6 minutes, longer when
# the runner is busy.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PR="${1:?usage: ci/local/merge-pr.sh <pr-number>}"
SLUG="datadrivenfootball/fantasy-tools"
GATE_RESULTS="${HOME}/ddf-runner/gates/results"
MERGE_LOCK="${HOME}/ddf-runner/locks/merge.lock.d"
mkdir -p "$(dirname "${MERGE_LOCK}")"

until mkdir "${MERGE_LOCK}" 2>/dev/null; do
  holder="$(cat "${MERGE_LOCK}/pid" 2>/dev/null || true)"
  if [ -z "${holder}" ] && [ -n "$(find "${MERGE_LOCK}" -maxdepth 0 -mmin +2 2>/dev/null)" ]; then
    # Taken but no pid for 2+ minutes: the taker died between mkdir and writing it.
    rmdir "${MERGE_LOCK}" 2>/dev/null || true; continue
  fi
  if [ -n "${holder}" ] && ! kill -0 "${holder}" 2>/dev/null; then rm -rf "${MERGE_LOCK}"; continue; fi
  sleep 2
done
echo $$ > "${MERGE_LOCK}/pid"
trap 'rm -rf "${MERGE_LOCK}"' EXIT

fail() { echo "merge-pr: $*" >&2; exit 1; }

# GitHub computes mergeability lazily; UNKNOWN turns into MERGEABLE or CONFLICTING.
for _ in 1 2 3 4 5 6; do
  info="$(gh pr view "${PR}" --repo "${SLUG}" --json state,isDraft,baseRefName,headRefOid,mergeable,title)"
  mergeable="$(printf '%s' "${info}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["mergeable"])')"
  [ "${mergeable}" != "UNKNOWN" ] && break
  sleep 5
done
read -r state draft base sha < <(printf '%s' "${info}" | python3 -c '
import json, sys
d = json.load(sys.stdin)
print(d["state"], d["isDraft"], d["baseRefName"], d["headRefOid"])')

[ "${state}" = "OPEN" ] || fail "PR ${PR} is ${state}"
[ "${draft}" = "False" ] || fail "PR ${PR} is a draft"
[ "${base}" = "main" ] || fail "PR ${PR} targets ${base}, not main"
[ "${mergeable}" = "MERGEABLE" ] || fail "PR ${PR} is ${mergeable}: merge origin/main into the branch, fix conflicts, push (the gate reruns on the new head)"

result="$(cat "${GATE_RESULTS}/${sha}" 2>/dev/null || true)"
case "${result}" in
  passed\ draft-lane*)
    # Draft-lane result: re-verify the PR is still draft-only at this head (JEG-1955).
    # If files were added since the gate ran, a new full gate is needed.
    pr_files="$(gh api "repos/${SLUG}/pulls/${PR}/files" --jq '.[].filename' 2>/dev/null)" \
      || fail "could not fetch the PR's changed-file list to verify draft-lane eligibility"
    printf '%s\n' "${pr_files}" \
      | python3 "${SCRIPT_DIR}/draft_gate.py" --check-draft-only /dev/stdin \
      || fail "gate was draft-lane but the PR now touches non-draft paths; re-gate with the full gate: bash ci/local/pr-gate.sh --pr ${PR} ${sha}"
    ;;
  passed*) ;;
  failed*) fail "the local gate FAILED at ${sha:0:9}: ${result#* * * }" ;;
  *) fail "no local gate result for head ${sha:0:9} yet. The poller gates open PRs one at a time (about 70 min each); or run: bash ci/local/pr-gate.sh --pr ${PR} ${sha}" ;;
esac
# JEG-1987: the result line pr-gate.sh writes names the commit it gated. A file
# whose line names another commit (hand-written or copied) is not a receipt.
case " ${result} " in
  *" ${sha} "*) ;;
  *) fail "the gate result for ${sha:0:9} does not name that commit; rerun: bash ci/local/pr-gate.sh --pr ${PR} ${sha}" ;;
esac

# JEG-1987: one review on this exact head (AGENTS.md, Review and merge). A review
# of an older head does not count. PR #2624 merged with its only review on an
# older head.
reviewed=0
page=1
while :; do
  batch="$(gh api "repos/${SLUG}/pulls/${PR}/reviews?per_page=100&page=${page}")"
  read -r count hits < <(printf '%s' "${batch}" | SHA="${sha}" python3 -c '
import json, os, sys
rows = json.load(sys.stdin)
sha = os.environ["SHA"]
hits = [r for r in rows if r.get("commit_id") == sha and r.get("state") in ("COMMENTED", "APPROVED")]
print(len(rows), len(hits))')
  reviewed=$((reviewed + hits))
  [ "${count}" -lt 100 ] && break
  page=$((page + 1))
done
[ "${reviewed}" -gt 0 ] || fail "no review on head ${sha:0:9}. A review of an older head does not count; get one independent review on this head (AGENTS.md)"

echo "merge-pr: gate passed and ${reviewed} review(s) at ${sha:0:9}; squash-merging PR ${PR}"
gh pr merge "${PR}" --repo "${SLUG}" --admin --squash --match-head-commit "${sha}"
merged="$(gh pr view "${PR}" --repo "${SLUG}" --json mergeCommit --jq .mergeCommit.oid)"
echo "merge-pr: merged as ${merged}. The site deploy takes about 5 to 6 minutes, longer when the runner is busy; log: ~/Library/Logs/ddf-runner/*-trigger-pages.yml.log"
