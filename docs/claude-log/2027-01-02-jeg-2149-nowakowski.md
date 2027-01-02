## 2027-01-02 - Reviewed exception for a third fullback CBS lists as a tight end (JEG-2149)

Contract: CBS prints Riley Nowakowski (PIT) in its TE table. ESPN's roster says FB and Sleeper says RB, so CBS's row is
refused and the check lists an open name. Jeremy, 2027-01-02, answered "A" to accepting Nowakowski at CBS. The entry has
the same form and the same limit (1 point a game) as Heyward and Bredeson. Positions and values don't change.

The test that kept Nowakowski out recorded Jeremy's earlier yes, which named two players. It now lists the three he has
approved, and still fails if anyone else is added.

### Verified (check named)
- `tests/test_jeg2149_reviewed_positions.py` and `tests/test_fidelity_pulse.py` pass (76 tests). With main's config file,
  the two new or changed tests fail.
- Read on 2027-01-02: CBS's page prints Nowakowski as FB in its TE table, 2 games and 0 points. ESPN's Pittsburgh roster
  says FB, active. Sleeper says RB, depth chart 5.
- Nothing that prices a player reads this file: only the fidelity pulse does.

### Claimed, not confirmed
- CBS's last result is final for the season. `carried_stage` in `pipelines/fidelity_pulse.py` repeats the verdict from
  before the Week 17 cutoff, so the published check should keep listing Nowakowski until next season's first CBS check.
  From reading the code, not from a pulse run.
