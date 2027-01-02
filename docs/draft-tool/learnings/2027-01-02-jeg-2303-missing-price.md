## 2027-01-02 - check: unpriced player is never $0 / JEG-2303

- **Root cause.** `DraftGamePlan.check` used `ours[k] || 0`, which treated a
  null/undefined price as $0. A real $0 or $1 price is falsy too, so any
  player with a small or missing price was silently zeroed.
- **Fix.** `check` now uses `model.prices.ours[k] != null` to detect unpriced
  players (strictly null/undefined; $0 and $1 still count). Skill players on
  our roster who are unpriced are excluded from `value.roster` and from `miss`
  (the same rule: a missing value is never zero). The return gains
  `unpriced: { count, keys }`. `compare` in `draft-mock-play.js` now reads
  `c.unpriced.keys` directly instead of re-deriving it.
- **Callers updated.** `draft_gameplan_room.mjs` blocks computation changed to
  the same `!= null` guard so blocks stay consistent with `miss.average`.
  The run test replaced the hardcoded 156-sale count with `blocksN > 0`.
- **Output shape.** `compare` output is unchanged: `unpriced` is still an
  array of keys, `pricedRoster` and `roster`/`difference` behave the same.
  Saved mocks (which store the compare result) are not affected.
