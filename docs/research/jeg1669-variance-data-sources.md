# Variance data sources for DDF (JEG-1669)

2026-12-10 · Research by Claude Sonnet 4.6

Jeremy's goal: in-week recommendations that account for variance risk. If projected to
lose, take higher-variance plays (high ceiling). If projected to win, take lower-variance
plays (safe floor). This ticket covers data sources only.

---

## What we already have (free, on disk or in Supabase)

| Source | File / Table | Variance signal it enables |
|---|---|---|
| **nflverse actuals 2015–2025** | `data/inputs/weekly_actuals_nflverse_2015_2025.csv.gz` | Historical realized variance per player: `std(weekly_score)` over last N weeks or career. Best long-term signal. |
| **ESPN weekly projections** | `data/inputs/espn_weekly_projections_2026.csv` / Supabase | Single-point projection. No floor/ceiling. Use for cross-source spread. |
| **Sleeper weekly projections (RotoWire)** | `data/inputs/weekly_projections_sleeper.csv.gz` / Supabase | Same: single-point. Use for cross-source spread. |
| **CBS weekly projections** | Supabase `source_weekly_projections` | Same: single-point. Use for cross-source spread. |
| **nflverse schedule snapshots** | Supabase `nflverse_schedule_snapshots` | `spread` and `total` per game: Vegas game environment. High totals = more scoring; large spreads = chalk team runs more. Free proxy for ceiling. |
| **nflverse injury snapshots** | Supabase `nflverse_injury_snapshots` | Injury status week of: missing starter raises backup's upside. |

### Two variance signals we can build today from existing data

1. **Historical variance**: `std(actual_score)` per player from nflverse actuals. Use last 3–5 seasons of regular seasons, same position. Groups naturally into "boom/bust" vs "consistent" archetypes per position tier.

2. **Cross-source projection spread**: For the same player-week, compare ESPN vs Sleeper vs CBS projections. High disagreement across sources → higher uncertainty → effective proxy for projected variance. Already in `source_weekly_projections` by player and week.

Limitations of existing data: backward-looking, do not reflect the current week's game environment (weather, injury news, snap-count projection).

---

## External sources with explicit floor/ceiling projections

| Source | Floor/ceiling? | Cost | Access model | Quality | Weekly/ROS |
|---|---|---|---|---|---|
| **FantasyPros** (API) | Yes: consensus floor/low, median, high/ceiling | ~$299/yr for full API access | Paid API; anonymous page gives only top ~10 per position (dropped from warehouse JEG-1641 for this reason) | Consensus across 100+ analysts; best breadth | Weekly only (scored separately per week) |
| **4for4.com** | Yes: explicit floor/ceiling projections | ~$40–80/season | Paid subscription + CSV download or API | High quality, stats-community respect | Weekly only |
| **Rotowire** | Yes: projection ranges in full package | Included in Sleeper's data, but Sleeper gives only single-point totals | Paid for full range; Sleeper already re-serves as single point | High quality | Weekly |
| **NumberFire (NBC Sports)** | Yes: proj range on player pages | Free (web scraping only; no public API) | HTML scraping, fragile, no TOS-clear path | Moderate | Weekly |
| **DraftKings salary** | No floor/ceiling, but salary reflects market's ceiling estimate | Free public endpoint | JSON endpoint `draftKingsUrl` varies by slate | Liquid market signal | Weekly only; available 2–3 days before game |
| **OpenWeatherMap / WeatherAPI** | No projection, but outdoor game weather | Free tier (1000 calls/day) | REST API | Good for outdoor stadiums | Weekly |

---

## How the sources address the use case

Jeremy's scenario: "where, compared to the other roster, we may need to take more or less variance risk."

For the in-week decision (this week's matchup), the most useful inputs are:
1. **Historical variance archetype** (from nflverse actuals): is this player boom/bust by nature?
2. **Vegas total and spread** (already in nflverse schedule snapshots): game environment.
3. **Explicit floor/ceiling** (from 4for4 or FantasyPros): best direct answer, requires new pull.
4. **DraftKings salary** (free): market's read on ceiling, available mid-week.
5. **Weather** (free): reduces upside for passing game outdoors in wind/rain.

---

## Recommendation options

**A (recommended): Build from existing data first; add one paid source later.**

Use nflverse actuals + cross-source spread as variance signals immediately. Both are
already in the pipeline. Build the proof of concept for the in-week recommendation
against real data before spending on a subscription. Add FantasyPros or 4for4 once we
know what gap the POC exposes.

Pros: no new cost, no new puller, available today. Historical variance archetype is well-established signal.
Cons: no explicit forward-looking floor/ceiling; cross-source spread is a proxy, not a projection.

**B: Add FantasyPros full API ($299/yr).**

Explicit weekly floor/ceiling, consensus across ~100 analysts. Broadest coverage.
Pros: direct floor/ceiling, widest analyst pool, all positions, all weeks.
Cons: expensive for pre-launch. Anonymous page already proved insufficient (top-10 only). Full API needs paid subscription and a new puller.

**C: Add 4for4 weekly projections (~$60/season).**

Explicit weekly floor/ceiling, one-source but high-quality.
Pros: cheaper than FantasyPros, clean data format, stats-community credibility.
Cons: single source (no consensus), seasonal subscription timing.

**D: Add DraftKings salary as a free ceiling proxy.**

Mid-week DK salaries capture market's read on ceiling. Combined with historical variance archetype, gives a cheap forward-looking signal.
Pros: free, weekly, liquid market signal.
Cons: not a projection (reflects salary cap dynamics, not just scoring upside); no floor signal.

---

## Weekly vs ROS separation

All the sources above are either weekly-only (ESPN, CBS, Sleeper, DK) or historical actuals (nflverse). None blends weekly with ROS. The nflverse actuals could be queried with a ROS scope (rest-of-season cumulative through that point), but for variance measurement, weekly game-by-game scores are the right unit. Keep them separate: weekly actuals for variance math, ROS projections for value math (never blended per Jeremy 2026-10-29).

---

## Suggested next step (separate ticket)

A proof-of-concept query: for each player on the board (from the draft tool or the trade
tool), compute `std(actual_score)` over their last 3 seasons from nflverse actuals and
`max_proj - min_proj` across the warehouse sources for the current week. No new data
needed. If the POC exposes a clear gap (e.g., many players have only 1–2 sources and
the spread is uninformative), that is the signal to add FantasyPros or 4for4.
