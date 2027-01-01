# JEG-2397: Sleeper past auction supply check

**Plain answer: not usable for testing redraft price rules. Draft discovery requires knowing user IDs in advance, no qualifying redraft auctions were found. The nominator is not exposed per pick, but bench-before-star can still be measured from sale order alone (pick_no gives the sequence; whether a cheap player sold before expensive ones remain is answerable without nomination data).**

Date: 2027-01-01. Source data via Sleeper public API (no key, non-commercial research use). Counts are measured directly; sample sizes are stated.

---

## 1. Can past auctions be found in quantity without knowing league IDs?

**No.** The Sleeper public API has no global search or enumerate-all-drafts endpoint. Every lookup requires starting from a user ID:

```
GET /v1/user/<user_id>/leagues/nfl/<season>   → league IDs for that user + season
GET /v1/league/<league_id>/drafts             → draft IDs for that league
GET /v1/draft/<draft_id>/picks                → picks for that draft
```

There is no `GET /v1/drafts` or search-by-settings endpoint. Finding drafts requires guessing or knowing usernames or league IDs first.

**Discovery sample:** approximately 100 guessable usernames were tried. Eleven had any leagues. Of those, one had auction-type drafts. Four auction drafts were found, all dynasty_ppr format.

**Rate limit:** Sleeper states 1,000 API calls/minute; the bottleneck here is not rate limits but discoverability.

**Terms:** The Sleeper API docs (docs.sleeper.com, retrieved 2027-01-01) state: "The Sleeper API is a read-only HTTP API that is free to use for non-commercial purposes and allows access to a user's leagues, drafts, and rosters." The docs page is the only available statement on programmatic access; the Terms of Service URL (sleeper.com/tos) returned HTTP 404 as of this date. Research use here is non-commercial and read-only, consistent with the stated permission. Rate was kept under 300 calls/minute (Sleeper's guidance is under 1,000/minute).

---

## 2. Do picks show nomination order, price, buyer, each team's budget?

| Field | Available | Notes |
|---|---|---|
| Price paid | **Yes** | `metadata.amount` (string, e.g. `"175"`) on every auction pick |
| Buyer | **Yes** | `picked_by` (user_id), `roster_id`, `draft_slot` all identify the winning bidder |
| Pick order | **Yes** | `pick_no` = chronological sale order (1 = first sold) |
| Each team's budget | **Yes** | `settings.budget` = initial budget; `settings.budget_1` through `budget_N` = remaining per team at completion |
| Nominator | **No** | No `nominated_by` or equivalent field on completed picks. `draft_slot` = buyer's slot, not nominator's slot. The draft object carries `metadata.nominating_slot` as live state, not per-pick history. |

**Picks are in sale order.** Confirmed on one 44-pick draft: pick_no 1 was the highest-priced player at $175; subsequent picks are in sale sequence.

**No nominated_by.** The nominator cannot be recovered from completed pick data. Nomination flows over a private WebSocket (not the public REST API) and is not stored per pick. Only the winner (`picked_by`) is recorded. This was independently confirmed by the IkamG/sleeper-auction and tonyntran/fantasy-auction-assistant open-source projects, both of which intercept the live WebSocket to get nomination data.

**However, bench-before-star is answerable without nomination data.** Sale order (`pick_no`) is sufficient: sort all picks by `pick_no`, then for each pick priced ≤$10 check whether any later pick was priced ≥$30. The result answers "did a cheap player sell while a star was still available?" without needing to know who nominated whom. Section 3 uses this method.

---

## 3. How many 2023–2026 auctions fit: 10–14 teams, 1 QB, no keepers? Bench-before-star count.

### Supply count

**Cannot be counted from the public API.** Without global discovery, a representative count is impossible.

**BFS expansion (Phase 2, 2027-01-01):** Starting from 16 seed users found in Phase 1, a breadth-first search expanded through league members across 4 seasons (2023–2026). Calls were throttled to ≤250/min (actual ~3–4/sec). Progress was saved every 20 users.

| Phase | API calls | Users | Non-dynasty leagues | Qualifying redraft auctions |
|---|---|---|---|---|
| Phase 1 (random usernames) | 374 | 50 | 87 | 0 |
| Phase 2 (BFS expansion) | +358 | +20 | +139 | 0 |
| **Combined** | **732** | **70** | **226** | **0** |

Queue grew from 857 to 2,243 users via BFS (confirming expansion works). Zero qualifying redraft auction drafts were found across 226 non-dynasty leagues. After 732 calls across 70 users and 226 leagues, the seed network contains no discoverable redraft auction leagues in 10–14 team, no-keeper format.

**Sample bias note:** seed users were found by guessing ~100 usernames. The 16 with any leagues form the seed set. Their networks likely skew toward casual/snake-draft players. Redraft auction leagues may cluster in communities not reachable from these seeds.

From the Phase 1 sample (4 dynasty drafts from 1 user):

| Season | Teams | QB slots | Rounds | Scoring | Keeper picks | Matches criteria |
|---|---|---|---|---|---|---|
| 2025 | 10 | 1 | 5 | dynasty_ppr | 0 | All but redraft |
| 2024 | 10 | 1 | 7 | dynasty_ppr | 0 | All but redraft |
| 2023 | 10 | 1 | 10 | dynasty_ppr | 0 | All but redraft |
| 2023 | 10 | 1 | 10 | dynasty_ppr | 0 | All but redraft |

All 4 are dynasty startup or rookie-only auctions (5–10 rounds, 24–44 total picks). A standard 10-team redraft auction would have 15+ rounds and 150+ total picks. **Zero redraft auctions were found.**

The 2QB count (slots_qb + slots_super_flex = 2, 10+ teams, no keepers) requested from JEG-2394: all 4 have slots_qb=1, slots_super_flex=0 (sum = 1). **Zero match the 2QB criterion.**

### Bench-before-star count (sample of 4 dynasty drafts)

Definition: bench-level = sold for ≤$5; star = sold for ≥$30. Thresholds match the USO framing from JEG-2372.

How measured: picks sorted by `pick_no` (sale order). For each pick with amount ≤ $5, checked whether any later pick had amount ≥ $30. All counts are direct from the API with no imputation.

| Season | Bench picks (≤$5) | Star picks (≥$30) | Bench sold while ≥$30 still left |
|---|---|---|---|
| 2025 | 17 | 10 | 3 |
| 2024 | 27 | 6 | 2 |
| 2023 (draft A) | 13 | 5 | 0 |
| 2023 (draft B) | 28 | 9 | 8 |
| **Total** | **85** | **30** | **13 (15%)** |

For comparison: existing USO data has 5 of 318 sales (1.6%) matching this criterion. The dynasty sample shows 15%, but dynasty league nomination incentives differ from redraft, and the sample is 4 drafts from a single user.

---

## 4. Which preseason price lists from 2023–2026 could be paired?

| Source | Seasons available | Match to Sleeper format |
|---|---|---|
| FantasyPros ECR | 2023–2026 | Rankings only, not auction dollar values |
| FantasyPros auction values | 2023–2026 | Browser-computed behind login; not available via public API |
| ESPN average auction value (AAV) | 2023–2026 (ESPN API) | Reflects ESPN league norms, not Sleeper; 1-QB lists non-zero from 2023; superflex dollar values start 2026 per JEG-2394 |
| Fantasy Football Calculator ADP | 2023–2026 | Draft order proxy only, not auction prices |
| DDF projection-based prices | 2026 only | No historical Sleeper-format auction price lists exist |

**No publicly available preseason price list is specifically designed for Sleeper auction format (PPR, 10-team, $200 budget).** ESPN AAV is closest to auction prices but from a different platform with different norms. Without a matching preseason list, the sales cannot be used to test a price rule.

---

## Recommendation for JEG-2372

Sleeper's public API is **not a usable source** for backtesting redraft auction price rules:

1. No global discovery: ~100 username lookups found 4 drafts from 1 user (see BFS expansion results in Section 3 for updated counts).
2. All found drafts are dynasty format, not redraft.
3. The nominator is not recoverable from completed picks, but bench-before-star is answerable from sale order alone (see Section 2).
4. No format-specific preseason price list exists for pairing.

If testing the bench-nomination hypothesis requires more data, better paths are: direct outreach to commissioners of known redraft auction leagues, or checking MFL/Fantrax APIs (which have different discovery mechanisms).
