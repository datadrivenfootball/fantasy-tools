# League Import Shape Matrix — JEG-2293
_2026-12-29_

## Bugs found and fixed (draft-league.js)

### 1. `_espnSlotName` mapped "Superflex" to FLEX (not SUPERFLEX)
`/flex/i` caught "superflex" before any superflex check existed.
Added `super\s*flex|offensive\s+player` case before the flex check.
Affects: tab-format ESPN paste with "Superflex" or "Offensive Player (OP)" slots.

### 2. `_parseEspnPaste` tabPair used normalized line (tabs already removed)
`norm()` converts `\t` to spaces before `tabPair` split on `\t`. Result: tabPair
always returned null, so teams count and auction budget were never parsed from
tab-format pastes.
Fix: call `tabPair(lines[i])` on the raw line, not `norm(lines[i])`.
Also updated `kv2` in the rosterM third-path fallback.

### 3. "Offensive Player" and "Superflex" absent from rosterM regexes
Added both labels to all three rosterM patterns in `_parseEspnPaste`.

## Test design notes

- Settings page no-kicker/no-DST: a real ESPN page always shows ALL slot rows
  (even with 0 count). Testing with an absent row is not a real shape —
  `_mergeSlots` applies DEFAULT_SLOTS=1 for missing keys. Tests now use the
  row with explicit count 0.
- Tab-format no-kicker/no-DST: same behavior as above — absent row → default.
  Tests updated to include the row with count 0.
- Shapes only tested on SYNTHETIC data: all shapes in test_draft_league_shapes.py.
  No live ESPN or Sleeper fetches were made during this work.

## Shape matrix coverage (all synthetic)
- ESPN fromEspn: 8/10/12/14 teams, auction/snake, budget $150/$200, standard/PPR,
  6pt TDs, superflex, no-K, no-DST, 3WR, two flex, IR ignored, varied bench 14,
  TE premium via override.
- Sleeper fromSleeper: 8/10/12/14 teams, auction/snake, budget $150/$200,
  standard/PPR/half-PPR, 6pt TDs, 2QB, superflex, no-K, no-DST, two flex,
  IR ignored, varied bench 8, TE premium.
- ESPN settings-page paste: 8/12 teams, standard/PPR, superflex OP, superflex
  SFLEX, no-K (0-count), no-DST (0-count), 6pt TDs.
- ESPN tab-format paste: 8 teams half-PPR, budget $150, superflex OP, superflex
  "Superflex" label, no-K (0-count), no-DST (0-count).
- Sleeper paste: 8/10/12/14 teams, standard/PPR/half-PPR, budget $150, superflex,
  2QB, no-K, no-DST, two flex, 6pt TDs.
- Yahoo paste: 8/10/12/14 teams, standard/PPR/half-PPR, budget $150, superflex,
  2QB, no-K, no-DST, two flex, 6pt TDs.
