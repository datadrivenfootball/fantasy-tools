// DDF draft tool: the auction's Rosters and My roster screens (JEG-2291 part 3,
// JEG-2289). Every number comes from the draft state, DraftCore.derive and the
// board's max bids. A snake draft keeps its own My roster and never comes here.
// Loaded before draft-app.js, which calls create() with its own helpers.
(function (root) {
  "use strict";

  var SHORT = { SUPERFLEX: "S-FLEX", OVER: "Extra" };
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

  // host: {app, esc, player, render}
  function create(host) {
    var C = root.DraftCore, Dr = root.DraftDrafted, i = root.DraftCard.iBtn, doc = root.document;
    var app = host.app, esc = host.esc;
    var sort = { by: "ours", dir: -1 }; // how the table is read, not a fact about one league, so it stays

    // One row per team. The table, the totals under each roster and My roster
    // all print these numbers, so they cannot disagree.
    function measure() {
      var state = app.state, derived = app.calc.derived, prices = app.model.prices;
      var size = sum(C.SLOT_KEYS, function (k) { return state.league.slots[k]; });
      return derived.teams.map(function (t, at) {
        var list = C.rosterSummary(Object.assign({}, state, { me: at }), app.model, derived), bench = {}, byPos = {};
        list.slots.forEach(function (s) {
          if (!s.key) return;
          s.ours = Dr.gap(prices.ours && prices.ours[s.key], s.price);
          s.cons = Dr.gap(prices.market && prices.market[s.key], s.price);
          byPos[s.pos] = (byPos[s.pos] || 0) + s.price;
          if (s.slot === "BN") bench[s.pos] = (bench[s.pos] || 0) + 1;
        });
        // Kickers and defenses are never what a team is short of.
        var starters = C.STARTER_SLOTS.filter(function (k) { return k !== "K" && k !== "DST"; });
        var got = list.slots.filter(function (s) { return s.key; }), openAll = sum(C.SLOT_KEYS, function (k) { return t.open[k]; });
        var ours = Dr.total(got.map(function (s) { return s.ours; })), cons = Dr.total(got.map(function (s) { return s.cons; }));
        return { at: at, mine: at === state.me, name: at === state.me ? "You" : t.name, list: list, byPos: byPos,
          filled: size - openAll, size: size, left: t.budgetLeft, bid: Math.max(0, app.calc.board.maxBids[at]), spent: t.spent,
          open: sum(starters, function (k) { return t.open[k]; }), openText: counts(starters, t.open), openAll: openAll,
          bench: sum(Object.keys(bench), function (k) { return bench[k]; }), benchText: counts(C.STARTER_SLOTS, bench),
          ours: ours.sum, cons: cons.sum, out: Dr.leftOut(ours.missing, cons.missing) };
      });
    }
    function inOrder(teams) {
      return teams.slice().sort(function (a, b) {
        // A team with no total goes last, whichever way the column runs.
        return b.mine - a.mine || (a[sort.by] === null) - (b[sort.by] === null) || (sort.by === "name" ? a.name.localeCompare(b.name) : a[sort.by] - b[sort.by]) * sort.dir ||
          b.ours - a.ours || a.name.localeCompare(b.name) || a.at - b.at;
      });
    }

    function money(n) { return (n < 0 ? "\u2212$" : "$") + Math.abs(n); }
    function gained(n) { return (n < 0 ? "\u2212$" : "+$") + Math.abs(n); }

    // ---- Rosters
    // [measure, name, short name on a phone, explainer]
    var COLUMNS = [["name", "Team", "Team", null], ["filled", "Filled", "Filled", "r-filled"], ["left", "Left", "Left", "r-left"], ["bid", "Can bid", "Can bid", "r-bid"],
      ["open", "Starters still open", "Open", "r-open"], ["bench", "Bench", "Bench", "r-bench"],
      ["ours", "Value gained, ours", "Ours", "r-ours"], ["cons", "Value gained, consensus", "Cons.", "r-cons"]];

    function headHtml(c) {
      var on = sort.by === c[0];
      return '<span role="columnheader" class="c-' + c[0] + '" aria-sort="' + (!on ? "none" : sort.dir > 0 ? "ascending" : "descending") + '">' + (c[3] ? i(c[3]) : "") +
        '<button type="button" class="so' + (on ? " on" : "") + '" id="sort-' + c[0] + '" data-sort="' + c[0] + '" aria-label="' + c[1] + '"><span class="long">' + c[1] + '</span><span class="short">' + c[2] + "</span>" +
        '<span class="ar" aria-hidden="true">' + (on ? (sort.dir > 0 ? "\u25b2" : "\u25bc") : "") + "</span></button></span>";
    }
    function barHtml(key, n, most) {
      var w = (Math.abs(n) / most * 100).toFixed(1) + "%";
      return '<span role="cell" class="c-' + key + ' dv"><span class="dn-side" aria-hidden="true">' + (n < 0 ? '<span style="width:' + w + '"></span>' : "") + '</span><span class="up-side" aria-hidden="true">' +
        (n > 0 ? '<span style="width:' + w + '"></span>' : "") + "</span>" + Dr.gapHtml(n) + "</span>";
    }
    function rowHtml(t, most) {
      return '<div role="row" class="rt' + (t.mine ? " me" : "") + '" data-team="' + t.at + '"><span role="rowheader" class="c-name" title="' + esc(t.name) + '">' + esc(t.name) + "</span>" +
        '<span role="cell" class="c-filled">' + t.filled + " of " + t.size + '</span><span role="cell" class="c-left">' + money(t.left) + '</span><span role="cell" class="c-bid">' + money(t.bid) + "</span>" +
        '<span role="cell" class="c-open">' + (t.openText || "Set") + '</span><span role="cell" class="c-bench">' + (t.benchText ? '<span class="short">Bench: </span>' + t.benchText : '<span class="long">\u2013</span>') + "</span>" +
        barHtml("ours", t.ours, most) + barHtml("cons", t.cons, most) + "</div>";
    }
    // "Josh Allen" -> "J. Allen"; the full name is in the title and for screen readers.
    function shortName(s) { return s.pos === "DST" ? s.name : s.name.replace(/^(\S)\S*\s+/, "$1. "); }
    function slotHtml(s) {
      var h = '<div class="sl" data-slot="' + s.slot + '"' + (s.key ? ' data-key="' + esc(s.key) + '"' : "") + '><span class="s">' + slotName(s.slot) + "</span>";
      if (!s.key) return h + '<span class="s">open</span></div>';
      var team = host.player(s.key).team;
      return h + '<span class="who" title="' + esc(s.name) + '"><span class="sr">' + esc(s.name) + '</span><span class="nm" aria-hidden="true">' + esc(shortName(s)) + "</span>" + (team ? '<span class="s">' + esc(team) + "</span>" : "") + "</span>" +
        "<span>" + money(s.price) + "</span><span>" + Dr.gapHtml(s.ours) + "</span><span>" + Dr.gapHtml(s.cons) + "</span></div>";
    }
    function cardHtml(t) {
      var spent = ["QB", "RB", "WR", "TE", "K", "DST"].filter(function (p) { return p in t.byPos; }).map(function (p) { return p + " $" + t.byPos[p]; }).join(" \u00b7 ");
      // Open bench spots are in "3 of 15"; a row for each would only say "open" again.
      return '<section class="card' + (t.mine ? " me" : "") + '" data-roster="' + t.at + '" aria-label="' + esc(t.name) + '"><h3>' + esc(t.name) + '</h3><p class="s">' + (spent || "No players yet") + "</p>" +
        '<div class="sl hh"><span></span><span></span><span>Paid</span><span>Ours</span><span>Cons.</span></div>' +
        t.list.slots.filter(function (s) { return s.key || s.slot !== "BN"; }).map(slotHtml).join("") +
        '<div class="tb"><div class="sl"><b>Total</b><span class="t-filled">' + t.filled + " of " + t.size + "</span><span>" + money(t.spent) + '</span><span class="t-ours">' + Dr.gapHtml(t.ours) + '</span><span class="t-cons">' + Dr.gapHtml(t.cons) + "</span></div>" +
        '<dl><dt>Left</dt><dd class="t-left">' + money(t.left) + '</dd><dt>Can bid</dt><dd class="t-bid">' + money(t.bid) + "</dd></dl>" +
        '<p class="s">' + (t.openText ? 'Still open: <span class="t-open">' + t.openText + "</span>" : "Starters are set") + "</p>" +
        (t.benchText ? '<p class="s">Bench: <span class="t-bench">' + t.benchText + "</span></p>" : "") + (t.out ? '<p class="s t-out">' + t.out + "</p>" : "") + "</div></section>";
    }
    function html() {
      var teams = measure(), order = inOrder(teams), me = teams[app.state.me];
      var most = Math.max.apply(null, teams.map(function (t) { return Math.max(1, Math.abs(t.ours), Math.abs(t.cons)); }));
      var rank = function (key, by) {
        return me[key] === null ? "have no rank " + by + " yet" : "rank " + ordinal(teams.filter(function (t) { return t[key] !== null && t[key] > me[key]; }).length + 1) + " " + by + " (" + gained(me[key]) + ")";
      };
      var ours = rank("ours", "by our prices"), cons = rank("cons", "by consensus");
      if (me.ours !== null && me.cons !== null) cons = cons.replace("rank ", "");
      return '<div id="rosters"><button type="button" class="what-all" data-info="r-filled|r-left|r-bid|r-open|r-bench|r-ours|r-cons" aria-expanded="false"><span class="i" aria-hidden="true">i</span> What these numbers mean</button>' +
        '<p class="say">' + (app.state.picks.length ? "You " + ours + " and " + cons + "." : "No sales yet. Every team starts even.") + "</p>" +
        '<div class="card teams" role="table" aria-label="All teams"><div role="row" class="rt hh">' + COLUMNS.map(headHtml).join("") + "</div>" + order.map(function (t) { return rowHtml(t, most); }).join("") + "</div>" +
        '<div class="rs">' + order.map(cardHtml).join("") + "</div></div>";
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
      var t = measure()[app.state.me], l = t.list, share = l.starterShare;
      var ddf = function (name, id, n) { return '<div class="kpi"><span>' + name + '</span><b class="big" id="' + id + '">' + n.toFixed(1) + "<small>\u202fDD</small></b></div>"; };
      return '<div id="mine"><button type="button" class="what-all" data-info="paid|vs-ours|vs-cons" aria-expanded="false"><span class="i" aria-hidden="true">i</span> What these numbers mean</button><div class="card"><h3>Starters and bench <span class="s">' + esc(app.state.league.teams[t.at].name) + "</span></h3>" +
        '<div class="mr hh"><span></span><span></span><span>Paid ' + i("paid") + "</span><span>Ours " + i("vs-ours") + "</span><span>Cons. " + i("vs-cons") + '</span></div><div id="r-slots">' + l.slots.map(mineRow).join("") + "</div></div>" +
        '<div class="side-cards"><div class="card"><h3>Money</h3><dl class="kv" id="r-money">' + pair("Left", money(t.left), "r-left", "r-left") + pair("Most you can bid", money(t.bid), "r-max", "r-bid") +
        pair("Open spots", t.openAll, "r-spots") + pair("Starters still open", t.openText || "None", "r-open", "r-open") + pair("Average per open spot", t.openAll ? money(Math.round(t.left / t.openAll)) : "\u2013", "r-average") +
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
