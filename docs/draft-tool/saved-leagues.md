# Sign-in and saved leagues (JEG-2283)

Jeremy, 2026-12-29: "the tool requires the ability to login, have multiple
leagues, and to duplicate one league to the next so that preferences are
copied over."

**Status 2026-12-29:** foundation only. The migration is not applied and the
page does not load `draft-account.js` yet. Signed out, nothing changes: links
and localStorage work as before.

| Piece | Where |
| --- | --- |
| Client logic (no DOM, `fetch` passed in) | `app/draft/draft-account.js` |
| Table, policies, limits | `supabase/migrations/draft_leagues_20261229.sql`, rollback beside it in `rollbacks/` |
| Tests (Node, and real Postgres for the policies) | `tests/test_draft_account.py` |

## Sign-in: implicit email link, with a guard

Supabase Auth on the existing project, publishable key, no new library: the
page needs a few small HTTP calls, and supabase-js would add a third-party
script with access to the session.

| | Implicit (chosen) | PKCE |
| --- | --- | --- |
| Link opened in another browser (mail apps on a phone) | Works | Fails: the code verifier is in the first browser |
| What returns in the address | Tokens in the fragment | A one-time code in the query |
| A stranger's link signing you in to their account | Possible, so guarded (below) | Blocked |

- **Guard:** the page remembers the address it sent a link to, for an hour. A
  link for any other address, or in another browser, is held and
  `finishSignIn()` returns `confirm` with the address, so the page asks "Sign
  in as x?" before saving anything.
- **Fragment:** the page keeps its draft in `#s=`. The redirect address has no
  fragment, so the draft comes back from localStorage. `takeRedirect(hash)`
  must run before anything else reads the hash; it returns `clean`, which has
  no sign-in part and keeps `#s=` when both are there.
- **Tokens** are only in `localStorage["ddf:draft:session"]` and request
  headers. localStorage, not sessionStorage as on staging: the link opens a
  new tab, and this origin is not shared with other people's pages.
- **Later option:** a 6-digit code in the same email avoids both the redirect
  and the other-browser problem. It needs `{{ .Token }}` in the project's two
  email templates, which staging shares.

## Switching it on (each needs Jeremy's yes)

1. Apply the migration after its high-risk review.
2. Add the redirect address `https://ddf.galleryparkholdings.com/draft/` to
   Auth, URL Configuration, Redirect URLs. **Before the page offers sign-in:**
   for an address that is not listed, Supabase sends the tokens to the Site
   URL instead, which is the staging page on github.io.
3. Email: the built-in mailer reaches only the Supabase org's members, about
   2 an hour. Enough for Jeremy; anyone else needs custom SMTP.

## Who can do what

- anon: nothing, on the table or its function.
- Signed in: only rows with their own id. They can write `name` and `state`
  only, by column grant. The policies and the trigger each also stop a row
  moving to another person.
- Limits in the database: 256 KB per state, 50 leagues per person.
- Sign-up is open in this project. A stranger who signs in gets their own
  empty list, plus what any signed-in user can already read: read 2026-12-29,
  that is the same `public` tables anon reads and one more, `players`.
- A script running on the page could read the session. Keep escaping every
  pasted or imported string, and add no third-party scripts.

## Two devices

Every update raises `version`. A save names the version it started from, so a
stale one matches no row; the client then reads the row and returns
`conflict` with the other copy. `createSaver` runs one save at a time, so
quick changes on one device never conflict with each other, and stops after a
conflict until the person picks a copy.

## What Duplicate copies

Source of truth: `DUPLICATE_STATE` and `DUPLICATE_LEAGUE` in
`draft-account.js`. A test fails when `normalizeState` gains a field that is
not listed.

| Copied | Cleared |
| --- | --- |
| Teams with their managers and budgets, how teams are shown, my team, budget, minimum bid, slots, scoring and its label, import notes, where each setting came from, platform | `picks` (sales, snake picks, keepers entered as sales) |
| Value overrides and their unit, inflation choice, pasted analyst rankings, manual targets and fades | `league.leagueId`: it names the original league on its site |
| Past auctions (`tend`), including the keepers listed in them | |
| Snake draft type, round-1 order, third-round reversal | |

The name becomes the one given, or "<name> copy".

## Page wiring (second pass)

- `index.html`, `build_draft_page.py` `PAGE_FILES`: load `draft-account.js`
  after `draft-core.js`.
- `init`: first, before the flags and `loadState` read the hash, call
  `takeRedirect(location.hash)`; if found, `history.replaceState` to the page
  address plus `clean`. After the first render, call `finishSignIn()`.
- `hashchange`: the same `takeRedirect` check before the `#s=` check.
- `saveLink`: after the localStorage write, and only for the newest save, call
  `saver.push(app.state)` when a saved league is open. Do not wait for it.
- `openLink`: a link opens as an unsaved draft: drop the saver, so it can not
  overwrite the open league.
- `loadState`: remember `{id, version, userId}` of the open league in
  localStorage. On load, `get` it: if the versions match keep the local copy
  and push it, otherwise ask which to keep.
- League switcher: in the header, before Copy link, shown only when signed in.
  Wait for the running save before switching.
- Setup: a "Your leagues" card at the top of `setupHtml` with sign-in, then
  the list with Open, Duplicate and Delete (through the existing `confirmed`
  two-step). The conflict choice goes there and in the toast.
