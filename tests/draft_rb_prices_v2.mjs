// Made-up players and rooms for tests/test_draft_rb_prices_v2.py. Prints one JSON object.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { withLists } from "../tools/draft_rb_prices.mjs";
import { split } from "../tools/draft_one_qb_split.mjs";
import { splitNew, loadNew, marks, verdict, power, arms } from "../tools/draft_rb_prices_v2.mjs";
const require = createRequire(import.meta.url), P = require("../app/shared-value/position-prices.js"), E = require("../app/draft/draft-engine.js");

// The list puts receivers ahead of running backs; the site's prices pay running backs as much. r4 is past the site's RBs.
const pos = { q1: "QB", q2: "QB", r1: "RB", r2: "RB", r3: "RB", r4: "RB", w1: "WR", w2: "WR", w3: "WR", t1: "TE" };
const rank = { w1: 1, w2: 2, q1: 3, w3: 4, r2: 5, r1: 6, t1: 7, q2: 8, r3: 9, r4: 10 }, site = { r1: 50, r2: 44, r3: 20, w1: 48, w2: 28, w3: 10, q1: 12, q2: 6, t1: 9 };
const today = E.rankImpliedDollars(rank, Object.values(site)), next = P.pricesKeeping(today, rank, site, pos, ["QB"]), same = P.pricesKeeping(today, rank, site, pos, ["QB", "RB", "WR", "TE"]);
const league = { teams: 10, budget: 200, slots: { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 6 } };
let qb = null; try { qb = ["q1", "q2"].every((k) => E.roomPrices(today, league).dollars[k] === E.roomPrices(next, league).dollars[k]); } catch (e) { qb = String(e); }

// 50 spots in the room, 45 players above $2, then ten at $2 for the last five spots, which the engine fills by key. The new
// order swaps which nine share $2 with the quarterback. first: the keys that hold $2 today. Returns his board price, today and new.
function tie(first, second) {
  const r = {}, d = {}, lg = { teams: 10, budget: 200, slots: { QB: 1, RB: 1, WR: 1, TE: 1, BN: 1 } }; let i = 0;
  for (let j = 10; j < 55; j += 1) { r[`t${j}|WR`] = i += 1; d[`t${j}|WR`] = 60 - j + 10; }
  for (let j = 1; j < 10; j += 1) { r[`${first}${j}|WR`] = i += 1; d[`${first}${j}|WR`] = 1; }
  r["m|QB"] = i += 1; d["m|QB"] = 2;
  for (let j = 1; j < 10; j += 1) { r[`${second}${j}|RB`] = i += 1; d[`${second}${j}|RB`] = 2; }
  const fp = E.rankImpliedDollars(r, Object.values(d)), base = withLists({ league: lg, prices: {} }, fp, d), M = arms({ rank: r, fp, espn: d }, base);
  return [M.today, M.v2].map((m) => ({ board: m.prices.market["m|QB"] ?? null, raw: fp["m|QB"], priced: Object.keys(m.prices.market).length, money: Math.round(100 * Object.values(m.prices.market).reduce((t, v) => t + v, 0)) }));
}

// 40 old rooms, then 60 new ones. The crawl goes on: the first new room is in the last old run, and n30 has an old league's odd scoring.
const all = {}; let n = 0;
const room = (season, extra) => { all["a" + n++] = { season, fits: true, qb: 1, teams: 10, rounds: 14, budget: 200, start: Date.parse(season + "-08-20T00:00:00Z"), scoring: { rec: 1, pass_td: 4, ...extra }, positions: ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "BN", "BN", "BN", "BN", "BN", "BN", "BN"], sales: Array.from({ length: 10 }, (_, t) => [t, "1", t, 150]) }; };
for (let i = 0; i < 20; i += 1) { room("2026", i === 3 ? { rec_fd: 0.25 } : {}); room("2025", {}); }
const old = split(all); room("2024", {});
for (let i = 0; i < 30; i += 1) { room("2026", i === 15 ? { rec_fd: 0.25 } : {}); room("2025", {}); }
const s = splitNew(all, old), where = (x) => (x === "reserved" ? "reserved" : "linked"), sets = {}; Object.values(s).forEach((r) => { (sets[r.group] = sets[r.group] || new Set()).add(r.set); });
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rb2-")), f = (x) => path.join(dir, x), raw = JSON.stringify({ auctions: all }), sha = createHash("sha256").update(raw).digest("hex");
fs.writeFileSync(f("s"), raw); fs.writeFileSync(f("p"), JSON.stringify({ state: sha, rooms: s })); fs.writeFileSync(f("bad"), JSON.stringify({ state: "x", rooms: s }));
const refuses = (...a) => { try { loadNew(...a); return false; } catch { return true; } };
const refused = refuses(f("s"), f("p"), "reserved") && refuses(f("s"), f("p"), "linked"), wrongFile = refuses(f("s"), f("bad"), "test"), got = loadNew(f("s"), f("p"), "test").length; fs.rmSync(dir, { recursive: true });

// Marks on 40 rooms where the new prices take $2 off an RB miss of $3 and leave the others alone.
const rows = [], rooms = {};
for (let i = 0; i < 40; i += 1) { rooms[i] = { same: { money: 0, bid: 0, qb: 0 }, season: String(2023 + (i % 4)), bench: i % 8 < 4 ? 5 : 8, group: i }; ["QB", "RB", "WR", "TE"].forEach((p) => [-1, 1].forEach((e) => rows.push({ room: i, pos: p, pr: 15, price: 20, unit: 1, today: 20 + e - (p === "RB" ? 3 : 0), v2: 20 + e - (p === "RB" ? 1 : 0) }))); }
const of = (x, R = rooms) => { const m = marks(x, R, (r) => r.room, 300); return { verdict: verdict(m), marks: Object.fromEntries(Object.entries(m).map(([k, v]) => [k, v.v])) }; };
const small = rows.map((r) => (r.pos === "TE" && rooms[r.room].bench === 5 ? { ...r, v2: r.price + 3 } : r)), flat = rows.map((r) => ({ ...r, v2: r.today }));
const broken = (same) => of(rows, { ...rooms, 7: { ...rooms[7], same } }), soldQb = rows.map((r, i) => (i === 0 ? { ...r, v2: r.v2 + 0.01 } : r)); // the first row is a quarterback
const want = { 2023: 10, 2024: 10, 2025: 10, 2026: 10 };
process.stdout.write(JSON.stringify({ today, next, sameBack: JSON.stringify(Object.entries(same).sort()) === JSON.stringify(Object.entries(today).sort()), qb, repeat: JSON.stringify(s) === JSON.stringify(splitNew(all, old)), onlyNew: Object.keys(s).every((k) => !old[k]), count: Object.keys(s).length,
  lastRun: [s.a40.set, where(old.a39.set)], oddLeague: [s.a71.set, where(old.a6.set)], broken: Object.values(sets).filter((x) => x.size > 1).length, reserved: Object.values(s).filter((r) => r.set === "reserved").length, test: Object.values(s).filter((r) => r.set === "test").length, refused, wrongFile, got,
  tieOut: tie("z", "a"), tieIn: tie("a", "z"), money: broken({ money: 0.02, bid: 0, qb: 0 }), bid: broken({ money: 0, bid: 1, qb: 0 }), qbBoard: broken({ money: 0, bid: 0, qb: 1 }), qbSold: of(soldQb), notChecked: broken(undefined), good: of(rows), gap: of(rows.filter((r) => r.pos === "RB" && rooms[r.room].season === "2026" && rooms[r.room].bench === 8)), small: of(small), flat: of(flat), power: [1, 0].map((e) => power({ rooms, rows }, want, 10, e).all) }));
