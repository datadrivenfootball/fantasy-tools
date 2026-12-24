# JEG-2083: GitHub runs the data jobs (2026-12-24)

Jeremy, 2026-12-24: option A. GitHub runs the scheduled data jobs. The Mac keeps PR
gates, merges and the live deploy, with a switch to take the jobs back.

- Switch: `~/ddf-runner/data-jobs.off`, read by `poll-dispatches.sh`, `triggers.py`
  and `gh-shim/gh`. Usage is in `docs/local-runner.md`, "Who runs the data jobs".
- Fantasy Sharks stays on the Mac: 403 from GitHub's servers, fine from the Mac.
- The hourly `source-lateness` check also stays on the Mac: GitHub started it 28 times
  in a week. Found in review.
- Draft Sharks is blocked on both machines (`SOURCE_BLOCKED`), so nothing changes there.
- GitHub record since 2026-12-12 (newest 60 runs or fewer per job): rebuild-chain 54
  of 60, source-vintage-check 60 of 60, source-probe 57 of 60, weekly warehouse 14 of 14.
- `trade-chart-ingest` failures on GitHub that were opened were missing articles
  (`DISCOVERY_OVERDUE`), not blocks.
- GitHub has no `ANTHROPIC_API_KEY` or `FIRECRAWL_API_KEY`, which chart ingest uses
  only as fallbacks. The Mac has both.
- `health-artifacts`, `live-page-synthetic` and `render-sweep` fail on both machines.
  Not touched here.
