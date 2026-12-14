# Draft tool: Claude Code notes

Draft-tool work follows `docs/draft-tool/process.md` (JEG-1952). That page
wins over `AGENTS.md` where they differ. Read it before claiming a draft
ticket. In short:

- Claude runs the Draft Tool queue end to end. Jeremy only answers
  `needs-jeremy` product and method questions, as multiple choice. Every
  non-blocking question waits for the Sunday digest.
- One ticket, one `claude/JEG-xxxx-slug` branch off main, one small PR.
  Unfinished features ship behind a flag. No phase branches; never rebase a
  pushed branch.
- Stay in your lane's files (process.md, "Sessions and models").
  `draft-core.js` and `draft-app.js` belong to the board and UI lane.
- High-risk (Codex review): engine pricing, the simulator, the Vegas parser,
  `draft-pull`, migrations, DDF draft value, the opponent model and
  nomination math. Standard: board, roster, import and snake logic. Light:
  docs, CSS and copy.
- Merge only with `merge-pr.sh`, on the right gate at the exact head plus
  the tier's review. A merge deploys `/draft/`; check it live afterwards.
- Supabase: additive `draft_` changes only, each with a rollback file. Never
  touch the `mcp` function or anything outside `draft_`.
- Check pull health before claiming a ticket. Done means merged, checked
  live, docs updated and a closing comment.
- Engine decisions that stand: ours picks by source availability (Vegas,
  then projection, then market) and never averages sources. DDF draft
  value = DDF Value x 200 / (28 x starting slots). See `engine.md` and
  `learnings.md`.
