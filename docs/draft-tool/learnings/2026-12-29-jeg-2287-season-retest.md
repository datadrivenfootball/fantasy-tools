# JEG-2287 round 2: is fixing the upgrade error worth it over a full season?

**Status:** plan, written and committed before any score exists. Round 1 stands
([why bidding higher won](2026-12-29-jeg-2287-why-bidding-higher-won.md)): this fix failed there, 0.4 DDF Value short on one seed.

**Question:** when our starting spots are full, today's buy limit pays bench price for a player who is better than one of our
starters. Does pricing him at what he adds to our lineup win more points over a season?

**Why a new test.** Round 1 judged starters only, then looked once at 2026 with no waivers. It couldn't see the bench fairly, and
2026 is one season. This uses the season judge built for [JEG-2288](2026-12-29-jeg-2288-round-2-plan.md): weekly lineups, byes,
missed games, one waiver claim a week, made-up seasons and five real ones. That judge was built and reviewed before this test.

## Arms

| Arm | Role |
| --- | --- |
| Buy limit (today) | reference |
| **Upgrades priced at what they add** (`upgradeRule`, bench share still 0.5) | **the only arm that can pass** |
| Buy limit x1.2 | reported only: does bidding higher still win on this judge? |
| Upgrades, x1.2 | reported only: is anything left to explain once the error is fixed? |

The x1.2 arms are a diagnosis. Jeremy, 2026-12-29: "I don't want the tool bidding higher by a %." Neither can ship.

## Size and rules, fixed now

- Seeds 228701 and 228702, never used. 600 drafts each with values wrong and with values right, 10 made-up seasons a draft.
  150 drafts for each real season (2019, 2021, 2022, 2023, 2025) and 2026, and 150 a seed with the older rivals. Reported-only
  arms run half.
- **Smallest gain worth shipping: 0.25 points a week.** The planner's bar was 1.0 because it adds a new engine, a slower board and
  bids that are harder to explain. This is one switch that corrects a known error, so a smaller gain is worth having.
- After 100 drafts, look at the spread only. If it is over 7.5, add drafts once, to at most 1,200 a seed.

Difference = upgrades minus buy limit, paired by draft.

- **Pass (all):** (a) values wrong: at least +0.25, over 2 SE, above 0 on each seed; (b) values right: not below 0 by over 2 SE;
  (c) five real seasons average at or above 0; (d) the values-wrong gain stays above 0 with zero and with two claims a week; and the
  gain keeps its sign with the older rivals.
- **Fail (any):** values wrong: gain plus 2 SE under +0.25; values right: below 0 by over 2 SE; real seasons: below 0 by over 2.8 SE.
- **Unclear:** anything else.

## What was seen before writing this

- Round 1's results for these same four arms, on other seeds and judges. On 2026 weekly points this fix read -15.4 +/- 10.4 and
  -11.6 +/- 9.3 over 16 weeks (about -0.8 a week), so a fail here would not be a surprise.
- The planner's results on this judge, including its real seasons. The buy limit's own scores there were seen too.
- The real seasons are therefore not fresh for the buy limit, but this fix has never been scored on them.

## How a win would be used

The board's Bid to rises for a player who would replace one of our starters once those spots are full. Nothing changes while the spot
is open. A pass goes to Jeremy as one question before the board changes, since it moves Bid to. If he picks the planner for Bid to
(JEG-2288), this fix isn't needed, because the planner already prices upgrades.

Run it: `DRAFT_SEASON_TEST=upgrade node tools/draft_season_run.mjs start`.
