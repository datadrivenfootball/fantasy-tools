## 2027-01-01 - The Game plan test's harness / JEG-2399

**Status:** run 2027-01-01: [result](2027-01-01-jeg-2399-game-plan-result.md). Written before any two arms were compared. The rules are in the [test plan](2027-01-01-jeg-2303-game-plan-test-plan.md).

`tools/draft_gameplan_room.mjs` (what we bid) and `tools/draft_gameplan_run.mjs` (chunks, marks, tables). `node tools/draft_gameplan_run.mjs start` runs or
resumes everything and prints the result. Needs the private JEG-2288 bundle and the fantasy-career-arc repo.

- **Code it reads the plan from:** `draft-plan.js` at adb15e3ab and `draft-gameplan.js` at c50e7145d. Each run prints both, and the summary refuses chunks from mixed code.
- **The mirror is exact.** With the sales copied onto a board state, the Bid to arm buys player for player what JEG-2288's buy limit bought.
- **Made-up prices need the published lists dropped.** `truthWorld()` redraws every price but keeps the real `published` lists, and since JEG-2353 Should sell reads
  those first. Left in, the plan would be priced on a market the rivals never saw. Without them the board holds its opening multiplier on the drawn prices (0.95 to 1.06
  in four draws) instead of opening dollars. Any later test that reads Should sell in a made-up world needs the same step.
- **Say this with the result:** when our values are wrong, Should sell uses an opening multiplier, while the page adds opening dollars. The values-right and real-season drafts use the page's way.

**Where the test plan left room, and what the harness does.** Fixed before any score:

| Open point | Choice |
| --- | --- |
| Same nominations | The same rule, JEG-2288's (the engine's top play, else a rival's draw). The players differ once rosters do |
| We nominate a player we pass on and nobody bids | We get him for $1, as in every mock. He closes the cheapest spot he fits. Stick: 29 times in 10 drafts, all in the last five sales and all $1 bench spots. Follow: 0. On made-up players the review found them worth the same as the players Stick had planned there, in our dollars. The run reports both averages for Stick on real prices; they are not a pass mark |
| Bid to is $0 on a target or backup | $1, as the Game plan shows it. The Bid to arm keeps $0 |
| A rule allows several spots | The one with the highest planned price |
| Real seasons and 2026: which seed | 230301, as JEG-2288 used its first |
| Which spread sizes the run | Follow minus Stick, values wrong. Over 7.5 adds values-wrong drafts only, by JEG-2288's formula |
| Expected price in the miss | The first plan's, as `DraftGamePlan.check` has it |
| A target sold over his Should sell | By the plan the arm was reading at that sale |

**Cost:** CPU seconds a draft, judging included, with the load near 20. Follow 2.1, Stick 0.5, Bid to 0.4 on 2026 prices; Follow 1.2 and Stick 0.2 on a real season.
