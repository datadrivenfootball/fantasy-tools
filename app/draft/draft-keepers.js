// DDF draft tool: the Keepers card on the auction's Setup screen (JEG-2296).
// A keeper is a sale marked as one (DraftCore.makePick), so the money, roster
// spots, link and Drafted screen already know him. The limits, the delete popup
// and the type-to-find team list are draft-drafted.js's own.
(function (root) {
  "use strict";

  var OURS = ["me", "you", "us", "my team"];

  // host: {app, esc, player, commit, render, playerItems, shared: DraftDrafted's}
  function create(host) {
    var C = root.DraftCore, D = root.DraftDrafted, RP = root.DDFRosterPaste, doc = root.document;
    var app = host.app, esc = host.esc, player = host.player, S = host.shared;
    var form, wrong, gone, paste = { text: "", open: false, note: null, lines: [] };

    function reset() { form = { key: null, team: null, price: "" }; wrong = gone = null; paste.note = null; paste.lines = []; }
    reset();

    function $(id) { return doc.getElementById(id); }
    function here() { return app.view === "setup" && app.state && !app.state.snake; }
    function setPlayer(key) { if (key !== form.key && form.key != null) form.price = ""; form.key = key; }
    // The player in the entry row, dropped if he was taken some other way meanwhile.
    function pending() {
      if (form.key != null && (app.model.pos[form.key] == null || S.indexOf(form.key) !== -1)) setPlayer(null);
      return form.key;
    }

    // Keep a player. -> "" when done, else why not.
    function keep(key, team, price) {
      var why = S.refusal(S.room(-1), key, team, price, true);
      if (!why) app.state.picks.push(C.makePick(key, team, price, false, true));
      return why;
    }
    function add() {
      var key = pending(), got = S.checkPrice(form.price);
      var stop = function (text, id) { wrong = text; host.render(); S.focus(id); };
      if (!key) return stop("Pick a player.", "kp-pl");
      if (form.team == null) return stop("Pick his team.", "kp-tm");
      if (got.error) return stop(got.error, "kp-price");
      var why = keep(key, form.team, got.price);
      if (why) return stop(why, "kp-price");
      setPlayer(null); wrong = gone = null;
      host.commit();
      S.focus("kp-pl"); // the team stays filled for his next keeper
    }
    // -> true when there is something to redraw: a new price, or why not.
    function editPrice(el) {
      var i = S.indexOf(el.getAttribute("data-kprice")), p = app.state.picks[i];
      if (!p || el.value === el.defaultValue) return false;
      var got = S.checkPrice(el.value), why = got.error || S.refusal(S.room(i), p[0], p[1], got.price, true);
      // A price already over the limit can still be corrected downward.
      var better = !got.error && got.price <= p[2];
      wrong = why && !better ? why + " Nothing changed." : null; gone = null;
      if (!wrong) app.state.picks[i] = C.makePick(p[0], p[1], got.price, !!why && C.isOverride(p), true);
      el.value = "$" + app.state.picks[i][2];
      return true;
    }
    function deleted(pick, i) {
      gone = { pick: pick, at: i }; wrong = null;
      host.commit();
      S.focus("kp-undelete");
    }
    function undelete() {
      if (!gone || S.indexOf(gone.pick[0]) !== -1) return;
      var pick = gone.pick, why = C.isOverride(pick) ? "" : S.refusal(S.room(-1), pick[0], pick[1], pick[2], true);
      if (why) { wrong = why + " " + player(pick[0]).name + " was not put back."; gone = null; return host.render(); }
      app.state.picks.splice(gone.at, 0, pick);
      gone = null;
      host.commit();
      S.focus("kpc-" + pick[0]);
    }

    // ---- paste several: "Player, Team, Price" a line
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
      if (parts.length !== 3) return "Needs a player, a team and a price.";
      var who = readPlayer(parts[0], index), team = readTeam(parts[1]), got = S.checkPrice(parts[2]);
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
        '<label for="kp-paste" class="small">One keeper on each line: player, team, price</label>' +
        '<textarea id="kp-paste" rows="4" placeholder="Bijan Robinson, Team 4, 52&#10;Puka Nacua, me, 38">' + esc(paste.text) + "</textarea>" +
        (paste.note ? '<div class="' + (paste.lines.length ? "warn" : "note") + ' small" id="kp-paste-msg" role="status"><p>' + esc(paste.note) + "</p>" +
          (paste.lines.length ? '<ul id="kp-paste-errors">' + paste.lines.map(function (l) { return "<li>" + esc(l) + "</li>"; }).join("") + "</ul>" : "") + "</div>" : "") +
        '<div class="row"><button type="button" id="kp-paste-add">Add keepers</button></div></div></details>';
    }
    function listHtml() {
      var kept = app.state.picks.filter(C.isKeeper);
      if (!kept.length) return '<p class="muted small" id="kp-empty">No keepers yet.</p>';
      var order = app.state.league.teams.map(function (t, i) { return i; }).sort(function (a, b) { return (b === app.state.me) - (a === app.state.me) || a - b; });
      return '<div id="kp-list">' + order.map(function (t) {
        var mine = kept.filter(function (p) { return p[1] === t; });
        if (!mine.length) return "";
        return '<div class="kp-team"><b>' + esc(S.teamName(t)) + '</b><span class="muted">' + mine.length + " for $" + mine.reduce(function (n, p) { return n + p[2]; }, 0) + "</span></div>" + mine.map(function (p) {
          var k = esc(p[0]), pl = player(p[0]), name = esc(pl.name);
          return '<div class="kp-row" data-key="' + k + '"><span>' + name + ' <small class="muted">' + esc(pl.pos + (pl.team ? " " + pl.team : "")) + "</small></span>" +
            '<input type="text" id="kpc-' + k + '" data-kprice="' + k + '" inputmode="numeric" autocomplete="off" aria-label="Price ' + name + ' was kept for" value="$' + p[2] + '">' +
            '<button type="button" class="x" id="kpx-' + k + '" data-kdel="' + k + '" aria-label="Delete ' + name + '">\u00d7</button></div>';
        }).join("");
      }).join("") + "</div>";
    }
    function html() {
      var key = pending();
      return '<div class="card stack" id="keepers-card"><h2>Keepers</h2>' +
        '<p class="small muted">Add each kept player and what he costs. He fills a roster spot, and the price comes off his team\u2019s money.</p>' +
        '<div class="add-row" id="kp-entry"><div class="f' + (key ? " hast" : "") + '"><label for="kp-pl">Player</label>' + S.combo("kp-pl", "kp-pl", key ? player(key).name : "", 'placeholder="Type a name"') + (key ? S.tag(key) : "") + "</div>" +
        '<div class="f"><label for="kp-tm">Team</label>' + S.combo("kp-tm", "kp-tm", form.team == null ? "" : S.teamName(form.team), 'placeholder="Team"') + "</div>" +
        '<div class="f money"><label for="kp-price">Price</label><input type="text" id="kp-price" inputmode="numeric" autocomplete="off" value="' + esc(form.price) + '"></div>' +
        '<button type="button" class="primary save" id="kp-save">Add keeper</button></div>' +
        (wrong ? '<p class="warn small" id="kp-wrong" role="status">' + esc(wrong) + "</p>" : "") + pasteHtml() +
        (gone ? '<div class="dmsg" role="status"><span>Deleted ' + esc(player(gone.pick[0]).name + ", $" + gone.pick[2] + ", " + S.teamName(gone.pick[1])) + '.</span><button type="button" id="kp-undelete">Undo</button></div>' : "") +
        listHtml() + "</div>";
    }

    var fields = {
      "kp-pl": { items: function (q) { return host.playerItems(q); },
        pick: function (key) { setPlayer(key); wrong = null; host.render(); S.focus("kp-tm"); },
        leave: function (el) { el.value = pending() ? player(form.key).name : ""; } },
      "kp-tm": { items: function (q) { return S.teamItems(S.room(-1), D.dollars(form.price), q); },
        start: function (items) { return Math.max(0, items.map(function (o) { return o.value; }).indexOf(form.team)); },
        pick: function (i) { form.team = i; wrong = null; host.render(); S.focus("kp-price"); },
        leave: function (el) { el.value = form.team == null ? "" : S.teamName(form.team); } }
    };

    function bind() {
      doc.addEventListener("click", function (e) {
        var b = e.target.closest && e.target.closest("button");
        if (!b || !here()) return;
        if (b.id === "kp-save") return add();
        if (b.id === "kp-undelete") return undelete();
        if (b.id === "kp-paste-add") return addPaste();
        if (b.hasAttribute("data-kdel")) return S.ask(b.getAttribute("data-kdel"), deleted);
      });
      doc.addEventListener("change", function (e) {
        if (e.target.hasAttribute("data-kprice") && !app.drawing && editPrice(e.target)) S.saveSoon();
      });
      doc.addEventListener("input", function (e) {
        if (e.target.id === "kp-price") form.price = e.target.value;
        if (e.target.id === "kp-paste") paste.text = e.target.value;
      });
      doc.addEventListener("toggle", function (e) { if (e.target.id === "kp-more") paste.open = e.target.open; }, true);
      doc.addEventListener("focusin", function (e) { if (e.target.hasAttribute("data-kprice")) e.target.select(); });
      doc.addEventListener("keydown", function (e) {
        var t = e.target;
        if (!here() || !t.closest || !t.closest("#keepers-card") || e.metaKey || e.ctrlKey || e.altKey) return;
        if (e.key === "Enter" && e.repeat && t.id !== "kp-paste") return e.preventDefault(); // a held Enter acts once
        if (t.id === "kp-price" && e.key === "Enter") { e.preventDefault(); return add(); }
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
