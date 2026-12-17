## 2026-12-17 - Draft tool league tendencies research (JEG-1677)

Contract: research only. Write `docs/research/jeg1677-league-draft-tendencies.md`: past-draft data per
platform, how the paste import reads each, tendency metrics, pitfalls, a phased build as options.
No app code.

### Verified (check named)
- Sleeper public API, documented example league: `/league/<id>` returns `previous_league_id` and the chain ends at
  a league whose value is `null` (2 seasons); `/league/<id>/drafts` and `/draft/<id>` keys and `/draft/<id>/picks`
  fields read from live responses (curl and a short script); `is_keeper` was null on all 180 picks; unknown ids
  return `[]` (200) and `null` (404).
- ESPN: the host answers; a private league id returned "not authorized", an unknown id returned 404 (curl).
- Yahoo fixture counts (180 picks, 159 skill, 13 to 15 skill sales per team, position spend shares, thirds of
  the nomination order) from a script over `tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt`.
- Keeper rank-misalignment (gap 1): read in `app/draft/draft-tendencies.js` lines 83-88 and 160-167. Not run.

### Claimed, not confirmed
- Sleeper auction price at `metadata.amount`, per-team custom budgets, and keeper flags on auction drafts: no
  public auction league was available.
- ESPN `mDraftDetail` pick fields, `leagueHistory` for pre-2018 seasons, and the auction Draft Recap paste layout:
  from community docs only.
- Sleeper rate limit, Yahoo past-year layout, and every sample-size figure in section 4 (noise sd 0.35 is
  assumed; ticket A1 measures it).
