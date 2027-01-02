# Teams paste: what a league's pages hold (JEG-2305)
_2026-12-30_

- ESPN's settings page already names the managers: the "Opposing Teams" menu lists "Team (CODE)" then the manager, for every
  team but ours. The site's rosters reader (`app/next/league-paste.js`) gives team names, and managers only for Sleeper.
- Page chrome defeats counting names: the real Yahoo settings page gives 29 short lines. A count is reported only when it
  comes from a known page shape or is most of the page.
- "4TH" can be a team's code, "4th" is a rank. A code on every third line means three lines a team, whatever the league's size.
- `python -m unittest` with no module names runs the whole repo's tests, and some of them rebuild `dist/` and
  `app/trade-value-chart/` in place. Check the list of modules is not empty before starting a scripted run.
- Long unbroken names pushed the phone sideways in five older places (last sale, sales list, keepers, snake clock and pick
  button, My roster). Team names were short until now; test new places with 40 characters and no spaces.
