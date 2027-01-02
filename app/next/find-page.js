/* find.html: Trade & Waiver Recommendations on the live engine (JEG-1539, lane "find").
 *
 * Every number on the page is the output of the live modules (DDF.find in find-engine.js runs TradeValueFinder and
 * TradeValueWaivers on engine rows). The league is DDF.league (ddf-league.js). This file is the page: filters, the
 * natural fit / partner neutral / force fit sections, waiver pickups, and the Build a Trade hand-off.
 * Display-only controls (partner, fit, sort, repeat cap, page size, minimum gain) never re-run the search; the
 * valuations, players each side, minimum bench and the league itself do.
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; }); };
  var BUILD = "build.html";
  var SOURCE_WORD = {link: "From your chat", pasted: "Pasted", saved: "Saved league"};
  var FIT_WORD = {natural: "Natural fit", neutral: "Partner neutral", force: "Force fit", unjudged: "Fit not judged"};
  var HEAVY_PARTNERS = 5;
  var S = {pageSize: 10, sig: "", groups: [], partners: [], notes: [], pick: {}, token: 0, pickups: null, running: false, cur: null, jump: null};
  var shown = function (n) { return DDF.find.shown(n); };
  var keyOf = function (r) { return String(r.player_key); };
  var names = function (rows) { return rows.map(function (r) { return r.name; }).join(", "); };

  /* ---------- valuation labels (F08: every basis name follows the selects) ---------- */
  var optText = function (id) { var o = $(id).selectedOptions[0]; return o ? o.text : $(id).value; };
  // JEG-1912: the DD unit is for the two DDF valuations (DDF, DDF (Projection based)), never for a chart or one projection source
  function ddUnit(B) { return /^ddf_value/.test(DDF.find.valuation(B.yv).key) ? " DD" : ""; }
  function basis() { return {you: optText("your-valuation"), them: optText("their-valuation"), yv: $("your-valuation").value, tv: $("their-valuation").value}; }
  /*<private>*/var onBasis = function (b) { return /projections$/.test(b) ? b : b === "Analyst charts" ? "the analyst charts" : b === "Live market (FantasyCalc)" ? "live market (FantasyCalc) value" : b + " value"; };/*</private>*//*<public>var onBasis = function (b) { return /projections$/.test(b) || b === "Market Consensus" ? b : b + " value"; };</public>*/
  function updateBasisText() {
    var B = basis();
    $("natural-def").textContent = "Both sides have a real reason. Yours on " + onBasis(B.you) + ": your starters improve, you fill a position you are short at, or you add bench depth worth at least 1% of your starters once weighted (tagged Bench depth). Theirs on " + onBasis(B.them) + ": their total rises and their starters improve, a position they are short at is filled, or they add bench depth on the same 1% bar (tagged Bench depth for them); their projection-based value falling more than 5% of their starters on projections rules it out. Neither side's best lineup gets weaker, at least 2 public trade charts call it even or better for them, and no starting slot is left empty. An offer a free pickup mostly matches is listed under Partner neutral.";
    $("neutral-def").textContent = "Your team improves on " + onBasis(B.you) + "; their team does not get worse on " + onBasis(B.them) + " beyond the sources' disagreement, but they lack a clear reason or fewer than 2 public charts agree. The Why says which.";
    $("force-def").textContent = "Your team improves on " + onBasis(B.you) + ", but their team loses on " + onBasis(B.them) + ". Shown so you can see them; they are a harder sell.";
    $("fit-note").textContent = "Natural fit: both sides have a real reason (you on " + B.you + ", them on " + (B.them === "Analyst charts" ? "the analyst charts" : B.them) + "): starters improve, a short position is filled, or bench depth worth at least 1% of the starters once weighted (tagged). Their projection-based value may not fall more than 5% of their starters on projections. Neither side's best lineup gets weaker, at least 2 of the public trade charts call it even or better for them, and no starting slot is left empty. Partner neutral: you improve and their side does not get worse beyond the sources' disagreement, but they lack a clear reason, fewer than 2 charts agree, or a free pickup gets most of the gain. Force fits: they lose; listed only when you pick them.";
    $("sort-ddf").textContent = "Biggest " + B.you + " gain";
    $("sort-note").textContent = "Order offers by how much your starters improve, how much theirs improve, or the biggest " + B.you + " gain.";
  }

  /* ---------- filters ---------- */
  var sizes = function () { return [].slice.call(document.querySelectorAll(".size:checked")).map(function (x) { return +x.value; }); };
  var benchInputs = function () { return [].slice.call(document.querySelectorAll(".menu-panel .cluster input[type=number]")).slice(0, 4); };
  function minBench() { var b = benchInputs(), out = {}; ["QB", "RB", "WR", "TE"].forEach(function (p, i) { out[p] = Math.max(0, +b[i].value || 0); }); return out; }
  var repeatCap = function () { return Math.max(1, +$("repeat").value || 20); };
  function constraintsText() {
    var mb = minBench();
    return "Players each side: " + sizes().join(", ") + "; your valuation: " + optText("your-valuation") + "; their valuation: " + optText("their-valuation")/*<private>*/ + ($("their-start-note").hidden ? "" : " (automatic)")/*</private>*/
      + "; partner: " + optText("partner") + "; fit: " + (tradesShown() ? optText("fit") : "trades hidden (Natural fit and Partner-neutral boxes off)") + "; public charts agreeing: " + optText("min-charts") + "; minimum bench QB/RB/WR/TE: " + [mb.QB, mb.RB, mb.WR, mb.TE].join("/") + "; repeat player cap: " + repeatCap() + ".";
  }
  var defaults = {};
  /*<private>*/// JEG-2139: until the reader picks "Their valuation" (S.theirPick), it starts where the week's charts say
  // (DDF.league.theirStart), read again on every run, so it goes back by itself. The page's line says when it moved.
  function setTheirs() {
    var start = DDF.league.theirStart(), note = S.theirPick ? "" : start.note;
    defaults["their-valuation"] = start.token;
    $("their-valuation").value = S.theirPick || start.token;
    $("their-start-note").textContent = note; $("their-start-note").hidden = !note;
  }/*</private>*/
  function updateChips() {
    var lab = {"your-valuation": "You: ", "their-valuation": "Them: ", sort: "Sort: ", fit: "Fit: ", "min-charts": "Charts: ", partner: "Partner: "}, n = 0;
    var chips = Object.keys(defaults).map(function (id) {
      var el = $(id), o = el.selectedOptions[0], nd = el.value !== defaults[id];
      if (nd) n++;
      return '<button type="button" class="fchip' + (nd ? " nd" : "") + '">' + esc((lab[id] || "") + (o ? o.text : "")) + "</button>";
    });
    var sz = [].slice.call(document.querySelectorAll(".size")), on = sz.filter(function (x) { return x.checked; });
    var szNd = on.map(function (x) { return x.value; }).join(",") !== S.defaultSizes;
    if (szNd) n++;
    chips.push('<button type="button" class="fchip' + (szNd ? " nd" : "") + '">Players each side: ' + esc(on.map(function (x) { return x.value; }).join(", ")) + "</button>");
    $("filter-chips").innerHTML = chips.join("");
    $("filters-n").textContent = n; $("filters-n").hidden = !n;
  }

  /* ---------- the league ---------- */
  function fillContext(cur) {
    var span = document.querySelector(".ctx-strip > span:first-child");
    if (!span) return;
    if (!cur) { span.textContent = "No league yet"; return; }
    var label = DDF.link && DDF.link.settingsLabel ? DDF.link.settingsLabel(cur.settings) : "";
    span.textContent = "My league · " + (SOURCE_WORD[cur.source] || "Your league") + (label ? " · " + label : "");
  }
  function held() { return new Set(DDF.league.held().map(String)); }
  function partners(cur) {
    var skip = new Set(DDF.league.skipped());
    return DDF.league.opponents().filter(function (t) { return !skip.has(t.name) && DDF.find.rowsOf(t).length > 0; });
  }
  // Available players: the list entered on waivers.html (names) when there is one, else the league's (a chat link's list,
  // or every priced player on no roster).
  function available(cur) {
    var saved = DDF.state ? DDF.state.get("available", null) : null;
    var list = saved && Array.isArray(saved.players) ? saved.players : [];
    if (list.length) {
      var recs = DDF.engine.players(), rows = recs.map(function (r) { return r.row; });
      var m = window.TradeValueFinder.matchNames(list.map(function (p) { return {name: p.n, pos: p.pos || ""}; }), rows);
      var byRow = new Map(recs.map(function (r) { return [r.row, r]; }));
      return {source: "entered", entries: m.matched.map(function (row) { var r = byRow.get(row); return {key: r.key, name: r.n, pos: r.pos, team: r.team}; })};
    }
    return {source: cur.waiversFromLink ? "link" : "inferred", entries: cur.waivers.map(function (r) { return {key: r.key, name: r.n, pos: r.pos, team: r.team}; })};
  }

  function flags(state) {
    document.querySelector(".flag-noleague").hidden = state !== "noleague";
    document.querySelector(".flag-noteam").hidden = state !== "noteam";
    document.querySelector(".flag-rosters").hidden = state !== "norosters";
    S.flagState = state;
    $("sec-force").hidden = blocked() || $("fit").value !== "force";
    applyShow();
  }
  // JEG-1763 (Jeremy, 2026-11-30): "check boxes for natural fit trades, partner neutral trades and waivers, so you can unselect
  // trades to get to waivers". Each box shows or hides its section; the Fit select and the two trade boxes stay in step.
  function tradesShown() { return $("show-natural").checked || $("show-neutral").checked || $("fit").value === "force"; }
  function blocked() { var st = S.flagState; return st === "noleague" || st === "noteam" || st === "norosters"; }
  function applyShow() {
    var st = S.flagState, off = st === "noleague" || st === "noteam";
    $("sec-natural").hidden = blocked() || !$("show-natural").checked;
    $("sec-neutral").hidden = blocked() || !$("show-neutral").checked;
    $("sec-waivers").hidden = off || !$("see-waivers").checked;
    $("jump-row").hidden = off;   // JEG-1867: no league or no team, so there is no section to jump to
  }
  // JEG-1867: "We should also have a button so the page just scrolls to the waivers." It turns the Waiver pickups box back on if
  // it is off, opens the section, and puts the focus on its heading, so the next Tab is the section's first control. A first or
  // running search still has to draw its trades above the section, so finish() goes there once more, unless the reader has
  // clicked, scrolled or moved the focus since. After that nothing holds the page.
  function toWaivers(smooth) { $("sec-waivers").scrollIntoView({block: "start", behavior: smooth ? "smooth" : "auto"}); }
  function waiversHead() { return $("sec-waivers").querySelector("summary"); }
  function jumpToWaivers() {
    var searching = S.running || !S.sig;
    if (!$("see-waivers").checked) $("see-waivers").click();
    $("sec-waivers").open = true;
    waiversHead().focus({preventScroll: true});
    toWaivers(!searching && !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    S.jump = searching ? {y: window.scrollY, top: waiversHead().getBoundingClientRect().top} : null;
  }
  // A note drawn above moves either the scroll position or the heading, never both; a scroll moves both.
  function stillAtWaivers() {
    return Boolean(S.jump) && document.activeElement === waiversHead()
      && (Math.abs(window.scrollY - S.jump.y) < 2 || Math.abs(waiversHead().getBoundingClientRect().top - S.jump.top) < 2);
  }
  function showFromFit() { var f = $("fit").value; $("show-natural").checked = f === "all" || f === "natural"; $("show-neutral").checked = f === "all" || f === "neutral"; }
  function fitFromShow() {
    var n = $("show-natural").checked, u = $("show-neutral").checked;
    $("fit").value = n && u ? "all" : n ? "natural" : u ? "neutral" : $("fit").value === "force" ? "force" : "all";
  }

  /* ---------- the search ---------- */
  function searchSig(cur, ctx, list) {
    var me = DDF.league.myTeam();
    return JSON.stringify([DDF.engine.settings(), DDF.engine.basis(), DDF.engine.overrides.count(), /*<private>*/ctx.gate, ctx.analyst, basis().yv/*</private>*//*<public>ctx.gate, ctx.perceived, basis().yv</public>*/, basis().tv, sizes(), minBench(),
      [].concat(held().size ? Array.from(held()).sort() : []), DDF.find.rowsOf(me).map(keyOf),
      list.map(function (t) { return [t.index, t.name, DDF.find.rowsOf(t).map(keyOf)]; }), DDF.find.offSpotKeys(cur.teams)]);
  }
  var wait = function () { return new Promise(function (r) { setTimeout(r, 0); }); };
  async function run(force) {
    var cur = DDF.league.current();
    S.cur = cur;
    /*<private>*/setTheirs();/*</private>*/
    fillContext(cur);
    updateBasisText();
    if (!cur) { flags("noleague"); S.groups = []; S.pickups = S.pickupsAll = null; S.partners = []; return finish(); }
    var me = DDF.league.myTeam();
    if (!me) { flags("noteam"); S.groups = []; S.pickups = S.pickupsAll = null; S.partners = []; return finish(); }
    var ctx = DDF.find.context();
    if (!ctx) return;
    /*<private>*/S.chartTotal = ctx.gate.length;/*</private>*/
    S.ctx = ctx;
    var list = partners(cur);
    fillPartners(list);
    fillBench(me, ctx);
    flags(list.length ? "ok" : "norosters");
    runPickups(cur, me, ctx);
    // Four-for-four is too large to search every team at once in a browser: it runs for one chosen partner.
    var heavy = sizes().indexOf(4) >= 0 && list.length > HEAVY_PARTNERS;
    S.heavy = heavy && $("partner").value === "all";
    if (heavy) list = list.filter(function (t) { return String(t.index) === $("partner").value; });
    var sig = searchSig(cur, ctx, list) + JSON.stringify(waiverPool().map(function (w) { return [keyOf(w.row), w.starterDelta]; }));
    if (!force && sig === S.sig) return render();
    S.sig = sig;
    var token = ++S.token;
    var mine = DDF.find.rowsOf(me), opts = {your: basis().yv, their: basis().tv, sizes: sizes(), minBench: minBench(), held: held(), waivers: waiverPool(), offSpot: DDF.find.offSpotKeys(cur.teams)};
    var groups = [], notes = {sanity: 0, guardrail: 0, partial: [], unjudged: false, unjudgedCharts: false, searchedTop: false};
    S.running = true;
    for (var i = 0; i < list.length; i++) {
      $("search-status").textContent = "Searching " + (i + 1) + " of " + list.length + " teams: " + list[i].name + ".";
      await wait();
      if (token !== S.token) return;
      var res = DDF.find.searchPartner(ctx, mine, DDF.find.rowsOf(list[i]), opts);
      notes.sanity += res.sanityDropped; notes.guardrail += res.guardrailDropped;
      if (res.partial) notes.partial.push(list[i].name);
      if (!res.judged) notes.unjudged = true;
      if (res.unjudged === "charts") notes.unjudgedCharts = true;
      /*<private>*/if (res.unjudged === "source") notes.unjudgedSource = true;/*</private>*/
      if (res.searched.mine.searched < res.searched.mine.of || res.searched.theirs.searched < res.searched.theirs.of) notes.searchedTop = true;
      var team = list[i], theirRows = DDF.find.rowsOf(list[i]);
      DDF.find.group(res.trades, opts).forEach(function (g) {
        groups.push(Object.assign(g, {partner: team.name, partnerIndex: team.index, id: team.index + "|" + g.cls + "|" + g.key, mineRows: mine, theirRows: theirRows}));
      });
    }
    if (token !== S.token) return;
    S.running = false;
    S.groups = groups; S.notes = notes; S.partners = list;
    finish();
  }
  function finish() {
    var again = stillAtWaivers();
    S.jump = null;
    $("search-status").textContent = statusText();
    render();
    if (again) toWaivers(false);
  }
  // Option A (Jeremy 2026-11-18): one analyst chart on hold, so an analyst-chart valuation uses the other two. Said in
  // plain words wherever that valuation is picked; nothing when it is not (DDF on both sides reads no analyst chart).
  /*<private>*/var usesAnalyst = function () { var B = basis(); return B.yv === "Market" || B.tv === "Market"; };
  // JEG-2139 (option A, 2026-12-24): why the missing analyst charts are out. A chart with no current week (late, or done for
  // the season) "has no values for this week"; "on hold" is kept for a real hold: the engine holds the week the chart
  // serves, or its new week arrived and our checks held it back (S.newWeekHeld, from the source status file).
  function onHold(key) {
    var info = window.TradeValueCurveControls.getSourceInfo().find(function (i) { return i.key === key; }) || {};
    return !/^(not yet published|no Week \d+ saved)/.test(info.excludedReason || "") || (S.newWeekHeld || []).indexOf(key) >= 0;
  }
  function whyMissing(missing) {
    var held = missing.filter(onHold), none = missing.filter(function (k) { return held.indexOf(k) < 0; });
    return [none.length ? DDF.find.chartNames(none) + (none.length === 1 ? " has" : " have") + " no values for this week" : "",
      held.length ? DDF.find.chartNames(held) + (held.length === 1 ? " is" : " are") + " on hold" : ""].filter(Boolean).join(" and ");
  }
  function loadHolds() {
    if (!DDF.freshness) return;
    DDF.freshness.load().then(function (sum) {
      S.newWeekHeld = (sum ? sum.rows : []).filter(function (r) { return r.newWeekHeld; }).map(function (r) { return r.key; });
      if (S.newWeekHeld.length && S.sig && !S.running) finish();
    });
  }
  function analystNote() {
    var ctx = S.ctx, missing = ctx && ctx.analystMissing || [];
    if (!S.cur || !DDF.league.myTeam() || !ctx || !ctx.analyst || !missing.length || !usesAnalyst()) return "";
    return whyMissing(missing) + (missing.some(onHold) ? " this week" : "") + ", so fit on the analyst charts uses "
      + DDF.find.chartNames(ctx.analyst) + ".";
  }/*</private>*//*<public>function stampNote() { var meta = DDF.engine && DDF.engine.meta ? DDF.engine.meta() : null; return S.cur && DDF.league.myTeam() && meta && meta.stamp ? meta.stamp : ""; }</public>*/
  // No fit label: fewer than two analyst charts for an analyst-chart valuation, or no lineup settings / expected depth.
  // The empty sections say why instead of "no offers".
  /*<private>*/function notAvailable(label) { return label + (/(charts|projections)$/.test(label) ? " are" : " is") + " not available"; }
  // JEG-2139: your own valuation has no values this week, so nothing was searched and no pickup was judged.
  function yoursOff() { return Boolean(S.cur && S.ctx && DDF.find.noValues(S.ctx, basis().yv)); }
  function unjudgedText() {
    var missing = S.ctx && S.ctx.analystMissing || [], B = basis();
    if (S.notes && S.notes.unjudgedSource) {
      return "Fit can’t be judged this week: " + notAvailable(DDF.find.noValues(S.ctx, B.yv) ? B.you : B.them);
    }
    if (!(S.notes && S.notes.unjudgedCharts)) return "Fit can’t be judged: this league’s lineup settings are not available";
    return "Fit can’t be judged this week: " + (missing.length ? whyMissing(missing) : "not enough analyst charts are available");
  }/*</private>*//*<public>function unjudgedText() { return "Fit can’t be judged: this league’s lineup settings are not available"; }</public>*/
  function statusText() {
    if (!S.cur || !DDF.league.myTeam()) return "";
    var n = S.notes || {}, parts = [];
    if (S.heavy) return "Four players each side is searched one partner at a time. Pick a partner to search.";
    if (S.partners.length) parts.push("Searched " + S.partners.length + (S.partners.length === 1 ? " team" : " teams") + (DDF.league.skipped().length ? " (skipped teams left out)" : "") + ".");
    if (n.guardrail) parts.push(n.guardrail + (n.guardrail === 1 ? " trade was" : " trades were") + " left out by your minimum bench.");
    if (n.sanity) parts.push(n.sanity + (n.sanity === 1 ? " trade was" : " trades were") + " left out because a starting lineup would be short at a position.");
    if (n.searchedTop) parts.push("Large rosters are searched among each team's top players by your valuation.");
    if (n.partial && n.partial.length) parts.push("Partial roster: " + n.partial.join(", ") + ".");
    if (n.unjudged) parts.push(unjudgedText() + ".");
    if (held().size) parts.push("Players you hold are left out.");
    return parts.join(" ");
  }

  /* ---------- results ---------- */
  // JEG-1647 part 2: with the public-charts filter on, a group stays listed when any of its variants meets it, and until the
  // reader picks one the card shows the first variant that does (so the card never contradicts the filter). A variant the
  // reader picks by hand is kept even if it is under the minimum, until the filter changes.
  function selected(g) {
    /*<private>*/var i = S.pick[g.id], min = minChartsValue();
    if (i === undefined && min) i = g.trades.findIndex(function (t) { return DDF.find.meetsChartMin(t, min); });/*</private>*//*<public>var i = S.pick[g.id], min = consensusValue();
    if (i === undefined && min) i = g.trades.findIndex(function (t) { return DDF.find.meetsConsensus(t, min); });</public>*/
    return g.trades[i > 0 ? i : 0] || g.best;
  }
  function sorter() {
    var by = $("sort").value;
    var val = function (t) { return by === "partner" ? t.them : by === "ddf" ? t.edge : t.you; };
    return function (a, b) {
      var ta = selected(a), tb = selected(b), va = val(ta), vb = val(tb);
      if (va === null && vb !== null) return 1;
      if (vb === null && va !== null) return -1;
      return (vb || 0) - (va || 0) || tb.edge - ta.edge || tb.score - ta.score || a.partner.localeCompare(b.partner) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
    };
  }
  // The groups the page lists, in order, after the display filters (partner, fit, repeat cap, page size).
  /*<private>*/function minChartsValue() { var el = $("min-charts"); return el ? +el.value || 0 : 0; }/*</private>*//*<public>function consensusValue() { var el = $("consensus"); return el ? el.value : ""; }</public>*/
  function visible() {
    var partner = $("partner").value, fit = $("fit").value;
    /*<private>*/var minCharts = minChartsValue();
    var pool = S.groups.filter(function (g) { return (partner === "all" || String(g.partnerIndex) === partner) && (g.trades.length ? g.trades : [g.best]).some(function (t) { return DDF.find.meetsChartMin(t, minCharts); }); });/*</private>*//*<public>var minConsensus = consensusValue();
    var pool = S.groups.filter(function (g) { return (partner === "all" || String(g.partnerIndex) === partner) && (g.trades.length ? g.trades : [g.best]).some(function (t) { return DDF.find.meetsConsensus(t, minConsensus); }); });</public>*/
    var cls = function (c) { return pool.filter(function (g) { return g.cls === c; }).sort(sorter()); };
    var nat = fit === "all" || fit === "natural" ? cls("natural") : [];
    var neu = fit === "all" || fit === "neutral" ? cls("neutral").concat(cls("unjudged")) : [];
    var frc = fit === "force" ? cls("force") : [];
    // The repeat cap runs over the list in page order; "Show 10 / 50 / 200" then applies to each section.
    var used = {}, cap = repeatCap(), out = [], per = {};
    nat.concat(neu, frc).forEach(function (g) {
      var t = selected(g), players = t.give.concat(t.receive).map(keyOf);
      if (players.some(function (k) { return (used[k] || 0) >= cap; })) return;
      players.forEach(function (k) { used[k] = (used[k] || 0) + 1; });
      var sec = g.cls === "unjudged" ? "neutral" : g.cls;
      per[sec] = (per[sec] || 0) + 1;
      if (per[sec] <= S.pageSize) out.push(g);
    });
    return {list: out, forceHidden: fit === "force" ? 0 : cls("force").length};
  }
  function recOf(row) { return {key: keyOf(row), n: row.name}; }
  /*<private>*/// JEG-2139: the reader's own "Their valuation" goes along to Build a Trade; an automatic start does not./*</private>*/
  function hrefFor(t, partner) { return DDF.engine.buildHref({partner: partner, give: t.give.map(recOf), get: t.receive.map(recOf)})/*<private>*/ + (S.theirPick ? "&tv=" + encodeURIComponent(S.theirPick) : "")/*</private>*/; }
  // JEG-1560 (Jeremy 2026-11-07): the chart count is a link to Build a Trade for this trade, scrolled to its charts
  // (build.html?give=..&get=..#trade-charts, the anchor JEG-1559 adds). Same count: charts even or better for them.
  /*<private>*/function chartsHref(t, partner) { return hrefFor(t, partner) + "#trade-charts"; }
  var CHARTS_TITLE = "A chart that doesn’t list a player prices them at zero, below the waiver line.";
  var LIVE_TITLE = " FantasyCalc is the exception: where the engine fills in their value, that estimate counts here.";
  function chartsTitle() { return CHARTS_TITLE + (S.ctx && S.ctx.gate.indexOf("fantasycalc") >= 0 ? LIVE_TITLE : ""); }
  function chartsLink(t, partner) {
    // JEG-1393 decision 4 (2026-11-08): the title says how an unlisted player is priced. A current analyst chart counts him at
    // 0 here (JEG-2143). FantasyCalc is not an analyst chart: while it is current and counted, the engine's estimate counts.
    var ca = DDF.find.chartAgreement(t);
    return '<a class="charts-link" data-charts href="' + esc(chartsHref(t, partner)) + '" title="' + esc(chartsTitle()) + '" aria-label="See the ' + ca.agree + " of " + ca.total
      + ' public trade charts for this trade">' + ca.agree + "/" + ca.total + " public trade charts</a>";
  }/*</private>*//*<public>var AGREEMENT_WORD = {high: "High", medium: "Medium", low: "Low"};
  function consensusBand(t) { return t.consensus && AGREEMENT_WORD[t.consensus] ? '<span class="fit" data-consensus="' + t.consensus + '" title="How fair the offer looks to the other manager.">Agreement ' + AGREEMENT_WORD[t.consensus] + "</span>" : ""; }</public>*/
  // Natural fit 2 (Jeremy, 2026-11-19): the label carries the public-charts count, and a Natural fit its tags (Bench depth:
  // your gain is bench depth only; Bench depth for them: theirs is; Thin for them: their gain is under 1% of their starters). finder.js naturalTags.
  function fitTags(cls, t) {
    return cls === "natural" && t.fit && window.TradeValueFinder.naturalTags ? window.TradeValueFinder.naturalTags(t.fit) : [];
  }
  function fitLabel(cls, t) {
    /*<private>*/var ca = DDF.find.chartAgreement(t);
    return esc(FIT_WORD[cls] + (cls === "natural" ? " · " + ca.agree + "/" + ca.total + " public charts" : ""))/*</private>*//*<public>return esc(FIT_WORD[cls])</public>*/
      + fitTags(cls, t).map(function (x) { return ' <span class="fit-tag" data-fit-tag>' + esc(x) + "</span>"; }).join("");
  }
  // JEG-1718: a lineup flag the fit label already carries as a tag is not drawn again ("Thin gain" under "Thin for
  // them", "Bench depth only" under "Bench depth"), so the line's one chip is free for a flag the card does not show.
  var TAG_OF_FLAG = {thin: {them: "Thin for them"}, bench: {you: "Bench depth", them: "Bench depth for them"}};
  // One side's starting lineup before and after on that side's valuation (tradeFit's starterBefore / starterAfter and the
  // players entering or leaving a starting slot), so the card shows how the starting lineup's total changes. Drawn by the
  // shared DDFLineup at "line" size (Jeremy, 2026-11-22), from DDFWhy.lineupTable on the fit the card already has.
  function lineupMini(t, who, title, label, tags) {
    var side = t.fit && t.fit[who === "you" ? "us" : "them"];
    if (!side || !DDF.find.finite(side.starterBefore) || !window.DDFWhy || !window.DDFLineup) return "";
    var arriving = new Set((who === "you" ? t.receive : t.give).map(keyOf));
    var C = window.TradeValueCurveControls, shape = C && C.getRosterShape ? C.getRosterShape() : null;
    var table = window.DDFWhy.lineupTable(side, shape, arriving, {natural: t.fit.natural, who: who});
    table.flags = (table.flags || []).filter(function (f) { var tag = TAG_OF_FLAG[f.kind] && TAG_OF_FLAG[f.kind][who]; return !(tag && tags.indexOf(tag) >= 0); });
    return window.DDFLineup.html(table, {size: "line", who: who, title: title, basis: label});
  }
  // The injury flag (injury-flag.js, Jeremy 2026-11-22: a flag, not a stopper): a chip beside the name and one line on
  // the card. Display only: drawn after the offer is classed, counted and sorted, and read by none of them.
  var INJ = function () { return window.DDFInjury || null; };
  function named(r, fr) { var I = INJ(), f = I ? I.flagOf(r, fr) : null; return '<span class="inj-name">' + esc(r.name) + "</span>" + (f ? I.chip(f) : ""); }
  function card(g, k, mx) {
    var B = basis(), t = selected(g), I = INJ(), fr = I ? I.freshness() : null;
    var giveFlags = I ? I.flagsOf(t.give, fr) : [];
    var giveCell = g.trades.length > 1
      ? '<select aria-label="You give, for ' + esc(names(g.heavy)) + '" data-group="' + esc(g.id) + '">' + g.trades.map(function (x, i) {
        var extra = x.receive.length !== g.heavy.length ? " for " + names(x.receive) : "";
        return '<option value="' + i + '"' + (x === t ? " selected" : "") + ">" + esc(names(x.give) + extra) + "</option>";
      }).join("") + "</select>"
        + (giveFlags.length ? '<span class="inj-sub">' + giveFlags.map(function (f) { return '<span class="inj-name">' + esc(f.name) + "</span>" + I.chip(f); }).join(" ") + "</span>" : "")
      : "<b>" + t.give.map(function (r) { return named(r, fr); }).join(", ") + "</b>";
    var gets = t.receive.map(function (r) { return named(r, fr) + " · " + esc(r.pos); }).join("<br>");
    var throwIns = t.throwIns ? t.throwIns.give.concat(t.throwIns.receive) : [];
    var added = (t.addedThrowIns || []).map(function (a) { return a.row.name + (a.side === "give" ? " (you add)" : " (they add)"); });
    var you = t.you, them = t.them;
    return '<article class="pkg ddf-lift" style="--d:' + (k * 40) + 'ms" data-offer data-cls="' + g.cls + '" data-partner="' + esc(g.partner)
      + '" data-give="' + esc(t.give.map(keyOf).join(",")) + '" data-receive="' + esc(t.receive.map(keyOf).join(","))
      + '" data-you="' + (you === null ? "" : you) + '" data-them="' + (them === null ? "" : them) + '" data-edge="' + t.edge + '"' + (t.waiver ? ' data-waiver-covered="' + (t.waiver.covered === null ? "" : t.waiver.covered.toFixed(3)) + '" data-waiver-demoted="' + (t.waiver.demoted ? "1" : "0") + '"' : "") + '>'
      + '<div class="pk-main"><div class="pk-ex"><div class="pk-side"><small>You give</small>' + giveCell + '</div><span class="pk-arrow" aria-hidden="true">&rarr;</span>'
      + '<div class="pk-side"><small>You get</small><b>' + gets + "</b></div></div>"
      + '<div class="pk-meta"><span class="ptag" data-partner-tag title="' + esc("Trading partner: " + g.partner) + '">Trade with <b>' + esc(g.partner) + '</b></span><span class="fit" data-fit-label>' + fitLabel(g.cls, t) + "</span>"
      /*<private>*/+ '<span class="fit">' + chartsLink(t, g.partner) + " even or better for them</span></div>"/*</private>*//*<public>+ consensusBand(t) + "</div>"</public>*/
      + (I ? I.note(t.give.concat(t.receive), fr) : "")
      + (t.waiver && t.waiver.demoted && window.DDFWhy && DDFWhy.waiverLine ? '<p class="muted pk-note" data-waiver-note>' + esc(DDFWhy.waiverLine(t.waiver, t.give)) + "</p>" : "")
      + (added.length ? '<p class="muted pk-note">Players even out: ' + esc(added.join(", ")) + ".</p>" : "")
      + (throwIns.length ? '<p class="muted pk-note">Also seen with ' + esc(names(throwIns)) + " (worth 0.0) added.</p>" : "")
      + (t.unbalanced ? '<p class="muted pk-note">Uneven player counts: the team getting more players has not enough bench players left to add.</p>' : "")
      + (window.DDFWhy && t.fit ? '<details class="why" data-why data-group="' + esc(g.id) + '"><summary aria-label="Why this offer: ' + esc(names(t.give)) + " for " + esc(names(t.receive)) + '">Why</summary><div class="why-slot"></div></details>' : "")
      + "</div>"
      + '<div class="pk-gain"><small>Trade value (' + esc(B.you) + ')</small><b class="gain" data-trade-value="' + shown(t.edge) + '">' + shown(t.edge) + ddUnit(B) + "</b>"
      + lineupMini(t, "you", "Your starters", B.you, fitTags(g.cls, t)) + lineupMini(t, "them", "Their starters", B.them, fitTags(g.cls, t)) + "</div>"
      + '<div class="pk-act"><a class="button" data-build href="' + esc(hrefFor(t, g.partner)) + '">Build a Trade <span class="arr" aria-hidden="true">&rarr;</span></a></div></article>';
  }
  // JEG-1561: the Why panel, filled on first open from DDFWhy (ddf-why.js) on the same rows and valuations as the card.
  function whyFill(det) {
    var g = S.groups.filter(function (x) { return x.id === det.dataset.group; })[0];
    var slot = det.querySelector(".why-slot");
    if (!g || !slot || slot.dataset.filled === "1") return;
    var t = selected(g), B = basis(), name = function (l) { return l === "DDF" ? "DDF" : onBasis(l); };
    var ctx = Object.assign({}, DDF.find.context(), {ourKey: DDF.find.valuation(B.yv).key, marketKey: DDF.find.valuation(B.tv).key, labels: {you: name(B.you), them: name(B.them)}});
    slot.innerHTML = window.DDFWhy.body({mine: g.mineRows, theirs: g.theirRows, give: t.give, receive: t.receive, waiver: t.waiver || null, edge: t.edge}, ctx,
      {units: {youSub: B.you, themSub: B.them}/*<private>*/, extra: '<p class="why-charts">' + chartsLink(t, g.partner) + " even or better for them</p>"/*</private>*/}) || '<p class="muted">No explanation for this offer yet.</p>';
    slot.dataset.filled = "1";
  }
  function section(id, list, tableId, empty) {
    var mx = Math.max(1, Math.max.apply(null, list.map(function (g) { var t = selected(g); return Math.max(t.you || 0, t.them || 0); }).concat([0])));
    $(id).textContent = list.length + (list.length === 1 ? " offer" : " offers");
    $(tableId).innerHTML = list.length ? '<div class="pkgs">' + list.map(function (g, k) { return card(g, k, mx); }).join("") + "</div>" : '<p class="empty">' + empty + "</p>";
    if (DDF.growBars) DDF.growBars($(tableId));
  }
  // JEG-1647: the filter note says how the count works, and how many of the public charts are available this week.
  /*<private>*/function updateChartsNote() {
    var el = $("min-charts-note"); if (!el) return;
    var total = S.chartTotal, nominal = 4;   // the public charts the finder reads (finder.js CHART_KEYS)
    el.textContent = "Keeps offers where at least this many public trade charts rate the trade even or better for them. A chart that is missing or on hold counts as not agreeing."
      + (total !== null && total !== undefined && total < nominal ? " Only " + total + " of " + nominal + " public charts are available this week, so the highest count an offer can reach is " + total + "." : "");
  }/*</private>*/
  var footerTargets = 0;
  function render() {
    updateBasisText();
    updateChips();
    var v = visible();
    var empty = S.running ? "Searching your league." : "No offers clear the bar. Add partners, allow more players each side, or lower the minimum bench." + (minChartsValue() ? " The public charts filter is also on: set it to Any to see every offer." : "");
    // Natural and Force fits need a fit label: when none could be judged, their empty text says so (the offers are listed
    // under Partner neutral as "Fit not judged").
    var unjudged = !S.running && S.notes && S.notes.unjudged ? unjudgedText() + ". Offers are listed under Partner neutral as “Fit not judged”." : null;
    /*<private>*/if (yoursOff() && !S.running) unjudged = empty = unjudgedText() + ".";
    updateChartsNote();
    $("analyst-note").textContent = analystNote();
    $("analyst-note").hidden = !$("analyst-note").textContent;/*</private>*//*<public>$("stamp-note").textContent = stampNote();
    $("stamp-note").hidden = !$("stamp-note").textContent;</public>*/
    section("natural-count", v.list.filter(function (g) { return g.cls === "natural"; }), "natural-table", unjudged || empty);
    section("neutral-count", v.list.filter(function (g) { return g.cls === "neutral" || g.cls === "unjudged"; }), "all-table", empty);
    section("force-count", v.list.filter(function (g) { return g.cls === "force"; }), "force-table", unjudged || empty);
    $("sec-force").hidden = $("fit").value !== "force" || blocked();
    $("force-note").textContent = v.forceHidden ? v.forceHidden + (v.forceHidden === 1 ? " force fit is" : " force fits are") + " not listed. Pick Fit: Force fits to see " + (v.forceHidden === 1 ? "it" : "them") + "." : "";
    var secOf = function (g) { return g.cls === "unjudged" ? "neutral" : g.cls; };
    footerTargets = v.list.filter(function (g) { return !$("sec-" + secOf(g)).hidden; }).length;
    var first = v.list.filter(function (g) { return !$("sec-" + secOf(g)).hidden; })[0];   // JEG-1763: an offer that is shown
    $("continue").href = first ? hrefFor(selected(first), first.partner) : BUILD;
    renderPickups();
  }

  /* ---------- waiver pickups ---------- */
  function runPickups(cur, me, ctx) {
    var av = available(cur);
    S.available = av;
    document.querySelector(".flag-waivers").hidden = av.entries.length > 0;
    var got = av.entries.length ? DDF.find.teamPickups(ctx, me, av.entries, basis().yv, DDF.find.openSpots(cur, me, ctx.shape), $("pickup-kdef").checked) : null;   // JEG-1759, JEG-1867
    S.pickups = got && got.shown; S.pickupsAll = got && got.all; S.onlyKDef = Boolean(got && got.onlyKDef);
  }
  var gainOf = function (r) { return Math.round(r.starterDelta * 10) / 10; };
  // JEG-1572: the pickups that improve your starters (the cards below), handed to the trade search as the waiver alternative.
  function waiverPool() {
    // A list typed on waivers.html is only checked against your roster: a player on any team here is not available.
    var rostered = new Set();
    ((S.cur && S.cur.teams) || []).forEach(function (t) { DDF.find.rowsOf(t).forEach(function (r) { rostered.add(keyOf(r)); }); });
    return (S.pickupsAll ? S.pickupsAll.results : []).filter(function (r) { return r.starterDelta !== null && gainOf(r) > 0 && !rostered.has(keyOf(r.candidate)); })
      .map(function (r) { return {row: r.candidate, starterDelta: r.starterDelta}; });
  }
  function renderPickups() {
    var box = $("pickup-cards"), note = $("pickup-note"), combos = $("pickup-combos");
    var on = $("see-waivers").checked && !$("sec-waivers").hidden;
    var askedBasis = $("pickup-basis").value, askedMin = +$("minimum-gain").value;
    // JEG-1759: a choice that lists nothing is loosened (any gain, then Both) for this render only; the selects keep the
    // reader's choice, so a later render (new data, a moved player) is judged on it again, and the note says what is shown.
    var picked = DDF.find.pickupsLoosened(S.pickups ? S.pickups.results : [], askedBasis, askedMin);   // JEG-1648
    var gb = picked.basis, min = picked.min;
    var pass = picked.list.map(function (e) { return e.r; });
    var below = DDF.find.pickupsByBasis(S.pickups ? S.pickups.results : [], gb, 0).list.filter(function (e) { return pass.indexOf(e.r) < 0; });
    var res = {length: picked.total};
    var B = basis();
    box.innerHTML = picked.list.map(function (e) {
      var r = e.r, bench = e.basis === "bench";
      var drop = r.drop ? r.drop.name : null;
      var href = BUILD + "?mode=league&waivers=1" + (drop ? "&drop=" + encodeURIComponent(drop) : "") + "&add=" + encodeURIComponent(r.name);
      return '<article class="pkg ddf-lift" data-pickup data-pickup-gain="' + (Math.round(e.gain * 10) / 10) + '" data-basis="' + e.basis + '" data-add="' + esc(r.candidate.player_key) + '" data-drop="' + esc(r.drop ? r.drop.player_key : "") + '">'
        + '<div class="pk-main"><div class="pk-ex"><div class="pk-side"><small>You drop</small><b>' + esc(drop || "Nobody (open roster spot)") + "</b></div>"
        + '<span class="pk-arrow" aria-hidden="true">&rarr;</span><div class="pk-side"><small>You add</small><b>' + esc(r.name) + " · " + esc(r.pos) + "</b></div></div>"
        + '<div class="pk-meta"><span class="ptag wv">Waivers</span><span class="fit">' + esc(r.verdict) + '</span><span class="ptag" data-basis-tag>' + DDF.find.BASES[e.basis] + "</span></div></div>"
        + '<div class="pk-gain"><small>' + (bench ? "Depth value (bench, " + esc(B.you) + ")" : "Your starters (" + esc(B.you) + ")") + '</small><b class="gain">' + shown(e.gain) + ddUnit(B) + "</b>"
        + '<small class="pk-total">With bench ' + shown(r.totalDelta) + ddUnit(B) + "</small></div>"
        + '<div class="pk-act"><a class="button" href="' + esc(href) + '">Evaluate pickup <span class="arr" aria-hidden="true">&rarr;</span></a></div></article>';
    }).join("");
    var none = !S.pickups ? "" : !res.length ? (gb === "starter" ? "No available player improves your starters right now."
      : gb === "bench" ? "No available player beats a bench player without also improving a starter right now." : "No available player improves your starters or your bench right now.") : "";
    if (none && S.onlyKDef) none = "The only players you could drop are kickers and defenses. Check “Include kickers and defenses” to include them.";   // JEG-1867
    /*<private>*/if (none && yoursOff()) none = notAvailable(B.you) + " this week, so pickups can’t be judged.";/*</private>*/
    var loosenedText = picked.loosened ? "Nothing met " + DDF.find.filterWords(askedBasis, askedMin) + ", so this list shows " + DDF.find.filterWords(gb, min) + ". " : "";
    note.textContent = loosenedText + (below.length && min > 0
      ? below.length + (below.length === 1 ? " more pickup sits" : " more pickups sit") + " below the " + min + "-point bar: " + below.slice(0, 3).map(function (e) { return e.r.name + " (" + shown(e.gain) + ddUnit(B) + ")"; }).join(", ") + (below.length > 3 ? " and more" : "") + ". Lower the minimum gain to see " + (below.length === 1 ? "it" : "them") + "."
      : none);
    note.dataset.loosened = picked.loosened ? "1" : "";
    var src = S.available ? S.available.source : null;
    $("pickup-edit").hidden = !S.pickups; $("pickup-edit").textContent = src === "entered" ? "Edit the list" : "Enter your available players";   // JEG-1765: Waivers is off the menus with a league
    $("pickup-source").textContent = !S.pickups ? "" : src === "entered" ? "From the available players you entered on Waivers." : src === "link" ? "From the available players in your chat link." : "Available players: everyone with a value who is on no roster in your league.";
    var cs = S.pickups ? S.pickups.combos : [];
    combos.hidden = !cs.length;
    combos.innerHTML = cs.length ? "<summary>Two-for-two pickups (" + cs.length + ")</summary><ul>" + cs.slice(0, 10).map(function (c) { return "<li>" + esc(c.text) + "</li>"; }).join("") + "</ul>" : "";
    $("pickup-count").textContent = pass.length + (pass.length === 1 ? " pickup" : " pickups");
    var p = on ? pass.length : 0, t = footerTargets;
    $("result-count").textContent = t + (t === 1 ? " target" : " targets") + (p ? " · " + p + (p === 1 ? " pickup" : " pickups") : "") + " · alternative give players grouped";
  }

  /* ---------- page wiring ---------- */
  function fillPartners(list) {
    var sel = $("partner"), was = sel.value;
    var sig = list.map(function (t) { return t.index + ":" + t.name; }).join("|");
    if (sel.dataset.sig !== sig) {
      sel.dataset.sig = sig;
      sel.innerHTML = '<option value="all">All partners</option>' + list.map(function (t) { return '<option value="' + t.index + '">' + esc(t.name) + "</option>"; }).join("");
      sel.value = list.some(function (t) { return String(t.index) === was; }) ? was : "all";
    }
    var back = S.backPartner;
    if (back && list.length) {   // JEG-1327: the same team only; a changed league falls back to All partners
      S.backPartner = null;
      if (list.some(function (t) { return String(t.index) === back.index && t.name === back.name; })) sel.value = back.index;
    }
  }
  function fillBench(me, ctx) {
    var line = $("bench-line");
    var key = DDF.find.valuation(basis().yv).key;
    var rows = DDF.find.rowsOf(me);
    /*<private>*/if (DDF.find.valuation(basis().yv).avg && ctx.analyst) rows = window.TradeValueFinder.withChartAverage(rows, ctx.analyst);/*</private>*/
    var bench = ctx.shape ? window.TradeValueFinder.pickStarters(rows, ctx.shape, key).bench : [];
    line.textContent = bench.length ? "Bench: " + bench.map(function (r) { return r.name + " (" + r.pos + ")"; }).join(", ") + "." : "Bench: nobody on your bench has a value in this view.";
  }
  // JEG-1327: snapshot every find-page control so Build a Trade can carry them and "Back to results" restores them.
  function captureState() {
    try {
      return {
        yv: $("your-valuation").value, tv: $("their-valuation").value,
        theirPick: /*<private>*/S.theirPick/*</private>*//*<public>null</public>*/,
        partner: $("partner").value === "all" ? null : {index: $("partner").value, name: optText("partner")}, pick: S.pick, fit: $("fit").value, sort: $("sort").value,
        /*<private>*/minCharts: $("min-charts").value,/*</private>*/
        sizes: [].slice.call(document.querySelectorAll(".size:checked")).map(function (x) { return x.value; }),
        showNatural: $("show-natural").checked, showNeutral: $("show-neutral").checked, seeWaivers: $("see-waivers").checked,
        pageSize: S.pageSize,
        bench: benchInputs().map(function (x) { return x.value; }),
        repeat: $("repeat").value,
        minGain: $("minimum-gain") ? $("minimum-gain").value : null,
        pickupBasis: $("pickup-basis") ? $("pickup-basis").value : null,
        pickupKdef: $("pickup-kdef") ? $("pickup-kdef").checked : null
      };
    } catch (e) { return null; }
  }
  // JEG-1327: restore every control from a previously captured state (Back to results).
  function restoreState(st) {
    if (!st || typeof st !== "object") return;
    var opt = function (id, v) { var el = $(id); if (el && v !== undefined && [].some.call(el.options, function (o) { return o.value === v; })) el.value = v; };
    opt("your-valuation", st.yv);
    opt("their-valuation", st.tv);
    /*<private>*/S.theirPick = DDF.league.theirPick(st.theirPick || null);/*</private>*/
    S.backPartner = st.partner;   // the partner list is empty until the first run fills it (fillPartners)
    if (st.pick && typeof st.pick === "object") S.pick = st.pick;
    opt("fit", st.fit);
    opt("sort", st.sort);
    /*<private>*/opt("min-charts", st.minCharts);/*</private>*/
    if (Array.isArray(st.sizes)) {
      document.querySelectorAll(".size").forEach(function (x) { x.checked = st.sizes.indexOf(x.value) >= 0; });
      if ($("sizes-text")) $("sizes-text").textContent = st.sizes.join(", ");
    }
    if ($("show-natural") && typeof st.showNatural === "boolean") $("show-natural").checked = st.showNatural;
    if ($("show-neutral") && typeof st.showNeutral === "boolean") $("show-neutral").checked = st.showNeutral;
    if ($("see-waivers") && typeof st.seeWaivers === "boolean") $("see-waivers").checked = st.seeWaivers;
    if (st.pageSize) {
      S.pageSize = +st.pageSize;
      document.querySelectorAll("[data-page-size]").forEach(function (b) { b.setAttribute("aria-pressed", String(+b.dataset.pageSize === S.pageSize)); });
    }
    if (Array.isArray(st.bench)) benchInputs().forEach(function (x, i) { if (st.bench[i] !== undefined) x.value = st.bench[i]; });
    if ($("repeat") && st.repeat !== undefined) $("repeat").value = st.repeat;
    if ($("minimum-gain") && st.minGain !== null && st.minGain !== undefined) $("minimum-gain").value = st.minGain;
    if ($("pickup-basis") && st.pickupBasis !== null && st.pickupBasis !== undefined) $("pickup-basis").value = st.pickupBasis;
    if ($("pickup-kdef") && typeof st.pickupKdef === "boolean") $("pickup-kdef").checked = st.pickupKdef;
    applyShow();
  }
  function remember(a) {
    var card = a.closest("[data-offer]"); if (!card) return;
    var B = basis();
    // JEG-1327: store link's search string (without hash) to match the same trade in Build a Trade.
    var href = a.getAttribute("href") || "";
    var buildQS = (href.split("#")[0].split("?")[1] || "");
    try {
      sessionStorage.setItem("ddf-recommendation", JSON.stringify({partner: card.dataset.partner, give: card.dataset.give.split(","), receive: card.dataset.receive.split(","),
        type: card.dataset.cls, constraints: constraintsText(), yourValuation: B.yv, theirValuation: /*<private>*/S.theirPick || null/*</private>*//*<public>B.tv</public>*/,
        buildQS: buildQS, findState: captureState()}));
    } catch (e) { /* the link still carries the players */ }
  }
  // JEG-1680: the chart-agreement filter is the one finder setting kept on this device (fit, sort and the gain basis stay per visit).
  var MIN_CHARTS_KEY = "ddf.v2.find-min-charts";
  function saveMinCharts(v) { try { if (v && v !== "0") localStorage.setItem(MIN_CHARTS_KEY, v); else localStorage.removeItem(MIN_CHARTS_KEY); } catch (e) { /* private window */ } }
  function restoreMinCharts() {
    var el = $("min-charts"), v = null;
    try { v = localStorage.getItem(MIN_CHARTS_KEY); } catch (e) { return; }
    if (el && v && [].some.call(el.options, function (o) { return o.value === v; })) el.value = v;
  }
  function wire() {
    ["your-valuation", "their-valuation", "partner", "fit", "sort", "min-charts"].forEach(function (id) { defaults[id] = $(id).value; });
    restoreMinCharts();
    /*<private>*/var kept = DDF.league.theirPick();
    if (kept && [].some.call($("their-valuation").options, function (o) { return o.value === kept; })) { S.theirPick = kept; $("their-valuation").value = kept; }/*</private>*/
    S.defaultSizes = [].slice.call(document.querySelectorAll(".size:checked")).map(function (x) { return x.value; }).join(",");
    // JEG-1327: restore controls when returning via "Back to results" from Build a Trade (after the defaults are read, so Reset still means the defaults).
    try {
      if (sessionStorage.getItem("ddf-find-back") === "1") {
        sessionStorage.removeItem("ddf-find-back");
        var backRec = JSON.parse(sessionStorage.getItem("ddf-recommendation"));
        if (backRec && backRec.findState) restoreState(backRec.findState);
      }
    } catch (e) {}
    var rerun = function () { run(false); };
    $("your-valuation").addEventListener("change", rerun);
    $("their-valuation").addEventListener("change", /*<private>*/function () { S.theirPick = DDF.league.theirPick($("their-valuation").value); rerun(); }/*</private>*//*<public>rerun</public>*/);
    document.querySelectorAll(".size").forEach(function (x) {
      x.addEventListener("change", function () {
        if (!sizes().length) x.checked = true;   // at least one size
        $("sizes-text").textContent = sizes().join(", ");
        rerun();
      });
    });
    ["fit", "sort", "min-charts"].forEach(function (id) { $(id).addEventListener("change", function () { if (id === "min-charts") { S.pick = {}; saveMinCharts($(id).value); } if (id === "fit") { showFromFit(); applyShow(); } render(); }); });
    ["show-natural", "show-neutral"].forEach(function (id) { $(id).addEventListener("change", function () { fitFromShow(); applyShow(); render(); }); });
    $("partner").addEventListener("change", function () { if (sizes().indexOf(4) >= 0) run(false); else render(); });
    $("minimum-gain").addEventListener("change", renderPickups);
    $("see-waivers").addEventListener("change", function () { applyShow(); renderPickups(); });
    $("pickup-basis").addEventListener("change", renderPickups);
    // JEG-1867: only the pickups are judged again; the trades do not change.
    $("pickup-kdef").addEventListener("change", function () { var me = S.cur && DDF.league.myTeam(); if (me && S.ctx) { runPickups(S.cur, me, S.ctx); renderPickups(); } });
    $("jump-waivers").addEventListener("click", jumpToWaivers);
    window.addEventListener("click", function () { S.jump = null; }, true);   // runs before the button's own
    $("apply").addEventListener("click", function () { document.querySelector(".find-constraints").open = false; $("constraint-note").textContent = ""; run(false); });
    $("reset").addEventListener("click", function () {
      document.querySelectorAll(".size").forEach(function (x) { x.checked = S.defaultSizes.split(",").indexOf(x.value) >= 0; });
      $("sizes-text").textContent = sizes().join(", ");
      /*<private>*/S.theirPick = DDF.league.theirPick(null);/*</private>*/
      Object.keys(defaults).forEach(function (id) { $(id).value = defaults[id]; });
      showFromFit(); applyShow();
      benchInputs().forEach(function (x) { x.value = 0; });
      $("repeat").value = 20;
      saveMinCharts("0");
      run(false);
    });
    $("repeat").addEventListener("change", render);
    document.querySelectorAll("[data-page-size]").forEach(function (b) {
      b.addEventListener("click", function () {
        S.pageSize = +b.dataset.pageSize;
        document.querySelectorAll("[data-page-size]").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
        render();
      });
    });
    document.querySelector(".find-page").addEventListener("change", function (e) {
      var sel = e.target.closest("select[data-group]");
      if (!sel) return;
      S.pick[sel.dataset.group] = +sel.value;
      render();
      var again = document.querySelector('select[data-group="' + (window.CSS && CSS.escape ? CSS.escape(sel.dataset.group) : sel.dataset.group) + '"]');
      if (again) again.focus();
    });
    // JEG-1327: capture state for both the "Build a Trade" link and the "#trade-charts" link on offer cards.
    document.querySelector(".find-page").addEventListener("click", function (e) { var a = e.target.closest("a[data-build]"/*<private>*/ + ",a[data-charts]"/*</private>*/); if (a) remember(a); });
    document.querySelector(".find-page").addEventListener("toggle", function (e) { if (e.target.matches && e.target.matches("details[data-why]") && e.target.open) whyFill(e.target); }, true);
    var t = $("filters-toggle"), f = $("find-filters");
    var tog = function () { f.hidden = !f.hidden; t.setAttribute("aria-expanded", String(!f.hidden)); };
    t.addEventListener("click", tog);
    $("filter-chips").addEventListener("click", function (e) { if (e.target.closest(".fchip") && f.hidden) tog(); });
    var more = document.querySelector(".morewrap>button");
    if (more) {
      document.addEventListener("click", function () { more.setAttribute("aria-expanded", String(document.querySelector(".morewrap").classList.contains("open"))); });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") { document.querySelector(".morewrap").classList.remove("open"); more.setAttribute("aria-expanded", "false"); document.querySelector(".find-constraints").open = false; }
      });
    }
  }

  function start() {
    wire();
    updateBasisText();
    updateChips();
    /*<private>*/loadHolds();/*</private>*/
    Promise.all([DDF.engine.ready, DDF.league.ready]).then(function () {
      run(true);
      var timer = null;
      DDF.league.on(function () { clearTimeout(timer); timer = setTimeout(function () { run(false); }, 50); });
    }).catch(function (e) {
      console.error(e);
      $("search-status").textContent = "The values did not load. Reload the page to try again.";
    });
  }
  DDF.findPage = {visible: function () { return visible().list; }, selected: selected, state: S, run: run};
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
