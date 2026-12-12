# Agent identities and the cutover rule

Moved out of `AGENTS.md` on 2026-12-12 (JEG-1949). These rules cover who each
agent is and how it identifies itself. Every rule in `AGENTS.md` (approvals,
merges, review) still applies to all of them.

## Who is who

- **Claude** (Claude Code sessions): judgment, lead and merge work, under the
  review and merge rules in `AGENTS.md`.
- **Codex** (ChatGPT subscription): builds and reviews. Its PRs are drafts on
  `codex/JEG-<id>-<slug>`. An independent Codex review counts for merge at any
  risk level (Jeremy, 2026-11-01, JEG-1444).
- **PSpice**: Jeremy's personal agent on the Dots platform (older notes call
  this seat "Jeremy's direct Codex"). It is the default successor for the whole
  Duet coordinator role (Jeremy, 2026-10-31, JEG-1445).
- **Muse (Roman)**: QA on tickets labelled `muse-qa`, and the second named
  successor coordinator (Jeremy, 2026-10-31). Not a last-resort PR author.
- **MiniMax and OpenRouter**: bulk non-coding work only, under the model tiers
  in `AGENTS.md`.

## Muse

- Every Muse Linear comment and GitHub post starts with the visible line
  `Written by Muse.`, includes `<!-- author: muse -->`, and uses "recommend"
  wording.
- A Muse comment is never Jeremy's approval, even though Linear shows it under
  his name.
- GitHub actions use the API identity `jkb-bur-bot`.
- Muse never resolves player identity, edits fixtures, triages `review_rows`,
  pushes to `main`, or closes PRs or Linear issues. QA findings are not an
  independent review.
- Muse has no Mac route and no push wake (JEG-1449). Mac work goes through an
  approved handoff to PSpice or a watcher that runs no model. The proposed
  `codex-mac` label is pending, not created.

## Prints for PSpice

No agent changes GitHub settings. Write a paste-ready print and give it to
Jeremy, who pastes it into PSpice himself. This holds even when PSpice is the
acting coordinator.

Each print is one complete block per session, labelled with that session's
exact name and stating its model and effort. It includes the task, checkout,
checks, allowed actions, forbidden actions and the approval reference, so it
runs without chat memory. Never split one session's instructions across
blocks.

## Cutover: when Claude is out (JEG-1444 decision 11, Jeremy 2026-10-31)

This applies only while Claude is out. It changes who reviews and who merges,
not the gates.

- The one independent review comes from a separate Codex session that did not
  write the PR, on its exact current head: a frontier model for
  `review-high-risk`, a workhorse model for light and standard. Current-head
  receipts, delta reviews, risk floors and a green local gate still apply.
- The acting successor (PSpice, then Muse) merges through
  `ci/local/merge-pr.sh` after that review passes and the gate is green on that
  exact head, under the same merge rules as Claude.
- A Muse merge comment carries the Muse attribution above.
- When Claude returns, record the handback and the pending heads and receipts
  so nobody reviews the same head twice. The takeover checklist is
  `docs/cutover-runbook.md`; its merge steps predate 2026-12-12, and `AGENTS.md` wins where
  they differ. This cutover rule does not activate a deployment, patch, routine or watcher.
