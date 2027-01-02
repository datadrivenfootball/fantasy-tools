## 2026-12-24 - Custom position weights scale each source's own split (JEG-1616, PR #2791)

Contract: a small position-weight edit makes a small change, also while DDF Value runs on the projections. Option B on the
ticket (Jeremy, 2026-12-24). Default values do not change.

- Before, any custom share put the projections on the charts' split (VP-4.4). Now the projections keep their own split, scaled
  by share / the charts' own share and renormalized to 1 (VP-4.6). The charts still take the shares as set.
- The engine, `value_reference.py`, the spec reference and the Learn page's derivation carry the same rule.
- What follows from it: while DDF Value runs on the projections, the shares a reader sets are the charts' shares, so the
  projections' split can differ from them (RB set to 35% can price projections at about 40% RB).

### Verified (check named)
- `tests.test_jeg1616_share_scaling` on the pinned snapshot; the same module fails on the old rule (independent review of
  `a73bffba3`, which also checked partial, zero and extreme shares, 2-QB, and chart-only and projection-only mixes).
- Default values: identical in 24 settings on 2026-12-24 live data, and in 36 snapshot settings (same review).
- 2026-12-30: main merged with no conflicts. The values explainer covers default weights only, so its text still holds;
  marked reviewed. The position-weights research post now says how the projections are scaled.
- `tests.test_learn_load_budget` failed on `ba64007dd`: the Learn page's Writing tab was 1,129 bytes over its 450,000
  limit (main is 34 under). Shortened comments in `learn-engine.js` and `numbers.js`; no code in them changed.

### Claimed, not confirmed
- The rule on the published site: not merged yet.
