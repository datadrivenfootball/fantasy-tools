// DDF draft tool: Rosters, for auctions and snake drafts, and the auction's My
// roster (JEG-2291 part 3, JEG-2289). Every number comes from the draft state,
// DraftCore.derive, the board's max bids and DraftCore.snakeSeats. A player costs
// a price in an auction and a pick in a snake draft: auction() and snake() below
// are all that differs. A snake draft keeps its own My roster (draft-app.js).
// Loaded before draft-app.js, which calls create() with its own helpers.
(function (root) {
  "use strict";

  var SHORT = { RBWR: "RB/WR", WRTE: "WR/TE", SUPERFLEX: "S-FLEX", OVER: "Extra" };
  function slotName(slot) { return SHORT[slot] || slot; }
  function sum(list, f) { return list.reduce(function (n, x) { return n + f(x); }, 0); }
  function ordinal(n) {
    var tens = n % 100, ones = n % 10;
    return n + (tens > 10 && tens < 14 ? "th" : ones === 1 ? "st" : ones === 2 ? "nd" : ones === 3 ? "rd" : "th");
  }
  // {RB: 2, WR: 1} -> "RB ×2, WR", in the order of keys.
  function counts(keys, n) {
    return keys.filter(function (k) { return n[k] > 0; }).map(function (k) { return slotName(k) + (n[k] > 1 ? " \u00d7" + n[k] : ""); }).join(", ");
  }

  var SKILL = { QB: 1, RB: 1, WR: 1, TE: 1 };
  function known(v) { return v != null && isFinite(v); }
  // Snake: what each pick is worth, first to last: the values of one list, best
  // first. Pick 12 is worth the 12th most valuable player on it.
  function pickWorth(values) {
    return Object.keys(values || {}).map(function (k) { return values[k]; }).filter(known).sort(function (a, b) { return b - a; });
  }

  // Our values for a snake draft. A skill player with a DDF Value too low for a
  // price is known to be worth $0; one with no DDF Value at all stays unknown.
  function ourValues(model) {
    var out = Object.assign({}, model.prices.ours), values = model.values || {};
    Object.keys(values).forEach(function (k) { if (!known(out[k]) && known(values[k]) && SKILL[model.pos[k]]) out[k] = 0; });
    return out;
  }

  // host: {app, esc, player, render, pickLabel(pick number), clash(): the snake picks do not match the order}
  function create(host) {
    var C = root.DraftCore, Dr = root.DraftDrafted, i = root.DraftCard.iBtn, doc = root.document;
    var app = host.app, esc = host.esc;
    var sort = { by: "ours", dir: -1 }; // how the table is read, not a fact about one league, so it stays

    // ---- what a player costs. gain(key, price, list) -> his value on that list
    // ("ours" or "market") minus his cost, whole numbers, or null when either is unknown.
    function auction() {
      return { cls: "", columns: ["name", "filled", "left", "bid", "open", "bench", "ours", "cons"], cost: "Paid",
        none: "No sales yet. Every team starts even.", ourList: "by our prices", gained: gained,
        gain: function (key, price, list) { return Dr.gap(app.model.prices[list] && app.model.prices[list][key], price); },
        said: function (s) { return money(s.price); }, spent: function (t) { return money(t.spent); },
        byPos: function (p, t) { return p + " $" + t.byPos[p]; }, leftOut: Dr.leftOut,
        facts: function (t) { return '<dt>Left</dt><dd class="t-left">' + money(t.left) + '</dd><dt>Can bid</dt><dd class="t-bid">' + money(t.bid) + "</dd>"; } };
    }
    function snake() {
      var no = app.seats.no, lists = { ours: ourValues(app.model), market: app.model.prices.market || {} }, worth = { ours: pickWorth(lists.ours), market: pickWorth(lists.market) };
      return { ours: lists.ours, cls: ' class="snake"', columns: ["name", "filled", "open", "bench", "value", "ours", "cons"], cost: "Pick",
        none: "No picks yet. Every team starts even.", ourList: "by our values", gained: function (n) { return (n < 0 ? "\u2212" : n > 0 ? "+" : "") + Math.abs(n); },
        warn: host.clash() ? '<p class="warn">The picks do not match the draft order, so value gained may be wrong. The Board says which pick to fix.</p>' : "",
        gain: function (key, price, list) {
          var value = lists[list][key], pick = worth[list][no[key] - 1];
          return !known(value) || pick === undefined ? null : Math.round(value - pick);
        },
        said: function (s) { return no[s.key] ? host.pickLabel(no[s.key]) : "\u2013"; }, spent: function () { return ""; },
        byPos: function (p, t) { return t.nPos[p] + " " + p; },
        leftOut: function (ours, cons) {
          var parts = [];
          if (ours) parts.push(ours + " by our values");
          if (cons) parts.push(cons + " by consensus");
          return parts.length ? "Not counted in value gained: " + parts.join(", ") : "";
        },
        facts: function (t) { return '<dt>Total value</dt><dd class="t-value">' + money(t.value) + "</dd>"; } };
    }
    function kind() { return app.state.snake ? snake() : auction(); }

    // One row per team. The table, the totals under each roster and My roster
    // all print these numbers, so they cannot disagree.
    function measure(d) {
      var state = app.state, derived = app.calc.derived;
      var size = sum(C.SLOT_KEYS, function (k) { return state.league.slots[k] || 0; });
      return derived.teams.map(function (t, at) {
        var list = C.rosterSummary(Object.assign({}, state, { me: at }), app.model, derived), bench = {}, byPos = {}, nPos = {};
        // A snake pick has no price to sort a position's players by: earliest pick first.
        if (state.snake) list.slots = inPickOrder(list.slots);
        list.slots.forEach(function (s) {
          if (!s.key) return;
          s.ours = d.gain(s.key, s.price, "ours");
          s.cons = d.gain(s.key, s.price, "market");
          byPos[s.pos] = (byPos[s.pos] || 0) + s.price;
          nPos[s.pos] = (nPos[s.pos] || 0) + 1;
          if (s.slot === "BN") bench[s.pos] = (bench[s.pos] || 0) + 1;
        });
        // Kickers and defenses are never what a team is short of.
        var starters = C.STARTER_SLOTS.filter(function (k) { return k !== "K" && k !== "DST"; });
        var got = list.slots.filter(function (s) { return s.key; }), openAll = sum(C.SLOT_KEYS, function (k) { return t.open[k]; });
        var ours = Dr.total(got.map(function (s) { return s.ours; })), cons = Dr.total(got.map(function (s) { return s.cons; }));
        var worth = Dr.total(got.map(function (s) { var v = d.ours && d.ours[s.key]; return known(v) ? v : null; }));
        return { at: at, mine: at === state.me, name: at === state.me ? "You" : t.name, list: list, byPos: byPos, nPos: nPos, value: worth.sum === null ? null : Math.round(worth.sum),
          filled: size - openAll, size: size, left: t.budgetLeft, bid: Math.max(0, app.calc.board.maxBids[at]), spent: t.spent,
          open: sum(starters, function (k) { return t.open[k]; }), openText: counts(starters, t.open), openAll: openAll,
          bench: sum(Object.keys(bench), function (k) { return bench[k]; }), benchText: counts(C.STARTER_SLOTS, bench),
          ours: ours.sum, cons: cons.sum, out: d.leftOut(ours.missing, cons.missing) };
      });
    }
    function inPickOrder(slots) {
      var group = C.SLOT_KEYS.concat(["OVER"]), no = app.seats.no;
      var last = function (s) { return !s.key ? Infinity : no[s.key] || 1e6; }; // a keeper with no pick, then the open spots
      return slots.slice().sort(function (a, b) { return group.indexOf(a.slot) - group.indexOf(b.slot) || (last(a) === last(b) ? 0 : last(a) - last(b)); });
    }
    function inOrder(teams) {
      return teams.slice().sort(function (a, b) {
        // A team with no total goes last, whichever way the column runs.
        return b.mine - a.mine || (a[sort.by] === null) - (b[sort.by] === null) || (sort.by === "name" ? a.name.localeCompare(b.name) : a[sort.by] - b[sort.by]) * sort.dir ||
          b.ours - a.ours || a.name.localeCompare(b.name) || a.at - b.at;
      });
    }

    function money(n) { return n === null ? "\u2013" : (n < 0 ? "\u2212$" : "$") + Math.abs(n); }
    function gained(n) { return Math.round(n) === 0 ? "even" : (n < 0 ? "\u2212$" : "+$") + Math.abs(Math.round(n)); }

    // ---- Rosters
    // measure: [name, short name on a phone, explainer]
    var COLUMNS = { name: ["Team", "Team", null], filled: ["Filled", "Filled", "r-filled"], left: ["Left", "Left", "r-left"], bid: ["Can bid", "Can bid", "r-bid"],
      open: ["Starters still open", "Open", "r-open"], bench: ["Bench", "Bench", "r-bench"], value: ["Total value", "Value", "s-value"],
      ours: ["Value gained, ours", "Ours", "r-ours"], cons: ["Value gained, consensus", "Cons.", "r-cons"] };
    // An explainer of the same name for a snake draft, where the auction's talks about money.
    var SNAKE_INFO = { "r-ours": "s-ours", "r-cons": "s-cons" };
    function info(key) { var at = COLUMNS[key][2]; return app.state.snake && SNAKE_INFO[at] || at; }

    function headHtml(key) {
      var on = sort.by === key, c = COLUMNS[key];
      return '<span role="columnheader" class="c-' + key + '" aria-sort="' + (!on ? "none" : sort.dir > 0 ? "ascending" : "descending") + '">' + (info(key) ? i(info(key)) : "") +
        '<button type="button" class="so' + (on ? " on" : "") + '" id="sort-' + key + '" data-sort="' + key + '" aria-label="' + c[0] + '"><span class="long">' + c[0] + '</span><span class="short">' + c[1] + "</span>" +
        '<span class="ar" aria-hidden="true">' + (on ? (sort.dir > 0 ? "\u25b2" : "\u25bc") : "") + "</span></button></span>";
    }
    function barHtml(key, n, most) {
      var w = (Math.abs(n) / most * 100).toFixed(1) + "%";
      return '<span role="cell" class="c-' + key + ' dv"><span class="dn-side" aria-hidden="true">' + (n < 0 ? '<span style="width:' + w + '"></span>' : "") + '</span><span class="up-side" aria-hidden="true">' +
        (n > 0 ? '<span style="width:' + w + '"></span>' : "") + "</span>" + Dr.gapHtml(n) + "</span>";
    }
    var CELLS = {
      name: function (t) { return '<span role="rowheader" class="c-name" title="' + esc(t.name) + '">' + esc(t.name) + "</span>"; },
      filled: function (t) { return '<span role="cell" class="c-filled">' + t.filled + " of " + t.size + "</span>"; },
      left: function (t) { return '<span role="cell" class="c-left">' + money(t.left) + "</span>"; },
      bid: function (t) { return '<span role="cell" class="c-bid">' + money(t.bid) + "</span>"; },
      open: function (t) { return '<span role="cell" class="c-open">' + (t.openText || "Set") + "</span>"; },
      bench: function (t) { return '<span role="cell" class="c-bench">' + (t.benchText ? '<span class="short">Bench: </span>' + t.benchText : '<span class="long">\u2013</span>') + "</span>"; },
      value: function (t) { return '<span role="cell" class="c-value">' + money(t.value) + "</span>"; },
      ours: function (t, most) { return barHtml("ours", t.ours, most); },
      cons: function (t, most) { return barHtml("cons", t.cons, most); }
    };
    function rowHtml(t, most, d) {
      return '<div role="row" class="rt' + (t.mine ? " me" : "") + '" data-team="' + t.at + '">' + d.columns.map(function (key) { return CELLS[key](t, most); }).join("") + "</div>";
    }
    // "Josh Allen" -> "J. Allen"; the full name is in the title and for screen readers.
    function shortName(s) { return s.pos === "DST" ? s.name : s.name.replace(/^(\S)\S*\s+/, "$1. "); }
    function slotHtml(s, d) {
      var h = '<div class="sl" data-slot="' + s.slot + '"' + (s.key ? ' data-key="' + esc(s.key) + '"' : "") + '><span class="s">' + slotName(s.slot) + "</span>";
      if (!s.key) return h + '<span class="s">open</span></div>';
      var team = host.player(s.key).team;
      return h + '<span class="who" title="' + esc(s.name) + '"><span class="sr">' + esc(s.name) + '</span><span class="nm" aria-hidden="true">' + esc(shortName(s)) + "</span>" + (team ? '<span class="s">' + esc(team) + "</span>" : "") + "</span>" +
        "<span>" + d.said(s) + "</span><span>" + Dr.gapHtml(s.ours) + "</span><span>" + Dr.gapHtml(s.cons) + "</span>" +
        (app.state.snake && kept(s.key) ? '<span class="s kept">Keeper</span>' : "") + "</div>";
    }
    function kept(key) { return app.state.picks.some(function (p) { return p[0] === key && C.isKeeper(p); }); }
    function cardHtml(t, d) {
      var players = ["QB", "RB", "WR", "TE", "K", "DST"].filter(function (p) { return p in t.byPos; }).map(function (p) { return d.byPos(p, t); }).join(" \u00b7 ");
      // Open bench spots are in "3 of 15"; a row for each would only say "open" again.
      return '<section class="card' + (t.mine ? " me" : "") + '" data-roster="' + t.at + '" aria-label="' + esc(t.name) + '"><h3>' + esc(t.name) + '</h3><p class="s">' + (players || "No players yet") + "</p>" +
        '<div class="sl hh"><span></span><span></span><span>' + d.cost + '</span><span>Ours</span><span>Cons.</span></div>' +
        t.list.slots.filter(function (s) { return s.key || s.slot !== "BN"; }).map(function (s) { return slotHtml(s, d); }).join("") +
        '<div class="tb"><div class="sl"><b>Total</b><span class="t-filled">' + t.filled + " of " + t.size + "</span><span>" + d.spent(t) + '</span><span class="t-ours">' + Dr.gapHtml(t.ours) + '</span><span class="t-cons">' + Dr.gapHtml(t.cons) + "</span></div>" +
        "<dl>" + d.facts(t) + "</dl>" +
        '<p class="s">' + (t.openText ? 'Still open: <span class="t-open">' + t.openText + "</span>" : "Starters are set") + "</p>" +
        (t.benchText ? '<p class="s">Bench: <span class="t-bench">' + t.benchText + "</span></p>" : "") + (t.out ? '<p class="s t-out">' + t.out + "</p>" : "") + "</div></section>";
    }
    function html() {
      var d = kind();
      if (d.columns.indexOf(sort.by) === -1) sort = { by: "ours", dir: -1 }; // sorted by a column the other draft type has
      var teams = measure(d), order = inOrder(teams), me = teams[app.state.me];
      var most = Math.max.apply(null, teams.map(function (t) { return Math.max(1, Math.abs(t.ours), Math.abs(t.cons)); }));
      var rank = function (key, by) {
        return me[key] === null ? "have no rank " + by + " yet" : "rank " + ordinal(teams.filter(function (t) { return t[key] !== null && t[key] > me[key]; }).length + 1) + " " + by + " (" + d.gained(me[key]) + ")";
      };
      var ours = rank("ours", d.ourList), cons = rank("cons", "by consensus");
      if (me.ours !== null && me.cons !== null) cons = cons.replace("rank ", "");
      return '<div id="rosters"' + d.cls + '><button type="button" class="what-all" data-info="' + d.columns.slice(1).map(info).join("|") + '" aria-expanded="false"><span class="i" aria-hidden="true">i</span> What these numbers mean</button>' +
        '<p class="say">' + (app.state.picks.length ? "You " + ours + " and " + cons + "." : d.none) + "</p>" + (d.warn || "") +
        '<div class="card teams" role="table" aria-label="All teams"><div role="row" class="rt hh">' + d.columns.map(headHtml).join("") + "</div>" + order.map(function (t) { return rowHtml(t, most, d); }).join("") + "</div>" +
        '<div class="rs">' + order.map(function (t) { return cardHtml(t, d); }).join("") + "</div></div>";
    }

    // ---- My roster
    function pair(name, value, id, info) { return "<dt>" + name + (info ? " " + i(info) : "") + '</dt><dd id="' + id + '">' + value + "</dd>"; }
    function names(list) { return list.slice(0, -1).join(", ") + " and " + list[list.length - 1]; }
    function mineRow(s) {
      var h = '<div class="mr" data-slot="' + s.slot + '"' + (s.key ? ' data-key="' + esc(s.key) + '"' : "") + '><span class="s">' + slotName(s.slot) + "</span>";
      if (!s.key) return h + '<span class="s">Open</span></div>';
      var facts = [s.pos + (host.player(s.key).team ? " " + host.player(s.key).team : "")];
      if (s.bye) facts.push("bye " + s.bye);
      if (s.value != null) facts.push("DDF " + s.value.toFixed(1) + "\u202fDD");
      return h + "<span><b>" + esc(s.name) + '</b> <span class="s">' + facts.map(function (f) { return "<span>" + esc(f) + "</span>"; }).join(" \u00b7 ") + "</span></span><span>" + money(s.price) + "</span><span>" + Dr.gapHtml(s.ours) + "</span><span>" + Dr.gapHtml(s.cons) + "</span></div>";
    }
    function mineHtml() {
      var t = measure(auction())[app.state.me], l = t.list, share = l.starterShare;
      var ddf = function (name, id, n) { return '<div class="kpi"><span>' + name + '</span><b class="big" id="' + id + '">' + n.toFixed(1) + "<small>\u202fDD</small></b></div>"; };
      return '<div id="mine"><button type="button" class="what-all" data-info="paid|vs-ours|vs-cons" aria-expanded="false"><span class="i" aria-hidden="true">i</span> What these numbers mean</button><div class="card"><h3>Starters and bench <span class="s">' + esc(app.state.league.teams[t.at].name) + "</span></h3>" +
        '<div class="mr hh"><span></span><span></span><span>Paid ' + i("paid") + "</span><span>Ours " + i("vs-ours") + "</span><span>Cons. " + i("vs-cons") + '</span></div><div id="r-slots">' + l.slots.map(mineRow).join("") + "</div></div>" +
        '<div class="side-cards"><div class="card"><h3>Money</h3><dl class="kv" id="r-money">' + pair("Left", money(t.left), "r-left", "r-left") + pair("Most you can bid", money(t.bid), "r-max", "r-bid") +
        pair("Open spots", t.openAll, "r-spots") + pair("Starters still open", t.openText || "None", "r-open", "r-open") + (app.state.league.slots.IR ? pair("IR spots (not drafted)", app.state.league.slots.IR, "r-ir") : "") + pair("Average per open spot", t.openAll ? money(Math.round(t.left / t.openAll)) : "\u2013", "r-average") +
        pair("Spent on starters", money(l.starterDollars) + " of " + money(t.spent), "r-spent") + "</dl></div>" +
        '<div class="card"><h3>Value gained</h3><dl class="kv">' + pair("By our prices", Dr.gapHtml(t.ours), "r-ours", "r-ours") + pair("By consensus", Dr.gapHtml(t.cons), "r-cons", "r-cons") + "</dl>" + (t.out ? '<p class="s" id="r-out">' + t.out + "</p>" : "") + "</div>" +
        '<div class="card"><h3>Bye weeks</h3><div id="r-byes">' + (l.byeCollisions.length ? l.byeCollisions.map(function (c) {
          return '<p data-week="' + c.week + '">Week ' + c.week + ": " + esc(names(c.players)) + (c.players.length > 2 ? " are all off.</p>" : " are both off.</p>");
        }).join("") : "<p>No week has two of your starters off.</p>") + "</div></div>" +
        '<div class="card"><h3>Starter value vs roster value</h3><div class="kpis">' + ddf("DDF Value, starters", "r-starter-value", l.starterValue) + ddf("DDF Value, roster", "r-roster-value", l.rosterValue) +
        '<div class="kpi"><span>Share that starts</span><b class="big" id="r-share">' + (share == null ? "\u2013" : Math.round(share * 100) + "%") + '</b></div></div><p class="s">Value on the bench cannot be started every week.</p></div></div></div>';
    }

    function bind() {
      doc.addEventListener("click", function (e) {
        var b = e.target.closest && e.target.closest("#rosters [data-sort]");
        if (!b) return;
        var by = b.getAttribute("data-sort");
        sort = { by: by, dir: by === sort.by ? -sort.dir : by === "name" ? 1 : -1 };
        host.render();
        doc.getElementById("sort-" + by).focus({ preventScroll: true });
      });
    }

    return { html: html, mineHtml: mineHtml, bind: bind };
  }

  var DraftRosters = { create: create, ordinal: ordinal };
  root.DraftRosters = DraftRosters;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftRosters;
})(typeof globalThis !== "undefined" ? globalThis : this);
