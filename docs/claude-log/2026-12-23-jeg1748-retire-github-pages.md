## 2026-12-23 - JEG-1748: retire GitHub Pages

Contract: GitHub points only to galleryparkholdings, with no separate GitHub page
to maintain (Jeremy, 2026-12-23).

### Verified (check named)
- Live pages carry no github.io link: `curl` of /, llms.txt, both server cards,
  values, find and connect.
- The signed-in test app (ddf-app.github.io) loads its shared files from the live
  site, not the old one: `curl` of its page.
- Deploy guards and the new address guard: `tests.test_deploy_gate_unconditional`,
  `tests.test_site_single_home`.

### Claimed, not confirmed
- The Cloudflare publish step has not run on GitHub. It needs the two Cloudflare
  secrets and `DDF_DEPLOY_OWNER=github`.

### What changed
- When Actions came back, `pages.yml` resumed publishing a second copy of the
  site to `datadrivenfootball.github.io/fantasy-tools`.
- `pages.yml` now targets the Cloudflare project `ddf`. It publishes only when
  the repo variable `DDF_DEPLOY_OWNER` is `github`; until then the Mac is the only
  publisher. The checks before publishing are unchanged.
- `record-pages-deploy.yml` records nothing while GitHub does not publish.
- Old addresses replaced in live code, agent config and current docs.
  `tests/test_site_single_home.py` blocks new ones and lists what is left.
- Left alone: staging, extension, iOS, `ddf-account`, `get-values` and the
  JEG-1061 harness (open PRs or the signed-in test app own them).
