// The managed-season judge, its data and its run script (JEG-2288 round 2).
// Judge and rule tests use made-up players. Tests that need the private inputs
// are skipped where those are missing.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { uniform } from "../tools/draft_sim.mjs";
import * as D from "../tools/draft_season_data.mjs";
import { playSeason, prepareSeason, ROSTER } from "../tools/draft_season_judge.mjs";
import * as R from "../tools/draft_season_run.mjs";
import { randomRosters } from "../tools/draft_season_calibrate.mjs";

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`);
const git = (...a) => execFileSync("git", ["-C", D.ROOT, ...a], { encoding: "utf8", maxBuffer: 1 << 28 });

// One team. Every week a player is projected his number and scores 1 more.
// Weekly best lineup: QB1 20, RB1 15, RB2 12, WR1 14, WR2 13, WR3 11, TE1 8,
// FLEX RB3 10 = 103 projected, 111 scored.
const TEAM = { QB1: 20, QB2: 16, RB1: 15, RB2: 12, RB3: 10, RB4: 5, WR1: 14, WR2: 13, WR3: 11, WR4: 9, WR5: 4.5, TE1: 8, TE2: 3 };
const FREE = { RBfree: 3.9, WRfree: 3.5, TEfree: 3.6, QBfree: 15 };
function small(weeks, change = {}) {
  const all = { ...TEAM, ...FREE }, keys = Object.keys(all);
  const proj = Array.from({ length: weeks }, (_, w) => Float64Array.from(keys, k => change[k]?.[w + 1] ?? all[k]));
  const act = proj.map(row => Float64Array.from(row, x => (x > 0 ? x + 1 : 0)));
  return { weeks, keys, pos: keys.map(k => k.slice(0, 2)), proj, act, pre: keys.map(k => all[k]) };
}
const play = (season, claims) => playSeason(prepareSeason(season), [Object.keys(TEAM)], Array.from({ length: season.weeks }, () => [0]), { claims, log: true });
const started = (r, week) => r.lineups.find(x => x.week === week).start;

test("hand-worked week: the best projected lineup, scored on actual points", () => {
  assert.equal(Object.keys(TEAM).length, ROSTER);
  const r = play(small(1), 1);
  near(r.perWeek[0], 111);
  assert.deepEqual(r.moves, []); // nobody free beats the worst bench player (3) by 1
});
test("hand-worked bye: the bench fills in", () => {
  // Without RB1: RB2 12, RB3 10 start and WR4 9 takes FLEX. 97 projected, 105 scored.
  const r = play(small(2, { RB1: { 2: 0 } }), 0);
  near(r.perWeek[0], (111 + 105) / 2);
  assert.ok(started(r, 2).includes("WR4") && !started(r, 2).includes("RB1"));
});
test("hand-worked injury with no backup: an empty spot scores 0, one claim fills it", () => {
  const hurt = { TE1: { 2: 0 }, TE2: { 2: 0 } };
  const none = play(small(2, hurt), 0), one = play(small(2, hurt), 1);
  near(none.perWeek[0], (111 + 102) / 2); // 95 projected on seven starters
  assert.equal(none.holes[0], 1);
  near(one.perWeek[0], (111 + 102 + 4.6) / 2);
  assert.deepEqual(one.moves, [{ week: 2, team: 0, add: "TEfree", drop: "TE2" }]);
  assert.deepEqual(one.pickups[0].TE, [1, 4.6]);
});
test("hand-worked claim: a free agent on the rise is added, kept and starts", () => {
  // Week 2 score (3.9 + 3.9 + 8.1) / 3 = 5.3, over TE2's 3 by more than 1. He starts at FLEX in week 3 at 11.
  const r = play(small(3, { RBfree: { 2: 8.1, 3: 11 } }), 1);
  assert.deepEqual(r.moves, [{ week: 2, team: 0, add: "RBfree", drop: "TE2" }]);
  assert.ok(started(r, 3).includes("RBfree"));
  near(r.perWeek[0], (111 + 111 + 112) / 3);
});
test("a claim needs an edge of 1 point, and a third QB is not hoarded", () => {
  assert.deepEqual(play(small(1, { RBfree: { 1: 4.1 } }), 1).moves, []); // score 3.97
  assert.equal(play(small(1, { RBfree: { 1: 4.3 } }), 1).moves.length, 1); // score 4.03
});
test("four weeks out halves a player's score, so he becomes the drop", () => {
  const out = { WR5: { 1: 0, 2: 0, 3: 0, 4: 0 }, TE2: { 1: 4, 2: 4, 3: 4, 4: 4 } }; // WR5 4.5 -> 2.25 in week 4
  const r = play(small(4, out), 1);
  assert.deepEqual(r.moves, [{ week: 4, team: 0, add: "RBfree", drop: "WR5" }]);
});

// A 12-team made-up league with injuries and noise.
function big(tag = "a") {
  const pos = [], base = [];
  for (const [p, n, top] of [["QB", 40, 24], ["RB", 90, 20], ["WR", 110, 20], ["TE", 50, 15]]) for (let i = 0; i < n; i += 1) { pos.push(p); base.push(top * 0.97 ** i); }
  const keys = pos.map((p, i) => p + i), weeks = 17;
  const proj = Array.from({ length: weeks }, (_, w) => Float64Array.from(base, (b, i) => (uniform(tag, w, i, "out") < 0.2 ? 0 : b * (0.6 + 0.8 * uniform(tag, w, i, "p")))));
  const act = proj.map((row, w) => Float64Array.from(row, (x, i) => (x ? x * 2 * uniform(tag, w, i, "act") : 0)));
  const rosters = Array.from({ length: 12 }, () => []);
  for (const [p, n] of [["QB", 1], ["RB", 5], ["WR", 5], ["TE", 2]]) { const at = keys.filter((_, i) => pos[i] === p); for (let i = 0; i < n * 12; i += 1) rosters[i % 12].push(at[i]); }
  return { season: { weeks, keys, pos, proj, act, pre: base }, rosters, order: D.claimOrder(weeks, 12, tag) };
}
test("no hindsight: actual points and later weeks never change a lineup or a claim", () => {
  const { season, rosters, order } = big();
  const run = s => playSeason(prepareSeason(s), rosters, order, { claims: 1, log: true });
  const a = run(season), b = run({ ...season, act: season.act.map(r => r.map((_, i) => uniform("other", i) * 40)) });
  assert.ok(a.moves.length > 50);
  assert.deepEqual([a.moves, a.lineups], [b.moves, b.lineups]);
  assert.notDeepEqual(a.perWeek, b.perWeek);
  const cut = 9, later = run({ ...season, proj: season.proj.map((r, w) => (w < cut ? r : r.map((_, i) => 30 * uniform("later", w, i)))) });
  const upTo = l => l.filter(x => x.week <= cut);
  assert.deepEqual([upTo(a.moves), upTo(a.lineups)], [upTo(later.moves), upTo(later.lineups)]);
});
test("the same rosters score a 0 difference, and playing a season changes nothing it is given", () => {
  const { season, rosters, order } = big(), prepared = prepareSeason(season), before = JSON.stringify([rosters, order]);
  for (const claims of [0, 1, 2]) assert.deepEqual(playSeason(prepared, rosters, order, { claims }), playSeason(prepared, rosters, order, { claims }));
  assert.equal(JSON.stringify([rosters, order]), before);
});
test("no player is ever on two teams and rosters stay full", () => {
  const { season, rosters, order } = big("b"), on = new Map();
  rosters.forEach((r, t) => r.forEach(k => on.set(k, t)));
  playSeason(prepareSeason(season), rosters, order, { claims: 2, log: true }).moves.forEach(m => {
    assert.equal(on.has(m.add), false); assert.equal(on.get(m.drop), m.team);
    on.delete(m.drop); on.set(m.add, m.team);
  });
  assert.equal(on.size, 12 * ROSTER);
});
test("claim order comes from the seed, not from the rosters or the arm", () => {
  assert.deepEqual(D.claimOrder(17, 12, 5, 3, 0), D.claimOrder(17, 12, 5, 3, 0));
  assert.notDeepEqual(D.claimOrder(17, 12, 5, 3, 0), D.claimOrder(17, 12, 5, 4, 0));
  D.claimOrder(17, 12, 5, 3, 0).forEach(w => assert.deepEqual([...w].sort((a, b) => a - b), Array.from({ length: 12 }, (_, i) => i)));
});

test("data helpers: filled projections, dollar curve, game pattern, world points", () => {
  // Preseason 10 counts as 3 games. Week 2 is a bye; week 4 keeps its own projection.
  const f = D.fillProjections({ 4: 9 }, { 1: 20, 3: 5, 4: 7, 5: 0 }, 10, 5);
  assert.deepEqual([f.filled, f.proj[1], f.proj[2], f.proj[3], f.proj[4], f.proj[5]], [3, 10, undefined, 12.5, 9, (30 + 32) / 6]);
  const c = D.dollarCurve([[1, 5], [11, 10], [21, 14]]);
  assert.deepEqual([c(0), c(6), c(21), c(31)], [5, 7.5, 14, 14 + 10 * 9 / 20]);
  assert.deepEqual(D.gamePattern({ 1: 10, 3: 30 }, [1, 2, 3]), [0.5, null, 1.5]);
  const m = { ppg: { a: 9, b: 4 }, pos: { a: "RB", b: "RB" }, prices: { ours: { a: 11 }, market: {} }, curve: { RB: c } };
  assert.deepEqual(D.worldPoints(m, { a: 11 }, { a: 21 }), { pre: { a: 9, b: 4 }, real: { a: 13, b: 4 } });
});

test("the plan's sizes: 96 chunks, no draft twice, reported arms on half", () => {
  const list = R.chunkList(), key = c => c.world + c.seed, n = {}, half = {};
  list.forEach(c => { n[key(c)] = (n[key(c)] || 0) + R.PLAN.chunk; if (c.arms.length === 4) half[key(c)] = (half[key(c)] || 0) + R.PLAN.chunk; });
  assert.equal(new Set(list.map(c => c.id)).size, 96);
  R.SEEDS.forEach(s => { assert.deepEqual([n[`wrong${s}`], n[`right${s}`], n[`old${s}`]], [300, 300, 150]); assert.deepEqual([half[`wrong${s}`], half[`old${s}`]], [150, undefined]); });
  [...D.REAL, 2026].forEach(y => assert.deepEqual([n[`real${y}${R.SEEDS[0]}`], half[`real${y}${R.SEEDS[0]}`]], [150, 75]));
  assert.deepEqual(list.slice(0, 4).map(c => [c.world, c.from]), [["wrong", 0], ["wrong", 25], ["wrong", 0], ["wrong", 25]]);
  assert.deepEqual([5, 7.5, 9, 20].map(R.sizeFor), [300, 300, 450, 600]);
  assert.equal(R.ARMS.set.benchWeight, 0.35);
});
test("the verdict applies the plan's rules", () => {
  const win = { wrong: { mean: 1.5, se: 0.3 }, seeds: [1.2, 1.8], right: { mean: 0.5, se: 0.3 }, real: [1, -1, 2, 0, 1], claims0: 0.4, claims2: 1, old: 0.9 };
  const v = x => R.verdict({ ...win, ...x }).result;
  assert.equal(v({}), "PASS");
  assert.equal(v({ wrong: { mean: 0.99, se: 0.1 } }), "UNCLEAR");
  assert.equal(v({ wrong: { mean: 1.5, se: 0.8 } }), "UNCLEAR");
  assert.equal(v({ seeds: [-0.1, 3.1] }), "UNCLEAR");
  assert.equal(v({ wrong: { mean: 0.3, se: 0.3 } }), "FAIL");
  assert.equal(v({ right: { mean: -0.5, se: 0.3 } }), "PASS");
  assert.equal(v({ right: { mean: -0.7, se: 0.3 } }), "FAIL");
  assert.equal(v({ real: [1, -4, 2, 0, 0] }), "UNCLEAR"); // below 0 by luck-sized amounts
  assert.equal(v({ real: [-3, -4, -3, -4, -3] }), "FAIL");
  assert.equal(v({ claims0: -0.1 }), "UNCLEAR");
  assert.equal(v({ claims2: 0 }), "UNCLEAR");
  assert.equal(v({ old: -0.1 }), "UNCLEAR");
});

test("private data stays out of git", () => {
  assert.ok(R.isIgnored(path.join(D.PRIVATE, "runs", "x.json")) && R.isIgnored(path.join(D.PRIVATE, "bundle_2026.json")));
  assert.equal(R.isIgnored(path.join(D.ROOT, "tools", "x.json")), false);
  assert.deepEqual([R.numbersOnly([{ draft: 1, buy: { x: 2 } }]), R.numbersOnly([{ id: "00-1" }]), R.numbersOnly({ a: null })], [true, false, false]);
  const tracked = git("ls-files", "-s").trim().split("\n").map(l => { const [meta, file] = l.split("\t"); return { blob: meta.split(" ")[1], file }; });
  const named = /(^|\/)(consensus_20\d\d\.csv|consensus-adp\.json|bundle_2026\.json)$|^data\/private\//;
  assert.deepEqual(tracked.filter(t => named.test(t.file)).map(t => t.file), []);
  // The two sources' own marks, whatever the file is called. Joined here so this file has neither.
  const grep = (...a) => { try { return git("grep", "--cached", "-lE", ...a).trim().split("\n"); } catch { return []; } };
  assert.deepEqual(grep(["fantasypros-20[0-9][0-9]", "composite"].join("-")), []);
  assert.deepEqual(grep(["arc-jeg1873", "consensus-adp"].join("-")), []);
  // Exact copies under any name.
  const files = Object.keys(D.PINNED).filter(f => fs.existsSync(f)), blobs = new Set(files.map(f => git("hash-object", "--no-filters", f).trim()));
  assert.deepEqual(tracked.filter(t => blobs.has(t.blob)).map(t => t.file), []);
  // Nothing this work adds holds a player id, so no player-level table can slip in.
  const ours = tracked.map(t => t.file).filter(f => /draft_season|jeg-2288/.test(f));
  assert.ok(ours.length > 0);
  assert.deepEqual(grep(["00", "00[0-9]{5}"].join("-"), "--", ...ours), []);
});

const missing = D.inputProblems(), skip = missing.length ? `private inputs not here: ${missing[0]}` : false;
// Private player names a text holds, whatever its format or word order.
const letters = s => s.toLowerCase().replace(/[^a-z]/g, "");
const namesIn = (text, names) => { const t = letters(text); return names.filter(n => t.includes(letters(n)) || t.includes(letters(n.split(" ").slice(1).join("") + n.split(" ")[0]))); };
test("no file in this work holds a table of private player names", { skip }, () => {
  const names = [...new Set([...D.REAL, 2026].flatMap(y => Object.values(D.market(y).prices.players).map(p => p.name)))].filter(n => letters(n).length >= 9);
  assert.ok(names.length > 1000);
  const some = names.slice(100, 120), last = some.map(n => `${n.split(" ").slice(1).join(" ")}, ${n.split(" ")[0]}`);
  for (const table of [some.map(n => `${n},12.5`).join("\n"), JSON.stringify(some.map(n => n.toUpperCase())), last.join(";")]) assert.ok(namesIn(table, names).length >= 20);
  let changed = [];
  try { changed = git("diff", "--cached", "--name-only", "--diff-filter=d", git("merge-base", "origin/main", "HEAD").trim()).trim().split("\n"); } catch { /* no origin/main here */ }
  const files = [...new Set([...changed, ...git("ls-files").trim().split("\n").filter(f => /draft_season|jeg-2288/.test(f))])].filter(Boolean);
  assert.ok(files.length >= 7);
  files.forEach(f => { const found = namesIn(git("show", `:${f}`), names); assert.ok(found.length <= 5, `${f} names ${found.length} players from the private data`); });
});
test("real seasons: every counted season loads, and stars nobody projected are filled", { skip }, () => {
  [...D.REAL, 2026].forEach(y => {
    const m = D.market(y), s = D.realSeason(y), at = new Map(s.keys.map((k, i) => [k, i]));
    const top = Object.keys(m.prices.market).sort((a, b) => m.prices.market[b] - m.prices.market[a]).slice(0, 120).map(k => at.get(k));
    assert.equal(s.weeks, y === 2019 || y === 2026 ? 16 : 17);
    assert.ok(top.filter(i => s.act.some(w => w[i] > 0)).length >= 112, `${y}: too few with games`);
    top.forEach(i => s.act.forEach((w, n) => assert.ok(!w[i] || s.proj[n][i] > 0, `${y}: ${s.keys[i]} played week ${n + 1} with no projection`)));
  });
});
test("values right: true points equal the projection; byes and misses never score", { skip }, () => {
  const m = D.market(2026), p = D.worldPoints(m, m.prices.ours, m.prices.ours);
  assert.deepEqual(p.pre, p.real);
  const s = D.madeUpSeason(m, p, {}, 1, 0, 0);
  assert.deepEqual(s, D.madeUpSeason(m, p, {}, 1, 0, 0));
  s.keys.forEach((k, i) => s.proj.forEach((w, n) => { if (n + 1 === m.bye[k]) assert.equal(w[i], 0); if (!(w[i] > 0)) assert.equal(s.act[n][i], 0); }));
});
test("breakouts: unlisted players only, the same deal every time, and prices never hint at them", { skip }, () => {
  const m = D.market(2026), p = D.worldPoints(m, m.prices.ours, m.prices.ours), deal = D.dealBreakouts(m, 1, 0, 0), before = JSON.stringify([m.prices, m.ppg]);
  assert.ok(deal.size > 60);
  [...deal.keys()].forEach(k => assert.ok(!D.isListed(m, k) && !(m.prices.ours[k] > 0) && !(m.overall[k] <= D.LISTED)));
  assert.deepEqual([...D.dealBreakouts(m, 1, 0, 0)], [...deal]);
  assert.notDeepEqual([...D.dealBreakouts(m, 1, 0, 1).keys()], [...deal.keys()]);
  // The deal ignores what anyone projected, and dealing changes no price or projection.
  assert.deepEqual([...D.dealBreakouts({ ...m, ppg: {} }, 1, 0, 0)], [...deal]);
  const s = D.madeUpSeason(m, p, {}, 1, 0, 0), at = new Map(s.keys.map((k, i) => [k, i]));
  assert.equal(JSON.stringify([m.prices, m.ppg]), before);
  Object.keys(m.pos).filter(k => !D.isListed(m, k) && !deal.has(k)).forEach(k => assert.ok(s.proj.every(w => w[at.get(k)] === 0)));
  // Preseason, a dealt player looks like any other unlisted one: his own number.
  [...deal.keys()].forEach(k => assert.equal(s.pre[at.get(k)], p.pre[k] ?? NaN));
  // Every arm is scored on these seasons: they are built from seed and draft only.
  assert.deepEqual(R.draftSeasons("wrong", 1, 0), R.draftSeasons("wrong", 1, 0));
});
test("the old setting is unchanged by the amendment", { skip }, () => {
  const m = D.market(2026), p = D.worldPoints(m, m.prices.ours, m.prices.ours), s = D.madeUpSeason(m, p, { breakouts: false }, 1, 0, 0);
  s.keys.forEach((k, i) => { const level = [...new Set(s.proj.map(w => w[i]).filter(Boolean))]; assert.ok(level.length <= 1 && (!level.length || level[0] === m.ppg[k])); });
});
test("step 4 keeps every position in points order, with no jump", { skip }, () => {
  const m = D.market(2026), s = D.madeUpSeason(m, D.worldPoints(m, m.prices.ours, m.prices.ours), {}, 1, 0, 0), at = new Map(s.keys.map((k, i) => [k, i]));
  D.SKILL.forEach(p => {
    const list = Object.keys(m.ppg).filter(k => m.pos[k] === p && D.isListed(m, k) && m.ppg[k] > 0).sort((a, b) => m.ppg[a] - m.ppg[b]);
    assert.ok(list.length >= 25);
    list.forEach((k, i) => {
      assert.equal(s.pre[at.get(k)], D.playedLevel(p, m.ppg[k]));
      if (i && m.ppg[k] > m.ppg[list[i - 1]]) assert.ok(s.pre[at.get(k)] > s.pre[at.get(list[i - 1])], `${p}: order swapped`);
    });
    D.levelPoints(p).forEach(([x, y]) => near(D.playedLevel(p, x), y)); // through the band averages
    for (let x = 0; x < 45; x += 0.01) { const step = D.playedLevel(p, x + 0.01) - D.playedLevel(p, x); assert.ok(step > 0 && step < 0.03, `${p} at ${x}: ${step}`); }
  });
});
test("step 4 is applied to preseason and true points separately", { skip }, () => {
  const m = D.market(2026), k = Object.keys(m.rank).find(x => m.pos[x] === "RB" && m.rank[x] === 30), points = { pre: { [k]: 8 }, real: { [k]: 14 } };
  let checked = 0;
  for (let d = 0; d < 20; d += 1) {
    const [on, off] = [{}, { played: false }].map(o => D.madeUpSeason(m, points, o, 1, d)), i = on.keys.indexOf(k);
    near(on.pre[i], D.playedLevel("RB", 8)); assert.equal(off.pre[i], 8);
    [[0, 8], [16, 14]].forEach(([w, x]) => { if (off.proj[w][i] > 0) { near(on.proj[w][i] / off.proj[w][i], D.playedLevel("RB", x) / x); checked += 1; } });
    on.act.forEach((row, w) => near(row[i], off.act[w][i] * D.playedLevel("RB", 14) / 14));
  }
  assert.ok(checked > 10);
});
test("calibration reads the donor seasons only and drafts listed players at random", { skip }, () => {
  D.REAL.concat(2026).forEach(y => assert.throws(() => D.donorMarket(y), /not a donor/));
  const m = D.donorMarket(2020), r = randomRosters(m, "t", 1), all = r.flat();
  assert.equal(new Set(all).size, 12 * ROSTER);
  assert.ok(all.every(k => D.isListed(m, k)));
});
test("one arm twice scores a 0 difference in every world", { skip }, () => {
  ["wrong", "right", "old", "real2019", "real2026"].forEach(w => {
    const score = () => R.scoreRoom(R.draftRoom(w, 1, 0, "buy"), R.draftSeasons(w, 1, 0));
    assert.deepEqual(score(), score());
  });
});
test("the run script: spread check first, resumes, hides scores until done, then applies the rules (made-up scores)", { skip }, () => {
  const dir = path.join(D.PRIVATE, "dry"), script = path.join(D.ROOT, "tools", "draft_season_run.mjs");
  const go = cmd => execFileSync(process.execPath, [script, cmd], { encoding: "utf8", env: { ...process.env, DRAFT_SEASON_DRY: "9" }, stdio: ["ignore", "pipe", "pipe"] });
  fs.rmSync(dir, { recursive: true, force: true });
  try {
    const full = go("start"), size = JSON.parse(fs.readFileSync(path.join(dir, "size.json"), "utf8"));
    assert.ok(size.spread > 7.5 && size.perSeed > 300 && size.perSeed <= 600);
    assert.match(full, /^4 of 96 chunks done.*\nSpread after 100 drafts/m);
    assert.match(full, /VERDICT: PASS/);
    const names = fs.readdirSync(dir).filter(f => /_\d+\.json$/.test(f));
    assert.equal(names.length, 96 + 2 * (size.perSeed - 300) / 25);
    assert.equal(fs.existsSync(path.join(dir, "lock")), false);
    const kept = fs.statSync(path.join(dir, names[5])).mtimeMs, gone = [names[0], names[40]];
    gone.forEach(f => fs.rmSync(path.join(dir, f)));
    for (const cmd of ["status", "summary"]) assert.doesNotMatch(go(cmd), /VERDICT|\+\/-/);
    assert.match(go("start"), /VERDICT: PASS/);
    assert.equal(fs.statSync(path.join(dir, names[5])).mtimeMs, kept); // finished chunks are not run again
    const one = path.join(dir, names[5]);
    fs.writeFileSync(one, JSON.stringify({ ...JSON.parse(fs.readFileSync(one, "utf8")), code: "other" }));
    assert.throws(() => go("summary"), /different code/);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
test("the buy limit repeats round 1 on seeds 2 and 3 (first 3 drafts; `repeat` checks the rest)", { skip: skip || !fs.existsSync(path.join(D.PRIVATE, "round1")) }, () => {
  [2, 3].forEach(seed => execFileSync(process.execPath, [path.join(D.ROOT, "tools", "draft_season_run.mjs"), "repeat", "--seed", String(seed), "--drafts", "3"], { stdio: "pipe" }));
});
