# JEG-2311: hold the room's prices for the whole draft

Date: 2026-12-31. Jeremy picked option A on the ticket.

Consensus, Draft site and Should sell no longer rise or fall with the money left. They keep the multiplier the draft
opened with, keepers counted. This is version B of
[the test](../draft-tool/learnings/2026-12-29-jeg-2311-inflation-result.md): typical miss $6.78 to $4.94, bias +$2.63 to
+$0.11, on 318 sales already seen.

- `draft-engine.js` `boardCache` takes `state.heldFactors`; `draft-core.js` `heldFactors` computes it (one cached entry).
- Bid to, Ours and the inflation card's main number are unchanged. Tests check every one of our fields is identical.
- Also moves: rivals' limits, the opponent flags, room heat and nominations, because they read these prices.
- Simulators and backtests build their own state, so they keep live inflation.
- The mock auction test's rivals now bid with live inflation explicitly. Rivals who bid our held forecast left 7% of
  their money unspent, which real rooms do not do.
- Explainers and one nomination sentence no longer say these prices follow the money left.

Next: test starting prices that are not stretched from a 10-team list, under a new plan.
