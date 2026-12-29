# JEG-2311: plan to test a better live inflation

**Status:** written 2026-12-29, before any new candidate was scored. Results go in a separate file; this one changes only by dated amendment.

**Question:** the expected sale price runs $2.63 high on real auctions. Which price math fixes it, and does our own Bid to share the fault?
No page or price changes here.

## 1. Data: all of it has been seen

- USO 2025 and USO 2026 (318 sales of QB, RB, WR, TE) decide. The 2026 keeper league (118 sales, unknown buyers dealt 20 times) is a second look.
  JEG-2290 already scored them, and I have used them for the diagnosis below. **This is a backtest on seen data.**
- **No other auction with order, buyer and price exists in our files.** I looked through the repo, its saved Yahoo and ESPN pulls, and Jeremy's
  Drive. Eight draft workbooks there hold the same USO 2026 and keeper sales, the 80 unordered 2022 sales JEG-2290 used, or no sales.

**Already known when this was written:** today's error (6.78 pooled) and no live inflation (4.94), and the diagnosis. Not known: any score for C, D or E.

## 2. Diagnosis (done first, on the same sales)

Average dollars too high, engine clearing price:

| Priced before the draft at | Sales | Starting price | Live inflation | Total |
| --- | --- | --- | --- | --- |
| $30+ | 60 | +6.23 | +4.36 | +10.60 |
| $10-29 | 54 | -0.12 | +5.40 | +5.28 |
| $2-9 | 99 | -2.40 | +2.26 | -0.14 |
| $1 | 105 | -0.89 | +0.22 | -0.67 |
| All | 318 | +0.11 | +2.52 | +2.63 |

- **Two faults.** Overall it is nearly all live inflation. For stars, the starting price is the larger part.
- **Starting price.** ESPN's list is for 10 teams ($1,977 in total). The engine stretches it to 12 teams by raising every price above $1 by 21%.
  Yahoo's averages get the same 21-23%. The two extra teams' money lands mostly on stars. As published, the same prices miss stars by -3 to -5
  (consensus) and -1 to -2 (Yahoo), and are $1-4 low on everyone else.
- **Live inflation.** Stars then sell under those prices. The unspent money goes back out in proportion to price, so the next expensive player
  gets most of it. In the rooms it went to $1-9 players, a few dollars each.

## 3. Candidates

"Money left" is what teams still have beyond $1 for each open spot. "Spots" are open spots that are not K or DEF.

| | Live rule | Where it comes from |
| --- | --- | --- |
| A | Today: every price above $1 times (money left / value left) | reference |
| B | No live inflation: the first sale's multiplier, held (keepers still count) | JEG-2290's lead |
| C | As A, but first set aside what $1 players and K/DEF really cost, and price $1 players there | that cost from the **other** auction, never its own |
| D | B's price plus the same dollars for each open spot, so prices still add up to the money left | money and open spots |
| E | As D, starting from the prices **as published**, not stretched | the same, plus the published lists |

- **Why D.** An unspent dollar belongs to a team that must fill a spot. Nothing says it goes to the priciest player left. Nothing is fitted.
  If money is short, prices fall by equal dollars, never below $1.
- **Why E.** It treats two extra teams the way D treats unspent money: as more spots and more money, not dearer stars. No fitting either.
- C's one number per auction is the average paid above $1 for players the source prices at $1 or not at all, and for K/DEF. Fitted on one
  auction, scored on the other. The keeper league uses both.

## 4. Measure and pass marks

Error is RMSE in dollars, and bias, of the clearing price against the price paid, for an observer. Intervals are 95%, resampling buying teams within
each auction (2,000 draws). Need, bench share and blend stay as they are today, so only the inflation differs.

**Pass (all):** pooled RMSE at least $0.50 under A, with the interval on the squared-error difference below 0; lower than A in each auction; bias within $1
pooled and in each auction; the keeper league no worse than A.
**Fail:** the interval on squared error is above 0, or the RMSE gain is certainly under $0.50. **Unclear:** the rest.

**Choosing among passers:** the simplest (B, then D, C, E) unless a later one beats it with the squared-error interval below 0.

Reported, not deciding: error by stage, price band and position; USO 2026 with ESPN as the draft site, as the live board has it; how far each
candidate's prices are from the money really left; and whether the amount D adds, or A multiplies, lines up with what players sold for (1 = fully right, 0 = no use).

## 5. How a win would be used

One change in `inflation()` and `inflatedPrice()` for the consensus and draft-site maps (E also in the call to `rescaleDollars`).

- **It reaches:** "Should sell", consensus and draft site now, the rivals' estimated limits, nomination plays, "Open at", the Floor and the push floor.
- **It does not reach Bid to.** That uses our own prices and our own money, and changes only if Jeremy says so.
- High-risk tier: Codex review, engine tests, then a live check.

## 6. Bid to, judged on season points

**Tools:** JEG-2288's simulator and season judge, unchanged. Only our bid's inflation differs. Nominations stay the engine's.

| Arm | Our price now |
| --- | --- |
| Today | our price times our own money factor |
| Held | our price, no live change |
| Per spot | our price plus (our money left per open spot minus value left per open spot) |

C and E don't apply: our prices fill every spot above $1, and they are not stretched from a 10-team list.

**The rivals matter, because the simulated ones bid with today's inflation,** the thing in doubt. So first, before any arm is compared: run 100 drafts with
today's Bid to and rivals priced by A, B and D. Compare how far sales land from starting prices, by price band and fifth of the draft, with USO 2026 (ESPN as
the site). The closest (smallest squared gap, weighted by USO sales) is the main room. The other two are checks.

- **Seeds 231101 and 231102,** never used. Values wrong: 300 drafts a seed. Values right: 150 a seed. Five real seasons: 100 drafts each.
  The other two rooms: 100 a seed, values wrong. Ten scored seasons a draft in the made-up worlds, one waiver claim a week.
- **Bid to has the fault (pass):** an arm beats today by at least 1.0 point a week, over 2 SE and above 0 on both seeds; is not below 0 by over 2 SE with values right;
  averages 0 or better over the real seasons; and keeps its sign in the other two rooms.
- **No fault worth fixing:** the gain plus 2 SE is under 1.0. **Unclear:** the rest. 1.0 is JEG-2288's bar.
- **Limits known now:** five seasons can only catch a large loss, and the made-up worlds met 7 of 10 realism targets.

## Amendment 1 (2026-12-29, after the section 4 scores, before these two)

The scores for A to E are in. Pass marks do not move. Two additions, neither of which can change a section 4 verdict:

1. **What makes E work.** Score its parts alone: published prices with nothing added; those plus the opening dollars per spot, then held.
2. **The starting-price fault on a room of another size.** The 2022 league has 14 teams, so its ESPN list is stretched by 50%. Its 80 sales have no
   order, so only starting prices can be scored: stretched, against published plus the same dollars per spot. JEG-2290 scored the stretched version
   there (RMSE 16.60); the published version is unscored. **Supports E** if squared error is lower with the interval, by buying team, below 0.
   The workbook marks no keepers, but the league's name suggests it has some, and only the dearer sales were typed in.
