# League settings: flex slots, carries and importer rows (JEG-2305)
_2026-12-30_

- Yahoo's scoring rows have the league's value, then Yahoo's default. With yardage bonuses in the row, the old reader took the
  default (25 yards per point in a 20-yard league) or the bonus's number as points per yard. Read the first value.
- `value-model.js` takes finished seat counts as `seatAllocation`, so a new kind of slot needs no change to the shared file.
- Adding RB/WR can add a sliver of TE demand: backs move out of FLEX. Only the slot's own positions are sure not to fall.
- PostgREST answers 400 for one unknown column. `select=*` works on both sides of a view migration.
- `draft_projections_latest` is an approved security finding. Any new SQL file that names it ends the approval and fails
  `tests/test_security_approvals.py` until Jeremy approves the new definition. That is the check working.
- Setup fields redrew inside the change event, so a click from one field to the next lost the focus. `Dr.shared.saveSoon`
  waits for the press to end.
