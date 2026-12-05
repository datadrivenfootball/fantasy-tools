# Draft tool price backtest (Phase 0, JEG-1667)

Script: [`tools/draft_backtest.mjs`](../../tools/draft_backtest.mjs). Run
2026-11-27, re-run after the Opus math review the same day. Inputs are kept
out of the repo (third-party data); the commands and the input shapes are in
the script header. All data is **2026 data**.

## What was tested

Each predictor priced every player for the auction's own league before the
first sale, then was inflated to the draft-start state (keepers already
sold). Error = predicted - paid, per player sold, QB/RB/WR/TE only (K and
DST are $1 slots in the engine and are left out).

| Predictor | Built from |
| --- | --- |
| Ours | DDF draft value by availability, not averaged: Vegas season prop per stat (2026-09-12), else FantasyPros season projection (snapshot 2026-09-11, consensus of 2026-09-08), else market; expected-starts bench share |
| Market | FantasyPros 2026 draft ECR (last update 2026-09-10) mapped onto ESPN's published dollar curve |
| Platform | ESPN's published 2026 auction values |

Auctions:

1. **A 12-team ESPN keeper league**, auction on 2026-08-19, $200, standard
   scoring, QB/2RB/2WR/TE/FLEX/K/DST/5 bench. 168 sales, 27 keepers ($683)
   treated as sold; 116 skill players scored (25 K/DST unmatched by design,
   1 name fixed by alias). Draft-start inflation: ours +0.2%, market +5.6%,
   platform +5.1%.
2. **ESPN 2026 average auction values**: the mean price in real ESPN 2026
   auctions (ESPN's default 10-team $200 PPR room), 99 players at $1 or more.

**Not independent for auction 2.** Ours (through its market chart) and
market both map FantasyPros ranks onto ESPN's published dollar curve, so
against ESPN's own average prices they share ESPN's curve shape. Platform is
left out of auction 2 for the same reason. Auction 1 is a separate room.

## Re-run 2026-11-30: backtest prices equal the board's

Jeremy, 2026-11-30: "Keep, fix doc + backtest". The board prices
market-only players (an ECR or ESPN row with no projection); `buildPrices`
now builds the same player set with the board's own join
(`DraftData.assemble`, fed the rows the daily pull stores, parsed by
`supabase/functions/draft-pull/parse.js`) and mirrors `DraftCore.buildModel`
line for line (mirrored, not imported: `buildModel` has no `vegasScale`
switch). Board and backtest prices are identical to the last bit, player for
player: 2026 data and a synthetic bundle with three priced market-only
players, in Half, PPR, Standard + superflex and unequal budgets (3,192
prices, maximum difference 0; pinned by `tests/test_draft_engine.py`
`BoardEqualsBacktest`, which fails on the old `buildPrices`).

What moved on 2026 data: nothing from market-only players. The 2026 pool
has 130 to 138 market-only skill players, but none is priced above $1 (all
rank below the projected players), so market and platform prices are
unchanged. Ours moved because the backtest now averages two books' lines for
the same player and market, as the board does (68 players have two books);
taking the last row instead reproduces the old prices exactly.

| Test | 2026-11-27 | 2026-11-30 |
| --- | --- | --- |
| Keeper room, ours MAE (raw) | $5.55 | $5.57 |
| Keeper room, market / platform | $4.26 / $3.67 | unchanged |
| ESPN averages, ours MAE (shape only) | $5.07 | $5.04 |
| ESPN averages, market | $5.30 | unchanged |
| Outcome, Standard keeper room (n 188): ours / market / platform | $9.18 / $10.48 / $10.77 | $9.21 / $10.48 / $10.77 |
| Outcome, Half PPR, USO settings (n 199) | $8.29 / $9.11 / $9.30 | $8.31 / $9.11 / $9.30 |
| Outcome, ESPN PPR default (n 182) | $7.67 / $8.36 / $8.21 | $7.69 / $8.36 / $8.21 |

The conclusions below hold. The sections below are the 2026-11-27 run, kept
as history.

## Results (ours by availability, Vegas scaled to projections)

Re-run 2026-11-27 after Jeremy's decisions: ours picks by availability
("Vegas when available is there, then projections, then market"), Vegas
lines are scaled to the projection's level ("Scale to projections"), and the
projection sets the position split ("Projection split"). Sources in the 2026
pool: 25 vegas, 88 vegas+proj, 286 proj, 0 market.

**Auction 1 (12-team ESPN keeper league), raw dollars**

| Position | n | Ours MAE | Ours bias | Market MAE | Market bias | Platform MAE | Platform bias |
|---|---|---|---|---|---|---|---|
| QB | 16 | $2.6 | +1.2 | $5.5 | +3.9 | $2.5 | -1.1 |
| RB | 41 | $6.8 | +5.5 | $5.0 | -2.1 | $4.9 | -1.2 |
| WR | 46 | $5.9 | -5.4 | $3.8 | +1.2 | $3.5 | +1.7 |
| TE | 13 | $3.9 | +0.4 | $2.1 | -0.4 | $2.1 | +1.1 |
| All | 116 | $5.6 | +0.0 | $4.3 | +0.2 | $3.7 | +0.2 |

**Auction 2 (ESPN 2026 average auction values)**, shape only (predictions
scaled to what was paid; ESPN's averages add up to $1,474):

| Position | n | Ours MAE | Ours bias | Market MAE | Market bias |
|---|---|---|---|---|---|
| QB | 16 | $3.3 | -1.3 | $3.8 | +0.4 |
| RB | 34 | $5.3 | +0.6 | $5.0 | -3.6 |
| WR | 38 | $5.9 | +0.6 | $6.6 | +3.2 |
| TE | 11 | $4.2 | -1.9 | $4.0 | -0.7 |
| All | 99 | $5.1 | +0.0 | $5.3 | +0.0 |

All-player MAE for ours across today's builds:

| Build | Keeper room | ESPN averages |
| --- | --- | --- |
| 50/25/25 blend (retired) | $4.0 | $4.7 |
| Availability, Vegas unscaled | $6.5 | $5.4 |
| **Availability, Vegas scaled (current)** | **$5.6** | **$5.1** |
| Market (reference) | $4.3 | $5.3 |

## 2026 outcome test

`tools/draft_outcome.mjs` (adapted from the third Opus review of bc19862):
how close each pre-draft price came to what players were worth in 2026
(weeks 1-11 scaled to 17 games, priced through the same value build at each
league's settings). Every predictor is scored on one set: players any of
ours, market or platform priced above $1, or whose realized value is above
$1, so a player only one predictor priced who busted counts against it
(fourth and fifth Opus reviews). All-player MAE in league dollars, on head
after the fifth review:

| League shape | n | Ours, Vegas unscaled | **Ours, scaled (current)** | Market | Platform |
| --- | --- | --- | --- | --- | --- |
| Standard keeper room | 188 | $9.26 | **$9.18** | $10.48 | $10.77 |
| Half PPR (USO settings) | 199 | $8.31 | **$8.29** | $9.11 | $9.30 |
| ESPN PPR default | 182 | $7.85 | **$7.67** | $8.36 | $8.21 |

(The unscaled run picks its own set, 194 / 202 / 184 players, since ours
moves; its market and platform are $10.16 / $8.98 / $8.27 and $10.44 /
$9.16 / $8.12.)

Ours is closer to the realized 2026 value than the market and the platform
in all three shapes. (The reviewer's run before scaling: ours $9.4 / $8.4 /
$7.9, market $10.4 / $9.1 / $8.4; this tool gives $9.3 / $8.3 / $7.9 and
$10.2 / $9.0 / $8.3 on its own key set.) The market position split lost this
test, which is why the projection sets the split.

## What it says

- **Rooms pay closer to the market and the platform; seasons end closer to
  ours.** Ours trails the market as a forecast of what the keeper room paid
  ($5.6 vs $4.3) but beats both the market and the platform at predicting
  what players were worth (outcome test). That gap is the edge the tool
  exists for: targets and fades.
- **Scaling Vegas helped both tests:** keeper room $6.5 to $5.6, ESPN
  averages $5.4 to $5.1.
- **Rooms still track the platform:** ESPN's shown values priced the ESPN
  room best ($3.7 per player; QB $2.5).

## Third auction: USO Season XVIII (Yahoo, 2026)

Jeremy pasted the league's Yahoo draft results on 2026-12-02. Settings:

- 12 teams and a $200 budget each (the budget is confirmed by the paste).
- Half PPR.
- Roster: QB/2RB/3WR/TE/FLEX/K/DEF/5 bench
  ([league file](../../tools/draft_leagues/uso-season-xviii-2026.json)).
- No keepers, so draft-start inflation is 1.00 for every predictor.

The sales are in
[`tools/draft_leagues/uso-season-xviii-2026-sales.json`](../../tools/draft_leagues/uso-season-xviii-2026-sales.json)
(player, price and keeper mark only; team names dropped).

**How the 180 picks were read**

- 159 skill-player sales and 21 K/DEF, which are left out by design.
- All 180 picks cost $2,365 together.
- 158 skill players were scored.
- 1 pick didn't match: Tyreek Hill ($1), who has no FantasyPros projection
  in the 2026-09-11 snapshot.
- The paste is read as pasted. The test fixture is
  `tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt`.

**Results, raw dollars, error = predicted - paid**

| Position | n | Ours MAE | Ours bias | Market MAE | Market bias | Platform MAE | Platform bias |
|---|---|---|---|---|---|---|---|
| QB | 20 | $2.9 | -0.4 | $3.9 | +3.3 | $1.8 | +1.3 |
| RB | 54 | $5.8 | +0.9 | $2.9 | -1.7 | $3.8 | -0.2 |
| WR | 66 | $4.5 | +0.3 | $3.6 | +1.1 | $3.7 | +0.3 |
| TE | 18 | $3.7 | -1.5 | $2.7 | +0.2 | $2.2 | +0.7 |
| All | 158 | $4.7 | +0.2 | $3.3 | +0.3 | $3.3 | +0.3 |

With the board's player set and prices (Phase 1, #1569; 2026-12-04 re-run
on the same inputs), ours moves by $0.15 or less: QB $2.7 (bias -0.1), RB
$5.8 (+0.8), WR $4.5 (+0.3), TE $3.7 (-1.5), all $4.63 (+0.2). Market and
platform are unchanged. The tables in this section are from the Phase 0 tool
(#1819), which gives all-player ours $4.65.

Scaled to what was paid (shape only), all-player MAE is ours $4.7, market
$3.2 and platform $3.2. The room paid $2,327 for the scored players. Before
scaling, the three predictors priced them at $2,361 (ours), $2,378 (market)
and $2,376 (platform).

**By price paid** (ours shown; market and platform are within $3 of zero
bias in every band):

| Paid | n | Ours MAE | Ours bias | Market MAE | Platform MAE |
|---|---|---|---|---|---|
| $30+ | 29 | $9.0 | -8.5 | $6.5 | $5.8 |
| $10-29 | 37 | $5.0 | +1.2 | $4.7 | $5.6 |
| $2-9 | 63 | $3.8 | +3.0 | $2.3 | $2.2 |
| $1 | 29 | $1.7 | +1.7 | $0.5 | $0.4 |

**Source of ours** for the scored players:

| Source | n | Ours MAE |
|---|---|---|
| Vegas only | 25 | $6.2 |
| Vegas plus projection | 79 | $4.6 |
| Projection only | 54 | $4.1 |

**What it says**

- **Ours is flatter than this room.** It priced the $30+ players $8.5 under
  what they sold for, and the cheap players $2-3 over. Examples:
  - Bowers: $16 vs $40 paid.
  - Jefferson: $34 vs $49.
  - Cook: $43 vs $59.
  - Warren and Pollard: $18 each vs $4.

  This is the same shape seen in the keeper room and in the curve check
  (top-12 share 25% for ours vs 32% for the market).
- **Platform and market predicted the room best again**: $3.3 vs ours $4.7.
  That makes three rooms where the room's own price tracks the published
  values.
- **RB is ours' weakest position here** ($5.8).
- This test measures price, not outcome. The 2026 outcome test above, at USO
  settings (half PPR), still has ours closest to realized value ($8.29 vs
  market $9.11).

**Parser fixes for the real Yahoo paste.** The first run needed two hand
fixes; both are now fixed in the parser, with tests:

1. Yahoo's "Nomination Order / Team / Starting Budget" table is read as each
   team's nomination order and starting budget, never as sales. The paste
   tool checks the sales total against those budgets. A garbled row, or a
   sale inside the table, still fails closed.
2. A player the list doesn't know (Tyreek Hill) is listed as unread with its
   cost and saved by the pasted name with `unread: true`. The backtest never
   looks an unread sale up by name and always counts it as unmatched. The
   rest of the paste still reads. A bad cost on such a row, the same unread
   name sold twice, or a name that fits two players still fails closed.
   Nomination rows with a budget over the league's, or a repeated or missing
   order number, are warnings.

**Inputs for this run:**

- FantasyPros projections, snapshot 2026-09-11 (399 players at 15 or more
  half-PPR points), and the Vegas props of 2026-09-12 (372 lines), both from
  Supabase. These reproduce the source counts above (25 / 88 / 286).
- FantasyPros ECR, re-read 2026-12-02. Its last update is still 9/10.
- ESPN values, re-read 2026-12-02. On this read the ESPN-averages report has
  96 players with an average of $1 or more (99 on 2026-11-27). Its scaled MAE
  is ours $5.0 and market $5.2, against $5.1 and $5.3 before.

**Snapshot check (Opus review of f47cb6739, 2026-12-02).**
`public.draft_projections_latest` serves the newest FantasyPros snapshot,
which is mid-season (2026-10-05). That is right for the live tool, but not
for backtests.

Every backtest, outcome test and USO run here used the preseason exports:
projections filtered to `snapshot_date = '2026-09-11'` and the Vegas lines of
2026-09-12. None read the view. `tools/draft_backtest.mjs` and
`tools/draft_outcome.mjs` now refuse rows dated any other day
(`PRESEASON`, `checkSnapshot`). The export queries are in the script header.

No reported number moves because of the snapshot. Re-running the outcome
test on 2026-12-02 gives, for ours / market / platform:

| League shape | n | Ours | Market | Platform |
| --- | --- | --- | --- | --- |
| Standard keeper room | 188 | $9.21 | $10.47 | $10.77 |
| Half PPR | 198 | $8.36 | $9.16 | $9.35 |
| ESPN PPR | 182 | $7.69 | $8.36 | $8.21 |

Each figure is within $0.07 of the table above, and the ranking is the same.
The same run with the 2026-11-28 actuals file gives the same figures, so the
weekly actuals refresh is not the cause. The likely cause is the re-read
ESPN and ECR pages: they set the common set and the market basis that the
Vegas factors scale to.

## Limits

- Look-ahead: projections and props are dated about three weeks after the
  keeper league's auction (2026-08-19), so ours had information that room
  did not; even so, ours trails the market by $1.3 per player there (MAE $5.57 vs $4.26,
  2026-11-30; $5.55 on 2026-11-27).
- Two real rooms (the keeper league and USO) plus one aggregate, and the
  aggregate shares ESPN's curve. USO's auction date isn't in the paste, so
  how far its look-ahead reaches is unknown.
- ESPN values were read on 2026-11-27; that they match draft time is
  assumed.
