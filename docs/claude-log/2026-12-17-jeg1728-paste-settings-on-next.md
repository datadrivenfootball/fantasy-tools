## 2026-12-17 - JEG-1728: a pasted league's settings never end up out of step with its rosters

Contract: editing a league, reading a pasted rosters page must not change the league's settings until Next, so "Keep my
league" leaves them as they were (as #1536 did for picked scoring and #1548/#1549/#1550 for Sleeper and ESPN).

First version (head `336fdce9b`): every paste's settings waited for Next, held only by the read card being on the page.
The 2027-01-01 review found that leaving Add your league without Next, or reloading it first, kept the pasted rosters
without their settings, and League settings then said "We set the team count to 12" for a 10-team paste.

Second version (head `d79a03283`): League settings hid everything about a waiting paste. The re-review reached it by the
site's own links (wordmark, Menu, "Your team" or "League settings"), where "Looks right" saved the new league at the old
settings and deleted the paste's. `setup.html` is in the menu, so it is not reachable only by address.

Third version (head `93619de17`): League settings showed the waiting paste, but the team page still wrote the saved copy
before the wait was over. A returning visitor (league only in the saved copy) could end on the new teams at the old
settings with no way back.

Fourth version (head `808cf7997`): the rule below, but "Paste rosters again" over a waiting league read the old league's settings,
so 10 rosters could be saved at 14 teams. The public engine did not export `reload`, and the caller checked for it first, so
there a dropped league's settings stayed for the next read. The private tests could not see that.

Now, one rule: **at every moment the saved copy and the tab each hold rosters and settings from the same league.**
- With a league already here (editing, or one saved in this browser), a league read on Add your league is this tab's own.
  Its rosters are `ddf:pasted`; all its settings are on the same record (`settingsWait`).
- Both engines use `settingsWait` the way they already use a chat link's league: applied in this tab, never saved. While it
  is there, a settings change is kept on the record (`saveSettings`), so no page can write the saved settings.
- `setup-entry.js` `useWaiting` is the one place that ends the wait. It writes the saved settings and the saved league
  together, or neither. Called by Next on Add your league, Looks right on League settings, and "Replace it". It needs no
  engine. `bridge` and `DDF.viewAs.set` leave the saved league alone until then.
- Keep my league (`ddf:editwas`) puts the tab back; the saved copy never moved.
- A first league (nothing saved, not editing) still applies and saves on read, as on main.
- Same rule for a Sleeper, ESPN or typed league. Main applied their settings on Next only while the read card was showing.
- "Paste my league" in the menu opens this page with no edit. It had the same fault on main and follows the same rule. A
  saved league this tab did not write is still replaced only after "Replace it"; "Keep" leaves it whole.
- No wording changed, no value math touched. `app/public-preview/` is only the look-and-copy reference, so it is unchanged.

### Which league's settings a new read starts from
| How a league is read | Editing, or "Paste my league", while another waits | "Paste rosters again" while it waits |
|---|---|---|
| Paste; team names fixed; Sleeper; a copied or loaded ESPN league; typed | the old league's | the waiting league's |
| The waiting league itself, read again | its own, with any change made since | its own, with any change made since |
| A chat link opened in the tab | brings its own (`site.js`); a setting it leaves out comes from the saved league | same |
| Edit teams (names and players by hand) changes the league in this tab and starts no read | its settings stay | same |

What the league itself shows goes on top: a paste's team count and lineup, and a Sleeper or ESPN league's own settings. "Paste
rosters again" keeps the league's settings instead, as on main. One function decides it (`connect-entry.js` `baseSettings`).

"Edit league" on a league read through "Paste my league" and still waiting edits that one: it is the league in the tab, so a new
read starts from its settings and Keep my league gives it back. Read in the code, no test of its own.

"Keep my current rosters" gives back the waiting league, and Keep my league after that still gives back the old one
(`ddf:editwas` holds both). Start fresh needs nothing from `ddf-wiped` (#2954) here: nothing on this page writes as it closes.

The two engines' exports differ only by `CHARTS` (private) and `PERCEIVED`, `endVisit`, `leagueReady`, `status`,
`tradeAgreement` (public). `tests/test_engine_exports.py` fails when a page uses a name its engine lacks, checked for or not.

### Who writes the four stores, and what each does while a league waits
| Store | Writer | While it waits |
|---|---|---|
| `ddf.v2.workspaces` | `setup-entry.js` `bridge` (team page pick and name, Next, Replace it, Edit teams) | writes nothing, returns `waiting` or `ask` |
| | `setup-entry.js` `useWaiting` | ends the wait: settings and rosters together |
| | `site.js` `DDF.viewAs.set` | changes the tab's record only |
| | `setup-entry.js` `saveName`, `teams-entry.js` and `viewAs`, saved-league branches | not reached: the tab's league is the pasted one |
| `ddf.v2.league-settings` | `ddf-engine.js`, `ddf-engine-public.js` `saveSettings` (Values settings, League settings, a first league's read) | writes `settingsWait` on the record instead |
| | `setup-entry.js` `useWaiting` | ends the wait |
| `ddf:pasted` | `connect-entry.js` read, pick, scoring, clear, Keep my league; `setup-entry.js`; `teams-entry.js`; `settings.html`; `viewAs`; both engines | this tab's league, `settingsWait` kept with it |
| | `site.js` `accept` (a chat link opened in the tab) | replaces the tab's league whole; the saved copy is untouched |
| `ddf:league` | `connect-entry.js` `save` clears it, Keep my league puts it back | the old league as this tab had it |
| | `site.js` `confirmSettings` (Looks right), `DDF.link.update` | the same form's settings; `settingsWait` wins while it is there |
| all | `site.js` Start fresh | clears them all, `ddf:editwas` too |

`app/v2/workspace.js` and `v2.js` write the two saved stores on the test-only v2 shell. They do not know about the wait.

### Verified (check named)
Mac, 2027-01-01, Chromium headless shell. The public build here has one value-grid cell.
- `tests/test_jeg1728_paste_settings_on_next_render.py`, private build: 60 passed. `tests/test_jeg1728_public_render.py`, the same tests on
  the public build and engine: 67 passed. The public file now runs in `preview.yml`'s public build step, which the local gate reads.
- The private run before that one was 59 of 60: one test waited 60 s for the value engine to load on Add your league. Cause not found.
  That test then passed 4 of 4 alone, and 60 loads of the same page took 0.55 s at most, with no page error.
- On `808cf7997`'s sources: 6 of the 11 new tests fail on the private build, and 9 of 67 fail on the public one, with
  `test_the_box_cleared_gives_back_the_saved_league`. A typed league while editing already worked there on the private build.
- `tests/test_engine_exports.py` 1 passed; without the public `reload` export it fails and names `connect-entry.js`.
- After merging main: `test_edit_league` 9, `test_edit_teams` 12, `test_jeg1689_paste_settings_render` 4, `test_waiver_open_spots` 16, `test_entry_espn_load_render` 12, `test_entry_espn_copy_render` 9, `test_entry_sleeper_username_render` 8, `test_jeg2225_roster_click_render` 10, `test_public_build` 34, all passed (`test_public_build` skips one optional comparison).
- Node, 138 passed: `test_paste_settings.js`, `test_entry_league_paste.js`, `test_sleeper_rosters_paste.js`, `test_team_names_paste.js`,
  `test_sleeper_import.js`, `test_unpriced_roster_lines.js`. Workflow and shard guards: 116 passed.

Checks from the fourth version (`808cf7997`), not repeated on this head:
- `tests/test_jeg1728_paste_settings_on_next_render.py`: 49 passed. The table is 18 rows: {same tab, new tab with only the saved
  copy} x {Next, Menu > Your team > Next, Menu > League settings, reload} x {Looks right, Keep my league}, plus close tab from
  both starts. Every row also opens a new tab, which is "come back". It compares rosters, team count, bench, every lineup slot
  and scoring. Skipped: close tab, then Looks right or Keep my league (the paste went with the tab).
- The same file on `93619de17`'s sources: 34 of 49 fail.
- The review's repro, printed step by step. `93619de17` ends on 10 rosters at 14 teams and 5 bench, also after Keep my league
  and in a new tab. Now: 14 rosters, 14 teams, 5 bench.
- Each guard removed on its own makes its test fail: `bridge`, `viewAs.set`, `saveSettings`, Looks right.
- `test_edit_league` 9, `test_edit_teams` 12, `test_jeg1689_paste_settings_render` 4, `test_waiver_open_spots` 16: passed.
- Engine and entry pages: `test_engine_saved_league_pipeline_runs` 1, `test_engine_boot_pipeline_runs` 1,
  `test_public_engine_parity` 5, `test_jeg1389_link_settings_reload_render` 1, `test_league_view_as_render` 6,
  `test_entry_scoring_buttons_render` 5, `test_entry_team_on_card_render` 10, `test_entry_sticky_bar` 3,
  `test_entry_espn_load_render` 12, `test_entry_espn_copy_render` 9, `test_entry_sleeper_username_render` 8,
  `test_jeg2171_settings_wait_render` 13, `test_entry_scripts_parse` 2, `test_jeg1646_optional_roster` 8,
  `test_jeg1632_kdef_slots` 8, `test_entry_pages` 11, `test_sleeper_entry` 4, `test_public_privacy` 106: passed.
- Node, 138 passed: `test_paste_settings.js`, `test_entry_league_paste.js`, `test_sleeper_rosters_paste.js`,
  `test_team_names_paste.js`, `test_sleeper_import.js`, `test_unpriced_roster_lines.js`.
- Public build: `tests/test_public_build.py` 33 passed, 1 skipped (the optional comparison with a base ref). Built with one
  value-grid cell (89 files). A scratch run of three table rows and the other-writers test on that build, with the public engine, passed.

One line changed in `test_entry_espn_load_render`, `test_entry_espn_copy_render` and `test_entry_sleeper_username_render`: after a
read while editing, they required this tab to stay on the old settings, which with the new rosters on screen is the mix the
rule forbids. They now require the saved settings not to move. Their Keep my league check is unchanged. The Sleeper one also
requires the tab to be on the Sleeper league's own settings (Half PPR, 8 teams, one superflex).

Sixth version (2027-01-01, after the full run and the automatic review of `ce5dbe693`):
- Next marks the league's settings as used (`settingsUsed`, `setup-entry.js` useWaiting), and `applyImported` stops there. Before,
  Back to this page as the browser kept it, then Next again, put the platform's settings over the reader's own changes. The
  guard main has for "Paste rosters again" had gone; the mark also covers a plain edit.
- New test `test_back_then_next_again_leaves_the_settings_in_use_alone` (edit and paste again, Sleeper and ESPN): all 4 cases
  fail without the guard and pass with it. The file: 61 passed. That test on the public build (one value-grid cell): passed.
- `tests/node/public_engine_parity_check.cjs` lists `reload`, which the public engine now has. Shard 3 failed on that list.
- `test_public_engine_parity`, `test_engine_exports`, `test_edit_teams`, `test_edit_league`: 27 passed.

### Claimed, not confirmed
- The real browser back-forward cache: the test sends its event by hand, because headless Chromium did not keep the page.
- Full gate on the pushed head: pending. Live site check after merge: pending.

### Related
- JEG-2405: "Edit team names" then read again loses the lineup on all three `paste_defaults` fixtures. Not touched.
- JEG-2406 (a Sleeper or ESPN league loaded while editing loses its settings on leaving or reloading before Next): this PR
  now covers it with the same mark. Still open: a Sleeper or ESPN *first* league reloaded before Next (read in the code, not run).
- No league saved yet: clearing the box after a read leaves that paste's settings saved with no league, as on main (read in
  the code, not run).
