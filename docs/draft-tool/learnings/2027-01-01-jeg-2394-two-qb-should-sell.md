## 2027-01-01 - JEG-2394: Should sell ignores a second QB spot

**Status:** cause confirmed, fix proposed, nothing shipped and nothing scored. Prices, bids and `app/draft/` are unchanged.

### Cause

- Should sell starts from two lists: FantasyPros expert ranks (Consensus) and ESPN's dollars (Draft site). `buildModel` in `draft-core.js`
  picks both by points per catch only. It never looks at the QB or superflex spots, so both are always one-QB lists.
- Nothing later corrects it. `roomPrices` uses only the number of teams, spots and dollars. In `opponentModel`, a rival's need is at
  most 1, so a second open QB spot keeps a QB at list price and can't raise him.
- Bid to rises because our own values do count the extra spot.
- **Superflex has the same fault.** On the real lists, a superflex spot and a second QB spot give the same numbers.
- **The other positions are wrong too, the other way.** The room's money is fixed, so if QBs are too low, RBs, WRs and TEs are too high.

### The missing list is already in our daily pull

ESPN's public response, the one we read every day, now carries a third set of dollars named `SUPERFLEX`. `parseEspn` keeps only
`STANDARD` and `PPR`. Counts read from ESPN on 2027-01-01:

| Season | Players above $0, PPR | Players above $0, superflex | QB share of the superflex list |
| --- | --- | --- | --- |
| 2022 | 0 | 0 | |
| 2023 | 160 | 0 | |
| 2024 | 160 | 0 | |
| 2025 | 160 | 0 | |
| 2026 | 156 | 160 | $588 of $2,002 (PPR list: $112 of $1,997) |

So `phase1.md` was right that ESPN had no such list in past seasons, and is out of date for 2026.

### Price references checked

| Source | What it has | Can we use it? |
| --- | --- | --- |
| ESPN `SUPERFLEX` dollars | 2026, 160 players, $2,000 in total like its other lists | Yes. Same public call, no sign-in, already in use. Undocumented, so it could change |
| FantasyPros "Superflex 2QB" expert ranks (`superflex-`, `half-point-ppr-superflex-` and `ppr-superflex-cheatsheets.php`) | 2026 ranks, last updated 2026-09-10. 2024 and 2025 pages also load | Same site and limits as the ranks we use now: shown with credit (Jeremy, 2026-11-27), robots.txt allows the page, terms allow personal use only. `parseFpEcr` reads it unchanged |
| Draft Sharks superflex values | $200, full PPR; the page states a one-QB lineup | No. Its settings contradict its title, it had moved to in-season numbers by 2027-01-01, and its terms link goes nowhere |
| RealTime Fantasy Sports drafts | Real superflex auctions, 2026 | No. Its terms bar copying or building on its data without written consent |
| Establish The Run two-QB values | $200, 16-man rosters | Not read: the page is behind a bot check |
| Footballguys forum thread | Prices from a few leagues | Not read: it refused the request |
| SportsEthos review, 2025-02-24 | One 14-team, $200 superflex auction, apparently the 2024 season; all but one price shown | Not a test. One room, scoring and lineup not stated, no ESPN superflex list for that season, no terms page found |

That last room is a warning. It spent about $550 of $2,800 on QBs (20%). With the lists below, a 14-team room would put $823 (29%) on
its top 24 QBs. One room with a different season's players can't settle it, but the lists may run high on QBs.

### Proposed rule

**When a league's QB and superflex spots add up to two, read the superflex lists in place of the one-QB lists.**

- Draft site: ESPN's `SUPERFLEX` dollars.
- Consensus: FantasyPros' superflex ranks, turned into dollars on ESPN's superflex list, the way the one-QB ranks are done now.
- Everything after that stays the same. There is no percentage or fitted number in it.
- Our own prices keep their current inputs, so Bid to doesn't move.
- If ESPN's superflex list is empty, as it was through 2025, use the FantasyPros superflex ranks on ESPN's one-QB dollars for both.
- With three or more such spots there is no list. Keep saying the price isn't adjusted.

Rejected: raising QB prices by how much our own values rise. Should sell would then repeat Bid to and stop telling us anything about
the room, and a $1 QB has no meaningful ratio.

What it would do at the start of a 12-team, half PPR draft (player prices are on JEG-2394, not here: no number is quoted in research
until the fix is live and this has been rerun):

- QBs rise a lot, and the best ones end up above our Bid to. RBs at the top barely move. WRs at the top fall.
- One-QB leagues don't change.
- Should sell still adds up to the room's money: $2,250 above the minimums with the new lists, $2,234 today.
- Rooms of 8, 10 and 14 teams move the same way.
- The gap between Should sell and Bid to on middle QBs stays large. Our Bid to puts more on QBs than the lists do. Not looked into here.

### The test, written before any score

**Today there is nothing in our files to test on:** no auction we hold starts two QBs. JEG-2397 is checking Sleeper. Only 2026 auctions
can test the full rule, because ESPN's superflex list starts that year. 2024 and 2025 auctions could test only the fallback.

- **Data:** completed 2026 auctions, 10 or more teams, no keepers, QB and superflex spots adding up to two. At least 10 auctions.
  With fewer, the answer is Unclear whatever the numbers say.
- **Measure:** Should sell before each sale against the price paid, today's lists against the proposed ones. 95% intervals resample whole auctions.
- **Pass, all of these:**
  1. QBs: typical error (RMSE) at least $0.50 lower, and the interval on the squared-error difference below 0.
  2. QBs: average miss within $3. All players: within $1.
  3. RBs, WRs and TEs: RMSE no worse.
  4. Two-QB and superflex leagues each improve on QBs, where there are at least 5 auctions of that kind. A kind with fewer is reported as not tested.
  5. Bid to is the same for every player, and one-QB leagues don't change at all.
- **Fail:** the interval in mark 1 is above 0, or the gain is certainly under $0.50. **Unclear:** the rest.
- The $0.50, $1 and $3 come from the JEG-2353 plan. Mark 1 is easy, since today's QB prices are so low. Mark 2 is the real test, because
  the lists may run high.
- **Limit to report with any result:** we have no copy of ESPN's superflex list from August. The 2027-01-01 copy may not be what drafters saw.

### Decision (Jeremy, 2027-01-01)

Asked whether the card should warn, hide Should sell or stay as it is until this is fixed: "Values should be flexible based on ddf logic and
adjust accordingly", then "Ddf is the value logic for the full suite of tools valuation model, so it's not just for this price". So no
warning and no two-QB special case: one lineup adjustment from the shared value logic. The list swap above stays as a comparison.

### To run it again

`tests/test_draft_two_qb_prices.py` shows the fault on made-up players. Its `FaultToday` tests should fail once this is fixed, and be
replaced then. The top of `tests/draft_two_qb_prices.mjs` has the command for real lists; keep those files out of the repo.

### Lesson

Read the whole response again each season. ESPN added the list we needed, and our parser dropped it without a word.
