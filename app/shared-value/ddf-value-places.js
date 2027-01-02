// DDF Value by place at a position, for any lineup (JEG-2394, version 4). SWITCHED OFF: no page, build step or edge
// function loads this file, and no live number comes from it. Plan: docs/draft-tool/learnings/2027-01-01-jeg-2394-two-qb-v4-plan.md.
//
// The two-QB step asks what the 1st, 2nd, ... 30th quarterback is worth in this league and in the list's. Versions 2 and 3
// asked the value build with projections alone, which is DDF's fallback. DDF Value is the average of the trade charts
// (JEG-1073), and with a superflex or second QB spot the charts' own two-QB lists (JEG-1365). This returns that one.
// The places come from whoever held them when the charts were saved. No player's own value leaves this file.
// There is no percentage or fitted number here.
(function (root) {
  "use strict";

  var VM = root.ValueModel;
  if (!VM && typeof require === "function") VM = require("../trade-value-chart/assets/value-model.js");

  function finite(v) { return typeof v === "number" && isFinite(v); }

  // input = {
  //   charts:      {source: {one: {key: value}, twoQb: {key: value}}}   each chart's one-QB list, and the players on its two-QB list
  //   projections: {source: {key: points per game}}   the same week's; they fill the lineups, as on the site
  //   pos:         {key: "QB"|"RB"|"WR"|"TE"}
  //   setting:     {teams, slots: {QB, RB, WR, TE}, flex, superflex, bench_per_team}   the value build's own setting
  //   lineup:      resolved lineup parameters
  //   seats:       [{weight, allocation}]   optional: finished seat counts, for leagues with RB/WR or WR/TE spots }
  // -> {QB: [values, highest first], RB, WR, TE}
  function valuesByPlace(input) {
    var setting = input.setting, two = VM.usesSuperflexValues({ SUPERFLEX: setting.superflex, QB: setting.slots.QB });
    var sources = {}, players = {}, sum = {}, out = {};
    Object.keys(input.charts).forEach(function (s) {
      var c = input.charts[s];
      sources[s] = { family: "chart", status: "included", label: s, values: Object.assign({}, c.one, two ? c.twoQb : {}) };
    });
    Object.keys(input.projections).forEach(function (s) {
      sources[s] = { family: "projection", status: "included", label: s, values: input.projections[s] };
    });
    Object.keys(sources).forEach(function (s) { Object.keys(sources[s].values).forEach(function (k) { players[k] = { pos: input.pos[k] }; }); });
    (input.seats || [{ weight: 1, allocation: null }]).forEach(function (m) {
      var run = { players: players, lineup: input.lineup, setting: setting, sources: sources };
      if (m.allocation) run.seatAllocation = m.allocation;
      var rows = VM.runValuePipeline(run).rows;
      Object.keys(rows).forEach(function (k) { var e = rows[k].ddfByVersion.blended; if (e && finite(e.value)) sum[k] = (sum[k] || 0) + m.weight * e.value; });
    });
    VM.POSITION_ORDER.forEach(function (p) {
      out[p] = Object.keys(sum).filter(function (k) { return input.pos[k] === p; }).map(function (k) { return sum[k]; }).sort(function (a, b) { return b - a; });
    });
    return out;
  }

  var DdfValuePlaces = { valuesByPlace: valuesByPlace };
  root.DdfValuePlaces = DdfValuePlaces;
  if (typeof module !== "undefined" && module.exports) module.exports = DdfValuePlaces;
})(typeof globalThis !== "undefined" ? globalThis : this);
