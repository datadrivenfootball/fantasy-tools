# Fidelity pulse: per-source tolerance and holds (JEG-520)

Jeremy, 2026-10-09: a red in the fidelity pulse holds that source, "though with
some tolerance. Some of the values like fantasy calc are based on live data,
some update at the posters discretion, so we need a tolerance to understand the
difference between day to day adjustments vs old/bad data."

The rules are implemented in `pipelines/fidelity_pulse.py` (`RULES` in the
published `dist/modules/fidelity-pulse.json`). The holds are applied in the
rebuild chain by `pipelines/fidelity_hold.py`. Tests:
`tests/test_fidelity_hold.py`, plus `ProjectionSameVersion` and the count-drift
cases in `tests/test_fidelity_pulse.py`.

## What holds

A red result in `publisher_vs_stored`, `stored_vs_chart`, `freshness` or
`scrape_validity` holds the source. Amber and unknown results never hold.
`reference_vs_engine` reds are already held by the JEG-479 value check.

A hold applies to one source and every series derived from it
(`value_check.SOURCE_DERIVED`). It is written as `validationHold` with reason
`fidelity: <stage>`. The page labels the held series and keeps them out of DDF
Value. Every other source still publishes, so a hold never takes down the whole
site.

- **Published charts** (USA Today, FantasyCalc, FantasyPros, CBS) are served
  from the section of the last chart file the pulse did not hold. The pulse
  carries that file's `built_at` forward in `last_good`, and the chain finds the
  fixture commit with that `built_at`.
- **Projections** (ESPN, CBS rest of season, Razzball) keep their current
  section, labelled and out of DDF Value. Their values are baked into
  players.json together with the ESPN anchor, and `test_static_export` checks
  that triple, so restoring the section alone would fail validate and stop
  every source. Restoring the whole set is open as a follow-up.

**Reviewed position conflicts (JEG-2149).** A projection source's name that is
refused on position is amber until someone checks it. If the source is the one
that is wrong, record the player in `config/reviewed_position_exceptions.json`:
the pulse then lists him under `reviewed_positions` and stays green. The row is
still not stored. An entry covers one source, player and listed position, up to
1 point a game. If our position is the wrong one, fix `public.players` instead.

**When holds start and end.** When a hold starts, ends or changes stage, the
pulse dispatches the chain. The chain's completion re-runs the pulse, which
sees the same holds, so the cycle stops there. A change of level (amber to red)
or scope for the same reason dispatches it too (JEG-2183). So does a red that
repeats on a build from a later save, because the hold covers only the save it
measured (JEG-2184). A rebuild of the same save, an amber hold and a hold with
no measured save do not. A hold lasts while the pulse reports it.

**Two owners on one source (JEG-2182).** The chain, the value check and the
pulse share one field, `validationHold`, and the strictest hold stands: red
beats amber, and no `hold_level` means red. Each chain run decides the chain's
holds first, then the value check's, then the pulse's
(`pipelines/fidelity_hold.py`). The first two are always red, so the pulse's
hold is written only where neither of them holds the source, and releasing it
uncovers nothing. The chain status shows the hold in force; `fidelity_holds`
lists only the pulse's holds that are in force. The severity of a chain hold
there is the age of the kept section (amber up to one week), raised to red when
the pulse asks for red. On the page every chain hold is red.

**A hold and the build it lands on (JEG-2152).** The pulse measures the live
page, and the chain applies its holds to the build that replaces it.

- A build from another save (snapshot date, or a chart's fetch time) is not
  held by that measurement.
- A build from the same save is held. One exception: `stored_vs_chart` is the
  only red, and the projection section was built later than the measured one
  (`lineage.raw_built_at` against the hold's `measured_built_at`). Then
  `fidelity_hold.judge_section` runs the pulse's own `stored_vs_chart` check on
  the new section. It is held unless every compared value equals the stored one
  and no player is missing or extra. As in the pulse, a missing player who is
  also absent from the page's own player list is excepted (amber).
- It also stays held when a stamp is missing or unreadable, the section was
  kept or restored (same or older stamp), or the check cannot read the stored
  rows. Published charts carry no such stamp, so they always hold by save.
- Every other red judges the save itself, which a rebuild repeats, so it holds
  by save.

**What the pulse checks while a source is held.**

- `stored_vs_chart` is n/a, because the chart shows the kept section. The
  exception is a hold caused by `stored_vs_chart` itself: it stays red until a
  newer stored save exists.
- `freshness` reads the stored week or snapshot, which is what the next build
  would serve.

## Per-source tolerance, with the measured drift

### FantasyCalc (live crowd feed)

There is no versioned snapshot, so the stored save is compared with the live
API. Rule:

- A value that moved since the save is amber. Players outside a movement band
  of max(25%, 50 points) are listed by name.
- The result is red (held) when more than 10% of values are outside that band,
  which means a broken save rather than movement.
- It is also red on a column swap, or on a player above the list's churn line
  who appears on one side only.

**Measured on 2026-10-09** from `source_trade_values`: week 5 as_published,
every pair of saves from 10-08 12:59Z to 10-09 17:05Z, about 1,150 to 1,185
values per pair.

| Gap between saves | Median move | p90 move | Share outside the band |
| --- | --- | --- | --- |
| 0.9 h | 0% | 0% | 0% |
| 3 to 4 h | 1.5 to 1.7% | 7 to 10% | 0 to 0.8% |
| 6 to 7 h | 2.4 to 5.0% | 13 to 27% | 0.5 to 4.2% |
| 10 to 14 h | 4.9 to 6.4% | 20 to 31% | 2.3 to 7.0% |
| 17 to 28 h | 6.1 to 7.6% | 28 to 33% | 5.5 to 8.0% |

The probe saves FantasyCalc whenever it changes, at least every 4 h, so the
pulse normally sees a save under 7 h old, where at most 4.2% of values fall
outside the band. A full day of drift still stays under the 10% red line, at
8.0%.

The 10-06 save is left out of the table: it holds only 585 rows (one QB
setting), and it disagrees with every later save on 25 to 29% of values. That
is the broken-save signature the red line exists for.

The band is unchanged by JEG-520; this measurement confirms it.

### Article charts (USA Today, FantasyPros, CBS)

The match is exact against the same article version.

- **Update available (amber).** The page's `dateModified` is later than the
  save. This is a newer article version, not bad data, and stays amber for
  24 h (`GRACE_HOURS`).
- **Stale (red, held).** The revision is still not stored after 24 h.
- **Red (held) at once.** A difference with no later revision, a different
  week, or a different article.

**Measured:** in the 21:51Z run on 2026-10-09, every stored value matched the
publisher exactly: USA Today 891/891, FantasyPros 630/630 and CBS 448/448.
Since the pulse started, mismatches on these charts have come from save
faults, such as GAP-USAT-SAVER-LEGACY-RESOLVER, and not from publisher edits.
That is why there is no value band.

### Projections (ESPN, CBS rest of season, Razzball)

Daily changes are normal. The comparison is exact against the same publisher
version. The source probe's fingerprint (`pipelines/source_probe.py`) that is
acknowledged with the save names the content the save read.

- **Red (held)** when any of these is true:
  - The fingerprint read now equals that acknowledged fingerprint, so stored
    differs from the same-version publisher.
  - A block of players is missing or extra: more than 10% of a position, and
    at least 3 players.
  - The fingerprint changed, but the save is more than 24 h old (stale).
- **Amber** while the fingerprint has changed and the save is less than 24 h
  old. This is a daily update with an ingest pending.
- **Amber "unconfirmed"** when no fingerprint was recorded with the save, or
  none can be read now.

All three sync workflows now take a fingerprint before reading data on runs the
probe did not dispatch, and acknowledge it, so every save names its content.

**ESPN: amber, then re-sync.** Jeremy, 2026-10-10: "Amber, then re-sync." ESPN
revises projections during the day without changing the date.

- A live value that differs from a row saved before ESPN's last change is
  amber, labelled "update available". That covers a changed fingerprint, the
  change probe holding content no ingest has saved, and a save with no
  recorded fingerprint.
- The pulse then dispatches the ESPN sync (`espn-supabase-sync.yml`, the
  module's `RESYNC_WORKFLOW`). It sends one request per ESPN version every
  3 h (`RESYNC_RETRY_HOURS`), and none when the change probe already
  dispatched that version. The sync acknowledges the fingerprint it read and,
  on new content, runs the chain. The chain's completion re-runs the pulse.
- Only a mismatch that survives the re-sync is red and holds ESPN: the save's
  fingerprint equals ESPN's now, so stored differs from the version it read.
  A missing or extra block of players is red at once. A save more than 24 h
  behind a changed ESPN is still stale (red).

Measured: within one day, 13 of 566 ESPN players changed between the 19:25Z
save and 21:51Z on 2026-10-09 (one injured-reserve move). The 18:00Z and
21:51Z pulses had 27 and 39 mismatches, and a fresh ESPN sync cleared each
set. CBS rest of season and Razzball keep the plain rule above. Their
changes come in daily batches, and the probe's own 4-hourly ingest covers
them.

### The missed-games guard's hold list moved after the chart was built (stage 2, JEG-2150)

**Off since JEG-2190 (2026-12-30):** a low Razzball number counts, so the guard
holds nobody and a stored player missing from the chart is red. The pulse and the
leg then read the holds `players.json` itself carries (`rz_held`): one baked before
the change keeps its own until the next bake. Between that first bake and its
deploy the live chart still lacks the players it held, and a pulse run then is
red; the run after the deploy clears it. The rest of this section applies when
the guard is on (`RZ_OUTLIER_RATIO` above 0).

The guard (JEG-555) leaves a player off the Razzball chart by comparing his
rate with ESPN's and CBS's in `players.json`. Between a data update and its
deploy, `main` has a newer `players.json` than the live chart. The pulse runs
the same rule twice: on `main`'s rates and on the ESPN and CBS rates the live
chart itself prints.

| Player | Held by main's rates | Held by the chart's own rates | Result |
|---|---|---|---|
| Not on the chart | either way | yes | explained; amber if main no longer holds him |
| Not on the chart | yes | no | explained |
| Not on the chart | no | no | red: missing |
| On the chart, value equal | yes | no | amber: newly held |
| On the chart, value equal | yes | yes | amber: never red by itself |

After the next update both rate sets agree, so a player still missing is red.
The amber cases are a note only and hide no values. The last row stays amber
because the printed rates cannot prove a fault: ESPN's is rounded to two
decimals, and the chain can keep an older Razzball section beside newer ESPN
and CBS ones.
If the chart's ESPN or CBS section is absent or restored from an older chart,
only `main`'s list counts.

### Same-day re-save after the chart was built (stage 2)

A snapshot date can be re-saved in place after the chart was built from it.
Stage 2 treats every player the re-save changed, added or dropped as amber
until the next chain run, provided stage 1 shows that player equal to the
publisher. The save time is the snapshot's last row write, or the fingerprint
acknowledgement of that save, whichever is later. A re-save that only
deletes rows (ESPN prunes the players it no longer lists) moves no remaining
row's stamp. The same difference against a save made before the build is a
chart fault and holds. So is a re-saved row that differs from the publisher.

**Measured day-to-day change:** per stored snapshot date, half-PPR, players
present on both days.

| Source | Days | Players changed | Median move | p90 move |
| --- | --- | --- | --- | --- |
| CBS rest of season | 10-08 to 10-09 | 72% | 2.5% | 13.9% |
| CBS rest of season | 10-02 to 10-08 | 97% | 9.6% | 22.7% |
| Razzball | 10-07 to 10-08 | 12% | 0% | 1.2% |
| Razzball | 10-06 to 10-07 | 34% | 0% | 9.0% |

ESPN keeps one live set, so it has no stored history. Within one day, 13 of
566 ESPN players changed between the 19:25Z save and 21:51Z, after one
injured-reserve move. Changes this broad, and this uneven between publishers,
leave no value band that separates an update from a fault. Only version
identity does.

### Count drift (all sources)

Jeremy, 2026-10-09, applied in the pulse's scrape-validity stage:

- A drop of more than 10% in a position's stored or chart player count against
  the prior week is red (held), but only when the publisher's own list for
  that position did not drop below 90% too. That case is a scrape loss.
- A drop that the publisher made itself, or that cannot be confirmed because
  the publisher was not read, is amber.
- A drop of 5 to 10% is amber, alert only.
- A player our own rule leaves off the chart (the 60% Razzball hold) counts as
  on the chart while the save still lists them: the site left them off, the
  scrape lost nothing (JEG-2368, 2026-12-31). A player missing for any other
  reason still counts as missing, and stage 2 is red for it.

The import-health count hold (JEG-512, `verify_import_health.py`) is a separate
check with its own code path. It uses the same 10% threshold.
