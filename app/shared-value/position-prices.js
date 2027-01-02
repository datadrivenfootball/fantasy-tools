// Dollars for a ranked list, position by position (JEG-2412). SWITCHED OFF: no page, build step or edge function loads
// this file, and no live number comes from it. Plan and marks: docs/draft-tool/learnings/2027-01-01-jeg-2412-rb-prices-plan.md.
//
// A consensus list is an order, not prices. Today the player ranked 20th overall takes the 20th dearest price on the
// site's list, so how the list orders running backs against receivers decides how much money each position gets.
// DDF's value logic never prices a player that way: he is worth what his points add at his own position
// (ValueModel.runValuePipeline builds one curve per position). This does the same with published prices: the list says
// who is the 12th running back, and the site's prices say what a 12th running back costs.
// There is no percentage or fitted number here.
(function (root) {
  "use strict";

  function finite(v) { return typeof v === "number" && isFinite(v); }

  // rank: {key: rank}, 1 = best. dollars: {key: published price}, a list that prices players itself. pos: {key: position}
  // -> {key: price}. The prices handed out at a position are exactly the dollars list's own, dearest first, so the money
  // at each position is the same when the ranked list is at least as long there. A player past the end gets no price.
  function pricesByPosition(rank, dollars, pos) {
    var ladder = {}, order = {}, out = {};
    Object.keys(dollars).forEach(function (k) {
      if (pos[k] && finite(dollars[k]) && dollars[k] > 0) (ladder[pos[k]] = ladder[pos[k]] || []).push(dollars[k]);
    });
    Object.keys(ladder).forEach(function (p) { ladder[p].sort(function (a, b) { return b - a; }); });
    Object.keys(rank).forEach(function (k) { if (pos[k] && finite(rank[k])) (order[pos[k]] = order[pos[k]] || []).push(k); });
    Object.keys(order).forEach(function (p) {
      order[p].sort(function (a, b) { return rank[a] - rank[b] || (a < b ? -1 : 1); })
        .forEach(function (k, i) { if (ladder[p] && i < ladder[p].length) out[k] = ladder[p][i]; });
    });
    return out;
  }

  var PositionPrices = { pricesByPosition: pricesByPosition };
  root.PositionPrices = PositionPrices;
  if (typeof module !== "undefined" && module.exports) module.exports = PositionPrices;
})(typeof globalThis !== "undefined" ? globalThis : this);
