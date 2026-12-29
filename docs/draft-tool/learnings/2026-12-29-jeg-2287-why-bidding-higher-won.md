# JEG-2287: why bidding above our number looked better

Jeremy, 2026-12-29: "I don't want the tool bidding higher by a %. It means our draft value logic is off and needs to be
corrected."

**Answer:** our prices are not low. The gain came from how the buy limit splits money between starters and the bench, plus a
judge that counts starters only. One real logic error was found (upgrades, below). No candidate is on the board; the options are
in the engine, off by default.

## Evidence that the price level is not the cause

12 teams, half PPR, preseason inputs of 2026-09-11, 300 drafts on each of seeds 2 and 3.

- **Nothing is left unspent.** We finish with $3.2 / $3.1. About $41 of our money goes to the bench.
- **Bidding higher only moves that money.** At x1.2 the bench gets $32. Starters gain 6.9 / 6.1 DDF Value and the whole roster
  loses 3.1 / 2.6. At x1.3 the whole roster loses 9.9 / 9.6.
- **The curve is not too flat.** The top 12 hold 26.0% of our value and 26.2% of realized 2026 value. Our top 24 were priced
  $11 +/- 3 over what they returned. Steepening the curve to the live site's shape ($74/$44/$33) raises the error from $8.58
  to $8.69 (top 48: $13.47 to $14.23).
- **WRs are not too low as a group.** All 89 priced were over by $1.1 +/- 1.1, our top 24 by $7.5 +/- 2.8. The market, which is
  higher on them, missed by more ($18.4 vs $12.1 on those 24). QBs were the ones under, by $5.9 +/- 2.2 (one season).

## The logic error: upgrades priced as bench

When our starting slots are full, the buy limit pays half price for anyone, even a player clearly better than one of our
starters. He would start, and the man he replaces should take the bench share. JEG-1990 saw the symptom ("counts bodies, not
quality"). The personal factor also plans bench slots at full price while the buy limit pays half.

## Candidates (all fixed before running; none is a multiplier)

Paired with today's rule, seed 2 / seed 3, mean +/- SE. Yardstick: today's DDF Value map for old and new. MAE is $8.58 +/- 0.59
and top-48 MAE $13.47 +/- 1.45 for every row, because no candidate changes the price map.

| Candidate | DDF Value, starters | Can be wrong | 2026 points value, starters | DDF Value, whole roster | Rule |
| --- | --- | --- | --- | --- | --- |
| Today | 188.0 / 188.3 | 222.8 / 223.8 | 205.7 / 204.3 | 264.7 / 265.7 | |
| x1.1 (old) | +4.7 +/- 0.8 / +3.2 +/- 0.8 | -1.4 +/- 0.9 / -2.1 +/- 0.8 | +6.9 +/- 2.5 / -1.4 +/- 2.6 | -0.1 / -0.5 | |
| x1.2 (old) | +6.9 +/- 0.9 / +6.1 +/- 0.8 | -5.5 +/- 1.0 / -5.6 +/- 0.9 | +4.1 +/- 2.9 / +3.0 +/- 2.9 | -3.1 / -2.6 | |
| x1.3 (old) | +7.8 +/- 0.9 / +7.6 +/- 0.8 | -9.3 +/- 1.1 / -8.5 +/- 1.1 | +1.3 +/- 3.0 / -2.4 +/- 2.8 | -9.9 / -9.6 | |
| C1 budget bench at the share we pay | +4.6 +/- 0.8 / +3.2 +/- 0.8 | -0.6 +/- 0.8 / -0.1 +/- 0.7 | -6.7 +/- 2.7 / -10.4 +/- 2.6 | -10.3 / -11.7 | Fail: value |
| C2 upgrades at what they add | +6.5 +/- 0.6 / +5.7 +/- 0.6 | +0.1 +/- 0.2 / +0.2 +/- 0.2 | -6.0 +/- 2.2 / -1.4 +/- 1.9 | +4.4 / +3.4 | Fail: value (beats x1.1, 0.4 short of x1.2) |
| C3 = C1 + C2 | +8.3 +/- 0.8 / +7.4 +/- 0.8 | -0.4 +/- 0.8 / 0.0 +/- 0.7 | -10.6 +/- 2.8 / -12.6 +/- 2.7 | -10.0 / -10.1 | Fail: value (0.2 short of x1.3, seed 3) |
| C4 = C3, bench share 0.25 | +13.8 +/- 0.8 / +12.1 +/- 0.8 | -0.1 +/- 0.8 / +0.3 +/- 0.8 | -23.8 +/- 2.8 / -24.6 +/- 2.7 | -24.8 / -26.1 | **Pass** |

Rule: at least the gain of every old level on both seeds; can-be-wrong not below 0 by over 2 SE; MAE not worse. The 0.25 is the
mean chance that each of five bench seats is needed, from the missed-game rates in `config/lineup_parameters.json`.

## Why the passing candidate should not ship on this rule

C4 wins by nearly emptying the bench ($20), which a starters-only judge cannot see. Information run, planned after the results
above but before it ran: 150 drafts per seed, real 2026 weekly points, lineups set each week from what was known then.

| | Weekly points, weeks 1-16 | Of which the bench adds |
| --- | --- | --- |
| Today | 1,648 / 1,649 | 177 / 184 |
| C2 | -15 +/- 10 / -12 +/- 9 | 151 / 158 |
| C4 | -47 +/- 13 / -60 +/- 13 | 78 / 91 |

Per point of DDF Value above replacement, the bench returned about 0.7 of what starters did, so 0.25 is too low. It would also
reverse Jeremy's 2026-12-23 decision to keep 0.5 in auctions (JEG-1990), made on the same kind of loss.
With C2 on, bidding x1.2 still adds 4.7 / 4.5 for starters and costs 5.8 / 6.6 on the whole roster: what is left of the gain is
the judge.

## What to remember

- **Judge the whole team, not starters only,** before any test that can move money between starters and bench.
- All 2026 results are one season replayed. Standard errors cover draft luck, not season luck.
- Turning C2 on: set `state.upgradeRule = true` in `DraftCore.engineState` (it already passes `myRoster`), and change the board's
  "buy limit is half his price" line in `draft-app.js`.

Run it: `tools/draft_sim_room.mjs --variants "B x1.0,B upgrade,B upgrade+need bench 0.25"`. Tests: `tests/test_draft_upgrade_value.py`.
