# Sign-in and saved leagues (JEG-2283, JEG-2393)

Jeremy, 2026-12-29: "the tool requires the ability to login, have multiple
leagues, and to duplicate one league to the next so that preferences are
copied over." And 2027-01-01: "I want sign in tied to gmail and apple single
sign ins."

**Status 2026-12-30:** the page is wired (sign-in, several leagues, Duplicate).
Production had the table and the redirect address on 2026-12-29. Signed out,
nothing changes: links and localStorage work as before, with no request.
**2027-01-01:** "Sign in" opens the choices: Continue with Google, Continue
with Apple, and the emailed link. Google is on in the project. Apple is not
set up, so its button is not shown ([steps](#setting-up-apple-jeremy)).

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

## Google and Apple: PKCE

The buttons are a plain trip to Supabase's `/auth/v1/authorize` and back.

- **Which buttons show:** pressing "Sign in" reads the public
  `/auth/v1/settings`, and a provider shows only when it is exactly `true`
  there. So Apple appears by itself once it is set up. No answer in 5 seconds,
  or a bad one: the email form alone. Nothing is read before that press.
- **Why PKCE and not a nonce.** The person comes back to the tab they left, so
  PKCE's one weakness (a link opened in another browser) does not apply.

| | PKCE (chosen) | Our own nonce |
| --- | --- | --- |
| What returns in the address | A one-time code, worth nothing without the verifier | The tokens themselves |
| Who checks that this browser started it | Supabase, against the hash sent at the start | Only our script |
| Where the nonce would travel | Not needed | In `redirect_to`, which then no longer matches the exact address on the list |

- **The attempt** is `sessionStorage["ddf:draft:provider"]`: the verifier, the
  time, the beta flags and the draft's own `#s=`. It belongs to one tab, is
  read once and removed before the code is used, and is refused after 10
  minutes. Supabase's own limit is shorter, below.
- **A return this tab did not start** (a stranger's link, a replay, another
  tab) is refused without a request. One that arrives during a real attempt is
  sent with our verifier, and Supabase refuses it. Tokens in the fragment never
  count as a Google or Apple return: they still go through the guard above.
- **Coming back:** `takeRedirect(hash, search)` takes `code` and `error` out of
  the query and the fragment (Supabase puts errors in both), keeps `?beta=`,
  and puts the draft's `#s=` back. The draft comes from the tab and not from
  localStorage, because another tab may have stored a different one meanwhile.
- **Cancelled:** Google returns `access_denied`, Apple
  `user_cancelled_authorize`, both without an `error_code`. With an
  `error_code` it is Supabase refusing.
- **Kept:** only the Supabase session, as for the email link. Google's and
  Apple's own tokens are in the same answer and are dropped unread.
- **`prompt=select_account`** goes to Google. Without it, signing out here and
  in again takes the same Google account with no choice.
- **Config:** none needed. `redirect_to` is the exact address already listed.
- **Limits to know.** Supabase ends an attempt 5 minutes after it starts
  (its source: `defaultFlowStateExpiryDuration`, counted from the start). Someone slower at
  Google or Apple lands on the project's Site URL, the staging page on
  github.io, with an error, because the return address is lost with the
  attempt. The draft is still in the browser; they open the page and try again.
- **Buttons:** marks are the official files, inline. Colors, wording and shape
  follow [Google's](https://developers.google.com/identity/branding-guidelines)
  and [Apple's](https://developer.apple.com/design/human-interface-guidelines/sign-in-with-apple)
  rules. Google asks for Google Sans; the page does not load it, so it is used
  where the device has it, then Roboto or Arial.

### One account per email address

Supabase [links identities with the same email address to one
user](https://supabase.com/docs/guides/auth/auth-identity-linking#automatic-linking),
with no setting to turn on. Only a verified address counts, and [an unconfirmed
identity on that user is removed](https://supabase.com/docs/guides/auth/identities#how-auth-links-identities),
so nobody can claim an address first. An emailed link, Google and Apple with
the same address therefore open the same leagues.

**Apple's Hide My Email gives a different address** (`@privaterelay.appleid.com`),
so it is a different account with no leagues in it. Nothing is deleted: signing
in the earlier way shows them again. Apple asks only the first time, so the
line beside the button says to choose Share My Email. To undo a wrong choice:
Apple Account settings, Sign in with Apple, stop using it for this site, then
sign in again and share the address.

### Google: who can sign in

Google Cloud console, Google Auth Platform, Audience, has a publishing status.
Which one this project has was not checked: it is not visible from outside.

- **Testing:** in general only listed test users, up to 100. Google makes an
  exception for apps that ask only for name, email and profile, which is all
  this page asks for: anyone can sign in, with no list, warning or 7-day limit
  ([Google](https://support.google.com/cloud/answer/15549945)).
- **In production:** any Google account. With only those three, Google does not
  ask for a review first, but the app's name and logo may not show on its
  screen until the brand is verified.
- So Testing should not block anyone today. Publishing is still the safer
  state: adding any other scope in Testing would lock out everyone not listed.
  Google's screen names `iskiybsimubiujwuchsl.supabase.co`, not our site,
  unless the brand is verified or Supabase's paid custom domain is used.

### Setting up Apple (Jeremy)

Checked 2027-01-01 against [Supabase](https://supabase.com/docs/guides/auth/social-login/auth-apple)
and [Apple](https://developer.apple.com/help/account/capabilities/configure-sign-in-with-apple-for-the-web/).
About 30 minutes once the membership is active. No code change is needed.

1. **Membership.** Join the Apple Developer Program at
   https://developer.apple.com/programs/enroll/ : 99 USD a year, on an Apple
   Account with two-factor authentication. Sign in with Apple is [not in the
   free account](https://developer.apple.com/help/account/reference/supported-capabilities-ios/).
2. **Team ID.** At https://developer.apple.com/account , Membership details.
   Copy the 10 characters.
3. **App ID.** Certificates, Identifiers & Profiles, Identifiers, +, App IDs,
   App. Description `Data Driven Football`, Bundle ID (explicit)
   `com.galleryparkholdings.ddf`. Tick Sign in with Apple, as a primary App ID.
   Leave the server-to-server notification address empty. Continue, Register.
4. **Services ID.** Identifiers, +, Services IDs. Description `Data Driven
   Football` (people see this name), identifier
   `com.galleryparkholdings.ddf.web`. Register, open it again, tick Sign in with
   Apple, Configure:
   - Primary App ID: the one from step 3
   - Domains and Subdomains: `iskiybsimubiujwuchsl.supabase.co`
   - Return URLs: `https://iskiybsimubiujwuchsl.supabase.co/auth/v1/callback`

   Done, Continue, Save.
5. **Key.** Keys, +, name `DDF sign in`, tick Sign in with Apple, Configure,
   pick the App ID from step 3. Register. Download the `AuthKey_XXXXXXXXXX.p8`
   file: Apple offers it once. Copy the Key ID. Keep the file in the password
   manager, never in the repo, a ticket or a chat.
6. **Client secret.** On the [Supabase Apple
   page](https://supabase.com/docs/guides/auth/social-login/auth-apple#configuration),
   in Chrome or Firefox (not Safari), use the secret generator: Team ID from
   step 2, Services ID from step 4, Key ID and the `.p8` file from step 5. It
   runs in the browser and makes one long text.
7. **Supabase.** https://supabase.com/dashboard/project/iskiybsimubiujwuchsl/auth/providers ,
   Apple:
   - Enable: on
   - Client IDs: `com.galleryparkholdings.ddf.web` (the Services ID, not the
     App ID; if there are ever several, this one first)
   - Secret Key: the text from step 6, not the `.p8` file

   Save. Redirect URLs need no change.
8. **Check.** On the draft page, Setup, Sign in: the Apple button is there. Sign
   in with it and choose Share My Email.
9. **Every 6 months.** Apple allows the secret 6 months at most, then Apple
   sign-in fails for everyone while the button still shows. Put a reminder at 5
   months: repeat steps 6 and 7 with the same key file.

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

- **Signed out:** the card has one "Sign in" button, which opens the choices.
  The email field used to be there at once; it is one press away now, so that
  the providers are read only for someone who wants to sign in.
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

### The Game plan's first plan

JEG-2303. Held from the first sale until no sale is left (reset or undo), in
`ddf:draft:gameplan`, signed in or not. `draft-gameplan-screen.js` asks
`current()` which draft is open. League settings never decide it: two leagues
can have the same ones.

| The draft was | Its plan is found by |
| --- | --- |
| Open on this page already | `key`, which an id gained later doesn't change |
| Loaded from a link, a reload or "Only in this browser" | Its link. The record keeps a short number for every link the draft has had since its first sale, so an older bookmark works too |
| Opened from the account | The league id, if one of the first five sales is still there. If none is, it was reset on another device |
| Put back with Undo, or on the page when another person signs in | `copyOf`, the key of the draft it came from |

- **None found, with sales already in the draft** (a link or a second device
  part-way through): the tab says there is no first plan and shows only the
  plan from here. Nothing is held until that draft has no sales again.
- **Our team or the lineup slots changed after the first sale:** the plan stays
  held, but is not compared while they differ.
- The record is written right after the draft's own link, so a reload finds
  both or neither. The 12 drafts changed last are kept.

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
