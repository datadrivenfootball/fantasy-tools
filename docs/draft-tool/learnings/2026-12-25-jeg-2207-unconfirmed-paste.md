## 2026-12-25 - Guard `res.me` write against unconfirmed paste for all draft types

**Context**: `readPaste()` in `draft-app.js` calls `applyLeague()`. When the user
has sales recorded, `applyLeague` shows a confirm prompt and returns `undefined`.
The guard was `if (!done && isSnakeDraft()) return;`, which missed auction drafts.

**Lesson**: Any early return that guards state mutation from `applyLeague`'s undefined
return must be a plain `if (!done) return;` — do not gate on `isSnakeDraft()`.
Both auction and snake call `confirmed()` the same way when picks are present.

**Fix**: One-line change: `if (!done) return;` replaces the snake-only guard.
(`commit()` returns a truthy `saveLink()`, so confirmed second clicks still flow through.)
