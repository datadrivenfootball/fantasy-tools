// Made-up players and rooms for tests/test_draft_two_qb_v2.py (JEG-2394, version 2).
import fs from "node:fs";
import { createRequire } from "node:module";
import * as V from "../tools/draft_two_qb_v2.mjs";
const require = createRequire(import.meta.url), C = require("../app/draft/draft-core.js"), E = require("../app/draft/draft-engine.js"), R = require("../app/shared-value/lineup-restate.js");
const lineup = JSON.parse(fs.readFileSync(new URL("../config/lineup_parameters.json", import.meta.url), "utf8"));
const N = { QB: 36, RB: 70, WR: 80, TE: 30 }, TOP = { QB: 22, RB: 19, WR: 18, TE: 13 }, DROP = { QB: 0.35, RB: 0.22, WR: 0.17, TE: 0.3 };
const bundle = { players: [] }, dollars = {}, rank = {}, pos = {}, keyOf = (k) => ({ key: k, pos: pos[k] });
Object.entries(N).forEach(([p, n]) => { for (let i = 0; i < n; i += 1) { const key = p + i, ppg = Math.max(1, TOP[p] - DROP[p] * i);
  pos[key] = p; dollars[key] = Math.round(Math.max(0, (p === "QB" ? 22 : p === "TE" ? 20 : 58) - i * (p === "QB" ? 3 : 1.7)));
  bundle.players.push({ key, name: key, pos: p, proj: { rec: p === "TE" ? 60 - i : 0, rec_yds: ppg * 170 - (p === "TE" ? 10 * (60 - i) : 0) }, vegas: null, ecr: {}, espn: {} }); } });
Object.keys(dollars).sort((a, b) => dollars[b] - dollars[a]).forEach((k, i) => { rank[k] = i + 1; bundle.players.find((p) => p.key === k).ecr = { PPR: { rank: i + 1 }, HALF: { rank: i + 1 } }; });
const SLOTS = { QB: 1, SUPERFLEX: 0, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 7 };
const run = (slots, bonus = 0) => { const points = {}, leaguePoints = {}; bundle.players.forEach((p) => { points[p.key] = E.fantasyPoints(p.proj, { rec: 1 }) / 17; leaguePoints[p.key] = points[p.key] + (p.pos === "TE" ? (bonus * p.proj.rec) / 17 : 0); });
  const r = R.restateForQbs({ list: dollars, rank, floor: 1, pos, points, leaguePoints, from: V.FROM, league: { teams: 12, budget: 200, minBid: 1, scoring: { rec: 1 }, slots: { ...SLOTS, ...slots } }, lineup: E.preseasonLineup(lineup), build: E._valueBuild });
  const money = { QB: 0, RB: 0, WR: 0, TE: 0 }; Object.entries(r.prices).forEach(([k, d]) => { money[pos[k]] += Math.max(0, d - 1); });
  const flips = Object.keys(N).reduce((t, p) => t + Array.from({ length: N[p] - 1 }, (_, i) => (r.prices[p + i] + 1e-9 < r.prices[p + (i + 1)] ? 1 : 0)).reduce((a, b) => a + b, 0), 0);
  return { changed: r.changed, same: JSON.stringify(r.prices) === JSON.stringify(dollars), money, flips, top: r.prices.RB0 }; };
function room(qb, arm) {
  const teams = 12, rounds = 14, positions = [...qb, "RB", "RB", "WR", "WR", "TE", "FLEX", ...Array(rounds - 6 - qb.length).fill("BN")], a = { season: "2024", fits: true, qb: qb.length, teams, rounds, budget: 200, start: 0, positions, scoring: { rec: 1, pass_td: 4, rec_yd: 0.1 }, sales: [] };
  const s = C.normalizeState(C.newState(C.normalizeLeague({ teams: Array.from({ length: teams }, () => ({ budget: 200 })), budget: 200, slots: { ...SLOTS, QB: qb.filter((x) => x === "QB").length, SUPERFLEX: qb.filter((x) => x !== "QB").length, BN: rounds - 6 - qb.length }, scoring: { rec: 1 } })));
  const pr = V.models(bundle, [{ dollars, rank }], s, lineup)[arm].prices.market, at = (k) => pr[k] || 1, left = Array(teams).fill(200), n = Array(teams).fill(0);
  Object.keys(pos).sort((x, y) => at(y) - at(x)).slice(0, teams * rounds).forEach((k, i) => { const t = [...left.keys()].filter((x) => n[x] < rounds).sort((x, y) => left[y] - left[x])[0], price = Math.max(1, Math.min(left[t] - (rounds - n[t] - 1), Math.round(at(k)))); left[t] -= price; n[t] += 1; a.sales.push([i + 1, k, t + 1, price]); });
  return a;
}
const score = (list) => { const rows = [], rooms = list.map((a) => ({ kind: a.positions[1] === "QB" ? "two" : "superflex", bench: 7 })), moved = []; list.forEach((a, i) => { const w = V.walk(a, i, { bundle, lists: [{ dollars, rank }], lineup, keyOf }); rows.push(...w.rows); moved.push(w.moved); });
  return { rows: rows.length, moved, marks: Object.fromEntries(Object.entries(V.marks(rows, rooms)).map(([k, [, v]]) => [k, v])) }; };
const SF = ["QB", "SUPER_FLEX"], TWO = ["QB", "QB"], five = (x) => Array.from({ length: 5 }, () => x);
console.log(JSON.stringify({ oneQb: [run({}), run({ FLEX: 3, WR: 3, BN: 14 }, 1)], superflex: run({ SUPERFLEX: 1 }), two: run({ QB: 2 }), deep: run({ SUPERFLEX: 1, BN: 14 }), bonus: run({ SUPERFLEX: 1 }, 1),
  v2Rooms: score([...five(room(SF, "v2")), ...five(room(TWO, "v2"))]), todayRooms: score([...five(room(SF, "today")), ...five(room(TWO, "today"))]), oneRoom: score([room(["QB"], "today")]).moved,
  list: [V.listFor(["2024-08-02", "2024-08-09", "2024-08-16"], Date.parse("2024-08-09T20:00:00Z")), V.listFor(["2024-08-02"], Date.parse("2024-08-01T00:00:00Z"))] }));
