# 2026-12-28 JEG-2263: held source sentence

statusNote() in learn/numbers/numbers.js was always saying "still counted in the
league allocation and the DDF weights" for every held source, regardless of kind.

The fix mirrors app/values-explainer/template.html heldNote() (PR 2868):
- Held trade chart: "the DDF weights and the pie" (always, regardless of ddfSplit).
- Held projection, ddfSplit='charts': "the league allocation and the projections'
  own weights."
- Held projection, ddfSplit not 'charts' or absent: original text unchanged.

Two adjacent spec-reference comments removed to stay inside the first-load byte
budget (net +39 bytes; limit 54 bytes of headroom).
