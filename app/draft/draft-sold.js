// Sold tab (JEG-2289): row builder and HTML for the sales log.
// Receives state/model from DraftApp; no globals or app state read directly.
// Auction: pick #, player, pos, team, price, surplus vs ours/market/platform (pre-draft).
// Snake: pick label, player, pos, team, our pre-draft value, vs slot (PickSlot - OurRank).
(function (root) {
  "use strict";

  var POSITIONS = ["ALL", "QB", "RB", "WR", "TE", "K", "DST"];

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // Format as $X (integer) or dash when missing/non-finite.
  function money(v) { return v == null || !isFinite(v) ? "\u2013" : "$" + Math.round(v); }

  // Format surplus: signed $X, dash when either input missing.
  function surplus(value, price) {
    if (value == null || !isFinite(value) || price == null || !isFinite(price)) return "\u2013";
    var d = Math.round(value - price);
    return (d >= 0 ? "+$" : "\u2212$") + Math.abs(d);
  }

  // CSS class for a surplus value (positive = good).
  function surplusClass(value, price) {
    if (value == null || !isFinite(value) || price == null || !isFinite(price)) return "";
    return value - price >= 0 ? "up" : "dn";
  }

  // "round.pick" label for a 1-based overall pick n with t teams.
  function pickLabel(n, teams) {
    var at = (n - 1) % teams + 1;
    return Math.ceil(n / teams) + "." + (at < 10 ? "0" : "") + at;
  }

  // Format a vs-slot diff: positive = picked before DDF rank = good value.
  function vsSlot(diff) {
    if (diff == null || !isFinite(diff)) return "\u2013";
    if (diff === 0) return "\u00b10";
    return (diff > 0 ? "+" : "\u2212") + Math.abs(diff);
  }

  function vsSlotClass(diff) {
    if (diff == null || !isFinite(diff)) return "";
    return diff > 0 ? "up" : diff < 0 ? "dn" : "";
  }

  // Build an array of row objects from state.picks and model.
  // snake: each pick = [playerKey, teamIdx] with no price.
  // auction: each pick = [playerKey, teamIdx, price, ?override].
  function buildRows(state, model) {
    var picks = state.picks || [];
    var snake = !!(state.snake);
    var teams = (state.league && state.league.teams) || [];
    var order = model.order || [];
    var prices = model.prices || {};
    var rows = [];

    for (var i = 0; i < picks.length; i++) {
      var p = picks[i];
      var key = String(p[0]);
      var teamIdx = p[1];
      var price = snake ? null : (p[2] != null ? p[2] : null);
      var pl = model.players[key] || {};
      var pos = model.pos[key] || "";
      var teamName = (teams[teamIdx] && teams[teamIdx].name) ? teams[teamIdx].name : "Team " + (teamIdx + 1);
      var ours = prices.ours ? prices.ours[key] : undefined;
      var market = prices.market ? prices.market[key] : undefined;
      var platform = prices.platform ? prices.platform[key] : undefined;
      var pickNum = i + 1;
      var label = snake ? pickLabel(pickNum, teams.length || 12) : String(pickNum);
      // For snake, rank = position in model.order (1-based, 0 means not found).
      var ourRank = snake ? (order.indexOf(key) + 1) : null; // 0 when not found
      var vsSlotDiff = snake && ourRank > 0 ? pickNum - ourRank : null;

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
        ourRank: ourRank,
        vsSlotDiff: vsSlotDiff,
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

  // Chip buttons for a filter group.
  function chipGroup(attr, options, active) {
    return options.map(function (opt) {
      var label = opt.label !== undefined ? opt.label : opt.value;
      var value = opt.value !== undefined ? opt.value : opt;
      if (typeof opt === "string") label = value = opt;
      var pressed = String(value) === String(active);
      return '<button type="button" ' + attr + '="' + esc(value) + '"' +
        (pressed ? ' aria-pressed="true" class="chip on"' : ' class="chip"') + '>' + esc(label) + '</button>';
    }).join("");
  }

  // Build the full Sold view HTML.
  // filters: { pos, team, newest }  (all from app state)
  function soldHtml(state, model, filters) {
    var pos = filters.pos || "ALL";
    var team = filters.team !== undefined ? String(filters.team) : "ALL";
    var newest = filters.newest !== false;
    var snake = !!(state.snake);
    var teams = (state.league && state.league.teams) || [];
    var allRows = buildRows(state, model);

    var h = "<div>";
    h += '<p class="small muted" style="margin-bottom:8px">Values are pre-draft (before any ' + (snake ? "pick" : "sale") + '); surplus does not shift as inflation moves.</p>';

    // Filter bar: position chips, team chips, order toggle.
    var posOpts = POSITIONS;
    var teamOpts = [{ value: "ALL", label: "All teams" }].concat(teams.map(function (t, i) {
      return { value: String(i), label: t.name };
    }));
    h += '<div class="filters" role="group" aria-label="Filter sales">';
    h += chipGroup("data-sold-pos", posOpts, pos);
    h += "</div>";
    h += '<div class="filters" style="margin-top:4px" role="group" aria-label="Filter by team">';
    h += chipGroup("data-sold-team", teamOpts, team);
    h += '<button type="button" class="chip' + (newest ? " on" : "") + '" data-sold-order="newest" aria-pressed="' + (newest ? "true" : "false") + '">' +
      (newest ? "Newest first" : "Oldest first") + '</button>';
    h += "</div>";

    var visible = filterRows(allRows, pos, team, newest);

    if (!allRows.length) {
      h += '<p class="muted" style="margin-top:16px" id="sold-empty">No ' + (snake ? "picks" : "sales") + ' recorded yet.</p>';
    } else {
      h += '<div class="tw" style="margin-top:8px"><table id="sold-table" aria-label="' + (snake ? "Picks" : "Sales") + ' log">';
      if (snake) {
        h += '<thead><tr><th>#</th><th>Player</th><th class="r">Drafted by</th><th class="r">Our value</th><th class="r">Vs slot</th></tr></thead><tbody>';
        if (!visible.length) {
          h += '<tr><td colspan="5" class="muted" id="sold-no-match">No ' + (pos !== "ALL" ? pos + " " : "") + (snake ? "picks" : "sales") + ' match.</td></tr>';
        } else {
          visible.forEach(function (r) {
            var vsClass = vsSlotClass(r.vsSlotDiff);
            h += '<tr>' +
              '<td class="num">' + esc(r.label) + '</td>' +
              '<td class="nm"><b>' + esc(r.name) + '</b> <span class="pos">' + esc(r.pos) + '</span>' +
              (r.teamName ? ' <span class="small muted">' + esc(r.snake ? "" : r.teamName) + '</span>' : "") + '</td>' +
              '<td class="r">' + esc(r.teamName) + '</td>' +
              '<td class="r num">' + money(r.ours) + '</td>' +
              '<td class="r num' + (vsClass ? " " + vsClass : "") + '">' + vsSlot(r.vsSlotDiff) + '</td>' +
              '</tr>';
          });
        }
      } else {
        h += '<thead><tr><th>#</th><th>Player</th><th class="r">Bought by</th><th class="r">Price</th><th class="r">Ours</th><th class="r">Market</th><th class="r">Platform</th></tr></thead><tbody>';
        if (!visible.length) {
          h += '<tr><td colspan="7" class="muted" id="sold-no-match">No ' + (pos !== "ALL" ? pos + " " : "") + 'sales match.</td></tr>';
        } else {
          visible.forEach(function (r) {
            var oursClass = surplusClass(r.ours, r.price);
            var mktClass = surplusClass(r.market, r.price);
            var platClass = surplusClass(r.platform, r.price);
            h += '<tr>' +
              '<td class="num">' + esc(r.label) + '</td>' +
              '<td class="nm"><b>' + esc(r.name) + '</b> <span class="pos">' + esc(r.pos) + '</span></td>' +
              '<td class="r">' + esc(r.teamName) + '</td>' +
              '<td class="r num">' + (r.price != null ? "$" + r.price : "\u2013") + '</td>' +
              '<td class="r num' + (oursClass ? " " + oursClass : "") + '">' + surplus(r.ours, r.price) + '</td>' +
              '<td class="r num' + (mktClass ? " " + mktClass : "") + '">' + surplus(r.market, r.price) + '</td>' +
              '<td class="r num' + (platClass ? " " + platClass : "") + '">' + surplus(r.platform, r.price) + '</td>' +
              '</tr>';
          });
        }
      }
      h += "</tbody></table></div>";
    }
    h += "</div>";
    return h;
  }

  var DraftSold = { buildRows: buildRows, filterRows: filterRows, soldHtml: soldHtml,
    // Exposed for unit tests.
    _surplus: surplus, _vsSlot: vsSlot, _pickLabel: pickLabel };
  root.DraftSold = DraftSold;
  if (typeof module !== "undefined" && module.exports) module.exports = DraftSold;
})(typeof globalThis !== "undefined" ? globalThis : this);
