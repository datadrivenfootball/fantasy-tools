# JEG-1812: AI prompt points to a guide page — 2026-12-24

Jeremy, by voice, 2026-12-10: "Is there a way we can make it so when you tell it to copy that link, it copies something short that's just directing the link to an open page that has everything we want the AI to go read?"

Ported from origin/claude/project-thread-6h6y1m commit 1c0386c36 to a fresh branch against main, then extended to the public build.

## Changes

- `app/next/ai.html`, `connect.html`, `find.html`, `index.html`, `values.html`: "Copy AI prompt" button id changed to `copy-ai-line`; fallback "Chatbot can't open links? Copy the full prompt instead." line added under the band's row (`copy-full` button keeps id `copy-prompt`). On connect, find, index and values it first sat inside `.ai-in`, a flex row, and was squeezed to a column (review of fc61d2303); it now follows the row.
- Default roster: ten prompt blocks (four private pages, two public prompt files, long and short) typed "WR 3, bench 6" while both sites default to 2 WR, 7 bench, 1 K, 1 DEF. Every prompt now says `{{DEFAULT_ROSTER}}` and both builds fill it from `config/roster.json` (`fill_roster()`). connect.html no longer fills it in the browser. All five private pages now carry the same prompt text, so their pins in `strings.json` are the same.
- `app/next/site.js`: `window.DDF.aiGuideLine()` builds the short clipboard line; click handler on `#copy-ai-line` calls it.
- `app/next/values.html`: the AI band stacks at 900 px, as on connect, find and index. It stacked at 760 px, so at 768 px the intro text was 15 px wide (on main too).
- `app/next/styles.css`: `.copy-full` and `.copy-full-note` styles.
- Private build, `pipelines/build_root_pages.py`: `write_ai_guide()` writes `dist/ai-instructions.html` as static HTML from connect.html's prompt, with the roster from `config/roster.json`.
- Public build, `pipelines/build_public_site.py`: `guide_page()` writes `dist-public/ai-instructions.html` as static HTML from the public `ai.html` prompt, after its string table and addresses. The page is listed in the manifest's `pages`, with its source page in the new `derived` map.
- `pipelines/public_privacy.py`: the two league-paste phrases already allowed inside `#prompt-text` are also allowed, as exact phrases, on `ai-instructions.html` only (`IMPORT_COPY_ALLOWLIST`). Without this the gate's scan reports 7 platform names on the page. Any other platform name there, or one next to a value term, still fails.
- An earlier commit on this branch had a hand-kept `app/next/ai-instructions.html` that filled the page with a script. A reader that runs no scripts got 27 words of it, and it was a second copy of the prompt. It is removed.

## Tests

- `tests/test_muse_ai_guide.py`, in the gate through `tests/registry/jeg1812_ai_guide.txt` (it was in no gate list before): both builds' guides hold their own whole prompt without scripts, no `{{token}}` left, no hand-kept copy, the five copy sections and the copied line.
- `tests/test_public_build.py` `test_ai_guide_reads_without_scripts`: the same on the built `dist/` and public site.
- `tests/test_public_site_render.py` `test_copy_ai_prompt_address_opens`: clicks each of the five buttons on `dist-public/` and opens the copied address.
- `tests/test_public_privacy.py` `test_ai_guide_passes_only_the_prompt_import_phrases`.

- `test_every_prompt_states_the_config_roster` (sources) and `test_prompts_state_the_config_roster` (built `dist/` and public site) read the roster out of every prompt and both guides and compare it with `config/roster.json`.
- `test_ai_band_is_never_squeezed` checks the note and the intro text width on the four pages, 375 to 1280 px, on the public site.

## Open

- From 901 px to about 970 px the intro text is still 130 to 200 px wide on connect, find, index and values, because all four stack at 900 px. On main too. Not changed here.
- The public guide shows `[public DDF tool address]` where the connector address goes, as public `ai.html` does, until `config/public_build/manifest.json` `addresses.tool_url` is set.
