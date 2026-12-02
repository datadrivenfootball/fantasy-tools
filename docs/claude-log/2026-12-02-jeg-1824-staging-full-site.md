## 2026-12-02 - JEG-1824: /staging/ previews the whole DDF site from a `staging` branch

Contract: Jeremy's staging site is for auditing any change before it reaches the main site, not
only the signed-in app (relayed from his 2026-12-02 call). Rework /staging/ into a full build of
a `staging` branch, with the signed-in app at /staging/account/. Corrects the scope of
2026-12-02-jeg-1824-launch-gaps.md, which built only the app at /staging/.

### Verified (check named)
- `assemble` copies a built site to dist/staging/, every page noindex, drops the copy's robots.txt,
  sitemaps and _headers, leaves main's pages, robots.txt and sitemap untouched, and writes one
  X-Robots-Tag block for /staging/* while keeping other _headers rules:
  `python3 -m unittest tests.test_staging_assemble`.
- `build --ref` builds in a throwaway worktree with DDF_STAGING_BUILD=1 and removes the worktree
  even when the build fails, leaving dist/ without a staging folder: same test module.
- The app builds at account/ with relative links to the site around it and noindex on every
  page: `python3 -m unittest tests.test_staging_site`.
- Real end-to-end smoke in this cloud checkout:
  `python3 pipelines/build_staging_site.py build --ref HEAD --into <scratch>/dist` ran the full
  `make sync` in a worktree (rc 0) and published 51 pages under staging/. Every one carried
  noindex. No root-absolute link escapes /staging/ except the existing 404 page's
  `/fantasy-tools/`.

### Claimed, not confirmed
- The deploy-script lines in docs/staging-site.md work on the Mac runner. The script lives on
  main, so they are not in this branch.
- Cloudflare Pages applies the _headers block to /staging/*. This follows Cloudflare's docs; it
  was not checked on a live deploy.
- The staging branch's `make sync` on the Mac finds every input it needs. It did here, from
  committed data.
