# Public page build (JEG-1908)

How `dist-public/` is made from the live page sources. The design is `docs/public-build-spec.md` (sections 1-3 and 5,
approved 2026-12-10, Jeremy picked A on Q1-Q8); the data files are `docs/public-data.md` (JEG-1905). This page is the
how-to for anyone changing a live page or adding a public lane.

## Run it

```
make sync                        # the private site, dist/ (the public build reads it, never writes it)
make sync-public                 # = python3 pipelines/build_public_site.py, writes dist-public/
python3.12 pipelines/build_public_site.py --counts          # string-table counts that differ from their pins
python3.12 pipelines/build_public_site.py --check values.html values-chart.js   # one lane's files, no output
python3.12 pipelines/build_public_site.py --cells ppr-12-sf0-q1w2f1-b7 --out /tmp/pub   # one grid cell, quick
```

- The full grid's data takes about 90 s uncached and 12 s from `build/public-cache/`.
- A receipt goes to `build/public-check.json` (build tag, lane, pending files, a hash per file, `findings: 0`). It is
  written only for the default `dist-public/` output and is never uploaded.
- `dist-public/` is not deployed. Deploying it needs Jeremy's yes (spec section 5, PR-E).
- It is not hooked into `make sync` yet (optional in C1; the spec's fail-soft hook comes with a later lane, after
  `ci/local/pr-overlap.sh`).

## What it does, in order

1. **Collect** the files `config/public_build/manifest.json` lists. `pages` and `files` come from `app/next/`,
   `v2_files` from `app/v2/`, and `generated` and `dist_files` from the built `dist/`.
2. **Fences.** HTML `<!--<private>-->...<!--</private>-->` and JS/CSS `/*<private>*/.../*</private>*/` are removed.
   `<!--<public>...</public>-->` and `/*<public>...</public>*/` are unwrapped.
3. **String table** `config/public_build/strings.json`. Blocks are applied first, then text entries, longest `find`
   first.
4. **Engine swap.** `<!-- ddf-engine -->` is dropped and `ddf-engine.js` becomes `ddf-engine-public.js`. There is no
   engine block, no `players-data` island and no preloads.
5. **Root-page steps** from `build_root_pages`: links (rewritten against the public route list, so nothing points at a
   private hash route), the icon, `?v=<tag>`, the data version shim and the build meta.
6. **Placeholders.** `{{public.site_url}}`, `{{public.tool_url}}` and `{{public.skill_url}}` come from the manifest's
   `addresses`. While an address is null they render as the bracket placeholder (`[public DDF tool address]`).
   `{{public.market_notice}}` is `grid.json`'s `notice`, HTML-escaped.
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
  pin the new sha.
- **Fence rules.**
  - Fences are balanced and never nested; a stray `<private>`/`<public>` word fails the build.
  - Never put an HTML fence inside `<script>` or `<style>` (use the JS/CSS form there).
  - A public JS/CSS body cannot contain `*/`.
  - A fence is a comment, so the private output changes only in comment text. Check it with
    `apply_fences(text, public=False) == <the file before>`.
- **Fences wrap only what names or computes from a source.** Do not prune dead code to look like the v9 reference
  (`app/public-preview/`). v9 is only the record of Jeremy's dated copy picks.
- **Every string entry needs a `decision`**: the dated pick or the section 3 removal it implements.

## Lanes and the manifest

C1 (this PR) ships Home, Values, Learn and the site-wide shell (`site.js`, `styles.css`, `analytics.js`,
`legacy-routes.js`, footer and menus). `pending` names what C2 and C3 still own:

- **Pages** (Build, Find, Team, Explore, Partners, Waivers, Settings, the entry pages, AI, Compare, 404) do not ship
  yet. Links to them are allowed.
- **Shared scripts a C1 page loads** but a later lane fences (`v2/finder.js`, `v2/trade.js`, `v2/team-summary.js`,
  `ddf-league.js`, `v2/workspace.js`) ship but are left out of the source-name scan. The build is not launch-ready
  while `pending` is non-empty, and the receipt lists them.

A lane moves its pages from `pending` to `pages`, clears its shared files from `pending`, adds its string entries, and
pins its counts with `--counts`.

## Market Consensus notice (Jeremy, 2026-12-11)

Market Consensus moved to the projection sources: "use the projection sources instead of the trade value chart avg
and make it clear we switched on site". `config/public_build/market_basis.json` holds the notice. It goes into
`grid.json` and renders through `{{public.market_notice}}` on every page that shows Market Consensus:

- Values: under the intro, above Rank by;
- Learn: in the `#g-market-consensus` glossary term.

The test checks both.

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
