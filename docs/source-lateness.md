# What "late" means for each source (JEG-1200, JEG-1201)

Jeremy, 2026-10-28: "dynamic sources should update daily, and never late for
a week." And: "Projection sources update constantly, so they should never be
delayed. So does fantasycalc. Trade chart articles tend to publish at the
same time every week. We should organize on a source by source basis, make
checks for the data lightweight."

`pipelines/source_lateness.py` checks every source once an hour
(`.github/workflows/source-lateness.yml`, at :50). It reads only what already
exists: the probe state each change check writes
(`public.source_probe_state`) and the week each source serves on the site
(`data/history/index.json`). It never fetches a source, never holds a value
and never fails a job because a source is late. When any source is late it opens one GitHub issue,
"A data source is late" (label `source-late`), updates it when the set of late
sources changes (otherwise at most every 6 hours) and closes it when every
source is on time again. GitHub emails the repository owner.

The monitoring run fails if the check cannot complete or GitHub alert delivery
fails. Every on-site source needs a known served week, from the published
history index or the existing chain-status fallback. An explicit unknown in
the history index takes precedence over a chain attempt. Missing publication
metadata appears as unknown in the report; it never resolves an existing
alert. Incomplete reports leave alerts unchanged and exit 1. A delivery error
also exits 1; a multi-request update may already have partially completed.

## The rule for each source

| Source | Kind | Normal | Late when |
|---|---|---|---|
| FantasyCalc | live | changes all day; probed hourly, saved at most every 6 h | not confirmed current for 9 h; check silent 3 h; site on last week after Wednesday 12:00 CT |
| ESPN, CBS rest of season, Razzball | live | projections change all week; probed every 4 h | not confirmed current for 9 h; check silent 9 h; site on last week after Wednesday 12:00 CT |
| FantasyPros | weekly article | Tuesday 8 to 11 AM CT | week's article not out by Wednesday 12:00 CT (publisher late), or out and the site still on last week (we are late); not confirmed current for 26 h; check silent 13 h |
| USA Today | weekly article | Tuesday 1 to 4 PM CT | as FantasyPros |
| CBS | weekly article | Tuesday 4 to 5 PM CT | as FantasyPros |
| DraftSharks, FantasySharks | fidelity reference, not on the chart | a few times a week; probed twice a day | not confirmed current for 36 h; check silent 26 h |

"Confirmed current" is the last change check when that check read the source
and saw the same content the last good save holds; otherwise it is the last
good save. So a source whose new content never gets saved, or that the check
cannot read, goes late even though nothing else looks wrong.

The weekly times are from the probe log and the articles' own dates, weeks 5
to 8 of 2026. Wednesday noon is a day before the Thursday 12:00 CT stale flag
(JEG-1180, `docs/week-transition-runbook.md`): late is the early alarm, stale
is what the page says. Change a rule in `RULES` in `pipelines/source_lateness.py`
and its test in `tests/test_source_lateness.py`.

## A publisher that has stopped for the season (JEG-1930)

Some trade charts stop before the NFL season ends. In 2026, USA Today and
FantasyPros stopped after Week 12 and CBS after Week 13. Jeremy decided on
2026-12-11 (JEG-1930, A): "Mark both final at Week 12 on the site". Such a
source goes in `config/source_season_end.json` with its last week, the decision
and the evidence (the Supabase max week, and the ingest's daily
`DISCOVERY_OVERDUE`). After that:

- `week_state.annotate_source_weeks` gives it state `final` (never `stale` or
  `lagging`). The chain status lists it in `final_sources`.
- The freshness page and the menu dot show "Final: Week N". The dot counts only
  the sources still publishing.
- The week views still leave it out of every later week (no stale sources and
  no carry-forward). VP-1.2 and the engine's included set are unchanged.
- The ingest still logs `DISCOVERY_OVERDUE` for it every day. The Mac alert
  (`pipelines/discovery_overdue_alert.py`, JEG-1930) stays quiet for it.

Add a source only once Supabase shows no new week and the web confirms that
nothing was published. Empty the file before the next season starts, or set
its `season`, since entries apply only to their own season.

## The discovery-overdue alert (JEG-1930)

A trade-chart ingest reports `DISCOVERY_OVERDUE` once a week's chart is still
missing 2 days into the week. `pipelines/discovery_overdue_alert.py` runs after
every ingest (`trade-chart-ingest.yml`, all three sources, FantasyPros
included) and hourly (`source-lateness.yml`). It keeps a streak per source in
`~/ddf-runner/state/discovery-overdue.json` on the Mac. After 2 days of
`DISCOVERY_OVERDUE` it sends a macOS notification and a comment on the season's
Linear issue `[discovery-overdue:<season>]` (team Jegabee, created on first
use), once per source and week. A successful ingest clears the streak.
**Gap (JEG-2154):** ingests run on GitHub since JEG-2083, where each run starts
without that file, so no streak builds up and this alert cannot fire. Other
failures, such as a blocked or unreachable source, leave it unchanged. The
alert stays quiet for a source that is final for the season.

When the alert fires, check the publisher. If the chart is out, discovery is
missing it: dispatch `trade-chart-ingest.yml` with its url, then fix the
discovery. If there is no chart, mark the source final as the section above
describes.

## What to do when the issue opens

- **Check silent**: the pg_cron probe job did not dispatch, or the probe
  workflow failed. Look at the Source change probes runs and
  `select jobname, active from cron.job`. Pausing or editing a job is a
  production change: ask Jeremy.
- **Not confirmed current**: the probe or the ingest keeps failing. The probe
  run's warning and `source_probe_state.last_error` say why (a 403 means the
  site turned the scraper away).
- **Publisher late**: nothing is broken on our side. The page keeps showing
  last week's chart, labelled, and the live sources carry the week.
- **Site still on last week**: the rebuild chain is not publishing. See the
  `chain-stuck` issue (JEG-1194) and `runbooks/source-held.md`.

## Why this workflow has its own schedule

Every other job here is scheduled by Supabase pg_cron (AGENTS.md "Supabase
first"). This one is the watchdog for those schedules. On Oct 20 and 21, 2026
the probes logged nothing for two days, a Tuesday included, and nothing
noticed. A check that shares the scheduler it watches goes quiet with it.

## Projections after the season's cutoff (JEG-2109)

ESPN, CBS rest of season and Razzball are in the same file at Week 17, for
another reason: the site keeps their last numbers from before the first Week 17
kickoff (`pipelines/lib/final_week.py`, docs/methodology.md). They turn `final`
at that kickoff, Thursday 2026-12-31 19:15 Central. From then on this monitor
stops asking for a newer week from them. It still reports a change check that
stopped or a save that is overdue, because the checks go on.

The cutoff itself clears nothing. The import health check and the fidelity
pulse measure age at the cutoff, so a source that had gone quiet before it
stays flagged. A red hold because our chart did not match our own rows clears
itself once the chart equals the kept copy. Any other red hold stays until
`verified_copy` in `config/source_season_end.json` names the checked copy.

## Scheduled-jobs-stopped alert (JEG-2414)

`pipelines/stopped_jobs_alert.py`, run as a step in this workflow, checks whether
`source-vintage-check.yml` has had a `workflow_dispatch` run in the last 3 hours.
It opens one `ops-alert` issue (key `scheduled-jobs-stopped`) when it has not, and
closes it when runs resume. The issue body says to check the `github_dispatch_token`
in Supabase Vault, which pg_cron uses to dispatch all data jobs via the GitHub API;
only Jeremy replaces it.
