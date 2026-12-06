# Handoff: Data Driven Football (fantasy-tools)

Read this first if you are taking over this project (Codex, Claude, Muse or a
successor PM). `AGENTS.md` (every repo rule) and `CLAUDE.md` (Claude Code
specifics) still apply and win on conflict about repo process; this file adds
the live state, Jeremy's requirements and what only lived in chat. GitHub and
Linear hold the state, never a chat thread.

Maintained by the Claude lead session at Jeremy's request (2026-10-27 CT):
"Please maintain a takeover handoff in GitHub so Codex can continue this
project if your usage runs out." Update it before any large or risky change
and after each milestone; commit and push it with the relevant code.

Who reviews and merges is set by `AGENTS.md`, not by this file: independent
Claude or Codex reviews count at any risk level (Jeremy, 2026-11-01), Claude
sessions own merges, and while Claude is out the acting successor (PSpice or
Muse) merges under decision 11. Older lines below that say "Codex is out" or
"Codex reviews and merges" are history.

**If Claude usage has run out:** follow `docs/chatgpt-switch.md`. It lists every
active project, what stops with Claude, and the paste-ready prints for PSpice
and each Codex session.

---

## State on 2026-12-06 (read before the dated entries)

The dated entries under "Resume here" stop at 2026-11-25 and are history; the
live state is Linear and GitHub. Read it with:

- Linear, team Jegabee: In Progress first, then Todo. Most claimed tickets
  still carry the retired `owner:claude` label; treat it as `claude`.
- Open PRs: `gh pr list --repo datadrivenfootball/fantasy-tools --state open`.
  The repo moved from `jb-barrel-droid`; git still redirects, `gh api` does not.

Workstreams open on 2026-12-06 (ticket ids only; read each ticket for state):

- Week rollover: Week 13 hold JEG-1779; main data gate JEG-1777; hidden
  value-model test failures JEG-1791.
- Bug batch from Jeremy's Mac bug threads: JEG-1759 to JEG-1765, JEG-1862,
  JEG-1863, JEG-1864, JEG-1867, JEG-1869; flaky render tests JEG-1836,
  JEG-1840, JEG-1848, JEG-1756; finder rollover JEG-1849.
- DDF login and signed-in features: JEG-1738, JEG-1736, JEG-1744, JEG-1685.
- Draft tool: JEG-1850, JEG-1745, JEG-1838, JEG-1667 (waits on Jeremy).
- Public source-neutral site: JEG-1730. Custom domain: JEG-1748.

## Resume here

### FantasyPros Week 12 ingest failed closed on an empty heading (JEG-1700, Claude, 2026-11-25 UTC): PR #1538

- `trade-chart-ingest` (fantasypros) failed four times on 2026-11-24 (18:10 to 21:10 UTC):
  `position tables found: ['RB', 'WR', 'TE']`. The Week 12 page has an empty `<h3>` between the QB heading and the
  QB table (outline printed by dry run 45539703581), and any heading reset the parser's position, so the QB table
  was skipped. The site kept FantasyPros on Week 11.
- Fix: an empty heading keeps the position (a heading with text still resets it); a table opens only on a real
  `<table>` tag; one section walker for `parse_tables` and `parse_superflex`; a failed parse prints the page outline.
  Fail-closed QB/RB/WR/TE check unchanged. Jeremy, 2026-11-25 03:25 UTC: "Don't wait for me, don't wait for 6 am.
  Fix it" (merge after Codex review and CI).
- After merge: run `trade-chart-ingest` mode=write source=fantasypros, then the chain, then check the live site.

### Week 12 held by the overall-scale floor (JEG-1700, Claude, 2026-11-25 UTC): merged (#1530)

- Every main chain run from 2026-11-23 06:44 UTC failed closed on one data-gate test,
  `test_static_export.test_top_indexed_values_preserve_high_overall_scale` (min chart top >= 38). The low chart is
  USA Today: its Nov 17 board is unchanged (top native 81, total 4710) and is indexed by one factor to ESPN's pie over
  its players, which fell 2242.7 -> 2175.4 -> 2127.4 -> 2080.8, so its top went 38.6 -> 35.8. Not the CBS ROS hold
  (cbsros was held 2026-11-23 12:48 to 2026-11-24 00:04 UTC, while this test was already failing).
- Fix on branch `claude/project-thread-n8nb42`: test-only. The 38 floor now applies to anchor-scale charts (ESPN,
  CBS ROS, Razzball); one-factor charts must reproduce their top as top native x factor, and their scale stays
  pinned exactly by `test_published_indexed_is_one_factor_on_the_anchor_pie`. Max >= 68 unchanged. No value change.
- Next: green CI, branch proof of the chain, independent review, Jeremy's yes, merge. Later data-gate tests never ran
  on the held candidate, so the branch proof is what shows nothing else stands behind this one.

### Week 10 held by the view-invariants count (JEG-1614, Claude, 2026-11-10 UTC): PR up, urgent

- Every main chain run from 2026-11-10 03:25 UTC failed closed; the site kept the 01:13 UTC build (all Week 9).
  From 15:05 UTC the one blocker was `tests.test_view_invariants` counting CBS and Razzball (still Week 9, left
  out of the Week 10 view by JEG-1176 design) as missing. Fix on branch `claude/JEG-1614-view-invariants-lagging`
  reads them in their own week view (`tests/_week_view.py`); test-only, no value change.
- Next: independent `review-high-risk` review (it changes a gate assertion's count), green CI, Jeremy's yes, merge.
  The next hourly chain run then publishes Week 10. Evidence: `docs/claude-log/2026-11-10-jeg1614-view-invariants-lagging.md`.
- Public site is https://datadrivenfootball.github.io/fantasy-tools/ (the repo moved to the
  `datadrivenfootball` org; the jb-barrel-droid Pages URL returns 404).

### JEG-1128 seat-tier docs (Claude, 2026-10-31 UTC): PR #1075, waiting on the merge gate

- Branch `claude/JEG-1128-seat-tiers-docs`. Docs and a pin test only (VP-7.3 "tiers follow seats",
  `tests/test_tiers_follow_seats.py`); no value, tier, zone or Drop change. After the release merge of pinned main
  09fb625d (JEG-1465), VP-7.3 was rechecked again: it now covers fractional seats (JEG-1335: tiers use the heaviest
  allocation's counts on the blended values) and the example and 12-combo counts are re-run on 2026-10-31 data.
  Sweep in `docs/claude-log/2026-10-29-jeg-1128-seat-tiers.md`.
- `app/values-explainer/reviewed.json` is left as main has it (its hashes are already stale on main; the re-mark
  belongs with the explainer fixes, JEG-1395/JEG-1396).
- Next: exact-head CI green, then the merge gate merges.

### PR #1236 main integration (JEG-1366, Codex Bridge, 2026-10-31)

- Jeremy authorized a normal main-to-PR merge, focused checks and push when clear. PR stays ready;
  no main merge, deploy, Supabase write or Linear status change in this job.
- Remote branch `claude/JEG-1366`; fresh local branch `codex/JEG-1366-main-merge` in
  `fantasy-tools-worktrees/jeg-1366-main-merge`. Merge parents: PR `1c830350`, main `c7ab7562`.
- Cancelled Claude session left unpushed merge `dcd12435`, 19 generated tracked modifications in its merge
  worktree and 59 staged data refreshes in its old-head worktree. Patches and generated files archived under
  `/tmp/jeg1366-cancelled-state-archive`; those changes discarded and both stale worktrees removed.
  The old local merge branch is retained for recovery only; never use it as the PR push source.
- Only textual conflict: this handoff; both lanes retained. The three value implementations auto-merge;
  2QB reweighting runs inside each whole-seat allocation before fractional blending. Main's changes remain.
- **Approved numbers DO move.** On current 2026 week-8/ROS inputs, 12-team QB shares are Standard 43.7607%,
  Half PPR 40.7900%, PPR 36.7921% (approved: 38.4386%, 38.4355%, 36.0203%). Allen Standard 91.3 -> 101.3;
  Burrow Half PPR 63.5 -> 67.0; Gibbs PPR 60.7 -> 58.7. Original inputs plus seat_sigma=0 reproduce all nine
  approved tables exactly at 0.1-point precision; fractional seats and refreshed inputs explain the movement.
- Focused math: 113 unique tests pass across the completed runs. An initial run had two setup errors from
  missing Playwright Chromium 1208; affected Node checks passed using verified sync-produced assets without
  re-running the browser explainer. Expanded 2QB parity covers all 3 scorings x 10/12/14 teams; 1QB and SF
  are unchanged by the 2QB rule at all 3 scorings. Rank guard: 0 inversions. No heavy validate/render/sweep.
- Independent normal-CDF/binomial/group-budget arithmetic gives Allen Standard 101.282388, Burrow Half PPR
  67.010993, Gibbs PPR 58.656006 (12 teams, pie 2688). No value formula changed in this integration.
- Full evidence and 1,306 named rounded value changes:
  `docs/claude-log/2026-10-31-jeg1366-main-merge.md` and its linked CSV. Reproducer:
  `tools/jeg1366_before_after.py`. Next: Claude high-risk delta review and exact-head CI before any main merge;
  Jeremy must see the new values. Explainer reviewed.json stays unsigned; browser build is unverified here.

### 2QB leagues price the QB share from their own replacement level (JEG-1366, Claude, 2026-10-30 UTC)

- Branch `claude/JEG-1366`. Value math (`review-high-risk`), Jeremy's pick A at 23:36 UTC on the before/after
  posted to JEG-1366. In a league with 2+ QB slots and no superflex slot the QB groups of the DDF weights are the
  mean over the included projections (points above the league's own 2-QB waiver line); RB/WR/TE keep their
  relative shares (methodology VP-4.3a). Same change in `value-model.js`, `value_reference.py` and the spec
  reference. get-values runs the site's `value-model.js`, so the connector follows the next Pages deploy; no edge
  code changed. 1-QB and superflex settings move 0 values. 12-team: top 24 QBs +17 to +22%, RB/WR/TE -8 to -10%.
- Independent review PASS on 566ba1cb (receipt on #1236). Its five non-blocking findings are fixed on the next head:
  engine/reference tests for the fixed bench-share path, the recomputed bench share and the superflex input
  (the edge runner gained `--bench-share-override` and `--dump-weights`), the spec `run_week` wiring, the
  methodology figures, and the mcp `superflex` explanation (`supabase/functions/mcp/tools.ts`, live only after
  the mcp redeploy in the JEG-1400 bundle, which needs Jeremy's yes).
- Next: delta review of the new head, ready for review, green CI, then the merge gate merges (Jeremy approved build
  and merge). No deploy from this branch. This is the original pre-fractional-seat approval; see the integration update above for changed numbers and remaining review.
- Evidence: `docs/claude-log/2026-10-30-jeg1366-2qb-native-share.md`, `tests/test_jeg1366_two_qb_native_share.py`.

### Fractional flex and bench seats (JEG-1335, Claude, 2026-10-31 UTC): built, not merged

- Branch `claude/JEG-1335-fractional-seats`. Jeremy's option A on JEG-1333 (2026-10-30 23:41 UTC, "Letter A."):
  fractional flex everywhere, fractional bench only with no league loaded, sigma 0.75 PPG (`seat_sigma`; 0 is the
  old hard rule). Python reference, spec reference and engine (value-model.js) all run once per whole allocation of
  the seat mix and weight-average (methodology VP-2.2 g). Engine equals Python on 30 live settings (1e-13).
- Tests: `test_fractional_seats_stability` (test-core shard 2; no other player moves more than 1.0 on a 1 PPG
  fringe change; hard rule fails it), `test_fractional_seats_engine`, `test_fractional_seats_worked_example`. The
  worked example fixture is pinned to `seat_sigma: 0`; its new `variant_fractional_seats` block pins 0.75.
- Value change: merge needs Jeremy's OK by PR number after the before/after (JEG-1333's table is this build's:
  the reference reproduces the prototype exactly); deploying get-values and mcp needs a separate yes.
- Review fix (2026-10-31): each source's per-player records now blend too (0 where a player is off the work list,
  slices restated at the blended rate, moved/unpaid budgets blended), so the page's fixed-pie guard holds; before,
  it threw and CI's settings render timed out. `test_fractional_seats_pie` (test-unit-modules) covers it.
- Rank guard fix (2026-10-31): Indexed is native x the blended factor for every player a chart prices, so it
  keeps the chart's order (CI's rank guard failed at 14 settings). DDF values unchanged; only low-end Indexed
  entries move. Also in `test_fractional_seats_pie`.
- Math inspector fix (2026-10-31): value above waivers is restated at the blended display factor, so
  vorp x factor = display VORP again (the inspector's rebuild); row values unchanged.
- Engine run time per setting about 6x (0.06 s to 0.35 s). Chromium checks (value_check, rank guard, sweep,
  values-explainer) run in CI or on the Mac.
- CI: test-core now has five shards. Shard 1 passed its 30-minute job limit under the seat mix (seeded hold build
  774s, desktop menu render 570s), so the desktop menu render, view invariants and the suites after them run as
  `test-core-shard-5`; preview.yml and pages.yml list shards 1 to 5. Jeremy said A to merging #1242 once green.

### JEG-1176 pre-transition check (Codex Bridge, 2026-10-30)

- Branch `claude/JEG-1176`, base `168aba93`. Test-only additions: explicit shared
  week 8 -> 9 vectors at 0/49/50/51/100%, unknown inputs in the denominator,
  and per-source publication/week provenance. No engine, default or calendar changes.
  New vector completeness test fails on base 168aba93 (5 missing cases), passes
  with the vectors. Jeremy authorized this Bridge job Oct 30; the old Codex pause above
  does not apply. Independent Claude review remains required.
- Read-only live check: chain run `2026-10-30T20:27:48.388544+00:00` green;
  CBS, CBS ROS, ESPN, FantasyCalc, FantasyPros, Razzball and USA Today all serve week 8.
  Their chain dates agree with fixture week_state dates; all 12 settings default to 8
  (Standard/Half PPR/PPR x 8/10/12/14 teams). Season is honestly 2026.
- Gaps: history entries use `week` and `week_evidence`/`pulled_at`, not explicit
  `served_week`/`published_at`. Projection entries have content dates only. FantasyCalc
  served index points to a superseded week-8 fingerprint, different from the ordinary
  week-8 snapshot; public assets/history/superseded/week-8.json returns 404 (the store
  intentionally does not serve that directory). Cannot independently equate its current
  publication date/natives to the ordinary snapshot. Do not call this provenance complete.
- Targeted combined run: 101 tests, 4 failures and 2 errors. Failures: weekly-input
  freshness-rule source assertion expects `one_week_behind`; producer golden bytes differ
  in three tests. Errors: get-values wrapper and history module setup call sync, which
  needs missing Playwright chromium_headless_shell-1208. Sync generated files were
  discarded. No heavy suite, browser installation, dispatch or publishing performed.
  Mixed/corrupted/carry-forward browser sentinels exist in WeekTransitionSentinelTest,
  but were not executed successfully here. CI must run them; do not infer a pass.
- Standalone shared-vector/provenance/calendar module passes (11 tests). Direct
  get_values_week_check.mjs against committed dist fails at line 137: expected week
  views [8, 7], got [7]. The missing build prevents claiming a current-build connector
  pass; investigate fixture/hold eligibility in CI. MCP tool week check passed in the
  combined run.
- Nov 3-4 acceptance (later job): GET live modules/comparison-chain-status.json,
  assets/comparison-sources-data.json, assets/history/index.json and week-8/week-9.json
  under https://jb-barrel-droid.github.io/fantasy-tools/. Record build/run times and each
  source's week, date, fingerprint and populated values before/after. Check every scoring
  and league-size setting: >50% eligible league-specific DDF sources on 9 selects 9;
  ties/unknowns select 8. Inspect both week views: lagging sources absent from week 9,
  moved sources use saved week-8 values when viewing 8. Check site and connector agree,
  weekly input horizon remains separate from ROS, no relabelled/carried values, and chain
  publication recovers from conflicts without manual repair (JEG-1206). Read CI evidence
  for mixed-source success and corrupted-source failure. Nov 3 flip is 05:00 UTC
  (midnight New York, after DST); use injected clocks for replay. No manual dispatch or
  repair is acceptance evidence. JEG-1176 stays open until observed Nov 3-4 acceptance.


### JEG-1376 unmatched names in the connector (Claude, 2026-10-30 UTC): PR up, not deployed

- Branch `claude/JEG-1376`. #1200 (JEG-1124) already stopped compare_trade and read_state from scoring an
  unmatched name as 0: compare_trade refuses with closest names, read_state gives that list no total.
  This PR adds `tests/node/mcp_unmatched_check.mjs` (the ticket's "Gibbs" vs "Hubbard, Zzyzx Notaplayer"
  under standard, half PPR and PPR; fails on 6f3010b, the commit before #1200) and makes read_state's
  "Could not match" line list each name's closest players, like compare_trade. No value math change.
- Independent review: approve; its findings fixed in a second commit (closest names reuse the first match
  and stop after 5 misspelled names, key-only misses get none, ambiguous names list every fit).
  A pasted state of 160 junk names already takes about 5.4 s of matching on main (5.9 s here); not
  addressed in this PR.
- Goes live only with the next mcp deploy, which needs Jeremy's yes. #1219 also edits `mcp/tools.ts`
  (runTool, not readState); no overlap expected.

### Waivers mutation offline classes on every PR (JEG-1373, Claude, 2026-10-30 UTC)

- Branch `claude/JEG-1373`. New workflow `.github/workflows/waivers-mutation-offline.yml` runs the three offline
  classes of `tests/test_waivers_mutation_specificity.py` (Classifier, Anchor, Fixture; JEG-1279, #1144) on every PR,
  with the Playwright package but no browser. Non-blocking: its own check, not a `needs` of `preview`, not in test-core
  (unchanged). It goes red on a broken mutation check; nothing swallows the failure. Guard:
  `tests/test_waivers_mutation_offline_workflow.py` (also in test-unit-modules). The Chromium class still runs nightly.
- Next: independent review and green CI, then the merge gate merges. No settings change: it stays non-required.

### get-values VP-1.2 pairing (JEG-1385, Claude, 2026-10-30 UTC): live

- Merged as #1220 (main 374dc8f7) on its reviewed head with green checks, on Jeremy's 19:33 UTC yes
  ("A", "Yes, send it"). Deployed from that main at about 20:15 UTC: get-values v12 and mcp v18 (were v11
  and v17). It shipped every edge change merged since v11/v17, not only JEG-1029: also JEG-1225 (#1124),
  JEG-1365 2QB (#1216), JEG-1387/1388 (#1214), JEG-1344 (#1210), JEG-1125 (#1033) and smaller connector fixes
  (list in `docs/claude-log/2026-10-30-jeg-1385-deploy.md`).
- Live check passed: the connector's get_values at ppr/12, half_ppr/10 SF and standard/14 gives the same
  values as before the deploy (every source is paired today), find_trades answers, the edge drift check
  on main exited 0 (deployed tool list and get-values charts match main), and the function logs show only
  200/202 responses. Not called directly: risers_fallers and audit_values (the cloud connector's tool
  list predates the deploy).
- mcp v18's `names.ts` holds the accent-stripping regex range as literal combining characters, not
  `\u0300-\u036f` escapes: same behaviour, different bytes. The next mcp deploy from main fixes it.
- Evidence and the before/after: `docs/claude-log/2026-10-30-jeg-1385-get-values-pairing.md`; risk row
  GAP-ENDPOINT-UNPAIRED-SOURCE; sentinels `tests/fixtures/get_values_pairing_sentinels.json`.

### JEG-1344 get-values log lines (Claude, 2026-10-30 UTC)

- PR #1210, branch `claude/project-thread-ni7hqu`, stacked on #1124 (JEG-1225), whose branch already carries the
  main merge `2027b305`. Merge #1124 first, then #1210.
- Adds `get_values.compute` and `get_values.rate_limited` JSON log lines; no limiter, cache or value change. Jeremy
  picked A (Oct 30 17:36 UTC): deploy `get-values` from main once #1124 and #1210 are merged and green, then check
  the Supabase function logs for both lines and that a sample request's values are unchanged.
- Deployed 2026-10-30 with JEG-1385 (get-values v12, main 374dc8f7); a `get_values.compute` line shows in the
  function logs and ppr/12 values were unchanged.

### players.active refresh, dry-run test (JEG-1362 child of JEG-1354, Claude, 2026-10-30 UTC)

- Fix commit is on `claude/project-thread-h3wq1f`, stacked on #1187's branch `claude/project-thread-ri695e` (the cloud
  session could push only to its own branch). Its PR targets that branch; once merged there, #1187 needs a delta
  review only. `main()` now has tests for dry run, `--write` and the 75% guard. No production write: the write still
  waits on Jeremy's yes and on the live dry-run counts JEG-1354 asks for. Log:
  `docs/claude-log/2026-10-30-players-active-dry-run-test.md`.

### JEG-1125 one shared "even" band, option A (Claude, 2026-10-30 UTC)

- Branch `fe/jeg-1125-even-threshold`, PR #1033. Jeremy picked A on
  2026-10-29 9:11 PM CT and said yes to building it on 2026-10-30: one even
  band, max(1 point, 3% of the average side), for Compare's verdict, Compare's
  Deal read and Find a trade. THIN_MARGIN (5%) is a separate confidence rule and
  stays. Value math: he sees a before/after (`ddf/jeg-1125-before-after.md` in
  the Duet project files, summary on the ticket) and approves before any merge.
  Do not merge or mark #1033 ready without his yes on that before/after.
- State: Jeremy said ship A (2026-10-30 18:52Z, "A"). #1033 marked ready;
  Standard, Half PPR and PPR before/after in
  `docs/claude-log/2026-10-30-jeg-1125-before-after.md` (no surprise), log in
  `docs/claude-log/2026-10-30-jeg-1125-option-a.md`. Independent review
  done (one connector min_rival_edge bug, fixed in `7694bb7`).
  Merged as #1033 (a750ca07). Its find-trades.ts went live in the JEG-1385 mcp deploy (v18, main
  374dc8f7, 2026-10-30); Jeremy was told it shipped with that deploy.

### Source isolation on current main (JEG-1203, JEG-1204, part of JEG-1201; Claude, 2026-10-30 UTC)

- Branch `claude/project-thread-n1r1o8` carries #1050 (with #1051's held-source
  matrix) and the workflow half of #1070 onto main, without #1070's JEG-1206
  and JEG-1215 parts (main has them). It supersedes #1050, #1051 and #1070;
  closing those needs Jeremy's OK.
- A red validate now isolates one attributed source, reruns the full gate
  once and publishes only after confirm; anything else stays red as before.
- #1064 (JEG-1180, JEG-1200) merges cleanly with main b3eb8d97 and passes
  test-core except the Playwright-only week-history transition test.
- Sleeper identity refresh is green again after #1209 (run 41098267164,
  base pulled 2026-10-30 17:22 UTC); players.json picks it up at the next bake.
- JEG-1205 (#1052) stays on hold for Jeremy.

### JEG-1389 bench switch and lost league settings (correction to #1105; Claude, 2026-10-30 UTC)

- Branch `claude/JEG-1389`, draft PR. Fixes the "Use league rosters" switch not redrawing player lines (`app/v2/league.js`;
  test `tests/test_jeg1389_switch_redraw_render.py`).
- The live standard-bench gap was league settings lost on reload: settings from a league import or share link were
  applied but not saved, so a reload priced at PPR / 2 WR / 7 bench. No value math is wrong. Jeremy picked A
  (2026-10-30): an import or share link now saves them as the settings form does (`app/v2/v2.js` applyLinkLeague
  `{save: true}`, called from `league.js`; test `tests/test_jeg1389_link_settings_reload_render.py`). Evidence and the
  six-player before/after: `docs/claude-log/2026-10-30-jeg1389-bench-switch.md`.
- Local render tests pin a CBS hold (`_built_dist`, JEG-881): local DDF numbers are not live numbers.

### JEG-1249 corrections on #1105 (Claude, 2026-10-29 UTC)

- Same branch `claude/JEG-1188-two-level-bench`, PR #1105; includes #1108 (JEG-1241) at `dc10602d` by merge. An independent Claude reviewer does delta reviews; Jeremy approves the merge by PR number (it changes value math).
- ddf replacement is a player priced by identity in each source; market depth counts held players only; JEG-1241
  provenance wired into workspace.js / league.js, every reason fails closed; league-priced trades don't open in Compare.
- Jeremy, 2026-10-29: pastes are read as whole rosters (`coverage_unproven` doesn't block); a page that left its bench
  out still does. A "Use league rosters" switch is grayed out until the league qualifies, on once it does, and saved
  when switched off (which also brings back Open in Compare). Error-checking design is a separate decision for him.
- 2026-10-29 review fixes (JEG-1249 fb70682d): the local sync build from 9de97320 (21 generated app/dist paths) is
  backed out to main; main merged normally (league.js keeps #1138's Buy/Sell copy plus #1105's sellBlock).
  2026-10-30: main (#1077 squash 2458aeb7) merged in; the band sits at the line row W in all three
  implementations, byte-identical to d07f6527. Jeremy said yes to the USO table (2026-10-30 13:02 UTC, "A");
  main merged again (phone card keeps compareLink). Waiting on full CI and the delta review of that merge.
- Evidence: `docs/claude-log/pr-jeg-1188-two-level-bench.md` (JEG-1249 section). No Supabase change.

### 2QB leagues use superflex values (JEG-1365, Claude, 2026-10-30 UTC)

- Branch `claude/JEG-1365-2qb-superflex`. Value math (`review-high-risk`): a league with 2+ QB slots and no
  superflex slot now reads each chart's `native_superflex` overlay, same as SF 1. One rule `usesSuperflexValues`
  in `value-model.js` (page, via `curve-widget.js`), `value_reference.py` and `get-values/pipeline.ts`; seats and the
  waiver line are unchanged. Connector explain text says so. 1-QB and superflex settings move 0 values.
- Needs before merge: Jeremy's yes on the before/after (on the ticket). Live connector needs a get-values redeploy
  (and mcp for the explain text) after merge, each on his yes. Follow-up for the real 2-QB logic: JEG-1366.
- Evidence: `docs/claude-log/2026-10-30-jeg1365-2qb-superflex.md`, `tests/test_jeg1365_two_qb_superflex_values.py`.

### USO site journey regressions lane (JEG-1240, correction JEG-1264, Claude, 2026-10-29 UTC)

- Branch `claude/JEG-1240-uso-site-journey` (#1110), test files only: `tests/fixtures/uso_site_journey/`, `tests/node/uso_site_journey_contract.cjs`, `tests/test_uso_site_journey_contract.py` (Node: harness, continuity, mutation classes), `tests/test_uso_site_journey_render.py` (browser only). Synthetic rosters in USO's roster shape; no USO rosters or notes.
- On main: 9 harness checks green, 3 mutations each add only their intended code; 3 continuity checks red by design (another device loses basis and sources; no trade-context.js yet). On main merged with #1086 the transfer check passes (same device carried, another device held for sources-changed + rows-changed); state and pair links stay red.
- Browser journey (stages incl. pair finder, readouts, strict get= guard) has not run: no Chromium here. Wiring is the infrastructure owner's (`be/ci-regression-wiring`); no Makefile, coverage or `KNOWN_RED` hunk on this branch. Evidence: `docs/claude-log/2026-10-29-jeg-1240-uso-site-journey.md`.

### Research tab hidden until a post publishes (JEG-1371, Claude, 2026-10-30 UTC)

- Branch `claude/project-thread-d3joeq`. Build-only: `pipelines/build_v2_page.py` drops the Research menu entry and
  Writing sub-tab when `app/v2/research/` has no published post; one published post brings both back at the next
  `make sync`. No edit to `app/v2/v2.js` or `shell.html` (JEG-1263 holds them). `#writing/research` still opens the
  empty Research page; nothing links to it. Render tests that pin the menu now read the post count.
- Evidence: `docs/claude-log/2026-10-30-jeg-1371-hide-research.md`.

### ESPN "Team D/ST" names (JEG-1350, Claude, 2026-10-30 UTC)

- PR #1186, branch `claude/JEG-1350-espn-dst`. #1163 (JEG-1313) has merged; main is merged in. Two regexes in
  `pipelines/lib/canonical_players.py` accept `d/st`; audit known gaps 12 -> 4. Review label `review-high-risk`.
- No bake input carries D/ST text (ESPN pull reads QB/RB/WR/TE), so no published value moves. No Supabase write.

### Managed agent teardown (JEG-1173, Claude, 2026-10-29 UTC)

- Claude took JEG-1173 on Jeremy's instruction (2026-10-29 10:13 AM CT);
  corrections under JEG-1269. PR #1107 (`claude/JEG-1173`); merges go through
  the review-and-merge rule in `AGENTS.md` (Jeremy, 2026-10-29).
- PRs #1001 and #1002 (lock file, deployment scripts) both merged on
  2026-10-27; nothing to close. #1003 (`cma/JEG-1049`, edge drift check) is
  the managed agent's last open PR; left open, not closed by this ticket.
  `cma/JEG-925` is a leftover branch with no open PR; not deleted.
- #1107: `managed-agents/` README says retired, and `scripts/lib.sh` makes
  every script there exit unless `CMA_ALLOW_RETIRED=1`. Agent prompt files and
  `claude-lock.json` are unchanged (record of what was deployed; no
  `ant apply`).
- **Operational state: deleted, on Jeremy's report.** 2026-10-29 19:18 UTC,
  his words: "Found it and deleted the scheduled jobs." The jobs were
  `depl_0194kATtQ6xdicZiw7wnkzmT` (`ddf-queue`) and
  `depl_01PE9v6akCH9muDEUwxdioSs` (`ddf-weekly-usage`) in workspace
  `wrkspc_01A4qjuy7wHWubEvx73fHKym`. No agent has an authenticated read of that
  workspace, so his report is the receipt. A missing run comment on JEG-1173
  afterwards is corroboration only, never proof. The last run on record is
  `ddf-queue` at 19:08 UTC, before the deletion. (An earlier empty Deployments
  page at about 15:20 UTC was another workspace: runs kept firing until 19:08.)

### Commits-only release switch (JEG-1215, Codex, 2026-10-28)

- Current-main integration branch `be/release-pause-current-main` preserves
  original draft #1059 as fallback; Pages #1056 is already merged.
- Guards twelve publication blocks across ten workflows. Default unpaused;
  six-hour maximum expiry; checked against fetched main before commit/push.
  Deferred candidates are retained as patch/metadata artifacts, with visible
  summaries. Existing ingestion, validation and Pages workflows remain active.
- Review repair: alert recovery requires confirmed publication; shard leg-staging
  parser corrected. Current integration needs independent delta review and full CI.
- No live activation, settings changes, Supabase changes or cancellation performed.
- JEG-1364 (Claude, 2026-10-30): main's JEG-1206 publish path replaced the
  rebase loop; the guard now stages before the candidate commit and
  `release_push` guards the scratch-worktree publication push (`--head`).
- Next: parent reviews/merges after green CI, drains old-code writers, then
  activates only for the release window.
  Parent restores `paused: false` and verifies resumed publication before closure.
- Procedure: `runbooks/main-write-pause.md`; evidence in the JEG-1215 session log.

### Roster provenance helper (JEG-1241, Claude, 2026-10-29 UTC)

- Branch `claude/JEG-1241-roster-provenance`, draft PR only. New pure module `app/v2/roster-provenance-transitions.js`
  (`DDFRosterProvenance`) with a transition table fixture, node runner (22 source mutants) and Python wrapper. Not
  loaded by the page; not in any Makefile list yet.
- The #1105 owner (JEG-1188 session) agreed the API. Wiring in workspace.js / league.js is its follow-up PR after #1105
  and this PR merge. Contract: `docs/claude-log/2026-10-29-jeg-1241-roster-provenance.md`. Reasons `bench_omitted` and
  `coverage_unproven` are separate; which one gates is Codex's call (the owner proposes `bench_omitted` only, since no
  parser path attests a whole roster today).
- No merge, deploy or Supabase. Codex reviews and merges.

### League candidate completeness fix (Codex, 2026-10-28 UTC)

- Branch `fe/preserve-league-candidates`, separate from #1069. Fixes the
  per-opponent top-10 truncation before fit ranking and filtering; no value,
  fairness, or package-enumeration rule change. All qualified candidates remain.
- Synthetic default-size regression: 52 qualified trades, 22 sending JSN;
  old path retained 10 with zero JSN, corrected path retains all 52.
  Not a reproduction of Jeremy's current league or a promise about its JSN deals.
- Compact lazy fit details, cooperative fit evaluation/cancellation, and bounded
  cache retention prevent the naive uncapped full-fit memory regression.
  Optional size4 is still expensive; see the measured benchmark and limits in
  `docs/claude-log/2026-10-28-league-candidate-completeness.md`.
- Initial exact-head CI and isolated Mac browser tests passed. Release sequence
  gate opened after #1069 and #1071 published/live passed. Current main is being
  merged normally; fresh CI and independent delta review are required before merge.
  Parent coordinates Mac live QA. No Supabase changes.
  Linear issue creation was rejected by auto-review; do not retry without approval.

### Interactive trades release (completed 2026-10-29 UTC)

- [PR #1069](https://github.com/JB-barrel-droid/fantasy-tools/pull/1069) merged as `d68c89fa74460ca0ca45e0375e6a07130bdcdf74`. [Deploy dashboard run 40794331479](https://github.com/JB-barrel-droid/fantasy-tools/actions/runs/40794331479) succeeded, including all four validation shards, build and deploy. GitHub automatically deleted the approved `release/interactive-trades-20261028` branch.
- Mac live QA passed **14/14** on served build `tv-20261028-1928-d68c89f`: selected trade details opened inline on desktop and phone with focus/close behavior, bench expansion worked, Compare edit/cancel/swap restored the lineup and saved roster, a raised RB backup minimum excluded a 1-for-1 trade, the eight-team warning no longer showed `null`, a copied link retained eight teams, Week 8 Values search worked, and there were no page errors. QA used synthetic rosters, not Jeremy's saved leagues.
- Shipped scope: JEG-1214 interactive Compare roster editing and resulting construction; JEG-1216 stable before/after starters and expandable bench through shared `TradeValueLineupComparison`; JEG-1184 finder guardrails, 1-for-1 option and positional backup minima. Inline opportunity details and the eight-team warning correction also shipped in this release. JEG-1214, JEG-1216 and JEG-1184 are Done in Linear. The original feature PRs [#1066](https://github.com/JB-barrel-droid/fantasy-tools/pull/1066), [#1067](https://github.com/JB-barrel-droid/fantasy-tools/pull/1067) and [#1068](https://github.com/JB-barrel-droid/fantasy-tools/pull/1068) are integration records; do not merge their changes a second time.
- Release head `99544e4b` passed its preview and v2-render workflows after the final current-main data merge. Eight focused browser/render tests passed locally on that head. Independent review passed on the application code through `4ef4f140`; subsequent branch merges brought in only main's data/status files. The separate #1071 source framework lane was released to its owner only after Mac live QA passed.
- Still separate: Find a Trade roster exploration and league-wide strengths, the JSN candidate-truncation fix, broader visual redesign/source taxonomy, and any stronger Natural-fit projection threshold. This release did not add waiver recommendations or change trade math.

### Saved-team picker lane (JEG-1219, shipped 2026-10-29 UTC)

- [PR #1094](https://github.com/JB-barrel-droid/fantasy-tools/pull/1094) merged as `6530d3df75575fcf5a11069e8e08b21e21518272` at 12:15:14 UTC. [Publication run 40871747764](https://github.com/JB-barrel-droid/fantasy-tools/actions/runs/40871747764) recorded success at 12:29:20 UTC (deploy job completed 12:29:19). Its build tag `tv-20261029-0715-6530d3d` is derived from the merge's 07:15 -0500 committer time, not the publication or QA time. JEG-1219 is Done; the implementation branch's separately approved automatic cleanup was confirmed.
- This is historical release evidence, not the current live revision. Automatic data build `1f50da71` was published by [run 40871936624](https://github.com/JB-barrel-droid/fantasy-tools/actions/runs/40871936624) (deploy completed 12:46:32 UTC), then `dbda3cd1` by [run 40875278201](https://github.com/JB-barrel-droid/fantasy-tools/actions/runs/40875278201) (deploy completed 13:03:39; run recorded success 13:03:40 UTC). Live has since advanced through further automatic data builds.
- Both pair-finder sides choose saved League teams by stable ID as view-only working copies. Untouched Your roster defaults only to the star; explicit manual/session/link context wins. Saved rosters/star stay unchanged. Fresh Bench backups initialization enables click/keyboard use at zero and preserves 0–20 bounds. No new math/default/ranking or JEG-1237 fold-design change.
- Final candidate `03d79c204825e9c3e540db01a39cacac6637a05a` integrated main normally and passed independent review and exact-head Preview/v2-render; focused group **16 PASS/no skips**, merged-code picker checks **11 PASS/no skips**. The coordinator's Mac report, recorded on JEG-1219 at **13:04:42 UTC**, states **23/23 PASS** and names `tv-20261029-0715-6530d3d` as the observed tag. It reports both selectors/starred default/Swap, manual/shared-link protection, saved rosters/star unchanged, fresh backup click/keyboard on desktop/phone, Values/Compare/League smoke, no uncaught errors, checked requests HTTP 200 and `verify_live.py` LIVE OK; a transient freshness warning did not recur. The Mac execution/page-load/tag-read time was not supplied, so the exact served-build association remains unconfirmed (see the completion note). Report-recording time is not QA execution time. This executor's origin read was proxy-blocked and it did not run that Mac verification.
- Evidence under `docs/claude-log/`: [2026-10-29-jeg-1219-saved-team-picker.md](docs/claude-log/2026-10-29-jeg-1219-saved-team-picker.md), [2026-10-29-jeg-1219-backup-initialization.md](docs/claude-log/2026-10-29-jeg-1219-backup-initialization.md), [2026-10-29-jeg-1219-main-integration.md](docs/claude-log/2026-10-29-jeg-1219-main-integration.md), [2026-10-29-jeg-1219-release-preparation.md](docs/claude-log/2026-10-29-jeg-1219-release-preparation.md), and [2026-10-29-jeg-1219-live-completion.md](docs/claude-log/2026-10-29-jeg-1219-live-completion.md). Broader parity/context work remains JEG-1220/JEG-1229; #1086 was not wired or merged here. Coordinate selector-origin metadata before future wiring. This documentation follow-up is [draft PR #1104](https://github.com/JB-barrel-droid/fantasy-tools/pull/1104); merge/cleanup remain held pending separate approval and review. No next feature release is part of this task.

The following lane notes are historical snapshots from 2026-10-28; check current
GitHub and Linear state before acting on them.

### League finder release batch (Codex, 2026-10-28 UTC)

- Authorized draft release only: `release/league-finder-20261028`, based on main
  `7e4f2603` (includes merged Pages speedup #1056 / `904d07ae`). Parent must
  finish #1056 publication/live QA before considering a production merge.
- Includes #1058/JEG-1213 `acd4b0c2`, with exact ancestral dependency heads
  #1043/JEG-1134 `d886fc9f` and #969/JEG-894 `391308ed`. Both are already in
  #1058, so merge #1058 once; no duplicate cherry-picks. Underlying PRs/tickets
  remain open. This release PR replaces serial dependency merges for this batch.
- Integration conflict only in this handoff: retained both lane sections.
  No application conflict or methodology change; current-main generated assets
  retained. Team-count support remains explicitly 8/10/12/14.
- Excludes #1059 release switch, source health, connector/Supabase and backlog.
  Focused combined suite: 27 PASS, no skips; workflow/shard parity: 68 PASS.
  Required final-head preview/v2-render CI pending;
  independent final review is parent-owned. No main merge or deployment authorized.
- Repair after independent review of `05859570`: finder and league links now
  carry complete value basis/player overrides, including explicit default replay
  over saved custom readers, for the visit only. Legacy links and position-share
  precedence remain unchanged. Focused release 13 and Overrides 3 PASS;
  new-head CI and one independent delta review pending;
  evidence: `docs/claude-log/2026-10-28-league-share-context-repair.md`.
- Delta review found league Undo left the imported value context active. The next
  repair snapshots and restores the prior visit-only context when an accepted
  league import is undone. Cancel leaves it unchanged. Evidence:
  `docs/claude-log/2026-10-28-league-import-undo-context.md`.
- Final independent review passed on `8e3bf8b8`. Current main `8cd3c26e`
  (fidelity pulse generated data only) was merged normally and cleanly afterward;
  the integration head needs fresh required CI. Main workflow green status was
  unavailable from this environment and must be verified before release merge.
  Evidence: `docs/claude-log/2026-10-28-league-main-integration.md`.
- Second current-main integration: `d9f617e0` (two generated health JSON files)
  merged cleanly; application/tests diff remains zero against independently
  reviewed code. Fresh release CI is required. Evidence:
  `docs/claude-log/2026-10-28-league-health-main-integration.md`.



### Pages validation lane (JEG-1170, completed 2026-10-28 UTC)

- #1056 merged as `904d07ae99320dc5d47ed3d38499af891d6c2dcf` and published at
  18:18:30 UTC. Parent reports Mac live QA passed; build
  `tv-20261028-1235-904d07a` matches the merge commit's -0500 timestamp
  (17:35 UTC). JEG-1170 is Done. This release prerequisite is complete.
- All exhaustive shards, artifact and rendered gates passed. Runtime was
  17m05s versus the 40m15s baseline. Queue time was a separate 25m36s;
  do not include queue time in the runtime comparison.
- Pages uses validate-base plus four exact-SHA core shards, all three rendered
  harnesses, and the successful build's artifact. Deploy requires success from
  every dependency. Existing cancellation and validation safeguards remain.
- Source: parent release verification update, 2026-10-28 UTC. This integration
  lane did not merge, deploy or independently repeat the Mac live check.

### JEG-1213 league-wide finder lane (Codex, 2026-10-28 UTC)

- Draft PR [#1058](https://github.com/JB-barrel-droid/fantasy-tools/pull/1058), branch `fe/jeg-1213-league-finder`. Implementation integrated; 23 targeted tests pass (20 ticket-specific unit/render + 3 existing UI regression methods). All internal subagents stopped; final head CI/review and parent merge/live checks pending. Read the live ticket and all comments (none at intake).
- Correction after CI repair: initial head contained #1043 `68b95fa5`. Later `d886fc9f` is now merged explicitly, as is main `2ccdcc79` (including merged #1044). Reuses #969 `391308ed`. Parent should land dependencies serially; this lane does not edit, merge or deploy those PRs. #1044 engine work remains separate.
- Scope: top-right transfer menu and league-settings sharing; paste cleanup, count warning and collapse; optional summary columns and filters for either team; #1 best opportunity, projections beside DDF, clear fit definitions and opponent totals/starters/construction, downgrade-package regression.
- Engine accepts only 8/10/12/14 teams: exact mismatch fix limited to those counts. Unsupported counts get an explanation; no engine methodology extension.
- Validation and exact head/PR recorded as milestones in `docs/claude-log/2026-10-28-jeg-1213-league-finder.md`. Parent owns merge/deploy/live checks; do not close JEG-1213 until live verified.


### Top summary (board lane, 2026-10-28 9:15 AM CT / 14:15 UTC)

Jeremy is near his usage limit, so Claude is stopping here. A successor picks up from this summary. The lane sections below are each lane's own notes.

- **Merge rule (Jeremy, Oct 28):** merge work he asked for on green CI plus a passed independent review, without asking him again. That includes PRs built on a logged pick, which he can reverse. Merge one PR at a time, wait for its Pages deploy and check the live site before the next. A pick alone never deploys a backend. Edge-function deploys (get-values, mcp) need his explicit yes. He keeps holds of his own (JEG-1125 / #1033).
- **Merged today:** #1023 (JEG-1190), #1027 (JEG-1176), #1028 (get-values week-flip fix), #1038 (JEG-1194), #1040 (render tests), #1031 (handoff), and #1030 (JEG-1187, Market supported, merged by the fit labels lane). #1023 and #1027 are confirmed live. The rest ride the Pages deploy for `059674f` (pending at 14:10Z); earlier deploys were cancelled by newer pushes. Deploys take 50 to 70 min, and a newer one cancels any that are pending. Confirm a Pages change by fetching its own file.
- **Edge functions (verified 13:45 UTC):** live `get-values` is v8 (13:00Z) and matches main, including #1028. Live `mcp` is v12 (04:27Z) and matches main as of #958. Both have verify_jwt false. Copies of both deployed versions for rollback are in `/mnt/project-files/ddf/edge-rollback-2026-10-28/`.
- **Reviewed and green, not yet merged (do next, one at a time):**
  1. #1029 (JEG-1189 bench check, tests only)
  2. #1034 (JEG-1155 week max 18)
  3. #1037 (JEG-1130 PMM copy part 2)
  Each passed independent review. Main was merged into each at 13:58Z, and their CI was re-running. Merge after green and check the live site after each. Then tell the Main green lane, which is holding #1035 until these deploys finish.
- **Approved by Jeremy, not yet done:** merge #1024 (JEG-1179 week default plus optional week; head `179288b`, reviewed PASS) and then #1032 (JEG-1123/1124; reviewed PASS; merge main in first, since both touch `mcp/tools.ts`, a clean auto-merge). Then deploy `get-values` (index.ts, league.ts, pipeline.ts) and `mcp` (index, rpc, tools, state, names, find-trades, viability, build, week) from main. Jeremy said "Yes, merge and deploy" (13:38Z). After the deploy, check that the live get-values returns players and that the connector answers with a "Week:" line. Roll back by redeploying the copies above if anything looks off. When #1032 merges, tell the connector size and names lane: its name-ambiguity fix builds on it and needs its own yes to ship.
- **Handed to other lanes:** #1022 (JEG-1180) goes to source freshness; review found a blocker, see the PR comment. #1030 went to fit labels (merged). Connector work after #1032 goes to connector size and names.
- **Picks log:** `/mnt/project-files/ddf/picks-log.md` (source of truth, every lane), copied into `docs/picks-log.md`. The Reversed column marks what Jeremy undid.

### Main green lane

Last updated: 2026-10-28 9:10 AM CT (14:10 UTC), by the Claude "Main green"
lane (paused: Jeremy's usage limit). Change: #1040 fixed the two render tests
#1023 broke; #1031 (handoff) merged; #1035 is green and reviewed, not merged.

- **Branch:** `main` (default branch, not protected, no rulesets). Every push to
  `main` triggers the "Deploy dashboard" workflow. Feature work happens on
  `be/<ticket>`, `fe/<ticket>`, `cma/<ticket>`, `muse/jeg-<id>-<slug>` and
  `banana/<...>` branches and lands by squash-merge PR.
- **Latest code commits on main (verified 13:40 UTC):** `4928cc2` (#1038,
  JEG-1194, board lane), `ed42c8e` (#1027, JEG-1176), `eec5157` (#1023,
  JEG-1190). Merged overnight by the Main green lane: #976, #1006, #1004, #1005,
  #963, #1011, #958, #920, #1021; #968 closed. #1028 merged by the board lane.
- **Deployed (verified 13:30 UTC):** the deploy for `abe781d` succeeded, so
  #1023 and #1027 are live. Deploys take 50 to 70 minutes and are atomic;
  confirm a change by fetching its own file, not by the build tag.
- **Render sweep on main: confirm (in flight at 14:10 UTC):** run 40700449750 on
  `31ccf10` (after #1040). Earlier run 40694747369 on `7bdd6e1` was red.
  #1023 makes Compare open empty with a Try a sample trade button, and the
  sample is now a real trade, so `test_v2_names_render` found no deal nets and
  `test_v2_plain_copy_render` lost the week line Compare hides once a trade is
  on (`#v2Compare.has-trade`). #1040 (merged as `b594b39`) fixes those two tests.
  Probe run 40696409208 (names fix only) passed shards 1 and 2; shard 3 failed
  only on plain_copy, which #1040 fixes. Make stops at the first failing module
  in a shard, and `make -k` does not change that.
- **Week 8 rebuild (JEG-1194, checked 14:10 UTC):** the site still serves
  week 7 for all seven sources (fixture built 2026-10-26 15:42Z). Chain run
  40689076971 (12:35Z, `ed42c8e`) built week 8 and passed `make validate`,
  but its push rebase conflicted on `dist/modules/source-import-health.json`,
  so its output was dropped. Run 40689841714 (queued 12:41Z) was still running.
  CBS week 8 was reloaded at 12:23Z (bake `cbswk8_2026-10-28t1223_v1`, 35 TE).
- **#1038 (merged `4928cc2`):** a red on a stored save newer than the live
  chart now holds only a build from that save (`judged_save`), never the live
  chart. `pipelines/chain_stuck_alert.py` opens one `chain-stuck` GitHub issue
  when the chain fails and the fixture is 6+ h old, and closes it on publish.
  Log: docs/claude-log/2026-10-28-board-publish-holds.md.
- **Next step (JEG-1194):** when run 40689841714 finishes, check that
  `data/history/index.json` on main serves week 8 and the live site says
  "data through Week 8". If it failed or conflicted again, read its log;
  dispatch a fresh chain only if none is queued. Open issues to file: a
  generated-file conflict drops a good rebuild; a parser fix never re-ingests
  (CBS reloads only when its page changes; the 12:07Z pg_cron job is gone).
- **Connector values (verified 13:45 UTC, board lane):** fixed. `get-values` was redeployed with #1028 at 13:00Z on Jeremy's yes, and the live trade tool returns players again. JEG-1157 is Done in Linear (In Review lane checked get_values, get_player_value and read_state live at 13:55Z).
- **What I am working on:** paused. Next step for a successor: read the result
  of render sweep run 40700449750 (fix any red module on a PR). Then, once the
  board lane's merges (#1029, #1034, #1037, #1036) have deployed, squash-merge
  #1035 (JEG-1193 phone chip; CI green on `110547c`, review passed; merge main
  into it first if it is behind), wait for its deploy, confirm the live
  `app/v2/v2.js` contains `noLink: PHONE_NAMES.matches`, and set JEG-1193 Done.
  #1043 (JEG-1134) also reworks the phone context row; if it merges first,
  merge main into #1035 and re-run its CI before merging.
  Jeremy's rule: work he asked for merges on green CI with a passed review,
  one at a time with a live check; backend and edge function deploys still need
  his yes. Other agents are actively merging to `main` every few minutes;
  see "Active agents and automation" below before touching any branch.
- **Next concrete action for a successor:**
  1. `git pull` on `main`, read section 7, then the Linear In Progress list
     (team Jegabee, project Trade Value Chart).
  2. Urgent: JEG-1177 (week transition A, per-source weeks), parent JEG-1176.
     Files: `pipelines/nfl_week.py`, `pipelines/check_rank_guard.py`,
     `.github/workflows/rebuild-chain.yml`, open PRs #1012 and #1022.
  3. Keep `main` green: the render sweep passes; JEG-982 (endpoint parity,
     edge function vs engine for 185 players) is still open.
- **JEG-1142** shipped via #1044 (`2e7a2c7`) on 2026-10-28; the ticket is
  Done. Evidence: `docs/claude-log/2026-10-28-jeg-1142-conflict-resolution.md`.
- **JEG-1134 phone context row (Codex UI lane, 2026-10-28 15:37 UTC):** PR #1043, branch
  `fe/jeg-1134-context-phone-summary`, draft pending CI and parent review. Main `79b9b435` integrated by merge,
  preserving #970's single Copy link and both picks logs. New regression reproduced the clipped summary
  with overrides; on phones the indicator and Reset/Undo now use a separate strip immediately below the
  context row. All three states keep the row at 45px and its summary readable at 375/390px. Desktop keeps
  the indicator in its original row. The phone overflow menu is anchored to the row so Copy link fits on
  tabs without Customize. CI on reviewed head `68b95fa5` caught 2px summary clipping in DejaVu Sans at 375px;
  tighter phone spacing fixes it and the regression now runs both fonts. Ten targeted tests pass locally.
  See `docs/claude-log/2026-10-28-jeg-1134-fallback-font-ci.md` for this follow-up; new-head CI/review still required.
  The tap sweep reports exactly the same 23 error groups
  as clean main; its Reviewed-chip mutation leaves other hit-area rules intact. Full CI and live checks
  remain pending; see `docs/claude-log/2026-10-28-jeg-1134-context-review-fixes.md`. Parent coordinates release: no merge,
  deploy or deletion by this lane. #1035 remains a separate Reviewed-chip change; #967 stays superseded.
- **Incomplete changes / blockers:** #1035 above. Open decisions waiting on
  Jeremy are the `needs-review` tickets in section 7. Branch
  `scratch/oppanel-1129` could not be deleted (blocked as destructive); it is
  harmless, leave it. The same goes for `jeg-920`, `scratch/sweep-all`,
  `scratch/parity-1006`, `scratch/sweep-green-check` and `scratch/shard1-probe`
  (Main green lane scratch branches; deletes are blocked; no PRs).

- **JEG-1101 lane (Copy link explainer, updated 2026-10-28 9:35 AM CT):** PR #970
  merged as `26694ee` on all-green CI. Next: once the Deploy dashboard run for a
  commit at or after `26694ee` succeeds, confirm the live page shows Copy link
  with "Opens this view. A chat with the DDF tool reads it too." (fetch the page's
  own file, not the build tag), then move JEG-1101 to Done. The `mcp` tools.ts
  text change goes live only with an approved `mcp` deploy.

- **Fit labels lane (JEG-1187, JEG-1115; follow-up 2026-10-28):**
  Original labels shipped. JEG-1187: #1030 (`759a4f9`) makes Find a trade's Market
  supported fire on any gain the page shows (`theirNet > NET_FLOOR`); Deploy
  dashboard run 40703312106 (`0137a8a`, includes it) succeeded. JEG-1115: #1041
  merged (`1bd85f7`); Jeremy said yes and get-values v9 then mcp v13 were
  deployed from main (mcp v13 also carries #970's make_state text, JEG-1101).
  A live `find_trades` call returns `fit` and `fitReason` on every trade.
  Rollback copies of the previous live versions (get-values v8, mcp v12) are
  in the project files under ddf/edge-rollback-2026-10-28. Board lane: the live
  edge functions now include #1041, so later deploys from main keep it.
  Follow-up worth a ticket: a fitReason can list the other team's roster
  issues (e.g. "bench promoted to starter: Justin Jefferson" on a trade where
  Jefferson stays with them) without saying whose roster; same text as the
  page's `fitText`. #966 (Ba-Nana's earlier draft) is superseded by #1041;
  leave closing it to Jeremy.
  JEG-1115 remains open for two reproduced defects in #1041: the old size
  fixture never produced fit labels, and duplicate opponent names reused the
  wrong roster for fit/package selection. The parent assigned Codex exclusive
  connector edits on `be/jeg-1115-fit-review-fixes` (draft PR #1057). The follow-up keeps full
  fit reasons and complete packages, bounds reply bytes with a ranked prefix,
  and uses input indices for opponent identity (`opponent_index` in replies).
  Real-fit regression sizes are 6,128 / 16,155 / 7,070 / 10,853 bytes; the local
  #1024 + #1032 integration is 6,291 / 16,318 / 7,233 / 11,016, all within caps.
  See `docs/claude-log/2026-10-28-connector-fit-review-fixes.md` for checks.
  Parent owns serial merges/releases. This session has not deployed anything;
  the follow-up needs current-head CI/review and fresh explicit deploy approval.
  Merge #1032 before this follow-up and retain one `tradeLines` helper plus the
  follow-up's bounded render blocks and fit-producing tests when resolving overlap.


### In Review tickets lane (2026-10-28, 9:10 AM CT)

- **JEG-1157** (live MCP no players): Done in Linear, live check above.
- **JEG-1156** (blank DDF Values after the week 8 flip): PR #987 was closed as
  superseded by #1010 (JEG-1177, merged), which is the per-source week default
  (more than half of DDF Value's sources on week N+1 picks N+1, else N; see
  `resolveWeekView` in curve-widget.js). The week selector itself is JEG-1178.
  Still In Review: it needs a live look at Player values showing filled DDF
  Values. Probe branch `probe/jeg-1156-live` (never merge) runs
  `tools/probe/jeg1156_live.mjs` in Actions run 40702410871 and prints
  `JEG1156-LIVE` lines (rows with a DDF Value vs total). Next step: read that
  log; if DDF Values are filled, comment the numbers on JEG-1156 and move it to
  Done (the selector stays on JEG-1178).
- Handed to their own lanes: JEG-894 (#969, main merged in at `b6cea06`),
  JEG-1101 (#970, main merged in at `2b1fe3e`), both still drafts; JEG-1142
  (branch `be/jeg-1142-promotion-off-v2` at `82cf1a7`, #999 re-applied, no PR
  yet, movers table still to do; get-values loads the site's value-model.js,
  so no edge deploy); JEG-1134 (draft PR #1043).

- **JEG-894 lane (share links, updated 2026-10-28 9:15 AM CT):** PR #969,
  branch `fe/JEG-894-share-links`, head `391308e` (main `31ccf10` merged in),
  marked ready for review, not merged. Jeremy approved the build (Oct 23),
  decision A with no privacy line (Oct 27), and said "Yes" to marking #969 ready
  and merging it once its checks pass (Duet, 2026-10-28 9:02 AM CT). The T1
  review on the PR and a re-read of the merged diff found no bugs. CI (preview
  run 40701218577, v2-render run 40701218597) was still running. Next: when
  both are green, merge main in again if it moved, squash-merge #969, wait for
  the Deploy dashboard run, open a Compare link and a Find a trade link in a
  fresh browser on the live site (JEG-894's acceptance criteria), then move
  JEG-894 to Done. If a check is red, look first at `test_v2_share_links_render`
  and `test_v2_contract_render` (reads `#v2CVerdictBar`, now inside
  `#v2CVerdictBarWrap`).

---

### Codex source-health release candidate (2026-10-28, JEG-1180 / JEG-1200)

Branch `be/jeg-1180-1200-source-health-rc` combines the reviewed heads of
#1022 (`0ebd8d0f`) and #1042 (`9ebbd360`) on main `3919f998`, in that order.
The merge had no conflicts. The candidate adds one cross-path regression:
when a chart's Week 8 label disagrees with served Week 7 history, the
freshness report uses Week 7 and stays publishable, while the source alert
reports a late Week 8 chart after Wednesday noon CT. At Thursday noon CT the
freshness state becomes stale without failing publication. The combined
source-health suite passed 207 tests; the focused integration/shard guard
passed 72 tests. The new test is in test-core shard 3.

Next: review the draft release candidate and its own preview/render CI. The
parent owns any latest-main integration before release, merges, deploys and
live verification. #1022 and #1042 remain draft and open; this branch changes
no source isolation, rebuild workflow, main write guard, or Supabase code.
Log: `docs/claude-log/2026-10-28-source-health-rc.md`.

### Codex source-health repair: JEG-1180 / #1022 (2026-10-28 15:08 UTC)

Owner: `session:be`, Codex source-health lane, branch `be/jeg-1176-stale-flag`.
Main `1bd85f76` is merged into the branch. The review found a first-sync bug:
freshness read the old history index before sync rebuilt it, so kept Week 7
inputs labelled Week 8 could be reported current. History now rebuilds first.
The new first-sync regression failed before the fix (`8 != 7`) and passes;
45 focused freshness/week/sync tests pass. Log:
`docs/claude-log/2026-10-28-jeg1180-first-sync.md`.

Next: independent review and CI on the pushed head, then the parent coordinates
serial merge and live verification. The earlier PASS at `487ddaa` below is
superseded by this repair. #1042 follows #1022. This lane does not merge PRs,
deploy, change Supabase, or edit JEG-1178 UI / JEG-1204 matrix work.

### Lane: Keep every source fresh (JEG-1200, JEG-1180, JEG-1201), 2026-10-28 9:10 AM CT

Stopped at 97% usage. State, verified 14:10 UTC:
- PR #1022 (JEG-1180, stale flag after Thursday 12:00 CT, runbook): review
  blocker fixed (`freshness_ok` follows `weeks_behind <= 1`, so a one-week
  stale source is a warning, not "Not updating"). Head 487ddaa. v2-render green;
  preview build was queued. Next: when the preview bot says validate passed,
  mark ready and squash-merge as "(JEG-1180)", wait for Deploy dashboard, check
  `dist/modules/reference-freshness.json` live.
- PR #1042 (JEG-1200, per-source "late" rules + hourly `source-lateness.yml`
  keeping one `source-late` issue): second review PASS at 6c5f589 (live week
  label due Wed 12:00 CT; offseason guard; exit 1 when the check can't run).
  Merge after #1022 (its doc links the runbook #1022 adds), then check the
  first scheduled run on main and the issue it opens.
- Live replay 13:57 UTC: only FantasySharks late (403 on every probe since at
  least Oct 22, never saved). At Wed 12:00 CT all seven site sources go late if
  week 8 still hasn't published (the site's history index is still week 7,
  fixture_built_at Oct 26 15:42Z; the board lane owns publishing). The probe log
  has no rows Oct 20-21.
- JEG-1201, three draft PRs with notes only (no code yet): #1050 post-validate
  isolation (hold only the source a failing test names, validate once more,
  fail closed; a post-validate hold on espn would never be released, needs a
  release step); #1051 hold-tolerance guard (run live-page/rank/week-history
  checks with each source held; suspected latent bug in
  `test_superflex.page_problems`); #1052 fill-in peers.
- Jeremy's decision (Oct 28, 9:03 AM CT): charts fill in missing players from
  FantasyCalc and the projection sources (espn, cbsros, razzball), never from
  another weekly chart ("Use fantasycalc and projections sources, those should
  be refreshing at least daily, so they are good"). FantasyCalc's own peers are
  the projections. Impact list: only moves over 5% AND over 2 trade-value points
  ("If the 5% only amounts to 1-2 trade value points, it's immaterial").
  chart_sigma and DDF weights also cross charts: report, don't change, without
  his yes.
- Linear: JEG-1180 and JEG-1200 In Progress (mark Done when merged and live);
  JEG-1201 In Progress. Due Nov 3-4: a Tue/Wed health comment on JEG-1176 for
  the week 8 to 9 flip.
- Exact next step: merge #1022 on green, then #1042, each checked live; then
  build #1052 (value math, Jeremy approved) with the impact list in
  /mnt/project-files/ddf/ or the PR body.

### Codex source-health repair: JEG-1200 / #1042 (2026-10-28 15:08 UTC)

Owner: `session:be`, Codex source-health lane, branch `be/jeg-1200-source-late`.
Main `1bd85f76` is merged into the branch. The earlier PASS at `6c5f589` is
superseded: review reproduced successful exit on failed GitHub alert delivery
and false resolution when served-week metadata was missing. Both now fail the
monitoring run; incomplete publication checks leave alerts unchanged. Ordinary
source lateness remains warning-only. Wednesday noon CT is the week deadline.
32 focused lateness tests pass, including missing/null/malformed/partial
metadata and network/HTTP failures. Log:
`docs/claude-log/2026-10-28-jeg1200-monitor-failures.md`.

Next: independent review and CI on the pushed head, then parent-controlled
merge after #1022 and verification of the first scheduled main run. No
Supabase changes, PR merges or deploys were performed by this lane. JEG-1178
owns freshness-panel copy; JEG-1204 matrix implementation remains separate.

## Active agents and automation (keep current)

Checked 2026-10-28 03:30 UTC. Update this section whenever a lane, routine or
schedule starts, stops or changes. Before you work on a branch or ticket listed
here, coordinate first (bottom of this section).

**Claude (Jeremy's Claude Duet app):**
- **"DDF overnight keep-moving" routine**, from Jeremy's main Duet chat. Runs
  11 PM, 1 AM, 3 AM, 5 AM and 7 AM Central. Nudges the DDF lane threads and may
  ask the board thread to open PRs. Never merges, deploys, deletes branches or
  touches Supabase data. Stops itself after 2026-11-11 or when no DDF task is
  open. Stop it: ask Claude in Jeremy's main Duet chat to pause it, or pause it
  in the app's routines list (Jeremy only).
  Handoff upkeep (Jeremy, 2026-10-27 10:26 PM CT): on any run that changes the
  project's state, priorities, blockers or active agents, it refreshes
  `HANDOFF.md` and `docs/picks-log.md`, commits and pushes them with the
  relevant work, skips the update when nothing changed, and marks agent
  activity as verified or guessed. (Routine change made from the main chat;
  not yet confirmed from this thread.)
- **DDF lane threads** under the main-chat task "Run the Data Driven Football
  board": Clearing players and teams (JEG-1190, PR #1023), Main green (done
  2026-10-28 06:15 UTC, verified: queue merged, sweep green), Trade viability fix (JEG-1129, PR #960 merged), Board run / week
  transition (JEG-1176/1180, PR #1022). They open PRs, merge only what Jeremy
  approved (section 1) and log picks in `docs/picks-log.md`'s source. Stop or
  steer: tell Claude in Jeremy's main Duet chat.
- **This handoff thread** (Duet "ddf" channel). Writes only `HANDOFF.md`,
  `docs/picks-log.md` and claude-log entries.
- Not active: "Refresh DDF Value Logic page" (daily, disabled Oct 25) and
  "Hourly board check" (disabled Oct 2).

**Other agents (from `AGENTS.md`; activity inferred from open PRs, not checked
on their machines):**
- **Claude Managed Agent** (`session:cma`, `managed-agents/`): **retired**
  (Jeremy, 2026-10-27; teardown JEG-1173). It owns and takes over nothing. Its
  deployments `ddf-queue` (hourly) and `ddf-weekly-usage` (Mondays 7 AM CT)
  fired until 19:08 UTC on 2026-10-29, each stopping without work; Jeremy
  reports deleting them at 19:18 UTC (see "Managed agent teardown" under
  Resume here). Its last open PR is #1003 (`cma/JEG-1049`).
- **Muse** (GitHub user `jkb-bur-bot`): only Linear tickets labeled `muse`;
  branches `muse/jeg-<id>-<slug>` (open: #981, #982, #1024). Never merges.
  Stop: remove the `muse` label or ask Jeremy.
- **Ba-Nana** (Grok Bot PM, `banana/*` branches; open: #963, #966, #967, #968).
  Its last handoff update was 2026-10-27 8:08 AM CT; whether it still runs is
  unknown. Runs live on grok-bot-vm (`/workspace/logs/`) and the Mac; stop by
  asking Jeremy.
- **Front-end sessions** `session:fe-pc` (Windows PC), `session:fe-mac`,
  `session:fe-cloud`, and `session:be`: owners are the Linear `Session` label.
- **Cursor cloud agent**: branch `cursor/mcp-assistant-outputs-b7b6` (PR #958).
- Other open PR branches: `research/position-weights` (#837), `fe/JEG-950`
  (#920), `fe/jeg-1107` (#939), `fe/JEG-890-team-summary` (#964),
  `fe/JEG-894-share-links` (#969), `fe/JEG-1101-llm-copy-help` (#970),
  `fe/jeg-1176-week-selector` (#1012), `exp/lagging-dist-probe` (#1025,
  experiment, do not merge). A `scratch/shard1-probe` render sweep was queued.

**Scheduled automation (no agent behind it):**
- Supabase pg_cron (project `iskiybsimubiujwuchsl`, times UTC), all active:
  `vintage-check-live` hourly (dispatches the rebuild chain when data changed),
  `source-probe-*` (fantasycalc hourly; projections, sharks, trade charts),
  `fidelity-pulse-live` every 3 h, `health-artifacts-live` every 6 h,
  `pages-deploy-live` 11:30, `rebuild-chain-bake-live` 11:45,
  `espn-weekly-store-*`, `player-status-history-*`, `projection-capture-sunday`,
  `player-identity-reconcile-nightly`, `render-sweep-daily`,
  `sleeper-identity-refresh-live`, `trigger-fantasycalc-weekly-save`,
  `trigger-player-trace-live`, `live-page-synthetic-live`,
  `cron-retention-30d`. List: `select jobname, schedule, active from cron.job`.
  Pausing one is a production change: ask Jeremy first.
- GitHub Actions schedule: `full-suite.yml` nightly 07:17 UTC. Everything else
  is push, PR or dispatch triggered.

**How to coordinate (for Codex or any successor):**
1. Check open PRs (`gh pr list`) and the branches above before touching the
   same files; two In Progress tickets may not share a hot file.
2. Announce a takeover with a comment on the Linear ticket
   (`taking over from <session> · last heartbeat <time> · continuing from
   <branch>`) and swap its `Session` label (`AGENTS.md`).
3. Ask Jeremy to pause the overnight routine before working the same branches
   as the Claude lanes (#1021, #1022, #1023).
4. Never force-push or rebase someone else's branch; merge `origin/main` in.

---

## 1. Jeremy's requirements, preferences, decisions, definition of done

Sources: Jeremy's own words in chat (claude.ai memory and the Duet "ddf"
channel, Oct 2026), `AGENTS.md`, `docs/decisions.md`, Linear tickets, and the
prior PM handoff on branch `banana/agent-handoff` (folded in below; that branch
is now history, last commit `d967e93`, 2026-10-27 8:06 AM CT).

### Product
- Data Driven Football (DDF) is a public fantasy football trade value site that
  compares trade-chart sources on one shared indexed scale. Pre-launch, no
  users yet (Jeremy 2026-10-07). Plan of record: Linear JEG-440 (GO LIVE, Done).
- **DDF Value** = the average of the weight-adjusted indexed values (not the
  trade chart average). **DDF Projections** = the average of the imputed values
  across projected sources. (Jeremy, 2026-10-27, verbatim definitions.)
- One headline DDF Value (trade-chart based); projections are shown with real
  numbers, never reduced to yes/no (JEG-1073).
- Bench value = league-wide bench VORP with a backup discount (JEG-1121).
- Check a Trade: neutral verdict naming the Charted vs Projected gap, plus one
  limitation line per value (JEG-1138).
- Paste-only league load at launch; the Sleeper/ESPN ID loader goes (JEG-1131).
- Copy direction is the PMM doc (lands in JEG-1130). Value copy says "based on /
  starting from" a source, never "copied from".
- Design language in PR #961 approved. Open: Fraunces headline font, warm paper
  vs mint background.
- JEG-1190 Compare a trade starts empty with a "Try an example" button (his pick
  A, 2026-10-27). JEG-1191 (rotating surprising example trades, new name) is
  backlogged.
- How he trades with it: seek the best DDF value arbitrage on his side while
  other managers react to market value, within each team's strengths and
  weaknesses; show trade options as a table.
- No risk-penalty logic until the JEG-1144 research lands.
- The trade viability rule is Jeremy's call (viability fix: PR #960, merged
  2026-10-28 02:43 UTC; next is a before-and-after on a real league for him).

### How he wants to work
- Claude owns DDF end to end; Muse is turned off for football work except
  tickets labeled `muse` (Jeremy 2026-10-26) or as a last resort he asks for.
- Supabase first for schedules, checks and orchestration (pg_cron, Edge
  Functions, `monitoring` schema); GitHub Actions for build, deploy and tests.
- He decides output logic and presentation, and prefers to edit after things
  are built. He defers engineering choices. Flag only one-way doors to him.
- Decisions go to him as multiple choice with context and a recommendation,
  one at a time with lettered options (2026-10-27: "present one at a time with
  multiple choice"; "show your recommendation when you present options").
- 2026-10-27: "Yes, use your picks, and make a note of what was picked in case
  I want to reverse something later." Lanes go with Claude's pick and log it in
  the picks log (source in Jeremy's main Duet chat; repo copy
  `docs/picks-log.md`). Nothing merges or deploys on a pick alone.
- 2026-10-27: approved merging DDF fixes to `main` on green CI with a passed
  review, one at a time, checking the live site after each. Bulk PR backlog is
  review-only; each backlog PR goes to him.
- 2026-10-27 backlog decisions: merge #1006, #1004, #1005, #963, #1011 (then
  close #968), #958 (then deploy mcp, approved); #920 new wording approved;
  close #997, #971; #837 stays open until its replacement lands. Sunday
  projection job and monitoring row approved. PR #960 viability fix: two
  backend function deploys approved.
- He asked for work to continue overnight, in parallel, on an ongoing basis.
- Every question to him carries a link, plain context and a recommendation;
  batch questions; never re-ask one he answered. After a live deploy, tell him
  what to check with a direct link to the page or tab.
- Never send PII or keys to model providers.

### Picks made for Jeremy (reversible)
Since 2026-10-27 9:45 PM CT the Claude lanes go with their own pick on open
questions and log it. Full list: `docs/picks-log.md` (copy taken 2026-10-28
03:22 UTC; source of truth is the log in Jeremy's main Duet chat until lanes
write to the repo). Nothing merges on a pick alone; every pick is reversible.
Current picks in brief:
- JEG-1190: Compare starts empty with a sample button worded "Try a sample
  trade" (PR #1023); clearing Your roster on Waivers clears it everywhere with
  a message and Undo; Clear league on Find a trade asks to confirm, with Undo.
- PR #1021: invisible 44x44 hit area for small phone footer links; re-freeze the
  basis test baseline from current main.
- JEG-1129: keep the backup WR rule at 1 (no code change).
- JEG-1180 (PR #1022): stale = any served week N after Thursday 12:00 CT of N+1;
  per-source freshness report is warning-only; DISCOVERY_OVERDUE alarm and the
  Central watchdog calendar unchanged; new health state names (current,
  lagging, stale, unknown).
- JEG-1180 (PR #1022, review fix): judged_at dropped from the freshness summary;
  New York date kept in check_weekly_freshness.
- JEG-1200 (PR #1042): live sources late after 9 h unconfirmed or when the site
  still shows last week after Wed 12:00 CT; weekly charts late when the week's
  article isn't out by Wed 12:00 CT; own GitHub schedule (watches pg_cron).

### Definition of done
- Done = merged to `main` and live (Linear "Done"). For a fix: commit, merge,
  wait for Actions, check the live site when published output changed.
- Bug fixes ship with a test that fails without the fix. Do not adjust tests
  to go green unless the assertion was wrong or Jeremy changed the rule.
- Value changes: JS engine, Python reference and spec reference on one branch,
  `value_check compare` at 0, rank guard at 0 inversions, before/after table
  on live data, 12-combo sweep for chart changes.
- Every session that changes anything writes `docs/claude-log/YYYY-MM-DD-slug.md`
  (Verified vs Claimed, not confirmed).

### Standing safeguards (Jeremy, 2026-10-27, verbatim where kept)
- Retain Standard, Half PPR, and PPR support.
- Clearly distinguish published, previous-season, modeled, stale, and unavailable data. Do not present labeled 2026 data as published 2027 projections.
- Do not discard unfinished changes or overwrite user work to make the repository look clean. If pushing fails, explicitly report what remains local.
- Commit and push HANDOFF.md regularly alongside the relevant code, after meaningful milestones, and update it before a large or risky change.

The Windows Excel/VBA/PowerShell, XLSM/Excel COM, workbook and macro-security
safeguards in the same request belong to a different project, not this one
(Jeremy, 2026-10-27: "Another project").

### Other hard rules (from the prior PM handoff and AGENTS.md)
- No force-push, no history rewrite, never rebase; merge `origin/main` into
  branches (Jeremy 2026-10-26).
- Runs from other model families never merge; output is a draft PR for a Claude
  T1 review. Never MiniMax 2.5 (M3 or newer only). No value math on cheap models.
- Never deploy the `mcp` edge function except the approved deploys above.
- Don't touch dirty generated files in the Mac checkout `~/code/fantasy-tools`,
  or `~/Projects/"fantasy tools"` beyond its `Claude outputs/` folder.
- Production Supabase writes and schema changes need Jeremy's approval.
- No big product decisions without Jeremy.

---

## 2. Repository, paths, branches

- **Repo:** https://github.com/JB-barrel-droid/fantasy-tools (public). Site:
  https://jb-barrel-droid.github.io/fantasy-tools/ (v2 pages under `/v2/`;
  ops status `/modules/status.html`; value logic `/value-logic/`).
- **Active branch:** `main`.
- **Known checkouts (not all verified):**
  - Mac mini: `~/code/fantasy-tools`, worktrees `~/code/wt/` (prior PM notes).
  - Linux box (grok-bot-vm): `/workspace/code/fantasy-tools`, worktrees
    `/workspace/code/wt/<JEG-n>`, launchers and logs `/workspace/logs/`.
  - Jeremy's machine: `~/Projects/"fantasy tools"` holds `data/raw` (33 MB,
    gitignored), the only copy of the retired player-news pipeline inputs.
  - Windows PC (`session:fe-pc`): path unknown.
  - Claude cloud sessions clone to `/home/claude/fantasy-tools`; ephemeral.
- **Branches with live work:** the head branches of the open PRs in section 7.
  `banana/agent-handoff` holds the superseded PM handoff (folded in here).

---

## 3. Architecture, key files, data sources, business rules

Entry docs: `SYSTEM_MAP.md` (map), `docs/architecture-current.md` (every file
the site reads and the job that writes it), `docs/methodology.md` (how values
are computed, with a step-to-code table), `docs/decisions.md`,
`docs/risk-register.md`, `docs/README.md` (doc index), `runbooks/README.md`.

```text
source data -> reference compute -> dashboard build -> frontend/site
(Supabase, pullers) -> (pipelines/, data/fixtures/current/) -> (make sync -> dist/) -> GitHub Pages
```

- **Front end:** `app/v2/` (v2 pages: `v2.js` shell, `finder.js` Find a trade,
  `trade.js` Compare, `targets.js`, `league.js`, `waivers.js`, `overrides.js`,
  `roster-paste.js`, `ddf-state.js`), plus the engine in
  `app/trade-value-chart/assets/`.
- **Value math (hot files, one In Progress ticket at a time):**
  `app/trade-value-chart/assets/value-model.js` (`runValuePipeline`, `// VP-x`
  step comments), `curve-widget.js` (curves, diagnostics, overrides API),
  `pipelines/value_reference.py` (Python reference) and its spec reference,
  `config/roster.json`, `config/lineup_parameters.json`,
  `pipelines/bake_players.py`, `app/v2/v2.js`.
- **Checks:** `pipelines/check_rank_guard.py` (publisher order kept, zero
  inversions), `pipelines/value_check.py compare`, `pipelines/nfl_week.py`
  (content week, flips Tuesday).
- **Data:** finished artifacts in `data/fixtures/current/` (e.g. `players.json`,
  `comparison-sources-data.json`); vendored inputs in `data/inputs/`.
- **Sources:** trade charts FantasyCalc, USA Today, FantasyPros, CBS;
  projections ESPN (anchor), CBS ROS, Razzball; also DraftSharks,
  FantasySharks, Sleeper (identity), nflverse (history). Pullers and syncs are
  the `*-supabase-sync.yml` workflows, `producers/`, `ops/watchdog/`.
- **Supabase:** project "JB-barrel-droid's Project" (ref `iskiybsimubiujwuchsl`,
  us-west-2). Edge functions in `supabase/functions/`: `get-values`, `mcp`
  (remote MCP connector), `usatoday-fetch`. Migrations and pg_cron schedules
  in `supabase/migrations/` (e.g. `gha_schedules_pg_cron.sql`). The `mcp`
  function is the only MCP server; the old local one was retired 2026-10-30
  (JEG-1372). See `docs/values-endpoint.md`.
- **Managed agent:** `managed-agents/` (`session:cma`), retired 2026-10-27
  (JEG-1173); kept as a record, its scripts refuse to run.
- **Sibling trees, not the chart:** `weekly_vegas/`, `waiver_wire/`.
- **Business rules (summary; full text in methodology/decisions):** Indexed is
  one order-preserving factor per chart and league setting (JEG-482); missing
  values stay missing, never zero; a shorter or longer chart list is filled in
  from other charts to full rosters (OC-5, VP-2.4); Buy/Sell needs at least 2
  sources backing DDF Value (JEG-1186); the trade finder judges the other team
  on the Indexed market (JEG-1129); Standard, Half PPR, PPR at 8/10/12/14 teams
  plus superflex.

---

## 4. Setup, development, build, test, deploy

Runtimes: CI uses Python 3.12 and Node 20. Python 3.13 and Node 22 worked for
the unit tests run here. Render tests need `playwright==1.49.1` with Chromium.

```bash
git clone https://github.com/JB-barrel-droid/fantasy-tools.git && cd fantasy-tools
python3 -m pip install playwright==1.49.1 tzdata && python3 -m playwright install chromium
npm ci --prefix tests/rendered_gate          # node render harness
cp .env.example .env                         # fill values yourself; never commit
make sync          # build dist/ (single publish path; stamps the build tag)
make validate      # deploy gate: reference, sync, guard harness, test-core, value-check, integration
make test-core     # core math tests only
make test-unit     # full suite (preview CI, non-blocking)
make preview-local # build and serve dist/ on :8000 (what production publishes)
make values-explainer MARK_REVIEWED=1   # after value-math narrative updates
make diagnostics   # chart checks without a browser
python3 verify_live.py [expected_build_tag]
gh pr checks <n> --watch ; gh run watch <id> --exit-status
```

Windows: the Oct 9 Mac handoff (`docs/claude-log/2026-10-09-handoff-mac.md`)
implies `make` needed workarounds on Windows; the exact Windows commands are
**unverified**. The `session:fe-pc` front end runs on his Windows PC, so don't
break the Windows path when changing build or test commands.

Configuration variable names (never commit values): `SUPABASE_URL`,
`SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_KEY`, `SUPABASE_SERVICE_ROLE_KEY`,
`GITHUB_TOKEN`, `GH_TOKEN`, `LINEAR_API_KEY`, `ANTHROPIC_API_KEY`,
`FIRECRAWL_API_KEY`, `ALERT_WEBHOOK_URL`, `ALERT_MENTION`, `OPENROUTER_API_KEY`,
`MINIMAX_API_KEY`, `OPENAI_API_KEY`, `RENDER_TESTS_REQUIRED`, `CHROMIUM_PATH`,
`DDF_API_URL`, `DDF_MCP_URL`, `DDF_SITE_ORIGIN`, `DDF_NOW`, `EXPECTED_WEEK`,
`TRADE_VALUE_PLAYERS_JSON`, `TRADE_VALUE_COMPARISON_SOURCES_JSON`. Actions
secrets: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `GITHUB_TOKEN`,
`LINEAR_API_KEY`, `ANTHROPIC_API_KEY`, `FIRECRAWL_API_KEY`, `ALERT_WEBHOOK_URL`.

Gotcha (seen 2026-10-28): running `tests.test_rank_guard` /
`tests.test_spec_reference_value_pipeline` locally rewrote tracked generated
files under `app/trade-value-chart/` and `dist/` and left untracked
`dist/connect/`, `dist/ddf-skill.zip`, `dist/get-values.openapi.yaml`. Don't
commit that churn; `git checkout -- app dist` restores your own test output
(never run it over someone else's uncommitted work).

---

## 5. Deployment (GitHub Pages) and the deployed revision

- `.github/workflows/pages.yml` ("Deploy dashboard") runs on every push to
  `main` and on dispatch; Supabase pg_cron `pages-deploy-live` dispatches a
  daily rebuild at 11:30 UTC. It runs `make validate` and publishes `dist/`.
  Newer runs cancel older ones, and bots commit to `main` often, so wait for
  the first **successful** run that contains your commit.
- Identify what is live: the page's `<meta name="trade-chart-build"
  content="tv-YYYYMMDD-HHMM-<sha7>">`; `python3 verify_live.py <tag>`;
  `gh run list --workflow "Deploy dashboard" --branch main`; or
  `/modules/status.html` (live vs main build tag).
- Edge functions (`get-values`, `mcp`) are **not** deployed by Pages. They are
  deployed separately with Supabase (JEG-1049 is open to deploy on merge or
  check drift against main; PR #1003). Treat a merged edge-function change as
  source-only until a deploy is confirmed. The `mcp` deploy needs approval.
- Data refreshes: `rebuild-chain.yml` (dispatched by the hourly
  `source-vintage-check.yml` when vintages differ) commits refreshed fixtures
  to `main`, which redeploys.

---

## 6. Tests and checks actually run, results, known bugs

Run 2026-10-28 03:00 UTC in a cloud clone of `main` at `7594f41`
(Python 3.13.17, Node 22): `tests.test_rank_guard` OK (13, 3 skipped),
`tests.test_doc_staleness` OK (4), `tests.test_comparison_source_integrity`
OK (1), `tests.test_spec_reference_value_pipeline` OK (26). Not run:
`make validate`, render tests, the 12-combo sweep.

Known bugs (repro steps and history on each ticket):
- JEG-1157 / JEG-1156: live MCP `get_player_value` or `get_values` returns no
  players (reproduced above); blended DDF Values blank after the week-8 flip.
  Jeremy picked A (fall back to the latest published week, labeled). Fix PR
  #987 was **closed without merging** (checked 2026-10-28); find its successor
  on the tickets before redoing it. In Review.
- JEG-982: edge-function values differ from the engine page for 185 players
  (endpoint parity red test). In Progress.
- JEG-1135: render sweep red on main (overrides basis render test, shards).
  PR #1021 draft.
- JEG-1142: promotion model switched off, shipped via #1044 on 2026-10-28.
  Done.

---

## 7. Prioritized unfinished work

1. JEG-1177 Urgent (week transition A) under parent JEG-1176; JEG-1178 (B, site
   week selector, PR #1012); JEG-1180 (D, stale flag, PR #1022).
2. Main green: render sweep green (JEG-1135 done 2026-10-28). Still open:
   JEG-982, JEG-1049 / PR #1003, JEG-1193 (needs Jeremy).
3. Waiting on Jeremy (`needs-jeremy`): JEG-1156, JEG-1157, JEG-1134,
   JEG-955, JEG-956, JEG-903, JEG-1176, JEG-982. (JEG-894 and JEG-1101 are
   decided; PRs #969 and #970 merge on green.)
4. JEG-1190 clear players and teams on every screen (`session:fe-cloud`); its
   PR is not merged without Jeremy's call.
5. JEG-890 team value summary (PR #964), JEG-1093 Mac review notes, JEG-927
   mobile umbrella (PR #963).
6. Open PRs (2026-10-28 03:30 UTC): see "Active agents and automation" for
   owners. #1005 merged at 03:15 UTC. Apply the section 1 backlog decisions;
   don't merge others without review.
7. Connector answers and name matching (JEG-1123, JEG-1124; Claude lane
   "connector answers smaller, names smarter", checked 2026-10-28 14:10 UTC).
   JEG-1123 (top-5 text, data once in structuredContent, limit honored, size
   caps) and the 2-character name minimum are in PR #1032, which the board
   lane owns and merges after #1024 with the mcp deploy Jeremy approved. Typo
   matching, "Closest:" suggestions and Allen/Jr ambiguity are already on
   main (#958). One gap is built but not pushed as code: `compare_trade`
   still totals a trade without a name that fits several players. Patch:
   `docs/claude-log/2026-10-28-jeg-1124-ambiguity.patch` (stops compare_trade
   and asks which player; `find_trades` / `find_trades_league` count and list
   ambiguous roster names in text and structuredContent; new tests; sizes
   unchanged; all connector tests green on #1032 + main). **Next step:** once
   #1032 is on main, branch from main, `git apply` the patch, run
   `tests/node/mcp_remote_check.mjs`, `batch_trade_check.mjs` and
   `python3 -m unittest tests.test_mcp_remote`, open a PR, merge on green CI +
   review, log the two picks (compare stops and asks; roster scans keep going
   and list the name). Putting it live needs another mcp deploy: Jeremy's yes.
   JEG-1202 (store ESPN, Sleeper and Yahoo spellings of every player name):
   audit done (#1114, JEG-1313, JEG-1350); JEG-1351 (Mac) merges the three
   duplicate Sleeper rows. JEG-1387 stores the 1,034 grounded spellings as
   `public.player_name_aliases` rows (sources sleeper/espn/yahoo) through the
   NOT APPLIED `supabase/migrations/jeg1202_platform_spellings.sql`, built by
   `pipelines/build_platform_spellings.py` from the audit outputs (rerun it
   after any audit rebuild; `--check` in `tests/test_platform_spellings.py`
   catches drift). Applying it is a production write: Jeremy's yes (his pick
   A, 2026-10-30: after #1214 merges and JEG-1351 lands). JEG-1388 (Jeremy's
   pick A): `pipelines/build_name_aliases.py` writes one alias list (verified
   aliases plus platform spellings that differ from the site's name) into a
   generated block in both `app/v2/roster-paste.js` and
   `supabase/functions/mcp/names.ts`; `tests/test_name_aliases.py` checks
   drift. Rerun it after JEG-1351's rebake so "Mitch Tinsley" joins. The chat
   side goes live only with an mcp redeploy: Jeremy's yes. Still open: an
   ESPN / Yahoo puller that saves raw spellings with ids.

Failed approaches and traps:
- Two PRs on `curve-widget.js` merged minutes apart broke deploys twice: merge
  one engine PR at a time and re-run `make test-core`.
- Don't re-add a schedule to `fantasycalc-drift.yml` or restore its publish
  path; don't apply `supabase/migrations/jeg427_fantasycalc_weekly_save.sql`
  without re-checking (Oct 7 warning: a 12-team-only bake mislabels weeks).
- Retired: `sourceScaleAgreement`, per-position correction layer, cap at 70,
  the `*_adjusted` fixture sections, the lanes/outbox protocol, player-news.
- Parallel browser test runs saturated the Windows PC; run heavy suites on one
  machine, sequentially.
- MiniMax 2.5 output was poor; free OpenRouter models hit 429s.

---

## 8. Files and data outside git

- `data/raw/` (gitignored): raw pulls; the player-news inputs exist only on
  Jeremy's machine. Other raw data is re-pulled by the sync workflows.
- `output/` (gitignored): regenerated by the `make` targets.
- `dist/v2/`, `dist/classic/`, `dist/assets/history/`,
  `app/trade-value-chart/assets/history/`, math-inspector files (gitignored):
  regenerated by `make sync`.
- `.env`: copy `.env.example`; values come from Jeremy, the Supabase dashboard
  or GitHub Actions secrets. Edge function secrets live in Supabase.
- Outside the repo: Linear (team Jegabee, project Trade Value Chart) is the
  progress record; the feature contract and manifesto Google Docs
  (`docs/feature-contract.md`, `docs/manifesto-mirror.md` are mirrors); the
  source picks log in Jeremy's main Duet chat (copied to `docs/picks-log.md`); PM launchers and wrappers
  on the grok box (`/workspace/logs/`) and Mac (`~/.config/banana/`); the old
  DDF Value Logic artifact (retires once the dashboard page is verified live).
- Nothing of this session is unpushed or uncommitted.

---

## JEG-1204: held and lagging source test matrix (2026-10-28)

- Branch `be/jeg-1201-hold-tolerance`, existing draft PR #1051. The former
  notes-only draft now adds seven-source held/current, lagging, and
  held/lagging cases to `tests.test_seeded_hold_build`, already in test-core
  and preview shard 1. No source isolation or value-engine changes.
- The suspected current-week `test_superflex.page_problems` bug did not
  reproduce in Chromium: held sources retain their pipeline harness maps.
  Original numeric checks remain strict. The older identity test now
  actually passes its isolated fixture to the loader.
- Fixtures come from consecutive complete saved weeks, including when the
  real build already has mixed weeks. Projection replays replace the inline
  player PPG input as well as reference players; saved history stays intact.
- Main `1bd85f76` is integrated. The 59-test matrix passed; the rest of the
  full gate passed after resuming an environment-only Chromium lookup
  failure, with 0 engine/reference mismatches across 1,229,985 comparisons.
  After integration, 29 focused Week 8 tests passed. The full local gate was
  not repeated after integration; required remote CI must pass on final head.
- Exact next step for the parent: read final-head CI and review on #1051,
  recheck main, then handle serial PR merge/release and live verification.
  Reconcile Linear's premature Done status afterward. JEG-1203 depends on
  the reviewed passing guard. Details and retained local artifacts are in
  `docs/claude-log/2026-10-28-jeg1204-source-test-matrix.md`.

## Keeping this file current

- Rewrite "Resume here" in place and bump "Last updated"; don't append logs.
  History lives in git, Linear, PRs and `docs/claude-log/`.
- Update it before a large or risky change and after each milestone, in the
  same push as the code when possible.
- Delete what is resolved; link to Linear and GitHub instead of copying them.
- Keep "Resume here" under about 40 lines.
