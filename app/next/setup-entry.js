/* setup.html, "Which team is yours?" (JEG-1538): the teams come from the league kept on connect.html.
 *
 * Source, in order: sessionStorage ddf:pasted (a paste or manual entry, connect-entry.js) or the league carried from a
 * chat link (DDF.link.current().teams), else the saved league in localStorage ddf.v2.workspaces (a returning visitor whose
 * tab session ended, JEG-1696). None: the page says no rosters were added and links back to connect.html.
 * Confirming a team stores it as `me` and `own` (DDF.viewAs, site.js): ddf:pasted.me/.own, DDF.link.update({me}) for a chat
 * league, or the saved league's myTeamId/ownTeamId. The team you picked here is the one "Viewing as" goes back to.
 *
 * Storage bridge (plan D4, until JEG-1539 retires the live league pages): when the reader confirms a team, the pasted
 * league is also written to localStorage ddf.v2.workspaces in the live workspace format (workspace.js
 * normalizeWorkspace reads it), so the live Find a trade and league pages show the same league. The live store holds
 * one league. A league this tab wrote (its id is in sessionStorage ddf:bridgedWs) is updated in place, keeping its team
 * ids; any other saved league with teams is replaced only after the reader says so ("Replace it"), never silently.
 */
(function () {
  "use strict";
  var DDF = window.DDF = window.DDF || {};
  var WS_KEY = "ddf.v2.workspaces", SETTINGS_KEY = "ddf.v2.league-settings";   /* the engine's saveSettings record */
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); };

  function source() {
    var pasted = DDF.pastedReady() ? DDF.pastedLeague() : null;   /* site.js: the one rule (JEG-1806) */
    if (pasted) {
      return {kind: "pasted", rec: pasted, me: Number.isInteger(pasted.me) && pasted.teams[pasted.me] ? pasted.me : -1,
        teams: pasted.teams.map(function (t) { return {name: t.name, count: DDF.rosterCount(t)}; })};
    }
    var cur = null;
    try { cur = DDF.link && DDF.link.current && DDF.link.current(); } catch (e) { cur = null; }
    if (cur && Array.isArray(cur.teams) && cur.teams.length > 1) {
      return {kind: "link", me: Number.isInteger(cur.me) && cur.teams[cur.me] ? cur.me : -1,
        teams: cur.teams.map(function (t, i) { return {name: t.name || "Team " + (i + 1), count: DDF.rosterCount(t)}; })};
    }
    var store = readStore(), ws = store ? (store.workspaces.filter(function (w) { return w && w.id === store.activeId; })[0] || store.workspaces[0]) : null;
    if (ws && Array.isArray(ws.teams) && ws.teams.length > 1) {
      return {kind: "saved", ws: ws, me: -1,
        teams: ws.teams.map(function (t, i) { return {name: (t && t.name) || "Team " + (i + 1), count: DDF.rosterCount(t)}; })};
    }
    return null;
  }
  /* the team the reader calls theirs (DDF.viewAs own), else the team in view */
  function ownIndex(src) {
    var va = DDF.viewAs && DDF.viewAs.read();
    return va && va.own !== null && src.teams[va.own] ? va.own : src.me;
  }

  function newId(prefix) {
    try { if (window.crypto && crypto.randomUUID) return crypto.randomUUID(); } catch (e) { /* fall through */ }
    return prefix + "-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 8);
  }
  function readStore() {
    try { var d = JSON.parse(localStorage.getItem(WS_KEY) || "null"); return d && d.v === 1 && Array.isArray(d.workspaces) ? d : null; }
    catch (e) { return null; }
  }
  /* the pasted league into the live store: 'written', 'ask' (another saved league is there), 'waiting' (JEG-1728: its
     settings are not saved yet, so the saved league stays the old one, whole, until useWaiting) or 'failed' */
  function bridge(rec, opts) {
    try {
      var now = Date.now(), old = readStore();
      var prev = old ? (old.workspaces.filter(function (w) { return w && w.id === old.activeId; })[0] || old.workspaces[0]) : null;
      var ours = !!(prev && prev.id && prev.id === DDF.state.get("bridgedWs", null));
      var occupied = !!(prev && ((Array.isArray(prev.teams) && prev.teams.length) || prev.settings));
      if (occupied && !ours && !(opts && opts.replace) && !DDF.state.get("editwas", null)) return "ask";   /* editwas: an edit still open, which replaces it */
      if (rec.settingsWait) return "waiting";
      if (opts && opts.dryRun) return "write";   /* connect.html asks before it writes (the write waits for Next) */
      var oldTeams = ours && Array.isArray(prev.teams) ? prev.teams : [];
      var teams = rec.teams.slice(0, 20).map(function (t, i) {
        var entries = (t.players || []).filter(function (p) { return p && p.key; }).map(function (p) {
          var e = {key: String(p.key), name: String(p.name), pos: String(p.pos || "")};
          if (p.team) e.team = String(p.team);
          if (p.slot) e.slot = String(p.slot);
          return e;
        }).concat((t.unmatched || []).filter(function (u) { return u.reason === "kdef" && u.key; }).map(function (u) {
          var e = {key: String(u.key), name: String(u.line), pos: String(u.pos || "")};
          if (u.team) e.team = String(u.team);
          if (u.slot) e.slot = String(u.slot);
          return e;
        }));
        /* JEG-2197: the other lines are no players, but each still holds a roster spot (unless on IR, or a line read as a player too).
           Their text is kept so Edit teams (teams-entry.js) can tell when the reader adds one of them by hand. */
        var read = {};
        (t.players || []).forEach(function (p) { if (p && p.key && p.line) read[p.line] = 1; });
        var unlisted = (t.unmatched || []).filter(function (u) { return !(u.reason === "kdef" && u.key) && !/^(?:IR|TAXI)/i.test(u.slot || "") && !(u.line && read[u.line]); }).map(function (u) { return String(u.line || ""); });
        var unresolved = (t.unmatched || []).filter(function (u) { return u.reason !== "kdef"; }).length;
        var same = oldTeams[i] && oldTeams[i].name === String(t.name).slice(0, 40) ? oldTeams[i] : null;
        var out = {id: same ? same.id : newId("team"), name: String(t.name).slice(0, 40), sourceText: "", sourceTeam: null, removed: [], entries: entries, unlisted: unlisted,
          createdAt: same ? same.createdAt : now, updatedAt: now,
          provenance: rec.source === "paste" ? {unresolved: unresolved, observedAt: now, editedAt: null} : {unresolved: 0, editedAt: now}};
        /* JEG-1742: the platform's name for a team renamed on Edit teams, so a returning visitor's next paste finds it */
        if (t.pastedAs) out.pastedAs = String(t.pastedAs).slice(0, 40);
        return out;
      });
      var mine = Number.isInteger(rec.me) && teams[rec.me] ? teams[rec.me].id : null;
      var ws = ours ? Object.assign({}, prev) : {id: newId("league"), name: "My league", settings: null, createdAt: now};
      ws.teams = teams; ws.myTeamId = mine; ws.updatedAt = now;
      ws.ownTeamId = Number.isInteger(rec.own) && teams[rec.own] ? teams[rec.own].id : mine;   /* JEG-1696: Viewing as */
      /* JEG-1564: the league's name, roster date and (this device only) league ID */
      ws.name = rec.name || "My league";
      if (rec.enteredAt) ws.enteredAt = rec.enteredAt;
      /* JEG-2167: the spot counts the import or paste gave, so a returning reader's league still knows whose roster size it is */
      var read = (rec.importSettings && rec.importSettings.roster) || (rec.pasteSettings && rec.pasteSettings.roster);
      if (read) ws.rosterRead = Object.assign({}, read); else delete ws.rosterRead;
      if (rec.leagueId) ws.leagueId = String(rec.leagueId); else delete ws.leagueId;
      localStorage.setItem(WS_KEY, JSON.stringify({v: 1, workspaces: [ws], activeId: ws.id}));
      DDF.state.set("bridgedWs", ws.id);
      return "written";
    } catch (e) { return "failed"; }
  }
  /* JEG-1728: Next on Add your league, Looks right on League settings, or "Replace it": the league that was waiting is the
     reader's league now. The one place that ends the wait: the saved copy gets its settings and its rosters together, or
     neither (another saved league the reader has not said to replace, or a browser that cannot keep them), and the league
     stays this tab's own. Needs no engine: Next can come before it loads. */
  function useWaiting(rec, opts) {
    var prev = DDF.state.get("editprev", null), name = rec.name || (prev && (prev.name || rec.suggestedName)) || null, was = null, done = false;
    if (!rec.settingsWait || bridge(rec, opts) === "ask") return;
    try {
      was = localStorage.getItem(SETTINGS_KEY);
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(Object.assign({}, JSON.parse(was || "null"), {v: 1}, rec.settingsWait, {savedAt: Date.now()})));
      done = bridge(Object.assign({}, rec, {name: name, settingsWait: null}), {replace: true}) === "written";
      if (!done && was === null) localStorage.removeItem(SETTINGS_KEY); else if (!done) localStorage.setItem(SETTINGS_KEY, was);
    } catch (e) { /* not kept: still waiting */ }
    if (!done) return "failed";
    delete rec.settingsWait; delete rec.settingsBase;
    rec.settingsUsed = true;   /* Back, then Next again: what was read is not applied over them (connect-entry.js applyImported) */
    DDF.state.set("pasted", rec);
    DDF.state.remove("editwas");
    return "written";
  }
  function offerReplace(rec) {
    var box = document.getElementById("bridge-ask");
    if (!box) return;
    box.hidden = false;
    document.getElementById("bridge-replace").onclick = function () {
      var r = rec.settingsWait ? useWaiting(rec, {replace: true}) : bridge(rec, {replace: true});
      document.getElementById("bridge-status").textContent = r === "written" ? "Done. Find a trade now uses these rosters." : "That did not save. Try again.";
      if (r === "written") { document.getElementById("bridge-replace").hidden = true; document.getElementById("bridge-keep").hidden = true; }
    };
    document.getElementById("bridge-keep").onclick = function () {
      box.hidden = true;
      DDF.state.set("bridgeKeep", true);
    };
  }

  function init() {
    var form = document.getElementById("team-form");
    if (!form) return;
    var box = form.querySelector(".setup-options"), intro = document.querySelector(".setup-intro");
    var empty = document.getElementById("setup-empty"), src = source();
    if (!src) {
      box.innerHTML = "";
      form.querySelector(".setup-selection").hidden = true;
      if (empty) empty.hidden = false;
      if (intro) intro.textContent = "Add your league's rosters first, then confirm which team is yours.";
      return;
    }
    /* After "Edit league" (JEG-1568): the team you had is preselected when the new paste has a team of that name, and the
       saved league is replaced without asking (the reader chose to replace it) */
    var prev = DDF.state.get("editprev", null);
    if (prev && prev.team && src.kind === "pasted" && src.me < 0) {
      var names = src.teams.map(function (t) { return t.name; }), at = names.indexOf(prev.team);
      if (at < 0 && prev.teamAlt) at = names.indexOf(prev.teamAlt);   /* JEG-1740: renamed on Edit teams */
      if (at >= 0) { src.me = at; src.rec.me = at; src.rec.own = at; DDF.state.set("pasted", src.rec); }
    }
    src.me = ownIndex(src);
    /* a team picked on connect.html's read card, with another saved league here: ask now, not on a second pick */
    if (src.kind === "pasted" && src.me >= 0 && !prev && !DDF.state.get("bridgeKeep", false) && bridge(src.rec, {dryRun: true}) === "ask") offerReplace(src.rec);
    box.innerHTML = src.teams.map(function (t, i) {
      var sel = i === src.me;
      return '<label class="setup-option ddf-pop ddf-lift' + (sel ? " selected" : "") + '"><input type="radio" name="team" value="' + esc(t.name) + '" data-i="' + i + '" required' + (sel ? " checked" : "") + "><span><strong>" + esc(t.name) + "</strong>"
        + (t.count ? '<span class="player-count">' + t.count + " player" + (t.count === 1 ? "" : "s") + "</span>" : "")
        + '</span><span class="selection-check" aria-hidden="true">✓</span></label>';
    }).join("");
    if (intro) intro.textContent = "We found these " + src.teams.length + " teams in your " + (src.kind === "pasted" ? "paste" : "league") + ". Confirm the one you manage so we can show your roster.";
    var nb = document.getElementById("continue-btn");
    if (nb) nb.setAttribute("data-summary", src.me >= 0 ? "Team: " + src.teams[src.me].name : "Confirm your team");
    /* "Name this league" (JEG-1564): the saved name, else the name found in the paste as a suggestion, else empty
       ("My league" is the default). Saved only when the reader edits it or presses Next, never on its own. */
    var nameBox = document.getElementById("setup-name-box"), nameIn = document.getElementById("league-name"), note = document.getElementById("league-name-note");
    var curLink = null; try { curLink = DDF.link && DDF.link.current && DDF.link.current(); } catch (e) { curLink = null; }
    var savedName = src.kind === "pasted" ? src.rec.name : src.kind === "saved" ? (src.ws.name && src.ws.name !== "My league" ? src.ws.name : null) : curLink && curLink.name;
    var suggested = src.kind === "pasted" ? src.rec.suggestedName : null;
    var fromPrev = !savedName && !suggested && prev && prev.name ? prev.name : null;
    if (nameBox && nameIn) {
      nameBox.hidden = false;
      nameIn.value = savedName || suggested || fromPrev || "";
      note.textContent = savedName ? "Used in your bookmark and page titles." : fromPrev ? "Your current league's name. Keep it or change it." : suggested
        ? "We found this name in your paste" + (src.rec.leagueId ? " (ID# " + src.rec.leagueId + ")" : "") + ". Keep it or change it."
        : "Used in your bookmark and page titles. Leave it empty to use \u201cMy league\u201d.";
    }
    function saveName() {
      if (!nameIn) return;
      var v = Array.from(nameIn.value.replace(/\s+/g, " ").trim()).slice(0, 40).join("").trim() || null;
      if (src.kind === "pasted") { src.rec.name = v; DDF.state.set("pasted", src.rec); if (Number.isInteger(src.rec.me) && (DDF.state.get("bridgedWs", null) || prev)) bridge(src.rec, prev ? {replace: true} : null); }
      else if (src.kind === "saved") { var st = readStore(); if (st) { st.workspaces.forEach(function (w) { if (w && w.id === src.ws.id) w.name = v || "My league"; }); try { localStorage.setItem(WS_KEY, JSON.stringify(st)); } catch (e) { /* the name still shows */ } } }
      else if (DDF.link && DDF.link.update) { try { var cur = DDF.link.current(); if (cur) { DDF.link.update({name: v || undefined}); } } catch (e) { /* the name still shows */ } }
      if (DDF.leagueMeta) DDF.leagueMeta.refresh();
    }
    if (nameIn) nameIn.addEventListener("change", saveName);
    var nextBtns = [document.getElementById("continue-btn"), document.getElementById("continue-top")];
    nextBtns.forEach(function (b) { if (b) b.addEventListener("click", saveName, true); });
    /* the edit is done once the team is confirmed with Next: later visits ask again before replacing a saved league */
    nextBtns.forEach(function (b) { if (b) b.addEventListener("click", function () { if (b.getAttribute("href")) DDF.state.remove("editprev"); }); });
    /* Enter in the form must not submit it: at the root its action is a live hash route */
    form.addEventListener("submit", function (e) { e.preventDefault(); var b = document.getElementById("continue-btn"); if (b && b.getAttribute("href")) b.click(); });
    form.addEventListener("change", function (e) {
      var i = e.target && e.target.dataset ? e.target.dataset.i : undefined;
      if (i === undefined) return;
      i = Number(i);
      if (DDF.leagueMeta) DDF.leagueMeta.want("team", i + ":" + src.teams[i].name);
      /* the team picked here is both the one in view and the reader's own (DDF.viewAs, site.js) */
      if (DDF.viewAs) DDF.viewAs.set(i, {own: true});
      if (src.kind === "pasted") {
        src.rec = DDF.pastedLeague() || src.rec; src.rec.me = i; src.rec.own = i; DDF.state.set("pasted", src.rec);
        if (bridge(src.rec, prev ? {replace: true} : null) === "ask" && !DDF.state.get("bridgeKeep", false)) offerReplace(src.rec);
      }
      else if (src.kind === "link" && !DDF.viewAs && DDF.link && DDF.link.update) { try { DDF.link.update({me: i}); } catch (err) { /* the choice still shows */ } }
    });
  }
  if (document.getElementById("team-form")) init(); else document.addEventListener("DOMContentLoaded", init);
  DDF.setupEntry = {bridge: bridge, source: source, useWaiting: useWaiting};
})();
