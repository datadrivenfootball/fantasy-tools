## 2026-12-23 — Save-link flag wiring (JEG-1958 W3)

**What**: wiring a flag module into an existing link codec without
changing the codec itself.

**Pattern**: keep the codec (`draft-core.js decodeLink`) untouched.
The token regex `/(?:^|&)s=([^&]*)/` already stops before `&beta=`,
so `#s=TOKEN&beta=enc` is parsed correctly without any change to core.

**betaFromLink goes in draft-flags.js**: extraction logic belongs next
to the encode/decode helpers, not inline in draft-app.js, so it is
independently testable from Node.

**Flag source priority at init**: fragment beta wins over query beta.
This lets a pasted link (which carries a fragment) override whatever
`?beta=` is in the page's current query string.

**hashchange vs openLink**: the hashchange event needs a different
contract than the Setup "Open" box — hashchange keeps current flags
when no `&beta=` is in the new fragment, while openLink always resets
to the link's flags (default if absent). Handle the difference at the
call site (hashchange handler), not inside openLink.

**Preview mode**: no `history.replaceState` call in preview (sandboxed
frame); carry flags in the fragment only: `#s=TOKEN&beta=enc`.
Normal pages carry flags in `?beta=` (address bar) and in the fragment
for the copy-to-clipboard link.
