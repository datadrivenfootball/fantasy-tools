# JEG-2278: Freshness page – three lines that could be wrong or missing

## Case 1 — newWeekHeld requires content_week proof (site.js)

`summarize()` now also checks `source_vintages[k].content_week > served_week` before
setting `newWeekHeld`. Without that field (or when it equals served), the page no longer
says "Week N arrived but is held back" — it falls back to "Not yet published". When
`source_vintages` is absent for a source, the old two-condition check is kept unchanged.

`find-page.js` reads `newWeekHeld` from `sum.rows` (populated by `summarize()`), so it
follows automatically with no separate change needed.

## Case 2 — value_check preserves chain hold's stage/detail (pipelines/value_check.py)

`update_chain_status` previously replaced `held_detail[root]` unconditionally, dropping
the chain hold's `stage` and `detail` fields. Now it matches `fidelity_hold.py`'s pattern
(PR 2795): `dict(detail.get(root) or {...})` — existing entries survive, new ones are
created only when none exists.

## Case 3 — projection sources missing from DDF Value week (freshness-page.js)

When `ddf_basis === 'projections'`, projection sources (espn, cbsros, razzball) that are
behind the site's shown week now get "Not in DDF Value right now." The shown week mirrors
the engine's weekState rule: newer week is used when `>half` of ALL eligible sources serve
it (not projections only); otherwise the page is still on the older week and no sentence is added.

A source is red-equivalent (excluded from the eligible count) when it is in the held list
and its `hold_severity` detail does NOT start with `fidelity:`. Amber-fidelity holds keep
the source eligible (matching value_reference.py's section_hold_level rule). Final sources
are included; in practice final chart sources also carry a red hold, so they leave through that.

`summarize()` now emits `iH` (source is in the held list regardless of freshness) and
`fid` (hold detail starts with "fidelity:") instead of the earlier `redHeld` boolean, so
`freshness-page.js` can apply the full rule at the page layer.

`renderBasis` now takes `sum` as a second argument; `go()` passes it via a closure.
