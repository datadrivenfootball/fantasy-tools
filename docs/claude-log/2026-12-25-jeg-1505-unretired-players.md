## 2026-12-25 - Players who may come back are in players.json (JEG-1505, step 2)

Contract: measure who the bake leaves out and which rule finds "unretired" players, then build it with no value change.

**Two findings that change the question**

- Nobody has been dropped for old news since 12 October. The 90-day rule decides who enters and who has a status; after
  that the comparison fixture's `player_keys` carries every row to the next bake. The only three to leave were duplicates
  merged on 29 October. A test now pins this.
- So the gap is players who had no news in the 90 days before October and are on no club. Sleeper lists 4,044 at QB, RB,
  WR and TE; 2,873 of them are not held (1,287 WR, 676 RB, 591 TE, 319 QB) and 2,078 of those have no game since 2015.

| Not held, by last Sleeper news | Flagged active | Flagged inactive |
| --- | --- | --- |
| Up to 1 year | 1 | 6 |
| 1 to 2 years | 214 | 1 |
| 2 to 3 years | 237 | 2 |
| Over 3 years | 1,045 | 383 |
| None | 395 | 589 |

Sleeper's flag does not mean unretired: Tom Brady, Rob Gronkowski and Drew Brees are flagged active.

**Rules compared.** "Came back" is a player with a game in 2024, 2025 or 2026 after more than a year without one: 145, from
the weekly points files. It includes long injuries, which those files cannot tell from being unsigned. For a news rule
the days between the two games stand in for the age of his news, because old news dates are not kept.

| Rule | Adds now | Needs a new players-table row | Came back: caught | Missed |
| --- | --- | --- | --- | --- |
| News in 90 days (today) | 0 | 0 | 0 of 145 | all |
| News in 2 years | 174 | 40 | 108 | 37: Rivers, Matthews, Carlson, Dorsett, Ahmed, Keenum, ... |
| News in 3 years | 332 | 118 | 140 | 5: Philip Rivers 2025, Jordan Matthews 2024, Stephen Carlson 2026, Anthony Miller 2024, Jermar Jefferson 2024 |
| Game in the last 3 seasons | 49 | 0 | 121 | 24: Rivers, Matthews, Carlson, Keenum, Hines, Tim Patrick, Dorsett, ... |
| **Game in the last 4 seasons** | **88** | 32 | **142** | 3: Rivers, Matthews, Carlson |
| Sleeper's active flag | 337 | 1,551 | not testable | |

Brandon Aiyuk (last game 2024) passes the four-season rule and the 3-year news rule even with no club and no news since then.
Separately, 9 players signed since 9 October had been outside the 90-day window. Eight were already held; Patrick Murtagh
(news 452 days old, never played) was not and came in with his signing.

**Built: a game in the last four seasons.** It catches the most returning players with a quarter of the rows of the 3-year
news rule, it is a fact joined on ids, and it does not bring back players who are long gone (Jeremy, 2026-10-09, wanted
names like Antonio Brown and T.Y. Hilton out of search; both were already held and stay).

**Still missed**

- 32 players with a game in 2023 or later and no players-table row (Julio Jones, Ryan Tannehill, Michael Thomas, Leonard
  Fournette). A row is a Supabase insert, so none was made. `sync_sleeper_players.py` adds a player at the first Tuesday
  or Thursday run after he signs.
- 9 Sleeper does not list at these positions, mostly fullbacks (C.J. Ham, Jakob Johnson, Giovanni Ricci).
- A return after four or more seasons, and players who have never played: both come in when they sign.
- Retirement itself: no source we hold records it, so Amari Cooper comes in too.

**Values.** Real bake, offline, same inputs before and after: 1,165 rows to 1,253, none lost, none of the 1,165 changed. The 88
have no number, team or status. The built sites differ only in the players data, 88 names in the comparison
fixture, hashes and times: `consolidated-values.json` (every source, every format) and all 1,728 answers tables are equal.
The page engine gives the same 761 rows at 24 settings (3 scorings, 4 league sizes, superflex on and off).

**Names.** No new player has the full name of another held player. No full-name form is ambiguous before or after. Of 1,555
source spellings, 79 now find a player where they found nobody, and none finds a different one. Seven share an initial and
surname with a held player: J.J. Taylor, John Ross, John Kelly, Tony Jones, Mike Williams, Jermaine Jackson, Malik Taylor. The league
paste reads priced players only, so nothing changes there today; JEG-2216 should know about them.

**Size.** `players.json` 1.46 to 1.52 MB (gzip 83.5 to 85.1 KB). `values.html` 1.25 to 1.29 MB (gzip 123.4 to 125.1 KB).
