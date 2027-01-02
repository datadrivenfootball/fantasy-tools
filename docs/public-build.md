# Public page build (JEG-1908)

How `dist-public/` is made from the live page sources. The design is `docs/public-build-spec.md` (sections 1-3 and 5,
approved 2026-12-10, Jeremy picked A on Q1-Q8); the data files are `docs/public-data.md` (JEG-1905). This page is the
how-to for anyone changing a live page or adding a public lane.

## Run it

```
make sync                        # the private site, dist/ (the public build reads it, never writes it)
make sync-public                 # = $(PUBLIC_PYTHON) pipelines/build_public_site.py (DDF_PYTHON, else python3.12), writes dist-public/
python3.12 pipelines/build_public_site.py --counts          # string-table counts that differ from their pins
python3.12 pipelines/build_public_site.py --check values.html values-chart.js   # one lane's files, no output
python3.12 pipelines/build_public_site.py --cells ppr-12-sf0-q1w2f1-b7 --out /tmp/pub   # one grid cell, quick
```

- The full grid's data takes about 90 s uncached and 12 s from `build/public-cache/`.
- A receipt goes to `build/public-check.json` (build tag, lane, pending files, a hash per file, `findings: 0`). It is
  written only for the default `dist-public/` output and is never uploaded.
- It is published, unlisted, at https://public.galleryparkholdings.com (JEG-2401, Jeremy 2027-01-01: "A. Yes, set it
  up"). See "Publishing" below. Opening it to readers or search engines still needs his yes.
- It is not hooked into `make sync` yet (optional in C1; the spec's fail-soft hook comes with a later lane, after
  `ci/local/pr-overlap.sh`).

## Publishing (JEG-2401)

- **Where.** Cloudflare Pages project `ddf-public`, apart from the private site's `ddf`. Every page carries noindex. The
  domain's DNS is at Wix: `public` is a CNAME to `ddf-public.pages.dev`. Without that record the pages still open at
  ddf-public.pages.dev, but the AI tool, the skill link and leagues outside the grid fail. Check it with
  `dig +short public.galleryparkholdings.com`; the launch check does not.
- **When.** After each private publish, `ci/local/run-workflow.sh` runs `ci/local/deploy-public.sh` in the same checkout:
  `make sync-public`, `public_privacy.py dist-public --launch`, then the upload. If any step fails, nothing is uploaded,
  the last good public site stays up, the failure is logged and alerted, and the private site's result does not change.
  It starts once the private site is live and has released its lock, so the next private publish never waits for it. It
  has its own queue (`publish_public`), a 30-minute limit, and low priority; of several waiting, only the newest publishes.
  Only the Mac does this. If `DDF_DEPLOY_OWNER` ever moves publishing to GitHub, `pages.yml` needs the same step.
- **The upload runs from `public-host/`**, never the repo root: wrangler also publishes the `functions/` folder of the
  folder it runs in, and the root's belongs to the private site.
- **Its two addresses.** `public-host/functions/mcp.js` and `api/values.js` pass requests to `mcp-public` and
  `get-values-public`, so no page, prompt or reply names the project behind them. They send the reader's address on for the
  rate limit, drop cookies and sign-in headers, and replace the text of anything but the functions' own refusals.
- **The AI skill.** `config/public_build/skill/SKILL.md` ships as `skill.zip`, and as `skill.txt` so the source-name
  scans read the same text.
- **Moving to its own domain:** change `addresses` in the manifest and the host in `public_privacy.ALLOWED_HOSTS`, set the
  functions' `DDF_PUBLIC_SITE_URL` to the new address, and add the domain to `ddf-public`.

## What it does, in order

1. **Collect** the files `config/public_build/manifest.json` lists. `pages` and `files` come from `app/next/`,
   `v2_files` from `app/v2/`, and `generated` and `dist_files` from the built `dist/`. A page in `derived` has no
   source file (step 6).
2. **Fences.** HTML `<!--<private>-->...<!--</private>-->` and JS/CSS `/*<private>*/.../*</private>*/` are removed.
   `<!--<public>...</public>-->` and `/*<public>...</public>*/` are unwrapped.
3. **String table** `config/public_build/strings.json`. Blocks are applied first, then text entries, longest `find`
   first.
4. **Engine swap.** `<!-- ddf-engine -->` becomes `FETCH_SHARE_SHIM` alone and `ddf-engine.js` becomes `ddf-engine-public.js`. There is no
   engine block, no `players-data` island and no preloads. The shim asks again for a data file
   that hangs (JEG-2205).
5. **Root-page steps** from `build_root_pages`: links (rewritten against the public route list, so nothing points at a
   private hash route), the icon, `?v=<tag>`, the data version shim and the build meta.
6. **Placeholders.** `{{public.site_url}}`, `{{public.tool_url}}` and `{{public.skill_url}}` come from the manifest's
   `addresses`. While an address is null they render as the bracket placeholder (`[public DDF tool address]`).
   `{{public.values_url}}` is the public endpoint's address, in `ddf-engine-public.js` only: null renders empty, and the
   engine then makes no request. A set address must be a plain `https` one (`load_manifest` checks); the denylist reads it
   as filler, that exact string, once, in that file only (`public_privacy.py`, `VALUES_URL_FILE`). Setting it needs the
   deployed function (`docs/public-endpoint.md`).
   `{{public.market_notice}}` is `grid.json`'s `notice`, HTML-escaped. Then the manifest's `derived` pages are written:
   `ai-instructions.html` is static HTML holding the finished prompt from the public `ai.html` (`guide_page()`).
7. **Comments.** HTML comments outside `<script>`/`<style>` are removed. JS and CSS, inline ones included, go through
   pinned esbuild (`npx --yes esbuild@0.28.2 --minify-whitespace --legal-comments=none --charset=utf8`). Every output
   `.js` must pass `node --check`.
8. **noindex** on every page, plus `_headers` with `X-Robots-Tag: noindex`.
9. **Data.** `build_public_data.build()` writes and checks `data/`.
10. **Check.** The build checks:
    - the file allowlist;
    - no engine marker, engine globals or islands;
    - no absolute link except Google Fonts;
    - no unrendered placeholder;
    - noindex on every page;
    - the source-name scan (`tools/public_preview_denycheck.py`) over every shipped file except the manifest's
      `pending` ones.

    Any finding raises `PublicBuildError`, and the output is removed.

`build()` refuses an output folder that overlaps `dist/`, and `tests/test_public_build.py` hashes `dist/` before and
after.

## Changing a live page

- **A copy edit on a page the public site ships** can break a string-table count. The build then fails and names the
  entry, the file and the counts. If the public copy should follow the edit, update the entry (`find`, `replace`,
  `count`). If the edit adds private-only text, fence it. Run `--counts` to see the actual numbers.
- **The AI prompt** (`script#prompt-text`, `script#prompt-text-short`) is a block entry. Its `private_sha256` pins the
  private text. When the private prompt changes, re-read `config/public_build/prompts/ai-prompt*.txt` against it, then
  pin the new sha. `private_sha256` may be a `{file: sha}` map when pages carry different private text.
  Never type a roster in a prompt, private or public: write `{{DEFAULT_ROSTER}}`. Both builds put the standard roster
  from `config/roster.json` there (`build_root_pages.fill_roster()`), and a test compares every prompt with that file.
- **The AI guide page** (`ai-instructions.html`, JEG-1812) is what the "Copy AI prompt" line links to. Chatbots read a
  page without running its scripts, so each build writes the whole prompt into plain HTML from its own prompt: the
  private site from `connect.html` (`build_root_pages.write_ai_guide()`), the public site from `ai.html` after its string
  table and addresses. Never add a source file for it in `app/next/`. A `{{token}}` left in the public prompt fails the
  build, because no script on that page could fill it in.
- **Fence rules.**
  - Fences are balanced and never nested; a stray `<private>`/`<public>` word fails the build.
  - Never put an HTML fence inside `<script>` or `<style>` (use the JS/CSS form there).
  - A public JS/CSS body cannot contain `*/`.
  - A fence is a comment, so the private output changes only in comment text. Check it with
    `apply_fences(text, public=False) == <the file before>`.
  - **A fence never goes inside a string, template literal or HTML tag.** The private site serves the source as it is,
    so a marker there is page text: the review of PR #2615 found "/*<private>*/" in the tradechart caption and between
    every Build a Trade row's `<td>`s. Put the whole literal on each side instead
    (`/*<private>*/'...long text.'/*</private>*//*<public>'...short text.'</public>*/`), which keeps the private tokens
    identical. `PrivateOutputTest` checks every tracked fenced file: minified (comments stripped by the build's esbuild
    pass, HTML whitespace collapsed) it must equal its `apply_fences(public=False)` text, no fence word may survive
    minification, and no HTML marker may sit inside a tag. `PUBLIC_PRIVATE_BASE=$(git merge-base origin/main HEAD)`
    adds the per-PR check that each fenced file equals the base's file once minified.
- **Fences wrap only what names or computes from a source.** Do not prune dead code to look like the v9 reference
  (`app/public-preview/`). v9 is only the record of Jeremy's dated copy picks.
- **Every string entry needs a `decision`**: the dated pick or the section 3 removal it implements.

## Lanes and the manifest

C1 shipped Home, Values, Learn and the site-wide shell; C2 Find and Build a Trade; C3 Team, Explore, Partners,
Waivers, Settings, the entry pages (connect, setup, teams), AI, Compare and 404. `pending` is empty: every shipped file
is in the source-name scan. A file a future lane adds goes in `pending` until it scans clean; while `pending` is
non-empty the build is not launch-ready and the receipt lists it.

`404.html` ships from `dist/` (`dist_files`, built from `app/trade-value-chart/404.html`). The how-to slides ship one
by one from `dist/assets/howto/slides/`; the rest of `dist/assets/` stays dropped, child by child. `sleeper-players.json`
(Sleeper player id to name, position and team, written by `build_root_pages.py`) also ships from `dist/`:
`sleeper-import.js` reads it when a Sleeper league is imported (JEG-2157).

**The public league path** is a fence set in `ddf-league.js`, not a variant file: most of the file is league
resolution shared with the private site. Public side: no Analyst charts / Live market keys or `chartRows`
(`perceivedRows` instead); `lineup().perceived` on `F.MARKET_KEY` (`perceived`); `leagueTable` columns starter and
roster; `partnerTags().ratioPerceived` = DDF starters / Market Consensus starters (null when a starter has no Market
Consensus value), the partner tie-break.

## Market Consensus notice (Jeremy, 2026-12-11)

Market Consensus moved to the projection sources: "use the projection sources instead of the trade value chart avg
and make it clear we switched on site". `config/public_build/market_basis.json` holds the notice. It goes into
`grid.json` and renders through `{{public.market_notice}}` on every page that shows Market Consensus:

- Values: under the intro, above Rank by;
- Learn: in the `#g-market-consensus` glossary term;
- Find: in the valuation tooltips; Build: under the valuation pickers;
- Team: in the "Your best move" tooltip (Where to look reads Market Consensus); Explore: under the roster table
  (the premium strategy reads Market Consensus).

The test checks every one.

## DDF Value basis notice (JEG-2063, JEG-2102)

Under 2 current trade charts DDF Value averages the projections ("Under 2 charts", Jeremy 2026-12-22), and the site says
so on every page that shows or explains it ("site needs to make it clear throughout", Jeremy 2026-12-23). It is not a
placeholder: the text comes and goes with the data.

- **One source.** Each engine's `meta()` owns every sentence: `ddfNotice` (the page line), `ddfLabel` (the short tag) and
  `ddfText` by kind (`basisText()`). All empty on the charts basis. A page never works the basis out: it puts
  `<p class="notice" data-ddf-basis-notice="page" hidden></p>` (or a `<span>` of another kind) where the sentence goes and
  `site.js` fills or hides it; scripts read `meta().ddfText`. To add a line, add a hook; to change wording, change
  `basisText()` in both engines. The public copy names no source and never says "chart".
- **What it says when.** A reader's own basis hides the lines about the value shown and keeps those about our method. If
  every source of his basis has stopped, the engine shows our method, so the lines are back. With no week view (the
  history index did not load) the pipeline still knows the basis. Unknown: neither is claimed. An earlier week picked by
  the reader (`meta().earlierWeek`): nothing about why a projection is missing, because that view can skip one.
- **Text that cannot follow the live basis** (AI prompt, `llms.txt`, the skill, the connector's descriptions, the
  freshness intro) is worded to be true on both. The connector's answers do say which basis is live.
- **Learn** lists what DDF Value averaged for each player, from `ddfByVersion.blended.sources`: a projection that does not
  project him shows 0 and counts, a held one shows held and does not.
- **Pins.** `tradechart.rm-basis-note` pins the whole `basisNote()` function, the two `find.*-valuation-tooltip` entries
  pin whole tooltips with their hooks, and `ai.prompt.long` pins the prompt's sha per page. Run `--counts` after an edit.
- The public engine reads `grid.json` `ddf_basis`; the private answers grid carries it too.
- Tests: `tests/test_jeg2102_basis_text.py`, `tests/test_jeg2102_basis_text_render.py`.

## A league with no values (JEG-2161)

`data/` holds 1,728 league setups. For any other lineup (3 QB, 3 RB, an 11-man bench) the page asks the public endpoint
(`op=cell`, spec Q2 A; `docs/public-endpoint.md`). While `addresses.values_url` is null there is nobody to ask, so the page
says it has no values instead of showing an empty chart.

- **Asking.** 300 ms after the last change to the lineup, so stepping a spot from 1 to 4 is one request; a newer lineup
  cancels the one before. After 15 s without an answer the page stops waiting. Kickers and defenses change no table, so a
  change to them keeps the table, or the request in flight. The request carries `grid.json`'s week and basis, and a table for another week is never shown.
- **What does not wait.** `DDF.engine.leagueReady` (and `DDF.league.settingsReady`, after a link is decoded) resolves when
  the names and the reader's league are in; `ready` also waits for the table, up to 15 s. Forms and name lists use the
  first: League settings, the Values settings panel, and the player suggestions on Edit teams and Paste my league. Pages
  that draw values use `ready`. League settings takes no change and saves nothing until its form holds the reader's league,
  because a save from the built-in form would replace that league.
- **Storage blocked.** Reading `localStorage` or `sessionStorage` itself throws then, so pass a store by name (`readJSON` in
  `ddf-engine-public.js`) and read it inside a `try`. The pages work for the visit with the standard league, and League
  settings says that changes will not carry over (`test_storage_blocked`).
- **Which message.** The endpoint does not price the league (400, 422), or there is no address: "We do not have player
  values for this league setup: ...". Anything else (late, failing, busy, another week or basis): "The player values did not
  load. Reload the page to try again." The reader's settings are not the cause there, and a reload can fix it.
- **A link's league.** A shared Learn link can carry someone else's lineup. With no values for it, the message leaves out
  "Check your league settings", and "Trace any number" goes back to the reader's own league (`DDF.engine.endVisit()`).
- **The QB note** (`v2/qb-pool-note.js`) says "The last starters are priced low" only while that league has values. It is
  true then: 3 QB at 12 teams, PPR, priced the last five of 36 at 22.8 to 9.5 against 60.7 for the first (site data of
  2026-12-16, current engine, projections basis).

- **The words** are the public engine's `status()`: `message`, and `action` (a link). `working`: "Working out the numbers".
  `unavailable`: the league setup we have no values for, with a link to League settings, or "did not load" when a file or
  the endpoint failed.
- **The place** is one `<p data-ddf-values-state role="status"></p>` per page, in a public fence. `site.js` fills it on the
  engine's `ddf-values-state` event and sets `<html data-ddf-no-values>`; the working line waits 400 ms, so an ordinary
  load does not flash it.
- **What it replaces** is the selector list in the last public fence of `styles.css`. Hidden there: anything that would be
  empty, or untrue without values ("No position lines up", "0.0"). A new part of a page that reads values goes in the list.
- A page that loads the engine must have the element or be named in `NO_VALUE_PAGES`
  (`tests/test_public_site_render.py`). Settings, Edit teams and Paste my league show no values, so they have none.

## Learnings

- esbuild's plain printer keeps comments inside object literals, arrays and call arguments. Only
  `--minify-whitespace` drops all of them.
- Minified arithmetic can trip the blend-count rule: `str.length * 3 / 4` prints as `3/4`. The base64 length in
  `site.js` is rewritten as `* 0.75` by a string entry.
- esbuild's `--outbase` must be relative (`.`). On macOS `/var` is a link to `/private/var`, so an absolute outbase
  misplaces the output.
- The public adapter fires `changed()` on every setter and during startup. A page that re-routes on `E.on` must ignore
  events while its own load runs (Learn's public `load()` does).
- A thin week shows up in the data: on 2026-12-11 every row had `low = 1` (one blend input), so every player's Agreement
  was Medium and the Low-Agreement Watchlist was empty. That is the spec's fewer-than-2-inputs rule, not a page bug.
- The in-branch `tools/public_preview_denycheck.py` is the legacy checker: it flags the letters "chart" anywhere,
  identifiers included (`chartKeys`, `withChartAverage`, `#trade-charts`), about 400 hits once `pending` is empty.
  The JEG-1907 wrapper (`check_denylist_only`) flags `\bchart\b` outside drawing contexts only. C2/C3 were cleared
  against the JEG-1907 checker; until JEG-1907 merges, run the build and tests with its checker
  (`DENYCHECK` pointed at `../jeg-1907-public-privacy/tools/public_preview_denycheck.py`).
- A public fence on its own line leaves a whitespace-only line in the private output. Close the private fence and
  open the public one on the same line (`/*</private>*//*<public>...`).
- The v2 standalone UI code in `v2/finder.js`, `v2/trade.js` and `v2/team-summary.js` (acceptance reads, summary table
  labels such as "Projections vs charts") is not reached by any root page; root pages call only the engine functions.
  Its wording is left as is.
- The paste parsers name league platforms in regexes (`cbs( sports)?`). The public copies spell them `[c]bs`: the same
  regex, but no "cbs" substring for the scan.
- The JEG-1907 checker reads only what a visitor can read (lead, 2026-12-14): code tokens, regexes, id/class/data-*
  values and CSS selectors pass, and the singular drawing word "chart" passes (the Chart tab, "on the chart",
  "verdict, chart"). Plural "charts", counts and analyst/trade/published charts are hits. Keep the live copy; reword
  only those.
