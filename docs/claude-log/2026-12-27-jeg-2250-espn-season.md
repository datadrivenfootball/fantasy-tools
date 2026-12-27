## 2026-12-27 - Draft tool: ESPN league links read the right season (JEG-2250)

Contract: use the season in an ESPN link, and from January 1 still find a league its owner has not renewed yet.

### What changed
- `app/draft/draft-league.js`: the link's season wins. With none, the calendar year is tried, then the year before, only
  when ESPN answers 404. `seasonId` may come before `leagueId` in the link. A private league's settings link keeps its season.
- `app/draft/draft-app.js`: Setup says which season was read when it isn't the calendar year's.

### Verified (check named)
- Live ESPN, one league ID, 2026-12-27: season 2027 answers 404 and season 2026 answers 401 (private). So 404 means "not
  there for that season", and a private league must not fall back.
- `tests/test_draft_league.py`: 167 pass; 7 of the 8 new tests fail on the old loader.
- `tests/test_draft_app_render.py`: the new Setup message test and the existing import test pass.

### Claimed, not confirmed
- A public league that loads through the fallback was only tested with a mocked ESPN; no public ESPN league was at hand.
