// Seasons and prices for the managed-season judge (JEG-2288 round 2, plan
// section 2). Reads private files from disk and never writes them: past
// projections and draft positions live in the private fantasy-career-arc repo,
// the 2026 page bundle in data/private/ (git-ignored). This repo is public.
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import zlib from "node:zlib";
import { createRequire } from "node:module";
import { SHAPE } from "./draft_season_shape.mjs";
import { uniform } from "./draft_sim.mjs";

const require = createRequire(import.meta.url);
export const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));
const C = require(path.join(ROOT, "app", "draft", "draft-core.js"));
const IN = path.join(ROOT, "data", "inputs");
export const PRIVATE = path.join(ROOT, "data", "private", "jeg2288");
export const ARC = process.env.ARC_DIR || path.join(os.homedir(), "code", "fantasy-career-arc", "research_pipeline");
export const SKILL = ["QB", "RB", "WR", "TE"];
export const SLOTS = SHAPE.slots;
export const LEAGUE = { teams: 12, budget: 200, minBid: 1, scoring: SHAPE.scoring, ecr: "half", slots: SLOTS };
export const REAL = [2019, 2021, 2022, 2023, 2025]; // the unseen seasons that count
export const DONOR = [2018, 2020, 2024]; // injuries and scoring noise only
export const weeksOf = y => (y === 2026 || y <= 2020 ? 16 : 17);
const gamesOf = y => (y <= 2020 ? 16 : 17);
const LINEUP = JSON.parse(fs.readFileSync(path.join(ROOT, "config", "lineup_parameters.json"), "utf8"));

// The private inputs, pinned: a changed file stops the run. BUNDLE_2026 names
// the page bundle when it is kept outside this worktree.
export const BUNDLE = process.env.BUNDLE_2026 || path.join(PRIVATE, "bundle_2026.json");
export const PINNED = {
  [BUNDLE]: "7e75dc6f05cc69fbddb90452883baa0607b9f6ade89c07e9f121e745b52c0a9d",
  [path.join(ARC, "jeg1873", "consensus-adp.json")]: "da8c3149f00fd067ef4bfe73205335358f1a761fede8cb6537fd515666473ea1",
  [path.join(ARC, "jeg1951", "inputs", "consensus_2019.csv")]: "3615c750c751891f94c296fd246bdcc0c161dc6b521bc1787948d0f0fc3ef080",
  [path.join(ARC, "jeg1951", "inputs", "consensus_2021.csv")]: "d2836d9e82f6381faae96eae5cf3491c2faa28b7c00bcdebfe3e94993ddb07f0",
  [path.join(ARC, "jeg1951", "inputs", "consensus_2022.csv")]: "5e4bca0e4d1e928cda08a4bf31a23dde2d6b69c8680afba77a6c07a4e8fb28f9",
  [path.join(ARC, "jeg1951", "inputs", "consensus_2023.csv")]: "8b6e8596e08237e9fc501f25e85614c4569b73dac6eb992b3263cc39588e228f",
  [path.join(ARC, "jeg1951", "inputs", "consensus_2025.csv")]: "7ea5b96d4e886607d05863585be3f69bb4ef64acff27f63001aceb0e47643a3a",
};
export const sha256 = data => crypto.createHash("sha256").update(data).digest("hex");
export function inputProblems() {
  return Object.entries(PINNED).flatMap(([f, want]) => {
    if (!fs.existsSync(f)) return [`missing ${f}`];
    return sha256(fs.readFileSync(f)) === want ? [] : [`changed ${f}`];
  });
}

export function parseCsv(text) {
  const rows = [];
  let row = [], cell = "", quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quoted) { if (ch !== '"') cell += ch; else if (text[i + 1] === '"') { cell += ch; i += 1; } else quoted = false; }
    else if (ch === '"') quoted = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n") { row.push(cell.replace(/\r$/, "")); rows.push(row); row = []; cell = ""; }
    else cell += ch;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  const head = rows.shift();
  return rows.filter(r => r.length === head.length).map(r => Object.fromEntries(head.map((h, i) => [h, r[i]])));
}
// A blank or non-numeric number in a file is an error. Read as 0 it would pass
// for a player who scored nothing, or who was out.
export function num(text, what) {
  const v = String(text ?? "").trim() === "" ? NaN : Number(text);
  if (!Number.isFinite(v)) throw new Error(`${what} is not a number: ${JSON.stringify(text)}`);
  return v;
}
const memo = new Map();
const once = (name, f) => { if (!memo.has(name)) memo.set(name, f()); return memo.get(name); };
const csv = f => once(f, () => { const raw = fs.readFileSync(f); return parseCsv((f.endsWith(".gz") ? zlib.gunzipSync(raw) : raw).toString("utf8")); });
const json = f => once(f, () => JSON.parse(fs.readFileSync(f, "utf8")));
const byYear = (name, rows) => once(name, () => { const m = new Map(); rows().forEach(r => { if (!m.has(r.season)) m.set(r.season, []); m.get(r.season).push(r); }); return m; });

// Weekly projections and points for a year: {proj: {key: {week: pts}}, act,
// pos, team}. Past years: Sleeper, keyed by nflverse id. 2026: ESPN's weekly
// pulls, keyed by player_key; the Sleeper file stops being refreshed on
// 2026-10-08, so from Week 5 it still projects players who were out.
export function weekly(year) {
  return once(`weekly${year}`, () => {
    const out = { proj: {}, act: {}, pos: {}, team: {} };
    const project = (k, p, week, points) => {
      const pos = p === "FB" ? "RB" : p;
      if (!k || !SKILL.includes(pos)) return;
      const v = num(points, `${year} week ${week} projection`);
      if (!(v > 0)) return;
      (out.proj[k] ||= {})[week] = Math.max(v, out.proj[k][week] || 0); out.pos[k] = pos;
    };
    let rows;
    if (year === 2026) {
      csv(path.join(IN, "espn_weekly_projections_2026.csv")).forEach(r => project(r.player_key, r.pos, r.week, r.half_ppr));
      rows = byYear("act26", () => csv(path.join(IN, "weekly_actuals_2024_2026.csv")));
    } else {
      const ids = new Map(csv(path.join(IN, "sleeper_projection_idmap.csv")).map(r => [r.sleeper_id, r.gsis_id]));
      (byYear("projections", () => csv(path.join(IN, "weekly_projections_sleeper.csv.gz"))).get(String(year)) || [])
        .forEach(r => project(ids.get(r.sleeper_id), r.pos, r.week, r.pts_half_ppr));
      rows = byYear("act", () => csv(path.join(IN, "weekly_actuals_nflverse_2015_2025.csv.gz")));
    }
    rows.get(String(year)).forEach(r => {
      const k = year === 2026 ? r.player_key : r.player_id;
      (out.act[k] ||= {})[r.week] = num(r.half_ppr, `${year} week ${r.week} points`); (out.team[k] ||= {})[r.week] = r.team;
    });
    return out;
  });
}

// A player the projection file lacks (Josh Jacobs 2019, Tom Brady 2021) but who
// played: his preseason points per game, averaged with his games so far, the
// preseason number counting as 3 games. Uses nothing from that week or later
// except that he played.
export function fillProjections(proj, act, pre, weeks) {
  const out = { ...proj };
  let filled = 0;
  for (let w = 1, sum = 0, n = 0; w <= weeks; w += 1) {
    if (act[w] === undefined) continue;
    if (!(out[w] > 0)) { out[w] = Math.max(0.1, (3 * pre + sum) / (3 + n)); filled += 1; }
    sum += act[w]; n += 1;
  }
  return { proj: out, filled };
}

const adpList = year => json(path.join(ARC, "jeg1873", "consensus-adp.json")).seasons[year].players
  .filter(p => p.gsis && SKILL.includes(p.pos)).sort((a, b) => a.adp - b.adp);
const bundle2026 = () => json(BUNDLE);

const STAT = { pass_yds: "passing_yards", pass_tds: "passing_tds", ints: "interceptions", rush_yds: "rushing_yards", rush_tds: "rushing_tds",
  rec: "receptions", rec_yds: "receiving_yards", rec_tds: "receiving_tds", fum_lost: "fumbles_lost" };
// A past season as a page bundle: preseason projections for ours; draft
// position, by rank on ESPN's 2026 dollar curve, for market and platform.
function pastBundle(year) {
  const curve = bundle2026().players.filter(p => SKILL.includes(p.pos) && p.espn.PPR > 0).map(p => p.espn.PPR).sort((a, b) => b - a);
  const players = new Map(), scale = 17 / gamesOf(year); // the engine divides a season by 17 games
  csv(path.join(ARC, "jeg1951", "inputs", `consensus_${year}.csv`)).forEach(r => {
    if (!r.gsis_id || !SKILL.includes(r.pos) || players.has(r.gsis_id)) return;
    players.set(r.gsis_id, { key: r.gsis_id, name: r.player_name, pos: r.pos, team: r.team, vegas: null, ecr: {}, espn: {},
      proj: Object.fromEntries(Object.entries(STAT).map(([k, c]) => [k, (Number(r[c]) || 0) * scale])) });
  });
  adpList(year).forEach((a, i) => {
    if (!players.has(a.gsis)) players.set(a.gsis, { key: a.gsis, name: a.name, pos: a.pos, team: null, vegas: null, proj: null, ecr: {}, espn: {} });
    const p = players.get(a.gsis);
    p.ecr.HALF = { rank: i + 1 };
    if (i < curve.length) p.espn.PPR = curve[i];
  });
  return { players: [...players.values()] };
}

// Dollars -> points per game at a position, from players with both.
export function dollarCurve(points) {
  const at = [...points].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  for (let i = 1; i < at.length; i += 1) at[i] = [at[i][0], Math.max(at[i][1], at[i - 1][1])];
  return d => {
    const n = at.length;
    if (!n) return 0;
    if (d <= at[0][0]) return at[0][1];
    let i = at.findIndex(([x]) => x >= d);
    if (i < 0) { i = n - 1; if (n < 2) return at[0][1]; const j = Math.max(0, n - 6), run = at[i][0] - at[j][0]; return at[i][1] + (run > 0 ? (at[i][1] - at[j][1]) / run : 0) * (d - at[i][0]); }
    const [x0, y0] = at[i - 1] || at[i], [x1, y1] = at[i];
    return x1 > x0 ? y0 + (y1 - y0) * (d - x0) / (x1 - x0) : y1;
  };
}

// {model: the page's own, prices: for simulate(), pos, ppg: preseason points per game, curve, bye, rank}
export function market(year) {
  return once(`market${year}`, () => {
    const bundle = year === 2026 ? bundle2026() : pastBundle(year), scoring = { ...E.SCORING_PRESETS[SHAPE.scoring] };
    const model = C.buildModel(bundle, { ...C.defaultLeague(), slots: SLOTS, scoring }, {}, LINEUP);
    const skill = Object.keys(model.players).filter(k => SKILL.includes(model.pos[k]));
    const players = Object.fromEntries(skill.map(k => [k, { pos: model.pos[k], name: model.players[k].name }]));
    const rankOf = k => model.players[k].ecr.HALF?.rank;
    const prices = { players, values: model.values, ...model.prices, ecrRank: Object.fromEntries(skill.filter(k => rankOf(k) != null).map(k => [k, rankOf(k)])) };
    // Points per game as the engine prices them: Vegas per stat, else projection.
    const proj = {}, vegas = {};
    skill.forEach(k => { const p = model.players[k]; if (p.proj) proj[k] = p.proj; const v = p.vegas && E.vegasStatLine(p.vegas, p.proj); if (v) vegas[k] = v; });
    const scaled = E.scaleVegas(vegas, E.vegasScaleFactors(vegas, proj).factors), ppg = {};
    Object.keys(proj).forEach(k => { ppg[k] = E.fantasyPoints(E.mergeStatLine(scaled[k], proj[k]).line, scoring) / 17; });
    const curve = Object.fromEntries(SKILL.map(s => [s, dollarCurve(skill.filter(k => model.pos[k] === s && prices.ours[k] && ppg[k] > 0).map(k => [prices.ours[k], ppg[k]]))]));
    skill.forEach(k => { if (ppg[k] === undefined && prices.market[k]) ppg[k] = curve[model.pos[k]](prices.market[k]); });
    const rank = {};
    const overall = Object.fromEntries(skill.filter(k => rankOf(k) != null).sort((a, b) => rankOf(a) - rankOf(b)).map((k, i) => [k, i + 1]));
    SKILL.forEach(s => skill.filter(k => model.pos[k] === s && rankOf(k) != null).sort((a, b) => rankOf(a) - rankOf(b)).forEach((k, i) => { rank[k] = i + 1; }));
    return { model, prices, pos: Object.fromEntries(skill.map(k => [k, model.pos[k]])), ppg, curve, rank, overall,
      bye: Object.fromEntries(skill.map(k => [k, model.players[k].bye])) };
  });
}

// A donor year has no full set of preseason projections, so only its draft
// positions are used: each listed player's price and points per game are
// those of 2026's player at the same rank. For calibration only (amendment 1).
export function donorMarket(year) {
  if (!DONOR.includes(year)) throw new Error(`${year} is not a donor season`);
  const { curve, prices } = market(2026), dollars = Object.values(prices.market).sort((a, b) => b - a), list = adpList(year);
  const m = { pos: {}, ppg: {}, overall: {}, prices: { ours: {}, market: {} } };
  list.forEach((a, i) => {
    m.pos[a.gsis] = a.pos; m.overall[a.gsis] = i + 1; m.ppg[a.gsis] = curve[a.pos](dollars[i] || 0);
    if (dollars[i]) m.prices.market[a.gsis] = dollars[i];
  });
  return m;
}
// Listed = in the donor years' draft lists (221, 232 and 211 players), so the
// top 221 by market rank in 2026, or anyone our own values price.
export const LISTED = 221;
export const isListed = (m, k) => m.overall[k] <= LISTED || m.prices.ours[k] > 0;

// ---------------------------------------------------------------- real season
export function realSeason(year) {
  return once(`real${year}`, () => {
    const m = DONOR.includes(year) ? donorMarket(year) : market(year), w = weekly(year), weeks = weeksOf(year);
    const keys = [...new Set([...Object.keys(m.pos), ...Object.keys(w.proj)])].sort(), proj = { ...w.proj };
    let filled = 0;
    Object.keys(m.ppg).forEach(k => {
      if (!w.act[k] || !(m.prices.ours[k] || m.prices.market[k])) return;
      const f = fillProjections(w.proj[k] || {}, w.act[k], m.ppg[k], weeks);
      proj[k] = f.proj; filled += f.filled;
    });
    const grid = src => Array.from({ length: weeks }, (_, i) => Float64Array.from(keys, k => src[k]?.[i + 1] || 0));
    return { weeks, keys, pos: keys.map(k => m.pos[k] || w.pos[k]), proj: grid(proj), act: grid(w.act), filled, pre: keys.map(k => m.ppg[k] ?? NaN) };
  });
}

// ---------------------------------------------------------- made-up seasons
// Position-rank bands for matching a player to a real one. Past the last edge,
// or never listed: the "unlisted" band.
const BANDS = { QB: [12, 24], RB: [12, 24, 48], WR: [12, 24, 48], TE: [12, 24] };
export const bandOf = (pos, rank) => (rank == null ? BANDS[pos].length : BANDS[pos].findIndex(e => rank <= e) < 0 ? BANDS[pos].length : BANDS[pos].findIndex(e => rank <= e));

// One real player-season as a pattern over his team's games: null = missed,
// else points / his own mean that season (mean held to at least 2).
export function gamePattern(points, gameWeeks) {
  const played = gameWeeks.filter(w => points[w] !== undefined).map(w => points[w]);
  const mean = Math.max(2, played.reduce((t, x) => t + x, 0) / Math.max(1, played.length));
  return gameWeeks.map(w => (points[w] === undefined ? null : points[w] / mean));
}
// The weeks of a player's first 16 team games through Week 17, by the team he
// played most games for.
function teamGames(w, schedule, k) {
  const n = {};
  Object.values(w.team[k] || {}).forEach(t => { if (schedule[t]) n[t] = (n[t] || 0) + 1; });
  const team = Object.keys(n).sort((a, b) => n[b] - n[a] || (a < b ? -1 : 1))[0];
  return team ? schedule[team].filter(x => x <= 17).slice(0, 16) : Array.from({ length: 16 }, (_, i) => i + 1);
}
// listedOnly: the amended setting, where unlisted players have their own pool.
export function donors(listedOnly) {
  return once(`donors${!!listedOnly}`, () => {
    const schedule = json(path.join(IN, "nfl_schedule_2015_2025.json")).seasons, out = {};
    SKILL.forEach(p => { out[p] = Array.from({ length: BANDS[p].length + 1 }, () => []); });
    DONOR.forEach(year => {
      const w = weekly(year), listed = new Set(), seen = { QB: 0, RB: 0, WR: 0, TE: 0 };
      const add = (k, pos, band) => {
        const games = teamGames(w, schedule[year], k), acts = w.act[k] || {}, seen = Object.fromEntries(Object.entries(w.proj[k] || {}).filter(([g]) => acts[g] !== undefined));
        const points = gamePattern(acts, games), shape = gamePattern(seen, games);
        out[pos][band].push(points.map((x, i) => (x === null ? null : { points: x, shape: shape[i] ?? 1, raw: acts[games[i]] })));
      };
      adpList(year).forEach(a => { listed.add(a.gsis); seen[a.pos] += 1; add(a.gsis, a.pos, bandOf(a.pos, seen[a.pos])); });
      if (!listedOnly) Object.keys(w.proj).sort().forEach(k => { if (!listed.has(k) && Object.keys(w.act[k] || {}).length >= 3) add(k, w.pos[k], BANDS[w.pos[k]].length); });
    });
    return out;
  });
}

// The donor years' unlisted players by position: each team game's projection
// and points (null = no projection that week, so not startable).
export function unlistedDonors() {
  return once("unlistedDonors", () => {
    const schedule = json(path.join(IN, "nfl_schedule_2015_2025.json")).seasons, out = { QB: [], RB: [], WR: [], TE: [] };
    DONOR.forEach(year => {
      const w = weekly(year), listed = donorMarket(year).overall;
      Object.keys(w.proj).sort().forEach(k => { if (!listed[k]) out[w.pos[k]].push(teamGames(w, schedule[year], k).map(g => (w.proj[k][g] ? [w.proj[k][g], w.act[k]?.[g] || 0] : null))); });
    });
    // Made-up projections are right on average for listed players, so these are
    // put on the same footing: real ones ran 24% high for unlisted QBs.
    SKILL.forEach(p => {
      const all = out[p].flat().filter(Boolean), scale = all.reduce((t, x) => t + x[1], 0) / all.reduce((t, x) => t + x[0], 0);
      all.forEach(x => { x[0] *= scale; });
    });
    return out;
  });
}
// One season's worth of them, dealt to this season's unlisted players.
export function dealBreakouts(m, ...seedParts) {
  const pool = unlistedDonors(), out = new Map(), shuffle = (list, tag) => list.map((x, i) => [uniform(...seedParts, tag, i), x]).sort((a, b) => a[0] - b[0]).map(x => x[1]);
  SKILL.forEach(p => {
    const takers = shuffle(Object.keys(m.pos).filter(k => m.pos[k] === p && !isListed(m, k)).sort(), `${p} taker`);
    shuffle(pool[p], `${p} donor`).slice(0, Math.round(pool[p].length / DONOR.length)).forEach((games, i) => { if (takers[i]) out.set(takers[i], games); });
  });
  return out;
}

// True and preseason points per game for a world. estimate and truth are
// dollars; a player without them keeps his own projection. Differences are
// taken on the curve, so a dollar error of 0 is a points error of 0.
export function worldPoints(m, estimate, truth) {
  const pre = {}, real = {};
  Object.keys(m.ppg).forEach(k => {
    const base = m.prices.ours[k] ?? m.prices.market[k], at = m.curve[m.pos[k]];
    const move = d => (base == null || d == null ? m.ppg[k] : Math.max(0, m.ppg[k] + at(d) - at(base)));
    pre[k] = move(estimate[k]); real[k] = move(truth[k]);
  });
  return { pre, real };
}

// A 2026 season (Weeks 1-17) drawn from one real player's pattern per player.
// The projection moves from the preseason number to the true one over 6 weeks.
// breakouts (amendment 1, the main setting): unlisted players get a real
// unlisted player's season instead, or never play, and listed players'
// projections move as their donors' did. false is the old setting.
// played: preseason and true points go through playedLevel; needs breakouts.
export const LEARN_WEEKS = 6;
export function madeUpSeason(m, { pre, real }, { breakouts = true, played = true }, ...seedParts) {
  const pool = donors(breakouts), dealt = breakouts ? dealBreakouts(m, ...seedParts) : null, weeks = 17, keys = Object.keys(m.pos).sort();
  const proj = Array.from({ length: weeks }, () => new Float64Array(keys.length)), act = proj.map(() => new Float64Array(keys.length));
  const level = keys.map(k => pre[k] ?? NaN), at = (k, x) => (breakouts && played ? playedLevel(m.pos[k], x) : x);
  keys.forEach((k, i) => {
    let games, from = 0, to = 0;
    if (dealt && !isListed(m, k)) games = dealt.get(k);
    else if (real[k] > 0 || pre[k] > 0) {
      const band = bandOf(m.pos[k], m.rank[k]), list = pool[m.pos[k]][band];
      from = at(k, pre[k]); to = at(k, real[k]); level[i] = from;
      games = list[Math.floor(uniform(...seedParts, k, "donor") * list.length)];
    }
    if (!games) return; // never plays
    let g = 0;
    for (let w = 0; w < weeks && g < games.length; w += 1) {
      if (w + 1 === m.bye[k]) continue;
      const x = games[g];
      g += 1;
      if (x === null) continue;
      if (Array.isArray(x)) { [proj[w][i], act[w][i]] = x; continue; }
      proj[w][i] = (from + (to - from) * Math.min(1, w / LEARN_WEEKS)) * (breakouts ? x.shape : 1);
      act[w][i] = to * x.points;
    }
  });
  return { weeks, keys, pos: keys.map(k => m.pos[k]), proj, act, pre: level };
}

// What a preseason number is worth in the games a player plays. A projection is
// a season total over 17 games, and a late player's is low because he may not
// play; when he does play he scores more than that. A rising line at each
// position through one point per band: listed players' average preseason points
// per game in 2026, and what the same band's donors averaged when they played.
// Straight between points, in proportion below the first and above the last, so
// it never jumps and never swaps two players at a position (amendment 2).
export function levelPoints(pos) {
  return once(`level${pos}`, () => {
    const m = market(2026), mean = xs => xs.reduce((t, x) => t + x, 0) / xs.length;
    const at = donors(true)[pos].map((list, band) => [
      mean(Object.keys(m.ppg).filter(k => m.pos[k] === pos && isListed(m, k) && bandOf(pos, m.rank[k]) === band).map(k => m.ppg[k])),
      mean(list.flat().filter(x => x !== null).map(x => x.raw))]).sort((a, b) => a[0] - b[0]);
    at.forEach(([x, y], i) => { if (!(x > (i ? at[i - 1][0] : 0) && y > (i ? at[i - 1][1] : 0))) throw new Error(`${pos}: the level line does not rise`); });
    return [[0, 0], ...at];
  });
}
export function playedLevel(pos, x) {
  const at = levelPoints(pos), last = at[at.length - 1];
  if (!(x > 0)) return x;
  if (x >= last[0]) return x * last[1] / last[0];
  const i = at.findIndex(([a]) => a > x), [x0, y0] = at[i - 1], [x1, y1] = at[i];
  return y0 + (y1 - y0) * (x - x0) / (x1 - x0);
}

// The week's claim order: from the seed only, so every arm gets the same one.
export function claimOrder(weeks, teams, ...seedParts) {
  return Array.from({ length: weeks }, (_, w) => Array.from({ length: teams }, (_, t) => t)
    .map(t => [uniform(...seedParts, "claim", w, t), t]).sort((a, b) => a[0] - b[0]).map(x => x[1]));
}

// How far ours and the market were from what players were worth, root mean
// squared dollars, over players any of the three priced (plan section 6).
export function priceErrors(year) {
  const m = market(year), act = weekly(year).act, weeks = weeksOf(year);
  const realized = Object.fromEntries(Object.keys(m.pos).map(k => [k, Object.entries(act[k] || {}).reduce((t, [w, x]) => t + (Number(w) <= weeks ? x : 0), 0) * 17 / weeks]));
  const worth = E.ourPrices(E.ddfDraftValues({ league: { ...LEAGUE, scoring: E.SCORING_PRESETS[SHAPE.scoring] }, players: m.prices.players, projections: { realized }, lineupConfig: LINEUP }), { ...LEAGUE, scoring: E.SCORING_PRESETS[SHAPE.scoring] });
  const keys = Object.keys(m.pos).filter(k => m.prices.ours[k] || m.prices.market[k] || worth[k]);
  const rmse = p => Math.sqrt(keys.reduce((t, k) => t + ((p[k] || 0) - (worth[k] || 0)) ** 2, 0) / keys.length);
  return { players: keys.length, ours: rmse(m.prices.ours), market: rmse(m.prices.market) };
}
