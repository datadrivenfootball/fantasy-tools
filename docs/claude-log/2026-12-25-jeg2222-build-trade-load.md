# JEG-2222 and JEG-2223: Build a Trade while the values load, and rows that show although they are hidden

**Branch:** `claude/jeg-2222-build-trade-load` (cut from #2829's `5187ae8f3`) · **Date:** 2026-12-25

## JEG-2222: Build a Trade

**Cause.** `render()` decides which parts of the page show, and it first runs when the values are in. Until then the page is
the bare HTML, with every part showing, also the three cards that ask for a league and "Add my roster". The page also started on
`DDF.engine.ready` only, so values that came after the message never started it.

- `build.html`: those four parts are hidden from the start. `build-trade.js` shows them to a reader without a league as soon as
  that is known (`DDF.leagueMeta.info()`, after a chat link is read), so that reader's page is as it was.
- The message for a reader with a league is #2829's "The values did not load. Reload the page to try again."; without a league
  it is still "The value engine did not load. …".
- After the message the page waits for `DDF.engine.arrived` and `DDF.league.arrived`, then starts as usual and takes it away.
- The four mode buttons threw an error before the values were in. The choice was already kept in the address and used at the
  start; now the button shows it too, and nothing throws.

## JEG-2223: hidden rows

**Cause.** The browser hides `[hidden]` with its own weak `display:none`, so any rule of ours that sets `display` wins:
`.team-page .next-step{display:flex}` on Team, `.row{display:flex}` on Pick players. Pages had added about 30 `X[hidden]` rules
one at a time; these two were missed.

- `styles.css`, which every live page loads: `[hidden]{display:none!important}` (Draft's stylesheet has the same rule). Two
  exceptions stay, on purpose: the slides on Add your league keep their height, and Find's filters are always open.
- **What disappears:** Team, the lower "Back / Next: pick players" row; Pick players, "My team · 0 players we can trade" with
  "Include everyone". Both only without players: no league, or values that did not load. Back and Next stay in the bar below.
- **Nothing else visible does.** Every live page of the private build was opened with and without a league, with the values
  in and not, at 1280 and 375. While the test modules below ran on the old and the new code, every page they opened, private or
  public, was watched for elements that are marked hidden and have a box: old, only these two rows; new, none.
- Pick players: "Include everyone" before the first draw is still possible (the row shows while the page loads). It switched
  Next off without a reason and also forgot the players the reader held. With no players it now does nothing.

## Tests

- New: `test_jeg2222_build_trade_load_render` (6, private build; registry shard 3) and two tests in `test_public_site_render`
  (public build). They wait for the page's state, not for a time. More checks in `test_jeg2211_team_values_fail_render`: both
  rows, and "Include everyone" before the first draw and after a failed load.
- `test_waivers_one_screen::test_guard_fails_on_drift` broke the site on purpose by hiding a footer link with the attribute
  alone, which did not hide it. Now it does, so the test takes both ways of hiding away. The guard itself is unchanged.

## Verified (check named)

- On #2829's pages the new checks fail: a reader with a league is asked for it (private and public), late values never start
  Build a Trade, the mode buttons throw, both rows show, "Include everyone" drops the held players.
- 94 modules on today's data: every one that names a changed file, plus the page tests that `styles.css` can reach. Seven fail,
  the same seven as on `5187ae8f3`: `test_build_lineup_card_render`, `test_injury_flag_render`, `test_jeg1393_r7_wording`,
  `test_find_natural_fit2_render`, `test_values_chart_your_stars_render`, `test_week_selector_render`, `test_platform_spellings`.
- On the gate's pinned snapshot: the new tests, `test_public_site_render`, `test_waivers_one_screen` and the first six of those
  seven pass. `test_platform_spellings` (no browser, a data file against its rebuild) fails there too.
- Late values give Build a Trade the same content as a normal load, with a saved league, a pasted one and none.
- Looked at before and after, 1280 and 375 px: Build a Trade, Team, Pick players.

## Claimed, not confirmed

- `test_live_page_synthetic` skips on this machine. The full gate was not run.

After review: `watch()` in the new test reloaded while the first load was still running, which hung at random (5 of 8 runs for the reviewer). It now waits for that load. Smaller findings are in JEG-2224.
