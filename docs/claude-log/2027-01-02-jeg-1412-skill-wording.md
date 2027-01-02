# 2027-01-02: the Claude skill states the connector's even-trade rule (JEG-1412)

DDF Site Lead. Branch `claude/jeg-1412-skill-wording`. Follow-up to PR 2964, from its review.

- The published Claude skill (`app/llm/skill/SKILL.md`, tracked copy `dist/ddf-skill/SKILL.md`) still said "under about
  2 points is roughly even and 5 or more is meaningful". It now states the same rule as `compare_trade`: 1 point or 3%
  of the average side, whichever is larger.
- `mcp_even_band_check.mjs` now checks the skill text, and has two trades that only the average side gets right. Before,
  a band built on the larger side passed.
- Merge this when the connector is deployed, not before. Until then the live connector still uses the 2-point rule, and
  the skill matches it.

## Verified (check named)

- `mcp_even_band_check.mjs` passes here. It fails with main's skill text, and with the band built on the larger or the
  smaller side.
- `test_mcp_even_band` and `test_llm_surfaces` pass.

## Claimed, not confirmed

- The full gate has not run.
