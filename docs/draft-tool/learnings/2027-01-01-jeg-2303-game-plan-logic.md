## 2027-01-01 - The Game plan's logic / JEG-2303

- **"Only players who should sell at or under Bid to" costs almost nothing in a one-QB league and wrecks a two-QB one.** Best plan before the
  draft on the 2026 bundle (pulled for JEG-2288), our prices, bench at 0.35, with the rule and without it:

  | League | Value with the rule | Without | Money the rule leaves unspent |
  | --- | --- | --- | --- |
  | 12 teams, one QB | 244.7 | 244.7 | $1 |
  | 12 teams, three WR, five bench | 240.5 | 241.0 | $0 |
  | 8 / 10 / 14 teams | 268.2 / 249.7 / 236.8 | 268.2 / 249.8 / 239.7 | $0 |
  | RB/WR and WR/TE, no FLEX | 222.2 | 235.4 | $0 |
  | **12 teams, two QB, three bench** | **184.1** | **285.6** | **$92** |
  | 10 teams, two QB | 236.2 | 290.2 | $55 |

  With two QBs our prices rise for QBs and fall for everyone else, while consensus and ESPN prices come from one-QB drafts. So almost every
  RB and WR should sell past our limit, and the plan is five QBs and $1 players. The rule isn't the real fault: Should sell is not right for
  two-QB rooms. **So the Game plan is off for leagues that start two or more QBs** (`two_qb`, 2027-01-01). Turn it back on once those prices are
  fixed, and rerun this table. The RB/WR and WR/TE league without a FLEX loses $13 of value to the rule and stays on.
- **The planner number on the card has the same fault in a two-QB league, and is still shown** (12 teams, start of the draft, same bundle).
  It assumes rivals leave good QBs at $5 to $15, so it says to stop far below Bid to on all of the top 24 QBs ($32 below on average, against $3
  with one QB). On RBs it flips from $13 below Bid to on average to $8 above.

  | Player | One QB: planner / Bid to | Two QBs: planner / Bid to | Should sell, both |
  | --- | --- | --- | --- |
  | Joe Burrow | $11 / $13 | $11 / $45 | $14 |
  | Patrick Mahomes | $3 / $8 | $3 / $41 | $5 |
  | Baker Mayfield | $0 / $3 | $0 / $36 | $1 |
  | Jahmyr Gibbs | $67 / $70 | $66 / $42 | $60 |
- **The tab's price is not the planner's price.** The card's planner number uses the cost to beat the best rival, with room heat. The tab uses Should
  sell, or its dollars would not match the board or add up to the money left. Same picker, different cost.
- **Say "takes over for" from the spot, not from a list of lost targets.** The mockup matched new targets to lost ones in order, so a $7 bench
  RB "took over for" a lost $60 starter whose spot we had already filled with someone else.
- **Keepers are not spending.** The mockup counted a keeper's price as spent but not as planned. Both sides now leave keepers out.
- **Cost:** about 15 to 18 ms per replan with 930 players on the Mac (p95 22 to 59 ms under load), 13 to 17 ms for the first plan. With the 230 made-up
  test players, 2 to 4 ms. Not timed on a phone.
