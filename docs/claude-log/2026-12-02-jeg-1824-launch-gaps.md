## 2026-12-02 - JEG-1824 (part of JEG-1732): Sleeper and ESPN connections ready for real users, staging at /staging/

Contract: close the data gaps the planner needs from Sleeper and ESPN leagues, add the
limits real sign-ups need, and build the signed-in app as a /staging/ section of the DDF site
kept out of search (Jeremy, 2026-12-02). Nothing deployed, no secret or Auth setting changed.

### Verified (check named)
- Sleeper pull now fills injury status on rosters, `free_agents` (top 300 unrostered fantasy
  players by Sleeper search rank, DEF included, no-team players excluded) and completed
  `transactions` newest first: deno test "JEG-1824 Sleeper: injury status, free agents and
  transactions"; a failed player list leaves `free_agents` null with a missing row ("a player
  list that does not load...").
- ESPN pull now fills `free_agents` with waiver vs free-agent availability, the last 4 weeks of
  executed `transactions`, the non-FAAB waiver type and `my_team_key` from the SWID: deno test
  "JEG-1824 ESPN: free agents, transactions, waiver order type and my team from the sign-in".
- Weekly projections read the league's own platform first: deno test "JEG-1824: a Sleeper
  league reads Sleeper's weekly projection first" (Yahoo league still ESPN first).
- `DDF_OPEN_SIGNUP=1` lets any confirmed email in; unset keeps the allowlist; an unconfirmed
  email is refused either way: deno test "JEG-1824 sign-up".
- One pull per league a minute (429) and 20 leagues per account (409): deno test "JEG-1824
  limits". The end-to-end test's second refresh now advances the clock 61 s first, because
  the cooldown is a new rule (assertion change named in the commit).
- All deno tests pass (`deno test --allow-all test/` in supabase/functions/ddf-account) and
  `deno check app.ts index.ts` is clean.
- `make sync` step `build_staging_site` writes dist/staging/ with every page noindex, a
  `dist/_headers` X-Robots-Tag block for /staging/*, no robots.txt, version-stamped assets, no
  dead github.io origin, and the extension zip: `python3 -m unittest tests.test_staging_site`.

### Claimed, not confirmed
- The Sleeper `/players/nfl` and ESPN `kona_player_info` / `mTransactions2` response shapes
  match what the code reads. This sandbox's proxy blocks both APIs, so no live call was made.
- ESPN `waiverOrderReset` true means reverse standings and false means rolling. Read from
  community docs, not a live league.
- `make validate` on a full build was not run here; the act runner on the Mac is the gate.
- The staging pages work at https://ddf.galleryparkholdings.com/staging/ once the Auth
  redirect allowlist and `DDF_STAGING_ORIGINS` are set (both need Jeremy's yes).
