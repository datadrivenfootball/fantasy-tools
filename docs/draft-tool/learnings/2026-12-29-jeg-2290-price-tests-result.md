# JEG-2290: the board mockup's price rules on real auction sales

Rules and pass marks were fixed first in the [plan](2026-12-29-jeg-2290-price-tests-plan.md) (commit f22023774). Two auctions decide:
USO 2025 and USO 2026, one league, 318 sales of QB, RB, WR and TE. A 2026 keeper league (118 sales; 83 of all 168 buyers are unknown and were dealt at
random 20 times) is a second look. Intervals are 95%, by buying team. Two drafts cannot show how rooms differ.

| Rule | Verdict | The number that decides it |
| --- | --- | --- |
| A "Should sell" | **Improve** | $2.63 too high on average (2.05 to 3.24); the plan allowed $1. It is no worse than the simple average |
| B Four need classes | **Show "open spot" only** | Open buys 1.45 times as often as the rest (1.26 to 1.68). The four classes predict worse than that one question |
| C "Open at" | **Improve** | 13% of players sold below it (9.8 to 16.6); the plan allowed 10%. Average overpay $0.39 |
| C "Floor" | **Improve** (unclear) | 62% of players sold under consensus. Their edge was $0.9 (-3.5 to 5.6) |
| D "No rival left" | **Improve** (too few) | Right on 92% of 13 players; the plan asked for 20. They sold $4.26 under similar players (2.31 to 5.98) |
| D "1 rival left" | **Improve** (too few) | 4 players |
| E Squeeze | **Drop** | Fired 0 times in 3,397 team-by-player chances, 24 team drafts |
| F bench 0.6 | **Replace** with "what he adds" | Error up $0.04 (-0.01 to 0.12); allowed $0.25 |
| F blend 0.5 | **Replace**, after A is fixed | Lower of the two prices: error down $1.21 (0.98 to 1.46) |
| F bench 0.5 (ours) | Not settled by prices | Bench-only buys started 0.59 times as often as players bought to start |

## A. Expected sale price

Error (RMSE) / bias in dollars. All use the engine's live inflation, as the board does.

| | USO 2025 | USO 2026 | Keeper league |
| --- | --- | --- | --- |
| Engine clearing | 7.51 / +2.62 | 5.97 / +2.64 | 6.54 / +1.98 |
| Average of the two | 7.60 / +2.74 | 6.24 / +3.04 | 6.83 / +2.44 |
| Consensus | 6.41 / +2.06 | 7.12 / +2.92 | 8.27 / +2.59 |
| Draft site | 9.37 / +3.42 | 7.23 / +3.17 | 6.99 / +2.29 |

By price paid, the engine is $9.94 high at $30+ (57 sales), $2.41 at $10-29 (75), $0.58 at $2-9 (117) and $0.30 at $1 (69). With ESPN as
the draft site, as the live board has today, USO 2026 is 5.49 / +2.09. In the 2022 league (76 sales, no order), the workbook's own
values missed by 13.45 and ESPN's by 16.60.

**Cause, found after scoring.** Live inflation overshoots. Stars sell under their pre-draft price, the engine spreads the unspent money over the
players left, and the factor climbs: in USO 2025, consensus prices are raised 26% after 48 sales and 76% after 96. The money really goes to players priced
at $1 who sell for more. The same prices held at their draft-start level do better in all three rooms:

| Engine clearing | USO 2025 | USO 2026 | Keeper league |
| --- | --- | --- | --- |
| Live inflation (today) | 7.51 / +2.62 | 5.97 / +2.64 | 6.54 / +1.98 |
| No live inflation | 5.46 / 0.00 | 4.31 / +0.12 | 5.46 / -0.09 |

The gap is $1.87 (1.31 to 2.52). This was not in the plan, so it is a lead, not a pass. The Floor, "Open at" and the signals in D all
read the same inflated prices. Whether our own limit has the same fault was not tested.

## B. Who buys

Times each class bought against an even chance among teams with the slot and the money (309 sales; left out: 7 that broke the roster rule, see Limits, and 2 with one possible buyer).

| | Set | Thin bench | Better than a starter | Open |
| --- | --- | --- | --- | --- |
| Lift | 0.78 (0.58-1.01) | 0.89 (0.73-1.06) | 0.69 (0.42-0.96) | 1.17 (1.10-1.26) |
| Buys | 51 | 50 | 16 | 192 |
| Against set | | 1.15 (0.75-1.76) | 0.89 (0.47-1.52) | 1.50 (1.12-2.08) |
| Players priced $5+ | 0.49 | 0.95 | 0.69 | 1.10 |
| Keeper league | 0.87 | 1.03 | 0.72 | 1.15 |

- **The split loses** to "has an open starting spot" on the other auction, both ways (log loss +0.022 and +0.011; +0.016 pooled, 0.000 to 0.032). Same with money added.
- **Need does not show up as a higher price.** Players bought to start sold $4.64 under the average price, because that group holds the stars.
- **Adding flex to the solid cutoff** predicts slightly better (-0.007, -0.013 to 0.000) but still loses to the simple rule.
- "Set" teams buying half as often at $5+ (7 against 14.3 expected) is a hint worth a test with more drafts. "Better than a starter" has only 16 buys.

## C. Open at, and the floor

- **Open at:** 179 players. Overpaid 13.5% and 12.6% by auction, keeper league 10.9%. It opens at 67% of the final price on average.
  Opening $1 under the lower price without looking at rivals would have overpaid on 49.5%, so the rival check does most of the work.
- **Floor:** 55% and 68% of players sold under it, by $7.49 on average. Those players were also worth $10.10 less over the season than
  others at the same consensus price (5.30 to 15.28), so most of the discount was earned. The edge by auction was -$4.30 and +$4.79. This sample had
  good odds of seeing only an edge of about $6.50 (the plan guessed $4). "Too cheap to let go" would show on most players, which is too often to be useful.

## D. Rivals left

"No rival left" was right for 7 players in 2025 (86%) and 6 in 2026 (100%). The miss was a team outside the "wants him" list buying
anyway. The keeper league gives about 2 players and swings with the dealt buyers. The discount clears $0 in both auctions ($4.72 and $3.74).

## E. Squeeze

Chances left after each condition (USO 2025, then USO 2026): every seat 1,698 / 1,699; limit of $1 or more 1,236 / 1,325; price above our limit 782 / 934; a rival can pay
past it 780 / 934; **exactly one can: 0 / 3**; the rest stop at or under it 0 / 1; we could use him 0 / 1; money covers the plan 0 / 0.

By the time only one rival has the money, prices are at or below our limit. In the keeper league it fired 0.7 times a draft. In the one dealt draft where the sale showed
the result, we were stuck, at a cost of $7.36 of roster value, bench included. There was no case of money drained to weigh against it.

## F. The percentages

| Stand-in | USO 2025 | USO 2026 | Pooled | Keeper league |
| --- | --- | --- | --- | --- |
| Bench: full price if he helps, $1 if set | +0.06 | +0.09 | +0.08 (-0.01 to 0.19) | +0.26, so unclear |
| **Bench: what he adds** | +0.04 | +0.06 | +0.04 (-0.01 to 0.12) | +0.17 |
| Bench: best percentage from the other auction (0.45, 0.55) | 0.00 | 0.00 | 0.00 | |
| Blend: draft site alone | +1.75 | +1.10 | +1.46 (1.18 to 1.76) | +0.17 |
| Blend: consensus alone | -1.21 | +0.19 | -0.55 (-0.88 to -0.23) | +1.32, so unclear |
| **Blend: lower of the two** | -1.40 | -1.00 | -1.21 (-1.46 to -0.98) | -0.53 |

Change in error against today's percentages; below 0 is better.

- **The lower price wins mostly by cancelling the inflation error.** Without live inflation its gain is $0.20 (-0.02 to 0.45), it runs $1.20 low, and it
  is $0.37 worse in the keeper league. Fix inflation first, then judge the blend again.
- **The bench rule barely matters to the price:** it moved 33 of 318 sales by more than $0.50. On the 80 sales where no team had an open
  spot, error was 1.85 today and 1.68 with "what he adds". Its chances come from missed games, not from these sales.
- **Our own bench share (0.5):** rooms paid 0.76 of the average price for bench-only buys (43 sales, 0.57 to 0.95). Those players started 0.59 times as often as
  starters (RB 0.44, WR 0.58; TE 0.85 on 9 and QB 1.12 on 13 are too few). No pickups were allowed, which flatters the bench. The season judge in JEG-2288 is the right test.

## Limits

- **Assumed:** 2025 consensus is draft position on ESPN's 2026 dollar curve; ours in 2025 has no Vegas lines; Yahoo's 2025 dollars were saved before that draft.
- **Seven sales broke the board's roster rule:** teams with only kicker and defense spots left bought another RB or WR. The board says they can't.
- 83 keeper-league sales have no buyer in our files. No auction here has superflex.
- These sales have now been used. A new rule tested on them is a backtest on seen data and must say so.

## Better tests, all on past drafts

1. **Inflation (first).** Fix the plan before running: a version that prices the $1 players at what they really cost, and "no live inflation", against today's.
   Judge on drafts not used here, then on these three.
2. **More drafts.** Earlier USO seasons and the keeper league's own draft page have order, buyer and price. Four more drafts would put about 40 players in "No
   rival left" and narrow the interval on "set" against "thin" by about 40%.
3. **Floor:** same drafts, scored against what similar players went on to be worth, once prices stop running high.

Run it: `tools/draft_price_extract.py`, `tools/draft_price_prep.mjs`, then `tools/draft_price_tests.mjs` (`replay`, `score`, `after`). Inputs are private and stay in
`data/private/jeg2290/`. Tests: `tests/test_draft_price_rules.mjs`.
