## 2027-01-01 - JEG-1736: signed-in staging features onto main

Contract: land the signed-in staging stack (#1560 to #1565, #2470) as one PR, #2604, without changing the live site.

### Verified (check named)
- `origin/main` merged in with no conflicts; the PR still touches only `staging/`, `docs/` and
  `supabase/functions/ddf-account/` (`git diff --name-only origin/main HEAD`).
- `deno test supabase/functions/ddf-account/test`: 49 passed, 0 failed.
- `node --check` passes on every `staging/account/*.js`.

### Claimed, not confirmed
- Jeremy's signed-in pass on the staging pages is still outstanding (JEG-1736).
- The `ddf-account` function was not redeployed; that needs Jeremy's yes.
