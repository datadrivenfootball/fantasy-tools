## 2026-12-21 - JEG-1962 scoring-paste guards (items 1-3 + 5)

Contract: Tighten Yahoo/Sleeper/ESPN scoring-paste guards so plural bonus labels
("Bonuses"), "Returned …" labels, and all ESPN 2-point labels (including "2pt …
(2PC)", en-dash variants, and "Two-Point") go to unread/notes rather than
silently applying a base scoring value.

### Verified (check named)

- Item 1 fix (`_unappliedPasteSetting` plural bonus/returned): `\bbonus(?:es)?\b`
  and `\breturn(?:s|ed)?\b` widened. Confirmed by new tests
  `BonusPluralAndReturnedGuard.test_yahoo_rushing_yards_bonuses_not_applied` and
  `test_sleeper_returned_label_not_applied` — both pass with provenance showing
  `scoring.rush_yds`/`scoring.rush_tds` NOT imported from the wrapped value.

- Item 2 fix (ESPN 2-point guard): extracted `_is2PointConvLabel` shared helper;
  ESPN `scoreM` block now tests `rawLabel` (before `(2PC)` strip) with that
  helper; "Known unread patterns" block also uses it. Confirmed by new tests
  `EspnPasteValueFormatsAndGuard.test_espn_real_2pt_label_goes_to_notes_and_unread`,
  `test_espn_en_dash_2pt_label_goes_to_notes_and_unread`, and
  `test_espn_two_point_label_goes_to_notes_and_unread`.

- Item 3 (claude-log doc): this file.

- Item 5 nit (`_isKnownIgnoredStat` dead `2-?point|` removed): `2-?point` branch
  is now unreachable since `_is2PointConvLabel` fires first; removed to avoid
  confusion.

- Full test suite: `pytest tests/test_draft_league.py` — 153 passed, 0 failures.
  All 5 fixture parses give identical `unread`/`notes`/`scoring` vs main
  (confirmed by the reviewer's pre-check and by the 153-pass clean run).

### Claimed, not confirmed

- None.
