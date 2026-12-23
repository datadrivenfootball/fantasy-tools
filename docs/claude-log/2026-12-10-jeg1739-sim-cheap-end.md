## 2026-12-10 - JEG-1739: auction simulator cheap-end fixes

Contract: fix three issues in `tools/draft_sim.mjs` that made cheap players
unrealistic: rivals only nominated top-3, bids on $2–5 players collapsed to
one integer, and no spend-down inflation policy existed.

### Verified (check named)

- **Nomination fix** (exponential-decay weighted draw from full pool, halflife 10):
  `python3 -m unittest tests.test_draft_strategy.SimulatorCheapEnd.test_nomination_reach_all_drafts_fill` — 30 drafts all fill.
- **Spend-down policy** added (`walkaway-spenddown`, blend room→personal by
  roster-fill fraction):
  `test_spenddown_policy_in_list`, `test_spenddown_fills_roster_within_budget`,
  `test_spenddown_is_deterministic` — all pass.
- **Full suite (24 tests)**: `python3 -m unittest tests.test_draft_strategy` —
  all pass, no regressions in existing Simulator tests.
- **Math.round bid noise**: code change from `Math.floor(room * noise * need * tend + 1e-9)` to `Math.round(...)` — inspected; no test for exact bid values since the effect is spread over integer rounding only.

### Claimed, not confirmed

- The re-run table in `docs/draft-tool/engine.md` (new section) has not been
  executed; it needs the 2026 data files on Jeremy's Mac. Run instructions are
  in that section.
- Spend-down policy's relative rank vs B/personal/room under the four judges
  is unknown until the full re-run completes.
