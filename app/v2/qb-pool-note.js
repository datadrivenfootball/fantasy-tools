// JEG-1622: shared QB pool note helper.
// The Settings page (app/next/settings.html) and the Values page (app/next/values.html)
// call this to get the note text. The rule lives here once.
//
// Returns the note string when the lineup needs more QB starters than the NFL has teams
// (QB slots × teams > 32), or "" when the note should be hidden.
(function (root) {
  "use strict";
  var NFL_TEAMS = 32;
  /*<public>// JEG-2161: the public site has no values for some leagues, so it says how starters are priced only when they are.
  function priced(qb, teams) {
    var E = root.DDF && root.DDF.engine, s = E && E.settings();
    return !!s && E.status().state === "ready" && s.roster.QB === qb && s.teams === teams;
  }
  </public>*/
  root.DDFQbPoolNote = function (qb, teams) {
    var n = qb | 0, t = teams | 0, need = n * t;
    return need > NFL_TEAMS
      ? need + " QB starters are needed (" + n + " QB at " + t + " teams) and the NFL has " + NFL_TEAMS + " teams. "
        + /*<private>*/"The last starters are priced low. "/*</private>*//*<public>(priced(n, t) ? "The last starters are priced low. " : "")</public>*/
        + "This note does not change any values."
      : "";
  };
}(window));
