# JEG-2342: injury flag on by default

Date: 2026-12-30

- `app/draft/draft-flags.js`: `news` joins `DEFAULT_ON`. Every page load now
  asks for the injury history once; before, only `?beta=news` links did.
- `?beta=none` still turns it off with the other panels. Old `?beta=news` links
  still work, and new save links no longer carry `news`.
- No price, rank, bid or saved draft changes.
- Tests: flag expectations updated for the new default. The render suite's
  "off" cases use `?beta=none`, and a new case checks the plain page. The
  saved-leagues fake server keeps the injury read apart from account calls, and
  a new case checks that it never carries the sign-in.
