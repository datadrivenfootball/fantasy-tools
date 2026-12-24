## 2026-12-24 - Sleeper leagues import on the public build (JEG-2157)

Contract: on the public `connect.html`, every Sleeper league ID ended in "We could not reach Sleeper just now".
`sleeper-import.js` reads `sleeper-players.json` to turn player ids into names, and `config/public_build/manifest.json`
did not list that file, so the request was a 404. It is now in `dist_files`, as `docs/public-build-spec.md` section 5
already said. The page crawl missed it because the file is read only when a league is imported. The public site is not
deployed, so no reader saw this. The private site is unchanged.

### Verified (check named)
- `PublicSiteRenderCrawlTest.test_sleeper_league_imports` (Sleeper faked, one-cell public build ppr-12-sf0-q1w2f1-b7 of
  the 2026-12-24 08:43 CT site build): fails without the manifest line on `HTTP 404 /sleeper-players.json`, passes with it.
- `test_sleeper_players_file_is_names_only`: the shipped table holds a name, position and team per player, nothing else.
- `pipelines/public_privacy.py dist-public`: TOTAL 0. `tests.test_public_build` passes against the same site build.
- A search of every shipped page and script for local files that are not shipped found no other gap.

### Claimed, not confirmed
- An import against the real Sleeper service on a deployed public site: there is no public site yet.
