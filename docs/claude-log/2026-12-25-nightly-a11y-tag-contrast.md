## 2026-12-25 - Nightly red: value tags too faint on tinted cells

Contract: find why `test_v2_a11y_render` fails some nights on live data, and fix the cause.

Cause: "◐ 1 source" and "≈ estimated" used colours chosen for a white card, and both sit on tinted cells. In light mode
they fell to 3.49:1 and 3.64:1 (4.5:1 needed). The test failed only in weeks when a player with a tag landed on a dark
enough tint: 200 texts on 12-23, 4 on 12-24, none in the nightly run between. The late-data "Stale" badge had the same
fault in dark mode (3.30:1): its token `--v2-warn` was never defined. All three now use `--ddf-warn-ink` / `--ddf-muted`.

### Verified (check named)
- `tests.test_v2_a11y_render` and `tests.test_v2_a11y_batch1_render` pass on live data (main e50ca006c) and on the
  pinned snapshot.
- The test now puts both tags on every tint and the badge on its bar, so it no longer depends on the week. It fails on
  main's v2.css with both data sets; each old colour is one of the guard's broken builds.

### Claimed, not confirmed
- The full gate was not run. The v2 shell is build-only since JEG-1539, so no published page shows these tags today.
- The "show change" line (`.delta`) uses similar colours on the same tints. It is off by default and was not measured.
