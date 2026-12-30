## 2026-12-26 - JEG-1867 waiver pickups leave kickers and defenses out by default; Jump to waivers

Jeremy, 2026-12-05: "Don't start waiver recommendations with trading out defenses and kickers, but you can have a toggle to
include them noting we aren't evaluating their value yet. ... We should also have a button so the page just scrolls to the
waivers." 2026-12-17: "Rebuild from main (Recommended)". Built from main at 7d4fcfccc; #2655 and the December branch were
read for reference only.

### What main did
- find.html and waivers.html never suggested adding a kicker or defense. They did suggest dropping one: with a spare defense
  on a full roster in a saved league, all pickups read "You drop Bears D/ST" (it is worth 0, so it wins the tie). The one
  kicker and one defense a league starts were never the drop. Right after a paste they were not either, because a paste keeps
  those lines apart, so the same league gave other drops on the next visit.

### What changed
- find.html and waivers.html: an "Include kickers and defenses" box, off by default, with a note. Off: the drop is the best
  valued player to drop. On: a spare kicker or defense can be the drop, right after a paste too.
- find.html: a "Jump to waivers" button under the page's first line. It turns the Waiver pickups box back on if it is off,
  opens the section, scrolls to it below the sticky header and puts the focus on its heading. It is hidden with no league or
  no team, when there is no section. If the first or a running search has yet to draw its trades above the section, the page
  goes there once more when it has, unless the reader has clicked, scrolled or moved the focus since.
- `app/v2/waivers.js`: a kicker or defense on IR or taxi no longer counts towards the league's slots, so the active one beside
  him is not "spare". Main offered him as the drop too.
- Values and trades are unchanged. `docs/engineering-notes.md` has the rule.

### Review of d2fcf5eff, corrected
- The jump kept hold of the page until a wheel, touch or key, so a later box or resize pulled it back (450 to 4535 px). The
  hold is gone; see the button above.
- With the box on, one active kicker or defense and one on IR: the active one was the drop on every pickup.
- The "only players you could drop" note promised pickups. It now ends "to include them."

### Verified (check named)
- `tests/test_waiver_kdef_toggle.py` (10 tests, Chromium): all pass. Before the fix, 7 of the first 8 failed on main's build,
  on the K/DEF drop or on the missing box or button. The four tests for the review's points failed on d2fcf5eff.
  On `dist-public` 9 of 10 pass; the drift check looks for unminified source.
- Pass on this head: waivers math, views, status, mutation specificity, render, paste render and one screen; open spots; gain
  basis; find result boxes, waiver alternative and throw-in; K/DEF slots; team opportunity render and `ddf_opportunity`;
  public build and privacy; shard layout.
- Fail on this head and on main's build with the same messages: `test_find_engine_parity` (1, trades only; no pickup differs
  in 12 settings), `test_waivers_view_render` (1), `test_public_copy_no_vorp` (1).
- Run on d2fcf5eff only. Same failures as main's build: `test_injury_flag_render` (1), `test_find_natural_fit2_render` (2),
  `test_jeg1393_r7_wording` (1). Pass: chart links, min-charts (2), team engine parity, skip to trades, mobile connect, root
  pages.
- One-off, Chromium, main's build against this branch in 18 leagues (the test leagues, a spare defense saved and pasted, and a
  second kicker or defense on IR on each of the 12 rosters): every trade found is the same, with its gains and its waiver
  comparison, and so is every word of Team's best move. Unrounded, Team's best pickup changes on 3 of the 12 rosters with both
  on IR, by under 0.01 (5.062 to 5.054 at most), because the drop is now a valued player.
- One-off: if Team followed the rule too, its gain in that league, for each of the 12 rosters plus a spare defense, would
  change on one of them, 12.50 to 12.47.

### Found, not changed
- JEG-2237: with a kicker or defense as the drop, "Add to my team" on waivers.html says he goes to Waivers but keeps him
  (`ddf-league.js applyMoves` skips unpriced players), and "Evaluate pickup" opens Build a Trade with another drop chosen.
  Main does both by default; now it takes the box.
- `app/public-preview` is a separate copy and was left alone. The public site itself (`dist-public`) is built from `app/next`
  and has the change.

### Claimed, not confirmed
- The full gate was not run. `test_find_held_chart` and `test_public_site_render` skipped here.
- Safari and a real phone were not tried; 375 and 390 px are Chromium at that width.
