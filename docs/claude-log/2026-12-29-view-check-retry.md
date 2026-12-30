# A stalled browser no longer stops a publish (JEG-2310)

Two publishes failed on 2026-12-29 (3:38 and 3:44 PM CT) when a click in
`tests.test_view_invariants` ran out its 30 seconds. The next one passed with no change.

**Cause (likely).** A view change takes about 0.2 s, in the current week and in an older week's
view, so this was a stall and not a slow page. Pausing only the browser's drawing process gives the
same kind of failure: the click times out, and the page answers again as soon as drawing resumes. What
stalled it that afternoon is not known. The Mac was busy with other browser tests.

**Fix.** A setting that times out is read once more in a new browser, and the retry is printed. Two
timeouts still fail the check, and the settings after that get one try. A page that draws wrong numbers,
or says its curves are unavailable, fails on the first read as before.
If the new browser does not start, the check fails. It never skips, because a skip would publish with
nothing checked (found in review).

**Checks.** The whole file passes (5 tests, 244 s; 193 s before), and five planted faults in the retry are caught. The publish gate's own part is unchanged in time
when nothing stalls (about 36 s).
