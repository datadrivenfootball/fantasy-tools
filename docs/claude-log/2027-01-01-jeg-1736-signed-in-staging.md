## 2027-01-01 - JEG-1736: signed-in staging features onto main

Contract: land the signed-in staging stack (#1560 to #1565, #2470) as one PR, #2604, without changing the live site.

### Verified (check named)
- `origin/main` merged in with no conflicts; the PR still touches only `staging/`, `docs/` and
  `supabase/functions/ddf-account/` (`git diff --name-only origin/main HEAD`).
- `deno test supabase/functions/ddf-account/test`: 49 passed, 0 failed.
- `node --check` passes on every `staging/account/*.js`.

### Review corrections (JEG-2424, 2027-01-02)
The independent review of `6a4b80eed` asked for changes. Fixed, each with a test that fails on `6a4b80eed`:
- A week with no projected totals gives null odds with the reason, not "in every simulated season". A team filled in
  with the league average is named, with the week.
- League rules DDF cannot map (first downs, carries, completions, sacks taken) are listed as not counted.
- A partial player-ID read is never cached and never replaces the good copy.
- An unknown NFL team code is not a bye; ESPN's Out, IR and Questionable codes are recognised.

Verified: `deno test supabase/functions/ddf-account/test` 55 passed, 0 failed; the six new tests fail on the old code;
`tests.test_edge_functions_parse` and `tests.test_site_single_home` OK. The staging pages were not opened in a browser.

### Claimed, not confirmed
- Jeremy's signed-in pass on the staging pages is still outstanding (JEG-1736).
- The `ddf-account` function was not redeployed; that needs Jeremy's yes.
