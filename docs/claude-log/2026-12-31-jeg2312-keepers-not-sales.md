# JEG-2312: keepers are not sales in the room reading

Date: 2026-12-31. Jeremy picked option A on the ticket: leave keeper prices out, their money and roster spots still count.

With a past auction loaded, `draft-tendencies.js` `live()` compares this draft's sales with the expected price. It counted
keepers, so bargain keepers read as a cold room and Should sell came out too low. Now a keeper is no sale: he moves neither
the heat nor the settled count (36 sales, or 6 at a position).

Before and after on the real player file, on JEG-2353's prices: default league, USO 2026 loaded, no sales yet, available RBs
and WRs worth $15 or more. The keepers are invented (every second RB or WR by market price).

| Keepers | Kept at | Average shift before | Largest | Gibbs, before / after | Chase, before / after |
| --- | --- | --- | --- | --- | --- |
| 12 | 50% of expected | -$14.00 | -$27.97 | $40 / $68 | $37 / $63 |
| 24 | 50% | -$17.76 | -$31.35 | $39 / $70 | $38 / $65 |
| 12 | 70% | -$8.63 | -$18.44 | $49 / $67 | $46 / $62 |
| 24 | 70% | -$12.52 | -$21.09 | $47 / $68 | $44 / $63 |
| 12 | 100% | -$0.37 | -$4.01 | $61 / $65 | $59 / $60 |

- The board's own numbers (our price, Bid to, walk-away, max bid) are identical in every row. Without keepers, the heat is
  identical across 12 random drafts (1,440 readings).
- No other code reads a keeper's price as market evidence. "Value gained" on the rosters and the
  totals on Drafted count keepers on purpose and say so; they feed no price.
- Only keepers marked as keepers are left out. One typed in as a plain sale still counts.
