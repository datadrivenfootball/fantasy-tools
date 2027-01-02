// JEG-2398: the roster planner's retest. The league shape, the checks that a
// missing score is an error, and no score before both shapes are done.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import * as D from "../tools/draft_season_data.mjs";
import * as R from "../tools/draft_season_run.mjs";

const script = path.join(D.ROOT, "tools", "draft_season_run.mjs");
const shape = name => JSON.parse(execFileSync(process.execPath, ["--input-type=module", "-e",
  `const D = await import(${JSON.stringify(path.join(D.ROOT, "tools", "draft_season_data.mjs"))}), J = await import(${JSON.stringify(path.join(D.ROOT, "tools", "draft_season_judge.mjs"))});
   const keys = ["Q","R1","R2","W1","W2","W3","T"], pos = ["QB","RB","RB","WR","WR","WR","TE"];
   console.log(JSON.stringify({ slots: D.LEAGUE.slots, scoring: D.LEAGUE.scoring, start: J.START, line: J.lineup(keys.map((_, i) => i), pos, [20,15,12,14,13,11,8]) }));`],
  { encoding: "utf8", env: { ...process.env, DRAFT_SEASON_TEST: name } }));

test("the draft and the judge play the same league, and only retest2 has two receivers", () => {
  const two = shape("retest2");
  assert.deepEqual([two.slots.WR, two.slots.BN, two.start.WR, two.scoring], [2, 6, 2, "half"]);
  assert.deepEqual(two.line, { start: [0, 1, 2, 3, 4, 6, 5], holes: [] }); // the third receiver is the FLEX
  for (const name of ["planner", "upgrade", "retest3"]) {
    const s = shape(name);
    assert.deepEqual([s.slots.WR, s.slots.BN, s.start.WR, s.scoring], [3, 5, 3, "yahoo_half"]);
    assert.deepEqual(s.line.holes, ["FLEX"]);
  }
});

test("the retests use seeds no other test has, and round 2's sizes", () => {
  const all = Object.values(R.TESTS).flatMap(t => t.seeds), { retest3, retest2, planner } = R.TESTS;
  assert.equal(new Set([...all, 101, 1, 2, 3, 228901, 990001]).size, all.length + 6);
  for (const t of [retest3, retest2]) {
    assert.deepEqual([t.gain, t.perSeed, t.maxPerSeed, t.key], [planner.gain, planner.perSeed, planner.maxPerSeed, planner.key]);
    for (const a of ["buy", "set"]) assert.deepEqual({ ...t.arms[a], name: "" }, { ...planner.arms[a], name: "" });
  }
});

test("a missing or non-numeric score is an error, never a 0", () => {
  for (const bad of ["", " ", undefined, null, "n/a", "NaN"]) assert.throws(() => D.num(bad, "x"), /not a number/);
  assert.equal(D.num("0", "x"), 0);
  assert.equal(R.numbersOnly([{ a: NaN }]), false);
  const score = { filled: 1, unspent: 0, holes: 0, finish: 3, pickupStarts: 2, pickupPoints: 16, claims0: 1, claims1: 0, claims2: 1, noBreakouts: 1, noPlayedLevel: 1 };
  const c = { id: "wrong_9_25", from: 25, arms: ["buy", "set"] };
  const make = () => ({ id: c.id, rows: Array.from({ length: 25 }, (_, i) => ({ draft: 25 + i, buy: { ...score }, set: { ...score } })) });
  assert.equal(R.checkChunk(make(), c).rows.length, 25); // a real 0 is fine
  const broken = f => { const x = make(); f(x); assert.throws(() => R.checkChunk(JSON.parse(JSON.stringify(x)), c)); };
  broken(x => { x.rows[3].set.claims1 = NaN; });
  broken(x => { delete x.rows[3].buy.claims0; });
  broken(x => { delete x.rows[3].set; });
  broken(x => { x.rows.pop(); });
  broken(x => { x.rows[4].draft = 3; });
});

test("raw results may sit outside the repo, but not in another one", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "jeg2398-"));
  try {
    assert.equal(R.isIgnored(path.join(tmp, "later", "x.json")), true);
    execFileSync("git", ["init", "-q", tmp]);
    assert.equal(R.isIgnored(path.join(tmp, "later", "x.json")), false);
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
});

const missing = D.inputProblems(), skip = missing.length ? `private inputs not here: ${missing[0]}` : false;
test("no score until both shapes are done (made-up scores)", { skip }, () => {
  const out = fs.mkdtempSync(path.join(os.tmpdir(), "jeg2398-"));
  const go = (name, cmd) => execFileSync(process.execPath, [script, cmd], { encoding: "utf8", env: { ...process.env, DRAFT_SEASON_TEST: name, DRAFT_SEASON_DRY: "3", DRAFT_SEASON_OUT: out } });
  try {
    const first = go("retest3", "start");
    assert.match(first, /No summary until retest2 is done too/);
    assert.doesNotMatch(first, /VERDICT|\+\/-/);
    assert.match(go("retest2", "start"), /2 WR, 6 bench[^]*VERDICT: PASS/);
    assert.match(go("retest3", "summary"), /3 WR, 5 bench[^]*VERDICT: PASS/);
    const one = path.join(out, "dry_retest3", "right_239831_0.json"), x = JSON.parse(fs.readFileSync(one, "utf8"));
    x.rows[7].set.claims1 = null;
    fs.writeFileSync(one, JSON.stringify(x));
    assert.throws(() => execFileSync(process.execPath, [script, "summary"], { encoding: "utf8", stdio: "pipe", env: { ...process.env, DRAFT_SEASON_TEST: "retest3", DRAFT_SEASON_DRY: "3", DRAFT_SEASON_OUT: out } }), /no number for claims1/);
  } finally { fs.rmSync(out, { recursive: true, force: true }); }
});
test("the simulator's planner and Bid to are the page's own, in both shapes", { skip }, () => {
  for (const name of ["retest3", "retest2"]) {
    const out = execFileSync(process.execPath, [script, "parity", "--drafts", "1"], { encoding: "utf8", env: { ...process.env, DRAFT_SEASON_TEST: name } });
    assert.equal(out.trim().split("\n").length, 4);
  }
});
