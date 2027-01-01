// One lineup adjustment from DDF's shared value logic (JEG-2394). SWITCHED OFF: no page, build step or edge
// function loads this file, and no live number comes from it. Method, test and pass marks:
// docs/draft-tool/learnings/2027-01-01-jeg-2394-lineup-prices-plan.md.
//
// A published list is made for one lineup (ESPN's: QB 1, RB 2, WR 2, TE 1, FLEX 1). restate() keeps the list's
// opinion of each player and prices it for another lineup:
//   1. Run the shared value build (ValueModel.runValuePipeline) twice on the same projections, once with the list's
//      starting spots and once with the league's. Each run gives a curve per position: points per game -> value.
//   2. Read the list's price for a player backwards through the first curve: the points per game at which DDF would
//      have charged that price. That is the list's opinion of him. His own projection is never read.
//   3. Read those points forward through the second curve, then scale everyone by one number so the list holds as
//      many dollars above its floor as before.
// A player priced at the floor has no price to read backwards. He takes his place in the list's own order: as far
// below the last paid player at his position as the projections say those two places are apart.
// There is no percentage or fitted number here. Same starting spots: the list comes back exactly as it was.
(function (root) {
  "use strict";

  var VM = root.ValueModel;
  if (!VM && typeof require === "function") VM = require("../trade-value-chart/assets/value-model.js");

  var POSITIONS = VM.POSITION_ORDER;
  var STARTING = ["QB", "RB", "WR", "TE", "RBWR", "WRTE", "FLEX", "SUPERFLEX"];

  function count(slots, k) { return Math.max(0, Math.floor(Number(slots && slots[k]) || 0)); }
  function finite(v) { return typeof v === "number" && isFinite(v); }
  function sameLineup(a, b) { return STARTING.every(function (k) { return count(a, k) === count(b, k); }); }

  // The league with the list's starting spots: team count, bench, K and DST stay the league's own.
  function withStarters(slots, from) {
    var out = Object.assign({}, slots);
    STARTING.forEach(function (k) { out[k] = count(from, k); });
    return out;
  }

  // The shared value build for a lineup. RB/WR and WR/TE spots need the draft engine's wrapper (DraftEngine._valueBuild),
  // passed as input.build; without it they are refused, never counted as an ordinary flex.
  function sharedBuild(ppg, players, league, lineup) {
    var s = league.slots;
    if (count(s, "RBWR") + count(s, "WRTE")) throw new Error("RB/WR or WR/TE spots need input.build (DraftEngine._valueBuild)");
    var run = VM.runValuePipeline({ players: players, lineup: lineup,
      setting: { teams: league.teams, slots: { QB: count(s, "QB"), RB: count(s, "RB"), WR: count(s, "WR"), TE: count(s, "TE") },
        flex: count(s, "FLEX"), superflex: count(s, "SUPERFLEX"), bench_per_team: count(s, "BN") },
      sources: { list: { family: "projection", status: "included", values: ppg, label: "projections" } } });
    var values = {};
    Object.keys(run.rows).forEach(function (k) {
      var e = run.rows[k].ddfByVersion && run.rows[k].ddfByVersion.projections;
      if (e && finite(e.value)) values[k] = e.value;
    });
    return { values: values, pipeline: run };
  }

  // {pos: {x: points ascending, v: value, never falling}}, the curves' total value, and the players rostered.
  function curves(points, pos, league, lineup, build) {
    var players = {};
    Object.keys(points).forEach(function (k) { players[k] = { pos: pos[k] }; });
    var built = build(points, players, league, lineup), out = { pos: {}, total: 0, rostered: {} };
    POSITIONS.forEach(function (p) {
      var rows = Object.keys(points).filter(function (k) { return pos[k] === p; })
        .map(function (k) { return [points[k], built.values[k] || 0]; }).sort(function (a, b) { return a[0] - b[0]; });
      var x = [], v = [], top = 0;
      rows.forEach(function (r) {
        out.total += r[1]; top = Math.max(top, r[1]);
        if (x.length && x[x.length - 1] === r[0]) v[v.length - 1] = top; else { x.push(r[0]); v.push(top); }
      });
      out.pos[p] = { x: x, v: v };
      out.rostered[p] = built.pipeline.allocation[p].rostered;
    });
    return out;
  }

  // Where the curve leaves 0: the last point worth nothing (its lowest point when none is).
  function zeroAt(c) { var i = 0; while (i + 1 < c.x.length && c.v[i + 1] <= 0) i += 1; return c.x[i]; }
  // Above the best projected player the curve keeps the slope it has averaged from zero to him.
  function slopeAbove(c) { var n = c.x.length - 1, run = c.x[n] - zeroAt(c); return run > 0 ? c.v[n] / run : 0; }

  function valueAt(c, x) {
    var n = c.x.length - 1;
    if (n < 0 || x <= c.x[0]) return n < 0 ? 0 : c.v[0];
    if (x >= c.x[n]) return c.v[n] + (x - c.x[n]) * slopeAbove(c);
    var i = 1;
    while (c.x[i] < x) i += 1;
    return c.v[i - 1] + (c.v[i] - c.v[i - 1]) * (x - c.x[i - 1]) / (c.x[i] - c.x[i - 1]);
  }
  // The points at which the curve is worth v (v above 0); null when the position has no value to read.
  function pointsAt(c, v) {
    var n = c.x.length - 1;
    if (n < 0 || !(c.v[n] > 0)) return null;
    if (v >= c.v[n]) return c.x[n] + (v - c.v[n]) / slopeAbove(c);
    var i = 0;
    while (c.v[i] < v) i += 1;
    return i === 0 ? c.x[0] : c.x[i - 1] + (c.x[i] - c.x[i - 1]) * (v - c.v[i - 1]) / (c.v[i] - c.v[i - 1]);
  }

  // input = {
  //   list:   {key: price}   the published list, in its own unit; a player it does not price is left out
  //   rank:   {key: rank}    the list's own order, 1 = best (optional; without it, its prices give the order)
  //   floor:  1              what the list charges for a player worth nothing extra (an auction's minimum bid), or
  //                          {pos: n} for a list whose positions end at different numbers
  //   pos:    {key: "QB"|"RB"|"WR"|"TE"}   for the list's players and the projected ones
  //   points: {key: points per game}       projections in the league's scoring: the shape of each position only
  //   from:   {QB, RB, WR, TE, FLEX, ...}  the starting spots the list was made for
  //   league: {teams, slots: {..., BN}}    lineup: resolved lineup parameters
  //   build:  optional, see sharedBuild }
  // -> {changed, prices: {key: price}, points: {key: implied points}, scale}
  // A player with neither a price nor a rank is never in prices. One with a rank only appears when this lineup gives
  // him a price above the floor.
  function restate(input) {
    var list = input.list, pos = input.pos, league = input.league, rank = input.rank || null;
    if (sameLineup(input.from, league.slots)) return { changed: false, prices: Object.assign({}, list), points: null, scale: 1 };
    var build = input.build || sharedBuild;
    var floorOf = function (p) { return finite(input.floor) ? input.floor : input.floor[p]; };
    var a = curves(input.points, pos, Object.assign({}, league, { slots: withStarters(league.slots, input.from) }), input.lineup, build);
    var b = curves(input.points, pos, league, input.lineup, build);
    var priced = function (k) { return finite(list[k]) && POSITIONS.indexOf(pos[k]) !== -1; };
    var above = function (k) { return priced(k) ? Math.max(0, list[k] - floorOf(pos[k])) : 0; };
    var total = Object.keys(list).reduce(function (t, k) { return t + above(k); }, 0);
    var out = {}, implied = {}, raw = {}, rawTotal = 0;
    Object.keys(list).forEach(function (k) { out[k] = list[k]; }); // kickers and defenses pass through
    if (!(total > 0) || !(a.total > 0) || !(b.total > 0)) return { changed: false, prices: out, points: null, scale: 1 };

    POSITIONS.forEach(function (p) {
      var keys = Object.keys(rank ? Object.assign({}, list, rank) : list).filter(function (k) { return pos[k] === p && (priced(k) || (rank && finite(rank[k]))); });
      var at = function (k) { return rank && finite(rank[k]) ? rank[k] : Infinity; };
      keys.sort(function (i, j) {
        if (at(i) !== at(j)) return at(i) - at(j);
        return (finite(list[j]) ? list[j] : -Infinity) - (finite(list[i]) ? list[i] : -Infinity) || (i < j ? -1 : 1);
      });
      var shape = Object.keys(input.points).filter(function (k) { return pos[k] === p; })
        .map(function (k) { return input.points[k]; }).sort(function (x, y) { return y - x; });
      if (!shape.length) return;
      var place = function (i) { return shape[Math.min(i, shape.length - 1)]; };
      var last = -1, lastPoints = null;
      keys.forEach(function (k, i) {
        if (!(above(k) > 0)) return;
        implied[k] = pointsAt(a.pos[p], above(k) * a.total / total);
        if (implied[k] !== null && (lastPoints === null || implied[k] <= lastPoints)) { last = i; lastPoints = implied[k]; }
      });
      keys.forEach(function (k, i) {
        if (!(above(k) > 0)) implied[k] = last < 0 ? place(i) : Math.min(lastPoints, lastPoints + place(i) - place(last));
        raw[k] = implied[k] === null ? 0 : Math.max(0, valueAt(b.pos[p], implied[k]));
        rawTotal += raw[k];
      });
    });
    var scale = rawTotal > 0 ? total / rawTotal : 0;
    Object.keys(raw).forEach(function (k) {
      var f = floorOf(pos[k]);
      if (raw[k] > 0) out[k] = f + raw[k] * scale;
      else if (priced(k)) out[k] = Math.min(list[k], f); // a $0 player stays $0; no price stays no price
    });
    return { changed: true, prices: out, points: implied, scale: scale };
  }

  var LineupRestate = { restate: restate, sameLineup: sameLineup, curves: curves, STARTING: STARTING };
  root.LineupRestate = LineupRestate;
  if (typeof module !== "undefined" && module.exports) module.exports = LineupRestate;
})(typeof globalThis !== "undefined" ? globalThis : this);
