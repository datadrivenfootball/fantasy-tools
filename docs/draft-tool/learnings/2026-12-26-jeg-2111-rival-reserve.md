## 2026-12-26 - JEG-2111: rivals differ in how much cash they hold

- One equal reserve keeps every simulated rival level, so late max bids stay
  at $13-16 (USO $2-4). Drawing each rival's reserve from an exponential with
  the same $4 mean brings the top-3 mean from $15.5 to $5.8 with no new number.
- A varied reserve alone leaves players with no price anywhere at $1.01. A
  0.3 chance that a rival likes a player, and pays up to one slot's reserve for
  him, brings them to $1.66 (USO $1.62). With equal reserves the same chance
  overshoots to $2.87: the two parts only work together.
- Published-price errors in one room can be that room's noise. ESPN-valued
  players past the market's list look overpriced against USO ($2.60, 5 sales)
  but not against the keeper room ($4.89, 9 sales).
- The keeper room is a usable price hold-out: its draft-results table in Supabase
  (read-only, 168 rows, 2026 only), with FantasyPros standard ranks from
  `draft_market_values`. It has no sale order, so no cash paths. The local copy
  is gone; run it with `draft_noise_calibrate.mjs --league --sales`.
- A made-up test pool must be shaped like the room its bar comes from. The
  first pool in `SimulatorRivalBids` had 30 players at $1-5 and 41 at $5-15
  (USO sold 43 and 27), and the varied rule failed its 1.2x bar there while
  fitting both real auctions better. With USO's count per band it passes, though
  narrowly ($3.67 to $3.87 on a $3 market; USO paid $4.58).
- The rule is the default since 2026-12-26 (Jeremy: "A"). `--rivals calibrated`
  runs $4 for all. Full tables, every candidate and the acceptance rule:
  [engine.md](../engine.md), "Reserves that vary by rival".
