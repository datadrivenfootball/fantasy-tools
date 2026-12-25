## 2026-12-14 - JEG-1954 rules docs follow-up

Contract: fix two non-blocking nits from the high-risk review of #2625 (JEG-1949): record in `docs/rules-history.md` that the overnight merge ban was kept on 2026-12-12, and correct the deploy timing in `runbooks/merging-prs.md` and the `merge-pr.sh` text.

### Verified (check named)
- Deploy timing: read the `run-workflow.sh starting` and `done: pages.yml` lines in `~/Library/Logs/ddf-runner/*-trigger-pages.yml.log`. Of the 40 newest runs (2026-12-13 to 2026-12-14), the idle-runner runs took 4.5 to 6 minutes and the busy ones 8 to 36 minutes. The new text says 5 to 6 minutes, longer when busy.
- `bash -n ci/local/merge-pr.sh` passes.
- `git grep "about a minute"` finds no other deploy-timing text left (two unrelated hits in an archive and a staging page).

### Claimed, not confirmed
- The 2026-12-12 date for keeping the ban comes from the JEG-1954 ticket text. `AGENTS.md` (line 82) still states the ban, dated 2026-11-16.
- The local gate receipt and the high-risk review are recorded on JEG-1954, not here, because they name this PR's head.
