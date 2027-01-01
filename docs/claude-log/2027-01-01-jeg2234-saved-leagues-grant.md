## 2027-01-01 - JEG-2234: the draft tool's saved-leagues table no longer keeps the security alert open

Contract: `public.draft_leagues (authenticated)` raises no security alert; every other finding still does. Jeremy,
2027-01-01: "Yes, this table only".

**Why it was flagged.** `monitoring_security_posture()` lists every table a signed-in person has table-wide write access
to. People delete leagues they saved, so the grant is meant to be there. With it always listed, a second, real finding
would only have changed the text of an alert that was already open.

**Change.** `lib/security_approvals.py` can approve one more kind, `anon_or_auth_write_grants`, by the full name the
function prints, role included, and only for `authenticated`. An entry for `anon` voids the list. As for views, the
approval ends when a listed SQL file changes or another SQL file names the table.

**What the approval cannot see.** The answer has names only, not which privilege. If someone gave `authenticated`
another table-wide privilege in the database without a file in the repo, the name would stay the same. TRUNCATE is the
one that matters, because it skips row security. Row security turned off is its own finding and still alerts.

### Verified (check named)
- Live database, read-only, 2027-01-01: row security is on, the four policies limit `authenticated` to rows where `user_id`
  is their own id, `authenticated` has table-wide SELECT and DELETE only, `anon` has nothing.
- `tests/test_security_approvals.py`: 22 pass.
- `security_approvals.review` on the finding in the open alert (issue 2596): nothing left open.

### Claimed, not confirmed
- Issue 2596 closes itself on the next alert run after the merge.
