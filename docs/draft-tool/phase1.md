# Draft tool Phase 1: the page (JEG-1667; tickets JEG-1672, 1673, 1674, 1671)

Auction mode, V1. Published at `/draft/`, linked from no page and noindex
(Jeremy, 2026-12-04: "Publish, but unlinked"; it was held from the site
since 2026-11-16). `make sync` builds `dist/draft/` with
`pipelines/build_draft_page.py`. Built
2026-11-28 on the Phase 0 engine; no engine math is edited. All test data is
2026 data.

| File | What it is |
| --- | --- |
| `app/draft/index.html`, `draft.css`, `draft-app.js` | The page: Board (home), Values, My roster, Setup; keyboard; link save. Tokens are the live site's (`app/next/styles.css`) |
| `app/draft/draft-core.js` | Pure: prices through the engine, tiers, team money and open slots from the sales, the board, tier cliffs, roster summary, link codec |
| `app/draft/draft-data.js` | Reads the public Supabase tables with the publishable key and assembles one bundle; the stale rule |
| `app/draft/draft-league.js` | League by ID or link (Sleeper public API, ESPN public league endpoint), settings-page paste, rosters-page paste through the live readers; settings provenance; TE premium import |
| `app/draft/draft-teams.js` | Pure: reads a pasted teams or managers page, puts it on the league, finds a team by either name (Teams, below) |
| `app/draft/draft-account.js`, `draft-leagues.js` | Sign-in and saved leagues: the requests, and the card on Setup ([saved-leagues.md](saved-leagues.md)) |
| `app/draft/draft-tendencies.js` | League tendencies from past auction pastes: room heat by position and rank band, fading toward current sales at n/(n+3) |
| `tools/draft_bundle.mjs`, `tools/draft_preview_build.mjs` | The bundle as a file; the one-file review preview (outputs hold third-party numbers, kept out of the repo) |
| `tests/test_draft_core.py`, `test_draft_league.py`, `test_draft_app_render.py` | Gates below |

## Data

The page reads, client side and read only: `draft_pulls`,
`draft_market_latest`, `draft_projections_latest`,
`draft_vegas_lines` (latest pasted snapshot; while it is empty,
`vegas_season_totals`). League math runs in the browser.

- Prices are exactly `tools/draft_backtest.mjs` `buildPrices`'s, player for
  player (Jeremy, 2026-11-30: "Keep, fix doc + backtest"): ours from
  `ddfDraftValues`, market = FantasyPros consensus rank on ESPN's dollar
  curve, platform = ESPN's published values, each rescaled to the league.
  The player set includes market-only players (an ECR or ESPN row with no
  projection); their ours is their market price (source fallback). The
  backtest joins its inputs with this page's `DraftData.assemble` and mirrors
  `DraftCore.buildModel`; `tests/test_draft_engine.py` `BoardEqualsBacktest`
  pins the two equal in Half, PPR, Standard + superflex and unequal budgets.
  The FantasyPros format follows the league's reception points (PPR from
  0.75, Half from 0.25); ESPN publishes Standard and PPR only.
- Unequal budgets: the engine prices the league at the room's mean budget, so
  prices add up to the money actually in the room.
- Two books' lines for the same player and market are averaged (both are
  Vegas; no source is mixed). The backtest does the same since 2026-11-30
  (before, it took whichever row came last).
- Projection names come from `public.draft_projections_latest` (Jeremy,
  2026-11-28: "a public Supabase view with names"; migration
  `supabase/migrations/draft_projections_latest_20261128.sql`): the latest
  projection snapshot joined to the player's name. The view runs with its
  owner's rights because `public.players` is not public; it shows the name
  only. A row with no name falls back to a player table when one is passed,
  else to the one market-only player of the same position and team, else it
  is left out and counted.
- Stale: the warning shows when the oldest of the sources' latest ok pulls is
  more than 25 hours old (a day, plus an hour for the daily job). January to
  May, when the pull is weekly, the limit is 8 days (JEG-2247).
- One season: the board uses the newest season that both FantasyPros and ESPN
  have pulled. Until both have moved to a new season it stays on the old one,
  and average draft position from another season is left out (JEG-2247).

## Board

Each row leads with walk-away, then push floor B and the buy limit as their
own numbers, straight from `DraftEngine.board`. Personal inflation is the
default; the room rate is shown beside it and a toggle switches. Max bid per
team, tier cliffs and the last sales sit beside the list.

- Slots: a team's players fill their own position's slots best first (by our
  pre-draft price), then the flex slots, then the bench. Who starts is the
  exact best lineup (`DraftEngine.fillLineup`; see "More league settings").
- Tiers are bands of our pre-draft prices: a tier holds every player at the
  position within the larger of $3 and 20% of its best player. A cliff is the
  count left in the best remaining tier and the dollar drop to the next.
- A sale recomputes and redraws in about 6 ms on 2026 data (1,035 players).
- Sale refusal: `checkSale` (pure function in `draft-core.js`) blocks a sale
  when the price exceeds the buyer's max bid or when the buyer has no open slot
  for him (`C.hasSpot`: own slot, a flex slot that takes him, one that opens
  when a starter moves over, or bench). The board shows the reason in plain words. A deliberate
  override is recorded with `override: true` in the state and shown in the
  sales list; it survives the link round trip.

Keys: arrows move, `/` searches, digits type the bid, `W` bid walk-away, `P`
bid push floor, `M` my buy, `S` then the buyer's letter for a sale, `U` undo,
`B` `V` `R` `L` switch screens, `?` help. On a phone each is one tap.

On refusal: the reason appears below the buyer grid. Press the same team letter
again (or `O`) to override and record the sale anyway; `Esc` cancels.

## Link

`#s=<token>+<check>`, the LINK-FORMAT.md wrapper and check. Payload byte 0 is
format version 2, kind 1 (a draft state), then deflate-raw of the JSON state:
league, budgets, my team, every sale, overrides and the inflation choice. The
trade site's decoders refuse any version but 1, so a draft link fails closed
there, and this page refuses a version 1 token. The address bar is rewritten
after every change and the last link is kept on the device, so a reload mid
draft loses nothing. Nothing the user enters is sent to a server.

## JEG-1838 ports (PR 2199, merged 2026-12-14, squash 2a6659271)

### Settings provenance labels

Every setting read from a paste or import is tagged with its source:
`imported` (found and in-range), `assumed` (inferred by the reader, e.g. ESPN
fills zeros for omitted stats), `default` (fell back to the tool's default),
or `edited` (changed by the user after import). Tags survive normalization and
the link round-trip. The Setup screen shows the label beside each setting.
Values now sits under Setup with an explanation of how each source feeds the
price.

- `draft-league.js`: `league.provenance` keyed by canonical field names
  (`slot.<k>`, `scoring.<k>`, `name`, `teams`, `budget`, `minBid`).
- `draft-core.js` `normalizeLeague`: only canonical keys with known tags are
  kept; legacy state without provenance is preserved.
- `draft-app.js` `editLeague`: marks changed fields `edited` after each
  user edit.

### 2-point conversion guard

A 2-point row on one line fills the 2-point field (JEG-2305, below). Any other
Yahoo and Sleeper paste line with a 2-point conversion label is
listed as read but not applied. The guard is `_unappliedPasteSetting`, which
runs a regex `/\b(?:2|two)[ -]?(?:pt|point)s?\b/i` against the label text
(trailing point values stripped): it catches labels such as `2 Pt`,
`2-Pt`, `2 Point`, `two-point`, and `2pts`. Non-ASCII hyphens and alternate labels `2PC`/`2XP` are not matched by the
guard. On Yahoo, an unrecognized offense line that ends in a value falls
through to the offense catch-all and is listed as read but not applied. On
Sleeper, there is no such fallthrough, so those lines are dropped without
being listed (JEG-1962, PR 2647).

### TE premium

The engine prices TE projected receptions × `bonus_rec_te` and adds that to
TE points before the value build; zero or absent changes nothing. TEs with no
projected or prop receptions are tagged `no-rec`. Market-priced TEs are
listed in `tePremiumMissed` and tagged on the board. A premium outside
-10..10 is listed as read but not applied; values that round to zero import
nothing. `TE Premium (PPR)` rows (ambiguous total vs bonus) are skipped.
Import sources: Sleeper `bonus_rec_te` key, ESPN stat 53 slot-6 override
(TE rate less base rate), Yahoo/Sleeper paste TE premium reception rows.

### Teams and managers (JEG-2305)

Setup has a second paste beside the settings one: the page that lists every team. `DraftTeams.read()` takes tables, a team
and its manager on alternate lines, and plain lists. Emails are dropped before anything is kept, and the box is emptied once
its page is read. The page shows what it read, with Undo.

- **Wrong number of teams:** nothing changes, and the message says how many were found.
- **Twice as many bare names as teams:** it asks whether every second line is a manager, and which
  comes first. It pairs them without asking only when the page shows it: both headings, an email or
  code for each team, or our own team names on the same lines.
- **Teams already in use** (players, keepers, a changed budget, a set draft order): `place()` matches by team name, then
  manager, then either against the other, and one team left over takes the one place left. If a team in use is still
  unmatched, nothing changes and the message names it. Unused leagues are filled in page order.
- **Show teams as** (Jeremy, 2026-12-29): Team name – Manager, Manager – Team name, Team name only, Manager only. Team name
  only until one is chosen. `C.teamLabel(league, i)` is the one place that decides; screens never read `team.name` to show
  it. No manager shows the team name. Two teams that would read the same show both names. "You" stays "You".
- **Typing a team:** `DraftTeams.find()` takes either name, or both, whatever is showing. A whole name two teams have is
  refused with the reason; choosing from the list still works.
- **Saved:** `league.teams[i].manager` and `league.teamsAs`, both left out when empty, so older links open unchanged.
  Reading the settings again keeps managers by team name.

Which page layouts are real: ESPN's settings page (its "Opposing Teams" menu names every manager but ours) and Yahoo's
auction results (team names only). No managers, members or standings page from any site has been seen, so those layouts are
written from what the pages are known to list. A list of bare names
can't show whether it is 8 teams or 4 teams with their managers, so it is read as whichever fits the league; check the list shown.

Tests: `tests/test_draft_teams_paste.py` (shard 4).

### More league settings (JEG-2305)

Setup's settings are in the groups Jeremy approved (mockup 17). A league keeps each of these only when it has it, so a
league with none has the same prices, link and saved state as before.

| Setting | Key | What it does |
| --- | --- | --- |
| Flex: RB, WR and Flex: WR, TE | `slots.RBWR`, `slots.WRTE` | Starting slots everywhere: lineups, values, needs, max bids, snake, `tools/draft_sim.mjs` |
| IR | `slots.IR` | Shown. Not in `C.SLOT_KEYS`, so never a spot to draft and no money held back |
| Carry | `scoring.rush_att` | Priced, from the projection (also for players priced from Vegas lines: books post no carries) |
| First downs, 300-yard passing, 100-yard rushing and receiving games, 2-point play | `scoring.pass_fd`, `rush_fd`, `rec_fd`, `pass_300`, `rush_100`, `rec_100`, `two_pt` | Saved and marked "not in our values yet". They change no number: we load no projection of them |

- **Read slots as `slots[k] || 0`:** the new keys can be missing.
- **Carries need `rush_att` in `draft_projections_latest`:** the migration is at
  `supabase/migrations/draft_projections_carries_20261230.sql`, approved by Jeremy and applied 2027-01-01 (JEG-2329). The page reads every column the view has. Setup names the positions with none (tight ends), and Values marks any other player without them.
- **Yards per point** is how Setup shows `pass_yds`, `rush_yds` and `rec_yds`; the league still keeps points per yard.
- **Real ESPN pages (2027-01-01):** in a narrow window the settings page hides its scoring headings, so each row's code
  says where it belongs. The members page puts every cell on its own line, and its codes are not always capitals, so a code is known by its place under ABBRV.
- **2-point play is one field.** A platform that scores the passer, runner and receiver differently has its rows listed
  instead. Thresholds with no field (400 and 200 yards) are listed too.
- **By link, managers come along:** Sleeper's `display_name`, ESPN's `members` (first and last name, else display name).
  Emails are dropped.

Where each importer code comes from:

| Site | Seen in a real league or page | Not seen in one |
| --- | --- | --- |
| Sleeper link | all ten scoring keys, `reserve_slots` | `WRRB_FLEX` (RB/WR) and `REC_FLEX` (WR/TE), known only from other projects; `WRTE_FLEX`; `RBTE_FLEX`, which has no slot here and counts as FLEX with a note |
| ESPN link | slots 3, 5, 21; `members` | stats 23, 211 to 213, 17, 37, 56, 19, 26, 44, 62: from the espn-api project |
| ESPN page | RB/WR, WR/TE, IR, 2PC, 2PR, 2PRE | RA, PFD, RFD, REFD, P300, RY100, REY100: espn-api's names |
| Yahoo page | the scoring rows and "5 points at 300 yards"; IR | W/R and W/T, from Yahoo's help page |
| Sleeper page | nothing: the paste is a reconstruction | flex names as in the link; scoring rows are read with Yahoo's labels |

A rosters page still counts every flex as FLEX: the site's reader does not tell them apart.

Tests: `tests/test_draft_league_settings.py` (shard 4).

### Keepers (JEG-2296)

The Keepers card on auction Setup (`draft-keepers.js`) takes a player, a team and a price, one at a time or pasted as
"player, team, price" lines. A line that can't be read stays in the box with the reason; nothing is guessed. A keeper is a sale
with the keeper mark (flag 2, or 3 when over the limit), so the money, roster spots, link and Drafted already know him. Limits, the
delete popup and the team list come from `draft-drafted.js`, so both screens refuse the same things.

Undo and "Clear all sales" leave keepers alone; each goes with its own ×. Keeper prices are typed, never calculated
(Jeremy, 2026-12-29). In a snake draft the same card takes a round instead: [snake.md](snake.md), "Keepers".

Tests: `tests/test_draft_keepers.py`, `tests/test_draft_snake_keepers.py` (shard 4).

### Rosters (JEG-2289)

`draft-rosters.js` draws every team: a sortable table with our team on top, and a card per team whose total is the table's
row. `measure()` makes both. In an auction, value gained is a player's pre-draft value minus the price paid; in a snake
draft it is his value minus what his pick is worth, and Total value takes the place of Left and Can bid
([snake.md](snake.md), "Rosters"). The auction's My roster is drawn here too; a snake draft has its own.

Tests: `tests/test_draft_rosters.py`, `tests/test_draft_snake_rosters.py` (shard 4).

### League tendencies

Past auction pastes (Yahoo, ESPN, Sleeper result pages) set a starting room
heat by position and rank band, following prototype v16. Heat fades toward
this draft's actual sales at n/(n+3) where n is the number of sales so far.
Fed to the opponent model through `tendency(teamId, pos)` in
`draft-tendencies.js`. Setup section 5 shows the loaded history; a board
card note appears when tendencies are active. No paste leaves state, the link,
and the board byte-identical to a session with no history.

History is kept when a league is re-read; every past sale counts for the
settled rule; past prices are checked against the richest team's budget.

**Position money share (JEG-2239):** Setup section 6 shows a compact `#tend-share`
table (Position / Room / Market / Gap in pp) under the drafts chips, using
`positionShare(pr, drafts)` from `draft-tendencies.js`. With two or more drafts
each position row also shows per-draft room shares in a small muted style.
Display only; heat, hookFor, prior factors and board numbers are unaffected.

### Stale-banner fix (390px)

`.warn` set `font-size: 13px`, which overrode `.tag`'s `11px` for
`.tag.warn` elements, pushing the stale banner 14px past the viewport on
narrow screens. Fixed by adding `.tag.warn { font-size: 11px }` after
`.warn` in `draft.css`. Regression: `test_draft_app_render` at 390px.

## Gates

| Gate | Test |
| --- | --- |
| Full 12-team mock auction from the keyboard | `test_draft_app_render.test_full_12_team_auction_from_the_keyboard` (180 sales) |
| Recompute under 200 ms | same test (every sale timed by the page) and `test_draft_core.BoardSpeed` |
| League-ID import, Sleeper and ESPN | `test_draft_league` (Sleeper: real API responses, names replaced; ESPN: reconstructed from the documented response shape, since no public ESPN league answered) |
| Paste fallback | `test_draft_league.RealSettingsPages`: the real Yahoo and ESPN settings pages (Jeremy's pastes, 2026-11-28) read exactly. Sleeper's web pages need a sign-in, so its settings paste stays a reconstruction; Sleeper is read by ID from the public API. Rosters pages use the live site's page fixtures |
| Mid-draft link reopens deep-equal | `test_draft_core.LinkRoundTrip`, `test_draft_app_render.test_mid_draft_link_reopens_identical` |
| Stale warning | `test_draft_core.Staleness`, `test_draft_app_render.test_stale_warning` |
| Worked example to the dollar | `test_draft_core.WorkedExample` (from a draft state), `test_draft_app_render.test_worked_example_on_the_board_to_the_dollar` (the drawn cells) |
| Provenance labels round-trip | `tests/test_draft_provenance.js`, `test_draft_provenance_labels.js` (Node) |
| TE premium import and pricing | `tests/test_draft_te_premium.py` |
| League tendencies and render | `tests/test_draft_tendencies.py`, `test_draft_tendencies_render.py` |
| Values flow source-to-price | `tests/test_draft_values_flow.js` (Node) |
| 390px stale-banner overflow | `test_draft_app_render` at 390px viewport |
| Receptions -.25 pts import | `test_draft_league` (JEG-1838 regression) |

## Not done, known limits

- Sleeper's settings-page paste is tested on a reconstruction only (its web
  pages need a sign-in); the Yahoo and ESPN readers are tested on real pages.
- The ESPN league endpoint is tested against a reconstructed response only.
- Platform prices are ESPN's for every league; Yahoo and Sleeper draft-room
  values are not loaded.
- TE premium and points per carry are priced. First downs, yardage-game
  bonuses and 2-point plays are saved but not priced (JEG-2305); anything else
  is read, listed, and not applied.
- Market and platform prices come from standard leagues: they know nothing of
  points per carry, RB/WR or WR/TE slots.
- A Sleeper league's team count is its roster count (`total_rosters`), not
  its members; unclaimed rosters import as "Team N". A paste with no team
  count lists "teams (assumed 12)" as not found.
- Pasting draft results into the board, snake mode, nominations and the
  opponent model are later phases.
- Superflex and two-QB leagues get one-QB market and platform prices. Ours
  prices the extra QB spot; market and platform do not. FantasyPros ranks and,
  from 2026, ESPN dollars do exist for superflex, but the pull doesn't keep them
  (JEG-2394, `learnings/2027-01-01-jeg-2394-two-qb-should-sell.md`).
- A projection row with no name is matched to a player by inference (the one
  market-only player of the same position and team). Sources join on name
  and position, so one player can show twice (a projected row and a
  market-only row) if his name or position differs between sources.
- Non-ASCII hyphen `(2-Pt)` and alternate 2-point labels `2PC`/`2XP` are
  silently dropped by the Yahoo/Sleeper guard rather than listed as
  unrecognized (JEG-1962).
- The ESPN parser has no 2-point conversion guard; `-.25 pts` / `0.5 points`
  suffixed rows are not yet filtered (JEG-1962).
- `_unappliedPasteSetting` matches `bonus|return|touchback` anywhere in a
  line, which may suppress valid rows; scope to field-name position
  (JEG-1962).
