

(function (root) {
  "use strict";

  const finite = value => typeof value === "number" && Number.isFinite(value);

  const fmtNet = n => { const text = n.toFixed(1); return text === "-0.0" ? "+0.0" : (n >= 0 ? "+" : "") + text; };

  function compareTrade(giveRows, receiveRows, series) {
    const rows = series.map(key => {
      const missing = [];
      let giveSum = 0;
      let receiveSum = 0;
      giveRows.forEach(row => {
        const value = row.values ? row.values[key] : null;
        if (finite(value)) giveSum += value;
        else missing.push({row, side: "give"});
      });
      receiveRows.forEach(row => {
        const value = row.values ? row.values[key] : null;
        if (finite(value)) receiveSum += value;
        else missing.push({row, side: "receive"});
      });
      if (missing.length) return {key, give: null, receive: null, net: null, missing};
      return {key, give: giveSum, receive: receiveSum, net: receiveSum - giveSum, missing};
    });
    return {rows};
  }

  function sideTotal(rows, key) {
    const missing = rows.filter(row => !finite(row.values ? row.values[key] : null));
    if (!rows.length || missing.length) return {key, total: null, missing};
    return {key, total: rows.reduce((sum, row) => sum + row.values[key], 0), missing};
  }

  function tradeStory(rows, meta) {
    const complete = rows.filter(row => row.net !== null);
    if (!rows.length) return {kind: null};
    if (!complete.length) return {kind: "incomplete"};
    const sign = row => rowSign(row);
    const byPublisher = new Map();
    complete.forEach(row => {
      const m = meta(row.key);
      if (m.method === "vorp") return;
      if (!byPublisher.has(m.publisher)) byPublisher.set(m.publisher, {});
      byPublisher.get(m.publisher)[m.method] = {row, week: m.week};
    });
    for (const [publisher, pair] of byPublisher) {
      if (!pair.dda || !pair.scaled || pair.dda.week !== pair.scaled.week) continue;
      const a = sign(pair.dda.row);
      const b = sign(pair.scaled.row);
      if (a && b && a !== b) return {kind: "contrast", publisher, dda: pair.dda.row, scaled: pair.scaled.row};
    }

    const keysWhere = want => complete.filter(row => sign(row) === want).map(row => row.key);
    const upKeys = keysWhere(1);
    const downKeys = keysWhere(-1);
    const evenKeys = keysWhere(0);
    const up = upKeys.length;
    const down = downKeys.length;
    const even = evenKeys.length;
    const counts = {up, down, even, total: complete.length, upKeys, downKeys, evenKeys};
    if (complete.length < 2) return {kind: "single", ...counts};
    if ((up && !down && !even) || (down && !up && !even) || (even && !up && !down)) return {kind: "agree", ...counts};
    return {kind: "split", ...counts};
  }

  const SHOWN_EVEN = 0.05;
  const EVEN_FLOOR = 1;
  const EVEN_SHARE = 0.03;
  const evenBand = (give, receive) => Math.max(EVEN_FLOOR, EVEN_SHARE * ((give + receive) / 2));
  const bandSign = (net, give, receive) => (Math.abs(net) < evenBand(give, receive) ? 0 : net > 0 ? 1 : -1);
  const rowSign = row => bandSign(row.net, row.give, row.receive);
  const signOf = net => (Math.abs(net) < SHOWN_EVEN ? 0 : net > 0 ? 1 : -1);

  function waterfall(giveRows, receiveRows, key) {
    const valueOf = row => (row.values ? row.values[key] : null);
    const ordered = rows => {
      const priced = rows.map((row, i) => ({row, i, value: valueOf(row)})).filter(s => finite(s.value));
      priced.sort((a, b) => b.value - a.value || a.i - b.i);
      return {priced, missing: rows.filter(row => !finite(valueOf(row)))};
    };
    const steps = [];
    let running = 0;
    let partial = false;
    [["give", giveRows, -1], ["receive", receiveRows, 1]].forEach(([side, rows, dir]) => {
      const {priced, missing} = ordered(rows);
      priced.forEach(({row, value}) => {
        const start = running;
        running += dir * value;
        steps.push({side, row, value, delta: dir * value, start, end: running, running, partial, missing: false});
      });
      missing.forEach(row => {
        partial = true;
        steps.push({side, row, value: null, delta: null, start: running, end: running, running: null, partial, missing: true});
      });
    });
    const sums = compareTrade(giveRows, receiveRows, [key]).rows[0];
    const marks = [0].concat(...steps.map(s => [s.start, s.end]), sums.net === null ? [] : [sums.net]);
    return {key, steps, give: sums.give, receive: sums.receive, net: sums.net, complete: sums.net !== null,
      lo: Math.min(...marks), hi: Math.max(...marks)};
  }

  function waterfallScale(waterfalls) {
    const lo = Math.min(0, ...waterfalls.map(w => w.lo));
    const hi = Math.max(0, ...waterfalls.map(w => w.hi));
    return {lo, hi: hi > lo ? hi : lo + 1};
  }

  function tradeVerdict(rows, key) {
    const head = rows.find(row => row.key === key);
    if (!head) return {kind: null, key};
    const others = rows.filter(row => row.key !== key);
    const complete = others.filter(row => row.net !== null);
    const incompleteKeys = others.filter(row => row.net === null).map(row => row.key);
    const keysWhere = want => complete.filter(row => rowSign(row) === want).map(row => row.key);
    const base = {key, upKeys: keysWhere(1), downKeys: keysWhere(-1), evenKeys: keysWhere(0), incompleteKeys, others: complete.length};
    if (head.net === null) return {kind: "incomplete", net: null, missing: head.missing, againstKeys: [], agreeKeys: [], ...base};
    const s = rowSign(head);
    const kind = s > 0 ? "win" : s < 0 ? "lose" : "even";
    const againstKeys = s > 0 ? base.downKeys : s < 0 ? base.upKeys : [];
    const agreeKeys = s > 0 ? base.upKeys : s < 0 ? base.downKeys : base.evenKeys;
    return {kind, net: head.net, againstKeys, agreeKeys, missing: [],
      allAgree: complete.length > 0 && agreeKeys.length === complete.length, ...base};
  }

  const THIN_MARGIN = 0.05;
  const MIN_PERCEIVED_FOR_HIGH = 3;
  const LEVELS = ["Low", "Medium", "High"];
  const lowered = level => LEVELS[Math.max(0, LEVELS.indexOf(level) - 1)];
  const capped = (level, cap) => LEVELS[Math.min(LEVELS.indexOf(level), LEVELS.indexOf(cap))];
  function tradeHeadlines(rows, key, ctx) {
    const head = rows.find(row => row.key === key);
    const traded = head && head.net !== null ? head.give + head.receive : null;
    const thinFlag = traded !== null && (traded <= 0 || Math.abs(head.net) < THIN_MARGIN * traded);
    const margin = traded > 0 ? Math.abs(head.net) / traded : null;
    const levelFor = share => (share >= 0.75 ? "High" : share >= 0.6 ? "Medium" : "Low");

    const v = tradeVerdict(rows, key);
    const perceivedSet = new Set((ctx && ctx.perceivedKeys) || []);
    const perceivedAgree = v.agreeKeys ? v.agreeKeys.filter(k => perceivedSet.has(k)).length : 0;
    const perceivedTotal = v.others != null ? rows.filter(row => perceivedSet.has(row.key) && row.net !== null).length : 0;

    const deal = ctx && ctx.deal;
    let propose;
    if (!head || v.kind === null || v.kind === "incomplete") {
      propose = {answer: null, confidence: null, reasons: []};
    } else if (!deal || deal.kind !== "read") {

      const reasons = ["not enough data for a deal read"];
      propose = {answer: "Unclear", confidence: "Low", agree: perceivedAgree, of: perceivedTotal, margin, reasons};
    } else {
      const reasons = [];
      const vSide = deal.value.side;
      const pSide = deal.projections && deal.projections.net !== null ? deal.projections.side : null;
      const pNet = deal.projections && deal.projections.net !== null ? deal.projections.net : null;
      const pTraded = deal.projections && deal.projections.give !== null ? deal.projections.give + deal.projections.receive : null;
      const pMargin = pTraded > 0 && pNet !== null ? Math.abs(pNet) / pTraded : null;
      let answer, level;
      if (vSide === "win" && pSide === "win" && !thinFlag) {

        answer = "Yes";
        level = pMargin !== null && pMargin >= THIN_MARGIN ? "High" : pSide === "win" ? "Medium" : "Low";
        reasons.push(`DDF Value agrees (${fmtNet(pNet)})`);
      } else if (vSide === "lose" && pSide === "lose" && !thinFlag) {
        answer = "No";
        level = pMargin !== null && pMargin >= THIN_MARGIN ? "High" : pSide === "lose" ? "Medium" : "Low";
        reasons.push(`DDF Value agrees (${fmtNet(pNet)})`);
      } else {
        answer = "Unclear";
        level = "Low";
        if (thinFlag) reasons.push("the margin is under 5% of the value traded");
        if (pSide === null) reasons.push("DDF Value cannot score this trade");

        else reasons.push(`DDF Value agrees (${fmtNet(pNet)})`);
      }
      if (ctx && ctx.lowConfidence) { level = lowered(level); reasons.push("a low-confidence DDF Value is in this trade"); }

      if (answer === "Yes" || answer === "No") {
        if (perceivedAgree < MIN_PERCEIVED_FOR_HIGH - 1) level = capped(level, "Low");
        else if (perceivedAgree < MIN_PERCEIVED_FOR_HIGH) level = capped(level, "Medium");
      }

      reasons.push("how settled the inputs are");
      propose = {answer, confidence: level, agree: perceivedAgree, of: perceivedTotal, margin, reasons};
    }

    const perceivedViews = rows.filter(row => perceivedSet.has(row.key) && row.net !== null);
    let accept;
    if (!perceivedViews.length) {
      accept = {answer: null, confidence: null, reasons: []};
    } else {
      const yes = perceivedViews.filter(row => rowSign(row) <= 0).length;
      const share = yes / perceivedViews.length;
      const answer = share >= 2 / 3 ? "Likely" : share <= 1 / 3 ? "Unlikely" : "Toss-up";
      const same = answer === "Likely" ? yes : answer === "Unlikely" ? perceivedViews.length - yes : Math.max(yes, perceivedViews.length - yes);
      const agreement = same / perceivedViews.length;
      let level = levelFor(agreement);
      const reasons = ["how fair it looks to the other manager"];
      if (perceivedViews.length < 3) level = capped(level, "Medium");
      if (thinFlag) { level = "Low"; reasons.push("the margin is under 5% of the value traded"); }
      accept = {answer, confidence: level, yes, of: perceivedViews.length, reasons};
    }
    return {propose, accept};
  }

  function pickExample(rows, keys, key, pool = 12) {
    const all = keys.includes(key) ? keys : keys.concat(key);
    const top = rows.filter(row => row.values && all.every(k => finite(row.values[k])))
      .sort((a, b) => b.values[key] - a.values[key] || String(a.player_key).localeCompare(String(b.player_key)))
      .slice(0, pool);
    if (top.length < 4) return null;
    let best = null;
    for (let a = 0; a < top.length; a++) for (let b = a + 1; b < top.length; b++) {
      for (let c = 0; c < top.length; c++) for (let d = c + 1; d < top.length; d++) {
        if (c === a || c === b || d === a || d === b) continue;
        const give = [top[a], top[b]];
        const receive = [top[c], top[d]];
        const v = tradeVerdict(compareTrade(give, receive, all).rows, key);
        if (v.kind !== "win" || v.net < 1) continue;
        const score = [v.againstKeys.length, -v.net];
        if (!best || score[0] > best.score[0] || (score[0] === best.score[0] && score[1] > best.score[1])) best = {give, receive, score};
      }
    }
    return best ? {give: best.give, receive: best.receive} : {give: [top[1], top[3]], receive: [top[0], top[2]]};
  }

  const DEAL_KEYS = {value: "ddf_value", market: "ddf_value_perceived", projections: "ddf_value_projections"};
  const MIN_DEAL_PERCEIVED = 3;
  const DEAL_SIDES = ["win", "even", "lose"];
  const DEAL_READS = {
    "win|win": {title: "Win, but a hard sell", action: "Propose, expect pushback",
      text: "DDF Value says you come out ahead and Market Consensus agrees, so the other manager will likely see a loss."},
    "win|even": {title: "Value win at a fair price to them", action: "Propose it",
      text: "DDF Value says you come out ahead and Market Consensus calls it fair, so the other manager has little reason to refuse."},

    "win|lose": {title: "DDF Value likes it. They may not.", action: "",
      text: "DDF Value says you come out ahead while Market Consensus says you lose, so the other manager will likely see it as their win."},
    "even|win": {title: "Even on value, a hard sell", action: "Counter for more",
      text: "DDF Value calls it even but Market Consensus says you win, so the other manager will likely see a loss."},
    "even|even": {title: "A fair trade", action: "Your call",
      text: "DDF Value and Market Consensus both call it even."},
    "even|lose": {title: "Even on value, an easy sell", action: "Fine to propose",
      text: "DDF Value calls it even while Market Consensus says you lose, so the other manager will likely see a win for them."},
    "lose|win": {title: "Trap", action: "Pass",
      text: "Market Consensus says you win but DDF Value says you lose: it looks good to them, not on value."},
    "lose|even": {title: "An overpay", action: "Pass or counter",
      text: "DDF Value says you lose and Market Consensus calls it fair."},
    "lose|lose": {title: "A loss on both", action: "Pass",
      text: "DDF Value and Market Consensus both say you lose."}
  };
  const sideOf = (net, give, receive) => {
    const threshold = evenBand(give, receive);
    return {side: net >= threshold ? "win" : net <= -threshold ? "lose" : "even", threshold};
  };

  const DEAL_SPLIT_ACCEPT = {win: "Unlikely", even: "Likely", lose: "Likely"};
  const acceptAnswer = (yes, of) => (yes / of >= 2 / 3 ? "Likely" : yes / of <= 1 / 3 ? "Unlikely" : "Toss-up");
  const SPLIT_READS = {
    win: {title: "Value win, but Market Consensus is split", action: "Propose it"},
    even: {title: "Even on value, and Market Consensus is split", action: "Your call"},
    lose: {title: "A loss on value, and Market Consensus is split", action: "Pass or counter"}
  };
  const fmtSigned = n => (Math.abs(n) < 0.05 ? "0.0" : (n < 0 ? "−" : "+") + Math.abs(n).toFixed(1));
  function splitRead(vSide, perceivedViews) {
    const said = {win: "DDF Value says you come out ahead", even: "DDF Value calls it even", lose: "DDF Value says you lose"}[vSide];
    return {...SPLIT_READS[vSide],
      text: `${said}, but Market Consensus is unsettled, so acceptance is uncertain.`};
  }

  const marketGapWord = net => (net > 0 ? "ahead" : net < 0 ? "behind" : "even");
  const marketGapText = net => (net === 0 ? "Market Consensus calls it even."
    : net > 0 ? `Market Consensus has you ${Math.abs(net).toFixed(1)} points ahead.`
      : `Market Consensus has you ${Math.abs(net).toFixed(1)} points behind, so the other manager will likely see it as their win.`);

  const PRODUCTION_SAYS = {win: "you come out ahead", even: "it is even", lose: "you lose"};
  function productionCheck(p, v) {
    if (p === v) return p === "win" ? "Projected production backs the value: DDF Value (projections) also says you come out ahead."
      : p === "lose" ? "Projected production backs the value: DDF Value (projections) also says you lose." : "Projected production backs the value: DDF Value (projections) also calls it even.";
    return `Projected production does not back the value: DDF Value says ${PRODUCTION_SAYS[v]}, but DDF Value (projections) says ${PRODUCTION_SAYS[p]}.`;
  }

  function dealRead(giveRows, receiveRows, perceivedKeys) {
    const vp = compareTrade(giveRows, receiveRows, [DEAL_KEYS.value, DEAL_KEYS.projections]).rows;
    const [v, p] = vp;
    const net = row => (row.net === null ? {net: null, give: null, receive: null, side: null, threshold: null, missing: row.missing}
      : {net: row.net, give: row.give, receive: row.receive, ...sideOf(row.net, row.give, row.receive), missing: []});

    const perceivedRows = perceivedKeys && perceivedKeys.length ? compareTrade(giveRows, receiveRows, perceivedKeys).rows : [];
    const completePerceived = perceivedRows.filter(row => row.net !== null);
    let market;
    if (completePerceived.length < MIN_DEAL_PERCEIVED) {
      market = {net: null, give: null, receive: null, side: null, threshold: null, missing: [],
        perceivedCount: completePerceived.length, minPerceived: MIN_DEAL_PERCEIVED, tooFew: true};
    } else {
      const avgNet = completePerceived.reduce((s, r) => s + r.net, 0) / completePerceived.length;
      const avgGive = completePerceived.reduce((s, r) => s + r.give, 0) / completePerceived.length;
      const avgRec = completePerceived.reduce((s, r) => s + r.receive, 0) / completePerceived.length;
      market = {net: avgNet, give: avgGive, receive: avgRec, ...sideOf(avgNet, avgGive, avgRec), missing: [],
        perceivedCount: completePerceived.length};

      const nets = completePerceived.map(row => row.net);
      const yes = completePerceived.filter(row => rowSign(row) <= 0).length;
      market.perceived = {yes, of: completePerceived.length, accept: acceptAnswer(yes, completePerceived.length),
        min: Math.min(...nets), max: Math.max(...nets)};
      market.split = market.perceived.accept !== DEAL_SPLIT_ACCEPT[market.side];
    }
    const out = {value: net(v), market, projections: net(p)};
    if (out.value.net === null) {
      return {kind: "incomplete", ...out, text: "No deal read yet: DDF Value has no value for at least one player in the trade."};
    }
    if (market.tooFew) {
      return {kind: "incomplete", ...out, text: `Market Consensus is not available for this trade.`};
    }
    const cellKey = `${out.value.side}|${out.market.side}`;
    const cell = market.split ? splitRead(out.value.side, market.perceived) : DEAL_READS[cellKey];

    const text = !market.split && cellKey === "win|lose" ? marketGapText(market.net) : cell.text;
    return {kind: "read", ...out, cell: cellKey, title: cell.title, action: cell.action, text,
      production: out.projections.net === null ? null : productionCheck(out.projections.side, out.value.side)};
  }

  const EXAMPLE_POOL = 36;
  const EXAMPLE_COUNT = 3;
  const SHAPES_BY_SIZE = [[2, [[1, 1]]], [3, [[1, 2], [2, 1]]], [4, [[2, 2]]]];
  function subsets(n, size) {
    const out = [];
    for (let a = 0; a < n; a++) {
      if (size === 1) out.push([a]);
      else for (let b = a + 1; b < n; b++) out.push([a, b]);
    }
    return out;
  }

  function rankExamples(rows, perceivedKeys, slots, select, pool = EXAMPLE_POOL) {
    const need = [DEAL_KEYS.value, DEAL_KEYS.projections].concat(perceivedKeys || []);
    if (!perceivedKeys || perceivedKeys.length < MIN_DEAL_PERCEIVED) return [];
    const top = rows.filter(row => row.values && need.every(k => finite(row.values[k])))
      .sort((a, b) => b.values[DEAL_KEYS.value] - a.values[DEAL_KEYS.value] || String(a.player_key).localeCompare(String(b.player_key)))
      .slice(0, pool);
    const ddf = top.map(row => row.values[DEAL_KEYS.value]);
    const lists = slots.map(() => []);
    const tie = c => c.give.concat(c.receive).map(row => String(row.player_key)).join(",");
    for (const [size, shapes] of SHAPES_BY_SIZE) {
      for (const [g, r] of shapes) {
        const gives = subsets(top.length, g);
        const gets = subsets(top.length, r);
        for (const gi of gives) for (const ri of gets) {
          if (ri.some(i => gi.includes(i))) continue;

          const vNet = ri.reduce((s, i) => s + ddf[i], 0) - gi.reduce((s, i) => s + ddf[i], 0);
          if (Math.abs(vNet) < 1) continue;
          const give = gi.map(i => top[i]);
          const receive = ri.map(i => top[i]);
          const deal = dealRead(give, receive, perceivedKeys);
          if (deal.kind !== "read") continue;
          slots.forEach((slot, i) => {
            const score = slot.test(deal);
            if (score !== null && score !== undefined) lists[i].push({give, receive, deal, size, score, slot: i});
          });
        }
      }
      lists.forEach(list => list.sort((a, b) => a.size - b.size || b.score - a.score || tie(a).localeCompare(tie(b))));
      const picks = select(lists);
      if (picks) return picks;
    }
    return select(lists, true) || [];
  }
  const keysOf = c => c.give.concat(c.receive).map(row => row.player_key);
  const disjoint = (c, used) => keysOf(c).every(k => !used.has(k));

  const isMarketMiss = deal => Boolean(deal && deal.kind === "read" && deal.cell === "win|lose" && !deal.market.split);
  function pickMarketMisses(rows, perceivedKeys, count = EXAMPLE_COUNT, pool = EXAMPLE_POOL) {
    const slots = [{test: deal => (isMarketMiss(deal) ? deal.value.net : null)}];
    const select = (lists, last) => {
      const used = new Set();
      const picks = [];
      for (const c of lists[0]) {
        if (picks.length >= count) break;
        if (!disjoint(c, used)) continue;
        keysOf(c).forEach(k => used.add(k));
        picks.push({give: c.give, receive: c.receive, deal: c.deal});
      }
      return picks.length >= count || last ? picks : null;
    };
    return rankExamples(rows, perceivedKeys, slots, select, pool);
  }

  const api = {compareTrade, sideTotal, tradeStory, waterfall, waterfallScale, tradeVerdict, tradeHeadlines, THIN_MARGIN, pickExample,
    SHOWN_EVEN, signOf, sideOf, EVEN_FLOOR, EVEN_SHARE, evenBand, bandSign, rowSign,
    pickMarketMisses, isMarketMiss, EXAMPLE_COUNT, EXAMPLE_POOL,
    dealRead, DEAL_READS, DEAL_SIDES, DEAL_KEYS, MIN_DEAL_PERCEIVED, DEAL_SPLIT_ACCEPT, SPLIT_READS,
    marketGapWord, marketGapText};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.TradeValueTrade = api;
})(typeof window !== "undefined" ? window : globalThis);
