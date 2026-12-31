// Recent news posts for the player on the card (JEG-2285). Reads Bluesky's
// public search from the reader's browser: no key, no account, nothing stored.
// Only the accounts in SOURCES are asked, by permanent ID, so a lookalike
// handle can never appear. Display only: never touches prices or state.
// UMD (browser: window.DraftPosts, Node: require).
//
// API:
//   searchName(name)            -> the name to search ("Kenneth Walker III" -> "Kenneth Walker")
//   spellings(name)            -> the names to ask for ("AJ Brown" and "A.J. Brown")
//   newsUrl(player)             -> a Google News search for him
//   pick(posts, name, now)      -> newest first, at most MAX: [{source, text, at, url}]
//   load(name, {fetch, now})    -> Promise<picked posts>; rejects only when every source fails
//   create({app, esc, player, on}) -> {html(key), sync()} for the card
(function (root) {
  "use strict";

  var API = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts";
  var SOURCES = [
    { did: "did:plc:jitd4nqasdhftyqsw25mjhl2", name: "RotoWire" },
    { did: "did:plc:6yldqhxynki4isg36iszsvr3", name: "ProFootballTalk" },
    { did: "did:plc:hlvr2omhnmvdmfnvmcuhyevz", name: "Ian Rapoport" }
  ];
  var MAX = 3, MAX_DAYS = 120, DAY = 86400000;
  var WAIT = 400, TIMEOUT = 6000, FRESH = 600000, RETRY = 30000;

  // The news accounts leave off "Jr." and "III".
  function searchName(name) {
    return String(name || "").replace(/["\\]/g, "").replace(/\s+(Jr\.?|Sr\.?|II|III|IV|V)$/i, "").trim();
  }
  // Accounts differ on initials: "A.J. Brown" at one is "AJ Brown" at another,
  // and the search does not match one to the other. Ask for both.
  function spellings(name) {
    var n = searchName(name), m = /^([A-Z])\.?([A-Z])\.?(?= )/.exec(n);
    return m ? [m[1] + m[2] + n.slice(m[0].length), m[1] + "." + m[2] + "." + n.slice(m[0].length)] : [n];
  }
  function plain(s) { return String(s).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); }
  function squash(s) { return plain(String(s).replace(/['\u2019.]/g, "")); }

  function newsUrl(p) {
    var name = p.pos === "DST" ? String(p.name).replace(/\s+D\/ST$/i, " defense") : searchName(p.name);
    return "https://news.google.com/search?q=" + encodeURIComponent(name + " NFL");
  }

  function pick(posts, name, now) {
    var want = " " + squash(searchName(name)) + " ", seen = {};
    return (posts || []).map(function (p) {
      var rec = (p && p.record) || {}, who = p && p.author && p.author.did;
      var source = SOURCES.filter(function (s) { return s.did === who; })[0];
      var id = /^at:\/\/([^/]+)\/app\.bsky\.feed\.post\/([A-Za-z0-9._~-]+)$/.exec((p && p.uri) || "");
      // The poster sets createdAt; the network sets indexedAt. The earlier one is safe.
      var at = Math.min(Date.parse(rec.createdAt), Date.parse(p && p.indexedAt || rec.createdAt));
      if (!source || !id || id[1] !== who || (p.labels && p.labels.length) || !(at <= now + DAY && at >= now - MAX_DAYS * DAY)) return null;
      // The post links to itself on Bluesky, so an address at its end is left off.
      var text = String(rec.text || "").replace(/\s+/g, " ").replace(/(\s*https?:\/\/\S+)+$/, "").trim();
      if (!text || (" " + squash(text) + " ").indexOf(want) === -1) return null;
      return { source: source.name, text: text, at: at, url: "https://bsky.app/profile/" + who + "/post/" + id[2] };
    }).filter(function (x) {
      if (!x || seen[x.text]) return false;
      return (seen[x.text] = true);
    }).sort(function (a, b) { return b.at - a.at; }).slice(0, MAX);
  }

  function load(name, opts) {
    var o = opts || {}, f = o.fetch || root.fetch.bind(root), now = o.now == null ? Date.now() : o.now;
    var asks = [];
    spellings(name).forEach(function (n) { SOURCES.forEach(function (s) { asks.push({ did: s.did, name: n }); }); });
    var ask = asks.map(function (s) {
      var stop = typeof AbortController === "function" ? new AbortController() : null;
      var timer = stop && setTimeout(function () { stop.abort(); }, TIMEOUT);
      var url = API + "?q=" + encodeURIComponent('"' + s.name + '"') + "&author=" + encodeURIComponent(s.did) + "&sort=latest&limit=5";
      return f(url, { credentials: "omit", referrerPolicy: "no-referrer", signal: stop ? stop.signal : undefined }).then(function (r) {
        if (!r.ok) throw new Error("bluesky: HTTP " + r.status);
        return r.json();
      }).then(function (d) { return d.posts || []; }).catch(function () { return null; })
        .then(function (posts) { if (timer) clearTimeout(timer); return posts; });
    });
    return Promise.all(ask).then(function (all) {
      if (all.every(function (x) { return x === null; })) throw new Error("bluesky: no source answered");
      return pick([].concat.apply([], all.map(function (x) { return x || []; })), name, now);
    });
  }

  // ---- the card's section
  function create(o) {
    var app = o.app, esc = o.esc, cache = {}, timer = null, waiting = null, openKey = null;

    function day(at) { return new Date(at).toLocaleDateString("en-US", { month: "short", day: "numeric" }); }
    function postHtml(x) {
      return '<li><a href="' + esc(x.url) + '" target="_blank" rel="noopener noreferrer">' + esc(x.text) + "</a>" +
        '<span class="small muted">' + esc(x.source) + " \u00b7 " + esc(day(x.at)) + "</span></li>";
    }
    function bodyHtml(key) {
      if (o.player(key).pos === "DST") return "";
      var c = cache[key], note = function (t) { return '<p class="small muted pn-note">' + t + "</p>"; };
      if (!c) return note("Loading posts\u2026");
      if (c.failed) return note("Posts could not be loaded.");
      if (!c.posts.length) return note("No recent posts from our news accounts.");
      var open = openKey === key, more = c.posts.length - 1;
      return '<ul class="' + (open ? "open" : "") + '">' + (open ? c.posts : c.posts.slice(0, 1)).map(postHtml).join("") + "</ul>" +
        (more ? '<button type="button" id="pn-more" aria-expanded="' + open + '">' + (open ? "Show less" : more + " more") + "</button>" : "");
    }
    function html(key) {
      if (!key || !o.on()) return "";
      return '<section class="pnews" id="player-news" data-news="' + esc(key) + '" aria-label="News">' + inner(key) + "</section>";
    }
    function inner(key) {
      var p = o.player(key);
      return '<div class="pn-head"><b>News</b><a id="pn-search" href="' + esc(newsUrl(p)) + '" target="_blank" rel="noopener noreferrer" aria-label="Search Google News for ' + esc(p.name) + '">Search news</a></div>' + bodyHtml(key);
    }
    // Fills only this section, so a price being typed is never disturbed.
    function draw(key) {
      var el = root.document.getElementById("player-news");
      if (!el || el.getAttribute("data-news") !== key) return;
      var had = el.contains(root.document.activeElement) ? root.document.activeElement.id : null;
      el.innerHTML = inner(key);
      var back = had && root.document.getElementById(had);
      if (back) back.focus({ preventScroll: true });
    }
    // Asks for the player on the card once he has stayed up a moment, so
    // arrowing down the list does not send a request per row.
    function sync() {
      var el = root.document.getElementById("player-news"), key = el && el.getAttribute("data-news");
      if (key !== waiting) { clearTimeout(timer); timer = null; waiting = null; }
      if (!key || o.player(key).pos === "DST" || waiting === key) return;
      var c = cache[key];
      if (c && Date.now() - c.got < (c.failed ? RETRY : FRESH)) return;
      waiting = key;
      timer = setTimeout(function () {
        load(o.player(key).name, { now: app.now == null ? undefined : app.now }).then(function (posts) {
          cache[key] = { got: Date.now(), posts: posts };
        }, function () {
          cache[key] = c && c.posts ? { got: Date.now(), posts: c.posts } : { got: Date.now(), failed: true };
        }).then(function () { if (waiting === key) waiting = null; draw(key); });
      }, WAIT);
    }
    root.document.addEventListener("click", function (e) {
      if (!e.target || e.target.id !== "pn-more") return;
      var key = app.sel;
      openKey = openKey === key ? null : key;
      draw(key);
    });
    return { html: html, sync: sync };
  }

  var API_OUT = { SOURCES: SOURCES, searchName: searchName, spellings: spellings, newsUrl: newsUrl, pick: pick, load: load, create: create };
  if (typeof module !== "undefined" && module.exports) module.exports = API_OUT;
  root.DraftPosts = API_OUT;
})(typeof globalThis !== "undefined" ? globalThis : this);
