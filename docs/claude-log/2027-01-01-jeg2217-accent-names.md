## 2027-01-01 - JEG-2217: names match with or without accents

Contract: make "Trebor Peña" (Sleeper 13356) reach 3224 "Trebor Pena" in the Sleeper insert step and in the bake, change nothing on the sealed site, and record the merge of 4704 into 3224.

### Where the change is, and why not in norm_player_name

- `canonical_players.sleeper_key` matches a Sleeper record's name without accents, only when the exact spelling matches no row. The insert step, the bake and the id index use it. `resolve_with_reason`, which every name-only feed uses, is the same as on main.
- Dropping accents inside `norm_player_name` is not safe while players.json holds both rows. Tried on the committed data: the resolver and the legs called both rows ambiguous, and Razzball's full_12 ranking lost 3224 (598 players to 597). No existing test caught it, so `SealedPlayersJsonTest` now does.
- `sync_sleeper_players.plan` compares names without accents before it inserts. An open case is listed for review, never inserted.
- `nfl_universe.refused_accent_ties` is the one rule for a Sleeper player who reaches a row only without accents. He takes it only when the row is active, has his position, carries no other Sleeper id, no other row carries his, and no other player in the whole Sleeper base claims it. Otherwise the insert step lists him with the reason, and the bake gives him no row and prints a warning.

### Review correction on 23ca5a8fd

- The first version (`accent_namesakes`) looked for a rival only in the active universe. "José Example" took the row of a "Jose Example" who was inactive, at another skill position, or gone from Sleeper's active list, and nothing was listed. Two new players, "Josè" and "José", with one plain row were not listed either.
- The same join was in `PlayerIndex.resolve_sleeper`, which feeds the saved `players.active` flags and `player_status_history`. It now uses the rule too.
- `listed_clubs` (the club for players outside the active universe) skips a refused player, so the old player's row keeps its own club.
- Only a record that carries a Sleeper id may match without accents. ESPN, CBS and Razzball names that differ from a row only by an accent are "unmatched" and go to review, as on main. The coordinating session picked this default under Jeremy's standing rule on fringe-player identity ("just pick the recommended default"). It is not a decision by Jeremy on this question.
- `load_registry` also reads `metadata->>sleeper_id`. `sleeper_key` is now one function in `canonical_players`; the bake and the insert step each had a copy.

### What uses norm_player_name

Its output did not change, so no saved key changes.

- **Saved:** `player_name_aliases.norm_name` in Supabase (written by `identity_queue`, `build_platform_spellings` and the curated aliases) and `data/inputs/player_platform_spellings.json`. None of the 1,684 table rows has an accent.
- **In memory only:** `canonical_players`, `player_aliases`, `reviewed_positions`, `unified`, `build_ddf_two_tier_leg` (also used by the CBS and Razzball legs), `build_player_trace`, `build_espn_input_comparison`, `build_name_aliases` (ships the aliases, not the form), `reconcile_player_identity`, `review_comparison_candidate`, `sync_players_position`, `research_trade_value_audit`, `tools/build_league_level_fixtures`, `docs/research/JEG-1202/build_matrix`.
- **Named in a comment or message only:** `build_cbsros_ddf_leg`, `build_razzball_ddf_leg`, `identity_map_guard`, `save_espn_cbs_references`. `pull_cbs_ros_projections` imports `norm_plain` under this name.

### The other copies of the rule

- `legacy_identity.norm_name`: back to main's code ("trebor pea"). Only the ESPN pull uses it, and it matches by name alone.
- `match_source_snapshot.normalize_name`, `sleeper_projection_idmap`, `build_name_aliases.plain`, and the JS and TS name searches already remove accents.
- `norm_plain` stays. It is a saved label: the slugs in comparison-sources-data.json, `by_name` in the Sleeper base and the `player_norm` columns. Changed, 3224 and 4704 would share one slug.
- `build_staged_bundle_espn._norm` stays. It is the staged bundle's saved key, and its input is ESPN rows already labelled with our spelling.

### Verified (check named)

- Old against new over 21,472 name-like strings from 2,985 tracked JSON and CSV files, at every position, at 23ca5a8fd: on the sealed players.json 0 resolver differences and the same 880 bake keys. The resolver, `norm_player_name` and `norm_plain` are now main's code.
- Insert step on the committed Sleeper base and the players table snapshot, no known ids: main plans an insert for "Trebor Peña", this branch does not. No other difference.
- `tests.test_jeg2217_accent_names`: 25 pass. The 10 tests of a refused tie fail at 23ca5a8fd (the idmap and club ones because the function they call does not exist there). The test that a name-only feed goes to review fails at 161c7a19c. The two exact-name tests also pass on main's code.
- Correction, old (23ca5a8fd) against new code on the committed Sleeper base and `players_identity_snapshot.json` (every row taken as active, with and without Sleeper id 13356 on 3224): bake keys, listed clubs, insert plan and active-flag plan are identical, nothing is refused, and 13356 is on 3224.
- Correction, 17 modules on the insert step, the bake keys, the id index and the name guards: one failure, `test_nfl_universe` `test_universe_count_is_reported` (880 players in the sealed file, 1,000 expected), already on main.
- Second review finding, fixed: `refused_accent_ties` read the name before skipping records outside QB, RB, WR and TE, and a
  record there can have no name. It now skips them first. All 55 non-browser test files that use this code, in three runs:
  822 pass, 5 fail, all on main too (`test_nfl_universe` 1, `test_platform_spellings` 3, `test_static_export` 1).
- The test modules that touch names, the bake, the savers or SQL files (no browser tests), in one pytest run: 2,240 pass, 21 fail, 1 error. Run one module at a time, 5 failures and 1 error are left, and main's code gives the same ones: `test_nfl_universe` (1), `test_platform_spellings` (3), `test_static_export` (1), `test_jeg1367_api_invoker_migration` (setup error). The other 16, in `test_jeg2258_complete_saves` and `test_jeg2271_save_count`, pass on their own.
- `tests.test_security_approvals`, `test_supabase_naming`, `test_one_name_resolver`, `test_validate_shards`, `test_registry_runner`: pass.
- `sync_universe_keys` on a copy in memory: no change today; with 4704 gone it drops only the slug "trebor peña".
- Supabase, SELECT only: 3224 has 81 status rows, 4704 is gone, and no `players` name has an accent. `draft_adp` has one accented name (Eddy Piñeiro, K); only the draft page's JavaScript reads it, and that already removes accents.

### Claimed, not confirmed

- The wider runs under Verified (21,472 names, the 2,240-test run, `test_platform_spellings`, `test_static_export`, `sync_universe_keys`) were made at 23ca5a8fd and not repeated after the correction.
- The new `load_registry` query has not been run against Supabase. `sync_sleeper_players` already reads the same column expression.
- The PR gate has not been run. The first bake of next season has not been run. The undo SQL has not been run or tested.
- A new player whose name is spelled exactly like someone else's row still takes that row when that person is not in Sleeper's active list, even at another skill position. That is main's behavior and has not changed.
