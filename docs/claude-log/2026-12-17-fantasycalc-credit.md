## 2026-12-17 - JEG-1544 FantasyCalc credit on the private site

Contract: credit and link FantasyCalc on every built page of the private live site that shows its values or DDF Value, test it, re-read the terms, audit the call rate. Edge Function attribution is a child ticket.

### Verified (check named)
- Terms re-read: rendered https://fantasycalc.com/terms-of-usage and /api-docs in headless Chromium (the static HTML is an empty app shell). Terms now say effective 2026-10-10; changes are in the GAP-FANTASYCALC-TERMS row.
- `python3.12 -m unittest tests.test_fantasycalc_attribution`: failed against the dist/ built from unmodified main (pages missing the link), passes after the change on a fresh `make sync`.
- `make sync` ran locally to the end without local-only data blockers.
- `app/v2/v2.js` is touched by open PR 2473 (and 1473), so the credit is in shared page sources instead: footers of every `app/next/*.html` root page, `app/inspector/shell.html`, `modules/dashboard.html`, `modules/consolidation.html`, `app/next/research/trade-value-audit.html`, the legacy `app/trade-value-chart/index.html` footer.
- Footer credits in `app/next/` sit inside `<!--<private>-->` fences, which `pipelines/build_public_site.py` removes; `app/public-preview/` and `dist/answers/` are untouched.

### Claimed, not confirmed
- The public build still passes its source-name check with the fenced footers (`pipelines/build_public_site.py` not run here).
- `app/values-explainer/template.html` is unchanged, so `make values-explainer MARK_REVIEWED=1` was not run. Playwright for Python is not installed here, so `dist/value-logic/index.html` was not built and the test could not check it. Its visible text mentions sources; whether it needs its own credit line is open.
- The terms ask for attribution "near the displayed data". A footer is visible and in the initial HTML, but may not count as near. Open question for Jeremy.
- Call rates come from reading the repo's schedules (pg_cron migrations, workflows), not from live `cron.job` rows.
- Live check (`verify_live.py` and the site) after deploy is not done.
