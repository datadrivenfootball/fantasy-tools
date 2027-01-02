// JEG-2412, version 2: RB, WR and TE priced by position, quarterbacks left at today's price. Research only: changes no price.
// Plan and marks: docs/draft-tool/learnings/2027-01-01-jeg-2412-rb-prices-v2-plan.md.
//
//   node tools/draft_rb_prices_v2.mjs split --old OLD_STATE --state NEW_STATE --oldsplit SPLIT1 --out SPLIT2   reads no player's price
//   node tools/draft_rb_prices_v2.mjs score --set old|test --state S --split SPLIT --data PRIVATE --out ROWS   old: version 1's rooms, its own state and split
//   node tools/draft_rb_prices_v2.mjs marks --rows ROWS
//   node tools/draft_rb_prices_v2.mjs power --rows OLD_ROWS --split SPLIT2
// Every file is private and stays out of the repo. Prints counts and averages only.
import fs from "node:fs";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import * as T from "./draft_two_qb_score.mjs";
import * as V1 from "./draft_rb_prices.mjs";
import { linkedGroups, loadRooms as loadOld, reasonOut } from "./draft_one_qb_split.mjs";

const require = createRequire(import.meta.url), C = require("../app/draft/draft-core.js"), E = require("../app/draft/draft-engine.js"), PP = require("../app/shared-value/position-prices.js");
const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8")), sha = (x) => createHash("sha256").update(x).digest("hex");
const count = (xs) => xs.reduce((o, x) => { o[x] = (o[x] || 0) + 1; return o; }, {}), { f2, line, draw } = V1;
export function rng(seed) { let t = seed; return () => { t = (t + 0x6d2b79f5) | 0; let z = Math.imul(t ^ (t >>> 15), 1 | t); z = (z + Math.imul(z ^ (z >>> 7), 61 | z)) ^ z; return ((z ^ (z >>> 14)) >>> 0) / 4294967296; }; }
export const SEED = 24122, RESERVE = 0.2, ARMS = ["today", "v2"], MOVED = ["RB", "WR", "TE"];
const bothLists = (season) => season >= "2025";

// ---- which new auctions. oldSplit: version 1's {id: {set}}. Links are found over every auction, old and new, so a new room
// linked to a used one is left out, and one linked to a reserved one joins the reserve. The rest: whole groups in a seeded
// order, biggest first, to the reserve while it is short in the group's own seasons and scoring types.
export function splitNew(all, oldSplit) {
  const group = linkedGroups(all), sets = {}, by = {}, next = rng(SEED), out = {}, cell = (id) => all[id].season + (all[id].scoring.rec >= 0.75 ? " full" : " half");
  Object.keys(group).forEach((id) => { if (oldSplit[id]) (sets[group[id]] = sets[group[id]] || new Set()).add(oldSplit[id].set); });
  Object.keys(group).filter((id) => !oldSplit[id]).sort().forEach((id) => { (by[group[id]] = by[group[id]] || []).push(id); });
  const fits = (ids) => ids.filter((id) => !reasonOut(all[id])), used = (g) => sets[g] && (sets[g].has("design") || sets[g].has("test")), free = Object.entries(by).filter(([g]) => !sets[g]);
  const want = count(Object.entries(by).filter(([g]) => !used(g)).flatMap(([, ids]) => fits(ids)).map(cell)), got = count(Object.entries(by).filter(([g]) => sets[g] && !used(g)).flatMap(([, ids]) => fits(ids)).map(cell)); // rooms joining the old reserve count towards it
  const put = (ids, set) => ids.forEach((id) => { out[id] = { set, group: group[id], in: !reasonOut(all[id]) }; });
  Object.entries(by).filter(([g]) => sets[g]).forEach(([g, ids]) => put(ids, used(g) ? "linked" : "reserved"));
  free.map(([, ids]) => ({ ids, n: fits(ids).length, r: next() })).sort((a, b) => b.n - a.n || a.r - b.r).forEach(({ ids, r }) => {
    const mine = count(fits(ids).map(cell)), need = Object.entries(mine).reduce((t, [c, n]) => t + n * (RESERVE - ((got[c] || 0) + n / 2) / want[c]), 0), set = Object.keys(mine).length ? (need > 0 ? "reserved" : "test") : r < RESERVE ? "reserved" : "test";
    if (set === "reserved") Object.entries(mine).forEach(([c, n]) => { got[c] = (got[c] || 0) + n; });
    put(ids, set);
  });
  return out;
}
export function loadNew(stateFile, splitFile, set) {
  if (set !== "test") throw new Error("only the test set may be opened; the reserve is for JEG-2372");
  const raw = fs.readFileSync(stateFile, "utf8"), s = read(splitFile); if (s.state !== sha(raw)) throw new Error("the split was made from another file");
  const all = JSON.parse(raw).auctions; return Object.keys(s.rooms).filter((id) => s.rooms[id].set === set && s.rooms[id].in).map((id) => ({ id, a: all[id], group: s.rooms[id].group }));
}

// ---- the two versions. 2025 and 2026: the board's own two lists. 2023 and 2024: real drafts stand in for ESPN's order.
export function arms(L, base) {
  const site = L.espn || L.ffc, pos = {}; [L.rank, site].forEach((m) => Object.keys(m).forEach((k) => { pos[k] = k.split("|")[1]; }));
  const room = E.leagueShape(base.league), spots = room.teams * room.valuedSlotsPerTeam;
  return { today: L.espn ? base : V1.withLists(base, L.fp, site), v2: V1.withLists(base, PP.pricesKeeping(L.fp, L.rank, site, pos, ["QB"], spots), site) };
}
// Money above $1, and the players whose Bid to or (quarterbacks) price differs, on the whole board at the start and halfway.
function unchanged(w) {
  const money = ARMS.map((m) => ["market", "platform"].reduce((t, x) => t + Object.values(w.models[m].prices[x]).reduce((u, v) => u + v - 1, 0), 0)), picks = w.state.picks;
  const bid = [0, Math.floor(picks.length / 2)].map((n) => { const s = { ...w.state, picks: picks.slice(0, n) }, [x, y] = ARMS.map((m) => C.board(s, { ...w.models[m], pos: w.base.pos }).rows); return Object.keys(x).filter((k) => x[k].buyLimit !== y[k].buyLimit).length; });
  const qb = [0, Math.floor(picks.length / 2)].map((n) => { const s = { ...w.state, picks: picks.slice(0, n) }, d = C.derive(s, w.base), gone = new Set(s.picks.map((p) => p[0])), unpriced = (m, k) => w.models[m].prices.market[k] == null;
    return Object.keys(w.base.pos).filter((k) => w.base.pos[k] === "QB" && !gone.has(k) && !k.startsWith("lost:")).filter((k) => unpriced("today", k) !== unpriced("v2", k) || V1.sell(s, w.models.today, d, k) !== V1.sell(s, { ...w.models.v2, pos: w.base.pos }, d, k)).length; });
  return { money: Math.abs(money[0] - money[1]), bid: bid[0] + bid[1], qb: qb[0] + qb[1] };
}

// ---- marks. Dollars are in a $200 budget.
const add = (r) => ({ n: 1, a: ((r.today - r.price) * r.unit) ** 2, b: ((r.v2 - r.price) * r.unit) ** 2, ma: (r.today - r.price) * r.unit, mb: (r.v2 - r.price) * r.unit });
const dR = (s) => Math.sqrt(s.b / s.n) - Math.sqrt(s.a / s.n), dM = (s) => Math.abs(s.mb / s.n) - Math.abs(s.ma / s.n), ci = (x, d = 2) => `${x.at.toFixed(d)} (${x.lo.toFixed(d)} to ${x.hi.toFixed(d)})`;
export const GAIN = 0.15, MISS = 0.5, MARGIN = 0.1;
const gain = (c, least) => (c.at <= -least && c.hi < 0 ? "met" : c.lo > -least ? "missed" : "unclear");
const harm = (c) => (c.lo > 0 ? "missed" : c.at <= MARGIN ? "met" : "unclear");
// A mark with no sales stays in as unclear, so a gap in the rooms can never pass.
export function marks(rows, rooms, by, draws = 2000) {
  const out = {}, main = rows.filter((r) => bothLists(rooms[r.room].season)), put = (name, x, f, v, key) => { if (!x.length) { out[name] = { v: "unclear", key, n: 0 }; return; } const c = draw(x, by, add, f, draws); out[name] = { c, v: v(c), key, n: new Set(x.map((r) => r.room)).size, today: f === dR ? V1.rmse(x, "today") : T.mean(x.map((r) => (r.today - r.price) * r.unit)), v2: f === dR ? V1.rmse(x, "v2") : T.mean(x.map((r) => (r.v2 - r.price) * r.unit)) }; };
  const at = (p, x = main) => x.filter((r) => r.pos === p), cut = (f) => main.filter((r) => f(rooms[r.room]));
  put("1 RB, WR and TE typical error $0.15 lower", main.filter((r) => r.pos !== "QB"), dR, (c) => gain(c, GAIN), "main");
  put("2 RB average miss $0.50 smaller", at("RB"), dM, (c) => gain(c, MISS), "main");
  MOVED.forEach((p) => put(`3 ${p} no worse`, at(p), dR, harm, "harm"));
  put("4 RB 13 to 24 no worse", at("RB").filter((r) => r.pr >= 13 && r.pr <= 24), dR, harm, "harm");
  MOVED.forEach((p) => put(`5 ${p} no worse, bench 6 to 9`, at(p, cut((i) => i.bench >= 6 && i.bench <= 9)), dR, harm, "harm"));
  MOVED.forEach((p) => put(`6 ${p} no worse, bench 5 or fewer`, at(p, cut((i) => i.bench <= 5)), dR, harm, "harm"));
  ["2023", "2024", "2025", "2026"].forEach((y) => { const x = rows.filter((r) => rooms[r.room].season === y && r.pos !== "QB"); put(`7 ${y}, RB, WR and TE together no worse`, x, dR, harm, "harm"); });
  // Mark 8. A room that was not checked misses it.
  const all = [...new Set(rows.map((r) => r.room))].map((i) => rooms[i].same || {}), exact = (name, bad) => { out[name] = { v: bad ? "missed" : "met", bad, key: "exact", n: all.length }; };
  exact("8 total money the same", all.filter((x) => !(x.money < 0.005)).length);
  exact("8 every QB's Should sell the same", all.filter((x) => x.qb !== 0).length + rows.filter((r) => r.pos === "QB" && r.today !== r.v2).length);
  exact("8 Bid to the same", all.filter((x) => x.bid !== 0).length);
  return out;
}
export const verdict = (m) => { const v = Object.values(m).map((x) => x.v); return v.includes("missed") ? "fail" : v.every((x) => x === "met") ? "pass" : "unclear"; };
function show(title, rows, rooms, by) {
  const n = new Set(rows.map((r) => r.room)).size; if (!n) return; const m = marks(rows, rooms, by); console.log(`\n## ${title}: ${n} rooms, ${new Set(rows.map(by)).size} drawn units, ${rows.length} sales -> ${verdict(m)}`);
  line("Mark", "Rooms", "Today", "New", "Change (95%)", "Result"); Object.entries(m).forEach(([k, x]) => (x.c ? line(k, x.n, f2(x.today), f2(x.v2), ci(x.c), x.v) : line(k, x.n, "", "", x.key === "exact" ? `${x.bad} moved` : "no sales", x.v)));
}
function report(out) {
  const { rooms, rows } = out, group = (r) => rooms[r.room].group, cut = (f, x = rows) => x.filter((r) => f(rooms[r.room])), main = cut((i) => bothLists(i.season)), all = Object.values(rooms);
  const first = {}; Object.keys(rooms).forEach((i) => { const k = bothLists(rooms[i].season) + rooms[i].group; if (!(k in first)) first[k] = Number(i); }); const firsts = new Set(Object.values(first));
  show("Linked groups drawn (decides)", rows, rooms, group);
  console.log(`8 money: most $${f2(Math.max(...all.map((r) => r.same.money)))} | 9 Bid to moved in ${all.filter((r) => r.same.bid).length} rooms | QB Should sell moved on ${rows.filter((r) => r.pos === "QB" && r.today !== r.v2).length} of ${rows.filter((r) => r.pos === "QB").length} sales`);
  show("Rooms drawn singly", rows, rooms, (r) => r.room); show("One room per linked group", rows.filter((r) => firsts.has(r.room)), rooms, group); show("No settings twin among used rooms", cut((i) => !i.twin), rooms, group); show("Full PPR", cut((i) => !i.half), rooms, group); show("Half PPR", cut((i) => i.half), rooms, group);
  console.log("\n## By position, both lists"); line("Pos", "Sales", "Paid share", "Today", "New", "Miss today", "Miss new", "Error today", "Error new", "Change (95%)");
  const one = (n, x) => { if (x.length) line(n, x.length, "", "", "", ci(V1.miss(x, "today", group)), ci(V1.miss(x, "v2", group)), f2(V1.rmse(x, "today")), f2(V1.rmse(x, "v2")), ci(draw(x, group, add, dR))); };
  T.SKILL.forEach((p) => { const a = V1.shareGap(main, "today", p, group), b = V1.shareGap(main, "v2", p, group), x = main.filter((r) => r.pos === p); line(p, x.length, a.paid.toFixed(1), a.model.toFixed(1), b.model.toFixed(1), ci(V1.miss(x, "today", group)), ci(V1.miss(x, "v2", group)), f2(V1.rmse(x, "today")), f2(V1.rmse(x, "v2")), ci(draw(x, group, add, dR))); });
  MOVED.forEach((p) => [[1, 12], [13, 24], [25, 36], [37, 999]].forEach(([lo, hi]) => one(`${p} ${lo}-${hi}`, main.filter((r) => r.pos === p && r.pr >= lo && r.pr <= hi))));
  ["2023", "2024", "2025", "2026"].forEach((y) => MOVED.forEach((p) => one(`${y} ${p}`, cut((i) => i.season === y).filter((r) => r.pos === p))));
  one("Today $5 or more, RB WR TE", main.filter((r) => r.pos !== "QB" && Math.max(r.today, r.v2) * r.unit >= 5)); one("Bench over 9, RB WR TE", cut((i) => i.bench > 9, main).filter((r) => r.pos !== "QB"));
  const mv = main.filter((r) => r.pos !== "QB" && Math.max(r.today, r.v2) * r.unit >= 5); console.log("size of change, $5 or more: average", f2(T.mean(mv.map((r) => Math.abs(r.v2 - r.today) * r.unit))), "| $1 or more on", ((100 * mv.filter((r) => Math.abs(r.v2 - r.today) * r.unit >= 1).length) / mv.length).toFixed(0) + "%");
  console.log("no match:", out.lost.length, "sales, $" + out.lost.reduce((t, r) => t + r.price * r.unit, 0).toFixed(0));
}
// How often each mark would be met by test rooms in the numbers the split gives, drawn by linked group within season from
// the old rooms. effect: 1 keeps the old rooms' change, 0 takes it away (new price = today's), to see false passes.
export function power(out, want, trials, effect = 1) {
  const next = rng(7), hit = {}, all = {}, by = {}; out.rows.forEach((r) => { const i = out.rooms[r.room], g = ((by[i.season] = by[i.season] || {})[i.group] = by[i.season][i.group] || {}); (g[r.room] = g[r.room] || []).push(effect === 1 ? r : { ...r, v2: r.today + effect * (r.v2 - r.today) }); });
  for (let t = 0; t < trials; t += 1) {
    const x = [], R = {}; let n = 0, d = 0;
    Object.entries(want).forEach(([y, size]) => { const G = Object.values(by[y]); let m = 0; while (m < size) { d += 1; for (const [i, rs] of Object.entries(G[Math.floor(next() * G.length)])) { if (m >= size) break; R[n] = { ...out.rooms[i], group: d }; rs.forEach((r) => x.push({ ...r, room: n })); n += 1; m += 1; } } });
    const k = marks(x, R, (r) => R[r.room].group, 300), v = verdict(k); all[v] = (all[v] || 0) + 1; Object.entries(k).forEach(([a, b]) => { hit[a] = hit[a] || {}; hit[a][b.v] = (hit[a][b.v] || 0) + 1; });
  }
  return { hit, all };
}
function main() {
  const mode = process.argv[2];
  if (mode === "split") {
    const raw = fs.readFileSync(arg("state"), "utf8"), all = JSON.parse(raw).auctions, old = read(arg("oldsplit")).rooms, before = read(arg("old")).auctions; if (Object.keys(before).some((id) => !(id in all))) throw new Error("the new file must hold every old auction");
    Object.keys(before).forEach((id) => { if (!old[id]) old[id] = { set: "other" }; }); const s = splitNew(all, old), sets = {};
    ["test", "reserved", "linked"].forEach((x) => { const mine = Object.keys(s).filter((id) => s[id].set === x), use = mine.filter((id) => s[id].in), bench = (id) => all[id].rounds - V1.spots(all[id]).length, both = use.filter((id) => bothLists(all[id].season));
      sets[x] = { rooms: use.length, held: mine.length, groups: new Set(use.map((id) => s[id].group)).size, biggest: Math.max(0, ...Object.values(count(use.map((id) => s[id].group)))), season: count(use.map((id) => all[id].season)), half: use.filter((id) => all[id].scoring.rec < 0.75).length, bothLists: both.length, bench: count(both.map((id) => (bench(id) <= 5 ? "5 or fewer" : bench(id) <= 9 ? "6 to 9" : "over 9"))), sha256: sha(mine.slice().sort().join("\n")) }; });
    fs.writeFileSync(arg("out"), JSON.stringify({ seed: SEED, state: sha(raw), sets, rooms: s }), { mode: 0o600, flag: "wx" }); console.log("state", sha(raw).slice(0, 12)); Object.entries(sets).forEach(([k, v]) => console.log(k, JSON.stringify(v)));
  } else if (mode === "score") {
    const set = arg("set"), ctx = V1.context(arg("data")), out = { set, rooms: {}, rows: [], lost: [] };
    const rs = set === "old" ? ["design", "test"].flatMap((x) => loadOld(arg("state"), arg("split"), x)) : loadNew(arg("state"), arg("split"), set), used = set === "old" ? [] : ["design", "test"].flatMap((x) => loadOld(arg("oldstate"), arg("oldsplit"), x));
    const same = T.groups([...used, ...rs].map((r) => r.a)).map((g) => g.same), seen = new Set(same.slice(0, used.length));
    rs.forEach((r, i) => { const w = V1.walk(r.a, i, ctx, arms); out.rooms[i] = { ...V1.infoOf(r), id: r.id, twin: seen.has(same[used.length + i]), same: unchanged(w) }; out.rows.push(...w.rows); out.lost.push(...w.lost); });
    fs.writeFileSync(arg("out"), JSON.stringify(out), { mode: 0o600, flag: set === "test" ? "wx" : "w" }); console.log(set, "rooms", rs.length, "sales", out.rows.length);
  } else if (mode === "marks") report(read(arg("rows")));
  else if (mode === "power") {
    const want = arg("want") ? JSON.parse(arg("want")) : read(arg("split")).sets.test.season, trials = Number(arg("trials") || 200);
    [1, 0.5, 0].forEach((e) => { const p = power(read(arg("rows")), want, trials, e), pct = (o, k) => Math.round((100 * ((o || {})[k] || 0)) / trials) + "%"; console.log(`\n## effect x${e}, rooms ${JSON.stringify(want)}`); line("Mark", "met", "unclear", "missed"); Object.entries(p.hit).forEach(([k, v]) => line(k, pct(v, "met"), pct(v, "unclear"), pct(v, "missed"))); line("verdict", "pass " + pct(p.all, "pass"), "unclear " + pct(p.all, "unclear"), "fail " + pct(p.all, "fail")); });
  } else throw new Error("first argument: split, score, marks or power");
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(new URL(import.meta.url).pathname)) main();
