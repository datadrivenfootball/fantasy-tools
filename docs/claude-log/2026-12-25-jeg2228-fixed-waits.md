# JEG-2228: two browser tests wait for the page, not the clock

Both failed on a busy Mac and blocked #2803 on 2026-12-25, on two different heads. Both cover the retired v2 page.

* `test_v2_phone_wide_font_render`: "414: Signal column not visible on first view (None)". It read the table 0.8 s after load;
  `None` means that the table had no rows yet. It now waits up to 20 s for the Signal cell, then measures as before.
* CT-06 in `test_v2_contract_render`: "could not scroll the verdict card off screen at 390 px". It scrolled once and measured
  0.5 s later. If the part of the page below the card came later, the card was stuck on screen. It now scrolls again until the
  end of the page is in view with the card off screen (10 s at most), then waits 0.5 s for the bar and measures as before.

Verified (check named), on the gate's pinned data, one width or one check at a time:

* With every request held 1.5 s, the old wide-font test gives the Mac's exact error and the new one passes. With the Signal column
  pushed out of view, the new one still fails.
* With the page below the card held 1.5 s, the old CT-06 gives the Mac's exact error and the new one passes (2 of 2). With the
  verdict bar hidden, or 3 s late, the new one still fails.
* #2803's failed test passed 4 of 4 when repeated on the same commit and data (`5e3d9b62d`), so #2803 did not cause it.

Claimed, not confirmed: that a late page is what happened on the Mac. It fits both errors and the slow run (277 s against 96 to
124 s in the 21 earlier runs found), but the failed runs themselves left no trace of it.
