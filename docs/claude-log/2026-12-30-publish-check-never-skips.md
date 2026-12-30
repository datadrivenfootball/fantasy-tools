# A publish stops when the test browser does not start (JEG-2314)

On 2026-12-27 (10:18 AM CT) the Mac published the site with its view check skipped: the test browser did
not start, the check ran 0 tests and printed "OK (skipped=1)". It is the only one in 236 saved publish logs.

**Cause.** `tests/_render_env.py` turns that skip into an error only when `RENDER_TESTS_REQUIRED=1`. GitHub's
workflows and `pr-gate.sh` set it. The Mac's publish path did not.

**Fix.** `make data-gate` sets it, so no runner change is needed. The browser start gets one more try first
(`_render_env.launch_chromium`), and the reason is printed.
The noindex and live-tag checks no longer skip in the gate when the built page they look for is missing. A test on a machine without a browser still skips
when run by hand. Also added: a test that only a timeout is read again in the view check (left from JEG-2310).

**Checks.** `make data-gate` with the setting unset: passes normally (20 test runs, 164 s). With only the checks'
browser made to fail, it stops with the reason after two tries; the view check run without the setting, as the
publish does today, prints "OK (skipped=1)". The new test fails when the Makefile line is removed.
