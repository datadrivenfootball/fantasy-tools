## 2026-12-24 - Refuse short CBS and ESPN position pages (JEG-2104)

Contract: a page that loads only partly must not be saved as normal, because every missing player would then count 0 in
DDF Value (JEG-2081). Each position now has a minimum player count. PR #2751.

Minimums: CBS QB 55, RB/WR/TE 85. ESPN QB 65, RB 100, WR 150, TE 90.

### Verified (check named)
- `tests.test_cbs_ros_floor` and `tests.test_espn_ros_floor`: the pullers' real `main()` writes nothing and exits 1 when
  any one position is one player short or empty, and writes when every position is at its minimum.
- The 18 test modules that load either puller or the bake check pass. Four existing tests fed CBS 1 to 5 players; they
  now use full pages or patched minimums.
- The two new modules leave `data/content-observations.sqlite3` untouched (modification time and size compared).
- Independent review (Opus agent), approved at b98cabec4: over 69 dates of the committed ESPN file, the lowest counts
  were 76, 120, 187 and 109. Committed CBS players since October 1 were never below 63, 93, 99 and 94.

### Claimed, not confirmed
- CBS page size in weeks 17 and 18. A real drop below a minimum would hold CBS at its last good save, and show red.
- The author's count of 76 dates of CBS captures in Supabase.
