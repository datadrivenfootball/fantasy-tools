# JEG-2400: No rival left — certainty check

**Date:** 2027-01-01  
**Ticket:** JEG-2400  
**PR:** TBD  

## What was built

A "No rival left" line on the auction player card. It shows only when no other team has both an open roster slot and the money to outbid you. The winning price shown is the richest such rival's max bid (tie goes to first bidder), or $1 when no rival can bid at all.

## Counting any slot, not just fits

The backtest (JEG-2372) found two misses where a player went to a team with only a kicker or defense slot left. The engine's `canRoster(t, pos)` check excludes these teams (K/DST slots don't fit a RB, so `needFactor` = 0). Counting any open slot via `openCount(t.open) > 0` — regardless of position — fixes the backtest misses. The condition is stricter, so the line shows less often, but it is correct when it does show.

## Tie rule

The existing rivals picture shows "No rival can go past your $X" when no rival's max bid exceeds the buyLimit (strictly greater). This page already treats ties as belonging to the first bidder. The winning price for "No rival left" equals the richest able rival's max bid, not that value plus one.

## Implementation notes

- Pure function `noRivalLeft` is in `draft-engine.js` (exported), tested under Node with no browser needed.
- HTML helper `noRivalLeftHtml` is in `draft-app.js`, small and self-contained.
- The line is suppressed whenever `winningPrice > buyLimit`, which prevents contradicting the rivals display (any rival that would push P above buyLimit already appears in rivalsHtml as "past $buyLimit").
- TEXTS key `no-rival-left` added to `draft-card.js` for the (i) panel.
