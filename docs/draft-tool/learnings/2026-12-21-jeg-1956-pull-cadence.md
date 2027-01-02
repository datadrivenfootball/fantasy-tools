## 2026-12-21 - JEG-1956 (moved from learnings.md, JEG-2020)

- A health script that reads draft_pulls needs mockable fetch and an injectable clock to test both season windows offline; the stale limit is a function of the current month, not of the cron schedule itself (JEG-1956, 2026-12-17).
