## 2026-12-24 - JEG-1836 lineup card header comparison races

Contract: fix every timing race in `test_trade_card_at_375_and_desktop`'s
header comparison, without weakening the assertions.

### Two races, not one

**Race 1 (JEG-1836 ticket)**: `.ddf-bm-hint` and `.ddf-bm-pop` are
`position: fixed` overlays that close themselves via a 15 s timer in site.js.
On a slow gate machine, the trade page (which runs `INDEPENDENT`, `APPLY`, and
two lineup computations) can take more than 15 s before READ runs. The bare
comparison page loads quickly and still has the tip open. The headers differ only
by `hidden=""` on the tip element.

Fix: the READ script clones the header, removes those two elements before
returning `headerHtml`, and sets `header: headerHtml` instead of
`header.outerHTML`. Their markup is gone from both sides of the comparison.
The header *size* assertion is unchanged (uses the live header, not the clone).

**Race 2 (JEG-1961 / PR #2691)**: `site.js` appends the Sources dot
(`span.ddf-fresh-hdr`) only after an async status fetch resolves. The nav links
are appended by `nav.apply()`, which runs at a different time. Both insert before
`.morewrap`, so the dot can appear before or after the nav links; the order
varies load to load. Two pages opened at different times can produce different
nav orders even when both have the dot.

Fix: `open()` waits for `FRESH_SETTLED` (the fetch promise settled *and* the
header reflects the result) before `APPLY`, so both compared pages are in their
final state. `_split_fresh_dot()` strips the dot from both sides before
comparing (position is free) and the comparison asserts the dot is present in
the trade-page header.

### Verified (check named)

- `_split_fresh_dot` unit proof: dot-first and dot-last headers produce the same
  stripped string and the same `[dot markup]` list; no-dot header strips to
  itself with an empty list (Python one-liner, run in this session).
- Bookmark tip proof: without `strip_bm`, headers whose tip differs only by
  `hidden=""` are unequal; with stripping, they are equal (Python simulation,
  run in this session).
- `test_shop_any_and_no_league_states`: 10 / 10 passes, and 2 copies in parallel
  both passed (load test), on branch `claude/jeg-1836-lineup-card-flake`.
- `test_trade_card_at_375_and_desktop` on this branch: still fails at
  `(None, None) != ('0.0', '0.0')` — the same pre-existing local data failure
  as on `origin/main` (data-before/data-after attributes unset; DDF values not
  loaded locally). This is not caused by this change. The header assertion is
  not reachable locally; gate machine verification required.

### Claimed, not confirmed

- 10-run header-comparison proof on the gate machine (needs `make sync` and
  real data).
- Interaction with PR #1705: PR #1705 edits the same `header:` line; this
  branch supersedes it. PR #2691 edits different lines (open(), the comparison
  assertion) so they should merge cleanly, but this branch already includes both
  fixes, making #2691 redundant on this branch.
