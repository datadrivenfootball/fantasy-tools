## 2027-01-01 - JEG-2397: Sleeper has enough past auctions to test price rules on

**Yes. One search found 1,016 full redraft auctions from 2023 to 2026: 293 one-QB and 723 two-QB or superflex.** Until now every price
test used 318 sales from one league.

| | 2023 | 2024 | 2025 | 2026 | All |
| --- | --- | --- | --- | --- | --- |
| One QB | 80 | 60 | 80 | 73 | 293 |
| Two QB (QB and superflex spots add up to two) | 173 | 144 | 191 | 215 | 723 |

**What counts:** redraft league, 10 to 14 teams, no keepers, finished, at least 90% of the roster spots sold and 90% of the money spent.
Of 3,285 auctions found, 1,016 fit. Most of the rest (1,994) were keeper or dynasty leagues; 173 were the wrong size, and 44 had
too few players sold or too much money left.

### How it was done

Sleeper's public API has no search. It does list every draft a person was in for a season (`user/<id>/drafts/nfl/<season>`), and every
member of a league. So: list one person's drafts, keep the auctions, then look up the people in those leagues first.

- 15,023 requests, about four a second, over 1,292 people and 48,423 drafts.
- 330 requests returned "not found". No request was given up on for any other reason, so failures are not hiding auctions.
- Each sale has its order, player, price and buying roster. Who nominated the player is not recorded.
- Auction, league and user IDs stay out of this repo. So do the raw sales.

### Do bench players sell before stars?

Jeremy, on JEG-2372: "bench value level players could be drafted before star value level players, and the logic needs to account for this."

Yes, a few times in most rooms. One-QB auctions, prices scaled to a $200 budget, cheap is $10 or less and star is $30 or more:

| | Sleeper, 293 rooms | The USO sales used so far |
| --- | --- | --- |
| Cheap players sold while a star was still to come | 1,406 of 51,221 sales (2.7%) | 5 of 318 (1.6%) |
| Rooms where it happened | 251 of 293 (86%) | |
| Typical room | 3 players | |

Each season gives about the same answer (2.5% to 3.0% of sales). The last star usually sells about a quarter of the way through. This is a
count, not a test of any price rule. A low price is not proof that the room saw him as a bench player.

### What it can and can't be used for

- **Not a random sample.** People were followed from auction league to auction league, so many rooms share members. A test has to allow for
  linked rooms, and the share of auctions here says nothing about Sleeper as a whole.
- **Price lists:** FantasyPros ranks and ESPN dollars cover the one-QB seasons. ESPN's superflex dollars start in 2026, so only the 215
  two-QB auctions from 2026 can test the full two-QB rule (PR 2958).
- League scoring and roster shapes vary, and some have defensive players. Each test has to say which rooms it keeps, before scoring.

### Next

- JEG-2394: the two-QB price rules are being scored on the 2026 rooms.
- JEG-2372: the next price-range and Open at design can be tested on 293 rooms.

### Lesson

The first two searches reported "not usable" and "0 two-QB auctions". One had tried about 100 guessed usernames. The other made two
requests for every league, and its totals were read from an old save while it was still running. Before calling a source empty, look for the
request that returns the most at once, and read totals only after the run ends.
