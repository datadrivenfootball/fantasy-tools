# Draft tool learnings (JEG-1667)

Methods tried, what held, what failed. One line each, newest last.

- Ours picks by source availability (Vegas prop per stat, else projection, else market); it does not average sources (Jeremy, 2026-11-27).
- With no chart source, `runValuePipeline`'s blended DDF Value is empty; read the projections version instead (2026-11-27).
- A Vegas source that lists only prop players distorts every other player through its own replacement line; Vegas must cover the projection's pool (review of f0fcfb1, 2026-11-27).
- Rooms pay close to their platform's shown values (ESPN keeper room: platform $3.7 MAE vs market $4.3), so price forecasts should lean on the platform (backtest, 2026-11-27).
- Walk-aways on the room's inflation strand cash when ours spreads value over more players than the market does; personal inflation fixes it (simulation, 2026-11-27).
- A simulation judged only by our own values cannot show our values are wrong; judge with a true value drawn first and independent errors (delta review of f0fcfb1, 2026-11-27).
- Without the market chart setting the position split, ours overprices RBs and underprices WRs against the keeper room (+$6.7 / -$6.5; backtest 2026-11-27, fallback build).
- Vegas season lines sit 7-19% below FantasyPros 2026 projections by market (median line / projection; the scale factors are 1.07-1.24); scaling them to the projection level cut the keeper-room error $6.5 to $5.6 (2026-11-27).
- The market position split (two passes: chart weights, then `position_shares`) was tried and lost the 2026 outcome test against realized value; Jeremy chose the projection split (2026-11-27).
- Rooms pay closer to the market; realized 2026 value lands closer to ours (outcome test, `tools/draft_outcome.mjs`) (2026-11-27).
- A tier rule on the gap to the next player (new tier at a $2 or 15% drop) put 30 RBs in tier 1 on 2026 prices; bands off each tier's best player ($3 or 20%) give 6 to 10 usable tiers (Phase 1, 2026-11-28).
- Projection rows have no name and `public.players` is not public, so a client-side page needs a published name table or a public view (Phase 1, 2026-11-28).
- ESPN, Yahoo and Sleeper settings pages all need a sign-in, so real settings-page fixtures can only come from Jeremy's own paste (Phase 1, 2026-11-28).
- A paste reader built on reconstructed pages read neither real page: Yahoo's real settings page was taken for ESPN's ("Defense/Special Teams") and both layouts differed. Only real page text is evidence (Jeremy's pastes, 2026-11-28).
- A reconstructed API fixture written by the same hand as the reader carries the same mistakes: ESPN stat 42 (receiving yard) and 53 (reception) were swapped in both, so a PPR league priced WR1 at $57 instead of $36 while every test passed. Pin IDs against the live reader and its fixture (`app/next/espn-import.js`, `tests/fixtures/espn/settings.json`) (Opus review, 2026-11-30).
- Backtest prices only match the board when the backtest builds its player set with the board's own join (`DraftData.assemble` on the pull's rows); a separate name join dropped market-only players and took the last book's line, drifting $1-2 per player. Pinned by `BoardEqualsBacktest` (2026-11-30).
- Snake P(gone) must stay in logs: a far-tail normal CDF (z below about -8 with the erf series, -38 in doubles) rounds to 0 and silently drops rosterable players, and the multiplier that makes the window add up can exceed any fixed ceiling. Derive the bisection bracket from the weights instead of hard-coding it (Codex P2s on PR #2660, 2026-12-20).
