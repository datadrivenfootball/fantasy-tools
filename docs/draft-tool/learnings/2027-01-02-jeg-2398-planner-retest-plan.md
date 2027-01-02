# JEG-2398: the plan for retesting the roster planner on today's prices

**Status:** written and pushed before any full-size draft was scored. The marks are copied from
[round 2's plan](2026-12-29-jeg-2288-round-2-plan.md) and don't move.

**Question:** at today's prices, does bidding the planner's number still beat Bid to by enough over a season? Round 2
passed on December 29. Prices changed on December 31 (JEG-2353, JEG-2311) and the line went live on January 1 without the
promised second look. Jeremy, 2027-01-01: "Keep it", until this test.

## What is the same as round 2

- **The judge:** our starters' average points a week over a managed season, one waiver claim a team each week.
- **The worlds:** values wrong, values right, five real seasons, 2026 (reported only), values wrong with the older rivals.
- **The sizes, per league shape:** 300 drafts on each of two seeds for values wrong and for values right, 10 seasons a draft; 150 for
  each real season and 2026; 150 a seed with the older rivals. After 100 drafts the spread alone is read, and only a spread over
  7.5 adds drafts, once, to at most 1,200.
- **The arms:** the planner with bench seats at 0.35 against today's Bid to. Round 2's two reported-only arms are not run.

## What is different

| | 3 WR | 2 WR |
| --- | --- | --- |
| League | 3 WR, 5 bench, interceptions -1 (round 2's) | 2 WR, 6 bench, interceptions -2 (what the page opens with) |
| Seeds, never used before | 239831, 239832 | 239821, 239822 |

- **Prices and code:** the page's own, as on main at 373806c8f. Each shape gets its own verdict. No score shows until both are done.
- **Missing scores are errors.** Before this, a score that wasn't a number would have been saved as blank and read back as 0. Now the
  loader, the chunk writer and the summary all stop on one. None of the 140,602 rows in the four weekly files has one.

## The marks (planner minus Bid to, paired by draft)

- **Pass (all):** (a) values wrong: at least +1.0, over 2 SE, and above 0 on each seed; (b) values right: not below 0 by over 2 SE;
  (c) real seasons: average at or above 0; (d) the values-wrong gain stays above 0 with zero and with two claims a week. As in round 2,
  a changed sign with the older rivals makes it unclear.
- **Fail (any):** values wrong: the gain plus 2 SE is under +1.0; values right: below 0 by over 2 SE; real seasons: average below 0 by
  over 2.8 SE.
- **Unclear:** anything else.

## What each outcome means

| Outcome | Recommendation to Jeremy |
| --- | --- |
| Pass in both shapes | The line stays |
| Fail in a shape | Hide the line in leagues of that shape |
| Unclear in a shape | Say so, and name which mark was missed. The line is not confirmed there |

Jeremy decides any change. A pass here confirms the line; it does not make the planner the limit. No other bench weight, seed or
size is tried if it misses.

## What was already known

- **Round 2 (December 29 prices, 3 WR):** values wrong +1.42 (SE 0.15), values right +4.07 (0.12), real seasons +0.53 (1.12).
- **The small check (today's prices, seed 990001), values wrong, 50 drafts:** +1.50 (0.46) with 3 WR and +2.56 (0.36) with 2 WR.
- **The same check on the five real seasons, 40 drafts each:** about +0.7 a week with 3 WR and +1.5 with 2 WR. One season, 2025 at +6.7,
  makes up the 2 WR number.
- **So a pass is expected.** This test can still overturn it: 600 drafts cut the SE to about 0.15-0.2. A true gain of 1.0 passes only about half
  the time, and 1.4 about nine times in ten.
- **What the real seasons can still tell us: little.** They are the same five seasons round 2 and the small check used. New seeds change who
  sits where, not what happened. They can show that today's prices turned a small gain into a clear loss. They are not new evidence
  for the planner, and mark (c) can be missed by luck.

## Checked before the run, with no bid rules compared

- **The simulator's numbers are the page's.** In 32 simulated drafts (4 per shape, per arm, on 2026 prices and with values wrong), each of our
  bids was also worked out by the page's code from the same sales. All 2,481 planner bids and 2,071 Bid to numbers matched.
- **Today's live prices are the saved ones.** The page's data was pulled again on January 1. Our, Consensus and Draft site dollars are within
  a cent of the saved bundle (December 29) in both shapes.
- **Prices the page shows that the simulator doesn't use:** Should sell, and the Consensus and Draft site prices beside it, hold their opening
  rates on the page (JEG-2311). The simulator's rivals, and the planner on the page, use rates that move with the money left.
  Neither the planner nor Bid to reads the held ones. The page can also learn from a league's past auctions and from value overrides;
  the simulator has neither.
- **The made-up seasons are as realistic as before.** Waiver pickups start 1.84 times a week with 3 WR (target 1.96) and 1.47 with 2 WR
  (target 1.52). Each shape meets 7 of the 10 realism targets, as round 2 did, missing RB pickup points, new starters, and new WR starters.
- **Same roster, same score:** one arm run twice differs by 0 in every world.

## To run it

`BUNDLE_2026=~/code/draft-private-data/jeg2288/bundle_2026.json DRAFT_SEASON_OUT=~/code/draft-private-data/jeg2398 DRAFT_SEASON_TEST=retest3
node tools/draft_season_run.mjs start`, then the same with `retest2`. Two processes at nice 15, about 2 hours for both. Stopping or sleeping
loses at most two chunks of 25 drafts; `start` picks up where it left off.
