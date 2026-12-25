# JEG-2170: snake suggestions favor players likely to reach our pick

Jeremy, 2026-12-24: "A". `recommend` in `app/draft/draft-snake.js` multiplies
each score by the chance the player reaches our upcoming pick, and measures
waiting against what is left after every rival pick before our next one. On the
clock nothing changes. P(gone) is unchanged. See `docs/draft-tool/snake.md`.
