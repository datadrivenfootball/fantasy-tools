// The managed-season judge (JEG-2288 round 2, plan section 1). Simulator only:
// no page reads this file. It scores drafted rosters by the points their
// starting lineups make over a season, all teams playing at once.
//
// season = {weeks, keys: [player], pos: [QB|RB|WR|TE], proj: [week][player],
//           act: [week][player], pre: [player]}
//   proj  the projection everyone sees that week; 0 = out (bye, hurt, cut)
//   act   points scored that week; read only to score a lineup already set
//   pre   preseason points per game (NaN when nobody projected him)
// Each week, in the week's team order, every team makes up to `claims` claims,
// then plays its best lineup by proj. A claim fills an empty starting spot
// with the best projected free agent; with no empty spot it takes the free
// agent with the best score if he beats the worst bench player by CLAIM_EDGE.
// The worst bench player is dropped. score = mean of the last 3 projections,
// the preseason number standing in for the ones not seen yet; OUT_WEEKS weeks
// out in a row halves it. A free agent must have a projection that week.
import { SHAPE } from "./draft_season_shape.mjs";

export const START = Object.fromEntries(["QB", "RB", "WR", "TE"].map(p => [p, SHAPE.slots[p]]));
export const FLEX = ["RB", "WR", "TE"];
export const ROSTER = 13;
export const CLAIM_EDGE = 1;
export const OUT_WEEKS = 4;
// Most a team holds at a position before a bench claim there is skipped.
export const HOLD = { QB: 2, RB: 8, WR: 9, TE: 2 };
const POS = Object.keys(START);

// Everything that depends on the season but not on the rosters.
export function prepareSeason(season) {
  const n = season.keys.length, seen = new Float64Array(n * 3), count = new Int32Array(n), out = new Int32Array(n);
  const all = Array.from({ length: n }, (_, i) => i), score = [], byProj = [], byScore = [];
  for (let w = 0; w < season.weeks; w += 1) {
    const s = new Float64Array(n), proj = season.proj[w];
    for (let i = 0; i < n; i += 1) {
      if (proj[i] > 0) { seen[i * 3 + count[i] % 3] = proj[i]; count[i] += 1; out[i] = 0; } else out[i] += 1;
      const c = Math.min(3, count[i]), pre = season.pre[i];
      let t = 0;
      for (let j = 0; j < c; j += 1) t += seen[i * 3 + j];
      s[i] = Number.isFinite(pre) ? (t + (3 - c) * pre) / 3 : (c ? t / c : 0);
      if (out[i] >= OUT_WEEKS) s[i] /= 2;
    }
    const active = all.filter(i => proj[i] > 0);
    score.push(s);
    byProj.push(Object.fromEntries(POS.map(p => [p, active.filter(i => season.pos[i] === p).sort((a, b) => proj[b] - proj[a] || a - b)])));
    byScore.push([...active].sort((a, b) => s[b] - s[a] || a - b));
  }
  return { ...season, score, byProj, byScore, index: new Map(season.keys.map((k, i) => [k, i])) };
}

// Best lineup by projection: {start: [player], holes: [position or "FLEX"]}.
export function lineup(roster, pos, proj) {
  const by = { QB: [], RB: [], WR: [], TE: [] }, start = [], holes = [];
  roster.forEach(i => { if (proj[i] > 0) by[pos[i]].push(i); });
  let flex = -1;
  POS.forEach(p => {
    by[p].sort((a, b) => proj[b] - proj[a] || a - b);
    for (let j = 0; j < START[p]; j += 1) { if (j < by[p].length) start.push(by[p][j]); else holes.push(p); }
    const next = by[p][START[p]];
    if (p !== "QB" && next !== undefined && (flex < 0 || proj[next] > proj[flex])) flex = next;
  });
  if (flex >= 0) start.push(flex); else holes.push("FLEX");
  return { start, holes };
}

// rosters: one list of player keys per team. order: [week] -> team ids.
// Returns each team's points per week, and what the season looked like.
// log: true adds every claim and lineup, for tests.
export function playSeason(prepared, rosters, order, { claims = 1, log = false } = {}) {
  const { weeks, pos, keys, index } = prepared;
  const teams = rosters.map(r => r.map(k => {
    const i = index.get(k);
    if (i === undefined) throw new Error(`player ${k} is not in the season`);
    return i;
  }));
  const owned = new Uint8Array(keys.length), drafted = teams.map(t => new Set(t));
  teams.forEach(t => t.forEach(i => { if (owned[i]) throw new Error(`player ${keys[i]} is on two rosters`); owned[i] = 1; }));
  const points = teams.map(() => 0), holes = teams.map(() => 0);
  const pickups = teams.map(() => ({ QB: [0, 0], RB: [0, 0], WR: [0, 0], TE: [0, 0] })); // starts, points
  const moves = [], lineups = [];
  for (let w = 0; w < weeks; w += 1) {
    const proj = prepared.proj[w], score = prepared.score[w];
    for (const t of order[w]) {
      const team = teams[t];
      for (let c = 0; c < claims; c += 1) {
        const now = lineup(team, pos, proj), playing = new Set(now.start);
        let worst = -1, add = -1;
        team.forEach(i => { if (!playing.has(i) && (worst < 0 || score[i] < score[worst] || (score[i] === score[worst] && i > worst))) worst = i; });
        const full = team.length >= ROSTER;
        if (now.holes.length) {
          const at = now.holes[0] === "FLEX" ? FLEX : [now.holes[0]];
          at.forEach(p => { const i = prepared.byProj[w][p].find(x => !owned[x]); if (i !== undefined && (add < 0 || proj[i] > proj[add])) add = i; });
        } else {
          const held = { QB: 0, RB: 0, WR: 0, TE: 0 };
          team.forEach(i => { held[pos[i]] += 1; });
          const i = prepared.byScore[w].find(x => !owned[x] && held[pos[x]] < HOLD[pos[x]]);
          if (i !== undefined && (!full || (worst >= 0 && score[i] >= score[worst] + CLAIM_EDGE))) add = i;
        }
        if (add < 0 || (full && worst < 0)) break;
        if (full) { team.splice(team.indexOf(worst), 1); owned[worst] = 0; }
        team.push(add); owned[add] = 1;
        if (log) moves.push({ week: w + 1, team: t, add: keys[add], drop: full ? keys[worst] : null });
      }
    }
    // Lineups are set from proj alone; act is read only after that.
    teams.forEach((team, t) => {
      const { start, holes: h } = lineup(team, pos, proj);
      holes[t] += h.length;
      start.forEach(i => {
        points[t] += prepared.act[w][i];
        if (!drafted[t].has(i)) { pickups[t][pos[i]][0] += 1; pickups[t][pos[i]][1] += prepared.act[w][i]; }
      });
      if (log) lineups.push({ week: w + 1, team: t, start: start.map(i => keys[i]), empty: h });
    });
  }
  return { perWeek: points.map(p => p / weeks), holes, pickups, ...(log ? { moves, lineups } : {}) };
}
