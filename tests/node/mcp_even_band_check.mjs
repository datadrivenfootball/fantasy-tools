// JEG-1412: compare_trade calls a trade even exactly when the site's Compare does, and its copy states that rule.
// The site's rule is evenBand in app/v2/trade.js (JEG-1125): max(1 point, 3% of the average side), a net inside it is
// even. Stub get-values, no network. Run by tests/test_mcp_even_band.py.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { handleRpc } from "../../supabase/functions/mcp/rpc.ts";
import { PUBLIC_EXPLANATIONS } from "../../supabase/functions/mcp/public-text.ts";

const SITE = createRequire(import.meta.url)("../../app/v2/trade.js");
const OLD_RULE = /under (about )?2 points/i;
const BAND_COPY = /1 point or 3% of the average side, whichever is larger/;

let players = [];
const stub = async (scoring, teams, superflex) => ({
  attribution: "Data Driven Football", as_of: "2026-10-24", setting: { scoring, teams, superflex }, players,
  sources_included: ["espn"], sources_excluded: [],
});
const call = async (name, args) =>
  (await handleRpc({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args } }, stub)).result;
const player = (player_key, name, value) => ({ player_key, name, pos: "WR", value, tier: "starter" });
const compare = async (give, get, scoring) => {
  players = [...give.map((v, i) => player(i + 1, `Give Player${"ABC"[i]}`, v)),
    ...get.map((v, i) => player(i + 11, `Get Player${"ABC"[i]}`, v))];
  const names = (side) => players.filter((p) => p.name.startsWith(side)).map((p) => p.name).join(", ");
  return call("compare_trade", { give: names("Give"), get: names("Get"), scoring, superflex: false, teams: 12 });
};
// "even", "roughly even (...)", "you win by ..." or "you lose by ..." as the site's 0 / 1 / -1.
const signOf = (verdict) => (/even/.test(verdict) ? 0 : /^you win/.test(verdict) ? 1 : /^you lose/.test(verdict) ? -1 : NaN);

// Nets either side of the 1-point floor (sides near 20), the 3% share (sides near 100) and the old 2-point rule.
const TRADES = [
  [[20], [20]], [[20], [20.9]], [[20.9], [20]], [[20], [21]], [[20], [21.1]], [[21.1], [20]], [[20], [21.9]],
  [[100], [101.9]], [[100], [102.5]], [[102.5], [100]], [[100], [103]], [[100], [103.2]], [[103.2], [100]],
  // Only the average side gives both: 1.5 is even (the smaller side says no), 1.53 is a win (the larger side says even).
  [[50], [51.5]], [[50], [51.53]], [[60, 40.2], [102.9]], [[30, 30, 40], [55, 48.3]],
];
const seen = new Set();
for (const scoring of ["standard", "half_ppr", "ppr"]) {
  for (const [give, get] of TRADES) {
    const sum = (side) => side.reduce((t, v) => t + v, 0);
    const want = SITE.bandSign(sum(get) - sum(give), sum(give), sum(get));
    const out = await compare(give, get, scoring);
    const { verdict } = out.structuredContent;
    const label = `${scoring}: give ${give} get ${get}`;
    assert.equal(signOf(verdict), want, `${label}: connector says "${verdict}", the site says ${want}`);
    const [first] = out.content[0].text.split("\n");
    assert.equal(/even/i.test(first), want === 0, `${label}: the answer line disagrees with the verdict: ${first}`);
    assert.match(out.content[0].text, BAND_COPY, label);
    assert.doesNotMatch(out.content[0].text, OLD_RULE, label);
    seen.add(want);
  }
}
assert.deepEqual([...seen].sort(), [-1, 0, 1], "the trades cover even, win and lose");

const how = (await call("explain", { topic: "how_to_trade" })).content[0].text;
// The published Claude skill repeats the rule, so it has to match the tool it describes.
const skill = readFileSync(new URL("../../app/llm/skill/SKILL.md", import.meta.url), "utf8");
for (const text of [how, PUBLIC_EXPLANATIONS.how_to_trade, skill]) {
  assert.match(text, BAND_COPY);
  assert.doesNotMatch(text, OLD_RULE);
}
console.log("ok");
