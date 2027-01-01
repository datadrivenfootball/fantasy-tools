# 2026-12-24: a data update no longer sets off a false Razzball alarm (JEG-2150)

- The 12:02 UTC fidelity pulse found Mason Rudolph and Jake Ferguson "not on the chart" and red-held Razzball, so DDF
  Value was published without it for every player. All 1,572 numbers matched.
- Cause: the missed-games guard's hold list came from `main`'s `players.json` (12:01 update), but the live chart was
  built at 11:12. CBS had dropped both players in between, so nothing held them any more.
- `stage_projection_chart` now also runs the guard on the ESPN and CBS rates the live chart prints, which gives the
  hold list of the chart's own build. A difference that explains is amber, "behind until the next update", with no hold.
- Newly held players still on the live chart are now reported too: always amber,
  because the printed rates are rounded and a kept Razzball section can sit beside newer ESPN and CBS ones.
- Still red: a value mismatch, and a missing player neither list holds, including one still missing after the rebuild.
- Replayed on 597 published charts since November 25. Judged by its own build: 590 green and 7 red, before and after.
  With `main` one update ahead: 53 red before, 6 after. All 13 reds are from December 2 (01:54 to 04:38 UTC), when the
  ESPN leg failed and the pulse judged the chart on the wrong rates. They are false reds of another kind, not fixed here.
- The same alarm ran from December 18 to 20 while the site was stuck on a December 17 build (Jordan Watkins, Darnell
  Mooney).
- Not changed: `fidelity_hold.py` matches a hold to a build by snapshot date only, so a red measured on the old chart
  still lands on a rebuilt one with the same date.
