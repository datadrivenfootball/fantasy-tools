// JEG-1622: shared QB pool note helper.
// The Settings page (app/next/settings.html) and the Values page (app/next/values.html)
// call this to get the note text. The rule lives here once.
//
// Returns the note string when the lineup needs more QB starters than the NFL has teams
// (QB slots × teams > 32), or "" when the note should be hidden.
(function (root) {
  "use strict";
  var NFL_TEAMS = 32;
  root.DDFQbPoolNote = function (qb, teams) {
    var n = qb | 0, t = teams | 0, need = n * t;
    return need > NFL_TEAMS
      ? need + " QB starters are needed (" + n + " QB at " + t + " teams) and the NFL has " + NFL_TEAMS + " teams. The last starters are priced low. This note does not change any values."
      : "";
  };
}(window));
