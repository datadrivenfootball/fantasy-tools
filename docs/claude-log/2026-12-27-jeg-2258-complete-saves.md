## 2026-12-27 - A half-written FantasyCalc save no longer counts as the newest (JEG-2258)

### It happened, and it reached the site
- **2026-12-24, 03:18 UTC:** the save's first request (500 rows) landed and the second failed (`SSLV3_ALERT_BAD_RECORD_MAC`, runner log
  `20261224T000322Z-85833-fantasycalc-weekly-save.yml.log`). The job exited 1 and the 500 rows stayed as `fcwk16_2026-12-24t0318_v1`.
- **The 04:36 rebuild took it as the newest save** and promoted it ("promoted 3/3", import health passed). The full-PPR 1-QB list went from 189
  players to 124 and its superflex list from 189 to none; 65 players (A.J. Brown, Lamar Jackson, Matthew Stafford and others) dropped out and
  the other 124 moved a little (Kenneth Walker 43.50 to 42.52). Standard and half PPR kept 188 each.
- **The fidelity pulse caught it and put a red hold on FantasyCalc** (163 of FantasyCalc's players not stored). A red hold hides a source, so readers
  did not see the short list: FantasyCalc, the only current trade chart that week, was gone from the site (current charts 1 to 0).
- **Live from about 05:08 to 09:22 UTC** (deploys of `059f89ac8` and `b66f1c751`), until the 08:29 save was built and deployed.
- **Three rebuilds in between failed** (06:22, 07:27, 08:09) on `test_week_history`, with all seven sources held. The amber part of that was
  JEG-2140, fixed the same night.
- **2026-12-11, 14:06 UTC:** a second save died the same way (1,000 rows, full-PPR superflex 50 of 190). The 15:06 save replaced it before a build.
- That is 2 of the season's 306 FantasyCalc saves. In all the others the lists of a save are within 3 rows of each other.

A read during a normal save (3 to 5 seconds, three transactions) sees the same thing. Replayed with the real saver and importer over storage in
memory: of the 286 ways the three requests can fall between the importer's seven, 186 gave part of a save.

### The fix
- **The saver ends the `bake_id` with its number of 1-QB rows** (`fcwk17_..._v1_n565`) and posts the superflex rows first, so that all 1-QB rows
  being there means the whole save is.
- **Readers skip a save that holds fewer:** `_select_latest_bake` (the import and import health), the fidelity pulse and week history. They use
  the newest whole save. If a week has no whole save, the import stops and the chain keeps FantasyCalc's last section.
- **Why a count and not a rule about list sizes:** a rule needs a tolerance, so it would refuse a good save with uneven lists one day and accept a
  save that is a few players short. With the count a save of any size or shape is used as soon as it is whole. The 150-row floor stays in the
  puller and plays no part here.
- **Why not one request for all rows:** a read of several pages can still straddle it.
- No table, workflow or edge function changes. Ids without a count are trusted as before.

### Other savers (not changed)
| Saver | Requests | Half-written |
|---|---|---|
| USA Today, FantasyPros | 2 | The same exposure. No dead save this season; both stopped in week 12. One line each would add the count |
| CBS trade chart | 1 (about 440 rows) | No, until it passes 500 rows |
| CBS rest of season | 1 (about 365 rows), then a delete | A dropped player can stay for a moment; nobody goes missing |
| Razzball | 2 (about 650 rows) | The newest pull can be short. Missing players keep their last number for 3 days (JEG-2174), so old numbers, not gaps |
| ESPN | 2 (644 rows, in place) | New and old numbers mixed; nobody goes missing. The CSV check compares numbers with the table (JEG-2145) |

### What a later session needs
- **`check_source_vintage.py` has its own `_select_latest_bake`.** It only reads the week from it, so it was left alone.
- **A failed save is not retried at once:** on 2026-12-24 the next try came five hours later. That now means an older chart, not a broken one.
- **A save the saver itself rejects** (its count after writing is short) is now skipped too. Before, readers used it.

### Week 17
Only which FantasyCalc save the Market column and the superflex values read, and the saved weeks. DDF Value rests on the kept projections, and one
current chart is not enough to change that, whichever save is read.

### Verified (check named)
- **`test_jeg2258_complete_saves`** (9 tests, real saver and readers): at every overlap, with pages of 300 and 1,000 rows, the import takes the whole
  new save or the whole one before. After 0, 1, 2 or 3 requests all four readers agree. Saves of 1 to 250 players a list are used once whole.
- **11 planted faults are all caught,** among them the ticket's three: the week cap and the variant filter dropped from the import's request, and
  `_get_supabase_page` (vintage check) or the import's own read swallowing an error.
- **No value changes on whole saves:** main and this branch give the same import snapshot, manifest, health rows, pulse saves and week history
  (sha256) over today's published FantasyCalc values and today's last two save ids. With counted ids only the id's text differs.
- **No stored id ends in `_n<number>`** (SELECT over all 411,819 rows of both tables), so the rule is off until the first new save.
- **55 test files that use this code,** one by one: 54 pass. `test_nfl_universe.test_universe_count_is_reported` fails the same on main.
- **On main's code the new file fails** (run in a separate checkout), so it reproduces the bug.

### Claimed, not confirmed
- The count on a real save: no save has run with this code.
- "DDF Value does not move" in Week 17 is from reading the code, not from a build.
- The full gate was not run.
