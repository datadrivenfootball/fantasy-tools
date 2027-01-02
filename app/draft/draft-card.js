// DDF draft tool: JEG-2291 auction board card redesign.
// The price bar, the rivals picture, the two type-to-find fields and the (i)
// explainers. No pricing here: every number comes in from draft-app.js.
// Loaded before draft-app.js; exposes window.DraftCard.
(function (root) {
  "use strict";

  // Explainer texts for each (i) button. Keys match data-info attributes.
  var TEXTS = {
    max:      ["Your max", "The most you would pay if he starts for you: our price for him now, rounded down, and never more than you can afford or need to beat the richest rival. When Bid to is lower, go by Bid to."],
    buy:      ["Bid to", "Your limit. The most he is worth to your team right now, given our value for him, your open spots and your money. Stop bidding here."],
    plan:     ["Roster planner", "A second opinion on your limit, on trial. It plans the rest of your roster with him and without him, and stops at the price where the two plans are worth the same. Early on it can be below Bid to on almost everyone, because it expects to find similar value for less. The gap usually shrinks as players sell. It beat Bid to in simulated seasons, but five real seasons were too close to call, so Bid to is still your limit."],
    clr:      ["Should sell", "Where we expect bidding to end, based on each team\u2019s needs and remaining money. It is about $1 over what the second-keenest rival should pay."],
    rivals:   ["Rivals still in", "Each line is a rival with a roster spot and money for him, on the same dollar scale as the bar above. Green has an open starting spot he fits. Gold could only put him on the bench. The number under a price is how many of them can still pay it."],
    push:     ["Push rivals to", "How high to bid on a player you don\u2019t want, so a rival pays more. Stop here, because any higher and you could be stuck with him."],
    ours:     ["Ours", "Our own price for him, from DDF value, adjusted for the money you have left. When it is above Consensus, the room may let him go for less than he is worth."],
    consensus: ["Consensus", "What expert rankings say he is worth in dollars for your league. It does not move as players sell. Use it to guess where bidding will end."],
    "draft-site": ["Draft site", "The price your draft site shows for him, adjusted for your league. It does not move as players sell. Rivals often follow it, so a gap from Consensus tells you which way they may lean."],
    "max-bid": ["Most you can bid", "Your money left, minus $1 for each other spot you still have to fill. Bidding above this would leave you unable to fill your open spots."],
    tier:     ["Tier", "Players at the same position who are close in value. Tier 1 is the best group."],
    market:   ["Market", "What drafters in general would pay for him now, from expert ranks and average auction prices, adjusted for your league. It does not move as players sell. Use it to guess where bidding will end."],
    platform: ["Platform", "The price your draft site shows for him, adjusted for your league. It does not move as players sell. Rivals often follow it, so a gap from Market tells you which way they may lean."],
    infl:     ["Inflation", "Your spare money against your share of the value still on the board. Above 0% you can pay more than the pre-draft price; below 0% you should pay less. Our prices already include it."],
    mb:       ["Max bid", "The most a team can bid and still fill its other open spots at $1 each. An orange bar can\u2019t reach this player\u2019s market price, so don\u2019t expect that team to chase him."],
    // The Drafted screen: values set before the draft, against the price paid.
    paid:       ["Paid", "The price he sold for, or what it cost to keep him."],
    "ours-pre": ["Ours", "Our own value for him, set before the draft started. It does not change as the draft goes on."],
    "cons-pre": ["Consensus", "What expert rankings said he was worth in dollars for your league, before the draft started."],
    "vs-ours":  ["Vs ours", "Our value minus the price paid. Green means the buyer paid less than we think he is worth."],
    "vs-cons":  ["Vs consensus", "The consensus value minus the price paid. Green means the buyer paid less than consensus."],
    "vs-site":  ["Vs draft site", "The price your draft site showed before the draft, minus the price paid. Green means the buyer paid less."],
    // The Rosters screen, and the same names on My roster.
    "r-filled": ["Filled", "Roster spots the team has filled, out of all it has. Keepers count."],
    "r-left":   ["Left", "Money the team has not spent."],
    "r-bid":    ["Can bid", "The most the team can bid on one player: money left, minus the smallest bid for each other open spot."],
    "r-open":   ["Starters still open", "Starting spots the team still has to fill, not counting kicker and defense."],
    "r-bench":  ["Bench", "Players on the team\u2019s bench, by position."],
    "r-ours":   ["Value gained, ours", "The team\u2019s players at our values from before the draft, minus what it paid for them. Keepers count. A player we have no value for, such as a kicker or defense, is left out."],
    "r-cons":   ["Value gained, consensus", "The team\u2019s players at consensus values from before the draft, minus what it paid for them. Keepers count. A player with no consensus value is left out."],
    // The same screen in a snake draft: no money, so a player costs the pick used on him.
    "s-value":  ["Total value", "What the team\u2019s players are worth together, at our values from before the draft. A player we have no value for, such as a kicker or defense, adds nothing."],
    "s-ours":   ["Value gained, ours", "How much more the team\u2019s players are worth than the picks used on them. Example: pick 12 is worth as much as our 12th most valuable player. If that is $30 and the team took a $36 player there, it gained 6. Values are ours, from before the draft. Keepers count against the pick they used up. A player too far down our list to be worth anything counts as $0. One we can\u2019t value, such as a kicker, is left out."],
    "s-cons":   ["Value gained, consensus", "The same count with consensus values: what each player is worth to expert rankings, minus the value of the player ranked at that pick number. Example: a player worth 36, taken at a pick worth 30, gains 6. Values are from before the draft. A player or pick with no consensus value is left out."],
    // Nomination plays, keyed "nom-" + the play id from draft-nominations.js.
    "nom-drain":       ["Drain", "At least two rivals who need a starter look willing to outbid you. Nominate him so they spend their money. Stop at the Push to price if one is shown. If there is no Push to price, don\u2019t bid past the opening bid."],
    "nom-discovery":   ["Price discovery", "A mid-priced player you don\u2019t need, at a position two or more rivals must fill. His price shows how freely the room is spending before your targets come up."],
    "nom-tierCliff":   ["Tier cliff", "More rivals need this position than there are players left in its best tier, and you are already set there. Nominate one and let them overpay."],
    "nom-uncontested": ["Uncontested buy", "He is worth at least $2 more to you than it should take to win him, and at most one rival has the need and the money. Nominate him and buy."],
    "nom-endgame":     ["Endgame", "Every rival who could take him is down to a bid of $2 or less. Open $1 above the best of them and he is yours."],
    // JEG-2400
    "no-rival-left":   ["No rival left", "Shows when no other team has both an open roster slot and the money to top this price. Any slot counts, including kicker and defense slots, even if the slot does not fit the nominated player. Depends on every sale and budget being entered correctly."]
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

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // Returns HTML for an (i) explainer button.
  function iBtn(key) {
    var label = TEXTS[key] ? TEXTS[key][0] : key;
    return '<button type="button" class="i" data-info="' + key + '" aria-expanded="false" aria-label="What ' + label + ' means">i</button>';
  }

  // ---- The card's two pictures (mockup v21), on one dollar scale ----
  // limit: Bid to. sell: Should sell, whole dollars, or null when no rival can
  // bid. x(dollars) is the place on the scale, in percent of the width.
  function priceBar(limit, sell) {
    var prices = [{ id: "buy", label: "Bid to", val: limit }];
    if (sell != null) prices.unshift({ id: "clr", label: "Should sell", val: sell });
    prices.sort(function (a, b) { return a.val - b.val; }); // equal prices: Bid to stays last
    var lo = prices[0].val, hi = prices[prices.length - 1].val, span = Math.max(hi - lo, 4);
    var min = lo - span * 0.14, max = hi + span * 0.16;
    return { limit: limit, sell: sell, prices: prices, x: function (n) { return Math.max(0, (n - min) / (max - min) * 100); } };
  }
  function pc(n) { return n.toFixed(2) + "%"; }

  function priceBarHtml(bar) {
    var x = bar.x, first = bar.sell == null ? bar.limit : Math.min(bar.sell, bar.limit);
    return '<div class="dbar" role="group" aria-label="' + bar.prices.map(function (p) { return p.label + " $" + p.val; }).join(", ") + '">' +
      '<div class="track"><i class="g" style="width:' + pc(x(first)) + '"></i><i class="h" style="width:' + pc(x(bar.limit) - x(first)) + '"></i></div>' +
      bar.prices.map(function (p, n) {
        return '<span class="ln ' + p.id + '" style="left:' + pc(x(p.val)) + '"></span>' +
          '<span class="dl ' + p.id + (n ? " below" : " above") + '" style="--x:' + pc(x(p.val)) + '"><span>' + p.label + " " + iBtn(p.id) + "</span><b>$" + p.val + "</b></span>";
      }).join("") + "</div>";
  }

  // The same two prices as a plan, lowest first.
  // limitReason (JEG-2415): "rivals" | "money" | "value" | undefined.
  // When sell > limit a rival outbids us regardless of reason, so use the existing sentence.
  function stepsHtml(bar, limitReason) {
    if (bar.limit < 1) return "";
    var h = "";
    if (bar.sell != null && bar.sell < bar.limit) h += "<li><b>$" + bar.sell + "</b><span>Bidding should end about here.</span></li>";
    var stopMsg;
    if (bar.sell != null && bar.sell > bar.limit) {
      stopMsg = "Let a rival have him.";
    } else if (limitReason === "rivals") {
      stopMsg = "That already wins him.";
    } else if (limitReason === "money") {
      stopMsg = "That\u2019s the most you can bid.";
    } else {
      stopMsg = "He isn\u2019t worth more to you.";
    }
    h += "<li><b>$" + bar.limit + "</b><span>Stop here. " + stopMsg + "</span></li>";
    return '<ol class="stp" aria-label="How to bid">' + h + "</ol>";
  }

  // rivals: [{name, max: max bid, starts: he fits an open starting spot}], every
  // rival with a spot and the money for him (DraftEngine.opponentModel).
  function rivalsHtml(bar, rivals) {
    var b = bar.limit, past = rivals.filter(function (r) { return r.max > b; }).sort(function (a, c) { return c.max - a.max; });
    var names = past.map(function (r) { return r.name; }), n = past.length;
    var who = n > 1 ? names.slice(0, -1).join(", ") + " and " + names[n - 1] : names[0];
    var act = b < 1 ? " can bid on him." : " can go past your $" + b + ".";
    var head = (!n ? "No rival" : n > 3 ? n + " rivals" : (n === 1 ? "Only " : "") + who) + act;
    var h = '<div class="ctx"><h3 class="cs">' + esc(head) + " " + iBtn("rivals") + "</h3>";
    // Nobody runs out on this scale: lines of equal length would say nothing.
    if (rivals.length > 3 && n === rivals.length) {
      return h + '<p class="cn">' + (b < 1 ? "" : "None of them runs out of money before that. ") +
        (bar.sell > b ? "Expect one of them to take him near $" + bar.sell + "." : "Bidding should still end near $" + bar.sell + ".") + "</p></div>";
    }
    if (!rivals.length) return h + '<p class="cn">None of them has both a roster spot and the money for him.</p></div>';
    var at = [];
    bar.prices.forEach(function (p) {
      if (at.some(function (a) { return a.val === p.val; })) return;
      at.push({ val: p.val, x: bar.x(p.val), limit: p.val === b, n: rivals.filter(function (r) { return r.max >= p.val; }).length });
    });
    if (at.length > 1 && at[1].x - at[0].x < 6) at = at.filter(function (a) { return a.limit; }); // the two numbers would touch
    var lines = rivals.slice().sort(function (a, c) { return a.max - c.max || a.starts - c.starts; });
    var some = function (starts) { return lines.some(function (r) { return r.starts === starts; }); };
    return h + '<div class="cr" role="img" aria-label="' + at.map(function (a) { return a.n + " can pay $" + a.val; }).join(", ") + '">' +
      lines.map(function (r) { return '<i class="' + (r.starts ? "s" : "k") + '" style="width:' + pc(Math.min(100, bar.x(r.max))) + '"></i>'; }).join("") +
      '<span class="ln buy" style="left:' + pc(bar.x(b)) + '"></span></div>' +
      '<div class="cx" aria-hidden="true">' + at.map(function (a) { return "<span" + (a.limit ? ' class="b"' : "") + ' style="left:' + pc(a.x) + '">' + a.n + "</span>"; }).join("") + "</div>" +
      '<p class="cn ck">' + (some(true) ? '<span><i class="s"></i>Would start him</span>' : "") + (some(false) ? '<span><i class="k"></i>Bench spot only</span>' : "") +
      "<span>Each line ends where a rival's money runs out.</span></p></div>";
  }

  // ---- Type-to-find fields ----
  // fields: {inputId or data-field: {items(query, input) -> [{value, name,
  // note, dim, gone}], pick(value, input), leave(input), start(items, input) ->
  // the choice marked before anything is typed (default the first)}}. items.unsure:
  // mark none, so Enter takes none. The list is added when its field gets focus or
  // text and removed when it loses either, so a redraw never opens one.
  var quiet = false;
  // Put the focus back after a redraw without opening the field's list.
  function focusQuietly(el) {
    quiet = true;
    el.focus({ preventScroll: true });
    quiet = false;
    if (el.select) el.select();
  }
  function initFields(doc, fields) {
    var open = null; // {el, list, items, at}
    function fieldOf(el) { return fields[(el.getAttribute && el.getAttribute("data-field")) || el.id]; }

    function close() {
      if (!open) return; // also when a redraw already dropped the list with its field
      open.list.remove();
      open.el.setAttribute("aria-expanded", "false");
      open.el.removeAttribute("aria-activedescendant");
      open.el.removeAttribute("aria-controls");
      open = null;
    }
    function paint() {
      var id = open.list.id;
      open.list.innerHTML = open.items.length ? open.items.map(function (o, n) {
        return '<li role="option" id="' + id + "-" + n + '" data-n="' + n + '" aria-selected="' + (n === open.at) + '"' +
          (o.gone ? ' class="nom-drafted" aria-disabled="true"' : o.dim ? ' class="dim"' : "") + "><b>" + esc(o.name) + "</b><small>" + esc(o.note) + "</small></li>";
      }).join("") : '<li aria-disabled="true"><small>No match</small></li>';
      if (open.at < 0) open.el.removeAttribute("aria-activedescendant");
      else {
        open.el.setAttribute("aria-activedescendant", id + "-" + open.at);
        var li = open.list.children[open.at], list = open.list;
        if (li.offsetTop + li.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = li.offsetTop + li.offsetHeight - list.clientHeight;
        else if (li.offsetTop < list.scrollTop) list.scrollTop = li.offsetTop;
      }
    }
    function show(el, query) {
      close();
      var field = fieldOf(el), typed = query.trim().toLowerCase(), items = field.items(typed, el), list = doc.createElement("ul");
      list.className = "ac-list"; list.id = el.id + "-list"; list.setAttribute("role", "listbox");
      open = { el: el, list: list, items: items, at: !items.length || items[0].gone || items.unsure ? -1 : !typed && field.start ? field.start(items, el) : 0 };
      paint();
      el.parentNode.appendChild(list);
      el.setAttribute("aria-expanded", "true");
      el.setAttribute("aria-controls", list.id);
    }
    function pick(n) {
      var o = open.items[n], el = open.el;
      if (!o || o.gone) return;
      close();
      fieldOf(el).pick(o.value, el);
    }

    doc.addEventListener("focusin", function (e) {
      if (fieldOf(e.target)) { e.target.select(); if (quiet) close(); else show(e.target, ""); } else close();
    });
    doc.addEventListener("focusout", function (e) {
      var el = e.target;
      if (!fieldOf(el)) return;
      // After this turn: a redraw also takes the focus, from a field that is then gone.
      root.setTimeout(function () {
        if (!el.isConnected || doc.activeElement === el) return;
        if (open && open.el === el) close();
        fieldOf(el).leave(el);
      }, 0);
    });
    doc.addEventListener("input", function (e) { if (fieldOf(e.target)) show(e.target, e.target.value); });
    doc.addEventListener("pointerdown", function (e) { // keep the focus in the field while its list is tapped
      if (open && open.list.contains(e.target)) e.preventDefault();
    });
    doc.addEventListener("mousedown", function (e) {
      if (open && open.list.contains(e.target)) e.preventDefault();
    });
    doc.addEventListener("click", function (e) {
      if (open && open.list.contains(e.target)) { var li = e.target.closest("[data-n]"); if (li) pick(Number(li.getAttribute("data-n"))); }
      else if (fieldOf(e.target) && !open) show(e.target, "");
    });
    doc.addEventListener("keydown", function (e) {
      var el = e.target;
      if (!fieldOf(el)) return;
      if (e.key === "Escape") { e.preventDefault(); if (open) close(); else el.blur(); return; }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!open) return show(el, "");
        var live = open.items.filter(function (o) { return !o.gone; }).length;
        if (live) { open.at = open.at < 0 && e.key === "ArrowUp" ? live - 1 : (open.at + (e.key === "ArrowDown" ? 1 : -1) + live) % live; paint(); }
        return;
      }
      if (!open || open.at < 0) return;
      var typed = el.value.trim() && el.value !== el.defaultValue;
      if (e.key === "Enter" && !e.repeat || e.key === "Tab" && !e.shiftKey && typed) { e.preventDefault(); pick(open.at); }
    });
  }

  // Closes an open (i) popup: its button is about to leave the page.
  var closeInfo = function () {};

  // Initializes the floating (i) popup. Called once after DOM ready.
  // The popup element must exist: <div id="pop" hidden></div>
  function initInfoPop(doc) {
    var pop = doc.getElementById("pop");
    if (!pop) return;
    var openBtn = null;

    function show(btn) {
      if (openBtn && openBtn !== btn) hide();
      var keys = btn.getAttribute("data-info").split("|").filter(function (k) { return TEXTS[k]; });
      if (!keys.length) return;
      openBtn = btn;
      btn.setAttribute("aria-expanded", "true");
      btn.setAttribute("aria-describedby", "pop");
      pop.innerHTML = keys.map(function (k) { return "<p><b>" + esc(TEXTS[k][0]) + "</b> " + esc(TEXTS[k][1]) + "</p>"; }).join("");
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
      if (openBtn) { openBtn.setAttribute("aria-expanded", "false"); openBtn.removeAttribute("aria-describedby"); }
      openBtn = null;
      pop.hidden = true;
    }

    closeInfo = hide;
    var wasOpen = null;

    doc.addEventListener("pointerdown", function (e) {
      var path = e.composedPath ? e.composedPath() : [e.target];
      var x = path[0];
      var ib = x && x.closest && x.closest("[data-info]");
      wasOpen = ib && openBtn === ib ? ib : null;
      if (!ib && !pop.contains(x)) hide();
    });

    doc.addEventListener("focusin", function (e) {
      var x = e.target && e.target.closest && e.target.closest("[data-info]");
      if (x) show(x);
    });

    doc.addEventListener("click", function (e) {
      var x = e.target && e.target.closest && e.target.closest("[data-info]");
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
    priceBar: priceBar,
    priceBarHtml: priceBarHtml,
    stepsHtml: stepsHtml,
    rivalsHtml: rivalsHtml,
    initInfoPop: initInfoPop,
    closeInfo: function () { closeInfo(); },
    initFields: initFields,
    focusQuietly: focusQuietly,
    TEXTS: TEXTS
  };

}(this));
