## 2026-12-17 - JEG-1790: two-tier calibration finds the feasible bench-share window directly

Contract: `calibrate_feasible`'s downward search (leg `pipelines/build_ddf_two_tier_leg.py`, twin
`pipelines/twotier_reference.py`) missed windows that start above a pass's first low midpoint
(e.g. (0.006, 0.009)) and raised. Compute the window in closed form, as
`pipelines/spec_reference/twotier.py` `feasible_window` does. Name the search floor in the error.
Published values must not change. Cloud session, branch `claude/jeg-1790-feasible-window`.

What changed:
- New `feasible_window(tier)` in the leg and the reference: pb = 0 at b_bench / (b_bench + b_start);
  ps = pb at (a_bench + b_bench) / total. The edge order flips when det < 0. With det != 0 the
  window is never empty (L >= H reduces to det <= 0), so None means a degenerate or missing tier.
- Both bisection passes ([0.01, requested], then [1e-4, 0.01]) now use the window: a failing
  midpoint at or below the window's lower edge searches up, not down. A search the old bisection
  won never meets such a midpoint, so it takes the same steps and returns the same float.
- When nothing is found, the error appends "no feasible bench share found searching down from
  <requested> to the search floor FEASIBLE_SEARCH_FLOOR=0.0001 (computed window ...)".
- Stale "mirrors curve-widget.js" comments fixed in both files (the browser copy is retired,
  JEG-508).
- `docs/risk-register.md` GAP-QB8-FEASIBLE: option B is noted as in review.

Decision (in the PR for review): the share picked inside the window is still the highest
feasible share the 20-step search reaches, not a closed-form edge minus epsilon. That keeps every
current share bit for bit. Picking the edge directly would move shares by about 1e-8.

### Verified (check named)
- New tests pass: `python3 -m unittest tests.test_calibrate_feasible_floor` (12 tests OK);
  `tests.test_ddf_two_tier_leg` (18 OK).
- Fails on origin/main: a scratch script ran origin/main's `calibrate_feasible` on windows
  (0.006, 0.009) and (0.06, 0.07), and both raised "economics break". On the branch they return
  0.0089999978 and 0.0699999046. The no-window case (2e-5, 8e-5) raises on both, and only the
  branch's error names the floor.
- Unchanged shares: `test_every_share_the_old_search_found_is_unchanged` replays the
  pre-JEG-1790 search on 3000 random tiers (seed 1790). Every share it found (over 500) equals the
  new leg's and the reference's exactly, as does the real 2026-12-01 TE tier.
- ESPN legs byte-identical: all 12 (3 scorings x 4 sizes) were rebuilt from in-repo
  `data/inputs/espn_projections.csv` with origin/main and with the branch, then diffed. Only
  `generated_at` and input paths differ.
- `python3.12 pipelines/value_check.py compare` exit 0 after `make sync` (all sources agree, 0
  differences). It ran with a scratch Python Playwright and
  CHROMIUM_PATH=/opt/pw-browsers/chromium_headless_shell-1243/... . The sync churn was reverted.
- `python3.12 pipelines/check_rank_guard.py`: pass, 12 checks, 0 inversions.

### Claimed, not confirmed
- CBS ROS and Razzball legs unchanged: their 2026-12-17 snapshots are not in the repo, so these
  legs were not rebuilt here. The Mac must rebuild and diff them.
- The PR gate (`ci/local/pr-gate.sh`) and `make validate` were not run (they need the Mac).
- The 12-combo sweep was not run. It is not needed if the legs are byte-identical, but that has
  not been confirmed for CBS ROS and Razzball.
