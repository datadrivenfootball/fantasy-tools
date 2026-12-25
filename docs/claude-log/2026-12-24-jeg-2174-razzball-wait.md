## 2026-12-24 - A player Razzball drops counts 0 only after 3 days (JEG-2174)

Contract: keep a dropped player's last Razzball number for 3 days, then count him 0; Razzball only. Jeremy, 2026-12-24:
"A- Razzball only", where A was "After 3 days: short gaps don't move his value, but a player who is really gone keeps
his old number for up to 3 days." The rule and where it lives: `docs/methodology.md`, the JEG-2174 entry.

**Each reader of the kept rows**

| Reader | What it does with a kept row |
| --- | --- |
| `import_supabase_references.py` | Reads the 3 days before the newest date for players not listed now. The read happens after the snapshot is dated. If it fails, the import stops and writes nothing |
| `save_razzball_references.py` | Skips it, so it never goes back to `razzball_projections` as new data |
| `verify_import_health.py` | Leaves it out of the counts by position, so it cannot hide a drop |
| `bake_players.py` | Prices it, or holds it by the JEG-555 rule; `rz_carried_from` either way |
| Leg and section builders | Price it; the section's `carried` gives the date |
| `fidelity_pulse.py` | Compares the chart with the row it came from. Wrong, missing or older than 3 days is red. A section with no `carried` field was built before the rule and owes no kept player |
| `fidelity_hold.py` (JEG-2152) | Its check of a rebuilt section passes the kept players to the pulse's comparison. Without that each counted as extra and a red hold stayed on a correct rebuild |
| `rebuild_comparison_chain.py` | Its values check reads every snapshot row, so a kept player on his kept number passes |
| `build_pipeline_checkpoints.py` | The Razzball row count it shows includes kept players (display only) |
| `projection_identity.py` | Hashes every row, so the id changes with the kept players |
| `build_source_fidelity.py` | Compares the section with the leg; both have the kept players |
| `source_probe.py`, `check_source_vintage.py`, `capture_projections_only.py` | Read the page or the newest date only; no kept players |
| `build_week_history.py` | Same rule on the table read, from 2026-12-24 (`RZ_CARRY_SINCE`). Older weeks stay: rewriting them would push kept versions out of the 12 saved per source |

**The JEG-555 hold on a kept number.** The bake and the leg judge it against the day's own ESPN and CBS rates, as they
judge a listed one. So a player held while listed stays held while kept, and is skipped, not 0. A player who was fine when last
listed is held if his number is now under 60% of their mean. On the 4th day he is off the held list and counts 0.

- **The bake and the leg can disagree, for listed and kept players alike.** The bake divides ESPN's total by the games ESPN
  projects him in; the leg reads the published rate, which since JEG-702 divides by all his team's games. On 2026-12-24 the
  Razzball section priced 6 of the 33 players the bake holds (Bucky Irving 17.0, Davante Adams 3.4, four at 0). DDF Value reads
  the bake, so it is right. None of the 22 kept players is one of them. Not fixed here: GAP-RZ-HOLD-LEG-BASIS.
- **An incomplete last row is never a number.** If the last stored row lacks a rate, the player goes to `review_rows` and counts
  0, even when an older row inside the 3 days is complete. Razzball's last word on him was not a number, and a listed player with such a
  row is treated the same way. No stored row is incomplete (0 of 40,952), because `pull_razzball_ros.py` refuses them first.
- **A row the puller refuses looks like a drop.** It never reaches the table, so he keeps his older number, dated, for up to 3
  days. The last 60 successful syncs refused none.

**One man, two keys.** Ben VanSumeren was saved as 1155 and then as 4661 on 2026-10-08. The import does not keep a row
whose name and position are listed under another key. If he is dropped after the change, only his later row is kept (the
later date, then the later save).

**Effect** (`value_reference.py`, committed data, full PPR, 12 teams, 22 kept players; ESPN calls 17 of them ineligible)

| Setting | Kept players | Largest moves of others |
| --- | --- | --- |
| 1 QB | Saquon Barkley 0 to 1.15 | Jaxon Smith-Njigba 48.40 to 48.52 |
| Superflex | Joe Milton III 0 to 8.66, Mason Rudolph 0 to 4.11, Barkley 0 to 0.83 | Andy Dalton 7.90 to 6.48, Geno Smith 16.56 to 15.33, Shedeur Sanders 28.27 to 27.19, Spencer Rattler 11.99 to 11.04 |

The superflex moves were shown to the lead, who kept the rule as answered.

### Verified (check named)
- `tests/test_jeg2174_razzball_wait.py`: days 0 to 4, a returned player, a held kept player, no save-back, the count
  gate, the hold in the bake and the leg, an incomplete last row, the id, a failed second read, both saved-week paths, and the pulse with a kept player and with real mismatches.
  Fails on origin/main (d8c8c45bf). 26 one-line breaks of the source were each caught.
- `tests/test_fidelity_hold.py`: a correct rebuild with a kept player lifts the hold; a wrong number for him, or one
  kept past 3 days, does not. It runs only in `test-unit`, so the PR gate does not show it.
- `tests/test_jeg2174_razzball_wait_render.py`: Learn, the v2 audit and the held reason, for a kept, a held and an ordinary player.
- The second read on the real table (read-only): 551 keys, URL of 2,961 characters, HTTP 200, 34 rows, 22 players, the
  same as SQL gives.
- Public build: `public_privacy.py dist-public` 0 findings, and no new field or sentence in `dist-public/`.

### Claimed, not confirmed
- The live chain has not run with this code. The first live import after merge should log kept players, and the
  pulse's Razzball stage should count the same number as `carried`.
