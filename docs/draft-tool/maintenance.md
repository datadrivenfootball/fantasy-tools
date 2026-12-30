# Maintenance plan, January to August 2027 (JEG-1960)

All phases ship by 2027-01-14. From then until the August 2027 drafts the work
is data refresh, fixes and backtests (Jeremy, 2026-12-13). This page says what
to do and when. [process.md](process.md) still says how.

**Marks:** *Jeremy* = only he can do it, or it needs his yes. *Attended* = it
stops at a permission prompt, so it cannot finish in a scheduled run.

## Calendar

| When | What | Who |
| --- | --- | --- |
| Jan 1 | The pull goes from daily to weekly, Mondays 11:15 UTC, by itself. Health limit 8 days | none |
| Jan 15 | The scheduled lead goes from every 4 hours to weekly (Jeremy, 2026-12-29) | Claude |
| Jan to May, weekly | Run the health check (below). Fix bugs as they come | Claude |
| When a source moves to 2027 (date unknown) | Season rollover (below) | Claude, attended |
| Jun 1 | The scheduled lead goes to daily (Jeremy, 2026-12-29) | Claude |
| Jun 1 | The pull goes back to daily by itself. Health limit 36 hours; prices or ranks older than 7 days fail the check through July | none |
| June, once FantasyPros posts 2027 projections | First projection load, then the tight end check (below) | Jeremy exports, Claude loads |
| After the NFL schedule (May), then August | Paste the Vegas season lines | Jeremy pastes, Claude loads |
| Early August | Dress rehearsal (below) | Claude |
| Aug 1 to Sep 9 | Prices or ranks older than 3 days fail the health check. Refresh projections and Vegas lines weekly, and again the day before a draft | Jeremy exports, Claude loads |
| After each real draft | Save the auction and run the backtest (below) | Jeremy pastes, Claude runs |

## Weekly health check

```
node tools/draft_pull_health.mjs
```

It exits non-zero when a source is stale, failed or missing. File a Bug in the
Draft Tool project for any failure. Limits and content dates are in
[data-sources.md](data-sources.md).

## Season rollover

The pull asks for one season, `SEASON = 2026` in
`supabase/functions/draft-pull/parse.js`. A page for any other season is
refused, never relabeled. So the signal is a failed pull: once FantasyPros
switches its cheat sheets to 2027, the check reports `fantasypros_ecr` as
failed, and the pull's row says `page season 2027, expected 2026`.

1. Check that ESPN serves 2027 values (its season is part of the address) and
   that Fantasy Football Calculator has 2027 drafts. They may be later than
   FantasyPros.
2. Change `SEASON` to 2027 in its own PR. `draft-pull` is high-risk, so it
   needs the Codex review.
3. Deploy the function. *Attended.*
4. Run the pull once and check that each source has an ok 2027 row.
5. Check the board. It stays on 2026 until **both** FantasyPros and ESPN have a
   2027 pull, then moves at once (JEG-2247). Average draft position is left out
   until it is from the board's season.
6. Check that the two sources still use the same team codes and defense names
   (JEG-2131 checked this for 2026 only).

Until 2027 projections are loaded, "ours" falls back to the market price for
every player. That is the source rule working, not a bug, but the board has no
edge to show until then. The Projections date on the Values screen says which
snapshot is in use.

## Projections

No job pulls them. The full FantasyPros table needs a sign-in, so the rows in
`public.fp_season_projections` come from Jeremy's signed-in export. *Jeremy.*

- That table is outside `draft_`, so each load needs his yes.
- After each load, check that no player's key belongs to a player at another
  position. The 2026-09-11 snapshot had two, corrected on 2026-12-29 (JEG-2112).
- A player who should have a projection and doesn't is a fetch or matching bug
  to chase.
- After the first 2027 load, do JEG-1942: list every tight end whose price
  misses the TE premium. The list should be empty.

## Vegas lines

Jeremy copies season player props from a sportsbook. Steps and the parser's
rules are under "How to paste" in [data-sources.md](data-sources.md); use
`--season 2027`. The board uses the newest pasted snapshot for its season.

## Dress rehearsal, early August

- Pull health OK, with all sources, projections and Vegas lines on 2027.
- One full auction and one full snake draft on the live page, every sale typed
  in, at 390, 1366 and 1920 px. The 2026-12-25 run on JEG-1960 is the pattern.
- Import each real 2027 league by link or paste, and check its scoring, roster
  and budget against the league's own settings page.
- Read back a saved link on a phone.
- Look at the ten players where ours and the market disagree most. Each needs a
  reason from its stat line, not a data error.

## After the drafts

1. Save each auction with `tools/draft_auction_paste.mjs` and a league file in
   `tools/draft_leagues/`.
2. Run `tools/draft_backtest.mjs` on the inputs dated before that draft. Its
   snapshot dates (`PRESEASON`) are fixed to 2026, and `tools/draft_outcome.mjs`
   reads only 2026 results, so both need a season setting first.
3. Test a method on the 2027 rooms with its rule fixed before the results are
   seen. The 2026 rooms were used to fit the simulator, so they can't confirm it.
4. The outcome test (what players were worth) waits for the 2027 season.

## Waiting on Jeremy

- The Yahoo app request ([yahoo-app-request.md](yahoo-app-request.md)). Until it
  is granted, Yahoo leagues are paste only.
