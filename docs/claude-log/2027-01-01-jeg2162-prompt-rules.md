## 2027-01-01 - JEG-2162: the AI prompt states the tool's real trade rules

Contract: put in the wording Jeremy approved on 2026-12-29 ("A: Use the new wording") for the AI prompt's package rule,
its DDF Value rule and Find a trade's uneven-count note, and tie the prompt to the code.

**Where the prompt lives.** Five source pages carry the same full prompt: `app/next/` `ai.html`, `connect.html`,
`find.html`, `index.html` and `values.html`. `ai-instructions.html` is built from `connect.html`. The public site swaps
the whole prompt for `config/public_build/prompts/ai-prompt.txt`, which never stated either rule, so only the
`private_sha256` pins in `strings.json` changed.

**What the code does.** `find_trades` and `find_trades_league` both pass `minChartsFor` to the search: 3 charts, or all
of them with 1 or 2 priced. `trade_targets` lists single players by value and has no chart rule. DDF Value averages
the current charts, and the projections under 2 (`MIN_CURRENT_CHARTS`).

### Verified (check named)
- `tests/test_jeg2162_prompt_rules.py` reads the numbers out of all five prompts and compares them with `minChartsFor`,
  with what the search really lists for 1 to 4 priced charts, and with `MIN_CURRENT_CHARTS`. It fails on the old text, on
  a changed prompt number, and on a changed rule in `find-trades.ts`, `finder.js` or `value-model.js`.
- `make sync` and `make sync-public`: the new prompt is on the five built pages and `ai-instructions.html`. No page of
  the public build has the old or the new package rule, and it does have the new card note.
- 24 affected test files ran on fresh builds: 22 pass. `test_find_held_chart` skips its 3 tests, because week 17 has fewer
  than two analyst charts. `test_public_site_render` fails one test,
  `test_values_a_search_has_a_range_of_its_own` ([1, 1, 11, 11] against [1, 1, 9, 9]), and fails the same way on a public
  build of main's files. That build differs from this one only in `find-page.js` (the card note).
- `test_public_build` and `test_find_held_chart` failed when run at the same time: the second rebuilds `dist/` under the
  first. Each was rerun alone.

### Claimed, not confirmed
- With no current projection either, DDF Value stays on the charts (`vpDdfBasis`). The prompt leaves that case out.
- A package with a player some charts do not price still needs 3 charts (when 3 or 4 have prices that week), so
  "have prices" means that week, not that package.
- Find a trade's intro ("at least one trade chart ... Averages use 3 sources") is unchanged: the page's own search does
  use one chart. "Averages use 3 sources" is loose: the analyst average uses 2 while a chart is on hold.
- The full gate has not run.
