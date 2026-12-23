## 2026-12-23: save-link flags (JEG-1958)

- Give each setting one home in the address. Flags live in `?beta=` on the
  site and in the fragment only for preview links. Writing both made the
  fragment win on load, so editing `?beta=` did nothing.
- `history.replaceState(null, "", "#...")` keeps the current query. To drop a
  query param, pass the whole URL.
- `openLink` recomputes, redraws and saves. Set the flags before it does, not
  after it returns, or the board and the link show the wrong ones.
- `decodeLink` already stops at `&`, so `&beta=` after the token needs no
  codec change.
