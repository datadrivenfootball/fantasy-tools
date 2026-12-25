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

## Room price vs cheapRoom

The engine returns both `row.clearing` (the room clearing price, always present
when rivals exist) and `row.cheapRoom` (clearing when walk-away >= clearing +
targetMargin, else null). Show `row.clearing` as the "Room price" column value.
When `row.cheapRoom != null`, mark the price (bold + title) so the user knows
the room is cheap enough to target. Do not show a separate "Cheap rm" column —
the marking on the existing price cell is enough.

## Phone badge pattern for wide-column features

When wide columns are hidden on mobile (`@media(max-width:700px){.wide{display:none}}`),
add a companion element in the always-visible name cell, shown only at <=700 px
via `.opp-phone-flags { display:none } @media(max-width:700px){.opp-phone-flags{display:inline}}`.
This ensures screen readers hear the info on mobile (from the name cell) and on
desktop (from the wide column) without duplication: `display:none` removes from
the accessibility tree on both sides.

## Nominations render test: flag-off scope

`test_draft_nominations_render.test_flag_off_is_byte_identical` guards that the
nominations flag does not accidentally modify the board when off. It should only
include flags that are truly no-ops for the board HTML. Remove any new flag from
its loop the moment that flag adds visible board elements.
