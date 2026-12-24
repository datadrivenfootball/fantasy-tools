## 2026-12-23 - JEG-1990: extra-backup decay is snake only

- Why snake only (Jeremy, 2026-12-23: "A"): in the auction simulator on real 2026 inputs the decay cost push floor B 24 to 27 points on the realized judge and left $18 to $21 unspent. Auctions had no extra-QB problem (1.02 QBs per roster). The loss was all RB/WR; QB- and TE-only decay was neutral. (JEG-1990, 2026-12-23)
- Snake on real inputs is mixed: weekly lineups gain about 1%, the realized value of the whole roster falls 1.6% to 6.1%. The synthetic bundle overstated both the problem (6.6 QBs per draft against 2.4 here) and the gain (+6% against +1%). Re-test synthetic-bundle findings on real inputs before building. (JEG-1990, 2026-12-23)
- `open` slot counts cannot say who is on the bench, and `DraftCore.engineState` passes nothing else about the roster. A roster-aware rule needs bench counts from the caller. (JEG-1990, 2026-12-23)
- The board bundle lists 31 of 32 defenses twice on these inputs: ESPN's "Bills D/ST" and FantasyPros' "Buffalo Bills" do not join. (JEG-1990, 2026-12-23)
