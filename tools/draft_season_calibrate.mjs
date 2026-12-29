// Free agents in made-up seasons against 2018, 2020 and 2024 (JEG-2288 round
// 2, amendment 1). Random rosters only: no bid rule is imported or run here,
// and no other season can be read.
//   node tools/draft_season_calibrate.mjs targets    what the donor seasons show
//   node tools/draft_season_calibrate.mjs fit        targets against made-up seasons
import path from "node:path";
import { claimOrder, DONOR, donorMarket, isListed, madeUpSeason, market, realSeason, SKILL, worldPoints } from "./draft_season_data.mjs";
import { HOLD, playSeason, prepareSeason, ROSTER, START } from "./draft_season_judge.mjs";
import { truthWorld, uniform } from "./draft_sim.mjs";

// Weekly starters in a 12-team league, FLEX split between RB and WR.
export const STARTERS = { QB: 12, RB: 30, WR: 42, TE: 12 };
const STARTER_WEEKS = 4;

// A 12-team snake draft of listed players in market order with random taste.
export function randomRosters(m, ...seedParts) {
  const taste = k => m.overall[k] * Math.exp(0.6 * (uniform(...seedParts, k, "taste") - 0.5));
  const left = Object.keys(m.pos).filter(k => m.overall[k] && isListed(m, k)).map(k => [taste(k), k]).sort((a, b) => a[0] - b[0]).map(x => x[1]);
  const teams = Array.from({ length: 12 }, () => ({ keys: [], n: { QB: 0, RB: 0, WR: 0, TE: 0 } }));
  for (let r = 0; r < ROSTER; r += 1) for (let j = 0; j < 12; j += 1) {
    const t = teams[r % 2 ? 11 - j : j], need = SKILL.filter(p => t.n[p] < START[p]);
    const must = ROSTER - r <= need.reduce((n, p) => n + START[p] - t.n[p], 0);
    const i = left.findIndex(k => t.n[m.pos[k]] < HOLD[m.pos[k]] && (!must || need.includes(m.pos[k])));
    const [k] = left.splice(i, 1);
    t.keys.push(k); t.n[m.pos[k]] += 1;
  }
  return teams.map(t => t.keys);
}

// Unlisted players who were among the week's projected starters 4 weeks or more.
export function newStarters(season, listed) {
  const weeks = new Float64Array(season.keys.length), out = { QB: 0, RB: 0, WR: 0, TE: 0 };
  season.byProj.forEach(by => SKILL.forEach(p => by[p].slice(0, STARTERS[p]).forEach(i => { weeks[i] += 1; })));
  season.keys.forEach((k, i) => { if (weeks[i] >= STARTER_WEEKS && !listed(k)) out[season.pos[i]] += 1; });
  return out;
}

// draws: [{season (prepared), m, tag}]
export function freeAgents(draws) {
  const pick = Object.fromEntries(SKILL.map(p => [p, [0, 0]])), rise = { QB: 0, RB: 0, WR: 0, TE: 0 };
  let teamWeeks = 0;
  draws.forEach(({ season, m, tag }) => {
    const r = playSeason(season, randomRosters(m, ...tag), claimOrder(season.weeks, 12, ...tag));
    teamWeeks += 12 * season.weeks;
    r.pickups.forEach(t => SKILL.forEach(p => { pick[p][0] += t[p][0]; pick[p][1] += t[p][1]; }));
    const n = newStarters(season, k => isListed(m, k));
    SKILL.forEach(p => { rise[p] += n[p] / draws.length; });
  });
  return { starts: SKILL.reduce((t, p) => t + pick[p][0], 0) / teamWeeks, startsAt: Object.fromEntries(SKILL.map(p => [p, pick[p][0] / teamWeeks])),
    points: Object.fromEntries(SKILL.map(p => [p, pick[p][1] / pick[p][0]])), risers: SKILL.reduce((t, p) => t + rise[p], 0), risersAt: rise };
}
const DRAFTS = 40;
export function donorYear(year) {
  const m = donorMarket(year), season = prepareSeason(realSeason(year));
  return freeAgents(Array.from({ length: DRAFTS }, (_, d) => ({ season, m, tag: ["calibrate", year, d] })));
}
export function madeUp(setting, { wrong = false, seasons = 120 } = {}) {
  const m = market(2026), world = d => { const t = wrong ? truthWorld(m.prices, "calibrate", d) : { ours: m.prices.ours, truth: m.prices.ours }; return worldPoints(m, t.ours, t.truth); };
  return freeAgents(Array.from({ length: seasons }, (_, d) => ({ season: prepareSeason(madeUpSeason(m, world(d), setting, "calibrate", d)), m, tag: ["calibrate", 2026, d] })));
}
const f = x => x.toFixed(2), at = o => SKILL.map(p => `${p} ${f(o[p])}`).join(", ");
const line = (name, x) => `${name}: pickup starts a week ${f(x.starts)} (${at(x.startsAt)}); points each ${at(x.points)}; new starters ${f(x.risers)} (${at(x.risersAt)})`;
export const average = xs => { const mean = g => xs.reduce((t, x) => t + g(x), 0) / xs.length, by = key => Object.fromEntries(SKILL.map(p => [p, mean(x => x[key][p])]));
  return { starts: mean(x => x.starts), startsAt: by("startsAt"), points: by("points"), risers: mean(x => x.risers), risersAt: by("risersAt") }; };

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname)) {
  const years = DONOR.map(donorYear);
  DONOR.forEach((y, i) => console.log(line(y, years[i])));
  console.log(line("TARGET", average(years)));
  if (process.argv[2] === "fit") { console.log(line("Values right, breakouts", madeUp({}))); console.log(line("Values wrong, breakouts (not fitted)", madeUp({}, { wrong: true }))); console.log(line("Values right, without step 4", madeUp({ played: false }))); console.log(line("Values right, no breakouts", madeUp({ breakouts: false }))); }
}
