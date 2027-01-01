## 2027-01-01 - JEG-2381: one low Razzball star is a label, not a hold

Contract: Jeremy chose "A" on 2027-01-01: "No, just show a warning label. Razzball would still be dropped for two or
more low stars, a zero, or a number that's far too high." Razzball only.

- The pulse's `scrape_validity` is amber for exactly one low star and names him in `signals.low_star`. The hold, the
  section's `validationHold` and the chain status carry the same field, and every page words its label from it, never
  from the summary text.
- Found on the way: an amber hold skipped the checks after it. In the page and in `value_reference`, an amber on a
  source that a divergence review had excluded put it back into DDF Value (the page also skipped a failed source
  validation). get-values did not. Fixed in both, so an amber now gives the same values as no hold.
- `_red_is_stored_side` counted any star as a red about the live chart. One low star no longer does, so a lost
  position in a waiting save still leaves the live chart alone (JEG-1194).
- `curve-widget.js` lists held trade charts only, so it never said Razzball "is lagging". It now has a sentence for
  the low star. The v2 chip did say "Lagging" for Razzball and has its own words for this case.
- Review finding, fixed: "Razzball still counts in DDF Value" was shown even when DDF Value runs on trade charts, or when
  a divergence review left Razzball out. The sentence Jeremy approved is unchanged; its second half now shows only when
  it is true. The chain status carries `excluded` for the review case.

### Verified (check named)
- The rule, the hold to the chain status, and no value change in the three engines: `tests/test_jeg2381_low_star.py`.
- The sentence, the unchanged dot, count and chip, and the page's engine: `tests/test_jeg2381_low_star_render.py`.
- Each part of the fix was taken out in turn and a test failed each time.
- Published data on 2027-01-01: the 12:24Z pulse lists no star outside his range for Razzball (`sentinel_failures` is
  empty), and the same check run on `players.json` finds none. A one-off check, not a test: a real low star must not
  fail the suite.
- Values on that data, branch against main: equal in the page's engine at 12 settings and in `value_reference` at 9.

### Claimed, not confirmed
- The label on the live site: it needs a low star in next season's data.
- After a new Razzball save the label is off until the pulse has read that build and the chain has run again.
