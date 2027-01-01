# Scoring paste: Unicode spaces and wrapped values (JEG-2015, 2026-12-22)

## Unicode spaces in label checks

ESPN (and other platforms) can paste labels with U+00A0 (no-break space) instead of a plain ASCII space — e.g. "2 Point Conversion". JavaScript's `\b` word-boundary assertion does NOT treat U+00A0 as a word boundary separator, so regex-based label predicates silently miss such labels.

**Pattern:** normalize Unicode spaces to ASCII in `norm()` before any string comparison. The three paste parsers (ESPN, Yahoo, Sleeper) each own a `norm()` helper; all three must be updated when adding normalization.

```js
// Add after the \t replacement, before collapsing runs:
.replace(/[   ]/g, " ")
```

## Wrapped values in the ESPN paste parser

The Yahoo and Sleeper parsers both handle the case where a stat's label is on one line and its numeric value on the next (using `_wrappedPastePoints` look-ahead). The ESPN paste parser did not, so such values were silently dropped.

**Pattern:** whenever adding label-to-value matching in a paste parser, also add a look-ahead for the value on the next line. Guard the look-ahead with the same label predicate that gates the same-line match — specifically, do NOT look ahead from a 2PC/bonus label (those map to null from `_espnStatLabel`, so the guard is implicit for ESPN). Push unclaimed bare number lines to `notes`/`unread` rather than discarding them silently.
