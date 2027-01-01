# JEG-2290: test plan for the board mockup's price rules on real auction sales

**Status:** written 2026-12-29, before any rule was scored. Results go in a separate file; this one changes only by dated amendment.

**Question:** are the rules drawn in the board mockup (v21, sha256 `f160b89c…`) good enough to show live? No page or price changes here.

**Seen before writing:** the published price errors for the 2026 auctions (`../backtest.md`), the raw sale lists, the counts and
totals below, and the mockup's code. Not seen: any result for rules A to F, or any score on the 2025 auction.

## 1. The auctions

| Auction | Order | Buyers | Use |
| --- | --- | --- | --- |
| USO 2026: Yahoo, 12 teams, half PPR, 15 spots, no keepers | yes | all 180 sales | decides |
| USO 2025: same league and settings | yes | 179 of 180 sales | decides |
| Keeper league 2026: ESPN, 12 teams, standard, 14 spots | yes, 168 sales | about 88, the dearer ones | second look |
| A 14-team league, 2022, ESPN | no | 80 sales entered of about 224 | simple price baselines only |

- The first two are one league with many of the same people. They are two drafts, not two independent rooms.
- **Keeper league:** sales with no known buyer are dealt at random to teams that have the money and the slot, 20 times. Every number
  is the average over the 20. It can't pass or fail a rule; it can turn a pass into "unclear" if it points the other way.
- No auction has superflex, so nothing here speaks for superflex. Keepers appear only in the keeper league.

**Prices.** Pre-draft, scaled to each league, then moved by the engine's own inflation as sales happen.

| | USO 2026 | USO 2025 | Keeper league 2026 |
| --- | --- | --- | --- |
| Ours | FantasyPros of 2026-09-11 plus Vegas | FantasyPros of 2025-09-02, no Vegas | as USO 2026, standard scoring |
| Consensus | FantasyPros rank on ESPN's dollar curve | draft position on ESPN's **2026** curve (assumed to fit 2025) | as USO 2026 |
| Draft site | Yahoo average cost, saved 2026-09-11 | Yahoo dollars, saved before the 2025 draft | ESPN |

The live board has no Yahoo price yet and uses ESPN's. USO 2026 is rerun with ESPN as the draft site to show what that costs.

**State.** Before each sale: every team's players, money, open slots and most it can bid. The engine and the mockup's functions
(copied to node, checked against hand-worked cases) read that state. Kickers and defenses count for money and slots, and are not scored.

**Uncertainty.** 95% intervals from 2,000 bootstrap draws of buying teams within each auction (24 clusters). When a rule is seen from
several teams' seats, each sale still counts once. Both auctions are always reported apart. Nothing here is a season-level or
room-level interval: there are only two drafts.

**Outcomes.** "Show" = good enough to show live. "Improve" = the sample could not tell, or the rule is close: name a better test on past
data. "Drop" = the test could have found a useful effect and did not, or the effect is too small to matter. Rules are not re-tuned after scoring.

## 2. The questions

### A. "Should sell" (engine clearing price)

- **Measure:** root mean squared error (RMSE) and bias in dollars against the price paid. Seat: an observer, all 12 teams as rivals.
- **Against:** consensus alone, draft site alone, their plain average. All with the same live inflation.
- **Sample:** about 158 + 155 sales of QB, RB, WR and TE. Also split at $30+, $10-29, $2-9 and $1.
- **Show:** RMSE no more than $0.25 above the average's in each auction, and overall bias within $1.
- **Drop** (show the simpler price): RMSE above the best simple price in both, with the pooled interval on the squared-error gap above 0.
- **On the board:** the "Should sell" marker, or the same marker fed by the simpler price.

### B. Roster need (open, better than a starter, thin bench, set)

- **Measure:** at each sale, the teams with a slot and enough money for the price paid. Lift = times a class bought / times it would have if
  every such team were equally likely. 1.0 = no information.
- **Pays more:** price paid minus the average of consensus and draft site, by the buyer's class.
- **Against the simple rule** ("has an open starting spot", yes or no): choice model fitted on one auction, scored on the other by log
  loss per sale, both ways. Repeated with each team's money in both models, because money and need move together.
- **Show the four classes:** four-class log loss beats the simple rule in both directions, and the lifts for "better" and "thin" are
  each above "set" with the interval on the ratio above 1. If only one passes, merge the other into its neighbour.
- **Show only "open spot":** open's lift is above the rest with an interval above 1, but the split adds nothing.
- **Drop:** open's interval includes 1 and its upper end is under 1.25.
- **Can see:** with about 310 sales and two equal groups, a ratio of about 1.4.
- **Gaps:** the solid cutoff ignores flex. A version that adds the 12 flex starters to the cutoff is reported, not chosen between.
- **On the board:** green, gold and gray rivals, "Who can compete" and the counts under the bar.

### C. "Open at" and "Floor"

- **Open at**, from every seat that could still roster him and would bid at least $1. Overpaid = the price ended below it.
  - **Show:** at most 10% of sales where it says more than $1 end below it, and the average overpay over those sales is at most $0.50.
  - **Improve:** 10-25%. **Drop:** over 25%.
- **Floor:** how often a player sold below consensus (live), and by how much. Worth = what his 2025 or 2026 season was worth in league dollars
  (2026 through Week 16), minus the price.
  - **Show:** worth minus price is higher for under-consensus sales than for the rest within the same consensus band, interval above 0.
  - **Can see:** a season's worth varies by about $12 a player, so about $4. A smaller edge reads as unclear.
- **On the board:** the first two price markers and "Too cheap to let go".

### D. "1 rival left" and "No rival left"

- **Fires:** as drawn: the best (or second-best) rival who wants him runs out of money within our limit and below the average price.
- **Right:** from the seats that did not buy him, the player did not go for the shown price or more. ("1 rival left" allows that one rival to.)
- **Discount:** average of consensus and draft site, minus the price paid, against sales with no signal in the same price band ($2-4, $5-9, $10+).
- **Show:** right at least 90% of the time, and the discount's interval above 0.
- **Drop:** right under 75%, or the discount's upper end is under $1. **Improve:** the rest, or fewer than 20 different players.

### E. Squeeze (Jeremy, 2026-12-29)

- **Rule:** exactly one rival would go past our limit, everyone else stops at or under it, we could use him, and the money left still
  covers our planned starters plus $1 per other spot. As drawn, "would go past" means wants him and has the money.
- **What the sale tells us.** If we were the buyer, the others' best limit was the price or $1 less. If not, the buyer's limit was at
  least the price, and the top of it is unknown: reported as best case, worst case, and a middle case (limits spread 20% around the lower of the two
  prices, the simulator's setting).
- **Stuck** = the last rival stops above our limit and under the squeeze price. Cost = our best plan's value (starters plus bench at 0.35) after
  paying for him, against not having him. Gain = our plan's value when that rival has the drained dollars less.
- **Show:** fires at least once a team a draft, stuck under 25% in the middle case, and the average result is above 0 in the middle case.
- **Drop:** the average result, times how often it fires, is under $1 of roster value a team a draft even in the best case.
- **On the board:** the "Squeeze to" marker and its risk box.

### F. The percentages

All judged by squared error of the clearing price, observer's seat. Nothing is fitted on the auction it is judged on.

- **benchNeed 0.6** (what a rival pays when only his bench is open):
  - F1 today's 0.6.
  - F2 no percentage: full price if he is open, better than a starter or thin; $1 if set.
  - F3 what he adds: full price if open. Otherwise his price times the chance a backup is needed. If he beats a starter, the gap between the two prices plus
    the beaten starter's price times that chance. The chances come from missed games, not sales (JEG-2288): RB 0.60 then 0.09, WR 0.65 then 0.15, TE 0.32, QB 0.17, then 0.
  - F4 the best single percentage from the other auction, as the ceiling for one number.
- **platformBlend 0.5:** the draft site alone (what the room sees), consensus alone, the lower of the two, and the best blend from the other auction.
- **benchStuckFactor 0.5** is what a bench player is worth to **us**. Sale prices can't settle that. Reported: the price paid for bench-only buys
  as a share of the average price, and how often those players then started in a lineup set by weekly projections, against players bought to start.
- **Replace:** Jeremy wants the percentages gone, so a replacement only has to be no worse: RMSE at most $0.25 above today's in
  each auction, and the pooled interval's upper end at most $0.50. **Better** = the interval is below 0 and both auctions agree.

## 3. Privacy

Buyers, team names and the source files stay in `data/private/` (git-ignored). The repo gets counts, averages and the code.
