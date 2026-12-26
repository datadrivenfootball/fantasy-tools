# 2026-12-26: the approved view no longer keeps the security alert open (JEG-2234)

Contract: `config/security_approvals.json` names the findings Jeremy approved, today one view. `monitor_alerts.py` leaves
out exactly those and alerts on every other finding. The database function is unchanged and still reports everything.

- `pipelines/lib/security_approvals.py` splits the posture answer. Only `public_definer_views` can be approved, by exact
  name. Any fault in the list voids the whole list, and the alert says so. A finding that is counted but not named, or in
  a category the code does not know, stays a finding.
- **The approval ends when the view changes.** The entry holds the hash of the migration that creates the view. If that file
  changes, or any other `.sql` under `supabase/` names the view, no approval counts: the test fails in that PR and, if it
  merges anyway, the alert opens. To approve again, review the view and update the entry.
- **Limit:** a change made straight in Supabase with no file in the repo is not seen, because the posture answer carries
  only names. Closing that needs the function to return the view's definition, a Supabase change.
- **Status page:** `build_monitoring_summary.py` keeps the database's answer (`ok` stays false) and adds `approved` and
  `only_approved`. The card shows "approved: <view>" and is green when nothing else is found.

## Why hundreds of copies are open
From 2026-11-29 to 12-11 GitHub's issue list answered 200 with an empty list for this repo, while the org was flagged
(JEG-1749). The search still found the issues (seen on 2026-12-01, JEG-1772). `monitor_alerts.py` took the empty list for
"nothing is open", so each run opened every alert again and closed none. Since the list came back, a run keeps the newest
copy per alert up to date and never looks at the others while the alert holds.

It could happen again, so:
- an empty list is now checked with the search before anything opens. If the search fails too, the alert still opens;
- the list is read past its first 100 issues. 634 are open, so 534 were out of reach.

**What merging does to the copies.** When an alert clears, each run closes one issue per alert. That was already so for the
newest 100. The old copies of cleared alerts (92, plus 39 for this alert) will now close one per run and alert, each with a
comment. Closing the copies by hand first avoids that.

Not changed: `source_lateness.py`, `chain_stuck_alert.py`, `week_held_alert.py` and `build_ops_status.py` read the same list
and have the same weakness (JEG-1772).

### Verified (check named)
- `tests/test_security_approvals.py` and `HiddenIssuesTest` in `tests/test_monitor_alerts.py`: fail on main's code, pass
  here. Breaking the new code in 17 ways makes them fail each time.
- `monitor_alerts.py --dry-run` on the published summary of 2026-12-26 07:28 UTC: no security alert, the view is printed as
  approved, the three source alerts stay.
- The new issue reading against GitHub, read only: 634 issues from the list and the same 634 from the search.
- The live view, read only: same columns and query as the migration.
- GitHub issue dates: no alert issue was updated or closed between 2026-11-29 07:16 and 12-11 18:41 UTC, while 632 opened (the first at 11-29 22:28).
- The status card: the page's own function run in node.

### Claimed, not confirmed
- That the org flag caused the empty list. The dates match and JEG-1772 saw the list empty, but GitHub never said so.
- `tests/test_ops_dashboard.py` (needs a browser) was not run here. The gate runs it.
- The workflow run itself: the new code has not run on GitHub or the Mac yet.
