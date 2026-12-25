# JEG-2187: reader pages say "this player" or "they", not "him" or "his"

Branch `claude/jeg-2187-they-wording`, 2026-12-24. Jeremy's rule is from 2026-10-29 (JEG-1130, audit decision 10). Words only: no
number, layout or control changes.

## What changed
- Learn (glossary and How the numbers work), Values and Find a player, Buy / Sell, Team, Partners, Pick players, the offer message,
  the projections notice, the values explainer and the trade value audit article.
- `config/public_build/strings.json`: the same words in `find` and `replace`, so the public build still matches. The `decision`
  notes keep their old quotes.
- `tests/test_jeg1130_settings_copy.py` now reads 19 reader page files and the public table for he/him/his outside comments, and
  proves it fails on four old sentences. Eight other test files quote the new words.

## Left out
- Build a Trade and Find a Trade (`build-trade.js`, `build.html`, `find-page.js`) until #2804 merges.
- `app/v2/audit-source.js` while #2787 is open. `app/v2/v2.js` and `shell.html`: readers do not see that page.
- The draft tool (15 places), another lane's files.
- One method note in `trade-value-audit-data.json`, written by a pipeline.
- `app/public-preview/`: the record of the wording Jeremy approved, no longer the source of the public site.

## Checks
- 93 test files that read these pages: 84 pass. The other nine fail the same way on main's pages at `30f5b96cf`
  (`test_analytics_privacy`, `test_build_lineup_card_render`, `test_injury_flag_render`, `test_jeg1393_r7_wording`,
  `test_learn_engine_parity`, `test_team_partners_estimates`, `test_v2_how_render`, `test_values_chart_your_stars_render`,
  `test_values_page_engine_parity`). A test that already fails can hide a stale quote,
  so every quoted he/him/his in `tests/` was read by hand; one hidden quote was found that way.
- Public build: 175 tests pass (1 skipped); privacy scan 0 findings.
