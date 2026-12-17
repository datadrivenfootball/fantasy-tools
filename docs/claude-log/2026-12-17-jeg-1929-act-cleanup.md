## 2026-12-17 - JEG-1929 runner cleanup keeps fresh and in-use act workspaces

Contract: `ci/local/cleanup.sh` must stop deleting act workspaces that another
runner's act job (ARC) is using, and still free old ones.

### Verified (check named)
- With no act running, a workspace untouched for 3 h is removed and one touched
  now is kept; an old folder with a freshly written file inside is kept; with
  an act process running (fake pgrep, and a real process named `act`), a failing
  pgrep, or a live run lock, nothing in the act cache is removed:
  `python3 -m unittest tests.test_local_runner_act_cleanup` (6 tests, Linux).
- The same 6 tests fail against the old script (its `-regex` swapped for the
  equivalent glob so it deletes on Linux as it does on the Mac).
- Other runner tests still pass: `tests.test_local_runner_*`,
  `ci/local/test_local_runner.py`, `tests.test_validate_shards`,
  `tests.test_registry_runner`.
- The old `-regex '.*/[0-9a-f]\{16\}'` matches nothing with GNU find (default
  emacs regex), so the tests could not exercise it on Linux; the new `-name`
  glob matches on both GNU and BSD find.

### Claimed, not confirmed
- Bash 3.2 (macOS) compatibility: only constructs present in 3.2 are used
  (`local`, process substitution, `$(( ))`, `printf %.0s`); not run under 3.2.
- On the Mac, act shows as process name `act` (Homebrew binary, invoked as
  `act` by run-workflow.sh) and `gh act` as `gh-act`; not checked against ARC's
  live process list.
- BSD find on macOS supports `-print -quit` and `-mmin`.
