# JEG-1812: AI prompt points to a guide page — 2026-12-24

Jeremy, by voice, 2026-12-10: "Is there a way we can make it so when you tell it to copy that link, it copies something short that's just directing the link to an open page that has everything we want the AI to go read?"

Ported from origin/claude/project-thread-6h6y1m commit 1c0386c36 to a fresh branch against main.

## Changes

- `app/next/ai.html`, `connect.html`, `find.html`, `index.html`, `values.html`: "Copy AI prompt" button id changed to `copy-ai-line`; fallback "Chatbot can't open links? Copy the full prompt instead." line added under it (`copy-full` button keeps id `copy-prompt`).
- `app/next/site.js`: `window.DDF.aiGuideLine()` builds the short clipboard line; click handler on `#copy-ai-line` calls it.
- `app/next/styles.css`: `.copy-full` and `.copy-full-note` styles.
- `pipelines/build_root_pages.py`: `roster_text()`, `ai_guide_text()`, `ai_guide_html()`, `write_ai_guide()` functions; `build()` calls `write_ai_guide()` when `connect.html` is a root page.

## Test file

`tests/test_muse_ai_guide.py` — 5 cases matching `AiCopyPointsToGuidePage` from the original test, pulled out separately to avoid a cross-PR dependency on PR A's `test_muse_audit_fixes.py`.

## Adaptation notes

- Original commit used `import html`; main already has `import html as html_lib`, so `ai_guide_html()` uses `html_lib.escape()`.
- `config/roster.json` is not in this branch per the brief ("never touch config/public_build"); `write_ai_guide()` reads it at runtime from the main repo root.
