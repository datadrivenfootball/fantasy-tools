# Week transition runbook (week N to N+1)

What a normal week flip looks like from Tuesday to Thursday, what "lagging"
and "stale" mean, and when a person steps in. Sources publish week N+1 at
different times; each one is judged by the week it serves, never by one
global week (JEG-1176).

Status: Maintained. Owner JEG-1180. Last verified 2026-10-28 against
`pipelines/week_state.py` and `tests/test_week_stale.py`.

## The rule

- **Calendar.** The content week flips at 00:00 New York time on Tuesday
  (`pipelines/nfl_week.py`, `today_ny()`, one injectable clock).
- **Each source has its own served week** (`source_weeks` in
  `output/comparison-chain-status.json`, from JEG-1177).
- **current**: the source serves this content week (or later).
- **lagging**: the source still serves an earlier week, and it is before
  Thursday 12:00 CT of the week after the one it serves. Normal.
- **stale**: the source still serves week N at or after Thursday 12:00 CT of
  week N+1 (Jeremy, 2026-10-27, JEG-1176). A source two weeks behind is
  always stale.
- **unknown**: nothing dates the source's content.

Stale is a **warning**. It never fails the chain, never changes a hold, never
changes which sources a week's view uses, and never changes an exit code.
The site default week still follows the coverage rule (more than half of a
setting's sources on N+1 shows N+1), with no carry-forward.

The rule lives in one function, `week_state.source_week_status`, pinned by
`tests/fixtures/week_stale_vectors.json`.

## What normal looks like

| When (Central time) | Normal state |
|---|---|
| Monday night | Still week N everywhere. The flip is 23:00 CT Monday (00:00 Eastern Tuesday). |
| Tuesday | Content week N+1 opens. Most sources are **lagging**. FantasyCalc saves Tuesday 13:07 UTC; USA Today has posted on Tuesday in most observed weeks (once Wednesday); the trade-chart ingest (CBS, USA Today, FantasyPros) runs daily at 12:07 UTC; ESPN and Razzball move with their next daily pull (`docs/watchdog.md`, `pipelines/lib/publication_windows.py`). The site defaults to week N until more than half of a setting's sources serve N+1. |
| Wednesday | More sources on N+1. CBS ROS runs Wednesday 11:00 UTC. A source still on N is **lagging**; nothing to do. |
| Thursday before 12:00 CT | Last stretch of normal lag. The ingest's discovery guard (`DISCOVERY_OVERDUE`) can already fire from Thursday for a trade chart it cannot find; that is a discovery alarm, separate from this flag. |
| Thursday 12:00 CT on | Any source still on N is **stale**. Everything else is **current**. |

## Where it shows

- **Chain status** (`output/comparison-chain-status.json`,
  `dist/modules/comparison-chain-status.json`): each `source_weeks.<source>`
  carries `state`, `expected_week`, `weeks_behind`, `stale_after`; the top
  level lists `stale_sources` and `lagging_sources`. The run summary prints a
  `::warning title=Source stale (<source>)` annotation.
- **Reference freshness** (`output/reference-freshness.json`, built by
  `make sync`): each `comparison.source.<source>` row has `status` and
  `week_state` (current / lagging / stale / unknown) from the source's served
  week; the summary lists `comparison_sources_lagging` and
  `comparison_sources_stale`. Rows are never enforced.
- **`scripts/check_weekly_freshness.py`**: after the Weekly Signals checks it
  prints each chart source's served week and state; stale is a warning
  annotation and the exit code is unchanged.
- **Watchdog ingests** (`ops/watchdog/ingest_common.py`): a quiet "not
  published yet" result carries the source's `week_state` and `stale_after`;
  stale prints a warning.

Check the chain's view:

```
python3 -c "import json;d=json.load(open('dist/modules/comparison-chain-status.json'));print(d['outcome'],'stale',d.get('stale_sources'),'lagging',d.get('lagging_sources'))"
```

Replay a moment (the checks above read the same clock, `nfl_week`; `DDF_NOW` sets it):

```
DDF_NOW=2026-10-29T17:01:00Z python3 pipelines/check_reference_freshness.py --output /tmp/reference-freshness.json
```

## When a person steps in

1. **Tuesday and Wednesday: lagging needs nothing.** Do not re-dispatch
   producers or touch holds because a source is still on N.
2. **A source is stale (Thursday 12:00 CT on).** Find out why, in this order:
   - Did its producer run? `docs/watchdog.md` names the workflow and its
     monitored check; read the newest run's annotations.
   - Did the publisher post week N+1? If yes and our ingest missed it, that is
     a discovery bug: re-run the ingest with `--url`, then fix discovery
     (the `DISCOVERY_OVERDUE` message says the same).
   - Is the source held? Then `runbooks/source-held.md` applies; a hold is a
     separate decision and stale does not change it.
   - The publisher simply has not posted: nothing to fix. Leave it stale; the
     site keeps labelling it, and it rejoins when it publishes.
3. **Still stale a full week later (two weeks behind)**: open a ticket for the
   source and add or update its row in `docs/risk-register.md`.
4. **Never** make stale fail the chain, add a hold, or carry week N values into
   the week N+1 view to "fix" it (no carry-forward, Jeremy 2026-10-27).

Related: `runbooks/weekly-refresh.md` (the weekly check),
`runbooks/source-held.md` (holds), `docs/watchdog.md` (producers).

## Render tests while a source lags

A lagging source is real data in the committed fixture, so a render test that
assumes "every source on its newest week" goes red on the day's data, not on the
product (2026-11-17: USA Today on Week 10 for the Week 11 rollover reddened the
week selector, contract, phone context row, Learn parity, Compare examples,
Find filter and 2-QB endpoint tests on main; a second pass found
`test_jeg1366_two_qb_native_share` (reference without history),
`test_ddf_why` (Find cards all unjudged) and `test_jeg1213_acceptance_render`
(em dashes in the finder's team columns and fit explanations)).

- A test whose premise is no transition pins the served weeks with
  `tests/_served_weeks.py` (`pin_served_weeks_in_dist` on a copied dist,
  `route_pinned_weeks` on a page), the same way `tests/_holds.py` pins holds.
- `tests/test_week_selector_render.py` builds each transition itself:
  `transition_index` sets every source, lagging ones to the older week and
  the rest to the newer one.
- A Python reference compared with the engine passes the saved history
  (`hist=value_reference.History(value_reference.HISTORY)`); without it the
  reference keeps a source the engine leaves out of the week's view.
- Tests that read a list of charts take the charts this week prices, never a
  fixed list of four.
- Week 12 rollover (2026-11-24, JEG-1700) reddened test-core again on main.
  The data deploy still shipped. The fixes:
  - `test_build_page_engine_parity` now serves `pinned_documents` (it went
    vacuous with 3 sources).
  - The `test_rank_guard` fall-back replay now pins the charts it names as
    newest with `transition_overrides(pin_newest=...)` rather than hiding a
    real laggard.
  - `test_fractional_seats_stability` now reads a pinned Week 11 input
    snapshot (`tests/fixtures/fractional_seats_stability/`, read as of
    2026-11-23). Its bound depends on which players sit at that week's fill
    cutoff. The Week 12 failure (1.07) was the accepted JEG-1336 fill-set
    step reaching a neighbour through the CBS chart estimate, not a seat move.
  - `test_learn_engine_parity` formats numbers like the page's `toFixed`
    (#1535).
  - The `test_find_waiver_alternative` note regex now accepts the
    multi-position wording.
- Week 13 rollover (2026-12-06, JEG-1882): USA Today and FantasyPros still on
  Week 12 and the 06:47Z chain run holding FantasyCalc (red, fidelity) left
  one or two charts, and about a dozen render tests that pinned only the page
  clock failed, a different one each run as the holds changed. Pinning the
  week alone does not remove the day's holds, so a test that needs charts pins
  both:
  - a page on a served dist: `route_pinned_weeks(page_or_context, DIST,
    with_pinned_holds)` (the detail is then always served, held-proof);
  - `serve()` harnesses: `serve(DIST, {path: text.encode() for path, text in
    pinned_documents(DIST, with_pinned_holds).items()})`;
  - a copied dist: `pin_holds_in_dist(dist)` then `pin_served_weeks_in_dist(dist)`
    (holds first, so the week pin keeps them); `test_v2_finder_render._built_dist(pin_weeks=True)`
    and `_league_render.browser_on_build(pin_weeks=True)` do both;
  - the edge runner (`tests/_edge_pipeline_runner.cjs`) takes the same
    documents with `--comparison` and `--history-index`
    (`test_endpoint_parity.edge_args`, `served_overrides`).
  `with_pinned_holds` holds CBS; a test that names CBS as a series or may
  stage CBS as lagging (connector analyses, endpoint parity) uses
  `without_holds` instead. Tests that read the pipeline's
  `sourceMaps` (held charts keep their rows) and read a lagging chart in its
  own week (`tests/_week_view.py`), such as rank guard and superflex, need
  neither. So does the answers parity test: its tables are built from the
  same day's data as the page it is compared with.


## Exemption decision records

Follow the [exemption decision policy](exemption-decision-policy.md) (JEG-1518)
when a designed mechanism breaches a global validation bound. Append authorized
mechanism signatures here with their decision-ticket links. The policy's
historical examples are evidence, not new authorizations. No new authorization
is recorded by adding this template.

Copy this template for each authorized standing signature. Record an incident
that matches an unchanged signature on its Linear ticket and link the standing
record; do not rewrite it for every bake. Keep the ticket, this record, and the
code predicate/test-routing comment linked in the implementation PR.

### Decision-record template

```text
Mechanism / signature name:
Decision ticket (link); governing policy: JEG-1518
Decider and authorization (exact scope / decision link):
Decision timestamp (UTC):
Highest rung (0 / 1 / 2 / 3):
Reason and causal channel:
Affected assertion(s):
Precise eligibility predicate (included and excluded cases):
Effect bounds and count limits (including counting unit):
Inputs / bake hashes or immutable versions:
Reproduction command:
Full observed effects and counts:
Counterexamples / negative controls:
Replacement checks and retained blocking invariants:
Monitoring / reporting path and per-use logging:
Repair owner and ticket:
Expiry or restoration trigger:
Rollback:
Code predicate / test-routing change (link):
Implementation PR (link):
Exact reviewed head and independent review evidence (link):
CI evidence for that exact head (link):
Incident instances (ticket links):
Retirement / restored blocking checks and regression evidence:
```
