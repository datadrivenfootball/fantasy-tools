## 2026-12-17 - JEG-1781: price an ahead chart on its saved view-week superflex list (engine half)

Decisions: Jeremy 2026-12-01 "Save superflex lists (Recommended)"; 2026-12-17 "Opus does the engine
(Recommended)". The pipeline half is PR #2522 (`natives_sf` in history weeks); this branch is based on its
head (91abacb80) with origin/main merged in, because #2522 is not merged.

**Rule.** During a week transition a chart serving a later week than the view (Tuesday: FantasyCalc on
Week N+1, view on Week N) is priced on its saved copy of Week N (JEG-1177). At a setting that uses
superflex values (`SF >= 1` or 2+ QB slots), that saved entry's `natives_sf` now overlays its 1-QB
`natives`, exactly as `native_superflex` does in the current week (sets every player it lists, adds
players only it lists; no overlay on an empty list). The prior week (VP-8) stays on the 1-QB list (spec
ruling 2026-10-09, unchanged). No new curve, tier or default.

**Files.** `pipelines/value_reference.py` (`snapshot_natives(..., superflex_values)`, passed only from
`Setting.week_view`), `app/trade-value-chart/assets/curve-widget.js` (`historyNatives` /
`weekNatives(..., superflexValues)`, passed only from `resolveWeekView`),
`supabase/functions/get-values/pipeline.ts` (`savedNatives(..., superflexValues)`, passed only from
`buildPipelineInput`'s view-week read), `tests/_edge_pipeline_runner.cjs` (`--history-dir`, test only),
`tests/_mixed_week_sf.py` (mixed-week replay), `tests/test_jeg1781_sf_view_week.py` (shard 1),
`docs/methodology.md` (VP-0), `docs/risk-register.md` (GAP-SF-SAVED-WEEK-ONE-QB).

### Verified (check named)
- `tests.test_jeg1781_sf_view_week`: 10 tests pass on the change; on the three engine files at the
  merge base, 12 checks fail (reference: superflex and 2-QB natives at all scorings; endpoint: superflex
  natives; page: FantasyCalc Indexed not one factor on the saved superflex natives at PPR/12/SF1,
  half/10/SF1, PPR/12/QB2). The page run also passes `value_check compare` against the reference on the
  mixed week at four settings (parity).
- Named done-when tests (`test_superflex`, `test_superflex_publisher_values`,
  `test_jeg1365_two_qb_superflex_values`, `test_jeg1366_two_qb_native_share`): 56 pass on today's data,
  and 56 pass on the mixed-week replay (view Week 14, FantasyCalc ahead on Week 15, saved Week 14
  `natives_sf` = the real Supabase qb_slots = 2 rows of bake fcwk14_2026-12-08t1319_v1 for PPR).
  Without the saved list (the state before #2522) the same replay fails one:
  `test_jeg1365 ... EndpointNatives.test_two_qb_league_reads_the_superflex_lists` (FantasyCalc's
  2-QB natives equal its 1-QB natives). Runner: a scratch script that writes the replay into dist/ and
  the data fixture, then restores both (`git checkout` of the fixture, then a sync).
- Value moves, Python reference (parity with the page shown above), PPR/12/SF1 (the published superflex
  setting) on that replay: 194 of 687 DDF Values move, 88 by 1.0 or more. Mean change 0.000 (fixed
  pie); RMS 5.53. By position (n, mean, RMS): QB 30, +9.71, 12.26; RB 69, -2.47, 3.80; WR 72, -1.58,
  2.44; TE 23, -0.29, 0.49. Top moves are QBs FantasyCalc values far higher in superflex: Joe Burrow
  42.34 -> 69.24 (FC 1-QB 4,741, SF 9,874), Josh Allen 39.52 -> 63.15, Dak Prescott 24.53 -> 45.15,
  Brock Purdy 25.77 -> 45.39, Patrick Mahomes 22.04 -> 40.35.
- Published values today: 0 move. No saved week carries `natives_sf` yet and no chart is ahead of the
  default view (served: CBS 13, FantasyPros 12, USA Today 12, the rest 15).

### Claimed, not confirmed
- Live effect needs #2522 merged and a chain capture. `merge()` skips a candidate whose fingerprint
  (1-QB `natives` only) matches the saved entry, so weeks captured before #2522 never gain `natives_sf`;
  the first week captured after it does. Backfill of older weeks is not part of either PR.
- The get-values edge function needs a deploy to serve the change (deploys ask first).

## 2026-12-20: spec reference gets the overlay (review condition)

- The 2026-12-17 high-risk review approved the engine change on one condition: on a trial merge of
  #2431 + #2522 + #2663, the spec reference (`pipeline_live`) and `value_reference` differed by a max
  DDF weight of 0.116 at PPR/12/SF1 (0 at SF0), because `pipeline_live.saved_natives` (added by #2431)
  read only the 1-QB list.
- `saved_natives(..., superflex)` now overlays the saved `natives_sf` exactly as `snapshot_natives`
  does (only over a non-empty 1-QB list; every listed player set, new ones added). Only the
  ahead-of-view call passes `uses_superflex_values(setting)` (SF >= 1 or 2+ QB); the prior week and
  every other read stay 1-QB. #2431's head (cedfab9eb) is merged into this branch because
  `saved_natives` exists only there; merge order (#2431, #2522, #2663) is unchanged.
- Parity (tests/test_jeg1781_sf_view_week.py `SpecReferenceViewWeekParityTest`, the mixed-week
  replay): PPR/12/SF1 max DDF weight difference 0.111638 before (the review saw 0.116 on its build),
  below 1e-12 after; SF0 0 both times. On the committed data all 13 spec settings are byte-identical
  before and after (no saved week carries `natives_sf` yet).
