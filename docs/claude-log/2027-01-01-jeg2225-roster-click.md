## 2027-01-01 - JEG-2225: Build a Trade remembers "Add to my roster"

Contract: without a league, "Add to my roster" said that real names were not found while there were no values to look them up in.
Jeremy, 2026-12-29: "A: Remember the click". Keep the click, add the players when the values come; after a failed load show the
page's own "did not load" message there. No new wording. Branch `claude/jeg-2225-roster-click`.

`app/next/build-trade.js`, with JEG-2224's `EARLY` (what the reader did before the values came) and its failure message:

- **Click during the wait.** The click is kept (`EARLY.roster`) and the page switches to Any players, Add from waivers, where the
  roster is. When the values come, the players are added by the code of a normal click, with its message. The focus moves as
  after a normal click, but only when it is still in the panel.
- **Two clicks, or an edit.** The click is remembered once and the box is read when the values come: no duplicates, the newest
  text wins. An emptied box adds nothing.
- **Failed load.** The message shows under the button and the text stays. Values that come after all are added. The message says
  to reload, and a reload empties the box, so the text and the click are kept over a reload (this tab only, `ddf:heldroster`). Any
  other visit to the page drops them.
- **A league comes, or the reader goes to Trade with a team or My league.** Nothing is added; the text stays in the box. Coming back to
  Add from waivers before the values are in counts as not having left. Folding the panel does not take the click back.
- **Values loaded.** The code is the same, moved into `addToRoster`.

Not changed: after a success the panel folds itself, so its message is in the folded part. That was so before.

### The same control elsewhere

- "Add these players" on this page reads names the same way, but its part is hidden until the values are in.
- Waivers (`waivers-page.js`, `#paste-add`) does not have this fault: it reads names from its own table and keeps a name that it does
  not know.
- Connect's boxes and the public-preview copy (`app/public-preview/`, the older wireframe) were read, not run. The copy has the old code.

