## 2026-12-02 - Muse site audit fixes (part of JEG-1796: JEG-1802, JEG-1806, JEG-1807)

Contract: review Muse's audit findings on ddf.galleryparkholdings.com (Jeremy, 2026-12-02 voice call: "review those
tickets as they come in determine if they're valid, and then stage them into the site accordingly") and build the
valid ones for staging only. Nothing merged or deployed.

### Verified (check named)
- JEG-1806: one typed team on /connect counted as a kept league in `DDF.leagueMeta.info()`, while setup.html needs
  two teams. `info()` now needs two teams too. `tests/test_muse_audit_fixes.py` (node harness on site.js): 2 fail
  before the fix, 4 pass after. Two typed teams reached /setup on the live site (browser, 2026-12-02).
- JEG-1807: Inspect on Puka Nacua (rank 345) opened nothing on the live site (browser, 2026-12-02). The handler now
  switches the chart to All when the player is outside the range.
- JEG-1802: `check.html` and `trade.html` stubs exist in app/next but were never published (live /check.html is 404).
  They are now in ROOT_FILES; `tests/test_muse_audit_fixes.py` fails before, passes after. A local `make sync` wrote
  dist/check.html and dist/trade.html.

### Claimed, not confirmed
- `tests/test_values_inspect_outside_range_render.py` was skipped here (no Playwright in the cloud session); it must
  pass in CI with Chromium.
- Full `make validate` was not run in this session.
- The 404 page's "main page" link still points at /fantasy-tools/ (broken on the new host); not changed.

### Addendum: JEG-1810 freshness wording
- Jeremy chose A on 2026-12-02 (12:47 UTC): the Source freshness lede now reads "DDF Value averages four trade charts.
  This page shows which of the seven sources have posted this week's data." Verified by
  `tests.test_muse_audit_fixes.FreshnessSaysFourCharts` (fails on the old lede).
- Not changed: the page's meta description ("seven sources behind DDF Value"); it was outside the approved wording.

### Addendum: JEG-1805 Values methodology wording (2026-12-10)
- Jeremy answered "Whatever you recommend" (Dec 10, 6:45 AM CT); the recommendation was both fixes.
- Values "Sources & methodology" panel: the FantasyCalc line now reads "the live market: what people actually pay in trades"
  (was "the live market: live market activity, what people actually pay in trades"), and the 0.0 vs dash rule is a
  two-item legend instead of the tail of one long sentence.
- Verified: `tests.test_muse_audit_fixes.ValuesMethodologyWording` (2 tests fail on the old page, pass on the new);
  `tests.test_launch_qa_surfaces` still passes.
- Not changed: the FantasyCalc series tooltip still says "live market activity"; it is outside the panel he approved.
  The new `vlegend-zero` list uses default list styling; not checked in a browser.

### Addendum: JEG-1812 AI prompt points to a guide page (2026-12-10)
- Jeremy, by voice, 2026-12-10 6:48 AM CT: "Is there a way we can make it so when you tell it to copy that link, it
  copies something short that's just directing the link to an open page that has everything we want the AI to go
  read?"; he answered "Yeah" to building it on staging with a full-prompt fallback.
- New page `ai-instructions.html` beside the site's pages, written by `make sync` (`build_root_pages.write_ai_guide`)
  from connect.html's prompt, with `{{DEFAULT_ROSTER}}` filled from `config/roster.json` in the engine's wording.
- The "Copy AI prompt" button on ai, connect, find, index and values now copies one line:
  "Please read Data Driven Football's guide for AI assistants at <site>/ai-instructions.html and use it to help me with
  my fantasy football league." The address is built from the page the person is on, so staging points to staging.
- Fallback under it: "Chatbot can't open links? Copy the full prompt instead." (button keeps id `copy-prompt`, so the
  existing per-page full/phone prompt logic and the JEG-1649 test are unchanged).
- Verified: `tests.test_muse_audit_fixes.AiCopyPointsToGuidePage` (5 tests; fail or error without the change);
  `node --check app/next/site.js`.
- Claimed, not confirmed: no browser click test (Playwright not installed here); the guide page's look and the
  fallback link's layout inside each AI band are unchecked in a browser; `make validate` not run.
  Verified in a local build (triggered by the render-test harness): dist/ai-instructions.html is written with the noindex tag, and dist/values.html carries the new button.

### Addendum: JEG-1814 a 0.0 player off the active roster (2026-12-10)
- Find a player card: a player whose baked `roster_status` is not `active_roster` gets his status label from the baked
  row (for example "Injured reserve") named beside his team. A player whose DDF Value rounds to 0.0 gets one line in
  place of the "Comparably valued" list: "He has a DDF Value of 0.0 at your league settings, so players valued about the
  same aren't listed." Values themselves are unchanged; `bake_players.py` is not touched.
- Verified: `tests.test_muse_audit_fixes.ZeroValueCardNamesStatus` (2 tests; error without the change);
  `node --check` on values-chart.js and values-search.js.
- Claimed, not confirmed: `tests/test_values_zero_card_render.py` was written but skips here (no Playwright), and skips
  itself if the data holds no 0.0 player off the active roster. The new line's wording is user-visible and goes to Jeremy.

### Addendum: JEG-1809 Values says when its data was updated (2026-12-10)
- Jeremy, 2026-12-10 7:05 AM CT, answered "A": a date like "Data updated Dec 2, 6:23 AM", shown in Central time
  (not the "BUILD <commit>" chip first built on head eb134c32, which this replaces).
- Values' context chips gain "Data updated Mon D, h:mm AM/PM", read from the build tag `make sync` stamps
  (`tv-YYYYMMDD-HHMM-<sha>`), with the full tag as its tooltip. Hidden when the page has no well-formed tag.
- `pipelines/sync_dashboard_artifacts.build_tag()` now stamps HEAD's commit time in US Central
  (`--date=format-local:` with `TZ=America/Chicago`). Before, `--date=format:` used the committer's own clock zone, so a
  CI commit and a Mac commit read differently. Tag format is unchanged; its HHMM for a given commit can change.
  `.github/workflows/live-page-synthetic.yml` computes the expected tag the same way, so it was changed to match.
- Why the values moved in Muse's Dec 2 session: main took automated comparison rebuilds and players.json bakes at
  10:25, 11:03, 11:17 and 12:03 UTC that morning (git log on origin/main), so a rebuild most likely landed between
  her two loads. Not proven from the browser side.
- Verified: `tests.test_muse_audit_fixes.ValuesShowsWhenDataWasUpdated` (2 tests; fail or error without the change,
  including a temp repo whose UTC commit at 12:23 must read 0623).
- Claimed, not confirmed: the chip's look in a browser; the workflow change runs only in CI.

### Addendum: JEG-1815 items 4 and 5 (2026-12-10)
- Item 4. Jeremy, 2026-12-10 7:11 AM CT, answered "A": a trade link that fills only one side names it. It now reads
  "Prefilled: you get Jahmyr Gibbs." where it read "Prefilled: No players for Jahmyr Gibbs."; a link with both sides
  still reads "X for Y" (`build-trade.js` prefillText).
- Item 5, second half (a behaviour bug, no new wording): Add your league has one box for a Sleeper username and an
  ESPN/Yahoo league ID or link. Typing a Sleeper username and then tapping ESPN kept the username in the box and looked it
  up as an ESPN league. A person's own tap on another platform now clears the box, unless it holds a link to that
  platform; a programmatic switch (the page moving a Sleeper-length ID across, or restoring the last visit) keeps it.
- Item 5, first half (the Next button's "Paste your rosters to continue." while Sleeper is chosen): valid, wording, not
  built yet; goes to Jeremy.
- Item 2 (Buy / Sell shows Buy only with no league): the page already shows "Add your league to see which of your
  players to sell." with a button when no league is loaded (`bs-nolg`, present since Dec 1). Not reproduced in code.
- Item 1 (rounding off by 0.01 in three trade-check rows): not checked yet.
- Verified: `tests.test_muse_audit_fixes.OneSidedTradeLinkNamesTheSide` and `.SwitchingPlatformClearsTheBox`
  (each errors without its change).
- Claimed, not confirmed: no browser check of either page here (no Playwright).

## Addendum, 2026-12-11: JEG-1815 Sleeper Next button

Jeremy, 2026-12-11 (answered "A" to the coordinator's question): with Sleeper picked, Add your league's Next says
"Enter your Sleeper username to continue."; ESPN and Yahoo keep "Paste your rosters to continue."

- `app/next/connect.html`: `noLeagueReason()` picks the line from the pressed platform button; a platform tap reruns `upd()`.
- Test: `tests.test_muse_audit_fixes.SleeperNextAsksForTheUsername`.

Verified (check named): `tests.test_muse_audit_fixes` passes, and the new test errors with the page change stashed;
`test_entry_pages`, `test_entry_scripts_parse`, `test_launch_qa_surfaces`, `test_next_preview` pass (1 skip).

Claimed, not confirmed: no browser check (Playwright isn't installed here; `test_jeg1557_mobile_connect` skipped).
`make validate` not run.

## Addendum, 2026-12-11: JEG-1815 trade check rounding

Jeremy, 2026-12-11 (answered "A"): the trade check's result is worked out from the two totals as shown (two
decimals), so it always matches the screen. Before, it came from the unrounded totals and could differ by 0.01.

- `app/next/tradechart.js`: `summarize()` sets `net` from the shown totals (`shown()` = two-decimal value).
- Test: `tests.test_muse_audit_fixes.TradeCheckResultMatchesShownTotals` (errors with the change stashed).

Verified (check named): `tests.test_muse_audit_fixes` passes; `test_build_page_engine_parity`,
`test_entry_scripts_parse`, `test_next_preview` pass (3 skips); `node --check` on tradechart.js.

Claimed, not confirmed: no browser check (no Playwright here). `make validate` not run. Display only: player values
and totals are unchanged; only the shown result can move by up to 0.01.

## Addendum, 2026-12-11: JEG-1802 404 page link, and the Check page decision

Jeremy, 2026-12-11 (answered "A"): Check a trade stays inside Build a Trade, with no separate page. That part of
JEG-1802 is closed.

The 404 page linked "main page" to `/fantasy-tools/`, the GitHub Pages path. `ci/local/deploy-cloudflare.sh`
deploys `dist/` to Cloudflare Pages at the domain root, where that path is broken; `pages.yml` still deploys to
GitHub Pages under `/fantasy-tools/`. The link keeps `/fantasy-tools/` in the HTML (no-script fallback, still pinned by
`test_launch_qa_surfaces`) and a small inline script switches it to `/` when the page isn't under `/fantasy-tools/`.

- Test: `tests.test_muse_audit_fixes.NotFoundPageLinksHomeOnEitherHost` (errors with the change stashed).

Verified (check named): `tests.test_muse_audit_fixes` and `tests.test_launch_qa_surfaces` pass.

Claimed, not confirmed: which host is live wasn't checked (the domain is blocked from this session). No browser check.
`make validate` not run.
