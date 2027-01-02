# 2027-01-01: FantasyCalc credit brought up to date with main (JEG-1544)

DDF Site Lead, continuing PR 2682.

- Merged `origin/main`. Five pages conflicted (explore, partners, settings, team, values). Each takes main's version plus
  the same credit in the footer.
- The values explainer template now carries the credit too. It was left open on December 17.
- `app/v2/shell.html` is unchanged: `/v2/` is a redirect stub on the live site.

## Verified (check named)

- A scan of the page sources with the test's own rules finds no page without the credit except `app/v2/shell.html`.
- `tests.test_fantasycalc_attribution` (built-page part skipped: no build), `tests.test_public_privacy` and
  `tests.test_jeg1393_values_explainer_logic` ran clean.

## Claimed, not confirmed

- `BuiltPagesCreditFantasyCalc` needs a fresh `make sync`. Not run: the Mac's load was above 170. The gate runs it.
- Not checked on the live site or at phone width.
