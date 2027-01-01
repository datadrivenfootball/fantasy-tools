// Analyst rankings paste parser for the DDF auction draft tool (JEG-1678).
// Reads a free-text page copy of an analyst's player rankings and returns a
// {key: rank} map for players that can be matched to the model roster.
//
// API (pure; no DOM; UMD):
//   parsePaste(text, players)
//     text    - raw paste string
//     players - {key: {name, pos}} map from app.model.players
//     -> {ranks: {key: rank}, unmatched: [{rank, raw}], n: totalParsedLines}
//
// What it reads: any list where the first token of a line is an integer 1-999,
// optionally followed by . ) or :, then the player's name. Position codes
// (QB/RB/WR/TE/K/DST/D/ST/FLEX), team abbreviations (2-3 uppercase letters),
// tier markers ("Tier N"), parenthetical annotations, and trailing punctuation
// are stripped before name matching. If the same player appears twice the first
// occurrence wins. The rank number itself is used as-is; ties in the source are
// kept at the number stated.
(function (root) {
  "use strict";

  var POS_RE = /\b(QB|RB|WR|TE|K|DST|D\/ST|FLEX|SUPERFLEX|IDP)\b/gi;
  var TIER_RE = /\btier\s*\d+\b/gi;
  // 2-3 uppercase letters (team codes), optionally preceded by - or @
  var TEAM_RE = /(?:[-@]\s*)?(?<![a-zA-Z])[A-Z]{2,3}(?![a-zA-Z])/g;
  // Parenthetical and bracket content
  var PAREN_RE = /[([{][^\])}]*[\])}]/g;

  // Normalize a name for fuzzy matching: lowercase, strip diacritics,
  // strip punctuation, strip name suffixes (Jr/Sr/II/III/IV/V).
  var NAME_ALIASES = { "kenneth gainwell": "kenny gainwell" };
  function normName(s) {
    var n = String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
      .replace(/[.''`]/g, "").replace(/-/g, " ").replace(/\b(jr|sr|ii|iii|iv|v)\b/g, "")
      .replace(/\s+/g, " ").trim();
    return NAME_ALIASES[n] || n;
  }

  // Build a lookup: normalized name -> key. When two players share a normalized
  // name the entry is set to null (ambiguous; neither matches).
  function buildLookup(players) {
    var lookup = Object.create(null);
    Object.keys(players).forEach(function (k) {
      var p = players[k];
      if (!p || !p.name) return;
      var norm = normName(p.name);
      if (norm in lookup) { lookup[norm] = null; } // ambiguous
      else { lookup[norm] = k; }
    });
    return lookup;
  }

  // Strip everything that is not the player's given + family name:
  // position codes, team abbreviations, tier markers, parentheticals.
  function cleanName(raw) {
    return raw
      .replace(PAREN_RE, " ")
      .replace(TIER_RE, " ")
      .replace(POS_RE, " ")
      .replace(TEAM_RE, " ")
      .replace(/\s+/g, " ").trim()
      // strip a trailing comma or semicolon left by some list formats
      .replace(/[,;]+$/, "").trim();
  }

  function parsePaste(text, players) {
    var lookup = buildLookup(players);
    var lines = String(text || "").split(/\r?\n/);
    var ranks = Object.create(null);
    var unmatched = [];
    var seen = Object.create(null); // key -> rank (first occurrence wins)
    var n = 0;

    lines.forEach(function (line) {
      var trimmed = line.trim();
      // Match a line that begins with a rank number (1-999)
      var m = trimmed.match(/^(\d{1,3})[.):\s]\s*(.*)/);
      if (!m) return;
      var rank = parseInt(m[1], 10);
      if (rank < 1 || rank > 999) return;
      var raw = m[2].trim();
      if (!raw) return;
      n += 1;

      var cleaned = cleanName(raw);
      var norm = normName(cleaned);
      if (!norm) { unmatched.push({ rank: rank, raw: raw }); return; }

      var key = lookup[norm];
      if (!key) {
        // Try stripping the first word (some lists prepend a rank-within-position)
        var withoutFirst = norm.replace(/^\S+\s+/, "");
        if (withoutFirst) key = lookup[withoutFirst];
      }
      if (!key) { unmatched.push({ rank: rank, raw: raw }); return; }
      if (seen[key] !== undefined) return; // duplicate; first wins
      seen[key] = rank;
      ranks[key] = rank;
    });

    return { ranks: ranks, unmatched: unmatched, n: n };
  }

  var AnalystPaste = { parsePaste: parsePaste, normName: normName };
  root.AnalystPaste = AnalystPaste;
  if (typeof module !== "undefined" && module.exports) module.exports = AnalystPaste;
})(typeof globalThis !== "undefined" ? globalThis : this);
