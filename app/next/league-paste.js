/* League paste reader for connect.html (JEG-1538). No value math, no network.
 *
 * Two readers, both already tested on their own:
 *   - v2/roster-paste.js (window.DDFRosterPaste, the live site's matcher, JEG-853/1021): ESPN, Yahoo and Sleeper pages,
 *     player names matched to engine rows (nicknames, platform spellings, ESPN doubled names, K/DEF lines);
 *   - rosterparse.js (DDF.rosterParse): team names from any rosters layout (Yahoo phone tab text, Yahoo markdown,
 *     CSV, "Team: a, b, c" lines, rank prefixes), which the live reader's record/table headers miss.
 * read() runs the live whole-league reader, and also cuts the paste at the team names rosterParse found and runs the
 * live player matcher on each block. The result with more matched players wins, so a page the live site reads today
 * reads the same here.
 *
 * DDF.leaguePaste.read(text, rows, opts)      rows: engine rows [{player_key, name, pos, team}]
 *   -> {ok, reason, site, strategy, names, teams:[{name, players:[{name, key, pos, team, slot, line, id}], unmatched:[{line, reason, pos, key?, team?}]}],
 *       matched, look, missing, notEvaluated, kdefMatched, matchedAll}
 *   matched = valued players; kdefMatched = kickers and defenses identified; matchedAll = both (what the page counts, JEG-1844)
 * DDF.leaguePaste.teamCount(team) -> {valued, kdef, all};
 *   rosterCheck(res) -> [{index, name, count, size, kind: 'short'|'over'}], teams whose lines read do not match the slots
 *   their rows print; whole-league reader only (JEG-1844)
 *   reason (when !ok): 'empty' | 'one-team' | 'unreadable'
 *   unmatched reason: 'look' (more than one player fits) | 'missing' (no player found) | 'kdef' (kicker or defense, not evaluated;
 *   carries the live roster key "x:POS:..." and team). 'look' (and 'missing' for a name only at another position) carries
 *   options:[{name, pos, team}], the players the line could be, so the reader picks one; none is chosen for them.
 * DDF.leaguePaste.readWithNames(text, names, rows, opts)   same, with team names the reader typed (the edit-names box)
 *   (read / readWithNames add superflexSlots 1-2 when the paste prints QB-eligible flex slot labels, JEG-1571)
 * DDF.leaguePaste.qbFlexSlots(text, teamCount) -> 0-2 QB flex slots per team from the paste's slot labels, or null
 * res.pasteSettings (read / readWithNames, JEG-1689): inferSettings(text, res, extra), the league settings the paste shows
 *   -> {v:1, teamsRead, partial, rostered:{perTeam:[{name, count, slots?}], total, max}, teams: n|null,
 *       roster:{QB,RB,WR,TE,FLEX,SUPERFLEX,K,DST,BENCH: n|null}, why:{teams|<slot>: 'partial'|'unsupported'|'mixed'|'no-labels'|'bounds'}}
 *   null = not inferred (the reader's current setting stays); record() keeps it on ddf:pasted.
 * opts.others (JEG-2216): the players the site holds that no source prices [{player_key, name, pos, team}] (DDF.engine.unpriced()).
 *   A line that reached no player is read again against them, and joins its team like any other; a roster row that still
 *   names nobody is listed as 'missing'. Every line read without them stays the same. So do the teams, unless a player's
 *   line had been taken for a team's name (teamNames).
 * opts.table: player table rows ("Name|POS|TEAM|player_key"), for the table id of each player (DDF.link IDs).
 */
(function (root) {
  "use strict";
  var P = function () { return root.DDFRosterPaste || null; };
  var R = function () { return (root.DDF && root.DDF.rosterParse) || null; };

  function keyText(s) {
    return String(s || "").toLowerCase().replace(/[*_#|]/g, " ").replace(/[^a-z0-9]+/g, " ").trim();
  }
  function rowsByKey(rows) {
    var by = {};
    (rows || []).forEach(function (r) { if (r && r.player_key !== undefined && r.player_key !== null) by[String(r.player_key)] = r; });
    return by;
  }
  function tableIds(table) {
    var by = {};
    (table || []).forEach(function (row, i) { var k = String(row).split("|")[3]; if (k && by[k] === undefined) by[k] = i; });
    return by;
  }
  function reasonOf(u) {
    if (u.pos === "K" || u.pos === "DEF") return "kdef";
    return /^ambiguous/i.test(String(u.reason || "")) ? "look" : "missing";
  }

  /* one team from the live reader's shape ({teamName, players, unmatched}) */
  function team(name, players, unmatched, byKey, ids) {
    var seen = {};
    return {
      name: String(name || "").replace(/\s+/g, " ").trim(),
      players: (players || []).filter(function (p) { var k = String(p.id); if (seen[k]) return false; seen[k] = 1; return true; }).map(function (p) {
        var row = byKey[String(p.id)] || {};
        return {name: row.name || p.name, key: String(p.id), pos: row.pos || p.pos || "", team: row.team || "", slot: p.slot || "", line: String(p.sourceLine || "").trim().slice(0, 80),
          id: ids[String(p.id)] === undefined ? null : ids[String(p.id)]};
      }),
      /* a bare slot label ("DEF", "K") is the row's position cell, not a kicker or defense of its own. An all-caps
         "NYJ D/ST" is ESPN's team-and-position cell under "Jets D/ST" and is dropped then; on its own it is the
         defense (JEG-1718: "DET D/ST" pasted alone was lost).
         On the second read (readWithNames/byNames) extractPlayers may add both a kicker's name line and a separate
         position-indicator line ("ARI K", "Ari - K", "K - ARI") for the same kicker slot.
         Each indicator is absorbed by one real name: DEF by a same-team named defense; K by
         a same-team named kicker first, then any leftover named kicker absorbs one leftover
         indicator. One named kicker with one different-team indicator is treated as the same
         kicker (e.g. ESPN "BUF K" with Boswell on PIT). Indicators beyond the number of named
         kickers or defenses of the same team are kept (JEG-2405). */
      unmatched: (function (list) {
        var lib = P();
        var named = function (u) { return /[a-z]/.test(String(u.line || "")); };
        // Recognise "ARI K", "Ari - K", "K - ARI", "CLE D/ST", "Cle - D/ST" as position-indicator
        // lines (2-3-letter team code + pos, or pos + team code, separated by space or dash).
        // {2,3}: all NFL abbreviations are 2-3 chars; 4-letter defence mascot names (Jets, Rams…) never match.
        var K_IND = /^(?:[A-Za-z]{2,3}[\s-]+K|K[\s-]+[A-Za-z]{2,3})$/;
        var D_IND = /^(?:[A-Za-z]{2,3}[\s-]+D(?:EF|\/ST)|D(?:EF|\/ST)[\s-]+[A-Za-z]{2,3})$/;
        var isInd = function (u) {
          var s = String(u.line || "").trim();
          return (u.pos === "K" && K_IND.test(s)) || (u.pos === "DEF" && D_IND.test(s));
        };
        var isSlot = function (u) { var s = String(u.line || "").trim(); return !!(lib && lib.isSlotLabel && lib.isSlotLabel(s)); };
        // Pre-compute which indicators are absorbed by real names.
        var realK = list.filter(function (o) { return o.pos === "K"   && !isSlot(o) && !isInd(o); });
        var realD = list.filter(function (o) { return o.pos === "DEF" && !isSlot(o) && !isInd(o); });
        var freeIndK = list.filter(function (o) { return o.pos === "K"   && isInd(o); });
        var freeIndD = list.filter(function (o) { return o.pos === "DEF" && isInd(o); });
        var absorbed = [];
        // DEF: each indicator absorbed by a same-team named defense only.
        realD.forEach(function (nk) {
          for (var i = 0; i < freeIndD.length; i++) {
            if (freeIndD[i].team === nk.team) { absorbed.push(freeIndD.splice(i, 1)[0]); break; }
          }
        });
        // K phase 1: each named kicker absorbs its same-team indicator.
        var freeNamedK = [];
        realK.forEach(function (nk) {
          var found = false;
          for (var i = 0; i < freeIndK.length; i++) {
            if (freeIndK[i].team === nk.team) { absorbed.push(freeIndK.splice(i, 1)[0]); found = true; break; }
          }
          if (!found) freeNamedK.push(nk);
        });
        // K phase 2: leftover named kickers each absorb one leftover indicator (any team).
        freeNamedK.forEach(function () { if (freeIndK.length) absorbed.push(freeIndK.shift()); });
        return list.filter(function (u) {
          var line = String(u.line || "").trim();
          if (u.pos !== "K" && u.pos !== "DEF") return true;
          if (isSlot(u)) return false;
          if (isInd(u)) return absorbed.indexOf(u) === -1;
          if (named(u)) return true;
          // All-caps non-indicator: keep when no same-team named kicker/defense exists.
          return !!u.team && !list.some(function (o) { return o !== u && o.pos === u.pos && o.team === u.team && named(o) && !isInd(o); });
        });
      })(unmatched || []).map(function (u) {
        var out = {line: String(u.line || "").trim().slice(0, 80), reason: reasonOf(u), pos: u.pos || ""};
        if (out.reason !== "kdef" && Array.isArray(u.candidates) && u.candidates.length) {
          out.options = u.candidates.slice(0, 5).map(function (c) { return {name: String(c.name || ""), pos: String(c.pos || ""), team: String(c.team || "")}; });
        }
        /* K and DEF keep the live roster key ("x:POS:TEAM" or "x:POS:<name>", league.js) so the live store lists them too */
        if (out.reason === "kdef") { var lib = P(); out.team = u.team || ""; out.key = "x:" + out.pos + ":" + (u.team || (lib && lib.normName ? lib.normName(out.line) : out.line.toLowerCase())); }
        return out;
      })
        .filter(function (u) { return u.line; })
    };
  }

  /* Give each line of the paste to a team. A line that is a team name (optionally with a record or rank around it)
     starts that team's block; "Team: a, b, c" gives the rest of the line to that team; a spreadsheet row with a cell
     that is a team name goes to that team. Other lines belong to the block they sit in. */
  var INLINE = /^(.{2,42}?)\s*(?::|\s[-–—]\s)\s*(.+)$/;
  function nameKey(s) { return keyText(String(s || "").replace(/^\s*[#*\s]*\d{1,2}[.)]\s+/, "")); }
  /* players (optional): the names the site knows, to tell the slot "SF" from a team called SF (JEG-2251) */
  function blocks(text, names, players) {
    var keys = names.map(nameKey), out = names.map(function (n) { return {name: n, lines: [], found: false}; }), cur = -1;
    var headerOf = function (line) {
      var have = nameKey(line);
      if (!have) return -1;
      var exact = keys.indexOf(have);
      if (exact >= 0) return exact;
      if (/[\t,]/.test(line)) return -1;
      /* a name with a record, rank or owner after it ("Team (5-1-0)", "Team 5-2", "Team (Walt)"), never a longer name
         such as a player whose first name is a team's name ("Josh" and "Josh Allen") */
      for (var k = 0; k < keys.length; k++) {
        if (!keys[k] || have.indexOf(keys[k] + " ") !== 0 || INLINE.test(line)) continue;
        var rest = have.slice(keys[k].length).trim();
        if (/^[\d ]+$/.test(rest) || nameKey(line.replace(/\s*\([^)]*\)\s*/g, " ")) === keys[k]) return k;
      }
      return -1;
    };
    var all = String(text || "").split(/\r?\n/), r = R(), def = r && r.defenseRows ? r.defenseRows(all) : {}, slot = r && r.slotRows ? r.slotRows(all, {names: names, players: players}) : {};
    all.forEach(function (line, i) {
      if (def[i] || slot[i]) { if (cur >= 0) out[cur].lines.push(line); return; }   /* "DEF", "KC", "Chiefs" is a defense, also when a team is called KC (JEG-2229) */
      var h = headerOf(line);
      if (h >= 0) { cur = h; out[h].found = true; return; }
      var m = INLINE.exec(line.trim()), k = m ? keys.indexOf(nameKey(m[1])) : -1;
      if (k >= 0) { cur = k; out[k].found = true; out[k].lines.push(m[2]); return; }
      var cells = line.split(/\t|,/);
      if (cells.length > 1) {
        for (var c = 0; c < cells.length; c++) {
          var at = keys.indexOf(nameKey(cells[c].replace(/^\s*"|"\s*$/g, "")));
          if (at >= 0) { out[at].found = true; out[at].lines.push(cells.filter(function (_, j) { return j !== c; }).join(" ")); return; }
        }
      }
      if (cur >= 0) out[cur].lines.push(line);
    });
    return out.filter(function (b) { return b.found; }).map(function (b) { return {name: b.name, text: b.lines.join("\n")}; });
  }

  function playerNames(rows, opts) { return ((opts && opts.table) || []).concat((rows || []).map(function (x) { return x.name; })); }
  function byNames(text, names, rows, byKey, ids, look, players) {
    var p = P();
    if (!p || !p.extractPlayers) return [];
    return blocks(text, names, players).map(function (b) {
      var ex = p.extractPlayers(b.text, rows, look);
      return withExtra(team(b.name, ex.players, ex.unmatched, byKey, ids), ex.extra ? [ex.extra] : []);
    });
  }

  /* JEG-2216: what the second look at a team's unread lines found (roster-paste.js secondLook) waits on the team as
     `extra` until the teams are chosen, so it never decides how the paste is cut, then joins the team at the end. */
  function withExtra(t, extra) { if (extra && extra.length) t.extra = extra; return t; }
  /* -> per team {players: added to it, missing: listed on it, rows: more lines read for it}, for inferSettings and markReserve */
  function addExtra(teams, ids, everyLine) {
    var taken = {};
    return teams.map(function (t) {
      var had = t.players.length, rows = had + t.unmatched.length, missing = 0;
      (t.extra || []).forEach(function (x) {
        var lost = [];
        x.players.forEach(function (p) {
          if (taken[p.id]) { if (everyLine) lost.push({line: p.sourceLine, pos: p.pos}); return; }   /* one roster per player, as for the others */
          taken[p.id] = 1;
          t.players.push({name: p.name, key: p.id, pos: p.pos, team: p.team, slot: "", line: String(p.sourceLine).trim().slice(0, 80), id: ids[p.id] === undefined ? null : ids[p.id]});
        });
        var clip = function (l) { return String(l || "").trim().slice(0, 80); }, done = {};
        x.resolved.forEach(function (l) { done[clip(l)] = 1; });
        t.unmatched = t.unmatched.filter(function (u) { return u.reason === "kdef" || !done[u.line]; });
        x.unmatched.concat(lost).forEach(function (u) {
          var line = clip(u.line);
          if (!everyLine && t.unmatched.some(function (o) { return o.line === line; })) return;
          t.unmatched.push({line: line, reason: "missing", pos: u.pos || ""}); missing++;
        });
      });
      delete t.extra;
      return {players: t.players.length - had, missing: missing, rows: Math.max(0, t.players.length + t.unmatched.length - rows)};
    });
  }
  /* Without a mark on its team names (a Sleeper page), rosterparse.js can take the line of a player it does not know for the
     next team's name. The name of a player no source prices with "RB - ATL" under it, wherever it is printed, is his row, so
     it is not one of the names. Only on a page that prints its players that way (look.under): where "RB - ATL" is over the
     name, the line under a team's name is its first player's. Without that line it stays: a team or a manager can have a player's name. */
  /* JEG-2252: the player table does not hold every player the site prices. Lines that are one of their names, also after a number ("1 Josh Allen"), go along as
     `priced`; rosterparse.js takes one for a player only when the page prints it as one. */
  function pricedLines(raw, rows, p) {
    var held = {};
    (rows || []).forEach(function (x) { var k = p.normName(x.name); if (k) held[k] = 1; });
    return raw.split(/\r?\n/).map(function (l) { return l.replace(/(New |No new )?Player Notes?|Video Forecast/gi, " ").replace(/^[\s#*•·-]+/, "").replace(/^[\d.,]+[.)]?\s+/, "").trim(); }).filter(function (l) { return l && held[p.normName(l)]; });
  }
  function teamNames(raw, r, opts, look, rows) {
    var p = P(), first = r ? r.parse(raw, {players: opts.table, priced: p ? pricedLines(raw, rows, p) : []}) : {teams: [], strategy: "none"};
    if (!look.others || !look.under || !/^blocks/.test(first.strategy)) return first;
    var held = {}, row = {}, lines = raw.split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean);
    opts.others.forEach(function (o) { held[p.normName(o.name)] = 1; });
    lines.forEach(function (l, i) { var k = p.normName(l); if (held[k]) row[k] = row[k] !== false && !!p.teamPosCell(lines[i + 1]); });
    var teams = first.teams.filter(function (t) { return !row[p.normName(t.name)]; });
    return teams.length > 1 ? {teams: teams, strategy: first.strategy, confidence: first.confidence} : first;
  }

  /* JEG-1844: players matched on one team, kickers and defenses included. A K or DEF line the reader identified is
     matched (it is still not valued in trades); a line read both as a player and as a K or DEF counts once.
     -> {valued, kdef, all} */
  function teamCount(t) {
    var lines = {}, players = (t && t.players) || [];
    players.forEach(function (p) { if (p.line) lines[p.line] = 1; });
    var kdef = ((t && t.unmatched) || []).filter(function (u) { return u.reason === "kdef" && !(u.line && lines[u.line]); }).length;
    return {valued: players.length, kdef: kdef, all: players.length + kdef};
  }
  /* JEG-1844: teams whose lines read do not fit the roster slots the team's own rows print -> [{index, name, count, size, kind}]
     size: the slot labels on the team's rows (every row a rosters page prints carries one: starters, bench, IR) plus taxi /
     reserve / NA labels, less the slots the page prints as empty (pasteSettings.rostered.perTeam[].slots).
     count: every line read for the team (matched, needs a look, not found, kickers and defenses), so a line already listed
     to check is not flagged twice.
     kind 'short': fewer lines read than filled slots (a line we missed);
     kind 'over': more lines read than slots (a player read onto the wrong team).
     Only on the whole-league reader (strategy 'live'), which reads each team's kickers and defenses, and only for teams
     whose rows print slot labels. */
  function rosterCheck(res) {
    if (!res || res.strategy !== "live" || !res.pasteSettings || !res.pasteSettings.rostered) return [];
    var per = res.pasteSettings.rostered.perTeam || [], out = [];
    (res.teams || []).forEach(function (t, i) {
      var row = per[i] && per[i].name === t.name ? per[i] : null;
      if (!row || !(row.slots > 0)) return;
      if (row.count !== row.slots) out.push({index: i, name: t.name, count: row.count, size: row.slots, kind: row.count < row.slots ? "short" : "over"});
    });
    return out;
  }
  function summarize(out) {
    out.matched = out.look = out.missing = out.notEvaluated = 0;
    out.teams.forEach(function (t) {
      out.matched += t.players.length;
      t.unmatched.forEach(function (u) { if (u.reason === "look") out.look++; else if (u.reason === "kdef") out.notEvaluated++; else out.missing++; });
    });
    /* JEG-1844: matched counts kickers and defenses too; matched stays the valued players (the strategy pick and links use it) */
    out.kdefMatched = out.teams.reduce(function (a, t) { return a + teamCount(t).kdef; }, 0);
    out.matchedAll = out.matched + out.kdefMatched;
    return out;
  }
  function matchedIn(teams) { return teams.reduce(function (a, t) { return a + t.players.length; }, 0); }
  function withPlayers(teams) { return teams.filter(function (t) { return t.players.length > 0; }).length; }

  /* JEG-1571: QB-eligible flex (superflex) slots per team, from the slot labels a rosters page prints on their own line
     (Yahoo Q/W/R/T, ESPN OP, SUPERFLEX, SFLX, QWRT, W/R/T/Q). Each team lists its own, so the count is the labels over the
     teams read, 1-2 (the paste's count replaces the reader's). null when the paste shows fewer than one label per two
     teams: the reader's own setting stays (a missing label is not a 0, and a stray label is not a slot). */
  var QB_FLEX_LINE = /^\s*(?:\|\s*)?(Q\/W\/R\/T|W\/R\/T\/Q|QWRT|SUPER[ _-]?FLEX|SFLX|OP)\d?\s*(?:[\t|].*)?$/i;
  function qbFlexSlots(text, teamCount) {
    var n = 0, teams = Number(teamCount) || 0;
    if (teams < 1) return null;
    String(text || "").split(/\r?\n/).forEach(function (l) { if (QB_FLEX_LINE.test(l)) n++; });
    if (n / teams < 0.5) return null;
    return Math.min(2, Math.round(n / teams));
  }
  /* JEG-1689: league settings a paste shows. Team count from the teams read; starting slots, bench, K and DEF from the
     slot labels each team's roster prints (ESPN SLOT column, Yahoo Pos column, Sleeper's slot line). Rules:
       - team count: the number of teams read, unless the paste looks cut off (a team with no players, or a team with
         fewer than half the players of the biggest roster): then null with why 'partial'. A count the engine does not
         run (8, 10, 12 or 14 teams) is null with why 'unsupported' (the reader picks the size; no rounding).
       - a slot count is inferred only when every team shows slot labels and every team shows the same count; anything
         else is null with why 'mixed' (teams disagree) or 'no-labels' (the paste shows no slot labels). A count the
         engine does not run (curve-widget.js ROSTER_BOUNDS, 1-5 for QB..FLEX) is null with why 'bounds'.
       - the lineup is read only from whole rosters: every team shows a bench label and at least one slot label per
         player read (a taxi / reserve / NA label counts, JEG-1845); else every slot is null with why 'no-labels'. No K or DEF label anywhere: K and DEF stay null
         (a copy can leave out a separate kickers and defenses table).
       - bench: the largest bench shown (a site may hide an empty bench slot), raised to the biggest roster's players
         (not on IR, taxi, reserve or NA) minus the starting slots.
       - SUPERFLEX with no lineup labels falls back to qbFlexSlots (JEG-1571).
       - a partial paste infers no roster (its labels are cut off too).
     rostered: players read per team (matched, needs-a-look, not found, kickers and defenses), known data for the
     settings page; nothing here changes a value formula. */
  var SLOT_OF = {QB: "QB", RB: "RB", WR: "WR", TE: "TE", K: "K", DEF: "DST", "D/ST": "DST", DST: "DST",
    FLEX: "FLEX", "W/R/T": "FLEX", "W/R": "FLEX", "W/T": "FLEX", "R/W/T": "FLEX", "RB/WR": "FLEX", "RB/WR/TE": "FLEX", "WR/TE": "FLEX",
    SUPERFLEX: "SUPERFLEX", SUPER_FLEX: "SUPERFLEX", "SUPER FLEX": "SUPERFLEX", SFLX: "SUPERFLEX", OP: "SUPERFLEX", "Q/W/R/T": "SUPERFLEX", "W/R/T/Q": "SUPERFLEX", QWRT: "SUPERFLEX",
    BN: "BENCH", BE: "BENCH", Bench: "BENCH", BENCH: "BENCH", IR: "IR", "IR+": "IR"};
  /* "SF" is never a slot here: it is also San Francisco's team code ("SF WR", a Sleeper defense's "SF" line) */
  var LABEL_ALT = Object.keys(SLOT_OF).sort(function (a, b) { return b.length - a.length; }).map(function (s) { return s.replace(/[\/+]/g, "\\$&"); }).join("|");
  var LABEL_ALONE = new RegExp("^\\|?\\s*(" + LABEL_ALT + ")\\d?\\s*(?:[\\t|].*)?$");
  var LABEL_INLINE = new RegExp("^(" + LABEL_ALT + ")\\d?\\s+(?![-–])(?=.*[a-z])");   /* "QB Josh Allen BUF", never "QB - HOU" */
  var STARTERS = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST"];
  var BOUNDS = {QB: [1, 5], RB: [1, 5], WR: [1, 5], TE: [1, 5], FLEX: [1, 5], SUPERFLEX: [0, 2], K: [0, 3], DST: [0, 3], BENCH: [0, 14]};
  var TEAM_SIZES = [8, 10, 12, 14];
  function sizeFor(n) { for (var i = 0; i < TEAM_SIZES.length; i++) if (TEAM_SIZES[i] >= n) return TEAM_SIZES[i]; return TEAM_SIZES[TEAM_SIZES.length - 1]; }
  function slotOf(line) {
    var t = String(line || "").trim(), m = LABEL_ALONE.exec(t) || LABEL_INLINE.exec(t);
    return m ? SLOT_OF[m[1]] : null;
  }
  /* JEG-1844: taxi / reserve / Yahoo NA slot labels: not lineup slots (labels stay as they were), only for the roster check */
  var RESERVE_LINE = /^\s*\|?\s*(TAXI|TX|RES|RESERVE|NA)\d?\s*(?:[\t|].*)?$/i;
  var EMPTY_LINE = /^\s*[(\-–]*\s*empty(?: slot)?\s*[)\-–]*\s*$/i;   /* an empty slot's row ("Empty", "(Empty)", "--empty--") */
  function labelCounts(text) {
    var c = {labels: 0, IR: 0, RESERVE: 0, EMPTY: 0};
    STARTERS.concat(["BENCH"]).forEach(function (k) { c[k] = 0; });
    String(text || "").split(/\r?\n/).forEach(function (l) { var s = slotOf(l); if (s) { c[s]++; c.labels++; } else if (RESERVE_LINE.test(l)) c.RESERVE++; else if (EMPTY_LINE.test(l)) c.EMPTY++; });
    return c;
  }
  /* JEG-2198: mark the players a rosters page lists on IR, taxi, reserve or NA (slot "IR" or "TAXI"; ddf-league.js notHeld).
     The label is the row's own: on the player's line or alone on the line right above. The same letters can be an injury
     status under another player's name, so IR or NA right under a player's own line is not the next row's label, and a
     team is marked only when every player read on it has a label (one from the second look, JEG-2216, does not count
     against it). Only slot changes. */
  var STATUS_TOO = /^\s*\|?\s*(?:IR|NA)\s*\|?\s*$/i;
  var LABEL_ONLY = /^\s*\|?\s*(?:\S+|super flex)\s*\|?\s*$/i;   /* a line with one word: a label, not "IR Josh Allen" */
  function markReserve(text, teams, extra, players) {
    var byName = {}, clip = function (l) { return String(l || "").trim().slice(0, 80); };
    var labelOf = function (l) { var r = RESERVE_LINE.exec(l), s = r ? null : slotOf(l); return r ? (/^T/i.test(r[1]) ? "TAXI" : "IR") : s; };
    blocks(text, teams.map(function (t) { return t.name; }), players).forEach(function (b) { byName[b.name] = b.text.split(/\r?\n/).filter(function (l) { return l.trim(); }); });
    teams.forEach(function (t, n) {
      var lines = byName[t.name] || [], at = {};
      lines.forEach(function (l, i) { if (at[clip(l)] === undefined) at[clip(l)] = i; });
      var isPlayer = {};
      t.players.concat(t.unmatched).forEach(function (e) { if (e.line) isPlayer[clip(e.line)] = 1; });
      var labels = function (e) {
        var i = at[clip(e.line)], above = i > 0 ? lines[i - 1] : "";
        if (i === undefined) return null;
        if (STATUS_TOO.test(above) && i > 1 && isPlayer[clip(lines[i - 2])]) above = "";
        return labelOf(lines[i]) || (LABEL_ONLY.test(above) ? labelOf(above) : null);
      };
      var own = t.players.slice(0, t.players.length - (extra && extra[n] ? extra[n].players : 0)).map(labels);
      if (!own.length || own.some(function (s) { return !s; })) return;
      t.players.concat(t.unmatched).forEach(function (e) { var s = labels(e); if (s === "IR" || s === "TAXI") e.slot = s; });
    });
  }
  function inferSettings(text, res, extra, players) {
    var teams = (res && res.teams) || [];
    /* a line read both as a player and as a kicker or defense (a kicker's name close to a skill player's) is one row */
    var counts = teams.map(function (t) {
      var lines = {};
      t.players.forEach(function (p) { if (p.line) lines[p.line] = 1; });
      return {name: t.name, count: t.players.length + t.unmatched.filter(function (u) { return !lines[u.line]; }).length};
    });
    /* rows only the second look read (JEG-2216) are roster spots. One it lists as not found
       never changes the lineup or bench: a row of a labelled page is counted by its label. */
    var late = function (i, k) { return extra && extra[i] ? extra[i][k] : 0; };
    var most = counts.reduce(function (a, t) { return Math.max(a, t.count); }, 0);
    var cutOff = function (list) { var top = Math.max.apply(null, list.concat(0)); return list.some(function (n) { return n === 0 || n < top / 2; }); };
    var partial = teams.length < 2 || (cutOff(counts.map(function (t) { return t.count; })) && cutOff(counts.map(function (t, i) { return t.count - late(i, "missing"); })));
    var out = {v: 1, teamsRead: teams.length, partial: partial,
      rostered: {perTeam: counts, total: counts.reduce(function (a, t) { return a + t.count; }, 0), max: most},
      teams: null, roster: {}, why: {}};
    if (partial) out.why.teams = "partial";
    /* a size the values do not run (6 to 20 teams read): a count between sizes rounds up (9 -> 10), below 8 uses 8, above 14 uses 14 (Jeremy, 2026-11-24), and the notice says so */
    else if (TEAM_SIZES.indexOf(teams.length) < 0 && teams.length >= 6 && teams.length <= 20) { out.teams = sizeFor(teams.length); out.why.teams = "rounded"; }
    /* 2 to 5 teams read is more often a partial copy than a whole league: the reader picks the size, as before */
    else if (TEAM_SIZES.indexOf(teams.length) < 0) out.why.teams = "unsupported";
    else out.teams = teams.length;
    STARTERS.concat(["BENCH"]).forEach(function (k) { out.roster[k] = null; });
    var fallbackSf = qbFlexSlots(text, teams.length);
    var none = function (why) { Object.keys(out.roster).forEach(function (k) { out.why[k] = why; }); };
    if (partial) { none("partial"); return out; }
    var byName = {};
    blocks(text, teams.map(function (t) { return t.name; }), players).forEach(function (b) { byName[b.name] = labelCounts(b.text); });
    var per = teams.map(function (t) { return byName[t.name] || labelCounts(""); });
    /* JEG-1844: roster slots each team's rows print (lineup, bench, IR, taxi / reserve / NA), for the roster check */
    per.forEach(function (c, i) { if (c.labels > 0) counts[i].slots = c.labels + c.RESERVE - c.EMPTY; });
    /* a whole roster shows a label on every row (empty slots too) and a bench: anything less is not a lineup to read.
       A taxi / reserve / NA row is a labelled row too, though not a lineup slot (JEG-1845). A row only the second look
       read needs no label (JEG-2216). */
    if (!per.every(function (c, i) { return c.BENCH > 0 && c.labels + c.RESERVE >= counts[i].count - late(i, "rows"); })) {
      none("no-labels");
      if (fallbackSf !== null) { out.roster.SUPERFLEX = fallbackSf; delete out.why.SUPERFLEX; }
      return out;
    }
    var within = function (k, n) { return n >= BOUNDS[k][0] && n <= BOUNDS[k][1]; };
    var kdefShown = per.some(function (c) { return c.K + c.DST > 0; });
    STARTERS.forEach(function (k) {
      var n = per[0][k];
      if ((k === "K" || k === "DST") && !kdefShown) out.why[k] = "no-labels";   /* a K and DEF table left out of the copy */
      else if (!per.every(function (c) { return c[k] === n; })) out.why[k] = "mixed";
      else if (!within(k, n)) out.why[k] = "bounds";
      else out.roster[k] = n;
    });
    if (out.roster.SUPERFLEX === null && fallbackSf !== null) { out.roster.SUPERFLEX = fallbackSf; delete out.why.SUPERFLEX; }
    {
      var bench = per.reduce(function (a, c) { return Math.max(a, c.BENCH); }, 0);
      if (STARTERS.every(function (k) { return out.roster[k] !== null; })) {
        var starting = STARTERS.reduce(function (a, k) { return a + out.roster[k]; }, 0);
        teams.forEach(function (t, i) { bench = Math.max(bench, counts[i].count - late(i, "missing") - per[i].IR - per[i].RESERVE - starting); });
      }
      if (within("BENCH", bench)) out.roster.BENCH = bench; else out.why.BENCH = "bounds";
    }
    return out;
  }
  /* what the second look needs: the players no source prices, and how the whole page prints a player */
  function lookOf(text, rows, opts) { var p = P(); return {others: opts.others, under: !!(opts.others && p && p.nameOverPosition(text, rows))}; }
  function read(text, rows, opts) {
    opts = opts || {};
    var raw = String(text || ""), out = {ok: false, reason: "empty", site: "unknown", strategy: "none", names: [], teams: []};
    if (!raw.trim()) return summarize(out);
    var p = P(), r = R(), byKey = rowsByKey(rows), ids = tableIds(opts.table), look = lookOf(raw, rows, opts);
    var live = p && p.parseLeague ? p.parseLeague(raw, rows, look) : {site: "unknown", teams: []};
    out.site = live.site || "unknown";
    var liveTeams = (live.teams || []).map(function (t) { return withExtra(team(t.teamName, t.players, t.unmatched, byKey, ids), t.extra); });
    var parsed = teamNames(raw, r, opts, look, rows), players = playerNames(rows, opts);
    out.names = (parsed.teams || []).map(function (t) { return t.name; });
    out.league = r && r.league ? r.league(raw, {teams: parsed.teams || []}) : null;
    var named = out.names.length > 1 ? byNames(raw, out.names, rows, byKey, ids, look, players) : [];
    var pick = null;
    if (withPlayers(liveTeams) >= 2) pick = {teams: liveTeams, how: "live"};
    if (withPlayers(named) >= 2 && (!pick || withPlayers(named) > withPlayers(pick.teams)
        || (withPlayers(named) === withPlayers(pick.teams) && matchedIn(named) > matchedIn(pick.teams)))) pick = {teams: named, how: "names:" + parsed.strategy};
    if (pick) {
      out.ok = true; out.reason = null; out.strategy = pick.how; out.teams = pick.teams;
      var extra = addExtra(out.teams, ids);
      if (!out.names.length || pick.how === "live") out.names = pick.teams.map(function (t) { return t.name; });
      var sf = qbFlexSlots(raw, out.teams.length);
      if (sf !== null) out.superflexSlots = sf;
      out.pasteSettings = inferSettings(raw, out, extra, players);
      markReserve(raw, out.teams, extra, players);
      return summarize(out);
    }
    /* one team's page (the reader copied My Team instead of the rosters page) */
    var one = p && p.parse ? p.parse(raw, rows) : null;
    if (one && one.mode !== "matchup" && one.matched > 0 && out.names.length < 2) {
      out.reason = "one-team";
      out.teams = [team("", one.players, one.unmatched, byKey, ids)];
      return summarize(out);
    }
    out.reason = "unreadable";
    return summarize(out);
  }

  function readWithNames(text, names, rows, opts) {
    opts = opts || {};
    var list = (names || []).map(function (n) { return String(n).replace(/\s+/g, " ").trim(); }).filter(Boolean);
    var byKey = rowsByKey(rows), ids = tableIds(opts.table), look = lookOf(text, rows, opts);
    var out = {ok: false, reason: "unreadable", site: P() ? P().detectSite(String(text || "")) : "unknown", strategy: "edited-names", names: list, teams: []};
    out.league = R() && R().league ? R().league(String(text || ""), {teams: list.map(function (n) { return {name: n}; })}) : null;
    if (list.length < 2) return summarize(out);
    var players = playerNames(rows, opts), teams = byNames(text, list, rows, byKey, ids, look, players);
    var extra = addExtra(teams, ids);
    var found = {};
    teams.forEach(function (t) { found[t.name.toLowerCase()] = 1; });
    /* a typed name we could not find in the paste still counts as a team (no players yet) */
    list.forEach(function (n) { if (!found[n.toLowerCase()]) teams.push({name: n, players: [], unmatched: []}); });
    out.teams = teams;
    out.ok = teams.length >= 2;
    out.reason = out.ok ? null : "unreadable";
    var sf = out.ok ? qbFlexSlots(text, teams.length) : null;
    if (sf !== null) out.superflexSlots = sf;
    if (out.ok) { out.pasteSettings = inferSettings(String(text || ""), out, extra, players); markReserve(String(text || ""), out.teams, extra, players); }
    return summarize(out);
  }

  /* the sessionStorage record setup.html and the workspace pages read (ddf:pasted) */
  function today() { var d = new Date(); return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2) + "-" + ("0" + d.getDate()).slice(-2); }
  /* JEG-1564: enteredAt = the local date of this read; suggestedName / leagueId / platform from the page header
     (rosterparse league()). The name is only a suggestion: setup.html saves `name` when the reader confirms it.
     leagueId stays on this device (never in links or titles). */
  function record(result, source) {
    var lg = result.league || {};
    var rec = {v: 1, source: source || "paste", site: result.site || "unknown", me: null, enteredAt: today(),
      suggestedName: lg.leagueName || null, leagueId: lg.leagueId || null, platform: lg.platform || null,
      teams: result.teams.map(function (t) { return {name: t.name, players: t.players, unmatched: t.unmatched}; }),
      pasteSettings: result.pasteSettings || null};
    /* what an imported league has that the values cannot reflect (sleeper-import.js fitOf), for settings.html to say */
    if (result.fit) rec.fit = result.fit;
    return rec;
  }

  /* teams given as their own blocks of lines ({name, text}), read by the live matcher one team at a time: the same
     reading as a paste, without finding team names in one long text (JEG-1570, Sleeper). slots (optional): {line: "IR" |
     "TAXI"} for the players the platform lists there (JEG-2141, JEG-2198); it is never part of the text that is matched.
     Every line is one player here, so a line that reaches nobody is always listed as 'missing' (JEG-2216) */
  function fromBlocks(list, rows, opts) {
    opts = opts || {};
    var p = P(), byKey = rowsByKey(rows), ids = tableIds(opts.table);
    var out = {ok: false, reason: "unreadable", site: opts.site || "unknown", strategy: opts.strategy || "blocks", names: [], teams: []};
    out.teams = (list || []).map(function (b) {
      var ex = p && p.extractPlayers ? p.extractPlayers(String(b.text || ""), rows, {others: opts.others || [], rowPerLine: true, under: false}) : {players: [], unmatched: []};
      return withExtra(team(b.name, ex.players, ex.unmatched, byKey, ids), ex.extra ? [ex.extra] : []);
    });
    addExtra(out.teams, ids, true);
    out.teams.forEach(function (t, i) {
      var slots = list[i].slots;
      if (slots) t.players.concat(t.unmatched).forEach(function (e) { if (slots[e.line]) e.slot = slots[e.line]; });
    });
    out.names = out.teams.map(function (t) { return t.name; });
    out.ok = out.teams.length >= 2;
    out.reason = out.ok ? null : "unreadable";
    return summarize(out);
  }

  /* ---- JEG-1689: paste-read settings on the engine and on settings.html ----
     ddf:pasted.pasteSettings is what the paste showed; ddf:pasted.confirmed {field: value} is what the reader confirmed
     or changed on settings.html (a field there is never set from the paste again). Fields: teams and the engine roster
     keys. */
  var FIELDS = ["teams", "QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BENCH"];
  function inferredValue(ps, f) {
    if (!ps) return null;
    var v = f === "teams" ? ps.teams : (ps.roster || {})[f];
    return Number.isInteger(v) ? v : null;
  }
  /* the fields the paste set and the reader has not confirmed yet */
  function pendingFields(ps, confirmed) {
    confirmed = confirmed || {};
    return FIELDS.filter(function (f) { return inferredValue(ps, f) !== null && !Object.prototype.hasOwnProperty.call(confirmed, f); });
  }
  /* DDF.engine.apply partial for the pending fields; null when there is nothing to set */
  function enginePatch(ps, confirmed) {
    var out = {}, roster = {};
    pendingFields(ps, confirmed).forEach(function (f) {
      var v = inferredValue(ps, f);
      if (f === "teams") out.teams = v;
      else if (f === "SUPERFLEX") out.superflexSlots = v;
      else roster[f] = v;
    });
    if (Object.keys(roster).length) out.roster = roster;
    return Object.keys(out).length ? out : null;
  }
  /* the same league read again (same team names): the reader's confirmations carry over */
  function sameLeague(a, b) {
    var names = function (r) { return r && Array.isArray(r.teams) ? r.teams.map(function (t) { return String(t.name || "").toLowerCase(); }).sort().join("\n") : null; };
    var x = names(a);
    return x !== null && x === names(b);
  }

  /* settings.html notice. view: {pending:[field], values:{field: n} (now on the form), standard:{field: n}}.
     -> {show, lines:[sentence], standardText}: show false = the page keeps its "Roster sizes are optional" text only. */
  var NAMES = {QB: "QB", RB: "RB", WR: "WR", TE: "TE", FLEX: "FLEX", SUPERFLEX: "SUPERFLEX", K: "K", DST: "DEF", BENCH: "bench"};
  function listText(parts) {
    if (parts.length < 2) return parts.join("");
    return parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1];
  }
  function lineupText(fields, values) {
    return listText(fields.filter(function (f) { return f !== "BENCH" && (f !== "SUPERFLEX" || values[f] > 0); })
      .map(function (f) { return values[f] + " " + NAMES[f]; }));
  }
  function benchText(n) { return n + " bench " + (n === 1 ? "spot" : "spots"); }
  var plural = function (n, one, many) { return n + " " + (n === 1 ? one : many); };
  function pasteNotice(ps, view) {
    view = view || {};
    var values = view.values || {}, standard = view.standard || {}, pending = view.pending || [];
    if (!ps) return {show: false, lines: []};
    var lines = [], r = ps.rostered || {}, per = r.perTeam || [];
    var inferred = FIELDS.filter(function (f) { return inferredValue(ps, f) !== null; });
    var slots = inferred.filter(function (f) { return f !== "teams"; });
    var lineup = slots.filter(function (f) { return f !== "BENCH"; });
    if (ps.partial) {
      var short = per.slice().sort(function (a, b) { return a.count - b.count; })[0];
      lines.push("Your paste looks cut off: " + (short ? short.name + (short.count ? " shows only " + plural(short.count, "player", "players") : " shows no players") : "a team is missing")
        + ", while other teams show up to " + r.max + ". We left your team count (" + values.teams + ") and lineup as they were. Copy the whole rosters page again, or set them below.");
      return {show: true, lines: lines, rosterInferred: false};
    }
    var unsupported = !!(ps.why && ps.why.teams === "unsupported"), rounded = !!(ps.why && ps.why.teams === "rounded");
    if (!inferred.length && !unsupported) return {show: false, lines: [], rosterInferred: false};
    var even = per.length > 0 && per.every(function (t) { return t.count === r.max; });
    lines.push("We read " + plural(ps.teamsRead, "team", "teams") + " and " + plural(r.total, "player", "players") + " from your paste, "
      + (even ? r.max + " on each roster." : "up to " + r.max + " on a roster."));
    var did = [];
    if (inferred.indexOf("teams") >= 0 && !rounded) did.push("set the team count to " + values.teams);
    if (lineup.length) did.push("guessed your lineup as " + lineupText(lineup, values) + (slots.indexOf("BENCH") >= 0 ? ", plus " + benchText(values.BENCH) : ""));
    else if (slots.indexOf("BENCH") >= 0) did.push("guessed " + benchText(values.BENCH));
    if (did.length) lines.push("We " + did.join(" and ") + ".");
    if (rounded) lines.push("Values are for 8, 10, 12 or 14 teams, so we use " + ps.teams + (ps.teams >= ps.teamsRead ? ", the closest size at or above yours." : "."));
    if (unsupported) lines.push("We can value leagues of 8, 10, 12 or 14 teams, so the team count stays at " + values.teams + ". Pick the closest size below.");
    var left = FIELDS.slice(1).filter(function (f) { return inferred.indexOf(f) < 0 && (f !== "SUPERFLEX" || values[f] > 0); });
    if (slots.length && left.length) {
      var std = left.every(function (f) { return values[f] === standard[f]; });
      var leftText = listText([lineupText(left, values)].concat(left.indexOf("BENCH") >= 0 ? [benchText(values.BENCH)] : []).filter(Boolean));
      lines.push("Your paste didn't clearly show your " + listText(left.map(function (f) { return NAMES[f]; })) + " spots, so we kept "
        + (std ? "the standard " : "your current ") + leftText + ".");
    }
    if (pending.length) lines.push("Please check each one marked \u201cFrom your paste\u201d against your league's settings. A paste shows who is on each roster, not every league rule, and it doesn't show scoring.");
    else if (inferred.length) lines.push("You've checked these. You can still change any of them below.");
    return {show: true, lines: lines, rosterInferred: slots.length > 0};
  }

  var api = {read: read, readWithNames: readWithNames, fromBlocks: fromBlocks, record: record, qbFlexSlots: qbFlexSlots, inferSettings: inferSettings, slotOf: slotOf, _blocks: blocks,
    teamCount: teamCount, rosterCheck: rosterCheck,
    FIELDS: FIELDS, inferredValue: inferredValue, pendingFields: pendingFields, enginePatch: enginePatch, sameLeague: sameLeague, pasteNotice: pasteNotice};
  root.DDF = root.DDF || {};
  root.DDF.leaguePaste = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
