// DDF draft tool: the Keepers card on Setup (JEG-2296).
// A keeper is a sale or pick marked as one (DraftCore.makePick), so the roster
// spots, link and Drafted screen already know him. He costs a price in an
// auction and a round in a snake draft: PRICE and ROUND below are all that
// differs. The auction's limits, the delete popup and the type-to-find team
// list are draft-drafted.js's own.
(function (root) {
  "use strict";

  var OURS = ["me", "you", "us", "my team"];

  // "3", "Rd 3", "round 3", "3rd" -> 3, else null.
  function readRound(text) {
    var m = /^\s*(?:r|rd\.?|round)?\s*(\d{1,3})(?:st|nd|rd|th)?\s*$/i.exec(String(text));
    return m ? Number(m[1]) : null;
  }

  // host: {app, esc, player, commit, render, playerItems, shared: DraftDrafted's,
  //   pickLabel(pick number)}
  function create(host) {
    var C = root.DraftCore, D = root.DraftDrafted, RP = root.DDFRosterPaste, doc = root.document;
    var app = host.app, esc = host.esc, player = host.player, S = host.shared;
    var form, wrong, gone, paste = { text: "", open: false, note: null, lines: [] };

    function reset() { form = { key: null, team: null, price: "" }; wrong = gone = null; paste.note = null; paste.lines = []; }
    reset();

    function $(id) { return doc.getElementById(id); }
    function here() { return app.view === "setup" && !!app.state; }
    function setPlayer(key) { if (key !== form.key && form.key != null) form.price = ""; form.key = key; }
    // The player in the entry row, dropped if he was taken some other way meanwhile.
    function pending() {
      if (form.key != null && (app.model.pos[form.key] == null || S.indexOf(form.key) !== -1)) setPlayer(null);
      return form.key;
    }

    // ---- what he costs. read(text) -> {price} or {error}; refusal(pick index,
    // or -1 for a new one, ...) -> why he can't be kept for it, or "".
    var PRICE = { id: "kp-price", label: "Price", cls: "f money", noun: "a price", hint: "price", example: [52, 38],
      intro: "Add each kept player and what he costs. He fills a roster spot, and the price comes off his team\u2019s money.",
      show: function (v) { return "$" + v; }, said: function (v) { return "$" + v; },
      aria: function (name) { return "Price " + name + " was kept for"; },
      total: function (mine) { return mine.length + " for $" + mine.reduce(function (n, p) { return n + p[2]; }, 0); },
      read: function (text) { return S.checkPrice(text); },
      refusal: function (i, key, team, price) { return S.refusal(S.room(i), key, team, price, true); },
      teams: function (q) { return S.teamItems(S.room(-1), D.dollars(form.price), q); } };
    var ROUND = { id: "kp-round", label: "Round", cls: "f", noun: "a round", hint: "round", example: [3, 8],
      intro: "Add each kept player and the round he costs. He fills a roster spot, and his team\u2019s pick in that round is skipped.",
      show: function (v) { return "Rd " + v; }, said: function (v) { return "round " + v; },
      aria: function (name) { return "Round " + name + " was kept in"; },
      total: function (mine) { return mine.length + " kept"; },
      read: function (text) {
        var round = readRound(text), most = C.snakeSeats(app.state).rounds;
        if (round === null) return { error: String(text).trim() ? "Type a round from 1 to " + most + "." : "Type the round." };
        return round < 1 || round > most ? { error: "The draft has rounds 1 to " + most + "." } : { price: round };
      },
      refusal: function (i, key, team, round) {
        var seats = C.snakeSeats(app.state), name = S.teamName(team), you = team === app.state.me, n = app.state.league.teams.length;
        var other = seats.kept.filter(function (p) { return p[0] !== key && p[1] === team && p[2] === round; })[0];
        if (other) return name + (you ? " already keep " : " already keeps ") + player(other[0]).name + " in round " + round + ".";
        if (seats.order.indexOf(team, (round - 1) * n) + 1 <= seats.last) return name + (you ? " have" : " has") + " already picked in round " + round + ".";
        return i === -1 ? S.noSpot(S.room(-1), key, team) : fixed(key);
      },
      teams: function (q) {
        return app.state.league.teams.map(function (t, i) {
          var kept = app.state.picks.filter(function (p) { return C.isKeeper(p) && p[1] === i; }).length;
          return { value: i, name: S.teamName(i), find: (S.teamName(i) + " " + t.name).toLowerCase(), note: kept ? kept + " kept" : "" };
        }).filter(function (o) { return o.find.indexOf(q) !== -1; });
      } };
    function cost() { return app.state.snake ? ROUND : PRICE; }
    // Snake: once the draft is past a kept pick, freeing it would hand every later pick to another team.
    function fixed(key) {
      var seats = C.snakeSeats(app.state), at = seats.no[key];
      return at && at < seats.last ? "The draft is past his pick, " + host.pickLabel(at) + ". Undo back to it first." : "";
    }

    // Keep a player. -> "" when done, else why not.
    function keep(key, team, price) {
      var why = cost().refusal(-1, key, team, price);
      if (!why) app.state.picks.push(C.makePick(key, team, price, false, true));
      return why;
    }
    function add() {
      var key = pending(), field = cost().id, got = cost().read(form.price);
      var stop = function (text, id) { wrong = text; host.render(); S.focus(id); };
      if (!key) return stop("Pick a player.", "kp-pl");
      if (form.team == null) return stop("Pick his team.", "kp-tm");
      if (got.error) return stop(got.error, field);
      var why = keep(key, form.team, got.price);
      if (why) return stop(why, field);
      setPlayer(null); wrong = gone = null;
      host.commit();
      S.focus("kp-pl"); // the team stays filled for his next keeper
    }
    // -> true when there is something to redraw: a new price or round, or why not.
    function editPrice(el) {
      var i = S.indexOf(el.getAttribute("data-kprice")), p = app.state.picks[i];
      if (!p || el.value === el.defaultValue) return false;
      var got = cost().read(el.value), same = !got.error && got.price === p[2];
      var why = got.error || (same ? "" : cost().refusal(i, p[0], p[1], got.price));
      // A price already over the limit can still be corrected downward.
      var better = !got.error && !app.state.snake && got.price <= p[2];
      wrong = why && !better ? why + " Nothing changed." : null; gone = null;
      if (!wrong && !(same && app.state.snake)) app.state.picks[i] = C.makePick(p[0], p[1], got.price, !!why && C.isOverride(p), true);
      el.value = cost().show(app.state.picks[i][2]);
      return true;
    }
    function askDelete(key) {
      if (!app.state.snake) return S.ask(key, deleted);
      var p = app.state.picks[S.indexOf(key)], why = p && fixed(key);
      if (!p) return;
      if (why) { wrong = why + " Nothing changed."; gone = null; host.render(); return S.focus("kpx-" + key); }
      S.ask(key, deleted, "Keeper, " + S.teamName(p[1]) + ", round " + p[2] + ". He goes back to available, and " +
        (p[1] === app.state.me ? "you pick" : "the team picks") + " in round " + p[2] + " again.");
    }
    function deleted(pick, i) {
      gone = { pick: pick, at: i }; wrong = null;
      host.commit();
      S.focus("kp-undelete");
    }
    function undelete() {
      if (!gone || S.indexOf(gone.pick[0]) !== -1) return;
      var pick = gone.pick, why = C.isOverride(pick) && !app.state.snake ? "" : cost().read(cost().show(pick[2])).error || cost().refusal(-1, pick[0], pick[1], pick[2]);
      if (why) { wrong = why + " " + player(pick[0]).name + " was not put back."; gone = null; return host.render(); }
      app.state.picks.splice(gone.at, 0, pick);
      gone = null;
      host.commit();
      S.focus("kpc-" + pick[0]);
    }

    // ---- paste several: "Player, Team, Price" (or Round) a line
    // A full name wins over a partial one, so "Team 1" is never confused with "Team 12".
    function readTeam(text) {
      var q = text.trim().toLowerCase(), names = app.state.league.teams.map(function (t) { return String(t.name).trim().toLowerCase(); });
      var find = function (test) { return names.map(function (n, i) { return test(n) ? i : -1; }).filter(function (i) { return i !== -1; }); };
      var hits = q ? find(function (n) { return n === q; }) : [];
      if (!hits.length && OURS.indexOf(q) !== -1) return { team: app.state.me };
      if (!hits.length && q) hits = find(function (n) { return n.indexOf(q) === 0; });
      if (hits.length === 1) return { team: hits[0] };
      return { error: !q ? "The team is missing." : hits.length ? "More than one team matches \u201c" + text.trim() + "\u201d." : "No team called \u201c" + text.trim() + "\u201d." };
    }
    function readPlayer(name, index) {
      if (!name) return { error: "The player is missing." };
      var hit = RP.matchCandidate({ name: name, posHint: null, teamHint: null }, index, {});
      if (hit && hit.match) return { key: String(hit.match.player_key) };
      return { error: /^ambiguous/.test((hit && hit.reason) || "") ? "More than one player is called \u201c" + name + "\u201d. Add him above." : "No player called \u201c" + name + "\u201d." };
    }
    // -> "" when the keeper was added, else why not.
    function addLine(line, index) {
      var parts = line.split(line.indexOf("\t") !== -1 ? "\t" : ",").map(function (x) { return x.trim(); });
      if (parts.length !== 3) return "Needs a player, a team and " + cost().noun + ".";
      var who = readPlayer(parts[0], index), team = readTeam(parts[1]), got = cost().read(parts[2]);
      if (who.error || team.error || got.error) return who.error || team.error || got.error;
      if (S.indexOf(who.key) !== -1) return player(who.key).name + " is already taken.";
      return keep(who.key, team.team, got.price);
    }
    function addPaste() {
      var index = RP.buildIndex(Object.keys(app.model.players).map(function (k) {
        var p = app.model.players[k];
        return { player_key: k, name: p.name, pos: p.pos === "DST" ? "DEF" : p.pos, team: p.team || "" };
      }).filter(function (r) { return r.name; }));
      var left = [], added = 0;
      paste.lines = [];
      paste.text.split("\n").forEach(function (line) {
        if (!line.trim()) return;
        var why = addLine(line, index);
        if (why) { left.push(line); paste.lines.push(line.trim() + ": " + why); } else added += 1;
      });
      paste.text = left.join("\n"); paste.open = true; wrong = gone = null;
      paste.note = !added && !left.length ? "Paste at least one line." : added + (added === 1 ? " keeper" : " keepers") + " added." +
        (left.length ? " " + left.length + (left.length === 1 ? " line needs" : " lines need") + " a fix:" : "");
      host.commit();
      // Not selected: the next key typed must not wipe the lines that need a fix.
      $(left.length ? "kp-paste" : "kp-paste-add").focus({ preventScroll: true });
    }

    // ---- the card
    function pasteHtml() {
      return '<details id="kp-more"' + (paste.open ? " open" : "") + '><summary>Paste several</summary><div class="stack">' +
        '<label for="kp-paste" class="small">One keeper on each line: player, team, ' + cost().hint + "</label>" +
        '<textarea id="kp-paste" rows="4" placeholder="Bijan Robinson, Team 4, ' + cost().example[0] + "&#10;Puka Nacua, me, " + cost().example[1] + '">' + esc(paste.text) + "</textarea>" +
        (paste.note ? '<div class="' + (paste.lines.length ? "warn" : "note") + ' small" id="kp-paste-msg" role="status"><p>' + esc(paste.note) + "</p>" +
          (paste.lines.length ? '<ul id="kp-paste-errors">' + paste.lines.map(function (l) { return "<li>" + esc(l) + "</li>"; }).join("") + "</ul>" : "") + "</div>" : "") +
        '<div class="row"><button type="button" id="kp-paste-add">Add keepers</button></div></div></details>';
    }
    function listHtml() {
      var kept = app.state.picks.filter(C.isKeeper);
      if (!kept.length) return '<p class="muted small" id="kp-empty">No keepers yet.</p>';
      var order = app.state.league.teams.map(function (t, i) { return i; }).sort(function (a, b) { return (b === app.state.me) - (a === app.state.me) || a - b; });
      var seats = app.state.snake ? C.snakeSeats(app.state) : null, c = cost();
      return '<div id="kp-list">' + order.map(function (t) {
        var mine = kept.filter(function (p) { return p[1] === t; });
        if (seats) mine.sort(function (a, b) { return a[2] - b[2]; });
        if (!mine.length) return "";
        return '<div class="kp-team"><b>' + esc(S.teamName(t)) + '</b><span class="muted">' + c.total(mine) + "</span></div>" + mine.map(function (p) {
          var k = esc(p[0]), pl = player(p[0]), name = esc(pl.name);
          return '<div class="kp-row" data-key="' + k + '"><span>' + name + ' <small class="muted">' + esc(pl.pos + (pl.team ? " " + pl.team : "") + (seats && seats.no[p[0]] ? " \u00b7 pick\u00a0" + host.pickLabel(seats.no[p[0]]) : "")) + "</small></span>" +
            '<input type="text" id="kpc-' + k + '" data-kprice="' + k + '" inputmode="numeric" autocomplete="off" aria-label="' + c.aria(name) + '" value="' + c.show(p[2]) + '">' +
            '<button type="button" class="x" id="kpx-' + k + '" data-kdel="' + k + '" aria-label="Delete ' + name + '">\u00d7</button>' +
            (seats && seats.loose.indexOf(p) !== -1 ? '<p class="warn small kp-loose">' + (p[2] > seats.rounds ? "The draft has " + seats.rounds + " rounds" : "Another keeper has that pick") + ", so he uses up no pick. Change his round.</p>" : "") + "</div>";
        }).join("");
      }).join("") + "</div>";
    }
    function html() {
      var key = pending(), c = cost();
      return '<div class="card stack" id="keepers-card"><h2>Keepers</h2>' +
        '<p class="small muted">' + c.intro + "</p>" +
        '<div class="add-row" id="kp-entry"><div class="f' + (key ? " hast" : "") + '"><label for="kp-pl">Player</label>' + S.combo("kp-pl", "kp-pl", key ? player(key).name : "", 'placeholder="Type a name"') + (key ? S.tag(key) : "") + "</div>" +
        '<div class="f"><label for="kp-tm">Team</label>' + S.combo("kp-tm", "kp-tm", form.team == null ? "" : S.teamName(form.team), 'placeholder="Team"') + "</div>" +
        '<div class="' + c.cls + '"><label for="' + c.id + '">' + c.label + '</label><input type="text" id="' + c.id + '" inputmode="numeric" autocomplete="off" value="' + esc(form.price) + '"></div>' +
        '<button type="button" class="primary save" id="kp-save">Add keeper</button></div>' +
        (wrong ? '<p class="warn small" id="kp-wrong" role="status">' + esc(wrong) + "</p>" : "") + pasteHtml() +
        (gone ? '<div class="dmsg" role="status"><span>Deleted ' + esc( player(gone.pick[0]).name + ", " + c.said(gone.pick[2]) + ", " + S.teamName(gone.pick[1])) + '.</span><button type="button" id="kp-undelete">Undo</button></div>' : "") +
        listHtml() + "</div>";
    }

    var fields = {
      "kp-pl": { items: function (q) { return host.playerItems(q); },
        pick: function (key) { setPlayer(key); wrong = null; host.render(); S.focus("kp-tm"); },
        leave: function (el) { el.value = pending() ? player(form.key).name : ""; } },
      "kp-tm": { items: function (q) { return cost().teams(q); },
        start: function (items) { return Math.max(0, items.map(function (o) { return o.value; }).indexOf(form.team)); },
        pick: function (i) { form.team = i; wrong = null; host.render(); S.focus(cost().id); },
        leave: function (el) { el.value = form.team == null ? "" : S.teamName(form.team); } }
    };

    function bind() {
      doc.addEventListener("click", function (e) {
        var b = e.target.closest && e.target.closest("button");
        if (!b || !here()) return;
        if (b.id === "kp-save") return add();
        if (b.id === "kp-undelete") return undelete();
        if (b.id === "kp-paste-add") return addPaste();
        if (b.hasAttribute("data-kdel")) return askDelete(b.getAttribute("data-kdel"));
      });
      doc.addEventListener("change", function (e) {
        if (e.target.hasAttribute("data-kprice") && !app.drawing && editPrice(e.target)) S.saveSoon();
      });
      doc.addEventListener("input", function (e) {
        if (e.target.id === "kp-price" || e.target.id === "kp-round") form.price = e.target.value;
        if (e.target.id === "kp-paste") paste.text = e.target.value;
      });
      doc.addEventListener("toggle", function (e) { if (e.target.id === "kp-more") paste.open = e.target.open; }, true);
      doc.addEventListener("focusin", function (e) { if (e.target.hasAttribute("data-kprice")) e.target.select(); });
      doc.addEventListener("keydown", function (e) {
        var t = e.target;
        if (!here() || !t.closest || !t.closest("#keepers-card") || e.metaKey || e.ctrlKey || e.altKey) return;
        if (e.key === "Enter" && e.repeat && t.id !== "kp-paste") return e.preventDefault(); // a held Enter acts once
        if (t.id === cost().id && e.key === "Enter") { e.preventDefault(); return add(); }
        if (!t.hasAttribute("data-kprice")) return;
        if (e.key === "Enter") { e.preventDefault(); if (editPrice(t)) { host.commit(); S.focus(t.id); } }
        else if (e.key === "Escape") { t.value = t.defaultValue; t.blur(); }
        else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          var cells = [].slice.call(doc.querySelectorAll("#kp-list [data-kprice]")), to = cells[cells.indexOf(t) + (e.key === "ArrowDown" ? 1 : -1)];
          e.preventDefault();
          if (to) to.focus();
        }
      });
    }

    // Undo belongs to the moment: sales made on another screen may have used his money or spot.
    function leave() { wrong = gone = null; }

    return { html: html, fields: fields, bind: bind, reset: reset, leave: leave };
  }

  root.DraftKeepers = { create: create };
})(typeof globalThis !== "undefined" ? globalThis : this);
