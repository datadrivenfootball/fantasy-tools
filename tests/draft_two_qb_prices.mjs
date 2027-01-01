// JEG-2394 reproduction: what Should sell reads for QBs as QB demand grows, and what the same
// functions give when they are fed superflex lists. Changes no price: it only calls the board's code.
//
//   synthetic (what the test runs):  echo '{"bundle":…,"lineup":…}' | node tests/draft_two_qb_prices.mjs
//   real lists (local, never committed: third-party numbers):
//     node tools/draft_bundle.mjs --out B.json
//     node tests/draft_two_qb_prices.mjs --bundle B.json --espn ESPN.json --fp FP.html [--names]
//   ESPN.json is the raw response of ESPN_URL; FP.html is half-point-ppr-superflex-cheatsheets.php.
import fs from "node:fs";
import { createRequire } from "node:module";
import { parseFpEcr } from "../supabase/functions/draft-pull/parse.js";

const require = createRequire(import.meta.url);
const E = require("../app/draft/draft-engine.js"), C = require("../app/draft/draft-core.js"), D = require("../app/draft/draft-data.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const SHAPES = { one: {}, two: { QB: 2 }, superflex: { SUPERFLEX: 1 } };
const SKILL = ["QB", "RB", "WR", "TE"];

let bundle, lineup, lists = null; // lists: {key: {ecr, dollars}} from superflex rooms
if (arg("bundle")) {
  bundle = JSON.parse(fs.readFileSync(arg("bundle"), "utf8"));
  lineup = JSON.parse(fs.readFileSync(new URL("../config/lineup_parameters.json", import.meta.url), "utf8"));
  const id = (name, pos) => D.normName(name) + "|" + pos, by = {}, POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE" };
  const at = (k) => (by[k] = by[k] || {});
  if (arg("espn")) JSON.parse(fs.readFileSync(arg("espn"), "utf8")).players.forEach(({ player: p }) => {
    const r = p.draftRanksByRankType && p.draftRanksByRankType.SUPERFLEX;
    if (r && POS[p.defaultPositionId]) at(id(p.fullName, POS[p.defaultPositionId])).dollars = r.auctionValue;
  });
  if (arg("fp")) parseFpEcr(fs.readFileSync(arg("fp"), "utf8"), "HALF", bundle.season).rows.forEach((r) => { at(id(r.player_name, r.pos)).ecr = r.rank_overall; });
  lists = Object.fromEntries(bundle.players.map((p) => [p.key, by[id(p.name, p.pos)] || {}]));
} else {
  ({ bundle, lineup, lists = null } = JSON.parse(fs.readFileSync(0, "utf8")));
}

// The same bundle with each skill player's one-QB rank and dollars replaced by the superflex ones.
function withLists(b) {
  return { ...b, players: b.players.map((p) => {
    if (!SKILL.includes(p.pos)) return p;
    const l = lists[p.key] || {}, rank = l.ecr == null ? {} : { rank: l.ecr };
    return { ...p, ecr: { STD: rank, HALF: rank, PPR: rank }, espn: { STD: l.dollars, PPR: l.dollars } };
  }) };
}

// -> {key: {sell, bid, market, platform}} before the first sale.
function start(slots, swap) {
  const league = C.defaultLeague();
  Object.assign(league.slots, slots);
  const s = C.normalizeState(C.newState(league)), model = C.buildModel(bundle, s.league, s.overrides, lineup);
  if (swap) { // Ours stays as it is: only the two room lists move.
    const room = C.buildModel(withLists(bundle), s.league, s.overrides, lineup).prices;
    model.prices = { ...model.prices, market: room.market, platform: room.platform, published: room.published };
  }
  const b = C.board(s, model), es = C.engineState(s, model, b.derived), out = {};
  Object.keys(model.pos).filter((k) => SKILL.includes(model.pos[k])).forEach((k) => {
    out[k] = { pos: model.pos[k], sell: E.opponentModel(es, k, {}).clearing, bid: b.rows[k].buyLimit,
      market: model.prices.published.market[k] ?? null, platform: model.prices.published.platform[k] ?? null };
  });
  return out;
}

const out = {};
Object.entries(SHAPES).forEach(([name, slots]) => { out[name] = start(slots, false); });
if (lists) ["two", "superflex"].forEach((name) => { out[name + "_lists"] = start(SHAPES[name], true); });

if (!arg("bundle")) process.stdout.write(JSON.stringify(out));
else {
  const sum = (o, pos, f, n) => Object.values(o).filter((r) => r.pos === pos).map((r) => r[f] || 0).sort((a, b) => b - a).slice(0, n).reduce((t, v) => t + v, 0);
  Object.entries(out).forEach(([n, o]) => console.log(n.padEnd(16), "top-24 QB total: Should sell", sum(o, "QB", "sell", 24).toFixed(0), " Bid to", sum(o, "QB", "bid", 24).toFixed(0),
    "| all Should sell over $1, top 180:", Object.values(o).map((r) => (r.sell || 1) - 1).sort((a, b) => b - a).slice(0, 180).reduce((t, v) => t + v, 0).toFixed(0)));
  if (process.argv.includes("--names")) {
    const names = Object.fromEntries(bundle.players.map((p) => [p.key, p.name])), cols = Object.keys(out);
    const show = (pos, n) => Object.keys(out.two).filter((k) => out.two[k].pos === pos).sort((a, b) => out.two[b].bid - out.two[a].bid).slice(0, n)
      .forEach((k) => console.log(names[k].padEnd(22), cols.map((c) => c + " " + Math.round(out[c][k].sell) + "/" + out[c][k].bid).join("  ")));
    console.log("\nShould sell / Bid to"); show("QB", 30); show("RB", 6); show("WR", 6); show("TE", 3);
  }
}
