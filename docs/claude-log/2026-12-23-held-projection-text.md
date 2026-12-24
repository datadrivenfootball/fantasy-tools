## 2026-12-23 - JEG-2081 check and JEG-2098 held-projection text

Contract: check #2729 against Jeremy's "Everyone unlisted" (2026-12-23), and make the page say a held projection is
held, and why. No value change.

### Verified (check named)
- The page, get-values and the reference say held, not "doesn't project this player":
  `tests/test_jeg2098_missing_projection_text.py`.
- The text moves no DDF Value: live data of build tv-20261223-2120-e3124331f, 12 teams, full and half PPR, 693 rows.
- The "live" values used for the before and after table are the site's: 0 of 135 rows differ from the served cell
  ppr-12-sf0-q1w2f1-b7.
- Two priced players' failed matches count 0 (Connor Heyward at CBS, Max Hurleman at ESPN): saver logs, then a run with
  each marked as held.

### Claimed, not confirmed
- The text on the rendered page: the reason function was run under node, no browser.
- A short CBS page would count players 0: read from the puller, never seen in the data.
