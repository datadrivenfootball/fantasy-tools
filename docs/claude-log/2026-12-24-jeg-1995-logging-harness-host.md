## 2026-12-24 - Logging-contract harness uses the current site host (JEG-1995)

Contract: the harness for the get-values logging contract still served the site from the host used before JEG-1748, so
the check failed with a 500 on main. PR #2667, merged as cd3ada58c. Test harness only.

### Verified (check named)
- `python3 -m unittest tests.test_jeg_1061_logging_contract` on merged main (cd3ada58c): 2 tests pass.
- Independent review (Opus agent), approved at 170cd9087: main's harness fails with the 500; the new one passes and its
  self-test catches 21 mutations. The merged head added only a merge of main (same patch-id).
- Live deploy: pages.yml target adbc0d145, which contains it, succeeded, and the live page carried that stamp.

### Claimed, not confirmed
- Nothing checks the default site address in `handler.ts`: the harness always sets it, so a wrong default would pass.
