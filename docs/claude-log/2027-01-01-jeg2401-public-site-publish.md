## 2027-01-01 - The public site has an address and a publish step (part of JEG-2401)

Jeremy, 2027-01-01: "B for now, once fully developed we will cut over to its own site", then "A. Yes, set it up": deploy
`get-values-public` and `mcp-public`, create a second Cloudflare Pages project, connect public.galleryparkholdings.com, and
republish it with each site update. Unlisted: every page keeps noindex. Opening to readers needs a separate yes.

- Addresses set in `config/public_build/manifest.json`; the launch check went from 22 findings to 0 and now runs in the PR gate.
- `public-host/`: a proxy for the two functions, so their project is never named. `ci/local/deploy-public.sh`: build, check,
  upload. It runs after the private publish and cannot fail it or hold up the next one: the review found that it kept the
  private deploy lock while it ran, so it now has its own queue and a time limit.
- A public AI skill (`skill.zip`), which the prompt links to and the launch check requires.
- How it works and how to move it to its own domain: `docs/public-build.md`, "Publishing".

### Verified (check named)
- Live functions, 2027-01-01: replies name no source (`public_privacy.py` over the saved replies: only the value tables'
  decimals), `tools/list` shows the seven public tools, `audit_values` is refused, and a 3-QB table has the shipped shape.
- The private functions' code and deploy dates did not change. Their version numbers went up one, because a function setting was added.
- `tests.test_public_host`, `test_public_build`, `test_public_privacy`, `test_public_tool_names`, `test_deploy_gate_unconditional`.
