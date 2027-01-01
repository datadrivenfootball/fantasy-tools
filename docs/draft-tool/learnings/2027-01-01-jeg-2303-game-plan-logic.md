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
  two-QB rooms. The planner covers two-QB leagues today, so this module does too, until someone decides otherwise.
- **The tab's price is not the planner's price.** The card's planner number uses the cost to beat the best rival, with room heat. The tab uses Should
  sell, or its dollars would not match the board or add up to the money left. Same picker, different cost.
- **Say "takes over for" from the spot, not from a list of lost targets.** The mockup matched new targets to lost ones in order, so a $7 bench
  RB "took over for" a lost $60 starter whose spot we had already filled with someone else.
- **Keepers are not spending.** The mockup counted a keeper's price as spent but not as planned. Both sides now leave keepers out.
- **Cost:** about 15 to 18 ms per replan with 930 players on the Mac (p95 22 to 59 ms under load), 13 to 17 ms for the first plan. With the 230 made-up
  test players, 2 to 4 ms. Not timed on a phone.
