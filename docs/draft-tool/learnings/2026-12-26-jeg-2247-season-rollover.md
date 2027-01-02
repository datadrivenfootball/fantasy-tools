## 2026-12-26 - JEG-2247 season rollover and the weekly pull

- "Newest pull of each source" is not "one season". FantasyPros and ESPN change season on different days, so the
  loader picks the newest season both have pulled, then reads each source's newest pull in it.
- `draft_pulls.season` is the season the source states, so it can be trusted to choose. Fantasy Football Calculator
  states none; its draft dates decide.
- When the pull cadence changed to weekly (JEG-1956), only the health script learned the new limit. The page kept its
  25-hour limit. A cadence change has to update every place that judges age: `STALE_HOURS*` in `draft-data.js` and
  `staleLimitHours` in `tools/draft_pull_health.mjs`.
