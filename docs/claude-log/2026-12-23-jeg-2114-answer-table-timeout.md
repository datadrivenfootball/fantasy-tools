## 2026-12-23 - JEG-2114 answer-table build limit raised to 40 minutes

- Two live deploys failed (ended 17:40 and 18:49 CST) when `build_answers_pages.py`
  killed the answer-table build at 900 s. Normal is 200 to 300 s; a deploy that
  passed the same evening took 733 s. Load average was about 129 on 10 cores.
- The limit is now `TABLES_TIMEOUT_S = 2400`. It still stops a hung build.
- The overload itself is not fixed here; see JEG-2083.
- Follow-up: `tests/_render_env.py` gave the whole sync only 600 s; now `SYNC_TIMEOUT_S = 3000`, longer than the table limit.
