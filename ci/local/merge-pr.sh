#!/usr/bin/env bash
# ci/local/merge-pr.sh <pr-number> – merge a PR while GitHub Actions is down (JEG-1754).
#
# Jeremy, 2026-11-29: "Local gate is enough." This is the only way agents should
# merge code while the org is flagged. It refuses unless:
#   - the PR is open, not a draft, targets main and GitHub says it merges cleanly;
#   - one full gate passed at the PR's current head commit (JEG-2101). Either
#     ci/local/pr-gate.sh on this Mac (automatic from ci/local/triggers.py or a
#     manual run; result in ~/ddf-runner/gates/results), or, when the Mac has no
#     result for that head, GitHub's own `preview` and `v2-render` checks with no
#     other GitHub Actions workflow failing or unfinished. A Mac failure always blocks.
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
# github_gate: prints "passed", or why GitHub's checks at ${sha} do not count.
# Only GitHub Actions checks count, and only from the newest run of each workflow:
# a superseded run leaves cancelled jobs on the commit whose names never come back.
github_gate() {
  local runs checks
  runs="$(gh api --paginate --slurp "repos/${SLUG}/actions/runs?head_sha=${sha}&per_page=100")" || return 1
  checks="$(gh api --paginate --slurp "repos/${SLUG}/commits/${sha}/check-runs?per_page=100")" || return 1
  printf '%s\n%s\n' "$(printf '%s' "${runs}" | tr -d '\n')" "$(printf '%s' "${checks}" | tr -d '\n')" | SHA="${sha}" python3 -c '
import json, os, sys
sha = os.environ["SHA"]
runs, checks = (json.loads(line) for line in sys.stdin)
newest = {}
for page in runs:
    for run in page["workflow_runs"]:
        key = (run["workflow_id"], run["event"])
        if run["head_sha"] == sha and (key not in newest or run["id"] > newest[key]["id"]):
            newest[key] = run
problems = []
for run in newest.values():
    state = run["conclusion"] if run["status"] == "completed" else run["status"]
    if state not in ("success", "skipped", "neutral"):
        problems.append("workflow " + run["name"] + " is " + str(state))
suites = {run["check_suite_id"] for run in newest.values()}
required = {"preview": [], "v2-render": []}
for page in checks:
    for check in page["check_runs"]:
        if (check.get("app") or {}).get("slug") != "github-actions" or check.get("head_sha") != sha:
            continue
        if (check.get("check_suite") or {}).get("id") in suites and check["name"] in required:
            required[check["name"]].append(check["conclusion"] if check["status"] == "completed" else check["status"])
for name, states in required.items():
    if not states:
        problems.append(name + " has not reported")
    problems += [name + " is " + str(state) for state in states if state != "success"]
print("; ".join(sorted(problems)) or "passed")'
}

case "${result}" in
  passed\ draft-lane*)
    # Draft-lane result: re-verify the PR is still draft-only at this head (JEG-1955).
    # If files were added since the gate ran, a new full gate is needed.
    pr_files="$(gh api "repos/${SLUG}/pulls/${PR}/files" --jq '.[].filename' 2>/dev/null)" \
      || fail "could not fetch the PR's changed-file list to verify draft-lane eligibility"
    printf '%s\n' "${pr_files}" \
      | python3 "${SCRIPT_DIR}/draft_gate.py" --check-draft-only /dev/stdin \
      || fail "gate was draft-lane but the PR now touches non-draft paths; re-gate with the full gate: bash ci/local/pr-gate.sh --pr ${PR} ${sha}"
    gate="Mac draft gate" ;;
  passed*) gate="Mac gate" ;;
  failed*) fail "the local gate FAILED at ${sha:0:9}: ${result#* * * }" ;;
  "")
    github="$(github_gate)" || fail "could not read GitHub's checks at ${sha:0:9}, and the Mac gate has no result for it"
    [ "${github}" = "passed" ] || fail "no Mac gate result for head ${sha:0:9}, and GitHub's checks are not green: ${github}. Wait for either one, or run: bash ci/local/pr-gate.sh --pr ${PR} ${sha}"
    gate="GitHub preview and v2-render" ;;
  *) fail "unrecognised gate result for ${sha:0:9}: ${result}" ;;
esac

echo "merge-pr: gate passed at ${sha:0:9} (${gate}); squash-merging PR ${PR}"
gh pr merge "${PR}" --repo "${SLUG}" --admin --squash --match-head-commit "${sha}"
merged="$(gh pr view "${PR}" --repo "${SLUG}" --json mergeCommit --jq .mergeCommit.oid)"
echo "merge-pr: merged as ${merged}. The site deploy takes about 5 to 6 minutes, longer when the runner is busy; log: ~/Library/Logs/ddf-runner/*-trigger-pages.yml.log"
