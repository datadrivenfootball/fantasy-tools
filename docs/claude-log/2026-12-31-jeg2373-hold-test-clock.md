## 2026-12-31 - JEG-2373: the rebuild hold tests run on the clock of their files

After the Week 17 cutoff, `RebuiltSinceTheMeasurement` in `test_fidelity_hold` failed on the real clock: the check it
runs compares a build with the season's kept copies from then on, not with the December 24 save the tests use.

- The class now runs at 2026-12-24 12:10Z, the time of its files. Only the test changes.
- Passes on live data and on the PR checks' pinned data.
