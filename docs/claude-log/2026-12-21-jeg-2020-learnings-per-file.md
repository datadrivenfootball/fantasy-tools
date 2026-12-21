## 2026-12-21 - JEG-2020 — one file per learning

Contract: eliminate merge conflicts on `docs/draft-tool/learnings.md` by
switching builders to per-file learnings under `docs/draft-tool/learnings/`.

### Verified (check named)
- `docs/draft-tool/learnings/README.md` created: naming convention, entry
  format, and the no-append rule stated. (file exists, 2026-12-21)
- `docs/draft-tool/learnings.md` frozen: pointer added near top; no existing
  entries moved or edited. (file diff reviewed, 2026-12-21)
- `docs/draft-tool/README.md` updated: table row for learnings/ added next to
  learnings.md row. (file diff reviewed, 2026-12-21)
- `app/draft/CLAUDE.md` created: one-line rule pointing builders to learnings/.
  (file exists, 2026-12-21)

### Claimed, not confirmed
- Existing open draft PRs still conflict on learnings.md until they are rebased
  or re-gated; this change only prevents future conflicts.
