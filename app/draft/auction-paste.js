// Auction draft results from a pasted platform page (JEG-1667): the third
// backtest auction (Jeremy, 2026-11-27: "Paste USO XVIII") and, later,
// league tendencies from prior drafts. Pure, no network.
//
// Player matching reuses the live site's roster matcher
// (app/v2/roster-paste.js: name index, nicknames, Yahoo "Det - RB" hints).
// This file only finds each sale's cost and keeper mark.
//
// Layouts read:
//   one line per sale:   "1  Jahmyr Gibbs  Det - RB  Fear Boners  $70"
//   (tabs or spaces; the team name and pick number are ignored)
//   or a sale over several lines: name / "Det - RB" / manager / "$70".
// A "K" or "(K)" or "Keeper" mark on the sale marks a keeper.
// Yahoo's "Nomination Order / Team / Starting Budget" table ("1  Hurts Donut
// $200") is read as each team's nomination order and starting budget, never
// as sales.
// A sale of a player the list doesn't know ("Tyreek Hill (Mia - WR) $1") is
// listed as unread with its cost and the rest of the paste still reads
// (2026-12-02: a real draft paste must not be refused over one name).
// Fails closed: a cost with no player before it, a player with no cost
// before the next player, a player (known or unread) sold twice, a name that
// fits two players, a cost outside $0-$budget, or a garbled row in the
// nomination table is an error and is listed. Nomination rows with a budget
// over the league budget or a repeated or missing order number are warnings. K and DEF
// sales are read and kept apart (the engine prices them at $1).
(function (root) {
  "use strict";

  var RP = root.DDFRosterPaste;
  if (!RP && typeof require === "function") RP = require("../v2/roster-paste.js");

  var COST = /\$\s?(\d{1,3})\b/g;
  var TEAM_POS = /\b([A-Z][A-Za-z]{1,3})\s*-\s*(QB|RB|WR|TE|K|DEF|D\/ST|DST)\b/;
  var KEEPER = /(^|\s|\()(K|Keeper)(\)|\s|$)/;
  var MARK_ONLY = /^(\d{1,3}[.)]?\s+)?(K|Keeper)$/i; // nothing else but a pick number
  var NOMINATION_HEAD = /^Nomination Order\b/i;
  var NOMINATION_ROW = /^(\d{1,2})[.)]? (.+?) \$(\d{1,4})$/;
  // Nicknames the live matcher's NICK_MAP lacks (first word only).
  var NICKNAMES = { kenny: "Kenneth" };
  function expandNick(name) {
    var w = name.split(" ");
    var n = NICKNAMES[w[0].toLowerCase()];
    return n ? [n].concat(w.slice(1)).join(" ") : name;
  }

  // players: engine rows [{player_key, name, pos, team}]. options: {budget}.
  // -> {ok, sales: [{key, name, pos, price, keeper, lineNo}], kdef: [{text,
  //    price, keeper, lineNo}], unread: [{name, price, keeper, lineNo, text}],
  //    teams: [{order, team, budget, lineNo}], errors: [{lineNo, text,
  //    reason}], warnings: [{lineNo, text, reason}], total, keepers}. total counts every sale, unread included.
  function parse(text, players, options) {
    var opts = options || {};
    var budget = Number(opts.budget) || 200;
    var index = RP.buildIndex(players || []);
    var lines = String(text || "").replace(/\r/g, "").split("\n");
    var errors = [], warnings = [], sales = [], kdef = [], unread = [], teams = [], seen = {}, seenUnread = {};
    var inNomination = false;
    var pending = null; // the player waiting for his cost

    function err(i, t, reason) { errors.push({ lineNo: i + 1, text: t, reason: reason }); }
    function close(i, price, t, keeper) {
      if (!pending) { err(i, t, "cost with no player before it"); return; }
      if (!(price >= 0 && price <= budget)) { err(i, t, "cost $" + price + " outside $0-$" + budget); pending = null; return; }
      var isKeeper = keeper || pending.keeper;
      if (pending.unknown) {
        var u = pending.unknown.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
        if (seenUnread[u]) { err(pending.lineNo - 1, pending.text, "sold twice: " + pending.unknown); pending = null; return; }
        seenUnread[u] = true;
        unread.push({ name: pending.unknown, price: price, keeper: isKeeper, lineNo: pending.lineNo, text: pending.text });
      } else if (pending.kdef) {
        kdef.push({ text: pending.text, price: price, keeper: isKeeper, lineNo: pending.lineNo });
      } else if (seen[pending.key]) {
        err(pending.lineNo - 1, pending.text, "sold twice: " + pending.name);
      } else {
        seen[pending.key] = true;
        sales.push({ key: pending.key, name: pending.name, pos: pending.pos, price: price, keeper: isKeeper,
          lineNo: pending.lineNo });
      }
      pending = null;
    }
    // A player named on this line (or null): the live matcher with the
    // line's own team/position hint.
    function playerOn(t, prev) {
      var tp = t.match(TEAM_POS);
      var before = tp ? t.slice(0, tp.index).trim() : t;
      // "Det - RB" on its own line: the name is the line above.
      if (tp && !before.replace(/^\s*\d{1,3}[.)]?\s*/, "") && prev) before = prev;
      var namePart = before.replace(COST, " ")
        .replace(/^\s*\d{1,3}[.)]?\s+/, "").replace(/\s+(K|\(K\)|Keeper)\s*$/i, "")
        .replace(/\s*\($/, "").trim();
      namePart = RP.cleanYahooName ? RP.cleanYahooName(namePart) : namePart;
      var pos = tp ? tp[2].replace(/D\/ST|DST/, "DEF") : null;
      if (pos === "K" || pos === "DEF") return { kdef: true, text: t };
      if (!namePart || /\d/.test(namePart)) return null;
      var hit = RP.matchCandidate({ name: expandNick(namePart), posHint: pos, teamHint: tp ? RP.normTeam(tp[1]) : null }, index, {});
      if (hit && hit.match) return { key: String(hit.match.player_key), name: hit.match.name, pos: hit.match.pos, team: hit.match.team || null };
      // Two players fit even with this line's team and position: never saved
      // by name alone (Opus review of aa52d6dc6). A bare name line is left for
      // the next line's "Pit - WR" to decide (delta review of 90f7d95f2).
      if (tp && hit && /^ambiguous/.test(hit.reason || "")) return { ambiguous: hit.reason };
      return tp ? { unknown: namePart } : null;
    }

    var prev = null; // the last plain line (a possible name for "Det - RB")
    var lastLineNo = 0; // the last line that wasn't blank
    lines.forEach(function (raw, i) {
      var t = raw.replace(/\t+/g, "  ").replace(/\s+/g, " ").trim();
      if (!t) return;
      var lineAbove = lastLineNo;
      lastLineNo = i + 1;
      if (NOMINATION_HEAD.test(t)) {
        if (pending) err(pending.lineNo - 1, pending.text, "no cost before the end of the sales");
        pending = null;
        inNomination = true;
        return;
      }
      if (inNomination) {
        // A player's "Det - RB" inside the table is a sale out of place, not a team.
        if (TEAM_POS.test(t)) { err(i, t, "a sale after the nomination order table"); return; }
        var row = t.match(NOMINATION_ROW);
        if (row) teams.push({ order: Number(row[1]), team: row[2], budget: Number(row[3]), lineNo: i + 1 });
        else err(i, t, "unreadable nomination order row");
        return;
      }
      var costs = [];
      var m;
      COST.lastIndex = 0;
      while ((m = COST.exec(t))) costs.push(Number(m[1]));
      var p = playerOn(t, prev);
      var isPlain = !costs.length && !TEAM_POS.test(t);
      var keeper = KEEPER.test(t.replace(TEAM_POS, " "));
      if (p && (p.key || p.kdef)) {
        if (pending) {
          // A bare "Dal - K" or "Det - DEF" team-hint line (no name before it) whose
          // team matches the pending listed K/DEF player is a multi-line position hint
          // for that player, not a new player (JEG-2214). "Bare" means nothing but an
          // optional pick number precedes the team code on this line. Position and team
          // must both match the listed player (RP.normTeam); otherwise it is another
          // player's line (a same-team kicker after a defense) and the cost is missing.
          // One exception: kickers change teams between the auction and today's list,
          // so a "- K" line directly under a listed kicker's name is his whatever the
          // team (JEG-2220). With any line in between, the team must match. A defense
          // never changes teams, so its team must always match.
          if (p.kdef && pending.key && (pending.pos === "K" || pending.pos === "DEF")) {
            var kdefTp = t.match(TEAM_POS);
            var kdefBefore = kdefTp ? t.slice(0, kdefTp.index).replace(/^\s*\d{1,3}[.)]?\s*/, "").trim() : "";
            var pendingTeam = pending.team ? RP.normTeam(String(pending.team)) : null;
            var hintTeam = kdefTp ? RP.normTeam(kdefTp[1]) : null;
            var hintPos = kdefTp ? kdefTp[2].replace(/D\/ST|DST/, "DEF") : null;
            var sameTeam = pendingTeam && hintTeam && pendingTeam === hintTeam;
            var underKicker = hintPos === "K" && lineAbove === pending.lineNo;
            if (!kdefBefore && hintPos === pending.pos && (sameTeam || underKicker)) {
              if (keeper) pending.keeper = true;
              pending.kdef = true;
              if (costs.length) close(i, costs[costs.length - 1], t, keeper);
              return;
            }
          }
          err(pending.lineNo - 1, pending.text, "no cost before the next player");
        }
        pending = { key: p.key, name: p.name, pos: p.pos, team: p.team || null, kdef: !!p.kdef, text: t, lineNo: i + 1, keeper: keeper };
        prev = null; // a page heading above him is not the name for his "Det - RB" line
        if (costs.length) close(i, costs[costs.length - 1], t, keeper);
        return;
      }
      if (p && p.ambiguous) {
        if (pending) err(pending.lineNo - 1, pending.text, "no cost before the next player");
        pending = null;
        err(i, t, p.ambiguous);
        return;
      }
      if (p && p.unknown) {
        if (pending) err(pending.lineNo - 1, pending.text, "no cost before the next player");
        pending = { unknown: p.unknown, text: t, lineNo: i + 1, keeper: keeper };
        if (costs.length) close(i, costs[costs.length - 1], t, keeper);
        return;
      }
      if (costs.length) { close(i, costs[costs.length - 1], t, keeper); prev = null; return; }
      // The mark on its own line, or on the player's team line ("Atl - RB Keeper",
      // JEG-2220). The next cost goes to the pending player, so the mark does too.
      if (pending && keeper && MARK_ONLY.test(t.replace(TEAM_POS, " ").replace(/[()]/g, " ").trim())) { pending.keeper = true; return; }
      // A plain line right after a player is his manager, not a new name.
      if (isPlain && !pending) prev = t;
    });
    if (pending) err(pending.lineNo - 1, pending.text, "no cost before the end of the paste");
    teams.forEach(function (tm, j) {
      var text = tm.order + " " + tm.team + " $" + tm.budget;
      if (tm.budget > budget) warnings.push({ lineNo: tm.lineNo, text: text, reason: "budget $" + tm.budget + " over the league budget $" + budget });
      if (teams.some(function (o, k) { return k < j && o.order === tm.order; })) warnings.push({ lineNo: tm.lineNo, text: text, reason: "order " + tm.order + " repeated" });
    });
    for (var n = 1; n <= teams.length; n++) {
      if (!teams.some(function (tm) { return tm.order === n; })) warnings.push({ lineNo: null, text: "", reason: "nomination order " + n + " missing" });
    }

    var sum = function (s, x) { return s + x.price; };
    var total = sales.reduce(sum, 0) + kdef.reduce(sum, 0) + unread.reduce(sum, 0);
    return { ok: errors.length === 0 && sales.length > 0, sales: sales, kdef: kdef, unread: unread, teams: teams,
      errors: errors, warnings: warnings,
      total: total, keepers: sales.filter(function (s) { return s.keeper; }).length };
  }

  var AuctionPaste = { parse: parse };
  root.AuctionPaste = AuctionPaste;
  if (typeof module !== "undefined" && module.exports) module.exports = AuctionPaste;
})(typeof globalThis !== "undefined" ? globalThis : this);
