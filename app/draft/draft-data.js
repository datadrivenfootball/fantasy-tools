// DDF draft tool data layer, Phase 1 (JEG-1667). Reads the recurring data
// that is the same for every league (Jeremy, 2026-11-27: "pulled in
// supabase") and shapes it into one bundle. League math stays in
// draft-core.js and draft-engine.js, client side. Pure except loadSupabase.
//
// DraftData.loadSupabase({fetch}) -> Promise<bundle>
//   Public-read tables only, with the project's publishable key (not a
//   secret): draft_pulls, draft_market_latest (draft_market_values while
//   only one source has moved to a new season), draft_projections_latest
//   (the latest projection snapshot with player names; Jeremy, 2026-11-28),
//   draft_vegas_lines (else vegas_season_totals). Nothing is written.
// DraftData.assemble(raw) -> bundle (pure; raw = the rows of those tables
//   plus, optionally, names: player table rows "Name|POS|TEAM|player_key"
//   for projection rows that carry no player_name)
// DraftData.staleness(bundle, now) -> {stale, hours, limitHours, pullDate, label}
//
// bundle = {v: 1, season, asOf: {pullDate, pulledAt, sources: {source:
//   {pullDate, pulledAt, sourceUpdatedAt}}, projections, vegas, vegasSource},
//   credits: [text], players: [{key, name, pos, team, bye, proj, vegas,
//   ecr: {STD|HALF|PPR: {rank, tier, sd}}, espn: {STD, PPR, aav}}],
//   dropped: {unnamedProjections, vegasUnmatched, vegasRejected}}
// A player's key is his projection player_key when he has a projection,
// else "fp:<FantasyPros id>" or "espn:<ESPN id>".
(function (root) {
  "use strict";

  var CONFIG = {
    url: "https://iskiybsimubiujwuchsl.supabase.co",
    // Supabase publishable key: public by design, read-only through RLS.
    key: "sb_publishable_pzHxlyPf-jZFpStnejUUsQ_OaYuj4j7"
  };
  var SKILL = ["QB", "RB", "WR", "TE"];
  var STALE_HOURS = 25; // "older than a day", with an hour for the daily job to finish
  var STALE_HOURS_WEEKLY = 192; // January to May the pull is weekly (JEG-1956); same limit as tools/draft_pull_health.mjs
  var MARKET_SOURCES = ["fantasypros_ecr", "espn"]; // the board needs both, from one season
  var STAT_COLUMNS = {
    pass_yds: "passing_yards", pass_tds: "passing_tds", ints: "interceptions",
    rush_yds: "rushing_yards", rush_tds: "rushing_tds", rec: "receptions",
    rec_yds: "receiving_yards", rec_tds: "receiving_tds", fum_lost: "fumbles_lost"
  };
  // Nicknames a source spells differently (same list as tools/draft_backtest.mjs).
  var NAME_ALIASES = { "kenny gainwell": "kenneth gainwell" };

  function normName(s) {
    var n = String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
      .replace(/[.'’]/g, "").replace(/-/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "")
      .replace(/\s+/g, " ").trim();
    return NAME_ALIASES[n] || n;
  }
  function normPos(p) {
    var u = String(p || "").toUpperCase();
    return u === "DEF" || u === "D/ST" ? "DST" : u;
  }
  // FantasyPros uses JAC; ESPN and the NFL standard use JAX. All other codes
  // match between sources in draft_market_latest (2026 season, verified JEG-2131).
  function normTeam(t) {
    var u = String(t || "").toUpperCase();
    return u === "JAC" ? "JAX" : u;
  }
  function numOrNull(x) {
    if (x === null || x === undefined || x === "") return null;
    var v = Number(x);
    return isFinite(v) ? v : null;
  }

  // A Vegas line is a number or a decimal string. Blank, hex, exponent and
  // other readings Number() would accept ("  " is 0, "0x10" is 16) are rejects.
  var DECIMAL = /^\s*[+-]?\d+(\.\d+)?\s*$/;
  function vegasLine(x) {
    if (x === null || x === undefined || x === "") return { missing: true };
    if (typeof x === "number") return isFinite(x) ? { v: x } : { reject: true };
    if (typeof x === "string" && DECIMAL.test(x)) return { v: Number(x) };
    return { reject: true };
  }

  function latestPulls(pulls) {
    var out = {};
    (pulls || []).forEach(function (p) {
      if (p.status !== "ok") return;
      var cur = out[p.source];
      if (!cur || String(p.pull_date) > String(cur.pullDate)) {
        out[p.source] = { pullDate: String(p.pull_date), pulledAt: p.pulled_at || null,
          sourceUpdatedAt: p.source_updated_at || null, season: p.season };
      }
    });
    return out;
  }

  // The newest season every market source has pulled, with each source's newest
  // pull in it. At a rollover the sources change season on different days, and
  // one source's new ranks must never be priced on another's old dollars
  // (JEG-2247). No season with every source: the newest pull's season.
  function seasonPulls(pulls) {
    var ok = (pulls || []).filter(function (p) { return p.status === "ok"; });
    var bySeason = {};
    ok.forEach(function (p) { (bySeason[p.season] = bySeason[p.season] || []).push(p); });
    var seasons = Object.keys(bySeason).sort(function (a, b) { return Number(b) - Number(a); });
    var full = seasons.filter(function (s) {
      var has = latestPulls(bySeason[s]);
      return MARKET_SOURCES.every(function (src) { return has[src]; });
    });
    var pick = full.length ? full[0] : seasons[0];
    if (pick === undefined) return { season: null, pulls: [], newest: true };
    var latest = latestPulls(ok), mine = latestPulls(bySeason[pick]);
    return {
      season: bySeason[pick][0].season,
      pulls: bySeason[pick],
      newest: Object.keys(latest).every(function (src) { return mine[src] && mine[src].pullDate === latest[src].pullDate; })
    };
  }

  function assemble(raw) {
    var sources = latestPulls(raw.pulls);
    var names = {};
    (raw.names || []).forEach(function (row) {
      var f = String(row).split("|");
      if (f[3]) names[f[3]] = { name: f[0], pos: f[1], team: f[2] };
    });

    var players = [], byKey = {}, byName = {}, byTeam = {}, keyAliases = {};
    function add(p) {
      players.push(p); byKey[p.key] = p;
      var nk = normName(p.name) + "|" + p.pos;
      if (!byName[nk]) byName[nk] = p;
      // Index DST players by team code so the second source finds the first.
      if (p.pos === "DST" && p.team) {
        var tk = normTeam(p.team) + "|DST";
        if (!byTeam[tk]) byTeam[tk] = p;
      }
      return p;
    }
    function blank(key, name, pos, team) {
      return { key: String(key), name: name, pos: pos, team: team || "", bye: null, proj: null, vegas: null, ecr: {}, espn: {} };
    }

    // Projections: one row per player for the latest snapshot.
    var unnamed = [];
    (raw.projections || []).forEach(function (r) {
      var key = String(r.player_key), pos = normPos(r.position);
      if (SKILL.indexOf(pos) === -1) return;
      var proj = {};
      Object.keys(STAT_COLUMNS).forEach(function (k) { var v = numOrNull(r[STAT_COLUMNS[k]]); proj[k] = v === null ? 0 : v; });
      // Carries (JEG-2305) are left out when the source has none, as for every
      // tight end: unknown is not 0.
      var carries = numOrNull(r.rush_att);
      if (carries !== null) proj.rush_att = carries;
      var nm = r.player_name ? { name: r.player_name, team: r.team || "" } : names[key];
      if (!nm) { unnamed.push({ key: key, pos: pos, team: r.team || "", proj: proj }); return; }
      add(blank(key, nm.name, pos, r.team || nm.team)).proj = proj;
    });

    // Market rows: FantasyPros ECR (rank, tier, bye) and ESPN (dollars, AAV).
    var orphans = {}; // market players with no projection, by source id
    // Sources can disagree on a fringe player's position (a fullback listed at
    // RB and TE), which made him two players (JEG-2304). A skill row with no
    // exact match joins the one player with that name on that team, unless this
    // source lists that name at both positions: then they are two people.
    // The first row seen keeps its key and position; the query sorts by source.
    var sourceRows = {};
    (raw.market || []).forEach(function (m) { sourceRows[m.source + "|" + normName(m.player_name) + "|" + normPos(m.pos)] = true; });
    function sameNameAndTeam(m, pos) {
      if (SKILL.indexOf(pos) === -1 || !m.team) return null;
      var nn = normName(m.player_name);
      var hits = SKILL.map(function (o) { return byName[nn + "|" + o]; }).filter(function (o, i, all) {
        return o && all.indexOf(o) === i && o.pos !== pos && o.team && normTeam(o.team) === normTeam(m.team);
      });
      return hits.length === 1 && !sourceRows[m.source + "|" + nn + "|" + hits[0].pos] ? hits[0] : null;
    }
    (raw.market || []).forEach(function (m) {
      var pos = normPos(m.pos);
      if (SKILL.concat(["K", "DST"]).indexOf(pos) === -1) return;
      var p = byName[normName(m.player_name) + "|" + pos];
      var joined = false; // found some other way than name and position
      // DST: when names differ (ESPN "Bills D/ST" vs FP "Buffalo Bills"), join on
      // team code instead. FantasyPros uses JAC; ESPN uses JAX; normTeam aligns them.
      if (!p) {
        p = pos === "DST" ? (m.team && byTeam[normTeam(m.team) + "|DST"]) || null : sameNameAndTeam(m, pos);
        joined = !!p;
      }
      if (joined) {
        // Later joins (draft position) may use the other position too.
        if (pos !== "DST") byName[normName(m.player_name) + "|" + pos] = p;
        // Record the alias so a link saved before this fix (with the old source
        // key) still resolves: draft-app.js moves its saved keys (migrateStateKeys).
        var aliasKey = (m.source === "espn" ? "espn:" : "fp:") + m.source_player_id;
        if (aliasKey !== p.key) { byKey[aliasKey] = p; keyAliases[aliasKey] = p.key; }
      }
      if (!p) {
        var prefix = m.source === "espn" ? "espn:" : "fp:";
        // The same player from the other source joins on name and position.
        p = add(blank(prefix + m.source_player_id, m.player_name, pos, m.team));
        orphans[p.key] = p;
      }
      if (m.source === "fantasypros_ecr") {
        p.ecr[m.scoring] = { rank: numOrNull(m.rank_overall), tier: numOrNull(m.tier), sd: numOrNull(m.rank_sd) };
        if (p.bye === null) p.bye = numOrNull(m.bye);
        if (!p.team && m.team) p.team = m.team;
      } else if (m.source === "espn") {
        var d = numOrNull(m.dollars);
        if (d !== null) p.espn[m.scoring] = d;
        var aav = numOrNull(m.aav);
        if (aav !== null) p.espn.aav = aav;
      }
    });

    // Average draft position (JEG-2156): shown on the snake board, never used
    // in a price. It only adds to players already here. adp: {format: average
    // overall pick}; bundle.adp: {format: dates of the drafts averaged}.
    var adp = {};
    (raw.adp || []).forEach(function (a) {
      var pos = normPos(a.pos), v = numOrNull(a.adp);
      var p = byName[normName(a.player_name) + "|" + pos] || (pos === "DST" && a.team ? byTeam[normTeam(a.team) + "|DST"] : null);
      if (!p || v === null) return;
      p.adp = p.adp || {};
      p.adp[a.scoring] = v;
      if (!adp[a.scoring]) adp[a.scoring] = { from: a.drafts_from || null, to: a.drafts_to || null, teams: numOrNull(a.teams) };
    });

    // A projection row with no name in the player table is named by the one
    // market-only skill player of the same position and team, when exactly
    // one fits; otherwise it is left out and counted (never guessed).
    var droppedUnnamed = 0;
    unnamed.forEach(function (u) {
      var fits = Object.keys(orphans).map(function (k) { return orphans[k]; }).filter(function (o) {
        return o.pos === u.pos && o.team && o.team === u.team && !o.proj;
      });
      if (fits.length !== 1) { droppedUnnamed += 1; return; }
      var o = fits[0];
      delete byKey[o.key]; delete orphans[o.key];
      Object.keys(keyAliases).forEach(function (a) { if (keyAliases[a] === o.key) keyAliases[a] = u.key; });
      o.key = u.key; o.proj = u.proj; byKey[o.key] = o;
    });

    // Vegas season props: one line per player and market. Two books for the
    // same market are averaged (both are Vegas; no source is mixed in).
    var vegasRows = raw.vegas || [], vegasUnmatched = 0, vegasRejected = 0, sums = {};
    vegasRows.forEach(function (v) {
      var r = vegasLine(v.line);
      if (r.missing) return;
      if (r.reject) { vegasRejected += 1; return; }
      var line = r.v;
      var p = v.player_key != null ? byKey[String(v.player_key)] : null;
      if (!p) {
        var nk = normName(v.player_name);
        for (var i = 0; i < SKILL.length && !p; i += 1) p = byName[nk + "|" + SKILL[i]] || null;
      }
      if (!p) { vegasUnmatched += 1; return; }
      var id = p.key + "|" + v.market;
      sums[id] = sums[id] || { p: p, market: v.market, total: 0, n: 0 };
      sums[id].total += line; sums[id].n += 1;
    });
    Object.keys(sums).forEach(function (id) {
      var s = sums[id];
      s.p.vegas = s.p.vegas || {};
      s.p.vegas[s.market] = s.total / s.n;
    });

    var pullDates = Object.keys(sources).map(function (s) { return sources[s].pullDate; }).sort();
    var pulledAts = Object.keys(sources).map(function (s) { return sources[s].pulledAt; }).filter(Boolean).sort();
    var credits = {};
    (raw.market || []).forEach(function (m) { if (m.credit) credits[m.credit] = 1; });
    var seasons = Object.keys(sources).map(function (s) { return sources[s].season; });
    return {
      v: 1,
      season: raw.season || seasons[0] || null,
      asOf: { pullDate: pullDates[0] || null, pulledAt: pulledAts[0] || null, sources: sources,
        projections: raw.projectionSnapshot || null, vegas: raw.vegasSnapshot || null, vegasSource: raw.vegasSource || null },
      credits: Object.keys(credits).sort(),
      players: players,
      keyAliases: keyAliases,
      adp: adp,
      dropped: { unnamedProjections: droppedUnnamed, vegasUnmatched: vegasUnmatched, vegasRejected: vegasRejected }
    };
  }

  // The oldest source decides: the board is only as fresh as its stalest input.
  function staleness(bundle, now) {
    var asOf = (bundle && bundle.asOf) || {};
    var at = asOf.pulledAt ? Date.parse(asOf.pulledAt) : (asOf.pullDate ? Date.parse(asOf.pullDate + "T00:00:00Z") : NaN);
    if (!isFinite(at)) return { stale: true, hours: null, pullDate: null, label: "No pull found" };
    var t = now == null ? Date.now() : (typeof now === "number" ? now : Date.parse(now));
    var hours = (t - at) / 3600000;
    var limit = new Date(t).getUTCMonth() < 5 ? STALE_HOURS_WEEKLY : STALE_HOURS;
    return { stale: hours > limit, hours: hours, limitHours: limit, pullDate: asOf.pullDate,
      label: "Updated " + asOf.pullDate };
  }

  function getAll(f, path) {
    var out = [], page = 1000;
    function next(offset) {
      var sep = path.indexOf("?") === -1 ? "?" : "&";
      return f(CONFIG.url + "/rest/v1/" + path + sep + "limit=" + page + "&offset=" + offset,
        { headers: { apikey: CONFIG.key } }).then(function (r) {
        if (!r.ok) throw new Error("data " + path.split("?")[0] + ": HTTP " + r.status);
        return r.json();
      }).then(function (rows) {
        out = out.concat(rows);
        return rows.length === page ? next(offset + page) : out;
      });
    }
    return next(0);
  }

  function loadSupabase(opts) {
    var o = opts || {};
    var f = o.fetch || root.fetch.bind(root);
    var raw = {};
    // Extra, so the board loads without it when it fails.
    var adp = getAll(f, "draft_adp_latest?select=scoring,teams,source_player_id,player_name,pos,team,adp,drafts_from,drafts_to&order=scoring,source_player_id")
      .catch(function () { return []; });
    return getAll(f, "draft_pulls?select=pull_date,source,season,status,source_updated_at,pulled_at&status=eq.ok&order=pull_date.desc,source").then(function (pulls) {
      var use = seasonPulls(pulls);
      raw.pulls = use.pulls;
      raw.season = use.season;
      var select = "select=source,scoring,source_player_id,player_name,pos,team,bye,rank_overall,tier,rank_sd,dollars,aav,credit";
      var order = "&order=source,scoring,source_player_id";
      if (use.newest) return getAll(f, "draft_market_latest?" + select + order);
      var latest = latestPulls(use.pulls);
      return Promise.all(Object.keys(latest).sort().map(function (src) {
        return getAll(f, "draft_market_values?" + select + "&source=eq." + src + "&pull_date=eq." + latest[src].pullDate + order);
      })).then(function (parts) { return [].concat.apply([], parts); });
    }).then(function (market) {
      raw.market = market;
      // Every column the view has: naming rush_att would fail (HTTP 400) until
      // draft_projections_carries_20261230.sql has added it.
      return getAll(f, "draft_projections_latest?select=*&season=eq." + raw.season + "&order=player_key");
    }).then(function (proj) {
      raw.projections = proj;
      raw.projectionSnapshot = proj.length ? proj[0].snapshot_date : null;
      return getAll(f, "draft_vegas_lines?select=snapshot_date,player_key,player_name,market,line&season=eq." + raw.season + "&order=snapshot_date.desc,player_key,market");
    }).then(function (pasted) {
      if (pasted.length) {
        raw.vegasSnapshot = pasted[0].snapshot_date; raw.vegasSource = "paste";
        return pasted.filter(function (r) { return r.snapshot_date === raw.vegasSnapshot; });
      }
      return getAll(f, "vegas_season_totals?select=snapshot_date,player_name,market,line,book&season=eq." + raw.season + "&order=snapshot_date.desc,player_name,market,book").then(function (rows) {
        raw.vegasSnapshot = rows.length ? rows[0].snapshot_date : null; raw.vegasSource = rows.length ? "books" : null;
        return rows.filter(function (r) { return r.snapshot_date === raw.vegasSnapshot; });
      });
    }).then(function (vegas) {
      raw.vegas = vegas;
      return adp;
    }).then(function (rows) {
      // ADP states no season; its draft dates do.
      raw.adp = rows.filter(function (r) { return !raw.season || !r.drafts_to || String(r.drafts_to).slice(0, 4) === String(raw.season); });
      return assemble(raw);
    });
  }

  var DraftData = { CONFIG: CONFIG, STALE_HOURS: STALE_HOURS, normName: normName, normTeam: normTeam,
    assemble: assemble, staleness: staleness, loadSupabase: loadSupabase };
  root.DraftData = DraftData;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftData;
})(typeof globalThis !== "undefined" ? globalThis : this);
