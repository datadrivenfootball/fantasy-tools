# 2026-12-24: the strictest hold on a source stands (JEG-2182, JEG-2183)

Contract: an amber pulse hold must not replace a red chain or value-check hold, and a hold that turns red for the
same reason must start a data update.

Which holds persist: the fixture carries them to the next run. Each run then decides them again in a fixed order, the
chain (every source ends promoted or held), the value check, the pulse. Only two things carry a hold through a run
undecided: a value check that could not compare ("holds left as they are") and an unreadable pulse. The chain and the
value check write red holds only. So one rule in the last step is enough, and no second field: a fidelity hold is not
written over another owner's hold that is at least as strict. An equal one stays too, because of the value check case.

### Verified (check named)
- `tests/test_strictest_hold.py`: every owner, order and level pair, and several runs in a row through
  `isolate_hold`, `value_check.cmd_hold` and `fidelity_hold.cmd_apply`. 10 of its 14 tests fail on the code before; the
  other four cover what already worked.
- `tests/test_rebuild_chain_pulse_conflict.py`: a red the chain already holds publishes; a pulse landing between push
  tries is judged by the next try, both ways.
- No published value changes: old and new code on main's fixture, status and pulse of 2026-12-24 (pulse 22:57 UTC) give
  identical fixture and status.
- History: 1,046 fixture updates from 2026-10-09 to 2026-12-24, comparing the chain's own result in the status file with
  the hold in the fixture. Two cases, both FantasyCalc (2026-12-13 01:04 UTC, 2026-12-14 16:12 UTC). No value-check hold
  was ever published in that time.
- JEG-2183 on 959 pairs of consecutive pulses: 573 asked for an update before, 576 with the new rule. The three extra
  (2026-10-19 ESPN, 2026-11-02 and 2026-11-25 Razzball) are single changes, none followed by a flip back.

### Claimed, not confirmed
- The replay cannot show how the pulses after an extra update would have looked, only the ones that happened.
