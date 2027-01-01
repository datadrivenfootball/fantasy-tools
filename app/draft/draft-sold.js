// Sales log (JEG-2289): its rows, and the snake draft's Drafted tab.
// The auction's Drafted screen is draft-drafted.js, built on the same rows.
// Receives state/model from DraftApp; no globals or app state read directly.
// Snake keepers (JEG-2296) sit on their own pick (DraftCore.snakeSeats) and are listed before the picks made here.
// Snake: pick label, player, pos, team, ADP (when available) or our rank, vs ADP / vs our rank.
//   Positive vs value = player went later than expected = good value.
//   K and DST have no DDF value of their own; show dash for Vs our rank.
(function (root) {
  "use strict";

  // Positions with a DDF pre-draft value (SKILL positions only).
  var SKILL = { QB: 1, RB: 1, WR: 1, TE: 1 };

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // "round.pick" label for a 1-based overall pick n with t teams.
  function pickLabel(n, teams) {
    var at = (n - 1) % teams + 1;
    return Math.ceil(n / teams) + "." + (at < 10 ? "0" : "") + at;
  }

  // Format vs-ADP or vs-our-rank diff (positive = went later than expected = good value).
  // oneDecimal: true for ADP (e.g. "+2.5"), false for rank diff (integer).
  function vsDiff(diff, oneDecimal) {
    if (diff == null || !isFinite(diff)) return "\u2013";
    var abs = oneDecimal ? Math.abs(diff).toFixed(1) : String(Math.abs(Math.round(diff)));
    if (diff > 0) return "+" + abs;
    if (diff < 0) return "\u2212" + abs;
    return "\u00b10";
  }

  function vsDiffClass(diff) {
    if (diff == null || !isFinite(diff)) return "";
    return diff > 0 ? "up" : diff < 0 ? "dn" : "";
  }

  function core() { return root.DraftCore || require("./draft-core.js"); }
  // Sanitize team filter: if the saved team index is out of range, fall back to ALL.
  function safeTeam(team, teams) {
    if (team === "ALL") return "ALL";
    var idx = Number(team);
    if (!isFinite(idx) || idx < 0 || idx >= (teams ? teams.length : 0)) return "ALL";
    return team;
  }

  // Build an array of row objects from state.picks and model.
  // snake: each pick = [playerKey, teamIdx] (no price).
  // auction: each pick = [playerKey, teamIdx, price, ?mark] (DraftCore.makePick).
  // fmt: ADP format key (e.g. "HALF"), or null when not available.
  function buildRows(state, model, fmt) {
    var picks = state.picks || [];
    var snake = !!(state.snake);
    var teams = (state.league && state.league.teams) || [];
    var order = model.order || [];
    var prices = model.prices || {};
    var rows = [];
    var keeps = function (p) { return p[3] === 2 || p[3] === 3; };
    var seats = snake && picks.some(keeps) ? core().snakeSeats(state) : null;
    if (seats) picks = seats.kept.slice().sort(function (a, b) { return (seats.no[a[0]] || Infinity) - (seats.no[b[0]] || Infinity) || 0; }).concat(seats.live);

    for (var i = 0; i < picks.length; i++) {
      var p = picks[i];
      var key = String(p[0]);
      var teamIdx = p[1];
      var price = snake ? null : (p[2] != null ? p[2] : null);
      var pl = model.players[key] || {};
      var pos = model.pos[key] || pl.pos || "";
      var teamName = (teams[teamIdx] && teams[teamIdx].name) ? core().teamLabel(state.league, teamIdx) : "Team " + (teamIdx + 1);
      var ours = prices.ours ? prices.ours[key] : undefined;
      var market = prices.market ? prices.market[key] : undefined;
      var platform = prices.platform ? prices.platform[key] : undefined;
      var pickNum = seats ? seats.no[key] || null : i + 1; // null: a keeper whose round has no pick for him
      var label = !snake ? String(pickNum) : pickNum ? pickLabel(pickNum, teams.length || 12) : "\u2013";

      // Snake: ADP and our rank.
      var adp = null, vsAdp = null, ourRank = null, vsOurRank = null;
      if (snake && pickNum) {
        // ADP: from player data when fmt is available.
        if (fmt && pl.adp && pl.adp[fmt] != null) {
          adp = Number(pl.adp[fmt]);
          if (isFinite(adp)) vsAdp = pickNum - adp; // positive = went later than ADP = good
        }
        // Our rank: position in model.order. Dash for K/DST (no DDF value, order arbitrary).
        if (SKILL[pos]) {
          var idx = order.indexOf(key);
          if (idx !== -1) {
            ourRank = idx + 1;
            vsOurRank = pickNum - ourRank; // positive = went later than DDF rank = good
          }
        }
      }

      // A keeper went where his team kept him, not where anyone drafted him: nothing to score.
      if (snake && keeps(p)) vsAdp = vsOurRank = null;

      rows.push({
        pickNum: pickNum,
        label: label,
        key: key,
        name: pl.name || key,
        pos: pos,
        teamIdx: teamIdx,
        teamName: teamName,
        price: price,
        ours: ours != null ? Number(ours) : null,
        market: market != null ? Number(market) : null,
        platform: platform != null ? Number(platform) : null,
        adp: adp,
        vsAdp: vsAdp,
        ourRank: ourRank,
        vsOurRank: vsOurRank,
        hasAdp: !!(fmt),
        keeper: keeps(p),
        snake: snake
      });
    }
    return rows;
  }

  // Apply position/team filters and sort order.
  function filterRows(rows, pos, team, newest) {
    var out = rows.filter(function (r) {
      if (pos !== "ALL" && r.pos !== pos) return false;
      if (team !== "ALL" && String(r.teamIdx) !== String(team)) return false;
      return true;
    });
    if (newest) out = out.slice().reverse();
    return out;
  }

  // The snake draft's Drafted view.
  // filters: { pos, team, newest }  (all from app state)
  // fmt: ADP format key from snakeAdp(), or null.
  function soldHtml(state, model, filters, fmt) {
    var teams = (state.league && state.league.teams) || [];
    var pos = filters.pos || "ALL";
    var team = safeTeam(filters.team !== undefined ? String(filters.team) : "ALL", teams);
    var newest = filters.newest !== false;
    var allRows = buildRows(state, model, fmt || null);

    // Note about value source.
    var vsWhat = fmt ? "vs\u00a0ADP" : "vs\u00a0our\u00a0rank";
    var note = "Values are pre-draft (before any pick); they do not change as the draft goes on. Positive " + vsWhat + " means he went later than expected\u2014good value." + (allRows.some(function (r) { return r.keeper; }) ? " Keepers aren\u2019t scored." : "");

    var h = "<div>";
    h += '<p class="small muted" style="margin-bottom:8px" id="sold-note">' + esc(note) + "</p>";

    // Position filter chips.
    var POSITIONS = ["ALL", "QB", "RB", "WR", "TE", "K", "DST"];
    h += '<div class="filters" role="group" aria-label="Filter by position">';
    POSITIONS.forEach(function (p2) {
      var on = p2 === pos;
      h += '<button type="button" data-sold-pos="' + esc(p2) + '" class="chip' + (on ? " on" : "") + '"' +
        (on ? ' aria-pressed="true"' : "") + ">" + esc(p2) + "</button>";
    });
    h += "</div>";

    // Team filter: a <select> for compactness + sort button.
    h += '<div class="filters" style="margin-top:4px;gap:8px" role="group" aria-label="Filter and sort">';
    h += '<select id="sold-team-sel" aria-label="Filter by team">';
    h += '<option value="ALL"' + (team === "ALL" ? " selected" : "") + ">All teams</option>";
    teams.forEach(function (_t, i) {
      h += '<option value="' + i + '"' + (String(i) === team ? " selected" : "") + ">" + esc(core().teamLabel(state.league, i)) + "</option>";
    });
    h += "</select>";
    // Sort: plain button, no chip/pressed look.
    h += '<button type="button" data-sold-order="toggle" class="sold-sort-btn">' +
      (newest ? "Newest first" : "Oldest first") + " \u25be</button>";
    h += "</div>";

    var visible = filterRows(allRows, pos, team, newest);

    if (!allRows.length) {
      h += '<p class="muted" style="margin-top:16px" id="sold-empty">No picks recorded yet.</p>';
    } else {
      h += '<div class="tw" style="margin-top:8px"><table id="sold-table" aria-label="Picks log">';
      var rankHead = fmt ? "ADP" : "Our rank";
      var vsHead = fmt ? "Vs\u00a0ADP" : "Vs\u00a0rank";
      h += "<thead><tr><th>#</th><th>Player</th>" +
        "<th class=\"r sold-buyer-col\">Drafted by</th>" +
        "<th class=\"r\">" + esc(rankHead) + "</th>" +
        "<th class=\"r\">" + esc(vsHead) + "</th></tr></thead><tbody>";
      if (!visible.length) {
        h += '<tr><td colspan="5" class="muted" id="sold-no-match">No ' + (pos !== "ALL" ? pos + " " : "") + "picks match.</td></tr>";
      } else {
        visible.forEach(function (r) {
          var rankVal = fmt
            ? (r.adp != null ? r.adp.toFixed(1) : "\u2013")
            : (r.ourRank != null ? String(r.ourRank) : "\u2013");
          var vsVal = fmt ? vsDiff(r.vsAdp, true) : vsDiff(r.vsOurRank, false);
          var vsClass = fmt ? vsDiffClass(r.vsAdp) : vsDiffClass(r.vsOurRank);
          h += "<tr>" +
            "<td class=\"num\">" + esc(r.label) + "</td>" +
            "<td class=\"nm\"><b>" + esc(r.name) + "</b> <span class=\"pos\">" + esc(r.pos) + "</span>" + (r.keeper ? " <span class=\"tier\">Keeper</span>" : "") +
            "<span class=\"small muted sold-team-inline\">" + esc(r.teamName) + "</span></td>" +
            "<td class=\"r sold-buyer-col\">" + esc(r.teamName) + "</td>" +
            "<td class=\"r num\">" + rankVal + "</td>" +
            "<td class=\"r num" + (vsClass ? " " + vsClass : "") + "\">" + vsVal + "</td>" +
            "</tr>";
        });
      }
      h += "</tbody></table></div>";
    }
    h += "</div>";
    return h;
  }

  var DraftSold = {
    buildRows: buildRows, filterRows: filterRows, soldHtml: soldHtml,
    // Exposed for unit tests, and _safeTeam for draft-drafted.js.
    _vsDiff: vsDiff, _pickLabel: pickLabel, _safeTeam: safeTeam
  };
  root.DraftSold = DraftSold;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftSold;
})(typeof globalThis !== "undefined" ? globalThis : this);
