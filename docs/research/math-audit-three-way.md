# Math audit check 3: three-way value diff on the pinned data (JEG-2003)

Part of JEG-1575. This follows gap G5 in the JEG-1997 inventory: the three-way
live diff (`tools/value_three_way.py`) runs in no gate. This is a read-only
report. No app, pipeline, config, fixture, CI or workflow file was changed.

## Result in one paragraph

The JS engine and the Python reference agree on every value in all 25 settings:
716,100 values in the three-way tool, 1,030,294 in `value_check`, 0
disagreements, max abs diff 0. The spec reference runs 13 of the 25 settings.
In those 13, every value present on both sides matches the engine exactly (max
abs diff 0; bench-share readout within 1.4e-17). The 53,430 disagreements the
tool reports (4,110 per setting) are all **presence** mismatches: the spec
emits a value where the engine and reference emit none. Both come from one
rule difference. The spec still prices a weekly chart that lags the content
week. The engine and reference leave it out under Jeremy's no-carry-forward
ruling (JEG-1176, 2026-10-27; implemented in JEG-1177). **The spec reference is
behind**, and so is the text of methodology VP-1.4. No published number is
wrong.

## How it was run

| Item | Value |
| --- | --- |
| Code | `origin/main` at `cc3ff7f` |
| Data | the PR gate's pinned snapshot `tests/data-snapshot` (from main `ffd89835f`, committed 2026-12-06T17:59:03-06:00), applied with `tests/use_data_snapshot.py --apply --force` in a throwaway worktree |
| Clock | `DDF_NOW=2026-12-06T17:59:03-06:00` (what the Makefile sets from the snapshot marker) and `value_check.py compare --today 2026-12-06`. Content week 13 |
| Python | 3.12.3 venv with `playwright==1.49.1` (the workflow pin) |
| Browser | preinstalled `chromium_headless_shell-1243` via `CHROMIUM_PATH` (the override `tests/_render_env.py` and `build_values_explainer.py` read) |

Commands, in order:

```
python3 tests/use_data_snapshot.py --apply --force
make sync
python3 pipelines/value_check.py compare --rerun-engine --today 2026-12-06 --report output/value-check.json
python3 tools/value_three_way.py
```

### Runtime (cloud container, 4 cores)

| Step | Seconds | Note |
| --- | --- | --- |
| apply snapshot | ~2 | the gate already does this |
| `make sync` | 166 | the gate already does this (129 s of it is `answer_tables`) |
| `value_check.py compare` (engine in headless Chromium + Python reference, 25 settings) | 117 | new cost if the gate does not already have the dumps |
| `tools/value_three_way.py` (spec `pipeline_live.build()` on 13 settings + diff) | 13 | new cost |
| **New cost for a gate step** | **~130** | sync is shared with the existing steps |

## Totals

| Pair | Compared | Disagreements | Max abs diff |
| --- | --- | --- | --- |
| engine ~ reference | 716,100 | 0 | 0.000000 |
| engine ~ spec | 266,370 | 53,430 | 0.000000 |
| reference ~ spec | 266,370 | 53,430 | 0.000000 |
| readout engine ~ reference | 25 settings | 0 | 1.4e-17 |
| readout engine ~ spec | 13 settings | 0 | 1.4e-17 |

`value_check` on the same dumps: verdict **agree**, 1,030,294 values, no page
errors.

## Disagreements by setting

"Not run": `pipeline_live` runs the 12 one-QB settings and PPR 12 superflex
only, so the spec does not cover those settings.

| Setting | engine~reference | engine~spec | reference~spec | of which fantasypros + usatoday | of which Joe Mixon | readout engine~spec |
| --- | --- | --- | --- | --- | --- | --- |
| standard/8/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| standard/10/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| standard/12/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| standard/14/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| half_ppr/8/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| half_ppr/10/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| half_ppr/12/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| half_ppr/14/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| ppr/8/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| ppr/10/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| ppr/12/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| ppr/14/sf0 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| ppr/12/sf1 | 0 | 4110 | 4110 | 4098 | 12 | 0 |
| standard/{8,10,12,14}/sf1 | 0 | not run | not run | - | - | - |
| half_ppr/{8,10,12,14}/sf1 | 0 | not run | not run | - | - | - |
| ppr/{8,10,14}/sf1 | 0 | not run | not run | - | - | - |
| ppr/12/sf0/cw9+regular | 0 | not run | not run | - | - | - |

Per series, the 4,110 per setting split as:

- `fantasypros` and `usatoday` in `indexed`, `vorp` and `adj`: 6 series × 683
  players = 4,098. The engine and reference have no value for any player. The
  spec has a value for every row (683, the spec's universe).
- `cbs`, `fantasycalc`, `ddf_value` and `ddf_value_charts` in the three views:
  12 series × 1 player (Joe Mixon, key 3735). The spec has 0.0. The engine and
  reference have no row for him.
- Every other series (`espn`, `cbsros`, `razzball`, their `_vorp`,
  `ddf_value_projections`): 0.

The full per-player output is in `output/value-three-way.json` (rebuildable with
the commands above). It is not committed because it is 53,430 rows that the
two causes below explain fully.

## Root cause 1: lagging weekly charts (4,098 per setting)

**Inputs.** In the snapshot, FantasyPros (`content_vintage` 2026-11-24, Week 12
label) and USA Today (2026-11-25, Week 12) serve Week 12
(`data/history/index.json` `served.*.week = 12`). The content week is 13. CBS
and FantasyCalc serve Week 13.

**What each implementation does.**

- **Spec** (`pipelines/spec_reference/pipeline_live.py`, `eligibility` and
  `run_setting`): both charts are marked `unpublished` and left out of the
  included set, so they add nothing to the allocation, weights or DDF Value. But
  `run_setting` keeps every source with natives in `current` and writes its
  values into all three views. This follows methodology VP-1.4: "A source
  outside `I` (unpublished, no prior week) is still shown from its kept
  section ... so its numbers stay on the page's scale."
- **Engine and Python reference** (`value_reference.py` `freshness()` and
  `Setting.state`; `curve-widget.js` `computePipeline`): the chart is
  `older`/`first_load_excluded`, "not yet published for week 13", and gets no
  values. This is the JEG-1177 fix for GAP-WEEK-TRANSITION-MIXED-WEEKS: Jeremy
  ruled out pricing a lagging chart against the newer week's blend
  (JEG-1176, 2026-10-27).

**Sample (ppr/12/sf0, Indexed).** Of 683 rows, the spec prices 269 USA Today
and 207 FantasyPros players above zero.

| Chart | Key | Pos | Player | Native (full_12) | Engine | Reference | Spec |
| --- | --- | --- | --- | --- | --- | --- | --- |
| usatoday | 3247 | WR | Jaxon Smith-Njigba | 82.0 | — | — | 41.10 |
| usatoday | 2227 | RB | Jahmyr Gibbs | 81.0 | — | — | 40.60 |
| usatoday | 2730 | WR | Ja'Marr Chase | 79.0 | — | — | 39.60 |
| usatoday | 303 | WR | CeeDee Lamb | 77.0 | — | — | 38.59 |
| usatoday | 3189 | RB | Christian McCaffrey | 72.0 | — | — | 36.09 |
| fantasypros | 2227 | RB | Jahmyr Gibbs | 75.1 | — | — | 50.64 |
| fantasypros | 3189 | RB | Christian McCaffrey | 67.5 | — | — | 45.52 |
| fantasypros | 217 | RB | Bijan Robinson | 60.9 | — | — | 41.07 |
| fantasypros | 1110 | RB | James Cook | 59.3 | — | — | 39.99 |
| fantasypros | 3247 | WR | Jaxon Smith-Njigba | 57.1 | — | — | 38.50 |

**Which is wrong.** The spec reference, together with the methodology text it
was written from. The engine and reference follow the later ruling. DDF Value,
the allocation, the weights and the readout agree on all three sides, so no
published number is affected. Methodology VP-1.4 still describes the
carry-forward display that JEG-1176 ruled out. Whether "still shown" should now
mean "shown labelled, unpriced" or "not shown" is a methodology wording
question for Jeremy. This report does not decide it.

## Root cause 2: a player listed only by a lagging chart (12 per setting)

**Inputs.** Joe Mixon (key 3735, RB, HOU, free agent, Questionable):
`universe_sources: ["usatoday"]`, USA Today native 1.0 in every scoring, not
listed by CBS, FantasyCalc or FantasyPros, no ESPN, CBS ROS or Razzball
projection (`espn_status: absent`).

**What each implementation does.** The spec builds its universe from every
source in `current`, including the unpublished USA Today, so Mixon gets a row.
The included charts that do not list him give him 0.0, the same treatment both
sides give the other 499 unlisted players at ppr/12/sf0. DDF Value is then 0.0
from `[cbs, fantasycalc]`. In the engine and reference, no included source lists
or prices him, so he has no row. The other four USA-Today-only players (Michael
Carter, Jauan Jennings, Jaydon Blue, Devin Duvernay) have projection rows and
appear on both sides.

**Which is wrong.** Same cause and same verdict as root cause 1: the spec. When
the spec drops lagging charts from its output, Mixon drops out too.

## Side finding: `value_check.py`'s embedded spec section compares against a retired model

`value_check.py compare` also writes a `spec_reference` section through
`pipelines/spec_reference/compare.py`. On this run it reports 102,366 values,
78,556 mismatches (23% agreement) and max abs diffs up to 56. That comparison
uses `spec_reference/twotier.py` and `value_model.py`: the two-tier slice model
(SG-1 "slice pricing"), which expected starts replaced (`es-value-001`, live
since PR 499). It is labelled non-blocking and "never holds", but a reader of
`output/value-check.md` or `dist/modules/value-check.json` could take it as a
live spec disagreement. The current spec comparison is
`pipeline_live` + `tools/value_three_way.py`. Recommendation: point that section
at `pipeline_live` or remove it (a separate ticket on `pipelines/**`, high-risk
review).

## Coverage gaps the run exposed

1. **Superflex and custom settings.** The spec covers only 1 of 12 superflex
   settings (ppr/12/sf1) and none of the custom-lineup setting
   (`ppr/12/sf0/cw9+regular`). For the other 12 settings the only check is
   engine against reference.
2. **No fresh-week path.** On this snapshot two of four charts lag, so the
   three-way never compares spec and engine values for FantasyPros or USA Today
   on a week when they are current. A snapshot taken after all four charts land
   (or a fixture with all four on the content week) would close this.
3. **Not in any gate** (G5). The run needs `make sync` first, then a
   headless-browser engine run.

## Proposal: the three-way diff as a non-blocking gate step

A proposal only. It edits `.github/workflows/preview.yml` (and so `ci/**`
behaviour through `ci/local/gate_steps.py`). That is a separate high-risk PR,
made only on Jeremy's or the lead's yes.

**Prerequisite.** Today the step would report 53,430 disagreements on every PR.
Before it gates anything, make the spec follow JEG-1176: in
`pipeline_live.run_setting`, write no view values for a source excluded as
`unpublished`. That spec change is value-adjacent (`pipelines/**`), so it needs
the high-risk review, but it changes no published number. With it, this
snapshot should give 0 disagreements on all three pairs. That expectation comes
from the analysis above and has not been run.

**Where.** `preview.yml`, job `preview-build`, right after "Refresh data
accuracy signals". That is after the pinned snapshot and `make sync`, which the
job already does, and before the dist manifest. The step:

```yaml
- name: Three-way value diff (engine, Python reference, spec; JEG-2003)
  run: make value-three-way
  continue-on-error: true
```

with a Makefile target, so the snapshot clock (`DDF_NOW`) reaches it the way it
reaches every other make target:

```make
value-three-way:
	python3 pipelines/value_check.py compare --rerun-engine \
	  --today "$$(python3 -c 'import os;print((os.environ.get("DDF_NOW") or "")[:10])')" \
	  --report output/value-check.json
	python3 tools/value_three_way.py --out output/value-three-way.json
```

(`--today` falls back to the real date when `DDF_NOW` is empty, so production
use is unchanged.)

**How the local gate sees it.** `ci/local/gate_steps.py` reads `run:` steps from
`preview.yml` and marks `continue-on-error` steps `"blocking": false`.
`pr-gate.sh` prints them as `WARN  <s>  <name> (continue-on-error in CI)`. No
change to `ci/local/` is needed. A red three-way never blocks a merge. It
appears as a WARN line in the gate log, which is the receipt.

**Reporting.** `value_three_way.py` already prints one line per pair and writes
the full JSON. Two small additions, in the same PR:

1. Append the per-pair totals and the first examples per series to
   `$GITHUB_STEP_SUMMARY`, which the local gate already provides, so the gate
   summary shows them.
2. Print the disagreeing settings and series, not just totals, so a WARN can be
   read without opening the JSON.

**Cost.** About 130 s on top of the existing build: 117 s for the engine and
reference dumps and 13 s for the spec and diff, measured here on 4 cores. The
headless engine run is most of it. If that is too much, run the step in one
`preview-shard` job (each already applies the snapshot) instead of the build
job, or limit the gate run to the 13 settings the spec covers. That limit would
drop the engine-to-reference check on the other 12, which the rebuild chain
already runs on live data.

**When to make it blocking.** After the prerequisite lands and the step is green
on main for two content weeks, including one week-transition (Tuesday flip).
Blocking also needs a `docs/baseline-reds/registry.json` path for a known spec
gap, so a known gap reads as INHERITED instead of red.
