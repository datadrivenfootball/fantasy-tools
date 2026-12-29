# 2026-12-25: an alert when the live site has not deployed main's newest data (JEG-1725)

Contract: when the live site still serves older data than main had 2 hours earlier, one `ops-alert` issue
(`site-not-deployed`) opens, and it closes after a deploy catches up. The check only reads.

Where: `pipelines/monitor_alerts.py`, in the `--pulse` run. The fidelity pulse already records which build the live page
serves, and it runs on GitHub every 3 hours and after each chain run, so it still speaks up when the Mac, which publishes
the site unless `DDF_DEPLOY_OWNER` is `github`, is asleep. The run in `health-artifacts.yml` is every 6 hours and does not read the live page. No workflow changed.

- The clock is main's newest data commit from 2 hours before the page was read, not main's newest. New data lands about
  every hour, so the newest commit is almost never 2 hours old, even during a three-day stall.
- "Data" is a commit to `data/fixtures/current/comparison-sources-data.json`; the site serves that file with the same
  `built_at`. A code-only commit does not count.
- An unreadable site or main is unknown: a warning in the run, nothing opened, nothing closed. Same as an unreadable pulse.

### Verified (check named)
- `tests/test_monitor_alerts.py`, `SiteNotDeployedTest`: every test fails on main's code. No test reaches the network.
- Replay of 853 saved pulses, 2026-10-22 to 2026-12-25, through the real rule and `reconcile`: 8 openings, all closed. In
  each, main had newer data that was not live. 2026-12-17 21:40 to 12-20 15:52 UTC is one issue. Others: 10-30 (2.6 h),
  11-17 (9.0 h and 3.0 h), 11-18, 11-20, 11-21 (3.0 h each), 12-23 (9.0 h). They opened 2.5 to 3.8 hours after the data.
- 64 pulses could not read the site (2026-11-30 to 12-03, after the domain move) and changed nothing.
- GitHub's commit lookup gives the same commit as git for three past times.

### Corrects the ticket
- 2026-11-24 to 11-25 was not one long stall. The deploy runs were marked failed, but their deploy step worked at 04:59,
  09:00 and 12:54 UTC and the live data moved each time. USA Today Week 12 reached main at 13:48 and was live by 15:33,
  under the limit, so this alert would not have opened. It was late because the data was late.

### Claimed, not confirmed
- The workflow run itself: the new code has not run on GitHub yet.
