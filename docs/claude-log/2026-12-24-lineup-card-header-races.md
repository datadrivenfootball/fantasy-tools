## 2026-12-24 - JEG-1836 lineup card header comparison races

Contract: fix every timing race in `test_trade_card_at_375_and_desktop`'s
header comparison, without weakening the assertions.

### Two races, not one

**Race 1 (JEG-1836 ticket)**: `.ddf-bm-hint` and `.ddf-bm-pop` are
`position: fixed` overlays that close themselves after 15 s (site.js `showHint`
timer). On a slow gate machine the trade page can exceed 15 s before READ runs;
the bare comparison page loads quickly and still has the tip. The READ script
now clones the header, removes those two elements, and sets `header: headerHtml`
instead of `header.outerHTML`. The header *size* assertion is unchanged.

**Race 2 (JEG-1961 / PR #2691)**: `site.js` appends the Sources dot
(`span.ddf-fresh-hdr`) only after an async status fetch resolves. `nav.apply()`
appends the nav links at a different time. Both insert before `.morewrap`, so
the dot can appear before or after the links; the order varies load to load.
`open()` now waits for `FRESH_SETTLED` (fetch settled and header reflects it)
before `APPLY`, so both compared pages are in their final state.
`_split_fresh_dot()` strips the dot's position from both sides before comparing;
the test separately asserts the dot is present.

### Why the test fails locally on main (pre-existing, not this change)

`test_trade_card_at_375_and_desktop` fails at the totals assertion with
`(None, None) != ('0.0', '0.0')` on main and on this branch without the pinned
snapshot. The partner's side is valued on Analyst charts; those charts are late
so the card shows no total. The test's INDEPENDENT script turns missing prices
into 0.0. This is JEG-2139 (waiting for Jeremy) and is unrelated to the header
races fixed here.

### Verified (check named)

- Pinned snapshot: `python3.12 pipelines/sync_dashboard_artifacts.py` with
  snapshot in place (snapshot ffd89835f), dist built successfully.
- `test_trade_card_at_375_and_desktop` with snapshot: 10 / 10 passes; 2 parallel
  copies both passed. Run via `run_built.py` with `DDF_NOW` from the snapshot.
- Deliberate break: replacing `<header` with `<header data-break="1"` in `ref`
  caused the assertion to fail with `header changed` at both widths.
- `_split_fresh_dot` unit proof: dot-first and dot-last produce the same stripped
  string; dot markup is preserved; no-dot strips to itself (Python, this session).
- Bookmark tip proof: without stripping, headers differing only by `hidden=""`
  are unequal; with stripping, equal (Python simulation, this session).

### Claimed, not confirmed

- 10-run proof without the pinned snapshot (blocked by JEG-2139).
- Interaction with PR #1705: PR #1705 edits the same `header:` line in READ.
  This branch supersedes it. PR #2691 is redundant on this branch.
