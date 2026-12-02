## 2026-12-02 - JEG-1824 staging site tooling

Contract: write the /staging/ build tooling fresh against main (Jeremy, 2026-12-02 19:03 UTC, option A), with no sign-in code. The signed-in app arrives with PR #1681 on the `staging` branch.

### Verified (check named)
- Assembly copies a built site to dist/staging/, adds noindex to every page and the `_headers` block, and drops robots/sitemaps: `python3 -m unittest tests.test_staging_assemble` (8 tests, OK).
- The CLI loads: `python3 pipelines/build_staging_site.py --help`.
- Deploy script syntax: `bash -n ci/local/deploy-cloudflare.sh`.

### Claimed, not confirmed
- `make validate` did not pass: it stopped in `test-core` with superflex negative-check problems (e.g. `superflex importer negative`), in code this PR does not touch. The `baseline_reds --context local` rerun was stopped by the 30 minute background limit before it reported, so whether those reds are baseline is not established.
- The deploy step has not been run, and no `staging` branch exists, so `build --ref origin/staging` has not been exercised end to end.
- When #1681 later merges into `staging`, `pipelines/build_staging_site.py` will be an add/add conflict; resolve by taking #1681's version, which is a superset (it adds build_account and stamp_assets).
- Cloudflare honouring `dist/_headers` for `/staging/*` is not checked live.
