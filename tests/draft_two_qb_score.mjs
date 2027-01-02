// Made-up rooms for tests/test_draft_two_qb_score.py (JEG-2394): do the scoring rules find a known answer?
import fs from "node:fs";
import * as T from "../tools/draft_two_qb_score.mjs";
import { createRequire } from "node:module";
const C = createRequire(import.meta.url)("../app/draft/draft-core.js");
const lineup = JSON.parse(fs.readFileSync(new URL("../config/lineup_parameters.json", import.meta.url), "utf8"));
const N = { QB: 36, RB: 70, WR: 80, TE: 30 }, TOP = { QB: 22, RB: 19, WR: 18, TE: 13 }, DROP = { QB: 0.35, RB: 0.22, WR: 0.17, TE: 0.3 };
const bundle = { season: 2026, players: [] }, ids = {}, lists = { espn: {}, espnRank: {}, fp: { HALF: {}, PPR: {} }, qbRank: {} };
Object.entries(N).forEach(([pos, n]) => { for (let i = 0; i < n; i += 1) {
  const key = pos + i, ppg = Math.max(1, TOP[pos] - DROP[pos] * i), one = Math.round(Math.max(0, (pos === "QB" ? 22 : pos === "TE" ? 20 : 58) - i * (pos === "QB" ? 3 : 1.7)));
  ids[String(1000 + bundle.players.length)] = { name: key + " Player", pos };
  bundle.players.push({ key, name: key + " Player", pos, team: "AAA", proj: { rec_yds: ppg * 170 }, vegas: null, espn: { PPR: one, STD: one }, ecr: {} });
  lists.espn[key] = Math.round(pos === "QB" ? Math.max(0, 50 - 2 * i) : one * 0.72);
} });
const order = (f) => bundle.players.map((p) => p.key).sort((a, b) => f(b) - f(a)), one = Object.fromEntries(bundle.players.map((p) => [p.key, p.espn.PPR]));
order((k) => one[k]).forEach((k, i) => { const p = bundle.players.find((x) => x.key === k); p.ecr = { PPR: { rank: i + 1 }, HALF: { rank: i + 1 } }; lists.espnRank[k] = i + 1; });
order((k) => lists.espn[k]).forEach((k, i) => { lists.fp.PPR[k] = lists.fp.HALF[k] = i + 1; });
for (let i = 0; i < N.QB; i += 1) lists.qbRank["QB" + i] = i + 1;
const ctx = { bundle, lists, lineup, keyOf: T.players(bundle, ids).keyOf }, pid = Object.fromEntries(Object.entries(ids).map(([i, m]) => [m.name.split(" ")[0], i]));

function room(spots, { budget = 200, teams = 12, rounds = 14, arm = "swap", wobble = 0 } = {}) {
  const positions = [...spots, "RB", "RB", "WR", "WR", "TE", "FLEX", ...Array(rounds - 6 - spots.length).fill("BN")];
  const a = { fits: true, season: "2026", qb: spots.length, teams, rounds, budget, start: Date.parse("2026-08-20T00:00:00Z"), positions, scoring: { rec: 1, pass_td: 4, rec_yd: 0.1 }, sales: [] };
  const l = C.normalizeState(C.newState(C.normalizeLeague({ teams: Array.from({ length: teams }, () => ({ budget })), budget, slots: { QB: spots.filter((x) => x === "QB").length, SUPERFLEX: spots.filter((x) => x !== "QB").length, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: rounds - 6 - spots.length }, scoring: { rec: 1 } })));
  const pr = T.models(bundle, lists, l, lineup)[arm].prices, at = (k) => ((pr.market[k] || 1) + (pr.platform[k] || 1)) / 2;
  const left = Array(teams).fill(budget), n = Array(teams).fill(0);
  order(at).slice(0, teams * rounds).forEach((k, i) => {
    const t = [...left.keys()].filter((x) => n[x] < rounds).sort((x, y) => left[y] - left[x])[0];
    const price = Math.max(1, Math.min(left[t] - (rounds - n[t] - 1), Math.round(at(k) + wobble * (i % 2 ? 1 : -1) * Math.min(3, at(k) / 5))));
    left[t] -= price; n[t] += 1; a.sales.push([i + 1, pid[k], t + 1, price]);
  });
  return a;
}
const score = (list) => { const rows = [], rooms = list.map((a) => ({ kind: T.kind(a) })); let lost = 0; const moved = [];
  list.forEach((a, i) => { const w = T.walk(a, i, ctx); rows.push(...w.rows); lost += w.lost.length; moved.push([w.bidMoved, w.sellMoved]); });
  return { lost, moved, rows: rows.length, ...Object.fromEntries(["method", "swap"].map((m) => [m, T.marks(rows, rooms, m)])), qb: Object.fromEntries(T.ARMS.map((m) => [m, T.rmse(rows.filter((r) => r.pos === "QB"), m)])) }; };
const SF = ["QB", "SUPER_FLEX"], TWO = ["QB", "QB"], base = room(SF);
const rooms = [...Array(6)].flatMap((_, i) => [room(SF, { wobble: 1, budget: i % 2 ? 200 : 250 }), room(TWO, { wobble: 1 })]);
const ghost = { ...base, sales: base.sales.map((s, i) => (i === 3 ? [s[0], "999999", s[2], s[3]] : s)) };
const why = (x) => T.reasonOut({ ...base, ...x });
console.log(JSON.stringify({ swapRooms: score(rooms), todayRooms: score(rooms.map((a) => room(a.positions.slice(0, 2), { arm: "today", wobble: 1 }))), ghost: score([ghost]), oneQb: score([room(["QB"])]),
  double: [score([base]).qb.today, score([room(SF, { budget: 399 })]).qb.today],
  reasons: [why({}), why({ start: Date.parse("2026-09-20T00:00:00Z") }), why({ budget: 101 }), why({ positions: [...base.positions, "LB"] }), why({ scoring: { rec: 1, pass_td: 6.5 } }), why({ positions: base.positions.filter((p) => p !== "TE") }), why({ sales: base.sales.filter((s) => s[2] !== 1) })],
  groups: T.groups([base, { ...base, budget: 250 }, { ...base, scoring: { rec: 0.5, pass_td: 4 }, rounds: 20 }]) }));
