## 2027-01-01 - JEG-2217: names match with or without accents

Contract: make "Trebor Peña" (Sleeper 13356) reach 3224 "Trebor Pena" in the Sleeper insert step and in the bake, change nothing on the sealed site, and record the merge of 4704 into 3224.

### Where the change is, and why not in norm_player_name

- `canonical_players.resolve_with_reason` looks a name up once more without accents, only when the exact spelling matches no row. The insert step and the bake both resolve through it.
- Dropping accents inside `norm_player_name` is not safe while players.json holds both rows. Tried on the committed data: the resolver and the legs called both rows ambiguous, and Razzball's full_12 ranking lost 3224 (598 players to 597). No existing test caught it, so `SealedPlayersJsonTest` now does.
- `sync_sleeper_players.plan` compares names without accents before it inserts. An open case is listed for review, never inserted.
- `nfl_universe.accent_namesakes`: when two Sleeper players differ only by an accent, the row goes to the one with the row's own spelling. The bake and the insert step share it.

### What uses norm_player_name

Its output did not change, so no saved key changes.

- **Saved:** `player_name_aliases.norm_name` in Supabase (written by `identity_queue`, `build_platform_spellings` and the curated aliases) and `data/inputs/player_platform_spellings.json`. None of the 1,684 table rows has an accent.
- **In memory only:** `canonical_players`, `player_aliases`, `reviewed_positions`, `unified`, `build_ddf_two_tier_leg` (also used by the CBS and Razzball legs), `build_player_trace`, `build_espn_input_comparison`, `build_name_aliases` (ships the aliases, not the form), `reconcile_player_identity`, `review_comparison_candidate`, `sync_players_position`, `research_trade_value_audit`, `tools/build_league_level_fixtures`, `docs/research/JEG-1202/build_matrix`.
- **Named in a comment or message only:** `build_cbsros_ddf_leg`, `build_razzball_ddf_leg`, `identity_map_guard`, `save_espn_cbs_references`. `pull_cbs_ros_projections` imports `norm_plain` under this name.

### The other copies of the rule

- `legacy_identity.norm_name`: changed. It dropped the whole letter ("trebor pea"); it now gives "trebor pena".
- `match_source_snapshot.normalize_name`, `sleeper_projection_idmap`, `build_name_aliases.plain`, and the JS and TS name searches already remove accents.
- `norm_plain` stays. It is a saved label: the slugs in comparison-sources-data.json, `by_name` in the Sleeper base and the `player_norm` columns. Changed, 3224 and 4704 would share one slug.
- `build_staged_bundle_espn._norm` stays. It is the staged bundle's saved key, and its input is ESPN rows already labelled with our spelling.

### Verified (check named)

- Old against new over 21,472 name-like strings from 2,985 tracked JSON and CSV files (players.json, Sleeper base, aliases, saved snapshots), at every position, one-off script: `norm_player_name` and `norm_plain` 0 differences; on the sealed players.json 0 resolver differences and the same 880 bake keys; with 4704 gone, only "Trebor Peña" changes (no match to 3224).
- Insert step on the committed Sleeper base and the players table snapshot, no known ids: main plans an insert for "Trebor Peña", this branch does not. No other difference.
- `tests.test_jeg2217_accent_names`: 12 pass. On main's code 9 of the 12 fail; the 3 that pass there guard today's behavior.
- The test modules that touch names, the bake, the savers or SQL files (no browser tests), in one pytest run: 2,240 pass, 21 fail, 1 error. Run one module at a time, 5 failures and 1 error are left, and main's code gives the same ones: `test_nfl_universe` (1), `test_platform_spellings` (3), `test_static_export` (1), `test_jeg1367_api_invoker_migration` (setup error). The other 16, in `test_jeg2258_complete_saves` and `test_jeg2271_save_count`, pass on their own.
- `tests.test_security_approvals`, `test_supabase_naming`, `test_one_name_resolver`, `test_validate_shards`, `test_registry_runner`: pass.
- `sync_universe_keys` on a copy in memory: no change today; with 4704 gone it drops only the slug "trebor peña".
- Supabase, SELECT only: 3224 has 81 status rows, 4704 is gone, and no `players` name has an accent. `draft_adp` has one accented name (Eddy Piñeiro, K); only the draft page's JavaScript reads it, and that already removes accents.

### Claimed, not confirmed

- The PR gate has not been run. The first bake of next season has not been run. The undo SQL has not been run or tested.
- A new player whose name matches someone else's row, when that person is not in Sleeper's active list, still takes that row, even at another skill position. That was already so for identical names and now holds for names that differ by an accent.
