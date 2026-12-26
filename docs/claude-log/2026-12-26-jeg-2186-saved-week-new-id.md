# JEG-2186: a player Razzball moves to a new ID is saved once

**Date:** 2026-12-26

A player Razzball drops keeps their last number for 3 days (JEG-2174). The import knows when the "dropped" player is the
same person under a new ID, because it compares names and positions. The saved weeks read the table without those two
columns, so for up to 3 days a saved week could hold that player under both IDs.

**Change, `pipelines/build_week_history.py` only**

- Razzball is read in two parts. Dates from 2026-12-21 (3 days before the rule starts) also carry `player_norm` and `pos`;
  older dates are read as before, so the download grows only for the days the rule needs (JEG-793).
- From 2026-12-24 a date is its newest save, and the rows of its earlier saves go through the same rule. That is how the
  import does it. Before, a player given a new ID between two saves of one date was saved under both.

**Effect today:** none. On 2026-12-26 the table has no player under two IDs, and no missing name or position, from
2026-12-21 on (5 dates, 2,968 rows). DDF Value does not read this path.

**Tests, `tests/test_jeg2174_razzball_wait.py`:** a player moved to a new ID on a later date, one moved between two saves
of one date, and two players who share a name but not a position. Each compares the saved week with the import: same
players, same numbers. The first two fail on the old code. Two more came
from the review: a player dropped between two saves of one date with no new ID, and more than one page in each read. The fake table now honors the reads' filters, because the two
Razzball reads must not overlap.
