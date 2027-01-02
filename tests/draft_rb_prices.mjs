// Made-up players and rooms for tests/test_draft_rb_prices.py. Prints one JSON object.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { split, linkedGroups, loadRooms, isOneQb } from "../tools/draft_one_qb_split.mjs";
import { marks, draw } from "../tools/draft_rb_prices.mjs";
const P = createRequire(import.meta.url)("../app/shared-value/position-prices.js");

// The list puts receivers ahead of running backs; the site's prices pay running backs as much.
const pos = { r1: "RB", r2: "RB", r3: "RB", w1: "WR", w2: "WR", w3: "WR", q1: "QB", x: "TE" };
const rank = { w1: 1, w2: 2, w3: 3, r2: 4, r1: 5, q1: 6, r3: 7, x: 8 }, site = { r1: 50, r2: 30, w1: 48, w2: 28, w3: 10, q1: 12, r3: 0 };
const ladder = P.pricesByPosition(rank, site, pos);

// 80 rooms: 40 people with two rooms each, the crawl's order kept, stock scoring except one league that came back.
const all = {}; let n = 0;
const room = (season, rec, extra) => { all["a" + n++] = { season, fits: true, qb: 1, teams: 10, rounds: 14, budget: 200, start: Date.parse(season + "-08-20T00:00:00Z"), scoring: { rec, pass_td: 4, ...extra }, positions: ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "BN", "BN", "BN", "BN", "BN", "BN", "BN"], sales: Array.from({ length: 10 }, (_, t) => [t, "1", t, 150]) }; };
for (let i = 0; i < 40; i += 1) { room(i % 2 ? "2026" : "2025", 1, i === 3 || i === 30 ? { rec_fd: 0.25 } : {}); room(i % 2 ? "2025" : "2023", 1, {}); }
const s = split(all), g = linkedGroups(all), sets = {}; Object.keys(s).forEach((k) => { (sets[s[k].group] = sets[s[k].group] || new Set()).add(s[k].set); });
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rb-")), f = (x) => path.join(dir, x); fs.writeFileSync(f("s"), JSON.stringify({ auctions: all })); fs.writeFileSync(f("p"), JSON.stringify({ rooms: s }));
let refused = false; try { loadRooms(f("s"), f("p"), "reserved"); } catch { refused = true; }
const got = loadRooms(f("s"), f("p"), "test").length; fs.rmSync(dir, { recursive: true });

// Marks on 20 rooms where the new prices take $2 off an RB miss of $3 and leave the others alone.
const rows = [], rooms = {};
for (let i = 0; i < 20; i += 1) { rooms[i] = { bench: 6, group: i }; ["QB", "RB", "WR", "TE"].forEach((p) => [-1, 1].forEach((e) => rows.push({ room: i, pos: p, price: 20, unit: 1, today: 20 + e - (p === "RB" ? 3 : 0), ladder: 20 + e - (p === "RB" ? 1 : 0) }))); }
const verdict = (x) => Object.fromEntries(Object.entries(marks(x, rooms, (r) => r.room)).map(([k, v]) => [k, v.v]));
const worse = rows.map((r) => (r.pos === "TE" ? { ...r, ladder: r.price + 3 } : r));
process.stdout.write(JSON.stringify({ ladder, again: split(all), split: s, broken: Object.values(sets).filter((x) => x.size > 1).length, people: g.a0 === g.a1 && g.a0 !== g.a4, league: g.a6 === g.a60, refused, got,
  counts: ["design", "test", "reserved"].map((x) => Object.values(s).filter((r) => r.set === x).length), twoQb: isOneQb({ fits: true, qb: 1, positions: ["SUPER_FLEX", "RB"] }), marks: verdict(rows), worse: verdict(worse),
  interval: draw(rows.filter((r) => r.pos === "RB"), (r) => r.room, (r) => ({ n: 1, m: r.today - r.price }), (x) => x.m / x.n) }));
