// JEG-2002: run app/v2/finder.js page functions headless for a batch of cases.
// usage: node js_bridge.cjs <finder.js> <cases.json> <out.json>
// cases: [{id, fn, args, module?}] (module "opportunity" = app/next/ddf-opportunity.js); out: [{id, out}] or [{id, error}]
const fs = require("fs");
const path = require("path");
const F = require(path.resolve(process.argv[2]));
// rosterImprovementPct lives in app/next/ddf-opportunity.js, which requires ../v2/finder.js itself.
const loadO = () => require(path.resolve(path.dirname(process.argv[2]), "..", "next", "ddf-opportunity.js"));
const cases = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const out = cases.map(c => {
  try { const M = c.module === "opportunity" ? loadO() : F; return {id: c.id, out: M[c.fn](...c.args)}; } catch (e) { return {id: c.id, error: String(e && e.message || e)}; }
});
fs.writeFileSync(process.argv[4], JSON.stringify(out));
