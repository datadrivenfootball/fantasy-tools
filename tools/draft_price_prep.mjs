// Joins the extracted sales (draft_price_extract.py) to our values, consensus
// and the draft site's prices, for the price-rule tests (JEG-2290). Writes
// data/private/jeg2290/auctions.json (git-ignored).
//
//   SEASON_TOOLS=<worktree with tools/draft_season_data.mjs (JEG-2288)> node tools/draft_price_prep.mjs
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const DIR = path.join(ROOT, "data", "private", "jeg2290");
const FROM = process.env.SEASON_TOOLS || ROOT;
const season = await import(path.join(FROM, "tools", "draft_season_data.mjs"));
const E = require(path.join(ROOT, "app", "draft", "draft-engine.js"));
const C = require(path.join(ROOT, "app", "draft", "draft-core.js"));
const LINEUP = JSON.parse(fs.readFileSync(path.join(ROOT, "config", "lineup_parameters.json"), "utf8"));
const raw = JSON.parse(fs.readFileSync(path.join(DIR, "raw.json"), "utf8"));
const SKILL = ["QB", "RB", "WR", "TE"];
const norm = s => String(s).toLowerCase().normalize("NFD").replace(/[^a-z ]/g, "").replace(/\b(jr|sr|ii|iii|iv)\b/g, "").replace(/ /g, "");
const ALIAS = { kennygainwell: "kennethgainwell", kcconcepcion: "kevinconcepcion", marquisebrown: "hollywoodbrown", camward: "cameronward" };
const FLIP = Object.fromEntries(Object.entries(ALIAS).map(([a, b]) => [b, a]));

function finder(players, pos) {
  const at = new Map();
  Object.keys(players).forEach(k => {
    const id = `${norm(players[k].name)}|${pos[k]}`;
    if (!at.has(id)) at.set(id, k);
  });
  return (name, p) => {
    const n = norm(name);
    return [n, ALIAS[n], FLIP[n]].filter(Boolean).map(x => at.get(`${x}|${p}`)).find(Boolean);
  };
}
// Site dollars by our key, scaled to the league as the page does.
function siteMap(rows, find, league) {
  const out = {};
  rows.forEach(r => {
    const k = SKILL.includes(r.pos) && r.site > 0 && find(r.name, r.pos);
    if (k) out[k] = r.site;
  });
  return E.rescaleDollars(out, league);
}
const report = {};
function sales(rows, find, id) {
  const miss = [];
  const out = rows.map(r => {
    const k = SKILL.includes(r.pos) ? find(r.name, r.pos) : null;
    if (SKILL.includes(r.pos) && !k) miss.push(`${r.name} ${r.pos} $${r.price}`);
    return { key: k || `x:${norm(r.name)}`, pos: r.pos, price: r.price, buyer: r.buyer ?? null, keeper: !!r.keeper };
  });
  report[id] = { sales: out.length, skill: out.filter(s => SKILL.includes(s.pos)).length, unmatched: miss };
  return out;
}
const worthOf = (year, players, league) => {
  const act = season.weekly(year).act, weeks = season.weeksOf(year), realized = {};
  Object.keys(players).forEach(k => {
    realized[k] = Object.entries(act[k] || {}).reduce((t, [w, x]) => t + (Number(w) <= weeks ? x : 0), 0) * 17 / weeks;
  });
  return E.ourPrices(E.ddfDraftValues({ league, players, projections: { realized }, lineupConfig: LINEUP }), league);
};
// The board no longer stretches these lists in rooms of 10 or more (JEG-2353).
// The JEG-2290, 2311 and 2353 scores were made on stretched ones, so keep them so.
const stretched = (prices, x, league) => (prices.published ? E.rescaleDollars(prices.published[x], league) : prices[x]);
const strip = pos => Object.fromEntries(Object.entries(pos).filter(([, p]) => SKILL.includes(p)));

const out = {};
for (const [id, year, site, rows] of [["uso26", 2026, raw.yahoo26, raw.uso26], ["uso25", 2025, raw.site25, raw.uso25]]) {
  const m = season.market(year), league = { ...season.LEAGUE, scoring: E.SCORING_PRESETS.yahoo_half }, find = finder(m.prices.players, m.pos);
  out[id] = {
    league: { teams: 12, budget: 200, minBid: 1, slots: season.SLOTS }, pos: strip(m.pos),
    prices: { ours: m.prices.ours, market: stretched(m.prices, "market", league), platform: siteMap(site, find, league), espn: stretched(m.prices, "platform", league) },
    worth: worthOf(year, m.prices.players, league), sales: sales(rows, find, id),
  };
  const w = season.weekly(year);
  out[id].weekly = { weeks: season.weeksOf(year), proj: Object.fromEntries(out[id].sales.filter(s => w.proj[s.key]).map(s => [s.key, w.proj[s.key]])) };
}
{
  const slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 5 };
  const bundle = JSON.parse(fs.readFileSync(path.join(season.PRIVATE, "bundle_2026.json"), "utf8"));
  const model = C.buildModel(bundle, { ...C.defaultLeague(), slots, scoring: { ...E.SCORING_PRESETS.standard } }, {}, LINEUP);
  const S = sales(raw.keeper, finder(model.players, model.pos), "keeper");
  const known = new Map(raw.keeperBook.map(r => [`${norm(r.name)}|${r.pos}`, r]));
  let agree = 0, differ = 0;
  raw.keeper.forEach((r, i) => {
    const b = known.get(`${norm(r.name)}|${r.pos}`);
    if (!b) return;
    if (b.price !== r.price) { differ += 1; return; }
    agree += 1; S[i].buyer = b.buyer;
  });
  report.keeper.book = { rows: raw.keeperBook.length, agree, differ, withBuyer: S.filter(s => s.buyer != null).length,
    keepers: S.filter(s => s.keeper).length, keepersWithBuyer: S.filter(s => s.keeper && s.buyer != null).length };
  out.keeper = { league: { teams: 12, budget: 200, minBid: 1, slots }, pos: strip(model.pos),
    prices: { ours: model.prices.ours, market: stretched(model.prices, "market", model.league), platform: stretched(model.prices, "platform", model.league) }, worth: {}, sales: S };
}
{
  // Order unknown: only the values and site dollars typed in that workbook.
  const rows = raw.book22.filter(r => SKILL.includes(r.pos));
  const slots = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 7 };
  const league = { teams: 14, budget: 200, minBid: 1, scoring: E.SCORING_PRESETS.standard, slots };
  const price = f => E.rescaleDollars(Object.fromEntries(rows.map((r, i) => [i, Number(r[f]) || 0]).filter(([, v]) => v > 0)), league);
  const value = price("value"), site = price("site");
  out.book22 = rows.map((r, i) => ({ pos: r.pos, price: r.price, value: value[i] ?? null, site: site[i] ?? null })).filter(r => r.price);
}
for (const id of ["uso26", "uso25", "keeper"]) {
  const a = out[id], sold = a.sales.filter(s => SKILL.includes(s.pos));
  report[id].priced = Object.fromEntries(Object.entries(a.prices).map(([n, m]) =>
    [n, [Object.keys(m).length, Math.round(Object.values(m).reduce((t, x) => t + x, 0)), sold.filter(s => m[s.key] > 0).length]]));
}
fs.writeFileSync(path.join(DIR, "auctions.json"), JSON.stringify(out));
console.log(JSON.stringify(report));
