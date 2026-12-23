# Draft tool learnings — per-file directory

One file per learning, named `YYYY-MM-DD-<slug>.md`. Each file holds one or a
few bullets with a ticket ID and date. Files sort chronologically by name.

## Naming convention

```
docs/draft-tool/learnings/YYYY-MM-DD-<short-slug>.md
```

Where `<short-slug>` is a 2–5 word kebab-case label matching the topic or
Linear issue (e.g. `vegas-pool-coverage`, `espn-stat-id-swap`).

## Entry format

```markdown
## YYYY-MM-DD - <topic / Linear issue>

- Finding one. (JEG-NNNN, YYYY-MM-DD)
- Finding two. (JEG-NNNN, YYYY-MM-DD)
```

## Rules

- **Add a new file; never append to an existing one.** Appending to a shared
  file causes merge conflicts on every other open draft PR.
- One file per session or PR. A session that touches multiple topics may use
  one file with multiple bullets, or split into separate files.
- `docs/draft-tool/learnings.md` holds entries up to 2026-12-21 and is no
  longer appended to. Add new learnings here as individual files.
