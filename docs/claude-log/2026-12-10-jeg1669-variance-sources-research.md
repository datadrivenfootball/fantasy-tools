## 2026-12-10 - JEG-1669 variance data sources research

Contract: Research and document which data sources let DDF measure player variance for in-week recommendations.

### Verified (check named)

- Research doc written: `docs/research/jeg1669-variance-data-sources.md`
- Findings posted to JEG-1669 Linear comment with A/B/C/D recommendation
- Ticket moved to In Review with needs-jeremy label

### What was found

Two variance signals are buildable from existing pipeline data at no new cost:
1. Historical variance: `std(weekly_score)` per player from nflverse actuals (2015–2025, on disk)
2. Cross-source projection spread: ESPN vs Sleeper vs CBS disagreement from Supabase `source_weekly_projections`

Also identified Vegas totals/spreads (nflverse schedule snapshots, already in Supabase) and injury snapshots as game-environment signals already on hand.

External sources with explicit floor/ceiling: FantasyPros API (~$299/yr), 4for4 (~$60/season), Rotowire (paid), DraftKings salary (free proxy), Weather API (free).

### Decisions logged

- **Recommendation A**: Build POC from existing data first, add paid floor/ceiling source only after POC shows the gap. Logged on JEG-1669 2026-12-10.
- Waiting on Jeremy's decision (needs-jeremy).

### Claimed, not confirmed

- Research doc not yet committed (no branch for this research-only ticket).
- Jeremy's decision on A/B/C/D pending.
