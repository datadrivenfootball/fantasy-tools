# JEG-2288: should the roster planner replace the buy limit as our bid?

**Answer:** not the prototype as it stands: it fails the rule. The same planner with bench seats at half value clears both parts
of the rule, but it was our second look, not the main test, and it shows no gain on 2026 results.

Setup as JEG-2284: 2026-09-11 projections, 12 teams, half PPR, varied rivals, drafts 0-299 on seeds 2 and 3, starters only,
paired by draft. Buy limit = rule B. Our nominations are the engine's in every arm, so only the bid differs.

| Judge | Bid rule | Our starters | Average finish of 12 | Finished first | Minus buy limit, +/- SE |
| --- | --- | --- | --- | --- | --- |
| DDF Value | Buy limit | 188.0 / 188.3 | 3.2 / 3.2 | 30% / 26% | |
| | Planner | 195.9 / 197.3 | 1.9 / 1.7 | 53% / 60% | +7.9 +/- 1.0 / +9.0 +/- 0.9 |
| | Planner, half bench | 213.7 / 213.7 | 1.1 / 1.1 | 88% / 95% | +25.7 +/- 0.9 / +25.4 +/- 0.8 |
| Can be wrong | Buy limit | 222.8 / 223.8 | 1.7 / 1.7 | 63% / 62% | |
| | Planner | 214.0 / 216.5 | 2.3 / 2.1 | 50% / 54% | -8.8 +/- 1.2 / -7.3 +/- 1.3 |
| | Planner, half bench | 230.2 / 233.2 | 1.3 / 1.3 | 77% / 83% | +7.5 +/- 1.0 / +9.4 +/- 1.0 |
| Realized 2026 | Buy limit | 205.7 / 204.3 | 3.5 / 3.7 | 33% / 31% | |
| | Planner | 200.3 / 201.8 | 3.7 / 3.6 | 31% / 31% | -5.4 +/- 3.0 / -2.5 +/- 2.7 |
| | Planner, half bench | 202.7 / 204.8 | 3.6 / 3.5 | 26% / 29% | -3.0 +/- 2.9 / +0.5 +/- 2.8 |

**The rule** (ticket): beat the buy limit on DDF Value by over 2 paired standard errors on both seeds, and do not lose in the
can-be-wrong world. Planner: passes the first part, fails the second, so it fails. Half bench: meets both.

**Which version is "the planner"?** The ticket quotes 241.1 vs 225.6, which was the half-bench version (2026-11-28). Later that
day the prototype moved to full bench value, and that is the code that exists. Commit f70c07495 named full bench the main test
and half bench a second look before any full run (a 4-draft smoke test of each had run, and half bench looked better in it). So
half bench is reported beside the verdict and does not change it. The choice of main version was the builder's, not the ticket's.

## What to remember

- **The code is a port, not a rebuild.** `tools/draft_planner.mjs` gave the same bid as the prototype's own functions on 2,830 of
  2,830 bids (1,613 full bench, 1,217 half bench). The half-bench version is that code with `BENCH_W` at 0.5; the page from
  before the change was not found. Tiers come from the page's `tiersOf`, not the prototype's imported ones.
- **Why the versions split** (30 drafts, seed 2): starters got $157 under the buy limit, $155 under the planner and $174 under half
  bench; bench got $38, $43 and $24. Every judge here counts starters only, so moving money off the bench looks good by design.
  A judge that counts bench use (byes, injuries) is needed before adopting half bench.
- **The value gain does not show up in 2026 results.** Half bench is +25 on DDF Value and about zero on realized. One season
  replayed in every draft, so this is weak evidence, but it is not support.
- **Checks:** the buy limit arm equals the JEG-2284 run exactly on both seeds. All 2,400 planner drafts (600 per version in each
  world) filled every slot and stayed in budget.
- **Speed:** a bid took about 5 ms at the median and 20 ms at the 95th percentile, 187 ms at worst, on a loaded Mac. All 150 bids on
  an opening board took 3-4 s, so a live board would need to share the expected-cost pass or run in the background.

## To run it again

`node tools/draft_sim_room.mjs --bundle pre.json --seed 2 --from 0 --drafts 50 --variants "planner" --rows out.json`. The planner
variants run only when named. `--from` and `--rows` let a slow run be split and joined.
