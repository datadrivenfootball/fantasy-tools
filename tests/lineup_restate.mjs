// JEG-2394: runs the switched-off lineup adjustment on made-up players (tests/test_lineup_restate.py).
//   echo '{"bundle":…,"lineup":…,"cases":{name:{slots,teams}}}' | node tests/lineup_restate.mjs
import fs from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const E = require("../app/draft/draft-engine.js"), C = require("../app/draft/draft-core.js"), R = require("../app/shared-value/lineup-restate.js");
const { bundle, lineup, cases, drop = [] } = JSON.parse(fs.readFileSync(0, "utf8"));
const ESPN = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1 };
const list = {}, rank = {}, pos = {}, points = {}, order = [];
bundle.players.forEach((p) => {
  pos[p.key] = p.pos;
  if (p.proj) points[p.key] = E.fantasyPoints(p.proj, E.SCORING_PRESETS.half) / 17;
  if (p.pos === "K" || p.pos === "DST") { list[p.key] = 1; return; }
  if (drop.includes(p.key)) return;
  list[p.key] = p.espn.PPR; rank[p.key] = p.ecr.HALF.rank; order.push(p.key);
});
const out = { list, pos, rank, cases: {} };
Object.entries(cases).forEach(([name, c]) => {
  const league = { teams: c.teams || 12, slots: { ...C.defaultLeague().slots, ...c.slots } };
  const r = R.restate({ list, rank, floor: 1, pos, points, from: ESPN, league, lineup: E.preseasonLineup(lineup), build: c.shared ? undefined : E._valueBuild });
  out.cases[name] = { changed: r.changed, prices: r.prices };
});
process.stdout.write(JSON.stringify(out));
