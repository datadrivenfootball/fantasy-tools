# Math audit check 1: DDF position shares against each chart's own split

JEG-2001 (part of JEG-1575; gap G3 of the JEG-1997 inventory, `docs/research/math-audit-inventory.md` on PR #2678). Read-only.

> **Research on pinned data, not quotable copy (AGENTS.md, Accurate values rule 5).** Every number below comes from the pinned fixtures in `data/fixtures/current/` (as of 2026-12-17, content week 15) and the week history the build wrote to `dist/assets/history/`. None goes into copy or a research post until the inputs are confirmed live and the readout is re-run.

Regenerate: `make sync` (python3.12), then `python3.12 tools/math_audit_position_shares.py`. The script docstring defines every column.

## What is compared

For each setting (3 scorings × 8/10/12/14 teams × 1QB, superflex and 2QB rosters; default roster QB1 RB2 WR2 TE1 FLEX1 BENCH7) and each position, as a share of the QB+RB+WR+TE total:

- **DDF**: the live DDF Value (the blended version the page shows) summed over the rosterable set R. R is the top `rostered` players per position in the league's projected-points order (VP-2.2), the set fill-in and pricing use.
- **Native**: each chart's own published values (12-team list at the scoring; its superflex/2-QB list where the roster uses one, JEG-1365) summed over the same R. This is the chart's split as published. It includes replacement-level value.
- **Above**: each chart's own split above the waiver line: its VP-3 weights `w_s` (starter + bench), on the same allocation and waiver lines. This is the quantity DDF averages (VP-4.6 charts-only split).

The chart range is min–max over all four charts (USA Today, FantasyCalc, FantasyPros, CBS), each on its latest published list. A departure is DDF outside that range, in percentage points (pp) past the nearer edge; under 0.05 pp is not counted.

## Headline

- Settings checked: 36. Live charts in DDF Value: FantasyCalc. The other charts are left out as lagging (JEG-1177) and enter this comparison on their latest published list.
- Departures: 109 in 35 settings. Explained: 20 replacement level (E1), 89 chart-sigma fallback (E2), 0 included set (E3). **Unexplained: 0.**
- E1 (native only) is the design: DDF prices value above the waiver line. Largest: WR at standard/8/1QB, DDF 27.5% against the charts' native 35.4–36.5% (-8.0 pp); above the waiver line it is inside.
- E2 is one mechanism. With one live chart (36 of 36 settings), no player is listed by two included charts, the ES-15.3 band is empty and the chart sigma is 0.2 at every position; the four charts give 0.22–0.84. That alone moves DDF's position split by QB -1.6 to +0.6 pp, RB -2.1 to -0.0 pp, WR -0.5 to +1.7 pp, TE +0.5 to +1.2 pp, which takes it outside the four charts' above-waiver range.

## Candidate risk-register rows (for Jeremy; not added to `docs/risk-register.md`)

- **GAP-CHART-SIGMA-ONE-CHART** (candidate, Medium). When one chart is in the included set, ES-15.3 falls back to sigma 0.2 at every position, below every four-chart sigma on this data (0.22–0.84). The fallback is documented but uncalibrated, and it moves the position split (TE +0.5 to +1.2 pp, RB -2.1 to -0.0 pp) so DDF leaves the four charts' range in 35 of 36 settings (89 position-measure cells). Next action for Jeremy: keep 0.2, use the last week with two or more charts, or use the projections' spread. Evidence: this doc, E2 rows.
- **GAP-DDF-ONE-CHART-WEEK** (candidate, Low). DDF Value's position split is one chart's (FantasyCalc) in every setting this week, because the other three lag (JEG-1177, no carry-forward). Working as decided; worth a label check that the page says DDF rests on one chart. Next action: confirm the label on live, no math change.

## Other observations

- Superflex and 2QB give the same DDF Value shares in 12 of 12 scoring × team combos: both read the charts' superflex lists (JEG-1365), and on the charts-only split the 2-QB projection rule (VP-4 3a) does not run (VP-4.6).
- FantasyPros sets the range's RB top and WR bottom above the waiver line in 28 of 36 settings, so the four-chart range is wide mostly because of one chart.
- Charts publish 12-team lists only (VP-0, `SAVED_TEAMS`); at 8, 10 and 14 teams a chart's native share is its 12-team list summed over that league's R.
- Lagging charts enter the range on their latest list: CBS Week 13, FantasyPros Week 12, USA Today Week 12.
- Native departures coded E2 are also partly replacement level; the code is the first test that explains the whole gap above the waiver line.

## How a departure is explained

Each departure gets one code, tested in this order by the script:

| Code | Meaning | Methodology |
| --- | --- | --- |
| E1 | Outside the charts' native range but inside their above-waiver range. DDF prices value above the waiver line; a chart's published number also carries the replacement level every rostered player at the position shares. Deep or flat positions lose the most. | VP-2.6 (value above waivers), VP-2.2d bench and waiver line, OC-3 |
| E2 | Chart-sigma fallback. Today one chart is live, so the ES-15.3 band (players at least two charts list) is empty and the chart sigma falls back to 0.2 at every position. Re-running the live included set with the sigma the four charts give puts DDF inside the range. | ES-15.3 ("0.2 when that band is empty"), ES-1, ES-6 |
| E3 | Included set. DDF averages only the live charts; re-running with all four charts puts W inside the range, but the sigma alone does not. | VP-1, JEG-1177 week view (no carry-forward), VP-4.6 |
| U | None of the above: unexplained. Candidate risk-register row. | — |

## Departures

| Code | Count | Settings |
| --- | ---: | --- |
| E1 | 20 | 20 |
| E2 | 89 | 35 |
| E3 | 0 | 0 |
| U | 0 | 0 |

| Setting | Pos | Measure | DDF % | Chart range % | Outside (pp) | Code |
| --- | --- | --- | ---: | --- | ---: | --- |
| standard/8/1QB | WR | native | 27.5 | 35.4–36.5 | -8.0 | E1 |
| half_ppr/8/1QB | WR | native | 32.2 | 37.7–39.1 | -5.5 | E1 |
| standard/10/1QB | WR | native | 33.5 | 38.1–40.7 | -4.6 | E2 |
| standard/8/1QB | RB | native | 55.1 | 45.8–51.8 | +3.3 | E2 |
| half_ppr/10/1QB | WR | native | 36.5 | 39.3–42.8 | -2.9 | E1 |
| standard/8/2QB | WR | native | 22.9 | 25.5–29.8 | -2.6 | E1 |
| standard/8/SF | WR | native | 22.9 | 25.5–29.8 | -2.6 | E1 |
| standard/10/2QB | WR | native | 26.4 | 28.8–31.7 | -2.4 | E1 |
| standard/10/SF | WR | native | 26.4 | 28.8–31.7 | -2.4 | E2 |
| standard/12/1QB | WR | native | 36.9 | 39.1–43.1 | -2.2 | E1 |
| ppr/8/1QB | WR | native | 36.7 | 38.9–40.8 | -2.1 | E1 |
| standard/10/1QB | RB | native | 48.6 | 41.6–46.7 | +1.9 | E2 |
| standard/12/1QB | RB | above | 45.4 | 47.2–60.1 | -1.8 | E2 |
| half_ppr/8/1QB | RB | native | 50.9 | 44.0–49.1 | +1.8 | E2 |
| half_ppr/10/2QB | WR | native | 29.5 | 31.3–33.5 | -1.7 | E1 |
| half_ppr/10/SF | WR | native | 29.5 | 31.3–33.5 | -1.7 | E1 |
| half_ppr/8/2QB | WR | native | 25.1 | 26.8–31.2 | -1.7 | E1 |
| half_ppr/8/SF | WR | native | 25.1 | 26.8–31.2 | -1.7 | E1 |
| standard/14/SF | WR | above | 33.0 | 23.0–31.6 | +1.4 | E2 |
| half_ppr/12/1QB | RB | above | 43.5 | 44.8–55.8 | -1.3 | E2 |
| standard/10/1QB | RB | above | 48.6 | 49.9–64.2 | -1.3 | E2 |
| standard/12/2QB | WR | native | 30.6 | 31.9–33.2 | -1.3 | E1 |
| standard/12/SF | WR | native | 30.6 | 31.9–33.2 | -1.3 | E2 |
| ppr/8/SF | TE | above | 7.7 | 3.0–6.6 | +1.1 | E2 |
| standard/8/SF | TE | above | 7.9 | 2.6–6.7 | +1.1 | E2 |
| standard/14/1QB | WR | above | 39.2 | 32.4–38.1 | +1.1 | E2 |
| half_ppr/8/SF | TE | above | 7.7 | 2.6–6.6 | +1.1 | E2 |
| half_ppr/10/1QB | RB | native | 46.1 | 40.8–45.0 | +1.1 | E2 |
| standard/8/1QB | RB | above | 55.1 | 56.2–70.1 | -1.1 | E2 |
| half_ppr/10/1QB | RB | above | 46.1 | 47.1–60.4 | -1.1 | E2 |
| ppr/12/2QB | RB | native | 30.1 | 31.1–35.4 | -1.0 | E2 |
| ppr/12/SF | RB | native | 30.1 | 31.1–35.4 | -1.0 | E2 |
| standard/14/2QB | WR | above | 33.0 | 23.3–32.0 | +1.0 | E2 |
| ppr/10/SF | TE | above | 8.3 | 2.7–7.4 | +0.9 | E2 |
| ppr/10/2QB | RB | native | 30.4 | 31.3–35.8 | -0.9 | E2 |
| ppr/10/SF | RB | native | 30.4 | 31.3–35.8 | -0.9 | E2 |
| standard/12/SF | WR | above | 30.6 | 16.7–29.7 | +0.9 | E2 |
| half_ppr/8/1QB | RB | above | 50.9 | 51.9–65.6 | -0.9 | E2 |
| ppr/14/2QB | RB | native | 30.1 | 31.0–35.6 | -0.9 | E2 |
| ppr/14/SF | RB | native | 30.1 | 31.0–35.6 | -0.9 | E1 |

Largest 40 of 109 shown; `--json` writes them all.

### Largest departure per position and measure

| Roster | Pos | Measure | Departures | Max outside (pp) | At | Codes |
| --- | --- | --- | ---: | ---: | --- | --- |
| 1QB | QB | above | 4 | -0.2 | ppr/8/1QB | E2 |
| 1QB | RB | native | 5 | +3.3 | standard/8/1QB | E2 |
| 1QB | RB | above | 10 | -1.8 | standard/12/1QB | E2 |
| 1QB | WR | native | 7 | -8.0 | standard/8/1QB | E1, E2 |
| 1QB | WR | above | 2 | +1.1 | standard/14/1QB | E2 |
| 1QB | TE | above | 9 | +0.6 | standard/8/1QB | E2 |
| SF | RB | native | 4 | -1.0 | ppr/12/SF | E1, E2 |
| SF | RB | above | 10 | -0.9 | standard/12/SF | E2 |
| SF | WR | native | 7 | -2.6 | standard/8/SF | E1, E2 |
| SF | WR | above | 3 | +1.4 | standard/14/SF | E2 |
| SF | TE | above | 12 | +1.1 | ppr/8/SF | E2 |
| 2QB | RB | native | 4 | -1.0 | ppr/12/2QB | E2 |
| 2QB | RB | above | 12 | -0.6 | standard/8/2QB | E2 |
| 2QB | WR | native | 7 | -2.6 | standard/8/2QB | E1 |
| 2QB | WR | above | 1 | +1.0 | standard/14/2QB | E2 |
| 2QB | TE | above | 12 | +0.7 | standard/8/2QB | E2 |

## Engine parity (live DDF W)

`tools/engine_dump.py` (browser engine, built `dist/`) against this script's Python reference at 24 settings (1QB and superflex; the dump has no 2QB control): the largest per-position difference in DDF W is 2.2e-16. `TradeValueCurveDiagnostics.fixedPieIndexed` is true at 24 and the Indexed order check passes at 24 of 24.

## Tables per setting

Shares in %. `live` marks the charts in today's DDF; the others are left out as lagging (their latest list is still used for their own native and above-waiver split). DDF W is the live position weight (starter + bench); DDF W (all 4) is the counterfactual with all four charts current.

### 1QB

#### standard/8/1QB

R = QB 14, RB 60, WR 27, TE 11. Live charts: FantasyCalc. Bench share applied: 6.1%. Chart sigma live / four charts: QB 0.20/0.31, RB 0.20/0.25, WR 0.20/0.33, TE 0.20/0.50.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.4 | 55.1 | 27.5 | 9.1 |
| DDF W | 8.6 | 54.8 | 27.5 | 9.1 |
| DDF W (live, four-chart sigma) | 8.6 | 56.2 | 26.8 | 8.4 |
| DDF W (all 4) | 9.4 | 61.2 | 24.1 | 5.2 |
| USA Today, native | 8.7 | 45.8 | 35.8 | 9.7 |
| USA Today, above | 9.8 | 62.0 | 23.5 | 4.7 |
| FantasyCalc (live), native | 8.9 | 46.4 | 35.5 | 9.2 |
| FantasyCalc (live), above | 8.6 | 56.2 | 26.8 | 8.4 |
| FantasyPros, native | 6.5 | 51.8 | 35.4 | 6.3 |
| FantasyPros, above | 10.1 | 70.1 | 16.0 | 3.7 |
| CBS, native | 8.8 | 48.1 | 36.5 | 6.6 |
| CBS, above | 9.3 | 56.6 | 30.1 | 4.1 |

Departures: QB above -0.2 pp (E2); RB native +3.3 pp (E2); RB above -1.1 pp (E2); WR native -8.0 pp (E1); TE above +0.6 pp (E2).

#### standard/10/1QB

R = QB 18, RB 68, WR 40, TE 14. Live charts: FantasyCalc. Bench share applied: 3.8%. Chart sigma live / four charts: QB 0.20/0.34, RB 0.20/0.31, WR 0.20/0.41, TE 0.20/0.59.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.8 | 48.6 | 33.5 | 9.1 |
| DDF W | 8.8 | 48.2 | 33.7 | 9.3 |
| DDF W (live, four-chart sigma) | 8.7 | 49.9 | 32.8 | 8.6 |
| DDF W (all 4) | 9.1 | 55.1 | 29.3 | 6.6 |
| USA Today, native | 8.8 | 41.6 | 39.7 | 9.9 |
| USA Today, above | 8.7 | 52.8 | 31.0 | 7.4 |
| FantasyCalc (live), native | 9.4 | 43.6 | 38.1 | 8.9 |
| FantasyCalc (live), above | 8.7 | 49.9 | 32.8 | 8.6 |
| FantasyPros, native | 6.7 | 46.7 | 40.7 | 5.9 |
| FantasyPros, above | 9.3 | 64.2 | 22.3 | 4.3 |
| CBS, native | 8.9 | 45.5 | 39.4 | 6.2 |
| CBS, above | 9.6 | 53.5 | 31.1 | 5.9 |

Departures: RB native +1.9 pp (E2); RB above -1.3 pp (E2); WR native -4.6 pp (E2); WR above +0.7 pp (E2); TE above +0.4 pp (E2).

#### standard/12/1QB

R = QB 20, RB 77, WR 52, TE 19. Live charts: FantasyCalc. Bench share applied: 2.4%. Chart sigma live / four charts: QB 0.20/0.54, RB 0.20/0.38, WR 0.20/0.47, TE 0.20/0.78.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.8 | 45.4 | 36.9 | 8.9 |
| DDF W | 8.8 | 45.2 | 36.8 | 9.2 |
| DDF W (live, four-chart sigma) | 8.3 | 47.2 | 36.1 | 8.4 |
| DDF W (all 4) | 8.5 | 50.7 | 33.7 | 7.1 |
| USA Today, native | 8.4 | 40.6 | 40.9 | 10.2 |
| USA Today, above | 9.0 | 47.8 | 35.7 | 7.5 |
| FantasyCalc (live), native | 9.3 | 42.7 | 39.1 | 8.9 |
| FantasyCalc (live), above | 8.3 | 47.2 | 36.1 | 8.4 |
| FantasyPros, native | 6.4 | 44.6 | 43.1 | 5.9 |
| FantasyPros, above | 8.0 | 60.1 | 25.4 | 6.5 |
| CBS, native | 8.8 | 45.0 | 40.1 | 6.1 |
| CBS, above | 8.8 | 47.8 | 37.5 | 5.9 |

Departures: RB native +0.4 pp (E2); RB above -1.8 pp (E2); WR native -2.2 pp (E1); TE above +0.5 pp (E2).

#### standard/14/1QB

R = QB 24, RB 81, WR 66, TE 25. Live charts: FantasyCalc. Bench share applied: 1.8%. Chart sigma live / four charts: QB 0.20/0.42, RB 0.20/0.38, WR 0.20/0.55, TE 0.20/0.80.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 9.0 | 42.8 | 39.2 | 9.0 |
| DDF W | 8.9 | 42.5 | 39.2 | 9.3 |
| DDF W (live, four-chart sigma) | 9.0 | 44.3 | 38.1 | 8.6 |
| DDF W (all 4) | 9.1 | 46.8 | 36.4 | 7.8 |
| USA Today, native | 8.3 | 39.5 | 41.6 | 10.6 |
| USA Today, above | 9.7 | 43.4 | 37.0 | 9.9 |
| FantasyCalc (live), native | 9.4 | 42.3 | 39.2 | 9.1 |
| FantasyCalc (live), above | 9.0 | 44.3 | 38.1 | 8.6 |
| FantasyPros, native | 6.2 | 43.1 | 44.6 | 6.1 |
| FantasyPros, above | 7.7 | 53.5 | 32.4 | 6.4 |
| CBS, native | 8.8 | 44.9 | 40.0 | 6.4 |
| CBS, above | 9.8 | 45.7 | 38.1 | 6.3 |

Departures: RB above -0.6 pp (E2); WR above +1.1 pp (E2).

#### half_ppr/8/1QB

R = QB 14, RB 54, WR 33, TE 11. Live charts: FantasyCalc. Bench share applied: 5.9%. Chart sigma live / four charts: QB 0.20/0.30, RB 0.20/0.25, WR 0.20/0.32, TE 0.20/0.50.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.2 | 50.9 | 32.2 | 8.7 |
| DDF W | 8.4 | 50.7 | 32.2 | 8.7 |
| DDF W (live, four-chart sigma) | 8.4 | 51.9 | 31.6 | 8.1 |
| DDF W (all 4) | 9.0 | 56.3 | 29.5 | 5.3 |
| USA Today, native | 8.1 | 44.0 | 38.4 | 9.5 |
| USA Today, above | 9.3 | 54.8 | 31.2 | 4.8 |
| FantasyCalc (live), native | 8.7 | 44.6 | 37.7 | 9.0 |
| FantasyCalc (live), above | 8.4 | 51.9 | 31.6 | 8.1 |
| FantasyPros, native | 6.2 | 49.1 | 38.6 | 6.0 |
| FantasyPros, above | 9.8 | 65.6 | 21.0 | 3.6 |
| CBS, native | 8.2 | 45.9 | 39.1 | 6.8 |
| CBS, above | 8.5 | 52.9 | 34.1 | 4.5 |

Departures: QB above -0.2 pp (E2); RB native +1.8 pp (E2); RB above -0.9 pp (E2); WR native -5.5 pp (E1); TE above +0.6 pp (E2).

#### half_ppr/10/1QB

R = QB 18, RB 61, WR 47, TE 14. Live charts: FantasyCalc. Bench share applied: 3.8%. Chart sigma live / four charts: QB 0.20/0.32, RB 0.20/0.31, WR 0.20/0.37, TE 0.20/0.60.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.6 | 46.1 | 36.5 | 8.8 |
| DDF W | 8.6 | 45.9 | 36.4 | 9.1 |
| DDF W (live, four-chart sigma) | 8.6 | 47.1 | 36.0 | 8.3 |
| DDF W (all 4) | 8.7 | 51.2 | 33.7 | 6.4 |
| USA Today, native | 8.3 | 40.8 | 41.3 | 9.6 |
| USA Today, above | 8.1 | 47.9 | 37.1 | 6.9 |
| FantasyCalc (live), native | 9.4 | 42.5 | 39.3 | 8.8 |
| FantasyCalc (live), above | 8.6 | 47.1 | 36.0 | 8.3 |
| FantasyPros, native | 6.5 | 45.0 | 42.8 | 5.7 |
| FantasyPros, above | 9.0 | 60.4 | 26.2 | 4.4 |
| CBS, native | 8.4 | 44.0 | 41.1 | 6.5 |
| CBS, above | 8.9 | 49.3 | 35.7 | 6.2 |

Departures: RB native +1.1 pp (E2); RB above -1.1 pp (E2); WR native -2.9 pp (E1); TE above +0.5 pp (E2).

#### half_ppr/12/1QB

R = QB 20, RB 68, WR 59, TE 21. Live charts: FantasyCalc. Bench share applied: 2.5%. Chart sigma live / four charts: QB 0.20/0.56, RB 0.20/0.39, WR 0.20/0.46, TE 0.20/0.77.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.8 | 43.5 | 38.9 | 8.9 |
| DDF W | 8.7 | 43.3 | 38.8 | 9.2 |
| DDF W (live, four-chart sigma) | 8.1 | 44.8 | 38.6 | 8.4 |
| DDF W (all 4) | 8.2 | 47.9 | 36.4 | 7.5 |
| USA Today, native | 8.1 | 39.8 | 41.7 | 10.4 |
| USA Today, above | 8.7 | 45.6 | 37.3 | 8.3 |
| FantasyCalc (live), native | 9.4 | 42.0 | 39.6 | 9.0 |
| FantasyCalc (live), above | 8.1 | 44.8 | 38.6 | 8.4 |
| FantasyPros, native | 6.3 | 43.5 | 44.3 | 5.9 |
| FantasyPros, above | 7.7 | 55.8 | 29.8 | 6.7 |
| CBS, native | 8.3 | 43.9 | 41.3 | 6.5 |
| CBS, above | 8.2 | 45.2 | 40.0 | 6.6 |

Departures: RB above -1.3 pp (E2); WR native -0.7 pp (E1); TE above +0.5 pp (E2).

#### half_ppr/14/1QB

R = QB 24, RB 75, WR 72, TE 25. Live charts: FantasyCalc. Bench share applied: 1.6%. Chart sigma live / four charts: QB 0.20/0.53, RB 0.20/0.39, WR 0.20/0.57, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 9.0 | 41.4 | 40.7 | 8.9 |
| DDF W | 9.0 | 41.2 | 40.5 | 9.3 |
| DDF W (live, four-chart sigma) | 8.8 | 42.9 | 39.6 | 8.6 |
| DDF W (all 4) | 8.5 | 43.6 | 40.0 | 7.8 |
| USA Today, native | 7.9 | 38.9 | 42.6 | 10.6 |
| USA Today, above | 9.1 | 41.4 | 39.5 | 10.0 |
| FantasyCalc (live), native | 9.4 | 41.6 | 39.9 | 9.1 |
| FantasyCalc (live), above | 8.8 | 42.9 | 39.6 | 8.6 |
| FantasyPros, native | 6.1 | 42.2 | 45.8 | 6.0 |
| FantasyPros, above | 6.9 | 47.6 | 39.4 | 6.0 |
| CBS, native | 8.3 | 43.8 | 41.2 | 6.7 |
| CBS, above | 9.1 | 42.6 | 41.5 | 6.8 |

#### ppr/8/1QB

R = QB 14, RB 49, WR 37, TE 12. Live charts: FantasyCalc. Bench share applied: 4.4%. Chart sigma live / four charts: QB 0.20/0.29, RB 0.20/0.27, WR 0.20/0.30, TE 0.20/0.48.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 7.8 | 46.9 | 36.7 | 8.6 |
| DDF W | 7.9 | 46.6 | 36.9 | 8.6 |
| DDF W (live, four-chart sigma) | 8.0 | 47.3 | 36.7 | 8.1 |
| DDF W (all 4) | 8.9 | 51.3 | 34.0 | 5.7 |
| USA Today, native | 7.6 | 42.7 | 39.8 | 9.9 |
| USA Today, above | 9.2 | 48.4 | 36.9 | 5.6 |
| FantasyCalc (live), native | 8.5 | 43.4 | 38.9 | 9.2 |
| FantasyCalc (live), above | 8.0 | 47.3 | 36.7 | 8.1 |
| FantasyPros, native | 6.0 | 47.6 | 40.3 | 6.2 |
| FantasyPros, above | 10.2 | 60.4 | 25.4 | 4.0 |
| CBS, native | 7.5 | 44.1 | 40.8 | 7.6 |
| CBS, above | 8.3 | 49.3 | 37.2 | 5.3 |

Departures: QB above -0.2 pp (E2); RB above -0.4 pp (E2); WR native -2.1 pp (E1); TE above +0.5 pp (E2).

#### ppr/10/1QB

R = QB 18, RB 56, WR 49, TE 17. Live charts: FantasyCalc. Bench share applied: 3.5%. Chart sigma live / four charts: QB 0.20/0.31, RB 0.20/0.32, WR 0.20/0.36, TE 0.20/0.64.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.7 | 42.0 | 40.1 | 9.3 |
| DDF W | 8.7 | 41.8 | 40.0 | 9.6 |
| DDF W (live, four-chart sigma) | 8.7 | 42.6 | 40.1 | 8.7 |
| DDF W (all 4) | 8.6 | 46.6 | 37.6 | 7.2 |
| USA Today, native | 8.0 | 40.5 | 41.4 | 10.0 |
| USA Today, above | 8.1 | 42.9 | 41.2 | 7.8 |
| FantasyCalc (live), native | 9.3 | 42.0 | 39.7 | 9.0 |
| FantasyCalc (live), above | 8.7 | 42.6 | 40.1 | 8.7 |
| FantasyPros, native | 6.5 | 44.2 | 43.5 | 5.8 |
| FantasyPros, above | 9.1 | 56.9 | 28.7 | 5.3 |
| CBS, native | 7.9 | 43.0 | 41.8 | 7.4 |
| CBS, above | 8.5 | 44.0 | 40.3 | 7.2 |

Departures: RB above -0.6 pp (E2); TE above +0.6 pp (E2).

#### ppr/12/1QB

R = QB 20, RB 64, WR 63, TE 21. Live charts: FantasyCalc. Bench share applied: 2.8%. Chart sigma live / four charts: QB 0.20/0.44, RB 0.20/0.38, WR 0.20/0.45, TE 0.20/0.76.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.7 | 40.7 | 41.6 | 9.0 |
| DDF W | 8.6 | 40.6 | 41.4 | 9.4 |
| DDF W (live, four-chart sigma) | 8.4 | 41.3 | 41.7 | 8.5 |
| DDF W (all 4) | 8.3 | 44.0 | 40.0 | 7.6 |
| USA Today, native | 7.8 | 39.7 | 42.2 | 10.3 |
| USA Today, above | 8.8 | 42.6 | 40.2 | 8.4 |
| FantasyCalc (live), native | 9.3 | 41.4 | 40.2 | 9.1 |
| FantasyCalc (live), above | 8.4 | 41.3 | 41.7 | 8.5 |
| FantasyPros, native | 6.2 | 42.5 | 45.4 | 5.9 |
| FantasyPros, above | 8.0 | 49.8 | 35.5 | 6.6 |
| CBS, native | 7.8 | 42.4 | 42.3 | 7.5 |
| CBS, above | 8.1 | 42.2 | 42.7 | 7.0 |

Departures: RB above -0.6 pp (E2); TE above +0.5 pp (E2).

#### ppr/14/1QB

R = QB 24, RB 70, WR 77, TE 25. Live charts: FantasyCalc. Bench share applied: 1.8%. Chart sigma live / four charts: QB 0.20/0.56, RB 0.20/0.40, WR 0.20/0.55, TE 0.20/0.82.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 8.9 | 40.7 | 41.3 | 9.1 |
| DDF W | 8.9 | 40.6 | 41.1 | 9.4 |
| DDF W (live, four-chart sigma) | 8.6 | 42.0 | 40.8 | 8.6 |
| DDF W (all 4) | 8.2 | 42.2 | 41.9 | 7.7 |
| USA Today, native | 7.6 | 39.1 | 42.6 | 10.6 |
| USA Today, above | 8.8 | 39.5 | 41.9 | 9.8 |
| FantasyCalc (live), native | 9.4 | 41.3 | 40.1 | 9.3 |
| FantasyCalc (live), above | 8.6 | 42.0 | 40.8 | 8.6 |
| FantasyPros, native | 6.1 | 42.2 | 45.8 | 6.0 |
| FantasyPros, above | 6.8 | 45.8 | 41.6 | 5.8 |
| CBS, native | 7.7 | 42.6 | 42.2 | 7.5 |
| CBS, above | 8.5 | 41.5 | 43.3 | 6.8 |

Departures: QB above +0.1 pp (E2).

### SF

#### standard/8/SF

R = QB 30, RB 53, WR 26, TE 11. Live charts: FantasyCalc. Bench share applied: 5.0%. Chart sigma live / four charts: QB 0.20/0.22, RB 0.20/0.33, WR 0.20/0.37, TE 0.20/0.77.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 31.5 | 37.7 | 22.9 | 7.9 |
| DDF W | 31.5 | 37.6 | 23.0 | 7.9 |
| DDF W (live, four-chart sigma) | 32.8 | 38.2 | 22.2 | 6.7 |
| DDF W (all 4) | 29.7 | 46.9 | 19.4 | 4.0 |
| USA Today, native | 29.6 | 35.2 | 27.6 | 7.6 |
| USA Today, above | 26.8 | 50.3 | 19.2 | 3.8 |
| FantasyCalc (live), native | 27.8 | 33.7 | 29.8 | 8.7 |
| FantasyCalc (live), above | 32.8 | 38.2 | 22.2 | 6.7 |
| FantasyPros, native | 32.3 | 37.6 | 25.5 | 4.6 |
| FantasyPros, above | 32.8 | 53.0 | 11.6 | 2.6 |
| CBS, native | 26.7 | 38.5 | 29.5 | 5.3 |
| CBS, above | 26.4 | 46.0 | 24.5 | 3.1 |

Departures: RB above -0.5 pp (E2); WR native -2.6 pp (E1); TE above +1.1 pp (E2).

#### standard/10/SF

R = QB 34, RB 66, WR 36, TE 14. Live charts: FantasyCalc. Bench share applied: 3.1%. Chart sigma live / four charts: QB 0.20/0.30, RB 0.20/0.40, WR 0.20/0.46, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 29.7 | 35.4 | 26.4 | 8.5 |
| DDF W | 29.6 | 35.1 | 26.6 | 8.7 |
| DDF W (live, four-chart sigma) | 30.8 | 35.8 | 25.7 | 7.6 |
| DDF W (all 4) | 30.1 | 41.9 | 22.7 | 5.3 |
| USA Today, native | 28.4 | 33.4 | 30.2 | 8.0 |
| USA Today, above | 27.8 | 42.2 | 24.1 | 5.9 |
| FantasyCalc (live), native | 26.9 | 32.7 | 31.7 | 8.6 |
| FantasyCalc (live), above | 30.8 | 35.8 | 25.7 | 7.6 |
| FantasyPros, native | 31.2 | 35.5 | 28.8 | 4.5 |
| FantasyPros, above | 38.1 | 44.3 | 14.8 | 2.8 |
| CBS, native | 26.2 | 37.6 | 31.2 | 5.1 |
| CBS, above | 23.9 | 45.2 | 26.1 | 4.8 |

Departures: RB above -0.5 pp (E2); WR native -2.4 pp (E2); WR above +0.3 pp (E2); TE above +0.9 pp (E2).

#### standard/12/SF

R = QB 40, RB 74, WR 49, TE 17. Live charts: FantasyCalc. Bench share applied: 1.8%. Chart sigma live / four charts: QB 0.20/0.34, RB 0.20/0.41, WR 0.20/0.58, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 28.3 | 33.0 | 30.6 | 8.1 |
| DDF W | 28.5 | 32.7 | 30.4 | 8.4 |
| DDF W (live, four-chart sigma) | 29.8 | 33.9 | 28.8 | 7.5 |
| DDF W (all 4) | 30.3 | 38.8 | 25.6 | 5.3 |
| USA Today, native | 28.3 | 31.8 | 32.1 | 7.8 |
| USA Today, above | 29.6 | 37.6 | 27.2 | 5.5 |
| FantasyCalc (live), native | 26.2 | 32.0 | 33.2 | 8.5 |
| FantasyCalc (live), above | 29.8 | 33.9 | 28.8 | 7.5 |
| FantasyPros, native | 30.4 | 33.4 | 31.9 | 4.3 |
| FantasyPros, above | 36.0 | 43.6 | 16.7 | 3.6 |
| CBS, native | 26.0 | 36.5 | 32.5 | 5.0 |
| CBS, above | 25.6 | 40.2 | 29.7 | 4.5 |

Departures: RB above -0.9 pp (E2); WR native -1.3 pp (E2); WR above +0.9 pp (E2); TE above +0.5 pp (E2).

#### standard/14/SF

R = QB 42, RB 79, WR 66, TE 23. Live charts: FantasyCalc. Bench share applied: 1.2%. Chart sigma live / four charts: QB 0.20/0.40, RB 0.20/0.49, WR 0.20/0.61, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.3 | 31.4 | 33.0 | 8.3 |
| DDF W | 27.4 | 31.1 | 32.9 | 8.6 |
| DDF W (live, four-chart sigma) | 29.0 | 31.6 | 31.5 | 7.9 |
| DDF W (all 4) | 29.1 | 35.3 | 29.1 | 6.4 |
| USA Today, native | 27.5 | 31.3 | 33.0 | 8.2 |
| USA Today, above | 27.0 | 34.9 | 30.3 | 7.8 |
| FantasyCalc (live), native | 26.0 | 31.8 | 33.5 | 8.7 |
| FantasyCalc (live), above | 29.0 | 31.6 | 31.5 | 7.9 |
| FantasyPros, native | 29.4 | 32.4 | 33.6 | 4.6 |
| FantasyPros, above | 34.9 | 37.5 | 23.0 | 4.6 |
| CBS, native | 25.8 | 36.5 | 32.5 | 5.2 |
| CBS, above | 25.7 | 37.3 | 31.6 | 5.4 |

Departures: RB above -0.1 pp (E2); WR above +1.4 pp (E2); TE above +0.4 pp (E2).

#### half_ppr/8/SF

R = QB 30, RB 50, WR 29, TE 11. Live charts: FantasyCalc. Bench share applied: 4.8%. Chart sigma live / four charts: QB 0.20/0.23, RB 0.20/0.32, WR 0.20/0.34, TE 0.20/0.77.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 31.1 | 36.1 | 25.1 | 7.7 |
| DDF W | 31.1 | 36.0 | 25.1 | 7.7 |
| DDF W (live, four-chart sigma) | 32.2 | 36.5 | 24.6 | 6.6 |
| DDF W (all 4) | 29.2 | 44.8 | 21.8 | 4.2 |
| USA Today, native | 28.5 | 35.1 | 28.8 | 7.6 |
| USA Today, above | 26.6 | 47.5 | 21.8 | 4.1 |
| FantasyCalc (live), native | 27.8 | 32.9 | 30.9 | 8.5 |
| FantasyCalc (live), above | 32.2 | 36.5 | 24.6 | 6.6 |
| FantasyPros, native | 31.8 | 36.9 | 26.8 | 4.5 |
| FantasyPros, above | 32.8 | 50.9 | 13.7 | 2.6 |
| CBS, native | 25.4 | 37.8 | 31.2 | 5.6 |
| CBS, above | 25.2 | 44.2 | 27.1 | 3.6 |

Departures: RB above -0.4 pp (E2); WR native -1.7 pp (E1); TE above +1.1 pp (E2).

#### half_ppr/10/SF

R = QB 34, RB 58, WR 44, TE 14. Live charts: FantasyCalc. Bench share applied: 3.3%. Chart sigma live / four charts: QB 0.20/0.31, RB 0.20/0.40, WR 0.20/0.43, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 28.6 | 33.6 | 29.5 | 8.2 |
| DDF W | 28.5 | 33.4 | 29.7 | 8.4 |
| DDF W (live, four-chart sigma) | 29.4 | 34.0 | 29.2 | 7.3 |
| DDF W (all 4) | 28.7 | 39.8 | 26.2 | 5.2 |
| USA Today, native | 27.3 | 32.7 | 32.2 | 7.8 |
| USA Today, above | 25.7 | 40.2 | 28.5 | 5.7 |
| FantasyCalc (live), native | 26.9 | 31.8 | 32.9 | 8.5 |
| FantasyCalc (live), above | 29.4 | 34.0 | 29.2 | 7.3 |
| FantasyPros, native | 30.4 | 33.9 | 31.3 | 4.4 |
| FantasyPros, above | 37.2 | 42.4 | 17.6 | 2.8 |
| CBS, native | 24.7 | 36.4 | 33.5 | 5.4 |
| CBS, above | 22.6 | 42.7 | 29.5 | 5.1 |

Departures: RB above -0.4 pp (E2); WR native -1.7 pp (E1); TE above +0.9 pp (E2).

#### half_ppr/12/SF

R = QB 39, RB 65, WR 59, TE 17. Live charts: FantasyCalc. Bench share applied: 1.8%. Chart sigma live / four charts: QB 0.20/0.36, RB 0.20/0.41, WR 0.20/0.55, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.8 | 31.7 | 32.5 | 8.0 |
| DDF W | 27.9 | 31.5 | 32.4 | 8.2 |
| DDF W (live, four-chart sigma) | 29.0 | 32.4 | 31.2 | 7.4 |
| DDF W (all 4) | 29.2 | 36.8 | 28.5 | 5.4 |
| USA Today, native | 27.5 | 31.6 | 33.2 | 7.7 |
| USA Today, above | 29.2 | 36.2 | 29.1 | 5.5 |
| FantasyCalc (live), native | 26.4 | 31.5 | 33.7 | 8.4 |
| FantasyCalc (live), above | 29.0 | 32.4 | 31.2 | 7.4 |
| FantasyPros, native | 29.8 | 32.7 | 33.3 | 4.2 |
| FantasyPros, above | 34.8 | 40.6 | 21.0 | 3.6 |
| CBS, native | 24.8 | 36.0 | 33.9 | 5.3 |
| CBS, above | 23.8 | 38.2 | 32.9 | 5.1 |

Departures: RB above -0.7 pp (E2); WR native -0.7 pp (E1); TE above +0.6 pp (E2).

#### half_ppr/14/SF

R = QB 41, RB 74, WR 71, TE 24. Live charts: FantasyCalc. Bench share applied: 1.1%. Chart sigma live / four charts: QB 0.20/0.41, RB 0.20/0.51, WR 0.20/0.60, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.1 | 30.6 | 34.0 | 8.3 |
| DDF W | 27.3 | 30.4 | 33.8 | 8.6 |
| DDF W (live, four-chart sigma) | 28.8 | 30.5 | 32.7 | 7.9 |
| DDF W (all 4) | 28.1 | 33.1 | 32.3 | 6.5 |
| USA Today, native | 26.4 | 31.1 | 34.1 | 8.4 |
| USA Today, above | 26.2 | 33.0 | 32.6 | 8.2 |
| FantasyCalc (live), native | 26.1 | 31.2 | 34.0 | 8.7 |
| FantasyCalc (live), above | 28.8 | 30.5 | 32.7 | 7.9 |
| FantasyPros, native | 28.9 | 31.9 | 34.7 | 4.5 |
| FantasyPros, above | 32.9 | 33.9 | 28.9 | 4.3 |
| CBS, native | 24.6 | 36.0 | 33.9 | 5.5 |
| CBS, above | 24.5 | 34.9 | 34.9 | 5.7 |

Departures: RB native -0.5 pp (E1); TE above +0.1 pp (E2).

#### ppr/8/SF

R = QB 28, RB 45, WR 36, TE 11. Live charts: FantasyCalc. Bench share applied: 3.9%. Chart sigma live / four charts: QB 0.20/0.25, RB 0.20/0.33, WR 0.20/0.33, TE 0.20/0.77.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 29.7 | 33.0 | 29.6 | 7.7 |
| DDF W | 29.8 | 32.8 | 29.6 | 7.7 |
| DDF W (live, four-chart sigma) | 30.8 | 33.2 | 29.4 | 6.6 |
| DDF W (all 4) | 26.2 | 40.6 | 28.6 | 4.5 |
| USA Today, native | 26.7 | 33.6 | 32.1 | 7.6 |
| USA Today, above | 23.5 | 40.6 | 31.6 | 4.3 |
| FantasyCalc (live), native | 26.7 | 31.9 | 32.9 | 8.6 |
| FantasyCalc (live), above | 30.8 | 33.2 | 29.4 | 6.6 |
| FantasyPros, native | 30.4 | 34.9 | 30.3 | 4.4 |
| FantasyPros, above | 25.6 | 50.3 | 21.0 | 3.0 |
| CBS, native | 23.2 | 36.1 | 34.3 | 6.3 |
| CBS, above | 24.9 | 38.4 | 32.4 | 4.2 |

Departures: RB above -0.1 pp (E2); WR native -0.7 pp (E1); TE above +1.1 pp (E2).

#### ppr/10/SF

R = QB 34, RB 53, WR 49, TE 14. Live charts: FantasyCalc. Bench share applied: 3.1%. Chart sigma live / four charts: QB 0.20/0.32, RB 0.20/0.41, WR 0.20/0.45, TE 0.20/0.84.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 28.2 | 30.4 | 33.1 | 8.3 |
| DDF W | 28.2 | 30.3 | 33.0 | 8.6 |
| DDF W (live, four-chart sigma) | 29.2 | 30.7 | 32.8 | 7.4 |
| DDF W (all 4) | 28.4 | 36.2 | 30.6 | 4.8 |
| USA Today, native | 26.2 | 32.6 | 33.5 | 7.7 |
| USA Today, above | 25.3 | 35.2 | 34.2 | 5.3 |
| FantasyCalc (live), native | 26.5 | 31.3 | 33.7 | 8.6 |
| FantasyCalc (live), above | 29.2 | 30.7 | 32.8 | 7.4 |
| FantasyPros, native | 29.8 | 33.2 | 32.6 | 4.4 |
| FantasyPros, above | 37.2 | 40.1 | 20.0 | 2.7 |
| CBS, native | 23.2 | 35.8 | 34.9 | 6.1 |
| CBS, above | 22.1 | 38.7 | 35.4 | 3.8 |

Departures: RB native -0.9 pp (E2); RB above -0.3 pp (E2); TE above +0.9 pp (E2).

#### ppr/12/SF

R = QB 38, RB 62, WR 61, TE 19. Live charts: FantasyCalc. Bench share applied: 2.0%. Chart sigma live / four charts: QB 0.20/0.37, RB 0.20/0.42, WR 0.20/0.56, TE 0.20/0.84.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.5 | 30.1 | 34.2 | 8.3 |
| DDF W | 27.6 | 29.9 | 34.0 | 8.5 |
| DDF W (live, four-chart sigma) | 28.8 | 30.4 | 33.2 | 7.6 |
| DDF W (all 4) | 28.6 | 34.5 | 31.1 | 5.8 |
| USA Today, native | 26.6 | 31.8 | 33.7 | 7.9 |
| USA Today, above | 28.4 | 34.5 | 31.1 | 5.9 |
| FantasyCalc (live), native | 26.2 | 31.1 | 34.0 | 8.7 |
| FantasyCalc (live), above | 28.8 | 30.4 | 33.2 | 7.6 |
| FantasyPros, native | 29.6 | 32.1 | 34.0 | 4.3 |
| FantasyPros, above | 34.6 | 36.6 | 24.4 | 4.4 |
| CBS, native | 23.5 | 35.4 | 35.0 | 6.1 |
| CBS, above | 22.7 | 36.4 | 35.5 | 5.5 |

Departures: RB native -1.0 pp (E2); RB above -0.4 pp (E2); TE above +0.7 pp (E2).

#### ppr/14/SF

R = QB 40, RB 69, WR 76, TE 25. Live charts: FantasyCalc. Bench share applied: 1.2%. Chart sigma live / four charts: QB 0.20/0.42, RB 0.20/0.51, WR 0.20/0.58, TE 0.20/0.84.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 26.8 | 30.1 | 34.6 | 8.5 |
| DDF W | 26.9 | 29.9 | 34.3 | 8.8 |
| DDF W (live, four-chart sigma) | 28.4 | 29.9 | 33.7 | 8.0 |
| DDF W (all 4) | 27.4 | 32.2 | 33.9 | 6.6 |
| USA Today, native | 25.7 | 31.5 | 34.3 | 8.6 |
| USA Today, above | 25.6 | 31.8 | 34.5 | 8.2 |
| FantasyCalc (live), native | 26.0 | 31.0 | 34.1 | 8.9 |
| FantasyCalc (live), above | 28.4 | 29.9 | 33.7 | 8.0 |
| FantasyPros, native | 28.9 | 31.9 | 34.7 | 4.5 |
| FantasyPros, above | 32.4 | 32.7 | 30.7 | 4.3 |
| CBS, native | 23.2 | 35.6 | 34.9 | 6.2 |
| CBS, above | 23.2 | 34.4 | 36.6 | 5.8 |

Departures: RB native -0.9 pp (E1); TE above +0.4 pp (E2).

### 2QB

#### standard/8/2QB

R = QB 30, RB 53, WR 26, TE 11. Live charts: FantasyCalc. Bench share applied: 5.0%. Chart sigma live / four charts: QB 0.20/0.29, RB 0.20/0.26, WR 0.20/0.30, TE 0.20/0.57.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 31.5 | 37.7 | 22.9 | 7.9 |
| DDF W | 31.5 | 37.6 | 23.0 | 7.9 |
| DDF W (live, four-chart sigma) | 31.8 | 38.4 | 22.7 | 7.1 |
| DDF W (all 4) | 28.5 | 47.3 | 19.9 | 4.3 |
| USA Today, native | 29.6 | 35.2 | 27.6 | 7.6 |
| USA Today, above | 25.2 | 51.0 | 19.8 | 4.0 |
| FantasyCalc (live), native | 27.8 | 33.7 | 29.8 | 8.7 |
| FantasyCalc (live), above | 31.8 | 38.4 | 22.7 | 7.1 |
| FantasyPros, native | 32.3 | 37.6 | 25.5 | 4.6 |
| FantasyPros, above | 31.2 | 53.9 | 12.1 | 2.8 |
| CBS, native | 26.7 | 38.5 | 29.5 | 5.3 |
| CBS, above | 25.7 | 46.1 | 24.9 | 3.3 |

Departures: RB above -0.6 pp (E2); WR native -2.6 pp (E1); TE above +0.7 pp (E2).

#### standard/10/2QB

R = QB 34, RB 66, WR 36, TE 14. Live charts: FantasyCalc. Bench share applied: 3.1%. Chart sigma live / four charts: QB 0.20/0.33, RB 0.20/0.33, WR 0.20/0.37, TE 0.20/0.64.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 29.7 | 35.4 | 26.4 | 8.5 |
| DDF W | 29.6 | 35.1 | 26.6 | 8.7 |
| DDF W (live, four-chart sigma) | 29.9 | 35.9 | 26.3 | 7.8 |
| DDF W (all 4) | 29.2 | 42.2 | 23.2 | 5.4 |
| USA Today, native | 28.4 | 33.4 | 30.2 | 8.0 |
| USA Today, above | 26.6 | 42.6 | 24.8 | 6.0 |
| FantasyCalc (live), native | 26.9 | 32.7 | 31.7 | 8.6 |
| FantasyCalc (live), above | 29.9 | 35.9 | 26.3 | 7.8 |
| FantasyPros, native | 31.2 | 35.5 | 28.8 | 4.5 |
| FantasyPros, above | 36.9 | 45.0 | 15.2 | 2.9 |
| CBS, native | 26.2 | 37.6 | 31.2 | 5.1 |
| CBS, above | 23.2 | 45.2 | 26.6 | 4.9 |

Departures: RB above -0.6 pp (E2); WR native -2.4 pp (E1); TE above +0.6 pp (E2).

#### standard/12/2QB

R = QB 40, RB 74, WR 49, TE 17. Live charts: FantasyCalc. Bench share applied: 1.8%. Chart sigma live / four charts: QB 0.20/0.34, RB 0.20/0.40, WR 0.20/0.45, TE 0.20/0.77.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 28.3 | 33.0 | 30.6 | 8.1 |
| DDF W | 28.5 | 32.7 | 30.4 | 8.4 |
| DDF W (live, four-chart sigma) | 29.3 | 33.4 | 29.8 | 7.4 |
| DDF W (all 4) | 29.8 | 38.4 | 26.6 | 5.2 |
| USA Today, native | 28.3 | 31.8 | 32.1 | 7.8 |
| USA Today, above | 29.1 | 37.1 | 28.3 | 5.5 |
| FantasyCalc (live), native | 26.2 | 32.0 | 33.2 | 8.5 |
| FantasyCalc (live), above | 29.3 | 33.4 | 29.8 | 7.4 |
| FantasyPros, native | 30.4 | 33.4 | 31.9 | 4.3 |
| FantasyPros, above | 35.6 | 43.2 | 17.5 | 3.6 |
| CBS, native | 26.0 | 36.5 | 32.5 | 5.0 |
| CBS, above | 25.1 | 39.7 | 30.7 | 4.5 |

Departures: RB above -0.4 pp (E2); WR native -1.3 pp (E1); TE above +0.6 pp (E2).

#### standard/14/2QB

R = QB 42, RB 79, WR 66, TE 23. Live charts: FantasyCalc. Bench share applied: 1.2%. Chart sigma live / four charts: QB 0.20/0.41, RB 0.20/0.40, WR 0.20/0.52, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.3 | 31.4 | 33.0 | 8.3 |
| DDF W | 27.4 | 31.1 | 32.9 | 8.6 |
| DDF W (live, four-chart sigma) | 28.4 | 31.8 | 32.0 | 7.8 |
| DDF W (all 4) | 28.5 | 35.7 | 29.5 | 6.3 |
| USA Today, native | 27.5 | 31.3 | 33.0 | 8.2 |
| USA Today, above | 26.4 | 35.3 | 30.7 | 7.7 |
| FantasyCalc (live), native | 26.0 | 31.8 | 33.5 | 8.7 |
| FantasyCalc (live), above | 28.4 | 31.8 | 32.0 | 7.8 |
| FantasyPros, native | 29.4 | 32.4 | 33.6 | 4.6 |
| FantasyPros, above | 34.2 | 38.0 | 23.3 | 4.5 |
| CBS, native | 25.8 | 36.5 | 32.5 | 5.2 |
| CBS, above | 25.1 | 37.6 | 32.0 | 5.2 |

Departures: RB above -0.3 pp (E2); WR above +1.0 pp (E2); TE above +0.5 pp (E2).

#### half_ppr/8/2QB

R = QB 30, RB 50, WR 29, TE 11. Live charts: FantasyCalc. Bench share applied: 4.8%. Chart sigma live / four charts: QB 0.20/0.25, RB 0.20/0.27, WR 0.20/0.29, TE 0.20/0.57.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 31.1 | 36.1 | 25.1 | 7.7 |
| DDF W | 31.1 | 36.0 | 25.1 | 7.7 |
| DDF W (live, four-chart sigma) | 31.7 | 36.5 | 24.9 | 7.0 |
| DDF W (all 4) | 28.6 | 44.9 | 22.1 | 4.5 |
| USA Today, native | 28.5 | 35.1 | 28.8 | 7.6 |
| USA Today, above | 25.9 | 47.7 | 22.2 | 4.3 |
| FantasyCalc (live), native | 27.8 | 32.9 | 30.9 | 8.5 |
| FantasyCalc (live), above | 31.7 | 36.5 | 24.9 | 7.0 |
| FantasyPros, native | 31.8 | 36.9 | 26.8 | 4.5 |
| FantasyPros, above | 32.0 | 51.3 | 13.9 | 2.8 |
| CBS, native | 25.4 | 37.8 | 31.2 | 5.6 |
| CBS, above | 24.8 | 44.1 | 27.3 | 3.8 |

Departures: RB above -0.4 pp (E2); WR native -1.7 pp (E1); TE above +0.7 pp (E2).

#### half_ppr/10/2QB

R = QB 34, RB 58, WR 44, TE 14. Live charts: FantasyCalc. Bench share applied: 3.3%. Chart sigma live / four charts: QB 0.20/0.34, RB 0.20/0.32, WR 0.20/0.34, TE 0.20/0.64.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 28.6 | 33.6 | 29.5 | 8.2 |
| DDF W | 28.5 | 33.4 | 29.7 | 8.4 |
| DDF W (live, four-chart sigma) | 28.5 | 34.1 | 29.8 | 7.6 |
| DDF W (all 4) | 27.8 | 40.0 | 26.8 | 5.4 |
| USA Today, native | 27.3 | 32.7 | 32.2 | 7.8 |
| USA Today, above | 24.6 | 40.5 | 29.2 | 5.8 |
| FantasyCalc (live), native | 26.9 | 31.8 | 32.9 | 8.5 |
| FantasyCalc (live), above | 28.5 | 34.1 | 29.8 | 7.6 |
| FantasyPros, native | 30.4 | 33.9 | 31.3 | 4.4 |
| FantasyPros, above | 36.0 | 42.9 | 18.2 | 2.8 |
| CBS, native | 24.7 | 36.4 | 33.5 | 5.4 |
| CBS, above | 21.9 | 42.7 | 30.1 | 5.3 |

Departures: RB above -0.5 pp (E2); WR native -1.7 pp (E1); TE above +0.6 pp (E2).

#### half_ppr/12/2QB

R = QB 39, RB 65, WR 59, TE 17. Live charts: FantasyCalc. Bench share applied: 1.8%. Chart sigma live / four charts: QB 0.20/0.36, RB 0.20/0.40, WR 0.20/0.43, TE 0.20/0.77.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.8 | 31.7 | 32.5 | 8.0 |
| DDF W | 27.9 | 31.5 | 32.4 | 8.2 |
| DDF W (live, four-chart sigma) | 28.6 | 32.0 | 32.1 | 7.3 |
| DDF W (all 4) | 28.7 | 36.4 | 29.5 | 5.4 |
| USA Today, native | 27.5 | 31.6 | 33.2 | 7.7 |
| USA Today, above | 28.7 | 35.7 | 30.1 | 5.5 |
| FantasyCalc (live), native | 26.4 | 31.5 | 33.7 | 8.4 |
| FantasyCalc (live), above | 28.6 | 32.0 | 32.1 | 7.3 |
| FantasyPros, native | 29.8 | 32.7 | 33.3 | 4.2 |
| FantasyPros, above | 34.3 | 40.2 | 21.8 | 3.6 |
| CBS, native | 24.8 | 36.0 | 33.9 | 5.3 |
| CBS, above | 23.4 | 37.7 | 33.9 | 5.0 |

Departures: RB above -0.2 pp (E2); WR native -0.7 pp (E1); TE above +0.6 pp (E2).

#### half_ppr/14/2QB

R = QB 41, RB 74, WR 71, TE 24. Live charts: FantasyCalc. Bench share applied: 1.1%. Chart sigma live / four charts: QB 0.20/0.41, RB 0.20/0.40, WR 0.20/0.52, TE 0.20/0.79.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.1 | 30.6 | 34.0 | 8.3 |
| DDF W | 27.3 | 30.4 | 33.8 | 8.6 |
| DDF W (live, four-chart sigma) | 28.3 | 30.9 | 33.0 | 7.8 |
| DDF W (all 4) | 27.5 | 33.6 | 32.5 | 6.4 |
| USA Today, native | 26.4 | 31.1 | 34.1 | 8.4 |
| USA Today, above | 25.6 | 33.6 | 32.8 | 8.0 |
| FantasyCalc (live), native | 26.1 | 31.2 | 34.0 | 8.7 |
| FantasyCalc (live), above | 28.3 | 30.9 | 33.0 | 7.8 |
| FantasyPros, native | 28.9 | 31.9 | 34.7 | 4.5 |
| FantasyPros, above | 32.2 | 34.6 | 29.0 | 4.2 |
| CBS, native | 24.6 | 36.0 | 33.9 | 5.5 |
| CBS, above | 24.0 | 35.4 | 35.1 | 5.6 |

Departures: RB native -0.5 pp (E2); RB above -0.4 pp (E2); TE above +0.3 pp (E2).

#### ppr/8/2QB

R = QB 28, RB 45, WR 36, TE 11. Live charts: FantasyCalc. Bench share applied: 3.9%. Chart sigma live / four charts: QB 0.20/0.30, RB 0.20/0.28, WR 0.20/0.28, TE 0.20/0.53.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 29.7 | 33.0 | 29.6 | 7.7 |
| DDF W | 29.8 | 32.8 | 29.6 | 7.7 |
| DDF W (live, four-chart sigma) | 29.9 | 33.2 | 29.8 | 7.1 |
| DDF W (all 4) | 25.2 | 40.8 | 29.0 | 4.9 |
| USA Today, native | 26.7 | 33.6 | 32.1 | 7.6 |
| USA Today, above | 22.3 | 40.9 | 32.2 | 4.6 |
| FantasyCalc (live), native | 26.7 | 31.9 | 32.9 | 8.6 |
| FantasyCalc (live), above | 29.9 | 33.2 | 29.8 | 7.1 |
| FantasyPros, native | 30.4 | 34.9 | 30.3 | 4.4 |
| FantasyPros, above | 24.4 | 50.8 | 21.4 | 3.3 |
| CBS, native | 23.2 | 36.1 | 34.3 | 6.3 |
| CBS, above | 24.3 | 38.4 | 32.8 | 4.6 |

Departures: RB above -0.2 pp (E2); WR native -0.7 pp (E1); TE above +0.6 pp (E2).

#### ppr/10/2QB

R = QB 34, RB 53, WR 49, TE 14. Live charts: FantasyCalc. Bench share applied: 3.1%. Chart sigma live / four charts: QB 0.20/0.35, RB 0.20/0.33, WR 0.20/0.32, TE 0.20/0.64.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 28.2 | 30.4 | 33.1 | 8.3 |
| DDF W | 28.2 | 30.3 | 33.0 | 8.6 |
| DDF W (live, four-chart sigma) | 28.1 | 30.7 | 33.4 | 7.7 |
| DDF W (all 4) | 27.3 | 36.3 | 31.3 | 5.0 |
| USA Today, native | 26.2 | 32.6 | 33.5 | 7.7 |
| USA Today, above | 24.1 | 35.4 | 35.1 | 5.4 |
| FantasyCalc (live), native | 26.5 | 31.3 | 33.7 | 8.6 |
| FantasyCalc (live), above | 28.1 | 30.7 | 33.4 | 7.7 |
| FantasyPros, native | 29.8 | 33.2 | 32.6 | 4.4 |
| FantasyPros, above | 35.9 | 40.5 | 20.7 | 2.8 |
| CBS, native | 23.2 | 35.8 | 34.9 | 6.1 |
| CBS, above | 21.3 | 38.6 | 36.1 | 4.0 |

Departures: RB native -0.9 pp (E2); RB above -0.3 pp (E2); TE above +0.6 pp (E2).

#### ppr/12/2QB

R = QB 38, RB 62, WR 61, TE 19. Live charts: FantasyCalc. Bench share applied: 2.0%. Chart sigma live / four charts: QB 0.20/0.38, RB 0.20/0.39, WR 0.20/0.44, TE 0.20/0.77.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 27.5 | 30.1 | 34.2 | 8.3 |
| DDF W | 27.6 | 29.9 | 34.0 | 8.5 |
| DDF W (live, four-chart sigma) | 28.2 | 30.1 | 34.0 | 7.6 |
| DDF W (all 4) | 28.0 | 34.2 | 31.9 | 5.9 |
| USA Today, native | 26.6 | 31.8 | 33.7 | 7.9 |
| USA Today, above | 27.7 | 34.2 | 32.1 | 5.9 |
| FantasyCalc (live), native | 26.2 | 31.1 | 34.0 | 8.7 |
| FantasyCalc (live), above | 28.2 | 30.1 | 34.0 | 7.6 |
| FantasyPros, native | 29.6 | 32.1 | 34.0 | 4.3 |
| FantasyPros, above | 34.0 | 36.4 | 25.2 | 4.4 |
| CBS, native | 23.5 | 35.4 | 35.0 | 6.1 |
| CBS, above | 22.2 | 36.0 | 36.4 | 5.5 |

Departures: RB native -1.0 pp (E2); RB above -0.1 pp (E2); TE above +0.6 pp (E2).

#### ppr/14/2QB

R = QB 40, RB 69, WR 76, TE 25. Live charts: FantasyCalc. Bench share applied: 1.2%. Chart sigma live / four charts: QB 0.20/0.43, RB 0.20/0.41, WR 0.20/0.50, TE 0.20/0.84.

| Series | QB | RB | WR | TE |
| --- | ---: | ---: | ---: | ---: |
| **DDF Value** | 26.8 | 30.1 | 34.6 | 8.5 |
| DDF W | 26.9 | 29.9 | 34.3 | 8.8 |
| DDF W (live, four-chart sigma) | 27.8 | 30.3 | 34.0 | 7.9 |
| DDF W (all 4) | 26.7 | 32.6 | 34.2 | 6.4 |
| USA Today, native | 25.7 | 31.5 | 34.3 | 8.6 |
| USA Today, above | 24.9 | 32.3 | 34.9 | 8.0 |
| FantasyCalc (live), native | 26.0 | 31.0 | 34.1 | 8.9 |
| FantasyCalc (live), above | 27.8 | 30.3 | 34.0 | 7.9 |
| FantasyPros, native | 28.9 | 31.9 | 34.7 | 4.5 |
| FantasyPros, above | 31.6 | 33.2 | 31.0 | 4.2 |
| CBS, native | 23.2 | 35.6 | 34.9 | 6.2 |
| CBS, above | 22.7 | 34.7 | 36.9 | 5.6 |

Departures: RB native -0.9 pp (E2); RB above -0.2 pp (E2); TE above +0.6 pp (E2).
