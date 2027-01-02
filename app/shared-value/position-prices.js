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

  // Version 2 (JEG-2412, 2027-01-01). Also SWITCHED OFF. Plan: docs/draft-tool/learnings/2027-01-01-jeg-2412-rb-prices-v2-plan.md.
  // Quarterbacks keep today's price to the cent. Everyone else lines up by what the site's list charges for his place at
  // his own position, and takes the dollars today's list leaves after the quarterbacks, dearest first. The same dollars are
  // handed out to different players, so the total, and every price that depends on the total, cannot move.
  // today: {key: dollars}, the ranked list as the board prices it now. keep: positions left alone.
  // A player past the end of the site's list at his position comes after everyone who is on it, in the ranked order.
  // spots (optional): how many players the room prices. It takes the dearest and breaks a tie for the last spot by key, so
  // who shares that price could decide whether a kept player is priced at all. With spots, the kept players who are in
  // today stay in, the ones who are out stay out, and the others fill what is left in the room's own order.
  function pricesKeeping(today, rank, dollars, pos, keep, spots) {
    var at = pricesByPosition(rank, dollars, pos), out = {}, left = [];
    var kept = function (k) { return keep.indexOf(pos[k]) !== -1; };
    Object.keys(today).forEach(function (k) { if (kept(k)) out[k] = today[k]; else left.push(today[k]); });
    left.sort(function (a, b) { return b - a; });
    Object.keys(rank).filter(function (k) { return pos[k] && finite(rank[k]) && !kept(k); }).sort(function (a, b) {
      return (finite(at[b]) ? at[b] : -1) - (finite(at[a]) ? at[a] : -1) || rank[a] - rank[b] || (a < b ? -1 : 1);
    }).slice(0, left.length).forEach(function (k, i) { out[k] = left[i]; });
    if (!finite(spots)) return out;
    var dearest = function (m) { // the room's order; it never prices a player the list has at the $1 minimum
      return Object.keys(m).filter(function (k) { return m[k] > 1; }).sort(function (a, b) { return m[b] - m[a] || (a < b ? -1 : 1); });
    };
    var now = dearest(today).slice(0, spots), stay = now.filter(kept), others = dearest(out).filter(function (k) { return !kept(k); });
    var priced = stay.concat(others.slice(0, now.length - stay.length));
    dearest(out).forEach(function (k) { if (priced.indexOf(k) === -1) delete out[k]; });
    return out;
  }

  var PositionPrices = { pricesByPosition: pricesByPosition, pricesKeeping: pricesKeeping };
  root.PositionPrices = PositionPrices;
  if (typeof module !== "undefined" && module.exports) module.exports = PositionPrices;
})(typeof globalThis !== "undefined" ? globalThis : this);
