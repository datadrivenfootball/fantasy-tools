## 2026-12-24 - Muse audit fixes ported, then the review findings (JEG-1796)

Contract: port the unmerged audit fixes from `origin/claude/project-thread-6h6y1m`, then fix every finding of the independent
review of PR #2776. JEG-1810 was already in main (#2739). JEG-1812 went to its own PR.

### What to know next time

- **One rule for the typed or pasted league**: `DDF.pastedLeague()` (site.js). Two teams or more: it is the league. One typed
  team: only when no league is saved. `DDF.pastedReady()` adds "two teams", for moving on from Add your league. Only
  connect-entry.js, which edits the record, may read `ddf:pasted` itself; test_muse_audit_fixes.py fails on a new raw read.
- **"Data updated" is `meta().builtAt`** (the snapshot's `built_at`, the public grid's `as_of`), not the build tag. The build
  tag's time is the code commit's and moves with no new data.
- **`roster_status_inferred` means a guess.** 183 of 184 "Practice squad" rows had it. Never name such a status.
- **The public players file has a `status` field.** A new field there must go in `PLAYER_FIELDS` in public_data_schema.py:
  the linear-fit fingerprint finds each player's position from rows of that length and checks nothing when it differs.
- **Two render tests at once in one worktree fail**: each runs the sync first, and the second deletes `dist/` under the first.

- **Test Values at tablet widths.** The new chip pushed Customize to the left between 761 and about 1020 px and its menu opened
  off the screen. 375 and 1280 both looked fine.

### Decisions

- The Central-time build tag was undone. Jeremy's JEG-1809 answer (2026-12-10: A) was about the chip only.
- No status is shown when it is inferred: the site has no approved wording for a guessed status.

- A known free agent reads "Free agent" with no team on the Find a player card. 17 rows still carry a team that Sleeper's
  identity file no longer gives; that data is a separate ticket, and the card does not repeat it.

### Verified (check named)

- `tests/registry/run.py --shard 5`: 12 of 12 commands pass, with the four new files and no skips.
- `tests.test_jeg1622_qb_pool_warning` with `PUBLIC_BUILD_REQUIRED=1`: 11 pass.
- 36 related test files, 462 tests: one old failure (`test_card_gap_label_names_its_charts`, the same on main's code with the
  same data). The rest were fixed and rerun.
- `public_privacy.py dist-public`: 0 findings.
- `tests.test_muse_audit_render` against the previous head 72c29d305: fails on every finding it covers.

### Claimed, not confirmed

- The full gate (`ci/local/pr-gate.sh`) has not run on this head.
- Import was tested against recorded Sleeper answers, not the live Sleeper API.
