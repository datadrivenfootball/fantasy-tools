## 2026-12-17 - JEG-1996 cloud sessions write code and push branches

Contract: change the rules so cloud sessions write code and push `claude/*`
branches with draft PRs, and the Mac mini runs only the gate, merges, data
builds, `make sync`, launchd and local-only data work. Rules files only; no
code, data or test changes.

### Verified (check named)
- `grep -rn -i "no push" CLAUDE.md AGENTS.md docs/delegation-workflow.md
  docs/agent-brief-template.md runbooks/merging-prs.md` found the old rule only
  in `CLAUDE.md` (Where work runs) and `AGENTS.md` (Cloud first). Both now state
  the new split.
- `docs/agent-brief-template.md` assumed a Mac worktree and `be/`/`fe/`
  branches only; it now names the cloud checkout and `claude/*` branches.
- `docs/delegation-workflow.md` and `runbooks/merging-prs.md` say nothing about
  where cloud sessions may push, so they were left unchanged.
- `docs/rules-history.md` has the dated quote under Coordination and providers.

### Claimed, not confirmed
- The local gate has not run on this branch. It runs on the Mac, with the
  independent `review-high-risk` review this rules change requires.
