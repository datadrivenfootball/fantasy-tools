# Draft tool (JEG-1667)

Live auction and snake draft tool for season-long redraft leagues. Brief:
the private Claude doc linked on JEG-1667. Live at `/draft/`, unlinked and
noindex (Jeremy, 2026-12-04). The 2026-11-16 hold was lifted on 2026-12-02.
**How we work: [process.md](process.md)** (JEG-1952): Claude runs the queue,
all phases by 2027-01-14. Last updated 2026-12-26.

| Doc | What it is |
| --- | --- |
| [process.md](process.md) | Development process: autonomy, lanes, git, gates, review tiers, Supabase, Linear, milestones, digest |
| [maintenance.md](maintenance.md) | What to do and when, January to August 2027: season rollover, projections, Vegas lines, dress rehearsal, backtests |
| [saved-leagues.md](saved-leagues.md) | JEG-2283: sign-in, saved leagues, duplicate: design, field list, security, when the page asks which copy to keep |
| [accounts.md](accounts.md) | Accounts and credentials inventory (names only) |
| [engine.md](engine.md) | Price engine: ours, market, platform; inflation, max bid, walk-away; the push floor thought through with the opponent model and the 300-draft simulation (`tools/draft_sim.mjs`; our team against the room: `tools/draft_sim_room.mjs`); the hand-checked worked example |
| [data-sources.md](data-sources.md) | The daily pull (live in Supabase since 2026-11-27, `draft_` objects), every source and when it publishes, licensed odds feeds and the Vegas paste path |
| [backtest.md](backtest.md) | Price error by position against two real 2026 auctions |
| [research-nominations-opponents.md](research-nominations-opponents.md) | JEG-1668: opponent model and nomination plays, options A/B/C |
| [yahoo-app-request.md](yahoo-app-request.md) | Draft Yahoo developer app and license request for Jeremy to submit |
| [phase1.md](phase1.md) | Phase 1 page (2026-11-28): files, data, board rules, keys, link format, gates and known limits |
| [learnings.md](learnings.md) | Methods tried, what held, what failed — entries through 2026-12-21 (frozen) |
| [learnings/](learnings/) | New learnings, one file per session, YYYY-MM-DD-slug.md (JEG-2020) |
