# 2026-12-24: JEG-1764 Skip to trades (#1628)

Skip to trades in the sticky bar on team.html and explore.html; Optional marks on the Pick players and Pick trading partners
steps. No Skip on partners.html (Jeremy, 2026-12-01).

## What changed after the first gate and review
- The first gate failed on the phone bar height: "Next: pick trading partners" wrapped beside Skip in a wide fallback font. The
  Next label is 13px beside Skip up to 760px wide. The test compares the bar with and without Skip in the same font.
- The review of 0ee5a06c3 found the Optional marks unreadable (contrast 1.52): the step rule in styles.css
  (`.ws-steps span`) outranked `.ws-opt`. The mark now has one rule, beside that one.
- Skip's compact label covers phone landscape too (up to 760px, was 600px).
- A disabled Skip points screen readers to the reason, as Next does.

## Learned
- A test that reads only text passes on an unreadable badge. Check contrast and height for new marks.
- Rerun `make sync-public` before `test_public_site_render`; an older `dist-public/` fails it for unrelated reasons.

## Verified (check named)
- `tests.test_jeg1764_skip_to_trades` (7 tests), including contrast at 375 and 1280, and the bar at 375 and 640 to 700.
- Looked at explore.html at 375, 640 and 1280 wide, and find.html at 1280, on a local build.

## Claimed, not confirmed
- Safe-area padding on a notched phone, and a real screen reader.
