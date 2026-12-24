# Snake mode core (JEG-1959)

Code: [`app/draft/draft-snake.js`](../../app/draft/draft-snake.js). Tests:
[`tests/test_draft_snake.py`](../../tests/test_draft_snake.py) with the driver
[`tests/draft_snake_driver.js`](../../tests/draft_snake_driver.js). No page
loads the module yet; wiring it into the board is a later JEG-1959 PR, behind
the flag.

It answers four questions for a snake draft, from the same inputs as the
auction board and the same opponent model
([research-nominations-opponents.md](research-nominations-opponents.md),
section 4): the clearing price becomes the chance a player is gone before our
next pick, and Uncontested becomes "will still be there next pick".

Every function is pure and runs client side. One call per pick:
`DraftSnake.recompute({order, me, now, teams, players, options})`.

| Input | Meaning |
| --- | --- |
| `order` | `{teams, rounds, draftOrder, thirdRoundReversal}`, or an explicit list of team indices per pick (traded picks, imported orders) |
| `me`, `now` | Our team index; the overall pick on the clock (1-based) |
| `teams` | `[{id, open}]`, open slots per type, the engine's shape (`DraftCore.derive` or `assignSlots` gives them) |
| `players` | Available players `{key, pos, rank, sd, value}`; `playersFromModel(model, keys)` fills them from a DraftCore model |

## 1. Pick order

- Plain snake: odd rounds run in round-1 order, even rounds reversed.
- Third-round reversal: round 1 forward, rounds 2 and 3 reversed, then
  alternating (round 4 forward, round 5 reversed, ...). Team 1 of 12 picks
  1, 24, 36, 37, 60.
- `draftOrder` sets round 1; an explicit `order` list overrides everything.
- **Window.** The rival picks between now and our next pick. On the clock, our
  next pick is the one after this ("if we pass on him now"); off the clock it
  is our upcoming pick. At the turn (picks 12 and 13 for team 12) the window
  is empty and nothing is gone. After our last pick there is no next pick.

## 2. P(gone)

For a window of `m` rival picks:

1. **Market order.** Available players sorted by FantasyPros ECR rank in the
   league's format (`ecr.rank` in the pull). `r` is a player's place among the
   available players. Unranked players go after the ranked ones, by our value.
2. **Base chance.** His draft spot is `r` plus normal noise with spread
   `sigma = 1 + 0.1 x market rank` (1.1 picks at rank 1, 6 at rank 50, 11 at
   rank 100). Base = `Phi((m + 0.5 - r) / sigma)`: the chance his spot falls
   inside the window. Using the place among available players, not the
   original rank, keeps the model conditional on the picks already made: a
   faller moves up, a reach moves everyone else up.
3. **Need.** Each window pick's need for his position, from
   `DraftEngine.needFactor`, as in the auction model: 1 for an open starting
   slot (his position, FLEX, SUPERFLEX), 0.6 when only the bench fits, 0 when
   nothing fits. A team picking twice at the turn counts twice. `need` is the
   mean over the window.
4. **Hazard and total.** `hazard = -ln(1 - base)`. P(gone) =
   `1 - exp(-lambda x need x hazard)`, with one `lambda` for all players,
   solved (bisection) so the chances add up to `m`: the window takes exactly
   `m` players on average. Need moves chances between players; it never
   changes how many go. With equal needs everywhere it changes nothing.
   When `m` or fewer players are wanted by anyone, every one of them is gone.
   The solve runs in logs (`ln(need x hazard)`, `ln lambda`). Far down the
   list (z below -5) the base comes from a tail-safe `ln Phi` (continued
   fraction for the Mills ratio), so a player some rival can roster always
   keeps a positive hazard, however small; only need 0 means never gone. The
   bisection bracket is derived, not fixed: `lambda = (m / 2) / sum(w)` gives
   a total under `m`, and `lambda = ln(m + 1) / min(w)` gives every wanted
   player at least `m / (m + 1)`, so a total of at least `m` (Codex P2s on
   13c1e945f: a fixed 1e9 ceiling summed to 1.35 of 2 picks, and an
   underflowed Phi made rosterable QBs never gone).

**Still there next pick:** P(gone) under **0.2** (an 80% chance he is there).
`options.stillThere` changes it.

## 3. Pick recommendation

For each position, the expected best value we would still get there at our
next pick, with each player's P(gone) over the window from our upcoming pick
to the one after (independent chances):

`E[pos] = sum_i v_i x (1 - P_i) x prod_{j before i} P_j`, players by value.

Score = `our need x (value - E[pos])`, where value is the board's ours price
(DDF draft dollars, `model.prices.ours`) and our need is 1 for an open starting
slot, 0.5 for our first bench-only player at a position and less for later
ones (`DraftEngine.ourNeedFactor`, as in the auction `rosterValue`; engine.md
"Extra backups"), 0 for no slot (never suggested). The decay needs
`input.slots` (the league's slots) and our team's `bench` counts from
`DraftCore.engineState`; without either, every backup gets 0.5. After our last pick, E = 0: best value left.

Top three, **one per position**: the best player at a position always beats
the next one there (same wait-cost, same need), so a second player at a
position only fills in when fewer than three positions can be suggested.
Ties: our need, then value, then market rank.

Each comes with a one-line reason, for example "RB drops from $30 now to about
$23 at pick 10; 63% chance he is gone by then." It adds ", so he can wait."
under the still-there threshold and "Bench only for us." for a bench-only
need. Off the clock the suggestions use the current board and are provisional
(`onClock: false`); the board will change before our pick.

## Defaults chosen

| Choice | Default | Why |
| --- | --- | --- |
| Spread | `1 + 0.1 x market rank` picks | Widens with rank as the ticket asks; a starting guess (about 11 picks either way at rank 100), not yet fitted to real drafts. Open question below |
| Still-there threshold | P(gone) < 0.2 | 80% sure he comes back; a looser flag invites losing a target |
| Rival need factors | 1 / 0.6 / 0 | Same as the auction opponent model (`OPPONENT_DEFAULTS.benchNeed`) |
| Our bench need | 0.5, less from the 2nd backup | Same as the auction `rosterValue` (`ourNeedFactor`) |
| Total chance | Scaled to the window's picks | The window takes exactly `m` players; need only shifts who |
| Suggestions | Top 3, one per position | A second player at a position is dominated |
| Unranked players | After the ranked ones, by our value | No market signal: assume the room takes them last |
| Value | The board's ours price ($) | Same source as the auction board; reasons read in dollars |

## Worked example (hand-checked; the test matches it to 4 decimals)

4 teams, 4 rounds, slots QB 1, RB 1, WR 1, BN 1, plain snake. We are team 1
(second pick): picks 2, 7, 10, 15. Picks so far: 1 team 0 RB, 2 us WR, 3 team
2 RB, 4 team 3 RB, 5 team 3 WR, 6 team 2 QB. We are on the clock at pick 7;
our next pick is 10, so the window is picks 8 and 9, both team 0 (`m = 2`).
Team 0 has QB, WR and BN open: need 1 for a QB or WR, 0.6 for a RB (bench
only). We have QB, RB and BN open: our need 1 for QB and RB, 0.5 for WR.

| Player | Market rank | r | sigma | z = (2.5 - r) / sigma | Base | Hazard | Need | P(gone) | Still there |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| RB-D ($30) | 7 | 1 | 1.7 | 0.882 | 0.8112 | 1.6671 | 0.6 | 0.6259 | no |
| WR-C ($28) | 8 | 2 | 1.8 | 0.278 | 0.6094 | 0.9401 | 1 | 0.6031 | no |
| QB-B ($25) | 9 | 3 | 1.9 | -0.263 | 0.3962 | 0.5045 | 1 | 0.3910 | no |
| WR-D ($22) | 10 | 4 | 2.0 | -0.750 | 0.2266 | 0.2570 | 1 | 0.2232 | no |
| RB-E ($20) | 11 | 5 | 2.1 | -1.190 | 0.1169 | 0.1244 | 0.6 | 0.0707 | yes |
| QB-C ($15) | 12 | 6 | 2.2 | -1.591 | 0.0558 | 0.0574 | 1 | 0.0549 | yes |
| WR-E ($14) | 13 | 7 | 2.3 | -1.957 | 0.0252 | 0.0255 | 1 | 0.0248 | yes |
| RB-F ($12) | 14 | 8 | 2.4 | -2.292 | 0.0110 | 0.0110 | 0.6 | 0.0065 | yes |

The base chances add up to 2.25. With the RB hazards at 0.6, `lambda =
0.9829` brings the total to exactly 2. RB-D: `1 - exp(-0.9829 x 0.6 x
1.6671) = 1 - exp(-0.9832) = 0.6259`. Team 0 has no starting spot for a RB,
so need moves chance from the RBs to the others. With every need at 1 instead,
`lambda = 0.8300` and RB-D would be 0.7494, WR-C 0.5417, QB-B 0.3421.

Expected best at our next pick (pick 10):

- RB: 30 x 0.3741 + 20 x 0.9293 x 0.6259 + 12 x 0.9935 x 0.6259 x 0.0707
  = 11.22 + 11.63 + 0.53 = **23.38**
- QB: 25 x 0.6090 + 15 x 0.9451 x 0.3910 = 15.23 + 5.54 = **20.77**
- WR: 28 x 0.3969 + 22 x 0.7768 x 0.6031 + 14 x 0.9752 x 0.6031 x 0.2232
  = 11.11 + 10.31 + 1.84 = **23.26**

Scores: RB-D 1 x (30 - 23.38) = **6.62**; QB-B 1 x (25 - 20.77) = **4.23**;
WR-C 0.5 x (28 - 23.26) = **2.37**. Suggestions, in order:

1. RB-D: "RB drops from $30 now to about $23 at pick 10; 63% chance he is
   gone by then."
2. QB-B: "QB drops from $25 now to about $21 at pick 10; 39% chance he is
   gone by then."
3. WR-C: "WR drops from $28 now to about $23 at pick 10; 60% chance he is
   gone by then. Bench only for us."

WR-C is worth less than RB-D but not by much; he is second on value, yet third
here because we would bench him.

## Speed

`recompute` is about 0.5 ms per pick (median CPU) on the synthetic bundle (262
players), 12 teams x 16 rounds, open slots derived with
`DraftCore.assignSlots` each pick; the slowest pick is about 10-15 ms of CPU.
The test fails if any pick takes 200 ms of CPU or the wall-clock median passes
50 ms. Wall-clock maxima of 50-130 ms seen while writing this came from a
loaded machine (load average near 200) and garbage left by the model build;
the driver collects that garbage before timing.

## Known limits

- **Two-pick horizon.** The wait-cost looks one pick ahead. It does not plan
  the whole roster or see a run on a position several picks out.
- **Independent chances.** E[pos] treats players' P(gone) as independent; in
  a real window, one QB going makes a second QB less likely.
- **Needs fixed over the window.** A rival picking twice at the turn keeps the
  same needs for his second pick.
- **Bench value does not shrink.** Our third backup QB scores the same 0.5
  need as the first; the auction `rosterValue` has the same rule. On the
  synthetic bundle (which values QBs far above their market rank) the mock
  draft takes QBs for the bench in the middle rounds. Worth a look when
  wiring the board.
- **Off the clock** the suggestions use today's board; they are provisional.
- **No ADP.** The pull has ECR rank and its expert spread (`ecr.sd`), not
  draft ADP. The spread is not yet fitted to real snake drafts; a backtest
  against imported Sleeper or ESPN drafts should set the slope.

## Open question for Jeremy (JEG-1959)

Which spread sets P(gone)? A) rank-based `1 + 0.1 x rank` (built, default).
B) the pull's ECR expert sd (`options.spread = "ecr"`, built). C) fit the
slope to past snake drafts first (needs imported drafts).
