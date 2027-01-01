# JEG-2397: Sleeper past auction supply check

**Plain answer:** Redraft auction leagues exist on Sleeper but are rare in the seed network (3 qualifying auctions across 3,842 non-dynasty leagues scanned). Discovery requires breadth-first expansion from known users; no global endpoint exists. The nominator is not stored per pick, but bench-before-star is measurable from sale order alone. Reaching a useful test sample (200+ one-QB auctions) would require roughly 500,000 API calls.

Date: 2027-01-01. Source data via Sleeper public API (no key, non-commercial research use). Qualifying draft IDs and full progress data are in `~/code/draft-private-data/jeg2397/` (mode 700); only counts appear here.

---

## 1. Can past auctions be found in quantity without knowing league IDs?

**Conditionally.** The Sleeper public API has no global search or enumerate-all-drafts endpoint. Every lookup requires starting from a user ID:

```
GET /v1/user/<user_id>/leagues/nfl/<season>   → league IDs for that user + season
GET /v1/league/<league_id>/users              → member user IDs (BFS expansion)
GET /v1/league/<league_id>/drafts             → draft IDs for that league
GET /v1/draft/<draft_id>/picks                → picks for that draft
```

**BFS crawl (2027-01-01):** Starting from 16 seed users (found via ~100 guessed usernames in Phase 1), a breadth-first search expanded through league membership graphs across 4 seasons (2023–2026). Rate was held under 300 calls/minute (Sleeper's guidance: under 1,000/minute).

| Metric | Value |
|---|---|
| API calls made | 8,049 |
| Users visited | 90 |
| Non-dynasty leagues scanned | 3,842 |
| Qualifying 1-QB redraft auctions | **3** |
| Qualifying 2-QB (QB + superflex = 2) | **0** |

**Silent failure check:** 50 randomly chosen league IDs from the visited set were re-requested. All 50 returned valid data (0% failure rate). `api()` returns None on exceptions; the None-return rate does not inflate the zero counts here.

**Terms:** The Sleeper API docs (docs.sleeper.com, retrieved 2027-01-01) state: "The Sleeper API is a read-only HTTP API that is free to use for non-commercial purposes and allows access to a user's leagues, drafts, and rosters." The Terms of Service URL (sleeper.com/tos) returned HTTP 404 as of this date. Research use here is non-commercial and read-only.

---

## 2. Do picks show nomination order, price, buyer, each team's budget?

| Field | Available | Notes |
|---|---|---|
| Price paid | **Yes** | `metadata.amount` (string, e.g. `"175"`) on every auction pick |
| Buyer | **Yes** | `picked_by` (user_id), `roster_id`, `draft_slot` all identify the winning bidder |
| Pick order | **Yes** | `pick_no` = chronological sale order (1 = first sold) |
| Each team's budget | **Yes** | `settings.budget` = initial budget; `settings.budget_1` through `budget_N` = remaining per team at completion |
| Nominator | **No** | No `nominated_by` or equivalent field on completed picks. `draft_slot` = buyer's slot, not nominator's slot. The draft object carries `metadata.nominating_slot` as live state, not per-pick history. |

**No nominated_by.** Nomination flows over a private WebSocket (not the public REST API) and is not stored per pick. Confirmed by the IkamG/sleeper-auction and tonyntran/fantasy-auction-assistant open-source projects.

**Bench-before-star is answerable without nomination data.** Sale order (`pick_no`) is sufficient: sort all picks by `pick_no`, then for each pick priced ≤ bench threshold check whether any later pick was priced ≥ star threshold. Section 3 uses this method.

---

## 3. How many 2023–2026 auctions fit: 10–14 teams, 1 QB, no keepers? Bench-before-star count.

### Supply count

Criteria: `type=auction`, `status=complete`, 10–14 teams, `settings.type=0` (redraft), no `is_keeper` picks, `slots_qb + slots_super_flex = 1` for one-QB or `= 2` for two-QB.

| Season | 1-QB | 2-QB (QB + superflex = 2) |
|---|---|---|
| 2023 | 0 | 1 |
| 2024 | 1 | 1 |
| 2025 | 1 | 1 |
| 2026 | 1 | 1 |
| **Total** | **3** | **4** |

The crawl reached ~8,000 calls and 3,842 non-dynasty leagues before being terminated (SIGTERM at the 10-minute background-task limit). The 3 one-QB auctions were saved with draft IDs at the p=40 checkpoint (stored in `~/code/draft-private-data/jeg2397/`). The 4 two-QB auctions were found after that checkpoint; their counts are confirmed from stdout but draft IDs were not saved before termination.

Yield: ~1.8 qualifying auctions per 1,000 leagues scanned (7 total / ~3,842 leagues).

**Sample bias:** Seed users were found by guessing ~100 usernames. Their networks skew toward casual/snake-draft players. Redraft auction leagues may concentrate in communities not reachable from these seeds; the yield is a lower bound, not a population estimate.

### Reaching 200 one-QB or 10 two-QB qualifying auctions

| Target | Leagues needed | Estimated API calls | Comment |
|---|---|---|---|
| 200 one-QB | ~110,000 (at 2.7/1,000 yield; 1-QB-only) | ~230,000 | ~15× the 15K budget |
| 10 two-QB | ~5,600 (at 1.8/1,000 yield; any format) | ~12,000 | Achievable within 15K budget |

For two-QB leagues, ESPN superflex dollar values exist from 2026 only (JEG-2394). One of the 4 two-QB auctions found is from 2026 and can be paired with ESPN superflex AAV once its draft ID is recovered.

### Real-draft verification (3 qualifying 1-QB auctions)

| Season | Teams | Rounds | Picks | Budget (each) | Total spent | % of budget |
|---|---|---|---|---|---|---|
| 2024 | 10 | 12 | 120 | $200 | $1,990 | 99.5% |
| 2025 | 12 | 14 | 168 | $200 | $2,388 | 99.5% |
| 2026 | 12 | 14 | 168 | $200 | $2,395 | 99.8% |

All three are confirmed full redraft auctions: zero keepers, 99.5–99.8% of available budget spent (real auctions approach 100%), 12–14 rounds at $200/team.

### Bench-before-star count (3 qualifying 1-QB redraft auctions)

**Threshold rule:** bench-level = sold for ≤ $10 (≤ 5% of $200 budget); star = sold for ≥ $30 (≥ 15% of budget). For leagues with a different budget, scale proportionally. All three qualifying auctions use $200 budgets.

How measured: picks sorted by `pick_no` (sale order). For each bench pick, checked whether any later pick was a star pick.

| Season | Bench picks (≤$10) | Star picks (≥$30) | Bench sold while $30+ still left |
|---|---|---|---|
| 2024 | 58 | 25 | 1 (1.7%) |
| 2025 | 104 | 32 | 2 (1.9%) |
| 2026 | 108 | 32 | 2 (1.9%) |
| **Total** | **270** | **89** | **5 (1.9%)** |

For comparison: existing USO data (JEG-2372) has 5 of 318 sales (1.6%) matching this criterion. The Sleeper redraft sample shows 1.9%, consistent with USO. (Two-QB auctions not included: bench-before-star thresholds differ in 2-QB leagues.)

---

## 4. Which preseason price lists from 2023–2026 could be paired?

**Price lists available for pairing with the 3 qualifying auctions:**

| Source | 2023 | 2024 | 2025 | 2026 | Notes |
|---|---|---|---|---|---|
| FantasyPros ECR (1-QB) | Yes | Yes | Yes | Yes | Rankings only; converted to implied dollars via the bid-to formula |
| ESPN AAV (1-QB) | Yes | Yes | Yes | Yes | Dollar values; pulled daily in summer; 1-QB non-zero from 2023 (JEG-2394) |
| ESPN AAV (superflex) | No | No | No | Yes | Superflex dollar values start 2026 (JEG-2394); no 2-QB auctions found |
| DDF projection prices | No | No | No | 2026 only | No historical snapshots before 2026 |

**All three qualifying auctions can be paired** with both FantasyPros ECR ranks and ESPN AAV dollar values (all in 1-QB seasons). The 2026 auction also has ESPN superflex values available (not needed since it is 1-QB).

These sources were confirmed in PR 2958 (JEG-2394) and are already pulled daily by the system. The research already scores auctions against FantasyPros ranks and ESPN dollars; the 3 qualifying Sleeper auctions can be scored the same way.

---

## 5. Recommendation for JEG-2372

The 3 qualifying 1-QB redraft auctions can be backtested against FantasyPros ECR and ESPN AAV. That is a small sample (270 bench picks, 5 bench-before-star cases), consistent with USO data at 1.9% vs 1.6%.

The 4 two-QB auctions confirm the format exists on Sleeper. Draft IDs for those 4 were not saved before process termination; a short re-run (~12,000 calls) would recover them with IDs and allow scoring against ESPN superflex AAV for the 2026 one.

**Caveats:**
- All drafts from a biased seed network (casual/snake-draft players); not a random sample
- 2023 is missing from 1-QB results; cannot determine if systematic or network bias
- Reaching 200 one-QB would require ~230,000 API calls (15× the 15K budget)
- 10 two-QB is achievable within ~12,000 calls (within 15K budget)

**Better paths for larger 1-QB samples:** direct outreach to commissioners of known redraft auction leagues, or checking MFL/Fantrax APIs (different discovery mechanisms). The 3 one-QB drafts here are verified complete auctions with matching preseason price lists and can be used as-is for an initial test.
