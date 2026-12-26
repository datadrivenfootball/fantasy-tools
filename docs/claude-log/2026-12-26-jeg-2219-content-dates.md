## 2026-12-26 - Draft pull health: content dates for ESPN and ADP / JEG-2219

Contract: `tools/draft_pull_health.mjs` gives every draft source a content age, and an
old or missing one fails in draft season. Read-only: no migration, no `draft-pull` change.

### Verified (check named)

- `tests/test_draft_pull_health.py`: 56 pass, 8 of them new for ESPN and ADP.
- Live run, 2026-12-26: `draft pull health: OK fantasypros_ecr ok 23.3h content 107.4d;
  espn ok 23.3h unchanged 9d+; ffc_adp ok 23.3h content 104.4d`, about 4 seconds.
- Three older tests asserted that ESPN and ADP never have a date and never fail. The
  rule changed with this ticket, so they now assert the new one. Other sample rows
  gained a date so each test still fails for its own reason.

### Claimed, not confirmed

- That ESPN's average price and ADP move at least every 3 days in August. They moved
  daily in late November; no August pulls exist yet.
