// Made-up players and rooms for tests/test_draft_two_qb_v3.py (JEG-2394, version 3). Prints one JSON object.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { lists, splitNew, loadNew, marks, listMarks, verdict, unchanged, power } from "../tools/draft_two_qb_v3.mjs";
import { withLists } from "../tools/draft_rb_prices.mjs";
const require = createRequire(import.meta.url), C = require("../app/draft/draft-core.js"), E = require("../app/draft/draft-engine.js");
const lineup = JSON.parse(fs.readFileSync(new URL("../config/lineup_parameters.json", import.meta.url), "utf8"));

// The site's own prices, and a ranked list that puts running backs later than the site does.
const N = { QB: 36, RB: 70, WR: 80, TE: 30 }, TOP = { QB: 22, RB: 19, WR: 18, TE: 13 }, DROP = { QB: 0.35, RB: 0.22, WR: 0.17, TE: 0.3 }, site = {}, proj = {}, late = {};
Object.entries(N).forEach(([p, n]) => { for (let i = 0; i < n; i += 1) { const k = `${p.toLowerCase()}${String(i).padStart(2, "0")}|${p}`, ppg = Math.max(1, TOP[p] - DROP[p] * i);
  site[k] = Math.round(Math.max(0, (p === "QB" ? 22 : p === "TE" ? 20 : 58) - i * (p === "QB" ? 3 : 1.7))); late[k] = site[k] - (p === "RB" ? 9 : 0); proj[k] = { name: k, pos: p, proj: { rec_yds: ppg * 170 } }; } });
const order = (m) => Object.fromEntries(Object.keys(m).sort((a, b) => m[b] - m[a] || (a < b ? -1 : 1)).map((k, i) => [k, i + 1])), rank = order(late), L = { rank, fp: E.rankImpliedDollars(rank, Object.values(site)), espn: site, siteRank: order(site) };
const SLOTS = { QB: 1, SUPERFLEX: 0, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 7 }, saved = (x) => C.normalizeLeague({ teams: Array.from({ length: 12 }, () => ({ budget: 200 })), budget: 200, slots: { ...SLOTS, ...x }, scoring: { rec: 1 } }), league = (x) => C.engineLeague(saved(x));
const money = (m, p) => Object.entries(m).reduce((t, [k, v]) => t + (!p || k.endsWith("|" + p) ? Math.max(0, v - 1) : 0), 0), eq = (a, b) => JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort());
const run = (x) => { const X = lists(L, league(x), proj, lineup), flips = (m) => Object.keys(N).reduce((t, p) => { const ks = Object.keys(rank).filter((k) => k.endsWith("|" + p)).sort((a, b) => rank[a] - rank[b]); return t + ks.slice(1).filter((k, i) => (m[k] ?? 0) > (m[ks[i]] ?? 0) + 1e-9).length; }, 0);
  return { same: [eq(X.today[0], X.qb[0]) && eq(X.today[1], X.qb[1]), eq(X.fixed[0], X.both[0]) && eq(X.fixed[1], X.both[1])], qbKept: Object.keys(X.today[0]).every((k) => !k.endsWith("|QB") || X.fixed[0][k] === X.today[0][k]), total: ["today", "fixed", "qb", "both"].map((m) => money(X[m][0])), rb: ["today", "fixed", "qb", "both"].map((m) => money(X[m][0], "RB")), qb: ["today", "fixed", "qb", "both"].map((m) => money(X[m][0], "QB")), flips: flips(X.both[0]) }; };
// The check that runs on a real room, then again with a dollar added to one list.
const lg = league({ SUPERFLEX: 1 }), s = C.normalizeState(C.newState(saved({ SUPERFLEX: 1 }))), X = lists(L, lg, proj, lineup), bundle = { players: Object.keys(site).map((k) => ({ key: k, name: k, pos: k.split("|")[1], proj: proj[k].proj, vegas: null, ecr: { PPR: { rank: rank[k] }, HALF: { rank: rank[k] } }, espn: { PPR: site[k] } })) }, base = C.buildModel(bundle, s.league, s.overrides, lineup);
const w = (Y) => ({ base, state: s, lists: { out: Y }, models: Object.fromEntries(["today", "qb", "both"].map((m) => [m, withLists(base, ...Y[m])])) }), checked = unchanged(w(X)), broken = unchanged(w({ ...X, both: [{ ...X.both[0], "rb00|RB": X.both[0]["rb00|RB"] + 1 }, X.both[1]] }));

// 40 old rooms, then 60 new ones. The search goes on, so the first new room is in the last old run. n3 and n35 share an odd scoring.
const all = {}; let n = 0;
const room = (season, extra = {}, bench = 7) => { all["a" + n++] = { season, fits: true, qb: 2, teams: 10, rounds: 8 + bench, budget: 200, start: Date.parse(season + "-08-20T00:00:00Z"), scoring: { rec: 1, pass_td: 4, ...extra }, positions: ["QB", "SUPER_FLEX", "RB", "RB", "WR", "WR", "TE", "FLEX", ...Array(bench).fill("BN")], sales: Array.from({ length: 10 }, (_, t) => [t, "1", t, 150]) }; };
for (let i = 0; i < 20; i += 1) { room("2026", i === 3 ? { rec_fd: 0.25 } : {}); room("2025"); }
const old = { ...all }; room("2024");
for (let i = 0; i < 30; i += 1) { room("2026", i === 15 ? { rec_fd: 0.25 } : i === 20 ? { rec: 0.5 } : {}, i % 3 ? 7 : 14); room("2025"); }
const sp = splitNew(all, old), sets = {}; Object.values(sp).forEach((r) => { (sets[r.group] = sets[r.group] || new Set()).add(r.set); });
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tq3-")), f = (x) => path.join(dir, x), raw = JSON.stringify({ auctions: all }), sha = createHash("sha256").update(raw).digest("hex");
fs.writeFileSync(f("s"), raw); fs.writeFileSync(f("p"), JSON.stringify({ state: sha, rooms: sp })); fs.writeFileSync(f("bad"), JSON.stringify({ state: "x", rooms: sp }));
const refuses = (...a) => { try { loadNew(...a); return false; } catch { return true; } }, refused = ["reserved", "linked", "half"].map((x) => refuses(f("s"), f("p"), x)), wrongFile = refuses(f("s"), f("bad"), "test"), got = loadNew(f("s"), f("p"), "test").length; fs.rmSync(dir, { recursive: true });

// 40 rooms. Today misses quarterbacks by $10 and the rest by $2. The two-QB step leaves running backs $3 low, both steps $1.
const OFF = { today: { QB: -10, RB: 2, WR: 2, TE: 2 }, qb: { QB: 1, RB: -3, WR: 1, TE: 1 }, both: { QB: 1, RB: -1, WR: 1, TE: 1 } }, rows = [], rooms = {}, one = [0, 0, 0];
for (let i = 0; i < 40; i += 1) { rooms[i] = { season: String(2023 + (i % 4)), bench: 7, group: i, same: { money: 0, bid: 0 } }; Object.keys(N).forEach((p) => [-1, 1].forEach((e) => rows.push({ room: i, pos: p, pr: 15, price: 20, unit: 1, ...Object.fromEntries(Object.entries(OFF).map(([m, o]) => [m, 20 + e + o[p]])) }))); }
const of = (x, R = rooms, o = one) => { const m = marks(x, R, (r) => R[r.room].group, o, 300); return { verdict: verdict(m), not: Object.entries(m).filter(([, v]) => v.v !== "met").map(([k, v]) => k + ": " + v.v), marks: Object.keys(m).length }; };
const spoil = (same) => of(rows, { ...rooms, 7: { ...rooms[7], same } }), few = Object.fromEntries(Object.entries(rooms).map(([i, r]) => [i, { ...r, group: i % 4 }]));
const list = listMarks(rows, rooms, (r) => r.room, 300), pass = (e) => power({ rooms, rows, one }, { 2023: 5, 2024: 5, 2025: 10, 2026: 10 }, 10, e).all;
process.stdout.write(JSON.stringify({ oneQb: run({}), oneQbOther: run({ WR: 3, FLEX: 2, BN: 5 }), superflex: run({ SUPERFLEX: 1 }), two: run({ QB: 2 }), checked, broken,
  repeat: JSON.stringify(sp) === JSON.stringify(splitNew(all, old)), onlyNew: Object.keys(sp).every((k) => !(k in old)), count: Object.keys(sp).length, lastRun: sp.a40.set, oddLeague: sp.a71.set, halfRoom: sp.a81.set, mixed: Object.values(sets).filter((x) => x.size > 1).length, sets: Object.values(sp).reduce((o, r) => { o[r.set] = (o[r.set] || 0) + 1; return o; }, {}), refused, wrongFile, got,
  good: of(rows), rbWorse: of(rows.map((r) => (r.pos === "RB" ? { ...r, both: r.price + 4 } : r))), noTe: of(rows.filter((r) => r.pos !== "TE")), onlyBefore: of(rows.filter((r) => rooms[r.room].season < "2025")), few: of(rows, few), money: spoil({ money: 0.02, bid: 0 }), bid: spoil({ money: 0, bid: 1 }), unchecked: spoil(undefined), oneMoved: of(rows, rooms, [0, 2]), oneEmpty: of(rows, rooms, []),
  list: [verdict(list), verdict(listMarks(rows.map((r) => ({ ...r, both: r.qb })), rooms, (r) => r.room, 300))], power: [pass({}), pass({ effect: 0 }), pass({ harm: 1 })] }));
