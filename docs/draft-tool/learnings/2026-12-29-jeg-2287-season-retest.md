# JEG-2287 round 2: is fixing the upgrade error worth it over a full season?

**Status:** FAIL, 2026-12-29: the gain is too small to matter (result at the end). The plan below was committed before any score existed. Round 1 stands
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

## Result (2026-12-29): FAIL, too small to matter

All 144 chunks ran on commit 4f13ead4d. Points a week minus today's buy limit, +/- 1 SE (drafts):

| World | Upgrades fixed | Buy limit x1.2 | Upgrades fixed, x1.2 |
| --- | --- | --- | --- |
| Values wrong | +0.09 +/- 0.03 (1200) | -1.00 +/- 0.15 (600) | -1.03 +/- 0.15 (600) |
| Values right | +0.77 +/- 0.07 (1200) | +0.60 +/- 0.13 (600) | +1.04 +/- 0.13 (600) |
| Five real seasons | -0.42 +/- 0.50 | -0.91 | -0.71 |
| 2026 (reported only) | -0.54 +/- 0.72 (150) | +2.01 +/- 1.47 (75) | +1.01 +/- 1.44 (75) |

- **The fix fails on size.** With values wrong it gains 0.09, and even the gain plus 2 SE is under the 0.25 bar. The real-season average
  also missed its rule (at or above 0), though that is within its error. The test could have seen a useful gain: its error was 0.03.
- **Bidding higher does not win here.** At x1.2 we lose a point a week when our values can be wrong and gain 0.6 only when they are
  exactly right. Real seasons lean the same way as a loss.
- **So the puzzle from round 1 is mostly the scoring.** That gain came from counting starters only, or from 2026 alone with no waivers.
  2026 still leans toward higher bids here (+2.01, under 1.5 SE), so round 1's weekly-points gain looks like that one season.
  This is a reading of reported-only arms, not a tested claim.

**What it means:** Bid to is not shown to be too low, and nothing on the board changes. `upgradeRule` stays in the engine, off. The
upgrade error is real but rarely costs anything, because the bench share already pays half and few upgrades appear late.
The last sentence's reason is a guess and was not measured.
