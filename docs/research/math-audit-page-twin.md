# Math audit check 2: an independent twin of the page roster math (JEG-2002)

Part of JEG-1575. Closes inventory gaps G1 (the page math has no reference twin) and G9 (the greedy lineup fill is
never checked against an optimal lineup) from `docs/research/math-audit-inventory.md` (JEG-1997, PR #2678),
rows 24, 25, 26 and 28. Read-only: no app code or value changed.

Run against `app/v2/finder.js` and `app/next/ddf-opportunity.js` at `origin/main` `bbf3d69`, 2026-12-17.

## Result

| Check | Cases | Result |
| --- | --- | --- |
| JS vs Python twin (lineupValue, rosterWorth, rosterChangePct, rosterImprovementPct, shownPct, pctBand) | 12,249 | **0 mismatches** |
| Greedy `pickStarters` vs brute-force optimal lineup (slots filled, then starter value) | 2,120 rosters enumerated | **0 cases below optimal** |
| Twin's exact solver vs brute force | 2,120 | 0 disagreements |
| Shown percent at a tenth boundary: the page's `+1e-9` tolerance | 38 | Explained, not a mismatch (F1) |
| Worth of the best lineup vs the lineup that would maximize worth | 23 | Informational (F2) |
| Worth that depends on how a cross-position tie is broken | 61 | Informational (F3) |

Seed 2002, 2,000 random rosters, plus the four frozen league fixtures and the boundary cases. Reproduce:

```
python3 -m tools.page_math_twin.compare --random 2000 --seed 2002 --out /tmp/page-twin.json
python3 -m unittest tests.test_page_math_twin      # 300 random rosters plus the mutation checks, about 2 minutes
```

## What was built

- `tools/page_math_twin/twin.py`: the twin. Written from the rules in the inventory's section B and the rule
  comments that carry Jeremy's decisions (JEG-890/1246 best lineup, JEG-1081 market mean, JEG-988 and
  methodology ES-14 item 5 for the bench weight, JEG-1558/1639 percent, floor and bands). It does not follow the
  JS fill order. It solves the lineup exactly: for each position it tries every starter count the slot shape
  admits (Hall's condition on the nested slots QB ⊂ SUPERFLEX, RB/WR/TE ⊂ FLEX ⊂ SUPERFLEX), takes each position's
  best n, and keeps every lineup that fills the most slots at the highest starter value. Sums are exact
  (`Fraction`). Worth is reported as a range over every optimal lineup, so a tie is never called a mismatch.
- `tools/page_math_twin/optimal.py`: a brute force that knows nothing about nesting. It tries every subset of
  valued players up to the slot count, seats it by bipartite matching, and keeps the best by (slots filled,
  starter value). It also returns the lineup that maximizes worth, for F2. Limit 18 valued players.
- `tools/page_math_twin/js_bridge.cjs`: runs the JS functions headless through node in one batch.
- `tools/page_math_twin/compare.py`: builds the cases, runs both sides and writes a JSON report.
- `tests/test_page_math_twin.py`: proposed as a **non-blocking** test, not added to `tests/registry/`. It asserts
  0 mismatches and 0 greedy gaps, and runs the harness on mutated copies of `finder.js` to prove it notices.

### Inputs

- **League fixtures** (`tests/fixtures/league/fixture-{2team,4team,20team,partial}.json`, JEG-1021), each team
  under four shapes (default; superflex 1; 2 QB; QB1 RB2 WR3 TE1 FLEX2 SF1) and four bench-weight sets (none;
  flat 0.083; per position QB 0.03 / RB 0.14 / WR 0.09 / TE 0.05; 1.0), in DDF Value and in the Trade chart
  average. Trades: each team's i-th player for the next team's i-th. Values come from
  `data/fixtures/current/compare_data.json` full-PPR legs (ddf_value ← monday, cbs ← espn, usatoday ← pm,
  fantasypros ← ecr): real magnitudes, gaps and missing charts. These are not the engine's DDF Values; the page
  math does not depend on where a value comes from. The per-position weights are synthetic, near the 8.3%
  overall readout methodology quotes for 2026-11-07.
- **Random rosters** (seed 2002): 4 to 14 players with K and DEF rows, missing, string, negative, zero and tied
  values; shapes with FLEX 0 to 2 and SUPERFLEX (the QB-eligible flex of JEG-1571) 0 to 2; 2 QB; TE 0; random
  bench weights, some per position and some only `overall`; chart key lists `None`, two, three, one and `[]`.
- **Boundary cases**: the shown percent at each band edge and at ±1e-12 to ±1e-3 around it; the 20-point base at
  19.999999 / 20 / 20.000001; the 0.05 floor at ±1e-6; percents that should land exactly on 1, −1, −3, 0.3 and 0.7.

### Mutation check (the harness notices a broken build)

| Mutation of `finder.js` | Caught as |
| --- | --- |
| SUPERFLEX filled before FLEX | greedy below optimal, and lineup, worth and percent mismatches |
| Bench weight ignores position (overall only) | 1,341 worth and percent mismatches |
| Market mean over the charts present (partial mean) | 1,224 mismatches |
| 20-point base moved to 10 | 51 mismatches |
| 0.05 even floor removed | 7 mismatches (boundary cases) |
| Better band edge made exclusive (`>` for `>=`) | 15 mismatches |

## Why the greedy fill is optimal (G9)

The brute force found no case below optimal, and the reason is structural. Every slot admits a set of positions,
and those sets nest: QB ⊂ SUPERFLEX, and RB, WR, TE ⊂ FLEX ⊂ SUPERFLEX. With nested eligibility and equal slot
weights (each starter counts its full value), filling the narrowest slots first, each with the best remaining
eligible player, is optimal by the exchange argument. `pickStarters` does exactly that (dedicated, then FLEX, then
SUPERFLEX). It would stop being optimal if a slot were added that breaks the nesting (for example a W/T slot next
to an R/W one, or an IDP slot), or if FLEX were filled after SUPERFLEX. The mutation test pins the second.
G9 can be closed with this note and the non-blocking test.

## Findings

No finding changes a published number today. Each is a candidate ticket for Jeremy to accept or drop.

### F1. The shown percent rounds up within 1e-10 points of a tenth (Low, documentation)

`shownPct` truncates `|pct| × 10 + 1e-9`, so a percent within 1e-10 points below a tenth shows the tenth:
0.99999999995% shows 1.0% and lands in "better", and −2.99999999995% shows −3.0% and lands in "clearly
worse". The written rule (JEG-1558) says plain truncation. The tolerance is on purpose: it absorbs float error, as
in a worth of 100 → 101 that computes 0.9999999999999964%. It shows the arithmetic intent, so a user never sees
it. Minimal repro: `shownPct(0.99999999995)` gives 1 in JS and 0.9 under exact truncation.
**Candidate:** write the tolerance into the rule text where JEG-1558 is quoted (and the G4 methodology section),
so a later twin or port does not flag it. No code change.

### F2. The best lineup does not maximize roster worth when bench weights differ by position (Low, method question)

Worth = starters in full + Σ bench × bench weight(position). With per-position weights, worth also equals
Σ all × w(pos) + Σ starters × (1 − w(pos)), so the lineup with the highest starter value is not always the one
with the highest worth. A lineup that starts a lower-value player at a low-weight position and benches a
higher-value player at a high-weight position can score more worth. Found in 23 of the cases where it was checked:
14 on the league fixtures with the per-position weights (gap up to 2.05 points, 0.66% of worth) and 9 random
(largest 6.56 points, 3.8%, with weights far apart: QB 0.362, RB 0.064, WR 0.217, TE 0.384).
Minimal repro (random case 958): shape QB1 RB1 WR2 TE1 FLEX1 SF1, weights QB 0.362 / RB 0.064 / WR 0.217 /
TE 0.384; RB 30.19, 10, −2.9; WR 23.74, 17.71; TE 32.74, 12.09, 2.23; QB 16.75, 10.06. JS worth 144.59; the
worth-maximizing lineup starts RB 10 and TE 12.09 in the flex seats, worth 147.53.
With one overall weight (today's fallback, and the flat set above), the two always agree. The page's rule
("worth is computed on the best lineup") is the sensible one: a manager starts the best lineup.
**Candidate:** none needed. Optionally a sentence in the G4 methodology section saying worth is defined on the
best lineup, not maximized. Worth knowing before per-position readouts drift further apart.

### F3. Worth depends on how a cross-position tie is broken (Low)

When two players at different positions tie for the last FLEX or SUPERFLEX seat, `pickStarters` breaks the tie
by the lower `player_key`. If their positions carry different bench weights, the worth (and so the percent) moves
with the key order. Found in 61 cases. On the league fixtures, where the legs are whole numbers and ties are
common, it reached 2.05 points (0.66% of worth: fixture-4team team 1, per-position weights). The JS result was
always inside the twin's range, so this is not a mismatch. With the engine's real DDF Values, which carry
decimals, exact ties are rare. The tie rule itself is written ("ties by lower player_key").
**Candidate:** none unless F2 is taken up; a worth-aware tie-break (start the player with the lower bench
weight) would remove it.

### Not findings (checked and agreed)

- A player without a finite value (missing, `null` or a string) is never a starter and never counted as 0. A slot
  nobody can fill stays empty. K and DEF never start; when valued they count as bench at the overall weight.
- The Trade chart average is null when any compared chart is missing, never a partial mean, including
  `chartKeys: []` (worth 0, percent unsized).
- The percent: the 0.05 even floor, the 20-point base (19.999999 gives null, 20 gives a percent), truncation toward
  zero with no −0, and the bands 1 / −1 / −3 on the shown number.
- `ddf-opportunity.js` `rosterImprovementPct` reads the sender's DDF Value and the partner's Trade chart average
  with leaving and arriving swapped for the partner, as written.

## Not covered

- Natural fit (row 31), tau and noise (row 27), opportunity tiers (row 29) and partner ranking (row 36): they
  inherit this core but have their own rules. They are the next twin candidates.
- The engine's bench-share readout (row 9) that supplies the weights. Here the weights are inputs.
- Rosters past 18 valued players are checked against the twin's exact solver only, not the brute force
  (the 20-team fixture's largest rosters).
- `app/public-preview/` copies (G12).
