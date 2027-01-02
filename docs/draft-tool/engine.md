# Draft tool price engine (Phase 0, JEG-1667)

Code: [`app/draft/draft-engine.js`](../../app/draft/draft-engine.js). Tests:
[`tests/test_draft_engine.py`](../../tests/test_draft_engine.py) with the
worked example in
[`tests/fixtures/draft_worked_example.json`](../../tests/fixtures/draft_worked_example.json).
No live page loads it (the hold of 2026-11-16; `NotLive` test).

Every function is pure and runs client side. League settings never leave the
browser; only the recurring data (the daily pull) comes from Supabase.

## Three prices

| Price | Built from | Function |
| --- | --- | --- |
| Ours (DDF draft value) | By availability, not averaged: Vegas prop per stat, else FantasyPros projection, else market; through the existing value build `ValueModel.runValuePipeline` | `ddfDraftValues`, then `ourPrices` |
| Market | FantasyPros consensus rank mapped onto a dollar curve, plus any market dollar source (ESPN average auction value), in this league's dollars | `rankImpliedDollars`, `blendDollars`, `roomPrices` |
| Platform | The dollars ESPN, Yahoo or Sleeper shows in its draft room, in this league's dollars | `roomPrices` |

### Ours: one source per stat, by availability

Jeremy, 2026-11-27: "Vegas when available is there, then projections, then
market. We are picking by what's available, not averaging." (This replaces
the 50/25/25 blend of the same day; no source weights remain.)

`ddfDraftValues`, per player and per stat:

1. **Vegas:** the season prop line, where one passed the paste parser
   (passing, rushing and receiving yards and TDs, receptions).
2. **Projection:** every other stat from the FantasyPros projection.
   The fallback is per stat: a receiver with only a receiving-yards prop
   takes his receptions and TDs from the projection.
3. **Market:** a player with no projection and no full set of props for
   his position takes his market dollars in this league directly
   (`fixedDollars`, the market price from `rescaleDollars`; not the one the board shows in rooms of 10 or more, JEG-2353); the
   rest of the surplus is split among the other players by DDF Value. His
   DDF value (market surplus mapped by the ratio of DDF Value to market
   surplus over the players priced by both) only ranks him. On the board
   his price gets the same inflation as every other price (fourth review of
   31faf01: the mapped value priced Gibbs $65.6 against a $68.5 market).

A null, blank or non-numeric prop line is missing, never a Vegas 0 (fourth
review: Chase with a null receiving-yards line fell from $49.2 to $5.0).

A snapshot marked stale or rejected (`vegasStatus` other than "ok") is
ignored, so every player falls back to his projection, never to zero.

**Vegas level (Jeremy, 2026-11-27: "Scale to projections (Recommended)").**
Book lines sit below projections (a line is a median, shaded by the book).
Before the per-stat pick each Vegas market is scaled onto the projection's
level: factor = the median, over players with both a prop and a projection,
of projection / line (`vegasScaleFactors`, `scaleVegas`). Vegas still wins
wherever it has a line; only its level moves. A market's own factor needs at
least 10 players with both a line and a projection (`MIN_FACTOR_N`); below
that it takes the pooled factor over every market of the same stat type
(yards, TDs, receptions) when that pool reaches 10, else 1. Each build
reports which (`vegasFactorBasis`: market, pooled or none) and the counts
(`vegasFactorN`, `vegasFactorPooledN`), and the backtest report
(`tools/draft_backtest.mjs`) prints them. The
factors are recomputed on every build from the projection being priced;
nothing is stored or read back. 2026 factors, all on their own market's
sample (2026-09-12 lines vs FantasyPros 2026-09-11):
pass_yds 1.117, pass_tds 1.074, rush_yds 1.238, rush_tds 1.107, rec 1.106, rec_yds 1.137, rec_tds 1.109. Test: lines exactly 0.9x the projection give a factor of 1/0.9
and ours equal to projections only (`test_vegas_lines_scaled_to_projection_level`).

**Position split (Jeremy, 2026-11-27: "Projection split (Recommended)",
replacing his earlier "A").** The projection sets the position split; the
market split was tried and lost the 2026 outcome test (learnings.md).

The merged stat line is scored with the league's scoring and goes through
the existing value build once, as one projection source in points per game
(`ValueModel.runValuePipeline`, expected-starts bench share from
`config/lineup_parameters.json`, preseason window from week 1). Ours is that
build's DDF Value, projections version: with no chart source the blended
version is empty. No math is forked.

DDF Values already sum to $200 x teams (JEG-1745): the old fixed conversion,
x 200 / (28 x starting slots), is inside the value build now. Never apply it
again here. Prices do not depend on the build's total: `pricesFromWeights`
splits the league's own spare budget by share of DDF Value.

Every priced board row carries its price source: `board()` throws when a
priced player has none, so prices must come from `boardPrices` (fourth
review: rows built without it carried null). A row with no price reads
"unpriced". Each player records where his price came from (`source`, and on the board
row): **vegas** (every Vegas-tradable stat from props), **vegas+proj**,
**proj**, or **market**. 2026 data: 25 vegas, 88 vegas+proj, 286 proj,
0 market (every player in the FantasyPros list has a projection).

Tests (`FullLeagueBuild`): all props present price from Vegas; partial props
fill the rest from the projection; no props use the projection; no
projection uses the market; Vegas lines equal to the projection price exactly
like the projection alone (max difference 0); a stale or rejected snapshot
falls back to the projection.

Overrides replace a player's DDF Value after the build. A saved draft marks
its overrides' unit with `pie: "per_team"`; one saved before the $200-per-team
pie (JEG-1745) has no mark, and `draft-core.js` scales its overrides by
200 / (28 x starters) once, on load.

### Dollars and snake rank

`pricesFromWeights(weights, league)`:

- Pool: the top `teams x valued slots` players by weight, where valued slots
  are every roster slot except K and DST (IR is filled after the draft).
- Surplus: `teams x budget - teams x roster size x min bid`. K and DST are
  priced at the minimum bid and their dollars stay in the floor.
- Price: `min bid + weight / total weight x surplus`.
- So prices plus $1 for each empty pool slot and each K/DST slot add up to
  exactly `teams x budget` (tested).

`snakeRanks` orders by draft value (ties by key).

**Market and platform** (`roomPrices`) depend on the room's size (JEG-2353; Jeremy, 2026-12-31: "A"):

- **10 teams or more:** the published price at this league's budget (`published`), plus the same opening dollars for every
  player listed above $1, never under the minimum bid. The dollars are the money above the minimums, less the listed
  value, shared by the listed players who will fill the spots. In a default 12-team room that is about +$3 each.
- **Under 10 teams:** `rescaleDollars`, as before: each player's dollars above the minimum keep their share of the
  surplus. No small auction was there to test the new rule on.
- `prices.published` holds the lists before the opening dollars; it is absent in a small room.
- `fixedDollars` and our own prices stay on `rescaleDollars` in every room.

## RB/WR and WR/TE flex slots (JEG-2305)

- **Lineups.** The two slots overlap at WR, so filling slots in turn can bench a player who could start (a WR in RB/WR
  strands the RB). `fillLineup` takes players best first and keeps each one who still fits. "Fits" is Hall's condition: no
  group of positions has more players left over than flex slots that take any of them. Checked against every possible
  lineup.
- **Needs.** In these leagues a team carries `starts`, the positions where one more player would start, because open slots
  alone can't say it. `needFactor` and `canRoster` read it.
- **Values.** The value build is shared with the live site and knows one flex type, so it is not changed. `narrowFlexMix`
  works out who fills the seats with its own functions, holds RBs to RB/WR and FLEX seats and TEs to WR/TE and FLEX ones,
  and passes the counts in as `seatAllocation`. With RB/WR/TE flexes only, this route gives the build's own values to 1e-6.
  Leagues without the two slots never take it.

## Live auction math

State: each team's money left and open slots as counts per slot type (QB,
RB, WR, TE, RBWR, WRTE, FLEX, SUPERFLEX, K, DST, BN; a plain count is refused because it
cannot tell K/DST slots from valued ones; IR and other keys are ignored), the
available players, and the three pre-draft price maps.

| Quantity | Definition |
| --- | --- |
| Inflation factor | `(money left - $1 x open slots) / (value left)`, where value left is the sum of `price - $1` over the best available players who fill the open valued slots. Computed separately for ours, market and platform. Inflation = factor - 1. |
| Inflated price | `$1 + (price - $1) x factor` |
| Held factors | **Market and platform do not use live inflation on the board** (JEG-2311; Jeremy, 2026-12-31: "A"). `DraftCore.heldFactors` works out both once, with every keeper taken and nobody sold, and `state.heldFactors` holds them all draft. In rooms of 10 or more each is `{add: dollars}` (`openingDollars`) and the price is `published + add`, at least the minimum bid (JEG-2353); in smaller rooms it is a multiplier. That reaches Consensus, Draft site, Should sell, rivals' limits, room heat and nominations. Ours, Bid to and the push floor's buy limit keep live inflation. A state without `heldFactors` (simulators, backtests) still inflates all three. Trade-off: these prices don't react if a room goes far off script. |
| Max bid (per team) | `money left - $1 x (open slots - 1)` |
| Walk-away | Our inflated price rounded down to whole dollars, capped at our max bid and at the best max bid among rivals who can roster him + $1 (no rival can force us past that). $1 when he is outside our priced pool but we have a slot; $0 when we have no slot. |
| Push floor | Below. **What the board does today:** walk-aways use **personal inflation by default** (Jeremy, 2026-11-27: "Personal by default (Recommended)"); each row also carries `oursInflatedRoom`, the room-factor price, for reference, and `state.ourFactor = "room"` switches back. The push floor shown is **rule B** (Jeremy, 2026-11-27: "Roster value (Recommended)"): the buy limit, which the board shows as its own number, capped at the best rival max bid - $1. Rules A and C stay in `pushFloors()` for comparison and are not on the board. |

The inflation factor itself is not bounded: late in a draft it can be large
(review probe: $20 and 2 open slots against a rival with $3 for 1 slot and
one $2 player left gives a factor of 20). The rival cap on walk-away is what
keeps the bid sane there ($4 in that probe); the factor is still shown as is.

Scoring presets: `standard`, `half`, `ppr` use ESPN's defaults
(interception -2); `yahoo_standard`, `yahoo_half`, `yahoo_ppr` use Yahoo's
(-1). Any per-stat override can be passed instead of a preset.

### Push floor, thought through

Jeremy (2026-11-27) judged the first three definitions not good enough. This
is the deeper pass, tested in the auction simulator (`tools/draft_sim.mjs`).

**What it is for.** The push floor is the highest bid we will make on a
player. It has two jobs: make the winner pay as much as possible, and never
leave us owning a player we did not want at a price we regret.

**How an auction actually clears.** The winner pays about the runner-up's
limit + $1. So the price of any player is set by the second-highest limit in
the room. If our bid is the runner-up's, every dollar we bid is a dollar the
winner pays; above the top rival's limit, we win instead.

**What the opponent model gives us** (`opponentModel`):

| Estimate | Definition |
| --- | --- |
| Room price | Inflated market price blended 50/50 with the inflated platform price (rooms track the platform's numbers: backtest). Retested on the JEG-2353 prices: the lower price or Consensus alone is worse, Draft site alone no better ([JEG-2372](learnings/2026-12-31-jeg-2372-price-range-result.md)) |
| Rival limit (w) | `min(max bid, room price x need)`; need 1 with an open starting slot, 0.6 bench only, 0 none; spread +/-20% |
| w1, w2 | The highest and second-highest rival limits |
| Clearing price | `min(w1, w2 + $1)`: what the winner pays if we stay out |
| Cost to win | `w1 + $1`: what we pay if we want him |
| Roster value | Our inflated price if he starts for us; half of it if he only fits the bench; 0 if nothing fits |

**Targets, fades and neutral players** (`pushFloors`):

- **Target**: roster value at least $2 over the cost to win. We are buying;
  bid to the buy limit (roster value, capped by walk-away). No push logic.
- **Fade**: roster value at least $2 under the cost to win. We will not win
  him at a fair price, so every dollar we bid only moves the winner's price.
- **Neutral**: within $2. Buy at value, else push.

**The risk we accept.** Getting stuck means our bid is the highest. If the
bid is at or under our roster value, getting stuck costs nothing: we own a
player at a price we are glad to pay. Above roster value, the loss is
`bid - roster value`, times the chance the top rival stops short of our bid.

**Candidates.**

- **A (first draft):** lowest of walk-away, market - $1, best rival max - $1.
  Stops at market - $1 even when we would gladly pay more. It also uses the
  league price, not roster value, so it can overpay for a bench-only player.
- **B: our roster value.** Bid to exactly what he is worth to our roster as
  it stands, on every player. In an English auction this is the strongest
  safe push: the winner pays at least our value, and getting stuck never
  costs anything. Two numbers, kept apart: the **buy limit** (roster value,
  capped at walk-away) is what we bid when we would own him, and may exceed
  every rival's max bid (then we simply win); **push floor B** is the buy
  limit capped at the best rival max bid - $1, because above that no rival
  can top us and the bid is a purchase, not a push (late probe: buy limit
  $4, push floor B $2).
- **C: roster value plus a bounded overreach.** On fades and neutrals, go
  above roster value only while `(chance the top rival tops us) x (dollars
  drained) x 0.5` beats `(chance we are stuck) x (overpay)`, and keep the
  expected overpay under $1 per player, and, like B, never past the best
  rival max bid - $1. The 0.5 says a rival's wasted dollar is worth half of
  one of ours. (`pushFloors()` labels a player we cannot roster "no slot" and
  one we can roster but cannot afford "no money".)

**Simulation** (`tools/draft_sim.mjs`, 300 seeded drafts per policy, seed
2, re-run 2026-11-27 after the delta review of f0fcfb1). 12 teams, Jeremy's
league settings at $200, 2026 data. Rival bots bid their need-weighted room
price with +/-20% noise centred so rooms pay market on average, each with its
own market/platform blend (uniform 0-1; the model assumes 0.5) and +/-10%
position tendencies, so they do not bid the way our opponent model assumes.
Same seeds for every policy.

Four judges (Jeremy, 2026-11-27: "Re-test on 2026 results (Recommended)"
added the fourth):

- **Ours** and **market**: the draft runs on the real 2026 prices; our
  starting lineup is scored with DDF Value, or with market dollars.
- **Truth**: a separate run where each player's true value is drawn first
  (around the mean of ours and market, +/-25%), and ours and market are each
  an independent estimate of it (+/-20% apiece); our starting lineup is
  scored by the true values.
- **Realized**: the draft runs on the real 2026 prices; our whole roster
  (starters and bench) is scored by the 2026 DDF Value of what each player
  actually scored, weeks 1-11 scaled to 17 (the outcome test's values).

Re-run 2026-11-27 with ours by availability and Vegas scaled to projections
(300 drafts, seed 2). Each policy minus B, paired by seed (mean +/- standard
error):

| Policy | Ours judge | Market judge | Truth judge | Realized judge |
| --- | --- | --- | --- | --- |
| Walk-away, room inflation | -60.0 +/- 0.8 | -87.7 +/- 1.0 | -8.0 +/- 0.9 | -27.4 +/- 3.3 |
| Walk-away, personal | -10.2 +/- 0.6 | -3.3 +/- 0.7 | -4.9 +/- 0.4 | -49.4 +/- 3.0 |
| A, personal | -7.3 +/- 0.5 | +3.2 +/- 0.6 | -4.5 +/- 0.3 | -36.8 +/- 3.1 |
| C, personal | -1.1 +/- 0.2 | 0.0 +/- 0.2 | -7.3 +/- 0.4 | -6.7 +/- 1.4 |

B means per draft: 217.8 (ours), 160.6 (market), 220.6 (truth), 299.3
(realized roster; 253.3 for its starters alone).

What it shows:

1. **B wins under the realized 2026 judge,** by far the most: +36.8 over A,
   +49.4 over plain walk-away, +6.7 over C. It also wins under ours and
   truth. Only the market judge prefers A (+3.2), and only narrowly. B
   stays the board default.
2. **Personal inflation, measured alone** (personal minus room walk-away):
   +49.8 +/- 1.0 (ours), +84.4 +/- 1.1 (market), +3.0 +/- 1.0 (truth),
   **-22.0 +/- 3.8 (realized)**. With room inflation the plain walk-away
   policy left $101 unspent but bought cheaper players who outscored their
   price in 2026. Combined with B the board beats the first engine under
   every judge (-60.0 / -87.7 / -8.0 / -27.4 above), but personal inflation
   on its own did not help against 2026 results. One season, one league
   shape: a question for Jeremy, not a change.

Decided 2026-11-27: personal inflation is the board default ("Personal by
default (Recommended)") and the board's push floor is B ("Roster value
(Recommended)"). Limits: bots do not nominate strategically; one league
shape; the truth world assumes ours and market are equally accurate. Under
the market judge B now trails A (A - B = +3.2 +/- 0.6 in the table above), so
B's edge rests on the truth judge and should be re-checked with the USO
auction and real-room tendencies.

## Extra backups in the auction (JEG-1990, 2026-12-23)

Every backup in an auction is worth 0.5 of his price, however many we hold.
That includes a player better than one of our starters, a known error with a tested, switched-off fix
(`upgradeRule`, [JEG-2287](learnings/2026-12-29-jeg-2287-why-bidding-higher-won.md)).
Jeremy, 2026-12-23: "A", a lower value for extra backups in snake drafts only
([snake.md](snake.md), "Extra backups"). This is the test that decided it:
the auction with the snake decay, minus the auction without it, each policy
paired by seed (300 drafts, seed 2, mean +/- standard error). Inputs are the
JEG-1979 run's (FP 2026-09-11, Vegas 2026-09-12, ESPN and ECR pages fetched
2026-12-23). The code for it is commit 931abfa43; the simulators were
uncommitted scratch copies that tracked our bench counts.

| Simulator, policy | Ours judge | Market judge | Truth judge | Realized judge | Unspent $ |
| --- | --- | --- | --- | --- | --- |
| Main, B (board default) | -3.9 +/- 0.5 | -7.2 +/- 0.7 | +0.2 +/- 0.1 | -24.2 +/- 2.7 | 7.6 to 21.4 |
| Main, C | -3.4 +/- 0.5 | -6.2 +/- 0.8 | +0.2 +/- 0.1 | -24.3 +/- 2.8 | 7.2 to 19.6 |
| Main, A | +0.1 +/- 0.4 | +3.5 +/- 0.5 | +0.2 +/- 0.1 | -2.4 +/- 2.6 | 1.9 to 1.4 |
| Main, walk-away | -0.2 +/- 0.5 | +0.2 +/- 0.5 | 0.0 +/- 0.2 | +2.2 +/- 2.0 | 1.2 to 0.9 |
| JEG-1979, B | -1.5 +/- 0.6 | -2.1 +/- 0.9 | 0.0 +/- 0.0 | -27.0 +/- 2.7 | 5.5 to 17.7 |
| JEG-1979, C | -1.1 +/- 0.6 | -1.9 +/- 0.9 | +0.2 +/- 0.1 | -26.4 +/- 2.7 | 5.2 to 17.6 |
| JEG-1979, A | -0.3 +/- 0.4 | +2.1 +/- 0.5 | 0.0 +/- 0.1 | -4.4 +/- 2.1 | 1.6 to 1.1 |
| JEG-1979, walk-away | -0.7 +/- 0.4 | -0.2 +/- 0.4 | -0.1 +/- 0.2 | +1.8 +/- 1.6 | 1.4 to 1.4 |

1. **The auction did not have the extra-QB problem.** Under B on main's
   simulator we ended with 1.02 QBs and 1.09 TEs without the decay, and 1.64
   and 1.85 with it.
2. **The loss comes from RB and WR.** With the decay limited to QB and TE,
   B moves by +0.2 +/- 0.2 on the realized judge and 0.0 on ours.
3. **Two causes fit the runs.** Money we no longer bid on RB/WR depth goes
   unspent. And the factor counts bodies, not quality: 37% of the sales we
   lost only to the decay were players priced above our own worst starter in
   the position's own slots (FLEX not counted), yet valued as deep backups.
4. The realized judge scores the whole roster, so it credits bench players
   in full. Realized starters alone still fall (B on main -15.6 +/- 2.1).

## Cheap-end simulator and inflation re-test (JEG-1739, 2026-12-16)

**Simulator changes** (`tools/draft_sim.mjs`):

1. **Rival nominations follow a real auction.** Rivals used to nominate at
   random among the three priciest players they could roster, so cheap
   players waited for a broke endgame. Now they draw a rank in their order
   from a mix of two exponentials: with chance 0.85 the half-life is 5.5
   ranks (the room's next star), otherwise 46 (sleepers, fades, fillers).
   `tools/draft_nom_calibrate.mjs` fits this by maximum likelihood to the
   159 skill-player nominations of the USO 2026 auction, in sale order
   (`tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt`).
   Log-likelihood is -568.0, against -604.6 for one exponential (half-life
   11.5). Only 34% of real nominations were in the top 3 left, the only
   ranks the old rule could reach. One league and one season, and the fit
   ignores the roster filter, because the paste does not say who nominated.
2. **Rivals order the cheap end by ECR.** Both dollar curves price only
   about 120 players, but 156 skill slots fill. Players past the curves
   were ordered by key, i.e. at random. Now the order is market dollars,
   then platform dollars, then FP ECR rank (`rivalOrder`;
   `buildPrices` returns `ecrRank`).
3. **Rival limits round to the nearest dollar,** not down. The runner-up
   shift assumes a continuous limit, so flooring took $0.50 off every
   rival limit.
4. **Spend-down and room inflation under both rules.** Spend-down's factor
   is `room + (personal - room) x share of our slots filled`. It is run as
   `walkaway-spenddown` and `B-spenddown`, and room inflation as `B-room`.
   Our own nominations still use the plain personal factor.
5. **Cheap-end diagnostics.** Each policy now reports, per market price
   band, the players sold, their mean price, their mean position in the
   sale order and our buys (`results.<policy>.bands`).

**Inputs.** These inputs were rebuilt on 2026-12-16; the files are not in the
repo. FP projections (snapshot 2026-09-11) and Vegas season lines
(2026-09-12) came from Supabase. ESPN 2026 values and the FP half-PPR ECR
page (updated 9/10) were fetched the same day. Main's simulator on these
inputs gives B means of 216.7 (ours), 160.7 (market), 220.5 (truth) and 298.6
(realized). Ours, market and truth are within about 1 point of the
2026-11-27 table. The realized judge moved: walk-away with room inflation
went from -27.4 to -47.0 against B.

```bash
node tools/draft_sim.mjs --fp fp.json --vegas vegas.json --espn espn.json \
  --ecr-dir <dir> --actuals data/inputs/weekly_actuals_2024_2026.csv \
  --drafts 300 --seed 2 > sim_jeg1739.json
node tools/draft_nom_calibrate.mjs --fp fp.json --vegas vegas.json \
  --espn espn.json --ecr-dir <dir> \
  --paste tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt
```

**Results** (300 drafts, seed 2). Each row is the policy minus B, paired by
seed (mean +/- standard error). "Main" is the old simulator on the same
inputs.

| Policy | Ours judge | Market judge | Truth judge | Realized judge | Unspent $ |
| --- | --- | --- | --- | --- | --- |
| Walk-away, room | -51.5 +/- 1.0 (main -60.7) | -74.4 +/- 1.0 (-88.8) | -9.7 +/- 0.9 (-7.4) | -34.8 +/- 3.6 (-47.0) | 93.0 |
| Walk-away, personal | -0.6 +/- 0.7 (-10.5) | +4.5 +/- 0.9 (-3.4) | -4.5 +/- 0.6 (-4.9) | -12.1 +/- 3.6 (-55.5) | 1.3 |
| Walk-away, spend-down | -7.4 +/- 1.0 | -4.2 +/- 1.1 | -7.1 +/- 1.0 | -32.1 +/- 3.9 | 3.9 |
| A, personal | +4.1 +/- 0.6 (-7.8) | +15.2 +/- 0.9 (+2.8) | -2.9 +/- 0.4 (-4.5) | -2.2 +/- 3.1 (-39.1) | 2.0 |
| B, room | -59.9 +/- 1.0 | -81.5 +/- 1.1 | -6.9 +/- 0.9 | -69.3 +/- 3.6 | 117.8 |
| B, spend-down | -13.1 +/- 1.0 | -15.5 +/- 1.2 | -2.7 +/- 0.9 | -38.2 +/- 3.6 | 19.4 |
| C, personal | +0.2 +/- 0.2 (-1.1) | +0.3 +/- 0.3 (-0.3) | -5.3 +/- 0.4 (-7.6) | -0.8 +/- 1.0 (-8.2) | 7.2 |

B (personal) means per draft: 205.8 (ours), 143.5 (market), 218.4 (truth)
and 266.5 (realized roster; 231.7 for starters). B leaves $7.2 unspent
(main: $1.3).

Inflation factor, same rule, every judge:

| Contrast | Ours | Market | Truth | Realized |
| --- | --- | --- | --- | --- |
| Walk-away: personal - room | +50.9 +/- 1.0 | +78.9 +/- 1.1 | +5.2 +/- 1.0 | **+22.7 +/- 3.9** (main -8.5; 2026-11-27 -22.0) |
| Walk-away: spend-down - personal | -6.8 +/- 1.0 | -8.7 +/- 1.0 | -2.6 +/- 1.1 | -20.0 +/- 3.9 |
| B: personal - room | +59.9 +/- 1.0 | +81.5 +/- 1.1 | +6.9 +/- 0.9 | +69.3 +/- 3.6 |
| B: spend-down - personal | -13.1 +/- 1.0 | -15.5 +/- 1.2 | -2.7 +/- 0.9 | -38.2 +/- 3.6 |

The nomination change does almost all of this. With nominations alone and
the old floor rounding, walk-away personal - room on the realized judge is
+22.4 +/- 3.7, and A - B is -7.4 +/- 3.2.

What it shows:

1. **Personal inflation now wins under every judge.** That holds with the
   walk-away and with B. The realized loss on 2026-11-27 (-22.0) came from
   the top-3 nomination rule: with room inflation we sat on cash until the
   cheap end sold for $1.
2. **Spend-down loses to personal everywhere.** That holds under both rules
   and all four judges (-20.0 and -38.2 on the realized judge). Starting on
   the room's factor leaves money for a cheap end that no longer comes last.
   Spend-down still beats room inflation.
3. **B against A is now split.** A beats B under the ours judge (+4.1) and
   the market judge (+15.2). B beats A under the truth judge (+2.9 +/- 0.4).
   The realized judge is a tie (-2.2 +/- 3.1). On 2026-11-27, B won under
   every judge but market. No default is changed; the question is on
   JEG-1739.
4. **The cheap end is placed right but still priced low.** Sale positions
   by market band match USO 2026. The mean position in the sale order is
   0.13 / 0.29 / 0.43 / 0.63 / 0.81 from $35+ down to unpriced; USO's is
   0.11 / 0.27 / 0.45 / 0.65 / 0.77. Prices do not match. The sim's $1-5
   players sell for $2.58, against $4.58 in USO (1.5x their $2.99 market).
   Unpriced players sell for $1.05, against $1.74. The +/-20% lognormal
   noise is too narrow for cheap players. Giving rivals their own personal
   factor was tried (20 drafts). It spent their cash but put it on $35+
   players ($53.3), not on the cheap end ($2.62), so it was dropped. The
   follow-up, JEG-1979, found the cause was rival cash, not noise (next
   section).

## Rival cash reserve: the cheap end at real prices (JEG-1979, 2026-12-23)

**Cause.** Rivals ran out of cash; their noise was not too narrow. When most
$1-5 players came up (sales 82-108), the median rival's max bid was $1.80,
so no noise could lift the price. After 54 sales every USO team could still
bid $12 or more; in the old simulator half the teams were at $19 or less,
three of them at $6 or less.

**Change** (`EVEN_RIVAL_BIDS`, now in `app/draft/draft-mock.js`). A rival keeps $4 back for
each other open slot (`reserve: 4`). When he is short of that, he spreads what
is left evenly (`rivalCap`, whole dollars only). The lognormal +/-20% is unchanged. `--rivals old`
runs the previous behavior (identical to main's simulator on 32 drafts).

**Fit** (`tools/draft_noise_calibrate.mjs`, policy B, 40 drafts, seed 101).
One parameter, fitted to the unpriced, $1-5 and $5-15 bands (109 USO sales).
The score is the sum of squared band errors in units of USO's own standard
error. The $15+ bands (50 sales) are never scored.

| Rival model | Score | Unpriced | $1-5 | $5-15 |
| --- | --- | --- | --- | --- |
| Old | 31.1 | $1.04 | $2.55 | $9.04 |
| Dollar noise only, SD $3 | 25.3 | $1.04 | $2.93 | $9.21 |
| Dollar noise only, SD $6 (unpriced $0) | 21.5 | $1.05 | $3.18 | $9.72 |
| Reserve $3 | 4.8 | $1.48 | $3.98 | $8.78 |
| Reserve $3.75 | 2.2 | $1.62 | $4.66 | $8.67 |
| **Reserve $4** | **2.1** | $1.66 | $4.83 | $8.69 |
| Reserve $4 + dollar noise SD $1.5 | 2.6 | $1.69 | $4.99 | $8.62 |
| Reserve $4.50 | 4.2 | $1.77 | $5.31 | $8.54 |

The dollar noise in those rows was not applied to players with no price. A
separate $1 SD for them moved the unpriced band to $1.18 at most. It was
dropped, so a `--dollar` rerun today also applies to unpriced players.

**Price by band** (policy B, 300 drafts, seed 2, same inputs before and after):

| Market band | Before | After | USO 2026 (+/- SE) | USO sales | Sim sales per draft |
| --- | --- | --- | --- | --- | --- |
| Unpriced | $1.05 | $1.67 | $1.74 +/- 0.19 | 39 | 36.5 |
| $1-5 | $2.59 | $4.81 | $4.58 +/- 0.51 | 43 | 42.5 |
| $5-15 | $9.01 | $8.74 | $10.00 +/- 1.01 | 27 | 27.0 |
| $15-35 (held out) | $22.86 | $21.05 | $22.30 +/- 1.83 | 23 | 23.0 |
| $35+ (held out) | $50.71 | $49.25 | $47.41 +/- 2.74 | 27 | 27.0 |

The before column reproduces the 2026-12-16 table within $0.02 per band.

**Each policy minus B** (300 drafts, paired, mean +/- SE; "old" = `--rivals old`):

| Policy | Ours judge | Market judge | Truth judge | Realized judge | Unspent $ |
| --- | --- | --- | --- | --- | --- |
| **A, personal** | +0.7 +/- 0.7 (old +4.9 +/- 0.6) | +11.3 +/- 0.9 (+14.5 +/- 0.8) | -3.8 +/- 0.5 (-2.4 +/- 0.4) | -32.0 +/- 3.3 (-7.5 +/- 3.2) | 1.6 |
| Walk-away, room | -32.1 +/- 1.2 | -44.3 +/- 1.6 | -13.7 +/- 1.0 | -34.2 +/- 3.9 | 66.1 |
| Walk-away, personal | -4.8 +/- 0.9 | +0.7 +/- 1.1 | -4.4 +/- 0.6 | -37.9 +/- 3.2 | 1.4 |
| Walk-away, spend-down | -9.4 +/- 1.0 | -5.3 +/- 1.2 | -11.3 +/- 1.0 | -43.9 +/- 3.8 | 2.6 |
| B, room | -35.0 +/- 1.1 | -47.2 +/- 1.5 | -10.6 +/- 0.9 | -39.6 +/- 3.9 | 92.1 |
| B, spend-down | -10.5 +/- 1.1 | -12.6 +/- 1.4 | -6.9 +/- 1.0 | -34.9 +/- 3.7 | 15.7 |
| C, personal | -0.4 +/- 0.2 | -0.5 +/- 0.3 | -1.6 +/- 0.3 | -2.0 +/- 1.1 | 5.3 |

B means per draft: 208.8 (ours), 150.0 (market), 219.8 (truth), 273.3
(realized roster; 236.4 for starters). B leaves $5.5 unspent.

What it shows:

1. **A no longer wins.** B beats A on the truth and realized judges, ours is
   a tie, and A keeps the market judge. The default stays B with personal
   inflation (Jeremy, 2026-12-22). At reserves of $3, $3.75 and $5 (100
   drafts each) B also wins truth (3.6 to 4.9) and realized (18.7 to 32.8),
   and A wins market (5.1 to 13.7).
2. **Personal inflation still beats room inflation under B** on all four
   judges (+35.0, +47.2, +10.6, +39.6). Under the plain walk-away the realized
   judge is now a tie (-3.8 +/- 4.0; old +20.1 +/- 3.7).
3. **Spend-down still trails personal** under both rules, though the
   walk-away realized gap is within two SEs (-6.0 +/- 3.5).

Limits:

- **The $15-35 band got worse:** $0.56 over USO before, $1.25 under now
  (0.7 of USO's SE). $35+ improved from $3.30 over to $1.84 over. $5-15, a
  fitted band, slipped from $0.99 under to $1.26 under.
- **The unpriced mean matches for the wrong reason.** The five or so with an
  ESPN value sell for $5.16 (USO $2.60, 5 sales). Those with no price anywhere
  still go for $1.01 (USO $1.62, 34 sales).
- **Rival cash is too even, and lasts too long.** Every rival keeps the same
  $4. After 135 sales the sim's top max bids are $16, $15 and $13; USO's were
  $4, $4 and $2. A reserve that varies by rival fixes this (next section).
- One league, one season. Fitted and tested on the same auction; only the
  $15+ bands were held out.

## Reserves that vary by rival (JEG-2111, 2026-12-26)

**Status: the simulator's default since 2026-12-26** (Jeremy, 2026-12-26: "A",
make varied rivals the default). It passed the acceptance rule below.
`--rivals calibrated` runs $4 for all (`EVEN_RIVAL_BIDS`), `--rivals old` the
rule before JEG-1979. Nothing on the draft page reads the simulator.

**Change** (`VARIED_RIVAL_BIDS`, now in `app/draft/draft-mock.js`), two parts:

1. Each rival draws his own reserve per draft, exponential with the same $4
   mean. Many keep little, a few keep a lot. This adds no fitted number.
2. With chance 0.3 a rival likes a player and will pay up to what he set aside
   for one slot, whatever the published price (`like`, one fitted number).

**Set before any candidate ran.** Fit on 40 drafts, seed 101. Pick the lowest
sum of squared errors over both unpriced groups, $1-5 and $5-15 (in USO
standard errors) plus late max bids (in $2 units), among rules that worsen
neither $15+ band by over 0.1 USO SE. Accept if, over 300 drafts at each of
seeds 2 and 3, the late max bids and both unpriced groups move closer to USO
by over 2 paired SEs, the $15+ limit holds, the JEG-1979 score rises by at most
1, and a second real auction fits no worse (at most +1).

**USO 2026** (policy B, 300 drafts; simulation SE $0.14 or less):

| Measure | USO (+/- SE) | $4 for all, seeds 2 / 3 | Varied, seeds 2 / 3 |
| --- | --- | --- | --- |
| Mean of top 3 max bids after 135 sales | $3.33 | $15.50 / $15.19 | **$3.81 / $3.34** |
| Unpriced, ESPN lists a value (5 sales) | $2.60 +/- 0.93 | $5.30 / $5.29 | **$2.75 / $2.58** |
| Unpriced, no price anywhere (34) | $1.62 +/- 0.16 | $1.02 / $1.01 | **$1.66 / $1.63** |
| $1-5 (43) | $4.58 +/- 0.51 | $4.81 / $4.79 | $4.46 / $4.35 |
| $5-15 (27) | $10.00 +/- 1.01 | $8.74 / $8.76 | $9.88 / $9.88 |
| $15-35 (23) | $22.30 +/- 1.83 | $21.05 / $21.10 | $21.15 / $21.17 |
| $35+ (27) | $47.41 +/- 2.74 | $49.25 / $49.24 | $48.44 / $48.61 |

$15-35 did not really move: the gap shrinks by $0.10 +/- 0.07 and $0.07 +/-
0.06. The JEG-1979 score goes from 1.9 to 0.3 and 0.2.

Top-3 max bids at earlier points, never fitted (40 drafts, seed 101): after 54
sales USO $69, $4 for all $63, varied $86; after 81, $42 / $29 / $40; after
108, $20 / $22 / $16.

**Hold-out: the 12-team ESPN keeper room** ([backtest.md](backtest.md)),
standard scoring, 27 keepers on rosters at the start. Its file has no sale
order, so only prices can be compared. Total squared error over the six groups
falls from 14.5 to 4.4 (seed 2) and 14.8 to 4.6 (seed 3).

| Band | Room (+/- SE) | $4 for all | Varied |
| --- | --- | --- | --- |
| Unpriced, ESPN lists a value (9) | $4.89 +/- 2.78 | $4.09 | $2.44 (worse) |
| Unpriced, no price anywhere (17) | $1.76 +/- 0.25 | $1.03 | $1.94 |
| $1-5 (38) | $4.26 +/- 0.55 | $4.93 | $4.52 |
| $5-15 (19) | $12.32 +/- 1.36 | $9.56 | $10.04 |
| $15-35 (17) | $21.53 +/- 2.47 | $21.57 | $21.39 |
| $35+ (16) | $51.56 +/- 2.84 | $53.13 | $52.46 |

**Every candidate** (40 drafts, seed 101; lower is better; "no" = a $15+ band
got worse by more than the limit):

| Rule | Score | $15+ limit |
| --- | --- | --- |
| $4 for all (default until 2026-12-26) | 62.6 | - |
| Uniform, mean $4, half / full spread | 52.8 / 28.8 | no / no |
| Uniform, full spread, mean $3 / $5 / $6 | 19.5 / 47.2 / 66.1 | no / no / no |
| 25% / 50% of rivals keep nothing, mean $4 | 49.8 / 15.0 | no / no |
| Exponential, mean $3 / $4 / $5 / $6 | 15.4 / 15.5 / 18.7 / 26.4 | yes / yes / no / no |
| $4 for all; no market price counts as $1 in a rival's blend | 59.7 | yes |
| $4 for all, like 0.1 / 0.2 / 0.3 / 0.4 | 45.4 / 65.9 / 96.0 / 133.9 | yes / no / no / no |
| Uniform, mean $3, like 0.1 to 0.4 | 6.1 / 3.2 / 3.5 / 5.5 | no |
| Uniform, mean $4, like 0.1 to 0.4 | 11.4 / 8.5 / 12.2 / 17.8 | no |
| Uniform, mean $5, like 0.1 to 0.4 | 23.5 / 22.2 / 31.6 / 43.7 | no |
| Exponential, mean $3, like 0.1 to 0.4 | 8.5 / 4.5 / 2.8 / 2.1 | yes |
| **Exponential, mean $4, like** 0.1 / 0.2 / **0.3** / 0.4 | 4.5 / 1.0 / **0.6** / 2.1 | yes |
| Exponential, mean $5, like 0.1 to 0.4 | 4.8 / 2.8 / 4.6 / 11.0 | no |

The last six rows were also run with the $1 blend rule. It moved the score by
3 or less and never beat 0.6 (best 0.7), so it was left out.

**Each policy minus B under varied rivals** (300 drafts, seed 2, paired, mean
+/- SE; in brackets $4 for all, re-run on the same code):

| Policy | Ours judge | Market judge | Truth judge | Realized judge | Unspent $ |
| --- | --- | --- | --- | --- | --- |
| **A, personal** | -2.1 +/- 0.8 (+0.6) | +8.5 +/- 1.0 (+11.3) | -3.6 +/- 0.5 (-3.8) | -18.1 +/- 3.3 (-28.6) | 0.7 |
| Walk-away, room | -23.9 +/- 1.1 (-28.7) | -33.8 +/- 1.9 (-44.3) | -14.1 +/- 1.0 (-13.7) | -10.0 +/- 3.5 (-30.5) | 46.8 |
| Walk-away, personal | -6.2 +/- 0.8 (-4.3) | -1.3 +/- 1.1 (+0.7) | -4.5 +/- 0.5 (-4.4) | -19.7 +/- 3.3 (-33.9) | 0.8 |
| Walk-away, spend-down | -11.0 +/- 0.9 (-8.4) | -8.1 +/- 1.3 (-5.3) | -10.5 +/- 1.1 (-11.3) | -27.8 +/- 3.7 (-39.2) | 1.2 |
| B, room | -36.4 +/- 1.1 (-31.2) | -58.3 +/- 1.7 (-47.2) | -11.0 +/- 0.9 (-10.6) | -42.4 +/- 3.5 (-35.3) | 82.7 |
| B, spend-down | -8.0 +/- 0.9 (-9.4) | -9.1 +/- 1.6 (-12.6) | -6.9 +/- 1.0 (-6.9) | -15.6 +/- 3.5 (-31.2) | 11.3 |
| C, personal | -0.3 +/- 0.2 (-0.3) | +0.1 +/- 0.3 (-0.5) | -3.4 +/- 0.4 (-1.6) | +0.5 +/- 1.1 (-1.8) | 2.9 |

B means per draft, varied (bracket: $4 for all): 187.8 (186.5) ours, 151.5
(150.0) market, 222.4 (219.8) truth, 236.0 (244.0) realized. The bracket
differs from the JEG-1979 table on the ours, truth and realized judges, though
the sale prices are the same to the cent: the judges' DDF values come from
today's code and actuals file.

**No policy conclusion changes.** B still beats A on truth and realized, now
also on ours, and A keeps the market judge. Personal inflation still beats
room inflation under B on all four judges.

**The test that held it back.** `test_cheap_players_sell_above_market_by_default`
needs $1-5 players to sell above 1.2x market. On its first made-up pool varied
rivals paid $3.7 to $3.8 (1.0x; 60 drafts at each of 3 seeds) and failed; $4
for all paid $4.4. That pool did not look like a real room: 30 players at $1-5
and 41 at $5-15, where USO sold 43 and 27. The pool now has USO's count in
every band, its $68.50 top price and its $3 mean for $1-5 players. The shape
was fixed before any result was seen, and the 1.2x bar did not change. There,
30 drafts at each of seeds 1, 5 and 9:

| Rule | $1-5 (market $3) | Unpriced |
| --- | --- | --- |
| Old | $2.22 to $2.31 | $1.06 to $1.10 |
| $4 for all | $4.43 to $4.51 | $1.57 to $1.61 |
| Varied (default) | $3.67 to $3.87 | $1.62 to $1.75 |

Varied clears the bar only narrowly on this pool. On USO's own prices it pays
$4.35 to $4.46 against the room's $4.58.

Limits:

- Two rooms, one season. `like` was fitted to USO only.
- The ESPN-value group is 5 sales in USO and 9 in the keeper room, and the two
  rooms disagree about it ($2.60 and $4.89).
- Teams leave too much unspent: rivals $56 in total against $35 for all of
  USO (no change from $4 for all), and $62 in the keeper room ($41 before).

## Simulated rivals the page can run (JEG-2365, 2026-12-31)

`app/draft/draft-mock.js` (`window.DraftMock`) holds the rivals above: their
reserves, nominations, bid limits and the sale. `tools/draft_sim.mjs` drafts
against the same file, so there is one definition of a rival. The page loads it
only for `planSlot`, which the roster planner shares (JEG-2288); the mock screen
is a later ticket. Behavior did not change: `tests/test_draft_mock.py` compares the
simulator's whole output with hashes recorded before the move. A planned change
to rivals, engine prices or our bid rules has to update those hashes and say why.

| Function | What it does |
| --- | --- |
| `start({league, prices, pos, me, seed, ...})` | A new draft. Optional: `keepers`, `budgets` per team, `available`, `draft`, `first`, `rivalBids` |
| `rivalNomination(state)` | The nominating rival's player. Throws on our turn |
| `auction(state, key, ourBid)` | The sale: winner, price, everyone's limit. 0 or null is a pass. Changes nothing |
| `record(state, sale)` | The next state. The old one is untouched, so keeping it is an undo |

`state.nominator` is the team up now, null when the draft is over. The caller
always supplies our bid and our nomination.

- **Live inflation, always.** The rivals were fitted to prices that move with
  the money left, so `liveFactors` never reads `state.heldFactors` (JEG-2311).
  A mock's prices will therefore drift from the board's Should sell.
- **League shape** comes from the league passed in: any team count, 2 QB,
  superflex, RB/WR, WR/TE, no bench. Rivals were fitted to one 12-team, one-QB
  league, so other shapes run by the same rules but are not calibrated.
- **K and DST are not auctioned.** Their slots and minimum bids come off first,
  as in the simulator. A kept K or DST costs only what he went for over that.
- **A team that keepers leave without the minimum bid per open slot sits out.**
  Before, the simulator could let such a team nominate and go below $0.
- **If we nominate a player, pass, and no rival bids, he is ours at the
  minimum.** If one rival bids, he also pays only the minimum: our nomination
  does not count as an opening bid. Both are as the simulator always did.

## The roster planner's number (JEG-2288, 2027-01-01)

`app/draft/draft-plan.js` (`window.DraftPlan`) is the planner that passed the
season test, moved out of `tools/draft_planner.mjs` with no change to its math.
The card shows `forBoard()` under the price bar. **Nothing else reads it:** Bid
to, the verdict, the steps and nominations are as before (Jeremy, 2027-01-01:
"A", show it beside Bid to and switch nothing yet).

- **Bench seats count for 35% of value** (`BENCH`), the version that passed.
- **Room heat** compares each sale with what it should have cost just before it.
  Those expected prices are remembered, so a new sale needs one look-up.
- **K and DST** leave the plan with $1 each, as in the simulator.
- **Rival prices move with the money left,** as in the season test. Should sell
  on the same card holds them (JEG-2311), so the two can drift apart. Holding
  them here did worse: see the
  [learnings](learnings/2027-01-01-jeg-2288-planner-on-the-board.md).
- **Hidden** in superflex leagues and when the minimum bid isn't $1, because the
  planner can't handle either. Also hidden for K and DST and with `?beta=none`.
- **Hidden with two or more QB spots** (2027-01-01). Rivals' prices come from
  one-QB rooms, so the planner expected good QBs to go cheap: at the start of a
  12-team two-QB draft it read $11 on Joe Burrow when Bid to was $45, and was
  under Bid to on all of the top 24 QBs, by $32 on average ($3 with one QB).
- It was tested in 12-team, one-QB leagues only. It passed again on the JEG-2353 prices, with 3 WR / 5 bench and 2 WR / 6 bench
  ([JEG-2398](learnings/2027-01-02-jeg-2398-planner-retest.md)). Changing prices again means testing it again.

`tests/test_draft_plan_board.py` mirrors whole drafts and requires the board and
the simulator's planner to give the same bid.

## The Game plan (JEG-2303, 2027-01-01)

`app/draft/draft-gameplan.js` (`window.DraftGamePlan`) holds the logic of the
Game plan tab. It returns facts and dollars as plain data and remembers
nothing, so an undo is just the earlier state. The tab
(`draft-gameplan-screen.js`) holds the first plan, one for each draft:
[which draft it belongs to](saved-leagues.md#the-game-plans-first-plan).

| Function | What it returns |
| --- | --- |
| `first(state, model, opts)` | The plan before the draft, keepers in. The same at any point of the draft |
| `update(first, state, model, opts)` | The plan now with every spot, what each target became, money by position, groups, new and dropped targets |
| `check(first, state, model)` | A mock against its plan: targets landed, miss on expected price, roster value. Plain data to save. A player of ours with no price is never $0: he is named in `unpriced`, left out of `value.roster`, and `value.difference` is null |
| `unavailable(state, model)` | `snake`, `two_qb`, `superflex`, `min_bid`, `not_covered`, or null. The others return `{available: false, reason}`; a team with under $1 a spot gives `no_money` |

- **The picker is the roster planner's** (`DraftPlan.bestPlan`, `BENCH`), with two
  inputs of its own. A player costs his Should sell, not the planner's cost to
  beat the best rival. Only players who should sell at or under Bid to are in
  the pool. So every dollar on the tab is one the board shows, but this is not
  exactly the plan JEG-2288 tested.
- **Bid to is never under $1** for a spot in the plan: it has to be filled.
- **A backup** fits the spot, should sell at or under Bid to, and keeps the plan
  inside the budget if he replaces the target. One player can back up two spots.
- **K and DST** are the best left by expert rank, at $1. They count in the spend
  but not in landed, miss or value.
- **Expected price** of a sale is his Should sell in the first plan.
- **"New" group:** its average before the draft, over everyone then in it, was
  not on that side.
- **`opts.tendencyFor`** is the room heat the page gives Should sell when past
  auctions are loaded. `first` needs the heat before the first sale.
- **Off for leagues that start two or more QBs** (`two_qb`). Should sell comes from
  one-QB drafts, so a 12-team plan took five QBs and left $92 unspent. Revisit
  once those prices are fixed: numbers in the
  [learnings](learnings/2027-01-01-jeg-2303-game-plan-logic.md).

Following it did not beat sticking with the first plan, so the tab is to
show facts only, with no advice to move money between positions:
[result](learnings/2027-01-01-jeg-2399-game-plan-result.md).
`tests/test_draft_gameplan.py` replays whole mocks and checks the plan before
every sale.

## Playing a mock auction (JEG-2402, 2027-01-01)

`app/draft/draft-mock-play.js` (`window.DraftMockPlay`) joins the rivals
(`DraftMock`) to the Game plan (`DraftGamePlan`). **No page loads it yet.**

| Function | What it does |
| --- | --- |
| `start(state, model, {seed})` | Makes the first plan, then the room. Returns `{available: false, reason}` where there is no plan (the reasons above) or when keepers leave a team unable to fill its roster (`keepers`) |
| `next(mock)` | The sale that is up: nominator, the rival's player, our max bid, and whom we can put up on our turn |
| `step(mock, {key, bid})` | One sale. `bid` is the most we will pay (0 or none: pass) |
| `undo(mock)` | The mock before the last step |
| `record(mock, model)` | Plain data: seed, setup, our choices, sales, the first plan and the result |
| `load(record, model)` | The same mock again, or `bad_record`, `prices_changed`, `replay_differs` |
| `compare(mock, model)` | `DraftGamePlan.check`, without counting an unpriced player as $0 |

- **The real draft is left alone.** From its state the mock takes the league, our
  team, the keepers, the value overrides and `ourFactor`. No sale and no past
  auction goes in, and nothing is written.
- **Our bid is a limit,** as in `DraftMock.auction`: one most-we-pay per player,
  and the price is one minimum bid over the next limit.
- **K and DST** are not auctioned. When the auction ends each open spot is filled
  at the minimum bid, in seat order, best expert rank first. Nobody can nominate
  one.
- **The plan uses no past auctions** unless the caller passes `tendencyFor`.
- **A saved mock replays from its seed and choices** only while prices, ranks and
  rival rules are the same. The record itself stays readable when they move.
- The rivals were tuned on a 12-team, one-QB league. Other shapes run by the
  same rules but are not calibrated.

## Worked example (hand-checked; the test matches it to the dollar)

**Pricing.** 2 teams, $10 each, slots RB, WR, BN (3), min $1. Weights a 30,
b 20, c 10, d 5, e 5, f 0. Pool = 6, surplus = 20 - 6 = 14, total weight 70.
a = 1 + 30/70 x 14 = **$7**, b = **$5**, c = **$3**, d = **$2**, e = **$2**;
f has no weight, so one pool slot goes for $1. 7+5+3+2+2+1 = $20.

**Auction state.** 3 teams, $30 each, slots QB, RB, WR, TE. We are A.
Sold: A paid $15 (RB); B paid $10 (WR) and $6 (QB); C paid $1 (TE).

| Team | Money left | Open slots | Max bid |
| --- | --- | --- | --- |
| A (us) | $15 | QB, WR, TE | 15 - 2 = **$13** |
| B | $14 | RB, TE | 14 - 1 = **$13** |
| C | $29 | QB, RB, WR | 29 - 2 = **$27** |

Money left $58, open slots 8, surplus left 58 - 8 = **$50**.
Value left (ours): best 8 available are P5 12, P6 10, P7 8, P8 6, P9 6, then
three $2 players (P10, P11, P12; P13 is the 9th): 11+9+7+5+5+1+1+1 = **$40**.
Factor 50/40 = **1.25** (inflation **+25%**). Market value left is also $40
(16, 11, 8, 5, 4, 2, 1, 1 less $1 each), so market factor is also 1.25.

Push floor is rule B (the board since 2026-11-27): buy limit (what he is
worth to A's roster; every open A slot here is a starting slot, so it equals
the walk-away) capped at the best rival max bid - $1. Rule A is shown for
comparison only.

| Player | Pos | Ours | Mkt | Ours infl. | Mkt infl. | Walk-away = buy limit | Best rival max | Push floor B | Rule A (comparison) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P5 | QB | 12 | 16 | 14.75 | 19.75 | min(13, 14) = **13** | C 27 | min(13, 26) = **13** | min(13, 18, 26) = 13 |
| P6 | WR | 10 | 8 | 12.25 | 9.75 | **12** | C 27 | min(12, 26) = **12** | min(12, 8, 26) = 8 |
| P7 | RB | 8 | 11 | 9.75 | 13.5 | **0** (no RB slot) | 27 | **none** | none |
| P8 | TE | 6 | 4 | 7.25 | 4.75 | **7** | B 13 | min(7, 12) = **7** | min(7, 3, 12) = 3 |
| P9 | WR | 6 | 5 | 7.25 | 6.0 | **7** | C 27 | **7** | min(7, 5, 26) = 5 |
| P11 | TE | 2 | 2 | 2.25 | 2.25 | **2** | B 13 | **2** | min(2, 1, 12) = 1 |
| P12 | QB | 2 | 1 | 2.25 | 1.0 | **2** | C 27 | **2** | none |

Each rule binds at least once: our max bid caps P5's walk-away, the missing
slot zeroes P7, and (variant) the rival cap holds P5's push floor under his
buy limit. Where B and A differ, A stopped at market - $1 on players we would
gladly own at our price (P6, P8, P9, P11).

**Variant (rival cap).** Same money and counts, but only B has an open QB
slot (B: QB, WR; C: RB, WR, TE). P5's best rival is now B at $13, so his
push floor is min(13, 13 - 1) = **$12** while his buy limit stays **$13**:
above $12 no rival can top us, so a $13 bid is a purchase, not a push.

The tables above use the room factor (`ourFactor: "room"`). **With the
default personal inflation** (since 2026-11-27): A holds $12 of the room's
$50 surplus but 3 of its 8 open valued slots, so A's factor is
12 / (40 x 3/8) = **0.8**; market prices stay on the room factor (1.25).
On the board the market factor is held where the draft opened instead: $90 for
12 spots is $78 spare over $40 of value, so **1.95** (P5 shows $30.25).
Ours inflated = 1 + (ours - 1) x 0.8:

| Player | Ours | Ours infl. (personal) | Room, for reference | Walk-away = buy limit | Push floor B |
| --- | --- | --- | --- | --- | --- |
| P5 | 12 | 9.8 | 14.75 | **9** | min(9, 26) = **9** |
| P6 | 10 | 8.2 | 12.25 | **8** | **8** |
| P7 | 8 | 6.6 | 9.75 | **0** (no RB slot) | none |
| P8 | 6 | 5.0 | 7.25 | **5** | min(5, 12) = **5** |
| P9 | 6 | 5.0 | 7.25 | **5** | **5** |
| P11 | 2 | 1.8 | 2.25 | **1** | **1** |
| P12 | 2 | 1.8 | 2.25 | **1** | **1** |

A is short of money for its open slots (it overspent on P1), so personal
inflation lowers its bids; a team holding more than its share bids higher.
Both tables are tests (`test_board_matches_hand_check_to_the_dollar` for the
room factor, `test_default_personal_inflation_matches_hand_check`).

The review cases (tests `ReviewCases`) add the late-draft probe (walk-away
$4, push floor $2), the outside-pool $1 walk-away, per-slot and IR handling,
a draft-start inflation of exactly 1.0 with K and DST slots, FLEX,
superflex and bench eligibility, and a pool-size check that fails if the
pool is one player too large.

The test also proves it can fail: three mutations (max bid without the $1
reserve, push floor without the rival cap, inflation over the whole board)
each break the worked example.

## League tendencies (JEG-1838, prototype v16)

`app/draft/draft-tendencies.js`, Setup section 5. Optional: with no past
auction loaded nothing changes (state, link and board are byte-identical;
`tests/test_draft_tendencies.py`, `tests/test_draft_tendencies_render.py`).

- **Read:** a past results page (Yahoo, ESPN, Sleeper) through
  `auction-paste.js`. Keeper and K/DEF prices are not compared; a player the list
  does not know counts by the position on his line. Saved in the link as each
  position's prices (`state.tend`), at most 5 drafts. An auction with keepers
  also saves `keep: [[player key, cost]]` and, when the page lists them,
  `teams`; one without has the old shape.
- **Prior:** each past price against this season's market price at the same
  position rank, grouped in bands (QB/TE 1-3, 4-6, 7-12, 13+; RB/WR 1-6,
  7-12, 13-24, 25+). raw = paid / market; f = 1 + (raw - 1) x n / (n + 4).
  Prices beyond the end of the market list are left out. Past prices are put
  on this league's budget (x budget / past budget).
- **Keepers (JEG-2147):**
  - *Rank slot.* A keeper holds the slot this season's market ranks him at,
    and the sales fill the slots left open: with the top three RBs kept, the
    first RB sold is compared with the market's RB4. His cost never sets his
    rank. A keeper with no market price this season holds no slot.
  - *Money.* The budget scale is also multiplied by (1 - the kept players'
    market value / this league's total budget) / (1 - keeper costs / the past
    league's total budget). Keepers at market cost change nothing. Bargain
    keepers leave the room extra money; that is taken out, because the
    opponent model already inflates prices for money left. If a keeper's cost
    or market price is unknown, the known side stands for both.
  - *Kept K or DEF (JEG-2206).* Saved as `["", cost]`. It holds no slot, and
    its cost comes off both sides of the money, because K/DEF have no market
    price here. A K or DEF that was sold, not kept, stays out entirely.
  - *Listed budgets.* When sales plus keepers come to more than the page's
    starting budgets, those budgets already had keeper costs taken out, so
    the costs are added back. A team listed at $0 shows the same,
    and it still counts in the league's size.
  - *Limits.* The rank is this season's, not the past year's, so a keeper
    whose value has since moved sits in the wrong slot. With no team count on
    the page, the past league is taken to be this league's size. Links saved
    before this change hold no keepers and read as they did: paste the
    auction again to correct them. No real keeper page has been read yet, so
    the platforms' keeper marks and budget column are unconfirmed.
- **Heat:** this draft's sales against the opponent model's clearing price
  just before each sale, with no tendency in it (no compounding). Keepers
  are not sales (JEG-2312; Jeremy, 2026-12-31: "A"): a league rule set the
  price, so it moves neither the heat nor the settled count (36, or 6 at a
  position). Their money, roster spots and absence still count. Position
  layer hp = f + (ratio - f) x n / (n + 3); tier layer on top with the
  same weight; clamped to 0.6-1.6. The tier layer reuses the position's
  sales, so one sale in the player's own tier moves his heat a quarter of
  the way to it (1 - 3/4), on top of the position layer (as in v16).
- **Use:** the hook is `DraftTendencies.hookFor(heat, key)`, passed as
  `opponentModel(..., {tendency})`. Should sell, nominations, opponent flags
  and the board card's league-history note pass it. Board numbers (walk-away, push floor, buy limit) do
  not use heat (pinned by `test_board_numbers_do_not_use_heat`).
  `pushFloors` and `nominationPlays` take it per player through
  `options.tendencyFor` (JEG-1940, decided 2026-12-11; see "Opponent flags
  and room heat"); the board passes it once the Phase 2 wiring lands.
  The note goes once the draft settles: 36 sales of any position (K/DEF
  included), or 6 at his position.
- **Position money share (JEG-2239):** `positionShare(pr, drafts)` takes the
  output of `prior()` and returns `{pos: {room, market}, per}` where `room`
  and `market` are each position's fraction of total skill-player (QB/RB/WR/TE)
  paid and market dollars. `per` holds per-draft room shares when two or more
  drafts are loaded (empty array for one draft). All fractions are null, not
  zero, when the total is 0. `heat()` exposes the result as `posShare`.
  Rendered as `#tend-share` (Position / Room / Market / Gap in pp) in
  `tendHtml()`; display only — heat, hookFor, prior factors and board numbers
  are unaffected.
- **Fixtures:** Yahoo is real (USO XVIII 2026). No real ESPN or Sleeper
  auction results page yet.

## Opponent flags and room heat (JEG-1957, JEG-1940)

Decisions O1 and O2 (Jeremy, 2026-12-14, on JEG-1668) are what
`opponentModel` already computed in Phase 0: willingness `min(max bid, room
price x need x tendency)`, need 1 / 0.6 / 0, room price the inflated market
blended 50/50 with the inflated platform price, clearing `min(w1, w2 + $1)`.
The `min` with w1 only binds when the top two rivals are within $1 of each
other (the usual case: two rivals with an open starter and enough money have
the same willingness), since the top rival will not pay past his own limit.
Each rival row now also carries `uncapped`, his willingness before the
max-bid cap (the money he would need).

`opponentFlags(state, key, options)` gives the four flags; `opponentBoard`
gives them for every available player with one inflation cache and one
scarcity per position. Nothing visible reads them yet (Phase 2 flag).

| Flag | Set when |
| --- | --- |
| Bid | Our walk-away >= cost to win + $2, where cost to win = the top rival's limit + $1 (w1 + $1; $1 with no rival). Jeremy, 2026-12-17, option C ("Both"): Bid means we can actually buy him at a discount. The research rule compared with clearing, which flags players one rival will outbid us on (worked example P5: clearing $2, cost to win $20.75, walk-away $9: no Bid) |
| Uncontested | At most one rival has an open starting slot for him and max bid >= his uncapped willingness |
| Drain | Two or more rivals with an open starting slot are willing to pay over our walk-away |
| Scarcity | Rivals with an open starting slot at his position / players left in the position's best tier still on the board > 1.0. Needs tiers (`options.tiers`, the model's `tiers`); null without |

**Cheap room** (Jeremy, 2026-12-17, option C) is a separate row field, not a
fifth flag: `cheapRoom` holds the clearing price (`min(w1, w2 + $1)`, the
runner-up rival's limit + $1) when our walk-away >= clearing + $2, and is null
otherwise. It is set whether or not Bid fires: P5 shows no Bid and a cheap
room of $2. Clearing never exceeds the cost to win, so every Bid also has a
cheap room. With no rival, walk-away is the $1 minimum (we never pay past the
top rival's max bid + $1), so neither is set; Uncontested covers that case.
The `bidAgainst` switch is gone: cost to win is the only Bid rule, and no
caller used the switch. The board's display of the note is JEG-1980.
`VisibleNumbersPinned` in `tests/test_draft_opponent_model.py` pins
walk-away, buy limit, rule B and the engine board rows (SHA-256 of the worked
example's rows) at their values from before the change.

**Room heat in the opponent paths.** `options.tendencyFor(key)` returns the
tendency for one player; callers pass `k => DraftTendencies.hookFor(heat, k)`.
It wins over a single `options.tendency` and flows through `pushFloors`,
`nominationPlays`, `opponentFlags` and `opponentBoard`. With no past auction
loaded the hook is undefined and every output is byte-identical. Heat moves
rival willingness, so it moves the clearing price, the classification, rule C
and the nomination plays; it never moves walk-away, buy limit or rule B (no
rival estimate enters them). Pinned in `tests/test_draft_opponent_model.py`,
with a per-sale timing check (board, heat, flags for every player and the
plays: about 5 ms median, 11 ms worst on the 12-team fixture).

## Nomination suggestions (JEG-1676, `?beta=nominations`)

`DraftNominations.suggest(state, options)` (`app/draft/draft-nominations.js`)
returns the top three nominations, each labeled with its play, a one-line
reason, the opening bid (`open`) and the most we bid (`stopAt`). It reads the
opponent model above (`opponentBoard`, one inflation cache) and `boardRow`;
options pass `tiers` (the model's, for Tier cliff) and `tendencyFor` (room
heat). The page shows it in a "Nominate next" card above Inflation only with
`?beta=nominations`; clicking a suggestion selects the player. With the flag
off nothing is computed and the board is byte-identical (pinned in
`tests/test_draft_nominations_render.py`).

Decisions (Jeremy, 2026-12-14, on JEG-1668): N1 automatic mix, N2 buy as soon
as a target shows Uncontested and, past a third of the room's money spent,
drain only when it does not delay a target, N4 top three, one per play where
possible. N3 was changed by Jeremy on 2026-12-26 (JEG-1676, option C): a
drain is two or more rivals with a starting need who look willing to pay over
our walk-away, the board's own Drain flag. It replaced clearing >= walk-away
+ $3 with two such rivals whose max bid reaches the clearing price.

| Play | Fires when (we can roster him; QB/RB/WR/TE only) | Pick | Stop at |
| --- | --- | --- | --- |
| Uncontested buy | A target (worth to our roster >= cost to win + $2, buy limit >= cost to win) with the Uncontested flag | Most worth over cost to win | Buy limit |
| Drain | Not a target; the Drain flag (two or more rivals with an open starting slot willing to pay over our walk-away) | Most clearing over walk-away | Push floor |
| Tier cliff | Past a third; Scarcity > 1.0 at a position where we have no open starting slot; the room's clearing >= our buy limit + $1 | Second-to-last player left in the best tier by our price (the last when one is left) | Push floor |
| Price discovery | Under a third; not a target; room-price rank in the middle half of the room's open starting slots; two or more rivals with a starting need | Most rivals needing him, then closest to the band's middle | Push floor |
| Endgame | Every rival who can roster him has max bid <= $2; our buy limit >= that + $1 | Most worth over the winning bid | Opens at the winning bid |

**Order (N1, N2).** "Early" is under a third of the room's money spent
(every team's starting budget, ours included). Early: Uncontested buy, Drain,
Price discovery, Endgame. From a third on: Uncontested buy, Endgame, Tier
cliff, and Drain only when no Uncontested buy is waiting. Each play takes its
best player not already taken, in that order; then the list fills to three
from the same order. A player qualifying for Endgame is left to Endgame.

**Confirmed readings (Jeremy, 2026-12-26, JEG-1676):** "delay a target" in N2
is an Uncontested buy waiting; "early" for Price discovery is the same third
as N2; Tier cliff skips a player the room would sell below our buy limit + $1
(he is a buy for us, not an overpay).

## No rival left (JEG-2400)

`DraftEngine.noRivalLeft(teams, meId, league)` returns `{ winningPrice, ableCount }` or `null` when `meId` is null. An *able rival* has `openCount(t.open) > 0` (any slot including K and DST) and `maxBid(t, league) >= minBid`. The winning price = richest able rival's max bid + minBid (the minimum step above him); `minBid` when no able rival exists. A rival can bid his full max bid before us, so we must exceed it by one step — matching the Endgame (i): "Open $1 above the best of them." IR slots are excluded by `openCount`.

The player card shows the "No rival left" line when: `winningPrice <= buyLimit`, `canRoster(me, pos)` is true, and `myMaxBid >= winningPrice`. Suppressed for snake drafts. Does not require the opponent model.

**Mock auction.** `tests/test_draft_nominations.py` runs a whole auction in
the USO XVIII room (12 teams, $200, its nomination order and the order its
players came up) on the synthetic board, with our nominations following the
top suggestion: drain and discovery lead under a third spent, tier cliff and
drain next, uncontested buys from about three quarters spent, endgame last.
Each suggestion takes under 20 ms there; board + heat + suggestions per sale
stays under 200 ms.
