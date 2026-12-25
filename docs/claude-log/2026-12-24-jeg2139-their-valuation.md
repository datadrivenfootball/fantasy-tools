## 2026-12-24 - "Their valuation" starts on DDF Value while the analyst charts are late (JEG-2139)

Contract: Jeremy, 2026-12-24, "B": start on DDF Value below two current analyst charts, say so in one line, go back by
itself at two, keep the reader's own choice. Build a Trade and Trade & Waiver Recommendations, private build only.

### What changed
- `DDF.league.theirStart()` (`ddf-league.js`) is the one definition: the start and the line. Both pages read it on every
  render or run. `DDF.league.theirPick()` keeps the reader's pick on the history entry, so a reload keeps it.
- The recommendations page saves and links (`tv=`) "Their valuation" only when the reader picked it.
- A valuation with no values this week judges nothing on either side: "CBS Sports is not available ...". Before, its blanks
  counted as 0: on Build ✓ and ✕ rows, on the recommendations page every offer "Partner neutral".
- Wording (option A, chosen by the coordinating session, 2026-12-24): on the recommendations page an analyst chart with no
  current week "has no values for this week", late or finished. "On hold" stays for a real hold: the engine holds the week
  the chart serves, or its new week arrived and a chain stage held it. The chain also records "nothing newer published" as a
  hold (stage `promote`, codes STALE_VINTAGE and MISSED_WINDOW), so `held` alone cannot tell the two apart;
  `newWeekHeld` in `DDF.freshness.summarize` (`site.js`) does.

### Verified (check named)
- `tests.test_jeg2139_their_valuation_render` (7 tests, 0 to 3 current charts, 1280 and 375 px): passes, and all 7 fail with
  the six page files from e67c9572a.
- Seeded 12-team PPR league, data of 2026-12-24 (only FantasyCalc current), 1,159 offers in the search: Analyst charts judged 0;
  DDF Value judged 1,159, the other team's total rises in 161, and 140 pass every Natural rule except "at least 2 public
  charts". Natural fits: 0 on every one of the ten valuations, because only one public chart publishes.
- Two or three current charts (staged, same league), pages before and after: the recommendations page's offers, cards and
  text, and Build a Trade's text for its first offer, are identical (3 Natural fits both ways).
- 52 test modules that read these pages, on the gate's data snapshot: 51 pass. `test_team_partners_estimates` fails the same
  way with the old files ("no estimated player in the engine rows"). `test_find_held_chart` skips there: the snapshot week
  has fewer than two analyst charts.
- Public build, cell ppr-12-sf0-q1w2f1-b7: output byte-identical before and after. Market Consensus had values for 558 of
  761 players and judged all 22 offer groups by default, so the public pages do not have this gap.
- Wording: `test_find_says_why_the_analyst_charts_are_out` (missing week, real hold, both, one chart) passes; its real-hold half
  failed on a build that did not read the status file. `test_find_held_chart` passes 3 of 3 on the data of b6a9e6470 (Week 11,
  all three charts current). The public one-cell build is byte-identical before and after the wording change too.

### Claimed, not confirmed
- A real week with two or three current analyst charts: only staged in the test.
- Team assessment sizes its best trade with "Their valuation" fixed on the Analyst charts (`ddf-opportunity.js`
  `computeTeam`), so no trade is counted there while they are late. Read from the code, not changed here.
