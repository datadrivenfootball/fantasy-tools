# JEG-1677: league tendencies from past drafts (research)

Research only, 2026-12-17, no app code changed. Parent: JEG-1667 (Jeremy's words: "the
platforms usually have a page you can drop in just showing all the players drafted the prior
year and the values", "to see if there's a pattern", optional). Consumers: JEG-1957 (opponent
model), JEG-1676 (nominations). Paste import: JEG-1672 (Done).

Labels: **Verified** = observed this session by the check named. **Documented** = from a
public doc or community client, not observed. **Assumed** = my estimate, to measure.

> **Status, 2026-12-28.** This note describes the code as of 2026-12-17, and its file and
> line references are to that version. Since then:
>
> - **Gap 1 is fixed.** Keepers now hold their market rank slot (JEG-2147, PR 2762, merged
>   2026-12-24).
> - **Position share** of the room's money is shown in league history (JEG-2239, PR 2847,
>   merged 2026-12-26).
> - The ESPN and Sleeper loaders still wait on real league samples (JEG-1677).
>
> For how it works today, read "League tendencies" in `docs/draft-tool/engine.md`.

## 0. What already exists (read first)

JEG-1838 shipped a first version: `app/draft/draft-tendencies.js` (Setup section 5, up to 5
past auctions, `state.tend`), described in `docs/draft-tool/engine.md` "League tendencies". It
is **room-level only**: each past price is compared with this season's market price at the
same position rank, grouped in four rank bands per position, shrunk by n/(n+4); in the draft
a live "heat" blends in. Today only the board card's note uses it. `pushFloors`,
`nominationPlays` and the board numbers do not (pinned by `test_board_numbers_do_not_use_heat`).

Gaps this research found (all Verified by reading the code):

1. **Keepers shift ranks.** `readPast` drops keepers (`draft-tendencies.js:83-88`), sorts the
   remaining prices high to low, and `prior` compares the i-th price with the i-th market
   price (`:160-167`). If the top three RBs were keepers, the first auction RB is compared
   with the market's 1st RB, not the 4th. The ratio is biased low in any keeper league.
2. **Order and manager are thrown away.** The saved shape is per-position price lists, so
   early-vs-late inflation and any per-manager pattern cannot be computed from a link.
   `auction-paste.js` reads the pick number and team column but ignores them (header comment,
   "the team name and pick number are ignored").
3. **Market is this year's, not the past year's.** Rank-matching assumes last year's price
   curve had the same shape as this year's market curve. It cannot separate "the room
   overpaid" from "the player pool had a different shape".
4. **No API path.** `draft-league.js` `_loadSleeper` already fetches `/drafts` but only for
   settings. Past picks are never fetched.
5. **No real ESPN or Sleeper auction fixture.** Only Yahoo is real (USO XVIII 2026).

## 1. Data available per platform

### 1.1 Sleeper (public API, no login)

Checks run on the documented example league (a 2018 snake draft; no auction league was
available, and no manager data is reproduced here).

| Endpoint | Gives | Status |
| --- | --- | --- |
| `GET /v1/league/<id>` | `season`, `status`, `draft_id`, `total_rosters`, `previous_league_id`, `scoring_settings`, `roster_positions` | Verified: 2018 league returned `previous_league_id` of the 2017 league; the 2017 league returned `null`, so the chain ends there |
| `GET /v1/league/<id>/drafts` | List of drafts. Each: `draft_id`, `type` (`snake`, `auction`, `linear`), `status`, `season`, `start_time`, `settings` (`teams`, `rounds`, `slots_*`, `pick_timer`; auction adds `budget`, `nomination_timer`), `metadata.scoring_type`, `draft_order`, `slot_to_roster_id` | Verified keys on the snake example; unknown id returns `[]` with 200 |
| `GET /v1/draft/<draft_id>` | The same draft object | Verified |
| `GET /v1/draft/<draft_id>/picks` | One row per pick: `pick_no`, `round`, `draft_slot`, `roster_id`, `picked_by` (user id), `player_id`, `is_keeper`, `metadata` (`first_name`, `last_name`, `position`, `team`, `years_exp`, `injury_status`, `status`, `news_updated`) | Verified. Names and positions come with the pick, so no `/players/nfl` download is needed. `is_keeper` was `null` on every pick |
| auction price | `metadata.amount` on each pick (a string) | **Documented** (ticket brief and community clients), not observed: the only public example is a snake draft |
| `GET /v1/league/<id>/users`, `/rosters` | `user_id`, `display_name`, `metadata.team_name`; `owner_id`, `roster_id`, `co_owners` | Used today by `_loadSleeper` |

Multi-year: start at the league id the user gave, call `/league/<id>` then `/league/<id>/drafts`,
then `/draft/<id>/picks`, then follow `previous_league_id`. About 3 calls a season (4 with users),
about 20 for five years. Each season is a **new league_id**; `roster_id` is stable only inside
one league_id. `user_id` is the stable person key across seasons (Documented; consistent with
`picked_by` being a user id in the verified response). The chain breaks if a commissioner
recreates the league instead of renewing it.

Unknowns to settle on the first real auction fixture: per-team custom budgets (Sleeper help
says a commissioner can set them; where the API stores them is not confirmed), whether
`metadata.amount` is present on keeper picks, and whether `pick_no` is the nomination order.
Sleeper documents a rate limit (about 1,000 calls a minute, Assumed from memory), far above
what five seasons need. Existing code already calls this API from the browser, so CORS works.

Sleeper's draft board is a grid, not a table, so a paste of it is unlikely to parse (Assumed,
not tested). Use the API for Sleeper.

### 1.2 ESPN

| Source | Gives | Status |
| --- | --- | --- |
| `lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/<yr>/segments/0/leagues/<id>?view=mDraftDetail` | `draftDetail.picks[]`: `overallPickNumber`, `roundId`, `teamId`, `memberId`, `playerId`, `bidAmount`, `keeper`, `nominatingTeamId`, `autoDraftTypeId` | **Documented** (community clients), not observed. Host reachable. Check: a private league id returned "You are not authorized to view this League"; an unknown id returned 404. So only **public** leagues work without cookies. Cookies (`espn_s2`, `SWID`) are logins: out of scope |
| Same, `view=mTeam` | `members[]` with stable GUIDs, `teams[].owners` | Documented. `memberId` is the person key across years; `teamId` is a slot |
| Past seasons | Same URL with an older season; before 2018 `.../games/ffl/leagueHistory/<id>?seasonId=<yr>` returns an array | Documented, not observed |
| Player names | Pick rows carry `playerId` only; names need a player view or a crosswalk | Documented. Whether the engine player list carries ESPN ids was not checked |
| Draft Recap page (paste) | A MrExcel guide describes copying "Round 1" through the end of the recap | Documented for snake. **The layout of an auction recap, and how keepers show, is not confirmed.** The repo has no ESPN auction paste. Ask Jeremy for one real paste (one decision, section 6) |

`_loadEspn` today requests `view=mSettings&view=mTeam` and treats 401/403 as private. Adding
`mDraftDetail` is one extra view on the same call.

### 1.3 Yahoo

| Source | Gives | Status |
| --- | --- | --- |
| Draft Results page (paste) | `Pick`, `Player` as `Name (Det - RB)`, `Salary` as `$78`, `Team` (fantasy team name), then a `Nomination Order / Team / Starting Budget` table | **Verified** on the real fixture `tests/fixtures/draft_auction_paste/uso_xviii_2026_raw.txt`: 180 picks, 159 skill, 11 K, 10 DEF, 12 budget rows; the file has no keeper mark (0 matches) |
| Manager identity | Team name only. No user id, no avatar id, no email | Verified. Team names are editable, so they are not a stable key |
| Market at draft time | None on the page (no AAV or ADP column) | Verified |
| Past years | Each season is a separate league id on Yahoo, so the user pastes one page per year. Whether a past-year page has the same layout is Assumed | |
| API | OAuth sign-in and a license (`docs/draft-tool/yahoo-app-request.md`): out of scope | |

Sample size from the Yahoo fixture (Verified, own script on the file): a 12-team $200 auction
has 159 skill sales, **13 to 15 per team** (13 for ten of the twelve). Position spend:
QB 4.6%, RB 44.8%, WR 44.3%, TE 6.3%. Average skill price by thirds of the nomination order:
$33.8, $8.2, $1.8, with 64 of 180 sales at $1 or $2. So raw price falls with nomination order
because stars go first; any early-versus-late measure must be against the market, not raw
price (metric M3).

## 2. How the paste import can read each format

The pipeline today: `AuctionPaste.parse(text, players, {budget})` in `app/draft/auction-paste.js`
(matches players with `app/v2/roster-paste.js`, returns `sales`, `kdef`, `unread`, `teams`,
`errors`) feeds `DraftTendencies.readPast` (`draft-tendencies.js:69`), which builds the saved
draft, and `normalizeDraft` (`:111`) validates what a link carries. The UI is `tendRead` in
`app/draft/draft-app.js:637`.

| Format | Extension | Where |
| --- | --- | --- |
| Yahoo paste | Already read. Add the leading pick number and the trailing team name to each sale: `close()` and the row regexes in `auction-paste.js` (the `TEAM_POS` and `COST` matches in `parse`). Additive fields (`pick`, `team`) keep the current contract and its tests | `auction-paste.js`, `readPast` |
| ESPN paste | Add a second row shape once a real paste exists. Keep the fail-closed rules (cost with no player, sold twice, ambiguous name). Keeper mark: extend the `KEEPER` regex after seeing the real mark | `auction-paste.js` |
| ESPN API (public leagues) | New `_loadEspnHistory(ref, seasons, fetch)` next to `_loadEspn` in `draft-league.js`, plus an adapter `fromEspnDraftDetail(json, members)` that returns the same `{sales, teams}` shape `parse` returns, so `readPast` needs one input type | `draft-league.js` |
| Sleeper API | New `_loadSleeperHistory(ref, depth, fetch)` that walks `previous_league_id`, plus `fromSleeperPicks(picks, draft, users)` returning the same shape. Match by name and position through `RP.buildIndex` (the matcher `parse` uses) unless a Sleeper-id crosswalk is found | `draft-league.js` |
| Platform detection of a results page | `_detectPlatform` (`draft-league.js:470`) detects settings pages. Add a results-page detector (`Pick / Player / Salary / Team`, `Nomination Order`) so the user does not name the platform | `auction-paste.js` or `draft-tendencies.js` |
| Saved shape | Change `normalizeDraft` and `readPast` to a v2 draft: `picks: [[pos, price, pickNo, mgr]]` plus `keepers`, `season`, `budget`, `settingsSig`. Accept the old per-position lists (links already exist) and convert on read. Links are size-limited: five drafts at about 160 picks need a compact encoding (measure first) | `draft-tendencies.js`, link code in `draft-core.js` |

Everything stays pure and client-side, as JEG-1667 wants ("use links ... avoid having to save
anything server side").

## 3. Tendency metrics

Notation: for a non-keeper skill sale *i* in past draft *y*: price `p_i`, position `pos_i`,
nomination index `t_i` (1..N), manager `m_i`. Budget scale `s_y = B_now / B_y`, where B is the
**auction budget after keepers** (see section 4). Market `M_i` is the market price at draft
time: best is AAV or ADP-implied dollars from that preseason; fallback is this year's market
at the same *player-rank* (keepers consume a rank slot, fixing gap 1). `L_i = ln(p_i s_y / M_i)`.
Use the log so +50% and -33% are symmetric; show it as a ratio.

**M1. Overpay versus market.** `ratio(g) = Σ p_i s_y / Σ M_i` over a group g, which is the
shipped definition (dollar-weighted, so one $60 sale outweighs a $2 sale). Add the robust
twin `exp(median L_i)`. Groups: position by rank band (shipped), and all skill. Report
both; flag when they disagree by more than 10 points (one outlier is driving it).
*Feeds JEG-1957:* yes, this is the `tendency(teamId, pos)` multiplier in
`opponentModel` willingness `min(maxBid, room x need x tend)`.

**M2. Position spending share.** `share_pos = Σ_{pos} p_i s_y / Σ_{skill} p_i s_y`. Compare with
the market's own share over the same ranks, `index_pos = share_pos / marketShare_pos`. Budget
neutral by construction, so it survives a changed budget, but **not** a changed roster shape
(superflex lifts QB). Fixture example: QB 4.6%, TE 6.3% of skill spend.
*Feeds JEG-1957:* yes, as the position tilt of `tend(teamId, pos)`: a room that underspends
on QB makes QB a Bid and Uncontested candidate. Also Scarcity (how many rivals chase a tier).

**M3. Early versus late inflation.** Bucket sales by nomination index into thirds (or by
cumulative share of money spent, which is robust to different pick counts). For each bucket
compute M1 **against the market inflated by the room's state at that moment**, i.e. realized
price over `M_i x inflationFactor_t`, where the factor is money left over value left. That is
what the engine's `inflation()` and the live `heat` already compute for the current draft, so
the past version replays the same function over the past sales. Report `lateMinusEarly =
ratio(last third) - ratio(first third)` and the share of sales at the minimum bid. Raw price
cannot be used (section 1.3: $33.8, $8.2, $1.8). Also useful: unspent money at the end, and
the maximum bid still available after round 8 (Assumed useful, cheap to compute from the
nomination table plus sales).
*Feeds JEG-1957:* yes, as the time dimension of the multiplier (rival willingness decays or
inflates with the room's money left) and for Endgame $1 plays in JEG-1676. Not `pushFloors`
directly.

**M4. Per-manager pattern stable across years.** Per manager and year, `ratio_m,y` (M1) and
`index_m,y,pos` (M2), keyed by a person id (section 4). Stability is the intra-class
correlation across the manager-years, `ICC = var_between / (var_between + var_within)`, or
for two years the rank correlation of managers' `ratio`. Use a manager's multiplier only
when the pool's ICC is clearly above 0; otherwise use the room's. Shrink each manager toward
the room: `mult_m = room + (raw_m - room) x n_m / (n_m + k)`, with k set by the spike below.
*Feeds JEG-1957:* yes, this is the only metric that makes `tend(teamId, pos)` differ by rival,
which changes who the second-highest willingness is and so the clearing price and the Drain
and Uncontested flags. A hook already accepts `(teamId, pos)`; today it returns the same
number for every rival (`hookFor`, `draft-tendencies.js:268`).

**Not recommended yet:** per-player over/underpay (one observation each), and per-manager
position-by-band cells (13 sales a year is too few).

**Snake leagues** (JEG-1667 asks for snake in Phase 2): price does not exist, so M1 becomes
*reach*, `reach_i = pick_no_i - ADPrank_i` at the time (positive = taken early), M2 becomes
the position share by round (QB round, TE round), M3 becomes the run rate (same position
twice in three picks). Same keying and shrinkage. Sleeper `is_keeper` and the `round` field
carry everything needed; ADP at draft time is the missing input.

## 4. Pitfalls

**Keepers.** Prices are contract costs, not market. (a) Exclude from M1 to M3. (b) They still
occupy a rank slot in the market comparison (gap 1 above) and remove cap: `B_y = budget - Σ
keeper cost`, which is also the denominator for M2 and the scaling in `s_y`. (c) A league's
keeper rule can change a manager's behavior (cheap keepers free money for the auction), which
is a real tendency, so count and cost of keepers per manager is a separate descriptor.
Yahoo's keeper mark is not in the fixture, Sleeper's `is_keeper` was `null` on a snake
draft, and ESPN's `keeper` is Documented only: confirm each on a real keeper draft. Fail
closed: a sale with a price far below its rank-implied market in a league that has keepers,
with no keeper mark, is listed as unread, not used.

**Changed league settings across years.** Compute a `settingsSig` per draft (teams, budget,
roster slots incl. FLEX and SUPERFLEX, scoring points per reception, TE premium, keeper rule,
min bid) and show differences before use. Ratios are budget-free, so a budget change alone is
fine. A change in team count, superflex, or PPR rules changes the player pool and the position
shares: use M1 with that year's market, drop M2 across the change, or load that year but
weight it lower (default: exclude, the user can include). Sleeper exposes `scoring_settings`
and `roster_positions` per league id; ESPN `mSettings` per season; Yahoo has nothing on the
results page, so the user states the year's format or reuses the settings paste.

**Manager turnover.** Key by a person id where one exists (Sleeper `user_id`, ESPN `memberId`).
Yahoo gives only a team name: match names across years by exact then fuzzy match, show the
mapping as "same manager?" yes/no, and treat a team name seen once as a new manager. A
manager who left makes their history stale for the person who took over the team, and
co-owners (Sleeper `co_owners`) blur it. Store a manager key, never a real name, in the link
(anonymous "Manager 1..N" labels in the UI unless the user types a name).

**Small samples.** Everything below is **Assumed** until the spike in section 5 measures it.
Take a log-price noise per sale of sd about 0.35 (the spread of price around market at fixed
rank; the board's own MAE of about $8-9 per player on a $200 budget points the same way).
- Room-level, one rank band: standard error of the band ratio is roughly `0.35 / sqrt(n)`.
  A band with 6 sales (QB/TE bands, RB/WR top band) has about +/-14%; with 24 sales about
  +/-7%. The shipped shrink `n/(n+4)` gives a 6-sale band 60% of its raw gap, which is
  aggressive for one draft. Suggested default: a single draft is a **hint** (shown, half
  weight), two drafts that agree in sign are a **signal**, three or more drafts are a
  **pattern**. The sign-agreement rule is the one in JEG-1668 O3 ("shrunk halfway to 1 unless
  two or more years agree").
- Per manager: 13 skill sales a year gives about +/-10% on the overall ratio and no usable
  position split. Two drafts is 26 sales (+/-7%) but a stability claim needs at least 3
  seasons: with 12 managers the standard error of a year-to-year correlation is about 0.3
  (`1/sqrt(n-2)`), so only a large persistence (r above about 0.5) is visible at two years.
  Default: use manager-level multipliers from 3 or more drafts, and shrink toward the room with
  `k` of roughly 20 sales (about one and a half seasons) until the spike sets it.
- The 2026 data already in the repo gives three leagues with full-season outcomes
  (Standard keeper n=188, Half PPR n=199, ESPN PPR n=182 per JEG-1667) and the USO fixture:
  enough to estimate the noise sd and the band sample sizes, not yet enough to test stability
  across years because each is one season.

## 5. Phased build proposal

Options (the ticket sizing follows `AGENTS.md`: one outcome, one code path, about a day).

### Option A (recommended): correct the room-level prior, then add people and APIs

| # | Ticket | Size | Tier and review | Depends on |
| --- | --- | --- | --- | --- |
| A1 | Noise spike: from the 2026 leagues, estimate per-sale log-price sd by band, sales per band, and how often one draft's ratio sign matches the realized next-season ratio where two drafts exist. Output the sample-size defaults for section 4. Doc only | S | T1 (methodology), high-risk | none |
| A2 | Fix keeper rank alignment and budget-after-keepers in `prior`; add a test that fails without it (a league whose top three RBs were keepers). Saved draft v2 reads old links. Adds `pick` and `team` to `auction-paste.js` output (additive) | M | T2, high-risk (changes a number the rival model reads) | none |
| A3 | Metrics M2 and M3 at room level, shown in Setup section 5 (no engine change) | M | T2, standard | A2 |
| A4 | Sleeper multi-year loader: walk `previous_league_id`, picks to the v2 draft, settings signature. Needs one real Sleeper auction fixture | M | T2, standard | A2, fixture |
| A5 | Manager identity and mapping UI: person keys (Sleeper, ESPN), Yahoo name matching with confirmation, anonymous labels, M4 with shrinkage | M | T1 for the math, T2 for the UI, high-risk | A1, A2, A4 |
| A6 | Feed `tend(teamId, pos)` per rival into `opponentModel` and `pushFloors` behind the Phase 2 flag; board numbers keep a before/after table; sale recompute stays under 200 ms | M | T1, high-risk | A5, JEG-1957 merged |
| A7 | ESPN: public-league `mDraftDetail` loader and one real ESPN auction paste fixture and parser | M | T2, standard | A2, fixture |
| A8 | Snake: reach metric and run rate from `pick_no` and ADP | M | T2, standard | JEG-1676 snake mode, an ADP-at-time source |

Order: A1 and A2 first (in parallel, no shared files except `draft-tendencies.js`: run A2 first
if one agent), then A3 and A4, then A5, then A6. A7 and A8 any time after A2. No Supabase change
is needed; everything is client-side and in the link.

### Option B: paste only, no API loaders

A1, A2, A3, plus Yahoo and ESPN paste parsers. Skips A4 and A7. Smaller, but Sleeper has no
paste that parses (Assumed) and each year needs a manual paste, so the multi-year goal
("multiple prior years") costs the user the most work here. Per-manager data is thinner too
(Yahoo has team names only).

### Option C: Sleeper API only, room level

A2, A4, A3. No per-manager model, no ESPN or Yahoo changes. About half of A. It serves
only Sleeper leagues and never feeds a per-rival multiplier, so JEG-1957 keeps the single
room-level number it has today.

Recommendation: **A**, shipping in three steps. Phase 1 = A1 + A2 + A3 (fixes the biased
prior, no new data source, unblocks everything). Phase 2 = A4 + A5 (the multi-year,
per-manager value Jeremy described). Phase 3 = A6 (after JEG-1957 is merged), then A7 and A8.
If only one ticket is funded now, fund **A2**: it corrects a bias in a number that already
exists.

## 6. Open items for Jeremy

1. One real ESPN auction Draft Recap paste (and a keeper one if any league has keepers), and
   one Sleeper auction league id that is public. Without them A4 and A7 cannot be tested on
   real data (the doc's Sleeper and ESPN auction fields are Documented only).
2. Whether past drafts should be loadable by league id (needs A4/A7 API paths) or only by
   paste (Option B). Recommendation: id for Sleeper and public ESPN leagues, paste for Yahoo
   and private ESPN.
