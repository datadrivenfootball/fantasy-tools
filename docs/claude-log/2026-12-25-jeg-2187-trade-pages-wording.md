# JEG-2187, part 2: Build a Trade and Find a Trade say "this player" or "they"

Branch `claude/jeg-2187-trade-wording`, 2026-12-25. Follows #2806, which waited on #2804 for these files. Words only: no number,
layout or control changes.

## What changed
- Build a Trade: the suggested player button ("add this player") and the two "counts them at zero" lines.
- The message for shopping one player: "Is there someone on your roster you'd part with in return? By CBS Sports' trade chart Jahmyr
  Gibbs is about 56.5, ...". Two or more players keep their old words.
- Find a Trade: the pop-up text on the chart count.
- `tests/test_jeg1130_settings_copy.py` reads these four files too, and proves it fails on an old sentence in each script and on
  an invented one in Build a Trade's public-only text, which sits inside an HTML comment. `tests/test_learn_engine_parity.py` guards against the words Learn uses now.

## Left out
- `app/v2/audit-source.js:403` while #2787 is open.
- The AI tool's replies (`supabase/functions/mcp/`): they need a function deploy, so Jeremy's yes.
- The draft tool, `v2.js` and `shell.html`, and `learn/posts/manifesto.md`, as in part 1.

## Checks
- 56 test files that read these pages: 50 pass. The other six fail with the same errors when the built pages carry main's words
  (`test_build_lineup_card_render`, `test_find_engine_parity`, `test_find_natural_fit2_render`, `test_injury_flag_render`,
  `test_jeg1393_r7_wording`, `test_learn_engine_parity`).
- Public build: 35 render tests pass; privacy scan 0 findings.
