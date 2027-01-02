// DDF draft tool accounts and saved leagues (JEG-2283), by emailed link or
// with Google or Apple (JEG-2393). Signing in is
// optional: nothing here runs until the page asks, and links and localStorage
// work without it. No DOM. fetch, storage and the clock are passed in, so it
// runs under Node. The page's side is draft-leagues.js (docs/draft-tool/saved-leagues.md).
//
//   takeAuthHash(hash) -> {found, clean, tokens?, error?}   (pure)
//   takeAuthQuery(search) -> {found, clean, code?, cancelled?, error?}   (pure)
//   duplicateState(state, name) -> state                    (pure)
//   rowToLeague(row) -> league | null                       (pure)
//   create({url, key, redirectTo, fetch, storage, tabStorage, crypto, now, locks}) -> account
//   createSaver(account, league) -> saver (one save at a time, newest wins)
//
// Every account call resolves to {ok: true, ...} or {ok: false, error, message};
// none rejects. error: signed_out | switched | expired | offline | busy | confirm |
// link_expired | link_bad | cancelled | not_started | provider_failed |
// provider_off | no_keep | bad_email | conflict | gone | limit | too_big |
// unreadable | refused | server.
//
// Tokens stay in this closure, in the session storage key and in request
// headers. They are never returned, logged, put in a URL or in a draft state.
// Google's and Apple's own tokens are dropped as soon as they arrive.
(function (root) {
  "use strict";

  var C = root.DraftCore;
  if (!C && typeof require === "function") C = require("./draft-core.js");

  var SESSION_KEY = "ddf:draft:session", PENDING_KEY = "ddf:draft:signin";
  var ATTEMPT_KEY = "ddf:draft:provider";
  var PROVIDERS = ["google", "apple"];
  var REDIRECT = "https://ddf.galleryparkholdings.com/draft/";
  var REFRESH_EARLY_MS = 60 * 1000, PENDING_MS = 60 * 60 * 1000;
  // Supabase ends an attempt 5 minutes after it starts; this only has to be no shorter.
  var ATTEMPT_MS = 10 * 60 * 1000;
  var CODE = /^[A-Za-z0-9._~-]{8,512}$/, VERIFIER = /^[A-Za-z0-9_-]{43}$/, DRAFT_HASH = /^#s=[A-Za-z0-9._~+\/=-]+$/;
  var TOKEN = /^[A-Za-z0-9._~+\/=-]{8,8192}$/;
  var UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
  var TABLE = "/rest/v1/draft_leagues";
  var FULL = "id,name,version,updated_at,state";
  var LISTED = "id,name,version,updated_at,draft_type:state->snake->>draftType";

  var SAY = {
    signed_out: "Sign in to use saved leagues.",
    switched: "Another account is now signed in, so nothing was changed. Try again.",
    expired: "Your sign-in has run out. Sign in again. This draft is still saved in this browser.",
    offline: "The server could not be reached. This draft is still saved in this browser.",
    busy: "Too many tries just now. Wait a minute and try again.",
    confirm: "This sign-in link was not requested in this browser.",
    link_expired: "That sign-in link has expired or was already used. Ask for a new one.",
    link_bad: "That sign-in link did not work. Ask for a new one.",
    cancelled: "Sign-in was cancelled. Nothing was changed.",
    not_started: "That sign-in was not started in this tab, or it took too long. Try again.",
    provider_failed: "That sign-in did not work. Try again, or use an emailed link.",
    provider_off: "That way to sign in is not available now. Use an emailed link.",
    no_keep: "This browser can't keep a sign-in going while you are on another page. Use an emailed link.",
    bad_email: "Enter a valid email address.",
    conflict: "This league was changed on another device, so this save was not made.",
    gone: "That saved league no longer exists.",
    limit: "You have 50 saved leagues, the most allowed. Delete one first.",
    too_big: "This league is too large to save. Clear the pasted analyst rankings and try again.",
    unreadable: "That saved league could not be read. It was left as it is.",
    refused: "The server refused that request.",
    server: "Something went wrong on the server. This draft is still saved in this browser."
  };
  function fail(error, more) { return Object.assign({ ok: false, error: error, message: SAY[error] }, more || {}); }

  // -------------------------------------------------------------- duplicate
  // Every field normalizeState can return, and whether a duplicate keeps it.
  // tests/test_draft_account.py fails when normalizeState gains a field that
  // is not listed here.
  var DUPLICATE_STATE = {
    v: "copy", league: "copy", me: "copy", picks: "clear", overrides: "copy", pie: "copy", ourFactor: "copy",
    analystRanksPaste: "copy", manualTargets: "copy", manualFades: "copy", tend: "copy", snake: "copy"
  };
  // leagueId names one league on ESPN, Sleeper or Yahoo; the copy is another.
  var DUPLICATE_LEAGUE = {
    platform: "copy", leagueId: "clear", name: "rename", teams: "copy", budget: "copy", minBid: "copy", slots: "copy",
    scoring: "copy", scoringLabel: "copy", notes: "copy", provenance: "copy", teamsAs: "copy"
  };

  function copyListed(source, fields) {
    var out = {};
    Object.keys(source).forEach(function (k) { if (fields[k] === "copy") out[k] = JSON.parse(JSON.stringify(source[k])); });
    return out;
  }

  // What is not copied falls back to normalizeState's empty value.
  // No sale, pick or keeper of this draft is copied. Past auctions (tend) are
  // league history, so they are, with the keepers they list.
  function duplicateState(state, name) {
    var from = C.normalizeState(state);
    var out = copyListed(from, DUPLICATE_STATE);
    out.league = copyListed(from.league, DUPLICATE_LEAGUE);
    out.league.name = String(name || "").trim() || from.league.name.slice(0, 55) + " copy";
    return C.normalizeState(out);
  }

  // ------------------------------------------------------------------- rows
  function readableState(s) {
    return !!s && typeof s === "object" && s.v === 1 && !!s.league && typeof s.league === "object" &&
      !Array.isArray(s.league) && Array.isArray(s.picks);
  }
  function rowHead(row) {
    if (!row || typeof row !== "object" || typeof row.id !== "string" || !UUID.test(row.id)) return null;
    if (typeof row.name !== "string" || !row.name) return null;
    if (!Number.isInteger(row.version) || row.version < 1) return null;
    if (typeof row.updated_at !== "string" || isNaN(Date.parse(row.updated_at))) return null;
    return { id: row.id, name: row.name, version: row.version, updatedAt: row.updated_at };
  }
  // normalizeState turns anything into a default league, so a row that is not
  // a draft state is refused first; otherwise the next save would replace it.
  function rowToLeague(row) {
    var head = rowHead(row);
    if (!head || !readableState(row.state)) return null;
    head.state = C.normalizeState(row.state);
    return head;
  }

  // jsonb refuses a NUL and half of a surrogate pair (a team name cut in the
  // middle of an emoji), so those characters are dropped before a save.
  function cleanText(s) {
    return s.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]|[\uD800-\uDFFF]|\u0000/g, function (m) { return m.length === 2 ? m : ""; });
  }
  function stateForServer(state) {
    function walk(x) {
      if (typeof x === "string") return cleanText(x);
      if (Array.isArray(x)) return x.map(walk);
      if (!x || typeof x !== "object") return x;
      var out = {};
      Object.keys(x).forEach(function (k) { out[cleanText(k)] = walk(x[k]); });
      return out;
    }
    return C.normalizeState(walk(C.normalizeState(state)));
  }
  function sorted(x) {
    if (Array.isArray(x)) return x.map(sorted);
    if (!x || typeof x !== "object") return x;
    var out = {};
    Object.keys(x).sort().forEach(function (k) { out[k] = sorted(x[k]); });
    return out;
  }
  function sameState(a, b) { return JSON.stringify(sorted(a)) === JSON.stringify(sorted(b)); }

  // ---------------------------------------------------------- redirect hash
  // The sign-in link returns to the page with its result in the fragment,
  // where the page also keeps a draft (#s=...). This separates the two:
  // `clean` is the fragment without any sign-in part, for the address bar.
  var AUTH_PARAMS = ["access_token", "refresh_token", "expires_in", "expires_at", "token_type", "type",
    "provider_token", "provider_refresh_token", "sb", "error", "error_code", "error_description"];
  function takeAuthHash(hash) {
    var text = String(hash || "").replace(/^#/, "");
    var got = {}, kept = [];
    text.split("&").forEach(function (part) {
      var at = part.indexOf("="), name = at < 0 ? part : part.slice(0, at);
      if (at < 0 || AUTH_PARAMS.indexOf(name) < 0) { if (part) kept.push(part); return; }
      try { got[name] = decodeURIComponent(part.slice(at + 1)); } catch (e) { got[name] = ""; }
    });
    if (got.access_token === undefined && got.refresh_token === undefined && got.error === undefined && got.error_code === undefined) {
      return { found: false, clean: text ? "#" + text : "" };
    }
    var out = { found: true, clean: kept.length ? "#" + kept.join("&") : "" };
    var tokens = got.error === undefined && got.error_code === undefined ? readTokens(got, 0) : null;
    if (tokens) out.tokens = tokens;
    else out.error = got.error_code === "otp_expired" ? "link_expired" : "link_bad";
    return out;
  }

  // Google and Apple return in the query: a one-time code, or an error. Every
  // other parameter (?beta=) stays as it was.
  var QUERY_PARAMS = ["code", "error", "error_code", "error_description", "sb"];
  function takeAuthQuery(search) {
    var text = String(search || "").replace(/^\?/, ""), got = {}, kept = [];
    text.split("&").forEach(function (part) {
      var at = part.indexOf("="), name = at < 0 ? part : part.slice(0, at);
      if (QUERY_PARAMS.indexOf(name) < 0) { if (part) kept.push(part); return; }
      try { got[name] = decodeURIComponent(at < 0 ? "" : part.slice(at + 1)); } catch (e) { got[name] = ""; }
    });
    if (got.code === undefined && got.error === undefined && got.error_code === undefined) return { found: false, clean: text ? "?" + text : "" };
    var out = { found: true, clean: kept.length ? "?" + kept.join("&") : "" };
    if (got.error === undefined && got.error_code === undefined) {
      if (CODE.test(got.code)) out.code = got.code; else out.error = "provider_failed";
      return out;
    }
    // Google says access_denied, Apple user_cancelled_authorize. With an
    // error_code it is Supabase refusing, not the person.
    out.cancelled = !got.error_code && (got.error === "access_denied" || got.error === "user_cancelled_authorize");
    out.error = got.error_code === "otp_expired" ? "link_expired" : out.cancelled ? "cancelled" : "provider_failed";
    return out;
  }

  function base64url(bytes) {
    return root.btoa(String.fromCharCode.apply(null, bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  // Lifetime only: the caller adds its own clock, so a wrong device clock
  // does not matter.
  function readTokens(src, now) {
    var life = Number(src && src.expires_in);
    if (!src || !TOKEN.test(String(src.access_token || "")) || !TOKEN.test(String(src.refresh_token || ""))) return null;
    if (!(life > 0 && life <= 604800)) return null;
    return { access: String(src.access_token), refresh: String(src.refresh_token), expiresAt: now + life * 1000 };
  }

  // ---------------------------------------------------------------- account
  function create(opts) {
    var o = opts || {};
    var url = String(o.url || "").replace(/\/+$/, ""), key = String(o.key || "");
    var redirectTo = o.redirectTo || REDIRECT;
    var doFetch = o.fetch || function (u, i) { return root.fetch(u, i); };
    var now = o.now || Date.now;
    var locks = o.locks === undefined ? root.navigator && root.navigator.locks : o.locks;
    // What storage refused to keep, for this page only: {over, text}. It counts
    // while storage still holds `over`; a later change by another tab wins.
    var memory = {};
    var held = null; // tokens from a sign-in link, or a provider's code: not accepted yet
    var refreshing = null;

    function stored(k) {
      try { var raw = o.storage ? o.storage.getItem(k) : null; return raw == null ? null : raw; } catch (e) { return null; }
    }
    function read(k) {
      var raw = stored(k), m = memory[k];
      if (m && m.over === raw) raw = m.text;
      if (raw === null) return null;
      try { return JSON.parse(raw); } catch (e) { return null; }
    }
    function write(k, value) {
      var text = value === null ? null : JSON.stringify(value);
      delete memory[k];
      try {
        if (o.storage && text === null) o.storage.removeItem(k);
        else if (o.storage) o.storage.setItem(k, text);
      } catch (e) { /* refused: the check below keeps it for this page only */ }
      var kept = stored(k);
      if (kept !== text) memory[k] = { over: kept, text: text };
    }

    // Read each time: another tab may have refreshed it or signed out.
    function session() {
      var s = read(SESSION_KEY);
      return s && TOKEN.test(s.access || "") && TOKEN.test(s.refresh || "") && isFinite(s.expiresAt) &&
        typeof s.userId === "string" && typeof s.email === "string" ? s : null;
    }
    function user() { var s = session(); return s ? { id: s.userId, email: s.email } : null; }

    // -> {status, body}; status 0 = no answer. Errors carry no request detail.
    function send(method, path, token, body, headers) {
      var h = Object.assign({ apikey: key, "content-type": "application/json" }, headers || {});
      if (token) h.authorization = "Bearer " + token;
      return Promise.resolve().then(function () {
        return doFetch(url + path, { method: method, headers: h, body: body === undefined ? undefined : JSON.stringify(body),
          cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer" });
      }).then(function (r) {
        return r.text().then(function (text) {
          var parsed = null;
          try { parsed = text ? JSON.parse(text) : null; } catch (e) { parsed = null; }
          return { status: r.status, body: parsed };
        });
      }).catch(function () { return { status: 0, body: null }; });
    }

    function problem(r) {
      var code = r.body && r.body.code, text = r.body && r.body.message;
      if (r.status === 0) return fail("offline");
      if (r.status === 429) return fail("busy");
      if (r.status === 401) return fail("expired");
      if (code === "P0001" && text === "draft_leagues_limit") return fail("limit");
      if (code === "23514" || r.status === 413) return fail("too_big");
      return fail(r.status >= 500 ? "server" : "refused");
    }

    // -------------------------------------------------------------- sign in
    // extra (such as the beta flags) comes back from finishSignIn when the
    // link is opened in this same browser.
    function requestLink(email, extra) {
      var to = String(email || "").trim().toLowerCase();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to) || to.length > 254) return Promise.resolve(fail("bad_email"));
      return send("POST", "/auth/v1/otp?redirect_to=" + encodeURIComponent(redirectTo), null, { email: to, create_user: true })
        .then(function (r) {
          if (r.status < 200 || r.status > 299) return problem(r);
          write(PENDING_KEY, { email: to, at: now(), extra: extra === undefined ? null : extra });
          return { ok: true, email: to };
        });
    }

    // Which of Google and Apple this project has switched on. Public, no session.
    function providers() {
      return send("GET", "/auth/v1/settings").then(function (r) {
        if (r.status !== 200) return r.status > 199 && r.status < 300 ? fail("server") : problem(r);
        var on = r.body && r.body.external;
        if (!on || typeof on !== "object") return fail("server");
        return { ok: true, on: PROVIDERS.filter(function (p) { return on[p] === true; }) };
      });
    }

    // PKCE: a random verifier stays in this tab and only its hash goes out. The
    // code that comes back is worth nothing without the verifier, so a code from
    // anyone else's sign-in, or taken from the address, can not be used here.
    // Kept in the tab's own storage: it lasts the trip, and no other tab sees it.
    // more.back: the draft's own fragment (#s=...), to come back to.
    function startProvider(provider, more) {
      var m = more || {}, crypto = o.crypto || root.crypto;
      if (PROVIDERS.indexOf(provider) < 0) return Promise.resolve(fail("provider_off"));
      return Promise.resolve().then(function () {
        var verifier = base64url(crypto.getRandomValues(new Uint8Array(32)));
        return crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)).then(function (hash) {
          var text = JSON.stringify({ verifier: verifier, at: now(), extra: m.extra === undefined ? null : m.extra, back: DRAFT_HASH.test(m.back || "") ? m.back : "" });
          o.tabStorage.setItem(ATTEMPT_KEY, text);
          if (o.tabStorage.getItem(ATTEMPT_KEY) !== text) return fail("no_keep");
          return { ok: true, url: url + "/auth/v1/authorize?provider=" + provider + "&redirect_to=" + encodeURIComponent(redirectTo) +
            "&code_challenge=" + base64url(new Uint8Array(hash)) + "&code_challenge_method=s256" +
            (provider === "google" ? "&prompt=select_account" : "") }; // otherwise Google signs the last account in again unasked
        });
      }).catch(function () { return fail("no_keep"); });
    }
    function dropAttempt() { try { o.tabStorage.removeItem(ATTEMPT_KEY); } catch (e) { /* nothing kept */ } }
    // Read once: whatever comes back, the verifier is gone from storage first.
    function takeAttempt() {
      var a = null;
      try { a = JSON.parse(o.tabStorage.getItem(ATTEMPT_KEY)); } catch (e) { a = null; }
      dropAttempt();
      if (!a || !VERIFIER.test(a.verifier) || typeof a.at !== "number") return null;
      var age = now() - a.at;
      return { verifier: a.verifier, fresh: age >= 0 && age <= ATTEMPT_MS, extra: a.extra === undefined ? null : a.extra,
        back: DRAFT_HASH.test(a.back || "") ? a.back : "" };
    }

    // Call before anything else reads the address. Keeps the tokens or the code
    // here and returns only what the address bar should show. back: the draft
    // this tab left with, when it comes back from Google or Apple.
    function takeRedirect(hash, search) {
      var got = takeAuthHash(hash), q = takeAuthQuery(search), a = q.found ? takeAttempt() : null;
      if (q.code) held = a && a.fresh ? { code: q.code, verifier: a.verifier, extra: a.extra } : { error: "not_started" };
      else if (q.found) held = { error: a || q.error === "link_expired" ? q.error : "link_bad" }; // no attempt: an emailed link's error
      else if (got.found) held = got.tokens ? { tokens: got.tokens, at: now() } : { error: got.error };
      return { found: q.found || got.found, clean: got.clean, search: q.clean, back: a ? a.back : "" };
    }

    // The code is from the attempt this tab started, or Supabase refuses it, so
    // there is nobody to confirm.
    function finishCode(h) {
      return send("POST", "/auth/v1/token?grant_type=pkce", null, { auth_code: h.code, code_verifier: h.verifier }).then(function (r) {
        if (held !== h) return fail("signed_out");
        if (r.status === 0 || r.status === 429 || r.status >= 500) return problem(r); // still held: try again
        held = null;
        var t = r.status === 200 ? readTokens(r.body, now()) : null, u = t && r.body.user;
        if (!u || !UUID.test(String(u.id)) || typeof u.email !== "string" || !u.email) return fail("provider_failed");
        write(PENDING_KEY, null);
        write(SESSION_KEY, { access: t.access, refresh: t.refresh, expiresAt: t.expiresAt, userId: u.id, email: u.email });
        return { ok: true, email: u.email, extra: h.extra };
      });
    }

    // A link can carry anyone's session. One this browser did not ask for (or
    // for another address) is held until the person confirms the address, so a
    // stranger's link can not quietly sign them in to the stranger's account.
    // This is also the normal path when the mail app opens another browser.
    function finishSignIn(confirmed) {
      var h = held;
      if (!h) return Promise.resolve(fail("signed_out"));
      if (h.error) { held = null; return Promise.resolve(fail(h.error)); }
      if (h.code) return finishCode(h);
      return send("GET", "/auth/v1/user", h.tokens.access).then(function (r) {
        if (held !== h) return fail("signed_out");
        if (r.status === 0 || r.status === 429 || r.status >= 500) return problem(r); // still held: try again
        var u = r.body;
        if (r.status !== 200 || !u || !UUID.test(String(u.id)) || typeof u.email !== "string" || !u.email) { held = null; return fail("link_bad"); }
        var p = read(PENDING_KEY);
        var asked = !!p && p.email === u.email.toLowerCase() && now() - p.at >= 0 && now() - p.at <= PENDING_MS;
        if (!asked && confirmed !== true) return fail("confirm", { email: u.email });
        held = null;
        write(PENDING_KEY, null);
        write(SESSION_KEY, { access: h.tokens.access, refresh: h.tokens.refresh, expiresAt: h.at + h.tokens.expiresAt, userId: u.id, email: u.email });
        return { ok: true, email: u.email, extra: asked ? p.extra : null };
      });
    }
    function dropSignIn() { held = null; }

    function signOut() {
      var s = session();
      held = null; dropAttempt();
      write(SESSION_KEY, null); write(PENDING_KEY, null);
      if (!s) return Promise.resolve({ ok: true });
      return send("POST", "/auth/v1/logout?scope=local", s.access).then(function () { return { ok: true }; });
    }

    // A refresh token works once, so only one refresh runs at a time, across
    // tabs where the browser has locks.
    function refresh(stale) {
      if (refreshing) return refreshing;
      var run = function () {
        var s = session();
        if (!s) return Promise.resolve(fail("signed_out"));
        if (s.access !== stale) return Promise.resolve({ ok: true, session: s }); // another tab did it
        return send("POST", "/auth/v1/token?grant_type=refresh_token", null, { refresh_token: s.refresh }).then(function (r) {
          var cur = session();
          if (!cur) return fail("signed_out"); // signed out meanwhile: do not bring it back
          if (cur.access !== s.access) return { ok: true, session: cur };
          if (r.status === 0 || r.status === 429 || r.status >= 500) return problem(r); // keep the session
          var t = r.status === 200 ? readTokens(r.body, now()) : null;
          if (!t) { write(SESSION_KEY, null); return fail("expired"); }
          var next = { access: t.access, refresh: t.refresh, expiresAt: t.expiresAt, userId: s.userId, email: s.email };
          write(SESSION_KEY, next);
          return { ok: true, session: next };
        });
      };
      var done = function (v) { refreshing = null; return v; };
      refreshing = (locks && locks.request ? locks.request(SESSION_KEY, run) : run()).then(done, function () { return done(fail("server")); });
      return refreshing;
    }

    // A signed-in request: refreshes first when the session is about to end,
    // and once more when the server says it already has. Another tab can change
    // the account meanwhile, so the request goes out only as the person who
    // started it: userId, or whoever is signed in now.
    function signedIn(method, path, body, headers, userId) {
      var s = session();
      if (!s) return Promise.resolve(fail("signed_out"));
      var who = userId || s.userId;
      var same = function (got) { return got.ok && got.session.userId !== who ? fail("switched") : got; };
      var ready = s.expiresAt - now() < REFRESH_EARLY_MS ? refresh(s.access) : Promise.resolve({ ok: true, session: s });
      return ready.then(same).then(function (got) {
        if (!got.ok) return got;
        return send(method, path, got.session.access, body, headers).then(function (r) {
          if (r.status !== 401) return r;
          return refresh(got.session.access).then(same).then(function (again) {
            if (!again.ok) return again;
            return send(method, path, again.session.access, body, headers).then(function (r2) {
              if (r2.status !== 401) return r2;
              var cur = session();
              if (cur && cur.access === again.session.access) write(SESSION_KEY, null);
              return fail("expired");
            });
          });
        });
      }).then(function (r) {
        if (r.ok === false) return r;
        if (r.status < 200 || r.status > 299) return problem(r);
        return Array.isArray(r.body) ? { ok: true, rows: r.body } : fail("server");
      });
    }

    // -------------------------------------------------------------- leagues
    var RETURN = { prefer: "return=representation" };

    // unreadable: rows that are there but can not be shown; the page says so.
    function list() {
      return signedIn("GET", TABLE + "?select=" + encodeURIComponent(LISTED) + "&order=updated_at.desc").then(function (r) {
        if (!r.ok) return r;
        var leagues = r.rows.map(function (row) {
          var head = rowHead(row);
          if (head) head.snake = row.draft_type === "snake";
          return head;
        }).filter(Boolean);
        return { ok: true, leagues: leagues, unreadable: r.rows.length - leagues.length };
      });
    }

    function one(r, none) {
      if (!r.ok) return r;
      if (!r.rows.length) return fail(none);
      var league = rowToLeague(r.rows[0]);
      return league ? { ok: true, league: league } : fail("unreadable");
    }

    // userId: set when this is one step of a longer action (see signedIn).
    function get(id, userId) {
      if (!UUID.test(String(id))) return Promise.resolve(fail("gone"));
      return signedIn("GET", TABLE + "?id=eq." + id + "&select=" + FULL, undefined, undefined, userId).then(function (r) { return one(r, "gone"); });
    }

    // The row's name is always the league's name.
    function payload(state) { var s = stateForServer(state); return { name: s.league.name, state: s }; }

    function add(state, userId) {
      return signedIn("POST", TABLE + "?select=" + FULL, payload(state), RETURN, userId).then(function (r) { return one(r, "server"); });
    }

    // version: the one this copy was loaded or last saved at. A conflict
    // returns `current`, the league as the other device left it.
    function save(id, version, state) {
      if (!UUID.test(String(id)) || !Number.isInteger(version)) return Promise.resolve(fail("gone"));
      var body = payload(state), who = (user() || {}).id;
      return signedIn("PATCH", TABLE + "?id=eq." + id + "&version=eq." + version + "&select=" + FULL, body, RETURN, who).then(function (r) {
        if (!r.ok || r.rows.length) return one(r, "server");
        return get(id, who).then(function (cur) {
          if (!cur.ok) return cur;
          // Our own save whose answer was lost: nothing to report.
          if (sameState(cur.league.state, body.state)) return cur;
          return fail("conflict", { current: cur.league });
        });
      });
    }

    // Copies the league as saved on the server, not as another tab shows it.
    function duplicate(id, name) {
      var who = (user() || {}).id;
      return get(id, who).then(function (r) { return r.ok ? add(duplicateState(r.league.state, name), who) : r; });
    }

    // Deletes only the version the person saw.
    function remove(id, version) {
      if (!UUID.test(String(id)) || !Number.isInteger(version)) return Promise.resolve(fail("gone"));
      var who = (user() || {}).id;
      return signedIn("DELETE", TABLE + "?id=eq." + id + "&version=eq." + version + "&select=id", undefined, RETURN, who).then(function (r) {
        if (!r.ok) return r;
        if (r.rows.length) return { ok: true };
        return get(id, who).then(function (cur) { return cur.ok ? fail("conflict", { current: cur.league }) : cur; });
      });
    }

    return { user: user, requestLink: requestLink, providers: providers, startProvider: startProvider, takeRedirect: takeRedirect, finishSignIn: finishSignIn, dropSignIn: dropSignIn,
      signOut: signOut, list: list, get: function (id) { return get(id); }, add: function (state) { return add(state); }, save: save, duplicate: duplicate, remove: remove };
  }

  // ------------------------------------------------------------------ saver
  // A draft changes faster than it saves. Two saves in flight would start from
  // the same version and the second would look like another device's conflict,
  // so one runs at a time and only the newest waiting state follows it.
  // push(state) resolves with the result of the save that covered that state.
  // After a conflict or a deleted league nothing more is sent until keepMine().
  function createSaver(account, league) {
    var id = league.id, version = league.version, running = false, waiting = null, stopped = null;
    function next() {
      if (running || !waiting) return;
      var job = waiting;
      waiting = null; running = true;
      account.save(id, version, job.state).then(function (r) {
        if (r.ok) version = r.league.version;
        else if (r.error === "conflict" || r.error === "gone" || r.error === "unreadable") stopped = r;
        running = false;
        job.done.forEach(function (f) { f(r); });
        if (stopped && waiting) { var w = waiting; waiting = null; w.done.forEach(function (f) { f(stopped); }); }
        next();
      });
    }
    return {
      id: id,
      version: function () { return version; },
      stopped: function () { return stopped; },
      push: function (state) {
        if (stopped) return Promise.resolve(stopped);
        var copy = C.normalizeState(state); // the page changes its state in place
        return new Promise(function (resolve) {
          waiting = { state: copy, done: (waiting ? waiting.done : []).concat([resolve]) };
          next();
        });
      },
      // The person chose this device's copy over the one the conflict showed.
      keepMine: function (state) {
        if (!stopped || stopped.error !== "conflict") return Promise.resolve(stopped || fail("refused"));
        version = stopped.current.version; stopped = null;
        return this.push(state);
      }
    };
  }

  var DraftAccount = {
    SESSION_KEY: SESSION_KEY, PENDING_KEY: PENDING_KEY, ATTEMPT_KEY: ATTEMPT_KEY, REDIRECT: REDIRECT,
    DUPLICATE_STATE: DUPLICATE_STATE, DUPLICATE_LEAGUE: DUPLICATE_LEAGUE,
    duplicateState: duplicateState, rowToLeague: rowToLeague, stateForServer: stateForServer, takeAuthHash: takeAuthHash, takeAuthQuery: takeAuthQuery,
    create: create, createSaver: createSaver
  };
  root.DraftAccount = DraftAccount;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftAccount;
})(typeof globalThis !== "undefined" ? globalThis : this);
