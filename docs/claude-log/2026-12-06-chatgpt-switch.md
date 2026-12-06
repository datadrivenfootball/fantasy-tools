## 2026-12-06 - ChatGPT takeover readiness (part of JEG-1445)

Contract: Jeremy asked (2026-12-06 02:13 UTC) that projects be set up so he
can insert ChatGPT when Claude runs out of usage. Docs only: a switch plan
covering every active project, and a current-state pointer at the top of
`HANDOFF.md`. No code, rule or value change.

### Verified (check named)
- `AGENTS.md` decision 11 still names `gpt-6-astra` and `gpt-6.1-sol`; the
  bridge's Codex capability list on 2026-12-06 shows `gpt-6.2-astra` and
  `gpt-6.2-sol` as current (bridge `get_codex_bridge_capabilities`).
- `gh api repos/jb-barrel-droid/fantasy-tools` is refused as a moved repo while
  `git ls-remote` on the old URL works (commands run in this session).
- `scripts/build_review.py` in the ARC repo copies `AGENTS.md` and
  `collaboration/HANDOFF.md` into the public review copy, so the private ARC
  research guide repo is not named in this public repo either (read the file).
- Open ticket ids in the HANDOFF state block come from Linear `list_issues`
  (team Jegabee, updated in the last 3 days) on 2026-12-06.

- DDF's checks run locally since GitHub flagged the org on 2026-11-29:
  `ci/local/pr-gate.sh` and `ci/local/merge-pr.sh` headers say so, quoting
  Jeremy's "Local gate is enough" (read the files). The switch plan now says
  this instead of implying GitHub Actions is DDF's CI.

### Claimed, not confirmed
- PSpice's current model is GPT-6 Astra, as `docs/cutover-runbook.md` records;
  not re-checked.
- The Mac checkout paths for agent-bridge and CashbackMonitor under
  `/Users/botcomp/code` were not listed; the bridge only shows that folder as
  approved.
