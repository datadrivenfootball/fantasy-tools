## 2026-12-24 - Reviewed exceptions for two fullbacks CBS lists as tight ends (JEG-2149)

Contract: CBS prints Connor Heyward (LV) and Max Bredeson (MIN) in its TE table. They are fullbacks, RB here, at ESPN
and at Sleeper, so CBS's rows are refused and CBS's projections get an amber hold on every data update. Record the two
as reviewed, so the pulse lists them and stays green. The rows are still not stored. Split out of #2765.

**Waiting for Jeremy.** His whole answer on Heyward, 2026-10-12 (JEG-539): "use the ESPN or Sleeper position (where the
game is played), not CBS. No per-source exception." This is a per-source file, though it only silences the warning. On
JEG-539 he was also offered a per-source exception that would have stored CBS's number, and he turned it down.

**Correction:** the first version of #2765 cited that answer and left out "No per-source exception."

The limit is 1 point a game, not a rest-of-season total: a total loosens as games run out.

### Verified (check named)
- `tests.test_jeg2149_reviewed_positions` (7 tests). With main's pulse and CBS reader, 5 fail, because rows there carry no
  games. In the first version, without games, the two-fullbacks test failed on main as amber instead of green.
- At the limit (both at 1 point a game in every scoring), using CBS's numbers instead of counting 0 would move no DDF
  Value by more than 0.17: Python reference, 13 settings, 2026-12-24 data.
- Merging changes no value: only the pulse reads the file.

### Claimed, not confirmed
- A real pulse run: CBS's page printing 3 games for both players was not read here, only its totals.
- Both players still count 0 for CBS, though Jeremy said withheld numbers never should (2026-12-23). That is JEG-2103.
