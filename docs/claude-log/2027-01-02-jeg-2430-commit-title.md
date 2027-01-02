## 2027-01-02 - JEG-2430 Value-logic page test ignores the printed commit title

Ticket JEG-2430, branch `claude/jeg-2430-commit-title`, base `origin/main` c445bcf71.
Files changed: `tests/test_jeg2110_value_logic_render.py`, this log.

### The problem

`test_chart_sentences_count_the_charts_there_are` assembled `everything` from the full
page text (all 8 states), then asserted `assertNotRegex(everything, r"...\(\s*\)")`.
The Provenance section of the page renders:

    from commit <hash> (<commit_subject>). Every value...

The template (line 1296 of `app/values-explainer/template.html`) wraps the commit subject in
literal parentheses.  A subject like "add real main() tests" makes the visible text
`from commit abc1234 (add real main() tests).`, which contains `()` and fails the check
even though there is nothing wrong with the chart sentences.

### The fix

A pure helper `strip_commit_subject(text, subject)` removes the first occurrence of
`f"({subject})"` — the exact rendered unit — before asserting.  After stripping, the
`()` wrapper is gone and "add real main() tests" leaves no trace.  Every other `()`
in the text (chart sentences, other Provenance text) is unaffected.

The key detail: stripping just `subject` (not the wrapping parens) leaves a bare `()`
behind, which still fails the check.  The helper strips the whole `(subject)` at once.

### New offline tests (CommitSubjectStrippingTests)

Three tests prove the three required properties, each in under a second, no browser:

1. `test_subject_with_parens_passes_after_stripping` — a subject with `()` passes after
   stripping the whole `(subject)` unit; the old assertion (on the un-stripped text) fails.
2. `test_empty_parens_in_chart_sentence_still_fails_after_stripping` — `()` in a chart
   sentence is still caught after the subject is stripped.
3. `test_empty_parens_elsewhere_in_provenance_still_fails_after_stripping` — `()` elsewhere
   in the Provenance block (not the commit subject wrapper) is still caught.

### Verified (checks named)

- `CommitSubjectStrippingTests` — 3 OK, 0 skipped, ~0 s
  (`~/code/fantasy-tools/.venv/bin/python -m unittest tests.test_jeg2110_value_logic_render.CommitSubjectStrippingTests -v`)
- `OpenMathReviewQuestions` — 2 OK, unchanged
- `ValueLogicStates.test_chart_sentences_count_the_charts_there_are` — all 8 states OK,
  Playwright/Chromium, ~1 min
  (`~/code/fantasy-tools/.venv/bin/python -m unittest tests.test_jeg2110_value_logic_render.ValueLogicStates.test_chart_sentences_count_the_charts_there_are -v`)

### Claimed, not confirmed

- Full `ValueLogicStates` suite (gate run); only the one changed test was run here.
- CI gate run (`pr-gate.sh`); deferred to the Lead.
- No changes to `pipelines/` or `app/`.
