// DDF draft tool: "Your leagues" on Setup, and the line under the header that
// says which league is open and whether it is saved (JEG-2283). The requests
// are draft-account.js's; which copy is kept, and when, is decided here.
// Design and rules: docs/draft-tool/saved-leagues.md.
//
// Nothing here runs a request, writes storage or shows a line until someone
// presses Sign in. Results that come back later redraw this card and that line only,
// never the board, so a save can not disturb what is being typed.
//
// What keeps a draft from being lost or written over another:
// - `cur` is the draft on this page. Its league id travels with the draft's own
//   link token (OPEN_KEY), so a draft another tab stored never picks up an id.
// - Until the account confirms this exact draft, a copy sits under its own key
//   (KEPT_KEY + cur.key). Only a confirmed save or a person's Delete removes it.
// - A save names the version it started from. Anything newer in the account, or
//   changes made while signed out, wait for the person (cur.choice).
(function (root) {
  "use strict";

  var OPEN_KEY = "ddf:draft:open", KEPT_KEY = "ddf:draft:unsaved:";
  var RETRY_MS = 20000, RECHECK_MS = 30000, TIMEOUT_MS = 20000, WAYS_MS = 5000, LEAVE_MS = 15000;
  var NEW_NAME = "New league";
  var STAYS = "This draft is not saved to your account and this browser could not keep a copy, so it stays open. Use Copy link to keep it, then try again.";

  // The official marks, unchanged (JEG-2393): Google's from its button pack
  // (developers.google.com/identity/branding-guidelines, the neutral square
  // button without its background), Apple's from its web button, with the
  // padding Apple requires (6 6 44 44 is the whole logo file).
  var MARKS = {
    google: '<svg viewBox="10 10 20 20" fill="none" aria-hidden="true" focusable="false"><mask id="lg-g-mask0" style="mask-type:alpha" maskUnits="userSpaceOnUse" x="10" y="10" width="20" height="20"><path d="M29.3987 18.1814H19.9849V22.0445H25.3598C25.1286 23.294 24.4294 24.3596 23.3676 25.0712C22.4746 25.6716 21.3266 26.0211 19.9849 26.0211C17.3864 26.0211 15.1823 24.2666 14.3947 21.9004C14.1952 21.2989 14.0853 20.6599 14.0853 19.9983C14.0853 19.3367 14.1952 18.6966 14.3947 18.0962C15.1823 15.7311 17.3864 13.9755 19.9849 13.9755C21.4524 13.9755 22.767 14.4816 23.8039 15.4713L26.6653 12.6057C24.936 10.9908 22.6786 10 19.9849 10C16.0832 10 12.705 12.2414 11.0618 15.5076C10.383 16.8592 10 18.3834 10 19.9994C10 21.6155 10.383 23.1396 11.0618 24.4913C12.705 27.7597 16.0832 30 19.9849 30C22.6797 30 24.9485 29.1137 26.6018 27.5861C28.4887 25.8452 29.5732 23.2702 29.5732 20.2275C29.5732 19.5182 29.5131 18.835 29.3987 18.1825V18.1814Z" fill="#E94FFF"/></mask><g mask="url(#lg-g-mask0)"><g filter="url(#lg-g-f0)"><g clip-path="url(#lg-g-clip)"><g transform="matrix(0.00804129 -0.00805186 0.00804128 0.00805186 19.6819 19.7927)"><foreignObject x="-2105.64" y="-2105.64" width="4211.29" height="4211.29"><div xmlns="http://www.w3.org/1999/xhtml" style="background:conic-gradient(from 90deg,rgba(255, 70, 65, 1) 0deg,rgba(255, 70, 65, 1) 4.14555deg,rgba(49, 134, 255, 1) 39.154deg,rgba(49, 134, 255, 1) 72.0044deg,rgba(0, 165, 183, 1) 96.7463deg,rgba(14, 188, 95, 1) 120.897deg,rgba(14, 188, 95, 1) 154.722deg,rgba(108, 196, 0, 1) 179.136deg,rgba(255, 204, 0, 1) 203.588deg,rgba(255, 211, 20, 1) 226.915deg,rgba(255, 204, 0, 1) 251.688deg,rgba(255, 106, 43, 1) 273.129deg,rgba(253, 70, 65, 1) 289.305deg,rgba(255, 70, 65, 1) 359.593deg,rgba(255, 70, 65, 1) 360deg);height:100%;width:100%;opacity:1"></div></foreignObject></g></g><path d="M7.25922 19.7927C7.25922 12.6759 13.0209 6.90668 20.1283 6.90668C27.2357 6.90668 32.9973 12.6759 32.9973 19.7927C32.9973 26.9094 27.2357 32.6786 20.1283 32.6786C13.0209 32.6786 7.25921 26.9094 7.25922 19.7927Z"/></g><g filter="url(#lg-g-f1)"><ellipse cx="20.0496" cy="20.2413" rx="5.39634" ry="2.83537" transform="rotate(24.4473 20.0496 20.2413)" fill="#3186FF"/></g><g filter="url(#lg-g-f2)"><ellipse cx="33.3538" cy="18.2155" rx="7.43918" ry="3.09357" fill="#3186FF"/></g><g filter="url(#lg-g-f3)"><ellipse cx="25.2744" cy="16.2195" rx="7.40854" ry="2.37805" fill="#FF4641"/></g><g filter="url(#lg-g-f4)"><ellipse cx="29.5427" cy="12.9268" rx="7.40854" ry="2.37805" fill="#FF5B8B"/></g><g filter="url(#lg-g-f5)"><ellipse cx="24.4817" cy="19.878" rx="8.5061" ry="3.10976" fill="#3186FF"/></g><g filter="url(#lg-g-f6)"><ellipse cx="25.1842" cy="14.0197" rx="4.53882" ry="2.37805" transform="rotate(-28.6599 25.1842 14.0197)" fill="#FF4641"/></g></g><defs><filter id="lg-g-f0" x="5.25922" y="4.90668" width="29.7381" height="29.772" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feFlood flood-opacity="0" result="BackgroundImageFix"/><feBlend mode="normal" in="SourceGraphic" in2="BackgroundImageFix" result="shape"/><feGaussianBlur stdDeviation="1" result="effect1_foregroundBlur"/></filter><clipPath id="lg-g-clip"><path d="M7.25922 19.7927C7.25922 12.6759 13.0209 6.90668 20.1283 6.90668C27.2357 6.90668 32.9973 12.6759 32.9973 19.7927C32.9973 26.9094 27.2357 32.6786 20.1283 32.6786C13.0209 32.6786 7.25921 26.9094 7.25922 19.7927Z"/></clipPath><filter id="lg-g-f1" x="12.9977" y="14.828" width="14.1038" height="10.8265" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feFlood flood-opacity="0" result="BackgroundImageFix"/><feBlend mode="normal" in="SourceGraphic" in2="BackgroundImageFix" result="shape"/><feGaussianBlur stdDeviation="1" result="effect1_foregroundBlur"/></filter><filter id="lg-g-f2" x="23.9146" y="13.1219" width="18.8784" height="10.1871" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feFlood flood-opacity="0" result="BackgroundImageFix"/><feBlend mode="normal" in="SourceGraphic" in2="BackgroundImageFix" result="shape"/><feGaussianBlur stdDeviation="1" result="effect1_foregroundBlur"/></filter><filter id="lg-g-f3" x="15.8659" y="11.8415" width="18.8171" height="8.7561" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feFlood flood-opacity="0" result="BackgroundImageFix"/><feBlend mode="normal" in="SourceGraphic" in2="BackgroundImageFix" result="shape"/><feGaussianBlur stdDeviation="1" result="effect1_foregroundBlur"/></filter><filter id="lg-g-f4" x="20.1341" y="8.54878" width="18.8171" height="8.7561" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feFlood flood-opacity="0" result="BackgroundImageFix"/><feBlend mode="normal" in="SourceGraphic" in2="BackgroundImageFix" result="shape"/><feGaussianBlur stdDeviation="1" result="effect1_foregroundBlur"/></filter><filter id="lg-g-f5" x="13.9756" y="14.7683" width="21.0122" height="10.2195" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feFlood flood-opacity="0" result="BackgroundImageFix"/><feBlend mode="normal" in="SourceGraphic" in2="BackgroundImageFix" result="shape"/><feGaussianBlur stdDeviation="1" result="effect1_foregroundBlur"/></filter><filter id="lg-g-f6" x="19.0404" y="9.0042" width="12.2878" height="10.0309" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB"><feFlood flood-opacity="0" result="BackgroundImageFix"/><feBlend mode="normal" in="SourceGraphic" in2="BackgroundImageFix" result="shape"/><feGaussianBlur stdDeviation="1" result="effect1_foregroundBlur"/></filter></defs></svg>',
    apple: '<svg viewBox="6 6 44 44" aria-hidden="true" focusable="false"><path fill="currentColor" d="M28.2226562,20.3846154 C29.0546875,20.3846154 30.0976562,19.8048315 30.71875,19.0317864 C31.28125,18.3312142 31.6914062,17.352829 31.6914062,16.3744437 C31.6914062,16.2415766 31.6796875,16.1087095 31.65625,16 C30.7304687,16.0362365 29.6171875,16.640178 28.9492187,17.4494596 C28.421875,18.06548 27.9414062,19.0317864 27.9414062,20.0222505 C27.9414062,20.1671964 27.9648438,20.3121424 27.9765625,20.3604577 C28.0351562,20.3725366 28.1289062,20.3846154 28.2226562,20.3846154 Z M25.2929688,35 C26.4296875,35 26.9335938,34.214876 28.3515625,34.214876 C29.7929688,34.214876 30.109375,34.9758423 31.375,34.9758423 C32.6171875,34.9758423 33.4492188,33.792117 34.234375,32.6325493 C35.1132812,31.3038779 35.4765625,29.9993643 35.5,29.9389701 C35.4179688,29.9148125 33.0390625,28.9122695 33.0390625,26.0979021 C33.0390625,23.6579784 34.9140625,22.5588048 35.0195312,22.474253 C33.7773438,20.6382708 31.890625,20.5899555 31.375,20.5899555 C29.9804688,20.5899555 28.84375,21.4596313 28.1289062,21.4596313 C27.3554688,21.4596313 26.3359375,20.6382708 25.1289062,20.6382708 C22.8320312,20.6382708 20.5,22.5950413 20.5,26.2911634 C20.5,28.5861411 21.3671875,31.013986 22.4335938,32.5842339 C23.3476562,33.9129053 24.1445312,35 25.2929688,35 Z"/></svg>'
  };
  var WAY_NAMES = { google: "Google", apple: "Apple" };

  // host: {app, esc, player, plural, preview(), latest(): the newest link save,
  //   replace(state): put another draft on the page, render, setView, beta(), setBeta(text), address()}
  function create(host) {
    var A = root.DraftAccount, C = root.DraftCore, doc = root.document;
    var app = host.app, esc = host.esc;
    var local = storageOf("localStorage"), session = storageOf("sessionStorage");
    var account = A.create({ url: root.DraftData.CONFIG.url, key: root.DraftData.CONFIG.key, storage: local, tabStorage: session, fetch: limitedFetch });

    var cur = null;         // the draft on this page, once there is one
    var seen = null;        // the person this page last drew
    var list = null, unreadable = 0, listError = null, listing = 0;
    var busy = false, note = null, gone = null, goneKey = null, asking = null, timer = null, blankDraft = null;
    var form = null;        // {kind: "new" | "duplicate", name}
    // open: the person pressed Sign in. ways: the providers that are on, or null until known.
    var sign = { email: "", sent: null, error: null, confirm: null, retry: false, open: false, ways: null, working: false };
    var back = null;        // ends the wait for Google's or Apple's page to open
    var leaving = false;    // signing out with changes that are not saved: asked first
    var redirected = false, signingOut = false;

    function $(id) { return doc.getElementById(id); }
    function on() { return !app.preview; }
    function storageOf(name) { try { return root[name]; } catch (e) { return null; } }
    function readJson(store, k) { try { return JSON.parse(store.getItem(k)); } catch (e) { return null; } }
    function put(store, k, value) { try { store.setItem(k, value); return store.getItem(k) === value; } catch (e) { return false; } }
    function drop(k) { try { local.removeItem(k); } catch (e) { /* nothing kept */ } }
    // A request that never answers would leave the card waiting for good.
    function limitedFetch(url, init) {
      var limit = root.AbortSignal && root.AbortSignal.timeout ? { signal: root.AbortSignal.timeout(TIMEOUT_MS) } : {};
      return root.fetch(url, Object.assign(limit, init));
    }
    function userId() { var u = account.user(); return u ? u.id : null; }

    // Two copies are the same when the account would store the same thing.
    function canon(state) {
      return JSON.stringify(A.stateForServer(state), function (_k, v) {
        if (!v || typeof v !== "object" || Array.isArray(v)) return v;
        var out = {};
        Object.keys(v).sort().forEach(function (k) { out[k] = v[k]; });
        return out;
      });
    }
    function newState(name) { var lg = C.defaultLeague(); if (name) lg.name = name; return C.newState(lg); }
    function blank(state) { return canon(state) === (blankDraft = blankDraft || canon(newState())); }

    // base: the draft as it is known to be somewhere else (the account, or the
    // link it was opened from). null: nowhere else.
    // token: the link it was loaded from. copyOf: the key of the draft on this
    // page it is a copy of. The Game plan finds its first plan by these and id.
    function draft(more) {
      return Object.assign({ id: null, userId: null, version: null, key: Date.now().toString(36) + Math.random().toString(36).slice(2, 10), base: null, saver: null,
        checked: false, checkedAt: 0, checking: null, saves: 0, choice: null, error: null, out: false, last: null, kept: true, old: [], lost: null, token: null, copyOf: null }, more || {});
    }
    function savedDraft(league, who) {
      return draft({ id: league.id, userId: who, version: league.version, base: canon(league.state), saver: A.createSaver(account, league), checked: true, checkedAt: Date.now() });
    }
    function attach(d, league) {
      d.id = league.id; d.version = league.version; d.saver = A.createSaver(account, league);
      d.base = canon(league.state); d.checked = true; d.checkedAt = Date.now(); d.choice = d.error = d.lost = null; d.out = false;
    }
    function version(d) { return d.saver ? d.saver.version() : d.version; }
    function dirty() { var now = canon(app.state); return now !== cur.base && !(!cur.id && blank(app.state)); }

    // ------------------------------------------------ copies in this browser
    function kept() {
      var out = [];
      try {
        for (var i = 0; i < local.length; i += 1) {
          var k = local.key(i), e = k.indexOf(KEPT_KEY) === 0 ? readJson(local, k) : null;
          if (e && typeof e.token === "string" && typeof e.userId === "string") { e.key = k; out.push(e); }
        }
      } catch (e) { return []; }
      return out.sort(function (a, b) { return b.at - a.at; });
    }
    function entry(token, state, more) {
      return Object.assign({ token: token, id: null, version: null, userId: userId(), at: Date.now(), name: state.league.name,
        picks: state.picks.length, snake: !!state.snake }, more);
    }
    // Written together with the draft's own link, by the same token.
    function persist() {
      if (host.moved) host.moved();
      var who = cur && (cur.userId || userId());
      if (!who) return;
      var d = dirty();
      if (!app.token) { cur.kept = !d; return; } // this browser can't make links
      var e = entry(app.token, app.state, { id: cur.id, version: version(cur), userId: who, out: cur.out, dirty: d }), text = JSON.stringify(e);
      put(session, OPEN_KEY, text); put(local, OPEN_KEY, text);
      if (d) cur.kept = put(local, KEPT_KEY + cur.key, text); else drop(KEPT_KEY + cur.key);
      if (!d || cur.kept) { cur.old.forEach(drop); cur.old = []; }
    }
    // d is about to be left at once, maybe while its newest change is still being
    // made into a link: its copy is made from the draft itself, not app.token.
    function keepLatest(d) {
      if (!dirty()) return;
      var state = C.normalizeState(app.state); // the page changes its state in place
      d.left = canon(app.state);
      C.encodeState(state).then(function (token) {
        if (d.base === d.left) return; // a save that was still running has confirmed it
        put(local, KEPT_KEY + d.key, JSON.stringify(entry(token, state, { id: d.id, version: version(d), userId: d.userId, out: d.out, dirty: true })));
        paint();
      }, function () { /* the copy persist() made stays */ });
    }
    // Which league the draft just loaded belongs to: the one stored with the
    // same token, this tab's first. Before anything changes or saves it.
    function begin(token) {
      cur = draft({ token: token });
      if (!on() || !token) return;
      var from = [readJson(session, OPEN_KEY), readJson(local, OPEN_KEY)].filter(function (p) { return p && p.token === token && typeof p.userId === "string"; })[0];
      var copies = kept().filter(function (e) { return e.token === token; });
      from = from || copies.filter(function (e) { return e.userId === userId(); })[0] || copies[0];
      if (!from) return;
      copies = copies.filter(function (e) { return e.id === (from.id || null) && e.userId === from.userId; }); // only this person's, for this league
      cur.id = from.id || null; cur.userId = from.userId; cur.version = from.version; cur.out = !!from.out; cur.last = canon(app.state);
      if (from.dirty === false) cur.base = canon(app.state);
      cur.old = copies.map(function (e) { return e.key; });
    }

    // --------------------------------------------------------------- saving
    // After every save of the link. Not waited for.
    function saved() {
      if (!on() || !cur) return;
      // Changed while signed out: not the same as a draft that only loads then.
      var now = canon(app.state);
      if (cur.id && !userId() && cur.last !== null && now !== cur.last) cur.out = true;
      if (cur.last !== null && now !== cur.last) { cur.fresh = false; if (!gone) note = null; } // about the draft before this change
      cur.last = now;
      persist();
      sync();
    }
    function mine(d) { return d === cur && d.userId === userId(); }

    function sync() {
      var d = cur;
      if (d.id && d.userId === userId() && !d.choice) {
        if (d.checking) return d.checking;
        if (!d.checked) return check(d, false);
        if (dirty()) {
          d.saves += 1;
          paint();
          return d.saver.push(app.state).then(function (r) { d.saves -= 1; result(d, r); });
        }
      }
      if (d.checked && !dirty()) d.error = null;
      paint();
      return Promise.resolve();
    }
    function result(d, r) {
      if (r.ok) {
        d.base = canon(r.league.state); d.version = r.league.version; d.error = null;
        listed(r.league, d.userId);
        if (d === cur && note && note.text === STAYS) note = null; // it is saved now
        // Left behind while its last save was still running.
        if (d !== cur && d.base === d.left) drop(KEPT_KEY + d.key);
      }
      if (d !== cur) return paint();
      if (!r.ok) failed(d, r);
      persist();
      paint();
    }
    function failed(d, r) {
      if (!mine(d)) return session_changed();
      if (r.error === "conflict") { d.choice = { current: r.current, out: false }; note = null; }
      else if (r.error === "gone") lost(d);
      else { d.error = r; if (r.error === "unreadable") d.checked = false; }
      retryLater();
    }
    // Deleted somewhere else: this page's copy is now the only one.
    function lost(d) {
      if (list) list = list.filter(function (l) { return l.id !== d.id; });
      d.lost = app.state.league.name; d.id = d.version = d.saver = d.base = d.error = null; d.out = false;
    }

    // Has the account's copy moved on? quiet: only speak up when it has.
    function check(d, quiet) {
      d.checking = account.get(d.id).then(function (r) {
        d.checking = null;
        if (d !== cur) return undefined;
        if (!mine(d)) return session_changed();
        if (!r.ok) {
          if (!quiet || r.error === "gone") { failed(d, r); persist(); }
          return paint();
        }
        var known = version(d);
        if (canon(r.league.state) === canon(app.state)) attach(d, r.league);
        // Nothing here that the account has not had: the newer copy opens by itself.
        else if (r.league.version > known && d.base === canon(app.state) && !d.out && !busy) {
          return become(Object.assign(savedDraft(r.league, d.userId), { fresh: true }), r.league.state, "Opened the newer copy from your account. It was changed on another device or in another tab.");
        }
        else if (r.league.version !== known || d.out) { d.checked = true; d.error = null; d.choice = { current: r.league, out: r.league.version === known }; }
        else { attach(d, r.league); persist(); return sync(); }
        persist();
        return paint();
      });
      paint();
      return d.checking;
    }
    function retryLater() {
      if (timer || !cur || !cur.error || ["offline", "busy", "server"].indexOf(cur.error.error) === -1) return;
      timer = root.setTimeout(function () { timer = null; again(); }, RETRY_MS);
    }
    function again() {
      if (!cur || !userId()) return;
      if (list === null) loadList();
      if (cur.error || !cur.checked || dirty()) sync();
    }
    // Everything typed so far is saved, or known not to be. -> is it in the account?
    function settle(tries) {
      var left = tries == null ? 5 : tries;
      return new Promise(function (r) { root.setTimeout(r, 0); }).then(host.latest).then(function () {
        var d = cur;
        persist();
        if (!dirty()) return true;
        if (!d.id || d.choice || d.userId !== userId() || !left) return false;
        return sync().then(function () { return d !== cur || d.error || d.choice ? false : settle(left - 1); });
      });
    }

    // ------------------------------------------------------- who is signed in
    function session_changed() {
      var was = seen;
      if (!cur) return undefined; // still loading: start() looks again
      if (userId() === seen) return paint();
      seen = userId();
      list = listError = form = gone = note = null; leaving = false; listing += 1;
      if (!seen) {
        if (was && !signingOut) note = { bad: true, text: "You are signed out. Sign in again to save to your account." };
        return paint();
      }
      sign.sent = sign.error = null; sign.email = ""; sign.open = false;
      if (cur.userId && cur.userId !== seen) {
        persist(); // the other person's unsaved changes stay theirs
        keepLatest(cur);
        cur = draft({ userId: seen, base: canon(app.state), copyOf: cur.key });
      } else { cur.userId = seen; cur.checked = false; cur.error = cur.choice = null; }
      persist();
      loadList();
      return sync();
    }
    function loadList() {
      var n = listing += 1;
      listError = null;
      return account.list().then(function (r) {
        if (n !== listing) return undefined;
        if (r.ok) { list = r.leagues; unreadable = r.unreadable; } else listError = r;
        return userId() === seen ? paint() : session_changed();
      });
    }
    // who: the person the request was for. Another one may be signed in by now.
    function listed(league, who) {
      if (!list || who !== seen || who !== userId()) return;
      var row = { id: league.id, name: league.name, updatedAt: league.updatedAt }, at = list.map(function (l) { return l.id; }).indexOf(league.id);
      if (at === -1) list.unshift(row); else list[at] = row;
    }

    // Before anything else reads the address: a sign-in link's part, or what
    // Google or Apple sent back, is taken out of it and out of the browser's
    // history. The draft this tab left with goes back in.
    function redirect() {
      if (!on()) return false;
      var got = account.takeRedirect(root.location.hash, root.location.search);
      if (!got.found) return false;
      var hash = got.clean || got.back;
      try { root.history.replaceState(null, "", root.location.origin + root.location.pathname + got.search + hash); } catch (e) { root.location.hash = hash; }
      redirected = true; sign.yes = false;
      return true;
    }
    function start() {
      if (!on()) return;
      session_changed();
      if (redirected) { host.setView("setup"); finish(false); }
    }
    function finish(yes) {
      redirected = false;
      return act(function () {
        sign.working = true; paint();
        return account.finishSignIn(yes).then(function (r) {
          sign.working = false;
          sign.confirm = r.error === "confirm" ? r.email : null;
          sign.retry = !r.ok && ["offline", "busy", "server"].indexOf(r.error) !== -1;
          sign.error = r.ok || r.error === "confirm" ? null : r.message;
          if (!r.ok) {
            if (sign.error && !account.user()) openSignIn();
            return;
          }
          if (r.extra && typeof r.extra.beta === "string" && r.extra.beta) host.setBeta(r.extra.beta);
          session_changed();
          note = "Signed in as " + r.email + ".";
        });
      }, yes ? "lg-title" : null);
    }
    // The ways to sign in are read only now. Without an answer in a few seconds
    // the email form is there by itself, and a later answer does not move it.
    function openSignIn() {
      sign.open = true; sign.ways = null;
      paint();
      var late = new Promise(function (r) { root.setTimeout(function () { r({ ok: false }); }, WAYS_MS); });
      return Promise.race([account.providers(), late]).then(function (r) { sign.ways = r.ok ? r.on : []; paint(); });
    }
    function firstWay() { focus(sign.ways && sign.ways.length ? "lg-" + sign.ways[0] : "lg-email"); }
    // Leaves the page, so the draft is saved first and its link goes along: by
    // the time this tab is back, another one may have stored a different draft.
    function leaveFor(provider) {
      return act(function () {
        sign.error = null; sign.retry = false;
        return host.latest().then(function (token) {
          if (!token && !blank(app.state)) { sign.error = "This browser can't keep this draft while you sign in there. Use an emailed link."; return undefined; }
          persist();
          return account.startProvider(provider, { extra: { beta: host.beta() }, back: token ? "#s=" + token : "" }).then(function (r) {
            if (!r.ok) { sign.error = r.message; return undefined; }
            root.location.assign(r.url);
            return new Promise(function (done) { back = done; root.setTimeout(done, LEAVE_MS); });
          });
        });
      }, "lg-" + provider);
    }
    function sendLink() {
      var el = $("lg-email");
      if (el) sign.email = el.value;
      return act(function () {
        return account.requestLink(sign.email, { beta: host.beta() }).then(function (r) {
          sign.sent = r.ok ? r.email : null;
          sign.error = r.ok ? null : { refused: "The email could not be sent. For now it only goes to addresses that were added to this project. Check the address, or ask for yours to be added.",
            busy: "The email was not sent: too many were asked for. Only about 2 an hour can go out. If one already arrived, use its link. If not, try again in an hour.",
            server: "The email could not be sent. Try again later.", offline: "The email was not sent: the server could not be reached. Check your connection and try again." }[r.error] || r.message;
        });
      }).then(function () { focus(sign.sent ? "lg-other-email" : "lg-email"); });
    }
    function signOut(sure) {
      return act(function () {
        return (sure ? Promise.resolve(true) : settle()).then(function (ok) {
          if (!ok && !sure) { leaving = true; return undefined; }
          persist();
          signingOut = true;
          return account.signOut().then(session_changed).then(function () { signingOut = false; });
        });
      }, null).then(function () { focus(leaving ? "lg-stay" : "lg-sign-in"); });
    }

    // -------------------------------------------------------------- actions
    // One at a time. The board stays usable; the buttons here wait.
    function act(fn, focusId) {
      if (busy) return Promise.resolve();
      busy = true; note = null; leaving = false;
      paint();
      return Promise.resolve().then(fn).catch(function () { note = { bad: true, text: "Something went wrong. This draft was left as it is." }; }).then(function () {
        busy = false;
        paint();
        if (focusId) focus(focusId);
      });
    }
    function focus(id) { var el = $(id); if (el && doc.activeElement !== el) el.focus({ preventScroll: true }); }
    function bad(r) { if (userId() !== seen) session_changed(); note = { bad: true, text: r.message }; }

    // Puts another draft on the page. Called only once settle() has run: the
    // draft being left is in the account, or its copy is in this browser.
    function become(next, state, said) {
      var was = cur, name = app.state.league.name, kind = dirty() ? (was.id ? "league" : "draft") : null;
      if (kind && !was.kept) {
        note = { bad: true, text: STAYS };
        return false;
      }
      was.left = canon(app.state);
      form = gone = null;
      cur = next;
      host.replace(state);
      note = said + (kind === "league" ? " Changes to " + name + " are not in your account. They are kept in this browser, below." : kind ? " The draft you had open is kept in this browser, below." : "");
      return true;
    }
    // get() -> an account result with a league. Then this draft is saved, and
    // the page moves to that one.
    function moveTo(get, said, copyOf) {
      var from = cur, who = userId();
      return get().then(function (r) {
        if (!r.ok) return bad(r);
        listed(r.league, who);
        return settle().then(function () {
          if (cur !== from || seen !== userId()) return paint(); // another draft was opened meanwhile
          return become(Object.assign(savedDraft(r.league, who), { copyOf: copyOf || null }), r.league.state, said(r.league.name));
        });
      });
    }
    function openLeague(id) {
      if (cur.id === id) return undefined;
      return act(function () { return moveTo(function () { return account.get(id); }, function (n) { return "Opened " + n + "."; }); }, "lg-open-" + id);
    }
    function submitForm() {
      if (!form) return undefined;
      var el = $("lg-name"), kind = form.kind, id = cur.id, name;
      if (el) form.name = el.value;
      name = form.name.trim();
      if (!name) { form.error = "Enter a name."; paint(); return focus("lg-name"); }
      return act(function () {
        if (kind === "new") return moveTo(function () { return account.add(newState(name)); }, function (n) { return "Made " + n + ". Import its settings below."; });
        return settle().then(function (ok) {
          if (!ok || cur.id !== id) { note = { bad: true, text: "Not duplicated: this league has changes that are not in your account yet." }; return undefined; }
          return moveTo(function () { return account.duplicate(id, name); }, function (n) { return "Opened " + n + ". Settings and preferences are copied, and its draft is empty."; });
        });
      }).then(function () { focus(form ? "lg-name" : cur.id ? "lg-open-" + cur.id : "lg-new"); });
    }
    function saveAsLeague() {
      var d = cur, who = userId();
      return act(function () {
        return host.latest().then(function () { return d === cur && who === userId() ? account.add(app.state) : null; }).then(function (r) {
          if (!r) return undefined; // someone else signed in meanwhile
          if (!r.ok) return bad(r);
          listed(r.league, who);
          if (d !== cur) return undefined;
          attach(d, r.league);
          d.userId = who;
          // The same draft in the tab that asked for the sign-in link.
          kept().forEach(function (e) { if (!e.id && e.token === app.token && e.userId === who) drop(e.key); });
          note = "Saved " + r.league.name + " to your leagues.";
          persist();
          return sync();
        });
      }).then(function () { focus(cur.id ? "lg-open-" + cur.id : "lg-save"); });
    }

    // The copy not chosen stays in this browser as a draft of its own.
    function choose(which) {
      var d = cur, other = d.choice && d.choice.current;
      if (!other) return undefined;
      return act(function () {
        return host.latest().then(function () { return which === "mine" ? C.encodeState(other.state) : app.token; }).then(function (token) {
          if (d !== cur || !d.choice) return undefined;
          var spare = which === "mine" ? other.state : app.state;
          if (!token || !put(local, KEPT_KEY + draft().key, JSON.stringify(entry(token, spare, { userId: d.userId, at: which === "mine" ? Date.parse(other.updatedAt) : Date.now() })))) {
            note = { bad: true, text: "This browser could not keep the other copy, so nothing was changed. Use Copy link to keep this one, then try again." };
            return undefined;
          }
          if (which === "mine") {
            attach(d, other);
            persist();
            return sync().then(function () { if (!cur.choice) note = "Kept this page's copy. The other one is kept in this browser, below."; });
          }
          drop(KEPT_KEY + d.key);
          d.base = canon(app.state); // kept above
          become(savedDraft(other, d.userId), other.state, "Opened the copy from your account. This page's copy is kept in this browser, below.");
          return undefined;
        });
      }).then(function () { focus(cur.choice ? "lg-mine" : "lg-open-" + cur.id); });
    }

    function openKept(key) {
      var e = kept().filter(function (x) { return x.key === key; })[0], from = cur;
      if (!e) return paint();
      return act(function () {
        return C.decodeLink("#s=" + e.token).then(function (st) {
          if (!st || st.error) { note = { bad: true, text: "That copy could not be read. It was left as it is." }; return undefined; }
          return settle().then(function () {
            if (cur !== from) return;
            become(draft({ id: e.id || null, userId: e.userId, version: e.version, out: !!e.out, old: sameDraft(key), token: e.token }), st, "Opened " + e.name + ".");
          });
        });
      }, "lg-title");
    }

    // A draft open in two tabs can have two copies here; the list shows one.
    function sameDraft(key) {
      var all = kept(), e = all.filter(function (x) { return x.key === key; })[0];
      return e ? all.filter(function (x) { return x.token === e.token && x.userId === e.userId; }).map(function (x) { return x.key; }) : [];
    }

    // ---- delete, asked first
    function ask(what, title, text) {
      asking = what;
      $("lg-ask-title").textContent = title; $("lg-ask-text").textContent = text;
      $("lg-ask").showModal();
      $("lg-ask-yes").focus();
    }
    function askDelete(key) {
      if (busy) return undefined;
      if (key) {
        var e = kept().filter(function (x) { return x.key === key; })[0];
        return e ? ask({ key: key }, "Delete this copy of " + e.name + "?", "It is only in this browser, so it can't be brought back.") : paint();
      }
      return ask({ id: cur.id }, "Delete " + app.state.league.name + "?", "Its settings, preferences and " + count(app.state) + " go from your account, on every device.");
    }
    function answered() {
      var what = asking;
      asking = null;
      $("lg-ask").close();
      if (!what) return undefined;
      if (what.key) { sameDraft(what.key).forEach(drop); note = null; paint(); return focus("lg-title"); }
      if (what.id !== cur.id) return paint();
      return act(function () {
        var d = cur;
        return settle().then(function () {
          if (d !== cur || d.choice || !mine(d)) return undefined;
          if (!d.saver) return bad(d.error || { message: "Your account could not be checked, so nothing was deleted." });
          return account.remove(d.id, version(d)).then(function (r) {
            if (!r.ok) {
              if (r.error === "conflict" && d === cur) {
                d.choice = { current: r.current, out: false };
                note = { bad: true, text: "Not deleted: this league was changed somewhere else." };
              } else if (r.error === "gone" && d === cur) { lost(d); persist(); } else bad(r);
              return undefined;
            }
            if (list) list = list.filter(function (l) { return l.id !== d.id; });
            if (d !== cur) return undefined;
            var state = C.normalizeState(app.state);
            drop(KEPT_KEY + d.key);
            d.base = canon(app.state);
            become(draft({ userId: userId() }), newState(), "Deleted " + state.league.name + ".");
            gone = state; goneKey = d.key;
            return undefined;
          });
        });
      }).then(function () { focus(gone ? "lg-undo" : "lg-title"); });
    }
    function undoDelete() {
      var state = gone;
      return act(function () { return moveTo(function () { return account.add(state); }, function (n) { return "Put " + n + " back."; }, goneKey); })
        .then(function () { focus(cur.id ? "lg-open-" + cur.id : "lg-undo"); });
    }

    // ----------------------------------------------- what the page tells us
    // A link is opened over the draft on this page.
    // -> why it can not be: the draft on the page would be lost. Otherwise "".
    function linkOpened(state, token) {
      if (!cur) return "";
      if (!on()) { cur = draft({ token: token }); return ""; } // the review preview: no accounts, still another draft
      persist();
      if (dirty() && !cur.kept) return STAYS;
      cur.left = canon(app.state);
      cur = draft({ userId: userId(), base: canon(state), token: token });
      gone = null; note = null;
      return "";
    }
    // Text to confirm before an import replaces a saved league with another one.
    function importWarning(league) {
      if (!cur || !cur.id) return "";
      var lg = app.state.league, fresh = newState(lg.name);
      if (canon(app.state) === canon(fresh) || (lg.leagueId && lg.leagueId === league.leagueId) || lg.name.trim().toLowerCase() === String(league.name || "").trim().toLowerCase()) return "";
      return "This replaces " + lg.name + " in your account. To keep it, use New league first.";
    }

    // ---------------------------------------------------------------- words
    function count(state) { return host.plural(state.picks.length, app.state.snake || state.snake ? "pick" : "sale"); }
    function when(at) {
      var d = new Date(at);
      return isNaN(d) ? "" : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    }
    function why(r) {
      if (cur.kept === false) return r.message.replace(/ ?This draft is still saved in this browser\./, "") + " This browser could not keep a copy either. Use Copy link to keep it.";
      return /this browser/.test(r.message) ? r.message : r.message + " This draft is still saved in this browser.";
    }
    // -> {text, bad} or null when there is nothing to say
    function status() {
      if (!cur || !app.state) return null;
      if (cur.id && !userId()) return dirty() ? { bad: true, text: "Not saved to your account. Sign in to save it. It is still saved in this browser." } : { text: "Signed out. New changes stay in this browser." };
      if (!userId()) return null;
      if (!cur.id) return cur.lost ? { bad: true, text: "Deleted from your account somewhere else. This copy is only in this browser." } : blank(app.state) ? null : { text: "Only in this browser, not in your leagues." };
      if (cur.choice) return { bad: true, text: cur.choice.out ? "Changed here while you were signed out. Choose which copy to keep." : "Changed on another device or in another tab. Choose which copy to keep." };
      if (cur.error) return { bad: true, text: (dirty() ? "Not saved to your account. " : "Your account could not be checked. ") + why(cur.error) };
      if (cur.checking && !cur.checked) return { text: "Checking your account\u2026" };
      return dirty() ? { text: "Saving\u2026" } : { text: cur.fresh ? "Opened the newer copy from your account." : "Saved to your account." };
    }

    // ----------------------------------------------------------------- card
    function button(act, text, more) {
      return '<button type="button" data-league="' + act + '"' + (busy ? ' aria-disabled="true"' : "") + (more || ' id="lg-' + act + '"') + ">" + text + "</button>";
    }
    function noteHtml() {
      if (!note) return "";
      var n = note.text ? note : { text: note };
      return '<div class="' + (n.bad ? "warn" : "note") + ' lg-note" id="lg-note" role="status"><span>' + esc(n.text) + "</span>" + (gone ? button("undo", "Undo") : "") + "</div>";
    }
    function signInHtml() {
      var u = account.user(), out = "";
      if (sign.confirm) {
        return '<div class="warn lg-ask" id="lg-confirm" role="status"><p>This sign-in link was not asked for in this browser. ' + (u ? "You are signed in as " + esc(u.email) + ". " : "") + "Sign in as <b>" + esc(sign.confirm) + '</b>?</p><div class="row">' +
          button("confirm-yes", "Sign in") + button("confirm-no", "Cancel") + "</div></div>";
      }
      if (sign.error) out += '<p class="warn" id="lg-sign-error" role="status">' + esc(sign.error) + "</p>";
      if (sign.retry) out += '<div class="row">' + button("finish", "Try again") + "</div>";
      if (u) return out;
      if (sign.sent) {
        return out + '<p class="note" id="lg-sent" role="status">We sent a sign-in link to <b>' + esc(sign.sent) + '</b>. It works once. Opening it on this device keeps this draft with you.</p><div class="row">' + button("other-email", "Use another email") + "</div>";
      }
      if (sign.working) return out + '<p class="small muted" id="lg-working" role="status">Signing you in\u2026</p>';
      if (!sign.open) return out + '<div class="row">' + button("sign-in", "Sign in") + "</div>";
      if (!sign.ways) return out + '<p class="small muted" id="lg-ways-wait" role="status">Loading the ways to sign in\u2026</p>';
      if (sign.ways.length) {
        out += '<div class="lg-ways">' + sign.ways.map(function (p) {
          return button("with-" + p, MARKS[p] + "<span>Continue with " + WAY_NAMES[p] + "</span>", ' id="lg-' + p + '" class="lg-way ' + p + '"' + (p === "apple" ? ' aria-describedby="lg-apple-note"' : "")) +
            (p === "apple" ? '<p class="small muted" id="lg-apple-note">Choose Share My Email. A hidden address opens a separate account, without your saved leagues.</p>' : "");
        }).join("") + '<p class="small muted lg-or">or</p></div>';
      }
      return out + '<div class="row lg-line"><input type="email" id="lg-email" aria-label="Email" placeholder="Email" autocomplete="email" maxlength="254" value="' + esc(sign.email) + '">' +
        button("send", busy ? "Sending\u2026" : "Email me a sign-in link") + "</div>";
    }
    function choiceHtml() {
      if (!cur.choice) return "";
      var other = cur.choice.current, same = canon(other.state) !== canon(app.state) && JSON.stringify(other.state.picks) === JSON.stringify(app.state.picks);
      function last(state) { var p = state.picks[state.picks.length - 1]; return p ? ", last " + esc(host.player(p[0]).name) : ""; }
      return '<div class="warn lg-choice" id="lg-choice" role="group" aria-label="Choose which copy to keep"><p>' + esc(status().text) + " The other one stays in this browser until you delete it.</p>" +
        (same ? "<p>The " + (app.state.snake ? "picks" : "sales") + " are the same. The settings or preferences differ.</p>" : "") +
        '<div class="lg-two"><div><b>This page</b><span>' + count(app.state) + last(app.state) + "</span>" + button("mine", "Keep this page's copy") + "</div>" +
        "<div><b>Your account</b><span>" + count(other.state) + last(other.state) + ". Saved " + esc(when(other.updatedAt)) + "</span>" + button("theirs", "Open the account's copy") + "</div></div></div>";
    }
    function leaguesHtml() {
      var rows = (list || []).slice(), names = {};
      if (cur.id && !rows.some(function (l) { return l.id === cur.id; })) rows.unshift({ id: cur.id, name: app.state.league.name });
      rows = rows.map(function (l) { return l.id === cur.id ? Object.assign({}, l, { name: app.state.league.name }) : l; });
      rows.forEach(function (l) { names[l.name] = (names[l.name] || 0) + 1; });
      return '<div class="row lg-list" role="group" aria-label="Your leagues">' + rows.map(function (l) {
        return button("open", esc(l.name) + (names[l.name] > 1 && l.updatedAt ? ' <small>saved ' + esc(when(l.updatedAt)) + "</small>" : ""),
          ' id="lg-open-' + esc(l.id) + '" data-id="' + esc(l.id) + '" aria-pressed="' + (l.id === cur.id) + '"');
      }).join("") + button("new", NEW_NAME) + (cur.id && !cur.choice ? button("duplicate", "Duplicate") + button("delete", "Delete") : "") + "</div>" +
        (listError ? '<div class="warn lg-note" id="lg-list-error" role="status"><span>Your leagues could not be loaded. ' + esc(listError.message) + "</span>" + button("reload", "Try again") + "</div>"
          : list === null ? '<p class="small muted">Loading your leagues\u2026</p>' : "") +
        (unreadable ? '<p class="warn" id="lg-unreadable">' + host.plural(unreadable, "saved league") + " could not be read. Nothing was changed.</p>" : "");
    }
    function formHtml() {
      if (!form) return "";
      return '<div class="lg-form"><label for="lg-name">Name of the ' + (form.kind === "new" ? "new league" : "copy") + '</label><div class="row lg-line"><input type="text" id="lg-name" autocomplete="off" maxlength="60" value="' + esc(form.name) + '">' +
        button("submit", form.kind === "new" ? "Make league" : "Make the copy") + button("cancel", "Cancel") + "</div>" +
        (form.error ? '<p class="warn small" role="status">' + esc(form.error) + "</p>" : "") + "</div>";
    }
    function keptHtml() {
      var listedTokens = {};
      var rows = kept().filter(function (e) {
        if (e.userId !== seen || e.key === KEPT_KEY + cur.key || cur.old.indexOf(e.key) !== -1) return false;
        // The draft on the page is not listed again, unless it is a league's
        // changes and the page does not have that league open.
        if (listedTokens[e.token] || (e.token === app.token && (!e.id || e.id === cur.id))) return false;
        return (listedTokens[e.token] = true);
      });
      if (!rows.length) return "";
      return '<div id="lg-kept"><h3>Only in this browser</h3>' + rows.map(function (e) {
        var picks = Number(e.picks) || 0;
        return '<div class="lg-kept"><span><b>' + esc(e.name) + "</b> <small>" + host.plural(picks, app.state.snake || e.snake ? "pick" : "sale") + ", " + esc(when(e.at)) + (e.id ? ". Changes not in your account" : "") + "</small></span>" +
          button("open-kept", "Open", ' data-key="' + esc(e.key) + '" aria-label="Open ' + esc(e.name) + ' from this browser"') +
          button("drop-kept", "Delete", ' data-key="' + esc(e.key) + '" aria-label="Delete ' + esc(e.name) + ' from this browser"') + "</div>";
      }).join("") + "</div>";
    }
    function html() {
      if (!on() || !cur) return "";
      var u = account.user(), s = status(), h = '<div class="card stack" id="leagues-card" aria-live="off"><h2 id="lg-title" tabindex="-1">Your leagues</h2>' +
        '<p class="small muted">' + (u ? "" : "Sign in to keep several leagues. ") + "Duplicate copies the settings and preferences to a new one.</p>";
      if (!u) {
        if (s) h += '<p class="' + (s.bad ? "warn" : "note") + '" id="lg-state"><b>' + esc(app.state.league.name) + "</b>: " + esc(s.text) + "</p>";
        return h + signInHtml() + noteHtml() + "</div>";
      }
      h += signInHtml() + leaguesHtml() + formHtml() + choiceHtml();
      if (s && !cur.choice) {
        h += '<div class="' + (s.bad ? "warn" : "note") + ' lg-note" id="lg-state"><span><b>' + esc(app.state.league.name) + "</b>: " + esc(s.text) + "</span>" +
          (!cur.id ? button("save", "Save it as a league") : cur.error ? button("retry", "Try again") : "") + "</div>";
      }
      h += noteHtml() + keptHtml();
      h += leaving ? '<div class="warn lg-ask" id="lg-leaving" role="status"><p>' + esc(app.state.league.name) + " has changes that are not in your account. If you sign out they stay in this browser, and only here.</p><div class=\"row\">" +
        button("stay", "Stay signed in") + button("sign-out-sure", "Sign out anyway") + "</div></div>"
        : '<div class="lg-who"><span class="small muted">Signed in as ' + esc(u.email) + "</span>" + button("sign-out", "Sign out") + "</div>";
      return h + "</div>";
    }

    // Redraws the card and the line under the header, keeping the focus and
    // what is typed there.
    var barText = "";
    function paint() {
      if (!on() || !cur || !app.state) return;
      var card = $("leagues-card"), bar = $("league-bar"), at = doc.activeElement, id = at && at.id, inCard = card && card.contains(at), from = null, to = null;
      if (card) {
        if (inCard && at.tagName === "INPUT") { typed(at); try { from = at.selectionStart; to = at.selectionEnd; } catch (e) { from = null; } }
        card.outerHTML = html();
        if (inCard && id && $(id)) { focus(id); if (from !== null) try { $(id).setSelectionRange(from, to); } catch (e) { /* an email field has none */ } }
      }
      var s = status(), live = $("league-live"), text = s ? esc(app.state.league.name) + "|" + s.text + "|" + !!s.bad : "";
      if (!bar || text === barText) return;
      barText = text;
      bar.hidden = !s;
      bar.className = s && s.bad ? "bad" : "";
      $("lg-bar-name").textContent = s ? app.state.league.name : "";
      $("lg-bar-state").textContent = s ? s.text : "";
      if (live) live.textContent = s && s.bad ? app.state.league.name + ": " + s.text : "";
    }
    function typed(el) { if (el.id === "lg-email") sign.email = el.value; else if (el.id === "lg-name" && form) form.name = el.value; }

    // --------------------------------------------------------------- events
    var ACTS = {
      "sign-in": function () { openSignIn().then(firstWay); focus("lg-title"); }, "with-google": function () { leaveFor("google"); }, "with-apple": function () { leaveFor("apple"); },
      send: sendLink, submit: submitForm, save: saveAsLeague, undo: undoDelete, reload: function () { loadList(); paint(); }, retry: function () { sync(); },
      finish: function () { finish(!!sign.yes); }, "confirm-yes": function () { sign.yes = true; finish(true); },
      "confirm-no": function () { account.dropSignIn(); sign.confirm = null; paint(); focus("lg-title"); },
      "other-email": function () { sign.sent = null; paint(); focus("lg-email"); },
      "new": function () { openForm("new", NEW_NAME); }, duplicate: function () { openForm("duplicate", app.state.league.name.slice(0, 55) + " copy"); },
      cancel: cancelForm, "delete": function () { askDelete(null); },
      mine: function () { choose("mine"); }, theirs: function () { choose("theirs"); },
      "sign-out": function () { signOut(false); }, "sign-out-sure": function () { signOut(true); }, stay: function () { leaving = false; paint(); focus("lg-sign-out"); }
    };
    function openForm(kind, name) { form = { kind: kind, name: name }; note = null; paint(); focus("lg-name"); $("lg-name").select(); }
    function cancelForm() { var kind = form && form.kind; form = null; paint(); focus(kind === "duplicate" ? "lg-duplicate" : "lg-new"); }
    function bind() {
      if (!on()) return;
      doc.addEventListener("click", function (e) {
        var b = e.target.closest && e.target.closest("button");
        if (!b) { if (e.target === $("lg-ask")) $("lg-ask").close(); return; }
        if (b.id === "lg-ask-yes") return answered();
        if (b.id === "lg-ask-no") return $("lg-ask").close();
        if (b.id === "lg-bar-go") { host.setView("setup"); root.scrollTo(0, 0); return focus("lg-title"); }
        var what = b.getAttribute("data-league");
        if (!what || busy || e.detail > 1) return;
        if (what === "open") return openLeague(b.getAttribute("data-id"));
        if (what === "open-kept") return openKept(b.getAttribute("data-key"));
        if (what === "drop-kept") return askDelete(b.getAttribute("data-key"));
        ACTS[what]();
      });
      doc.addEventListener("input", function (e) { typed(e.target); });
      doc.addEventListener("keydown", function (e) {
        var t = e.target;
        if (e.key === "Enter" && e.repeat && t.closest && t.closest("#lg-ask, #leagues-card")) return e.preventDefault(); // a held Enter acts once
        if (t.id === "lg-email" && e.key === "Enter") { e.preventDefault(); sendLink(); }
        if (t.id === "lg-name" && e.key === "Enter") { e.preventDefault(); submitForm(); }
        if (t.id === "lg-name" && e.key === "Escape") { e.preventDefault(); if (!busy) cancelForm(); }
      });
      root.addEventListener("online", again);
      // Back from Google or Apple to this same page, kept by the browser as it was left.
      root.addEventListener("pageshow", function (e) { if (e.persisted && back) back(); });
      doc.addEventListener("visibilitychange", function () {
        if (doc.visibilityState !== "visible" || !cur || !userId()) return;
        if (cur.error) return again();
        if (cur.id && cur.checked && !cur.choice && !cur.checking && !cur.saves && !busy && Date.now() - cur.checkedAt > RECHECK_MS) check(cur, true);
      });
      root.addEventListener("storage", function (e) {
        if (!cur || !app.state) return;
        if (e.key === null || e.key === A.SESSION_KEY) return session_changed();
        if (!userId()) return;
        if (e.key === OPEN_KEY) adopt(); else if (e.key.indexOf(KEPT_KEY) === 0) paint();
      });
    }
    // Another tab saved this same draft as a league (the tab the sign-in link
    // opened): it is that league here too.
    function adopt() {
      var d = cur;
      if (d.id) return;
      host.latest().then(function () {
        var p = readJson(local, OPEN_KEY);
        if (d !== cur || d.id || busy || !p || !p.id || p.userId !== userId() || p.token !== app.token) return;
        d.id = p.id; d.version = p.version; d.checked = false; d.lost = null;
        d.base = p.dirty === false ? canon(app.state) : null;
        persist(); sync();
      });
    }

    return { redirect: redirect, begin: begin, start: start, finish: function () { finish(false); }, saved: saved, html: html, bind: bind,
      linkOpened: linkOpened, importWarning: importWarning, signedIn: function () { return on() && !!userId(); }, focus: focus, current: function () { return cur; } };
  }

  root.DraftLeagues = { create: create, OPEN_KEY: OPEN_KEY, KEPT_KEY: KEPT_KEY };
})(typeof globalThis !== "undefined" ? globalThis : this);
