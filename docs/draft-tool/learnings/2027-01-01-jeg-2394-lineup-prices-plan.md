## 2027-01-01 - JEG-2394: one lineup adjustment from the shared value logic (plan, written before the comparison)

**Status:** method and marks fixed here before any comparison was run. Switched off: nothing loads `app/shared-value/lineup-restate.js`.

Jeremy, 2027-01-01: "Values should be flexible based on ddf logic and adjust accordingly", then "Ddf is the value logic for the full
suite of tools valuation model, so it's not just for this price".

### Method

A published list is made for one lineup. Keep its opinion of each player and price it for the league's lineup.

1. Run the shared value build (`ValueModel.runValuePipeline`) twice on the same projections: once with the list's starting spots, once
   with the league's. Each run gives a curve per position from points per game to value.
2. Read the list's price backwards through the first curve: the points per game at which DDF would have charged that price. That is
   the list's opinion of the player. His own projection is not read.
3. Read those points forward through the second curve. Then scale everyone by one number, so the list holds the same dollars above $1.

- **Players at $1 or $0.** A one-QB list says nothing about how good its 20th QB is. He takes his place in the list's own ranking, and
  sits below the last paid QB by the gap the projections show between those two places.
- **Starting spots only.** Team count, bench, K and DST stay the league's own in both runs, and the room's money is still handled by
  `roomPrices`. So a league with the list's starting spots gets today's number exactly, whatever its size.
- **Where the list's lineup comes from:** ESPN's own default league (10 teams, QB 1, RB 2, WR 2, TE 1, FLEX 1, bench 7). FantasyPros
  ranks become dollars on ESPN's list, so they use the same one.
- **No percentage or fitted number.** The inputs are the list, the league's spots, projections and the shared logic's settings.
- **It isn't Bid to.** Projections set the shape of each position; who sits where, and how far above the line, comes from the list.

### Test

- **Start:** ESPN's 2026 one-QB list (PPR dollars). **Apply:** two QB spots, 10 teams, ESPN's other spots. **Compare:** ESPN's superflex list.
- **Three versions:** today's price (the one-QB list unchanged), this method, and PR 2958's list swap. The swap is ESPN's list, so it
  scores zero error by construction and that is no evidence for it.
- **Players:** everyone above $1 on either list.
- **Curves:** ESPN's own 2026 season projections, from the same public response. DDF's projections sit in Supabase, which this session
  was not asked to use.

**Marks. Pass = all of 1 to 5.**

1. QB typical error (RMSE) at most half of today's.
2. QB average miss within $3 either way.
3. QB mean absolute miss at most $5.
4. RB, WR and TE: RMSE each no worse than today's.
5. Average miss over all players within $1.

The $3 and $1 come from PR 2958 and JEG-2353. The half and the $5 are judgement: a smaller gain would not be worth a new step.

**Second check, mark 6 (reported beside the others, not part of Pass).** CBS, FantasyCalc, FantasyPros and USA Today publish one-QB and
two-QB values, saved in `data/fixtures/current/comparison-sources-data.json`. Measure: QBs' share of the value above waivers. The method
should be closer to the chart's own two-QB share than the shared engine is today when it is given only the one-QB chart, on at least 3 of 4.
Weak evidence: in-season charts from different weeks against a preseason curve, and only FantasyCalc also moves the other positions.

**Sanity cases** (`tests/test_lineup_restate.py`, made-up players, passing before the comparison):

- The list's own lineup changes nothing, at any team count. The money adds up in every lineup.
- A second QB, a third WR or a second TE spot raises that position. With no QB spot, QBs fall.
- The list's order at a position never flips. No price stays no price. No page, build step or function loads the file.

**Also reported, with no mark:** a superflex spot in place of a second QB; Should sell at 12 teams for eight named players (Josh Allen,
Burrow, Mahomes, Mayfield, Gibbs, Jefferson, Nacua, McBride); three-receiver leagues; 8 and 14 teams; one-QB leagues, which must not move.

### What is already known, so this is not a blind check

PR 2958 gives totals and five players from these lists: QBs hold $588 of $2,002 on the superflex list and $112 of $1,997 on the one-QB
list, and shows what the swap does to five players. I had read those before writing the method. I had not looked at any player's superflex
price in ESPN's file, and had run no version of the method on real lists.

ESPN's list is an editor's view, not auction results. A pass says the method agrees with an editor, not with a room.

### To run it

    node tools/lineup_restate_check.mjs --fetch DIR && node tools/lineup_restate_check.mjs --dir DIR
