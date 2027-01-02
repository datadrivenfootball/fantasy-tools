// JEG-2412: splits the one-QB Sleeper auctions into design, test and reserved sets before any player's price is read.
//
//   node tools/draft_one_qb_split.mjs --state S.json --out SPLIT.json
//
// Keep S and SPLIT out of the repo: they hold auction IDs. Prints counts only. The reserved set is for the price-range
// work (JEG-2372): loadRooms() refuses to return it unless it is asked for by name.
import fs from "node:fs";
import { createHash } from "node:crypto";
import * as T from "./draft_two_qb_score.mjs";

const arg = (n) => { const i = process.argv.indexOf("--" + n); return i < 0 ? null : process.argv[i + 1]; };
const sha = (x) => createHash("sha256").update(x).digest("hex"), count = (xs) => xs.reduce((o, x) => { o[x] = (o[x] || 0) + 1; return o; }, {});
export const SETS = { design: 0.35, test: 0.4, reserved: 0.25 }, SEED = 2412;
const STOCK = 9; // the same scoring in this many rooms is a site default, not one league: the three big ones are 69, 53 and 13 rooms, the next 6
const KICKOFF = { 2023: "2023-09-08T00:20:00Z", 2024: "2024-09-06T00:20:00Z", 2025: "2025-09-05T00:20:00Z", 2026: "2026-09-10T00:20:00Z" };

export const isOneQb = (a) => a.fits && a.qb === 1 && a.positions.filter((p) => p === "QB" || p === "SUPER_FLEX").join() === "QB";
// The two-QB score's rules with each season's own first game. Reads team spending, never a player's price.
export const reasonOut = (a) => T.reasonOut(a, { from: Date.parse(`${a.season}-08-01T05:00:00Z`), to: Date.parse(KICKOFF[a.season]), qb: 1 });
const scoring = (a) => JSON.stringify(Object.entries(a.scoring || {}).filter(([, v]) => v).map(([k, v]) => [k, +v.toFixed(3)]).sort());

// Which rooms may share people. The crawl read one person's auctions at a time, 2026 back to 2023, so a run of rooms
// in which the season never rises is one person's (or a few people's). Rooms with the same unusual scoring are linked too.
export function linkedGroups(all) {
  const seasons = Object.values(all).map((a) => Number(a.season)), run = {}; let r = 0;
  Object.keys(all).forEach((id, i) => { if (i && seasons[i] > seasons[i - 1]) r += 1; run[id] = "run" + r; });
  const ids = Object.keys(all).filter((id) => isOneQb(all[id])), held = count(ids.map((id) => scoring(all[id])));
  const up = Object.fromEntries(ids.map((id) => [id, id])), root = (i) => (up[i] === i ? i : root(up[i])), seen = {};
  ids.forEach((id) => { const s = scoring(all[id]); [run[id], ...(held[s] < STOCK ? [s] : [])].forEach((k) => { if (k in seen) up[root(id)] = root(seen[k]); else seen[k] = id; }); });
  return Object.fromEntries(ids.map((id) => [id, root(id)]));
}
function rng(seed) { let t = seed; return () => { t = (t + 0x6d2b79f5) | 0; let z = Math.imul(t ^ (t >>> 15), 1 | t); z = (z + Math.imul(z ^ (z >>> 7), 61 | z)) ^ z; return ((z ^ (z >>> 14)) >>> 0) / 4294967296; }; }
// Groups in a seeded order, biggest first; each goes whole to the set that is furthest short in the group's own
// seasons and scoring types.
export function split(all) {
  const group = linkedGroups(all), by = {}, next = rng(SEED);
  Object.keys(group).sort().forEach((id) => { (by[group[id]] = by[group[id]] || []).push(id); });
  const cell = (id) => all[id].season + (all[id].scoring.rec >= 0.75 ? " full" : " half"), used = Object.keys(group).filter((id) => !reasonOut(all[id])), want = count(used.map(cell));
  const got = Object.fromEntries(Object.keys(SETS).map((s) => [s, {}])), out = {};
  Object.values(by).map((ids) => ({ ids, n: ids.filter((id) => !reasonOut(all[id])).length, r: next() })).sort((a, b) => b.n - a.n || a.r - b.r).forEach(({ ids, r }) => {
    const mine = count(ids.filter((id) => !reasonOut(all[id])).map(cell)), need = (s) => Object.entries(mine).reduce((t, [c, n]) => t + n * (SETS[s] - (got[s][c] || 0) / want[c]), 0);
    const names = Object.keys(SETS), x = Object.keys(mine).length ? names.slice().sort((a, b) => need(b) - need(a))[0] : r < SETS.design ? "design" : r < SETS.design + SETS.test ? "test" : "reserved";
    Object.entries(mine).forEach(([c, n]) => { got[x][c] = (got[x][c] || 0) + n; });
    ids.forEach((id) => { out[id] = { set: x, group: group[id], in: !reasonOut(all[id]) }; });
  });
  return out;
}
// The rooms of one set that meet the rules, each with its id, linked group and settings twin.
export function loadRooms(stateFile, splitFile, name) {
  if (name === "reserved") throw new Error("the reserved set is for JEG-2372");
  const all = JSON.parse(fs.readFileSync(stateFile, "utf8")).auctions, s = JSON.parse(fs.readFileSync(splitFile, "utf8")).rooms;
  return Object.keys(s).filter((id) => s[id].set === name && s[id].in).map((id) => ({ id, a: all[id], group: s[id].group }));
}
function main() {
  const raw = fs.readFileSync(arg("state"), "utf8"), all = JSON.parse(raw).auctions, s = split(all), ids = Object.keys(s), rows = {};
  Object.keys(SETS).forEach((x) => { const mine = ids.filter((id) => s[id].set === x), use = mine.filter((id) => s[id].in);
    rows[x] = { rooms: use.length, held: mine.length, groups: new Set(use.map((id) => s[id].group)).size, biggest: Math.max(...Object.values(count(use.map((id) => s[id].group)))), season: count(use.map((id) => all[id].season)),
      half: count(use.filter((id) => all[id].scoring.rec < 0.75).map((id) => all[id].season)), bench9: use.filter((id) => all[id].rounds - all[id].positions.filter((p) => p !== "BN" && p !== "IR").length <= 9).length, sha256: sha(mine.slice().sort().join("\n")) }; });
  fs.writeFileSync(arg("out"), JSON.stringify({ seed: SEED, state: sha(raw), sets: rows, rooms: s }), { mode: 0o600, flag: "wx" });
  console.log("state", sha(raw).slice(0, 12)); Object.entries(rows).forEach(([k, v]) => console.log(k, JSON.stringify(v)));
}
if (process.argv[1] && fs.realpathSync(process.argv[1]) === fs.realpathSync(new URL(import.meta.url).pathname)) main();
