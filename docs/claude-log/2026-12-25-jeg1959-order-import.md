# JEG-1959: draft order from Sleeper and ESPN

Loading a league link now also reads the snake order. `draft-league.js` adds
`league.draft`; `draft-app.js` uses it when a league loads in a snake draft, or
when Snake is chosen after loading one. The page says where the order came from,
or why there is none. See `docs/draft-tool/snake.md`.
