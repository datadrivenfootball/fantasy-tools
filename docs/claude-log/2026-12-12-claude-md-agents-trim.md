## 2026-12-12 - JEG-1949 new CLAUDE.md, AGENTS.md trimmed to current rules

Contract: replace CLAUDE.md with the version Jeremy chose (A, Claude Duet chat,
2026-12-12 2:51 PM ET), and cut AGENTS.md to today's rules, each with one date.

### Verified (check named)
- AGENTS.md: 630 lines down to 276. After the move, the rewrap to 96 columns
  changed no words (same md5 of whitespace-collapsed text before and after).
- Every repo path named in CLAUDE.md, AGENTS.md, docs/agent-identities.md,
  docs/rules-history.md and runbooks/merging-prs.md exists on this branch.
  Checked by a script; the only names it didn't find are generated files,
  bare file names and paths outside the repo.
- The local PR gate on the PR head: result is on JEG-1949.

### Claimed, not confirmed
- No rule was lost. Each removed line went to docs/rules-history.md (quotes,
  retired versions), docs/agent-identities.md (Muse, PSpice, Codex, cutover)
  or runbooks/merging-prs.md, or it was a duplicate or a GitHub-CI line. A
  high-risk review should check this against `git show 2e0834fd3:AGENTS.md`.

### Changes in substance (not just moved)
- Merging (2026-12-12, Jeremy: "I don't want to approve any merges"): a PR
  merges once the gate is green on its exact head and it has the review its
  risk tier requires, with no yes from Jeremy. The 2026-12-05 every-merge-yes
  rule and the 2026-11-15/16 low-risk class move to docs/rules-history.md.
  Other specific-yes items (production data, credentials, Supabase and
  backend deploys, migrations, launchd) are unchanged.
- The green-CI prerequisite is now a green local gate on the exact head
  (2026-11-29). Lines about GitHub Actions, `gh pr checks --watch`, preview CI
  and the github.io robots.txt are dropped.
- runbooks/merging-prs.md is rewritten for pr-gate.sh and merge-pr.sh.
