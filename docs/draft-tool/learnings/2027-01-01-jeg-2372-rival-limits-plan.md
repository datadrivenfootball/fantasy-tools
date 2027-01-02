# JEG-2372, round 3: plan for each rival's limit, from what the player adds

**Status:** written 2027-01-01, before any score. The rule and the scoring code are in the same commit. Results go in a separate file; this one changes only by dated amendment, and an
amendment can't change a verdict.

**Question:** Jeremy turned down the band version ("just bands it is noise") and asked for something "more deterministicly weighted". Work out one number per rival, the most he should pay. Does the
price that follows from those numbers miss real sales by less than today's "Should sell"? Nothing on the page changes here.

**This is a backtest on sales already seen, from one league.** Rounds [1](2026-12-31-jeg-2372-price-range-result.md) and 2 (PR 2949, closed) used the same sales. Their verdicts stand.

## 1. The rule

    a rival's limit = $1 + (what the player adds to his team) x (that team's dollars per point), never over its max bid

- **Sells without you** = second-highest limit + $1, never above the highest. With one rival, $1.
- **Costs to win** = highest limit + $1. Both name a team. From our seat we are not a rival.
- **No open spot he can take:** out.

**A point** is $1 of list price above the $1 minimum, for a player who starts every week. A list price is what an average room pays, so the discount for sitting on a bench is already in it. We take it out once:
each player gets the value at which this same rule, in an empty room, gives back his list price. Without this step a bench player would be marked down twice. Changes after that come only from rosters and money.

**What he adds** is his part of the team's *finished* roster, not the spot open now.

1. Fill every open starting spot in the room from the players left, best first. Those players are the starters still to come. Everyone else left is bench-level.
2. **He is bench-level:** every starting spot will be filled without him, so he adds only backup value, even if the team's starting spots are all empty. Backup value = his points x how often that backup starts.
3. **He is one of the starters to come:** without him one spot is a man short and goes to the best player left over. He adds the difference, plus that player's use as his backup.
4. A team that can't afford a starter for the spot gets the best player it can afford. He can then start there even if the room calls him bench-level. A team's own players count too: he can beat one of them.

**Dollars per point** = the team's money, less $1 for each open spot, over the value that money can still buy.

- All teams buy from one pool, so there is one room rate: everyone's spare money over all the value the room's open spots will take, stars included. At that rate the teams' plans add up to the pool, and no star is counted twice.
- A team whose open spots can't take that much value has money it can't use. Its rate is its own money over the most those spots can take, so a rich team with few needs pays more.

**The list price** = Consensus and the draft site's price, each weighted by 1 / (its average squared miss on past sales), over the two together.

| Scored | Weights come from | Draft site's weight |
| --- | --- | --- |
| USO 2025, Yahoo | USO 2026 | 0.69 |
| USO 2026, Yahoo | USO 2025 | 0.50 |
| USO 2026, ESPN | Keeper league 2026, ESPN | 0.65 |
| Keeper league, ESPN | USO 2026, ESPN | 0.51 |

ESPN's 2025 list is the same as Consensus in our files, so it can't set a weight from 2025. The keeper league is another room in the same year. Its buyers are partly unknown, but the weight needs only prices.

### Every constant

| Number | Source |
| --- | --- |
| Share of games missed: QB 9%, RB 21%, WR 16%, TE 20% | Measured, top 156 players, 2018, 2020 and 2024 ([JEG-2288 round 2](2026-12-29-jeg-2288-round-2-plan.md)) |
| Bye: 1 week in 17 | The schedule |
| How often a backup starts | Worked out from those two and the number of starters: the chance that enough of them are out, over the share of games a starter plays. Comes within 0.03 of that plan's 0.60, 0.65, 0.32, 0.17 |
| $1 minimum bid and $1 step | Auction rules |
| Site weights | The table above |
| "Affords" = spare money spread evenly over open starting spots | **My assumption**; no source |
| The room's starters count as the weakest still to come | **My assumption**: the least a team can expect |

No bands, flat shares or multipliers. Superflex and two-QB leagues return "not available". With RB/WR and WR/TE slots both in play and no FLEX, the empty room gives list prices back only to within about $2.

### Example (made-up players)

Three teams, $48 each, two RB and two bench spots. List prices: Star 29, Ace 26, Bolt 21, Cobb 16, Dunn 13, Eads 11, **Vance 8**, Foy 6, Gill 5, and down. This example uses list prices as they stand.

| | Vance nominated first | Vance nominated after the six above are sold |
| --- | --- | --- |
| Open starting spots | all six | one, on team C |
| His role | backup for all three | starter for C, backup for A and B |
| What he adds | 7 x 0.59 = 4.1 | C: 4.9 (7, less Foy's 5, plus Foy as a backup). A: 4.1, B: 0.6 |
| Limits | $6.15 each | C $23 (it has $27 and little else to buy), B $4, A $2 (their max bids) |
| Sells without you / costs to win | **$6 / $7** | **$5 / $24** |

So early he is priced as a backup though every spot is empty. Late he is a starter for C, but sells for what the *second* team can pay.

## 2. Can the test see it?

Counted without looking at how any price did:

- **All sales:** the rule differs from today's price by $1.64 (root mean square) with Yahoo and $2.82 with ESPN. So the interval should be about $0.20 either side with Yahoo and $0.45 with ESPN. A gain of $0.25-0.30 would show
  with Yahoo. ESPN can only catch a big loss.
- **Jeremy's case almost never happened.** Only **5 of 318** sales were a bench-level player sold while any $30+ player was left (none with ESPN). This data **can't** say whether that part is right. So group a is also
  counted wider, at 18 sales, which shows only a large fault. The example and the unit tests check that the logic does what he asked; they don't show that people bid that way.
- **Known before scoring:** today's score ($3.71 / -0.17 with Yahoo, $4.20 / +0.10 with ESPN) and the rule's average distance from it. So I already know the rule will run about $0.65 low with Yahoo and $0.27 low with ESPN, and low on stars:
  about $1.5 with Yahoo and $4.8 with ESPN. I don't know its miss.

## 3. Test and marks

USO 2025 and 2026 with Yahoo, 318 sales, decide. USO 2026 with ESPN (159 of the same sales) and the keeper league (118 sales, unknown buyers dealt 5 ways) are guards. All 12 teams count as rivals, as for today's price.
Baseline: today's "Should sell" from the engine, in the same run; the run stops if it isn't $3.71 and $4.20. Miss = RMSE. Intervals are 95%, 2,000 draws by buying team and by sale; both must clear 0.

**"Sells without you" passes if all hold:**

1. Miss at least $0.25 lower than today's with Yahoo, and clear of 0.
2. Lower in each USO auction.
3. Bias within $1, pooled and in each.
4. $30+ players: miss no higher, bias within $3 (JEG-2353's mark).
5. ESPN: miss at most $0.25 higher. 6. Keeper league: the same.

**Fails** if the miss is clearly higher, or the interval rules out a $0.25 gain. **Unclear** otherwise. One version, one try.

**Groups, by list price (plain average of the two) before the draft, so the rule doesn't choose them.** Bench-level = not among the players who fill the room's starting spots, and listed at $2 or more.

| Group | Yahoo | ESPN |
| --- | --- | --- |
| a. Bench-level, a $30+ player still unsold | 5 | 0 |
| a, wider. Bench-level, at least 12 better starters (one a team) unsold | 18 | 9 |
| b. Bench-level, later than that | 72 | 21 |
| c. Listed at $30 or more | 55 | 29 |

Also by tier: $10-29, $5-9, $2-4, under $2. These are reported; only c has a mark.

**The names:** how often the real buyer was the top rival, or one of the top two, against today's model and against chance (one or two picks among the teams that can bid). Ties go to the larger max bid in both models. A name is worth showing only if it
beats chance and today's model, each clear of 0.

**"Costs to win" can't be scored.** A sale shows where the second bidder stopped, never how far the winner would have gone. One thing can be checked: if someone paid more than our highest limit, that limit was too low. That share is reported.

## 4. How a win would be used

"Sells without you" would replace "Should sell" on the player card, with "Costs to win" beside it, each with a team's name. That needs Jeremy's yes, an engine change and an outside review. If it loses, nothing changes.

Run it: `DATA=<folder> BUNDLE_2026=<JEG-2288 bundle> node tools/draft_rival_limits_test.mjs counts yahoo` (then `score yahoo`, `score espn`, `score keeper`), under a minute each.
