## 2027-01-01 - JEG-2394: scoring two-QB prices on real auctions (plan addendum, written before any 2026 price error)

**Status:** fixed here before any price error was computed. The marks are the ones in
`2027-01-01-jeg-2394-two-qb-should-sell.md` and do not change. This settles what that plan left open.

**Seen before writing this:** each 2026 auction's settings, dates, team count, spending per team and which players were sold. Two 2026
sale prices, printed by accident while checking the file's layout; no rule here uses them. No miss of any of the three versions. Of 2023 to 2025, only the share of money spent on rookies and veterans.

### The three versions

| Name | Should sell starts from |
| --- | --- |
| Today | The one-QB lists, as the board has them |
| Shared method | The same lists moved to the league's lineup by `lineup-restate.js` (PR 2966), with our own projections for the curves |
| Swap | ESPN's superflex dollars, and FantasyPros' superflex ranks on ESPN's superflex curve (PR 2958) |

- Each new version is judged against today's lists, on its own. Beating each other decides nothing.
- Everything after the lists is the board's own code: opening dollars, rivals' needs and max bids. All teams count as rivals.
- Jeremy wants the shared method in principle ("Ddf is the value logic for the full suite of tools valuation model, so it's not just for
  this price", 2027-01-01), so the swap is the comparison. That does not change what counts as a pass.

### Which auctions are in

The crawl's file is copied once it finishes, its checksum recorded, and only the copy is scored. Counts below are from the unfinished file.

In: 2026, redraft, 10 to 14 teams, no keepers, at least 90% of spots and money used, QB and superflex spots adding up to two. Then out, in this order:

| Out | Why | So far |
| --- | --- | --- |
| Started before August 1 or after the first game (September 9) | The lists are for early September. Later rooms know real results | 15 and 62 |
| Defensive players | The board has no such spots | 1 |
| No fixed RB, WR or TE spot | The lists mean little for a flex-only roster | 4 |
| Budget under $150 or over $300 | The lists assume $200. At $101 for 24 spots, little is left above $1 | 10 |
| Extreme scoring: not 0.5 to 1 a catch, passing TD outside 4 to 6, tight end bonus over 1, over 0.5 a first down | The lists are for ordinary scoring | 1 |
| Any team that spent under half its money | Test rooms and no-shows | 0 |

- **Left in: 46 so far, 40 superflex and 6 two-QB.** A room with two superflex spots and no QB spot counts as superflex.
- **Deep benches stay in.** 24-round rooms could have been dynasty drafts. In 2023 to 2025 they spent 7% to 11% on rookies against 5% to
  9% in shallow rooms, and the same share on veterans, so they look like redraft. A version with benches of 9 or fewer is reported too.
- **Bench** is the rounds drafted less the starting spots.

### Measure

- Every QB, RB, WR and TE sale, just before the sale, in sale order. Kickers and defenses take money and spots but aren't scored.
- **Dollars are in a $200 budget:** each miss times 199 / (budget - 1).
- **Matching:** Sleeper ID to name and position with the repo's ID table, then to our player list. Two players are fixed by hand: one the
  table lacks, one spelled another way.
- **A sold player who can't be matched is left out of the scores and counted,** with what he cost. He still uses the buyer's money and
  spot. One version scores him at $1. A matched player on neither list is scored at $1, which is what the board shows.
- **QB groups** (1 to 6, 7 to 20, the rest) follow FantasyPros' superflex order, not the price paid, which would make high sales look like misses.
- **QB money split:** each room's own QBs by price, against each version's starting prices.

### How the marks are read

1. QB RMSE at least $0.50 lower, and the 95% interval on the squared-error difference below 0. 2,000 draws of whole auctions.
2. QB average miss within $3, everyone within $1.
3. RB, WR and TE RMSE: each position no worse, not only the three together.
4. Two-QB and superflex rooms each better on QBs, where there are at least 5.
5. Bid to the same for every player in every room. Should sell the same in one-QB leagues. The swap never runs in one. The shared method
   also moves one-QB leagues whose other spots differ from ESPN's, on purpose, so for it I report both: leagues with ESPN's spots, and the
   rest. **Read strictly, the second is a miss of mark 5,** and will be called one.

**Pass, Fail and Unclear are as written there:** Fail only if mark 1's interval is above 0 or the gain is certainly under $0.50, Unclear for
anything else short of all five. So a version can miss mark 2 badly and still be "Unclear". If so I will say it did not pass, and by how much.

### Auctions that share people

The crawl followed people out from auction leagues, so rooms share members. The file has no member IDs. I link rooms two ways:

- **Same settings:** same scoring, teams, rounds and roster. 39 groups of 46 so far.
- **Linked:** any two rooms with the same scoring, or the same roster, teams and budget, and so on down the chain. 28 groups, the biggest 8. This also
  joins strangers who use Sleeper's default scoring, so it is stricter than it needs to be.

The verdict uses whole auctions, as written. Beside it: intervals that draw whole groups, both ways, and a version with one room per linked
group (the earliest). **If a pass does not hold in all three, I call it a pass that depends on linked rooms, and do not recommend shipping on it.**
People who play in two rooms with different settings can't be found.

### Also reported, deciding nothing

Benches of 9 or fewer; $200 rooms only; a wide version (June on, $100 to $1,000); one-QB 2026 auctions, where the shared method moves
RBs and WRs when the spots differ from ESPN's.

### Kept unseen

**All 2023, 2024 and 2025 two-QB auctions (about 290).** No version is scored on them here. If I propose a better method, it is a new plan
and they are its test, each season with its own one-QB list. They can't test the swap, because ESPN had no superflex list then.

### Limits known now

- ESPN's superflex list and the one-QB dollars were read at the end of December 2026. We have no August copy. FantasyPros' ranks are from
  2026-09-10 and our projections from 2026-09-11, so they know up to five weeks more than the earliest rooms. All three versions share this.
- Sleeper rooms see Sleeper's own suggested prices, which we don't have.

### Check on the scoring code

`tests/test_draft_two_qb_score.py`, made-up players: rooms that pay superflex prices pass the swap, rooms that pay one-QB prices fail both
new versions, an unmatched player is counted and not scored, and each reason for leaving a room out works.

### The file that is scored (added 2027-01-01 16:58 CT, before scoring; no rule changed)

`state.json`, SHA-256 starts `7aa9f6bd`. 215 two-QB auctions from 2026 meet the crawl's own tests. **47 are in: 41 superflex, 6 two-QB.** Out: 81 before
August, 67 after the season started, 13 budget, 4 no fixed spot, 2 extreme scoring, 1 defensive players. 39 same-settings groups, 28 linked groups, the biggest 8.
58 of 10,581 sales have no match. 508 auctions from 2023 to 2025 stay unseen.
