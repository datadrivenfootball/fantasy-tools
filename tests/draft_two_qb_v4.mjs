// Made-up players and rooms for tests/test_draft_two_qb_v4.py (JEG-2394, version 4). Prints one JSON object.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { readCharts, valuesFor, lists, unchanged, candidates, splitNew, loadNew, marks, versusV3, verdict, power } from "../tools/draft_two_qb_v4.mjs";
import { withLists } from "../tools/draft_rb_prices.mjs";
const require = createRequire(import.meta.url), C = require("../app/draft/draft-core.js"), E = require("../app/draft/draft-engine.js"), R = require("../app/shared-value/lineup-restate.js"), VM = require("../app/trade-value-chart/assets/value-model.js");
const lineup = JSON.parse(fs.readFileSync(new URL("../config/lineup_parameters.json", import.meta.url), "utf8")), P = ["QB", "RB", "WR", "TE"];

// Players: points fall in a line, and quarterbacks drop off a cliff after the 30 who start, as in real projections.
const N = { QB: 40, RB: 80, WR: 90, TE: 32 }, TOP = { QB: 23, RB: 19, WR: 18, TE: 13 }, DROP = { QB: 0.28, RB: 0.2, WR: 0.15, TE: 0.3 };
const site = {}, proj = {}, late = {}, fixture = { sources: {} }, people = [], ppg = {};
P.forEach((p) => { for (let i = 0; i < N[p]; i += 1) { const name = `${p.toLowerCase()} ${String.fromCharCode(97 + Math.floor(i / 26))}${String.fromCharCode(97 + (i % 26))}`, k = `${name}|${p}`; ppg[name] = p === "QB" && i >= 30 ? 3 - (i - 30) * 0.2 : Math.max(1, TOP[p] - DROP[p] * i); people.push({ name, pos: p });
  site[k] = Math.round(Math.max(0, (p === "QB" ? 24 : p === "TE" ? 20 : 58) - i * (p === "QB" ? 2.6 : 1.7))); late[k] = site[k] - (p === "RB" ? 9 : 0); proj[k] = { name, pos: p, proj: p === "TE" ? { rec: 60, rec_yds: ppg[name] * 170 - 600 } : { rec_yds: ppg[name] * 170 } }; } });
const order = (m) => Object.fromEntries(Object.keys(m).sort((a, b) => m[b] - m[a] || (a < b ? -1 : 1)).map((k, i) => [k, i + 1])), rank = order(late), L = { rank, fp: E.rankImpliedDollars(rank, Object.values(site)), espn: site, siteRank: order(site) };
// Charts: each falls away faster than points do. The two-QB list raises quarterbacks only.
const chart = (scale) => { const one = {}, two = {}; people.forEach(({ name, pos }) => { const i = Number(name.charCodeAt(3) - 97) * 26 + name.charCodeAt(4) - 97; one[name] = scale * (pos === "QB" ? 30 * Math.exp(-i / 6) : (pos === "TE" ? 30 : 60) * Math.exp(-i / 22)); if (pos === "QB") two[name] = scale * 60 * Math.exp(-i / 11); }); return { combos: { full_12: { native: one, native_superflex: two } } }; };
["cbs", "fantasycalc", "fantasypros", "usatoday"].forEach((s, i) => { fixture.sources[s] = chart(1 + i); }); ["espn", "cbsros", "razzball"].forEach((s) => { fixture.sources[s] = { combos: { full_12: { native: ppg } } }; });
const charts = readCharts(fixture, people), values = valuesFor(charts, E.preseasonLineup(lineup));
const SLOTS = { QB: 1, SUPERFLEX: 0, RB: 2, WR: 2, TE: 1, FLEX: 1, BN: 7 }, saved = (x, s = {}) => C.normalizeLeague({ teams: Array.from({ length: 12 }, () => ({ budget: 200 })), budget: 200, slots: { ...SLOTS, ...x }, scoring: { rec: 1, ...s } }), league = (x, s) => C.engineLeague(saved(x, s));
const money = (m, p) => Object.entries(m).reduce((t, [k, v]) => t + (!p || k.endsWith("|" + p) ? Math.max(0, v - 1) : 0), 0), eq = (a, b) => JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort());
const qbs = Object.keys(rank).filter((k) => k.endsWith("|QB")).sort((a, b) => rank[a] - rank[b]), part = (m, lo, hi) => qbs.slice(lo - 1, hi).reduce((t, k) => t + Math.max(0, (m[k] ?? 0) - 1), 0) / money(m, "QB");
const run = (x, s) => { const lg = league(x, s), X = lists(L, lg, proj, lineup, values), flips = (m) => P.reduce((t, p) => { const ks = Object.keys(rank).filter((k) => k.endsWith("|" + p)).sort((a, b) => rank[a] - rank[b]); return t + ks.slice(1).filter((k, i) => (m[k] ?? 0) > (m[ks[i]] ?? 0) + 1e-9).length; }, 0), at = ["today", "v3", "v4"];
  return { same: [0, 1].map((i) => eq(X.fixed[i], X.v4[i])), total: at.map((m) => money(X[m][0])), share: at.map((m) => money(X[m][0], "QB") / money(X[m][0])), top: at.map((m) => part(X[m][0], 1, 6)), middle: at.map((m) => part(X[m][0], 7, 20)), te: money(X.v4[0], "TE"), flips: flips(X.v4[0]) }; };
// The quarterbacks' share of the league after the step is DDF Value's own, apart from players no list prices.
const sf = league({ SUPERFLEX: 1 }), V = values(sf)(sf.slots), sum = (v) => v.reduce((a, b) => a + b, 0), ddf = sum(V.QB) / sum(P.map((p) => sum(V[p])));
const direct = VM.runValuePipeline({ players: Object.fromEntries(people.map((p) => [p.name, { pos: p.pos }])), lineup: E.preseasonLineup(lineup), setting: E.pipelineSetting(sf), sources: { ...Object.fromEntries(Object.entries(charts.charts).map(([s, c]) => [s, { family: "chart", status: "included", label: s, values: { ...c.one, ...c.twoQb } }])), ...Object.fromEntries(Object.entries(charts.projections).map(([s, v]) => [s, { family: "projection", status: "included", label: s, values: v }])) } }).rows;
const asSite = Math.max(...V.QB.map((v, i) => Math.abs(v - Object.keys(direct).filter((k) => charts.pos[k] === "QB").map((k) => direct[k].ddfByVersion.charts.value).sort((a, b) => b - a)[i])));
// Without the new input the step is version 3's.
const s = C.normalizeState(C.newState(saved({ SUPERFLEX: 1 }))), X = lists(L, sf, proj, lineup, values), bundle = { players: Object.keys(site).map((k) => ({ key: k, name: k, pos: k.split("|")[1], proj: proj[k].proj, vegas: null, ecr: { PPR: { rank: rank[k] }, HALF: { rank: rank[k] } }, espn: { PPR: site[k] } })) }, base = C.buildModel(bundle, s.league, s.overrides, lineup);
const w = (Y) => ({ base, state: s, lists: { out: Y }, models: Object.fromEntries(["today", "v3", "v4"].map((m) => [m, withLists(base, ...Y[m])])) }), checked = unchanged(w(X)), broken = unchanged(w({ ...X, v4: [{ ...X.v4[0], [qbs[0]]: X.v4[0][qbs[0]] + 1 }, X.v4[1]] }));
const narrow = run({ SUPERFLEX: 1, FLEX: 0, RBWR: 1, WRTE: 1 });

// Rooms. Seen: s0 to s3. In the last file but unread: r0 (version 3's reserve), x0 (not). New: n0 to n9.
const all = {}, room = (id, x = {}, extra = {}) => { all[id] = { season: "2026", fits: true, qb: 2, teams: 10, rounds: 15, budget: 200, start: Date.parse("2026-08-20T00:00:00Z"), scoring: { rec: 1, pass_td: 4, ...extra }, positions: ["QB", "SUPER_FLEX", "RB", "RB", "WR", "WR", "TE", "FLEX", ...Array(7).fill("BN")], sales: Array.from({ length: 10 }, (_, t) => [t, "1", t, 150]), ...x }; };
["s0", "s1", "s2"].forEach((i) => room(i)); room("s3", {}, { rec_fd: 0.25 }); room("r0"); room("x0"); const old = { ...all };
["n0", "n1", "n2", "n3", "n4", "n5"].forEach((i) => room(i)); room("n6", {}, { rec_fd: 0.25 }); room("n7", {}, { rec: 0.5 }); room("n8", { qb: 1 }); room("n9", { start: Date.parse("2026-07-20T00:00:00Z") }); for (let i = 0; i < 12; i += 1) room("z" + i); ["h0", "h1", "h2"].forEach((i) => room(i)); // h1 and h2 meet only in h0, which is shut
const who = { s0: ["a", "b"], s1: ["c"], s2: ["d"], s3: ["e"], r0: ["f"], x0: ["g"], n0: ["a", "h"], n1: ["i", "j"], n2: ["j", "k"], n3: ["k", "l"], n4: ["g"], n5: [], n6: ["m"], n7: ["n"], h0: ["b", "p", "q"], h1: ["p"], h2: ["q"] }; for (let i = 0; i < 12; i += 1) who["z" + i] = ["z" + i];
const v3split = { rooms: { r0: { set: "reserved", in: true }, x0: { set: "linked", in: true } } }, sp = splitNew(all, old, ["s0", "s1", "s2", "s3"], v3split, who), set = (i) => (sp[i] || { set: "out" }).set;
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tq4-")), f = (x) => path.join(dir, x), raw = JSON.stringify({ auctions: all }), sha = createHash("sha256").update(raw).digest("hex");
fs.writeFileSync(f("s"), raw); fs.writeFileSync(f("p"), JSON.stringify({ state: sha, rooms: sp })); fs.writeFileSync(f("bad"), JSON.stringify({ state: "x", rooms: sp }));
const refuses = (...a) => { try { loadNew(...a); return false; } catch { return true; } }, refused = ["linked", "unknown"].map((x) => refuses(f("s"), f("p"), x)), wrongFile = refuses(f("s"), f("bad"), "test"), got = loadNew(f("s"), f("p"), "test").map((r) => r.id).sort(); fs.rmSync(dir, { recursive: true });

// 40 rooms. Today misses quarterbacks by $10 and the rest by $2. Version 3 spreads them too flat. Version 4 is $1 out.
const off = (m, p, pr) => (m === "today" ? (p === "QB" ? -10 : 2) : m === "v4" ? 1 : p === "QB" ? (pr <= 6 ? -5 : 5) : -2), rows = [], rooms = {}, one = [0, 0, 0];
for (let i = 0; i < 40; i += 1) { rooms[i] = { season: String(2023 + (i % 4)), bench: 7, group: i, same: { money: 0, bid: 0 } }; P.forEach((p) => [3, 15].forEach((pr) => [-1, 1].forEach((e) => rows.push({ room: i, pos: p, pr, price: 20, unit: 1, ...Object.fromEntries(["today", "v3", "v4"].map((m) => [m, 20 + e + off(m, p, pr)])) })))); }
const of = (x, Rm = rooms, o = one) => { const m = marks(x, Rm, (r) => Rm[r.room].group, o, 300); return { verdict: verdict(m), not: Object.entries(m).filter(([, v]) => v.v !== "met").map(([k, v]) => k + ": " + v.v), marks: Object.keys(m).length }; };
const spoil = (same) => of(rows, { ...rooms, 7: { ...rooms[7], same } }), asV3 = of(rows.map((r) => ({ ...r, v4: r.v3 }))), pass = (e) => power({ rooms, rows, one }, { 2023: 5, 2024: 5, 2025: 10, 2026: 10 }, 10, e).all;
process.stdout.write(JSON.stringify({ oneQb: run({}), oneQbOther: run({ WR: 3, FLEX: 2, BN: 5 }), superflex: run({ SUPERFLEX: 1 }), two: run({ QB: 2 }), bonus: run({ SUPERFLEX: 1 }, { [E.TE_PREMIUM_KEY]: 1 }), narrow, ddf, asSite, checked, broken,
  sets: Object.fromEntries(Object.keys(all).map((i) => [i, set(i)])), chain: [sp.n1.group === sp.n3.group, sp.n1.group === sp.n4.group], hub: [sp.h0.set, sp.h1.set, sp.h2.set, sp.h1.group === sp.h2.group], candidates: candidates(all, old, v3split).length, refused, wrongFile, got,
  good: of(rows), asV3, rbWorse: of(rows.map((r) => (r.pos === "RB" ? { ...r, v4: r.price + 4 } : r))), noTe: of(rows.filter((r) => r.pos !== "TE")), noTop: of(rows.filter((r) => r.pos !== "QB" || r.pr > 6)), few: of(rows, Object.fromEntries(Object.entries(rooms).map(([i, r]) => [i, { ...r, group: i % 4 }]))),
  money: spoil({ money: 0.02, bid: 0 }), bid: spoil({ money: 0, bid: 1 }), unchecked: spoil(undefined), oneMoved: of(rows, rooms, [0, 2]), oneEmpty: of(rows, rooms, []), better: verdict(versusV3(rows, rooms, (r) => r.room, 300)), power: [pass({}), pass({ effect: 0 }), pass({ harm: { TE: 1 } })] }));
