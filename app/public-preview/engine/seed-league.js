/* Example league seed for the public wireframe site (JEG-1730). Load before site.js on every page.
 * First open in a browser: writes the example league (your team + Teams 03, 07, 10, week 12) as the saved league
 * (localStorage ddf.v2.workspaces, the store site.js, ddf-league.js and DDF.engine.league() read) and this tab's
 * available players (sessionStorage ddf:available). The marker ddf.fid.seed is not on Start fresh's clear lists, so
 * Start fresh empties the league and it stays empty. A new tab re-adds only the available list, and only while the
 * seeded league is still the saved one. */
(function () {
  "use strict";
  var MARK = "ddf.fid.seed", VERSION = "w12-1", WS_KEY = "ddf.v2.workspaces", LEAGUE_ID = "league-example-w12";
  var TEAMS = [{"name": "Your team", "entries": [{"key": "869", "name": "Josh Allen", "pos": "QB", "team": "BUF"}, {"key": "1666", "name": "Bo Nix", "pos": "QB", "team": "DEN"}, {"key": "2227", "name": "Jahmyr Gibbs", "pos": "RB", "team": "DET"}, {"key": "1934", "name": "Rachaad White", "pos": "RB", "team": "WAS"}, {"key": "751", "name": "Rhamondre Stevenson", "pos": "RB", "team": "NE"}, {"key": "1164", "name": "Keaton Mitchell", "pos": "RB", "team": "LAC"}, {"key": "3247", "name": "Jaxon Smith-Njigba", "pos": "WR", "team": "SEA"}, {"key": "71", "name": "Stefon Diggs", "pos": "WR", "team": "WAS"}, {"key": "885", "name": "George Pickens", "pos": "WR", "team": "DAL"}, {"key": "1338", "name": "Antonio Williams", "pos": "WR", "team": "WAS"}, {"key": "3315", "name": "Malachi Fields", "pos": "WR", "team": "NYG"}, {"key": "3133", "name": "Trey McBride", "pos": "TE", "team": "ARI"}, {"key": "260", "name": "Dalton Schultz", "pos": "TE", "team": "HOU"}]}, {"name": "Team 03", "entries": [{"key": "1311", "name": "Joe Burrow", "pos": "QB", "team": "CIN"}, {"key": "306", "name": "Jared Goff", "pos": "QB", "team": "DET"}, {"key": "171", "name": "Jeremiyah Love", "pos": "RB", "team": "ARI"}, {"key": "3364", "name": "Ashton Jeanty", "pos": "RB", "team": "LV"}, {"key": "1107", "name": "Breece Hall", "pos": "RB", "team": "NYJ"}, {"key": "4589", "name": "Jaylen Warren", "pos": "RB", "team": "PIT"}, {"key": "3993", "name": "Chris Olave", "pos": "WR", "team": "NO"}, {"key": "4493", "name": "Nico Collins", "pos": "WR", "team": "HOU"}, {"key": "4474", "name": "Tee Higgins", "pos": "WR", "team": "CIN"}, {"key": "66", "name": "Davante Adams", "pos": "WR", "team": "LAR"}, {"key": "51", "name": "Brock Bowers", "pos": "TE", "team": "LV"}, {"key": "1354", "name": "Tucker Kraft", "pos": "TE", "team": "GB"}, {"key": "4617", "name": "Zach Charbonnet", "pos": "RB", "team": "SEA"}]}, {"name": "Team 07", "entries": [{"key": "506", "name": "Lamar Jackson", "pos": "QB", "team": "BAL"}, {"key": "327", "name": "Baker Mayfield", "pos": "QB", "team": "TB"}, {"key": "217", "name": "Bijan Robinson", "pos": "RB", "team": "ATL"}, {"key": "2606", "name": "D'Andre Swift", "pos": "RB", "team": "CHI"}, {"key": "1063", "name": "Kyren Williams", "pos": "RB", "team": "LAR"}, {"key": "3862", "name": "Chase Brown", "pos": "RB", "team": "CIN"}, {"key": "303", "name": "CeeDee Lamb", "pos": "WR", "team": "DAL"}, {"key": "3892", "name": "Justin Jefferson", "pos": "WR", "team": "MIN"}, {"key": "3843", "name": "Christian Watson", "pos": "WR", "team": "GB"}, {"key": "2634", "name": "Ladd McConkey", "pos": "WR", "team": "LAC"}, {"key": "3672", "name": "Sam LaPorta", "pos": "TE", "team": "DET"}, {"key": "4485", "name": "Dallas Goedert", "pos": "TE", "team": "PHI"}, {"key": "1198", "name": "Tank Bigsby", "pos": "RB", "team": "PHI"}]}, {"name": "Team 10", "entries": [{"key": "625", "name": "Jalen Hurts", "pos": "QB", "team": "PHI"}, {"key": "3594", "name": "Patrick Mahomes", "pos": "QB", "team": "KC"}, {"key": "1110", "name": "James Cook", "pos": "RB", "team": "BUF"}, {"key": "337", "name": "Bucky Irving", "pos": "RB", "team": "TB"}, {"key": "560", "name": "Derrick Henry", "pos": "RB", "team": "BAL"}, {"key": "807", "name": "Javonte Williams", "pos": "RB", "team": "DAL"}, {"key": "3289", "name": "Amon-Ra St. Brown", "pos": "WR", "team": "DET"}, {"key": "2279", "name": "Malik Nabers", "pos": "WR", "team": "NYG"}, {"key": "2126", "name": "Matthew Golden", "pos": "WR", "team": "GB"}, {"key": "243", "name": "Parker Washington", "pos": "WR", "team": "JAC"}, {"key": "2795", "name": "George Kittle", "pos": "TE", "team": "SF"}, {"key": "4192", "name": "Travis Kelce", "pos": "TE", "team": "KC"}, {"key": "2821", "name": "Jordan Mason", "pos": "RB", "team": "MIN"}]}];
  var AVAILABLE = [{"n": "Emmett Johnson", "pos": "RB"}, {"n": "Kyle Monangai", "pos": "RB"}, {"n": "Tyler Warren", "pos": "TE"}];
  function read(store, key) { try { return JSON.parse(store.getItem(key) || "null"); } catch (e) { return null; } }
  function write(store, key, value) { try { store.setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; } }
  function today() { var d = new Date(); return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2); }
  function league() {
    var now = Date.now();
    var teams = TEAMS.map(function (t, i) {
      return {id: "team-example-" + (i + 1), name: t.name, sourceText: "", sourceTeam: null, removed: [], entries: t.entries,
        createdAt: now, updatedAt: now, provenance: {unresolved: 0, editedAt: now}};
    });
    return {v: 1, activeId: LEAGUE_ID, workspaces: [{id: LEAGUE_ID, name: "My league", settings: null, createdAt: now, updatedAt: now,
      teams: teams, myTeamId: teams[0].id, ownTeamId: teams[0].id, enteredAt: today()}]};
  }
  function seededLeagueSaved() {
    var d = read(localStorage, WS_KEY);
    return !!(d && d.v === 1 && d.activeId === LEAGUE_ID);
  }
  try {
    if (localStorage.getItem(MARK) !== VERSION) {
      if (!read(localStorage, WS_KEY)) write(localStorage, WS_KEY, league());
      localStorage.setItem(MARK, VERSION);
      write(sessionStorage, "ddf:available", {source: "list", players: AVAILABLE});
      sessionStorage.setItem("ddf:fid-avail", "1");
    } else if (seededLeagueSaved() && !sessionStorage.getItem("ddf:fid-avail")) {
      if (!sessionStorage.getItem("ddf:available")) write(sessionStorage, "ddf:available", {source: "list", players: AVAILABLE});
      sessionStorage.setItem("ddf:fid-avail", "1");
    }
  } catch (e) { /* storage blocked: the pages show their no-league states */ }
  window.DDF = window.DDF || {};
  window.DDF.seed = {version: VERSION, leagueId: LEAGUE_ID, teams: TEAMS, available: AVAILABLE,
    reseed: function () { try { localStorage.removeItem(MARK); sessionStorage.removeItem("ddf:fid-avail"); } catch (e) {} }};
})();
