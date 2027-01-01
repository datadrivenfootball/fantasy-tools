## 2026-12-21 - JEG-1958 draft tool Phase 2 feature flag module (PR 2658)

Contract: add one flag module for `/draft/` (`app/draft/draft-flags.js`): a `beta` query value lists the Phase 2/3 features that are on (for example `?beta=opponents,nominations`), off by default. Wiring into the board and the save link is a later PR; JEG-1958 stays open until that PR tests that a copied link reopens with the flag on.

### Verified (check named)
- Local gate passed on head 6a3db1657 (`draft-regate-queue.sh`, result in `~/ddf-runner/gates/results/6a3db1657d32b7909a0e1602f1cfb2e825539177`, 2026-12-21 05:02 UTC).
- Parsing and off-by-default: `tests/test_draft_flags.py` (registered in `tests/registry/draft_flags.txt`) covers `?beta=a,b`, empty, null and undefined input, and encode/decode.
- Bad values are harmless: the standard-tier review ran a node probe (whitespace, wrong case, `__proto__`, an HTML payload, non-string input, duplicates); none threw, unknown names only go to `.unknowns` and `console.warn`, and the module never writes to the page (PR 2658 review comment, 2026-12-21).
- PR 2702 (nominations) uses only `fromQuery` and `isOn`, and its copy of the module is byte-identical to this head (same review).

### Claimed, not confirmed
- The flag surviving the save/load link round trip in the live board: only the encode/decode unit test exists here. Preview mode and the Setup "Open" box do not yet carry the link's flags; the wiring PR must test this.
