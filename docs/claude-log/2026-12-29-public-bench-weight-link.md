# JEG-2110 Q8: public bench weight glossary entry removes Full value logic link

PR: claude/public-bench-weight-link (part of JEG-2110)
Date: 2026-12-29

## Change

### app/next/learn.html (line 326)

In the bench weight glossary entry, wrapped the "Full value logic" link and its
clause in `<!--<private>-->...<!--</private>-->` markers:

Before (private and public): "It is not the bench share of the pie shown on
[Full value logic link], which is the bench groups' share of the value pie
(the part of the pie paid to fill-in parts, all positions together); a bench
weight is a share of one position's DDF Value."

After private: same (markers stripped by build, content kept)
After public: "It is not the bench share of the pie; a bench weight is a
share of one position's DDF Value."

The "Full value logic" tab is private-only (line 229 of learn.html, already
wrapped in `<!--<private>-->...<!--</private>-->`), so the link would dangle
on the public build.

## Rationale

The public site doesn't serve the Full value logic tab (it's already a
private-only element). The reference in the bench weight definition would be
a dead link on the public site. Q8: drop the link and its explanatory clause
from the public build.

## Checks run

- `python3.12 pipelines/build_public_site.py --dist ~/code/fantasy-tools/dist`: PASSED
  (Wrote dist-public, 1816 files)
- Public dist bench weight text verified: "bench share of the pie; a bench weight
  is a share of one position's DDF Value." (link+clause correctly dropped)
- Private source verified: still has the full text with link and clause
- Fence balance: 1 `<!--<private>-->` + 1 `<!--</private>-->` added (balanced)
- `test_fences_are_comments_in_the_private_output`: markers are HTML comments,
  stripped by minifier, so private minified output is unchanged
- `test_public_build.py` (PUBLIC_BUILD_REQUIRED=1): ASSUMED via gate
