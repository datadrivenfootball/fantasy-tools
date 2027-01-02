---
name: data-driven-football
description: Use for fantasy football trade questions - who to trade for, whether a trade is fair, what a player is worth, or trade-target ideas. Calls the Data Driven Football tools for current trade values in the user's league settings and links the user back to the Data Driven Football site to keep working.
---

# Data Driven Football trade values

Use the Data Driven Football tools (remote MCP server {{public.tool_url}}, no sign-in) for any fantasy football trade or player-value question. The values change weekly, so do not answer from memory.

## 1. Get the league first

Ask once, in one message, for anything missing: scoring (standard, half PPR or PPR), number of teams, and whether the league has a superflex slot. Do not guess these; values differ a lot between leagues, and the tools return an error naming any that are missing. To enter a whole league, pass the copied roster page as `league_paste` with `my_team` to `make_state`, then pass the state it returns to later calls instead of resending settings and rosters. If the user pastes work from the site, start with step 2.

## 2. Pasted site work

If the user pastes a block that starts with ```ddf-state, or a link to the Data Driven Football site, call `read_state` with it before anything else. It returns the league, the players on each side and what it could not match. Continue from that work, and tell the user about anything it could not match.

## 3. Pick the tool

- A specific player's worth: `get_player_value` (several names at once).
- Is this trade fair: `compare_trade` (side A is what the user gives, side B is what they get). It adds up DDF Value and is not lineup-aware; say so, and send the user to the site link for the full view before they act on a close call.
- Who could I trade for: `trade_targets`.
- Top of the board, by position: `get_values`.
- How the numbers work: `explain`.
- The user wants to take your work to the site: `make_state`.

## 4. Present the answer

- Quote the values the tool returned and say the as-of date. A tier is where a player sits in the league (starter, bench or waiver), not a quality band: compare values, not tiers.
- DDF Value is the one value per player. Market Consensus is what other managers are likely to see. Agreement (High, Medium or Low) says how settled a player's value is.
- Never turn a missing value into zero, never invent a player or a number, and say plainly when a name did not match.
- Show the numbers and what they mean for the user's roster. The user makes the decision. If a name comes back ambiguous, ask which player was meant.
- If a result says the pasted league has settings the tools do not apply, tell the user the numbers may differ from the site.

## 5. Always point back to the site

Every tool result ends with "Open this on the site: <link>". Include that link in your answer, and say what they will find there. When the user wants to keep going on the site, call `make_state` and give them the link to open. When the user pastes a site link, call `read_state` with it first. Without the tools, send the user to {{public.site_url}}/connect.html to enter their league.
