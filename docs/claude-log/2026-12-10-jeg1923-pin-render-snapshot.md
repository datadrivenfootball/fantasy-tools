## 2026-12-10/11 - JEG-1923: the PR gate tests the PR's code on a pinned data snapshot

### Design (2026-12-11 rework)
- `tests/data-snapshot/` holds data only: `fixtures/current/` and `history/`,
  copied from one main commit (`SNAPSHOT.json`). The Dec 10 version also froze
  the built `dist/` and `app/` (site code), so UI PRs' render tests would have
  tested Dec 10 code; that copy is removed.
- `tests/use_data_snapshot.py --apply` runs as a PR-check step before
  `make sync` (preview.yml build and shards, v2-render-test.yml,
  jeg1140-settings-render.yml). It mirrors the snapshot over live data in the
  gate's throwaway checkout, keeping files the PR itself changes.
- Test code and `sync_dashboard_artifacts.py` are unchanged from main, so all
  tests build and read the PR's code as before; only the data is pinned.
- Production (pages.yml, rebuild chain, data jobs) never applies it; the
  preview/pages parity test now fails if pages.yml does, and
  `deploy-cloudflare.sh` refuses a checkout holding `data/.pr-gate-snapshot`.
- Refresh: `make update-snapshot [FROM=<commit>]`, in its own PR.

### Snapshot
- Source: ffd89835f (2026-12-06 23:59Z), the data under the last fully passing
  local gate (ec1e06b4c, 2026-12-07 19:52Z).
