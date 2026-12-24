## 2026-12-23 - JEG-1979: cheap-end prices are set by cash, not noise

- Before widening a simulator's bid noise, check what binds the bid. Rivals'
  median max bid was $1.80 when $1-5 players sold, so even $6 of noise only
  moved the band from $2.55 to $3.18 (USO $4.58).
- Real managers hold money back. A $4 reserve per other open slot is one
  parameter, and it brings the $1-5 band to $4.81 and unpriced to $1.67.
- Realistic cheap-end prices change policy results. Push floor A's lead over B
  on the ours judge disappears, and B's realized lead grows from 7.5 to 32.0.
- A band mean can match for the wrong reason: the unpriced band's lift comes
  from the few players with an ESPN value. Split a band before trusting it.
- One reserve for every rival leaves late cash too even compared with USO.
- An auction results page names each buyer, so per-team cash paths are a free
  second check on the simulator.
