// DDF draft tool: JEG-2291 auction board card redesign.
// Pure verdict function + (i) explainer button infrastructure.
// Loaded before draft-app.js; exposes window.DraftCard.
(function (root) {
  "use strict";

  // Explainer texts for each (i) button. Keys match data-info attributes.
  var TEXTS = {
    max:      ["Your max", "The most you would pay if he starts for you: our price for him now, rounded down, and never more than you can afford or need to beat the richest rival. When Bid to is lower, go by Bid to."],
    buy:      ["Bid to", "Your limit. The most he is worth to your team right now, given our value for him, your open spots and your money. Stop bidding here."],
    clr:      ["Should sell", "Where we expect bidding to end, based on each team\u2019s needs and remaining money. It is about $1 over what the second-keenest rival should pay."],
    rivals:   ["Rivals who need him", "Teams with an open starting spot he fits. The bar shows how many of them can still pay at each price. Darker means more teams."],
    push:     ["Push rivals to", "How high to bid on a player you don\u2019t want, so a rival pays more. Stop here, because any higher and you could be stuck with him."],
    ours:     ["Ours", "Our own price for him, from DDF value, adjusted for the money you have left. When it is above Consensus, the room may let him go for less than he is worth."],
    consensus: ["Consensus", "What expert rankings say he is worth in dollars for your league. Use it to guess where bidding will end."],
    "draft-site": ["Draft site", "The price your draft site shows for him. Rivals often follow it, so a gap from Consensus tells you which way they may lean."],
    "max-bid": ["Most you can bid", "Your money left, minus $1 for each other spot you still have to fill. Bidding above this would leave you unable to fill your open spots."],
    tier:     ["Tier", "Players at the same position who are close in value. Tier 1 is the best group."],
    market:   ["Market", "What drafters in general would pay for him now, from expert ranks and average auction prices, adjusted for the money left in the room. Use it to guess where bidding will end."],
    platform: ["Platform", "The price your draft site shows for him, adjusted for the money left in the room. Rivals often follow it, so a gap from Market tells you which way they may lean."],
    infl:     ["Inflation", "Your spare money against your share of the value still on the board. Above 0% you can pay more than the pre-draft price; below 0% you should pay less. Our prices already include it."],
    mb:       ["Max bid", "The most a team can bid and still fill its other open spots at $1 each. An orange bar can\u2019t reach this player\u2019s market price, so don\u2019t expect that team to chase him."],
    // Nomination plays, keyed "nom-" + the play id from draft-nominations.js.
    "nom-drain":       ["Drain", "At least two rivals who need a starter look willing to pay more than Your max. Nominate him so they spend their money, and stop bidding at the stop price."],
    "nom-discovery":   ["Price discovery", "A mid-priced player you don\u2019t need, at a position two or more rivals must fill. His price shows how freely the room is spending before your targets come up."],
    "nom-tierCliff":   ["Tier cliff", "More rivals need this position than there are players left in its best tier, and you are already set there. Nominate one and let them overpay."],
    "nom-uncontested": ["Uncontested buy", "He is worth at least $2 more to you than it should take to win him, and at most one rival has the need and the money. Nominate him and buy."],
    "nom-endgame":     ["Endgame", "Every rival who could take him is down to a bid of $2 or less. Open $1 above the best of them and he is yours."]
  };

  // ---- Pure verdict function (JEG-2291) ----
  // row: engine board row {buyLimit, walkAway, pushFloor, myMaxBid}
  // currentBid: numeric current bid (0 or missing = no bid yet)
  // drainFlag: boolean - true when 2+ rivals would outbid walk-away
  // Returns "buy", "push", or "pass".
  function boardVerdict(row, currentBid, drainFlag) {
    var bid = Number(currentBid) || 0;
    // Buy: Bid to (buy limit) >= current bid and we have a valid buy limit
    if (row.buyLimit >= 1 && bid <= row.buyLimit) return "buy";
    // Push: 2+ rivals would pay over Your max (walk-away) = drain flag
    if (drainFlag) return "push";
    return "pass";
  }

  // Returns HTML for an (i) explainer button.
  function iBtn(key) {
    var label = TEXTS[key] ? TEXTS[key][0] : key;
    return '<button type="button" class="i" data-info="' + key +
      '" aria-expanded="false" aria-label="About ' + label +
      '" aria-describedby="info-sr-' + key + '">i</button>';
  }

  // Hidden <span> elements for screen readers (aria-describedby targets).
  function srTexts() {
    var h = "";
    Object.keys(TEXTS).forEach(function (key) {
      h += '<span id="info-sr-' + key + '" style="position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap">' +
        TEXTS[key][1] + "</span>";
    });
    return h;
  }

  // Initializes the floating (i) popup. Called once after DOM ready.
  // The popup element must exist: <div id="pop" hidden></div>
  function initInfoPop(doc) {
    var pop = doc.getElementById("pop");
    if (!pop) return;
    var openBtn = null;

    function esc(s) {
      return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
        return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
      });
    }

    function show(btn) {
      if (openBtn && openBtn !== btn) hide();
      var key = btn.getAttribute("data-info");
      var t = TEXTS[key];
      if (!t) return;
      openBtn = btn;
      btn.setAttribute("aria-expanded", "true");
      pop.innerHTML = "<b>" + esc(t[0]) + "</b> " + esc(t[1]);
      pop.hidden = false;
      var r = btn.getBoundingClientRect();
      var w = pop.offsetWidth, h = pop.offsetHeight;
      var vw = doc.documentElement.clientWidth;
      var scrollX = root.scrollX || root.pageXOffset || 0;
      var scrollY = root.scrollY || root.pageYOffset || 0;
      var x = Math.max(12, Math.min(vw - w - 12, r.left + r.width / 2 - w / 2));
      var below = r.bottom + 8 + h < root.innerHeight || r.top - h - 8 < 70;
      pop.style.left = x + scrollX + "px";
      pop.style.top = (below ? r.bottom + 8 : r.top - h - 8) + scrollY + "px";
    }

    function hide() {
      if (openBtn) openBtn.setAttribute("aria-expanded", "false");
      openBtn = null;
      pop.hidden = true;
    }

    var wasOpen = null;

    doc.addEventListener("pointerdown", function (e) {
      var path = e.composedPath ? e.composedPath() : [e.target];
      var x = path[0];
      var ib = x && x.closest && x.closest(".i");
      wasOpen = ib && openBtn === ib ? ib : null;
      if (!ib && !pop.contains(x)) hide();
    });

    doc.addEventListener("focusin", function (e) {
      var x = e.target && e.target.closest && e.target.closest(".i");
      if (x) show(x);
    });

    doc.addEventListener("click", function (e) {
      var x = e.target && e.target.closest && e.target.closest(".i");
      if (!x) return;
      if (wasOpen === x) { wasOpen = null; hide(); }
      else show(x);
    });

    doc.addEventListener("keydown", function (e) {
      if (e.key === "Escape") hide();
    });
  }

  root.DraftCard = {
    boardVerdict: boardVerdict,
    iBtn: iBtn,
    srTexts: srTexts,
    initInfoPop: initInfoPop,
    TEXTS: TEXTS
  };

}(this));
