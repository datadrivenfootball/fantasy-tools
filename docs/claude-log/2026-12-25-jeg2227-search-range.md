# JEG-2227: Values page rank-range bugs during a search

**Branch:** `claude/jeg-2227-search-range`  
**Date:** 2026-12-25

## Bugs addressed

### Bug 1 — range that does not start at 1 hides the best search hits (fixed)

**Root cause:** `syncRanks` applied `ranks[0]` (e.g. 5) as `lo` even when a search was active, so only
hits ranked 5+ were shown when the reader's range started at rank 5.

**Fix:** When a search or position filter is active, `syncRanks` now forces `lo = 1` unless `slo` records
that the reader explicitly moved lo in the current filter context. `slo` is a `[filterKey, lo]` pair set
in the `low`/`low-number` oninput handler when a filter is active; it is cleared whenever the filter key
changes (new search text or position change). This means: switching from "brown" to "jones" resets lo to 1
for the new search; clearing the search restores `ranks[0]` (the reader's saved lo).

**Variables added:** `let slo = null;` (line 66, after `let ranks`)

**Verified (test named):** `test_the_ranks_on_show_come_back_after_a_search_or_a_filter` —
five assertions updated from `lo=5` to `lo=1`, passing 5/5 at widths 1280 and 375.

### Bug 2 — full-screen pinch at U-player zone jumps to ranks 1–3 (fixed)

**Root cause:** `fsPinch.mid` was set to `mid.rank` which could be a U (unpriced) player whose rank
exceeds `high.max` (priced count). When `m > hi0` and `f < 1` (second finger approaches first after
starting far apart), `hi = round(m + (hi0 - m) / f)` goes deeply negative, is clamped to the pool end,
then the min-gap adjustment forces hi = 3.

**Fix:** One-line change in `fsDown`: `curHi = +$('high').value`; `fsPinch.mid` is now
`Math.min(mid.rank, curHi)`. This clamps mid to the current display hi, so `(hi0 - m) = 0` and hi is
numerically stable at `curHi` regardless of f.

**Verified (test named):** `test_fullscreen_pinch_does_not_collapse_range_during_search` — dispatches two
PointerEvents that collapse to the same point (f → 0.05) with the center at the right edge of the chart
(U-player zone). Old code: `hi = 3` (< priced). New code: `hi = priced`. Passes 5/5 at both widths.

### Bug 3 — lower then raise hi during search loses the original hi (not fixed)

**Left by #2832.** With range 5-40, search "brown", lower hi by 1 (to `hits`), raise back to `hits+1` (=
9 → 10, but `lastRank(9)` with the pool end at 9 returns `countHigh()` = 25, not 40). A `savedHi`
approach would require distinguishing "undo" from an intentional permanent change — state we do not track.
Not simple to fix without introducing worse edge cases. Noted on the ticket.

## Tests that mention values-chart.js

- `tests/test_jeg2215_values_range_render.py` — Verified (5/5 at both widths, two test methods)
- `tests/test_public_site_render.py` — Verified (`-k "values"` 16 passed, `-k "values_rank or fullscreen_pinch"` 2×5/5)

## Claimed, not confirmed

- `make sync` skipped (pre-existing failure on `origin/main` at `sync_week_history`; confirmed identical failure before this branch's changes). `dist/` populated by copying main-repo dist and updating `dist/values-chart.js` from `app/next/values-chart.js`. Public build (`make sync-public`) ran clean (1816 files).
- Full-screen requestFullscreen() not tested; `DDFValues.fs.open()` opens the overlay without it, which is what the test uses.
