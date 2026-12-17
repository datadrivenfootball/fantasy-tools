## 2026-12-17 - JEG-1481 isolated offline Versus Vegas view (part of JEG-1195)

Contract: rebuild the isolated, offline Versus Vegas page fresh from current
main (cc3ff7fd) on `claude/jeg-1481-versus-vegas-offline`, porting the useful
parts of the closed PR #1294 (`fe/JEG-1195-versus-vegas`, tip 8f26d427,
including the package-import fix 947b7233). Draft PR only.

Ported unchanged from 8f26d427: `app/versus-vegas/*`,
`pipelines/build_versus_vegas.py`, `tests/test_versus_vegas.py`. Not ported:
`.github/workflows/versus-vegas-preview-tests.yml` (Actions are off and
workflows are outside this ticket's Touches list) and the old branch's log
files. No shared live route, `make sync` wiring, writer, schedule, Supabase or
production data.

One test change: `tests/test_versus_vegas_render.py` asserted that the 4th row
showed `0 pts`. The page sorts by player name, so the real-zero fixture row
(Tight End) is 3rd and the 4th (Wide Receiver) shows `8 pts`. The assertion
was wrong, not the code. It now finds the real-zero row by name and checks
both its ECR and PropLine cells read `0 pts`. The 8f26d427 render suite had
never run green before this.

### Verified (check named)
- Before anything else, the adapter runs the shared weekly-input validator
  (`pipelines/lib/weekly_inputs_contract.validate`) and rejects input with
  errors: `test_contract_fails_closed_and_sources_are_pinned`.
- Only ECR weekly (`experts.ecr_weekly`, `fantasypros_ecr`/`fantasypros`)
  and PropLine (`vegas`, `propline`) are compared. ESPN never fills in:
  `test_absent_ecr_does_not_fall_back_to_espn`.
- Missing, partial and unresolved rows stay visible and unflagged:
  `test_partial_rows_visible_and_unflagged_in_every_scoring`,
  `test_old_content_and_unresolved_identity_stay_unflagged`.
- Raw ranks are never subtracted from points:
  `test_ranks_never_subtracted_from_points`.
- A real zero shows as `0 pts`, not as missing:
  `test_weekly_points_direction_and_real_zero`, plus the browser check.
- Isolated package import works (947b7233):
  `test_imports_as_package_with_isolated_python_path`.
- `python3.12 -m unittest tests.test_versus_vegas`: 17 tests OK.
- `RENDER_TESTS_REQUIRED=1 python -m unittest tests.test_versus_vegas_render`:
  2 tests OK. Python Playwright 1.66.0 ran in a scratch venv against the
  preinstalled `/opt/pw-browsers` headless shell (`CHROMIUM_PATH`). Covered:
  URL scoring/position/coverage/sort filters survive reload and back, no
  external requests, 390px and 1280px layouts in both design alternatives,
  44px controls, and escaped HTML in player names.
- I looked at the 390px compact screenshot once: all four rows show, with
  their reasons.

### Claimed, not confirmed
- `make validate` result: see the PR body and the JEG-1481 closing comment.
  The cloud run needed a scratch venv for Python Playwright, so it is not the
  Mac mini gate. The gate on the exact head is still needed.
- At 390px the placeholder header nav is clipped at the right edge ("Trade
  Recommen…") and page scroll width stays in bounds. This is a design
  follow-up for live-route integration, not fixed here.
- Not done, separate gates: live ECR/PropLine source activation (the
  weekly_fp_writer is dormant) and the S4 verified-play compute. The page's
  "Verified plays" section stays empty with its reason.
