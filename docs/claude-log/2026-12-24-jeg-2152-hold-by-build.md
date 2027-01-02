# 2026-12-24: a red hold is checked again on a rebuilt section (JEG-2152)

- The 12:02 UTC pulse measured the Razzball chart built at 10:32 and held it. The chain put that hold on the 12:09
  rebuild because both had the same snapshot date, so Razzball left DDF Value although the rebuild was right.
- The pulse now stamps a red projection hold with `measured_built_at`, the section's `lineage.raw_built_at`.
- `fidelity_hold.py`: when `stored_vs_chart` is the only red and the section was built after that stamp, the pulse's own
  check runs on the new section before it publishes. Clean: no hold. Any difference, a missing stamp, the same or an
  older build, or a check that cannot run: held as before. Every other red, amber labels and published charts: unchanged.
- The page's own `built_at` cannot replace the stamp: the chain sets it seconds before it builds the sections.
- Real case replayed from git (pulse 7e6251c81, build 844e79208): held on the old code, not held now, 1,569 of 1,569
  values equal. With one value changed, the section kept from the old build, or the database down, it is still held.
- Past cases, November 10 to December 24: 42 red holds from 37 pulses landed on a same-date section whose numbers had
  changed. For 26 the chart comparison was the only red; they hit 30 different rebuilds (Razzball 20, CBS rest of season 7,
  ESPN 3). No bad rebuild found: 27 good, and 3 ESPN ones only partly checked. Details in the PR.
- Each of 807 builds in that period with the last pulse before it: the same result as the old code without the stamp.
  With it, only holds whose sole reason is `stored_vs_chart` change.
- Tests: `RebuiltSinceTheMeasurement` in `tests/test_fidelity_hold.py`.
