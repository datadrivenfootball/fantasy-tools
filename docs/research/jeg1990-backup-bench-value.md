# Extra backups keep the full bench value (JEG-1990)

Ticket: JEG-1990 (parent JEG-1667). Related: JEG-1959 (snake mode, PR 2660 at
`13c1e94`), JEG-1739 (auction simulator). Written 2026-12-17. Research only:
no engine code is changed. Value math, so the choice goes to Jeremy.

All numbers below come from the synthetic draft bundle
(`tests/draft_app_fixture.py`). No third-party or live published numbers are
used. The synthetic bundle values QBs well above their market rank
(`docs/draft-tool/snake.md`, open questions), so it exaggerates the QB case.
The sizes below show direction and order of magnitude, not what a real draft
would show.

> **Status, 2026-12-28: shipped for snake drafts only.** PR 2747 (merged 2026-12-24) gives
> extra backups the option A decay in `draft-snake.js`. The auction keeps 0.5 for every
> backup. The rest of this note describes the code as of 2026-12-17, and its line references
> are to that version (PR 2660 has since merged).

## Decision

Jeremy, 2026-12-18: "A". Option A, the expected-starts decay for the 2nd
and later backups, goes ahead. The implementation is a separate engine change
under the next steps below.

Jeremy, 2026-12-23: "A", snake drafts only. On real 2026 inputs the decay cut the simulated
auction roster's realized value by $24.2 ± 2.7 (300 paired drafts), so auctions keep 0.5.

Jeremy, 2026-12-23: "A", merge it for snake, after seeing mixed results on real inputs: the
weekly lineup's actual points rose 0.9% to 1.1%, while the whole roster's realized value fell
1.6% to 6.1%. The numbers are on JEG-1990.

## Mechanism

One function decides how much we want a player: `DraftEngine.needFactor`
(`app/draft/draft-engine.js:677-685`). It returns 1 when a starting slot
(his position, FLEX or SUPERFLEX) is open, the bench factor when only a bench
slot is open, and 0 when nothing fits. It reads only `team.open`, the count
of open slots. It never looks at who is already on the roster.

Our bench factor is `OPPONENT_DEFAULTS.benchStuckFactor = 0.5`
(`draft-engine.js:669`). It is used in three places:

| Where | Line | Effect |
| --- | --- | --- |
| Auction board row | `draft-engine.js:617-618` | `rosterValue = inflated price x needFactor`; the buy limit and push floor B follow from it |
| Auction opponent model | `draft-engine.js:725-730` (`rosterValue`) | The same value sets target / neutral / fade and push floors A to C |
| Snake core (PR 2660) | `app/draft/draft-snake.js:38` (`ourBenchNeed`), `:201`, `:214` | `score = need x (value - expected best at his position at our next pick)` |

Once our QB starter is in place, every further QB gets 0.5 as long as one
bench slot is open: the first backup, and also the fourth. A direct check on
the PR 2660 branch: `needFactor` for a QB returns 0.5 with six bench slots
open and no backups, and 0.5 again with two slots open and four QB backups
held.

In the snake core this matters more than in the auction. The wait-cost term
`value - E[best at pos at our next pick]` is large for a position where value
falls fast and the room lets players slide. On the synthetic bundle, QBs keep
high DDF values while the market takes them late, so the 4th, 5th and 6th QB
keep winning picks over RB and WR depth.

The rivals' bench factor (`benchNeed: 0.6`, `draft-engine.js:666`) has the
same shape but only moves P(gone) and the rival limit estimates. It is out of
scope here.

## Method

Scratch harness (not committed; the core is shown below). It runs full snake
mock drafts on PR 2660's `draft-snake.js` with `DraftCore.assignSlots`, as
the PR's own mock driver does (`tests/draft_snake_driver.js`).

- **League.** `DraftCore.defaultLeague()` slots: QB 1, RB 2, WR 2, TE 1,
  FLEX 1, K 1, DST 1, bench 6 or 7. 10 or 12 teams, 15 or 16 rounds.
- **Grid.** Every seat, 10 and 12 teams, bench 6 and 7, rival seeds 1 to 3:
  132 drafts per variant. Also one run with no rival noise (seed 0, 44
  drafts).
- **Rivals.** Each takes the best market rank he can roster, with seeded
  normal noise of `1 + 0.1 x rank` picks (the snake core's own spread). K and
  DST only in the last two rounds. Rivals are identical across variants until
  our picks diverge (common random numbers).
- **Us.** The snake core's top suggestion every pick. Only our bench factor
  changes between variants. It is patched in for our team only; rivals and
  P(gone) are untouched.
- **Judges.**
  1. Draft-day lineup: the best starting lineup at the draft's end, in DDF
     draft dollars (`model.prices.ours`). This is the `starterValue` judge
     from `tools/draft_sim.mjs`, the auction simulator.
  2. Season lineup: 17 weeks. Each week a player is out on his bye week, or
     with a seeded weekly chance (QB 6%, RB 14%, WR 10%, TE 10%, K 2%). The
     best available lineup is scored in projected points. Judge 1 gives
     backups no credit at all, so this second judge is needed to give the
     bench a fair test.
- **Variants.**
  - **C (today):** every bench pick needs 0.5.
  - **A (expected starts):** the k-th backup at a position needs
    `0.5 x P(k-th backup starts a week) / P(1st backup starts a week)`.
    Starts are binomial over the starters he covers (his slots, plus FLEX
    for RB/WR/TE, plus SUPERFLEX for QB), using the weekly out chance plus
    1/17 for byes. The first backup keeps 0.5.
  - **B (cap):** 0.5 up to a per-position cap of backups (QB 1, TE 1, K 0,
    DST 0, RB 3, WR 3), and 0 above it.

Option A's factors in this league (out chances as above):

| Backup | QB | RB | WR | TE | K | DST |
| --- | --- | --- | --- | --- | --- | --- |
| 1st | 0.50 | 0.50 | 0.50 | 0.50 | 0.50 | 0.50 |
| 2nd | 0.059 | 0.184 | 0.150 | 0.116 | 0.039 | 0.054 |
| 3rd | 0.007 | 0.059 | 0.038 | 0.024 | 0.003 | 0.006 |

```js
// k = backups already held at pos + 1; s = starter slots he can fill
function startShare(slots, pos, k) {
  const s = startersFor(slots, pos), q = OUT[pos] + 1 / 17;
  return binomTail(s + k - 1, k, q) / binomTail(s, 1, q); // P(X >= k), X ~ Bin(n, q)
}
benchNeed_A = 0.5 * startShare(slots, pos, k);
```

## Results

132 drafts per variant, rivals with noise. Deltas are paired against C on
the same seat and seed, ± one standard error.

| Metric | C (today) | A (expected starts) | B (cap) |
| --- | --- | --- | --- |
| QBs on our roster per draft | 6.55 | 3.06 | 2.00 |
| 2nd or later QB backups per draft | 4.55 | 1.06 | 0 |
| TEs on our roster per draft | 1.10 | 2.41 | 1.98 |
| Drafts with a 2nd or later backup at QB, TE, K or DST | 100% | 92% | 0% |
| 3rd or later RB/WR backups per draft | 0.07 | 0.46 | 1.01 |
| Round of the first bench QB (mean) | 7.7 | 7.7 | 7.7 |
| Share of our picks that change vs C | — | 32.7% | 44.6% |
| Draft-day lineup, DDF $ vs C | — | +1.44 ± 0.22 | +1.38 ± 0.22 |
| Season lineup points vs C | — | +6.07% ± 0.23 | +6.95% ± 0.23 |
| Drafts where the season lineup beats C | — | 100% | 100% |

Rivals without noise (44 drafts): C keeps 6.61 QBs, A 3.09, B 2.00. The
season lineup gains +6.70% (A) and +7.51% (B).

**A against B, paired:** B's season lineup is 0.89% ± 0.08 higher, and B
wins 116 of 132 drafts. Their draft-day lineups are the same (A +$0.06 ±
0.02).

**Sensitivity to the out chances** (they set both A's factors and the season
judge):

| Out chances | A season vs C | B season vs C |
| --- | --- | --- |
| Half | +4.39% ± 0.18 | +4.90% ± 0.18 |
| As above | +6.07% ± 0.23 | +6.95% ± 0.23 |
| Double | +9.36% ± 0.29 | +11.08% ± 0.32 |

For scale, the frozen draft-table facts in `docs/research/bench-rule-research.md`
(section 1) show real 12-team rosters hold about 1.86 QBs and 1.39 TEs per
team. Today's rule keeps 6.6 QBs on this bundle. A keeps 3.1 and B keeps 2.0.

### What the results say

1. The bug is real and large on the synthetic bundle. Today's snake core
   spends about 4.5 of 15-16 picks on QB backups that almost never start.
   Both fixes recover about 6-7% of season lineup points, and they win every
   draft. The draft-day lineup barely moves, because the change is in which
   backups we take.
2. B beats A on this bundle by a small, consistent margin. A's 2nd-backup
   factor (0.059 for QB) is small but not zero. With QB values this inflated,
   a QB still wins a late pick about once per draft, and A takes extra TEs
   (0.116 for a 2nd TE). A hard cap cuts the tail exactly.
3. Nothing changes before round 7-8. Both fixes act only after the first
   backup is taken.
4. K and DST carry no price in the synthetic bundle, so these drafts say
   nothing about K/DST backups. The auction values K/DST at the minimum bid,
   where the bench factor has no effect.

### Auction `rosterValue`

The auction simulator (`tools/draft_sim.mjs`) needs the third-party 2026
inputs, which are kept out of the repo, so it was not run here. The mechanism
is the same function: a fifth QB with a bench slot open gets
`rosterValue = 0.5 x inflated price`. That raises its buy limit and push
floor B, and can class it as a target or neutral when it should be a fade.
Any fix here changes both modes, because they share `needFactor` and
`benchStuckFactor`. The auction should be re-tested with the JEG-1739
harness on the real inputs before a change merges.

## Options

| Option | What changes | Effect here | For | Against |
| --- | --- | --- | --- | --- |
| **A. Expected-starts decay (recommended)** | Our bench factor for the k-th backup = 0.5 x his weekly start chance relative to the 1st backup (binomial over the starter slots he covers) | QBs 6.6 → 3.1; season +6.1%; 33% of our picks change | Follows from league slots, so it works for superflex, 2QB, TE premium and any bench size with no per-league constants. Smooth, with no cliff in the buy limit. Same idea as the expected-starts bench share the values already use | Needs weekly out chances (assumed here). Leaves a small tail: about 1 extra QB per draft on this bundle. 0.9% behind B here |
| B. Per-position cap | 0.5 up to a hand-set number of backups per position, then 0 | QBs 6.6 → 2.0; season +7.0%; 45% of our picks change | Simplest. Best score on this bundle. Matches how real leagues hold QBs and TEs | The caps are set by hand for one lineup: a 1-QB cap is wrong in superflex and 2QB leagues. The cliff makes the buy limit jump from 0.5 x price to 0. Changes more picks |
| C. Leave as is | Nothing | 6.6 QBs per draft; season −6-7% vs A or B | No work | The snake core wastes about 4.5 picks per draft on this bundle. The auction over-values extra backups the same way |

A is the recommendation because it carries across league settings without
hand-set constants, and it has no cliff. B scored 0.9% better on this one
bundle, where QBs are unusually overvalued. A variant to consider: A, with
B's cap as a hard stop (QB and TE at most 1 backup in a 1-QB league). It
would likely match B here and keep A's behaviour elsewhere. That variant was
not run.

## Next steps (as written 2026-12-17; closed by PR 2747)

- One change to `needFactor` for our team (roster-aware bench factor), with
  the Python reference if it touches published draft values. Pair it with a
  test that fails today: our third QB backup must get a lower need than our
  first.
- Re-run the auction simulator (JEG-1739 harness, real inputs, Mac mini)
  under all four judges before merge.
- Commit the harness to `tools/` if the chosen option ships.
