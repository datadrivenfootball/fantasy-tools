// DDF draft tool page, Phase 1 (JEG-1667): the DOM, keyboard and link save
// over draft-core.js. No value math here: every number on the page comes
// from DraftCore.board / buildModel (the Phase 0 engine).
//
// Screens: Board (home), Values, My roster, Setup. State lives in the URL
// fragment (#s=<token>+<check>), rewritten after every change; nothing the
// user enters is sent to a server.
//
// DraftApp.init(opts) -> Promise (also DraftApp.ready). opts (all optional):
//   bundle, lineup   preloaded data (review preview, tests); else Supabase
//   model            a fixed price model (tests: the worked example)
//   state            a starting state; else the link, else the last one in
//                    this tab, else a default league (Setup opens first)
//   now              clock for the stale warning (tests)
(function (root) {
  "use strict";

  var C = root.DraftCore, D = root.DraftData, T = root.DraftTendencies, A = root.AnalystPaste;
  // Phase 2 flags (JEG-1958): ?beta=nominations shows the nomination panel
  // (JEG-1676). With the flag off nothing below draws or computes.
  var F = root.DraftFlags, N = root.DraftNominations, So = root.DraftSold;
  var Dr = null; // the auction's Drafted screen (draft-drafted.js), made in init()
  var Ke = null; // the Keepers card on Setup (draft-keepers.js), made in init()
  var Ro = null; // Rosters, and the auction's My roster (draft-rosters.js), made in init()
  var Po = null; // News posts on the player card (draft-posts.js), made in init()
  var Le = null; // Your leagues: sign-in and saved leagues (draft-leagues.js), made in init()
  var Gp = null; // Game plan tab (draft-gameplan-screen.js), made in init()
  var doc = root.document;
  var ROW_LIMIT = 150;
  var POSITIONS = ["ALL", "QB", "RB", "WR", "TE", "K", "DST"];
  var STORE_KEY = "ddf:draft";

  var app = { bundle: null, lineup: null, model: null, fixedModel: false, state: null, calc: null, sel: null, bid: "",
    view: "board", pos: "ALL", q: "", showAll: false, toast: null, lastMs: null, maxMs: 0,
    vpos: "ALL", vq: "", vAll: false, soldPos: "ALL", soldTeam: "ALL", soldNewest: true,
    setup: { ref: "", msg: null, url: null, paste: "", read: null, link: "" },
    token: null, now: null, bound: false, linkError: null, refusal: null, analystSignals: {},
    tend: { paste: "", label: "", read: null }, heat: null, flags: null, noms: null, opp: null,
    seats: null, // snake: which pick each player holds (DraftCore.snakeSeats)
    snakeCalc: null, snakeMsg: null, snakeAsk: null, leagueDraft: null, inflOpen: null,
    buyer: null, // buyer: team index chosen in "Sold to", before the sale is saved
    injuryAsked: false, // the injury history is asked for once per page
    injuryStatus: null }; // Map<number, entry> from DraftNews.loadInjuryStatus, or null until loaded

  // Rank delta that marks a player target or fade (JEG-1678, 2026-12-10: A).
  var ANALYST_THRESHOLD = 20;

  // ---------------------------------------------------------------- helpers
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function money(v) { return v == null || !isFinite(v) ? "–" : "$" + Math.round(v); }
  function money1(v) { return v == null || !isFinite(v) ? "–" : "$" + (Math.round(v * 10) / 10).toFixed(1); }
  function bidCell(v) { return v == null || v <= 0 ? '<span class="zero">–</span>' : "$" + v; }
  function signedMoney(v) { return v == null || !isFinite(v) ? "–" : (v < 0 ? "−$" : "+$") + Math.abs(v).toFixed(2); }
  function pct(factor) {
    if (factor == null || !isFinite(factor)) return "–";
    var p = (factor - 1) * 100;
    return (p >= 0 ? "+" : "−") + Math.abs(p).toFixed(1) + "%";
  }
  function $(id) { return doc.getElementById(id); }
  function player(key) { return app.model.players[key] || { name: key, pos: app.model.pos[key], team: "" }; }
  function teamLabel(i) { return C.teamLabel(app.state.league, i); }
  function bothClass() { return /^(tm|mt)$/.test(app.state.league.teamsAs) ? ' class="both"' : ""; }
  function minBid() { return app.state.league.minBid; }
  // The last link, kept on this device only, so a reload mid-draft loses nothing.
  function store(fn) { try { return fn(root.localStorage); } catch (e) { return null; } }
  // Two-step confirm inside the page (some hosts never show confirm()): the
  // first call shows the warning, a second call within 8 seconds goes ahead.
  var pending = { key: null, at: 0 };
  // how: what to do to confirm, when it is not a button. inCard: the message
  // goes on the draft type card (snake settings) instead of the league card.
  function confirmed(key, message, how, inCard) {
    var now = Date.now();
    if (pending.key === key && now - pending.at < 8000) { pending.key = null; return true; }
    pending.key = key; pending.at = now;
    var text = message + " " + (how || "Press the button again to confirm.");
    if (inCard) app.snakeMsg = { ok: false, text: text };
    else { app.setup.msg = text; app.setup.ok = false; }
    app.toast = text;
    render();
    return false;
  }
  function nowMs() { return root.performance && root.performance.now ? root.performance.now() : Date.now(); }

  // ------------------------------------------------------------------- data
  function loadData(opts) {
    if (opts.model) { app.model = opts.model; app.fixedModel = true; app.bundle = opts.bundle || { players: [], credits: [], asOf: {} }; return Promise.resolve(); }
    if (opts.bundle) { app.bundle = opts.bundle; app.lineup = opts.lineup; return Promise.resolve(); }
    return Promise.all([
      D.loadSupabase(),
      root.fetch("../trade-value-chart/assets/lineup-parameters.json").then(function (r) {
        if (!r.ok) throw new Error("lineup parameters: HTTP " + r.status);
        return r.json();
      })
    ]).then(function (got) { app.bundle = got[0]; app.lineup = got[1]; });
  }

  // -> the link token the draft came from, or null
  function loadState(opts) {
    if (opts.state) { app.state = C.normalizeState(opts.state); return Promise.resolve(null); }
    var stored = store(function (s) { return s.getItem(STORE_KEY); });
    return C.decodeLink(root.location.hash).then(function (fromLink) {
      if (fromLink && !fromLink.error) { app.state = fromLink; return null; }
      if (fromLink && fromLink.error) app.linkError = fromLink.error;
      return stored ? C.decodeLink(stored) : null;
    }).then(function (fromStore) {
      if (app.state) return (/(?:^#|&)s=([^&]*)/.exec(root.location.hash) || [])[1];
      if (fromStore && !fromStore.error) { app.state = fromStore; return stored; }
      app.state = C.newState(C.defaultLeague());
      app.view = "setup";
      return null;
    });
  }

  // Migrate old keys (e.g. FantasyPros DST keys before the team-code join of
  // JEG-2131) to the canonical keys that the current bundle uses.
  //
  // keyAliases: { oldKey: newKey } from bundle.keyAliases.
  //
  // Collision rule: if both the old key and the new key are already present
  // in the same field, the new key's value wins and the old key entry is
  // dropped, wherever it sits in the list.
  // A second sale of the same defense is never created.
  //
  // The migration writes through to app.state in place and runs every time
  // rebuild() is called, but it is a no-op when no old keys are present (the
  // common case after a fresh draft), so there is no loop or history loss.
  function migrateStateKeys(state, keyAliases) {
    if (!keyAliases || !state) return;
    var aliases = keyAliases; // { oldKey -> newKey }

    // picks: [[key, team, price, ?mark], ...] (DraftCore.makePick)
    // Replace old keys; if the new key is already present, drop the old entry.
    var seenPick = Object.create(null);
    state.picks.forEach(function (p) { seenPick[p[0]] = true; });
    state.picks = state.picks.reduce(function (acc, p) {
      var key = p[0], canon = aliases[key];
      if (!canon) { acc.push(p); return acc; } // not an alias, keep as-is
      if (seenPick[canon]) return acc; // new key already has a pick → drop the alias entry
      // Replace the old key with the canonical key; mark the new key seen.
      var migrated = [canon, p[1], p[2]];
      if (p[3] !== undefined) migrated.push(p[3]);
      seenPick[canon] = true;
      acc.push(migrated);
      return acc;
    }, []);

    // overrides: { key: value }
    // Process canonical keys first so we know what already exists.
    var newOverrides = {};
    Object.keys(state.overrides || {}).forEach(function (k) {
      if (!aliases[k]) newOverrides[k] = state.overrides[k]; // keep non-alias keys as-is
    });
    Object.keys(state.overrides || {}).forEach(function (k) {
      var canon = aliases[k];
      if (!canon) return; // already handled above
      // new key wins if already present, otherwise migrate old value
      if (newOverrides[canon] === undefined) newOverrides[canon] = state.overrides[k];
    });
    state.overrides = newOverrides;

    // manualTargets: { key: 1 }
    var newTargets = {};
    Object.keys(state.manualTargets || {}).forEach(function (k) {
      var canon = aliases[k];
      newTargets[canon || k] = 1;
    });
    state.manualTargets = newTargets;

    // manualFades: { key: 1 }
    var newFades = {};
    Object.keys(state.manualFades || {}).forEach(function (k) {
      var canon = aliases[k];
      newFades[canon || k] = 1;
    });
    state.manualFades = newFades;
  }

  function rebuild() {
    root.DraftCard.closeInfo();
    if (Dr) { Dr.reset(); if (!isSnakeDraft()) app.soldTeam = "ALL"; }
    if (Ke) Ke.reset();
    if (app.setup.teams) app.setup.teams.error = app.setup.teams.undone = app.setup.teams.ask = null;
    app.buyer = null; app.refusal = null; // a team picked for the old league may be another team in the new one, or none
    if (app.bundle && app.bundle.keyAliases && app.state) {
      migrateStateKeys(app.state, app.bundle.keyAliases);
    }
    if (!app.fixedModel) app.model = C.buildModel(app.bundle, app.state.league, app.state.overrides, app.lineup);
    recompute();
  }

  // Returns {key: "target"|"fade"} from analyst paste + manual overrides.
  function computeAnalystSignals() {
    var A = root.AnalystPaste;
    if (!A || !app.model || !app.state) return {};
    var ours = app.model.prices.ours || {};
    var ourKeys = Object.keys(ours).sort(function (a, b) {
      var d = (ours[b] || 0) - (ours[a] || 0);
      return d !== 0 ? d : (a < b ? -1 : 1);
    });
    var ourRank = {};
    ourKeys.forEach(function (k, i) { ourRank[k] = i + 1; });
    var analystRanks = {};
    var paste = app.state.analystRanksPaste || "";
    if (paste) {
      var parsed = A.parsePaste(paste, app.model.players);
      analystRanks = parsed.ranks;
    }
    var signals = {};
    Object.keys(analystRanks).forEach(function (k) {
      var our = ourRank[k], analyst = analystRanks[k];
      if (!our) return;
      var delta = analyst - our; // positive: analyst ranks lower, we rank higher → target
      if (delta >= ANALYST_THRESHOLD) signals[k] = "target";
      else if (delta <= -ANALYST_THRESHOLD) signals[k] = "fade";
    });
    // Manual overrides take precedence.
    Object.keys(app.state.manualTargets || {}).forEach(function (k) { signals[k] = "target"; });
    Object.keys(app.state.manualFades || {}).forEach(function (k) { signals[k] = "fade"; });
    return signals;
  }

  function recompute() {
    app.calc = C.board(app.state, app.model);
    // League heat, nominations and opponent flags read auction sales, so none
    // of them runs on a snake draft (its picks have no price).
    var snake = isSnakeDraft();
    app.seats = snake ? C.snakeSeats(app.state) : null;
    app.heat = snake ? null : tendHeat();
    app.noms = !snake && nominationsOn() ? nominations() : null;
    app.opp = !snake && opponentsOn() ? opponentBoardData() : null;
    if (snake) app.calc.derived.available.sort(snakeListOrder());
    app.snakeCalc = snake && snakeOn() ? snakeRecompute() : null;
    var avail = app.calc.derived.available;
    // Snake marks the next player on the list. In an auction nobody is up until someone is nominated.
    if (!app.sel || app.calc.derived.sold[app.sel] || app.model.pos[app.sel] == null) setUp(snake ? visibleKeys()[0] || avail[0] || null : null);
    app.analystSignals = computeAnalystSignals();
    if (Gp) Gp.keep();
  }

  // After any change to the draft state: recompute, redraw, time it, save.
  function commit(message) {
    var t0 = nowMs();
    app.snakeAsk = null; // the question was about the state before this change
    recompute();
    if (message !== undefined) app.toast = message;
    render();
    app.lastMs = nowMs() - t0;
    app.maxMs = Math.max(app.maxMs, app.lastMs);
    var tag = $("recompute-ms");
    if (tag) { tag.hidden = false; tag.textContent = "Recomputed in " + app.lastMs.toFixed(0) + " ms"; }
    return saveLink();
  }

  // Each change starts its own compression, and a later, smaller one can
  // finish first. Saves are numbered: only the newest writes the link, the
  // address bar and localStorage, and app.saving is the newest save, so a
  // copy right after a change waits for it.
  var saveSeq = 0;

  // Returns the encoded beta string for the current flags, or "" if flags are off.
  function currentBeta() { return F && app.flags ? F.encode(app.flags) : ""; }

  // The address without its fragment. `beta` follows the flags; every other
  // query param is left exactly as it was, and so is an address with no beta.
  function pageUrl(beta) {
    var url = String(root.location.href).split("#")[0], at = url.indexOf("?");
    var params = at < 0 ? [] : url.slice(at + 1).split("&");
    var kept = params.filter(function (p) { return !/^beta(=|$)/.test(p); });
    if (!beta && kept.length === params.length) return url;
    if (beta) kept.push("beta=" + beta);
    return (at < 0 ? url : url.slice(0, at)) + (kept.length ? "?" + kept.join("&") : "");
  }

  function saveLink() {
    var seq = ++saveSeq;
    app.saving = C.encodeState(app.state).then(function (token) {
      if (seq !== saveSeq) return null;
      app.token = token;
      try { root.history.replaceState(null, "", linkUrl()); } catch (e) { /* sandboxed frame */ }
      store(function (s) { s.setItem(STORE_KEY, token); });
      Le.saved();
      if (Gp) Gp.stored(token);
      return token;
    }, function () { if (seq === saveSeq) { app.token = null; Le.saved(); } return null; });
    return latestSave();
  }

  // Resolves to the newest save's token once every save started so far is done.
  function latestSave() {
    var p = app.saving || Promise.resolve(app.token);
    return p.then(function () { return p === app.saving ? app.token : latestSave(); });
  }
  app.latestSave = latestSave;

  // The link carries the beta flags (JEG-1958): in the query on the site, so
  // ?beta= has one home. In the review preview the page has no address of its
  // own to share, so the link is the "#s=...&beta=..." part alone (paste it
  // under Setup to reopen).
  function linkUrl() {
    var beta = currentBeta();
    if (app.preview) return "#s=" + app.token + (beta ? "&beta=" + beta : "");
    return pageUrl(beta) + "#s=" + app.token;
  }

  // ---------------------------------------------------------------- actions
  function visibleKeys() {
    if (!app.calc) return [];
    var q = app.q.trim().toLowerCase();
    var keys = app.calc.derived.available.filter(function (k) {
      if (app.pos !== "ALL" && app.model.pos[k] !== app.pos) return false;
      return !q || player(k).name.toLowerCase().indexOf(q) !== -1;
    });
    return q || app.showAll ? keys : keys.slice(0, ROW_LIMIT);
  }

  // A typed price and team belong to one player: they never carry to another.
  function setUp(key) {
    if (key === app.sel) return;
    app.sel = key; app.bid = ""; app.buyer = null; app.refusal = null;
  }
  function select(key, scroll) {
    if (!key || key === app.sel) return;
    setUp(key); app.toast = null;
    var rows = doc.querySelectorAll("#rows tr[aria-selected=true]");
    for (var i = 0; i < rows.length; i += 1) rows[i].setAttribute("aria-selected", "false");
    var row = rowEl(key);
    if (row) { row.setAttribute("aria-selected", "true"); if (scroll && row.scrollIntoView) row.scrollIntoView({ block: "nearest" }); }
    drawBlock();
    drawHeader();
    var side = isSnakeDraft() ? null : doc.querySelector(".side");
    if (side) side.innerHTML = sideHtml(); // who is up, and which teams can reach his price
  }
  // A Nominate button: he is up, and the card is what to look at next.
  function nominate(key) {
    select(key, false);
    var card = $("block");
    if (card && card.getBoundingClientRect().top < 0) root.scrollTo(0, 0);
  }
  function rowEl(key) {
    var rows = doc.querySelectorAll("#rows tr");
    for (var i = 0; i < rows.length; i += 1) if (rows[i].getAttribute("data-key") === key) return rows[i];
    return null;
  }
  function move(delta) {
    var keys = visibleKeys();
    if (!keys.length) return;
    var i = keys.indexOf(app.sel);
    var next = i === -1 ? 0 : Math.max(0, Math.min(keys.length - 1, i + delta));
    select(keys[next], true);
  }

  // "." and "-" stay in the box so Save can refuse them: dropping them turned
  // 4.5 into a $45 sale.
  function cleanBid(text) { return String(text).replace(/[^\d.-]/g, "").replace(/^0+(?=\d)/, "").slice(0, 5); }
  function setBid(text) {
    app.bid = cleanBid(text);
    app.toast = null; app.refusal = null;
    drawBlock();
  }
  function bidPrice() {
    if (/[.-]/.test(app.bid)) { app.toast = "Whole dollars only."; drawBlock(); return null; }
    var price = Number(app.bid);
    if (app.bid === "" || !(price >= minBid())) { app.toast = "Type the sale price first."; drawBlock(); return null; }
    return price;
  }

  // Record a sale of the selected player to a team at the current bid.
  // On first call: run checkSale; if refused, store reason and re-render.
  // On second call with the same teamIndex (override): record with override flag.
  function sell(teamIndex) {
    if (!app.sel || isSnakeDraft()) return;
    var price = bidPrice();
    if (price === null) return;
    var pos = app.model.pos[app.sel];
    var isOverride = app.refusal && app.refusal.teamIndex === teamIndex;
    if (!isOverride) {
      var check = C.checkSale(app.calc.derived, app.calc.board.maxBids,
        { teamIndex: teamIndex, pos: pos, price: price }, minBid());
      if (!check.ok) {
        app.refusal = { teamIndex: teamIndex, reason: check.reason };
        app.toast = null;
        drawBlock();
        return;
      }
    }
    app.refusal = null;
    var name = player(app.sel).name;
    var pick = isOverride ? [app.sel, teamIndex, price, true] : [app.sel, teamIndex, price];
    app.state.picks.push(pick);
    app.q = ""; setUp(null);
    return commit((teamIndex === app.state.me ? "Bought " : "Sold ") + name + " for $" + price +
      (teamIndex === app.state.me ? "." : " to " + app.calc.derived.teams[teamIndex].name + ".") +
      (isOverride ? " (override)" : ""));
  }
  // The last sale: keepers were not sold here, so Undo and "Last sale" pass over them.
  function lastSaleAt() {
    for (var i = app.state.picks.length - 1; i >= 0; i -= 1) if (!C.isKeeper(app.state.picks[i])) return i;
    return -1;
  }
  function undo() {
    var at = app.seats && app.seats.last, last = app.state.picks.splice(lastSaleAt(), lastSaleAt() < 0 ? 0 : 1)[0];
    if (!last) { app.toast = "Nothing to undo."; drawBlock(); return; }
    if (isSnakeDraft()) return snakeUndone(last, at);
    setUp(last[0]); app.bid = String(last[2]); app.q = "";
    return commit("Undid " + player(last[0]).name + " for $" + last[2] + ".");
  }

  function setView(view) {
    Dr.leave(); Ke.leave();
    root.DraftCard.closeInfo();
    app.view = view; app.snakeMsg = null; app.snakeAsk = null;
    render();
  }

  // Show or hide the Game plan tab depending on whether this is an auction.
  function updateGpTab() {
    var btn = doc.getElementById("gp-tab");
    if (btn) btn.hidden = isSnakeDraft();
  }

  function setOverride(key, value) {
    if (value === null) delete app.state.overrides[key];
    else app.state.overrides[key] = Math.max(0, Math.min(200, Math.round(value * 10) / 10));
    rebuild();
    return commit();
  }

  function applyLeague(league, message) {
    var ask = [app.state.picks.length ? "Loading a league clears the " + app.state.picks.length + (isSnakeDraft() ? " picks" : " sales") + (keepersToo() ? ", keepers included," : "") + " recorded so far." : "", Le.importWarning(league)].filter(Boolean).join(" ");
    if (ask && !confirmed("league", ask)) return;
    var overrides = app.state.overrides, tend = app.state.tend, old = app.state;
    app.state = C.newState(league);
    app.state.overrides = overrides;
    keepManagers(old.league);
    if (tend) app.state.tend = tend; // league history stays with a new league (JEG-1838)
    app.leagueDraft = league.draft ? { draft: league.draft, names: teamNames(app.state.league) } : null;
    if (old.snake) snakeAfterLeague(old);
    setUp(null);
    rebuild();
    return commit(message);
  }
  // A settings page has no managers, so the same teams keep the ones they had, and how they are shown.
  function keepManagers(old) {
    var key = function (t) { return t.name.trim().toLowerCase(); }, lg = app.state.league;
    lg.teams.forEach(function (t) {
      var was = old.teams.filter(function (o) { return key(o) === key(t); });
      if (!t.manager && was.length === 1 && lg.teams.filter(function (o) { return key(o) === key(t); }).length === 1 && !/^team \d+$/.test(key(t))) t.manager = was[0].manager;
    });
    lg.teamsAs = old.teamsAs;
    app.state = C.normalizeState(app.state);
  }
  function editLeague(change, later) {
    var league = app.state.league, before = C.normalizeLeague(league);
    change(league);
    var after = C.normalizeLeague(league);
    function mark(key, oldValue, newValue) {
      if (oldValue !== newValue) (league.provenance || (league.provenance = {}))[key] = "edited";
    }
    ["name", "budget", "minBid"].forEach(function (k) { mark(k, before[k], after[k]); });
    mark("teams", before.teams.length, after.teams.length);
    // A setting the league doesn't have is left out of it, and reads as 0.
    C.SLOT_KEYS.concat(["IR"]).forEach(function (k) { mark("slot." + k, before.slots[k] || 0, after.slots[k] || 0); });
    C.SCORING_KEYS.concat([C.TE_PREMIUM_KEY], C.EXTRA_SCORING).forEach(function (k) { mark("scoring." + k, before.scoring[k] || 0, after.scoring[k] || 0); });
    app.state = C.normalizeState(app.state);
    // later: drawn once the focus, or the press that took it, has landed.
    if (later) return Dr.shared.saveSoon(rebuild);
    rebuild();
    return commit();
  }

  // ------------------------------------------------------------------ board
  function staleTagHtml() {
    var st = D.staleness(app.bundle, app.now);
    if (!st.stale || app.fixedModel) return "";
    return '<span class="tag warn" id="stale" role="status">' + (st.pullDate
      ? "Stale: last pull " + esc(st.pullDate) + ", " + Math.floor(st.hours / 24) + " day" + (Math.floor(st.hours / 24) === 1 ? "" : "s") + " old"
      : "Stale: no pull found") + "</span>";
  }
  function dataTagsHtml() {
    return (app.bundle.season ? '<span class="tag">' + esc(app.bundle.season) + " data</span>" : "") +
      (app.bundle.asOf && app.bundle.asOf.pullDate ? '<span class="tag" id="updated">Updated ' + esc(app.bundle.asOf.pullDate) + "</span>" : "");
  }
  function timerTagHtml() {
    return '<span class="tag" id="recompute-ms"' + (app.lastMs == null ? " hidden" : "") + ">" + (app.lastMs == null ? "" : "Recomputed in " + app.lastMs.toFixed(0) + " ms") + "</span>";
  }
  // Snake: one strip above the board. Auction: only a stale warning goes above
  // the card (the pick count is in the header); the rest sits under it.
  function statusHtml() {
    if (!isSnakeDraft()) { var stale = staleTagHtml(); return stale ? '<div class="status">' + stale + "</div>" : ""; }
    var total = app.model.league.teams * C.SLOT_KEYS.reduce(function (t, k) { return t + (app.state.league.slots[k] || 0); }, 0);
    return '<div class="status">' + snakeStatusTags(total) + dataTagsHtml() + staleTagHtml() + timerTagHtml() + "</div>";
  }
  // Under the auction card: the last sale with its Undo, then the data dates.
  function lastSaleHtml() {
    var last = app.state.picks[lastSaleAt()];
    if (!last) return "";
    return '<div class="status last"><span id="last-sale">Last sale: <b>' + esc(player(last[0]).name) + "</b> $" + last[2] + " \u00b7 " + esc(teamLabel(last[1])) + "</span>" +
      '<button type="button" data-act="undo">Undo <kbd>U</kbd></button>' + dataTagsHtml() + timerTagHtml() + "</div>";
  }

  // JEG-2291: helpers for the new auction card (v7).
  function getOpponentData(key) {
    if (!key || !E() || !opponentsOn()) return null; // ?beta=none turns the rival model off
    try {
      var es = C.engineState(app.state, app.model, app.calc.derived);
      var opts = {};
      if (app.heat && T) opts.tendencyFor = function (k) { return T.hookFor(app.heat, k); };
      return E().opponentModel(es, key, opts);
    } catch (ex) { return null; }
  }

  // Teams saved over their limits can leave the room with less money than open
  // spots, and the inflated prices then fall below what anyone may bid.
  function priceNow(v) { return v == null ? v : Math.max(app.state.league.minBid, v); }

  // The auction card, as in the approved mockup (v21): who is up, the answer,
  // two prices on one bar, the rivals on the same dollar scale, what happened.
  // Only Bid to and Should sell are shown: opening, floor and "rivals
  // left" prices are untested on real sales, so they stay off the board.
  function blockHtml() {
    if (isSnakeDraft()) return snakeBlockHtml();
    var DC = root.DraftCard, iBtn = DC.iBtn, p = app.sel ? player(app.sel) : null;
    var h = '<div class="nomi"><div class="f' + (p ? " hast" : "") + '"><label for="nom-pl">Who is nominated</label>' +
      '<input type="text" id="nom-pl" role="combobox" aria-expanded="false" aria-autocomplete="list" autocomplete="off" placeholder="Type a name, or tap Nominate anywhere" value="' + esc(p ? p.name : "") + '">' +
      (p ? '<span class="tg">' + esc(p.pos + (p.team ? " " + p.team : "")) + "</span>" : "") + "</div></div>";
    if (!p) return h + '<div class="ans"><p class="say" id="nom-hint" role="status">No one is up. Type a name, or use a Nominate button.</p>' + toastHtml() + "</div>";

    var r = app.calc.rows[app.sel], tier = app.model.tiers[app.sel];
    var oppData = getOpponentData(app.sel);
    var clearing = oppData ? oppData.clearing : null;
    var buyLimit = r.buyLimit;
    var myMaxBid = Math.max(0, Math.round(app.calc.board.maxBids[app.state.me]));

    // The field above already shows his name; this heading is for screen readers.
    var injCard = injuryFlagHtml(app.sel);
    h += '<div class="ans"><h2 class="sr" id="block-name">' + esc(p.name) + "</h2>" +
      (injCard ? '<p class="inj-line">' + injCard + "</p>" : "");

    // Line 1, the verdict: Bid to against Should sell.
    var verdict;
    var clrRnd = clearing != null ? Math.round(clearing) : null;
    if (buyLimit < 1) {
      verdict = clrRnd != null
        ? "You don't want him. Let a rival take him near $" + clrRnd + "."
        : "You don't want him.";
    } else if (clrRnd != null && clrRnd > buyLimit) {
      verdict = "You only want him at $" + buyLimit + " or less. A rival should take him near $" + clrRnd + ".";
    } else if (clrRnd != null) {
      verdict = "You want him, up to $" + buyLimit + ". He should sell near $" + clrRnd + ".";
    } else {
      verdict = "You want him, up to $" + buyLimit + ".";
    }
    // Line 2, the reason: which spot he fills for us.
    var meTeam = app.calc.derived.teams[app.state.me];
    var meOpen = meTeam ? meTeam.open : {};
    var meTotal = meTeam ? meTeam.roster.length : 0;
    var league = app.state.league || {};
    var slots = league.slots || {};
    var totalSlots = C.SLOT_KEYS.reduce(function(n,k){return n+(Math.floor(Number(slots[k])||0));},0);
    var reason;
    if (meTotal >= totalSlots && totalSlots > 0) {
      reason = "Your roster is full.";
    } else if ((meOpen["QB"] || 0) > 0 && r.pos === "QB") {
      reason = "He would start for you at QB.";
    } else if ((meOpen["RB"] || 0) > 0 && r.pos === "RB") {
      reason = "He would start for you at RB.";
    } else if ((meOpen["WR"] || 0) > 0 && r.pos === "WR") {
      reason = "He would start for you at WR.";
    } else if ((meOpen["TE"] || 0) > 0 && r.pos === "TE") {
      reason = "He would start for you at TE.";
    } else if ((meOpen["K"] || 0) > 0 && r.pos === "K") {
      reason = "He would start for you at K.";
    } else if ((meOpen["DST"] || 0) > 0 && r.pos === "DST") {
      reason = "He would start for you at DST.";
    } else if (["RBWR", "WRTE"].some(function (k) { return meOpen[k] > 0 && C.posInSlot(r.pos, k); })) {
      reason = "He would fill your " + (meOpen.RBWR > 0 && C.posInSlot(r.pos, "RBWR") ? "RB/WR" : "WR/TE") + " spot.";
    } else if ((meOpen["SUPERFLEX"] || 0) > 0 && (r.pos === "QB" || r.pos === "RB" || r.pos === "WR" || r.pos === "TE")) {
      reason = "He would fill your superflex spot.";
    } else if ((meOpen["FLEX"] || 0) > 0 && (r.pos === "RB" || r.pos === "WR" || r.pos === "TE")) {
      reason = "He would fill your flex spot.";
    } else if (meTeam && meTeam.starts && meTeam.starts[r.pos]) {
      reason = "He would start for you: a starter you have can move to your open " + (meOpen.WRTE > 0 ? "WR/TE" : "RB/WR") + " spot.";
    } else if (r.pos === "RB" || r.pos === "WR") {
      reason = "Your " + r.pos + " starters are set, so he would sit on your bench.";
    } else {
      reason = "You already have a starting " + r.pos + ", so he would sit on your bench.";
    }
    h += '<p class="say" id="ans" role="status">' + esc(verdict) + '</p><p class="cn" id="why">' + esc(reason) + "</p>";

    var bar = DC.priceBar(buyLimit, clrRnd);
    var teams = app.calc.derived.teams;
    h += DC.priceBarHtml(bar) + planLineHtml() + DC.stepsHtml(bar, r.limitReason) +
      (!oppData ? "" : DC.rivalsHtml(bar, oppData.rivals.map(function (rv) {
        return { name: teams.filter(function (t) { return t.id === rv.id; })[0].name, max: rv.maxBid, starts: rv.need >= 1 };
      }))) + noRivalLeftHtml(buyLimit, myMaxBid);

    h += '<div class="facts"><span><b>' + esc(p.pos + (p.team ? " " + p.team : "")) + "</b>" + (p.bye ? " \u00b7 bye " + p.bye : "") +
      (tier ? " \u00b7 tier " + tier + " " + iBtn("tier") : "") + "</span>" +
      (r.marketInflated != null ? "<span>Consensus <b>$" + Math.round(priceNow(r.marketInflated)) + "</b> " + iBtn("consensus") + "</span>" : "") +
      (r.platformInflated != null ? "<span>Draft site <b>$" + Math.round(priceNow(r.platformInflated)) + "</b> " + iBtn("draft-site") + "</span>" : "") +
      "<span>Most you can bid <b>$" + myMaxBid + "</b> " + iBtn("max-bid") + "</span></div>";
    h += tendLineHtml(app.sel) + "</div>";

    h += '<div class="what"><h3>What happened</h3><div class="entry">' +
      '<div class="f money"><label for="sold-price">Sold for</label><input type="text" inputmode="numeric" id="sold-price" autocomplete="off" value="' + esc(app.bid) + '"></div>' +
      '<div class="f"><label for="sold-tm">Sold to</label><input type="text" id="sold-tm" role="combobox" aria-expanded="false" aria-autocomplete="list" autocomplete="off" placeholder="Team" value="' + esc(buyerName()) + '"></div>' +
      '<button type="button" class="primary save" data-act="save-sale">Save sale</button></div>' +
      (app.refusal ? '<p class="warn small" id="refusal-reason">' + esc(app.refusal.reason) + " Check the price and the team, or save again to record it anyway.</p>" : "") +
      toastHtml() + "</div>";

    // The engine's three prices for this player, for tests; not shown.
    return h + '<span id="block-buy" hidden>' + bidCell(r.buyLimit) + '</span><span id="block-walk" hidden>' + bidCell(r.walkAway) +
      '</span><span id="block-push" hidden>' + bidCell(r.pushFloor) + '</span><span id="block-source" hidden>' + esc(r.source) + "</span>";
  }
  // The roster planner's number, beside Bid to (JEG-2288; Jeremy, 2027-01-01:
  // "A"). Shown only: no limit, verdict or nomination reads it. It takes longer
  // than the rest of the card, so it is worked out after the card is drawn.
  function planLineHtml() {
    var Pl = root.DraftPlan;
    if (!Pl || !opponentsOn() || !Pl.covers(app.model.league, app.model.pos[app.sel])) return "";
    var known = app.plan && app.plan.calc === app.calc && app.plan.key === app.sel;
    if (!known) setTimeout(fillPlan, 0);
    return '<p class="cn" id="plan">Roster planner ' + root.DraftCard.iBtn("plan") + ' <span id="plan-v">' + (known ? planText(app.plan.value) : "working\u2026") + "</span></p>";
  }
  function planText(v) {
    var limit = app.calc.rows[app.sel].buyLimit, d = v - limit;
    return v === null ? "no answer here" : "<b>$" + v + "</b>" + (d ? ", $" + Math.abs(d) + (d > 0 ? " above" : " below") + " Bid to" : ", same as Bid to");
  }
  function fillPlan() {
    if (!app.sel || !$("plan-v") || (app.plan && app.plan.calc === app.calc && app.plan.key === app.sel)) return;
    var value = null, t0 = nowMs();
    try { value = root.DraftPlan.forBoard(app.state, app.model, app.calc.derived, app.sel); } catch (ex) { value = null; }
    app.plan = { calc: app.calc, key: app.sel, value: value, ms: nowMs() - t0 };
    $("plan-v").innerHTML = planText(value);
  }
  function toastHtml() { return app.toast ? '<p class="note toast" id="toast" role="status">' + esc(app.toast) + "</p>" : ""; }
  // JEG-2400: certain win — no rival has both an open roster slot (any slot,
  // K and DST included) and the money to match our bid. Does not need the
  // opponent model: openCount and maxBid are always available. Shown only when
  // the price fits our buyLimit and we can roster and afford him.
  function noRivalLeftHtml(buyLimit, myMaxBid) {
    if (!E() || app.state.me == null) return "";
    var s = app.state, league = s.league, teams = app.calc.derived.teams;
    var r = E().noRivalLeft(teams, s.me, league);
    if (!r) return "";
    var p = r.winningPrice;
    var me = teams[s.me];
    var pos = app.model && app.model.pos && app.sel && app.model.pos[app.sel];
    if (!me || myMaxBid < p || p > buyLimit || !E().canRoster(me, pos)) return "";
    var msg = r.ableCount === 0
      ? "No rival left: $" + p + " wins him. No other team can bid on him."
      : "No rival left: $" + p + " wins him. No other team has the money to top it.";
    return '<p class="cn" id="no-rival">' + msg + " " + root.DraftCard.iBtn("no-rival-left") + "</p>";
  }

  // ---- the two type-to-find fields. The list opens only while its field has focus.
  function buyerName() { return app.buyer == null ? "" : teamLabel(app.buyer); }
  function has(text, q) { return String(text || "").toLowerCase().indexOf(q) !== -1; }
  // own: a key whose own sale is being retyped, so it is neither free nor taken.
  function nomItems(q, own) {
    var avail = app.calc.derived.available, live = [], gone = [], i, k;
    var snake = isSnakeDraft(); // no money there: the round he costs or the pick he went at
    if (q) app.state.picks.forEach(function (pk) { if (pk[0] !== own && has(player(pk[0]).name, q)) gone.push(pk); });
    var room = gone.length ? Math.max(4, 6 - gone.length) : 7;
    for (i = 0; i < avail.length && live.length < room; i += 1) {
      k = avail[i];
      if (!q || has(player(k).name, q)) live.push({ value: k, name: player(k).name, note: player(k).pos + " " + (player(k).team || "") + (snake ? "" : " \u00b7 Bid to $" + app.calc.rows[k].buyLimit) });
    }
    return live.concat(gone.slice(0, Math.max(0, 6 - live.length)).map(function (pk) {
      return { gone: true, name: player(pk[0]).name, note: player(pk[0]).pos + " " + (player(pk[0]).team || "") + " \u00b7 " + (C.isKeeper(pk) ? "kept" : "drafted") + " by " + (pk[1] === app.state.me ? "you" : teamLabel(pk[1])) + (snake ? (snakePickOf(pk[0]) ? " at " + snakePickOf(pk[0]) : "") : ", $" + pk[2]) };
    }));
  }
  function buyerItems(q) {
    var bid = Number(app.bid) || 0, maxBids = app.calc.board.maxBids;
    return root.DraftTeams.choices(app.state.league, app.state.me, q, app.calc.derived.teams.map(function (t, i) {
      var mb = Math.max(0, maxBids[t.id]);
      return { value: i, name: t.name + (i === app.state.me ? " (me)" : ""), note: "can bid $" + mb, dim: mb < bid };
    }));
  }
  // Text left in "Sold to" counts when it can only mean one team, by its name or its manager's.
  function settleBuyer(text) {
    var q = String(text || "").trim().toLowerCase();
    if (q === buyerName().toLowerCase()) return; // also keeps buyerWhy: the field is emptied before Save is pressed
    var hits = root.DraftTeams.find(app.state.league, app.state.me, q).hits(1);
    app.refusal = null;
    app.buyer = hits.length === 1 ? hits[0] : null;
    buyerWhy = hits.length > 1 ? { sel: app.sel, text: root.DraftTeams.fitsMany(text, hits.length) } : null;
  }
  var buyerWhy = null; // why the text typed for this player's buyer was not taken
  function focusField(id) { var el = $(id); if (el) { el.focus({ preventScroll: true }); if (el.select) el.select(); } }
  var FIELDS = {
    "nom-pl": { items: function (q) { return nomItems(q); },
      pick: function (key) {
        if (key === app.sel) drawBlock(); else select(key, false);
        if (root.innerWidth > 700) focusField("sold-price"); else doc.activeElement.blur(); // no keyboard over the card on a phone
      },
      leave: function (el) { el.value = app.sel ? player(app.sel).name : ""; } },
    "sold-tm": { items: buyerItems,
      pick: function (i) {
        if (i !== app.buyer) app.refusal = null;
        app.buyer = i; buyerWhy = null;
        $("sold-tm").value = buyerName();
        if (app.bid) saveSale(); else { drawBlock(); focusField("sold-price"); }
      },
      leave: function (el) { settleBuyer(el.value); el.value = buyerName(); } }
  };
  // Record what the two fields say. Whatever is missing gets the focus.
  function saveSale() {
    var tm = $("sold-tm");
    if (tm) settleBuyer(tm.value); // typed, and Save pressed before the field settled
    if (bidPrice() === null) return focusField("sold-price");
    if (app.buyer == null) { app.toast = (buyerWhy && buyerWhy.sel === app.sel ? buyerWhy.text + " " : "") + "Pick the team that bought him."; drawBlock(); return focusField("sold-tm"); }
    app.toast = null;
    var done = sell(app.buyer);
    if (app.refusal) focusField("sold-price");
    return done;
  }

  function drawBlock() {
    var el = $("block");
    if (!el) return;
    var focusId = doc.activeElement ? doc.activeElement.id : null;
    el.innerHTML = blockHtml() + postsHtml();
    var restore = focusId === "sold-price" ? $(focusId) : null; // the other two would open their lists
    if (restore) { restore.focus({ preventScroll: true }); restore.setSelectionRange(restore.value.length, restore.value.length); }
    if (Po) Po.sync();
  }

  function rowsHtml() {
    if (isSnakeDraft()) return snakeRowsHtml();
    var keys = visibleKeys(), h = "";
    var withOpp = opponentsOn();
    var cols = withOpp ? 11 : 9;
    keys.forEach(function (k) {
      var r = app.calc.rows[k], p = player(k), tier = app.model.tiers[k];
      var sig = app.analystSignals[k];
      var tfCell = sig === "target" ? '<span class="tf-t" title="Target: we rank them higher">▲T</span>'
        : sig === "fade" ? '<span class="tf-f" title="Fade: we rank them lower">▼F</span>' : "";
      h += '<tr data-key="' + esc(k) + '" aria-selected="' + (k === app.sel) + '">' +
        '<td><button type="button" class="nom-row-btn" data-nom="' + esc(k) + '" title="Nominate ' + esc(p.name) + '">\u25b6</button></td>' +
        '<td class="nm"><b>' + esc(p.name) + '</b>' + injuryFlagHtml(k) + ' <span class="pos">' + esc(r.pos) + '</span> <span class="src">' + esc(p.team || "") + "</span>" + (withOpp ? oppPhoneBadges(k) : "") + "</td>" +
        '<td class="r walk" data-f="walk">' + bidCell(r.buyLimit) + "</td>" +
        '<td class="r num" data-f="push">' + bidCell(r.pushFloor) + "</td>" +
        '<td class="r num wide" data-f="ours">' + money(priceNow(r.oursInflated)) + "</td>" +
        '<td class="r num wide" data-f="market">' + money(priceNow(r.marketInflated)) + "</td>" +
        '<td class="r num wide" data-f="platform">' + money(priceNow(r.platformInflated)) + "</td>" +
        '<td class="wide">' + tfCell + "</td>" +
        '<td class="wide">' + (tier ? '<span class="tier">T' + tier + "</span>" : "") + "</td>" +
        '<td class="wide src" data-f="source">' + esc(r.source) + "</td>" +
        (withOpp ? oppFlagCells(k) : "") +
        "</tr>";
    });
    return h || '<tr><td colspan="' + cols + '" class="muted">No players match.</td></tr>';
  }

  function sideHtml() {
    var inf = app.calc.inflation, s = app.state, teams = app.calc.derived.teams, maxBids = app.calc.board.maxBids;
    var usingPersonal = s.ourFactor !== "room" && inf.personal != null;
    var minBidVal = minBid();
    // "No spare money": shown when my team (personal view) or the room (room view) has no
    // budget above the minimum per open slot. Display only; math is unchanged (JEG-1960).
    var myTeam = s.me != null ? teams.find(function (t) { return t.id === s.me; }) : null;
    var myOpenCount = myTeam ? C.SLOT_KEYS.reduce(function (acc, k) { return acc + (myTeam.open[k] || 0); }, 0) : 0;
    var myNoSpare = myOpenCount > 0 && maxBids[s.me] <= minBidVal;
    var roomNoSpare = inf.openSlots > 0 && app.calc.board.inflation.ours.surplusLeft <= 0;
    var showNoSpare = usingPersonal ? myNoSpare : roomNoSpare;
    var inflMainHtml = showNoSpare
      ? '<div class="big" id="infl-main">No spare money</div>'
      : '<div class="big ' + ((usingPersonal ? inf.personal : inf.room) >= 1 ? "up" : "dn") + '" id="infl-main">' + pct(usingPersonal ? inf.personal : inf.room) + '</div>';
    var inflRoomText = roomNoSpare ? 'No spare money' : pct(inf.room);
    // Inflation: auto-collapsed when at +0.0%, expanded when it moves or user toggled open
    var inflPctMain = pct(usingPersonal ? inf.personal : inf.room);
    var inflAtZero = inflPctMain === "+0.0%";
    var inflExpanded = app.inflOpen === true || (app.inflOpen === null && !inflAtZero);
    // Collapsed is one line: Inflation (i) +X% [Show].
    var DC2 = root.DraftCard, iBtn2 = DC2 ? DC2.iBtn : function () { return ""; };
    var inflTogBtn = '<button type="button" class="tog" data-act="toggle-infl" aria-expanded="' + inflExpanded + '" aria-label="' + (inflExpanded ? "Collapse" : "Expand") + ' inflation">' +
      (inflExpanded ? "Hide ▲" : "Show ▼") + "</button>";
    var h = nominationsHtml() + '<div class="card">' +
      (inflExpanded
        ? '<div class="row between" style="align-items:center;margin-bottom:8px"><h3 style="margin:0">Inflation ' + iBtn2("infl") + '</h3>' + inflTogBtn + '</div>' +
          '<div class="row between"><div>' + inflMainHtml + '<div class="small muted">' + (usingPersonal ? "Personal (ours): my money against my share of the value left" : "Room rate (ours)") + "</div></div>" +
          '<div class="row" role="group" aria-label="Which rate prices our bids"><button type="button" data-factor="personal" aria-pressed="' + (s.ourFactor !== "room") + '">Personal</button>' +
          '<button type="button" data-factor="room" aria-pressed="' + (s.ourFactor === "room") + '">Room</button></div></div>' +
          '<p class="small muted num" style="margin-top:8px">Room rate, for reference: ours <span id="infl-room">' + inflRoomText + '</span>' + (inf.added
            ? '</p><p class="small muted num">Added to each listed price: market <span id="infl-market">' + signedMoney(inf.added.market) + "</span> · platform " + signedMoney(inf.added.platform)
            : ' · market <span id="infl-market">' + pct(inf.market) + "</span> · platform " + pct(inf.platform)) +
          " (market and platform stay where the draft started)</p>" +
          '<p class="small muted num">$' + Math.round(inf.moneyLeft) + " left in the room · $" + Math.round(inf.valueLeft) + " of our value left above $" + minBidVal + " · " + inf.openSlots + " open slots</p>"
        : '<div class="row between" style="align-items:center"><span class="infl-line"><h3>Inflation</h3> ' + iBtn2("infl") + ' <span id="infl-room" class="' + ((usingPersonal ? inf.personal : inf.room) >= 1 ? "up" : "dn") + '">' + inflPctMain + '</span>' +
          (inflAtZero ? ' <span class="muted">No change yet</span>' : "") + '</span>' + inflTogBtn + '</div>') +
      "</div>";

    var top = Math.max.apply(null, teams.map(function (t) { return maxBids[t.id]; }).concat([1]));
    var selRow = app.sel ? app.calc.rows[app.sel] : null;
    var reach = selRow && selRow.marketInflated != null ? selRow.marketInflated : null;
    // Max bid card: show my max + best rival max summary at top (JEG-2291)
    var myMaxBid = s.me != null ? Math.max(0, maxBids[s.me]) : null;
    var rivalMax = s.me != null
      ? Math.max.apply(null, teams.filter(function (t) { return t.id !== s.me; }).map(function (t) { return Math.max(0, maxBids[t.id]); }).concat([0]))
      : null;
    var DC2 = root.DraftCard, iBtn2 = DC2 ? DC2.iBtn : function () { return ""; };
    h += '<div class="card"><h3>Max bid by team ' + iBtn2("mb") + '</h3>';
    if (myMaxBid !== null) {
      h += '<p class="small muted" style="margin-top:4px">You $' + myMaxBid + ' · best rival $' + rivalMax + "</p>";
    }
    h += '<div id="maxbids"' + bothClass() + '>';
    teams.slice().sort(function (a, b) { return maxBids[b.id] - maxBids[a.id] || a.id - b.id; }).forEach(function (t) {
      var mb = Math.max(0, maxBids[t.id]);
      var low = reach != null && mb < reach;
      h += '<div class="mb' + (t.id === s.me ? " me" : "") + '" data-team="' + t.id + '"><span class="who">' + esc(t.name) + (t.id === s.me ? " (me)" : "") +
        '</span><div class="bar"><i' + (low ? ' class="low"' : "") + ' style="width:' + Math.round(mb / top * 100) + '%"></i></div><span class="num" data-f="maxbid">$' + mb + "</span></div>";
    });
    h += '</div><p class="small muted" style="margin-top:8px">Max bid = money left minus $' + minBid() + " for each other open slot. Orange cannot reach the selected player's market price.</p></div>";

    h += '<div class="card"><h3>Tier cliffs</h3><div id="cliffs">';
    C.tierCliffs(app.model, app.calc.derived.available).forEach(function (c) {
      h += '<div class="cliff" data-pos="' + c.pos + '"><span class="pos">' + c.pos + "</span>";
      if (c.tier == null) h += '<span class="muted">None left</span><span></span>';
      else {
        h += "<span><b>" + c.left + "</b> left in T" + c.tier + ' <span class="muted small">' + esc(c.keys.slice(0, 3).map(function (k) { return player(k).name; }).join(", ")) +
          (c.left > 3 ? ", …" : "") + "</span></span>" +
          '<span class="num ' + (c.left <= 2 && c.drop != null ? "dn" : "muted") + '">' + (c.drop == null ? "last tier" : "then −$" + Math.round(c.drop)) + "</span>";
      }
      h += "</div>";
    });
    h += '</div><p class="small muted" style="margin-top:8px">Tiers are bands of our pre-draft prices: a tier holds everyone within $' + C.TIER_GAP_DOLLARS + " or " +
      Math.round(C.TIER_GAP_SHARE * 100) + "% of its best player, whichever is larger.</p></div>";

    h += '<div class="card"><h3>Sales</h3>';
    if (!s.picks.length) h += '<p class="small muted">No sales yet.</p>';
    else {
      h += '<div id="sales">';
      s.picks.slice(-8).reverse().forEach(function (p) {
        h += '<div class="row between small"><span>' + esc(player(p[0]).name) + ' <span class="muted">' + esc(teamLabel(p[1])) + '</span>' +
          (C.isOverride(p) ? ' <span class="warn small">override</span>' : '') + (C.isKeeper(p) ? ' <span class="muted">keeper</span>' : '') + '</span><span class="num">$' + p[2] + "</span></div>";
      });
      h += "</div>";
    }
    h += "</div>";
    return h;
  }

  function boardHtml() {
    if (isSnakeDraft()) return snakeOn() ? snakeBoardHtml() : snakeFlagOffHtml();
    var h = statusHtml() + '<div class="board"><div class="stack"><div class="card block" id="block">' + blockHtml() + postsHtml() + "</div>" + lastSaleHtml() + "<div>" +
      '<div class="filters"><input type="search" id="q" placeholder="Search player ( / )" aria-label="Search player" value="' + esc(app.q) + '">';
    POSITIONS.forEach(function (ps) {
      h += '<button type="button" class="chip' + (app.pos === ps ? " on" : "") + '" data-pos="' + ps + '">' + (ps === "ALL" ? "All" : ps) + "</button>";
    });
    var DC = root.DraftCard, iBtn = DC ? DC.iBtn : function () { return ""; };
    h += '</div><div class="tw' + (opponentsOn() ? " opp-on" : "") + '"><table><thead><tr><th style="width:36px"></th><th>Player</th><th class="r">Bid to ' + iBtn("buy") + '</th><th class="r">Push to ' + iBtn("push") + '</th>' +
      '<th class="r wide">Ours now</th><th class="r wide">Market</th><th class="r wide">Platform</th><th class="wide">T/F</th><th class="wide">Tier</th><th class="wide">Source</th>' +
      (opponentsOn() ? '<th class="wide">Opp flags</th><th class="r wide">Room price</th>' : "") +
      '</tr></thead>' +
      '<tbody id="rows">' + rowsHtml() + "</tbody></table></div>";
    var shown = visibleKeys().length, all = app.calc.derived.available.length;
    if (!app.showAll && !app.q && app.pos === "ALL" && shown < all) h += '<p class="small muted" style="margin-top:8px">Showing the top ' + shown + " of " + all + ' players. <button type="button" data-act="show-all">Show all</button></p>';
    h += '</div></div><div class="stack side">' + sideHtml() + "</div></div>";
    return h;
  }

  // ----------------------------------------------------------------- values
  function valuesFlowHtml(league, snake) {
    return '<section class="card stack values-flow" aria-labelledby="v-flow-title">' +
      '<h2 id="v-flow-title">How we build ' + (snake ? "our values" : "auction prices") + '</h2><ol>' +
      '<li>Vegas season props + FantasyPros projections</li>' +
      '<li>Stats to fantasy points (your scoring, including ' + league.scoring.rec + ' points per reception)</li>' +
      '<li>Roster construction for ' + league.teams.length + ' teams, VORP and adjusted VORP</li>' +
      '<li>DDF Value (expected starts)</li><li>' + (snake ? "Ours: the same value in draft dollars, set before the draft" : "Our price (share of spendable auction dollars)") + '</li>' +
      '</ol><p class="small muted">When we have neither a fantasy projection nor enough Vegas props to build one, ' +
      'we use the market price if available. Those prices do not go through the projection-based calculation.</p></section>';
  }

  function valuesHtml() {
    var m = app.model, s = app.state, st = D.staleness(app.bundle, app.now), asOf = app.bundle.asOf || {};
    var nOver = Object.keys(s.overrides).length;
    var h = valuesFlowHtml(s.league, !!s.snake) + '<div class="status"><span class="tag" id="v-updated">Updated ' + esc(asOf.pullDate || "unknown") + "</span>";
    if (st.stale) h += '<span class="tag warn" id="v-stale" role="status">Stale: the last pull is more than ' + (st.limitHours > 48 ? "a week" : "a day") + " old</span>";
    if (asOf.projections) h += '<span class="tag">Projections ' + esc(asOf.projections) + "</span>";
    if (asOf.vegas) h += '<span class="tag">Vegas lines ' + esc(asOf.vegas) + "</span>";
    var counts = m.counts || {};
    h += '<span class="tag" id="v-counts">vegas ' + (counts.vegas || 0) + " · vegas+proj " + (counts["vegas+proj"] || 0) + " · proj " + (counts.proj || 0) + " · market " + (counts.market || 0) + "</span>";
    h += "</div>";
    h += '<div class="card stack"><div class="filters"><input type="search" id="vq" placeholder="Search player" aria-label="Search player" value="' + esc(app.vq) + '">';
    POSITIONS.slice(0, 5).forEach(function (ps) {
      h += '<button type="button" class="chip' + (app.vpos === ps ? " on" : "") + '" data-vpos="' + ps + '">' + (ps === "ALL" ? "All" : ps) + "</button>";
    });
    h += '<span class="small muted" id="v-overrides">' + nOver + " override" + (nOver === 1 ? "" : "s") + "</span>" +
      (nOver ? '<button type="button" data-act="reset-overrides">Reset all</button>' : "") + "</div>";
    var q = app.vq.trim().toLowerCase();
    var keys = m.order.filter(function (k) {
      if (["QB", "RB", "WR", "TE"].indexOf(m.pos[k]) === -1) return false;
      if (app.vpos !== "ALL" && m.pos[k] !== app.vpos) return false;
      if (q && player(k).name.toLowerCase().indexOf(q) === -1) return false;
      return m.values[k] != null || m.prices.market[k] != null || m.prices.platform[k] != null;
    });
    var total = keys.length;
    if (!app.vAll && !q) keys = keys.slice(0, 200);
    h += '<div class="tw"><table><thead><tr><th>#</th><th>Player</th><th class="r">Ours</th><th class="r">Market</th><th class="r">Platform</th><th class="r">Spread</th>' +
      '<th>Tier</th><th>Source</th><th>DDF Value (override)</th><th class="wide">Bye</th></tr></thead><tbody id="vrows">';
    if (q && !keys.length) h += '<tr><td colspan="10" class="muted">No players with values match this search</td></tr>';
    keys.forEach(function (k, i) {
      var p = player(k), ours = m.prices.ours[k], mkt = m.prices.market[k], plat = m.prices.platform[k];
      var spread = ours != null && mkt != null ? ours - mkt : null;
      var ovr = s.overrides[k] != null, sold = app.calc.derived.sold[k];
      var val = m.values[k];
      h += '<tr data-key="' + esc(k) + '"><td class="num muted">' + (i + 1) + '</td><td class="nm"><b>' + esc(p.name) + '</b>' + injuryFlagHtml(k) + ' <span class="pos">' + esc(m.pos[k]) + '</span> <span class="src">' + esc(p.team || "") +
        (!sold ? "" : s.snake ? " · " + (isKept(k) ? "kept " : "drafted ") + esc(snakePickOf(k)) + " by " + esc(teamLabel(sold[0])) : " · sold $" + sold[1]) + "</span></td>" +
        '<td class="r num" data-f="ours"><b>' + money1(ours) + '</b></td><td class="r num" data-f="market">' + money1(mkt) + '</td><td class="r num" data-f="platform">' + money1(plat) + "</td>" +
        '<td class="r num ' + (spread == null ? "" : spread >= 0.5 ? "up" : spread <= -0.5 ? "dn" : "") + '" data-f="spread">' + (spread == null ? "–" : (spread >= 0 ? "+" : "−") + Math.abs(spread).toFixed(1)) + "</td>" +
        "<td>" + (m.tiers[k] ? '<span class="tier">T' + m.tiers[k] + "</span>" : "") + '</td><td class="src" data-f="source">' + esc(m.prices.source[k] || "unpriced") +
          (m.tePremiumMissed && m.tePremiumMissed[k] ? ' <span class="small" data-te-premium="missed" title="No projected receptions, so this price is the market price without the TE premium">· TE premium not in this price</span>' : "") +
          (m.carryMissed && m.carryMissed[k] && m.noCarries.indexOf(m.pos[k]) === -1 ? ' <span class="small" data-carries="missed" title="No projected carries for him, so this price leaves points per carry out">· points per carry not in this price</span>' : "") + "</td>" +
        '<td><span class="stepper' + (ovr ? " ovr" : "") + '"><button type="button" data-ovr="-1" aria-label="Lower DDF Value">−</button>' +
        '<input data-ovr-input inputmode="decimal" aria-label="DDF Value for ' + esc(p.name) + '" value="' + (val == null ? "" : (Math.round(val * 10) / 10).toFixed(1)) + '">' +
        '<button type="button" data-ovr="1" aria-label="Raise DDF Value">+</button></span>' +
        (ovr ? ' <button type="button" data-ovr-reset aria-label="Reset override">Reset</button>' : "") + "</td>" +
        '<td class="wide num muted">' + (p.bye || "") + "</td></tr>";
    });
    h += "</tbody></table></div>";
    if (keys.length < total) h += '<p class="small muted">Showing the top ' + keys.length + " of " + total + '. <button type="button" data-act="v-all">Show all</button></p>';
    h += '<div class="grid2"><p class="note"><b>How to read it.</b> Spread is ours minus market, in this league\'s dollars before any ' + (s.snake ? "pick" : "sale") + '. Source says where our price came from: Vegas season props, props with the projection filling the gaps, the projection alone, or the market. An override replaces the player\'s DDF Value, as on the trade tools; a green border marks it and every other price re-splits the same money.</p>' +
      '<p class="note">Market is the FantasyPros consensus rank (' + esc(m.formats ? m.formats.ecr : "") + ") on ESPN's dollar curve. Platform is ESPN's published auction value (" + esc(m.formats ? m.formats.espn : "") +
      "), adjusted for this league. " + (s.league.platform === "espn" || s.league.platform === "manual" ? "" : "This league is on " + esc(s.league.platform) + ": its own draft-room values are not loaded yet, so ESPN's stand in.") + "</p></div></div>";
    return h;
  }

  // ----------------------------------------------------------------- roster
  // A snake draft's My roster; the auction's is in draft-rosters.js.
  function rosterHtml() {
    var s = app.state, me = app.calc.derived.teams[s.me], sum = C.rosterSummary(s, app.model, app.calc.derived);
    var h = '<div class="status"><span class="tag">' + esc(me.name) + "</span>";
    h += '<span class="tag" id="r-picks">' + me.roster.length + " player" + (me.roster.length === 1 ? "" : "s") + " drafted</span></div>";
    h += '<div class="grid2"><div class="card"><h3>Starters and bench</h3><div id="r-slots">';
    sum.slots.forEach(function (x) {
      if (!x.key) h += '<div class="slot open" data-slot="' + x.slot + '"><span class="pos">' + x.slot + "</span><span>Open</span><span></span><span></span></div>";
      else {
        h += '<div class="slot" data-slot="' + x.slot + '" data-key="' + esc(x.key) + '"><span class="pos">' + (x.slot === "OVER" ? "NO SLOT" : x.slot) + "</span><span>" + esc(x.name) +
          ' <span class="muted small">' + esc(x.pos) + (x.bye ? " · bye " + x.bye : "") + '</span></span><span class="num muted small">' + (x.value == null ? "" : "DDF " + x.value.toFixed(1) + "\u202FDD") +
          '</span><span class="num">' + esc(snakePickOf(x.key)) + "</span></div>";
      }
    });
    h += "</div></div><div class=\"stack\">";
    h += '<div class="card"><h3>Open starters</h3><div id="r-open">';
    if (!sum.openStarters.length) h += '<p class="small">Every starting slot is filled.</p>';
    else h += '<div class="row">' + sum.openStarters.map(function (o) { return '<span class="chip">' + o.count + " " + o.slot + "</span>"; }).join("") + "</div>";
    h += "</div></div>";
    h += '<div class="card"><h3>Bye collisions</h3><div id="r-byes">';
    if (!sum.byeCollisions.length) h += '<p class="small">No week has two of my starters on bye.</p>';
    else sum.byeCollisions.forEach(function (c) {
      h += '<p class="warn" style="margin-bottom:6px" data-week="' + c.week + '">Week ' + c.week + ": " + c.players.length + " starters out (" + esc(c.players.join(", ")) + ").</p>";
    });
    h += "</div></div>";
    var share = sum.starterShare;
    h += '<div class="card"><h3>Starter value vs roster value</h3><div class="kpis">' +
      '<div class="kpi"><span>DDF Value, starters</span><b class="big" id="r-starter-value">' + sum.starterValue.toFixed(1) + '<small style="font-size:0.55em;opacity:0.72">\u202FDD</small></b></div>' +
      '<div class="kpi"><span>DDF Value, roster</span><b class="big" id="r-roster-value">' + sum.rosterValue.toFixed(1) + '<small style="font-size:0.55em;opacity:0.72">\u202FDD</small></b></div>' +
      '<div class="kpi"><span>Share that starts</span><b class="big" id="r-share">' + (share == null ? "–" : Math.round(share * 100) + "%") + "</b></div></div>" +
      '<p class="small muted" style="margin-top:8px">Value on the bench cannot be started every week.</p></div>';
    h += "</div></div>";
    return h;
  }

  // ------------------------------------------------------------------ setup
  function settingSourceTag(league, key) {
    var source = league.provenance && league.provenance[key];
    var tag = ["imported", "assumed", "default", "edited"].indexOf(source) < 0 ? ""
      : ' <span class="small muted" data-setting-source="' + source + '">(' + source + ')</span>';
    return tag + notInValuesTag(league, key);
  }

  // A setting that is set but that no value on screen has in it: one of
  // NOT_IN_VALUES, or TE premium or points per carry when the values are fixed
  // or were built without it (the build marks each applied with its own list).
  function notInValuesTag(league, key) {
    var k = key.replace("scoring.", ""), m = app.model, built = m && !app.fixedModel, text = "";
    if (key === k || !league.scoring[k]) return "";
    if (C.NOT_IN_VALUES.indexOf(k) !== -1) text = "not in our values yet";
    else if (k === C.TE_PREMIUM_KEY && !(built && m.tePremiumMissed)) text = "not in values yet";
    else if (k === C.EXTRA_SCORING[0] && !(built && m.carryMissed && m.noCarries.length < 4)) text = "not in our values yet";
    return text && ' <span class="small" style="color:var(--attention-text);font-weight:600" data-setting-source="not-in-values">(' + text + ")</span>";
  }

  // The settings card's fields, in Jeremy's approved groups (JEG-2305, mockup 17).
  // A yards field shows yards per point; the league keeps points per yard.
  var SLOT_FIELDS = [["QB", "QB"], ["RB", "RB"], ["WR", "WR"], ["TE", "TE"], ["FLEX", "Flex: RB, WR, TE"], ["SUPERFLEX", "Superflex"],
    ["RBWR", "Flex: RB, WR"], ["WRTE", "Flex: WR, TE"], ["K", "K"], ["DST", "DST"], ["BN", "Bench"], ["IR", "IR"]];
  var SCORING_GROUPS = [
    ["Passing points", [["pass_yds", "Yards per point"], ["pass_tds", "Touchdown"], ["ints", "Interception"], ["pass_fd", "First down"], ["pass_300", "300-yard game"]]],
    ["Rushing points", [["rush_yds", "Yards per point"], ["rush_tds", "Touchdown"], ["rush_att", "Carry"], ["rush_fd", "First down"], ["rush_100", "100-yard game"]]],
    ["Receiving points", [["rec", "Catch"], ["bonus_rec_te", "Extra per TE catch"], ["rec_yds", "Yards per point"], ["rec_tds", "Touchdown"], ["rec_fd", "First down"], ["rec_100", "100-yard game"]]],
    ["Other points", [["fum_lost", "Fumble lost"], ["two_pt", "2-point play"]]]
  ];
  // Points per yard <-> yards per point; 0 (yards don't score) is 0 both ways.
  function perPoint(n) { return n ? Number((1 / n).toPrecision(6)) : 0; }

  function settingsFieldsHtml(lg) {
    var field = function (label, key, attrs, value) {
      return "<label><span>" + label + settingSourceTag(lg, key) + "</span><input " + attrs + ' value="' + value + '"></label>';
    };
    var h = '<h3>Starting spots</h3><div class="form">' + SLOT_FIELDS.map(function (f) {
      return field(f[1], "slot." + f[0], 'type="number" min="0" max="30" id="set-' + f[0] + '" data-slot="' + f[0] + '"', lg.slots[f[0]] || 0);
    }).join("") + "</div>" + (lg.slots.IR ? '<p class="small muted" id="ir-note">IR spots are filled after the draft. They never count as spots to draft.</p>' : "");
    SCORING_GROUPS.forEach(function (g) {
      h += "<h3>" + g[0] + '</h3><div class="form">' + g[1].map(function (f) {
        var yards = f[1] === "Yards per point", n = lg.scoring[f[0]] || 0, most = C.SCORING_KEYS.indexOf(f[0]) !== -1 ? 0 : f[0] === C.TE_PREMIUM_KEY ? 10 : C.extraLimit(f[0]);
        return field(f[1], "scoring." + f[0], 'type="number" step="any" id="set-' + f[0] + '" ' + (most ? 'min="-' + most + '" max="' + most + '" ' : "") +
          (yards ? "data-yards" : "data-score") + '="' + f[0] + '"', yards ? perPoint(n) : n);
      }).join("") + "</div>";
      if (g[0] === "Rushing points") h += carryNoteHtml(lg);
    });
    return h;
  }
  // Whose carries nobody projects, when the league scores them.
  function carryNoteHtml(lg) {
    var none = !app.fixedModel && app.model && app.model.noCarries;
    if (!none || !none.length || !lg.scoring[C.EXTRA_SCORING[0]]) return "";
    var names = { QB: "quarterbacks", RB: "running backs", WR: "wide receivers", TE: "tight ends" };
    return '<p class="warn" id="carry-note">' + (none.length === 4 ? "Our projections don\u2019t list carries yet, so points per carry changes no value."
      : "Our projections have no carries for " + none.map(function (ps) { return names[ps]; }).join(" or ") + ", so their values leave points per carry out.") + "</p>";
  }

  function setupHtml() {
    var s = app.state, lg = s.league, su = app.setup, teams = app.calc.derived.teams, snake = isSnakeDraft();
    var h = Le.html() + '<div class="grid2 g-wide"><div class="stack">' + snakeSetupHtml();
    h += '<div class="card stack"><h2>1. Your league</h2><p class="small muted">Paste a league link or ID from Sleeper or ESPN and the tool reads teams, ' + (snake ? "" : "budgets, ") + 'roster slots and scoring. Nothing is sent anywhere but the platform\'s own public address. It never asks for a password, cookie or token.</p>' +
      '<div class="row"><input type="text" id="league-ref" placeholder="League link or ID" aria-label="League link or ID" style="flex:1 1 220px" value="' + esc(su.ref) + '">' +
      '<button type="button" class="primary" data-act="fetch-league">Get league</button></div>';
    if (su.msg) h += '<p class="' + (su.ok ? "note" : "warn") + '" id="league-msg" role="status">' + esc(su.msg) + "</p>";
    if (su.url) {
      h += '<p class="small" id="paste-steps">Open <a href="' + esc(su.url) + '" target="_blank" rel="noopener" id="settings-link">your league\'s settings page</a>, select all, copy, and paste it here.</p>';
    } else h += '<p class="small muted">Yahoo, or a private league: open the league\'s settings page, select all, copy, and paste it here.</p>';
    h += '<div class="pastes"><div><label for="league-paste">Settings page</label><textarea id="league-paste" aria-label="League settings page text" placeholder="Paste the league settings page here">' + esc(su.paste) + "</textarea>" +
      '<button type="button" data-act="read-paste">Read settings</button></div>' + teamsPasteHtml() + "</div>" + teamsReadHtml();
    if (su.read) {
      h += '<div id="paste-read"><p class="small"><b>What we read</b> (' + esc(su.read.platform || "unknown site") + ")</p><div class=\"row\">" +
        su.read.found.map(function (f) { return '<span class="chip on">' + esc(f) + "</span>"; }).join("") + "</div>" +
        (su.read.missing.length ? '<p class="warn" style="margin-top:8px">Not found, left at the default: ' + esc(su.read.missing.join(", ")) + ". Check them below.</p>" : "") +
        (su.read.unread && su.read.unread.length ? '<p class="warn" style="margin-top:8px">Read but not applied: ' + esc(su.read.unread.slice(0, 6).join("; ")) + ".</p>" : "") + "</div>";
    }
    h += "</div>";

    h += '<div class="card stack" id="settings"><h2>2. Settings</h2><h3>League</h3><div class="form">' +
      '<label><span>League name' + settingSourceTag(lg, "name") + '</span><input type="text" data-lg="name" value="' + esc(lg.name) + '"></label>' +
      '<label><span>Teams' + settingSourceTag(lg, "teams") + '</span><input type="number" min="2" max="32" data-lg="teamCount" value="' + lg.teams.length + '"></label>' +
      (snake ? "" : '<label><span>Budget' + settingSourceTag(lg, "budget") + '</span><input type="number" min="1" data-lg="budget" value="' + lg.budget + '"></label>' +
      '<label><span>Smallest bid' + settingSourceTag(lg, "minBid") + '</span><input type="number" min="1" data-lg="minBid" value="' + lg.minBid + '"></label>') +
      '<label>My team<select data-lg="me">' + lg.teams.map(function (_t, i) { return '<option value="' + i + '"' + (i === s.me ? " selected" : "") + ">" + esc(C.teamLabel(lg, i)) + "</option>"; }).join("") + "</select></label></div>" +
      settingsFieldsHtml(lg) +
      (lg.notes.length ? '<p class="warn" id="league-notes">Not applied to values: ' + esc(lg.notes.join("; ")) + ".</p>" : "") + "</div>";
    h += "</div><div class=\"stack\">";

    var room = lg.teams.reduce(function (t, x) { return t + x.budget; }, 0);
    if (snake) h += snakeTeamsHtml();
    else {
    h += '<div class="card stack"><h2>3. Draft capital by team</h2>' + teamsAsHtml() + '<div class="tw"><table><thead><tr><th>Team</th><th class="r">Budget</th><th class="r">Spent</th><th class="r">Open</th><th class="r">Max bid</th></tr></thead><tbody id="team-rows">';
    teams.forEach(function (t, i) {
      var open = C.SLOT_KEYS.reduce(function (n, k) { return n + t.open[k]; }, 0);
      h += '<tr data-team="' + i + '"><td>' + teamInputsHtml(i) + "</td>" +
        '<td class="r"><span class="stepper' + (t.budget !== lg.budget ? " ovr" : "") + '"><button type="button" id="tb-dn-' + i + '" data-budget="-1" aria-label="Budget down">−</button>' +
        '<input id="tb-in-' + i + '" data-budget-input inputmode="numeric" aria-label="Budget for ' + esc(t.name) + '" value="' + t.budget + '"><button type="button" id="tb-up-' + i + '" data-budget="1" aria-label="Budget up">+</button></span></td>' +
        '<td class="r num">$' + t.spent + '</td><td class="r num">' + open + '</td><td class="r num">$' + Math.max(0, app.calc.board.maxBids[i]) + "</td></tr>";
    });
    h += '</tbody></table></div><p class="small muted">A green border marks a budget changed from the league default (traded draft dollars, for example).</p>' +
      '<div class="kpis"><div class="kpi"><span>Room total</span><b class="big" id="room-total">$' + room + '</b></div><div class="kpi"><span>Roster spots</span><b class="big">' +
      lg.teams.length * C.SLOT_KEYS.reduce(function (t, k) { return t + (lg.slots[k] || 0); }, 0) + "</b></div></div></div>";
    }

    h += Ke.html();
    h += '<div class="card stack"><h2>4. Save and reopen</h2><p class="small muted">The whole draft is in the link: league, ' + (snake ? "draft order, every pick" : "budgets, every sale") + ' and every override. Copy it any time; opening it restores this exact state. ' + (Le.signedIn() ? "Leagues you save are also in your account." : "Nothing is stored on a server.") + '</p>' +
      '<div class="row"><button type="button" class="primary" data-act="copy-link">Copy link</button><button type="button" data-act="reset-draft">Clear all ' + (snake ? "picks" : "sales") + '</button></div>' +
      '<div class="row"><input type="text" id="open-link" placeholder="Paste a saved link" aria-label="Paste a saved link" style="flex:1 1 220px" value="' + esc(su.link) + '"><button type="button" data-act="open-link">Open</button></div>' +
      (su.linkMsg ? '<p class="' + (su.linkOk ? "note" : "warn") + '" id="link-msg" role="status">' + esc(su.linkMsg) + "</p>" : "") +
      (su.linkShown ? '<input type="text" readonly id="link-shown" aria-label="Saved link" value="' + esc(su.linkShown) + '">' : "") + "</div>";

    // Section 5: analyst target/fade
    var analystStatus = "";
    if (typeof A !== "undefined" && A && s.analystRanksPaste) {
      var ap = A.parsePaste(s.analystRanksPaste, app.model.players);
      var nT = Object.keys(app.analystSignals).filter(function (k) { return app.analystSignals[k] === "target" && !s.manualTargets[k]; }).length;
      var nF = Object.keys(app.analystSignals).filter(function (k) { return app.analystSignals[k] === "fade" && !s.manualFades[k]; }).length;
      analystStatus = '<p class="note small" id="analyst-status">' +
        ap.n + ' line' + (ap.n === 1 ? '' : 's') + ' read · ' + Object.keys(ap.ranks).length + ' matched · ' +
        (ap.unmatched.length ? ap.unmatched.length + ' unmatched · ' : '') +
        nT + ' target' + (nT === 1 ? '' : 's') + ', ' + nF + ' fade' + (nF === 1 ? '' : 's') + '</p>';
    }
    var tKeys = Object.keys(s.manualTargets || {});
    var fKeys = Object.keys(s.manualFades || {});
    h += '<div class="card stack"><h2>5. Analyst target/fade</h2>' +
      '<p class="small muted">Paste any analyst\'s rankings as a numbered list. Where our rank is 20+ spots higher, they\'re a target; 20+ spots lower, a fade. Shown as ▲T / ▼F on the board.</p>' +
      '<textarea id="analyst-paste" aria-label="Analyst rankings" placeholder="Paste an analyst\'s rankings here (numbered list, one player per line)">' + esc(s.analystRanksPaste || "") + "</textarea>" +
      analystStatus +
      (s.analystRanksPaste ? '<div class="row"><button type="button" data-act="analyst-clear">Clear</button></div>' : "") +
      '<h3 style="margin-top:10px">Manual targets</h3>' +
      (tKeys.length ? '<div class="row" style="flex-wrap:wrap;gap:4px;margin-bottom:6px">' + tKeys.map(function (k) {
        var nm = (app.model.players[k] && app.model.players[k].name) || k;
        return '<span class="chip on" style="background:var(--selected)">' + esc(nm) +
          ' <button type="button" data-act="rm-target" data-key="' + esc(k) + '" style="border:0;background:transparent;padding:0 0 0 4px;min-height:0;cursor:pointer;font-size:14px" aria-label="Remove target">×</button></span>';
      }).join("") + "</div>" : '<p class="small muted">None added.</p>') +
      '<div class="row"><input type="text" id="add-target-input" placeholder="Player name" aria-label="Player to target" style="flex:1 1 160px"><button type="button" data-act="add-target">Add target</button></div>' +
      '<h3 style="margin-top:10px">Manual fades</h3>' +
      (fKeys.length ? '<div class="row" style="flex-wrap:wrap;gap:4px;margin-bottom:6px">' + fKeys.map(function (k) {
        var nm = (app.model.players[k] && app.model.players[k].name) || k;
        return '<span class="chip" style="background:var(--attention);border-color:var(--attention-text)">' + esc(nm) +
          ' <button type="button" data-act="rm-fade" data-key="' + esc(k) + '" style="border:0;background:transparent;padding:0 0 0 4px;min-height:0;cursor:pointer;font-size:14px" aria-label="Remove fade">×</button></span>';
      }).join("") + "</div>" : '<p class="small muted">None added.</p>') +
      '<div class="row"><input type="text" id="add-fade-input" placeholder="Player name" aria-label="Player to fade" style="flex:1 1 160px"><button type="button" data-act="add-fade">Add fade</button></div>' +
      "</div>";

    if (!snake) h += tendHtml(); // league history compares past auction prices
    h += "</div></div>";
    return h;
  }

  // ------------------------------------------------------- teams (JEG-2305)
  // app.setup.teams: {text, error, read: {before, after, note}}, for this visit only.
  function teamsPasteHtml() {
    var tp = app.setup.teams || {};
    return '<div><label for="teams-paste">Teams or managers page</label><textarea id="teams-paste" placeholder="Paste the page that lists every team and its manager">' + esc(tp.text) + "</textarea>" +
      '<button type="button" id="teams-read" data-act="read-teams">Read teams</button></div>';
  }
  function namesOf(teams) { return teams.map(function (t) { return t.manager ? { name: t.name, manager: t.manager } : { name: t.name }; }); }
  // What was read stays up, with its Undo, until a name changes some other way.
  function teamsReadHtml() {
    var tp = app.setup.teams || {}, lg = app.state.league;
    if (tp.error) return '<p class="warn" id="teams-msg" role="status">' + esc(tp.error) + "</p>";
    if (tp.ask) return '<div class="note" id="teams-msg"><p role="status">That page has ' + tp.ask + " names, and this league has " + lg.teams.length + ' teams. Is every second line a manager?</p><div class="row">' +
      '<button type="button" id="teams-ask-tm" data-act="teams-tm">Yes, team first</button><button type="button" id="teams-ask-mt" data-act="teams-mt">Yes, manager first</button><button type="button" id="teams-ask-no" data-act="teams-no">No</button></div></div>';
    if (!tp.read || JSON.stringify(namesOf(lg.teams)) !== tp.read.after) return tp.undone ? '<p class="note" id="teams-msg" role="status">The team names are back as they were.</p>' : "";
    return '<div class="note" id="teams-msg"><div class="row between"><span role="status">' + esc(tp.read.note) + '</span><button type="button" id="teams-undo" data-act="undo-teams">Undo</button></div><ol id="teams-got">' +
      lg.teams.map(function (t) { return "<li>" + esc(t.name) + (t.manager ? ' <span class="muted">' + esc(t.manager) + "</span>" : "") + "</li>"; }).join("") + "</ol></div>";
  }
  function teamsAsHtml() {
    var as = app.state.league.teamsAs || "t";
    return '<div class="form"><label>Show teams as<select id="teams-as">' + [["tm", "Team name \u2013 Manager"], ["mt", "Manager \u2013 Team name"], ["t", "Team name only"], ["m", "Manager only"]].map(function (o) {
      return '<option value="' + o[0] + '"' + (o[0] === as ? " selected" : "") + ">" + o[1] + "</option>";
    }).join("") + "</select></label></div>";
  }
  function teamInputsHtml(i) {
    var t = app.state.league.teams[i], n = "Team " + (i + 1);
    return '<div class="team-names"><input type="text" id="tn-' + i + '" data-team-name maxlength="40" aria-label="' + n + ' name" value="' + esc(t.name) + '">' +
      '<input type="text" id="tg-' + i + '" data-team-manager maxlength="40" aria-label="' + n + ' manager" placeholder="Manager" value="' + esc(t.manager) + '"></div>';
  }
  // pairs: the answer when the page could not show which lines are managers.
  function readTeams(pairs) {
    var DT = root.DraftTeams, tp = app.setup.teams = { text: $("teams-paste") ? $("teams-paste").value : "" }, lg = app.state.league, snake = isSnakeDraft();
    var got = DT.read(tp.text, lg.teams.length, { rows: pasteRows(), known: lg.teams, pairs: pairs });
    if (got.ask) { tp.ask = got.ask; return render(); }
    if (got.error) { tp.error = got.error + " Nothing changed."; return render(); }
    var has = lg.teams.map(function (_t, i) { return app.state.picks.some(function (p) { return p[1] === i; }); });
    // An order set for named teams belongs to those teams.
    var ordered = snake && app.state.snake.draftOrder.some(function (t, i) { return t !== i; });
    var put = DT.place(lg, lg.teams.map(function (t, i) { return has[i] || !snake && t.budget !== lg.budget || ordered && !DT.isPlaceholder(t.name); }), got.teams);
    if (put.stuck) {
      var who = put.stuck.map(teamLabel), some = who.length > 3 ? who.slice(0, 3).concat(plural(who.length - 3, "other")) : who;
      tp.error = (some.length > 1 ? some.slice(0, -1).join(", ") + " and " + some[some.length - 1] + " have" : some[0] + " has") + (put.stuck.every(function (i) { return has[i]; }) ? " players already" : snake ? " a place in the draft order" : " players or a changed budget already") +
        ", and it is not clear which team on that page " + (who.length > 1 ? "each one is" : "it is") + ". Nothing changed. Type " + (who.length > 1 ? "their names" : "its name") + " below, then read the page again.";
      return render();
    }
    var before = namesOf(lg.teams), managers = put.teams.filter(function (t) { return t.manager; }).length, n = lg.teams.length;
    setTeamNames(put.teams, !put.moved.length);
    tp.read = { before: before, after: JSON.stringify(namesOf(app.state.league.teams)), same: !put.moved.length,
      note: "Read " + n + " teams" + (managers === n ? " and their managers" : managers ? " and " + plural(managers, "manager") : "; the page has no managers") + "." +
        (put.moved.indexOf(app.state.me) !== -1 ? " Now choose My team in Settings" + (snake ? ", and check the draft order" : "") + "." : "") };
    tp.text = ""; // it can hold emails
    return commit();
  }
  function teamTyped() {
    app.state = C.normalizeState(app.state);
    if (app.setup.teams) app.setup.teams.error = app.setup.teams.undone = app.setup.teams.ask = null;
    Dr.shared.saveSoon();
  }
  function undoTeams() {
    var tp = app.setup.teams;
    if (!tp || !tp.read || tp.read.before.length !== app.state.league.teams.length) return;
    setTeamNames(tp.read.before, tp.read.same);
    app.setup.teams = { text: "", undone: true };
    return commit();
  }
  // same: they are the same teams, so an order that came with the league still fits.
  function setTeamNames(teams, same) {
    var fits = same && app.leagueDraft && app.leagueDraft.names === teamNames(app.state.league);
    app.state.league.teams.forEach(function (t, i) { t.name = teams[i].name; t.manager = teams[i].manager; });
    app.state = C.normalizeState(app.state);
    if (fits) app.leagueDraft.names = teamNames(app.state.league);
  }

  // ------------------------------------------------- tendencies (JEG-1838)
  // Setup section 5: past auctions pasted here set the room's starting heat
  // (draft-tendencies.js), which fades as this draft's sales come in. With
  // none loaded nothing here draws and the board is unchanged.
  function signedPct(f) { return f == null ? "–" : (f >= 1 ? "+" : "−") + Math.round(Math.abs(f - 1) * 100) + "%"; }
  function tendHeat() {
    if (!T || !app.state.tend || !app.state.tend.length) return null;
    return T.heat(app.state, app.model, C);
  }
  // The board's players in the shape the auction paste matches against.
  function tendPlayers() {
    var src = app.bundle && app.bundle.players && app.bundle.players.length ? app.bundle.players
      : Object.keys(app.model.players).map(function (k) { return app.model.players[k]; });
    return src.filter(function (p) { return p && p.key != null; })
      .map(function (p) { return { player_key: p.key, name: p.name, pos: p.pos === "DST" ? "DEF" : p.pos, team: p.team || "" }; });
  }
  function tendRead() {
    var text = app.tend.paste;
    if (!String(text || "").trim()) { app.tend.read = { ok: false, msg: "Paste a past auction's results page first." }; return render(); }
    if ((app.state.tend || []).length >= T.MAX_DRAFTS) { app.tend.read = { ok: false, msg: "Up to " + T.MAX_DRAFTS + " past auctions. Remove one first." }; return render(); }
    var label = app.tend.label.trim() || "Past auction " + ((app.state.tend || []).length + 1);
    var r = T.readPast(text, tendPlayers(), { budget: app.state.league.budget, label: label });
    var c = r.counts;
    var summary = "Read " + r.used + " sales (QB " + c.QB + ", RB " + c.RB + ", WR " + c.WR + ", TE " + c.TE + ")" +
      ". Left out: " + r.kdef + " K/DEF." +
      (r.keepers ? " " + r.keepers + " keeper" + (r.keepers === 1 ? "" : "s") + ": prices not compared, costs taken off the money left." : " No keepers.") +
      (r.unreadUsed ? " " + r.unreadUsed + " not on our player list counted by the position on the line." : "") +
      (r.draft.budget !== app.state.league.budget ? " Past budget $" + Math.round(r.draft.budget) + ", put on this league's $" + app.state.league.budget + "." : "");
    if (!r.ok) {
      app.tend.read = { ok: false, msg: (r.used ? summary + " " : "") + "Not loaded: " + (r.errors.length ? r.errors.length + " line" + (r.errors.length === 1 ? "" : "s") + " could not be read." : "no sales found."),
        errors: r.errors.slice(0, 6).map(function (e) { return (e.lineNo ? "line " + e.lineNo + ": " : "") + e.reason + (e.text ? " (" + e.text + ")" : ""); }) };
      return render();
    }
    app.state.tend = (app.state.tend || []).concat([r.draft]);
    app.tend.paste = ""; app.tend.label = "";
    app.tend.read = { ok: true, msg: label + ": " + summary };
    return commit("League history loaded: " + label + ".");
  }
  function tendDrop(i) {
    var list = (app.state.tend || []).slice();
    if (!list[i]) return;
    var label = list[i].label;
    list.splice(i, 1);
    if (list.length) app.state.tend = list; else delete app.state.tend;
    app.tend.read = null;
    return commit("Removed " + label + " from league history.");
  }
  function tendHtml() {
    var td = app.tend || { paste: "", label: "", read: null };
    var h = '<div class="card stack" id="tend-card"><h2>6. League tendencies</h2><p class="small muted">Paste a past auction\'s results page from this league (Yahoo, ESPN or Sleeper: select all, copy, paste). ' +
      "Each past price is compared with this season's market at the same position rank, so a past year needs no market of its own. K/DEF sales are left out. " +
      "A keeper's price is not compared, but he holds his market rank and his cost comes off the money the room had left. For a kept K or DEF only the cost counts. " +
      "The result is the room's starting heat by position and rank band. It fades as this draft's own sales come in (weight n / (n + 3) for n sales at the position). Optional: with none loaded the board is unchanged.</p>" +
      '<div class="row"><input type="text" id="tend-label" placeholder="Label, e.g. 2025 auction" aria-label="Past auction label" maxlength="40" style="flex:1 1 200px" value="' + esc(td.label) + '"></div>' +
      '<textarea id="tend-paste" aria-label="Past auction results page text" placeholder="Paste a past auction results page here">' + esc(td.paste) + "</textarea>" +
      '<div class="row"><button type="button" data-act="tend-read">Read past auction</button></div>';
    var rd = td.read;
    if (rd) {
      h += '<p class="' + (rd.ok ? "note" : "warn") + '" id="tend-msg" role="status">' + esc(rd.msg) + "</p>";
      if (rd.errors && rd.errors.length) h += '<ul class="small warn" id="tend-errors">' + rd.errors.map(function (e) { return "<li>" + esc(e) + "</li>"; }).join("") + "</ul>";
    }
    var hx = app.heat;
    if (!hx) {
      if (app.state.tend && app.state.tend.length) h += '<p class="small muted" id="tend-nomarket">No market prices in this season\'s data, so league history cannot be compared yet.</p>';
      return h + "</div>";
    }
    h += '<div class="row" id="tend-drafts">' + hx.drafts.map(function (d, i) {
      var n = T.SKILL.reduce(function (t, p) { return t + d[p].length; }, 0);
      return '<span class="chip on">' + esc(d.label) + " · " + n + ' sales <button type="button" data-tend-drop="' + i + '" aria-label="Remove ' + esc(d.label) + '">×</button></span>';
    }).join("") + "</div>";
    var ps = hx.posShare;
    if (ps) {
      h += '<div class="tw"><table id="tend-share"><thead><tr><th>Position</th><th class="r">Room</th><th class="r">Market</th><th class="r">Gap (pp)</th></tr></thead><tbody>';
      T.SKILL.forEach(function (pos) {
        var pv = ps.pos[pos];
        var room = pv && pv.room != null ? Math.round(pv.room * 100) : null;
        var mkt = pv && pv.market != null ? Math.round(pv.market * 100) : null;
        var gap = room != null && mkt != null ? room - mkt : null;
        var perStr = ps.per.length > 1 ? ' <span class="small muted">' + ps.per.map(function (e) {
          var v = e.pos[pos]; return esc(e.label) + " " + (v != null ? Math.round(v * 100) + "%" : "–");
        }).join(" · ") + "</span>" : "";
        h += "<tr><td>" + pos + perStr + '</td><td class="r num">' + (room != null ? room + "%" : "–") +
          '</td><td class="r num">' + (mkt != null ? mkt + "%" : "–") +
          '</td><td class="r num">' + (gap != null ? (gap > 0 ? "+" : gap < 0 ? "\u2212" : "") + Math.abs(gap) : "–") + "</td></tr>";
      });
      h += "</tbody></table></div>" +
        '<p class="small muted">Share of the money spent on QB, RB, WR and TE, at the ranks compared below.</p>';
    }
    h += '<div class="tw"><table id="tend-table"><thead><tr><th>Position and rank</th><th class="r">Paid vs market</th><th class="r">Past sales</th>' +
      '<th class="r">Prior</th><th class="r">This draft</th><th class="r">Heat now</th><th class="r">From history</th></tr></thead><tbody>';
    T.SKILL.forEach(function (pos) {
      var bp = hx.byPos(pos);
      bp.bands.forEach(function (b) {
        if (!b.n) return;
        var per = hx.drafts.length > 1 ? ' <span class="small muted">' + b.per.map(function (e) { return esc(e.label) + " " + signedPct(e.raw); }).join(" · ") + "</span>" : "";
        h += '<tr data-tend="' + pos + " " + b.label + '"><td>' + pos + " " + b.label + per + '</td><td class="r num ' + (b.raw > 1 + T.LINE_MIN_GAP ? "dn" : b.raw < 1 - T.LINE_MIN_GAP ? "up" : "") + '">' + signedPct(b.raw) +
          '</td><td class="r num">' + b.n + '</td><td class="r num">' + signedPct(b.factor) + '</td><td class="r num">' +
          (bp.n ? signedPct(bp.liveRatio) + " (" + bp.n + ")" : "–") + '</td><td class="r num"><b>×' + b.heat.toFixed(2) + '</b></td><td class="r num">' + Math.round((1 - bp.weight) * 100) + "%</td></tr>";
      });
    });
    h += "</tbody></table></div>" +
      '<p class="small muted">Paid vs market: what this league paid against this season\'s market at the same position rank. Prior: the same, shrunk toward market while past sales are few (n / (n + 4)). ' +
      "This draft: what this room has paid against the opponent model's expected price so far, and how many sales (keepers are not counted). Heat now: the multiplier on the room's expected price for that band (within a band, a player's tier can move it further). " +
      "From history: the share of the heat still coming from past auctions. The board card's league-history note disappears once the draft settles (" + T.SETTLED_TOTAL + " sales, or " + T.SETTLED_AT_POS + " at a position). " +
      "Heat changes only the room's expected price; our prices, Bid to and Push to do not use it.</p>";
    return h + "</div>";
  }
  // The board card's league-history note for one player, until the draft settles.
  function tendLineHtml(key) {
    if (!app.heat || !key) return "";
    var a = app.heat.at(key);
    if (!a || !a.line) return "";
    var es = C.engineState(app.state, app.model, app.calc.derived);
    var withH = E().opponentModel(es, key, { tendency: T.hookFor(app.heat, key) }).clearing;
    var without = E().opponentModel(es, key, {}).clearing;
    var nd = app.heat.drafts.length;
    return '<p class="small note" id="tend-line">League history (' + nd + " draft" + (nd > 1 ? "s" : "") + "): " + esc(a.label) + " went <b>" +
      Math.round(Math.abs(a.priorRaw - 1) * 100) + "% " + (a.priorRaw > 1 ? "over" : "under") + "</b> market. Room heat ×" + a.heat.toFixed(2) + ", " +
      Math.round(a.fromPrior * 100) + "% from league history" + (withH != null && without != null ? "; the room is expected to pay about " + money(withH) + " (" + money(without) + " without history)" : "") +
      ". Shown until this draft sets its own pattern.</p>";
  }
  function E() { return root.DraftEngine; }

  // -------------------------------------- injury flag (JEG-1675, Part 2)
  // On by default since JEG-2342 (2026-12-30). ?beta=none turns it off.
  // Display only; never touches prices, state or engine.

  // Returns the pricing date (YYYY-MM-DD) for a player's ours source.
  // Source order mirrors the engine: Vegas > projections > market.
  // Manual overrides adjust the DDF Value but not the data source, so the
  // same date applies. Pasted analyst signals affect target/fade, not ours
  // price, so the same date applies. Returns null when the source is unknown
  // or the player is unpriced (no flag will show).
  function pricingDateFor(key) {
    var src = app.model && app.model.prices && app.model.prices.source && app.model.prices.source[key];
    var asOf = (app.bundle && app.bundle.asOf) || {};
    if (src === "vegas") return asOf.vegas || null;
    // Two inputs price him: the older one decides, as in D.staleness().
    if (src === "vegas+proj") return asOf.vegas && asOf.projections ? (asOf.vegas < asOf.projections ? asOf.vegas : asOf.projections) : null;
    if (src === "proj") return asOf.projections || null;
    if (src === "market") return asOf.pullDate || null;
    return null;
  }

  // "YYYY-MM-DD" -> "Dec 28". Read and shown as UTC, so every reader sees the
  // stored day whatever their own time zone.
  function fmtMonthDay(iso) {
    if (!iso || typeof iso !== "string") return "";
    var d = new Date(iso + "T12:00:00Z");
    if (isNaN(d.getTime())) return "";
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
  }

  // News posts for the player on the card (draft-posts.js, JEG-2285).
  function postsHtml() { return Po && app.sel && !(isSnakeDraft() && app.snakeCalc && (app.snakeCalc.done || app.snakeCalc.clash !== -1)) ? Po.html(app.sel) : ""; }
  function newsOn() { return !!(app.flags && app.flags.isOn("news") && root.DraftNews); }

  // Loads the injury history once, the first time the page is drawn with the
  // news flag on: at start, or when a saved link turns it on. A failed or slow
  // load leaves the board working with no flags and no uncaught error.
  // On arrival it fills the places injuryFlagHtml() held open instead of
  // redrawing, so typed text, focus and scroll stay as they are.
  function loadInjuries() {
    if (app.injuryAsked || !newsOn()) return;
    app.injuryAsked = true;
    root.DraftNews.loadInjuryStatus().then(function (map) {
      app.injuryStatus = map;
      Array.prototype.forEach.call(doc.querySelectorAll("[data-inj]"), function (el) {
        el.outerHTML = injuryFlagHtml(el.getAttribute("data-inj"));
      });
    }).catch(function (err) {
      if (root.console) root.console.warn("[draft-news] injury load failed:", err);
    });
  }

  // Returns the HTML fragment for the injury flag (or "" when nothing to show).
  // Only "changed" results show; "unknown" and "unchanged" return "".
  // Keys that are not pure integers (fp:xxx, espn:xxx) can't match the injury
  // DB (bigint player_key) and also return "".
  function injuryFlagHtml(key) {
    if (!newsOn()) return "";
    var numKey = Number(key);
    if (!isFinite(numKey) || String(numKey) !== String(key)) return "";
    if (!app.injuryStatus) return '<span data-inj="' + numKey + '"></span>'; // filled by loadInjuries()
    var entry = app.injuryStatus.get(numKey);
    var rows = entry ? entry.rows : null;
    var pd = pricingDateFor(key);
    var chk = root.DraftNews.checkInjuryChange(rows, pd);
    if (chk.result !== "changed") return "";
    // A cleared status names the old one: most players who come back were
    // Questionable or Out, not on IR.
    var label = (chk.after === null ? "No longer " + chk.before : chk.after) + " since " + fmtMonthDay(chk.changeDate);
    return ' <span class="tag warn inj-flag">' + esc(label) + "</span>";
  }

  // -------------------------------------- nominations (JEG-1676, Phase 2)
  // Top three nomination suggestions, each labeled with its play
  // (draft-nominations.js). Only with ?beta=nominations.
  // A suggestion's second price, by the name the board gives that number: Bid to
  // on a player we want, Push to on one we don't. An endgame play opens at the
  // winning bid, and a player with no push price has none to show.
  function stopWords(x) {
    if (x.play === "endgame") return "";
    if (x.play === "uncontested") return " \u00b7 Bid to " + money(x.stopAt);
    return x.facts.pushFloor == null ? "" : " \u00b7 Push to " + money(x.facts.pushFloor);
  }
  function nominationsOn() { return !!(app.flags && app.flags.isOn("nominations") && N); }
  function nominations() {
    var es = C.engineState(app.state, app.model, app.calc.derived);
    var opts = { tiers: app.model.tiers };
    if (app.heat && T) opts.tendencyFor = function (k) { return T.hookFor(app.heat, k); };
    return N.suggest(es, opts);
  }
  function nominationsHtml() {
    if (!app.noms) return "";
    var r = app.noms;
    var iBtn3 = root.DraftCard.iBtn;
    var h = '<div class="card" id="nominations"><h3>Nominate next</h3>';
    if (!r.suggestions.length) return h + '<p class="small muted" id="nom-none">No play fits now.</p></div>';
    h += '<ol class="noms">';
    r.suggestions.forEach(function (x) {
      var up = x.key === app.sel, p = player(x.key);
      h += '<li data-play="' + x.play + '"><div><b>' + esc(p.name) + '</b>' + injuryFlagHtml(x.key) + ' <span class="pt">' + esc(x.pos + (p.team ? " " + p.team : "")) + "</span>" +
        '<div class="small muted">' + esc(x.reason) + "</div>" +
        '<div class="terms"><span class="play">' + esc(x.label) + "</span>" + iBtn3("nom-" + x.play) + " open " + money(x.open) + stopWords(x) + "</div></div>" +
        '<button type="button" class="up1" data-nom="' + esc(x.key) + '"' + (up ? ' aria-pressed="true"' : "") + ">" + (up ? "Up now" : "Nominate") + "</button></li>";
    });
    return h + "</ol></div>";
  }

  // ------------------------------------------------- opponents (JEG-1980, Phase 2)
  // Board flags (Bid, Uncontested, Drain, Scarcity) and room clearing price from
  // DraftEngine.opponentBoard, behind ?beta=opponents. With past auctions loaded,
  // tendencyFor wires in room heat per JEG-1940.
  function opponentsOn() { return !!(app.flags && app.flags.isOn("opponents")); }
  function opponentBoardData() {
    var es = C.engineState(app.state, app.model, app.calc.derived);
    var opts = { tiers: app.model.tiers };
    if (app.heat && T) opts.tendencyFor = function (k) { return T.hookFor(app.heat, k); };
    return E().opponentBoard(es, opts);
  }
  // Returns the flag badge markup for a single row (used in both the wide
  // desktop column and the compact phone line).
  function oppBadgeHtml(flags, words) {
    var f = flags || {};
    var out = "";
    if (f.bid)         out += '<span class="opp-bid"' + (words ? "" : ' role="img" aria-label="Bid"') + ' title="Bid: our price is at least $2 above the cost to win (best rival limit\u00a0+\u00a0$1)">'         + (words ? "Bid"         : "B") + "</span>";
    if (f.uncontested) out += '<span class="opp-unc"' + (words ? "" : ' role="img" aria-label="Uncontested"') + ' title="Uncontested: at most one rival with money who needs a starter at this position">'                     + (words ? "Uncontested" : "U") + "</span>";
    if (f.drain)       out += '<span class="opp-drn"' + (words ? "" : ' role="img" aria-label="Drain"') + ' title="Drain: two or more rivals who need a starter here look willing to outbid us">'                  + (words ? "Drain"       : "D") + "</span>";
    if (f.scarcity)    out += '<span class="opp-sca"' + (words ? "" : ' role="img" aria-label="Scarcity"') + ' title="Scarcity: rivals needing a starter at this position outnumber players left in the top remaining tier">' + (words ? "Scarcity"    : "S") + "</span>";
    return out;
  }
  // Returns the HTML cells for one row in the board table when the opponents
  // flag is on: a wide flags column (desktop) and a wide room-price column.
  // A cheap-room clearing price (walk-away >= clearing + $2, JEG-1957) is
  // marked with a title.
  function oppFlagCells(key) {
    var row = app.opp && app.opp[key];
    var f = row ? row.flags : {};
    var clearing = row && row.clearing != null ? money(row.clearing) : "";
    var priceHtml = (row && row.cheapRoom != null)
      ? '<span class="opp-cheap" title="Cheap room: our price exceeds this clearing price by $2 or more">' + clearing + "</span>"
      : clearing;
    return '<td class="wide opp-flags">' + oppBadgeHtml(f, true) + '</td>' +
           '<td class="wide r opp-room">' + priceHtml + '</td>';
  }
  // Returns the compact phone badge line (hidden on desktop via CSS).
  // Not aria-hidden: at <=700 px the wide column is display:none, so this is
  // the only source of flag info for screen readers on mobile.
  function oppPhoneBadges(key) {
    var row = app.opp && app.opp[key];
    var f = row ? row.flags : {};
    var inner = oppBadgeHtml(f, false);
    return inner ? '<span class="opp-phone-flags">' + inner + '</span>' : "";
  }

  // -------------------------------------------------- snake draft (JEG-1959)
  // A snake draft is a state with `snake` (draft-core.js). What the page may
  // do to it depends on the state alone; ?beta=snake only decides whether the
  // board draws. Pick n belongs to the n-th team in the pick order, so picks
  // are never moved to another team: a change that would do that asks first
  // and then clears them (docs/draft-tool/snake.md, "Rules").
  function snakeOn() { return !!(app.flags && app.flags.isOn("snake")); }
  function isSnakeDraft() { return !!(app.state && app.state.snake); }
  function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }

  // Which pick each player holds is DraftCore.snakeSeats: a keeper his team's
  // pick in his round, the others what is left, in order (JEG-2296).
  // Index (in seats.live) of the first recorded pick whose team is not the
  // order's, or -1. A keeper moves with his team, so he never clashes.
  function snakeClash(seats) {
    for (var i = 0; i < seats.live.length; i += 1) if (seats.live[i][1] !== seats.order[seats.open[i] - 1]) return i;
    return -1;
  }
  function keepers() { return app.state.picks.filter(C.isKeeper); }
  function keepersToo() { return isSnakeDraft() && keepers().length > 0; }
  function isKept(key) { return keepers().some(function (p) { return p[0] === key; }); }
  // "5 picks", "5 picks and 2 keepers", "2 keepers": what a change is about to clear.
  function recorded(word) {
    var kept = keepers().length, live = app.state.picks.length - kept;
    return (live || !kept ? plural(live, word) : "") + (live && kept ? " and " : "") + (kept ? plural(kept, "keeper") : "");
  }
  // Overall pick -> "round.pick", as in 2.03.
  function pickLabel(n) {
    var teams = app.state.league.teams.length, at = (n - 1) % teams + 1;
    return Math.ceil(n / teams) + "." + (at < 10 ? "0" : "") + at;
  }
  function snakePickOf(key) {
    var no = app.seats && app.seats.no[key];
    return no ? pickLabel(no) : "";
  }
  function snakeTeam(i) { return i === app.state.me ? "us" : teamLabel(i); }

  function snakeRank(key) {
    var fmt = app.model.formats && app.model.formats.ecr, e = (player(key).ecr || {})[fmt];
    return e && e.rank != null ? e.rank : null;
  }
  // The list: our pre-draft value, then market rank (kickers and defenses
  // have no value of ours). Neither moves during the draft.
  function snakeListOrder() {
    var ours = app.model.prices.ours, rank = {};
    app.model.order.forEach(function (k) { var r = snakeRank(k); rank[k] = r == null ? 1e9 : r; });
    return function (a, b) { return (ours[b] || 0) - (ours[a] || 0) || rank[a] - rank[b] || (a < b ? -1 : 1); };
  }

  // -> {order, teams, total, open: picks nobody was kept with, made: picks made
  // here, now, done, clash, rec: DraftSnake.recompute's result (null when a
  // recorded pick clashes with the order)}. The model runs on the order without
  // the kept picks; the pick numbers it returns are the real ones.
  function snakeRecompute() {
    var DS = root.DraftSnake, sn = app.state.snake, lg = app.state.league, derived = app.calc.derived;
    var n = lg.teams.length, seats = app.seats, made = seats.live.length, clash = snakeClash(seats), total = n * seats.rounds;
    var out = { order: seats.order, teams: n, total: total, open: seats.openTotal, made: made, now: seats.now, done: made >= seats.openTotal, clash: clash, rec: null };
    if (clash !== -1) return out;
    var numbers = seats.open.slice(0, seats.openTotal);
    out.rec = DS.recompute({
      order: seats.kept.length ? numbers.map(function (no) { return seats.order[no - 1]; })
        : { teams: n, rounds: seats.rounds, draftOrder: sn.draftOrder, thirdRoundReversal: sn.thirdRoundReversal },
      numbers: seats.kept.length ? numbers : null,
      me: app.state.me, now: made + 1, slots: lg.slots,
      teams: derived.teams.map(function (t) {
        var bench = {};
        t.roster.forEach(function (r) { var ps = app.model.pos[r.key]; if (r.slot === "BN" && ps) bench[ps] = (bench[ps] || 0) + 1; });
        return Object.assign({ id: t.id, open: t.open, bench: bench }, t.starts && { starts: t.starts });
      }),
      players: DS.playersFromModel(app.model, derived.available)
    });
    return out;
  }

  // ---- actions
  function snakeRecordPick(key) {
    var sc = app.snakeCalc;
    if (!sc || !sc.rec || !key || app.calc.derived.sold[key] || app.model.pos[key] == null) return;
    if (sc.done) { app.toast = "Every pick is made."; return drawBlock(); }
    var team = sc.order[sc.now - 1], pos = app.model.pos[key];
    var fits = C.hasSpot(app.calc.derived.teams[team], pos);
    app.state.picks.push([key, team, 0]);
    app.q = ""; app.sel = null; // back to the best player left
    return commit(pickLabel(sc.now) + ": " + player(key).name + " to " + snakeTeam(team) + "." + (fits ? "" : " No open slot for a " + pos + "."));
  }
  function snakeUndone(last, at) {
    app.sel = last[0]; app.bid = ""; app.q = "";
    if (app.pos !== "ALL" && app.model.pos[last[0]] !== app.pos) app.pos = "ALL";
    return commit("Undid " + pickLabel(at) + ": " + player(last[0]).name + " to " + snakeTeam(last[1]) + ".");
  }
  function snakeKey(e, tag, lower) {
    if (!app.snakeCalc) return; // flag off: the board is a notice
    // On a focused button or link, Enter already presses it.
    if (e.key === "Enter" && tag !== "BUTTON" && tag !== "A") { e.preventDefault(); return snakeRecordPick(app.sel); }
    if (lower === "u" && !e.repeat) { e.preventDefault(); return undo(); }
  }

  // Leaves no half-made auction bid behind when the draft type changes.
  function snakeChanged(message) {
    app.sel = null; app.bid = ""; app.refusal = null;
    app.state = C.normalizeState(app.state);
    app.snakeMsg = { ok: true, text: message };
    rebuild();
    return commit(message);
  }
  function snakeStart() {
    if (isSnakeDraft()) return;
    var n = app.state.picks.length, cleared = keepersCleared("round");
    if (n && !confirmed("snake-on", "Switching to snake clears the " + recorded("sale") + " recorded so far.", null, true)) return;
    app.state.picks = [];
    var read = snakeLeagueOrder(), note = leagueDraftNote();
    app.state.snake = { draftType: "snake", draftOrder: read ? read.order : null, thirdRoundReversal: !!read && read.reversal }; // null: the team list's order
    return snakeChanged("Snake draft. " + (read ? snakeReadText(read) + " Check my team." : "Set the round 1 order below.") + note + cleared);
  }
  function snakeOff() {
    if (!isSnakeDraft()) return;
    var n = app.state.picks.length, cleared = keepersCleared("price");
    if (n && !confirmed("snake-off", "Switching to auction clears the " + recorded("pick") + " recorded so far.", null, true)) return;
    app.state.picks = [];
    delete app.state.snake;
    return snakeChanged("Auction draft." + cleared);
  }
  // A price can't be turned into a round, or back, so a new draft type clears the keepers and says so.
  function keepersCleared(needs) {
    var n = keepers().length;
    return n ? " " + plural(n, "keeper") + " cleared: add " + (n === 1 ? "him" : "them") + " again with a " + needs + "." : "";
  }
  // A new round-1 order or reversal. Picks stay when each one still belongs to
  // its team (reversal in rounds 1 and 2, say); otherwise the card asks, with
  // a button to go ahead, and the redraw puts the shown value back.
  function snakeSet(draftOrder, reversal, message, sure) {
    var sn = app.state.snake;
    app.snakeAsk = app.snakeMsg = null;
    if (reversal === sn.thirdRoundReversal && draftOrder.join() === sn.draftOrder.join()) return render();
    if (snakeClash(C.snakeSeats(app.state, { draftOrder: draftOrder, thirdRoundReversal: reversal })) !== -1) {
      if (!sure) { app.snakeAsk = { order: draftOrder, reversal: reversal, message: message }; return render(); }
      app.state.picks = keepers();
    }
    sn.draftOrder = draftOrder; sn.thirdRoundReversal = reversal;
    return snakeChanged(message);
  }
  function snakeSure() {
    var ask = app.snakeAsk;
    if (ask) return snakeSet(ask.order, ask.reversal, ask.message, true);
  }
  // Our slot: we move, everyone else keeps their order.
  function snakeMoveUs(slot) {
    var order = app.state.snake.draftOrder.filter(function (t) { return t !== app.state.me; });
    order.splice(slot, 0, app.state.me);
    return snakeSet(order, app.state.snake.thirdRoundReversal, "We pick " + pickLabel(slot + 1) + ".");
  }
  // One slot of the order: the chosen team swaps with the one that was there,
  // so filling the list from the top never disturbs the slots already set.
  function snakePutTeam(slot, team) {
    var order = app.state.snake.draftOrder.slice(), from = order.indexOf(team);
    order[from] = order[slot]; order[slot] = team;
    return snakeSet(order, app.state.snake.thirdRoundReversal, "Pick " + pickLabel(slot + 1) + ": " + snakeTeam(team) + ".");
  }
  // The up button: focus follows the team, so pressing on keeps moving it.
  function snakeUp(slot) {
    var done = snakePutTeam(slot - 1, app.state.snake.draftOrder[slot]);
    var next = !app.snakeAsk && ($("snake-up-" + (slot - 1)) || $("snake-at-0"));
    if (next) next.focus();
    return done;
  }
  // Another number of teams moves every pick from round 1 on. A keeper holds his
  // team's round, so he stays unless his team goes.
  function snakeTeamCount(n) {
    var made = app.seats.live.length, sn = app.state.snake, lost = keepers().filter(function (p) { return p[1] >= n; });
    var names = lost.map(function (p) { return player(p[0]).name + " (" + teamLabel(p[1]) + ")"; }).join(", ");
    var also = lost.length ? plural(lost.length, "keeper") + " of the teams removed: " + names : "";
    if ((made || also) && !confirmed("teams" + n, (made ? "Changing the number of teams changes the draft order, so it clears the " + plural(made, "pick") + " recorded so far." + (also ? " It also clears " + also + "." : "")
      : "Removing teams clears " + also + "."), "Enter the number again to confirm.")) return;
    app.state.picks = keepers().filter(function (p) { return p[1] < n; }); app.setup.msg = also ? "Cleared " + also + "." : null; app.setup.ok = true; app.sel = null;
    sn.draftOrder = sn.draftOrder.filter(function (t) { return t < n; });
    for (var i = app.state.league.teams.length; i < n; i += 1) sn.draftOrder.push(i);
    if (app.state.me >= n) app.state.me = 0;
    return editLeague(function (lg) {
      while (lg.teams.length < n) lg.teams.push({ name: "Team " + (lg.teams.length + 1), budget: lg.budget });
      lg.teams.length = n;
    });
  }
  // A loaded league stays a snake draft. The order and our team hold only when
  // the teams are the same; otherwise it is the new team list, and the page says so.
  function snakeAfterLeague(old) {
    var same = teamNames(old.league) === teamNames(app.state.league), read = snakeLeagueOrder(), note = leagueDraftNote();
    app.state.snake = { draftType: "snake", draftOrder: read ? read.order : same ? old.snake.draftOrder : null,
      thirdRoundReversal: read ? read.reversal : old.snake.thirdRoundReversal };
    if (same) app.state.me = old.me;
    app.state = C.normalizeState(app.state);
    app.snakeMsg = { ok: true, text: "League loaded. " + (read ? snakeReadText(read) + (same ? "" : " Check my team.")
      : same ? "The draft order is unchanged." : "The draft order is now the league's team list: check it, and my team.") + note };
  }
  function teamNames(lg) { return JSON.stringify(lg.teams.map(function (t) { return t.name; })); }
  // The snake order read with the league on screen, or null. Kept for this
  // visit only: once used, the order is in the draft itself.
  function snakeLeagueOrder() {
    var got = app.leagueDraft;
    return got && got.draft.type === "snake" && got.draft.order && got.names === teamNames(app.state.league) ? got.draft : null;
  }
  function leagueDraftNote() {
    var got = app.leagueDraft;
    return got && got.draft.note && got.names === teamNames(app.state.league) ? " " + got.draft.note : "";
  }
  function snakeReadText(read) {
    return "The draft order" + (read.reversal ? " and third-round reversal are" : " is") + " from " + ({ sleeper: "Sleeper", espn: "ESPN" }[app.state.league.platform] || "the league") + ".";
  }
  // Drop the recorded picks from the first one that clashes with the order.
  function snakeTrim() {
    var sc = app.snakeCalc;
    if (!sc || sc.clash === -1) return;
    var live = app.seats.live, from = pickLabel(app.seats.open[sc.clash]);
    if (!confirmed("snake-trim", "This clears " + plural(live.length - sc.clash, "pick") + ", from " + from + " on." + (keepersToo() ? " Keepers stay." : ""))) return;
    app.state.picks = keepers().concat(live.slice(0, sc.clash)); app.setup.msg = null; app.sel = null;
    return commit("Picks from " + from + " on cleared.");
  }
  function snakeEnable() {
    if (!F) return;
    app.flags = F.fromQuery((currentBeta() ? currentBeta() + "," : "") + "snake");
    return commit(null);
  }

  // ---- board
  function snakeFlagOffHtml() {
    return '<div class="card stack" id="snake-off" style="max-width:580px"><h2>This is a snake draft</h2>' +
      "<p>The snake board is currently off. All " + recorded("pick") + " in this link are kept.</p>" +
      '<div class="row"><button type="button" class="primary" data-act="snake-enable">Open the snake board</button></div>' +
      '<p class="small muted">For an auction instead, go to Setup and choose Auction.</p></div>';
  }
  function snakeStatusTags(total) {
    var seats = app.seats, made = seats.live.length, last = seats.live[made - 1];
    return '<span class="tag" id="pick-count">' + made + " of " + seats.openTotal + " picks made</span>" +
      (seats.kept.length ? '<span class="tag" id="kept-count">' + plural(seats.kept.length, "keeper") + "</span>" : "") +
      (last ? '<span class="tag" id="last-pick">Last pick: ' + pickLabel(seats.last) + " " + esc(player(last[0]).name) + " · " + esc(snakeTeam(last[1])) + "</span>" : "");
  }
  function snakeToast() { return app.toast ? '<p class="note toast" id="toast" role="status">' + esc(app.toast) + "</p>" : ""; }

  // Who is on the clock, the selected player and the pick button.
  function snakeBlockHtml() {
    var sc = app.snakeCalc;
    if (!sc) return "";
    var undoBtn = '<button type="button" data-act="undo">Undo<kbd>U</kbd></button>';
    if (sc.clash !== -1) return snakeToast();
    if (sc.done) {
      var extra = sc.made - sc.open;
      return '<div class="snake-clock"><b class="snake-now" id="snake-now">Done</b><span id="snake-on">All ' + plural(sc.open, "pick") + " are made.</span></div>" +
        (extra > 0 ? '<p class="warn" id="snake-extra">' + plural(extra, "pick") + " more than this league has roster slots for. Undo, or add slots in Setup.</p>" : "") +
        '<div class="snake-act">' + undoBtn + "</div>" + snakeToast();
    }
    var team = sc.order[sc.now - 1], us = team === app.state.me, rec = sc.rec;
    var h = '<div class="snake-clock"><b class="snake-now" id="snake-now">' + pickLabel(sc.now) + '</b><span id="snake-on"><b>' +
      (us ? "We are on the clock" : esc(snakeTeam(team)) + " is on the clock") + '</b><br><span class="small muted">Pick ' + sc.now + " of " + sc.total + ". " +
      (us ? (rec.afterPick ? "Our next pick is " + pickLabel(rec.afterPick) + "." : "This is our last pick.")
        : rec.ourPick ? "We pick at " + pickLabel(rec.ourPick) + ", after " + plural(rec.picksBefore, "more pick") + "." : "We have no picks left.") + "</span></span></div>";
    if (!app.sel) return h + '<p class="muted">No players left on the board.</p><div class="snake-act">' + undoBtn + "</div>" + snakeToast();
    var p = player(app.sel), rank = snakeRank(app.sel), ours = app.model.prices.ours[app.sel], tier = app.model.tiers[app.sel];
    h += '<div class="row between"><div><div class="name" id="block-name">' + esc(p.name) + '</div>' +
      injuryFlagHtml(app.sel) +
      '<div class="small muted"><span class="pos">' + esc(app.model.pos[app.sel]) + "</span> " +
      esc(p.team || "") + (p.bye ? " · bye " + p.bye : "") + " · ours <b id=\"block-ours\">" + money1(ours) + "</b>" + (rank == null ? "" : " · market rank " + rank) + "</div></div>" +
      (tier ? '<span class="tier">T' + tier + "</span>" : "") + "</div>";
    return h + '<div class="snake-act"><button type="button" class="primary" id="snake-pick" data-pick="' + esc(app.sel) + '">Pick for ' + esc(snakeTeam(team)) + "<kbd>Enter</kbd></button>" + undoBtn + "</div>" + snakeToast();
  }

  function snakeRecsHtml(sc) {
    var rec = sc.rec, h = '<div class="card" id="snake-recs"><h3>Suggestions' + (rec.ourPick ? " for our pick " + pickLabel(rec.ourPick) : "") + "</h3>";
    if (!rec.recs.length) return h + '<p class="small muted">' + (rec.ourPick ? "No player fits an open slot." : "We have no picks left.") + "</p></div>";
    h += '<ol class="noms">';
    var gone = {};
    if (!rec.onClock) rec.rows.forEach(function (r) { gone[r.key] = r.pGone; });
    rec.recs.forEach(function (r) {
      h += '<li><button type="button" class="nom" data-nom="' + esc(r.key) + '"><b>' + esc(player(r.key).name) + '</b>' + injuryFlagHtml(r.key) + ' <span class="pos">' + esc(r.pos) + '</span> <span class="num">' + money1(app.model.prices.ours[r.key]) + "</span></button>" +
        '<p class="small muted">' + (r.value > 0 ? esc(r.reason) : "No draft value of ours. Market rank " + r.rank + ".") + (rec.onClock ? "" : " " + Math.round(gone[r.key] * 100) + "% chance he goes before " + pickLabel(rec.ourPick) + ".") + "</p></li>";
    });
    return h + "</ol>" + (rec.onClock ? "" : '<p class="small muted">These can change before our pick.</p>') + "</div>";
  }

  // The league's ADP format when the pull has it, else null: no column.
  function snakeAdp() {
    var fmt = app.model.formats && app.model.formats.ecr;
    return app.bundle && app.bundle.adp && app.bundle.adp[fmt] ? fmt : null;
  }
  function snakeAdpNote(fmt) {
    var a = app.bundle.adp[fmt];
    return " ADP is the average pick in " + (a.teams ? a.teams + "-team " : "") + { STD: "Standard", HALF: "Half PPR", PPR: "PPR" }[fmt] + " drafts" +
      (a.to ? " through " + esc(a.to) : "") + ', from <a href="https://fantasyfootballcalculator.com" target="_blank" rel="noopener">Fantasy Football Calculator</a>.';
  }

  function snakeRowsHtml() {
    var sc = app.snakeCalc, rec = sc && sc.rec, keys = visibleKeys(), byKey = {};
    if (!rec) return "";
    rec.rows.forEach(function (r) { byKey[r.key] = r; });
    var teamName = sc.done ? "" : snakeTeam(sc.order[sc.now - 1]), fmt = snakeAdp();
    return keys.map(function (k) {
      var p = player(k), r = byKey[k], tier = app.model.tiers[k], rank = snakeRank(k), sig = app.analystSignals[k];
      return '<tr data-key="' + esc(k) + '" aria-selected="' + (k === app.sel) + '">' +
        '<td class="nm"><b>' + esc(p.name) + '</b>' + injuryFlagHtml(k) + ' <span class="pos">' + esc(app.model.pos[k]) + '</span> <span class="src">' + esc(p.team || "") + "</span>" +
        (sig === "target" ? ' <span class="tf-t" title="Target: we rank them higher">▲T</span>' : sig === "fade" ? ' <span class="tf-f" title="Fade: we rank them lower">▼F</span>' : "") + "</td>" +
        '<td class="r num" data-f="ours">' + money1(app.model.prices.ours[k]) + "</td>" +
        '<td class="r num wide" data-f="rank">' + (rank == null ? "–" : rank) + "</td>" +
        (fmt ? '<td class="r num wide" data-f="adp">' + (p.adp && p.adp[fmt] != null ? p.adp[fmt].toFixed(1) : "–") + "</td>" : "") +
        '<td class="wide">' + (tier ? '<span class="tier">T' + tier + "</span>" : "") + "</td>" +
        '<td class="r num" data-f="gone">' + (!r || !rec.nextPick ? "–" : (r.stillThere ? '<span class="snake-there">Likely there</span> ' : "") + Math.round(r.pGone * 100) + "%") + "</td>" +
        '<td class="r">' + (sc.done ? "" : '<button type="button" class="snake-row-pick" data-pick="' + esc(k) + '" aria-label="Pick ' + esc(p.name) + " for " + esc(teamName) + '">Pick</button>') + "</td></tr>";
    }).join("") || '<tr><td colspan="' + (fmt ? 7 : 6) + '" class="muted">No players match.</td></tr>';
  }

  function snakeListHtml(sc) {
    var rec = sc.rec, fmt = snakeAdp(), h = '<div><div class="filters"><input type="search" id="q" placeholder="Search player ( / )" aria-label="Search player" value="' + esc(app.q) + '">';
    POSITIONS.forEach(function (ps) {
      h += '<button type="button" class="chip' + (app.pos === ps ? " on" : "") + '" aria-pressed="' + (app.pos === ps) + '" data-pos="' + ps + '">' + (ps === "ALL" ? "All" : ps) + "</button>";
    });
    h += '</div><div class="tw"><table id="snake-list"><thead><tr><th>Player</th><th class="r">Ours</th><th class="r wide">Rank</th>' + (fmt ? '<th class="r wide">ADP</th>' : "") + '<th class="wide">Tier</th><th class="r" id="snake-gone-by">' +
      (rec.nextPick ? "Gone by " + pickLabel(rec.nextPick) : "Gone") + '</th><th></th></tr></thead><tbody id="rows">' + rowsHtml() + "</tbody></table></div>";
    var shown = visibleKeys().length, all = app.calc.derived.available.length;
    h += '<p class="small muted" style="margin-top:8px">';
    if (!app.showAll && !app.q && app.pos === "ALL" && shown < all) h += "Showing the top " + shown + " of " + all + ' players. <button type="button" data-act="show-all">Show all</button> ';
    return h + "Ours is our value before the draft; it does not move. Rank is the FantasyPros consensus." + (fmt ? snakeAdpNote(fmt) : "") + " Gone is the chance another team takes him before our next pick.</p></div>";
  }

  // Rounds down, teams across in round-1 order, so each team keeps its column.
  function snakeGridHtml(sc) {
    var n = sc.teams, first = app.state.snake.draftOrder, reversal = app.state.snake.thirdRoundReversal, me = app.state.me;
    var h = '<div class="card"><h3>Draft board</h3><div class="snake-grid-wrap" id="snake-grid" tabindex="0" role="region" aria-label="Draft board"><table class="snake-grid" style="min-width:' + (44 + n * 92) + 'px"><thead' + bothClass() + '><tr><th scope="col" class="sg-round">Rd</th>';
    first.forEach(function (t) {
      var name = teamLabel(t);
      h += '<th scope="col"' + (t === me ? ' class="sg-me"' : "") + ' title="' + esc(name) + '">' + (bothClass() ? '<span class="who">' : "") + esc(name) + (t === me ? " (us)" : "") + (bothClass() ? "</span>" : "") + "</th>";
    });
    h += "</tr></thead><tbody>";
    for (var r = 0; r * n < sc.order.length; r += 1) {
      var forward = root.DraftSnake.forward(r + 1, reversal);
      h += '<tr><th scope="row" class="sg-round" aria-label="Round ' + (r + 1) + (forward ? ", left to right" : ", right to left") + '">' + (r + 1) + ' <span class="sg-dir">' + (forward ? "→" : "←") + "</span></th>";
      for (var c = 0; c < n; c += 1) {
        var no = r * n + (forward ? c : n - 1 - c) + 1, pick = app.seats.at[no], kept = pick && C.isKeeper(pick), clock = no === sc.now && !sc.done;
        var cls = (first[c] === me ? "sg-me" : "") + (clock ? " sg-clock" : "") + (kept ? " sg-kept" : "");
        h += '<td data-no="' + no + '"' + (cls ? ' class="' + cls.trim() + '"' : "") + (clock ? ' aria-current="true"' : "") + '><span class="sg-no"><b>' + pickLabel(no) + "</b> " + no + "</span>" +
          (pick ? '<span class="sg-name" title="' + esc(player(pick[0]).name) + '">' + esc(player(pick[0]).name) + '</span><span class="sg-pos">' + esc(app.model.pos[pick[0]] || "") + "</span>" + (kept ? ' <span class="sg-keep">Keeper</span>' : "")
            : clock ? '<span class="sg-name">On the clock</span>' : "") + "</td>";
      }
      h += "</tr>";
    }
    return h + "</tbody></table></div></div>";
  }
  // The grid opens on the pick on the clock (a redraw resets its scroll).
  function snakeScrollGrid() {
    var wrap = $("snake-grid"), cell = wrap && wrap.querySelector(".sg-clock");
    if (!cell) return;
    var head = wrap.querySelector("thead").offsetHeight, side = wrap.querySelector("th.sg-round").offsetWidth;
    wrap.scrollTop = cell.offsetTop - head - cell.offsetHeight;
    wrap.scrollLeft = cell.offsetLeft - side - (wrap.clientWidth - side - cell.offsetWidth) / 2;
  }

  function snakeRosterHtml() {
    var sum = C.rosterSummary(app.state, app.model, app.calc.derived);
    return '<div class="card" id="snake-roster"><h3>Our roster</h3>' + sum.slots.map(function (x) {
      return '<div class="snake-slot' + (x.key ? "" : " open") + '" data-slot="' + x.slot + '"><span class="pos">' + (x.slot === "OVER" ? "NO SLOT" : x.slot) + "</span>" +
        (x.key ? "<span>" + esc(x.name) + ' <span class="muted small">' + esc(x.pos || "") + (x.bye ? " · bye " + x.bye : "") + '</span></span><span class="num small muted">' + snakePickOf(x.key) + "</span>" : "<span>Open</span><span></span>") + "</div>";
    }).join("") + "</div>";
  }

  // A link can hold picks that its own order gives to other teams. Show what
  // was recorded and let the user choose; suggest nothing until it is settled.
  function snakeClashHtml(sc) {
    var name = function (i) { return esc(teamLabel(i)); };
    var live = app.seats.live, numbers = app.seats.open, at = numbers[sc.clash] - 1, pick = live[sc.clash];
    return '<div class="card stack" id="snake-clash"><h2>The picks do not match the draft order</h2>' +
      '<p class="warn">Pick ' + pickLabel(at + 1) + ", " + esc(player(pick[0]).name) + ", is recorded for " + name(pick[1]) + ", but the draft order gives that pick to " + name(sc.order[at]) + ".</p>" +
      "<p>Fix the round 1 order or the third-round reversal in Setup and the picks stay. Or clear the picks from " + pickLabel(at + 1) + " on." + (keepersToo() ? " Keepers stay." : "") + "</p>" +
      '<div class="row"><button type="button" class="primary" data-view="setup">Go to Setup</button><button type="button" id="snake-trim" data-act="snake-trim">Clear from ' + pickLabel(at + 1) + " on</button></div>" +
      '<div id="block">' + snakeToast() + "</div>" +
      '<div class="tw"><table><thead><tr><th>Pick</th><th>Player</th><th>Recorded for</th><th>Order says</th></tr></thead><tbody>' +
      live.map(function (p, i) {
        var due = sc.order[numbers[i] - 1];
        return "<tr><td class=\"num\">" + pickLabel(numbers[i]) + "</td><td>" + esc(player(p[0]).name) + "</td><td>" + name(p[1]) + "</td><td" + (p[1] === due ? "" : ' class="dn"') + ">" + name(due) + "</td></tr>";
      }).join("") + "</tbody></table></div></div>";
  }

  function snakeBoardHtml() {
    var sc = app.snakeCalc;
    if (sc.clash !== -1) return statusHtml() + snakeClashHtml(sc);
    var loose = app.seats.loose.map(function (p) { return player(p[0]).name; });
    return statusHtml() + (loose.length ? '<p class="warn" id="snake-loose" style="margin-bottom:12px">' + (loose.length === 1 ? "This keeper uses" : "These keepers use") + " up no pick: " + esc(loose.join(", ")) + ". Change the round on Setup.</p>" : "") + '<div class="snake-board"><div class="card block" id="block">' + blockHtml() + postsHtml() + "</div>" + snakeRecsHtml(sc) +
      '<div class="snake-wide">' + snakeGridHtml(sc) + "</div>" + snakeListHtml(sc) + snakeRosterHtml() + "</div>";
  }

  // ---- setup
  function snakeSetupHtml() {
    var snake = isSnakeDraft();
    if (!snakeOn() && !snake) return "";
    var type = function (id, label, on) {
      return '<button type="button" id="snake-type-' + id + '" data-act="draft-type-' + id + '" aria-pressed="' + on + '">' + label + "</button>";
    };
    var h = '<div class="card stack" id="draft-type"><h2>Draft type</h2><div class="row" role="group" aria-label="Draft type">' +
      type("auction", "Auction", !snake) + type("snake", "Snake", snake) + "</div>";
    if (app.snakeMsg) h += '<p class="' + (app.snakeMsg.ok ? "note" : "warn") + '" id="snake-msg" role="status">' + esc(app.snakeMsg.text) + "</p>";
    if (!snake) return h + "</div>";
    if (app.snakeAsk) {
      var made = plural(app.seats.live.length, "pick");
      h += '<div class="warn" id="snake-ask" role="status"><p><b>Change to: ' + esc(app.snakeAsk.message) + '</b> That would change who made the picks recorded so far, so it clears all ' + made + "." + (keepersToo() ? " Keepers stay." : "") + "</p>" +
        '<div class="row" style="margin-top:8px"><button type="button" id="snake-sure" data-act="snake-sure">Clear ' + made + ' and change it</button>' +
        '<button type="button" data-act="snake-keep">Keep the picks</button></div></div>';
    }
    var sn = app.state.snake, teams = app.state.league.teams, me = app.state.me;
    var trr = function (on, label) {
      return '<button type="button" id="snake-trr-' + (on ? 1 : 0) + '" data-act="snake-trr" data-on="' + (on ? 1 : 0) + '" aria-pressed="' + (sn.thirdRoundReversal === on) + '">' + label + "</button>";
    };
    h += '<div class="form"><label>My draft slot<select id="snake-slot" data-snake-slot>' +
      teams.map(function (_t, i) { return '<option value="' + (i + 1) + '"' + (sn.draftOrder[i] === me ? " selected" : "") + ">" + (i + 1) + "</option>"; }).join("") + "</select></label></div>" +
      '<h3>Third-round reversal</h3><div class="row" role="group" aria-label="Third-round reversal">' + trr(false, "Off") + trr(true, "On") + "</div>" +
      '<p class="small muted">On: round 3 runs the same way as round 2, then the rounds alternate again.</p>' +
      '<h3>Round 1 order</h3><div class="snake-order">' + sn.draftOrder.map(function (team, i) {
        return '<div><span class="num">' + pickLabel(i + 1) + '</span><select id="snake-at-' + i + '" data-snake-at="' + i + '" aria-label="Team picking ' + pickLabel(i + 1) + '">' +
          teams.map(function (_t, j) { return '<option value="' + j + '"' + (j === team ? " selected" : "") + ">" + esc(teamLabel(j)) + (j === me ? " (us)" : "") + "</option>"; }).join("") + "</select>" +
          (i ? '<button type="button" id="snake-up-' + i + '" data-act="snake-up" data-slot-no="' + i + '" aria-label="Move ' + esc(teamLabel(team)) + ' up to ' + pickLabel(i) + '">↑</button>' : "") + "</div>";
      }).join("") + "</div>" +
      '<p class="small muted">Go from the top. The team you choose swaps places with the one shown; the arrow moves a team up one.</p>';
    return h + "</div>";
  }
  function snakeTeamsHtml() {
    var sn = app.state.snake;
    return '<div class="card stack"><h2>3. Teams</h2>' + teamsAsHtml() + '<div class="tw"><table><thead><tr><th>Team</th><th class="r">Slot</th><th class="r">Drafted</th></tr></thead><tbody id="team-rows">' +
      app.calc.derived.teams.map(function (t, i) {
        return '<tr data-team="' + i + '"><td>' + teamInputsHtml(i) + '</td><td class="r num">' +
          (sn.draftOrder.indexOf(i) + 1) + '</td><td class="r num">' + t.roster.length + " of " + app.seats.rounds + "</td></tr>";
      }).join("") + "</tbody></table></div></div>";
  }

  // The header, title and keyboard help name an auction in index.html. Swap
  // them for a snake draft and put the page's own text back after it.
  var auctionFrame = null;
  function drawSnakeFrame() {
    snakeScrollGrid();
    var snake = isSnakeDraft(), brand = doc.querySelector(".brand small"), help = $("help");
    if (snake === !!auctionFrame || !brand || !help) return;
    var keys = help.querySelector(".keys"), note = help.querySelector("p");
    if (!snake) {
      doc.title = auctionFrame.title; brand.textContent = auctionFrame.brand; keys.innerHTML = auctionFrame.keys; note.textContent = auctionFrame.note;
      auctionFrame = null;
      return;
    }
    auctionFrame = { title: doc.title, brand: brand.textContent, keys: keys.innerHTML, note: note.textContent };
    doc.title = "DDF · Snake draft"; brand.textContent = "SNAKE DRAFT";
    keys.innerHTML = [["<kbd>↑</kbd> <kbd>↓</kbd>", "Move through players (<kbd>PgUp</kbd> <kbd>PgDn</kbd> by ten)"],
      ["<kbd>/</kbd>", "Search by name; <kbd>Enter</kbd> selects the first match, <kbd>Esc</kbd> clears"],
      ["<kbd>Enter</kbd>", "Pick the selected player for the team on the clock"], ["<kbd>U</kbd>", "Undo the last pick"],
      ["<kbd>B</kbd> <kbd>V</kbd> <kbd>R</kbd> <kbd>Z</kbd> <kbd>T</kbd> <kbd>L</kbd>", "Board, Values, My roster, Drafted, Rosters (all teams), Setup (league)"], ["<kbd>?</kbd>", "This help"]]
      .map(function (k) { return "<span>" + k[0] + "</span><span>" + k[1] + "</span>"; }).join("");
    note.textContent = "Every pick goes to the team on the clock. Set the order in Setup.";
  }

  // ----------------------------------------------------------------- render
  // Auction only: who is up and the pick count, on every tab.
  function drawHeader() {
    var snake = isSnakeDraft(), up = $("up-now-hdr"), pick = $("pick-count");
    doc.body.classList.toggle("auction", !snake);
    // My roster: last of the four in an auction, right after Board in a snake
    // draft. Moved in the page itself so Tab follows what is on screen.
    var mine = doc.querySelector('nav [data-view="roster"]'), before = doc.querySelector('nav [data-view="' + (snake ? "board" : "rosters") + '"]');
    if (mine && before && before.nextElementSibling !== mine) before.after(mine);
    doc.querySelector("nav.tabs [data-view=rosters]").hidden = false;
    if (!up || !pick) return;
    up.hidden = pick.hidden = snake;
    if (snake) { up.textContent = pick.textContent = ""; return; }
    var total = app.model.league.teams * C.SLOT_KEYS.reduce(function (t, k) { return t + (app.state.league.slots[k] || 0); }, 0);
    var kept = app.state.picks.filter(C.isKeeper).length; // their spots are not auctioned
    pick.textContent = "Pick " + (app.state.picks.length - kept + 1) + " of " + (total - kept);
    var row = app.sel ? app.calc.rows[app.sel] : null;
    up.classList.toggle("none", !row);
    up.textContent = row ? "Up now: " + player(app.sel).name + " \u00b7 Bid to $" + row.buyLimit : "No one is up";
  }
  function render() {
    var main = $("app");
    if (!main) return;
    if (!app.state) return; // still loading; loading message stays in DOM (JEG-2039)
    var focusId = doc.activeElement && doc.activeElement.id;
    if (app.view === "gameplan" && isSnakeDraft()) app.view = "board"; // a snake draft has no Game plan
    var tabs = doc.querySelectorAll("nav.tabs button");
    for (var i = 0; i < tabs.length; i += 1) tabs[i].setAttribute("aria-pressed", String(tabs[i].getAttribute("data-view") === app.view));
    main.setAttribute("data-view", app.view);
    updateGpTab();
    drawHeader();
    var linkError = app.linkError ? '<p class="warn" id="link-error" style="margin-bottom:12px">That link could not be read (' +
      (app.linkError === "checksum" ? "it is cut off or mistyped" : esc(app.linkError)) + "). Showing " +
      (app.state.picks.length ? "the last draft in this tab" : "a new draft") + " instead.</p>" : "";
    app.drawing = true; // a cell taken off the page may still report its typed text: not an edit
    main.innerHTML = linkError + (app.view === "values" ? valuesHtml() : app.view === "rosters" ? Ro.html() : app.view === "roster" ? (isSnakeDraft() ? rosterHtml() : Ro.mineHtml()) : app.view === "setup" ? setupHtml() : app.view === "sold" ? (!isSnakeDraft() ? Dr.html() : So ? So.soldHtml(app.state, app.model, { pos: app.soldPos, team: app.soldTeam, newest: app.soldNewest }, snakeAdp()) : "") : app.view === "gameplan" ? (Gp ? Gp.html() : "") : boardHtml());
    app.drawing = false;
    if (focusId && /^snake-/.test(focusId) && $(focusId)) $(focusId).focus();
    drawSnakeFrame();
    var nav = doc.querySelector("nav.tabs"), tab = nav && nav.querySelector("[aria-pressed=true]");
    if (tab && !isSnakeDraft()) nav.scrollLeft = tab.offsetLeft - nav.offsetLeft - (nav.clientWidth - tab.offsetWidth) / 2; // a phone too narrow for every tab
    if (focusId && (focusId === "q" || focusId === "vq") && $(focusId)) {
      var el = $(focusId); el.focus(); el.setSelectionRange(el.value.length, el.value.length);
    }
    if (focusId === "sold-team-sel" && $(focusId)) $(focusId).focus();
    if (focusId && app.view === "sold" && !isSnakeDraft() && $(focusId)) root.DraftCard.focusQuietly($(focusId));
    // Tab or an arrow out of a keeper's price saves it, and must land where it was going.
    if (focusId && app.view === "setup" && /^kp[cx]?-/.test(focusId) && $(focusId)) {
      if (focusId === "kp-paste") $(focusId).focus({ preventScroll: true }); else root.DraftCard.focusQuietly($(focusId));
    }
    if (focusId && /^lg-/.test(focusId)) Le.focus(focusId);
    if (focusId && app.view === "setup" && /^set-/.test(focusId) && $(focusId)) root.DraftCard.focusQuietly($(focusId));
    if (focusId && app.view === "setup" && /^(t[ngb]-|teams-)/.test(focusId)) {
      var back = $(focusId) || (/^teams-(undo|read|ask)/.test(focusId) ? $("teams-read") : null);
      if (back && back.type === "text") root.DraftCard.focusQuietly(back); else if (back) back.focus({ preventScroll: true });
    }
    var credits = $("credits");
    if (credits) {
      credits.textContent = [(app.bundle.season ? app.bundle.season + " data." : "")].concat(app.bundle.credits || [])
        .concat(app.fixedModel ? [] : ["Projections: FantasyPros (fantasypros.com)", "Season props: DraftKings and FanDuel lines"]).filter(Boolean).join(" · ");
    }
    loadInjuries();
    if (Po) Po.sync();
  }

  function fatal(err) {
    var main = $("app");
    if (main) main.innerHTML = '<p class="warn" id="fatal">The draft data could not be loaded (' + esc(err && err.message ? err.message : err) + "). Check your connection and reload.</p>";
    throw err;
  }

  // ----------------------------------------------------------------- events
  function copyLink() {
    return (app.saving || app.token ? latestSave() : saveLink()).then(function (token) {
      if (!token) { app.setup.linkMsg = "This browser cannot make links (it lacks CompressionStream)."; app.setup.linkOk = false; setView("setup"); return; }
      var url = linkUrl();
      app.setup.linkShown = url;
      var done = function (ok) {
        app.setup.linkMsg = ok ? "Link copied. Bookmark it or send it to yourself." : "Copy the link below."; app.setup.linkOk = ok;
        if (app.view === "setup") render(); else { app.toast = app.setup.linkMsg; drawBlock(); }
        var btn = $("save-link");
        if (btn && ok) { btn.textContent = "Copied"; root.setTimeout(function () { btn.textContent = "Copy link"; }, 1500); }
        if (!ok && app.view !== "setup") setView("setup");
      };
      if (root.navigator && root.navigator.clipboard && root.navigator.clipboard.writeText) {
        return root.navigator.clipboard.writeText(url).then(function () { done(true); }, function () { done(false); });
      }
      done(false);
    });
  }

  // The link's flags replace the page's; a link that cannot be read changes
  // nothing. keepFlags: a link without flags leaves the page's as they are.
  function openLink(text, keepFlags) {
    // The newest change to the draft being left is saved first.
    return C.decodeLink(text).then(function (st) { return latestSave().then(function () { return st; }); }).then(function (st) {
      if (!st || st.error) {
        app.setup.linkMsg = !st ? "No saved draft found in that text." : st.error === "checksum" ? "That link is cut off or mistyped (its check does not match). Copy it again." : "That link could not be read.";
        app.setup.linkOk = false; render(); return null;
      }
      var stays = Le.linkOpened(st, text);
      if (stays) {
        app.setup.linkMsg = stays; app.setup.linkOk = false;
        if (app.token) root.history.replaceState(null, "", linkUrl()); // the address may already hold the other link
        setView("setup"); render(); return null;
      }
      var beta = F ? F.betaFromLink(text) : null;
      if (F && !(keepFlags && beta === null)) app.flags = F.fromQuery(beta);
      app.state = st; setUp(null); app.linkError = null;
      app.leagueDraft = null; app.snakeMsg = null; // both were about the draft this one replaces
      app.setup.linkMsg = "Draft restored: " + (st.snake ? recorded("pick") : plural(st.picks.length, "sale")) + "."; app.setup.linkOk = true; app.setup.link = "";
      rebuild();
      return commit();
    });
  }

  // Another draft takes this one's place (draft-leagues.js): nothing typed,
  // pasted or asked about the old one carries over. A league still being
  // fetched sees that app.setup is not its own any more and stops.
  function replaceDraft(st) {
    app.state = st;
    app.setup = { ref: "", msg: null, url: null, paste: "", read: null, link: "" };
    app.tend = { paste: "", label: "", read: null };
    app.sel = null; app.bid = ""; app.buyer = null; app.q = ""; pending.key = null;
    app.toast = app.linkError = app.leagueDraft = app.snakeMsg = null;
    rebuild();
    return commit();
  }

  function fetchLeague() {
    var L = root.DraftLeague, su = app.setup;
    su.ref = $("league-ref") ? $("league-ref").value : su.ref;
    su.read = null;
    var ref = L && L.parseRef(su.ref);
    if (!ref) { su.ok = false; su.url = null; su.msg = "That does not look like a Sleeper, ESPN or Yahoo league link or ID."; render(); return Promise.resolve(); }
    su.ok = true; su.msg = "Reading the league from " + ref.platform + "…"; su.url = null; render();
    return L.load(ref).then(function (res) {
      if (su !== app.setup) return; // another draft was opened meanwhile
      if (res.ok) {
        su.ok = true; su.msg = "Read " + res.league.name + ": " + res.league.teams.length + " teams, " + (isSnakeDraft() ? "" : "$" + res.league.budget + " budget, ") + (res.league.scoringLabel || "") + "." +
          (res.season && Number(res.season) !== new Date().getFullYear() ? " These are its " + res.season + " settings." : "") + " Check the settings below.";
        su.url = null;
        return applyLeague(res.league);
      }
      su.ok = false; su.url = res.settingsUrl || L.settingsUrl(ref);
      su.msg = res.message || (res.code === "paste" ? "Yahoo leagues are read from a paste for now."
        : res.code === "private" ? "That league is private, so its settings cannot be read from a link."
        : res.code === "notfound" ? "No league was found with that ID."
        : "The league could not be reached just now.");
      render();
    });
  }

  function pasteRows() { return app.bundle.players.map(function (p) { return { player_key: p.key, name: p.name, pos: p.pos === "DST" ? "DEF" : p.pos, team: p.team }; }); }
  function readPaste() {
    var L = root.DraftLeague, su = app.setup;
    su.paste = $("league-paste") ? $("league-paste").value : su.paste;
    var res = L ? L.parsePaste(su.paste, { rows: pasteRows() }) : { ok: false };
    if (!res.ok) { su.read = null; su.ok = false; su.msg = "No league settings were found in that text. Copy the whole settings page (select all, then copy) and paste it again."; render(); return; }
    su.read = { platform: res.platform, found: res.found || [], missing: res.missing || [], unread: res.unread || [] };
    su.ok = true;
    su.msg = res.source === "rosters" ? "That is a rosters page: team names and roster slots were read. Scoring and budget are not on it, so check them below."
      : "Settings read from the paste. Check them below.";
    var done = applyLeague(res.league);
    if (!done) return; // waiting for the confirm: nothing changes (covers auction and snake)
    if (res.me != null && app.state.league.teams.length > res.me && app.state.league.name === (res.league.name || app.state.league.name)) {
      app.state.me = res.me;
      return commit();
    }
    return done;
  }

  function onClick(e) {
    var t = e.target.closest ? e.target.closest("button, tr[data-key]") : null;
    if (!t) return;
    if (t.getAttribute("data-view")) return setView(t.getAttribute("data-view"));
    if (t.id === "save-link") return copyLink();
    if (t.id === "help-open") return $("help").showModal();
    if (t.id === "help-close") return $("help").close();
    if (t.hasAttribute("data-nom")) return isSnakeDraft() ? select(t.getAttribute("data-nom"), true) : nominate(t.getAttribute("data-nom"));
    // The second click of a double-click lands on whatever moved under the
    // pointer: another player's Pick button, or a confirm nobody read.
    if (e.detail > 1 && (t.hasAttribute("data-pick") || /^snake-(type|trim|sure)/.test(t.id))) return;
    if (t.hasAttribute("data-pick")) return snakeRecordPick(t.getAttribute("data-pick"));
    if (t.hasAttribute("data-pos")) {
      app.pos = t.getAttribute("data-pos");
      if (isSnakeDraft() && visibleKeys().indexOf(app.sel) === -1) app.sel = null; // Enter picks the selection: keep it in the list
      recompute(); return render();
    }
    if (t.hasAttribute("data-vpos")) { app.vpos = t.getAttribute("data-vpos"); return render(); }
    if (t.hasAttribute("data-sold-pos")) { app.soldPos = t.getAttribute("data-sold-pos"); return render(); }
    if (t.hasAttribute("data-sold-order")) { app.soldNewest = !app.soldNewest; return render(); }
    if (t.hasAttribute("data-factor")) { app.state.ourFactor = t.getAttribute("data-factor"); return commit(); }
    if (t.hasAttribute("data-ovr") || t.hasAttribute("data-ovr-reset")) {
      var key = t.closest("tr").getAttribute("data-key");
      if (t.hasAttribute("data-ovr-reset")) return setOverride(key, null);
      return setOverride(key, (app.model.values[key] || 0) + Number(t.getAttribute("data-ovr")));
    }
    if (t.hasAttribute("data-budget")) {
      var ti = Number(t.closest("tr").getAttribute("data-team"));
      return editLeague(function (lg) { lg.teams[ti].budget = Math.max(0, lg.teams[ti].budget + Number(t.getAttribute("data-budget"))); });
    }
    var act = t.getAttribute("data-act");
    if (act === "draft-type-auction") return snakeOff();
    if (act === "draft-type-snake") return snakeStart();
    if (act === "snake-trr") return snakeSet(app.state.snake.draftOrder, t.getAttribute("data-on") === "1", "Third-round reversal " + (t.getAttribute("data-on") === "1" ? "on." : "off."));
    if (act === "snake-up") return snakeUp(Number(t.getAttribute("data-slot-no")));
    if (act === "snake-sure") return snakeSure();
    if (act === "snake-keep") { app.snakeAsk = null; return render(); }
    if (act === "snake-trim") return snakeTrim();
    if (act === "snake-enable") return snakeEnable();
    if (act === "toggle-infl") { app.inflOpen = app.inflOpen === true ? false : true; return render(); }
    if (act === "save-sale") return saveSale();
    if (act === "undo") return undo();
    if (act === "show-all") { app.showAll = true; return render(); }
    if (act === "v-all") { app.vAll = true; return render(); }
    if (act === "reset-overrides") { app.state.overrides = {}; rebuild(); return commit(); }
    if (act === "fetch-league") return fetchLeague();
    if (act === "read-paste") return readPaste();
    if (act === "read-teams") return readTeams();
    if (act === "teams-tm" || act === "teams-mt") return readTeams(act.slice(6));
    if (act === "teams-no") {
      app.setup.teams = { text: app.setup.teams.text, error: "Then that page has " + app.setup.teams.ask + " teams, and this league has " + app.state.league.teams.length + ". Change the number of teams in Settings, then read it again. Nothing changed." };
      return render();
    }
    if (act === "undo-teams") return undoTeams();
    if (act === "copy-link") return copyLink();
    if (act === "open-link") return openLink($("open-link").value);
    if (act === "tend-read") return tendRead();
    if (t.hasAttribute("data-tend-drop")) return tendDrop(Number(t.getAttribute("data-tend-drop")));
    if (act === "reset-draft") {
      // Keepers were not sold here: they stay, and go one at a time on the Keepers card.
      var kept = app.state.picks.filter(C.isKeeper), sales = app.state.picks.length - kept.length, sn = isSnakeDraft();
      if (!sales || confirmed("reset", "This clears all " + sales + (sn ? " picks." : " sales.") + (kept.length ? " Keepers stay." : ""))) { app.state.picks = kept; setUp(null); app.setup.msg = null; return commit(sn ? "Picks cleared." : "Sales cleared."); }
      return;
    }
    if (act === "analyst-clear") { app.state.analystRanksPaste = ""; return commit(); }
    if (act === "add-target" || act === "add-fade") {
      var inp = $(act === "add-target" ? "add-target-input" : "add-fade-input");
      var query = inp ? inp.value.trim().toLowerCase() : "";
      if (!query) return;
      var A2 = root.AnalystPaste;
      var norm = A2 ? A2.normName(query) : query;
      var found = null;
      Object.keys(app.model.players).forEach(function (k) {
        var p = app.model.players[k];
        if (!found && p && p.name && (A2 ? A2.normName(p.name) : p.name.toLowerCase()) === norm) found = k;
      });
      if (!found) { found = Object.keys(app.model.players).filter(function (k) { var p = app.model.players[k]; return p && p.name && p.name.toLowerCase().indexOf(query) !== -1; })[0] || null; }
      if (!found) return;
      if (act === "add-target") { app.state.manualTargets[found] = 1; delete app.state.manualFades[found]; }
      else { app.state.manualFades[found] = 1; delete app.state.manualTargets[found]; }
      return commit();
    }
    if (act === "rm-target") { var rmKey = t.getAttribute("data-key"); if (rmKey) { delete app.state.manualTargets[rmKey]; return commit(); } return; }
    if (act === "rm-fade") { var rmKey2 = t.getAttribute("data-key"); if (rmKey2) { delete app.state.manualFades[rmKey2]; return commit(); } return; }
    if (t.tagName === "TR" && t.getAttribute("data-key") && app.view === "board") return select(t.getAttribute("data-key"), false);
  }

  function onInput(e) {
    var t = e.target;
    if (t.id === "q") {
      app.q = t.value; recompute();
      // Snake: Enter picks the selection, so it follows the list. Auction: looking
      // someone up never replaces the player who is up; Enter or Nominate does.
      if (isSnakeDraft()) { var keys = visibleKeys(); if (keys.indexOf(app.sel) === -1) setUp(keys[0] || app.sel); }
      $("rows").innerHTML = rowsHtml(); drawBlock();
    }
    else if (t.id === "vq") { app.vq = t.value; render(); }
    else if (t.id === "sold-price") {
      app.bid = cleanBid(t.value);
      if (t.value !== app.bid) t.value = app.bid;
      app.refusal = null;
    }
    else if (t.id === "league-ref") app.setup.ref = t.value;
    else if (t.id === "league-paste") app.setup.paste = t.value;
    else if (t.id === "teams-paste") (app.setup.teams = app.setup.teams || {}).text = t.value;
    else if (t.id === "open-link") app.setup.link = t.value;
    else if (t.id === "analyst-paste") { app.state.analystRanksPaste = t.value; app.analystSignals = computeAnalystSignals(); render(); }
    else if (t.id === "tend-paste") app.tend.paste = t.value;
    else if (t.id === "tend-label") app.tend.label = t.value;
  }

  function onChange(e) {
    var t = e.target, v = t.value;
    if (t.id === "sold-team-sel") { app.soldTeam = v; return render(); }
    if (t.hasAttribute("data-snake-slot")) return snakeMoveUs(Number(v) - 1);
    if (t.hasAttribute("data-snake-at")) return snakePutTeam(Number(t.getAttribute("data-snake-at")), Number(v));
    if (t.hasAttribute("data-ovr-input")) {
      var key = t.closest("tr").getAttribute("data-key");
      return v.trim() === "" || !isFinite(Number(v)) ? setOverride(key, null) : setOverride(key, Number(v));
    }
    if (t.hasAttribute("data-budget-input")) {
      var ti = Number(t.closest("tr").getAttribute("data-team"));
      return editLeague(function (lg) { var n = Math.floor(Number(v)); if (isFinite(n) && n >= 0) lg.teams[ti].budget = n; });
    }
    if (t.hasAttribute("data-team-name")) {
      var tn = Number(t.closest("tr").getAttribute("data-team"));
      if (v.trim()) app.state.league.teams[tn].name = v.trim(); else t.value = app.state.league.teams[tn].name;
      return teamTyped(); // drawn once the focus, or the press that took it, has landed
    }
    if (t.hasAttribute("data-team-manager")) {
      app.state.league.teams[Number(t.closest("tr").getAttribute("data-team"))].manager = v;
      return teamTyped();
    }
    if (t.id === "teams-as") { app.state.league.teamsAs = v; app.state = C.normalizeState(app.state); return commit(); }
    if (t.hasAttribute("data-slot")) return editLeague(function (lg) { lg.slots[t.getAttribute("data-slot")] = Number(v); }, true);
    if (t.hasAttribute("data-yards")) return editLeague(function (lg) {
      if (isFinite(Number(v)) && v !== "") lg.scoring[t.getAttribute("data-yards")] = Number(v) ? 1 / Number(v) : 0;
    }, true);
    if (t.hasAttribute("data-score")) return editLeague(function (lg) {
      if (!isFinite(Number(v)) || v === "") return;
      var key = t.getAttribute("data-score");
      // The settings only some leagues have are held to their limit here, as normalizeLeague would otherwise drop them.
      var most = key === C.TE_PREMIUM_KEY ? 10 : C.EXTRA_SCORING.indexOf(key) !== -1 ? C.extraLimit(key) : Infinity;
      lg.scoring[key] = Math.max(-most, Math.min(most, Number(v)));
      lg.scoringLabel = C.scoringLabel(lg.scoring);
    }, true);
    var f = t.getAttribute("data-lg");
    if (f === "name") return editLeague(function (lg) { lg.name = v; });
    if (f === "minBid") return editLeague(function (lg) { lg.minBid = Number(v); });
    if (f === "me") { app.state.me = Number(v); return commit(); }
    if (f === "budget") {
      return editLeague(function (lg) {
        var n = Math.floor(Number(v));
        if (!(n >= 1)) return;
        // Teams still on the old default follow it; a changed budget stays.
        lg.teams.forEach(function (tm) { if (tm.budget === lg.budget) tm.budget = n; });
        lg.budget = n;
      });
    }
    if (f === "teamCount") {
      var n = Math.floor(Number(v));
      if (!(n >= 2 && n <= 32) || n === app.state.league.teams.length) return render();
      if (isSnakeDraft()) return snakeTeamCount(n);
      var lost = app.state.picks.filter(function (p) { return p[1] >= n; }).length;
      if (lost && !confirmed("teams" + n, "Removing teams drops their " + lost + " recorded sales. Enter the number again to confirm.")) return;
      app.state.picks = app.state.picks.filter(function (p) { return p[1] < n; });
      if (app.state.me >= n) app.state.me = 0;
      return editLeague(function (lg) {
        while (lg.teams.length < n) lg.teams.push({ name: "Team " + (lg.teams.length + 1), budget: lg.budget });
        lg.teams.length = n;
      });
    }
  }

  function onKey(e) {
    var t = e.target, tag = t && t.tagName;
    var help = $("help");
    if (doc.querySelector("dialog[open]")) return;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
      if (t.id === "q") {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); move(e.key === "ArrowDown" ? 1 : -1); }
        else if (e.key === "Enter") { e.preventDefault(); var first = visibleKeys()[0]; if (first) { setUp(null); select(first, true); } t.blur(); }
        else if (e.key === "Escape") { e.preventDefault(); app.q = ""; t.blur(); recompute(); render(); }
      } else if (t.id === "sold-price") {
        if (e.key === "Enter") { e.preventDefault(); if (e.repeat) return; if (app.buyer == null) focusField("sold-tm"); else saveSale(); }
        else if (e.key === "Escape") { e.preventDefault(); t.blur(); }
      } else if (t.id === "league-ref" && e.key === "Enter") { e.preventDefault(); fetchLeague(); }
      else if (t.id === "open-link" && e.key === "Enter") { e.preventDefault(); openLink(t.value); }
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (!app.state) return; // shortcuts read state; ignore keys until data loads (JEG-2039)
    var k = e.key, lower = k.length === 1 ? k.toLowerCase() : k;
    if (k === "?") { e.preventDefault(); return help.showModal(); }
    var snake = isSnakeDraft();
    // A held Enter must not press a snake button (or confirm) over and over.
    if (e.repeat && k === "Enter" && (snake || (t && /^snake-/.test(t.id)))) { e.preventDefault(); return; }
    if (lower === "b") return setView("board");
    if (lower === "v") return setView("values");
    if (lower === "r") return setView("roster");
    if (lower === "z") return setView("sold");
    if (lower === "t") return setView("rosters");
    if (lower === "l") return setView("setup");
    if (lower === "g" && !isSnakeDraft()) return setView("gameplan");
    if (app.view !== "board") return;
    if (k === "ArrowDown") { e.preventDefault(); return move(1); }
    if (k === "ArrowUp") { e.preventDefault(); return move(-1); }
    if (k === "PageDown") { e.preventDefault(); return move(10); }
    if (k === "PageUp") { e.preventDefault(); return move(-10); }
    if (k === "Home") { e.preventDefault(); return move(-100000); }
    if (k === "End") { e.preventDefault(); return move(100000); }
    if (k === "/") { e.preventDefault(); var q = $("q"); if (q) { q.focus(); q.select(); } return; }
    if (snake) return snakeKey(e, tag, lower);
    if (lower === "u") return undo();
    if (/^\d$/.test(k) && app.sel) { e.preventDefault(); setBid(app.bid + k); focusField("sold-price"); $("sold-price").setSelectionRange(9, 9); }
  }

  function bind() {
    if (app.bound) return;
    app.bound = true;
    if (root.DraftCard) { root.DraftCard.initInfoPop(doc); root.DraftCard.initFields(doc, Object.assign({}, FIELDS, Dr.fields, Ke.fields)); }
    Dr.bind();
    Ke.bind();
    Ro.bind();
    Le.bind();
    doc.addEventListener("click", onClick);
    doc.addEventListener("input", onInput);
    doc.addEventListener("change", onChange);
    doc.addEventListener("keydown", onKey);
    // Commit analyst paste to the saved link when the textarea loses focus.
    doc.addEventListener("focusout", function (e) {
      if (e.target && e.target.id === "analyst-paste") saveLink();
    });
    root.addEventListener("hashchange", function () {
      var signIn = Le.redirect(), token = /(?:^#|&)s=([^&]*)/.exec(root.location.hash);
      if (signIn) { setView("setup"); Le.finish(); if (!token && app.token) root.history.replaceState(null, "", linkUrl()); }
      // Only the fragment changed, so the page's own ?beta= still applies.
      if (token && token[1] !== app.token) openLink(root.location.hash, true);
    });
  }

  function init(opts) {
    var o = opts || root.DRAFT_PREVIEW || {};
    app.now = o.now == null ? null : o.now;
    app.preview = !!o.preview;
    if (!Dr) Dr = root.DraftDrafted.create({ app: app, esc: esc, player: player, commit: function () { return commit(); }, render: render, playerItems: nomItems });
    if (!Ke) Ke = root.DraftKeepers.create({ app: app, esc: esc, player: player, commit: function () { return commit(); }, render: render, playerItems: nomItems, shared: Dr.shared, pickLabel: pickLabel });
    if (!Ro) Ro = root.DraftRosters.create({ app: app, esc: esc, player: player, render: render, pickLabel: pickLabel, clash: function () { return snakeClash(app.seats) !== -1; } });
    if (!Gp && root.DraftGameplanScreen) Gp = root.DraftGameplanScreen.create({ app: app, draft: function () { return Le && Le.current(); } });
    if (!Po && root.DraftPosts) Po = root.DraftPosts.create({ app: app, esc: esc, player: player, on: newsOn });
    if (!Le) Le = root.DraftLeagues.create({ app: app, esc: esc, player: player, plural: plural, latest: latestSave, replace: replaceDraft, setView: setView, beta: currentBeta, moved: function () { if (Gp) Gp.stored(); },
      setBeta: function (text) { app.flags = F.fromQuery(text); recompute(); render(); saveLink(); } });
    Le.redirect(); // first: a sign-in link's tokens leave the address before anything reads it
    // Flags in the fragment (a preview link) win over ?beta=.
    var fragBeta = F && root.location ? F.betaFromLink(root.location.hash) : null;
    app.flags = F && root.location ? F.fromQuery(fragBeta !== null ? fragBeta : new URLSearchParams(root.location.search).get("beta")) : null;
    bind();
    app.ready = loadData(o).then(function () { return loadState(o); }).then(function (token) {
      Le.begin(token);
      rebuild();
      render();
      return saveLink();
    }).then(function () { Le.start(); return app; }, fatal);
    DraftApp.ready = app.ready;
    return app.ready;
  }

  var DraftApp = { init: init, app: app, ready: null, select: function (key) { app.sel = null; select(key, true); },
    openLink: openLink, linkUrl: linkUrl,
    // Exposed for unit tests (JEG-2131).
    migrateStateKeys: migrateStateKeys,
    // Exposed for unit tests (JEG-2291): sell(teamIndex) and setBid(str).
    sell: sell, setBid: setBid };
  root.DraftApp = DraftApp;
  if (typeof module !== "undefined" && module.exports) module.exports = { migrateStateKeys: migrateStateKeys };
})(typeof globalThis !== "undefined" ? globalThis : this);
