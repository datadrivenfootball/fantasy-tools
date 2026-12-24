## 2026-12-23 - JEG-1990: extra-backup decay

- `open` slot counts cannot say who is on the bench. `DraftCore.engineState` now passes `bench` counts per position; a caller that omits them gets the old flat 0.5, so a simulator that builds its own state shows no change until it tracks them. (JEG-1990, 2026-12-23)
- The extra-QB problem was measured in snake drafts on the synthetic bundle. On real 2026 inputs the auction ends with 1.02 QBs under B, so there was nothing to fix there, and the decay costs B 24-27 points on the realized judge. Test a shared rule in both modes on real inputs. (JEG-1990, 2026-12-23)
- The auction loss is all RB/WR: QB- and TE-only decay is neutral. A factor based on the number of backups held undervalues a player who would start for us. (JEG-1990, 2026-12-23)
