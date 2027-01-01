## 2026-12-24 - Sunday captures: a refused source no longer costs the other its copy (JEG-2137)

Contract: both Sunday workflows chained the CBS pull, the Razzball pull and the capture, so one refusal lost both
sources' copies, and a missed Sunday copy cannot be taken later. Pull each on its own, save what arrives, still end red.
PR #2754, merged as 5c5923687.

### Verified (check named)
- `tests.test_projection_capture_sunday_jeg1377` (20 tests, now in the PR gate through
  `tests/registry/projection_capture_sunday.txt`): runs both workflows' own scripts with either source refused, an
  unreadable snapshot, a retry that recovers, a failed capture, and dry mode. With main's workflows nothing is captured.
- Dry run of `projection-capture-sunday.yml` on 652c1fedc (run 51521807548): CBS 1,098 rest-of-season and 2,187 weekly
  rows, Razzball 1,653, each over its floor of 300; nothing written.
- Independent review (Opus agent), approved at 652c1fedc.
- Live deploy: pages.yml target 5c5923687 succeeded, and the live page carried that stamp.

### Claimed, not confirmed
- The first real Sunday run with these scripts: 2026-12-27, 15:30 UTC.
- Known and left: if one source is saved on the first try and the other on a later try, while the first is then
  refused, the run ends red with both stored. `check_projection_captures.py` decides whether a copy is missing.
