## 2026-12-04 - JEG-1850 draft packager start-here list

Contract: make `draft/start-here.txt` from `tools/package_unlisted_draft.mjs` list the files the `/draft/` package actually serves, at their served paths, and name the file that holds the Supabase publishable key. Scope is the start-here text only; which scripts the package bundles is unchanged.

### Verified (check named)
- `node --test tests/test_jeg1827_unlisted_paths.js`: 26/26 pass. The packager test now asserts that the start-here file list equals the files in the built package, and that it does not place the key in draft-app.js.
- The same test fails (25 pass, 1 fail) with main's packager restored, so the new assertion catches the old list.
- `node tools/package_unlisted_draft.mjs origin/claude/draft-phase1 <out>`: 17 files. The start-here list has the same 17 entries, including `draft/vendor/*.js` with their source paths, `_headers`, `start-here.txt` and `unlisted-manifest.json`.
- `git show origin/claude/draft-phase1:app/draft/draft-data.js`: the publishable key is defined there (draft-app.js only calls `loadSupabase`).

### Claimed, not confirmed
- The live `ddf-draft` deploy still serves the old start-here text until the package is rebuilt and redeployed. No redeploy is part of this PR.
