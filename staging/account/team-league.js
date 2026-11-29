/* DDF staging: "Season standing and odds", a NEW table under Team › "How the league compares" (JEG-1736).
 * Jeremy, 2026-11-28: "We are enriching, not replacing." The live table is not touched: no added columns, no classes,
 * no styles. This is a separate <details> placed straight after the live section, so nothing above it moves; it is
 * open on a wide screen and closed on a phone, where twelve more rows would push the page's Back / Next row down.
 * Columns: Team, W-L, Playoffs, Title, FAAB, Posture. Odds are DDFWeekly.plan(...).standings; W-L and FAAB are
 * summary.teams[]. Posture is the playoff-odds band in plain words (JEG-1737 ruling: stake-based wording, no
 * arbitrary labels) and the note under the table gives the ranges. Missing is "—" with its reason, never 0.
 * Text is written with textContent. Loaded by league-bridge.js (data-add) once the live page has its league. */
(function () {
  "use strict";
  var S = window.DDFStaging;
  if (!S) return;
  var isNum = function (x) { return typeof x === "number" && isFinite(x); };
  function summaryOf() { var S = window.DDFStaging; return (S && S.summary) || {}; }
  function platformName() { var p = String(summaryOf().platform || ""); return {yahoo: "Yahoo", espn: "ESPN", sleeper: "Sleeper"}[p] || "the league's platform"; }
  function noFaab() { var st = summaryOf().settings || {}; return st.waiver_type && st.waiver_type !== "faab"; }
  function el(tag, attrs) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (attrs[k] == null) return;
      if (k === "text") n.textContent = attrs[k]; else if (k === "class") n.className = attrs[k]; else n.setAttribute(k, attrs[k]);
    });
    for (var i = 2; i < arguments.length; i++) { var c = arguments[i]; if (c != null && c !== false) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c); }
    return n;
  }
  function na(reason) { return el("span", {class: "tl-na", title: reason, "aria-label": "Not available. " + reason, text: "—"}); }
  function pct(p, reason) {
    if (!isNum(p)) return na(reason);
    var v = Math.round(p * 100);
    return v === 0 && p > 0 ? "<1%" : v === 100 && p < 1 ? ">99%" : v + "%";
  }

  var data = null; /* {teams: [team], fine: string, planError: string|null} */
  var COLS = [
    {key: "wl", head: "W-L", info: "Win-loss record, as the league's platform had it when the league data was pulled."},
    {key: "playoffs", head: "PLAYOFFS", info: "Share of simulated seasons in which this team makes the playoffs."},
    {key: "title", head: "TITLE", info: "Share of simulated seasons in which this team wins the championship. Shown only when the full bracket can be played out."},
    {key: "faab", head: "FAAB", info: "Waiver budget left, as the league's platform had it when the league data was pulled."}
  ];

  function build(d) {
    var plan = null, planError = null;
    if (!d.weekly) planError = "Weekly projections could not be read" + (S.weeklyError ? ": " + S.weeklyError : "");
    else if (!window.DDFWeekly || typeof window.DDFWeekly.plan !== "function") planError = "The weekly planner did not load";
    else { try { plan = window.DDFWeekly.plan(d.summary, d.weekly, {myTeamKey: d.league.my_team_key}); } catch (e) { planError = e.message || String(e); } }
    var st = {};
    ((plan && plan.standings) || []).forEach(function (s) { st[s.team_key] = s; });
    var teams = (d.summary.teams || []).map(function (t) {
      var s = st[t.team_key] || null, own = t.standings || {};
      return {key: t.team_key, mine: t.team_key === d.league.my_team_key, name: t.name, wins: s ? s.wins : own.wins, losses: s ? s.losses : own.losses, ties: s ? s.ties : own.ties,
        playoff_p: s ? s.playoff_p : null, title_p: s ? s.title_p : null, faab: t.faab_remaining, odds: !!s};
    });
    var order = {};
    ((plan && plan.standings) || []).forEach(function (x, i) { order[x.team_key] = i; });
    teams = teams.map(function (t, i) { return {t: t, i: i}; }).sort(function (a, b) { /* the planner's standings order; teams it lacks keep their place after */
      var x = order[a.t.key], y = order[b.t.key];
      return (x === undefined ? 1e6 + a.i : x) - (y === undefined ? 1e6 + b.i : y);
    }).map(function (o) { return o.t; });
    var runs = plan && plan.sim && isNum(plan.sim.runs) ? plan.sim.runs.toLocaleString("en-US") : null;
    var sb = d.weekly && d.weekly.scoring_basis;
    var fine = plan
      ? "Playoffs and Title are each team's chance: " + (runs || "many") + " simulated seasons, each game from weekly player projections" +
        (sb && sb.rescored === false ? " in each source's default scoring (your league's settings are not in the data)" : " rescored with your league's scoring settings") +
        "; games independent, tiebreak points for. Title odds need the full bracket. DDF Value is not used."
      : "Playoffs and Title odds are not available: " + planError + ".";
    fine += " W-L and FAAB (waiver budget left) are as " + platformName() + " had them when the league data was pulled. A dash (—) means the number is missing, not zero.";
    fine += " Posture is the playoff-odds range, not a judgement: in 99% or more, likely 75 to 99%, bubble 25 to 75%, long shot 1 to 25%, out under 1%.";
    return {teams: teams, fine: fine, planError: planError};
  }

  function posture(p) { return p >= 0.99 ? "in" : p >= 0.75 ? "likely" : p >= 0.25 ? "bubble" : p >= 0.01 ? "long shot" : "out"; }
  function row(t) {
    var noOdds = data.planError || "This team is not in the simulation";
    function td(key, child) { return el("td", {class: "tl-num tl-" + key}, child); }
    return el("tr", {class: t.mine ? "tl-mine" : null},
      el("th", {scope: "row", class: "tl-team"}, t.name || "Unnamed team", t.mine ? el("span", {class: "tl-you", text: "You"}) : null),
      td("wl", isNum(t.wins) && isNum(t.losses) ? t.wins + "-" + t.losses + (t.ties ? "-" + t.ties : "") : na("Record not read from the league")),
      td("playoffs", pct(t.playoff_p, noOdds)),
      td("title", pct(t.title_p, t.odds ? "Title odds need the full bracket, and the playoff weeks are not all in the data" : noOdds)),
      td("faab", isNum(t.faab) ? "$" + t.faab : noFaab() ? na("This league has no FAAB") : na("FAAB not read from the league")),
      el("td", {class: "tl-posture"}, isNum(t.playoff_p) ? posture(t.playoff_p) : na(noOdds)));
  }
  function render() {
    var head = el("tr", {}, el("th", {scope: "col", text: "TEAM"}));
    COLS.forEach(function (c) { head.appendChild(el("th", {scope: "col", class: "tl-num", title: c.info, text: c.head})); });
    head.appendChild(el("th", {scope: "col", title: "The playoff-odds range in words", text: "POSTURE"}));
    var body = el("tbody");
    data.teams.forEach(function (t) { body.appendChild(row(t)); });
    var det = el("details", {class: "card tl-season", id: "team-league"},
      el("summary", {}, el("span", {class: "tl-new", text: "NEW"}), el("span", {class: "tl-sum", text: "Season standing and odds: W-L, playoffs, title, FAAB and posture for every team"})),
      el("div", {class: "table-wrap"}, el("table", {class: "tl-table"},
        el("caption", {class: "tl-sr", text: "Every team's record, playoff and title odds, waiver budget left and posture"}), el("thead", {}, head), body)),
      el("p", {class: "tl-fine", text: data.fine}));
    det.open = !!(window.matchMedia && window.matchMedia("(min-width:761px)").matches);
    return det;
  }

  function section() {
    var h = document.getElementById("cmp-title");
    return h ? h.closest("section") : null;
  }
  var node = null;
  function apply() {
    var sec = section();
    if (!sec || !data) return;
    node = node || render();
    if (sec.nextElementSibling !== node) sec.insertAdjacentElement("afterend", node); /* after the live section, never inside it */
  }

  S.ready.then(function (d) {
    data = build(d);
    apply();
    /* Put it back if the live page ever redraws the block around its table. Only the parent's own child list is
       watched, so the live table's redraws (select, sort) do not come through here. */
    var sec = section(), root = sec && sec.parentNode;
    if (root) new MutationObserver(apply).observe(root, {childList: true});
  });
})();
