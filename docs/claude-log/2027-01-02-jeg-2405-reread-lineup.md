# JEG-2405: reading a paste again after editing team names keeps the lineup

Date: 2027-01-02  
Branch: claude/jeg-2405-reread-lineup

## Root cause (Verified)

`DDF.leaguePaste.readWithNames` routes through `byNames` → `extractPlayers`.
When `TradeValueKDef` is loaded, `extractPlayers` adds **two** entries for a
single kicker slot:

1. A name entry — from the kicker's name matched against the `kickers` list.
2. A position-indicator entry — from the format-specific line that follows
   the name ("BUF K" for ESPN, "Ari - K" for Yahoo, "K - ARI" for Sleeper).

Both entries land in `unmatched` with `pos = "K"`. The `team()` filter in
`league-paste.js` was supposed to deduplicate them, but it had two gaps:

**Gap 1 — team mismatch (ESPN):** The kicker's `TradeValueKDef` team is the
player's real NFL team ("PIT" for Chris Boswell). The position-indicator line
carries a different team from the ESPN format line ("BUF K"). The old filter
kept an all-caps entry only when another named (lowercase) entry had the same
team. The teams differed, so both were kept.

**Gap 2 — mixed-case indicator (Yahoo):** Yahoo's line is "Ari - K". It
contains lowercase letters, so it passed the `named()` check (has lowercase →
treat as a real name) and was kept alongside the actual kicker name.

With both entries present, `counts[i].count` exceeded `per[i].labels` and
`inferSettings` returned "no-labels" for all positions. The lineup settings
detected on the first read were lost.

## Fix (Verified)

Added `isInd(u)` — a regex test for 2-3-letter team codes followed or preceded
by a position abbreviation — and a per-team absorption algorithm:

- **DEF**: an indicator is redundant only when a named defense of the **same
  team** was read. Different team = different defense, keep it.
- **K phase 1**: each named kicker absorbs its own same-team indicator.
- **K phase 2**: leftover named kickers each absorb one leftover indicator (any
  team). This handles the ESPN Boswell/"BUF K" case and kickers who changed
  teams.
- **One named kicker + one different-team indicator, nothing else**: treated as
  the same kicker (phase 2 absorption). The unsettled identity is noted here.
- **Indicators beyond the number of named kickers/defenses**: kept (they
  represent extra roster slots or a genuinely different team).

The regex uses `{2,3}` not `{2,4}` to avoid matching 4-letter defense mascot
names ("Jets", "Rams").

The comment in the code says "first or second read" — the filter runs on both
`read()` and `readWithNames()`, so the comment should not say "second read only".

Both fixes applied to `app/next/league-paste.js` and
`app/public-preview/league-paste.js`.

## Earlier broken commit (7c276cf5f) — Verified

The first fix attempt used `!list.some(o => !isInd(o))` to find "real names"
for an indicator. Two regressions:

1. **Wrong: any-team removal.** It removed a position indicator once ANY named
   entry of that position existed, regardless of team. "DET D/ST" was dropped
   when "Jets D/ST" (different team) was present. This would corrupt roster
   counts (JEG-1844, JEG-2197).
2. **Wrong: all-caps non-indicator loosened.** The last branch dropped the
   `o.team === u.team` guard, keeping all-caps entries when they should still
   be gated by same-team match.
3. **Slot label collision.** The `list.some(!isInd)` check included slot labels
   ("K", "DEF") which are `!isInd` — this caused indicators to be dropped even
   when no real player name existed (triggered in the taxi-slot scenario where
   the strategy switches to `names:blocks`).

All three are fixed in the absorption algorithm.

## Files changed

- `app/next/league-paste.js` — `team()` function: full absorption algorithm
  replacing the old `list.some` guard; comment updated to remove "second read".
- `app/public-preview/league-paste.js` — same absorption logic; all-caps
  non-indicator behavior left as main had it (drop if no lowercase).
- `tests/test_jeg2405_reread_lineup.js` — expanded test:
  - Unchanged names: 3 fixtures (original case)
  - Edited first team name: 3 fixtures — matches non-edited teams by name
  - Two defenses, one all-caps "DET D/ST": both kept (would fail on 7c276cf5f)
  - Two kickers with own indicators + third: third kept
  - Public-preview: 6 cases (unchanged names + edited name, 3 fixtures)
- `tests/registry/jeg2405_reread_lineup.txt` — shard 1 registration.

## Checks run (Verified)

| Test | Result |
|------|--------|
| `test_jeg2405_reread_lineup.js` (14 cases) | 14 passed |
| `test_paste_settings.js` (25 cases) | 25 passed |
| `test_entry_league_paste.js` (45 cases) | 45 passed |
| `test_kdef_paste_matching.js` (22 cases) | 22 passed |
| `test_sleeper_rosters_paste.js` (8 cases) | 8 passed |
| `test_rosterparse_defense_names.js` (14 cases) | 14 passed |
| `test_espn_import.js` (6 cases) | 6 passed |
| `test_sleeper_import.js` (10 cases) | 10 passed |
| `test_unpriced_roster_lines.js` (10 cases) | 10 passed |
| `test_team_names_paste.js` (40 cases) | 40 passed |
| `test_jeg1689_paste_settings_render.py` (browser, 4 cases) | 4 passed |

## Not checked

- No other browser tests were run (not in scope per task limits).
