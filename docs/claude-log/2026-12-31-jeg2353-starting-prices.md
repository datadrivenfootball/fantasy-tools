# JEG-2353: starting prices without the 10-team stretch

Date: 2026-12-31. Jeremy picked option A on the ticket: rooms of 10 or more teams, smaller rooms unchanged.

Consensus, Draft site and Should sell now open at the published price plus the same dollars for each listed player,
held all draft. This is rule Q of [the test](../draft-tool/learnings/2026-12-31-jeg-2353-starting-prices-result.md).

- `draft-engine.js`: `roomPrices` (both room sizes), `openingDollars` (keepers counted). `rescaleDollars` is untouched,
  because `fixedDollars` puts it into our own prices.
- `draft-core.js`: `buildModel` keeps the lists in `prices.published`; `heldFactors` holds `{add}` instead of a multiplier.
- Inflation card: shows the dollars added to each listed price instead of a percentage. Small rooms still show the percentage.
- **Checked against main** on 900 random drafts (8 to 14 teams, $100 to $300, five roster shapes, keepers, 877,366 rows,
  two market-only stars): no difference in our price, price now, Bid to, walk-away, push floor or max bid, and none at all
  in rooms under 10. In bigger rooms every price equals the tested rule.
- **Known cost, with ESPN as the draft site:** worse on QB (4.11 against 3.75), RB (5.07 against 4.43) and slightly TE.
- `draft_backtest.mjs`, `draft_season_data.mjs` and `draft_sim_room.mjs` price from the new lists, so old simulator results
  will not repeat. `draft_price_prep.mjs` rebuilds the stretched lists, so the JEG-2290, 2311 and 2353
  auction scores do. `draft_inflation_season.mjs` needs `SEASON_TOOLS` set to an old checkout, as its header says.
- **Few listed players left** (nine keepers a team): the dollars grow large, +$72 each in one made-up room. Max bids still cap Should sell.

Next: rerun JEG-2290 (50/50 blend, Floor, Open at, rivals left).
