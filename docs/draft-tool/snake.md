# Snake mode core (JEG-1959)

Code: [`app/draft/draft-snake.js`](../../app/draft/draft-snake.js). Tests:
[`tests/test_draft_snake.py`](../../tests/test_draft_snake.py) with the driver
[`tests/draft_snake_driver.js`](../../tests/draft_snake_driver.js). Board wiring:
[`app/draft/draft-app.js`](../../app/draft/draft-app.js).
State: `snake` in `app/draft/draft-core.js` `normalizeState`.

Snake is on by default (DEFAULT_ON, JEG-1960, 2026-12-29). Use `?beta=none` to
turn all DEFAULT_ON features off; `?beta=none,snake` turns only snake back on.

## The board

**State.** `state.snake = {draftType: "snake", draftOrder, thirdRoundReversal}`,
present only in a snake draft, so auction states and links are unchanged.
`draftOrder` lists team indices by round-1 slot; anything that is not each team
once becomes the team list's order. Picks are `[key, team, 0]` in draft order:
without keepers pick n is entry n - 1, and its team is the order's team for pick n.
A keeper is `[key, team, round, 2]`, anywhere in the list (Keepers, below).

**Rules.** They follow the state, not the flag, so they also hold with it off.

| Change | What happens |
| --- | --- |
| Auction to snake, snake to auction | Asks, then clears the picks or sales. No picks: no question |
| Our slot, the round-1 order, reversal | Picks stay if each still belongs to its team (reversal while only rounds 1 and 2 are drafted, or slots that have not picked). Otherwise Setup asks, with buttons to clear the picks or keep them |
| Number of teams | Asks, then clears the picks. The order stays: removed teams leave it, new teams go last. Keepers stay unless their team goes; the page names those it clears |
| Load a league (link or paste) | Asks, then clears the picks. It stays a snake draft. A link to a Sleeper or ESPN snake league with its order set brings the round-1 order (and Sleeper's reversal). Otherwise the reversal stays, the same team names in the same order keep the draft order and our team; other teams reset the order to the league's list, and the page says so |
| My team | Picks and order stay with their teams; our column, roster and suggestions move |
| Roster slots | Picks stay. With more picks than slots the draft reads as done, says how many are extra, and still shows them all |
| A link whose picks clash with its order | No suggestions and no picking. The board names the first clash; fix the order (picks stay) or clear from there on. Picks are never moved to another team |
| A snake link with the flag off | The board is a notice with a button that turns the flag on. The other screens work in snake wording. No picks or auction keys |

### Teams and managers

JEG-2305. The teams paste, "Show teams as" and finding a team by either name are the auction's
([phase1.md](phase1.md), "Teams and managers"). The grid, the clock, the pick button, the draft order and the round-1
clash all use the chosen format. After a paste the page also says to check the draft order, because a page of teams is not
in draft order.

### Keepers

JEG-2296. The Keepers card on Setup (`draft-keepers.js`, shared with the
auction) takes a player, a team and a round. He uses up that team's pick in that
round, and the draft skips it.

- **One place works out who holds which pick:** `DraftCore.snakeSeats(state)`.
  A keeper holds his team's pick in his round; the other picks fill what is
  left, in order. Every label, the grid, Drafted, Values and Undo read it.
  Never use `picks.length` or a pick's index as a pick number.
- **The math is unchanged.** `recompute` gets the order without the kept picks
  and `numbers`, the real number of each pick left, so what comes back (our next
  pick, "at pick 45") is a usual pick number. Kept players are not available and
  fill roster spots from the start.
- **A round is not money.** `derive` counts a snake keeper's cost as 0.
- **Refused, with the reason:** a round the draft does not have, a second keeper
  in a team's round, a round the team has already picked in, a player already
  taken, no open spot.
- **Once the draft is past a kept pick** he can't be deleted or moved: every
  later pick would shift to another team. Undo back to his pick first.
- **Undo and "Clear all picks"** leave keepers. So do a changed order, reversal
  or slot: the kept pick moves with its team and never counts as a clash.
- **Fewer roster slots** can leave a keeper in a round that no longer exists.
  Nothing is cleared: he stays kept, uses up no pick, and Setup and the board
  say so until his round is changed or the slots come back. Two keepers in one
  pick (only a hand-made link has that) are treated the same.
- **Auction to snake or back** clears keepers with the rest and says so: a price
  is not a round. Loading a league clears them too.
- **Drafted** lists keepers before the picks made here, with a dash for Vs rank or Vs ADP: nobody drafted them.
- **A page from before this** opens such a link without breaking, but reads
  keepers as the first picks: usually the "picks do not match the draft order"
  notice. Reloading the page fixes it.

### Rosters

JEG-2289. The auction's Rosters screen (`draft-rosters.js`; `auction()` and
`snake()` there hold all that differs), also the results once the draft is over.
Snake keeps its own My roster.

- **Value gained** is a player's value minus what his pick is worth. Pick N is
  worth the Nth most valuable player on the same list, before the draft: ours on
  `prices.ours`, consensus on `prices.market`, each in its own order. Example:
  pick 12 is worth our 12th most valuable player. If that is $30 and the team
  took a $36 player, it gained 6. No curve, no percentages.
- **Rounding.** Each player's difference is rounded to a whole number and the
  rounded ones are added, so a card's rows add up to its total.
- **Too low for a price is $0.** A skill player with a DDF Value but no price is
  known to be worth nothing, so an early pick on him costs what the pick was
  worth, and picks past our last priced player are worth $0.
- **Not counted:** kickers, defenses, skill players with no DDF Value at all, and
  anyone or any pick past the end of the consensus list, which stops at about 120
  players without saying why. The card says how many. Unknown is never a 0.
- **Keepers count** (Jeremy, 2026-12-29: "Count keepers in"), against the pick
  they used up. One who uses up no pick counts in Total value only.
- **Total value** is our values (`prices.ours`, the Board's Ours) added up. My
  roster's DDF Value is in DD, a different unit, so the two do not match.
- **Picks that clash with the order** still show, with a warning.
- **Drafted** still shows Vs rank and Vs ADP, which are places, not value.

Test: `tests/test_draft_snake_rosters.py` (shard 4).

**Suggestions.** `snakeRecompute` calls `DraftSnake.recompute` once per redraw
and must pass `slots` and each team's `bench` counts (see Extra backups). Off
the clock, each suggestion also shows the chance he goes before our pick, which
its score already counts (section 3, Reach).

**Draft order from the league.** `draft-league.js` returns `league.draft`
(type, order, reversal, note). An order is used only when it names every team
once. Choosing Snake after loading a league uses it too, for that visit.

- **Sleeper:** `slot_to_roster_id`, else `draft_order` by owner or co-owner.
  `reversal_round` 3 is third-round reversal; another round is only reported.
  Linear drafts are reported, not supported.
- **ESPN:** `pickOrder`. With `orderType` `DRAFT_START` ESPN draws the order when
  the draft begins, so the list it shows before then is not used.
- **Not read:** traded picks and keepers (add those on Setup). Yahoo and pasted
  settings carry no order.

**"Ours"** is `model.prices.ours`, the pre-draft value, in the list, the pick
card, the suggestions and Values. The auction board's `calc.rows[k].ours` and
its inflated prices read $0 picks as money still in the room, so the snake
board does not use them. The list runs by ours, then market rank.

**Auction parts.** Nominations, opponent flags and league-history heat do not
run. Budgets, bids, prices paid and inflation are not shown. League history
stays in the state for a later auction.

**Keys.** Enter picks the selected player for the team on the clock; on a
focused button it only presses the button. A held Enter and the second click of
a double-click do nothing. U undoes. Auction keys do nothing.

## The math

It answers four questions for a snake draft, from the same inputs as the
auction board and the same opponent model
([research-nominations-opponents.md](research-nominations-opponents.md),
section 4): the clearing price becomes the chance a player is gone before our
next pick, and Uncontested becomes "will still be there next pick".

Every function is pure and runs client side. One call per pick:
`DraftSnake.recompute({order, me, now, teams, slots, players, options})`.

| Input | Meaning |
| --- | --- |
| `order` | `{teams, rounds, draftOrder, thirdRoundReversal}`, or an explicit list of team indices per pick (traded picks, imported orders) |
| `me`, `now` | Our team index; the overall pick on the clock (1-based) |
| `teams` | `[{id, open, bench}]`: open slots per type, the engine's shape (`DraftCore.derive` or `assignSlots` gives them); `bench` is `{pos: players in BN slots}`, read for our team only |
| `slots` | The league's slots per team, for the extra-backup decay |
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
   slot (his position or a flex slot that takes him), 0.6 when only the bench fits, 0 when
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
next pick after this one, with each player's P(gone) over every rival pick
from now until then (independent chances):

`E[pos] = sum_i v_i x (1 - P_i) x prod_{j before i} P_j`, players by value.

Score = `reach x our need x (value - E[pos])`, where value is the board's ours price
(DDF draft dollars, `model.prices.ours`) and our need is 1 for an open starting
slot, 0.5 for our first bench-only player at a position and less for later
ones (Extra backups, below), 0 for no slot (never suggested). After our last pick, E = 0: best value left.

**Reach** is the chance he is still there at our upcoming pick: 1 on the
clock, `1 - P(gone)` off it. Jeremy, 2026-12-24: "A", favor players likely to
still be there (JEG-2170). Off the clock, E also counts the picks before ours.
Otherwise players who will be gone would set the bar, and every realistic
target would score below zero.

Top three, **one per position**: the best score there. On the clock that is
always the best player (same wait-cost, same need); off the clock it can be a
lesser one who is likelier to reach us. A second player at a position only
fills in when fewer than three positions can be suggested.
Ties: our need, then value, then market rank.

Each comes with a one-line reason, for example "RB drops from $30 now to about
$23 at pick 10; 63% chance he is gone by then." It adds ", so he can wait."
under the still-there threshold and "Bench only for us." for a bench-only
need. Off the clock the suggestions use the current board and are provisional
(`onClock: false`); the board will change before our pick.

### Extra backups

`ourNeedFactor` (JEG-1990). Jeremy, 2026-12-18: "A", each extra backup counts
for less. Jeremy, 2026-12-23: "A", in snake drafts only; auctions keep 0.5
for every backup (engine.md, "Extra backups in the auction").

Our k-th backup at a position needs `0.5 x P(X >= k) / P(X1 >= 1)`: his weekly
start chance relative to the first backup, who keeps 0.5.

- `X ~ Binomial(s + k - 1, q)` and `X1 ~ Binomial(s, q)`. `s` is the starters
  he covers: the league's slots at his position, plus every flex
  that takes him, plus SUPERFLEX for QB only. `q` is his weekly out chance plus 1/17 for the bye.
- `WEEKLY_OUT_CHANCE`: QB 6%, RB 14%, WR 10%, TE 10%, K 2%, DST 5%. These are
  assumptions from `docs/research/jeg1990-backup-bench-value.md` (branch
  `claude/jeg-1990-backup-bench-research`), not fitted to data.
- Default league, second backup: QB 0.059, RB 0.184, WR 0.150, TE 0.116.
  Third: 0.007, 0.059, 0.038, 0.024.
- Rivals keep a flat 0.6, so P(gone) does not change.

The page must pass both `slots` and our team's `bench` counts (roster entries
`DraftCore.derive` put in BN). `DraftCore.engineState` does not pass `bench`. If
either is missing, every backup silently gets 0.5; `test_draft_snake_board_render`
fails if either is dropped.

**Mock drafts on real 2026 inputs** (2026-12-23), after minus before, paired by
seat and rival seed, 132 drafts per grid, mean +/- standard error. We take the
top suggestion; rivals take the best market rank with noise. The research grid
is 10 and 12 teams, 2 WR, bench 6 and 7; the auction-league grid is 12 teams,
3 WR, bench 5.

| Measure | Research grid | Auction-league grid |
| --- | --- | --- |
| QBs per roster | 2.39 to 2.12 (most 6 to 3) | 1.78 to 1.80 (most 4 to 2) |
| TEs per roster | 2.01 to 2.30 | 1.66 to 2.07 |
| Our picks changed | 19.5% | 12.6% |
| Starters, ours $ | +0.05 +/- 0.02 | +0.24 +/- 0.09 |
| Season lineup, projected points | +16.7 +/- 1.9 (+1.1%) | +17.7 +/- 2.2 (+1.1%) |
| Weekly lineup, actual points, weeks 1-11 | +9.6 +/- 2.4 (+0.9%) | +11.7 +/- 2.9 (+1.1%) |
| Realized value, whole roster | **-14.5 +/- 1.6 (-6.1%)** | **-3.8 +/- 1.1 (-1.6%)** |
| Realized value, starters | **-3.9 +/- 1.0 (-2.0%)** | +0.5 +/- 0.5 (+0.2%) |

The result is mixed. The weekly lineups improve; the realized value of the
roster falls. The season judge draws injuries from the same out chances the
rule uses, so it leans toward the rule. The weekly judge starts the highest
projected players who have a row that week and does not use those chances. The
realized-roster judge credits every bench player in full. All drafts share one
2026 season, so the standard errors understate the uncertainty.

## Defaults chosen

| Choice | Default | Why |
| --- | --- | --- |
| Spread | `1 + 0.1 x market rank` picks | Widens with rank as the ticket asks; about 11 picks either way at rank 100; not yet fitted to real drafts. Jeremy, 2026-12-22: "A" |
| Still-there threshold | P(gone) < 0.2 | 80% sure he comes back; a looser flag invites losing a target |
| Rival need factors | 1 / 0.6 / 0 | Same as the auction opponent model (`OPPONENT_DEFAULTS.benchNeed`) |
| Our bench need | 0.5, less from the 2nd backup | First backup as in the auction `rosterValue`; the decay is snake only (Jeremy, 2026-12-23) |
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

## ADP column

The list shows ADP after Rank when the pull has it for the league's format
(`draft_adp_latest`, JEG-2156), with a link to Fantasy Football Calculator. It
is the average overall pick in 12-team drafts. It is for reading only: P(gone),
suggestions and prices do not use it. Without the data the column is left out.

## Second worked example: off the clock

4 teams, plain snake, we are team 1: picks 2, 7, 10, 15. Pick 3 is on the
clock, so 4 rival picks come before ours at 7, and 6 before our pick at 10.
Every need is 1. The 15 players are `OFF_PLAYERS` in the test, which recomputes
all of this in Python.

| Suggestion | Value | Reach pick 7 | E at pick 10 | Score |
| --- | --- | --- | --- | --- |
| WR-B | $33 | 0.6563 | 25.04 | **5.23** |
| RB-C | $31 | 0.8303 | 25.61 | **4.48** |
| TE-A | $18 | 0.9708 | 16.25 | **1.70** |

RB-A ($40) and WR-A ($38) are worth more, but reach us 0.4% and 4% of the
time, so they score 0.05 and 0.53.

**Mock drafts on real 2026 inputs** (2026-12-24): 96 drafts, 12 teams, seats
1, 4, 7 and 10. Rivals take the best market rank with noise. How often the top
suggestion shown off the clock was still there at our pick:

| Picks before ours | Before JEG-2170 | After |
| --- | --- | --- |
| 1-5 | 68.2% | 75.9% |
| 6-11 | 37.0% | 57.5% |
| 12 or more | 27.4% | 51.4% |
| All | 46.0% | 62.7% |

All 1,440 on-the-clock suggestions were identical before and after. The rivals
draw their noise from the same spread the model assumes, so real rooms will
differ.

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
- **Rivals' bench need is flat.** A rival's third backup QB counts 0.6, the same
  as his first. Our own later backups count for less (Extra backups).
- **Off the clock** each suggestion is scored by itself: reach times what he
  would add. It does not plan what to take if he is gone, and it changes as
  picks are made.
- **Kickers and defenses have no value of ours.** They score 0, so they are
  suggested only when nothing with a value fits, in market rank order.
