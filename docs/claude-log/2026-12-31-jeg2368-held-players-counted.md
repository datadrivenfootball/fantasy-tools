## 2026-12-31 - JEG-2368: players our own rule leaves off the chart are not a scrape loss

At 12:40 PM CT the fidelity pulse held Razzball red ("chart WR 255->229") and DDF Value dropped it for everyone, hours
before the Week 17 final values. Every one of Razzball's 1,821 stored values matched its site. The 60% hold had left 19
receivers off the chart, and the count check read them as lost.

- `stage_scrape_validity` takes stage 2's `dropped_by_rule` and counts those players as on the chart while the save still
  lists them. `signals.held_off_counted` records how many.
- Unchanged: the 5% and 10% lines, the stored side, and players missing for any other reason (stage 2 is red for those).
- Published charts pass nothing, so they are checked as before.
- Test: `test_jeg2368_held_players_counted` replays the real counts (229 of 255) and is red without the held list.
