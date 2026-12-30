// DDF draft tool: Keepers card on the auction Setup screen (JEG-2296).
// Lets a user add, edit and delete keeper picks before the auction starts.
// Reuses DraftDrafted.dollars() and the shared #del popup from index.html.
// Loaded before draft-app.js; exposes window.DraftKeepers.
(function (root) {
  "use strict";

  // host: {app, esc, player, commit, render, playerItems(query, ownKey)}
  function create(host) {
    var C = root.DraftCore, E = root.DraftEngine, DC = root.DraftCard, DD = root.DraftDrafted;
    var RP = root.DDFRosterPaste;
    var app = host.app, esc = host.esc, player = host.player;
    var kform = { key: null, team: null, price: "" };
    var wrong = null, gone = null, pasteTxt = "", pasteMsg = null, pasteOpen = false;
    var asking = null; // key of the keeper we are confirming delete for
    var unsaved = false, pressing = false;
    var doc = root.document;

    function $(id) { return doc.getElementById(id); }
    function here() { return app.view === "setup" && app.state && !app.state.snake; }
    function teamName(i) { return i === app.state.me ? "You" : app.state.league.teams[i].name; }
    function indexOf(key) { return app.state.picks.map(function (p) { return p[0]; }).indexOf(key); }

    function setPlayer(key) {
      if (key === kform.key) return;
      if (kform.key != null) kform.price = ""; // team stays filled for keepers
      kform.key = key;
    }
    function pending() {
      if (kform.key != null && (!app.model || app.model.pos[kform.key] == null || indexOf(kform.key) !== -1)) setPlayer(null);
      return kform.key;
    }

    // ---- what a team can pay
    function room(skip) {
      var picks = app.state.picks.filter(function (_, i) { return i !== skip; });
      var state = Object.assign({}, app.state, { picks: picks });
      var derived = C.derive(state, app.model);
      return { derived: derived, max: derived.teams.map(function (t) { return Math.max(0, E.maxBid(t, app.model.league)); }) };
    }
    // Why this sale can't be, or "" when it can.
    function refusal(r, key, team, price) {
      var check = C.checkSale(r.derived, r.max, { teamIndex: team, pos: app.model.pos[key], price: price }, app.state.league.minBid);
      if (check.ok) return "";
      var open = r.derived.teams[team].open, name = teamName(team);
      if (!C.SLOT_KEYS.some(function (k) { return open[k] > 0; })) return (name === "You" ? "Your" : name + "\u2019s") + " roster is full.";
      if (price > r.max[team]) return name + " can keep him for $" + r.max[team] + " at most.";
      return name + (name === "You" ? " have" : " has") + " no open spot for a " + app.model.pos[key] + ".";
    }
    // The typed price, or {error} with the reason.
    function readPrice(text) {
      var price = DD.dollars(text), least = Math.max(1, app.state.league.minBid);
      if (price === null) return { error: String(text).trim() ? "Whole dollars only." : "Type the price." };
      if (price < least) return { error: "The lowest price is $" + least + "." };
      return { price: price };
    }

    // ---- changes
    function save() { unsaved = false; host.commit(); }
    function flush() { if (unsaved && !pressing) save(); }
    function saveSoon() { unsaved = true; if (!pressing) root.setTimeout(flush, 0); }
    function focus(id) { if (id && $(id)) DC.focusQuietly($(id)); }

    function add() {
      var key = pending();
      var stop = function (text, id) { wrong = text; host.render(); focus(id); };
      if (!key) return stop("Pick a player.", "kp-pl");
      if (kform.team == null) return stop("Pick a team.", "kp-tm");
      var pr = readPrice(kform.price);
      if (pr.error) return stop(pr.error, "kp-price");
      var why = refusal(room(-1), key, kform.team, pr.price);
      if (why) return stop(why, "kp-price");
      var team = kform.team;
      app.state.picks.push(C.makePick(key, team, pr.price, false, true));
      setPlayer(null);
      wrong = null;
      save();
      focus("kp-pl");
    }

    function ask(key) {
      var p = app.state.picks[indexOf(key)];
      if (!p) return;
      asking = key;
      $("del-title").textContent = "Delete " + player(key).name + "?";
      $("del-text").textContent = "Keeper, " + teamName(p[1]) + ", $" + p[2] +
        ". He goes back to available, and the money goes back to " + (p[1] === app.state.me ? "you." : "the team.");
      $("del").showModal();
      $("del-yes").focus();
    }

    function remove() {
      var key = asking, i = indexOf(key);
      asking = null;
      $("del").close();
      if (i === -1) return;
      gone = { pick: app.state.picks.splice(i, 1)[0], at: i };
      save();
    }

    function undelete() {
      if (!gone || indexOf(gone.pick[0]) !== -1) return;
      var pick = gone.pick;
      app.state.picks.splice(gone.at, 0, pick);
      gone = null;
      save();
      focus("kpc-" + pick[0]);
    }

    function editPrice(el) {
      var key = el.getAttribute("data-kprice"), i = indexOf(key);
      if (i === -1 || el.value === el.defaultValue) return false;
      var pr = readPrice(el.value);
      var p = app.state.picks[i];
      if (pr.error) { wrong = pr.error + " Nothing changed."; el.value = "$" + p[2]; host.render(); return true; }
      var why = refusal(room(i), p[0], p[1], pr.price);
      var better = pr.price <= p[2];
      if (why && !better) { wrong = why + " Nothing changed."; el.value = "$" + p[2]; host.render(); return true; }
      app.state.picks[i] = C.makePick(p[0], p[1], pr.price, false, true);
      el.value = "$" + pr.price;
      return true;
    }

    // ---- paste parser
    // Returns player rows in the shape roster-paste.js expects (pos as DEF not DST).
    function playerRows() {
      return Object.keys(app.model.players || {}).map(function (k) {
        var p = app.model.players[k];
        return { player_key: k, name: p.name, pos: p.pos === "DST" ? "DEF" : p.pos, team: p.team || "" };
      }).filter(function (r) { return r.name; });
    }
    // Match a team name to its index; "me"/"you"/"us" = our team. null = not found or ambiguous.
    function parseTeam(raw) {
      var q = raw.trim().toLowerCase();
      if (!q) return null;
      if (q === "me" || q === "you" || q === "us") return app.state.me;
      var teams = app.state.league.teams;
      var hits = [];
      for (var i = 0; i < teams.length; i++) {
        var n = teamName(i).toLowerCase();
        if (n === q || n.indexOf(q) !== -1 || q.indexOf(n) !== -1) hits.push(i);
      }
      return hits.length === 1 ? hits[0] : null;
    }
    // Process the paste textarea. Adds good lines; keeps bad lines in the box.
    function addPaste() {
      if (!RP) return;
      pasteOpen = true; // keep the section open after adding
      var lines = pasteTxt.split("\n");
      var index = RP.buildIndex(playerRows());
      var seen = {};
      var badLines = [], badReasons = [], added = 0;

      for (var li = 0; li < lines.length; li++) {
        var raw = lines[li];
        if (!raw.trim()) continue;
        // Split by comma or tab; allow names/teams with internal commas by
        // treating the last two separator tokens as team and price.
        var parts = raw.split(/[,\t]+/);
        if (parts.length < 3) {
          badLines.push(raw); badReasons.push("Need Player, Team, Price"); continue;
        }
        var namePart = parts.length === 3 ? parts[0].trim() : parts.slice(0, parts.length - 2).join(", ").trim();
        var teamPart = parts[parts.length - 2].trim();
        var pricePart = parts[parts.length - 1].trim().replace(/^\$\s*/, "");

        var pr = readPrice(pricePart);
        if (pr.error) { badLines.push(raw); badReasons.push(pr.error); continue; }

        var teamIdx = parseTeam(teamPart);
        if (teamIdx === null) {
          badLines.push(raw); badReasons.push("Unknown team \u201c" + teamPart + "\u201d"); continue;
        }

        var hit = RP.matchCandidate({ name: namePart, posHint: null, teamHint: null }, index, seen);
        if (!hit || !hit.match) {
          var reason = (hit && /^ambiguous/.test(hit.reason || ""))
            ? "Two players match \u201c" + namePart + "\u201d \u2013 add one at a time"
            : (hit && hit.reason === "duplicate")
            ? namePart + " already added in this paste"
            : "Unknown player \u201c" + namePart + "\u201d";
          badLines.push(raw); badReasons.push(reason); continue;
        }
        var key = String(hit.match.player_key);
        if (indexOf(key) !== -1) {
          badLines.push(raw); badReasons.push(hit.match.name + " is already in the draft"); continue;
        }
        var why = refusal(room(-1), key, teamIdx, pr.price);
        if (why) { badLines.push(raw); badReasons.push(why); continue; }

        app.state.picks.push(C.makePick(key, teamIdx, pr.price, false, true));
        added++;
      }

      pasteTxt = badLines.join("\n");
      if (added > 0) {
        pasteMsg = { ok: !badLines.length,
          text: added + " keeper" + (added === 1 ? "" : "s") + " added." +
            (badLines.length ? " " + badLines.length + " line" + (badLines.length === 1 ? "" : "s") + " not added:" : "") };
        if (badLines.length) pasteMsg.lines = badReasons;
        save();
      } else {
        pasteMsg = { ok: false,
          text: "No keepers added." +
            (badReasons.length ? " " + badReasons.length + " line" + (badReasons.length === 1 ? "" : "s") + " not added:" : "") };
        if (badReasons.length) pasteMsg.lines = badReasons;
        host.render();
      }
    }

    // ---- HTML
    function tag(key) { var p = player(key); return '<span class="tg">' + esc(p.pos + (p.team ? " " + p.team : "")) + "</span>"; }

    function entryHtml() {
      var key = pending();
      return '<div class="add-row" id="kp-entry">' +
        '<div class="f' + (key ? " hast" : "") + '"><label for="kp-pl">Player</label>' +
        '<input type="text" id="kp-pl" data-field="kp-pl" role="combobox" aria-expanded="false" aria-autocomplete="list" autocomplete="off" value="' +
          esc(key ? player(key).name : "") + '" placeholder="Type a name">' +
        (key ? tag(key) : "") + "</div>" +
        '<div class="f"><label for="kp-tm">Team</label>' +
        '<input type="text" id="kp-tm" data-field="kp-tm" role="combobox" aria-expanded="false" aria-autocomplete="list" autocomplete="off" value="' +
          esc(kform.team == null ? "" : teamName(kform.team)) + '" placeholder="Team"></div>' +
        '<div class="f money"><label for="kp-price">Price</label>' +
        '<input type="text" id="kp-price" inputmode="numeric" autocomplete="off" value="' + esc(kform.price) + '" placeholder="$"></div>' +
        '<button type="button" class="primary save" id="kp-save">Add keeper</button>' +
        (wrong ? '<p class="warn small" id="kp-wrong" role="status">' + esc(wrong) + "</p>" : "") +
        "</div>";
    }

    function listHtml() {
      var keepers = app.state.picks.filter(C.isKeeper);
      if (!keepers.length) return gone ? "" : '<p class="muted small" id="kp-empty">No keepers yet.</p>';
      // Group by team in the order they appear.
      var byTeam = {}, teamOrder = [];
      keepers.forEach(function (p) {
        if (!byTeam[p[1]]) { byTeam[p[1]] = []; teamOrder.push(p[1]); }
        byTeam[p[1]].push(p);
      });
      var out = '<div class="kp-list" id="kp-list">';
      teamOrder.forEach(function (t) {
        out += '<div class="kp-team-hd">' + esc(teamName(t)) + "</div>";
        byTeam[t].forEach(function (p) {
          var k = esc(p[0]), pl = player(p[0]);
          out += '<div class="kp-row" data-key="' + k + '">' +
            '<span class="kp-nm">' + esc(pl.name) + " " + tag(p[0]) + "</span>" +
            '<div class="pd"><input type="text" class="cell" id="kpc-' + k + '" data-kprice="' + k +
              '" inputmode="numeric" autocomplete="off" aria-label="Price for ' + esc(pl.name) + '" value="$' + p[2] + '"></div>' +
            '<button type="button" class="x" id="kpx-' + k + '" data-kdel="' + k + '" aria-label="Delete keeper ' + esc(pl.name) + '">\u00d7</button>' +
            "</div>";
        });
      });
      return out + "</div>";
    }

    function html() {
      if (!here()) return "";
      var undoHtml = gone
        ? '<div class="dmsg" role="status"><span>Deleted ' + esc(player(gone.pick[0]).name + ", $" + gone.pick[2]) + '.</span>' +
          '<button type="button" id="kp-undelete">Undo</button></div>'
        : "";
      return '<div class="card stack" id="keepers-card">' +
        '<h2>Keepers</h2>' +
        '<p class="small muted">Add each kept player, his team and the price he was kept for. ' +
        'He fills a roster spot and the price comes off that team\u2019s money.</p>' +
        entryHtml() +
        '<details class="kp-paste-wrap"' + (pasteOpen ? ' open' : '') + '><summary class="small">Paste several</summary>' +
        '<div class="stack kp-paste-box">' +
        '<label for="kp-paste" class="small">One keeper per line: Player, Team, Price (comma or tab, optional $)</label>' +
        '<textarea id="kp-paste" rows="5" placeholder="Patrick Mahomes, You, 45&#10;Justin Jefferson, Bravo, 62">' + esc(pasteTxt) + "</textarea>" +
        (pasteMsg
          ? '<p class="' + (pasteMsg.ok ? "note" : "warn") + ' small" id="kp-paste-msg" role="status">' + esc(pasteMsg.text) + "</p>"
          : "") +
        (pasteMsg && pasteMsg.lines && pasteMsg.lines.length
          ? '<ul class="warn small" id="kp-paste-errors">' + pasteMsg.lines.map(function (l) { return "<li>" + esc(l) + "</li>"; }).join("") + "</ul>"
          : "") +
        '<div class="row"><button type="button" id="kp-paste-add">Add keepers</button></div>' +
        "</div></details>" +
        undoHtml +
        listHtml() +
        "</div>";
    }

    // ---- combobox fields
    function teamItems(price, q) {
      var r = room(-1);
      return app.state.league.teams.map(function (t, i) {
        return { value: i, name: teamName(i), find: (teamName(i) + " " + t.name).toLowerCase(),
          note: "can keep for $" + r.max[i], dim: price != null && r.max[i] < price };
      }).filter(function (o) { return o.find.indexOf(q) !== -1; })
        .sort(function (a, b) { return (a.dim ? 1 : 0) - (b.dim ? 1 : 0); });
    }

    var fields = {
      "kp-pl": {
        items: function (q) { return host.playerItems(q); },
        pick: function (key) { setPlayer(key); wrong = null; host.render(); focus("kp-tm"); },
        leave: function (el) { el.value = pending() ? player(kform.key).name : ""; }
      },
      "kp-tm": {
        items: function (q) { return teamItems(DD.dollars(kform.price), q); },
        start: function (items) { return Math.max(0, items.map(function (o) { return o.value; }).indexOf(kform.team)); },
        pick: function (i) { kform.team = i; wrong = null; host.render(); focus("kp-price"); },
        leave: function (el) { el.value = kform.team == null ? "" : teamName(kform.team); }
      }
    };

    // ---- events
    function bind() {
      doc.addEventListener("pointerdown", function () { pressing = true; }, true);
      ["pointerup", "pointercancel"].forEach(function (type) {
        doc.addEventListener(type, function () { pressing = false; if (unsaved) root.setTimeout(flush, 0); }, true);
      });
      doc.addEventListener("click", function (e) {
        var b = e.target.closest && e.target.closest("button");
        if (!b) return;
        // del-yes: DraftDrafted's listener fires first; it closes the dialog and returns early
        // (asking is null in DraftDrafted when on setup). We handle it here if we set asking.
        if (b.id === "del-yes") { if (asking) remove(); return; }
        if (b.id === "del-no") return; // DraftDrafted closes the dialog
        if (!here()) return;
        if (b.id === "kp-save") return add();
        if (b.id === "kp-undelete") return undelete();
        if (b.id === "kp-paste-add") return addPaste();
        if (b.hasAttribute("data-kdel")) return ask(b.getAttribute("data-kdel"));
      });
      doc.addEventListener("change", function (e) {
        if (!here() || app.drawing) return;
        if (e.target.hasAttribute("data-kprice")) { if (editPrice(e.target)) saveSoon(); }
      });
      doc.addEventListener("input", function (e) {
        if (!here()) return;
        var t = e.target;
        if (t.id === "kp-price") kform.price = t.value;
        if (t.id === "kp-paste") pasteTxt = t.value;
      });
      doc.addEventListener("toggle", function (e) {
        if (here() && e.target && e.target.classList && e.target.classList.contains("kp-paste-wrap")) {
          pasteOpen = !!e.target.open;
        }
      }, true);
      doc.addEventListener("focusin", function (e) {
        if (here() && e.target.hasAttribute("data-kprice")) e.target.select();
      });
      doc.addEventListener("keydown", function (e) {
        if (!here() || e.metaKey || e.ctrlKey || e.altKey) return;
        var t = e.target;
        // A held Enter in the card must not fire twice.
        if (e.key === "Enter" && e.repeat && t.closest && t.closest("#keepers-card")) { e.preventDefault(); return; }
        if (t.id === "kp-price" && e.key === "Enter") { e.preventDefault(); return add(); }
        if (t.hasAttribute && t.hasAttribute("data-kprice")) {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            var row = t.closest(".kp-row");
            var sib = e.key === "ArrowDown" ? row && row.nextElementSibling : row && row.previousElementSibling;
            var cell = sib && sib.querySelector("[data-kprice]");
            e.preventDefault();
            if (cell) cell.focus();
          } else if (e.key === "Enter") {
            e.preventDefault();
            if (editPrice(t)) { unsaved = false; save(); focus(t.id); }
          } else if (e.key === "Escape") {
            e.preventDefault(); t.value = t.defaultValue; t.blur();
          } else if (e.key === "Delete" || e.key === "Backspace") {
            e.preventDefault(); ask(t.getAttribute("data-kprice"));
          }
        }
      });
    }

    function reset() {
      kform = { key: null, team: null, price: "" };
      wrong = null; gone = null; asking = null;
      // pasteTxt, pasteMsg, pasteOpen persist like tend-paste (useful across minor state changes)
    }

    return { html: html, fields: fields, bind: bind, reset: reset };
  }

  root.DraftKeepers = { create: create };
  if (typeof module !== "undefined" && module.exports) module.exports = { create: create };
})(typeof globalThis !== "undefined" ? globalThis : this);
