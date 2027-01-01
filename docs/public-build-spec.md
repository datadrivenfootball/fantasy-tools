# JEG-1904: public build target, architecture spec (drafted 2026-12-09, approved 2026-12-10)

Part of JEG-1730. This is a spec only. Nothing has been built, committed or deployed.
Repo state read: `809a9555c` (main + PR #1684, merged 2026-12-10 as `5aebce02b`). The v9 wireframe baseline is commit
`08479a897` (its build tag `tv-20261201-1935-08479a897`). Every "v9 swap" below comes from diffing
`app/public-preview/` against `git show 08479a897:app/next/...` (and `app/v2/...`), so drift on live since Dec 1 is not counted as a swap.

Rules this spec follows: never invent concepts, only take sources out (Jeremy, 2026-11-30). Keep live design, copy and
order except where a source is removed (memories "variants keep original design" and "enrich, don't replace"). Every
copy swap below is one of Jeremy's dated picks (v1 to v9 on JEG-1730) or a removal.

## 0. Findings that shape the design

1. **The live pages compute values in the browser from per-source data.** 11 of the 16 root pages carry
   `<!-- ddf-engine -->`. `pipelines/build_root_pages.py` (`engine_block`) injects the whole engine page from
   `build/engine/index.html` (1.3 MB) there: `assets/value-model.js`, `curve-widget.js`, `product-data.js`,
   `comparison-dashboard.js` and `consolidation-index.js`, the `players-data` island (1.1 MB: `espn_ros`,
   `espn_snapshot`, `rz_snapshot`, `cbsros_snapshot`, ...) and `methodology-data`. The engine then fetches
   `assets/comparison-sources-data.json` (1.4 MB of per-source values). So the public build cannot reuse the
   engine. It must swap in a public engine adapter that reads pre-built DDF-only tables.
2. **The repo already has a no-sources variant: `/answers/` (JEG-1543, In Progress).**
   - `pipelines/answer_tables.cjs` runs get-values' own pipeline over a grid of 1,728 settings cells and writes DDF
     outputs only. That takes about 47 s locally, and the result is cached in `build/answers-cache/`.
   - `pipelines/answers_privacy.py` checks banned text, numbers with 3+ decimals, the exact schema, column
     fingerprints against every source column, and a file allowlist.
   - The public build should extend both rather than build a second grid and a second checker (see Q4).
3. **A string table cannot cover most of the v9 diff.** Of the 47 files v9 changed, about 25 are JS, and their changes are
   logic, not copy. For example, `finder.js` judges the partner side on `perceived` instead of `chart_avg` across 4
   chart keys, and `numbers.js` builds the Learn method sentence from `chartWord()`/`chartMix()`. The transform needs
   three tools:
   - a string table for verbatim copy;
   - fences in the live source for markup or code that is private-only or public-only;
   - a public engine adapter that implements the same `window.DDF.engine` API.
4. **The frozen copy already drifts.** Since 08479a897 (8 days), 10 live files changed (`connect-entry.js`, `league-paste.js`,
   `roster-paste.js`, the AI prompt URLs on 5 pages, and others). `app/public-preview/` has none of these changes. This
   confirms the "transform, don't fork" premise.
5. **Some things cannot ship as data at all.**
   - Trade Agreement (the live "Public charts agree" count, mapped 4 = High, 3 = Medium, 2 or fewer = Low) is a count,
     over 4 charts, of `rivalOk` on each chart's own give and receive sums (`finder.js` around line 87). The browser
     cannot work it out without per-chart values, so it must come from a server (feeds JEG-1906).
   - v9 precomputed it only for the example league (`engine/trade-consensus-wide.js`, 389 KB), which does not
     generalize.
6. **The functions read the private site.** `get-values` and `mcp` fetch `comparison-sources-data.json`, `value-model.js`,
   `v2/finder.js`, `v2/ddf-state.js` and the root page's `players-data` island from `DDF_SITE_ORIGIN`. If the private site
   moves behind sign-in at launch (working assumption), both break unless they get another data path (Q6).
7. **No ticket covers the page transform itself.** JEG-1905 is the data allowlist, JEG-1906 the endpoint and JEG-1907
   the gate. Recommendation: add one child ticket, "public page transform" (called PR-C below).

## 1. Where the public pages come from

The public pages are a build-time transform of the same sources the private root pages use (`app/next/*` plus the
`app/v2/*.js` the pages load). They never come from `app/public-preview/`, which stays only as the look-and-copy
reference until parity, then is deleted (PR-F).

**Entry point:** `pipelines/build_public_site.py`, which exposes `build(dist=DIST, out=ROOT/"dist-public", tag=None) -> Path`.
It also runs on its own (`python3.12 pipelines/build_public_site.py`) and through a new `make sync-public` target, which
runs against an already built `dist/`.

**Hook in sync:** in `pipelines/sync_dashboard_artifacts.py` `main()`, directly after the JEG-1543 answers block and before
`apply_site_noindex(DIST)`. It must come after `build_root_pages` and the answers build, because the grid reads the
`dist/assets/*` this run just wrote and can share the answers cache keying. It is fail-soft, like answers:

- On `PublicBuildError`, remove `dist-public/` and print a warning (plus `::warning` when `GITHUB_ACTIONS` is set). The
  private deploy is never blocked.
- With `PUBLIC_BUILD_REQUIRED=1` (set by the gate step), it raises instead of warning.
- With `DDF_PUBLIC_BUILD=0`, the step is skipped (for quick local syncs).

**Steps, in order** (each is a pure function, and the whole build is idempotent for the same tag):

1. **Collect.** Take the file list from `config/public_build/manifest.json` (`pages`, `files`, `v2_files`). This is
   `build_root_pages.ROOT_PAGES`/`ROOT_FILES` minus the dropped list in section 3. Then read each file from `app/next/`
   or `app/v2/`, or from `dist/v2/` for the 3 generated files (`player-status.js`, `nfl-byes.js`, `kdef-names.js`).
2. **Apply fences** (the only edits ever made to live files; the private output is unchanged because fences are comments):
   - HTML: `<!--<private>-->...<!--</private>-->` is removed. `<!--<public>...</public>-->` is unwrapped.
   - JS and CSS: `/*<private>*/.../*</private>*/` is removed. `/*<public>...</public>*/` is unwrapped.
   - Fences must be balanced and are never nested. An unbalanced or nested fence fails the build.
   - Use a public fence where v9 added an element (the Agreement column, the partner card, the `#g-consensus` and
     `#g-market-consensus` glossary terms, the Market Consensus options) or added code (the perceived-key paths in
     `finder.js`).
   - Use a private fence for whatever v9 removed (section 3).
3. **String table.** Apply `config/public_build/strings.json` (section 2) to the fenced text, longest `find` first. Each
   entry pins the exact number of matches per file. Any other count fails the build, so a private copy edit shows up
   loudly instead of leaking.
4. **Engine swap.**
   - Delete `<!-- ddf-engine -->` and replace `<script src="ddf-engine.js"...>` with `ddf-engine-public.js`.
   - Do not add the `players-data` island to `index.html`. `DATA_ISLAND_PAGES` is private only.
   - Do not add engine data preloads.
   - Write the data tables into `dist-public/data/` (section 4).
5. **Shared root-page steps.** Reuse the existing helpers in `build_root_pages`: `rewrite_links` with the public
   `ROOT_PAGES` (freshness is gone), `LOCAL_ASSET` `?v=` stamping, `data_version_script`, `ICON_SITE` and the
   `BUILD_META` tag.
6. **Addresses.** Replace `{{public.site_url}}`, `{{public.tool_url}}` and `{{public.skill_url}}` from the manifest's
   `addresses`. While an address is null, the bracket placeholder stays (`[public DDF tool address]`, as in v9). There
   are no absolute self-links, no canonical and no `og:url`, so the build does not depend on the address.
7. **Comment strip (Q1).**
   - HTML comments are removed outside `<script>` and `<style>`.
   - JS and CSS go through pinned esbuild, run with `npx --yes esbuild@<pin> --minify-whitespace --legal-comments=none`,
     the same way `deploy-cloudflare.sh` runs wrangler. Identifiers are not mangled.
   - Then run `node --check` on every output JS file.
8. **noindex.** While the manifest's `noindex` is true (the default), apply `site_noindex.noindex_html` to every page and
   write `_headers` with `X-Robots-Tag: noindex`.
9. **Check.** Run `pipelines/public_privacy.py` `check_tree(out, bundle)` (section 7). On any finding, raise
   `PublicBuildError`. On success, write a receipt to `build/public-check.json` (build tag, a hash of each file, and
   `"findings": 0`). The receipt stays outside `dist-public/`, so it is never uploaded.

`dist/` is never written by this step. A test hashes `dist/` before and after (section 8).

## 2. Source-neutral string table

There is one file: **`config/public_build/strings.json`**. JSON fits because the repo's other configs in `config/` are
JSON and Python needs no extra dependency to read it.

```json
{"v": 1,
 "entries": [
  {"id": "nav.watchlist", "find": "Buy / Sell", "replace": "Watchlist",
   "count": {"index.html": 3, "values.html": 5, "site.js": 3, "...": 0},
   "decision": "Jeremy 2026-11-27 2B; Watchlist keeps DDF + Agreement only (2026-11-27 'Keep DDF only')"},
  {"id": "ai.prompt.long", "kind": "block", "selector": "script#prompt-text",
   "replace_file": "prompts/ai-prompt.txt", "private_sha256": "<sha of the private block it was written against>",
   "count": {"index.html": 1, "values.html": 1, "find.html": 1, "connect.html": 1, "ai.html": 1},
   "decision": "v2 2026-11-27 AI edits; v3 Market Consensus; v4 Agreement"}
 ]}
```

- `kind` is `text` (the default: an exact literal in HTML text, attributes or JS string literals) or `block` (replace the
  contents of the one element `selector` matches with `replace_file`).
- For a `block` entry, `private_sha256` pins the private text, so any change to the private prompt fails the build
  until someone re-checks the public prompt.
- The public prompts live in `config/public_build/prompts/ai-prompt.txt` and `ai-prompt-short.txt`.
- `decision` quotes the dated pick. Every entry needs one.

**Seed entries** from the v9 diff. The full list must be regenerated in PR-C with a token diff against 08479a897 (the
recipe is in the PR-C notes). These are the user-visible ones:

| # | Where | Live (private) | Public |
|---|---|---|---|
| 1 | all menus and footers, `site.js` MENU_PRE/MENU_POST/VALUE_VIEWS, values tabs, compare.html | Buy / Sell | Watchlist |
| 2 | `site.js` VALUE_VIEWS | Who to buy and sell on your roster | Players whose value is least settled |
| 3 | all pages | `learn.html#numbers/pie` | `learn.html#numbers/trace` (the Value pie tab is dropped) |
| 4 | values overrides | ...ranks by DDF Value and the Buy / Sell lists. | ...ranks by DDF Value and the Watchlist. |
| 5 | index | See where DDF values differ from the trade charts. | See where DDF values differ from what others expect. |
| 6 | index | League-adjusted values built from published sources. | League-adjusted values. |
| 7 | values intro | ...by player rank, with comparable sources and historical context. | ...by player rank, with historical context. |
| 8 | values Rank by | CBS Sports · indexed / Trade chart average · indexed | Market Consensus (`value="mkt"`) |
| 9 | values | Sources (series): / Sources &amp; range | Series: / Series &amp; range |
| 10 | values series | per-source checkboxes | one "Market Consensus" checkbox, title "Market Consensus: what the wider trade market values a player at, not adjusted to your league" |
| 11 | values chart aria | DDF Value and CBS indexed by player rank. | DDF Value by player rank. |
| 12 | values CTA | See where the trade charts are wrong → | See this week's watchlist → |
| 13 | values | Where the trade charts are wrong this week | This week's watchlist |
| 14 | values Watchlist lede | Gap between DDF Value and the trade charts... | Players whose DDF Value is least settled this week: Low Agreement. Each list is ranked by DDF Value. Natural fit checks both teams' starters and roster limits, not acceptance odds. |
| 15 | values legend and tip | Charts: average of the charts' indexed values (3/4 ...) | Agreement: how settled a player's DDF Value is (High, Medium or Low). Tip: "Agreement says how closely the inputs behind DDF Value agree on a player this week. Low means they agree least, so his value can move more than most. Only the label is shown." |
| 16 | values lists | Sell / Your players the charts like more than DDF · top 5 / Buy / League-wide players DDF likes more than the charts · top 5 / Charts, Gap vs charts | Your players / Your Low Agreement players · top 5 / Around the league / Low Agreement players league-wide · top 5 / Agreement |
| 17 | values foot | Charts = the average of the indexed values... | Agreement comes from how closely the inputs behind DDF Value agree; only the label is shown. Values at or below zero are never targets. Natural fit uses the same test as Build a Trade. |
| 18 | values table, card, Find a player (v4) | CBS / Trade chart average / DDF vs CBS columns, source rows | Agreement column, plus a Market Consensus column ("Market" on phones) (public fence) |
| 19 | build, find valuation pickers | Analyst charts / DDF (Projection based) / single charts / Live market / projection groups | DDF and Market Consensus only (v5, 2026-11-30) |
| 20 | build | The verdict, trade charts and trade message appear... | The verdict, chart and trade message appear... |
| 21 | build | Trade charts (h2) | Trade value |
| 22 | build | Picking an option or chart, changing players... | Picking an option, changing players... |
| 23 | build-offer.js | Cites a public trade chart | Cites the numbers |
| 24 | build partner card (v4) | (none) | "Market gain" lead and DDF Value secondary, with the Agreement band and its High/Low lines (pick 1A, 2026-11-27) |
| 25 | find intro | ...at least one trade chart has it even or better for the other team. Averages use 3 sources. | A package only appears here if it looks even or better to the other team. |
| 26 | find explainers | the two valuation explainers | "Which values to judge your side of an offer with. DDF is our value, adjusted to your league. Market Consensus is what the wider trade market values a player at. ..." / "Which values to judge their side with. Market Consensus is what the wider trade market values a player at. DDF is our value. ..." |
| 27 | find fit and section definitions | ...them on the analyst charts / their starters do not get worse on the analyst charts | ...them on market gain / ...on market gain |
| 28 | find filter | Public charts agree; 2 or more / 3 or more / 4 of 4; "Keeps offers where at least this many public trade charts..." | Agreement; High / Medium / Low; "How fair the offer looks to the other manager." |
| 29 | team | ...starter and roster value on DDF and on the analyst charts; select a row... | ...starter and roster value on DDF; select a row... |
| 30 | team | ...in starter value on DDF, and Nth ... on the analyst charts. | ...in starter value on DDF. |
| 31 | team hole | On the analyst charts your player there is about X value below... | Your player there is about X value below the typical player in that slot across your league on Market Consensus. |
| 32 | learn method (`numbers.js`, public fence) | DDF Value is the average of the N trade charts (...) | DDF Value is a blend of expert and market signals, each adjusted to your league: (the rest unchanged) |
| 33 | learn glossary | clause cuts per fidelity spec (Value pie, waiver line, starter line, availability, DDF weights, DDF Value, roles, override, value above waivers, missing, zero) | as in v9 `learn.html` |
| 34 | learn glossary (public fence) | (none) | terms `#g-consensus` "Agreement" and `#g-market-consensus` "Market Consensus" (v4 text) |
| 35 | ai | ...The assistant calls these tools with your league settings. | (sentence dropped) |
| 36 | ai | No tools? Paste mode / If your assistant cannot add MCP tools... / ...since that needs the tools. Where a tool-enabled app... | Assistant can't connect? Paste mode / If your assistant can't connect to DDF... / You will not get live pricing inside the chat this way. An assistant that can connect to DDF can do more. |
| 37 | AI prompt, long and short (5 pages, block) | source names, chart rules, by-source give/receive, audit_values, supabase and private URLs | v9 text: "DDF gives every player one value", Agreement in step 3, "For each trade, give the Agreement band the tool returns.", "DDF Value give/receive/net and the Agreement band", no audit_values, the ALWAYS bullet "DDF Value (never call it market) is the one value per player. Agreement (High / Medium / Low) says how settled it is. ...", address placeholders |
| 38 | caveats.js | Values show what the charts say... | Values show what the numbers say... |
| 39 | ddf-why.js labels | "DDF", "the analyst charts"; "(N public charts)" | "DDF", "Market Consensus"; tag dropped |
| 40 | site.js storage key | `ddf.v2.find-min-charts` | `ddf.v2.find-min-perceived` (fence) |

**Labels for Jeremy:** "Agreement" replaced "Consensus" everywhere in v4 (2026-11-27), at player level and trade level.
"Market Consensus" is the per-player number. "Market gain" is the partner-side number.

## 3. What drops out (from the live tree)

**Routes and files that are never copied** (dropped from the manifest):

| Live | Why |
|---|---|
| `freshness.html`, `freshness-page.js`, and the `site.js` status-dot block that reads `modules/comparison-chain-status.json` | one-stamp rule |
| `value-logic/` (the Learn "Full value logic" iframe) | traces every source |
| `app/next/research/*` and the v2 research posts (`build_v2_page` research) | the research article on each source is private only |
| `ddf-engine.js` and the injected engine block | replaced by `ddf-engine-public.js` |
| `v2/audit-pie.js`, `v2/audit-source.js` (Learn Value pie and Source build-up) | per-source numbers |
| `assets/` (whole), `modules/`, `classic/`, `next/`, `public-preview/`, `answers/`, `draft/` (draft hold), `weekly-signals/`, `waiver-dashboard/`, `connect/` (old AI page), `consolidated-values.json` | private or internal |
| `llms.txt`, `ddf-skill/`, `ddf-skill.zip`, `mcp-server-card.json`, `.well-known/mcp/`, `get-values.openapi.yaml` | private tool surfaces. Public versions come with JEG-1906 (`llms.txt` has 1 hit today) |
| v9 `engine/seed-league.js` | review scaffolding. Live never seeds a league ("no demo labels") |
| `app/next/tradecharts-published.json` | not loaded by root pages. `league-state.js` ships since JEG-1685: `connect.html` and `settings.html` load it |

**Components inside kept pages** (private fence unless noted; selectors are from live `app/next`):

| Page | Drop |
|---|---|
| all | footer and menu link `freshness.html` "Source freshness"; `site.js` `SOURCE_LABEL` names (basis "X only" becomes "custom basis") |
| values | `.vchip[data-for=buy-sell]` Charts chip; Rank-by options `cbs`/`avg`; series checkboxes `#cbs` `#fantasycalc` `#src-avg`; `details.vmore-src` (`#src-usat` `#src-fp` `#src-espn` `#src-cbsros` `#src-razzball`); `details.methodology` (replaced by a link to `learn.html#numbers/trace`); the Buy/Sell "Value comparison" box (`#bs-vals`); `.ov-basis-section` "What DDF Value is built from"; override editor `#ov-mkt` "Charts" row; the CBS / Trade chart average / DDF vs CBS table columns and the player card's source and gap rows |
| build | valuation options beyond DDF and Market Consensus (`#your-valuation`, `#their-valuation`); ANALYST `<th>`/`<td>` on both roster tables; `.chart-pick` (`#ref-chart` "Reference trade chart" plus its explainer, `#chart-warn`, `#chart-live`); `#charts` becomes `#verdict` plus the partner side (public fence); in `build-trade.js`, the "Their analyst-charts coverage" check row and "Offer with the numbers" (pick 2, 2026-11-27); in `tradechart.js`, "Difference by source", "Sources split / Every source agrees", the basis note and the per-source missing note (DDF stays the only row) |
| find | `data-ddf-charts` attribute; `#min-charts` (becomes `#consensus`); `#analyst-note` (becomes `#stamp-note`); valuation options as on build; in offer cards, "· 3/4 public charts" and its link; in the Why panel, the "N of M public trade charts" bullet |
| team | STARTER ANALYST and ROSTER ANALYST columns (`data-sort=analystStarter/analystRoster`), `#analyst-zero`, the `title` about the analyst charts, and the analyst rank clause |
| explore | ANALYST column (`td.mkt`) and the `.prem` marker; colspan 6 becomes 5 |
| partners | the `.cmp` "Same starters on the Analyst charts / Live market" blocks, `.zero-note` and `details.explain` "What these compare"; the tie-break moves to DDF starter / Market Consensus starter (v9, 2026-12-02) |
| learn | tabs and views `#nx-tab-pie` / `#nx-view-pie`, `#nx-tab-logic` / `#nx-view-logic`; in Trace, `#tr-step1`, `#tr-pub`, `#tr-adj`, `#tr-copy-llm`, `#tr-copy-json`, `#tr-llm` and the per-source step text; the `#nx-sources` paragraph; glossary terms `#g-published`, `#g-indexed`, `#g-adjusted`, `#g-ddf-projection`, `#g-analyst-charts`, `#g-live-market`, `#g-charts-buy-sell`, `#g-basis`. Kept: Writing, the manifesto (verbatim), Trace (player picker, DDF Value, rank, settings, Pinned to, Copy permalink), Glossary |
| ai | `section#connect` "Connect the tool" (tool address, per-app tabs, commands, config, skill); `ul.tools`; the "The link holds your league" card. Kept: the Copy AI prompt band, "what you can ask", chat-to-site handoff, Paste mode |
| caveats.js | the "Estimated chart values" item, `chartsText`/`CHARTS_BASE`/`CHARTS_TAIL`, and the `charts` arg |
| shared JS | `ddf-engine.js` record fields `cbs`, `usat`, `fp`, `fc`, `espn`, `cbsros`, `razzball`, `est`, `vawN`, `count`; `finder.js` `CHART_KEYS`/`withChartAverage`/`chart_avg` paths (public: `PERCEIVED_KEY='perceived'`, `withPerceived`; natural rule "looks even or better to them" = their perceived gain >= 0); `ddf-league.js` `chartRows` and the analyst sides; `team-summary.js`/`trade.js` chart series; `v2/player-status.js` `"source":"Sleeper"` key |

v9's own file-level diffs are the worklist for each shared script. They are large: `finder.js` 2,851 diff lines,
`numbers.js` 1,122, `waivers.js` 931, `roster-paste.js` 812, `build-trade.js` 669. Part of that is v9 pruning dead v2
code. The fences must not prune. They wrap only what names or computes from a source, so the private file and the
connector (MCP loads `/v2/finder.js`) behave exactly as now.

## 4. Data allowlist

**What the live root pages load today**, and what the public build does with each:

| File | Loaded by | Source identity or per-source numbers | Public |
|---|---|---|---|
| engine block: `assets/value-model.js`, `curve-widget.js`, `product-data.js`, `comparison-dashboard.js`, `consolidation-index.js` | 11 engine pages | all of the source math, labels and keys | drop |
| `#players-data` island (engine block, and on `index.html` via `DATA_ISLAND_PAGES`) | engine; get-values/MCP read it from `/` | `meta.{espn,rz,cbsros}_snapshot*`, `prior_blend_snapshot`; `players[].espn_ros`, `espn_complete`, `espn_comp_count`, `espn_covered`, ... | drop |
| `#methodology-data` island | engine | combos per source setup | drop |
| `assets/comparison-sources-data.json` | engine | `sources.*`, `_jeg242_transform`, `source_validation`, `espn_zeroed`, `divergence_exclusions` | drop |
| `assets/reference-freshness.json` | engine | `chart_inputs`, `items`, `source_divergence`, `source_validation` | drop (the stamp moves to `grid.json`) |
| `assets/history/index.json`, `week-N.json` | engine (prior week) | `served.{source}`, `sources.{source}` | drop (prior moves to the cells) |
| `assets/lineup-parameters.json`, `lineup-signal.json` | engine | `source` strings | drop (used privately by the grid) |
| `modules/comparison-chain-status.json` | `site.js` dot, freshness | per-source status | drop |
| `players-table-1.json` | `site.js`, `legacy-routes.js`, `waivers-page.js` | none (`"name\|pos\|team\|key"`) | keep; schema-checked |
| `sleeper-players.json` | `sleeper-import.js` | league platform id map | keep |
| `v2/player-status.js` (generated) | injury flag | `"source":"Sleeper"` | keep, without the `source` key |
| `v2/nfl-byes.js`, `v2/kdef-names.js` (generated) | pages | none | keep |
| `learn/posts.json`, `learn/posts/manifesto.md` | learn | none | keep; manifesto sha-pinned and exempt |
| overrides export `ddf-overrides.json` (download) | `values-overrides.js` | `basis` record | keep `{v, basis:{mode:'default'}, values, names}` |

**New public data.** Written by the grid builder to `dist-public/data/`. The browser fetches one cell per settings change.

| File | Keys (exact, in order) | Row fields (exact) |
|---|---|---|
| `data/grid.json` | `v, build, as_of, week, prior_week, held, stamp, cells, mkt_basis, notice` | (`held` is a bool: the whole set is last week's; `stamp` is the one freshness line; `mkt_basis` and `notice` added 2026-12-11, see Market Consensus) |
| `data/players.json` | `v, build, fields, rows` | `key, name, pos, team` (as answers), `status` (roster status label or null, added for JEG-1814, see `docs/public-data.md`) |
| `data/<cell>.json` | `v, cell, build, as_of, week, fields, alloc, bench_share, rows` | `key, ddf, tier, prior, agr, mkt, vaw, sd, low, mkt_sd` (`mkt_sd` is Q7 A's market noise, added in PR B) |

Field notes:

- `ddf`: DDF Value. `prior`: last week's DDF Value at the same cell.
- `tier`: the engine's tier.
- `agr`: `h`, `m` or `l`, Agreement.
- `mkt`: Market Consensus, at 1 dp. Null with fewer than 2 current projection inputs (PR B, 2026-12-11).
- `mkt_sd`: market noise, the standard error of the mean over the same projection inputs, at 1 dp (Q7 A).
- `vaw`: value above waivers, at 1 dp (Q7).
- `sd`: DDF noise, as answers defines it (|charts version − projections version| / 2), at 1 dp. The finder's fit z-test needs it.
- `low`: 0 or 1.
- `alloc` per position: `{direct, flex, superflex, bench, lineup, rostered}`. `bench_share`: `{QB, RB, WR, TE, overall}`.
  Both are DDF model outputs the finder and Learn Trace read (get-values already ships `bench_share`).
- Precision: Q8.

**Removed from what the page records carry:** `cbs`, `usat`, `fp`, `fc`, `espn`, `cbsros`, `razzball`, `est`, `count`
(a count of the blend), `vawN`, `row.values.<source>`, `basis` other than the default, `getInspection`,
`getPublishedMath`, `getCompositeInputs` and `getSourceInfo`. The public adapter serves `getValueInfo()` with one entry,
`perceived`, as v9 did.

**Public engine adapter:** `app/next/ddf-engine-public.js`.

- It lives next to `ddf-engine.js` and is never in the private `ROOT_FILES`.
- Its contract is v9's `app/public-preview/engine/ddf-engine-public.js` API (`ready`, `controls()`, `players()`,
  `player()`, `settings()`, `apply()`, `applyVisit()`, `meta()`, `on()`, `overrides.*`, `basis()`, `basisInfo()`,
  `tradeAgreement()`, `priorWeek()`, `league()`, `buildHref()`, ...) plus a small `TradeValueCurveControls`.
- Two differences from v9:
  - Values change with settings: `apply()` loads the cell for those settings.
  - Position emphasis is not served. v5 (2026-11-30) removed it as an invented concept.
- It maps settings to a cell id with the answers rule `<scoring>-<teams>-sf<n>-q<n>w<n>f<n>-b<n>` (RB 2 and TE 1 fixed).
  For settings outside the grid, see Q2.

**Where the labels are computed (all private, at build or on the server):**

- **Player Agreement.** In the grid builder, per cell, from the engine row's listed (not estimated) adjusted inputs that
  DDF Value used, with stale weeks excluded under the same rule as DDF. Take the coefficient of variation: under 0.09 is
  High, under 0.16 is Medium, anything else Low. A player with fewer than 2 inputs is Medium. These are Jeremy's
  cutoffs, 2026-11-27. Only the letter ships.
- **Market Consensus.** Changed 2026-12-11. Jeremy: "We should use the projection sources instead of the trade value
  chart avg and make it clear we switched on site". In the grid builder, per cell: the mean of the projection sources'
  league-adjusted values, the same inputs as the projections version of DDF Value. Only sources on the current week
  count (DDF's stale rule), listed only, and fewer than 2 inputs gives null (one source's value would ship as it is).
  No trade chart feeds it. `grid.json` carries `mkt_basis: "projections"` and a source-free `notice` from
  `config/public_build/market_basis.json`; JEG-1908 shows the notice on the pages. Only the mean ships.
  (Superseded: the mean of the 4 charts' `indexed` values with an unlisted or estimated chart counted 0, as in v9. In
  a thin week it equalled one chart's published column; see `docs/public-data.md`.)
- **Market gain.** Computed in the browser by the shared finder (`teamFit` on `perceived`) from `mkt`. Nothing is
  precomputed.
- **Trade Agreement.** Server only (JEG-1906). The rule is the live finder's `rivalOkCount` over the 4 charts' indexed
  give/receive sums: 4 is High, 3 is Medium, 2 or fewer is Low (lead decision 2026-11-27, "the original site's own
  measure"). It depends only on the give/get sets and the cell. The site sends a batch of `{cell, trades:[{give,get}]}`
  and gets labels back. When the server cannot be reached, there is no band (v9's null behaviour).

**Grid builder:** extend `pipelines/answer_tables.cjs` with `--profile public`, which writes the public fields and a
`--prior` pass for the week before, through `analysis.ts priorBlock`. Answers and public then share one pipeline path and
one cache (`build/public-cache/`, keyed like `build_answers_pages.cache_key`). The runtime is about 2 × 47 s
uncached. That is not measured yet.

## 5. Output layout and deployment

```
dist-public/                 (gitignored; also /build/public-cache/)
  index.html values.html build.html find.html team.html explore.html partners.html waivers.html settings.html
  connect.html setup.html teams.html learn.html ai.html compare.html 404.html  _headers  icon.jpg
  site.js styles.css actionbar.* caveats.js legacy-routes.js ddf-league.js find-engine.js find-page.js waivers-page.js
  ddf-opportunity.js ddf-why.js ddf-lineup.js injury-flag.js build-offer.js build-trade.js tradechart.* rosterparse.js
  league-paste.js connect-entry.js setup-entry.js teams-entry.js sleeper-import.js espn-import.js analytics.js
  values-chart.js values-buysell.js values-overrides.js values-search.js ddf-engine-public.js
  v2/{finder,trade,team-summary,ddf-value-link,player-status-rule,player-status,nfl-byes,kdef-names,waivers,roster-paste}.js
  learn/{render.js,posts.json,posts/manifesto.md,numbers/numbers.js,numbers/learn-engine.js}
  img/league-id/*  assets/howto/slides/*
  players-table-1.json  sleeper-players.json
  data/{grid.json,players.json,<cell>.json}
```

**Deploy options** (Q5; the address is undecided and the build does not depend on it):

- **A.** A second Cloudflare Pages project (for example `ddf-public`). `ci/local/deploy-cloudflare.sh` gets one more step
  after the private deploy: `wrangler pages deploy dist-public --project-name ddf-public`. That step runs only when
  `build/public-check.json` matches this build's tag and file hashes. The address is attached to the project at launch.
  Nothing about `dist/` or the `ddf` project changes.
- **B.** The same project under a path such as `/public/`. Public and private would share an origin, which makes the
  "private behind sign-in" step and the denylist scope harder.
- **C.** Preview branches of the same project (`--branch public`). It is cheap, but the address ties to the private
  project.

Until launch, `dist-public` is built and checked on every sync but not deployed. It needs Jeremy's yes to deploy, the
same as any deploy.

## 6. Functions: what the public endpoint strips (feeds JEG-1906)

These are separate functions, per Jeremy's pick 5A (2026-11-27): `supabase/functions/get-values-public/` and
`supabase/functions/mcp-public/`. They reuse the private modules through imports and send every reply through an
allowlist serializer. The private `get-values` and `mcp` stay as they are.

**get-values-public reply:**

- Keep: `attribution` ("Data Driven Football", plus the public address when set), `as_of`, `setting`, `league_custom`,
  `week`, `default_week`, `weeks`.
- Keep under `value_context`: `overrides`, `overrides_applied`, `overrides_not_priced`.
- Keep per player: `player_key`, `name`, `pos`, `value`, `tier`, `override`, `pipeline_value`, `injury` (status fields
  only).
- Keep `bench_share`.
- Add per player: `agreement`, `market_consensus`, `prior`.
- Drop: `missing_sources`, `value_context.basis*`, `chart_values`, `chart_indexed`, `ddf_value_charts`,
  `ddf_value_projections`, `injury_source`, `sources_included`, `sources_excluded`.
- Requests: reject `basis` and `include=audit`. `include=series` and `include=prior` return DDF only. Error text must
  not list sources (today line ~590 joins `missing_sources`).
- New `op=agreement`: a batch of trade Agreement labels (section 4).
- New `op=cell`: one off-grid cell in the `data/<cell>.json` shape (Q2).
- CORS is `*` with no credentials, so it does not depend on the address.

**mcp-public tools:**

| Tool | Change |
|---|---|
| `audit_values` | removed |
| `compare_trade` | remove `by_source` and the per-chart rows; return DDF give/receive/net and the Agreement band |
| `find_trades`, `find_trades_league` | `min_rival_edge` described as Market gain; replace per-chart nets and `rivalOkCount` with `agreement` |
| `risers_fallers` | `series` is `ddf_value` only; remove `disagreements` |
| `explain` | the generic method text only (Learn section 2 #32 wording) |
| `get_values`, `get_player_value` | add Agreement. Whether to add Market Consensus is open (v4 note: "the public tool's fields are not settled") |
| `read_state`, `make_state` | links to the public site (`DDF_LINK_BASE`); state carries no basis |
| `tools/list` and server instructions | no denylisted text |

**Data path:** see Q6. Today both functions fetch from `DDF_SITE_ORIGIN`. The public functions must never fetch from the
public site, because it has no engine or bundle.

**Fixtures for the gate:** `tests/fixtures/public_endpoint/*.json`. These are recorded replies to a fixed set of
requests, one per tool and op, and the section 7 checker scans them.

## 7. Denylist gate (feeds JEG-1907)

**Checker:** `pipelines/public_privacy.py`. It generalizes `answers_privacy.py` and `tools/public_preview_denycheck.py`.
The latter becomes a thin wrapper, so `tests/test_public_preview.py` keeps working until PR-F.

| Check | Rule |
|---|---|
| Banned text | the union of denycheck `DENY` and answers `BANNED` (source and publisher names, "analyst", "live market", "trade chart(s)", "indexed", "rescaled", "projection sources", "held source", "chart depth", "ESPN-implied", blend counts such as `n of 4` and `n/4`, `chart [a-d]`, `supabase`, `github.io`, `fantasy-tools`, "source freshness", "buy / sell", island and file names `players-data`, `methodology-data`, `comparison-sources`, `chart_values`, `chart_indexed`, `sources_included`, ...). Keep denycheck's drawing exemptions for "chart". Plus every source the repo pulls (pull_/save_/load_ scripts, `source_probe.POLICIES`, ROS-ranking and audit sources, source hosts under `pipelines/` and `config/`); `tests/test_public_privacy.py` fails when one is missing (JEG-1907 review, 2026-12-14). |
| Chart words | only what a visitor can read counts (lead, 2026-12-14): HTML text, visible attributes (alt, title, aria-label, placeholder, value, content), string and template literals, comments. Code tokens, regex literals, id/class/data-* values and CSS selectors are not checked. Hidden literals (storage keys, event names, ids) pass only from the dated `HIDDEN_STRING_ALLOWLIST`. In visible text the singular drawing "chart" passes only in explicit phrases (the Chart tab, "the chart", "verdict, chart", "Values chart", "landscape chart"); plural "charts", counts and analyst/trade/published charts are hits. |
| League platforms | ESPN, Sleeper, Yahoo, CBS, NFL.com, Fleaflicker and MFL (substring, so `espnId` counts) are allowed only in the entry and import files, matched on exact relative path (`connect.html`, `connect-entry.js`, `setup.html`, `setup-entry.js`, `teams-entry.js`, `league-paste.js`, `rosterparse.js`, `v2/roster-paste.js`, `espn-import.js`, `sleeper-import.js`, `sleeper-players.json`), inside the paste walkthrough / provider toggle blocks (`data-provider`, `data-wv-provider`, `data-walkthrough` elements, lead 2026-12-14), and on the AI prompt's lines (`#prompt-text`) that are about pasting or connecting a league (the same two phrases pass on `ai-instructions.html`, the prompt as plain HTML, JEG-1812). Next to a value term (projections, values, points, rankings, a number; same text run, 80 chars) they are a hit in any file. Digits in URL paths, league or roster IDs (6+ digits) and "step N" are not values (2026-12-14). The user's own league data strings in `sleeper-import.js` (season points, playoff week) pass by exact string (OWN_LEAGUE_DATA_ALLOWLIST, JEG-1907). Code tokens are not checked (as for chart words); always banned in `data/*` and `ddf-engine-public.js`, code included. (JEG-1907 review, 2026-12-14.) |
| Numbers | no 3+ decimal numbers, except the allowlisted columns Q8 exempts |
| Schema | exact keys and row shapes for `data/*` and `players-table-1.json` (section 4) |
| Fingerprints | no cell column (`ddf`, `prior`, `mkt`, `vaw`, `sd`) equals any per-player source column of the same build's bundle on 40% or more of rows (answers rule) |
| Linear-fit fingerprints (JEG-1992) | no `mkt`, `vaw`, `sd` or `mkt_sd` is, at one position, a near-exact linear transform (R^2 >= 0.9999, 10+ players) of one source column at full precision (docs/public-data.md) |
| Files | file allowlist = the manifest; no `.md` except the sha-pinned manifesto; no comments in JS, CSS or HTML |
| Engine | no `<!-- ddf-engine -->`, no `legacyEngine`, no engine globals (`TradeValueModel`, `ValueModel`), no fetch of `assets/` or `modules/` |
| URLs | absolute URLs only to allowed hosts (fonts.googleapis/gstatic, the platform hosts the import scripts call, the analytics host, and the public tool address once set) Protocol-relative `//host` URLs count. `www.w3.org` passes only as an `xmlns` attribute value. |
| Launch check (`--launch`) | the four addresses are real https addresses, not the private site, and stand where the build writes them; no `[public ... address]` placeholder left; the noindex switch matches the manifest |

**Where it runs:**

1. **Build-time:** step 9 of section 1, which is fail-closed for `dist-public`.
2. **Gate:** `tests/registry/public_build.txt`, with `run: PUBLIC_BUILD_REQUIRED=1 python3 -m unittest tests.test_public_build`.
   Use the shortest shard (AGENTS.md says to default to 2, 3 or 4). `ci/local/gate_steps.py` needs no change, because
   registry tests run inside the `preview.yml` test-core step it already reads.
3. **Render (PR-E):** `tests/test_public_site_render.py`, run by the public build step in `preview.yml` (not `tests/registry`, which also runs before live deploys), does the browser view the way
   `test_answers_site.py` does it: every response body plus the DOM.
4. **Pre-launch (required before any public deploy):** run `python3 pipelines/public_privacy.py dist-public --launch`.
   Set the four addresses in `config/public_build/manifest.json` and build first. It fails while `site_url`, `tool_url`,
   `skill_url` or `values_url` is unset, is not a plain https address, is the private site, or is not where the build writes
   it (a build made before the address was set or changed), while a placeholder is left, and when noindex does not match the manifest. PR builds do not
   use the flag, so they keep passing with the addresses unset.
5. **Deploy:** the receipt check in `deploy-cloudflare.sh` (section 5 A).
6. **Endpoint:** the section 6 fixtures are scanned by `tests/test_public_endpoint_privacy.py`.

## 8. Tests and PR order

Tests (all new):

- `tests/test_public_build.py` (no browser). Checks:
  - every string-table entry matches its pinned counts on today's live source;
  - fences are balanced;
  - the build is idempotent;
  - the file allowlist holds;
  - no engine marker or islands;
  - relative links only;
  - placeholders are rendered;
  - noindex is on;
  - `dist/` is byte-identical before and after `build_public_site.build()`.
- `tests/test_public_privacy.py`. The checker must fail each seeded bad variant: a source name in a comment, a 3-dp value,
  an extra JSON key, a fingerprinted column, a private URL, the `players-data` island, a fetch of
  `assets/comparison-sources-data.json`, and an unbalanced fence.
- `tests/test_public_engine_parity` (node).
  - At the default cell and 2 others, the public adapter's `ddf`, `tier` and `prior` equal the private engine rows for
    every priced player.
  - The API surface equals the contract list.
- `tests/test_public_site_render.py` (Playwright).
  - Checks every page at 390 and 1280 with the repo's fixture league (loaded through storage in the test, not seeded on
    the site).
  - Every request stays inside `dist-public`, apart from allowed hosts.
  - Bodies and DOM pass the checker.
  - No console errors and no horizontal scroll.
  - A text diff against `app/public-preview` on v9's 18 views may differ only by data.
- **Private regression on every PR that adds fences.** The existing suites, `tests/test_v2_contract_render.py`,
  `value_check compare` at 0, and no change in the private `dist/` page output apart from comment text.

PR order, one per ticket lane, merged in sequence:

| PR | Ticket | Contents | Needs from this spec |
|---|---|---|---|
| A | JEG-1907 (part 1) | `public_privacy.py`, the bad-variant tests, denycheck as a wrapper | section 7 rules; the section 4 schemas |
| B | JEG-1905 | `answer_tables.cjs --profile public` with prior; `ddf-engine-public.js`; the parity test; `/build/public-cache/` | section 4; answers to Q2, Q4, Q7, Q8 |
| C | new "public page transform" ticket (C1: site-wide, Home, Values, Learn; C2: Build, Find, `finder.js`, `ddf-why.js`, caveats; C3: Team, Explore, Partners, Waivers, entry pages, AI) | `build_public_site.py`, `config/public_build/*`, fences in the live files, the sync hook, `make sync-public`, the registry test, `docs/public-build.md` | sections 1-3; answer to Q1 |
| D | JEG-1906 | `get-values-public`, `mcp-public`, the agreement and cell ops, fixtures. Deploying them is the lead's job, after Jeremy's yes | section 6; answers to Q3, Q6 |
| E | JEG-1907 (part 2) | the render crawl, endpoint scan, receipt-gated second-project deploy step | section 5; answer to Q5 |
| F | JEG-1730 | delete `app/public-preview/`, its sync line and its test, once C and E reach parity | parity evidence from E |

Overlaps:

- C touches `pipelines/sync_dashboard_artifacts.py` (#1681 has touched it before) and `v2/finder.js`, which the MCP
  loads live. Run `ci/local/pr-overlap.sh` before C and D.
- No hot file is touched (`curve-widget.js`, `value-model.js`, `v2.js`).

## 9. Risks and open questions

**Risks:**

- **Public and private behave differently by design.**
  - Offers are judged on Market gain >= 0 instead of the chart count.
  - The finder's "projection-based value does not fall" rule passes, because no projection value ships (v9 default; I
    keep it under the minor-edge-cases rule).
  - Partner tie-breaks use Market Consensus, and Team "best move" can differ (v9: 8.3 vs 20.1).
  - Tests must not assert parity on these.
- **Private copy edits now fail the public build.** That is deliberate: they break a string-table count. Private PR
  authors will have to update `strings.json`, which adds friction to each copy PR.
- **Thin weeks.** When only one input is served (answers shows `low=1` for top players in week 14), DDF Value is that
  one input's league-adjusted value. It is not the published number, so the fingerprint check passes. This falls under
  Jeremy's accepted risk (decision 1, 2026-11-27).
- **Browsers keep separate storage per origin.** Saved leagues on the private site do not carry over to the public one.
- **Gate time** grows by the public grid build (cached).

**Questions** (A was the recommendation in each).

**Decided: Jeremy picked A on all of Q1-Q8 (2026-12-10).** Each option A below is the plan of record, and the B and C
options are kept for the record only.

- **Q1. How the shared JS is neutralized.**
  - **A.** Fences in the live files, plus pinned esbuild (`npx`) to strip comments from the public JS and CSS.
  - **B.** Fences only, with a rule that comments in shared files carry no source names. No new tool, but the comments in
    about 25 files have to be reworded.
  - **C.** Separate public copies of the most entangled scripts. These drift.
- **Q2. League settings outside the 1,728-cell grid.**
  - **A.** The public endpoint computes the cell (`op=cell`). The page shows "working out the numbers" meanwhile.
  - **B.** Hide the numbers with a notice (answers phase 1).
  - **C.** Use the nearest grid cell. This changes the numbers, so I advise against it.
- **Q3. The trade Agreement band.**
  - **A.** The public endpoint returns labels in batches. With no server, there is no band.
  - **B.** No trade band on the public site; only player Agreement.
  - **C.** Derive it from the players' labels. This is a new rule, so I advise against it.
- **Q4. The `/answers/` site (JEG-1543).**
  - **A.** The public build absorbs it: one grid builder and one checker. `/answers/` retires at public launch, and
    JEG-1543's phases 2 and 3 fold into JEG-1906.
  - **B.** Keep both and share only the code.
  - **C.** Pause the public build until answers phase 2 ships.
- **Q5. Deploy target.**
  - **A.** A second Cloudflare Pages project, with the deploy gated on the checker receipt.
  - **B.** The same project under `/public/`.
  - **C.** A preview branch of the same project.
- **Q6. Where the functions get their data once the private site is behind sign-in.**
  - **A.** The runner publishes the bundle and engine files to a private Supabase Storage bucket, and both function sets
    read it with the service role.
  - **B.** A Cloudflare Access service token for the functions.
  - **C.** Leave the private data files public but unlisted. They would still leak.
- **Q7. Value above waivers and market noise.**
  - **A.** Ship `vaw`, plus a 1-dp Market Consensus noise column, so the Values chart and the finder's fit test match
    live. Both get fingerprint checks.
  - **B.** Ship neither (v9: Value above waivers shows n/a, market noise 0).
  - **C.** Ship `vaw` only.
- **Q8. Number precision.**
  - **A.** Full precision for `ddf` and `prior` only, so Build's two-decimal totals match live exactly (v9 fixed an
    off-by-0.1 this way). The 3-decimal rule exempts those 2 columns, which stay fingerprint-checked.
  - **B.** 2 dp.
  - **C.** 1 dp, as answers ships.

**Could not determine (read-only, no builds run):**

- Whether esbuild's whitespace minify keeps every live script valid. `node --check` covers this, but it has not been run.
- The runtime of the grid with prior and extra fields.
- What share of real leagues fall outside the grid.
- Whether live's "Trade chart average · indexed" counts a held chart as 0 or leaves it out, which Market Consensus must
  match. Check `value-model.js` in PR-B. (Answered in PR B: live leaves it out; Market Consensus then moved to the
  projection sources, 2026-12-11.)
- The exact `Buy / Sell` counts per file for entry 1. PR-C generates every count.
