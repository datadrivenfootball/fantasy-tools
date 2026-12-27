## 2026-12-26 - Draft tool: season rollover and weekly stale limit (JEG-2247)

Contract: keep the draft board on one season when its sources roll over on different days, and stop a false stale
warning from January to May, when the pull is weekly.

### Verified (check named)
- Mocked load with FantasyPros on 2027 and ESPN on 2026, on `origin/main`: the bundle said 2027 and carried ESPN's 2026
  price. `tests/test_draft_core.py` `SeasonRollover` covers it.
- The new stale test and the mixed-season test fail on the old `draft-data.js` and pass on the new one (47 of 47 in
  `tests/test_draft_core.py`).
- `tools/draft_bundle.mjs` against the live database writes the same file, byte for byte, before and after the change.

### Claimed, not confirmed
- When FantasyPros and ESPN will publish 2027 pages. Neither date is known.
