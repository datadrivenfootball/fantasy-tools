// Node driver for the snake-mode tests (JEG-1959).
//
// Usage: node tests/draft_snake_driver.js <mode> <input.json>
//   call   {fn, args}       DraftSnake[fn](...args), as JSON
//   mock   {bundle, teams, rounds, me, thirdRoundReversal, bench}
//          a full mock draft on the synthetic bundle: one recompute per pick
//          (open slots derived with DraftCore.assignSlots, as the board
//          does), each timed in wall-clock and CPU milliseconds; rivals take
//          the best market rank they need.
//          Run with node --expose-gc so the model build's garbage is collected
//          before the clock starts.
// Prints JSON on stdout.
"use strict";
const fs = require("fs");
const path = require("path");
const { performance } = require("perf_hooks");

const ROOT = path.resolve(__dirname, "..");
const S = require(path.join(ROOT, "app", "draft", "draft-snake.js"));
const [mode, file] = process.argv.slice(2);
const doc = JSON.parse(fs.readFileSync(file, "utf8"));

function mock(d) {
  const C = require(path.join(ROOT, "app", "draft", "draft-core.js"));
  const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));
  const LINEUP = require(path.join(ROOT, "config", "lineup_parameters.json"));
  const league = C.defaultLeague();
  league.teams = league.teams.slice(0, d.teams);
  while (league.teams.length < d.teams) league.teams.push({ name: "Team " + (league.teams.length + 1), budget: 200 });
  league.slots.BN = d.bench;
  const model = C.buildModel(d.bundle, league, {}, LINEUP);
  const order = S.pickOrder(d.teams, d.rounds, { thirdRoundReversal: !!d.thirdRoundReversal });
  const rank = (o) => (isFinite(model.prices.ours[o.key]) ? model.prices.ours[o.key] : 0);
  // The model is built once before the draft; collect its garbage now so a
  // pause from it is not charged to the first picks (run with --expose-gc).
  if (global.gc) global.gc();
  const owned = league.teams.map(() => []);
  const taken = {};
  const times = [], cpu = [], violations = [], ours = [], snapshots = {};
  for (let now = 1; now <= order.length; now += 1) {
    const t0 = performance.now(), c0 = process.cpuUsage();
    const teams = owned.map((o, i) => ({ id: i, open: C.assignSlots(league.slots, o, model.pos, rank).open }));
    const avail = model.order.filter((k) => !taken[k]);
    const res = S.recompute({ order, me: d.me, now, teams, players: S.playersFromModel(model, avail) });
    times.push(performance.now() - t0);
    const c1 = process.cpuUsage(c0);
    cpu.push((c1.user + c1.system) / 1000);

    const sum = res.rows.reduce((s, r) => s + r.pGone, 0);
    const eligible = res.rows.filter((r) => r.need > 0 && r.base > 0).length;
    const want = Math.min(res.picksBefore, eligible);
    if (Math.abs(sum - want) > 1e-6) violations.push({ now, kind: "sum", sum, want });
    if (res.rows.some((r) => !(r.pGone >= 0 && r.pGone <= 1))) violations.push({ now, kind: "range" });
    if (res.recs.length > 3) violations.push({ now, kind: "recs" });
    if (d.snapshotAt && d.snapshotAt.indexOf(now) !== -1) {
      snapshots[now] = { onClock: res.onClock, ourPick: res.ourPick, afterPick: res.afterPick, nextPick: res.nextPick,
        picksBefore: res.picksBefore, recs: res.recs.map((c) => ({ key: c.key, pos: c.pos, score: c.score, reason: c.reason })),
        top: res.rows.slice(0, 40).map((r) => ({ key: r.key, pos: r.pos, availRank: r.availRank, pGone: r.pGone, stillThere: r.stillThere })) };
    }

    const team = order[now - 1];
    const round = Math.ceil(now / d.teams);
    let key = null;
    if (team === d.me && res.recs.length) key = res.recs[0].key;
    if (!key) {
      const t = teams[team];
      const late = round > d.rounds - 2;
      const pick = res.rows.find((r) => E.needFactor(t, r.pos) > 0 && (late || (r.pos !== "K" && r.pos !== "DST")))
        || res.rows.find((r) => E.needFactor(t, r.pos) > 0);
      key = pick ? pick.key : null;
    }
    if (!key) { violations.push({ now, kind: "no pick" }); continue; }
    taken[key] = 1;
    owned[team].push({ key, price: 0 });
    if (team === d.me) ours.push([now, key, model.pos[key]]);
  }
  const sorted = times.slice().sort((a, b) => a - b);
  const cpuSorted = cpu.slice().sort((a, b) => a - b);
  return { picks: order.length, maxMs: sorted[sorted.length - 1], medianMs: sorted[Math.floor(sorted.length / 2)],
    maxCpuMs: cpuSorted[cpuSorted.length - 1], medianCpuMs: cpuSorted[Math.floor(cpuSorted.length / 2)],
    totalMs: times.reduce((s, x) => s + x, 0), violations, ours, snapshots,
    overflow: owned.map((o) => C.assignSlots(league.slots, o, model.pos, rank).overflow) };
}

let out;
if (mode === "call") out = S[doc.fn].apply(null, doc.args);
else if (mode === "mock") out = mock(doc);
else throw new Error(`unknown mode ${mode}`);
process.stdout.write(JSON.stringify(out, (k, v) => (v === Infinity ? "Infinity" : v)));
