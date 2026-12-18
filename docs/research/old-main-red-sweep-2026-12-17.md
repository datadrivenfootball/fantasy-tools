# Old main-red sweep (2026-12-17)

Read-only sweep of eight Backlog bug tickets from early November, run against `origin/main` at `cc3ff7f`. No code or tests changed.

**Method.** `python3.12` venv (pytest, pyyaml, playwright), `pipelines/sync_dashboard_artifacts.py` (what `make sync` runs), preinstalled Chromium via `CHROMIUM_PATH`, `RENDER_TESTS_REQUIRED=1`. Each module ran alone with `python -m unittest tests.<module>`.

**Caveat.** This is the Linux cloud container, not the Mac mini gate. The PR gate pins data and date (`docs/baseline-reds/flaky-vs-real.md`); these runs did not. Data-drift reds (class C) and missing-artifact reds (class D) may differ on the Mac. Render reds with a stable signature are more trustworthy than count/week reds.

## Summary

| Ticket | Subject | Class | In baseline-reds registry? | Evidence |
| --- | --- | --- | --- | --- |
| JEG-1581 | `.v2-inj-chip` 11px / unscoped | **STILL-RED** | Yes (phase1 x2, JEG-1581) | `test_v2_tokens` fails with the ticket's exact message. `app/v2/v2.css:2810` is unchanged. `test_v2_mobile_phase1_render` is red with different messages (below). |
| JEG-1582 | finder_fit 1-for-2 package | **STILL-RED** (changed signature) | Yes | Fails at a later check: "the star's DDF Value does not respond to its CBS entry (gap -0.17 at 0.6 and -0.17 at 0.3)". The ticket's 1-for-2 line is not the first failure now. |
| JEG-1584 | five League render modules | **STILL-RED** (5 of 5) | Yes (5 entries) | live: `wait_for_selector("#v2FindOut .v2-find-group")` 20 s timeout. shared_roster: `test_one_my_roster` + guard fail. status: `#lsError` 30 s timeout. phone: contrast/keyboard list non-empty. tables: `Page.select_option` 30 s timeout. |
| JEG-1585 | finder box / groups | **STILL-RED** (changed detail) | Yes | box: "'Not evaluated' is on rows ending ['(done)', '(done)'], want one defense and one kicker" (ticket said '(9)', '(done)'). groups: "no group card for the empty-side case" + guard fails. |
| JEG-1586 | 65 red modules, nightly | **PARTLY FIXED** | Not listed | Full nightly not re-run (a single render module took 9 to 15 minutes here). 29 module names tried, 26 ran: 13 pass, 11 red, 2 timed out, 3 not found by name. See counts below. |
| JEG-1594 | `_holds.py` drops amber holds | **FIXED** | n/a | JEG-1700 (Jeremy, 2026-11-24, option A1) added `held_pie_problems` (`tests/test_static_export.py:135`), called for every source in `held_source_roots` (line 105). `tests/test_isolate_post_validate.py` proves it fails on a wrong held section (lines 546, 555). That file passes (32 tests). No PR number found by REST search. |
| JEG-1604 | health-artifacts "Watch served artifacts" | **OBSOLETE** | n/a | AGENTS.md: "GitHub Actions is off" (JEG-1749, 2026-11-29); the gate is local. The step still exists in `.github/workflows/health-artifacts.yml:209` but no longer runs. Any equivalent check now lives in Supabase or the Mac runner. |
| JEG-1617 | tooltip wording; panels FantasyCalc errors | **STILL-RED** (part 1); part 2 **inconclusive** | No | Part 1: `priorWeekInfo` (`app/v2/v2.js:3982`) still compares only to `refWeek`; no test mentions the fallback wording. Part 2: `test_v2_panels_render` timed out at 300 s with no FantasyCalc error seen; a 14-minute re-run printed 18 errors (`E`) and hit its cap with no traceback captured. |

## Per-ticket detail

### JEG-1581 STILL-RED
- Tests: `tests.test_v2_tokens.FieldnotesTokenTests.test_fieldnotes_layer`; `tests.test_v2_mobile_phase1_render.MobilePhase1RenderTest` (`test_phase1_guards_hold`, `test_guard_fails_on_broken_builds`).
- `test_v2_tokens`: FAIL "Fieldnotes rule not scoped to [data-design=\"fieldnotes\"]: ['.v2-inj-chip']". Matches the ticket.
- `test_v2_mobile_phase1_render`: still red, but the "11px" line did not appear. Failures now: "[360x740] trade-targets: v2-table v2-wtable#v2WeightTable: did not scroll sideways" and "no visible linked Reviewed chip on player-values, trade-targets, compare-trade, find-trade, values-auditing". Not diagnosed; likely a harness or fixture change since the ticket. The registry entry for JEG-1581 therefore describes a signature this module no longer shows first.
- Root cause (tokens half): `.v2-inj-chip` at `app/v2/v2.css:2810` is a bare selector with `font-size: 11px` inside the Fieldnotes layer.
- Suggested fix: scope the rule as `[data-design="fieldnotes"] .v2-inj-chip` and use 12px or the small-text token. Then re-diagnose the phase1 module separately. The v2 shell is retired from the site (JEG-1539), so no reader sees this; a retire decision from Jeremy is the alternative.

### JEG-1582 STILL-RED
- Test: `tests.test_v2_finder_fit_render.FinderFitRenderTest.test_fit`.
- Now fails: "the star's DDF Value does not respond to its CBS entry (gap -0.17 at 0.6 and -0.17 at 0.3)".
- Root cause: not established. A plausible reading (unconfirmed): `tests/_holds.py` pins CBS as always held (`PINNED_HELD = ("cbs",)`), and JEG-569 says no calculations run on a held source, so a check that expects DDF Value to move with a CBS entry can no longer hold. If so, this is a stale test premise, not a finder regression, and the original 1-for-2 package check no longer decides the result.
- Suggested fix: Jeremy's call per the ticket (regression or stale premise). Next step is the ticket's own bisect, run on this module alone.

### JEG-1584 STILL-RED (5 of 5)
- Modules: `test_v2_league_live_render`, `test_v2_league_shared_roster_render`, `test_v2_league_status_render`, `test_v2_league_phone_render`, `test_v2_league_tables_render`. All five fail, and all five are in the registry.
- Signatures match the ticket, so nothing has changed since 2026-11-08. The three timeouts are the pattern in `flaky-vs-real.md` section 2.1: a harness waiting on a page that moved after JEG-1539.
- Root cause (hypothesis, not proven): stale harness. `dist/v2/index.html` is a redirect stub; the shell is served at `/v2-app.html` (`tests/_dist_server.py`: `V2_SHELL_PAGE`, `V2_URL`). The shared-roster failure ("did not reach the store") and the phone contrast list may be real regressions in `app/v2/league.js` and need the per-module check the ticket asks for.
- Suggested fix: repoint each harness to `V2_URL`, rerun, and classify what remains. Retire the modules if the League tab is no longer shipped (Jeremy's call).

### JEG-1585 STILL-RED
- Tests: `test_v2_finder_box_render.test_one_box_per_side`; `test_v2_finder_groups_render.test_empty_receive_side_prints_no_null` and its guard.
- Same shape as JEG-1582: finder fixtures expecting a particular package or evaluation mix. The box message changed from `['(9)', '(done)']` to `['(done)', '(done)']`, so the finder output has drifted again since the ticket.
- Suggested fix: handle with JEG-1582, as the ticket proposes. One decision on the finder fixture premise settles all three.

### JEG-1586 PARTLY FIXED
Merged PRs from the ticket comments: #1398 (group A), #1400 and #1403 (group B), #1399 (heartbeat), #1404 (group G). Groups C, D-artifacts and F were left open at the last handoff.

Sample (29 names from the ticket; 3 did not match a module file):

| Result | Count | Modules |
| --- | --- | --- |
| Pass now | 13 | waivers_render, v2_nav_render, connector_inventory (A); source_probe, monitoring_coverage, rebuild_chain_bake (E); check_weekly_freshness, edge_drift_workflow (D env); article_discovery, render_sweep_shards (G); live_page_synthetic, espn_zeroed_staleness (B); connector_analyses_page (C) |
| Red | 11 | C data drift: value_check, build_waiver_board, nfl_universe (881, needs >1000), platform_spellings, connector_analyses (KeyError 'usatoday'). D missing artifact: expected_starts_model, score_lineup_values (`output/lineup-parameters.json` absent). F layout/a11y: v2_tokens, public_copy_no_vorp ("old pill back" not caught), source_link_urls. G: endpoint_parity (now "the value context did not change any values"; the string-key fix in #1404 is not enough) |
| Timed out | 2 | waiver_band_line (150 s; ticket says tracked in JEG-1511), v2_panels_render (300 s) |
| Name not found | 3 | phone_header, v2_a11y, v2_weight (module names differ; not searched further) |

Counts by class of the red sample: C 5, D 2, F 3, G 1. Class A and E are fully green, B green in the sampled modules. Class C and D results are the least reliable here (see the caveat).

### JEG-1594 FIXED
See the summary row. The ticket's literal premise (`_holds.py` dropping amber holds) is now handled by a different mechanism: a held chart is no longer skipped, it gets the scale check against its recorded anchor total, within `HELD_ANCHOR_BAND` of 25%.

### JEG-1604 OBSOLETE
GitHub Actions is off; the PR gate and the daily loads run on the Mac mini and Supabase. The step in `health-artifacts.yml` is dead config. A live-site served-artifact check, if still wanted, needs a new ticket on the local runner.

### JEG-1617 STILL-RED (part 1), part 2 inconclusive
- Part 1: `priorWeekInfo` in `app/v2/v2.js:3982` is unchanged. A search of `tests/` finds no test for "has not posted this week's chart yet". Fix: compare to `refWeek` and the Tuesday-flip week, and add a test for the generic fallback.
- Part 2: `tests.test_v2_panels_render` did not finish in 300 s, then in 840 s. The second run showed 18 errors and no failure text, because unittest prints tracebacks only at the end. So it is red or hanging here, but the FantasyCalc table-fit message is not confirmed. Run it on the Mac with `-v` for the cause.

## Registry cross-check
`docs/baseline-reds/registry.json` has entries for JEG-1581 (2), JEG-1582 (1), JEG-1584 (5), JEG-1585 (3). No entries for JEG-1586's modules, 1594, 1604 or 1617. A registry entry attributes a red; it never excuses one.
