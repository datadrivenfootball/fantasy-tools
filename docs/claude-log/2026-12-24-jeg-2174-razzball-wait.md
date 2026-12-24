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
| `build_week_history.py` | Same rule on the table read, from 2026-12-24 (`RZ_CARRY_SINCE`). Older weeks stay: rewriting them would push kept versions out of the 12 saved per source |

**One man, two keys.** Ben VanSumeren was saved as 1155 and then as 4661 on 2026-10-08. The import does not keep a row
whose name and position are listed under another key.

**Effect** (`value_reference.py`, committed data, full PPR, 12 teams, 22 kept players; ESPN calls 17 of them ineligible)

| Setting | Kept players | Largest moves of others |
| --- | --- | --- |
| 1 QB | Saquon Barkley 0 to 1.15 | Jaxon Smith-Njigba 48.40 to 48.52 |
| Superflex | Joe Milton III 0 to 8.66, Mason Rudolph 0 to 4.11, Barkley 0 to 0.83 | Andy Dalton 7.90 to 6.48, Geno Smith 16.56 to 15.33, Shedeur Sanders 28.27 to 27.19, Spencer Rattler 11.99 to 11.04 |

The superflex moves were shown to the lead, who kept the rule as answered.

### Verified (check named)
- `tests/test_jeg2174_razzball_wait.py`: days 0 to 4, a returned player, a held kept player, no save-back, the count
  gate, the id, a failed second read, both saved-week paths, and the pulse with a kept player and with real mismatches.
  Fails on origin/main (d8c8c45bf). 14 one-line breaks of the source were each caught.
- `tests/test_jeg2174_razzball_wait_render.py`: Learn, the v2 audit and the held reason, for a kept, a held and an ordinary player.
- The second read on the real table (read-only): 551 keys, URL of 2,961 characters, HTTP 200, 34 rows, 22 players, the
  same as SQL gives.
- Public build: `public_privacy.py dist-public` 0 findings, and no new field or sentence in `dist-public/`.

### Claimed, not confirmed
- The live chain has not run with this code. The first live import after merge should log kept players, and the
  pulse's Razzball stage should count the same number as `carried`.
