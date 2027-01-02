// The Game plan test's harness (JEG-2399): the bidding rule, the sales mirrored
// onto a board state, and the frozen marks. Made-up players only. The same checks
// on private prices: node tools/draft_gameplan_run.mjs check
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import test from "node:test";
import { simulate } from "../tools/draft_sim.mjs";
import { LEAGUE, ROOT, SKILL, SLOTS } from "../tools/draft_season_data.mjs";
import * as A from "../tools/draft_gameplan_room.mjs";
import { chunkList, finiteOnly, PLAN, SEEDS, sizeFor, verdict } from "../tools/draft_gameplan_run.mjs";

const require = createRequire(import.meta.url), C = require("../app/draft/draft-core.js"), E = require("../app/draft/draft-engine.js");
const bundle = JSON.parse(execFileSync("python3", ["-c", "import json; from tests.draft_app_fixture import bundle; print(json.dumps(bundle()))"], { cwd: ROOT, encoding: "utf8", maxBuffer: 1 << 26 }));
const league = { ...C.defaultLeague(), slots: SLOTS, scoring: { ...E.SCORING_PRESETS.yahoo_half } };
const model = C.buildModel(bundle, league, {}, JSON.parse(fs.readFileSync(path.join(ROOT, "config", "lineup_parameters.json"), "utf8")));
const skill = Object.keys(model.pos).filter(k => SKILL.includes(model.pos[k]));
const prices = { ...model.prices, values: model.values, players: Object.fromEntries(skill.map(k => [k, { pos: model.pos[k] }])),
  ecrRank: Object.fromEntries(skill.map(k => [k, model.players[k].ecr.HALF.rank])) };
const draft = (arm, n, truth, more) => A.draftArm(arm, { model, league, prices, simLeague: LEAGUE, draft: n, seed: 7, truth, ...more });
const CASES = [[0, false], [1, false], [2, true], [3, true]];

// Hand-made spots. T = target, B = backups.
const spot = (slot, key, shouldSell, ...backups) => ({ slot, status: key ? "target" : "open", key, shouldSell, backups: backups.map(k => ({ key: k })) });
const SPOTS = [spot("RB", "rb1", 40, "rb2", "rb3"), spot("WR", "wr1", 30, "wr2"), spot("FLEX", "wr3", 12, "rb3", "wr2"), spot("BN", "rb4", 3, "rb5"), spot("BN", null, 1)];
const bid = (key, pos, limit, ...sold) => { const d = A.decide(SPOTS, key, pos, limit, k => sold.includes(k)); return d && [d.rule, SPOTS.indexOf(d.spot), d.bid]; };

test("rule 1: a target with an open spot, up to Bid to", () => assert.deepEqual(bid("rb1", "RB", 47), [1, 0, 47]));
test("rule 2: a backup only once the target is gone, and for the dearest such spot", () => {
  assert.deepEqual(bid("rb2", "RB", 20, "rb1"), [2, 0, 20]);
  assert.deepEqual(bid("rb3", "RB", 20, "rb1", "wr3"), [2, 0, 20]);
  assert.deepEqual(bid("wr2", "WR", 20, "wr1", "wr3"), [2, 1, 20]);
  assert.deepEqual(bid("rb2", "RB", 20), [3, 4, 1]); // his target is there: only the unplanned $1 spot
});
test("rule 3: anyone who fits, at the lower of Bid to and the spot's price, once target and backups are gone", () => {
  assert.deepEqual(bid("x", "RB", 50, "rb1", "rb2", "rb3"), [3, 0, 40]);
  assert.deepEqual(bid("x", "RB", 9, "rb1", "rb2", "rb3"), [3, 0, 9]);
  assert.deepEqual(bid("x", "TE", 50, "wr3", "rb3", "wr2"), [3, 2, 12]);
  assert.deepEqual(bid("x", "QB", 50, "rb1", "rb2", "rb3"), [3, 4, 1]); // a QB fits only the bench
  assert.equal(A.decide(SPOTS.slice(0, 4), "x", "RB", 50, k => k === "rb1" || k === "rb2"), null); // rb3 is left: pass
});
test("a buy closes the spot he was bid on for; one we never bid on closes the cheapest he fits", () => {
  const pos = { rb1: "RB", rb2: "RB", te9: "TE", rb4: "RB" }, plan = { spots: [spot("K", "k1", 1), ...SPOTS] }, slots = (...sales) => A.openSpots(plan, 0, sales.map(([key, team]) => ({ key, team })), 0, pos);
  assert.deepEqual(slots().open, SPOTS);
  assert.deepEqual(slots(["rb1", 0]).open, SPOTS.slice(1));
  assert.deepEqual(slots(["rb1", 5], ["rb2", 0]).open, SPOTS.slice(1));
  assert.deepEqual(slots(["rb2", 5]).open, SPOTS);
  assert.deepEqual(slots(["te9", 0]).open, SPOTS.slice(0, 4));
  assert.equal(slots(["te9", 0]).misfits, 0);
});

test("two arms with the same plan draft the same roster", () => CASES.forEach(([n, truth]) => {
  const stick = draft("stick", n, truth), same = draft("follow", n, truth, { replan: A.SAME });
  assert.ok(same.agent.report().plans > 50, "it did not plan again after the sales");
  assert.deepEqual(same.room.saleLog, stick.room.saleLog);
  assert.deepEqual(same.room.rosters, stick.room.rosters);
}));
test("Follow reads a new plan, made now, after each sale", () => {
  const seen = [], follow = draft("follow", 0, false, { replan: (state, m, first, n) => { const r = A.REPLAN.follow(state, m, first, n); seen.push([n, state.picks.length, r]); return r; } });
  const before = new Set(follow.agent.first.spots.map(s => s.key));
  seen.forEach(([n, picks, r]) => { assert.equal(r.at, n); assert.equal(picks, n); });
  assert.ok(seen.some(([, , r]) => r.plan.spots.some(s => s.status === "target" && !before.has(s.key))));
});
test("the board's state follows the auction: Bid to buys exactly what JEG-2288's buy limit buys", () => CASES.forEach(([n, truth]) => {
  const mine = draft("bidto", n, truth), old = simulate({ prices, league: LEAGUE, policy: { rule: "B", factor: "personal" }, draft: n, seed: 7, truth });
  assert.deepEqual(mine.room.saleLog, old.saleLog);
  const der = C.derive(mine.agent.state, mine.agent.model);
  mine.room.rosters.forEach((r, i) => assert.deepEqual(der.teams[i].roster.map(x => x.key).sort(), r.slice().sort()));
  assert.equal(der.teams[mine.room.me].budgetLeft - 2, mine.room.unspent); // $1 each for K and DST
}));
test("every arm fills its roster, and the report is numbers", () => Object.keys(A.ARMS).forEach(arm => {
  const { room, agent } = draft(arm, 2, true), r = agent.report(), buys = room.rosters[room.me].length;
  assert.ok(room.filled);
  assert.equal(buys, 13);
  if (arm !== "bidto") assert.equal(r.rule1 + r.rule2 + r.rule3 + r.unbid, buys);
  const blocksN = r.blocks.reduce((t, b) => t + b.n, 0);
  assert.ok(blocksN > 0);  // players we have no price for are excluded (miss counts same set)
  assert.ok(Math.abs(r.blocks.reduce((t, b) => t + b.off, 0) / blocksN - r.miss) < 0.01);
}));
test("in a made-up world Should sell comes from the drawn prices, never the real lists", () => {
  assert.ok(model.prices.published);
  assert.equal(A.modelFor(model, prices), model);
  const { agent } = draft("stick", 2, true), flat = { ...prices, truth: {}, published: { market: {}, platform: {} } };
  assert.equal(agent.model.prices.published, undefined);
  assert.notDeepEqual(agent.model.prices.market, model.prices.market);
  assert.equal(A.modelFor(model, flat).prices.published, undefined);
});

test("a number that isn't finite is never saved", () => {
  assert.ok(finiteOnly([{ draft: 0, follow: { points: 101.5, blocks: [{ n: 0 }] } }]));
  for (const x of [NaN, Infinity, -Infinity, null, undefined, "7"]) assert.equal(finiteOnly([{ draft: 0, follow: { points: 1, blocks: [{ n: x }] } }]), false, String(x));
  const r = spawnSync(process.execPath, [path.join(ROOT, "tools", "draft_gameplan_run.mjs"), "chunk", "wrong_230301_0"], { encoding: "utf8", env: { ...process.env, GAMEPLAN_DRY: "Infinity" } });
  assert.notEqual(r.status, 0);
  assert.match(r.stderr, /other than finite numbers; refusing to write/);
});
test("Stick's players got without a bid, and who it had planned there", () => {
  const { agent } = draft("stick", 2, true), r = agent.report(), s = agent.sales, me = agent.state.me;
  const { unbid } = A.openSpots(agent.first, 0, s, me, agent.model.pos);
  assert.equal(unbid.length, r.unbid);
  const plan = { spots: SPOTS }, got = A.openSpots(plan, 0, [{ key: "te9", team: 0 }, { key: "rb1", team: 0 }], 0, { te9: "TE", rb1: "RB" });
  assert.deepEqual(got.unbid, []); // the unplanned $1 spot is rule 3
  assert.deepEqual(A.openSpots({ spots: SPOTS.slice(0, 4) }, 0, [{ key: "te9", team: 0 }], 0, { te9: "TE" }).unbid, [["te9", SPOTS[3]]]);
});

test("the plan's sizes and seeds", () => {
  assert.deepEqual(SEEDS, [230301, 230302]);
  const n = {};
  chunkList().forEach(c => { n[c.world] = (n[c.world] || 0) + PLAN.chunk; });
  assert.deepEqual(n, { wrong: 600, right: 600, real2019: 150, real2021: 150, real2022: 150, real2023: 150, real2025: 150, real2026: 150 });
  assert.equal(new Set(chunkList(600).map(c => c.id)).size, chunkList(600).length);
  assert.deepEqual([4, 7.5, 9, 20].map(sizeFor), [300, 300, 450, 600]);
});
test("the plan's marks", () => {
  const d = (wrong, right, real, harm, seeds = [0.6, 0.6]) => verdict({ follow: { wrong: { mean: wrong, se: 0.2 }, right: { mean: right, se: 0.2 }, seeds, real: Array(5).fill(real) }, harm: { mean: harm, se: 0.2 } });
  const both = (...a) => { const v = d(...a); return [v.follow, v.harm]; };
  assert.deepEqual(both(0.5, -0.4, 0, -0.59), ["PASS", "PASS"]);
  assert.deepEqual(both(0.49, 0, 0, -0.6), ["UNCLEAR", "UNCLEAR"]);
  assert.deepEqual(both(0.6, 0, -0.01, -1.39), ["UNCLEAR", "UNCLEAR"]);
  assert.deepEqual(both(0.6, 0, 0, -1.41, [1.3, -0.1]), ["UNCLEAR", "FAIL"]);
  assert.deepEqual(both(0.09, 0, 0, 0), ["FAIL", "PASS"]);
  assert.deepEqual(both(2, -0.41, 1, 0), ["FAIL", "PASS"]);
  assert.match(d(1, 0, 0, 0).screen, /lean into/);
  assert.match(d(1, 0, 0, -1).screen, /limit for players outside/);
  assert.match(d(0, 0, 0, 0).screen, /stops telling/);
});

test("the run script: spread check first, resumes, hides scores until done, then prints every table (made-up scores)", () => {
  const dir = path.join(ROOT, "data", "private", "jeg2399", "dry"), script = path.join(ROOT, "tools", "draft_gameplan_run.mjs");
  const go = (cmd, env) => spawnSync(process.execPath, [script, cmd], { encoding: "utf8", env: { ...process.env, GAMEPLAN_DRY: "9", GAMEPLAN_PROCESSES: "4", ...env } });
  // start, with one saved file changed: refused at once, nothing run, no lock left
  const refused = (file, edit) => {
    const at = path.join(dir, file), was = fs.readFileSync(at, "utf8"), n = fs.readdirSync(dir).length;
    fs.writeFileSync(at, JSON.stringify(edit(JSON.parse(was))));
    const r = go("start");
    assert.notEqual(r.status, 0);
    assert.match(r.stderr, new RegExp(`1 saved files came from different code \\(${file.replace(".", "\\.")}`));
    assert.doesNotMatch(r.stdout, /chunks done|PASS/);
    assert.equal(fs.readdirSync(dir).length, n);
    fs.writeFileSync(at, was);
  };
  fs.rmSync(dir, { recursive: true, force: true });
  try {
    const full = go("start").stdout, size = JSON.parse(fs.readFileSync(path.join(dir, "size.json"), "utf8"));
    assert.ok(size.spread > 7.5 && size.perSeed > 300 && size.perSeed <= 600, JSON.stringify(size));
    assert.match(full, /draft-plan\.js [0-9a-f]{7,} \(sha256/);
    assert.match(full, /Following beats sticking: PASS[\s\S]*does no harm: PASS[\s\S]*lean into/);
    assert.match(full, /\| Our values wrong \| Stick \| 8\.00 \| 2\.00 \| 2\.00 \| 1\.00 \| 3\.00 \| 0\.00 \| 50% \| \$1\.00 \| 6\.00 of 13\.00 \| -10\.00 \| 0 \|/);
    assert.match(full, /\| 2026 \(reported only\) \| Bid to \| \$4\.00 \(-1\.00\) \| \$3\.00 \(-1\.00\)/);
    assert.doesNotMatch(full, /NaN|undefined/);
    const names = fs.readdirSync(dir).filter(f => /_\d+\.json$/.test(f));
    assert.equal(names.length, 84 + 2 * (size.perSeed - 300) / PLAN.chunk);
    assert.match(full, /^DRY RUN: made-up scores[\s\S]*DRY RUN: made-up scores, not a result\.\n$/);
    assert.match(full, /\| Our values wrong \| \$2\.00 \| \$1\.50 \|/);
    for (const n of ["0", "two"]) assert.match(go("start", { GAMEPLAN_PROCESSES: n }).stderr, /must be a whole number/);
    fs.rmSync(path.join(dir, names[3]));
    refused(names[5], x => ({ ...x, code: "other" }));
    refused("size.json", ({ spread, perSeed }) => ({ spread, perSeed })); // as saved before it named its code
    refused("size.json", x => ({ ...x, code: "other" }));
    const early = go("summary");
    assert.equal(early.status, 1);
    assert.doesNotMatch(early.stdout, /PASS|FAIL|\+\/-/);
    // A chunk that can't save fails: the run stops, keeps why, and start refuses until that is cleared.
    const block = path.join(dir, `${names[3]}.tmp`), why = path.join(dir, names[3].replace(".json", ".failed.txt"));
    fs.mkdirSync(block);
    const broke = go("start");
    assert.equal(broke.status, 1);
    assert.equal(broke.stderr.match(/failed, so no more start/g).length, 1); // tried once
    assert.doesNotMatch(broke.stdout, /PASS|FAIL:/);
    assert.match(fs.readFileSync(why, "utf8"), /^exit 1[\s\S]*EISDIR/);
    assert.equal(fs.existsSync(path.join(dir, "lock")), false);
    fs.rmdirSync(block);
    assert.match(go("start").stderr, /1 failed last time/);
    assert.equal(fs.existsSync(path.join(dir, names[3])), false);
    fs.rmSync(why);
    const kept = fs.statSync(path.join(dir, names[9])).mtimeMs;
    assert.match(go("start").stdout, /Following beats sticking: PASS/);
    assert.equal(fs.statSync(path.join(dir, names[9])).mtimeMs, kept); // finished chunks are not run again
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});
