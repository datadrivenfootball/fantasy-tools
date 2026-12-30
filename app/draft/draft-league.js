// League settings loader for the DDF auction draft tool (JEG-1672, Phase 1
// child of JEG-1667). Reads league settings from Sleeper (public API) or ESPN
// (public read endpoint) and falls back to a paste parser for Yahoo or private
// leagues. Pure; no DOM; UMD (browser: window.DraftLeague, Node: require).
//
// API:
//   parseRef(text)             -> {platform, id, season?} or null
//   settingsUrl(ref)           -> string URL for the platform settings page
//   load(ref, {fetch, season}) -> Promise<{ok, league, season?} | {ok:false, code, settingsUrl, message}>
//   fromSleeper(lg, users, drafts, rosters) -> league (pure converter)
//   fromEspn(json)             -> league (pure converter)
//   parsePaste(text)           -> {ok, platform, league, found, missing, unread}
//
// League shape:
//   {platform, leagueId, name, teams:[{name, budget}], budget, minBid,
//    slots:{QB,RB,WR,TE,FLEX,SUPERFLEX,K,DST,BN},
//    scoring:{pass_yds,pass_tds,ints,rush_yds,rush_tds,rec,rec_yds,rec_tds,fum_lost},
//    scoringLabel, notes:[],
//    draft (fromSleeper, fromEspn): {type: "snake"|"linear"|"auction"|"", order:
//      [team index per round-1 pick] or null, reversal: third round reversed,
//      note: why there is no order, or what to check}}
//
// Plain GETs only: no cookies, tokens, or custom auth headers are ever sent.
(function (root) {
  "use strict";

  // ---- defaults -------------------------------------------------------

  var DEFAULT_SCORING = {
    pass_yds: 0.04, pass_tds: 4, ints: -2,
    rush_yds: 0.1,  rush_tds: 6,
    rec: 0,         rec_yds: 0.1, rec_tds: 6,
    fum_lost: -2
  };

  var DEFAULT_SLOTS = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, SUPERFLEX: 0, K: 1, DST: 1, BN: 6 };

  // TE premium: extra points per reception for tight ends (JEG-1838). Same
  // key as Sleeper and the engine; kept only when it is not 0.
  var TE_PREMIUM_KEY = "bonus_rec_te";
  function _tePremiumValue(v) {
    v = Math.round(Number(v) * 1e6) / 1e6;
    return isFinite(v) && v !== 0 && Math.abs(v) <= 10 ? v : null;
  }
  // A nonzero premium outside -10..10 is read and listed, never dropped without a word.
  function _tePremiumOutOfRange(v) {
    v = Math.round(Number(v) * 1e6) / 1e6;
    return isFinite(v) && Math.abs(v) > 10;
  }

  // ---- parseRef -------------------------------------------------------

  // Accepts league URLs from each platform and bare IDs.
  // Bare 17+ digit number = Sleeper; shorter all-digit = ESPN.
  function parseRef(text) {
    var t = String(text || "").trim();
    if (!t) return null;

    // Sleeper URL: sleeper.com/leagues/<id> or sleeper.app/leagues/<id>
    var m = /sleeper\.(?:com|app)\/leagues\/(\d{6,20})/i.exec(t);
    if (m) return { platform: "sleeper", id: m[1] };

    // ESPN URL: fantasy.espn.com/football/...?leagueId=<id>[&seasonId=<year>]
    m = /fantasy\.espn\.com\/football\/[^#]*?[?&]leagueId=(\d+)/i.exec(t);
    if (m) {
      var ref = { platform: "espn", id: m[1] };
      var sy = /[?&]seasonId=(\d{4})/i.exec(t);
      if (sy) ref.season = sy[1];
      return ref;
    }

    // Yahoo URL: football.fantasysports.yahoo.com/f1/<id>
    m = /football\.fantasysports\.yahoo\.com\/f1\/(\d+)/i.exec(t);
    if (m) return { platform: "yahoo", id: m[1] };

    // Bare ID: 17+ digits = Sleeper; shorter all-digit = ESPN
    var bare = t.replace(/[?#].*$/, "").replace(/\/+$/, "").trim();
    if (/^\d+$/.test(bare)) {
      if (bare.length >= 17) return { platform: "sleeper", id: bare };
      if (bare.length >= 3)  return { platform: "espn",    id: bare };
    }

    return null;
  }

  // ---- settingsUrl ----------------------------------------------------

  function settingsUrl(ref) {
    if (!ref) return null;
    var id = String(ref.id || "");
    switch (ref.platform) {
      case "espn":    return "https://fantasy.espn.com/football/league/settings?leagueId=" + id + (ref.season ? "&seasonId=" + ref.season : "");
      case "yahoo":   return "https://football.fantasysports.yahoo.com/f1/" + id + "/settings";
      case "sleeper": return "https://sleeper.com/leagues/" + id + "/settings";
    }
    return null;
  }

  // ---- load -----------------------------------------------------------

  // Fetches league settings from the platform's public read API.
  // opts.fetch: injectable fetch (required for Node; default globalThis.fetch)
  // opts.season: year string for ESPN. Default: the link's season; with none, the
  // calendar year, then the year before when ESPN has no such league yet (JEG-2250).
  // Plain GETs only; no credentials, cookies or custom headers are sent.
  function load(ref, opts) {
    opts = opts || {};
    if (!ref || !ref.platform) return Promise.resolve({ ok: false, code: "notfound", settingsUrl: null, message: "No league reference" });
    var su = settingsUrl(ref);

    if (ref.platform === "yahoo") {
      return Promise.resolve({ ok: false, code: "paste", settingsUrl: su, message: "Yahoo requires sign-in; paste your league settings instead." });
    }

    var fetch = opts.fetch || (typeof globalThis !== "undefined" && globalThis.fetch);
    if (!fetch) return Promise.resolve({ ok: false, code: "network", settingsUrl: su, message: "fetch is not available; pass opts.fetch" });

    if (ref.platform === "sleeper") return _loadSleeper(ref, fetch, su);
    if (ref.platform === "espn")    return _loadEspn(ref, fetch, su, opts);

    return Promise.resolve({ ok: false, code: "notfound", settingsUrl: su, message: "Unknown platform" });
  }

  function _get(fetch, url) {
    // Plain GET; no credentials, tokens or custom auth headers.
    return fetch(url).then(function (r) {
      return { status: r.status, json: function () { return r.json(); } };
    });
  }

  function _loadSleeper(ref, fetch, su) {
    var base = "https://api.sleeper.app/v1/league/" + ref.id;
    var lgP    = _get(fetch, base);
    var usersP = _get(fetch, base + "/users");
    var draftsP = _get(fetch, base + "/drafts");
    var rostersP = _get(fetch, base + "/rosters");

    return Promise.all([lgP, usersP, draftsP, rostersP]).then(function (results) {
      var lgR = results[0], usR = results[1], drR = results[2], roR = results[3];

      if (lgR.status === 404) return { ok: false, code: "notfound", settingsUrl: su, message: "Sleeper league not found." };
      if (lgR.status !== 200) return { ok: false, code: "network",  settingsUrl: su, message: "Sleeper returned HTTP " + lgR.status };

      return lgR.json().then(function (lg) {
        if (!lg || !lg.league_id) return { ok: false, code: "notfound", settingsUrl: su, message: "Sleeper returned no league data." };

        var usersP2 = usR.status === 200 ? usR.json() : Promise.resolve([]);
        var draftsP2 = drR.status === 200 ? drR.json() : Promise.resolve([]);
        var rostersP2 = roR.status === 200 ? roR.json() : Promise.resolve([]);

        return Promise.all([usersP2, draftsP2, rostersP2]).then(function (ud) {
          var league = fromSleeper(lg, ud[0] || [], ud[1] || [], ud[2] || []);
          return { ok: true, league: league };
        });
      });
    }).catch(function (e) {
      return { ok: false, code: "network", settingsUrl: su, message: "Network error: " + (e && e.message || e) };
    });
  }

  // ESPN answers 404 for a league its owner has not renewed for that season, and
  // 401 for a private one (checked live 2026-12-27), so only a 404 tries the next.
  function _loadEspn(ref, fetch, su, opts) {
    var year = new Date().getFullYear(), named = opts.season || ref.season;
    var seasons = named ? [String(named)] : [String(year), String(year - 1)];

    function read(i) {
      var season = seasons[i];
      var url = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/" +
        season + "/segments/0/leagues/" + ref.id + "?view=mSettings&view=mTeam";
      return _get(fetch, url).then(function (r) {
        if (r.status === 404 && i + 1 < seasons.length) return read(i + 1);
        if (r.status === 401 || r.status === 403) return { ok: false, code: "private", settingsUrl: settingsUrl({ platform: "espn", id: ref.id, season: season }), message: "ESPN league is private; paste your league settings instead." };
        if (r.status === 404) return { ok: false, code: "notfound", settingsUrl: su, message: "ESPN league not found for " + seasons.join(" or ") + "." };
        if (r.status !== 200) return { ok: false, code: "network",  settingsUrl: su, message: "ESPN returned HTTP " + r.status };

        return r.json().then(function (json) {
          return { ok: true, league: fromEspn(json), season: season };
        });
      });
    }

    return read(0).catch(function (e) {
      return { ok: false, code: "network", settingsUrl: su, message: "Network error: " + (e && e.message || e) };
    });
  }

  // ---- fromSleeper ----------------------------------------------------

  // Sleeper scoring_settings keys -> engine keys.
  var SLEEPER_SCORING = {
    pass_yd:  "pass_yds",
    pass_td:  "pass_tds",
    pass_int: "ints",   // stored as negative in Sleeper
    rush_yd:  "rush_yds",
    rush_td:  "rush_tds",
    rec:      "rec",
    rec_yd:   "rec_yds",
    rec_td:   "rec_tds",
    fum_lost: "fum_lost"  // stored as negative in Sleeper
  };

  // Player-offense scoring keys with no engine key (bonus_rec_te, rec_fd,
  // pass_2pt, bonus_rush_yd_100, ...). Defense, IDP and kicker keys are not
  // player scoring here.
  var SLEEPER_OFFENSE_UNREAD = /^(pass|rush|rec|bonus_(pass|rush|rec))_|^rec_|^fum$/;

  // Sleeper roster_positions tokens -> slot key.
  // FLEX covers all RB/WR/TE flex types Sleeper uses.
  function _sleeperSlots(positions) {
    var slots = { QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 0 };
    var FLEX_TOKENS = ["FLEX", "WRRB_FLEX", "REC_FLEX", "WRTE_FLEX", "RBTE_FLEX"];
    (positions || []).forEach(function (p) {
      if (p === "QB") slots.QB++;
      else if (p === "RB") slots.RB++;
      else if (p === "WR") slots.WR++;
      else if (p === "TE") slots.TE++;
      else if (FLEX_TOKENS.indexOf(p) >= 0) slots.FLEX++;
      else if (p === "SUPER_FLEX") slots.SUPERFLEX++;
      else if (p === "K") slots.K++;
      else if (p === "DEF") slots.DST++;
      else if (p === "BN") slots.BN++;
      // IR ignored per spec
    });
    return slots;
  }

  // An order is used only when it names every team exactly once.
  function _fullOrder(order, n) {
    var seen = {};
    return n > 0 && order.length === n && order.every(function (t) {
      if (!(t >= 0 && t < n) || seen[t]) return false;
      return (seen[t] = true);
    }) ? order : null;
  }

  // Sleeper's draft: draft_order is {user id: slot}; slot_to_roster_id, when
  // the answer has it, also covers rosters nobody has claimed. teams[i] is
  // rosterList[i]. reversal_round 3 is third-round reversal.
  function _sleeperDraft(draft, rosterList, n) {
    var d = draft || {}, set = d.settings || {}, order = [], reversal = Number(set.reversal_round) || 0;
    var out = { type: String(d.type || ""), order: null, reversal: reversal === 3, note: "" };
    if (out.type !== "snake") {
      if (out.type === "linear") out.note = "Sleeper has this as a linear draft (the same order every round), which this board does not do.";
      return out;
    }
    var bySlot = {}, byUser = d.draft_order || {}, bySlotRoster = d.slot_to_roster_id || {};
    rosterList.forEach(function (r, i) {
      [r.owner_id].concat(Array.isArray(r.co_owners) ? r.co_owners : []).forEach(function (u) {
        var slot = u == null ? 0 : Number(byUser[String(u)]);
        if (slot > 0 && bySlot[slot] === undefined) bySlot[slot] = i;
      });
    });
    Object.keys(bySlotRoster).forEach(function (slot) {
      rosterList.forEach(function (r, i) { if (String(r.roster_id) === String(bySlotRoster[slot])) bySlot[slot] = i; });
    });
    for (var s = 1; s <= n; s++) order.push(bySlot[s] === undefined ? -1 : bySlot[s]);
    out.order = _fullOrder(order, n);
    if (!out.order) out.note = Object.keys(bySlot).length ? "Sleeper's draft order does not cover every team yet." : "The draft order is not set on Sleeper yet.";
    else if (reversal && reversal !== 3) out.note = "Sleeper reverses round " + reversal + ", which this board does not do.";
    return out;
  }

  // ESPN's draft: pickOrder lists team ids. With orderType DRAFT_START the
  // order is drawn when the draft begins, so until then pickOrder is a
  // placeholder and is not used.
  function _espnDraft(draftS, jsonTeams) {
    var type = String(draftS.type || "").toLowerCase(), out = { type: type, order: null, reversal: false, note: "" };
    if (type !== "snake") return out;
    if (draftS.orderType === "DRAFT_START") { out.note = "ESPN draws this league's order when the draft starts."; return out; }
    var ids = jsonTeams.map(function (t) { return String(t && t.id); });
    out.order = _fullOrder((Array.isArray(draftS.pickOrder) ? draftS.pickOrder : []).map(function (id) { return ids.indexOf(String(id)); }), ids.length);
    if (!out.order) out.note = "The draft order is not set on ESPN yet.";
    return out;
  }

  // Convert Sleeper API responses to the league shape.
  // lg: /v1/league/<id>; users: /v1/league/<id>/users;
  // drafts: /v1/league/<id>/drafts
  // rosters: /v1/league/<id>/rosters (optional; names the teams).
  function fromSleeper(lg, users, drafts, rosters) {
    if (!lg) lg = {};
    var sc = lg.scoring_settings || {};
    var settings = lg.settings || {};

    // Scoring
    var scoring = {};
    Object.keys(SLEEPER_SCORING).forEach(function (k) {
      var engineKey = SLEEPER_SCORING[k];
      var v = sc[k];
      scoring[engineKey] = (typeof v === "number" && isFinite(v)) ? v : DEFAULT_SCORING[engineKey];
    });

    var provenance = {};
    var tePremium = _tePremiumValue(sc[TE_PREMIUM_KEY]);
    if (tePremium !== null) { scoring[TE_PREMIUM_KEY] = tePremium; provenance["scoring." + TE_PREMIUM_KEY] = "imported"; }
    var tePremiumNote = _tePremiumOutOfRange(sc[TE_PREMIUM_KEY]) ? TE_PREMIUM_KEY + " " + sc[TE_PREMIUM_KEY] + " (read, not applied: outside -10 to 10)" : null;

    // Slots
    var slots = _sleeperSlots(lg.roster_positions);

    // Budget from drafts[0].settings.budget if present, else 200
    var budget = 200;
    var draftArr = Array.isArray(drafts) ? drafts : [];
    if (draftArr.length > 0) {
      var draftBudget = draftArr[0].settings && Number(draftArr[0].settings.budget);
      if (isFinite(draftBudget) && draftBudget > 0) budget = draftBudget;
    }

    // Teams: the count is the league's roster count, not its members.
    // /users lists only members who joined, plus co-owners, so a 12-team
    // league with 8 joined reads 8 and a co-owner adds one. Each roster is
    // named from its owner; an unclaimed roster is "Team N".
    var userList = Array.isArray(users) ? users : [];
    var rosterList = (Array.isArray(rosters) ? rosters : []).filter(function (r) { return r && r.roster_id != null; })
      .sort(function (a, b) { return Number(a.roster_id) - Number(b.roster_id); });
    var byUser = {};
    userList.forEach(function (u) { if (u && u.user_id != null) byUser[String(u.user_id)] = u; });
    function userName(u) {
      var md = (u && u.metadata) || {};
      return String((typeof md.team_name === "string" && md.team_name.trim()) || (u && u.display_name) || "").trim();
    }
    var n = Number(lg.total_rosters || settings.num_teams) || rosterList.length || userList.length;
    var teams = [];
    for (var i = 0; i < n; i++) {
      var roster = rosterList[i];
      var owner = roster && roster.owner_id != null ? byUser[String(roster.owner_id)] : null;
      // Without rosters, members name the teams only when they match the count one to one.
      if (!rosterList.length && userList.length === n) owner = userList[i];
      teams.push({ name: userName(owner) || "Team " + (i + 1), budget: budget });
    }

    // Scoring the engine has no key for (bonuses, first downs, 2-point
    // conversions) is read and listed, not applied. TE premium is applied.
    var notes = [];
    Object.keys(sc).sort().forEach(function (k) {
      if (SLEEPER_SCORING[k] || k === TE_PREMIUM_KEY || !SLEEPER_OFFENSE_UNREAD.test(k)) return;
      var v = sc[k];
      if (typeof v === "number" && isFinite(v) && v !== 0) notes.push(k + " " + v + " (read, not applied)");
    });
    if (tePremiumNote) notes.push(tePremiumNote);

    var recVal = typeof sc.rec === "number" ? sc.rec : 0;
    var scoringLabel = recVal >= 0.75 ? "PPR" : recVal >= 0.25 ? "Half PPR" : "Standard";
    if (_isCustomScoring(scoring, recVal)) scoringLabel = "Custom";

    return {
      platform: "sleeper",
      draft: _sleeperDraft(draftArr[0], rosterList, n),
      leagueId: String(lg.league_id || ""),
      name: lg.name || "",
      teams: teams,
      budget: budget,
      minBid: 1,
      slots: slots,
      scoring: scoring,
      scoringLabel: scoringLabel,
      notes: notes,
      provenance: provenance
    };
  }

  // ---- fromEspn -------------------------------------------------------

  // ESPN lineup slot IDs -> league slot keys.
  var ESPN_SLOTS = {
    "0":  "QB",
    "2":  "RB",
    "4":  "WR",
    "6":  "TE",
    "7":  "SUPERFLEX",  // OP = Offensive Player (all skill positions)
    "16": "DST",
    "17": "K",
    "20": "BN",
    "3":  "FLEX",       // RB/WR (the engine has one FLEX key; the settings-page reader maps it the same way)
    "5":  "FLEX",       // WR/TE
    "23": "FLEX"        // RB/WR/TE
    // Not counted: 21 IR, 8-15 and 24 defensive players (IDP, not valued), 25 Rookie.
    // Same IDs as the live reader, app/next/espn-import.js SLOT.
  };

  // ESPN stat IDs -> engine scoring keys.
  // isReversal: true means the stat's points subtract (penalty).
  var ESPN_STAT = {
    3:  "pass_yds",
    4:  "pass_tds",
    20: "ints",       // INTs thrown; isReversal flips sign
    24: "rush_yds",
    25: "rush_tds",
    42: "rec_yds",
    53: "rec",        // a reception (app/next/espn-import.js REC_STAT)
    43: "rec_tds",
    72: "fum_lost"    // fumbles lost; isReversal flips sign
  };

  // Convert ESPN API mSettings+mTeam response to the league shape.
  function fromEspn(json) {
    if (!json) json = {};
    var settings  = json.settings || {};
    var draftS    = settings.draftSettings || {};
    var rosterS   = settings.rosterSettings || {};
    var scoringS  = settings.scoringSettings || {};
    var slotCounts = rosterS.lineupSlotCounts || {};

    // Budget
    var budget = Number(draftS.auctionBudget) || 200;

    // Slots
    var slots = { QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 0 };
    Object.keys(slotCounts).forEach(function (k) {
      var key = ESPN_SLOTS[k];
      if (key && slots[key] !== undefined) slots[key] += Number(slotCounts[k]) || 0;
    });

    // Scoring
    var scoring = {};
    var notes = [], provenance = {};
    Object.keys(DEFAULT_SCORING).forEach(function (k) { scoring[k] = DEFAULT_SCORING[k]; });
    (scoringS.scoringItems || []).forEach(function (item) {
      if (!item) return;
      var engineKey = ESPN_STAT[item.statId];
      var pts = Number(item.points);
      // Offense stats the engine has no key for (bonuses, 2-point, first
      // downs; IDs below 74) are read and listed, not applied.
      if (!engineKey) {
        if (Number(item.statId) < 74 && isFinite(pts) && pts !== 0) notes.push("ESPN stat " + item.statId + " " + pts + " (read, not applied)");
        return;
      }
      if (!isFinite(pts)) return;
      // isReversal: true means the event subtracts; negate the value.
      scoring[engineKey] = item.isReversal ? -pts : pts;
      // Position overrides: TE premium is stat 53 with slot 6, applied as the
      // TE rate less the base rate. Any other override is read, not applied.
      var ov = item.pointsOverrides || {};
      Object.keys(ov).sort().forEach(function (slotId) {
        var v = Number(ov[slotId]);
        // Equal to the base rate changes nothing; 0 is kept (it removes the points for that position).
        if (!isFinite(v) || v === pts) return;
        if (engineKey === "rec" && slotId === "6" && !item.isReversal) {
          var premium = _tePremiumValue(v - pts);
          if (premium !== null) { scoring[TE_PREMIUM_KEY] = premium; provenance["scoring." + TE_PREMIUM_KEY] = "imported"; return; }
          if (Math.round((v - pts) * 1e6) === 0) return; // rounds to no premium
        }
        notes.push(engineKey + " for " + (ESPN_SLOTS[slotId] || "slot " + slotId) + " " + v + " (read, not applied)");
      });
    });

    // Teams
    var teams = (Array.isArray(json.teams) ? json.teams : []).map(function (t) {
      var name = ((t.location || "") + " " + (t.nickname || "")).trim() || t.abbrev || "Team";
      return { name: name, budget: budget };
    });

    var recVal = scoring.rec;
    var scoringLabel = recVal >= 0.75 ? "PPR" : recVal >= 0.25 ? "Half PPR" : "Standard";
    if (_isCustomScoring(scoring, recVal)) scoringLabel = "Custom";

    return {
      platform: "espn",
      draft: _espnDraft(draftS, Array.isArray(json.teams) ? json.teams : []),
      leagueId: json.id !== undefined ? String(json.id) : null,
      name: settings.name || "",
      teams: teams,
      budget: budget,
      minBid: 1,
      slots: slots,
      scoring: scoring,
      scoringLabel: scoringLabel,
      notes: notes,
      provenance: provenance
    };
  }

  // ---- parsePaste -----------------------------------------------------

  // Detect platform from paste content and dispatch to the right reader.
  // opts.rows: player rows [{player_key, name, pos, team}] for the rosters-page
  // reader (a rosters page is read only when no settings page is found).
  function parsePaste(text, opts) {
    var t = String(text || "");
    var none = { ok: false, platform: null, league: null, found: [], missing: [], unread: [] };
    if (!t.trim()) return none;

    var platform = _detectPlatform(t);
    var res = platform === "espn" ? _parseEspnPaste(t)
      : platform === "yahoo" ? _parseYahooPaste(t)
      : platform === "sleeper" ? _parseSleeperPaste(t) : null;
    if (res && res.ok) return res;
    return _parseRostersPaste(t, opts && opts.rows) || res || none;
  }

  // The live site's league reader (app/next/league-paste.js over
  // app/v2/roster-paste.js and app/next/rosterparse.js), or null.
  function _leagueReader() {
    if (root.DDF && root.DDF.leaguePaste && root.DDFRosterPaste) return root.DDF.leaguePaste;
    if (typeof require !== "function" || typeof module === "undefined") return null;
    try {
      if (!root.window) root.window = root; // rosterparse.js attaches to window
      root.DDFRosterPaste = root.DDFRosterPaste || require("../v2/roster-paste.js");
      require("../next/rosterparse.js");
      return require("../next/league-paste.js");
    } catch (e) { return null; }
  }

  // A league rosters page instead of a settings page: the live reader gives
  // the team names and the roster slots the page shows on every team.
  // Scoring and budget are not on a rosters page, so they keep the defaults
  // and are listed as missing. A slot the reader could not settle (teams
  // show different counts) is listed as missing too, never guessed.
  function _parseRostersPaste(text, rows) {
    var reader = _leagueReader();
    if (!reader || !rows || !rows.length) return null;
    var read = reader.read(text, rows);
    if (!read || !read.ok || !read.teams || read.teams.length < 2) return null;
    var inferred = (read.pasteSettings && read.pasteSettings.roster) || {};
    var slots = {}, found = ["teams (" + read.teams.length + ")", "team names"], missing = [];
    ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BN"].forEach(function (k) {
      var v = inferred[k === "BN" ? "BENCH" : k];
      if (v === null || v === undefined) { missing.push("slots." + k); return; }
      slots[k] = v; found.push(v + " " + k);
    });
    var site = ["espn", "yahoo", "sleeper"].indexOf(read.site) !== -1 ? read.site : "manual";
    var out = _buildPasteResult(site, slots, {}, null, 1, read.teams.length, (read.league && read.league.leagueName) || "",
      found, missing, [], []);
    out.league.teams = read.teams.map(function (t, i) { return { name: t.name || "Team " + (i + 1), budget: out.league.budget }; });
    out.missing = out.missing.filter(function (m) { return m.indexOf("scoring.") !== 0; }).concat(["scoring"]);
    out.ok = true;
    Object.keys(slots).forEach(function (k) { out.league.provenance["slot." + k] = "assumed"; });
    out.source = "rosters";
    return out;
  }

  function _detectPlatform(text) {
    var lower = text.toLowerCase();
    // Yahoo's own page words come first: its settings page also says
    // "Defense/Special Teams", which is otherwise an ESPN marker.
    if (/yahoo default value|salary cap draft budget|yahoo sports fantasy football/i.test(text)) return "yahoo";
    // ESPN: "passing yards (py)" or "defense/special teams" or "scoring type" (ESPN-only label)
    if (/passing yards.*\bpy\b|rushing yards.*\bry\b|defense\/special teams|scoring type/i.test(text)) return "espn";
    // ESPN: "interceptions thrown" or "passing touchdowns (ptd)" label patterns
    if (/interceptions thrown|passing touchdowns.*ptd/i.test(text)) return "espn";
    // Sleeper: "Auction (Linear)" is Sleeper-specific draft-type label
    if (/auction \(linear\)/i.test(text)) return "sleeper";
    // Sleeper: SUPER_FLEX in roster positions (Sleeper uses underscore; Yahoo uses W/R/T)
    if (/SUPER_FLEX/.test(text)) return "sleeper";
    // Yahoo: "salary cap" or W/R/T roster format
    if (/salary cap/i.test(text)) return "yahoo";
    if (/W\/R\/T/.test(text) && /roster positions/i.test(text)) return "yahoo";
    // "Scoring" section with PPR label: check for Sleeper-specific scoring labels first
    if (/full point per reception|1\.0 ppr/i.test(text)) return "sleeper";
    if (/^scoring$/im.test(text) && /ppr|half point|half-point/i.test(text)) return "yahoo";
    return null;
  }

  // ---- ESPN paste parser -----------------------------------------------

  // The real League Settings page (select all, copy): a label on one line and
  // its value on the next; the roster table as "Quarterback (QB)", starters,
  // maximum; scoring as "Passing Yards (PY)0.04" under Passing / Rushing /
  // Receiving / Kicking / Team Defense / Miscellaneous headings.
  var ESPN_PAGE_SLOT = { QB: "QB", RB: "RB", WR: "WR", TE: "TE", FLEX: "FLEX", "RB/WR": "FLEX", "WR/TE": "FLEX",
    SFLEX: "SUPERFLEX", OP: "SUPERFLEX", "D/ST": "DST", K: "K", BE: "BN" };
  var ESPN_PAGE_IGNORED_SLOT = { IR: 1 };
  var ESPN_PAGE_STAT = { PY: "pass_yds", PTD: "pass_tds", RY: "rush_yds", RTD: "rush_tds", REC: "rec", REY: "rec_yds",
    RETD: "rec_tds", FUML: "fum_lost" };
  var ESPN_PAGE_SECTIONS = ["passing", "rushing", "receiving", "kicking", "team defense / special teams", "miscellaneous",
    "head coach", "punting", "defensive players"];

  function _isEspnSettingsPage(text) {
    return /^Position\s+Starters\s+Maximums\s*$/m.test(text) || /^.+\([A-Z0-9]{2,8}\)-?(?:\d+\.?\d*|\.\d+)\s*$/m.test(text);
  }

  function _parseEspnSettingsPage(text) {
    var lines = text.split(/\n/).map(function (l) { return l.replace(/\s+/g, " ").trim(); });
    var found = [], missing = [], unread = [], notes = [];
    var slots = {}, scoring = {};
    var budget = null, teams = null, leagueName = null, section = null, sawScoring = false;
    var opposing = [], teamLines = [];
    var next = function (i) { return i + 1 < lines.length ? lines[i + 1] : ""; };

    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (!line) continue;
      var lower = line.toLowerCase();

      if (lower === "opposing teams") {
        // "Team Name (ABBR)" then the member's name, until "Get Another Team".
        for (var j = i + 1; j < lines.length && !/^get another team$/i.test(lines[j]) && !/^league settings/i.test(lines[j]); j++) {
          var opp = lines[j].match(/^(.+) \([^()]{1,6}\)$/);
          if (opp) opposing.push(opp[1]);
        }
        continue;
      }
      if (lower === "league name" && next(i)) { leagueName = next(i); found.push("name"); i++; continue; }
      if (lower === "number of teams" && /^\d+$/.test(next(i))) { teams = Number(next(i)); found.push("teams"); i++; continue; }
      // "Salary Cap" is also the Draft Type's value; the budget is the one followed by a number.
      if ((lower === "salary cap" || lower === "auction budget") && /^\$?\d+$/.test(next(i))) {
        budget = Number(next(i).replace("$", "")); found.push("budget"); i++; continue;
      }
      if (/^\d{4} keepers per team$/.test(lower) && /^\d+$/.test(next(i)) && Number(next(i)) > 0) {
        if (!notes.some(function (n) { return n.indexOf("Keepers:") === 0; })) {
          notes.push("Keepers: up to " + next(i) + " per team (" + line.slice(0, 4) + "); open the Keepers card on Setup to add them");
        }
        i++; continue;
      }

      var slot = line.match(/^.+ \(([A-Z/]+)\)$/);
      if (slot && /^\d+$/.test(next(i)) && section === null) {
        var count = Number(next(i)), key = ESPN_PAGE_SLOT[slot[1]];
        if (key) { slots[key] = (slots[key] || 0) + count; if (count > 0 || key === slot[1]) found.push(count + " " + slot[1]); }
        else if (count > 0 && !ESPN_PAGE_IGNORED_SLOT[slot[1]]) { notes.push(line + ": " + count + " (slot not supported)"); unread.push(line + " " + count); }
        i += 2; // starters, then the maximum
        continue;
      }

      if (lower === "scoring") { sawScoring = true; continue; }
      if (sawScoring && ESPN_PAGE_SECTIONS.indexOf(lower) !== -1) { section = lower; continue; }
      if (lower === "teams and divisions settings") {
        section = "done";
        for (var t = i + 1; t < lines.length && !/^player rules$/i.test(lines[t]); t++) if (lines[t]) teamLines.push(lines[t]);
        continue;
      }
      var stat = line.match(/^(.+) \(([A-Z0-9]{2,8})\)(-?(?:\d+\.?\d*|\.\d+))$/);
      if (stat && section && section !== "done") {
        var code = stat[2], points = Number(stat[3]);
        // INT is the passer's interception under Passing and the defense's under Team Defense.
        var statKey = code === "INT" ? (section === "passing" ? "ints" : null) : ESPN_PAGE_STAT[code];
        if (statKey) { scoring[statKey] = points; found.push("scoring." + statKey); }
        else if (["passing", "rushing", "receiving", "miscellaneous"].indexOf(section) !== -1) {
          notes.push(stat[1] + " " + stat[3]); unread.push(stat[1] + " " + stat[3]);
        }
      }
    }

    var inferredZero = [];
    // The page lists only stats that score: one left out is worth 0 here
    // (no reception line = no points per reception).
    if (Object.keys(scoring).length) {
      Object.keys(DEFAULT_SCORING).forEach(function (k) {
        if (scoring[k] === undefined) { scoring[k] = 0; inferredZero.push(k); found.push("scoring." + k); }
      });
    }

    var out = _buildPasteResult("espn", slots, scoring, budget, 1, teams, leagueName, found, missing, unread, notes);
    inferredZero.forEach(function (k) { out.league.provenance["scoring." + k] = "assumed"; });
    // Team names: the Teams and Divisions list holds division headings too.
    // Every opposing team is a team; of the rest, division headings are
    // dropped, and what remains must be exactly the one team that is ours.
    var names = teamLines.filter(function (n) { return opposing.indexOf(n) !== -1 || !/\bdivision\b/i.test(n); });
    var mine = names.filter(function (n) { return opposing.indexOf(n) === -1; });
    if (teams && names.length === teams) {
      out.league.teams = names.map(function (n) { return { name: n, budget: out.league.budget }; });
      out.found.push("team names");
      if (opposing.length === teams - 1 && mine.length === 1) { out.me = names.indexOf(mine[0]); out.found.push("my team"); }
    } else if (teams) out.missing.push("team names");
    return out;
  }

  function _parseEspnPaste(text) {
    if (_isEspnSettingsPage(text)) return _parseEspnSettingsPage(text);
    var lines = text.split(/\n/);
    var found = [], missing = [], unread = [], notes = [];
    var slots = {};
    var scoring = {};
    var budget = null, teams = null, leagueName = null;
    var minBid = 1;

    // Normalize: trim and collapse multiple spaces/tabs; also normalize
    // Unicode non-breaking and narrow spaces (U+00A0, U+2007, U+202F) to ASCII
    // space so label checks like _is2PointConvLabel see plain spaces.
    function norm(s) { return String(s).replace(/\t/g, "  ").replace(/[   ]/g, " ").replace(/  +/g, " ").trim(); }

    // Extract value from "Label\tValue" or "Label  Value" pairs
    function tabPair(line) {
      var parts = line.split(/\t/);
      if (parts.length >= 2) return { label: parts[0].trim(), val: parts[parts.length - 1].trim() };
      return null;
    }

    for (var i = 0; i < lines.length; i++) {
      var line = norm(lines[i]);
      if (!line) continue;

      // League name
      if (/^league name$/i.test(line) && i + 1 < lines.length) {
        var nextLine = norm(lines[i + 1]);
        if (nextLine && !/^(teams|scoring|draft)/i.test(nextLine)) {
          leagueName = nextLine; found.push("name"); i++;
          continue;
        }
      }
      // JEG-2293: tabPair must use the raw line because norm() converts tabs to
      // spaces and tabPair splits on \t. The raw line keeps the original tab
      // separators for "Label\tValue" pairs (teams, budget, league name).
      var kv = tabPair(lines[i]);
      if (kv && /^league name$/i.test(kv.label)) {
        leagueName = kv.val; found.push("name"); continue;
      }

      // Teams count
      if (kv && /^teams$/i.test(kv.label) && /^\d+$/.test(kv.val)) {
        teams = Number(kv.val); found.push("teams"); continue;
      }

      // Auction budget
      if (kv && /^auction budget$/i.test(kv.label)) {
        var bd = Number(String(kv.val).replace(/[$,\s]/g, ""));
        if (isFinite(bd) && bd > 0) { budget = bd; found.push("budget"); }
        continue;
      }

      // Roster positions (sequential "Position (CODE)\tCount" pairs)
      // JEG-2293: add Offensive Player (OP) and Superflex to all three slot
      // matchers so "Offensive Player (OP)\t1" and "Superflex\t1" are
      // recognised as SUPERFLEX rather than dropped or mapped to FLEX.
      var rosterM = /^(Quarterback|Running Back|Wide Receiver|Tight End|Offensive Player|Superflex|Flex \(W\/R\/T\)|Bench|Kicker|Defense\/Special Teams)\s*(?:\([A-Z/]+\))?\s*([\t ]+(\d+))?$/i.exec(line);
      if (!rosterM) {
        rosterM = line.match(/^(Quarterback|Running Back|Wide Receiver|Tight End|Offensive Player|Superflex|Flex|Kicker|Defense\/Special Teams)[^\t]*\t(\d+)/i);
      }
      if (!rosterM) {
        // Handle "Position (CODE)  N" after tab
        var kv2 = tabPair(lines[i]);
        if (kv2) {
          var slotM = kv2.label.match(/^(Quarterback|Running Back|Wide Receiver|Tight End|Offensive Player|Superflex|Flex \(W\/R\/T\)|Bench|Kicker|Defense\/Special Teams)/i);
          if (slotM && /^\d+$/.test(kv2.val)) {
            rosterM = { 1: kv2.label, 2: kv2.val };
          }
        }
      }
      if (rosterM) {
        var slotName = rosterM[1] || (rosterM[0] && rosterM[0].split(/[\t ]/)[0]) || "";
        var slotCount = Number(rosterM[2] || (kv && kv.val) || "0");
        if (!isFinite(slotCount)) continue;
        var slotKey = _espnSlotName(slotName);
        if (slotKey) { slots[slotKey] = (slots[slotKey] || 0) + slotCount; found.push("slot." + slotKey); }
        continue;
      }

      // Scoring lines: "Passing Yards (PY)\t0.04 pts" or "Passing Yards (PY)  0.04 pts"
      // Also handles leading-dot values ("-.25 pts") and the "points" suffix.
      var scoreM = line.match(/^(.+?)\s+(-?(?:\d+\.?\d*|\.\d+))\s+(?:pts?|points?)$/i);
      if (!scoreM && kv) {
        var ptVal = kv.val.replace(/\s*(?:pts?|points?)$/i, "").trim();
        if (/^-?(?:\d+\.?\d*|\.\d+)$/.test(ptVal)) {
          scoreM = { 1: kv.label, 2: ptVal };
        }
      }
      if (scoreM) {
        var rawLabel  = scoreM[1];
        var statLabel = rawLabel.replace(/\s*\([^)]+\)$/, "").trim();
        var statVal   = Number(scoreM[2]);
        var engineKey = _espnStatLabel(statLabel);
        if (engineKey) {
          scoring[engineKey] = statVal; found.push("scoring." + engineKey);
        } else if (_is2PointConvLabel(rawLabel)) {
          // Check rawLabel (before parenthetical strip) so "2pt Passing Conversion (2PC)"
          // is caught even though statLabel becomes "2pt Passing Conversion".
          notes.push(line); unread.push(line);
        } else if (!_isKnownIgnoredStat(statLabel)) {
          unread.push(line);
        }
        continue;
      }

      // Wrapped value: recognized stat label on this line, bare number on the
      // next line (e.g. "Passing Yards (PY)\n0.04 pts" across two clipboard lines).
      var wrapLabel = line.replace(/\s*\([^)]+\)$/, "").trim();
      var wrapKey = _espnStatLabel(wrapLabel);
      if (wrapKey && i + 1 < lines.length) {
        var wrapVal = _wrappedPastePoints(norm(lines[i + 1]));
        if (wrapVal !== null) {
          scoring[wrapKey] = wrapVal; found.push("scoring." + wrapKey);
          i++; continue;
        }
      }

      // Known unread patterns: TE premium, bonuses, 2pt conversions, etc.
      if (/te premium|bonus/i.test(line) || _is2PointConvLabel(line) || /touchback|sack|safety|block/i.test(line)) {
        notes.push(line);
        unread.push(line);
        continue;
      }

      // Bare number with no pairable preceding label: send to notes so it is
      // visible rather than silently dropped.
      if (_wrappedPastePoints(line) !== null) {
        notes.push(line); unread.push(line);
      }
    }

    return _buildPasteResult("espn", slots, scoring, budget, minBid, teams, leagueName, found, missing, unread, notes);
  }

  function _espnSlotName(label) {
    var l = label.toLowerCase();
    if (/quarterback/i.test(l))    return "QB";
    if (/running back/i.test(l))   return "RB";
    if (/wide receiver/i.test(l))  return "WR";
    if (/tight end/i.test(l))      return "TE";
    // JEG-2293: check superflex/OP before the generic flex check so that
    // "Superflex" and "Offensive Player" are not silently mapped to FLEX.
    if (/super\s*flex|offensive\s+player/i.test(l)) return "SUPERFLEX";
    if (/flex/i.test(l))           return "FLEX";
    if (/bench/i.test(l))          return "BN";
    if (/kicker/i.test(l))         return "K";
    if (/defense|d\/st/i.test(l))  return "DST";
    return null;
  }

  function _espnStatLabel(label) {
    var l = label.toLowerCase().replace(/[^a-z]/g, " ").replace(/  +/g, " ").trim();
    if (/passing yards/.test(l))           return "pass_yds";
    if (/passing touchdowns/.test(l))      return "pass_tds";
    if (/interceptions thrown/.test(l))    return "ints";
    if (/rushing yards/.test(l))           return "rush_yds";
    if (/rushing touchdowns/.test(l))      return "rush_tds";
    if (/^receptions$/.test(l))            return "rec";
    if (/receiving yards/.test(l))         return "rec_yds";
    if (/receiving touchdowns/.test(l))    return "rec_tds";
    if (/fumbles lost/.test(l))            return "fum_lost";
    return null;
  }

  function _isKnownIgnoredStat(label) {
    // Stats we know exist on ESPN but are not engine keys; skip silently.
    return /extra point|field goal|punt|kickoff|return|tackle|sack|interception return|safety|blocked/i.test(label);
  }

  // ---- Yahoo paste parser ----------------------------------------------

  function _parseYahooPaste(text) {
    var lines = text.split(/\n/);
    var found = [], missing = [], unread = [], notes = [];
    var slots = {}, scoring = {};
    var budget = null, teams = null, leagueName = null;
    var minBid = 1;

    function norm(s) { return String(s).replace(/\t/g, "  ").replace(/[   ]/g, " ").replace(/  +/g, " ").trim(); }
    var leagueId = null;
    // The real page's scoring tables: "Offense  League Value  Yahoo Default
    // Value", then Kickers and Defense/Special Teams. Only Offense rows are
    // player scoring; a defense's "Interception 2" is not the passer's.
    var section = null;

    for (var i = 0; i < lines.length; i++) {
      var line = norm(lines[i]);
      if (!line) continue;

      var sec = line.match(/^(offense|kickers|defense\/special teams)\s+league value/i);
      if (sec) { section = sec[1].toLowerCase(); continue; }
      if (section && section !== "offense") continue;

      // The real page: "Label:<tab>Value" on one line.
      var kv = line.match(/^(league id#|league name|max teams|salary cap draft budget):?\s+(.+)$/i);
      if (kv) {
        var label = kv[1].toLowerCase(), value = kv[2].trim();
        if (label === "league id#" && /^\d+$/.test(value)) { leagueId = value; continue; }
        if (label === "league name") { leagueName = value; found.push("name"); continue; }
        if (label === "max teams" && /^\d+$/.test(value)) { teams = Number(value); found.push("teams"); continue; }
        if (label === "salary cap draft budget" && /^\$?\d+$/.test(value)) { budget = Number(value.replace("$", "")); found.push("budget"); continue; }
      }
      // League name follows a "League Name" header
      if (/^league name$/i.test(line) && i + 1 < lines.length) {
        var val = norm(lines[i + 1]);
        if (val && !/^(privacy|scoring|draft|number|roster|teams|salary|starting)/i.test(val)) {
          leagueName = val; found.push("name"); i++; continue;
        }
      }

      // Team count: "10 Teams" or "Number of Teams" followed by "10"
      var teamsM = line.match(/^(\d+)\s+teams?$/i);
      if (teamsM) { teams = Number(teamsM[1]); found.push("teams"); continue; }
      if (/^(number of teams|max teams|teams?)$/i.test(line) && i + 1 < lines.length) {
        var nxt = norm(lines[i + 1]);
        var nm = nxt.match(/^(\d+)/);
        if (nm) { teams = Number(nm[1]); found.push("teams"); i++; continue; }
      }

      // Salary cap / auction budget
      if (/^salary cap$/i.test(line) && i + 1 < lines.length) {
        var capLine = norm(lines[i + 1]);
        var capM = capLine.match(/\$?(\d+)/);
        if (capM) { budget = Number(capM[1]); found.push("budget"); i++; continue; }
      }
      var capM2 = line.match(/^(auction budget|salary cap)[:\s]+\$?(\d+)/i);
      if (capM2) { budget = Number(capM2[2]); found.push("budget"); continue; }

      // Starting bid
      if (/^starting bid$/i.test(line) && i + 1 < lines.length) {
        var bidLine = norm(lines[i + 1]);
        var bidM = bidLine.match(/\$?(\d+)/);
        if (bidM) { minBid = Number(bidM[1]); found.push("minBid"); i++; continue; }
      }

      // Roster positions: "QB, WR, WR, RB, ..."
      if (/^roster positions$/i.test(line) && i + 1 < lines.length) {
        var rp = norm(lines[i + 1]);
        if (/^[QRWTKDEFBNa-z,/ ]+$/i.test(rp) && /,/.test(rp)) {
          _parseYahooRosterLine(rp, slots, found);
          i++; continue;
        }
      }
      // Inline: "Roster Positions: QB, WR, ..."
      var rpM = line.match(/^roster positions[:\s]+([QRWTKDEFBNa-z,/ ]+)$/i);
      if (rpM) { _parseYahooRosterLine(rpM[1], slots, found); continue; }

      var teRow = _tePremiumRow(line, i + 1 < lines.length ? norm(lines[i + 1]) : "");
      if (teRow && _tePremiumOutOfRange(teRow.value)) { notes.push(line + " (outside -10 to 10)"); unread.push(line); if (teRow.wrapped) i++; continue; }
      if (teRow) { scoring[TE_PREMIUM_KEY] = teRow.value; if (teRow.wrapped) i++; continue; }
      if (_unappliedPasteSetting(line)) {
        notes.push(line); unread.push(line); continue;
      }

      // "Passing Yards  25 yards per point" = 1/25 of a point per yard.
      var perPoint = line.match(/^(.+?)\s+(\d+(?:\.\d+)?) yards per point$/i);
      if (perPoint && _yahooStatLine(perPoint[1]) && Number(perPoint[2]) > 0) {
        var ypp = _yahooStatLine(perPoint[1]);
        scoring[ypp] = 1 / Number(perPoint[2]); found.push("scoring." + ypp);
        continue;
      }
      // An Offense row the engine has no stat for is read and listed, not applied.
      if (section === "offense" && !_yahooStatLine(line.replace(/\s+-?[\d.]+$/, "")) && /\s-?[\d.]+$/.test(line)) {
        notes.push(line); unread.push(line); continue;
      }

      // Scoring lines
      var scoreKey = _yahooStatLine(line);
      if (scoreKey) {
        // Value on the same line or next line
        var scoreVal = _extractNum(line);
        if (scoreVal === null && i + 1 < lines.length) {
          scoreVal = _wrappedPastePoints(norm(lines[i + 1]));
          if (scoreVal !== null) i++;
        }
        if (scoreVal !== null) {
          scoring[scoreKey] = scoreVal; found.push("scoring." + scoreKey);
        }
        continue;
      }
    }

    var out = _buildPasteResult("yahoo", slots, scoring, budget, minBid, teams, leagueName, found, missing, unread, notes);
    if (leagueId) out.league.leagueId = leagueId;
    return out;
  }

  function _parseYahooRosterLine(rp, slots, found) {
    var tokens = rp.toUpperCase().split(/[\s,]+/).filter(Boolean);
    var slotMap = { QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 0 };
    tokens.forEach(function (tok) {
      if (tok === "QB")           slotMap.QB++;
      else if (tok === "RB")      slotMap.RB++;
      else if (tok === "WR")      slotMap.WR++;
      else if (tok === "TE")      slotMap.TE++;
      else if (tok === "W/R/T" || tok === "W/R" || tok === "W/T" || tok === "FLEX") slotMap.FLEX++;
      else if (tok === "Q/W/R/T") slotMap.SUPERFLEX++;
      else if (tok === "K")       slotMap.K++;
      else if (tok === "DEF" || tok === "D/ST" || tok === "DST") slotMap.DST++;
      else if (tok === "BN")      slotMap.BN++;
    });
    Object.keys(slotMap).forEach(function (k) { slots[k] = slotMap[k]; });
    found.push("slots");
  }

  // A TE premium row: "TE Premium 0.5", "Tight End Premium Receptions 0.5 pts",
  // "Reception Bonus - TE 0.5", value on the line or the next. A premium on
  // yards or touchdowns is another stat and stays unread. -> {value, wrapped} or null.
  var TE_PREMIUM_LABEL = /^(?:(?:te|tight[ -]+end)[ -]+premium(?:[ -]+(?:per[ -]+)?receptions?)?|(?:reception[ -]+bonus|bonus[ -]+rec(?:eption)?)[ -]+(?:-[ -]+)?te)\s*:?$/i;
  function _tePremiumRow(line, nextLine) {
    var m = line.match(/^(.*?)\s+([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(?:pts?|points?)?$/i);
    if (m && TE_PREMIUM_LABEL.test(m[1].trim())) return { value: Number(m[2]), wrapped: false };
    if (TE_PREMIUM_LABEL.test(line.trim())) {
      var v = _wrappedPastePoints(nextLine || "");
      if (v !== null) return { value: v, wrapped: true };
    }
    return null;
  }

  // Shared predicate: does `s` describe a 2-point conversion?
  // Covers ASCII/non-ASCII hyphens (U+2010–U+2015, U+2212, U+FE58, U+FE63, U+FF0D),
  // the "2pt" abbreviation (no separator), "Two-Point", and codes 2PC/2PR/2PRE/2XP.
  function _is2PointConvLabel(s) {
    if (/\b(?:2|two)(?:[ \t-]|[‐-―−﹘﹣－])?(?:pt|point)s?\b/i.test(s)) return true;
    if (/\b2\s*(?:pc|pr[e]?|xp)\b/i.test(s)) return true;
    return false;
  }

  // Explicit modifiers can contain the same phrase as a supported base stat.
  // Flag them before the substring matcher or a wrapped base value reads them.
  function _unappliedPasteSetting(line) {
    // A trailing score such as -2 points is a value, even on a wrapped line.
    var label = line.replace(/(?:^|\s)[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*(?:pt|point)s?$/i, "");
    if (_is2PointConvLabel(label)) return true;
    // "Bonuses" (plural) and "Returned" must also be caught here.
    return /(?:\bte|\btight[ -]+end)[ -]+premium|\bbonus(?:es)?\b|\btouchbacks?\b|\breturn(?:s|ed)?\b|\b\d+\s*\+\s*(?:passing|rushing|receiving)\s+yards/i.test(line);
  }

  function _wrappedPastePoints(line) {
    var match = line.match(/^([+-]?(?:\d+(?:\.\d*)?|\.\d+))(?:\s*(?:pt|point)s?)?$/i);
    if (!match) return null;
    var value = Number(match[1]);
    return isFinite(value) ? value : null;
  }

  function _yahooStatLine(line) {
    line = line.replace(/(\d)\s*(?:pt|point)s?$/i, "$1");
    var l = line.toLowerCase().replace(/[^a-z]/g, " ").replace(/  +/g, " ").trim();
    if (/passing yards/.test(l))       return "pass_yds";
    if (/passing touchdowns/.test(l))  return "pass_tds";
    if (/interceptions?$/.test(l) || /^interceptions?$/.test(l)) return "ints";
    if (/rushing yards/.test(l))       return "rush_yds";
    if (/rushing touchdowns/.test(l))  return "rush_tds";
    if (/^receptions?$/.test(l))       return "rec";
    if (/receiving yards/.test(l))     return "rec_yds";
    if (/receiving touchdowns/.test(l)) return "rec_tds";
    if (/fumbles lost/.test(l))        return "fum_lost";
    return null;
  }

  function _extractNum(line) {
    var m = line.match(/(-?(?:\d+\.?\d*|\.\d+))/);
    if (!m) return null;
    var v = Number(m[1]);
    return isFinite(v) ? v : null;
  }

  // ---- Sleeper paste parser -------------------------------------------

  function _parseSleeperPaste(text) {
    // Sleeper paste follows a similar pattern to Yahoo: label then value.
    var lines = text.split(/\n/);
    var found = [], missing = [], unread = [], notes = [];
    var slots = {}, scoring = {};
    var budget = null, teams = null, leagueName = null;
    var minBid = 1;

    function norm(s) { return String(s).replace(/\t/g, "  ").replace(/[   ]/g, " ").replace(/  +/g, " ").trim(); }

    for (var i = 0; i < lines.length; i++) {
      var line = norm(lines[i]);
      if (!line) continue;

      if (/^league name$/i.test(line) && i + 1 < lines.length) {
        var val = norm(lines[i + 1]);
        if (val && !/^(league size|draft|scoring|auction|roster)/i.test(val)) {
          leagueName = val; found.push("name"); i++; continue;
        }
      }

      var teamsM = line.match(/^(\d+)\s+teams?$/i);
      if (teamsM) { teams = Number(teamsM[1]); found.push("teams"); continue; }
      if (/^league size$/i.test(line) && i + 1 < lines.length) {
        var nxt = norm(lines[i + 1]);
        var nm = nxt.match(/^(\d+)/);
        if (nm) { teams = Number(nm[1]); found.push("teams"); i++; continue; }
      }

      var capM2 = line.match(/^(auction budget)[:\s]+\$?(\d+)/i);
      if (capM2) { budget = Number(capM2[2]); found.push("budget"); continue; }
      if (/^(auction budget|\$\d+)$/i.test(line) && i + 1 < lines.length) {
        var budLine = norm(lines[i + 1]);
        var budM = budLine.match(/\$?(\d+)/);
        if (budM) { budget = Number(budM[1]); found.push("budget"); i++; continue; }
      }
      // "$200" on a line by itself after auction heading
      if (/^\$(\d+)$/.test(line)) {
        var prev = i > 0 ? norm(lines[i - 1]) : "";
        if (/auction/i.test(prev)) { budget = Number(line.slice(1)); found.push("budget"); continue; }
      }

      // Roster positions line
      var rpM = line.match(/^roster positions[:\s]+([QRWTKDEFBNa-z,/ ]+)$/i);
      if (rpM) { _parseSleeperRosterLine(rpM[1], slots, found); continue; }
      if (/^roster positions$/i.test(line) && i + 1 < lines.length) {
        var rp = norm(lines[i + 1]);
        if (/QB/i.test(rp) && /,/.test(rp)) {
          _parseSleeperRosterLine(rp, slots, found); i++; continue;
        }
      }

      var teRowS = _tePremiumRow(line, i + 1 < lines.length ? norm(lines[i + 1]) : "");
      if (teRowS && _tePremiumOutOfRange(teRowS.value)) { notes.push(line + " (outside -10 to 10)"); unread.push(line); if (teRowS.wrapped) i++; continue; }
      if (teRowS) { scoring[TE_PREMIUM_KEY] = teRowS.value; if (teRowS.wrapped) i++; continue; }
      if (_unappliedPasteSetting(line)) {
        notes.push(line); unread.push(line); continue;
      }

      var scoreKey = _yahooStatLine(line); // Sleeper paste uses similar labels
      if (scoreKey) {
        var scoreVal = _extractNum(line);
        if (scoreVal === null && i + 1 < lines.length) {
          scoreVal = _wrappedPastePoints(norm(lines[i + 1]));
          if (scoreVal !== null) i++;
        }
        if (scoreVal !== null) {
          scoring[scoreKey] = scoreVal; found.push("scoring." + scoreKey);
        }
        continue;
      }
    }

    return _buildPasteResult("sleeper", slots, scoring, budget, minBid, teams, leagueName, found, missing, unread, notes);
  }

  function _parseSleeperRosterLine(rp, slots, found) {
    // Sleeper positions may include SUPER_FLEX, BN tokens
    var FLEX_TOKENS = ["FLEX", "WRRB_FLEX", "REC_FLEX", "WRTE_FLEX", "RBTE_FLEX"];
    var tokens = rp.toUpperCase().split(/[\s,]+/).filter(Boolean);
    var slotMap = { QB: 0, RB: 0, WR: 0, TE: 0, FLEX: 0, SUPERFLEX: 0, K: 0, DST: 0, BN: 0 };
    tokens.forEach(function (tok) {
      if (tok === "QB")           slotMap.QB++;
      else if (tok === "RB")      slotMap.RB++;
      else if (tok === "WR")      slotMap.WR++;
      else if (tok === "TE")      slotMap.TE++;
      else if (FLEX_TOKENS.indexOf(tok) >= 0) slotMap.FLEX++;
      else if (tok === "SUPER_FLEX") slotMap.SUPERFLEX++;
      else if (tok === "K")          slotMap.K++;
      else if (tok === "DEF" || tok === "D/ST" || tok === "DST") slotMap.DST++;
      else if (tok === "BN")         slotMap.BN++;
    });
    Object.keys(slotMap).forEach(function (k) { slots[k] = slotMap[k]; });
    found.push("slots");
  }

  // ---- shared paste helpers -------------------------------------------

  // Build the final parsePaste result, applying defaults for missing fields.
  function _buildPasteResult(platform, slots, scoring, budget, minBid, teams, leagueName, found, missing, unread, notes) {
    var slotsMissing = !Object.keys(slots).some(function (k) { return slots[k] > 0; });
    var finalSlots = slotsMissing ? Object.assign({}, DEFAULT_SLOTS) : _mergeSlots(slots);
    if (slotsMissing) missing.push("slots");

    var finalScoring = {};
    Object.keys(DEFAULT_SCORING).forEach(function (k) {
      if (scoring[k] !== undefined) {
        finalScoring[k] = scoring[k];
      } else {
        finalScoring[k] = DEFAULT_SCORING[k];
        if (found.indexOf("scoring." + k) < 0) missing.push("scoring." + k);
      }
    });

    var tePremium = _tePremiumValue(scoring[TE_PREMIUM_KEY]);
    if (tePremium !== null) { finalScoring[TE_PREMIUM_KEY] = tePremium; found.push("scoring." + TE_PREMIUM_KEY); }

    var finalBudget = budget !== null ? budget : 200;
    if (budget === null) missing.push("budget");

    var finalMinBid = minBid || 1;
    var n = teams || 0;
    // No team count: the board assumes 12 teams; say so.
    if (!n) missing.push("teams (assumed 12)");
    var teamList = [];
    for (var i = 0; i < n; i++) teamList.push({ name: "Team " + (i + 1), budget: finalBudget });

    var recVal = finalScoring.rec;
    var scoringLabel = recVal >= 0.75 ? "PPR" : recVal >= 0.25 ? "Half PPR" : "Standard";
    if (_isCustomScoring(finalScoring, recVal)) scoringLabel = "Custom";

    var league = {
      platform: platform,
      leagueId: null,
      name: leagueName || "",
      teams: teamList,
      budget: finalBudget,
      minBid: finalMinBid,
      slots: finalSlots,
      scoring: finalScoring,
      scoringLabel: scoringLabel,
      notes: notes
    };

    var p = league.provenance = {
      name: leagueName ? "imported" : "default",
      teams: n >= 2 && n <= 32 ? "imported" : "assumed",
      budget: budget !== null && finalBudget >= 1 && finalBudget <= 100000 ? "imported" : "default",
      minBid: found.indexOf("minBid") >= 0 && finalMinBid >= 1 && finalMinBid <= 100 ? "imported" : "default"
    };
    Object.keys(DEFAULT_SLOTS).forEach(function (k) {
      p["slot." + k] = !slotsMissing && Number.isFinite(slots[k]) && slots[k] >= 0 && slots[k] <= 30
        ? "imported" : "default";
    });
    // JEG-2293: when some slots were read but specific slot rows were absent,
    // _mergeSlots silently applies DEFAULT_SLOTS. Name them in `missing` so the
    // user can verify the assumption. Skip SUPERFLEX (default is 0, nothing assumed).
    if (!slotsMissing) {
      Object.keys(DEFAULT_SLOTS).forEach(function (k) {
        if (p["slot." + k] === "default" && DEFAULT_SLOTS[k] > 0) {
          missing.push(k + " (assumed " + DEFAULT_SLOTS[k] + ")");
        }
      });
    }
    Object.keys(DEFAULT_SCORING).forEach(function (k) {
      p["scoring." + k] = Number.isFinite(scoring[k]) ? "imported" : "default";
    });
    if (tePremium !== null) p["scoring." + TE_PREMIUM_KEY] = "imported";
    var ok = !slotsMissing || Object.keys(scoring).length > 0 || budget !== null;

    return { ok: ok, platform: platform, league: league, found: found, missing: missing, unread: unread };
  }

  function _mergeSlots(partial) {
    var out = {};
    var KEYS = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX", "K", "DST", "BN"];
    KEYS.forEach(function (k) { out[k] = (partial[k] !== undefined ? partial[k] : DEFAULT_SLOTS[k]) || 0; });
    return out;
  }

  // Returns true when scoring differs from all three standard profiles.
  function _isCustomScoring(scoring, recVal) {
    var base = {
      pass_yds: 0.04, pass_tds: 4, rush_yds: 0.1, rush_tds: 6,
      rec_yds: 0.1, rec_tds: 6
    };
    for (var k in base) {
      if (scoring[k] !== undefined && scoring[k] !== base[k]) return true;
    }
    // fum_lost: -2 is universal default; ints: -2 for ESPN/Sleeper, -1 for Yahoo default
    return false;
  }

  // ---- exports --------------------------------------------------------

  var DraftLeague = {
    parseRef: parseRef,
    settingsUrl: settingsUrl,
    load: load,
    fromSleeper: fromSleeper,
    fromEspn: fromEspn,
    parsePaste: parsePaste
  };

  root.DraftLeague = DraftLeague;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftLeague;
})(typeof globalThis !== "undefined" ? globalThis : this);
