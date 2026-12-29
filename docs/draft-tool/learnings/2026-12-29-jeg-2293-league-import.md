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

- Settings page no-kicker/no-DST: `tests/fixtures/draft_league/espn_settings_paste-real.txt`
  (a real saved ESPN settings page) has both "Team Defense/Special Teams (D/ST)" and
  "Place Kicker (K)" rows, confirming those slots appear explicitly. Testing with an absent
  row is therefore not a realistic shape — `_mergeSlots` applies DEFAULT_SLOTS=1 for missing
  keys. Tests use the row with explicit count 0 instead.
- Tab-format paste: whether the tab-format (`Label\tValue`) is an actual ESPN page export
  is UNVERIFIED — no real tab-format fixture was collected. The tab-format parser exists in
  the code and was tested here via synthetic payloads only.
- Absent row → default (ESPN tab-format only): Sleeper and Yahoo parsers count all positions
  explicitly, so absent position → explicit 0 (not DEFAULT). Only ESPN tab-format paste
  triggers `_mergeSlots` DEFAULT_SLOTS fallback for absent rows.
- Shapes only tested on SYNTHETIC data: all shapes in test_draft_league_shapes.py.
  No live ESPN or Sleeper fetches were made during this work.

## Before/after table (origin/main vs this branch)

Ran `tests/test_draft_league_shapes.py` against origin/main's draft-league.js
(via `git show`, no worktree change) and then against the fixed version.

| Test | Before | After | Root cause fixed |
|------|--------|-------|-----------------|
| `test_tab_paste_8teams_halfppr` | FAIL (teams=0) | PASS | tabPair on norm'd line |
| `test_tab_paste_budget_150` | FAIL (budget=200) | PASS | tabPair on norm'd line |
| `test_tab_paste_superflex_recognized` | FAIL (SUPERFLEX=0) | PASS | _espnSlotName + rosterM |
| `test_tab_paste_superflex_sflex_label` | FAIL (SUPERFLEX=0) | PASS | _espnSlotName |
| `test_espn_paste_absent_k_named_in_missing` | FAIL | PASS | slot-missing in _buildPasteResult |
| `test_espn_paste_absent_dst_named_in_missing` | FAIL | PASS | slot-missing in _buildPasteResult |
| `test_espn_tab_paste_absent_rbs_named_in_missing` | FAIL | PASS | slot-missing in _buildPasteResult |
| All 64 other new shape tests | PASS | PASS | — |
| All 167 existing tests (test_draft_league.py) | PASS | PASS | no regressions |

**Summary: 7 tests failed before fix, 0 after. 71 new shape tests total.**

## Shape matrix coverage (all synthetic)
- ESPN fromEspn: 8/10/12/14 teams, auction/snake, budget $150/$200, standard/PPR,
  6pt TDs, superflex, no-K, no-DST, 3WR, two flex, IR ignored, varied bench 14,
  TE premium via override, older season (synthetic payload), 404 missing season.
- Sleeper fromSleeper: 8/10/12/14 teams, auction/snake, budget $150/$200,
  standard/PPR/half-PPR, 6pt TDs, 2QB, superflex, no-K, no-DST, two flex,
  IR ignored, varied bench 8, TE premium.
- ESPN settings-page paste: 8/10/12/14 teams, standard/PPR/half-PPR, superflex OP,
  superflex SFLEX, no-K (0-count), no-DST (0-count), 6pt TDs, 3WR, two flex,
  IR row ignored.
- ESPN tab-format paste: 8/10 teams, budget $150/$200, half-PPR, superflex OP,
  superflex "Superflex" label, no-K (0-count), no-DST (0-count); absent-row slot
  naming in `missing`.
- Sleeper paste: 8/10/12/14 teams, standard/PPR/half-PPR, budget $150, superflex,
  2QB, no-K, no-DST, two flex, 6pt TDs; absent-slot gives explicit-0 (not default).
- Yahoo paste: 8/10/12/14 teams, standard/PPR/half-PPR, budget $150, superflex,
  2QB, no-K, no-DST, two flex, 6pt TDs; absent-slot gives explicit-0 (not default).
