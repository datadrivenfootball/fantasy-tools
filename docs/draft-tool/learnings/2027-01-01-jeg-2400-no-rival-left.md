# JEG-2400: No rival left — certainty check

**Date:** 2027-01-01  
**Ticket:** JEG-2400  
**PR:** 2965  

## What was built

A "No rival left" line on the auction player card. It shows only when no other team has both an open roster slot and the money to outbid you. The price shown is $1 above the richest such rival's max bid, or $1 when no rival can bid at all.

## Counting any slot, not just fits

The backtest (JEG-2372) found two misses where a player went to a team with only a kicker or defense slot left. The engine's `canRoster(t, pos)` check excludes these teams (K/DST slots don't fit a RB, so `needFactor` = 0). Counting any open slot via `openCount(t.open) > 0` — regardless of position — fixes the backtest misses. The condition is stricter, so the line shows less often, but it is correct when it does show.

## Price rule

The winning price = richest able rival's max bid + minBid ($1 default). A rival can bid his full max bid before we do, so we must exceed it by the minimum step to be certain we win. This matches the Endgame (i): "Open $1 above the best of them." When no able rival exists, the price = minBid.

## How often it shows

Simulated 12-team drafts, 10 each way, one league shape (made-up rivals):

- **Spending normally,** bidding to Bid to on every player: 10 players in 10 drafts, about one a draft, at $1 to $6.
- **Holding all our money back:** about 30 a draft, most of them at $1 to $4.

So it is rare by design. In every case no other team with an open spot could reach the price.
An early count of 44 was wrong: our seat bid only on players it nominated, so it was rich too often.

## Implementation notes

- Pure function `noRivalLeft` is in `draft-engine.js` (exported), tested under Node with no browser needed.
- HTML helper `noRivalLeftHtml` is in `draft-app.js`, small and self-contained.
- The line is suppressed whenever `winningPrice > buyLimit`, which prevents contradicting the rivals display (any rival that would push P above buyLimit already appears in rivalsHtml as "past $buyLimit").
- TEXTS key `no-rival-left` added to `draft-card.js` for the (i) panel.
