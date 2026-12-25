# JEG-2211: a reader with a league is not told to add one when the values do not load

**Branch:** `claude/jeg-2211-team-load-error` · **PR:** #2829 · **Date:** 2026-12-25

## What changed

- **Team, Pick players, Pick trading partners** (`app/next/`): when `DDF.league.ready` rejects, a reader who has a league reads
  "The values did not load. Reload the page to try again.", also as the reason on the Next button. Without a league each page
  says what it said before.
- "Has a league" is `DDF.leagueMeta.info()`, the site's one rule: a chat link, a pasted league or a saved one.
- The pages now draw on `DDF.league.arrived` (JEG-2205), so values that come after the message replace it. `render()` clears
  the message and Team's switched-off action bar.
- On the public build, Pick players and Partners already say it in their `[data-ddf-values-state]` line, so the add-a-league
  line is only taken away. On Team that line is inside the hidden section, so Team shows its own note.
- Partners: the waivers box no longer saves an empty skipped list while there are no teams to show.

## Decisions

- **`app/public-preview/` is not changed.** The sync step builds it and the live site serves it, unlinked, at /public-preview/. Its
  data is in its scripts, so it cannot hang, and its league file has no `arrived`: the first version of this PR left Team
  blank there when the engine failed.
- Wording: "did not load", as Find, Waivers and League settings have it. Values says "could not load"; not changed here.

## Other pages, same state (engine never ready, saved league)

- **Build a Trade: wrong advice**, during the wait too (JEG-2222).
- Waivers and Find say that the values did not load. Edit teams reads the saved league and shows it. Draft does not use the
  site's engine or league; League tendencies is a part of Draft, not a page.
- Two rows that the script hides still show on Team and Pick players, as on main (JEG-2223).

## During the wait

Neither message shows before the last request for the data has been given up. Until then Team is blank under the header, Pick
players shows "0 players we can trade" and Partners an empty list, all as before.

@@VERIFIED@@
