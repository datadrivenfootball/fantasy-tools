## 2026-11-30 - JEG-1760 Values chart: stars for your players, "More sources" alignment

Contract: every plotted player on your team gets a star on the Values rank chart, on every checked series, at every
count and zoom; "More sources" lines up with the Sources row at desktop and phone widths.

Root cause (stars): the chart drew no per-point star. The only star was a "★ " prefix on a DDF-series name label
(app/next/values-chart.js render(), label priority `o.p.star&&(o.p.ddf>=30||n<=12)`), tried only for your players at
DDF >= 30 once more than 12 are shown, and silently dropped (`if(!pick){if(pri>0)return;...}`) when it collided with any
series line or another label. With three series at count 25 most labels collide, so the legend showed "★ Your players"
(the roster read had matched) while no point had a star. The roster read was not the cause here: the legend is shown
only when at least one roster key matches a plotted row.

Root cause (alignment): `.values-section summary{min-height:38px}` (44px on touch/phone) gives the "More sources"
summary a tall box, but a list-item summary puts its text at the top, about 8.5px above the label text beside it.

Fix: a star marker (path.vstar) on each of your points on every checked series; setYours also syncs the legend; the
legend glyph uses the table's star colour; the summary gets a line-height matching its min-height (tap target kept).

### Verified (check named)
- tests/test_values_chart_your_stars_render.py fails on origin/main (3/3: no vstar marks; summary 8.5px off) and passes
  with the fix: stars on every series at counts 25/50/100/All, zoomed to ranks 11-24, after Reset zoom, at 375px; More
  sources centred within 2px at 1280px and 375px.
- tests.test_values_chart_fullscreen_render, tests.test_values_page_engine_parity, tests.test_values_swap_routes: OK (25).
- `tests/registry/run.py --shard 3` with the 3.12 venv on PATH: OK.
- Screenshot at 1280px: stars on DDF, CBS and Trade chart average points at ranks 3, 10, 18, 24.

### Claimed, not confirmed
- Jeremy's own roster was not available; the cause is shown with a seeded league whose players rank 3, 10, 18, 24.
- JEG-1744 (normalize drops ownTeamId) can still leave the star set empty for some saved shapes; separate ticket.

## 2026-11-30 - JEG-1760 review follow-up: star vs Override diamond

Review finding on #1622: the star was drawn after the Override diamond, on the same spot and in nearly the same
colour, hiding it. On an overridden DDF point the star now sits up and left of the diamond (the Override label is to
the right); other series are unchanged.

### Verified (check named)
- test_star_and_override_diamond_both_read fails on c486daa69 (star covers 98% of the diamond's box) and passes after
  (<= 10% overlap, star within 3 radii of its point) at 1280px and 375px; the full file passes (4 tests).
- tests.test_values_chart_fullscreen_render, tests.test_values_zero_override: OK. Registry shard 3: OK.
- Screenshot at 1280px with an override on rank 10: diamond, base circle, Override label and star all visible.
