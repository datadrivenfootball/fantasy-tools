// The league the season judge plays (JEG-2398). One setting, the name of the
// test, picks both the seats the draft fills and the seats the judge starts, so
// the two can't disagree. Every test but retest2 plays round 2's league.
const SEATS = { QB: 1, RB: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1 };
export const SHAPES = {
  wr3: { name: "3 WR, 5 bench", scoring: "yahoo_half", slots: { ...SEATS, WR: 3, BN: 5 } },
  wr2: { name: "2 WR, 6 bench", scoring: "half", slots: { ...SEATS, WR: 2, BN: 6 } }, // what the page opens with
};
export const TEST_NAME = process.env.DRAFT_SEASON_TEST || "planner";
export const SHAPE = TEST_NAME === "retest2" ? SHAPES.wr2 : SHAPES.wr3;
