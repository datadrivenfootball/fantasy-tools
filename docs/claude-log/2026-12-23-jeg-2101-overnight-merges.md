## 2026-12-23 - JEG-2101 merges run overnight

Jeremy: "I don't want merges stopping overnight, fix whatever process is causing
that. I want merges to be able to flow without an artificial bottleneck".

- Removed the 10 PM to 6 AM Central merge ban from `AGENTS.md` and
  `docs/cutover-runbook.md`; dated entry in `docs/rules-history.md`.
- No time check was found in `ci/local/merge-pr.sh`; the ban was only written down.
- Unchanged: no questions to Jeremy from 10 PM to 6 AM Central.
- The gate speed change ships in its own PR (same ticket).
