#!/usr/bin/env bash
# ci/local/merge-pr.sh <pr-number> – merge a PR once one full gate passed (JEG-1754, JEG-2101).
#
# Jeremy, 2026-12-23: "Yes, either one counts" (the Mac gate or GitHub's checks).
# This is the only way agents should merge code. It refuses unless:
#   - the PR is open, not a draft, targets main and GitHub says it merges cleanly;
#   - one full gate passed at the PR's current head commit (JEG-2101). Either
#     ci/local/pr-gate.sh on this Mac (automatic from ci/local/triggers.py or a
#     manual run; result in ~/ddf-runner/gates/results), or, when the Mac has no
#     result for that head, GitHub's own `preview` and `v2-render` checks with no
#     other GitHub Actions workflow failing or unfinished. A Mac failure always blocks,
#     also when only its `local-gate` commit status is left to show it. When GitHub
#     skipped the build and tests as docs-only, the PR's files must all be docs now.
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

result=""
if [ -e "${GATE_RESULTS}/${sha}" ]; then
  result="$(cat "${GATE_RESULTS}/${sha}")" || fail "could not read the Mac gate result for ${sha:0:9}"
  [ -n "${result}" ] || fail "the Mac gate result for ${sha:0:9} is empty"
fi
# Every path the PR touches, a moved file under both its old and its new name.
pr_files() { gh api --paginate "repos/${SLUG}/pulls/${PR}/files?per_page=100" --jq '.[] | .filename, (.previous_filename // empty)'; }
# docs_only: the files on stdin are all docs, by the rule in preview.yml's docs-only job.
# GitHub lists at most 3,000 files, so a list that long may be cut short and does not count.
docs_only() {
  local f count=0
  while IFS= read -r f; do
    count=$((count + 1))
    case "${f}" in
      docs/methodology.md|docs/math-review-agenda.md|docs/use-ddf-in-claude-chatgpt.md|app/llm/*) return 1 ;;
      *.md|docs/*) ;;
      *) return 1 ;;
    esac
  done
  [ "${count}" -gt 0 ] && [ "${count}" -lt 3000 ]
}
# github_gate: prints "passed", "passed docs-only" (build and tests skipped), or why GitHub's checks at ${sha} do not count.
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
# Each required check and the jobs that do its work, from its own workflow file only.
files = {"preview.yml": ("preview", ("preview-build", "preview-shard")), "v2-render-test.yml": ("v2-render", ("render-tests",))}
suites = {run["check_suite_id"]: files.get(run["path"].split("@")[0].split("/")[-1]) for run in newest.values()}
required = {"preview": [], "v2-render": []}
work = {job: [] for _, jobs in files.values() for job in jobs}
for page in checks:
    for check in page["check_runs"]:
        if (check.get("app") or {}).get("slug") != "github-actions" or check.get("head_sha") != sha:
            continue
        wanted = suites.get((check.get("check_suite") or {}).get("id"))
        if not wanted:
            continue
        state = check["conclusion"] if check["status"] == "completed" else check["status"]
        job = check["name"].split(" (")[0]
        if check["name"] == wanted[0]:
            required[wanted[0]].append(state)
        elif job in wanted[1]:
            work[job].append(state)
for name, states in required.items():
    if not states:
        problems.append(name + " has not reported")
    problems += [name + " is " + str(state) for state in states if state != "success"]
ran = all(states and set(states) == {"success"} for states in work.values())
print("; ".join(sorted(problems)) or ("passed" if ran else "passed docs-only"))'
}

case "${result}" in
  passed\ draft-lane*)
    # Draft-lane result: re-verify the PR is still draft-only at this head (JEG-1955).
    # If files were added since the gate ran, a new full gate is needed.
    changed="$(pr_files)" \
      || fail "could not fetch the PR's changed-file list to verify draft-lane eligibility"
    printf '%s\n' "${changed}" \
      | python3 "${SCRIPT_DIR}/draft_gate.py" --check-draft-only /dev/stdin \
      || fail "gate was draft-lane but the PR now touches non-draft paths; re-gate with the full gate: bash ci/local/pr-gate.sh --pr ${PR} ${sha}"
    gate="Mac draft gate" ;;
  passed*) gate="Mac gate" ;;
  failed*) fail "the local gate FAILED at ${sha:0:9}: ${result#* * * }" ;;
  # JEG-2005: a Chromium launch abort that came back on retry. Not a pass.
  infra*) fail "the local gate hit INFRA (Chromium launch abort) at ${sha:0:9}, so it did not pass; re-gate: bash ci/local/pr-gate.sh --pr ${PR} ${sha}" ;;
  "")
    # No result file here: another machine, or cleaned up after 30 days. Newest status
    # first; a rerun that is pending or was stopped does not clear an earlier failure.
    mac="$(gh api --paginate "repos/${SLUG}/commits/${sha}/statuses?per_page=100" --jq '.[] | select(.context == "local-gate" and (.state == "success" or .state == "failure")) | .state')" \
      || fail "could not read the Mac gate's commit status at ${sha:0:9}"
    [ "${mac%%$'\n'*}" != "failure" ] || fail "the local gate FAILED at ${sha:0:9} (local-gate commit status)"
    github="$(github_gate)" || fail "could not read GitHub's checks at ${sha:0:9}, and the Mac gate has no result for it"
    if [ "${github}" = "passed docs-only" ]; then
      # GitHub decided this from new file names only, and does not run again when a PR's base changes.
      changed="$(pr_files)" || fail "could not fetch the PR's changed-file list to verify it is docs-only"
      printf '%s\n' "${changed}" | docs_only \
        || fail "GitHub skipped the build and tests as docs-only, but the PR touches other files. Push a commit to rerun GitHub, or run: bash ci/local/pr-gate.sh --pr ${PR} ${sha}"
      github="passed"
    fi
    [ "${github}" = "passed" ] || fail "no Mac gate result for head ${sha:0:9}, and GitHub's checks are not green: ${github}. Wait for either one, or run: bash ci/local/pr-gate.sh --pr ${PR} ${sha}"
    gate="GitHub preview and v2-render" ;;
  *) fail "unrecognised gate result for ${sha:0:9}: ${result}" ;;
esac

echo "merge-pr: gate passed at ${sha:0:9} (${gate}); squash-merging PR ${PR}"
gh pr merge "${PR}" --repo "${SLUG}" --admin --squash --match-head-commit "${sha}"
merged="$(gh pr view "${PR}" --repo "${SLUG}" --json mergeCommit --jq .mergeCommit.oid)"
echo "merge-pr: merged as ${merged}. The site deploy takes about 5 to 6 minutes, longer when the runner is busy; log: ~/Library/Logs/ddf-runner/*-trigger-pages.yml.log"
