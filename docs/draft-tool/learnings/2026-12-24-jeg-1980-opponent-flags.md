# JEG-1980 / JEG-2127: Opponent flags on the board

**Date:** 2026-12-24

## Board flag wiring pattern

`draft-app.js` has an established pattern for Phase 2 features behind a flag:

1. `featureOn()` — checks `app.flags && app.flags.isOn('name')`.
2. `featureData()` — calls `C.engineState` + engine function with `{tiers, tendencyFor}`.
3. `app.feature = featureOn() ? featureData() : null` in `recompute()`.
4. HTML generation guards on `featureOn()` so the output is byte-identical when off.
5. Table columns that are only shown with the flag use class `wide` (hidden at ≤700 px).

The `opponents` flag wires `E().opponentBoard(es, opts)` where `opts.tendencyFor`
is set from room heat when past auctions are loaded (JEG-1940). With no auctions
the output is unchanged.

## `betaFromLink` and trailing punctuation (JEG-2127)

The fragment regex `[^&]*` stops at `&` only, so a URL-ending period like
`...&beta=snake.` is captured literally. `decodeLink` avoids this with
`[^A-Za-z0-9_-]*$` in its regex. The same `replace(/[^A-Za-z0-9_-]+$/, "")` on
the decoded fragment value fixes `betaFromLink`. The query-part path (`[^&#]*`)
already excludes trailing punctuation by stopping at both `#` and `&`.

## Column count in the board table

The "No players match" row uses a dynamic `colspan` matching the actual number of
`<th>` elements. Use a variable (`var cols = featureOn() ? 12 : 10`) rather than
a hardcoded literal so the empty-state row stays in sync.
