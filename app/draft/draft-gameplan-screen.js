// DDF draft tool: Game plan tab (JEG-2303). Auction drafts only; hidden on
// snake drafts. Loaded before draft-app.js, which calls create() and adds
// the "gameplan" view to its render switch.
//
// DraftGameplanScreen.create(host) -> { html, leave, reset }
//   host: { app }   (DraftCore, DraftGamePlan, DraftTendencies already on root)
(function (root) {
  "use strict";

  var T = root.DraftTendencies;

  // Unavailability reason -> user-facing text.
  var WHY = {
    two_qb:       "Game plan is not available in two-QB leagues. The expected prices come from one-QB drafts, so the planner picks five QBs and leaves too much money unspent.",
    superflex:    "Game plan is not available for superflex leagues yet.",
    min_bid:      "Game plan requires a $1 minimum bid.",
    not_covered:  "Game plan is not available for this league shape.",
    no_money:     "Your budget is too low for the remaining spots."
  };

  function unavailMsg(reason) {
    return WHY[reason] || ("Game plan is not available (" + esc(reason) + ").");
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function money(v) { return v == null ? "\u2013" : "$" + v; }

  function signedMoney(v) {
    if (v == null || !isFinite(v)) return "\u2013";
    return (v > 0 ? "+$" : v < 0 ? "\u2212$" : "$") + Math.abs(v);
  }

  function iBtn(key) {
    return root.DraftCard ? root.DraftCard.iBtn(key) : "";
  }

  // ---- build functions (closures over model, league) ----

  function makeBuilder(model, league) {
    var C = root.DraftCore;

    function playerLabel(key) {
      var p = model.players[key] || {};
      var pos = model.pos[key] || "";
      return esc(p.name || key) + ' <span class="gp-pt">' + esc(pos) + (p.team ? " " + esc(p.team) : "") + "</span>";
    }

    function pname(key) { return esc((model.players[key] || {}).name || key); }

    function teamLabel(idx) { return esc(C.teamLabel(league, idx) || "a rival"); }

    function backups(list) {
      if (!list || !list.length) return "<span class=\"gp-mut\">None close</span>";
      return list.map(function (b) {
        return pname(b.key) + " " + esc(model.pos[b.key] || "") + " " + money(b.shouldSell);
      }).join(", ");
    }

    // Pre-draft row: full info, no change markers.
    function preDraftRow(spot) {
      if (spot.status === "open") {
        return "<tr class=\"gp-open\"><td><em>" + esc(spot.slot) + "</em></td>" +
          "<td colspan=\"2\"><em>Open \u2013 no target available</em></td>" +
          "<td class=\"r\"><b>" + money(spot.bidTo) + "</b></td><td></td></tr>";
      }
      var tr = spot.slot === "K" || spot.slot === "DST";
      return "<tr><td><em>" + esc(spot.slot) + "</em></td><td>" + playerLabel(spot.key) + "</td>" +
        "<td class=\"r\">" + (tr ? "<em>$1</em>" : money(spot.shouldSell)) + "</td>" +
        "<td class=\"r\"><b>" + (tr ? "<em>$1</em>" : money(spot.bidTo)) + "</b></td>" +
        "<td class=\"gp-bu\">" + backups(spot.backups) + "</td></tr>";
    }

    // Live row during the draft (with .changed, .was from update().spots).
    function liveDraftRow(spot, soldMap) {
      if (spot.status === "own") {
        return "<tr class=\"gp-own\"><td><em>" + esc(spot.slot) + "</em></td>" +
          "<td colspan=\"4\"><b>" + playerLabel(spot.key) + "</b> <b class=\"up\">" + money(spot.paid) + " \u2013 yours</b></td></tr>";
      }
      if (spot.status === "open" && !spot.changed) {
        return "<tr class=\"gp-open\"><td><em>" + esc(spot.slot) + "</em></td>" +
          "<td colspan=\"2\"><em>Open \u2013 no target available</em></td>" +
          "<td class=\"r\"><b>" + money(spot.bidTo) + "</b></td><td></td></tr>";
      }
      var changed = spot.changed && spot.was;
      var cls = changed ? " class=\"gp-changed\"" : "";
      var tr = spot.slot === "K" || spot.slot === "DST";

      var wasLine = "";
      if (changed) {
        var w = spot.was;
        var wasName = w.key ? pname(w.key) : "open spot";
        var wasPrice = w.shouldSell != null ? money(w.shouldSell) : "";
        var wFate = "";
        if (w.status === "lost" && w.price != null) {
          var soldEntry = soldMap[w.key];
          var paidBy = soldEntry ? teamLabel(soldEntry[0]) : "a rival";
          wFate = ", " + paidBy + " paid " + money(w.price);
        } else if (w.status === "got") {
          wFate = " \u2013 yours";
        }
        wasLine = "<small class=\"gp-was\">Was " + wasName + " " + wasPrice + wFate + "</small>";
      }

      var name = spot.key ? playerLabel(spot.key) : "<em>Open</em>";
      var tr2 = spot.slot === "K" || spot.slot === "DST";
      return "<tr" + cls + "><td><em>" + esc(spot.slot) + "</em></td>" +
        "<td>" + name + wasLine + "</td>" +
        "<td class=\"r\">" + (tr2 ? "<em>$1</em>" : money(spot.shouldSell)) + "</td>" +
        "<td class=\"r\"><b>" + (tr2 ? "<em>$1</em>" : money(spot.bidTo)) + "</b></td>" +
        "<td class=\"gp-bu\">" + backups(spot.backups) + "</td></tr>";
    }

    // "$1 targets" list.
    function oneDollarHtml(oneDollar) {
      if (!oneDollar || !oneDollar.length) return "";
      return "<div class=\"card gp-ones\"><h3>More we want who should go for $1</h3><p>" +
        oneDollar.map(function (x) {
          return playerLabel(x.key) + " <span class=\"gp-mut\">" + money(x.worth) + " value</span>";
        }).join(", ") + "</p></div>";
    }

    // Position shift table.
    function positionsHtml(positions) {
      if (!positions || !positions.length) return "";
      var h = "<div class=\"gp-pos\">" +
        "<div class=\"gp-pos-hdr\">" +
        "<span>Position</span>" +
        "<span class=\"r\">Plan</span>" +
        "<span class=\"r\">Spent</span>" +
        "<span class=\"r\">Recommended now</span>" +
        "<span class=\"r\">Shift</span>" +
        "<span>Why</span>" +
        "</div>";
      positions.forEach(function (x) {
        var d = x.shift;
        var dCls = d > 0 ? " up" : d < 0 ? " dn" : "";
        var dText = d === 0 ? "\u2013" : '<b class="' + dCls.trim() + '">' + signedMoney(d) + "</b>";
        h += "<div class=\"gp-pos-row\">" +
          "<b>" + esc(x.pos) + "</b>" +
          "<span class=\"r\">" + money(x.plan) + "</span>" +
          "<span class=\"r\">" + money(x.spent) + "</span>" +
          "<span class=\"r\">" + money(x.next) + "</span>" +
          "<span class=\"r\">" + dText + "</span>" +
          "<small>" + reasonsText(x.reasons) + "</small>" +
          "</div>";
      });
      h += "<p class=\"gp-pos-note\">Recommended now is what to spend from here. Shift compares it with what the first plan had left for that position.</p>";
      h += "</div>";
      return h;
    }

    function reasonsText(reasons) {
      if (!reasons) return "No change.";
      var parts = [];
      if (reasons.lost && reasons.lost.length) {
        var lnames = reasons.lost.slice(0, 2).map(function (x) {
          return pname(x.key) + " ($" + x.price + ")";
        });
        parts.push(lnames.join(", ") +
          (reasons.lost.length > 2 ? " and " + (reasons.lost.length - 2) + " more" : "") +
          " went to rivals.");
      }
      if (reasons.bought && reasons.bought.length) {
        var bnames = reasons.bought.slice(0, 2).map(function (x) {
          return pname(x.key) + " for $" + x.price;
        });
        parts.push("You bought " + bnames.join(" and ") +
          (reasons.bought.length > 2 ? " and " + (reasons.bought.length - 2) + " more" : "") +
          ", not in the plan.");
      }
      if (reasons.rivals && reasons.rivals.sales > 0 && reasons.rivals.perSale !== 0) {
        var diff = reasons.rivals.perSale;
        parts.push("Rivals paid about $" + Math.abs(diff) +
          (diff > 0 ? " more" : " less") + " than expected on " + reasons.rivals.sales +
          (reasons.rivals.sales === 1 ? " sale." : " sales."));
      }
      return esc(parts.join(" ") || "No change.");
    }

    // One group row (go after / back off).
    function groupItemHtml(g) {
      var gapText = g.gap > 0
        ? '<b class="up">$' + g.gap + " under</b>"
        : '<b class="dn">$' + Math.abs(g.gap) + " over</b>";
      var newTag = g.isNew ? '<i class="gp-new">New</i> ' : "";
      var players = g.players.slice(0, 3).map(function (x) {
        return pname(x.key) + " $" + x.shouldSell;
      });
      var more = g.players.length > 3 ? " and " + (g.players.length - 3) + " more" : "";
      return "<div class=\"gp-grp\"><b>" + esc(g.pos) + (g.tier ? " tier " + g.tier : "") + "</b>" +
        "<span class=\"r\">" + gapText + "</span>" +
        "<small>" + newTag + esc(players.join(", ") + more) + "</small></div>";
    }

    // New or dropped target row.
    function moveItemHtml(item) {
      var reason = moveReasonText(item.reason);
      return "<div class=\"gp-grp\"><span><b>" + playerLabel(item.key) + "</b></span>" +
        "<small>" + esc(reason) + ". Should sell " + money(item.shouldSell) + ", bid to " + money(item.bidTo) + ".</small></div>";
    }

    function moveReasonText(r) {
      if (!r) return "";
      switch (r.code) {
        case "price_fell":    return "Expected price fell from $" + r.from + " to $" + r.to;
        case "replaces":      return "Takes over for " + esc((model.players[r.key] || {}).name || r.key) + ", who went to a rival ($" + r.price + ")";
        case "limit_rose":    return "Your limit rose from $" + r.from + " to $" + r.to;
        case "fits_money":    return "Fits the money you have left";
        case "no_spot":       return "Your starters are set";
        case "starters_set":  return "Your starters are set, so your limit fell from $" + r.from + " to $" + r.to;
        case "past_limit":    return "Should sell past your limit";
        case "price_rose":    return "Expected price rose from $" + r.from + " to $" + r.to;
        case "money_elsewhere": return "The money now does more elsewhere";
        default:              return r.code || "";
      }
    }

    function groupsHtml(goAfter, backOff, added, dropped, hasSales) {
      var gA = (goAfter || []).slice(0, 4);
      var gB = (backOff || []).slice(0, 4).slice().reverse();
      var h = "<div class=\"grid2\">";

      h += "<div class=\"card stack\">";
      h += "<h3>Go after</h3>";
      h += "<p class=\"note\">Groups that should sell under your limit, by the average player.</p>";
      h += gA.length ? gA.map(groupItemHtml).join("") : "<p class=\"gp-mut\">No group sells under your limit right now.</p>";
      if (hasSales) {
        h += "<h3>New targets</h3>";
        h += (added && added.length) ? added.map(moveItemHtml).join("") : "<p class=\"gp-mut\">None yet.</p>";
      }
      h += "</div>";

      h += "<div class=\"card stack\">";
      h += "<h3>Back off</h3>";
      h += "<p class=\"note\">Groups the room should take past your limit.</p>";
      h += gB.length ? gB.map(groupItemHtml).join("") : "<p class=\"gp-mut\">No group is priced past your limit.</p>";
      if (hasSales) {
        h += "<h3>Dropped targets</h3>";
        h += (dropped && dropped.length) ? dropped.map(moveItemHtml).join("") : "<p class=\"gp-mut\">None yet.</p>";
      }
      h += "</div>";

      h += "</div>";
      return h;
    }

    return { preDraftRow: preDraftRow, liveDraftRow: liveDraftRow,
      oneDollarHtml: oneDollarHtml, positionsHtml: positionsHtml,
      groupsHtml: groupsHtml };
  }

  // Table header (built once with i-buttons).
  var HDR_PRE  = "<thead><tr><th>Slot</th><th>Target</th><th class=\"r\">Should sell " + iBtn("clr") + "</th><th class=\"r\">Bid to " + iBtn("buy") + "</th><th>Backups</th></tr></thead>";
  var HDR_LIVE = "<thead><tr><th>Slot</th><th>Now</th><th class=\"r\">Should sell " + iBtn("clr") + "</th><th class=\"r\">Bid to " + iBtn("buy") + "</th><th>Backups</th></tr></thead>";

  function create(host) {
    var app = host.app;
    var C = root.DraftCore, GP = root.DraftGamePlan;

    // First plan cache: keyed by calc + heat so prices trigger a refresh.
    var _first = null, _firstCalc = null, _firstHeat = null;

    function tendOpts() {
      var opts = {};
      if (app.heat && T) opts.tendencyFor = function (k) { return T.hookFor(app.heat, k); };
      return opts;
    }

    function getFirst() {
      if (_firstCalc !== app.calc || _firstHeat !== app.heat) {
        _first = GP.first(app.state, app.model, tendOpts());
        _firstCalc = app.calc;
        _firstHeat = app.heat;
      }
      return _first;
    }

    function reset() { _first = null; _firstCalc = null; _firstHeat = null; }
    function leave() {}

    function html() {
      var state = app.state, model = app.model;
      if (!state || !model || !C || !GP) return "<p>Loading\u2026</p>";
      if (state.snake) return "";

      var why = GP.unavailable(state, model);
      if (why) {
        return "<main class=\"gp-wrap\"><div class=\"card\"><p class=\"gp-unavail\">" + unavailMsg(why) + "</p></div></main>";
      }

      var first = getFirst();
      if (!first.available) {
        return "<main class=\"gp-wrap\"><div class=\"card\"><p class=\"gp-unavail\">" + unavailMsg(first.reason) + "</p></div></main>";
      }

      var B = makeBuilder(model, state.league);

      var sales = state.picks.filter(function (p) { return !C.isKeeper(p); });
      var hasSales = sales.length > 0;

      var h = "<main class=\"gp-wrap\">";

      if (!hasSales) {
        // ---- Before the draft ----
        var spots = first.spots;
        var spend = first.spend;
        var summaryParts = [];
        if (spend.starters.n) summaryParts.push(money(spend.starters.cost) + " on " + spend.starters.n + (spend.starters.n === 1 ? " starter" : " starters"));
        if (spend.bench.n) summaryParts.push(money(spend.bench.cost) + " on " + spend.bench.n + " bench " + (spend.bench.n === 1 ? "spot" : "spots"));
        if (spend.kd.n) summaryParts.push(money(spend.kd.cost) + " on kicker and defense");
        var total = spend.starters.cost + spend.bench.cost + spend.kd.cost;
        var summary = summaryParts.length ? "All " + spots.length + " spots for about " + money(total) + ": " + summaryParts.join(", ") + ". Every target is someone we expect to sell at or under our limit." : "";

        h += "<div class=\"card stack\">";
        h += "<h3>Who we expect to get</h3>";
        if (summary) h += "<p class=\"note\">" + summary + "</p>";
        h += "<div class=\"tw\"><table>" + HDR_PRE + "<tbody>";
        spots.forEach(function (spot) { h += B.preDraftRow(spot); });
        h += "</tbody></table></div>";
        h += "</div>";
        h += B.oneDollarHtml(first.oneDollar);

      } else {
        // ---- During the draft ----
        var view = GP.update(first, state, model, tendOpts());
        if (!view.available) {
          h += "<div class=\"card\"><p class=\"gp-unavail\">" + unavailMsg(view.reason) + "</p></div>";
          h += "</main>";
          return h;
        }

        var now = view.now;
        var derived = C.derive(state, model);
        var soldMap = derived.sold || {};

        var nc = view.changed;
        var openCount = now.spots.filter(function (s) { return s.status !== "own"; }).length;
        var summaryMsg = nc + " of " + view.spots.length + " spots " + (nc === 1 ? "has" : "have") + " changed since the first plan.";
        if (openCount > 0) {
          summaryMsg += " You have " + money(now.left) + " left for " + openCount + " open " + (openCount === 1 ? "spot." : "spots.");
        }

        h += "<div class=\"card stack\">";
        h += "<div class=\"gp-plan-hdr\"><h3>Your plan now</h3></div>";
        h += "<p class=\"note\">" + summaryMsg + "</p>";
        h += "<div class=\"tw\"><table>" + HDR_LIVE + "<tbody>";
        view.spots.forEach(function (spot) { h += B.liveDraftRow(spot, soldMap); });
        h += "</tbody></table></div>";
        h += "</div>";

        h += B.oneDollarHtml(now.oneDollar);

        // How the plan is changing + groups
        h += "<div class=\"card stack\">";
        h += "<h3>How the plan is changing</h3>";
        h += B.positionsHtml(view.positions);
        h += "</div>";

        h += B.groupsHtml(view.goAfter, view.backOff, view.added, view.dropped, true);
      }

      h += "</main>";
      return h;
    }

    return { html: html, leave: leave, reset: reset };
  }

  var DraftGameplanScreen = { create: create };
  root.DraftGameplanScreen = DraftGameplanScreen;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftGameplanScreen;
})(typeof globalThis !== "undefined" ? globalThis : this);
