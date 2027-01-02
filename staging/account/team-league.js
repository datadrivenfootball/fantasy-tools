/* DDF staging: "Season standing and odds", a NEW table under Team › "How the league compares" (JEG-1736).
 * Jeremy, 2026-11-28: "We are enriching, not replacing." The live table is not touched: no added columns, no classes,
 * no styles. This is a separate <details> placed straight after the live section, so nothing above it moves; it is
 * closed at every width, so twelve more rows never push the page's Back / Next row down.
 * Columns: Team, W-L, Waiver budget, Posture. No percentages on the trade pages (Jeremy, 2026-11-29): playoff and
 * title odds are on the Season Plan page only, so this panel says the outlook in words and links there. Odds are DDFWeekly.plan(...).standings; W-L and FAAB are
 * summary.teams[]. Posture is the playoff-odds band in plain words (lead's audit item 5, 2026-11-28, relaying
 * the JEG-1737 spec: stake-based wording, no arbitrary labels) and the note under the table gives the ranges. Missing is "—" with its reason, never 0.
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

  var data = null; /* {teams: [team], fine: string, planError: string|null} */
  var COLS = [
    {key: "wl", head: "W-L", info: "Win-loss record, as the league's platform had it when the league data was pulled."},
    {key: "faab", head: "WAIVER BUDGET", info: "Waiver budget left, as the league's platform had it when the league data was pulled."}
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
    var noOdds = plan && plan.sim && plan.sim.playoff_p === null && plan.sim.reason ? "Playoff odds are not available: " + plan.sim.reason : null;
    var fine = noOdds ? "Posture is not available: " + plan.sim.reason + "." : plan
      ? "Posture comes from " + (runs || "many") + " simulated seasons, each game from weekly player projections" +
        (sb && sb.rescored === false ? " in each source's default scoring (your league's settings are not in the data)" : " rescored with your league's scoring settings" + (sb && (sb.missing || []).length ? " (not counted: " + sb.missing.join(", ") + ")" : "")) +
        "; games independent, tiebreak points for. DDF Value is not used. The playoff and title odds themselves are on the Season Plan page."
      : "Posture is not available: " + planError + ".";
    fine += " W-L and waiver budget left are as " + platformName() + " had them when the league data was pulled. A dash (—) means the number is missing, not zero.";
    fine += " Posture is how often the team makes the playoffs in those seasons, not a judgement: in = nearly always, likely = most of the time, bubble = somewhere near even, long shot = now and then, out = almost never.";
    return {teams: teams, fine: fine, planError: planError, noOdds: noOdds};
  }

  function posture(p) { return p >= 0.99 ? "in" : p >= 0.75 ? "likely" : p >= 0.25 ? "bubble" : p >= 0.01 ? "long shot" : "out"; }
  function row(t) {
    var noOdds = data.planError || data.noOdds || "This team is not in the simulation";
    function td(key, child) { return el("td", {class: "tl-num tl-" + key}, child); }
    return el("tr", {class: t.mine ? "tl-mine" : null},
      el("th", {scope: "row", class: "tl-team"}, t.name || "Unnamed team", t.mine ? el("span", {class: "tl-you", text: "You"}) : null),
      td("wl", isNum(t.wins) && isNum(t.losses) ? t.wins + "-" + t.losses + (t.ties ? "-" + t.ties : "") : na("Record not read from the league")),
      td("faab", isNum(t.faab) ? "$" + t.faab : noFaab() ? na("This league has no waiver budget") : na("Waiver budget not read from the league")),
      el("td", {class: "tl-posture"}, isNum(t.playoff_p) ? posture(t.playoff_p) : na(noOdds)));
  }
  function render() {
    var head = el("tr", {}, el("th", {scope: "col", text: "TEAM"}));
    COLS.forEach(function (c) { head.appendChild(el("th", {scope: "col", class: "tl-num", title: c.info, text: c.head})); });
    head.appendChild(el("th", {scope: "col", title: "The playoff-odds range in words", text: "POSTURE"}));
    var body = el("tbody");
    data.teams.forEach(function (t) { body.appendChild(row(t)); });
    var det = el("details", {class: "card tl-season", id: "team-league"},
      el("summary", {}, el("span", {class: "tl-new", text: "NEW"}), el("span", {class: "tl-sum", text: "Season standing: W-L, waiver budget and playoff posture for every team"})),
      el("div", {class: "table-wrap"}, el("table", {class: "tl-table"},
        el("caption", {class: "tl-sr", text: "Every team's record, waiver budget left and playoff posture"}), el("thead", {}, head), body)),
      el("p", {class: "tl-fine", text: data.fine}),
      el("p", {class: "tl-fine"}, el("a", {href: S.url("plan.html" + (S.league ? "?league=" + encodeURIComponent(S.league.id) : "")), text: "Playoff and title odds: Season Plan"})));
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
