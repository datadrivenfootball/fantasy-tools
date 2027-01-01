## 2026-12-31 - JEG-2374: Week 17 rows saved in January were labeled season 2027

`build_consolidated_values.py` and `load_value_check.py` saved the calendar year as the season. The rebuild that ran past
midnight UTC on January 1 wrote 23,517 Week 17 rows to `consolidated_values` and one `value_check_runs` row as 2027.

- Both now use `nfl_week.SEASON`, the same calendar the content week comes from.
- The website and the chat connector don't read these rows, so no reader saw it.
- Not done here: removing the mislabeled rows, which needs Jeremy's yes on the exact SQL.
