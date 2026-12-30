# Sign-in and saved leagues (JEG-2283)

Jeremy, 2026-12-29: "the tool requires the ability to login, have multiple
leagues, and to duplicate one league to the next so that preferences are
copied over."

**Status 2026-12-30:** the page is wired (sign-in, several leagues, Duplicate).
Production had the table and the redirect address on 2026-12-29. Signed out,
nothing changes: links and localStorage work as before, with no request.

| Piece | Where |
| --- | --- |
| Client logic (no DOM, `fetch` passed in) | `app/draft/draft-account.js` |
| The card, the line under the header, which copy is kept | `app/draft/draft-leagues.js` |
| Table, policies, limits | `supabase/migrations/draft_leagues_20261229.sql`, rollback beside it in `rollbacks/` |
| Tests (Node, and real Postgres for the policies) | `tests/test_draft_account.py`; the page, in a browser with a fake server: `tests/test_draft_leagues.py` |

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

## Switched on

1. The migration `draft_leagues_20261229` was applied to production on
   2026-12-29.
2. `https://ddf.galleryparkholdings.com/draft/` was added to Auth, Redirect
   URLs, the same day. For an address that is not listed, Supabase sends the
   tokens to the Site URL instead, which is the staging page on github.io.
3. Still open: the built-in mailer reaches only the Supabase org's members,
   about 2 an hour. Enough for Jeremy; anyone else needs custom SMTP. The page
   says so when an email is refused.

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

## The page

- **Card:** "Your leagues", at the top of Setup. A button per league (the open
  one is pressed), New league, Duplicate, and Delete for the open one. Two
  leagues with one name also show when they were saved.
- **Line under the header, once signed in:** the open league and whether it is
  saved, on every screen but Setup. A problem stays in view while scrolling.
  It replaces the header switcher planned here: the auction header has no
  room for one, and the drawing has none.
- **Results that come back later redraw only those two,** never the board, so a
  save can't disturb what is being typed.
- **Load:** `redirect()` runs first in `init` and in `hashchange`, before the
  flags or the draft read the address. `begin(token)` runs before the first
  save, `start()` after the first draw. Nothing waits for the account.

### How a draft stays with its league

| Stored | Where | Rule |
| --- | --- | --- |
| `ddf:draft:open` | sessionStorage, then localStorage | The league id, version and person, **with the token of the draft it belongs to**. Used only when that is the token being loaded, so tabs with different leagues can't cross |
| `ddf:draft:unsaved:<key>` | localStorage, one per open draft | Written on every change the account has not confirmed. Goes only when the account has that exact draft, or the person presses Delete. Listed as "Only in this browser", to the person who made it only |

Neither is written for someone who never signed in.

### When the page asks

| Case | What happens |
| --- | --- |
| Newer version in the account (another device or tab), and nothing here that is not saved | Does not ask. The newer copy opens, and the page says so |
| Newer version in the account, and changes here that are not saved, found on a save, on load, or on coming back to the page after 30 seconds | "This page" or "Your account", each with its count and last player. The one not chosen is listed under "Only in this browser" |
| Changed while signed out | The same question. By then the page may hold another league, so it is never sent unasked |
| Changed, then the sign-in ran out | Sent after the next sign-in if the version is the same |
| A draft from before signing in, or from a link | "Save it as a league". Opening a league first keeps it in the list |
| Another account signs in | The draft becomes one of theirs only if they save it. The first person's unsaved copy waits for them |
| Import into a saved league that has something in it | Asks before replacing it, unless it is the same league |
| Sign out with unsaved changes | Asks. They stay in this browser |
| Deleted on another device | Says so. This copy can be saved as a new league |
| The browser can't keep a copy | The page does not move to another league |

Failed saves try again after 20 seconds, when the connection is back, on the
next change, or with "Try again".
