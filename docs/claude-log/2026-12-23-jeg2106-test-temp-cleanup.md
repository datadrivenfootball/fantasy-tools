## 2026-12-23 - Tests delete their temp folders (JEG-2106)

Contract: two tests left temp folders behind on every run, which had grown to 2,403
folders (6.4 GB) on the Mac mini. Each now deletes its folder when it is done with it.
No assertion changed.

- `tests/rendered_gate/gate.mjs`: the two injected site copies are deleted after each
  check, also when the check throws.
- `tests/test_fractional_seats_stability.py`: the unpacked pinned data is deleted once
  `Inputs.load` has read it into memory.

### Verified (check named)
- `node tests/rendered_gate/gate.mjs dist` with a private TMPDIR and the date pinned to
  2026-12-06: old and new both pass (12/12 shapes, both self-tests caught). Old leaves
  2 folders, new leaves 0.
- A check that timed out inside an injected copy also left 0 folders.
- `python -m unittest tests.test_fractional_seats_stability`: 4 tests pass, 0 folders
  left. One `_pinned_inputs()` call leaves 1 folder on the old code, 0 on the new.

### Claimed, not confirmed
- A process killed outright (SIGKILL) can still leave a folder. Not tested.
