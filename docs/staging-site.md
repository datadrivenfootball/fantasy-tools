# Staging site: /staging/ on the DDF address (JEG-1824)

Jeremy, 2026-12-02: "I want a staging site for DDF so that as we make changes, we're able to
audit them first before we push them to the main site", reachable at "a slash staging type of
link", not part of the site's index. Jeremy, 2026-12-02 12:28 UTC: "It doesn't have to be a
random slug. It can just be a name like arc or draft depending on the page. We will promote it
when it is viable. Risks are minimal."

## How it works

| Piece | What it is |
| -- | -- |
| `staging` branch | main plus whatever waits for audit. Changes that should be seen first (public-site fixes, and later the signed-in app and planner) merge into `staging`, never straight to main. `staging` merges `origin/main` in normally (no rebase, no force push) so it never falls behind. |
| Address | https://ddf.galleryparkholdings.com/staging/ is the whole site as built from `staging`. The signed-in app at `/staging/account/` arrives with PR #1681 when that branch merges into `staging`; this tooling does not build it. |
| Build | The deploy builds main into `dist/` and passes its gate, then runs `python3 pipelines/build_staging_site.py build --ref origin/staging`: a throwaway git worktree of `staging`, `DDF_STAGING_BUILD=1 make sync` there, and a copy of its `dist/` to `dist/staging/`. One Pages deploy publishes both. |
| Out of search | Every page under `/staging/` gets `<meta name="robots" content="noindex, nofollow">`; `dist/_headers` sends `X-Robots-Tag: noindex, nofollow` for `/staging/*`; the staging copy's own `robots.txt`, sitemaps and `_headers` are dropped; nothing public links to it. Robots.txt never names the folder, because a Disallow would hide the noindex from crawlers. |
| Promotion | Once audited, the change goes from `staging` to main through the normal review and merge gates. The signed-in app (PR #1681) links its styles and pages one folder up, so the same files work at `/account/` on main. |
| Never holds main | If the staging build fails, the deploy goes ahead with main and no `/staging/` folder, and says so in its log. |

Main's own `make sync` leaves the signed-in app out (`DDF_STAGING_BUILD` unset). The site's links are
relative, so pages under `/staging/` link to other `/staging/` pages.

## Deploy step (ci/local/deploy-cloudflare.sh on main)

Added after the lineage check, before `wrangler pages deploy`:

```bash
# ---- staging copy at /staging/ (JEG-1824); never holds main -----------------
if git fetch -q origin staging && git rev-parse --verify -q origin/staging >/dev/null; then
  python3 pipelines/build_staging_site.py build --ref origin/staging \
    || echo "[deploy-cloudflare] WARNING: staging build failed; this deploy has no /staging/" >&2
fi
```

The deploy script is CI/infra, so the change ships alone with Jeremy's named yes, and every
deploy still needs his yes. No Cloudflare forwarding rule or DNS change is involved:
`/staging/` is a folder in the one Pages project.

## Before the signed-in app works there (after PR #1681 merges into `staging`)

- Supabase Auth redirect allowlist: `https://ddf.galleryparkholdings.com/staging/**`.
- `DDF_STAGING_ORIGINS` includes `https://ddf.galleryparkholdings.com` (the default after the
  next `ddf-account` deploy).
- The DDF ESPN extension already answers `https://ddf.galleryparkholdings.com/staging/*`.

Each of those is Jeremy's yes. See [signed-in-staging.md](signed-in-staging.md).
