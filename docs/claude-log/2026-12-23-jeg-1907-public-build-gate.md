## 2026-12-23 - Public build privacy check and page crawl on every PR (JEG-1907)

Contract: every PR builds the public site, scans it for private source names, and opens each public page in a browser.
The step runs in `preview.yml` only, never before a live deploy. PR #2662, merged as 6e5df60a6.

### Verified (check named)
- `preview` (which runs the new step) and `v2-render` were green on the merged head 60eee6792.
- `tests/test_public_build_gate_bites.py`: a source name planted in HTML, JSON or JS makes the checker fail.
- `tests/test_deploy_gate_unconditional.py`: the step cannot be skipped or its failure swallowed, and the crawl is absent
  from `pages.yml`, the Makefile and the registry.
- Independent review approved. Live deploy: pages.yml target 6e5df60a6 succeeded.

### Claimed, not confirmed
- Branches cut before this merge fail `preview-build` ("No module named tests.test_public_site_render") until they merge
  main. Seen on GitHub, not covered by a test.
- The public site itself is not published. Its deploy step needs an address and Jeremy's yes.
