## 2027-01-01 - one lineup adjustment from the shared value logic (JEG-2394)

Contract: trace how each tool adjusts for lineup, design one adjustment from the shared value logic, test it against ESPN's superflex list.
Research and a switched-off function; no live number changes.

### Verified (check named)
- The plan, marks and method were committed (`96be916`) before the comparison ran: git history.
- Marks 1 and 3 missed, 2, 4, 5 and 6 met: `tools/lineup_restate_check.mjs` on lists downloaded 2027-01-01.
- One-QB Should sell unchanged at 8, 10, 12 and 14 teams, and Bid to unchanged by the method: the same script.
- Sanity cases, and that no page loads the file: `tests/test_lineup_restate.py`.

### Claimed, not confirmed
- The seat-order difference between the value build and the lineup pickers was read in the code, not measured.
- Full gate not run.
