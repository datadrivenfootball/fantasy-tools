## 2026-12-31 - Simulated rivals moved to `draft-mock.js` / JEG-2365

- **Call engine functions as `E.fn(...)` in anything the simulator uses.**
  `tools/draft_inflation_season.mjs` swaps `E.inflation`, `E.inflatedPrice` and
  `E.pushFloors` in memory. A module that copies them to local names, or gets
  inflation through `E.boardCache` (which calls the engine's own copy), ignores
  the swap without an error. A `swappedEngine` case in
  `tests/draft_mock_sim.mjs` now fails if that happens. (JEG-2365, 2026-12-31)
- **To move simulator code, hash the whole `simulate()` output first.** The
  hashes caught a slip in the move: counting a $1 player we got by
  passing on our own nomination as bought above our walk-away. Output was
  identical on Node 22.22, 24.13 and 24.21 (Mac, arm64). (JEG-2365, 2026-12-31)
