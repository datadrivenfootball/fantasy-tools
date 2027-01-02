// DDF draft tool: Game plan tab (JEG-2303). Auction drafts only; hidden on
// snake drafts. Loaded before draft-app.js, which calls create() and adds
// the "gameplan" view to its render switch.
//
// DraftGameplanScreen.create(host) -> { html, keep, stored }
//   host: { app, draft(): the open draft, draft-leagues.js's current() }
//     (DraftCore, DraftGamePlan, DraftTendencies already on root)
//   keep() holds the plan from before the draft; draft-app.js calls it after
//   every change. stored(token) writes it once the draft's link is saved.
(function (root) {
  "use strict";

  var T = root.DraftTendencies;

  // The plans held for drafts under way, last changed first, in localStorage.
  // The oldest goes when there are more. LINKS_MAX: more than a whole auction.
  var STORE_KEY = "ddf:draft:gameplan", HELD_MAX = 12, LINKS_MAX = 300;

  // Unavailability reason -> user-facing text.
  var WHY = {
    two_qb:       "Game plan is not available in two-QB leagues yet. Our expected prices come from one-QB drafts, so they are far too low for quarterbacks.",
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

    // "Was ..." under a spot that no longer has its first player.
    function wasHtml(w) {
      if (!w.key) return "<small class=\"gp-was\">Was open</small>";
      var fate = "";
      if (w.status === "lost") fate = ", " + teamLabel(w.team) + " paid " + money(w.price);
      else if (w.status === "got") fate = " \u2013 yours";
      return "<small class=\"gp-was\">Was " + pname(w.key) + " " + money(w.shouldSell) + fate + "</small>";
    }

    // A player we have: a keeper, or bought.
    function ownRow(spot) {
      var changed = spot.changed && spot.was;
      return "<tr class=\"gp-own" + (changed ? " gp-changed" : "") + "\"><td><em>" + esc(spot.slot) + "</em></td>" +
        "<td colspan=\"3\"><b>" + playerLabel(spot.key) + "</b> <b class=\"up\">" + money(spot.paid) + " \u2013 yours</b>" +
        (changed ? wasHtml(spot.was) : "") + "</td><td class=\"gp-bu\"></td></tr>";
    }

    function openRow(spot) {
      return "<tr class=\"gp-open\"><td><em>" + esc(spot.slot) + "</em></td>" +
        "<td colspan=\"2\"><em>Open \u2013 no target available</em></td>" +
        "<td class=\"r\"><b>" + money(spot.bidTo) + "</b></td><td class=\"gp-bu\"></td></tr>";
    }

    function backups(list) {
      if (!list || !list.length) return "<span class=\"gp-mut\">None close</span>";
      return list.map(function (b) {
        return pname(b.key) + " " + esc(model.pos[b.key] || "") + " " + money(b.shouldSell);
      }).join(", ");
    }

    // A target, before or during the draft (with .changed, .was from update()).
    function targetRow(spot) {
      var changed = spot.changed && spot.was;
      var kd = spot.slot === "K" || spot.slot === "DST";
      var name = spot.key ? playerLabel(spot.key) : "<em>Open</em>";
      return "<tr" + (changed ? " class=\"gp-changed\"" : "") + "><td><em>" + esc(spot.slot) + "</em></td>" +
        "<td>" + name + (changed ? wasHtml(spot.was) : "") + "</td>" +
        "<td class=\"r\">" + (kd ? "<em>$1</em>" : money(spot.shouldSell)) + "</td>" +
        "<td class=\"r\"><b>" + (kd ? "<em>$1</em>" : money(spot.bidTo)) + "</b></td>" +
        "<td class=\"gp-bu\">" + backups(spot.backups) + "</td></tr>";
    }

    function spotRow(spot) {
      if (spot.status === "own") return ownRow(spot);
      if (spot.status === "open" && !spot.changed) return openRow(spot);
      return targetRow(spot);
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
          "<small>" + reasonsText(x.reasons, d) + "</small>" +
          "</div>";
      });
      h += "<p class=\"gp-pos-note\">Recommended now is what to spend from here. Shift compares it with what the first plan had left for that position.</p>";
      h += "</div>";
      return h;
    }

    // Escaped here, once: pname() escapes, and the rest is our words and numbers.
    function reasonsText(reasons, shift) {
      var parts = [];
      if (reasons.lost.length) {
        var lnames = reasons.lost.slice(0, 2).map(function (x) {
          return pname(x.key) + " ($" + x.price + ")";
        });
        parts.push(lnames.join(", ") +
          (reasons.lost.length > 2 ? " and " + (reasons.lost.length - 2) + " more" : "") +
          " went to rivals.");
      }
      if (reasons.bought.length) {
        var bnames = reasons.bought.slice(0, 2).map(function (x) {
          return pname(x.key) + " for $" + x.price;
        });
        parts.push("You bought " + bnames.join(" and ") +
          (reasons.bought.length > 2 ? " and " + (reasons.bought.length - 2) + " more" : "") +
          ", not in the plan.");
      }
      if (reasons.rivals.sales > 0 && reasons.rivals.perSale !== 0) {
        var diff = reasons.rivals.perSale;
        parts.push("Rivals paid about $" + Math.abs(diff) +
          (diff > 0 ? " more" : " less") + (reasons.rivals.sales === 1
            ? " than expected on 1 sale." : " a sale than expected, on " + reasons.rivals.sales + " sales."));
      }
      if (parts.length) return parts.join(" ");
      if (shift > 0) return "More of your money goes here now.";
      if (shift < 0) return "Less of your money goes here now.";
      return "No change.";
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
        "<small>" + newTag + players.join(", ") + more + "</small></div>";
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
        case "replaces":      return "Takes over for " + ((model.players[r.key] || {}).name || r.key) + ", who went to a rival ($" + r.price + ")";
        case "limit_rose":    return "Your limit rose from $" + r.from + " to $" + r.to;
        case "fits_money":    return "Fits the money you have left";
        case "no_spot":       return "You have no spot left at this position";
        case "starters_set":  return "Your starters are set, so your limit fell from $" + r.from + " to $" + r.to;
        case "past_limit":    return "Should sell past your limit";
        case "price_rose":    return "Expected price rose from $" + r.from + " to $" + r.to;
        case "money_elsewhere": return "The money now does more elsewhere";
        default:              return r.code || "";
      }
    }

    function groupsHtml(goAfter, backOff, added, dropped, hasSales) {
      var gA = (goAfter || []).slice(0, 4);
      var gB = (backOff || []).slice(0, 4);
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

    return { spotRow: spotRow,
      oneDollarHtml: oneDollarHtml, positionsHtml: positionsHtml,
      groupsHtml: groupsHtml };
  }

  // Built at each draw: draft-card.js, which makes the (i) buttons, loads later.
  function tableHead(col) {
    return "<thead><tr><th>Slot</th><th>" + col + "</th><th class=\"r\">Should sell " + iBtn("clr") +
      "</th><th class=\"r\">Bid to " + iBtn("buy") + "</th><th class=\"gp-bu\">Backups</th></tr></thead>";
  }

  function create(host) {
    var app = host.app;
    var C = root.DraftCore, GP = root.DraftGamePlan;
    var mine = {}; // this page's copy, for a browser with no storage too

    function tendOpts(heat) {
      return heat && T ? { tendencyFor: function (k) { return T.hookFor(heat, k); } } : {};
    }

    function salesOf(state) { return state.picks.filter(function (p) { return !C.isKeeper(p); }); }

    // Which draft is on the page is draft-leagues.js's to say (current()): its
    // league id once it is saved, and before that the link it was loaded from.
    // Settings never say it: two leagues can have the same ones.
    //
    // mine[draft.key], one for each draft opened on this page:
    //   key    its record in storage      plan   the first plan, or null
    //   team   who the plan was made for  links  the draft's saved links, newest first
    //   ready  seen here with nothing sold, so the plan can still be made
    function draft() { return (host.draft && host.draft()) || { key: "page" }; }
    function planFor(state) { return JSON.stringify([state.me, state.league.slots]); }
    function saleId(p) { return p.slice(0, 3).join("|"); }

    // A link token as a short number (cyrb53), or null. Takes a whole link too.
    function linkId(text) {
      var m = /([A-Za-z0-9_-]{8,})(?:\+|%2B|%20| )([A-Za-z0-9_-]{2})/i.exec(String(text || ""));
      if (!m) return null;
      var s = m[1] + m[2], a = 0xdeadbeef, b = 0x41c6ce57;
      for (var i = 0; i < s.length; i += 1) {
        a = Math.imul(a ^ s.charCodeAt(i), 2654435761);
        b = Math.imul(b ^ s.charCodeAt(i), 1597334677);
      }
      a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
      b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
      return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
    }

    function saved() {
      try {
        var list = JSON.parse(root.localStorage.getItem(STORE_KEY));
        return Array.isArray(list) ? list.filter(function (x) { return x && x.key && x.plan && Array.isArray(x.links) && Array.isArray(x.start); }) : [];
      } catch (e) { return []; }
    }
    function save(list) { try { root.localStorage.setItem(STORE_KEY, JSON.stringify(list)); } catch (e) { /* no storage, or full: this page still has it */ } }

    // The plan as it was before any sale: keepers in, and the room heat from
    // past auctions alone (app.heat moves with this draft's sales).
    function build() {
      var state = app.state, model = app.model;
      var before = Object.assign({}, state, { picks: state.picks.filter(C.isKeeper) });
      var heat = T && before.tend && before.tend.length ? T.heat(before, model, C) : null;
      return GP.first(before, model, tendOpts(heat));
    }

    // The plan held for a draft that was loaded with sales in it.
    function find(d, sales) {
      var link = linkId(d.token), list = saved(), from = mine[d.copyOf];
      function own(x) { return { key: x.key, plan: x.plan, team: x.team, links: x.links }; }
      function copy(x) { return { key: d.key, plan: x.plan, team: x.team, links: [] }; }
      if (from && from.plan) return copy(from);
      var hits = list.filter(function (x) { return link && x.links.indexOf(link) !== -1; });
      var hit = hits.filter(function (x) { return d.id && x.id === d.id; })[0] || hits.filter(function (x) { return !x.id; })[0];
      if (hit) return own(hit);
      if (hits.length && !d.id) return copy(hits[0]); // a league's link opened as a draft of its own
      // The league moved on elsewhere. With none of the sales in common it was
      // reset there, and this plan is the earlier draft's.
      hit = list.filter(function (x) { return d.id && x.id === d.id && sales.some(function (p) { return x.start.indexOf(saleId(p)) !== -1; }); })[0];
      return hit ? own(hit) : { key: d.key, plan: null, links: [] };
    }

    // Called after every change. Until the first sale the plan follows today's
    // settings, prices and keepers. The first sale holds it, through reloads,
    // new prices and undo, until no sale is left.
    function keep() {
      var state = app.state;
      if (!state || !app.model || state.snake) return;
      var d = draft(), held = mine[d.key], sales = salesOf(state);
      if (!sales.length) {
        mine[d.key] = { key: held ? held.key : d.key, plan: null, links: [], ready: !GP.unavailable(state, app.model) };
        return;
      }
      if (!held) held = mine[d.key] = find(d, sales);
      if (held.ready) {
        var plan = build();
        held.ready = false;
        if (plan.available) { held.plan = plan; held.team = planFor(state); }
      }
    }

    // Stored with the draft: when its link is saved (token), and when it becomes
    // a league (no token), so that a reload finds both or neither.
    function stored(token) {
      keep();
      var d = draft(), held = mine[d.key], link = linkId(token);
      if (!held || app.state.snake) return;
      var mark = [link, d.id, !!held.plan].join("|");
      if (mark === held.mark) return;
      held.mark = mark;
      var list = saved(), was = list.filter(function (x) { return x.key === held.key; })[0];
      var rest = list.filter(function (x) { return x !== was; });
      if (!held.plan) { if (was) save(rest); return; }
      held.links = (link ? [link] : []).concat(held.links, was ? was.links : [])
        .filter(function (x, i, all) { return all.indexOf(x) === i; }).slice(0, LINKS_MAX);
      if (!d.id && !held.links.length) return; // nothing to find it by
      // An older draft of this league keeps its plan, by its links only.
      rest = rest.map(function (x) { return d.id && x.id === d.id ? Object.assign({}, x, { id: null }) : x; });
      save([{ key: held.key, id: d.id || null, links: held.links, start: salesOf(app.state).slice(0, 5).map(saleId), team: held.team, plan: held.plan }]
        .concat(rest).slice(0, HELD_MAX));
    }

    function html() {
      var state = app.state, model = app.model;
      if (!state || !model || !C || !GP) return "<p>Loading\u2026</p>";
      if (state.snake) return "";

      var why = GP.unavailable(state, model);
      if (why) {
        return "<main class=\"gp-wrap\"><div class=\"card\"><p class=\"gp-unavail\">" + unavailMsg(why) + "</p></div></main>";
      }

      keep();
      var hasSales = salesOf(state).length > 0, held = mine[draft().key];
      // With no first plan there is nothing to compare with: only the plan now.
      var late = hasSales && (!held.plan ? "There is no first plan to compare with: this draft was already under way when its plan started here."
        : held.team !== planFor(state) ? "The first plan was made for a different team or lineup, so it is not compared here." : "");
      var first = !hasSales ? build() : late ? GP.plan(state, model, tendOpts(app.heat)) : held.plan;
      if (!first.available) {
        return "<main class=\"gp-wrap\"><div class=\"card\"><p class=\"gp-unavail\">" + unavailMsg(first.reason) + "</p></div></main>";
      }

      var B = makeBuilder(model, state.league);

      var h = "<main class=\"gp-wrap\">";

      if (!hasSales) {
        // ---- Before the draft ----
        var spots = first.spots;
        var spend = first.spend;
        var summaryParts = [];
        if (spend.starters.n) summaryParts.push(money(spend.starters.cost) + " on " + spend.starters.n + (spend.starters.n === 1 ? " starter" : " starters"));
        if (spend.bench.n) summaryParts.push(money(spend.bench.cost) + " on " + spend.bench.n + " bench " + (spend.bench.n === 1 ? "spot" : "spots"));
        if (spend.kd.n) summaryParts.push(money(spend.kd.cost) + " on kicker and defense");
        var open = spots.filter(function (x) { return x.status !== "own"; }).length;
        var lead = open === spots.length ? "All " + open + " spots" : open === 1 ? "The other spot" : "The other " + open + " spots";
        var summary = summaryParts.length ? lead + " for about " + money(spend.total) + ": " + summaryParts.join(", ") + ". Every target is someone we expect to sell at or under our limit." : "";

        h += "<div class=\"card stack\">";
        h += "<h3>Who we expect to get</h3>";
        if (summary) h += "<p class=\"note\">" + summary + "</p>";
        h += "<div class=\"tw\"><table>" + tableHead("Target") + "<tbody>";
        spots.forEach(function (spot) { h += B.spotRow(spot); });
        h += "</tbody></table></div>";
        h += "</div>";
        h += B.oneDollarHtml(first.oneDollar);

      } else {
        // ---- During the draft ----
        var view = GP.update(first, state, model, tendOpts(app.heat));
        if (!view.available) {
          h += "<div class=\"card\"><p class=\"gp-unavail\">" + unavailMsg(view.reason) + "</p></div>";
          h += "</main>";
          return h;
        }

        var now = view.now;
        var nc = view.changed;
        var openCount = now.spots.filter(function (s) { return s.status !== "own"; }).length;
        var summaryMsg = late || nc + " of " + view.spots.length + " spots " + (nc === 1 ? "has" : "have") + " changed since the first plan.";
        if (openCount > 0) {
          summaryMsg += " You have " + money(now.left) + " left for " + openCount + " open " + (openCount === 1 ? "spot." : "spots.");
        }

        h += "<div class=\"card stack\">";
        h += "<div class=\"gp-plan-hdr\"><h3>Your plan now</h3></div>";
        h += "<p class=\"note\">" + summaryMsg + "</p>";
        h += "<div class=\"tw\"><table>" + tableHead("Now") + "<tbody>";
        view.spots.forEach(function (spot) { h += B.spotRow(spot); });
        h += "</tbody></table></div>";
        h += "</div>";

        h += B.oneDollarHtml(now.oneDollar);

        // How the plan is changing + groups
        if (!late) {
          h += "<div class=\"card stack\">";
          h += "<h3>How the plan is changing</h3>";
          h += B.positionsHtml(view.positions);
          h += "</div>";
        }

        h += B.groupsHtml(view.goAfter, view.backOff, view.added, view.dropped, !late);
      }

      h += "</main>";
      return h;
    }

    return { html: html, keep: keep, stored: stored };
  }

  var DraftGameplanScreen = { create: create };
  root.DraftGameplanScreen = DraftGameplanScreen;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftGameplanScreen;
})(typeof globalThis !== "undefined" ? globalThis : this);
