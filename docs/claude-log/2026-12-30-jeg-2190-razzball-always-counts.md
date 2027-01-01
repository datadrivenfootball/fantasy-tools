## 2026-12-30 - JEG-2190: a low Razzball number always counts

Goal: replace the 60% cutoff that dropped a low Razzball number (Jeremy, 2026-12-30, "B"), before Thursday's final
values. Draft PR; it merges only after his yes to the before-and-after list.

### Verified (check named)
- Backtest, five fixed rules, committed before any score (`f1060056b`): `tools/research/razzball_cutoff_backtest.py`.
  Counting the number has the smallest squared error on the 381 deciding player-weeks: 61.45 against 64.27 for the
  hold (-2.82, 95% interval -4.61 to -1.22).
- The real bake, run twice on the saved rows of the 2026-12-30 build. With the ratio at 0.60 it gives the committed
  ESPN, CBS and Razzball rates and holds on every row it shares with that build (1,082 of 1,253; the rest are players
  my offline registry lacks, one with a rate). With it at 0 the only change is the 29 held players' numbers.
- `pipelines/value_check.py compare` on both builds, 25 league formats: the page's engine and `value_reference.py`
  agree on every value. `spec_reference` agrees on DDF Value for full and half PPR, 12 teams.
- The engine's list equals the one from the backtest step to the shown decimal: 69 players move 1 or more in full
  PPR, 6 in half PPR.
- Why unheld players move: putting back only Lamb, Tate, Evans and Samuel moves 62 others by 1 or more; putting back
  the other 25 moves none. Those four raise the Razzball list's waiver line for receivers from 5.57 to 6.15.
- `tests/test_jeg2190_razzball_always_counts.py` fails when any one engine, or the page's copy of the row, reads
  "nobody held" as "not known", when the bake stops writing the field, and when the ratio is 0.60.

### Known limits
- Between the first bake after the merge and its deploy, the live chart still lacks the 29 players. A pulse run in
  that window is red (checked with the pulse's own stage on fixed inputs) and hides Razzball until the next run.
- The pulse's star check (`SENTINEL_LOW_RATIO`, 55%) now sees a star Razzball cuts for missed games, and turns
  Razzball red for everyone. Lowest on this build: Josh Allen, 63%.

### Decision, 2026-12-31
Jeremy: "A", keep the 60% cutoff for the Week 17 final values and always count Razzball from next season. This merges only
after those values are locked and live. No bake follows it: `players.json` is final, and its held players stay held. Do
not merge a `bake-players.yml` branch this season either; it skips the lock. The value logic page says the final 2026
values keep the 60% rule.
