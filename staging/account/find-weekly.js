/* DDF staging: Trade & Waiver Recommendations, weekly numbers on the live cards (JEG-1736, piece 3).
 * Jeremy, 2026-11-27: "The trade and waivers screens from the live site should upgrade to include these new features,
 * not create duplicate screens from new info; enrich not replace."
 * Loaded by league-bridge.js (data-add) after the live find page is in the document. This file lists no trades and no
 * pickups of its own. It does three things:
 *   1. "Your moves, in time order": the one panel the live site has no screen for, as one collapsed line above the
 *      live filters. Its trade line is the live offer card with the highest expected $ (below), never a trade found here.
 *   2. Every live offer card ([data-offer]) and pickup card ([data-pickup]) gets a compact weekly block at its foot,
 *      after all the live card content: expected $ over the rest of the season (the Season Plan), points over the
 *      weeks left, one chip per week, and who the partner plays. The long pickup notes sit in a collapsed line.
 *   3. One more option at the END of the live Sort control, "Helps your season most" (the wireframe's name). It is never the default.
 *      While it is picked the cards are reordered inside each live list; on any live sort the order is the live page's.
 * Additions only (Jeremy, 2026-11-28: "We are enriching, not replacing."): no live control, label, count, default or
 * order is changed, and the live Reset is not touched.
 * The live page redraws its cards on every filter and sort change, so the block is re-applied (idempotent, by a
 * signature on the card) and each card's numbers are worked out once and kept.
 * Weekly projections only, never DDF Value. A missing value is never 0: it renders as "—" with its reason.
 * Every league string is written with textContent, never as HTML. */
(function () {
  "use strict";
  var QS = new URLSearchParams(location.search);
  var IS_LOCAL = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname);
  var MOCK = IS_LOCAL && QS.get("mock") === "1"; /* sample league, local preview only */
  var SELF = document.currentScript && document.currentScript.src;
  var W = window.DDFWeekly;
  var KINDS = {start: "Start", add: "Add", watch: "Watch", trade: "Trade", assumed: "Assumed"};
  var MOVES_SHOWN = 6;
  var SORT_VALUE = "fw-games"; /* our option in the live #sort; the live sorter treats an unknown value as its first option */
  var NO_PROJ = "A starter has no projection in one of the weeks left";
  var state = {data: null, plan: null, moves: [], usd: false, cache: {}, queue: [], queued: {}, running: false, best: null, bestSig: null, movesBox: null, movesCount: null, showAllMoves: false, open: {}};

  function el(tag, attrs) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (attrs[k] == null || attrs[k] === false) return;
      if (k === "text") n.textContent = attrs[k];
      else if (k === "class") n.className = attrs[k];
      else if (k.slice(0, 2) === "on") n.addEventListener(k.slice(2), attrs[k]);
      else n.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
    });
    for (var i = 2; i < arguments.length; i++) { var c = arguments[i]; if (c != null && c !== false) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c); }
    return n;
  }
  var isNum = function (x) { return typeof x === "number" && isFinite(x); };
  function na(reason) { var r = reason || "Not available"; return el("span", {class: "fw-na", title: r, "aria-label": "Not available. " + r, text: "—"}); }
  function signed(x) { return (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(1); }
  function pts(x) { return signed(x) + " pts"; }
  /* no percentages on the trade pages (Jeremy, 2026-11-29): the projected margin in words, before -> after */
  function favText(m) { var r = Math.round(Math.abs(m)); return r < 1 ? "even" : (m > 0 ? "favored by " : "underdog by ") + r; }
  function marginWords(before, after) {
    if (!isNum(before) || !isNum(after)) return null;
    var a = favText(before), b = favText(after);
    if (a === b) return a;
    var same = (before >= 0.5 && after >= 0.5) || (before <= -0.5 && after <= -0.5);
    return same ? a + " → " + Math.round(Math.abs(after)) : a + " → " + b;
  }
  function weeksText(weeks) { return weeks && weeks.length ? "weeks " + weeks[0] + (weeks.length > 1 ? "–" + weeks[weeks.length - 1] : "") : "the weeks left"; }
  function moneyChip() { return el("span", {class: "fw-dollar", title: "Shown because Optimize for is set to Prize money", text: "$"}); }
  function dates(s) { /* "by 2026-11-28 (trade deadline)" -> "by Nov 28 (trade deadline)" */
    return String(s || "").replace(/\b(\d{4})-(\d\d)-(\d\d)\b/g, function (m, y, mo, d) {
      var dt = new Date(Date.UTC(+y, +mo - 1, +d));
      return isNaN(dt) ? m : dt.toLocaleDateString(undefined, {month: "short", day: "numeric", timeZone: "UTC"});
    });
  }
  function gameOf(week) { return state.plan.games.filter(function (g) { return g.week === week; })[0] || null; }
  function gameLabel(week) {
    var g = gameOf(week);
    if (!g) return "Week " + week;
    if (g.opp && g.opp.name) return "Week " + week + " vs " + g.opp.name;
    return "Week " + week + (g.phase === "playoffs" ? " (playoffs)" : "");
  }

  /* ---------- per-week chips: points gained, and the change in win chance where the game is known ---------- */
  function chip(week, gain, winText, why) {
    if (isNum(gain) && Math.abs(gain) < 0.05) winText = null; /* nothing moves this week */
    var dir = !isNum(gain) ? "na" : gain >= 0.05 ? "up" : gain <= -0.05 ? "down" : "flat";
    var g = gameOf(week);
    var label = gameLabel(week) + ": " + (isNum(gain) ? pts(gain) : "not available") + (winText ? ", " + winText : "") + (why ? ". " + why : "");
    var c = el("li", {class: "fw-chip", "data-dir": dir, title: label, "aria-label": label},
      el("span", {class: "fw-wk", text: "W" + week}),
      isNum(gain) ? el("b", {text: dir === "flat" ? "0.0" : signed(gain)}) : na(why || "A starter has no projection this week"),
      winText ? el("span", {class: "fw-win", text: winText}) : null);
    if (g && g.phase === "playoffs") c.setAttribute("data-playoff", "");
    return c;
  }
  function chipsOf(weeks, delta, games) { /* one chip per week left: my points gained, and my win chance where the game is known */
    var ul = el("ul", {class: "fw-chips", "aria-label": "Your gain by week"});
    weeks.forEach(function (w) {
      var gm = (games || []).filter(function (x) { return x.week === w; })[0], g = gameOf(w);
      var win = gm ? marginWords(gm.margin_before, gm.margin_after) : null;
      ul.appendChild(chip(w, delta[w], win, !win && g && !g.opp ? (g.opp_note || "Opponent not set yet, so no projected margin") : null));
    });
    return ul;
  }

  /* ---------- the league data behind a live card ---------- */
  function norm(s) { return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[.'’]/g, "").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "").replace(/[^a-z0-9]+/g, " ").trim(); }
  function posOf(p) { var x = String(p || "").toUpperCase(); return x === "DST" || x === "D/ST" ? "DEF" : x; }
  function keysOf(s) { return String(s || "").split(",").map(function (x) { return x.trim(); }).filter(Boolean); }
  function enginePlayer(key) { try { return window.DDF && DDF.engine && DDF.engine.player ? DDF.engine.player(key) : null; } catch (e) { return null; } }
  function nameOfKey(key) { var p = enginePlayer(key); return p && p.n ? p.n : "A player"; }
  function myKey() { return state.plan.me.team_key; }
  function matchedTeam(teamKey) { /* {engine key: stored player_id} for one team, from the bridge's roster match */
    var S = window.DDFStaging, out = {};
    ((S && S.matched && S.matched.teams) || []).forEach(function (tm) { if (tm.team_key === teamKey) (tm.players || []).forEach(function (p) { if (p.player_id) out[String(p.key)] = p.player_id; }); });
    return out;
  }
  function idsFor(keys, map, teamName) { /* stored ids for a card's engine keys, or the reason one is missing */
    var ids = [], miss = [];
    keys.forEach(function (k) { if (map[k]) ids.push(map[k]); else miss.push(nameOfKey(k)); });
    return miss.length ? {why: miss.join(", ") + (miss.length === 1 ? " is" : " are") + " not matched to a player on " + teamName + " in the league data"} : {ids: ids};
  }
  function dollarText(v) { return (v <= -0.005 ? "−$" : v >= 0.005 ? "+$" : "$") + Math.abs(v).toFixed(2); }
  function rosterName(teamKey, id) {
    var t = (state.data.summary.teams || []).filter(function (x) { return x.team_key === teamKey; })[0];
    var p = t ? (t.roster || []).filter(function (x) { return x.player_id === id; })[0] : null;
    return p ? p.name : "a player";
  }

  /* one live offer card -> {sig, run}: run() works the numbers out (DDFWeekly.tradeImpact), once per signature */
  function offerJob(card) {
    var give = keysOf(card.dataset.give), get = keysOf(card.dataset.receive), partner = card.dataset.partner || "";
    return {sig: "t|" + partner + "|" + give.join(",") + "|" + get.join(","), run: function () {
      var sm = state.data.summary, mine = matchedTeam(myKey());
      var teams = (sm.teams || []).filter(function (t) { return t.name === partner && t.team_key !== myKey(); });
      if (!teams.length) return {why: "The trading partner is not a team in the league data"};
      /* two teams can share a name: the partner is the one that holds every player you get */
      var pt = teams.filter(function (t) { var m = matchedTeam(t.team_key); return get.every(function (k) { return m[k]; }); })[0] || teams[0];
      var g = idsFor(give, mine, "your team"), r = idsFor(get, matchedTeam(pt.team_key), pt.name);
      if (g.why || r.why) return {why: g.why || r.why};
      if (!g.ids.length || !r.ids.length) return {why: "The card names no players on one side"};
      var imp = W.tradeImpact(sm, state.data.weekly, myKey(), pt.team_key, g.ids, r.ids, {sd: state.plan.spread && state.plan.spread.sd});
      var total = imp.sides[0].total_delta;
      return {kind: "offer", partner: pt.name, weeks: imp.weeks, delta: imp.sides[0].delta, their: imp.sides[1].delta, games: imp.games, total: total,
        /* priced only when every week has a number: a week left out would understate it */
        dollars: isNum(total) ? W.dollarsFor(state.plan, imp.sides[0].delta) : null,
        odds: isNum(total) ? W.oddsFor(state.plan, imp.sides[0].delta) : null,
        give: g.ids.map(function (id) { return rosterName(myKey(), id); }), get: r.ids.map(function (id) { return rosterName(pt.team_key, id); })};
    }};
  }
  function kdefCard(card) { var p = enginePlayer(String(card.dataset.add || "")), pos = posOf(p && p.pos); return pos === "K" || pos === "DEF"; }
  /* one live pickup card -> {sig, run} (DDFWeekly.addImpact, with the drop the live card names) */
  function pickupJob(card) {
    var add = String(card.dataset.add || ""), drop = String(card.dataset.drop || "");
    return {sig: "a|" + add + "|" + drop, run: function () {
      var sm = state.data.summary, p = enginePlayer(add);
      if (!p || !p.n) return {why: "this player is not in the page's player data"};
      var fa = (sm.free_agents || []).filter(function (f) { return norm(f.name) === norm(p.n) && posOf(f.position) === posOf(p.pos); })[0];
      if (!fa) return {why: "not in the league's free-agent list from the league data"};
      var dropId = null;
      if (drop) { dropId = matchedTeam(myKey())[drop] || null; if (!dropId) return {why: nameOfKey(drop) + ", the drop, is not matched to a player on your team in the league data"}; }
      var a = W.addImpact(sm, state.data.weekly, myKey(), fa, dropId, {plan: state.plan, sd: state.plan.spread && state.plan.spread.sd});
      if (!a) return {why: "the league data has no team for you"};
      return {kind: "pickup", weeks: a.weeks, delta: a.delta, games: a.games, total: a.total, dollars: isNum(a.total) ? a.dollars : null, odds: isNum(a.total) ? a.odds : null, rivals: a.rivals || [],
        /* the live card names no drop: with an open roster spot nobody goes; with a full roster addImpact counts the
           cheapest drop and the card says who */
        assumedDrop: !drop && a.drop ? a.drop.name : null,
        spots: ((sm.settings || {}).roster_positions || []).filter(function (x) { return !/^(IR|IR\+|NA|TAXI)$/i.test(String(x)); }).length || null};
    }};
  }

  /* ---------- the block inside a live card ---------- */
  function headLine(res) {
    /* Championship (default): season points = the change in title odds shown in projected-point units, then the plain
       projected points. Prize money: the expected $ first, tinted, with a "$" chip (Jeremy, 2026-11-29). */
    var p = el("p", {class: "fw-line"});
    if (state.usd) {
      var m = el("span", {class: "fw-money"}, moneyChip(), " ");
      m.appendChild(isNum(res.dollars) ? el("b", {"data-dir": res.dollars >= 0.005 ? "up" : res.dollars <= -0.005 ? "down" : "flat", text: dollarText(res.dollars)}) : na(NO_PROJ));
      m.appendChild(document.createTextNode(" expected prize money"));
      p.appendChild(m); p.appendChild(document.createTextNode(" · "));
    } else {
      p.appendChild(el("span", {class: "fw-lab", text: "Toward the championship: "}));
      var sp = res.odds && isNum(res.odds.season_points) ? res.odds.season_points : null;
      p.appendChild(sp === null ? na("No title odds for these weeks (the season could not be simulated)") : el("b", {"data-dir": sp >= 0.05 ? "up" : sp <= -0.05 ? "down" : "flat", title: "The change in your title odds, in projected-point units: each week's points weighted by what that week does for your championship chances (an average week = 1).", text: signed(sp) + " season points"}));
      p.appendChild(el("small", {class: "fw-def", text: " (your title odds, in points)"}));
      p.appendChild(document.createTextNode(" · "));
    }
    if (isNum(res.total)) p.appendChild(el("span", {text: signed(res.total)}));
    else p.appendChild(na(NO_PROJ));
    p.appendChild(document.createTextNode(" projected points, " + weeksText(res.weeks)));
    if (!state.usd && res.odds && isNum(res.odds.peak) && isNum(res.total) && Math.abs(res.total) >= 0.05) p.appendChild(el("small", {class: "fw-peak", text: " · counts most in week " + res.odds.peak}));
    return p;
  }
  function partnerFlags(res) { /* "plays you in week N": a trade that helps them that week is a trade against yourself */
    return (res.games || []).filter(function (g) { return g.is_partner; }).map(function (g) {
      var d = res.their ? res.their[g.week] : null;
      var tail = !isNum(d) ? "" : d >= 0.05 ? ": this trade adds " + d.toFixed(1) + " to their week " + g.week : d <= -0.05 ? ": this trade takes " + Math.abs(d).toFixed(1) + " off their week " + g.week : ": their week " + g.week + " does not change";
      return el("p", {class: "fw-flag", "data-dir": isNum(d) && d >= 0.05 ? "up" : "flat"}, el("b", {text: res.partner}), " plays you in week " + g.week + tail + ".");
    });
  }
  function block(res, sig) {
    var box = el("div", {class: "fw-enrich", "data-fw": sig, role: "group", "aria-label": "Weekly numbers for your Season Plan"});
    if (!res) { box.appendChild(el("p", {class: "fw-line fw-wait", text: "Weekly numbers: working…"})); return box; }
    if (res.why) { box.appendChild(el("p", {class: "fw-line"}, "Weekly numbers: ", na(res.why), " (" + res.why + ")")); return box; }
    box.appendChild(headLine(res));
    if (res.kind === "offer") partnerFlags(res).forEach(function (f) { box.appendChild(f); });
    box.appendChild(chipsOf(res.weeks, res.delta, res.games));
    if (res.kind === "pickup") { /* the long notes: one collapsed line, its open state kept across live redraws */
      var key = sig.replace(/^wait:/, "");
      var more = el("details", {class: "fw-more-notes", open: !!state.open[key], ontoggle: function () { state.open[key] = more.open; }},
        el("summary", {text: res.assumedDrop ? "Drop counted, other teams and FAAB" : "Other teams and FAAB"}));
      if (res.assumedDrop) more.appendChild(el("p", {class: "fw-rivals", text: "Your roster is full in the league data" + (res.spots ? " (" + res.spots + " of " + res.spots + " spots, K and DEF included)" : "") + ", so a pickup needs a drop: these numbers drop " + res.assumedDrop + ", your cheapest by weekly projections. The card above counts an open spot because it cannot see your K and DEF."}));
      more.appendChild(rivalsLine(res));
      box.appendChild(more);
    }
    return box;
  }
  /* the sort ranks by the objective: expected $ (Prize money) or the odds-weighted gain (Wins & title) */
  function sortValue(res) { var v = res && !res.why ? (state.usd ? res.dollars : res.odds ? res.odds.value : res.total) : null; return isNum(v) ? v : null; }
  function apply(card, job) {
    var done = Object.prototype.hasOwnProperty.call(state.cache, job.sig), res = done ? state.cache[job.sig] : null;
    var want = (done ? "" : "wait:") + job.sig, old = card.querySelector(".fw-enrich");
    if (old && old.getAttribute("data-fw") === want) return done;
    if (old) old.remove();
    card.appendChild(block(res, want)); /* the foot of the card, after all the live card content */
    var v = sortValue(res);
    if (v === null) card.removeAttribute("data-fw-value"); else card.setAttribute("data-fw-value", String(v));
    if (!done && !state.queued[job.sig]) { state.queued[job.sig] = true; state.queue.push(job); }
    return done;
  }

  /* ---------- sort: our option in the live control, the cards reordered inside each live list ---------- */
  function sortSelect() { return document.getElementById("sort"); }
  function ourSort() { var s = sortSelect(); return !!s && s.value === SORT_VALUE; }
  function addSortOption() { /* the last option in the live control; never selected here, and the live Reset is left alone */
    var sel = sortSelect();
    if (!sel || sel.querySelector('option[value="' + SORT_VALUE + '"]')) return;
    sel.appendChild(el("option", {value: SORT_VALUE, text: "Helps your season most"}));
    // our own line in the live Sort info popover, after the live #sort-note (the live page rewrites that note's text on
    // every render, so a line inside it would vanish)
    var note = document.getElementById("sort-note");
    if (note && !document.querySelector("[data-fw-note]")) note.insertAdjacentElement("afterend", el("span", {"data-fw-note": "", class: "fw-sortnote", role: "note", text: "NEW · Helps your season most: " + (state.usd ? "expected prize money from weekly projections, each week's points priced by what that game is worth in prize money (Optimize for: Prize money)." : "the change in your chance of winning the league championship, from the projected points a move adds to your best lineup each week (Optimize for: Championship).") + " It orders the offers listed in each section, and the waiver pickups."}));
  }
  /* Only while our option is picked. Each card is stamped with its live position before the first move, so a live sort
     gets the live order back exactly, also in a list the live page does not redraw on a sort change (the pickups). */
  function cardsOf(box) { return [].filter.call(box.children, function (c) { return c.matches("[data-offer],[data-pickup]"); }); }
  function place(box, cards, order) {
    if (order.every(function (c, i) { return c === cards[i]; })) return;
    var focus = document.activeElement && box.contains(document.activeElement) ? document.activeElement : null;
    var after = cards[cards.length - 1].nextSibling; /* the cards keep their place among the list's other children */
    order.forEach(function (c) { c.classList.add("fw-moved"); box.insertBefore(c, after); });
    if (focus) focus.focus();
  }
  function reorder(box) {
    var cards = cardsOf(box);
    if (cards.length < 2 || cards.some(function (c) { var b = c.querySelector(".fw-enrich"); return !c.hasAttribute("data-fw-skip") && (!b || /^wait:/.test(b.getAttribute("data-fw"))); })) return;
    if (!cards.some(function (c) { return c.hasAttribute("data-fw-live"); })) cards.forEach(function (c, i) { c.setAttribute("data-fw-live", String(i)); });
    var val = function (c) { var v = c.getAttribute("data-fw-value"); return v === null ? -Infinity : +v; };
    var live = function (c) { return +c.getAttribute("data-fw-live"); };
    place(box, cards, cards.slice().sort(function (a, b) { return val(b) - val(a) || live(a) - live(b); })); /* no number: last, in the live order */
  }
  function restore(box) { /* a live sort is picked: put back any list we reordered */
    var cards = cardsOf(box);
    if (!cards.some(function (c) { return c.hasAttribute("data-fw-live"); })) return;
    var live = function (c) { return +c.getAttribute("data-fw-live"); };
    place(box, cards, cards.slice().sort(function (a, b) { return live(a) - live(b); }));
    cards.forEach(function (c) { c.removeAttribute("data-fw-live"); });
  }

  /* ---------- one pass over the live cards: safe to run any number of times ---------- */
  var observer = null;
  function pass() {
    if (!state.plan) return;
    var pending = 0, best = null;
    [].forEach.call(document.querySelectorAll("[data-offer]"), function (card) {
      var job = offerJob(card);
      if (!apply(card, job)) { pending++; return; }
      var res = state.cache[job.sig], v = sortValue(res);
      // the trade line names only a Natural fit offer (at least 2 public charts even or better for them, both sides gain)
      if (card.getAttribute("data-cls") === "natural" && v !== null && v > 0 && (!best || v > best.v)) best = {v: v, res: res, sig: job.sig};
    });
    [].forEach.call(document.querySelectorAll("[data-pickup]"), function (card) {
      // K and DEF pickups get no weekly block and no Season Plan rank (Jeremy, 2026-11-29: DDF does not evaluate kickers
      // and defenses in the trade tool); the live card itself stays as it is, and our sort leaves it last in live order
      if (kdefCard(card)) { card.setAttribute("data-fw-skip", ""); var o = card.querySelector(".fw-enrich"); if (o) o.remove(); card.removeAttribute("data-fw-value"); return; }
      if (!apply(card, pickupJob(card))) pending++;
    });
    [].forEach.call(document.querySelectorAll(".find-page .pkgs"), ourSort() ? reorder : restore);
    if (!pending) setBest(best);
    if (observer) observer.takeRecords(); /* our own writes are not a redraw */
    if (state.queue.length && !state.running) { state.running = true; work(); }
  }
  /* The numbers: a screen of cards is worked out at once (under a millisecond per offer), so the block and the order are
     there before the cards paint. A long list (Show 200) goes on in short turns so the page stays responsive. */
  function work() {
    var until = Date.now() + 40;
    while (state.queue.length && Date.now() < until) {
      var job = state.queue.shift(), res;
      try { res = job.run(); } catch (e) { res = {why: "the weekly numbers could not be worked out: " + String((e && e.message) || e)}; }
      state.cache[job.sig] = res; delete state.queued[job.sig];
    }
    if (state.queue.length) { setTimeout(work, 0); return; }
    state.running = false;
    pass();
  }
  function watch() {
    var page = document.querySelector("main.find-page") || document.querySelector("main");
    if (!page || observer) return;
    var mine = function (n) { return n && n.nodeType === 1 && (n.closest("#fw-root") || n.closest(".fw-enrich")); };
    observer = new MutationObserver(function (recs) {
      if (recs.every(function (r) { return mine(r.target); })) return;
      pass();
    });
    observer.observe(page, {childList: true, subtree: true});
    var sel = sortSelect(); /* the pickups are not redrawn on a sort change: our own pass puts their order right */
    if (sel) sel.addEventListener("change", function () { setTimeout(pass, 0); });
  }

  /* ---------- panel 1: Your moves, in time order ---------- */
  /* The trade line is the live offer card with the highest expected $ (the cards listed below), by the trade deadline. */
  function tradeMove() {
    var dl = state.data.summary.settings && state.data.summary.settings.trade_deadline, b = state.best;
    if (!b || !W.tradeOpen(dl)) return []; /* nothing to do once the deadline day has passed */
    var r = b.res;
    return [{week: null, kind: "trade", when: "by " + dl.date + " (trade deadline)", when_sort: 0, gain: r.total,
      text: "Trade window: best Natural fit offer below, " + r.give.join(" and ") + " for " + r.get.join(" and ") + " with " + r.partner,
      money: state.usd && isNum(r.dollars) ? r.dollars : null}];
  }
  function setBest(best) { /* redraw the panel only when the best offer changes */
    var sig = best ? best.sig : null;
    if (sig === state.bestSig) return;
    state.best = best; state.bestSig = sig;
    if (state.movesBox) renderMoves(state.movesBox);
  }
  function movesList() {
    /* The planner aims an add at each game it helps; one line per player, at its first deadline. */
    var seen = {}, out = [];
    state.moves.concat(tradeMove()).sort(function (a, b) { return a.when_sort - b.when_sort; }).forEach(function (m) {
      var pid = m.kind === "add" ? m.player_id : null;
      if (pid && seen[pid]) { seen[pid].also.push(m.week); return; }
      var row = {m: m, also: []};
      if (pid) seen[pid] = row;
      out.push(row);
    });
    return out;
  }
  function renderMoves(box) {
    box.textContent = "";
    var rows = movesList();
    if (state.movesCount) state.movesCount.textContent = "Your moves, in time order (" + rows.length + ")";
    if (!rows.length) { box.appendChild(el("p", {class: "muted", text: "No timed moves right now: your best lineup is set, no available player adds a point or more in any game left, and no offer listed below adds to your games left."})); return; }
    box.appendChild(el("p", {class: "muted", text: "What to do and by when, from weekly projections for the games you have left. The first deadline comes first."}));
    var ol = el("ol", {class: "fw-movelist"});
    rows.forEach(function (r, i) {
      var m = r.m, gainText = isNum(m.gain) ? pts(m.gain) : null;
      var scope = m.kind === "trade" ? "over the weeks left" : m.week != null ? "in week " + m.week : "";
      var li = el("li", {hidden: !state.showAllMoves && i >= MOVES_SHOWN},
        el("span", {class: "fw-when", text: dates(m.when)}),
        el("span", {class: "fw-kind", "data-kind": m.kind, text: KINDS[m.kind] || m.kind}),
        el("span", {class: "fw-what"}, el("span", {text: dates(m.text)}),
          isNum(m.money) ? el("span", {class: "fw-money"}, " (", moneyChip(), " " + dollarText(m.money) + " expected prize money)") : null,
          r.also.length ? el("small", {text: "Also helps week" + (r.also.length > 1 ? "s " : " ") + r.also.join(", ") + "."}) : null),
        el("span", {class: "fw-gain"}, gainText ? el("b", {"data-dir": m.gain > 0 ? "up" : m.gain < 0 ? "down" : "flat", text: gainText}) : na("The planner has no point figure for this move"),
          scope ? el("small", {text: scope}) : null));
      ol.appendChild(li);
    });
    box.appendChild(ol);
    if (rows.length > MOVES_SHOWN) box.appendChild(el("button", {type: "button", class: "fw-more", "aria-expanded": String(state.showAllMoves),
      text: state.showAllMoves ? "Show fewer" : "Show all " + rows.length + " moves", onclick: function () { state.showAllMoves = !state.showAllMoves; renderMoves(box); }}));
  }

  /* who else this pickup helps, with their FAAB and waiver priority: context for a bid, never a bid */
  function rivalsLine(a) {
    var team = (state.data.summary.teams || []).filter(function (t) { return t.team_key === myKey(); })[0] || {};
    var num = function (x) { return x === null || x === undefined || x === "" || !isFinite(+x) ? null : +x; };
    var me = {faab: num(team.faab_remaining), waiver_priority: num(team.waiver_priority)}, rv = a.rivals || [];
    var st = ((window.DDFStaging && window.DDFStaging.summary) || {}).settings || {}, noFaab = st.waiver_type && st.waiver_type !== "faab";
    var money = function (x) { return isNum(x) ? "$" + Math.round(x) : noFaab ? "no FAAB" : "FAAB unknown"; };
    var mine = "You have " + money(me.faab) + (isNum(me.waiver_priority) ? ", waiver priority " + me.waiver_priority : "") + ".";
    if (!rv.length) return el("p", {class: "fw-rivals", text: "No other team's lineup gains a point or more from him. " + mine});
    /* a rival's gain is before any drop (yours counts your cheapest drop), so the line says so */
    return el("p", {class: "fw-rivals", text: "Also helps, before any drop: " + rv.map(function (r) {
      return r.name + " " + (isNum(r.gain) ? "+" + r.gain.toFixed(1) : "— (" + (r.why || "a week has no projection") + ")") + " (" + money(r.faab) + (isNum(r.waiver_priority) ? ", priority " + r.waiver_priority : "") + ")";
    }).join("; ") + ". " + mine});
  }
  /* ---------- mount ---------- */
  function mount() {
    var main = document.querySelector("main.find-page") || document.querySelector("main") || document.body;
    var old = document.getElementById("fw-root"); if (old) old.remove();
    var root = el("div", {id: "fw-root", class: "fw"});
    /* after the live page's intro, before the live filters: one collapsed line, so the live content keeps its place */
    var anchor = main.querySelector(".pw-flagrow") || main.querySelector(".find-chiprow") || main.querySelector("#find-filters");
    if (anchor && anchor.parentNode === main) main.insertBefore(root, anchor); else main.insertBefore(root, main.children[1] || null);
    return root;
  }
  function message(root, strong, text) { root.textContent = ""; root.appendChild(el("div", {class: "flag fw-msg", role: "status"}, el("strong", {text: strong}), " " + text)); }
  function start(data) {
    var root = mount();
    if (!W) return message(root, "Weekly planner did not load.", "Your moves and the weekly numbers on the cards need weekly.js. The rest of the page is not affected.");
    if (!data || !data.summary) return message(root, "No stored league.", "Your moves and the weekly numbers on the cards need your connected league.");
    if (!data.weekly) return message(root, "Weekly projections are not available.", ((window.DDFStaging && DDFStaging.weeklyError) || "The weekly read failed.") + " Your moves and the weekly numbers on the cards need them; the rest of the page is not affected.");
    state.data = data;
    message(root, "Working out your moves…", "Reading weekly projections for the games you have left.");
    setTimeout(function () {
      try {
        state.obj = S && S.objective ? S.objective() : "championship"; /* "Optimize for" (Jeremy, 2026-11-29), default Championship */
        state.plan = W.plan(data.summary, data.weekly, {objective: state.obj});
        state.usd = state.obj === "money" && state.plan.games.some(function (g) { return isNum(g.dollars_per_point); });
        /* the planner's timed moves; its own trade ideas are not used (no acceptance test is passed, so it offers none) */
        state.moves = W.recommendations(data.summary, data.weekly, myKey(), {plan: state.plan, objective: state.obj}).moves_in_time.filter(function (m) { return m.kind !== "trade"; });
      } catch (e) { state.plan = null; return message(root, "Your moves could not be worked out.", String((e && e.message) || e)); }
      root.textContent = "";
      state.movesBox = el("div", {class: "fw-moves"});
      state.movesCount = el("span", {text: "Your moves, in time order"});
      var panel = el("details", {class: "fw-panel"}, /* closed by default */
        el("summary", {}, el("span", {class: "fw-new", text: "NEW"}), el("span", {"aria-hidden": "true", text: " · "}), state.movesCount),
        state.movesBox);
      root.appendChild(panel);
      panel.appendChild(el("p", {class: "muted fw-below", text: "On the offer and pickup cards below, the “" + (state.usd ? "expected prize money" : "Toward the championship") + "” lines come from weekly projections only, never DDF Value." + (state.usd ? "" : " Season points are the change in your chance of winning the championship, written in projected-point units: a point in an average week left counts 1, a point in a week that decides more of your title odds (usually the playoffs) counts more.") + " Each chip is one week left: points gained in your best lineup, and your projected margin in that game before → after, where the opponent is known." + (data.mock ? " Sample data: an invented league." : "")}));
      renderMoves(state.movesBox);
      addSortOption(); watch(); pass();
    }, 30);
  }

  var S = window.DDFStaging;
  if (S && S.ready && typeof S.ready.then === "function") S.ready.then(function (d) { start({summary: d.summary, weekly: d.weekly, mock: false}); });
  else if (MOCK) { /* local preview without the bridge: an invented league, the moves panel only (no live cards to enrich) */
    fetch(new URL("plan-sample-find.json", SELF || location.href)).then(function (r) { return r.json(); })
      .then(function (d) { start({summary: d.summary, weekly: d.weekly, mock: true}); })
      .catch(function () { message(mount(), "Sample data did not load.", "plan-sample-find.json is served by the local harness only."); });
  }
})();
