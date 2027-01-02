// DDF draft tool: the league's teams (JEG-2305). No page access, no network.
//
//   read(text, want, opts)  a pasted managers, members, standings or rosters page
//     -> {teams: [{name, manager}]}, {error}, or {ask: how many names} when bare
//        lines could be teams alone or teams with managers. opts: {pairs: "tm" or "mt",
//        the answer to that: team line first, or manager line first; rows: player rows for the
//        rosters reader; known: the league's teams, to tell which column is which}
//   place(league, used, teams)  put what was read on the league's teams
//     -> {teams: [{name, manager}] in the league's order, moved: [indexes that got
//        a team they could not be matched to]} or {stuck: [indexes it cannot settle]}
//   find(league, me, text)  the teams a typed name fits, by team or manager
//   choices(league, me, text, items)  the same, as a type-to-find list
//
// How a team is shown is DraftCore.teamLabel, nowhere else.
(function (root) {
  "use strict";

  // ------------------------------------------------------------ reading a page
  var EMAIL = /[^\s<>(),;:"]+@[^\s<>(),;:"]+\.[^\s<>(),;:"]+/g;
  var TEAM_WORD = /^(fantasy )?teams?( names?)?$/i, MANAGER_WORD = /^((team |league )?(managers?|owners?|members?)( ?\(s\))?( names?)?|user ?names?|display names?)$/i;
  var HEAD_WORD = /^(#|rk|rank|tm ?#|no\.?|pos|place|abbrv?\.?|abbreviation|division|e-?mails?( address)?|status|manager status|joined|actions?|name|record|w-l(-t)?|w|l|t|pct|gb|pf|pa|pts|points( for| against)?|streak|strk|waivers?( priority)?|moves|trades|last (visit|login|active)|draft (position|order|pick)|faab|budget|nomination order|starting budget)$/i;
  // What sits beside a name on these pages and is not one.
  var NOT_NAME = /^((team |user |manager )?(logo|avatar|image|photo|icon)|(league |co-?)?commissioner|co-?commish|commish|league manager|lm|co-?(manager|owner)s?|joined|not joined|invited|pending|active|inactive|yes|no|online|offline|edit|view|message|invite|send e-?mail|re-?send( invite)?|remove|tie|[wl]\d{1,2}|\d+(st|nd|rd|th) place)$/i, ORDINAL = /^\d+(st|nd|rd|th)$/; // "4TH" can be a team's code
  var ABBR = /^[A-Z0-9][A-Z0-9&'.]{0,5}$/;
  var LONGEST = 60;

  function key(s) { return String(s == null ? "" : s).toLowerCase().replace(/^@/, "").replace(/\s*[\u2013\u2014]\s*|\s+-\s+/g, " - ").replace(/\s+/g, " ").trim(); }
  function clean(s) {
    s = String(s).replace(/[\u200b-\u200f\u2060\ufeff]/g, "").replace(EMAIL, " ").replace(/[<(]\s*[>)]/g, " ").replace(/\s+/g, " ").trim();
    s = s.replace(/^#?\d{1,2}[.)]\s+(?=\S)/, "").replace(/\s*\(since '?\d+\).*$/i, "");
    return s.replace(/^(.{5,})\1$/, "$1"); // a picture's text and the name it stands for: "Member OneMember One"
  }
  function isName(s) { return !!s && s.length <= LONGEST && /[^\W_]|[^\x00-\x7f]/.test(s) && !/^[#\d.,:$%()+\-\u2013\/|\s]+$/.test(s) && !NOT_NAME.test(s) && !ORDINAL.test(s); }
  function isHead(s) { return TEAM_WORD.test(s) || MANAGER_WORD.test(s) || HEAD_WORD.test(s); }
  function cellsOf(line) { return line.split(/\t| {2,}|\s\|\s/).map(clean); }
  function names(cells) { return cells.filter(function (c) { return isName(c) && !isHead(c); }); }
  function linesOf(text) { return String(text || "").split(/\r?\n/).filter(function (l) { return l.trim(); }); }
  function count(list, test) { return list.filter(test).length; }

  // ESPN lists the other teams in the menu of every league page: "Team (ABBR)",
  // then its manager. -> {teams, rest: the text without that menu}
  function espnMenu(text) {
    var lines = String(text || "").split(/\r?\n/), teams = [], from = -1, to = -1;
    lines.some(function (l, i) { if (/^\s*opposing teams\s*$/i.test(l)) from = i; return from !== -1; });
    if (from === -1) return { teams: [], rest: text };
    for (var i = from + 1; i < lines.length && to === -1; i += 1) {
      var m = /^(.+) \([^()]{1,6}\)$/.exec(lines[i].trim());
      if (/^\s*get another team\s*$/i.test(lines[i])) to = i;
      else if (m) teams.push({ name: clean(m[1]), manager: "" });
      else if (teams.length && !teams[teams.length - 1].manager && isName(clean(lines[i]))) teams[teams.length - 1].manager = clean(lines[i]);
    }
    if (to === -1) return { teams: [], rest: text };
    return { teams: teams, rest: lines.slice(0, from).concat(lines.slice(to + 1)).join("\n") };
  }

  // A rosters page: the readers the rest of the site uses. The manager is the
  // "@name" under a team, as Sleeper prints it.
  function fromRosters(text, rows) {
    var reader = root.DDF && root.DDF.leaguePaste, lines = linesOf(text).map(function (l) { return l.trim(); });
    var got = reader && root.DDFRosterPaste && rows && rows.length ? reader.read(text, rows) : null;
    if (!got || !got.ok || !got.teams || got.teams.length < 2 || got.matched < got.teams.length) return [];
    return got.teams.map(function (t) {
      var at = lines.map(key).indexOf(key(t.name)), under = at === -1 ? "" : lines[at + 1] || "";
      return { name: clean(t.name), manager: /^@\S+$/.test(under) ? under.slice(1) : "" };
    });
  }
  // ESPN's settings page names every team under Teams and Divisions.
  function fromSettings(text) {
    var L = root.DraftLeague, got = L ? L.parsePaste(text) : null;
    return got && got.ok && got.found.indexOf("team names") !== -1 ? got.league.teams.map(function (t) { return { name: clean(t.name), manager: "" }; }) : [];
  }

  // A heading row with its cells in the same places as every row under it.
  // teamOnly: also one with no manager column (standings, Yahoo's draft results).
  function fromTable(lines, teamOnly) {
    for (var i = 0; i < lines.length; i += 1) {
      var head = lines[i].split("\t").map(clean), team = -1, manager = -1;
      if (count(head, Boolean) < 2 || !head.every(function (c) { return !c || isHead(c); })) continue;
      head.forEach(function (c, n) { if (team === -1 && TEAM_WORD.test(c)) team = n; else if (manager === -1 && MANAGER_WORD.test(c)) manager = n; });
      if (team === -1) team = head.map(function (c) { return /^name$/i.test(c); }).indexOf(true);
      if (team === -1 || manager === -1 && !teamOnly) continue;
      var out = [];
      for (var j = i + 1; j < lines.length; j += 1) {
        var row = lines[j].split("\t").map(clean);
        if (row.length <= Math.max(team, manager) || !row[team] || NOT_NAME.test(row[team]) || ORDINAL.test(row[team])) break;
        out.push({ name: row[team], manager: manager !== -1 && isName(row[manager]) ? row[manager] : "" });
      }
      if (out.length > 1) return out;
    }
    return [];
  }

  // ESPN's members page (a real one, 2027-01-01): every cell on its own line under
  // ABBRV, TEAM NAME, MANAGER NAME, so a code is known by its place, whatever it
  // looks like ("Polo", "7"). A second manager is a row of its own; the first is kept.
  function fromMembers(lines) {
    var cells = lines.map(function (l) { return clean(l); });
    var at = cells.map(function (c, i) { return /^abbrv?\.?$|^abbreviation$/i.test(c) && TEAM_WORD.test(cells[i + 1] || "") && MANAGER_WORD.test(cells[i + 2] || ""); }).indexOf(true);
    if (at === -1) return [];
    var out = [], i = at + 3;
    while (i < cells.length && isHead(cells[i])) i += 1;
    for (; i < cells.length; i += 1) {
      if (cells[i] !== String(out.length + 1) || !isName(cells[i + 2] || "")) continue;
      out.push({ name: cells[i + 2], manager: isName(cells[i + 3] || "") ? cells[i + 3] : "" });
      i += 3;
    }
    return out;
  }

  // "@name" lines, each beside the team it belongs to.
  function fromHandles(lines) {
    var flat = [].concat.apply([], lines.map(cellsOf)).filter(function (c) { return isName(c) && !isHead(c); });
    var at = [];
    flat.forEach(function (c, i) { if (/^@\S+$/.test(c)) at.push(i); });
    if (at.length < 2) return [];
    var side = count(at, function (i) { return i && at.indexOf(i - 1) === -1; }) === at.length ? -1 : 1;
    return at.map(function (i) { return { name: flat[i + side] || "", manager: flat[i] }; });
  }

  // Rows numbered 1, 2, 3 ..., on one line each or over several.
  function numberedRows(lines) {
    var num = lines.map(function (l) { var m = /^\s*#?(\d{1,2})(?:[.)]|st|nd|rd|th)?(?:\s+|$)/i.exec(l); return m ? Number(m[1]) : 0; }), best = [];
    num.forEach(function (n, start) {
      if (n !== 1) return;
      var at = [start];
      for (var i = start + 1; i < lines.length; i += 1) if (num[i] === at.length + 1) at.push(i);
      if (at.length > best.length) best = at;
    });
    var gap = best.length > 1 ? Math.max.apply(null, best.slice(1).map(function (b, n) { return b - best[n]; })) : 1;
    return best.map(function (b, n) {
      var body = lines.slice(b, n + 1 < best.length ? best[n + 1] : b + gap);
      body[0] = body[0].replace(/^\s*#?\d{1,2}(?:[.)]|st|nd|rd|th)?(?:\s+|$)/i, "");
      return names([].concat.apply([], body.map(cellsOf)));
    });
  }

  // A team can be called DOGS and its manager ALEX, so being short and in capitals
  // is not enough to be a team's code. With two names a row it must also be made of
  // the other name's letters, in order, for most teams, and the page must not have
  // headed those two names Team and Manager.
  function isCodeOf(code, name) {
    var at = 0, n = name.toUpperCase();
    return code.length <= name.length && code.replace(/[^A-Z0-9]/g, "").split("").every(function (ch) { at = n.indexOf(ch, at) + 1; return at > 0; });
  }
  function areCodes(pairs) { return count(pairs, function (p) { return isCodeOf(p[0], p[1]); }) > pairs.length / 2; }
  function codeColumn(rows, headed) {
    var at = [0, 1].filter(function (c) { return rows.every(function (r) { return r.length > 1 && ABBR.test(r[c] || ""); }); });
    if (!at.length) return -1;
    if (rows.every(function (r) { return r.length > 2; })) { // code, team and manager: the shorter of two such columns is the code
      var size = function (c) { return rows.reduce(function (n, r) { return n + r[c].length; }, 0); };
      return at.length === 2 && size(1) < size(0) ? 1 : at[0];
    }
    if (headed) return -1;
    at = at.filter(function (c) { return areCodes(rows.map(function (r) { return [r[c], r[1 - c]]; })); });
    return at.length === 1 ? at[0] : -1;
  }

  // Rows of names -> teams. managerFirst: what the headings said, or null.
  function toTeams(rows, managerFirst, known) {
    if (!rows.length || rows.some(function (r) { return !r.length; })) return [];
    var code = codeColumn(rows, managerFirst !== null);
    if (code !== -1) rows = rows.map(function (r) { return r.filter(function (_, n) { return n !== code; }); });
    if (rows.every(function (r) { return r.length === 1; })) rows = splitNames(rows.map(function (r) { return r[0]; }));
    var fits = function (at) {
      return count(rows, function (r) { return known.some(function (t) { return r[at] && (key(t.name) === key(r[at]) || (at ? key(t.manager) === key(r[0]) : false)); }); });
    };
    if (managerFirst === null) managerFirst = rows.every(function (r) { return /^@/.test(r[0]) && r[1] && !/^@/.test(r[1]); }) || fits(1) > fits(0);
    return rows.map(function (r) { return managerFirst && r[1] ? { name: r[1], manager: r[0] } : { name: r[0], manager: r[1] || "" }; });
  }
  // One line a team: "Team", "Team (CODE)", "Team (Manager)" or "Team - Manager", when every line is written that way.
  function splitNames(list) {
    var by = function (test) { var got = list.map(function (l) { return test.exec(l); }); return got.every(Boolean) ? got : null; };
    var paren = by(/^(.+?) ?\(([^()]+)\)$/), dash = by(/^((?:(?!\s[-\u2013\u2014]\s).)+)\s[-\u2013\u2014]\s((?:(?!\s[-\u2013\u2014]\s).)+)$/);
    if (paren) {
      var codes = paren.every(function (m) { return ABBR.test(m[2]); }) && areCodes(paren.map(function (m) { return [m[2], m[1]]; }));
      return paren.map(function (m) { return codes ? [m[1]] : [m[1], m[2]]; });
    }
    return dash ? dash.map(function (m) { return [m[1], m[2]]; }) : list.map(function (l) { return [l]; });
  }
  // Which of the two headings comes first, or null when the page has not both.
  function headOrder(lines) {
    var cells = [].concat.apply([], lines.map(cellsOf)), team = -1, manager = -1;
    cells.forEach(function (c, i) { if (team === -1 && TEAM_WORD.test(c)) team = i; if (manager === -1 && MANAGER_WORD.test(c)) manager = i; });
    return team === -1 || manager === -1 || Math.abs(team - manager) > 4 ? null : manager < team;
  }

  function read(text, want, opts) {
    var o = opts || {}, known = o.known || [];
    if (!String(text || "").trim()) return { error: "Paste the page first." };
    var menu = espnMenu(text), lines = linesOf(menu.rest), order = headOrder(lines), wide = lines.map(function (l) { return names(cellsOf(l)); }).filter(function (r) { return r.length; });
    var single = [].concat.apply([], wide), rows = function (n) { var out = []; for (var i = 0; i < single.length; i += n) out.push(single.slice(i, i + n)); return out; };
    var all = wide.every(function (r) { return r.length === 1; });
    var tries = [function () { return fromRosters(text, o.rows); }, function () { return menu.teams.length ? fromSettings(text) : []; },
      function () { return fromTable(lines); }, function () { return fromMembers(lines); }, function () { return fromHandles(lines); },
      function () { return fromTable(lines, true); }, function () { return toTeams(numberedRows(lines), order, known); },
      function () { return toTeams(wide.filter(function (r) { return r.length > 1; }), order, known); },
      function () { if (!all) return [];
        // A code on every third line means team, code, manager, however many teams that makes.
        var coded = single.length % 3 === 0 && [0, 1].some(function (c) {
          return rows(3).every(function (r) { return ABBR.test(r[c]); }) && areCodes(rows(3).map(function (r) { return [r[c], r[1 - c]]; }));
        });
        if (coded) return toTeams(rows(3), order, known);
        var emails = (String(text).match(EMAIL) || []).length;
        // Pairs, by the page's own headings or its emails, are never a longer list of teams.
        if (single.length !== 2 * want) return toTeams(rows(order !== null || emails && emails * 2 === single.length ? 2 : 1), order, known);
        // Twice as many names as teams is not enough: it may be a bigger league with no managers.
        if (o.pairs) return toTeams(rows(2), o.pairs === "mt", known);
        if (paired()) return toTeams(rows(2), order, known);
        ask = true;
        return []; }];
    // What shows that every second line is the other name: both headings, an email or
    // a code for each team, or most of the league's own names on the same lines.
    function paired() {
      var every = function (n) { return single.filter(function (_c, i) { return i % 2 === n; }); };
      return order !== null || (String(text).match(EMAIL) || []).length === want || [0, 1].some(function (n) {
        return every(n).every(function (c) { return /\([^()]+\)$/.test(c); }) && !every(1 - n).some(function (c) { return /\([^()]+\)$/.test(c); }) ||
          count(every(n), function (c) { return known.some(function (t) { return !isPlaceholder(t.name) && key(t.name) === key(c); }); }) > want / 2 &&
          !every(1 - n).some(function (c) { return known.some(function (t) { return key(t.name) === key(c); }); });
      });
    }
    var ask = false, got = null, seen = 0, what = " teams, and this league has " + want + ".";
    // The first six know the page. The rest go by how many names there are, so they
    // are not asked once a real list with another number of teams has been seen.
    tries.some(function (t, n) {
      var teams = n < 6 || !seen ? t() : [];
      if (teams.length === want) got = teams;
      else if (!seen && teams.length > 1 && (n < 6 || teams.length <= 32 && teams.length > lines.length / 2)) {
        seen = teams.length;
        if (n === tries.length - 1) what = " names, and this league has " + want + " teams."; // one name a line: teams, managers or both
      }
      return !!got;
    });
    if (ask) return { ask: single.length };
    if (!got && menu.teams.length === want - 1) return { error: "This page names the " + menu.teams.length + " other teams but not your own. Copy the page that lists every team, such as League, then Members." };
    if (!got) return { error: seen ? "Found " + seen + what + " Copy the whole page and try again, or change the number of teams in Settings." : "No list of " + want + " teams was found in that text. Copy the page that lists every team, or type the names below." };
    got = got.map(function (t) {
      var other = menu.teams.filter(function (m) { return key(m.name) === key(t.name); });
      return { name: clean(t.name).slice(0, 40).trim(), manager: clean(t.manager || (other.length === 1 ? other[0].manager : "")).replace(/^@/, "").slice(0, 40).trim() };
    });
    var coded = got.map(function (t) { return /^(.+) \(([^()]+)\)$/.exec(t.name); }); // "Team (CODE)" on every team
    if (coded.every(function (m) { return m && ABBR.test(m[2]); })) got.forEach(function (t, i) { t.name = coded[i][1]; });
    if (got.some(function (t) { return !t.name || isHead(t.name) || /^@/.test(t.name); })) return { error: "The team names could not be told apart from the rest of that page." };
    var said = got.map(function (t) { return key(t.name) + "|" + key(t.manager); });
    if (said.some(function (s, i) { return said.indexOf(s) !== i; })) return { error: "The same team is on that page more than once, so it is not clear which is which." };
    var players = {};
    (o.rows || []).forEach(function (r) { players[key(r.name)] = 1; });
    if (count(got, function (t) { return players[key(t.name)]; }) > want / 2) return { error: "Those look like players, not teams." };
    return { teams: got };
  }

  // -------------------------------------------------- on the league's own teams
  function isPlaceholder(name) { return /^team \d+$/i.test(name); }

  // used[i]: team i already has players or money of its own, so it must stay the
  // same team. Those are matched by name, never by their place on the page.
  function place(league, used, teams) {
    var now = league.teams, to = now.map(function () { return -1; }), taken = {};
    var pass = function (mine, theirs) {
      now.forEach(function (t, i) {
        var k = key(mine(t));
        if (to[i] !== -1 || !k || count(now, function (x) { return key(mine(x)) === k; }) !== 1) return;
        var hits = teams.map(function (x, j) { return !taken[j] && key(theirs(x)) === k ? j : -1; }).filter(function (j) { return j !== -1; });
        if (hits.length === 1) { to[i] = hits[0]; taken[hits[0]] = true; }
      });
    };
    var name = function (t) { return t.name; }, manager = function (t) { return t.manager; };
    pass(name, name); pass(manager, manager);
    pass(name, manager);              // a league that was loaded with managers' names on its teams
    pass(manager, function (t) { return t.manager ? "" : t.name; }); // a page of managers only
    var left = to.map(function (j, i) { return j === -1 ? i : -1; }).filter(function (i) { return i !== -1; });
    var free = teams.map(function (_t, j) { return taken[j] ? -1 : j; }).filter(function (j) { return j !== -1; });
    var stuck = left.filter(function (i) { return used[i]; });
    // One left on each side is not a guess: every other team was matched.
    if (stuck.length && left.length > 1) return { stuck: stuck };
    left.forEach(function (i, n) { to[i] = free[n]; });
    return { moved: left, teams: now.map(function (t, i) {
      var got = teams[to[i]];
      if (left.indexOf(i) === -1 && !got.manager && t.manager) return key(got.name) === key(t.manager) ? { name: t.name, manager: t.manager } : { name: got.name, manager: t.manager };
      return { name: got.name, manager: got.manager };
    }) };
  }

  // ------------------------------------------------------------- finding a team
  var OURS = ["me", "you", "us", "my team"];

  // level: what the typed text is to each team. 4 its whole name, 3 a word for our
  // own team, 2 the start of a name, 1 inside one, 0 nothing. Either name counts.
  // one(least): the only team it can mean, or null. twice: it is the name, or a
  // whole word of the name, of that many teams, so none may be taken for it; else 0.
  function find(league, me, text) {
    var q = key(text), word = new RegExp("(^|[^\\w])" + q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "($|[^\\w])");
    var words = [], level = league.teams.map(function (t, i) {
      var a = key(t.name), b = key(t.manager), forms = b ? [a, b, a + " - " + b, b + " - " + a] : [a];
      if (!q) return 0;
      if (forms.indexOf(q) !== -1) return 4;
      if (i === me && OURS.indexOf(q) !== -1) return 3;
      if ([a, b].some(function (f) { return word.test(f); })) words.push(i);
      return forms.some(function (f) { return f.indexOf(q) === 0; }) ? 2 : forms.some(function (f) { return f.indexOf(q) !== -1; }) ? 1 : 0;
    });
    var at = function (test) { return level.map(function (l, i) { return test(l) ? i : -1; }).filter(function (i) { return i !== -1; }); };
    var exact = at(function (l) { return l === 4; }), ours = at(function (l) { return l === 3; });
    var hits = function (least) { return exact.length ? exact : ours.length ? ours : at(function (l) { return l >= least; }); };
    return { level: level, hits: hits, one: function (least) { var h = hits(least); return h.length === 1 ? h[0] : null; },
      twice: exact.length > 1 ? exact.length : exact.length || ours.length || words.length < 2 ? 0 : words.length };
  }
  function fitsMany(text, n) { return "\u201c" + String(text).trim() + "\u201d fits " + n + " teams."; }

  // items: a choice for every team {value: its index, name, note, dim}, in order.
  // Teams that can't pay go last; an exact name goes first. A name two teams have marks neither, and says so.
  function choices(league, me, text, items) {
    var q = key(text);
    if (!q) return items.sort(dimLast);
    var got = find(league, me, text), out = items.filter(function (o) { return got.level[o.value] || key(o.name).indexOf(q) !== -1; });
    out.sort(function (a, b) { return (got.level[b.value] > 2) - (got.level[a.value] > 2) || dimLast(a, b); });
    if (got.twice) { out.unsure = true; out.push({ gone: true, name: fitsMany(text, got.twice), note: "Pick one" }); }
    return out;
  }
  function dimLast(a, b) { return (a.dim ? 1 : 0) - (b.dim ? 1 : 0); }

  var DraftTeams = { read: read, place: place, find: find, choices: choices, fitsMany: fitsMany, isPlaceholder: isPlaceholder };
  root.DraftTeams = DraftTeams;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftTeams;
})(typeof globalThis !== "undefined" ? globalThis : this);
