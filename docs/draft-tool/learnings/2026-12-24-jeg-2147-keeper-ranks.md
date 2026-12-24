## 2026-12-24: keepers in league history (JEG-2147)

- Dropping keepers from a past auction shifts every later sale up the market
  list. In the synthetic test league, a room paying market with its top three
  RBs kept read 15% to 32% under market at RB; it now reads within 2%.
- Money left after keepers must be compared with the market value left after
  the same players. Dividing only the past budget by its keeper costs makes a
  room that kept players at market cost read as overpaying.
- Keeper costs are league totals and budgets are per team. Use shares of each
  league's own total so the two never mix.
