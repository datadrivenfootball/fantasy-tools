# Learn: writing

`learn.html` is the home for Jeremy's own writing: the manifesto and future posts.
Every post is a markdown file shown verbatim; the page adds only UI labels
(dates, reading time, Copy link, Previous/Next).

## Add a post

1. Drop a markdown file in `learn/posts/<slug>.md`, starting with frontmatter:

   ```
   ---
   title: How much is a bench player worth?
   date: 2026-11-12
   slug: bench-player-value
   summary: Optional one or two sentences, only if the author wrote one.
   kind: post
   ---
   ```

   `kind` is `manifesto`, `methodology` or `post`. Paste the text below the
   frontmatter unchanged. If the text starts with a `# Heading`, that heading is
   the page title; otherwise `title` is used.

2. Add an entry to `learn/posts.json`:

   ```json
   { "slug": "bench-player-value", "title": "How much is a bench player worth?",
     "date": "2026-11-12", "kind": "post", "file": "posts/bench-player-value.md" }
   ```

   Add `"pinned": true` to show it as a featured card at the top (the manifesto
   is pinned). Pinned posts keep their order in the file; the rest are sorted
   newest first automatically. `summary` here overrides the frontmatter one; with
   neither, the card shows the post's first paragraph.
   Add `"draft": true` to show a "Draft" tag beside the title in the list, the
   post header and the pager. A listed draft is public; keep unpublished text out
   of `posts.json` (the methodology draft waits in `docs/learn-drafts/` for
   Jeremy's rewrite, decision D6, 2026-11-06).
   Learn's list is the only index; there is no feed.

3. Open `learn.html#/<slug>` to read it. Links are deep-linkable and the index
   is `learn.html` (or `learn.html#/`).

The page fetches the files, so serve the folder over HTTP (for example
`python3 -m http.server 8800` in `03-built-site`); `file://` will not load posts.

## Markdown supported (`learn/render.js`)

Headings, paragraphs, bold/italic, links, images (`![alt](src)`; put image files
in `learn/posts/img/` and reference them as `learn/posts/img/name.png`), inline
code and fenced code blocks, blockquotes, ordered/unordered and nested lists,
horizontal rules, and pipe tables. Raw HTML is escaped, not rendered.

## Sources of the current posts

- `posts/manifesto.md`: verbatim from the fantasy-tools repo's
  `docs/manifesto-mirror.md` (mirror of Jeremy's manifesto Google Doc,
  mirrored 2026-10-10), which is the text rendered at
  https://ddf.galleryparkholdings.com/#writing/manifesto
  (checked word for word on 2026-11-05). Date 2026-10-07 is the date the
  manifesto was stated (`docs/manifesto.md`).

## How we get our numbers (`learn/numbers/`)

The Value pie, Health check, Source build-up and Trace tabs read the live engine that
runs hidden on `learn.html` (`ddf-engine.js` over `TradeValueCurveControls`), at the
reader's league settings or the ones checked in the settings bar. `learn-engine.js`
reads the engine (getInspection, getAllRows, getPublishedMath) and reuses the old
audit tabs' models (`v2/audit-pie.js` AuditPie, `v2/audit-source.js` DDFAuditSource);
`numbers.js` renders. Nothing here computes a value, and there are no snapshot files
(decision D8, 2026-11-06). Routes take `?scoring=&teams=&roster=QB1.RB2.WR2.TE1.FLEX1.SF0.BN7`.
The Full value logic tab frames `value-logic/` (built by `make sync`).

## Page speed: the engine starts on demand (JEG-1762, 2026-11-30)

The Writing tab uses none of the engine, so `learn.html` keeps it in
`<template id="learn-engine">` (`ddf-engine.js` plus what `build_root_pages.py`
injects at `<!-- ddf-engine -->`: the hidden engine page, its scripts, the 1.13 MB
players-data island, and, for this page only, the engine data preloads,
`LAZY_ENGINE_PAGES`). `learn-engine.js` `boot()` puts it into the page once: in the
background after the first Writing render (Jeremy, 2026-11-30, option B: once the page
has loaded, `requestIdleCallback` with a 1.5 s timeout calls `DDFNumbers.prefetch()`,
which loads the engine and the reader's numbers), when a Numbers view needs a number
(`load()`, so `#numbers/...` deep links start it at once), or when the reader hovers,
focuses or touches the "How we get our numbers" tab, whichever comes first: the external scripts are all requested at
once and run in order, and each inline script runs after the scripts before it (the
engine's dataset-health script waits for DOMContentLoaded, then reads
`TradeValueProductData`, so it must not run ahead of `product-data.js`). The template's
data preloads become plain fetches when the fetch-share shim has run, so the engine's
own fetches reuse them and Chrome reports no unused preload. If `render.js` fails,
the window load event shows the Writing error box. The Writing script starts as soon as
`learn/render.js` (async) has run, not at DOMContentLoaded.

Measured cold (`tools/perf/learn_load.py`, local gzip server, 2026-11-30): Writing
text 0.71 s -> 0.36 s on desktop (10 Mbps) and 4.1 s -> 1.3 s on a throttled phone
(1.6 Mbps, 150 ms, 4x CPU); a direct `#numbers/...` link loads as fast as before.
With the background load the engine is ready about 1.1 s (desktop) and 5.7 s (phone)
after the page starts, and opening the Numbers tab after that takes 14 ms / 59 ms.
`tests/test_learn_load_budget.py` keeps engine files, preloads and the island out of
the Writing tab's first load, and checks the background load and the wait-free tab. Anything added to the Writing tab's first view should
stay out of the engine's path; anything the Numbers tab needs from the engine waits
for `DDFLearnEngine.load()`.

## Numbers-tab scripts also load on demand (JEG-2432, 2027-01-02)

`numbers.js` (~94 KB), `audit-pie.js` (~51 KB) and `audit-source.js` (~33 KB) were
previously static `<script defer>` tags in the `<head>`, so browsers fetched them
before the Writing text appeared and they counted against the 450 KB Writing-tab budget.
`build_root_pages.py` now strips those three tags from the `dist/learn.html` head
(`LEARN_AUDIT_SCRIPTS_RE`, `LEARN_NUMBERS_JS_RE`); they load on demand instead.

`learn-engine.js` installs a `/*<private>*/` stub `window.DDFNumbers` before the real
`numbers.js` loads. The stub provides:
- `prefetch()` — called by `warmNumbers()` in `learn.html` on idle after Writing
  renders (option B, Jeremy, 2026-11-30). `prefetch()` calls `loadAll()` which fetches
  audit-pie.js → audit-source.js → numbers.js in serial order (audit-source must be
  ready for numbers.js `init()` to populate the Source build-up tab).
- Early-click listeners — `pointerenter`, `focus`, `touchstart`, and `click` on
  `#tab-numbers`, plus a `hashchange` listener, all start `loadAll()` immediately so a
  reader who reaches the tab before the idle prefetch fires still gets the scripts.
  Keyboard navigation between tabs is wired by `numbers.js init()` and works as soon
  as those scripts land.
- Retry on failure — `numbersLoading` is cleared when a load attempt fails, so the
  next click or hashchange starts a fresh attempt rather than replaying the rejection.
  Errors on user-triggered loads show `#nx-error` ("The live numbers could not be
  loaded. Reload the page to try again."); background prefetch failures are swallowed
  silently.

The public build is unaffected: the stub is inside `/*<private>*/.../*</private>*/`
and is stripped by `build_public_site.py`; `numbers.js` remains a static tag in the
public head as before.

`tests/test_learn_numbers_lazy.py` guards: static tags absent from head; no script
fetched before Writing text; Numbers tab renders by direct link and by click;
early-click (scripts held back, tab clicked, scripts released, `#pie-title` fills);
retry after first `numbers.js` request fails.
