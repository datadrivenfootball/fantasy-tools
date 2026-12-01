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

## Third auction: USO Season XVIII (waiting for the paste)

Jeremy, 2026-11-27: "Paste USO XVIII (Recommended)". The backtest is ready
to take it:

1. On Yahoo, open the league's 2026 Draft Results (the view with each
   player's cost), select all, copy, and paste into a text file.
2. `node tools/draft_auction_paste.mjs --in paste.txt --players <FantasyPros projection export> --league tools/draft_leagues/uso-season-xviii-2026.json --out uso_2026.json`
   It reads each sale's player (the live site's roster matcher), cost and
   keeper mark, drops team and manager names, and saves nothing if any sale
   is unreadable, listing those lines. It warns when the count is not a full
   draft (180 sales) or the total is over 12 x $200.
3. Add `--auction "uso=uso_2026.json:tools/draft_leagues/uso-season-xviii-2026.json"`
   to the backtest command above and re-run.

League settings come from the Yahoo league connector (12 teams, half PPR,
QB/2RB/3WR/TE/FLEX/K/DEF/5 bench); the $200 budget is assumed.

## Limits

- Look-ahead: projections and props are dated about three weeks after the
  keeper league's auction (2026-08-19), so ours had information that room
  did not; even so, ours trails the market by $1.3 per player there (MAE $5.57 vs $4.26,
  2026-11-30; $5.55 on 2026-11-27).
- One real room plus one aggregate, and the aggregate shares ESPN's curve.
  A third auction would help: Jeremy's USO Season XVIII (Yahoo, 2026
  auction) has picks but no prices in the league connector; pasting the
  Yahoo draft results page (with costs) adds it.
- ESPN values were read on 2026-11-27; that they match draft time is
  assumed.
