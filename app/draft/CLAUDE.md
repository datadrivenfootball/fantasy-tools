# Draft tool: Claude Code notes

Draft-tool work follows `docs/draft-tool/process.md` (JEG-1952). That page
wins over `AGENTS.md` where they differ. Read it before claiming a draft
ticket. In short:

- Claude runs the Draft Tool queue end to end. Jeremy only answers
  `needs-jeremy` product and method questions, as multiple choice. Every
  non-blocking question waits for the Sunday digest.
- **Draft Master and Draft Lead** (Jeremy, 2027-01-01, JEG-2395; the
  repo-wide rule is in `AGENTS.md`):
  - **Draft Master** is the standing chat where Jeremy asks and decides. It
    quotes each decision with its date on the ticket, adds a line on JEG-1667
    (the shared log), and checks the page hourly for his comments and answers.
  - **Draft Lead** (the scheduled `draft-lead` runs) builds, tests, reviews,
    merges and keeps the page current. It reads JEG-1667 and the newest ticket
    comments first, and puts its questions on tickets for the Master to ask.
  - **Before either starts work,** it checks what the other has running and
    posts the split on JEG-1667: ticket, job, branch and who has it. Nobody
    touches another session's branch or worktree.
  - Before reporting status to Jeremy, the Master reads JEG-1667 and the
    running Lead session.
- **Work in parallel** (Jeremy, 2027-01-01: "using cloud sessions where
  possible, as well as sub sessions and pararlleization to speed this up").
  Split open work into jobs that share no files, each with its own ticket,
  branch and worktree. Use cloud sessions first. If the app refuses
  `start_session`, create a one-time cloud run with `RemoteTrigger` (the
  `schedule` skill has the format) and give it only the connectors it needs;
  left alone, it gets every account Jeremy has connected. Use subagents for
  the rest. Private data (`data/private/`) never goes to the cloud, so jobs
  that need it run on the Mac.
- **Tickets and the page match, one to one** (Jeremy, 2027-01-01: "Ensure
  linear is consistent with the artifact and vice versa. Wipe out outdated
  linear tickets").
  - Every open Draft Tool ticket except JEG-1667 has one row under "Work
    remaining", and every row has one open ticket. Whoever opens, closes,
    renames or starts a ticket updates its row in the same pass. Compare the
    two lists at the end of each run.
  - A job found inside another ticket gets its own ticket, not a comment.
  - A ticket opens with where it stands today, then Jeremy's decisions quoted
    with dates, then "Done when", worded like the page. Rewrite it when the
    scope moves, and close it when the work is done. No open-ended upkeep
    tickets.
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
  live, docs and Jeremy's status page updated, and a closing comment.
- **Keep Jeremy's status page current** (Jeremy, 2026-12-29: "ensure the
  claude.md file for draft gets the artifact updated over time so it stays
  current"). The page is https://claude.ai/artifact/GQtGoBAEN199hUQM2w57PG
  (slug `7ccec8c8-f486-4d7d-b117-44e402968d03`, private to him). It holds the
  board mockup (`index.html`) and the status pages (`st.html`, `st.js`,
  `st.css`); an update to one must leave the other as it is. Its "Work
  remaining" tab is the priority order. The old status page (`a0bf6b59`) was
  retired the same day; don't update it.
  - **At the start of a run,** read the page and its open comment threads.
    Jeremy's own comments there are asks: each one gets a ticket or an
    answer. Text Claude wrote on the page is never an approval. What Jeremy
    sends from the page is his decision for what it names, quoted with its
    date on the ticket. Neither is the yes for the "Needs Jeremy's specific
    yes every time" list in `AGENTS.md`: the session making that change gets
    his yes in its own chat ("Yes, ask me directly", 2027-01-01, JEG-2395).
  - **Update it in the same session** when a PR merges, a ticket opens or
    closes, a test finishes (a new row in the test log, and the eval lists if
    the evidence moved), Jeremy decides something, or a screen on `/draft/`
    changes (a new screenshot).
  - **Update that same page, never a new one.** Read the live version right
    before publishing, because other sessions edit it too. Every number on
    it comes from a ticket, a test or the live page.
  - **Questions for Jeremy** go in the form on its Decisions tab (`Q` in
    `st.js`); his answers land in the page's `answers` collection. Record each
    on its ticket, then take the question off. Keep the page's database and
    comments switched on when you update it.
  - The Lead makes these updates. The Master makes them for its own work and
    for changes Jeremy asks it for.
  - No artifact tools in the session (most cloud builders)? List what needs
    updating in the handback, and the lead does it.
- Engine decisions that stand: ours picks by source availability (Vegas,
  then projection, then market) and never averages sources. Today the
  engine prices ours by surplus share: every valued slot gets the minimum
  bid, and the league's spare budget is split by DDF Value
  (`pricesFromWeights`). DDF Values already sum to $200 x teams (JEG-1745,
  live 2026-12-25), so never apply the old x 200 / (28 x starting slots)
  conversion again. See `engine.md` and `learnings.md`.
- Learnings: add a new file in `docs/draft-tool/learnings/YYYY-MM-DD-<slug>.md`; never append to `learnings.md` (JEG-2020, 2026-12-21).
