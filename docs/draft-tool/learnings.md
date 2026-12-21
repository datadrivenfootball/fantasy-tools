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
- The simulator's "personal inflation loses on 2026 results" (-22.0) came from rivals nominating only the top 3. With nominations fitted to USO 2026's real order (34% top 3; 85% half-life 5.5, 15% half-life 46), personal beats room on every judge (realized +22.7 under the walk-away, +69.3 under B). Spend-down loses to personal under both rules. A now edges B on the ours and market judges (JEG-1739, 2026-12-16).
- Both dollar curves (FP ECR on ESPN's curve, ESPN values) price only about 120 players, but a 12-team league fills 156 skill slots. Anything that orders or prices the cheap end needs a fallback, such as ECR rank (JEG-1739, 2026-12-16).
- Real rooms pay 1.5x market for $1-5 players and 0.91x for $35+ (USO 2026). A lognormal noise with one sigma for every price cannot reproduce that, and a rival personal factor sends the spare cash to stars instead (JEG-1979, 2026-12-16).
- A registry-only PR (JEG-1882, PR 2624) cannot pass its own gate: the gate reads the registry from `origin/main`, which lacks the new entry, so the PR fails the exact test it exists to register. Resolution: high-risk review of the entry, then an explicit admin-merge decision because the gate failure is the entry itself; re-gate the dependent PR afterward (JEG-1838 / PR 2199, 2026-12-14).
- CSS specificity: a `.warn` rule with `font-size: 13px` beats `.tag`'s `11px` for elements that carry both classes. Place the more-specific rule (`.tag.warn`) after the broader one; a 390px regression test caught the stale-banner overflow (JEG-1838, 2026-12-10).
- Settings provenance must be carried by field name, not inferred from the numeric value: a field that happens to equal its default is still `imported` if it came from the paste (JEG-1838, 2026-12-08).
- Two-point conversion rows appear under multiple label variants (ASCII hyphen `2-Pt`, non-ASCII hyphen, `2PC`, `2XP`); match all variants or silently drop real scoring lines (JEG-1838, 2026-12-14; non-ASCII and alternate labels are still open in JEG-1962).
- Paste scoring lines often carry a points suffix (`-.25 pts`, `0.5 points`); strip the suffix before parsing the numeric value, and test with the real page fixture (JEG-1838 receptions test, 2026-12-14).
