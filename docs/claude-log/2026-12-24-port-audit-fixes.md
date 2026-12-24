# Ported audit fixes (JEG-1796) — 2026-12-24

Old branch: `origin/claude/project-thread-6h6y1m` (1,548 commits behind main when ported).

## Changes ported to PR A (claude/jeg-1796-audit-fixes)

- **JEG-1806** (`app/next/site.js`): one typed team no longer counts as a kept league; `pasted.teams.length > 1` guards the info() branch.
- **JEG-1807** (`app/next/values-chart.js`): Inspect on a riser/faller outside the top-N chart switches to All before opening the card.
- **JEG-1802** (`pipelines/build_root_pages.py`): `check.html` and `trade.html` stubs added to `ROOT_FILES` so old links get published and forward to `build.html`. (`app/trade-value-chart/404.html`): inline script adapts home link for GitHub Pages vs Cloudflare.
- **JEG-1805** (`app/next/values.html`): FantasyCalc methodology line shortened; 0.0/dash legend changed from prose to a two-item `<ul class="vlegend-zero">`.
- **JEG-1814** (`app/next/values-chart.js`, `app/next/values-search.js`): `rosterNote()` function added; off-roster status shown on Find a player card; 0.0 value replaces comparables list with explanatory note.
- **JEG-1809** (`app/next/values.html`, `app/next/values-chart.js`, `pipelines/sync_dashboard_artifacts.py`, `.github/workflows/live-page-synthetic.yml`): `updatedChip()` function + `vchip-updated` span show "Data updated Mon D, h:mm AM/PM"; `build_tag()` now uses `format-local` with `TZ=America/Chicago`.
- **JEG-1815** (`app/next/build-trade.js`, `app/next/connect-entry.js`, `app/next/connect.html`, `app/next/tradechart.js`): one-sided trade prefill names the side; switching platform clears the league box; Sleeper Next reads "Enter your Sleeper username"; trade check result uses shown two-decimal totals.

## Dropped

- **JEG-1810** (`8417b23f9`): freshness four-charts lede already in main (merged via JEG-2102 / #2739). The `FreshnessSaysFourCharts` test class was kept since it passes on main.
- **JEG-1812** (`1c0386c36`): AI guide page — moved to separate PR B (claude/jeg-1812-ai-guide-page).

## Adaptation notes

- 404.html: main's href was `/` not `/fantasy-tools/`; script inverted to set `/fantasy-tools/` on GitHub Pages paths. Test updated to match.
- values.html: main has `<!--<private>-->` tags and other post-Dec-10 additions; only the specific methodology text and chip span were changed.
