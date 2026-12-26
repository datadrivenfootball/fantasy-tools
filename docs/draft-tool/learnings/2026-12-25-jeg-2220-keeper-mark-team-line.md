## 2026-12-25: keeper mark on the team line, kicker who changed teams (JEG-2220)

Both are in `app/draft/auction-paste.js`, and only in pastes with one item per
line.

- **Mark on the team line** ("Atl - RB Keeper") was dropped without a warning.
  It now goes to the player waiting for his cost, the same player the next
  cost goes to. It counts only when the line holds nothing else but a pick
  number, so a manager named "Special K" on that line is not a keeper mark.
- **Kicker who changed teams.** Our list has today's team and a past page has
  the auction's. A bare "Jax - K" line directly under a listed kicker's name
  is now his whatever the team. With any line in between, the team must still
  match, so another kicker's price is not taken.
- **Defenses stay strict.** They don't change teams, so a mismatch means the
  line is someone else's.
- **Heading above the first sale.** "Pick Player Salary Team" was kept as a
  possible name, so the first "Det - RB" line read as a new player and the
  paste was refused. The stored line is now forgotten once a player is found.
- The real USO XVIII page, rewritten one item per line with every kicker
  listed as "FA", reads in full: 158 sales, 21 K/DEF, 1 unread, $2,365.
- Not known: whether a real Yahoo, ESPN or Sleeper page with keepers pastes
  this way. None is in the repo.
