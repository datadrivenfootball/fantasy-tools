// DDF draft tool: the auction's Drafted screen (JEG-2291 part 2, JEG-2296).
// Every sale as a row you type over, and one row on top for keepers and
// missed sales. A snake draft keeps DraftSold.soldHtml and never comes here.
// Loaded before draft-app.js, which calls create() with its own helpers.
(function (root) {
  "use strict";

  // Typed dollars -> whole number, or null. "4.5" and "-3" are refused, never read as 45 or 3.
  function dollars(text) {
    var m = /^\s*\$?\s*(\d{1,5})\s*$/.exec(String(text));
    return m ? Number(m[1]) : null;
  }

  // A value minus the price paid, whole dollars (null: no value for him), and how it is shown.
  function gap(value, price) { return value == null || !isFinite(value) || price == null ? null : Math.round(value) - price; }
  function gapHtml(d) { return d == null ? "\u2013" : '<b class="' + (d > 0 ? "up" : d < 0 ? "dn" : "") + '">' + (d > 0 ? "+" : d < 0 ? "\u2212" : "") + Math.abs(d) + "</b>"; }
  // Gaps added up. A player with no value is counted as missing, never as 0; when nobody has one there is no total.
  function total(gaps) {
    var known = gaps.filter(function (d) { return d != null; });
    return { sum: gaps.length && !known.length ? null : known.reduce(function (a, d) { return a + d; }, 0), missing: gaps.length - known.length };
  }
  function leftOut(ours, cons) {
    var parts = [];
    if (ours) parts.push(ours + " with no value of ours");
    if (cons) parts.push(cons + " with no consensus value");
    return parts.length ? "Not counted: " + parts.join(", ") : "";
  }

  // host: {app, esc, player, commit, render, playerItems(query, ownKey)}
  function create(host) {
    var C = root.DraftCore, E = root.DraftEngine, So = root.DraftSold, DC = root.DraftCard, DT = root.DraftTeams, doc = root.document;
    var app = host.app, esc = host.esc, player = host.player;
    var form, msg = null, wrong = null, gone = null; // wrong: why the entry row was refused; gone: {pick, at}, the sale just deleted, for Undo
    var unsaved = false, pressing = false, asking = null, afterDelete = null, before = null;

    function $(id) { return doc.getElementById(id); }
    // Another league, or its settings changed: whatever was half typed, asked or
    // just deleted was about the old one. Runs before the redraw.
    function reset() {
      var at = doc.activeElement;
      form = { key: null, team: null, price: "", keeper: false };
      msg = wrong = gone = asking = before = null; unsaved = false;
      if ($("del") && $("del").open) $("del").close();
      if (at && at.closest && at.closest("#drafted")) { app.drawing = true; at.blur(); app.drawing = false; }
    }
    reset();

    function here() { return app.view === "sold" && app.state && !app.state.snake; }
    function teamName(i) { return i === app.state.me ? "You" : C.teamLabel(app.state.league, i); }
    function indexOf(key) { return app.state.picks.map(function (p) { return p[0]; }).indexOf(key); }
    // A typed price and team belong to one player; only keepers hold on to the team.
    function setPlayer(key) {
      if (key === form.key) return;
      if (form.key != null) { form.price = ""; if (!form.keeper) form.team = null; }
      form.key = key;
    }
    // The player in the entry row, dropped if he was sold some other way meanwhile.
    function pending() {
      if (form.key != null && (app.model.pos[form.key] == null || indexOf(form.key) !== -1)) setPlayer(null);
      return form.key;
    }
    function filterTeam() { return So._safeTeam(String(app.soldTeam), app.state.league.teams); }

    // ---- what a team can pay
    // Every team's open spots and max bid with one sale left out (-1: none).
    function room(skip) {
      var state = Object.assign({}, app.state, { picks: app.state.picks.filter(function (p, i) { return i !== skip; }) });
      var derived = C.derive(state, app.model);
      return { derived: derived, max: derived.teams.map(function (t) { return Math.max(0, E.maxBid(t, app.model.league)); }) };
    }
    // Why this sale can't be, or "" when it can.
    function refusal(r, key, team, price, keeper) {
      var check = C.checkSale(r.derived, r.max, { teamIndex: team, pos: app.model.pos[key], price: price }, app.state.league.minBid);
      if (check.ok) return "";
      var name = teamName(team);
      if (full(r, team)) return noSpot(r, key, team);
      if (price > r.max[team]) return name + (keeper ? " can keep him for $" : " could pay $") + r.max[team] + " at most.";
      return noSpot(r, key, team);
    }
    function full(r, team) { var open = r.derived.teams[team].open; return !C.SLOT_KEYS.some(function (k) { return open[k] > 0; }); }
    // Why he doesn't fit the team's open spots, or "".
    function noSpot(r, key, team) {
      var name = teamName(team), pos = app.model.pos[key];
      if (full(r, team)) return (name === "You" ? "Your" : name + "\u2019s") + " roster is full.";
      return C.hasSpot(r.derived.teams[team], pos) ? "" : name + (name === "You" ? " have" : " has") + " no open spot for a " + pos + ".";
    }
    // The typed price, or null with the reason in msg.
    function readPrice(text) {
      var got = checkPrice(text);
      if (got.error) msg = got.error;
      return got.error ? null : got.price;
    }
    // -> {price} or {error: why it can't be one}
    function checkPrice(text) {
      var price = dollars(text), least = Math.max(1, app.state.league.minBid);
      if (price === null) return { error: String(text).trim() ? "Whole dollars only." : "Type the price." };
      return price < least ? { error: "The lowest price is $" + least + "." } : { price: price };
    }

    // ---- changes
    // A refusal the user has not seen yet stays up through the click that caused it.
    function clearNotes() { if (!unsaved) msg = null; wrong = gone = null; }
    function save(focusId) { unsaved = false; host.commit(); focus(focusId); }
    function focus(id) { if (id && $(id)) DC.focusQuietly($(id)); }
    // A row the filters now hide would just vanish, so say where it went.
    function sayIfHidden(key, text) { if (!$("dp-" + key)) { msg = text; host.render(); return true; } return false; }

    // Change one sale: {key}, {team} or {price}. -> true when it was made.
    function edit(key, change) {
      var i = indexOf(key), old = app.state.picks[i];
      if (!old) return false;
      clearNotes();
      var to = Object.assign({ key: old[0], team: old[1], price: old[2] }, change);
      if (to.key === old[0] && to.team === old[1] && to.price === old[2]) return false;
      var why = refusal(room(i), to.key, to.team, to.price, C.isKeeper(old));
      // A sale already recorded over the limit can still be corrected downward.
      var better = to.team === old[1] && to.price <= old[2] && (to.key === old[0] || C.isOverride(old));
      if (why && !better) { msg = why + " Nothing changed."; return false; }
      app.state.picks[i] = C.makePick(to.key, to.team, to.price, !!why && C.isOverride(old), C.isKeeper(old));
      return true;
    }
    function editPrice(el) {
      var key = el.getAttribute("data-price"), i = indexOf(key);
      if (i === -1 || el.value === el.defaultValue) return false;
      clearNotes();
      var price = readPrice(el.value), done;
      if (price === null) { msg += " Nothing changed."; done = false; } else done = edit(key, { price: price });
      el.value = "$" + app.state.picks[i][2];
      return done || !!msg;
    }
    function toggleKeeper(key, focusId) {
      var i = indexOf(key), p = app.state.picks[i];
      if (!p) return;
      clearNotes();
      app.state.picks[i] = C.makePick(p[0], p[1], p[2], C.isOverride(p), !C.isKeeper(p));
      save(focusId);
    }
    function add() {
      clearNotes();
      var key = pending(), price;
      var stop = function (text, id) { wrong = text; host.render(); focus(id); };
      if (!key) return stop("Pick a player.", "add-pl");
      if (form.team == null) return stop("Pick his team.", "add-tm");
      price = readPrice(form.price);
      if (price === null) { var text = msg; msg = null; return stop(text, "add-price"); }
      var why = refusal(room(-1), key, form.team, price, form.keeper);
      if (why) return stop(why, "add-price");
      var team = form.team;
      app.state.picks.push(C.makePick(key, team, price, false, form.keeper));
      setPlayer(null);
      save("add-pl");
      if (sayIfHidden(key, "Added " + player(key).name + ", " + teamName(team) + ", $" + price + ".")) focus("add-pl");
    }
    // after(pick, index): what another screen does once he is deleted. text: its own words for what is lost.
    function ask(key, after, text) {
      var p = app.state.picks[indexOf(key)];
      if (!p) return;
      asking = key; afterDelete = after || null;
      $("del-title").textContent = "Delete " + player(key).name + "?";
      $("del-text").textContent = text || (C.isKeeper(p) ? "Keeper, " : "") + teamName(p[1]) + ", $" + p[2] + ". He goes back to available, and the money goes back to " +
        (p[1] === app.state.me ? "you." : "the team.");
      $("del").showModal();
      $("del-yes").focus();
    }
    function remove() {
      var key = asking, i = indexOf(key), buttons = [].slice.call(doc.querySelectorAll("#drafted [data-del]"));
      var row = buttons.map(function (b) { return b.getAttribute("data-del"); }).indexOf(key);
      $("del").close();
      if (i === -1) return;
      if (afterDelete) return afterDelete(app.state.picks.splice(i, 1)[0], i);
      clearNotes();
      gone = { pick: app.state.picks.splice(i, 1)[0], at: i };
      save();
      buttons = doc.querySelectorAll("#drafted [data-del]");
      focus(buttons.length ? buttons[Math.min(Math.max(row, 0), buttons.length - 1)].id : "undelete");
    }
    function undelete() {
      if (!gone || indexOf(gone.pick[0]) !== -1) return;
      var pick = gone.pick;
      app.state.picks.splice(gone.at, 0, pick);
      msg = gone = null;
      save("dx-" + pick[0]);
    }

    // ---- type-to-find fields (DraftCard.initFields)
    // more(team index) -> {note, dim}
    function teamChoices(query, more) {
      return DT.choices(app.state.league, app.state.me, query, app.state.league.teams.map(function (_t, i) { return Object.assign({ value: i, name: teamName(i) }, more(i)); }));
    }
    function teamItems(r, price, query) {
      return teamChoices(query, function (i) { return { note: "can bid $" + r.max[i], dim: price != null && r.max[i] < price }; });
    }
    function keyOf(el) { return el.getAttribute("data-row"); }
    function pickOf(el) { return app.state.picks[indexOf(keyOf(el))]; }
    function place(value) { return function (items, el) { return items.map(function (o) { return o.value; }).indexOf(value(el)); }; }
    var fields = {
      "add-pl": { items: function (q) { return host.playerItems(q); },
        pick: function (key) { setPlayer(key); clearNotes(); host.render(); $("add-tm").focus({ preventScroll: true }); },
        leave: function (el) { el.value = pending() ? player(form.key).name : ""; } },
      "add-tm": { items: function (q) { return teamItems(room(-1), dollars(form.price), q); },
        start: function (items) { return Math.max(0, items.map(function (o) { return o.value; }).indexOf(form.team)); },
        pick: function (i) { form.team = i; clearNotes(); host.render(); focus("add-price"); },
        leave: function (el) { el.value = form.team == null ? "" : teamName(form.team); } },
      // Enter in an untouched cell must not swap in the first name on the list.
      "row-pl": { items: function (q, el) { return host.playerItems(q, keyOf(el)); }, start: function () { return -1; },
        pick: function (key, el) {
          var from = keyOf(el);
          if (!edit(from, { key: key })) { host.render(); return focus("dp-" + from); }
          save("dp-" + key);
          sayIfHidden(key, player(from).name + " is now " + player(key).name + ".");
        },
        leave: function (el) { el.value = player(keyOf(el)).name; } },
      "row-tm": { items: function (q, el) { return teamItems(room(indexOf(keyOf(el))), pickOf(el)[2], q); }, start: place(function (el) { return pickOf(el)[1]; }),
        pick: function (i, el) {
          var key = keyOf(el);
          if (!edit(key, { team: i })) { host.render(); return focus("dt-" + key); }
          save("dt-" + key);
          sayIfHidden(key, player(key).name + " moved to " + teamName(i) + ".");
        },
        leave: function (el) { if (pickOf(el)) el.value = teamName(pickOf(el)[1]); } },
      "show-tm": { items: function (q) {
        var teams = teamChoices(q, function (i) { var n = app.calc.derived.teams[i].roster.length; return { note: n + (n === 1 ? " player" : " players") }; });
        if ("all teams".indexOf(q) !== -1 && !teams.unsure && !(q && teams.length && DT.find(app.state.league, app.state.me, q).one(3) !== null)) teams.unshift({ value: "ALL", name: "All teams", note: "" });
        return teams;
      }, start: function (items) { return Math.max(0, items.map(function (o) { return o.value; }).map(String).indexOf(filterTeam())); },
        pick: function (v) { app.soldTeam = String(v); clearNotes(); host.render(); focus("show-tm"); },
        leave: function (el) { el.value = filterTeam() === "ALL" ? "" : teamName(Number(filterTeam())); } }
    };

    // ---- the page
    function combo(id, field, value, more) {
      return '<input type="text" id="' + esc(id) + '" data-field="' + field + '" role="combobox" aria-expanded="false" aria-autocomplete="list" autocomplete="off" value="' + esc(value) + '" ' + more + ">";
    }
    function tag(key) { var p = player(key); return '<span class="tg">' + esc(p.pos + (p.team ? " " + p.team : "")) + "</span>"; }
    function value(v) { return v == null || !isFinite(v) ? "\u2013" : "$" + Math.round(v); }

    function addHtml() {
      var key = pending();
      return '<div class="card add"><div class="add-top"><h2>Add players</h2><label class="check"><input type="checkbox" id="add-keeper"' + (form.keeper ? " checked" : "") + "> These are keepers</label></div>" +
        '<div class="add-row"><div class="f' + (key ? " hast" : "") + '"><label for="add-pl">Player</label>' + combo("add-pl", "add-pl", key ? player(key).name : "", 'placeholder="Type a name"') + (key ? tag(key) : "") + "</div>" +
        '<div class="f"><label for="add-tm">Team</label>' + combo("add-tm", "add-tm", form.team == null ? "" : teamName(form.team), 'placeholder="Team"') + "</div>" +
        '<div class="f money"><label for="add-price">Price</label><input type="text" id="add-price" inputmode="' + (root.innerWidth < 900 ? "numeric" : "text") + '" autocomplete="off" value="' + esc(form.price) + '"></div>' +
        '<button type="button" class="primary save" id="add-save">' + (form.keeper ? "Add keeper" : "Add player") + "</button></div>" +
        (wrong ? '<p class="warn small" id="add-wrong" role="status">' + esc(wrong) + "</p>" : "") +
        '<p class="hint"><kbd>Enter</kbd> or <kbd>Tab</kbd> picks the name and moves on. <kbd>Enter</kbd> on the price saves. <kbd>K</kbd> on a price marks keepers, and the team then stays filled. ' +
        "In the list, <kbd>\u2191</kbd> <kbd>\u2193</kbd> move between prices.</p></div>";
    }
    function noteHtml() {
      if (gone) {
        var p = gone.pick, pl = player(p[0]);
        return '<div class="dmsg" role="status"><span>Deleted ' + esc(pl.name + " (" + pl.pos + (pl.team ? " " + pl.team : "") + "), $" + p[2] + ", " + teamName(p[1])) + '.</span><button type="button" id="undelete">Undo</button></div>';
      }
      return msg ? '<div class="dmsg" role="status" id="drafted-msg"><span>' + esc(msg) + "</span></div>" : "";
    }
    function rowHtml(r) {
      var k = esc(r.key), name = esc(r.name);
      return '<div class="dr" data-key="' + k + '"><span class="no">' + esc(r.label) + "</span>" +
        '<div class="f hast">' + combo("dp-" + r.key, "row-pl", r.name, 'class="cell nm" data-row="' + k + '" aria-label="Player"') + tag(r.key) + "</div>" +
        '<div class="f tm">' + combo("dt-" + r.key, "row-tm", teamName(r.teamIdx), 'class="cell" data-row="' + k + '" aria-label="Team that has ' + name + '"') + "</div>" +
        '<div class="pd"><input type="text" class="cell" id="dc-' + k + '" data-price="' + k + '" inputmode="' + (root.innerWidth < 900 ? "numeric" : "text") + '" autocomplete="off" aria-label="Price paid for ' + name + '" value="$' + r.price + '"></div>' +
        '<span class="v">' + value(r.ours) + '</span><span class="d d1"><span class="lb">Ours </span>' + gapHtml(gap(r.ours, r.price)) + "</span>" +
        '<span class="v">' + value(r.market) + '</span><span class="d d2"><span class="lb">Consensus </span>' + gapHtml(gap(r.market, r.price)) + "</span>" +
        '<span class="d d3"><span class="lb">Draft site </span>' + gapHtml(gap(r.platform, r.price)) + "</span>" +
        '<span class="xs"><button type="button" class="kb" id="dk-' + k + '" data-keeper="' + k + '" aria-pressed="' + r.keeper + '" title="Keeper" aria-label="' + name + ' is a keeper">K</button>' +
        '<button type="button" class="x" id="dx-' + k + '" data-del="' + k + '" aria-label="Delete ' + name + '">\u00d7</button></span></div>';
    }
    function html() {
      var all = So.buildRows(app.state, app.model, null), team = filterTeam(), pos = app.soldPos;
      var rows = So.filterRows(all, pos, team, app.soldNewest), i = DC.iBtn;
      var n = 0;
      all.forEach(function (r) { r.label = r.keeper ? "\u2013" : String(n += 1); }); // keepers are not picks
      var paid = 0, kept = 0;
      rows.forEach(function (r) { paid += r.price; if (r.keeper) kept += 1; });
      var ours = total(rows.map(function (r) { return gap(r.ours, r.price); })), cons = total(rows.map(function (r) { return gap(r.market, r.price); }));
      var out = leftOut(ours.missing, cons.missing);
      var h = '<div id="drafted"><button type="button" class="what-all" data-info="paid|vs-ours|vs-cons|vs-site" aria-expanded="false"><span class="i" aria-hidden="true">i</span> What these numbers mean</button>' + addHtml() +
        '<div class="show"><div class="f"><label for="show-tm">Show one team</label>' + combo("show-tm", "show-tm", team === "ALL" ? "" : teamName(Number(team)), 'placeholder="All teams"') + "</div>" +
        '<span class="sum" id="drafted-sum">' + rows.length + (rows.length === 1 ? " player" : " players") + " for $" + paid + " \u00b7 vs ours " + gapHtml(ours.sum) + " \u00b7 vs consensus " + gapHtml(cons.sum) +
        (kept ? " \u00b7 " + kept + (kept === 1 ? " keeper" : " keepers") : "") + (out ? " \u00b7 " + out : "") + "</span>" +
        '<div class="show-pos" role="group" aria-label="Filter by position">' + ["ALL", "QB", "RB", "WR", "TE", "K", "DST"].map(function (p) {
          return '<button type="button" id="show-' + p + '" data-sold-pos="' + p + '" class="chip' + (p === pos ? " on" : "") + '" aria-pressed="' + (p === pos) + '">' + (p === "ALL" ? "All" : p) + "</button>";
        }).join("") + '<button type="button" id="show-order" data-sold-order="toggle" class="sold-sort-btn">' + (app.soldNewest ? "Newest first" : "Oldest first") + " \u25be</button></div></div>" + noteHtml();
      if (!rows.length) return h + '<p class="muted" id="' + (all.length ? "sold-no-match" : "sold-empty") + '">' + (all.length ? "No " + (pos !== "ALL" ? pos + " " : "") + "sales match." : "No sales recorded yet.") + "</p></div>";
      return h + '<div class="card list" id="drafted-list"><div class="dr hh"><span class="no">#</span><span class="l">Player</span><span class="l">Team</span><span>Paid ' + i("paid") + "</span><span>Ours " + i("ours-pre") + "</span><span>Vs ours " + i("vs-ours") +
        "</span><span>Consensus " + i("cons-pre") + "</span><span>Vs cons. " + i("vs-cons") + "</span><span>Vs site " + i("vs-site") + "</span><span></span></div>" + rows.map(rowHtml).join("") + "</div></div>";
    }

    // ---- events
    function setKeeper(on) {
      form.keeper = on;
      $("add-keeper").checked = on;
      $("add-save").textContent = on ? "Add keeper" : "Add player";
    }
    // A price is saved as its cell is left. The redraw waits until the press
    // that left it is over: redrawing in between would remove its button.
    // first: what to do before that redraw (Setup rebuilds the values).
    function saveSoon(first) { unsaved = true; before = first || before; if (!pressing) root.setTimeout(flush, 0); }
    function flush() {
      if (!unsaved || pressing) return;
      var first = before;
      before = null;
      if (first) first();
      save();
    }

    function bind() {
      doc.addEventListener("pointerdown", function () { pressing = true; }, true);
      ["pointerup", "pointercancel"].forEach(function (type) {
        doc.addEventListener(type, function () { pressing = false; if (unsaved) root.setTimeout(flush, 0); }, true);
      });
      doc.addEventListener("click", function (e) {
        var b = e.target.closest && e.target.closest("button");
        if (!b) { if (e.target === $("del")) $("del").close(); return; }
        if (b.id === "del-yes") return remove();
        if (b.id === "del-no") return $("del").close();
        if (!here()) return;
        if (b.id === "add-save") return add();
        if (b.id === "undelete") return undelete();
        if (b.hasAttribute("data-keeper")) return toggleKeeper(b.getAttribute("data-keeper"), b.id);
        if (b.hasAttribute("data-del")) return ask(b.getAttribute("data-del"));
      });
      doc.addEventListener("change", function (e) {
        if (e.target.id === "add-keeper") setKeeper(e.target.checked);
        else if (e.target.hasAttribute("data-price") && !app.drawing && editPrice(e.target)) saveSoon();
      });
      doc.addEventListener("input", function (e) {
        var t = e.target;
        if (t.id !== "add-price") return;
        if (/k/i.test(t.value)) { t.value = t.value.replace(/k/gi, ""); setKeeper(!form.keeper); }
        form.price = t.value;
      });
      doc.addEventListener("focusin", function (e) { if (e.target.hasAttribute("data-price")) e.target.select(); });
      doc.addEventListener("keydown", function (e) {
        var t = e.target, key;
        // A held Enter must not open the popup and confirm it too.
        if (e.key === "Enter" && e.repeat && (t.closest("#del") || t.closest("#drafted"))) { e.preventDefault(); return; }
        if (!here() || e.metaKey || e.ctrlKey || e.altKey) return;
        if (t.id === "add-price" && e.key === "Enter") { e.preventDefault(); return add(); }
        var kind = ["data-price", "data-keeper", "data-del"].filter(function (a) { return t.hasAttribute && t.hasAttribute(a); })[0];
        if (!kind) return;
        key = t.getAttribute(kind);
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          var row = t.closest(".dr"), to = e.key === "ArrowDown" ? row.nextElementSibling : row.previousElementSibling, cell = to && to.querySelector("[" + kind + "]");
          e.preventDefault();
          if (cell) cell.focus();
        } else if (kind === "data-price") {
          if (e.key === "Enter") { e.preventDefault(); if (editPrice(t)) save(t.id); }
          else if (e.key === "Escape") { e.preventDefault(); t.value = t.defaultValue; t.blur(); }
          else if (/^k$/i.test(e.key)) { e.preventDefault(); if (editPrice(t)) unsaved = true; toggleKeeper(key, t.id); }
        } else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); ask(key); }
      });
    }

    // Leaving the screen: a refusal nobody saw goes with them to the board.
    function leave() { if (unsaved && msg) app.toast = msg; msg = wrong = gone = null; }

    return { html: html, fields: fields, bind: bind, reset: reset, leave: leave,
      // For the Keepers card on Setup (draft-keepers.js): one set of limits, one delete popup.
      shared: { teamName: teamName, teamChoices: teamChoices, indexOf: indexOf, room: room, refusal: refusal, noSpot: noSpot, checkPrice: checkPrice, teamItems: teamItems, combo: combo, tag: tag, ask: ask, saveSoon: saveSoon, focus: focus } };
  }

  var DraftDrafted = { create: create, dollars: dollars, gap: gap, gapHtml: gapHtml, total: total, leftOut: leftOut };
  root.DraftDrafted = DraftDrafted;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftDrafted;
})(typeof globalThis !== "undefined" ? globalThis : this);
