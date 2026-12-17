## 2026-12-11 - JEG-1908 public page build, lane C1 (site-wide, Home, Values, Learn)

Contract: first PR of the public page transform (spec `docs/public-build-spec.md`, row C). It adds
`pipelines/build_public_site.py`, which writes `dist-public/` from the live sources using fences, a pinned string
table, the public engine adapter and the JEG-1905 data. It also adds the fences C1 needs and the Market Consensus
notice (Jeremy, 2026-12-11). The private `dist/` must not change beyond comment text.

### Verified (check named)
- `python3.12 pipelines/build_public_site.py` (full grid, cached data) writes 1,761 files with 0 findings. Every check
  passed: allowlist, engine and islands, absolute links, placeholders, noindex, `node --check`, and the denycheck scan
  outside `pending`.
- `tests/test_public_build.py`: 18 tests pass under the venv's pytest and under bare `python3 -m unittest`
  (`PUBLIC_BUILD_REQUIRED=1`). `python3 tests/registry/run.py --shard 2` runs it.
- Private `dist/`:
  - Two `sync_dashboard_artifacts.py` runs on the same commit, before and after the fences.
  - 22 of 2,103 files differ. With the fences taken out (`apply_fences(public=False)`), 14 are byte-identical.
  - The other 8 are `generated_at` stamps (5 files), the freshness report's `changed_since_prior_report` run state,
    and one added comment line in `site.js` (in `dist/` and `dist/next/`).
- `value_check.py compare --rerun-engine --strict`: verdict agree, 983,190 values compared.
- The public adapter's `meta().asOf` is now the date: `tests/test_public_engine_parity.py` passes (4 tests).
- Learn and Values lanes (subagents): fence-free private form equals HEAD for all 8 edited files. A headless run of the
  public Values and Learn pages against the real adapter and a real cell showed no console errors and no fetch outside
  `data/`.

### Claimed, not confirmed
- The C2/C3 shared scripts that Values loads (`v2/finder.js`, `trade.js`, `team-summary.js`, `ddf-league.js`,
  `v2/workspace.js`) still carry source names. The manifest lists them as `pending`, and the scan skips them.
- Rendered parity with v9 across all 18 views is PR-E's render test. In C1 only the subagents' spot checks cover it.
