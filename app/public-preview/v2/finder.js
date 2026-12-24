

(function (root) {
  "use strict";

  const OUR_KEY = "ddf_value";
  const PERCEIVED_KEYS = ["perceived"];
  const MIN_PERCEIVED = 1;
  const SEARCH_MIN_PERCEIVED = 1;
  const MAX_SIZE_CHOICES = [1, 2, 3, 4];
  const MAX_SUBSETS = 6000;
  const EXTRA_PLAYER_WEIGHT = 0.1;
  const LIMIT = 10;
  const finite = value => typeof value === "number" && Number.isFinite(value);

  const TRADE = typeof module !== "undefined" && module.exports
    ? (() => { try { return require("./trade.js"); } catch (e) { return null; } })() : root.TradeValueTrade;
  const SHOWN_EVEN = (TRADE && finite(TRADE.SHOWN_EVEN) && TRADE.SHOWN_EVEN) || 0.05;
  const EVEN_FLOOR = (TRADE && finite(TRADE.EVEN_FLOOR) && TRADE.EVEN_FLOOR) || 1;
  const EVEN_SHARE = (TRADE && finite(TRADE.EVEN_SHARE) && TRADE.EVEN_SHARE) || 0.03;
  const evenBand = (give, get) => Math.max(EVEN_FLOOR, EVEN_SHARE * ((give + get) / 2));
  const pointsPastEven = (net, give, get) => (Math.abs(net) < evenBand(give, get) ? 0 : net);

  function subsets(count, maxSize) {
    const out = [];
    const walk = (start, picked) => {
      if (picked.length) out.push(picked.slice());
      if (picked.length === maxSize) return;
      for (let i = start; i < count; i++) { picked.push(i); walk(i + 1, picked); picked.pop(); }
    };
    walk(0, []);
    return out;
  }
  const choose = (n, k) => { let r = 1; for (let i = 1; i <= k; i++) r = r * (n - k + i) / i; return Math.round(r); };
  const subsetCount = (n, maxSize) => { let total = 0; for (let k = 1; k <= Math.min(n, maxSize); k++) total += choose(n, k); return total; };

  function pool(rows, ourKey, maxSize) {
    const priced = rows.filter(row => row.values && finite(row.values[ourKey]))
      .sort((a, b) => b.values[ourKey] - a.values[ourKey] || String(a.player_key).localeCompare(String(b.player_key)));
    let n = priced.length;
    while (n > maxSize && subsetCount(n, maxSize) > MAX_SUBSETS) n -= 1;
    return {rows: priced.slice(0, n), unpriced: rows.length - priced.length, searched: n, of: priced.length};
  }

  function sumsOf(rows, keys) {
    return keys.map(key => {
      let total = 0;
      for (const row of rows) { const v = row.values && row.values[key]; if (!finite(v)) return null; total += v; }
      return total;
    });
  }

  function judgeSums(give, get, perceivedKeys, minPerceived) {
    const edge = give[0] === null || get[0] === null ? null : get[0] - give[0];
    let priced = 0;
    let ok = 0;
    const perceivedViews = [];
    for (let c = 0; c < perceivedKeys.length; c++) {
      const g = give[c + 1];
      const r = get[c + 1];
      if (g === null || r === null) { perceivedViews.push({key: perceivedKeys[c], net: null, rivalOk: null}); continue; }
      const net = r - g;
      const rivalOk = pointsPastEven(net, g, r) <= 0;
      priced += 1;
      if (rivalOk) ok += 1;
      perceivedViews.push({key: perceivedKeys[c], net, rivalOk});
    }
    return {edge, perceived: perceivedViews, pricedPerceived: priced, rivalOkCount: ok,
      passes: {edge: edge !== null && pointsPastEven(edge, give[0], get[0]) > 0, perceived: priced >= minPerceived && ok >= minPerceived}};
  }

  function judgeLineup(giveRows, getRows, sanity) {
    if (!sanity) return {issues: null, passes: true};
    const issues = {mine: lineupIssues(sanity.mineCounts, giveRows, getRows, sanity.shape),
      theirs: lineupIssues(sanity.theirCounts, getRows, giveRows, sanity.shape)};
    return {issues, passes: !((sanity.keepMine && issues.mine.length) || (sanity.keepTheirs && issues.theirs.length))};
  }
  const GUARDRAIL_POSITIONS = ["QB", "RB", "WR", "TE"];
  const activeGuardrails = g => Boolean(g && ((Array.isArray(g.protectedPositions) && g.protectedPositions.length)
    || GUARDRAIL_POSITIONS.some(pos => g.minBackups && g.minBackups[pos] > 0)
    || g.minDdfEdge > 0 || typeof g.minUserLineupGain === "number" || typeof g.minTheirLineupGain === "number"));

  function benchBackups(rows, shape, valueKey) {
    const bench = pickStarters(rows, shape, valueKey).bench;
    return Object.fromEntries(GUARDRAIL_POSITIONS.map(pos => [pos, bench.filter(row => row.pos === pos).length]));
  }

  function judgeGuardrails(giveRows, getRows, guardrails) {
    if (!guardrails || !guardrails.shape) return true;
    const protectedPositions = Array.isArray(guardrails.protectedPositions) ? guardrails.protectedPositions : [];
    const userMinimum = guardrails.minUserLineupGain;
    const theirMinimum = guardrails.minTheirLineupGain;
    const minimumBackups = guardrails.minBackups || {};
    if (!protectedPositions.length && userMinimum == null && theirMinimum == null
      && !GUARDRAIL_POSITIONS.some(pos => minimumBackups[pos] > 0)) return true;
    const valueKey = guardrails.ourKey || OUR_KEY;
    const after = rosterAfter(guardrails.mine, giveRows, getRows);
    if (GUARDRAIL_POSITIONS.some(pos => minimumBackups[pos] > 0)) {
      const counts = benchBackups(after, guardrails.shape, valueKey);
      if (GUARDRAIL_POSITIONS.some(pos => counts[pos] < (minimumBackups[pos] || 0))) return false;
    }
    if (protectedPositions.length) {
      const beforePicked = pickStarters(guardrails.mine, guardrails.shape, valueKey);
      const afterPicked = pickStarters(after, guardrails.shape, valueKey);
      for (const pos of protectedPositions) {
        if (!GUARDRAIL_POSITIONS.includes(pos)) continue;
        const valueAt = picked => picked.starters.filter(r => r.pos === pos).reduce((sum, r) => sum + r.values[valueKey], 0);
        if (valueAt(afterPicked) < valueAt(beforePicked) - 0.05) return false;
      }
    }
    if (typeof userMinimum === "number" && Number.isFinite(userMinimum)) {
      if (!(rosterImpact(guardrails.mine, giveRows, getRows, guardrails.shape, valueKey).starterDelta > userMinimum)) return false;
    }
    if (typeof theirMinimum === "number" && Number.isFinite(theirMinimum)) {
      const perceivedViews = guardrails.perceivedKeys || PERCEIVED_KEYS;
      const theirImpact = rosterImpact(withPerceived(guardrails.theirs, perceivedViews), withPerceived(getRows, perceivedViews),
        withPerceived(giveRows, perceivedViews), guardrails.shape, PERCEIVED_KEY);
      if (!(theirImpact.starterDelta > theirMinimum)) return false;
    }
    return true;
  }
  function rosterAfter(roster, leaving, arriving) {
    const gone = new Set(leaving.map(r => String(r.player_key)));
    return roster.filter(r => !gone.has(String(r.player_key))).concat(arriving);
  }
  const scoreOf = (edge, players) => edge * (1 - EXTRA_PLAYER_WEIGHT * (players - 2));

  function evaluateCombo(giveRows, receiveRows, ctx) {
    const keys = [ctx.ourKey].concat(ctx.perceivedKeys);
    const judged = judgeSums(sumsOf(giveRows, keys), sumsOf(receiveRows, keys), ctx.perceivedKeys, ctx.minPerceived);
    const lineup = judgeLineup(giveRows, receiveRows, ctx.sanity);
    const edge = judged.edge;
    return {edge, perceived: judged.perceived, pricedPerceived: judged.pricedPerceived, rivalOkCount: judged.rivalOkCount, issues: lineup.issues,
      score: edge === null ? null : scoreOf(edge, giveRows.length + receiveRows.length),
      passes: {edge: judged.passes.edge && (!(ctx.guardrails && ctx.guardrails.minDdfEdge > 0) || edge > ctx.guardrails.minDdfEdge),
        perceived: judged.passes.perceived, lineup: lineup.passes,
        ...(ctx.guardrails ? {guardrails: judgeGuardrails(giveRows, receiveRows, ctx.guardrails)} : {})}};
  }

  function findTrades(mine, theirs, opts) {
    const o = opts || {};
    const ourKey = o.ourKey || OUR_KEY;
    const maxSize = Math.max(1, o.maxSize || 2);
    const perceivedKeys = (o.perceivedKeys || PERCEIVED_KEYS).slice();
    const minPerceived = o.minPerceived || Math.min(SEARCH_MIN_PERCEIVED, perceivedKeys.length);
    const limit = o.limit || LIMIT;
    const guardrails = activeGuardrails(o.guardrails) ? o.guardrails : null;

    const sanity = o.sanity ? {...o.sanity, mineCounts: countByPos(o.sanity.mine || []), theirCounts: countByPos(o.sanity.theirs || [])} : null;
    let sanityDropped = 0;
    let guardrailDropped = 0;
    const mineP = pool(mine, ourKey, maxSize);
    const theirsP = pool(theirs, ourKey, maxSize);
    const keys = [ourKey].concat(perceivedKeys);
    const describe = (rows, combo) => ({combo, sums: sumsOf(combo.map(i => rows[i]), keys)});
    const mineSubs = subsets(mineP.rows.length, maxSize).map(c => describe(mineP.rows, c));
    const theirSubs = subsets(theirsP.rows.length, maxSize).map(c => describe(theirsP.rows, c))
      .sort((a, b) => a.sums[0] - b.sums[0]);
    const balanceMine = (o.sanity && o.sanity.mine) || mine;
    const balanceTheirs = (o.sanity && o.sanity.theirs) || theirs;
    const balanceShape = o.sanity ? o.sanity.shape : null;
    const found = [];
    const seen = new Map();
    for (const give of mineSubs) {

      let lo = 0; let hi = theirSubs.length;
      while (lo < hi) {
        const mid = (lo + hi) >> 1;
        const mid0 = theirSubs[mid].sums[0];
        if (pointsPastEven(mid0 - give.sums[0], give.sums[0], mid0) > 0) hi = mid; else lo = mid + 1;
      }
      for (let t = lo; t < theirSubs.length; t++) {
        const get = theirSubs[t];
        const judged = judgeSums(give.sums, get.sums, perceivedKeys, minPerceived);
        if (!judged.passes.edge || !judged.passes.perceived) continue;
        let giveRows = give.combo.map(i => mineP.rows[i]);
        let getRows = get.combo.map(i => theirsP.rows[i]);
        let verdict = judged;
        let addedThrowIns = [];
        let unbalanced = false;

        if (giveRows.length !== getRows.length) {
          let work = {give: giveRows, receive: getRows};
          const added = [];
          while (work.give.length !== work.receive.length) {
            const step = balanceCounts(work, balanceMine, balanceTheirs, balanceShape, ourKey, keys);
            if (!step.balanced) break;
            added.push({side: step.give.length > work.give.length ? "give" : "receive", row: step.throwInPlayer});
            work = {give: step.give, receive: step.receive};
          }
          if (work.give.length === work.receive.length) {
            giveRows = work.give;
            getRows = work.receive;
            addedThrowIns = added;
            verdict = judgeSums(sumsOf(giveRows, keys), sumsOf(getRows, keys), perceivedKeys, minPerceived);
            if (!verdict.passes.edge || !verdict.passes.perceived) continue;
          } else unbalanced = true;
        }
        const lineup = judgeLineup(giveRows, getRows, sanity);
        if (!lineup.passes) { sanityDropped += 1; continue; }
        if (guardrails && ((guardrails.minDdfEdge > 0 && !(verdict.edge > guardrails.minDdfEdge))
          || !judgeGuardrails(giveRows, getRows, guardrails))) { guardrailDropped += 1; continue; }
        const entry = {give: giveRows, receive: getRows, edge: verdict.edge, perceived: verdict.perceived, issues: lineup.issues,
          pricedPerceived: verdict.pricedPerceived, rivalOkCount: verdict.rivalOkCount, score: scoreOf(verdict.edge, giveRows.length + getRows.length),
          ...(addedThrowIns.length ? {addedThrowIns} : {}), ...(unbalanced ? {unbalanced: true} : {})};

        const id = idOf(entry);
        if (seen.has(id)) {
          const at = seen.get(id);
          if (entry.addedThrowIns && !found[at].addedThrowIns) found[at] = entry;
          continue;
        }
        seen.set(id, found.length);
        found.push(entry);
      }
    }
    found.sort((a, b) => b.score - a.score || b.edge - a.edge
      || (a.give.length + a.receive.length) - (b.give.length + b.receive.length)
      || idOf(a).localeCompare(idOf(b)));
    const collapsed = collapseThrowIns(found, perceivedKeys, ourKey);
    return {trades: collapsed.slice(0, limit), total: collapsed.length, foldedThrowIns: found.length - collapsed.length, sanityDropped,
      ...(guardrails ? {guardrailDropped} : {}), ourKey, perceivedKeys, minPerceived, maxSize,
      mine: mineP, theirs: theirsP, ctx: {ourKey, perceivedKeys, minPerceived, sanity, ...(guardrails ? {guardrails} : {})}};
  }
  const idOf = trade => `${trade.give.map(r => r.player_key)}|${trade.receive.map(r => r.player_key)}`;

  function viabilityLabel(fit, mineRoster, theirRoster, give, recv, shape, ourKey, perceivedKeys) {
    if (!fit || !shape) return null;
    const mk = PERCEIVED_KEY;

    const goneM = new Set(give.map(r => String(r.player_key)));
    const goneT = new Set(recv.map(r => String(r.player_key)));
    const mineAfter = mineRoster.filter(r => !goneM.has(String(r.player_key))).concat(recv);
    const theirAfter = theirRoster.filter(r => !goneT.has(String(r.player_key))).concat(give);

    if (!mineAfter.some(r => r.pos === "QB") || !theirAfter.some(r => r.pos === "QB")) return null;

    const myPicked = pickStarters(mineAfter, shape, ourKey);
    const theirPicked = pickStarters(theirAfter, shape, mk);
    const myEmpty = Object.values(myPicked.empty).reduce((a, b) => a + b, 0);
    const theirEmpty = Object.values(theirPicked.empty).reduce((a, b) => a + b, 0);
    if (myEmpty > 0 || theirEmpty > 0) return null;

    const ddfEdge = recv.reduce((s, r) => s + (r.values && finite(r.values[ourKey]) ? r.values[ourKey] : 0), 0)
      - give.reduce((s, r) => s + (r.values && finite(r.values[ourKey]) ? r.values[ourKey] : 0), 0);
    if (ddfEdge < 0) return null;

    const theirMarketNet = give.reduce((s, r) => s + (r.values && finite(r.values[mk]) ? r.values[mk] : 0), 0)
      - recv.reduce((s, r) => s + (r.values && finite(r.values[mk]) ? r.values[mk] : 0), 0);

    const theirLineupBefore = pickStarters(theirRoster, shape, mk).starters.reduce((s, r) => s + (r.values && finite(r.values[mk]) ? r.values[mk] : 0), 0);
    const theirLineupAfter = theirPicked.starters.reduce((s, r) => s + (r.values && finite(r.values[mk]) ? r.values[mk] : 0), 0);
    const theirLineupDelta = theirLineupAfter - theirLineupBefore;

    const tradedPos = new Set(recv.map(r => r.pos));
    const posGetsStronger = [...tradedPos].some(pos => {
      const before = pickStarters(theirRoster, shape, mk).starters.filter(r => r.pos === pos).reduce((s, r) => s + (r.values[mk] || 0), 0);
      const after = theirPicked.starters.filter(r => r.pos === pos).reduce((s, r) => s + (r.values[mk] || 0), 0);
      return after > before + 0.05;
    });
    if (posGetsStronger && theirLineupDelta > 0.5) return "High";
    if (theirLineupDelta > 0.5 || theirMarketNet > 1) return "Med-High";
    return "Medium";
  }

  function balanceCounts(trade, mineRoster, theirRoster, shape, ourKey, requireKeys) {
    const giveCount = trade.give.length;
    const recvCount = trade.receive.length;
    if (giveCount === recvCount) return {...trade, balanced: true, throwInPlayer: null};

    const moreOnMySide = recvCount > giveCount;
    const roster = moreOnMySide ? mineRoster : theirRoster;
    const key = moreOnMySide || !roster.some(r => r.values && finite(r.values[PERCEIVED_KEY])) ? ourKey : PERCEIVED_KEY;

    const involved = new Set(trade.give.concat(trade.receive).map(r => String(r.player_key)));

    const priced = r => r.values && finite(r.values[key]) && (requireKeys || []).every(k => finite(r.values[k]));

    const starterKeys = shape ? new Set(pickStarters(roster, shape, key).starters.map(r => String(r.player_key))) : new Set();
    const eligible = roster.filter(r => !involved.has(String(r.player_key)) && !starterKeys.has(String(r.player_key)) && priced(r));
    if (!eligible.length) return {...trade, balanced: false, throwInPlayer: null, noBench: true};
    eligible.sort((a, b) => a.values[key] - b.values[key] || String(a.player_key).localeCompare(String(b.player_key)));
    const cheapest = eligible[0];

    if (moreOnMySide) {
      return {...trade, give: trade.give.concat([cheapest]), throwInPlayer: cheapest, balanced: true};
    }
    return {...trade, receive: trade.receive.concat([cheapest]), throwInPlayer: cheapest, balanced: true};
  }

  const isZeroValue = (row, keys) => keys.every(k => finite(row.values && row.values[k]) && Math.abs(row.values[k]) < 0.05);

  function collapseThrowIns(trades, perceivedKeys, ourKey) {
    const keys = [ourKey].concat(perceivedKeys);
    const canon = list => list.filter(r => !isZeroValue(r, keys)).map(r => String(r.player_key)).sort().join(",");
    const classes = new Map();
    trades.forEach(t => {
      const id = `${canon(t.give)}|${canon(t.receive)}`;
      if (!classes.has(id)) classes.set(id, []);
      classes.get(id).push(t);
    });
    const size = t => t.give.length + t.receive.length;
    const kept = new Map();
    classes.forEach(members => {
      let rep = members[0];
      for (const m of members) if (size(m) < size(rep)) rep = m;
      const extra = side => {
        const have = new Set(rep[side].map(r => String(r.player_key)));
        const out = new Map();
        members.forEach(m => m[side].forEach(r => { const k = String(r.player_key); if (!have.has(k) && isZeroValue(r, keys)) out.set(k, r); }));
        return [...out.values()];
      };
      const throwIns = {give: extra("give"), receive: extra("receive")};
      kept.set(rep, throwIns.give.length || throwIns.receive.length ? throwIns : null);
    });
    return trades.filter(t => kept.has(t)).map(t => (kept.get(t) ? {...t, throwIns: kept.get(t)} : t));
  }

  function coreOf(rows, ourKey) {
    const sorted = rows.slice().sort((a, b) => b.values[ourKey] - a.values[ourKey] || String(a.player_key).localeCompare(String(b.player_key)));
    return sorted[0];
  }
  const HEAVY_SHARE = 0.5;
  const byValueDesc = ourKey => (a, b) => b.values[ourKey] - a.values[ourKey] || String(a.player_key).localeCompare(String(b.player_key));

  function groupTrades(trades, opts) {
    const ourKey = (opts && opts.ourKey) || OUR_KEY;
    const order = byValueDesc(ourKey);
    const map = new Map();
    trades.forEach(t => {
      const core = coreOf(t.receive, ourKey);
      const heavy = t.receive.filter(r => r === core || r.values[ourKey] >= HEAVY_SHARE * core.values[ourKey]).sort(order);
      const key = heavy.map(r => String(r.player_key)).join(",");
      if (!map.has(key)) map.set(key, {key, core, heavy, trades: []});
      map.get(key).trades.push(t);
    });
    const groups = [...map.values()].map(g => {
      const pick = (list, skip) => {
        const seen = new Map();
        list.forEach(r => { if (!skip.has(String(r.player_key))) seen.set(String(r.player_key), r); });
        return [...seen.values()].sort(order);
      };
      const heavyKeys = new Set(g.heavy.map(r => String(r.player_key)));
      const best = g.trades.slice().sort((a, b) => b.score - a.score || b.edge - a.edge || idOf(a).localeCompare(idOf(b)))[0];
      return {...g, best, bestEdge: best.edge,
        giveCandidates: pick([].concat(...g.trades.map(t => t.give)), new Set()),
        receiveSide: pick([].concat(...g.trades.map(t => t.receive)), heavyKeys)};
    });
    groups.sort((a, b) => b.bestEdge - a.bestEdge || b.best.score - a.best.score || a.key.localeCompare(b.key));
    return groups;
  }

  const FLEX_POS = ["RB", "WR", "TE"];
  const SUPERFLEX_POS = ["QB", "RB", "WR", "TE"];
  const SLOTS = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX"];
  const PERCEIVED_KEY = "perceived";

  function pickStarters(rows, shape, valueKey) {
    const hasValue = r => Boolean(r.values) && finite(r.values[valueKey]);
    const valued = rows.filter(hasValue).sort(byValueDesc(valueKey));
    const unvalued = rows.filter(r => !hasValue(r));
    const taken = new Set();
    const slots = {};
    const empty = {};
    const fill = (slot, allowed) => {
      const want = (shape && shape[slot]) || 0;
      const got = [];
      for (const r of valued) {
        if (got.length >= want) break;
        if (!taken.has(r) && allowed.includes(r.pos)) { got.push(r); taken.add(r); }
      }
      slots[slot] = got;
      if (got.length < want) empty[slot] = want - got.length;
    };
    ["QB", "RB", "WR", "TE"].forEach(pos => fill(pos, [pos]));
    fill("FLEX", FLEX_POS);
    fill("SUPERFLEX", SUPERFLEX_POS);
    return {starters: SLOTS.flatMap(slot => slots[slot]), bench: valued.filter(r => !taken.has(r)), unvalued, slots, empty};
  }
  const countWord = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const sumOf = (rows, key) => rows.reduce((total, r) => total + r.values[key], 0);

  function lineupValue(rows, shape, valueKey) {
    const picked = pickStarters(rows, shape, valueKey);
    const counts = {QB: 0, RB: 0, WR: 0, TE: 0};
    picked.starters.forEach(r => { counts[r.pos] += 1; });
    const starterValue = sumOf(picked.starters, valueKey);
    const benchValue = sumOf(picked.bench, valueKey);
    return {...picked, starterValue, benchValue, total: starterValue + benchValue, counts, size: rows.length};
  }

  function withPerceived(rows, perceivedKeys) {
    return rows.map(r => {
      if (r.values && finite(r.values[PERCEIVED_KEY])) return r;
      const vals = perceivedKeys.map(k => (r.values ? r.values[k] : undefined));
      const complete = perceivedKeys.length > 0 && vals.every(finite);
      return {...r, values: {...r.values, [PERCEIVED_KEY]: complete ? vals.reduce((a, b) => a + b, 0) / vals.length : null}};
    });
  }

  function rosterImpact(roster, leaving, arriving, shape, valueKey) {
    const gone = new Set(leaving.map(r => String(r.player_key)));
    const after = roster.filter(r => !gone.has(String(r.player_key))).concat(arriving);
    const before = lineupValue(roster, shape, valueKey);
    const next = lineupValue(after, shape, valueKey);
    return {before, after: next, starterDelta: next.starterValue - before.starterValue, benchDelta: next.benchValue - before.benchValue,
      totalDelta: next.total - before.total, spotsOpened: before.size - next.size};
  }

  function needLine(impact) {
    const parts = [];
    ["QB", "RB", "WR", "TE"].forEach(pos => {
      const b = impact.before.counts[pos];
      const a = impact.after.counts[pos];
      if (a !== b) parts.push(`${pos}: ${countWord(b, "starter")} → ${a}`);
    });
    Object.keys(impact.after.empty).forEach(slot => {
      if (impact.after.empty[slot] > (impact.before.empty[slot] || 0)) parts.push(`${slot} slot left empty`);
    });
    if (impact.spotsOpened > 0) parts.push(`opens ${countWord(impact.spotsOpened, "roster spot")} (fill from waivers)`);
    return parts.length ? parts.join("; ") : "Starters by position unchanged";
  }

  function startersAtGivenPositions(impact, leaving) {
    const names = (l, pos) => l.starters.filter(r => r.pos === pos).map(r => r.name);
    return ["QB", "RB", "WR", "TE"].filter(pos => leaving.some(r => r.pos === pos))
      .map(pos => ({pos, before: names(impact.before, pos), after: names(impact.after, pos)}));
  }
  const givenPositionsLine = entries => entries.map(e => `${e.pos} ${e.before.join(", ") || "none"} → ${e.after.join(", ") || "none"}`).join("; ");

  const viableGroups = (groups, labelOf) => groups.filter(g => Boolean(labelOf(g)));

  const SUMMARY_ROWS = ["starters", "bench", "unplaced", "total", "QB", "RB", "WR", "TE"];

  function summaryCell(players, valueOf) {
    let sum = 0;
    let priced = 0;
    const missing = [];
    players.forEach(row => {
      const v = valueOf(row);
      if (finite(v)) { sum += v; priced += 1; } else missing.push(row.name);
    });
    return {value: priced || !players.length ? sum : null, priced, count: players.length, missing: missing.filter(Boolean), complete: missing.length === 0};
  }

  function teamSummary(teamRows, shape, perceivedKeys, ourKey) {
    const rows = (teamRows || []).filter(r => !isNotEvaluated(r));
    const key = ourKey || OUR_KEY;
    const perceivedViews = perceivedKeys || [];
    const picked = pickStarters(rows, shape, key);
    const market = perceivedViews.length >= MIN_PERCEIVED;
    const avg = market ? new Map(withPerceived(rows, perceivedViews).map(r => [String(r.player_key), r.values[PERCEIVED_KEY]])) : null;
    const byPos = pos => rows.filter(r => r.pos === pos);
    const sets = {starters: picked.starters, bench: picked.bench, unplaced: picked.unvalued, total: rows.slice(), QB: byPos("QB"), RB: byPos("RB"), WR: byPos("WR"), TE: byPos("TE")};
    const unplaced = picked.unvalued.map(r => r.name).filter(Boolean);
    const valueOf = seriesKey => (seriesKey === PERCEIVED_KEY
      ? row => (avg ? avg.get(String(row.player_key)) : null)
      : row => (row.values ? row.values[seriesKey] : null));
    const view = seriesKey => {
      const pick = valueOf(seriesKey);
      const cells = {};
      SUMMARY_ROWS.forEach(name => { cells[name] = summaryCell(sets[name], pick); });
      if (unplaced.length) ["starters", "bench"].forEach(name => { cells[name].unplaced = unplaced.slice(); });
      return {key: seriesKey, cells};
    };
    const series = [{...view(key), id: "ddf"}];
    series.push(market ? {...view(PERCEIVED_KEY), id: "market"} : {key: PERCEIVED_KEY, id: "market", available: false});
    perceivedViews.forEach(k => series.push({...view(k), id: k}));
    return {rows: SUMMARY_ROWS.filter(name => name !== "unplaced" || unplaced.length), series, picked, market, unplaced, size: rows.length, shape};
  }

  const SLOT_POSITIONS = ["QB", "RB", "WR", "TE"];
  const countByPos = rows => {
    const out = {};
    SLOT_POSITIONS.forEach(pos => { out[pos] = {all: 0, starter: 0}; });
    rows.forEach(row => {
      const bucket = out[row.pos];
      if (!bucket) return;
      bucket.all += 1;
      if (row.ddfTier === "starter") bucket.starter += 1;
    });
    return out;
  };

  function lineupIssues(roster, leaving, arriving, shape) {
    const before = Array.isArray(roster) ? countByPos(roster) : roster;
    const gone = countByPos(leaving);
    const came = countByPos(arriving);
    const issues = [];
    SLOT_POSITIONS.forEach(pos => {
      const need = (shape && shape[pos]) || 0;
      if (!need) return;
      const all = before[pos].all - gone[pos].all + came[pos].all;
      const starters = before[pos].starter - gone[pos].starter + came[pos].starter;
      if (all < need && all < before[pos].all) issues.push({pos, have: all, need, kind: "count"});
      else if (starters < Math.min(before[pos].starter, need)) issues.push({pos, have: starters, need, kind: "starter"});
    });
    return issues;
  }
  const issueText = issue => (issue.kind === "count"
    ? `${issue.have} ${issue.pos} left for ${issue.need} starting slot${issue.need === 1 ? "" : "s"}`
    : `${issue.have} ${issue.pos} starter${issue.have === 1 ? "" : "s"} left for ${issue.need} slot${issue.need === 1 ? "" : "s"}`);

  function rosterGaps(rows, shape) {
    const counts = countByPos(rows);
    return SLOT_POSITIONS.filter(pos => shape && shape[pos] && counts[pos].all < shape[pos])
      .map(pos => ({pos, have: counts[pos].all, need: shape[pos]}));
  }

  const SUFFIX = /\b(jr|sr|ii|iii|iv|v)\b\.?$/;
  const normName = name => String(name || "").toLowerCase().replace(/[.'’`]/g, "").replace(/[^a-z0-9 ]+/g, " ")
    .replace(/\s+/g, " ").trim().replace(SUFFIX, "").trim();

  function matchNames(entries, rows) {
    const byName = new Map();
    rows.forEach(row => {
      if (!row.name) return;
      const key = normName(row.name);
      if (!byName.has(key)) byName.set(key, []);
      byName.get(key).push(row);
    });
    const matched = [];
    const unmatched = [];
    const seen = new Set();
    entries.forEach(entry => {
      let hits = byName.get(normName(entry.name)) || [];
      if (hits.length > 1 && entry.pos) hits = hits.filter(row => row.pos === entry.pos);
      if (hits.length !== 1) { unmatched.push({...entry, reason: hits.length ? "more than one player has this name" : "not in the values"}); return; }
      const key = String(hits[0].player_key);
      if (seen.has(key)) return;
      seen.add(key);
      matched.push(hits[0]);
    });
    return {matched, unmatched};
  }

  function parsePasted(text) {
    return String(text || "").split(/[\n,;]+/).map(s => s.replace(/\(.*?\)/g, "").replace(/\s+-\s+.*$/, "").trim())
      .filter(Boolean).map(name => ({name, pos: ""}));
  }

  const PAGE_MIN_LINES = 2;
  const PAGE_MIN_LENGTH = 121;
  function looksLikePage(text) {
    const value = String(text || "");
    const lines = value.split(/\r?\n/).filter(line => line.trim());
    return lines.length >= PAGE_MIN_LINES || value.trim().length >= PAGE_MIN_LENGTH;
  }

  const NOT_EVALUATED_POS = ["K", "DEF", "DST"];
  const isNotEvaluated = row => Boolean(row) && NOT_EVALUATED_POS.includes(row.pos);

  const DEPTH_POS = ["QB", "RB", "WR", "TE"];
  function expectedDepth(allocation, teams) {
    if (!Array.isArray(allocation) || !(teams > 0)) return null;
    const out = {};
    for (const pos of DEPTH_POS) {
      const a = allocation.find(item => item.pos === pos);
      if (!a || !finite(a.rostered) || !finite(a.lineup)) return null;
      const expected = a.rostered / teams;
      out[pos] = {starters: a.lineup / teams, bench: (a.bench || 0) / teams, expected, lo: Math.floor(expected + 1e-9), hi: Math.ceil(expected - 1e-9)};
    }
    return out;
  }
  const USABLE_MIN = 0.05;
  const rangeText = e => (e.lo === e.hi ? String(e.lo) : `${e.lo}-${e.hi}`);

  function rosterBalance(rows, expected, valueKey, shape) {
    if (!expected) return null;
    const slots = SLOT_KEYS.reduce((n, slot) => n + ((shape && shape[slot]) || 0), 0);
    const out = {positions: {}, ready: rows.filter(r => DEPTH_POS.includes(r.pos)).length >= slots && slots > 0, over: [], under: [], unusable: 0};
    for (const pos of DEPTH_POS) {
      const atPos = rows.filter(r => r.pos === pos);
      const usable = atPos.filter(r => r.values && finite(r.values[valueKey]) && r.values[valueKey] >= USABLE_MIN);
      const e = expected[pos];
      const have = usable.length;
      const status = have < e.lo ? "under" : have > e.hi + 1 ? "over" : "ok";
      out.positions[pos] = {pos, have, rostered: atPos.length, unusable: atPos.length - have, lo: e.lo, hi: e.hi, range: rangeText(e), status};
      out.unusable += atPos.length - have;
      if (status !== "ok") out[status].push(pos);
    }
    return out;
  }
  const SLOT_KEYS = ["QB", "RB", "WR", "TE", "FLEX", "SUPERFLEX"];
  const listJoin = items => (items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`);

  function evalSentence(who, view, unit, balance, sums) {
    const phrase = pos => { const b = balance.positions[pos]; return `${pos} (${b.have} counted, ${b.range} expected)`; };
    const bits = [];
    if (balance.over.length) bits.push(`overweight at ${listJoin(balance.over.map(phrase))}`);
    if (balance.under.length) bits.push(`underweight at ${listJoin(balance.under.map(phrase))}`);
    const head = `Based on ${view}, ${who} roster is ${bits.length ? bits.join(" and ") : "balanced by position"}.`;
    const value = sums ? ` ${who[0].toUpperCase()}${who.slice(1)} starting lineup is worth ${sums.starters.toFixed(1)} in ${unit}; the bench adds ${sums.bench.toFixed(1)}.` : "";
    const note = balance.unusable ? ` ${balance.unusable} ${balance.unusable === 1 ? "player has" : "players have"} no usable value in this view and ${balance.unusable === 1 ? "is" : "are"} not counted toward depth.` : "";
    return head + value + note;
  }

  const FIT_Z = 1;
  const NET_FLOOR = SHOWN_EVEN;
  const FIT_TIER = {natural: 0, market: 1, force: 2};

  const PROJECTION_KEYS = ["pj1", "pj2", "pj3"];
  const PROJECTIONS_KEY = "ddf_value_projections";
  function standardErrorOfMean(vals) {
    if (vals.length < 2) return 0;
    const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
    const variance = vals.reduce((a, b) => a + (b - mean) * (b - mean), 0) / (vals.length - 1);
    return Math.sqrt(variance / vals.length);
  }
  function valueNoise(row, key, perceivedKeys) {
    const v = (row && row.values) || {};
    if (key === OUR_KEY) return finite(v.ddf_value_perceived) && finite(v.ddf_value_projections) ? Math.abs(v.ddf_value_perceived - v.ddf_value_projections) / 2 : 0;
    if (key === PROJECTIONS_KEY) return standardErrorOfMean(PROJECTION_KEYS.map(k => v[k]).filter(finite));
    if (key === PERCEIVED_KEY) return standardErrorOfMean((perceivedKeys || PERCEIVED_KEYS).map(k => v[k]).filter(finite));
    return 0;
  }
  const benchWeight = (weights, pos) => (weights && finite(weights[pos]) ? weights[pos] : weights && finite(weights.overall) ? weights.overall : 0);
  const netOf = (l, key, weights) => l.starterValue + l.bench.reduce((total, r) => total + benchWeight(weights, r.pos) * r.values[key], 0);
  const bandDistance = (have, e) => Math.max(0, e.lo - have, have - (e.hi + 1));

  function rosterConstructionOk(team, shape, key) {
    const gone = new Set(team.leaving.map(r => String(r.player_key)));
    const after = team.roster.filter(r => !gone.has(String(r.player_key))).concat(team.arriving);
    const before = pickStarters(team.roster, shape, key);
    const next = pickStarters(after, shape, key);
    const issues = [];

    const emptyAfter = Object.values(next.empty).reduce((a, b) => a + b, 0);
    if (emptyAfter > 0) {
      const slots = Object.entries(next.empty).map(([s, n]) => `${n} ${s}`).join(", ");
      issues.push(`empty starting slot${emptyAfter > 1 ? "s" : ""}: ${slots}`);
    }

    const beforeStarterKeys = new Set(before.starters.map(r => String(r.player_key)));
    const arrivingKeys = new Set(team.arriving.map(r => String(r.player_key)));
    const promoted = next.starters.filter(r => !beforeStarterKeys.has(String(r.player_key)) && !arrivingKeys.has(String(r.player_key)));
    if (promoted.length > 0) issues.push(`bench promoted to starter: ${promoted.map(r => r.name || r.player_key).join(", ")}`);

    const leavingKeys = new Set(team.leaving.map(r => String(r.player_key)));
    const startersLost = before.starters.filter(r => leavingKeys.has(String(r.player_key)));
    const startersGained = next.starters.filter(r => arrivingKeys.has(String(r.player_key)));
    if (startersLost.length > 0 && startersGained.length === 0) {
      issues.push(`starter${startersLost.length > 1 ? "s" : ""} lost with no starter arriving: ${startersLost.map(r => r.name || r.player_key).join(", ")}`);
    }
    return {ok: issues.length === 0, issues};
  }

  function teamFit(team, ctx, key) {
    const gone = new Set(team.leaving.map(r => String(r.player_key)));
    const after = team.roster.filter(r => !gone.has(String(r.player_key))).concat(team.arriving);
    const before = lineupValue(team.roster, ctx.shape, key);
    const next = lineupValue(after, ctx.shape, key);
    const starterDelta = next.starterValue - before.starterValue;

    const totalDelta = team.leaving.concat(team.arriving).every(r => r.values && finite(r.values[key])) ? next.total - before.total : null;
    const net = netOf(next, key, ctx.weights) - netOf(before, key, ctx.weights);
    const noise = Math.sqrt(team.leaving.concat(team.arriving).reduce((total, r) => total + Math.pow(valueNoise(r, key, ctx.perceivedKeys), 2), 0));
    const tau = Math.max(NET_FLOOR, (finite(ctx.z) ? ctx.z : FIT_Z) * noise);
    const balB = rosterBalance(team.roster, ctx.expected, key, ctx.shape);
    const balA = rosterBalance(after, ctx.expected, key, ctx.shape);
    const ready = Boolean(balB && balB.ready);
    const depth = {};
    let needBefore = 0;
    let needAfter = 0;
    DEPTH_POS.forEach(pos => {
      if (!ready) return;
      const e = ctx.expected[pos];
      const b = balB.positions[pos].have;
      const a = balA.positions[pos].have;
      depth[pos] = {before: b, after: a, range: balB.positions[pos].range, distBefore: bandDistance(b, e), distAfter: bandDistance(a, e), statusBefore: balB.positions[pos].status, statusAfter: balA.positions[pos].status};
      needBefore += depth[pos].distBefore;
      needAfter += depth[pos].distAfter;
    });
    const emptyBefore = Object.values(before.empty).reduce((a, b) => a + b, 0);
    const emptyAfter = Object.values(next.empty).reduce((a, b) => a + b, 0);
    needBefore += emptyBefore;
    needAfter += emptyAfter;
    const up = net > tau;
    const down = net < -tau;
    const toward = needAfter < needBefore;
    const away = needAfter > needBefore;
    const awayAt = DEPTH_POS.filter(pos => depth[pos] && depth[pos].distAfter > depth[pos].distBefore);
    const towardAt = DEPTH_POS.filter(pos => depth[pos] && depth[pos].distAfter < depth[pos].distBefore);

    const slotOf = (l, k) => Object.keys(l.slots).find(s => l.slots[s].some(r => String(r.player_key) === k)) || null;
    const keysOf = l => new Set(l.starters.map(r => String(r.player_key)));
    const startKeysB = keysOf(before), startKeysA = keysOf(next);
    const brief = (r, l) => ({player_key: r.player_key, name: r.name, pos: r.pos, slot: slotOf(l, String(r.player_key)), value: r.values ? r.values[key] : null,
      arriving: team.arriving.some(x => String(x.player_key) === String(r.player_key)), leaving: gone.has(String(r.player_key))});
    const startersIn = next.starters.filter(r => !startKeysB.has(String(r.player_key))).map(r => brief(r, next));
    const startersOut = before.starters.filter(r => !startKeysA.has(String(r.player_key))).map(r => brief(r, before));

    const shortFilled = DEPTH_POS.filter(pos => depth[pos] && depth[pos].statusBefore === "under" && depth[pos].distAfter < depth[pos].distBefore);
    return {key, net, totalDelta, starterDelta, benchDelta: net - starterDelta, tau, up, down, flat: !up && !down, toward, away, awayAt, towardAt, depth, ready,
      needBefore, needAfter, emptyBefore, emptyAfter, ok: (up && !away) || (!up && !down && toward),
      starterBefore: before.starterValue, starterAfter: next.starterValue, benchRawDelta: next.benchValue - before.benchValue, startersIn, startersOut, shortFilled, lineupBefore: before, lineupAfter: next};
  }

  const FIT_VARIANTS = ["natural", "market", "force"];

  const PROJ_FLOOR = NET_FLOOR;
  const projectionsHold = net => (finite(net) ? net >= 0 || Math.abs(net) < PROJ_FLOOR : null);

  function viewNet(team, ctx, key) {
    const gone = new Set(team.leaving.map(r => String(r.player_key)));
    const after = team.roster.filter(r => !gone.has(String(r.player_key))).concat(team.arriving);
    return netOf(lineupValue(after, ctx.shape, key), key, ctx.weights) - netOf(lineupValue(team.roster, ctx.shape, key), key, ctx.weights);
  }

  const PCT_MIN_BASE = 20;
  const PCT_BANDS = {better: 1, unchanged: -1, slightly_worse: -3};
  const PCT_PANEL_KEYS = ["perceived"];
  function shownPct(pct) {
    if (!finite(pct)) return null;
    const t = Math.floor(Math.abs(pct) * 10 + 1e-9) / 10;
    return t === 0 ? 0 : (pct < 0 ? -t : t);
  }
  function pctBand(pct) {
    if (!finite(pct)) return "unsized";
    const p = shownPct(pct);
    if (p >= PCT_BANDS.better) return "better";
    if (p > PCT_BANDS.unchanged) return "unchanged";
    if (p > PCT_BANDS.slightly_worse) return "slightly_worse";
    return "clearly_worse";
  }
  function rosterWorth(rows, ctx, key) {
    const k = key || OUR_KEY;
    const list = k === PERCEIVED_KEY ? withPerceived(rows, (ctx && ctx.perceivedKeys) || PCT_PANEL_KEYS) : rows;
    const L = lineupValue(list, ctx.shape, k);
    return L.starterValue + L.bench.reduce((t, r) => {
      const v = r.values ? r.values[k] : null;
      return t + (finite(v) ? benchWeight(ctx.weights || {}, r.pos) * v : 0);
    }, 0);
  }
  function rosterChangePct(roster, leaving, arriving, ctx, key) {
    const gone = new Set((leaving || []).map(r => String(r.player_key)));
    const base = roster || [];
    const before = rosterWorth(base, ctx, key);
    const next = rosterWorth(base.filter(r => !gone.has(String(r.player_key))).concat(arriving || []), ctx, key);
    let delta = next - before;
    if (Math.abs(delta) < NET_FLOOR) delta = 0;
    const pct = finite(before) && before >= PCT_MIN_BASE ? 100 * delta / before : null;
    return {key: key || OUR_KEY, before, after: next, delta, pct, shown: shownPct(pct), band: pctBand(pct)};
  }

  const NATURAL_MIN_PERCEIVED = 2;
  const THIN_SHARE = 0.01;

  const BENCH_MIN_SHARE = 0.01;
  const PROJ_BLOCK_SHARE = 0.05;
  function sideReason(t, allowBench) {
    if (!t) return {kind: null, starters: false, need: [], slot: false, bench: false};
    const starters = t.starterDelta > NET_FLOOR;
    const need = (t.shortFilled || []).slice();
    const slot = t.emptyAfter < t.emptyBefore;
    const bench = Boolean(allowBench) && t.benchDelta > NET_FLOOR && finite(t.starterBefore)
      && t.benchDelta >= BENCH_MIN_SHARE * t.starterBefore;
    return {kind: starters ? "starters" : need.length || slot ? "need" : bench ? "bench" : null, starters, need, slot, bench};
  }
  const lineupHolds = t => Boolean(t) && t.starterDelta >= -NET_FLOOR && t.emptyAfter <= t.emptyBefore;

  const pctText = n => Math.round(n * 100) + "%";
  const NATURAL_RULES = [
    {key: "your-starters", pass: n => n.us.startersOk, text: "Your best lineup does not get weaker",
      miss: (n, f, v) => f.us.emptyAfter > f.us.emptyBefore ? "your lineup is left with an empty starting slot" : `your starters drop ${Math.abs(f.us.starterDelta).toFixed(1)} on ${v(f.us)}`},
    {key: "your-total", pass: n => n.us.value, text: "Your total rises on your valuation",
      miss: (n, f, v) => `your total does not rise (${fitFmt(f.us.net)} on ${v(f.us)}, bench weighted)`},
    {key: "your-reason", pass: n => Boolean(n.us.reason), text: `A real gain for you (starters, a short position, or bench depth worth ${pctText(BENCH_MIN_SHARE)} of your starters)`,
      miss: () => `nothing improves your starters, fills a position you are short at or adds bench depth worth ${pctText(BENCH_MIN_SHARE)} of your starters`},
    {key: "your-projections", pass: n => n.us.projections !== false, text: "Your projection-based value does not fall",
      miss: n => n.us.projections === null ? "a player in the trade has no projection-based value, so your side is not checked" : `your projection-based value falls ${Math.abs(n.us.projNet).toFixed(1)}`},
    {key: "their-total", pass: n => n.them.value, text: "Their total rises on their valuation",
      miss: (n, f, v) => f.them.net < -NET_FLOOR ? `they lose ${Math.abs(f.them.net).toFixed(1)} on ${v(f.them)}` : `their total does not rise on ${v(f.them)} (${fitFmt(f.them.net)})`},
    {key: "their-starters", pass: n => n.them.startersOk, text: "Their best lineup does not get weaker",
      miss: (n, f, v) => f.them.emptyAfter > f.them.emptyBefore ? "their lineup is left with an empty starting slot" : `their starters drop ${Math.abs(f.them.starterDelta).toFixed(1)} on ${v(f.them)}`},
    {key: "their-reason", pass: n => Boolean(n.them.reason), text: `A real gain for them (starters, a short position, or bench depth worth ${pctText(BENCH_MIN_SHARE)} of their starters)`,
      miss: () => `nothing improves their starters, fills a position they are short at or adds bench depth worth ${pctText(BENCH_MIN_SHARE)} of their starters`},
    {key: "their-projections", pass: n => !n.them.projBlock, text: `Their projection-based value does not fall more than ${pctText(PROJ_BLOCK_SHARE)} of their starters`,
      miss: n => `their projection-based value falls ${Math.abs(n.them.projNet).toFixed(1)}, more than ${pctText(PROJ_BLOCK_SHARE)} of their starters on projections`},
    {key: "perceived", pass: n => n.perceived.ok, text: `It looks even or better to them`,
      miss: () => `it does not look even or better to them`}
  ];
  function naturalFit(parts) {
    const us = parts.us || null, them = parts.them || null;
    const ur = sideReason(us, true), tr = sideReason(them, true);
    const usProj = projectionsHold(parts.usProjNet), themProj = projectionsHold(parts.themProjNet);
    const pct = parts.theirPct || null;
    const theirUp = Boolean(them) && them.net > NET_FLOOR;
    const share = them && finite(them.starterBefore) && them.starterBefore > 0 ? them.net / them.starterBefore : null;
    const thin = theirUp && share !== null && share < THIN_SHARE;
    const perceivedViews = parts.perceived && finite(parts.perceived.agree) ? parts.perceived : null;
    const projBase = finite(parts.themProjStarters) && parts.themProjStarters > 0 ? parts.themProjStarters : null;
    const projBlock = themProj === false && projBase !== null && -parts.themProjNet > PROJ_BLOCK_SHARE * projBase;
    const usSide = {value: Boolean(us) && us.net > NET_FLOOR, startersOk: lineupHolds(us), reason: ur.kind, starters: ur.starters, need: ur.need, slot: ur.slot, bench: ur.bench,
      lineup: lineupHolds(us), construction: lineupHolds(us), projections: usProj, projNet: finite(parts.usProjNet) ? parts.usProjNet : null};
    const themSide = {value: theirUp, startersOk: lineupHolds(them), reason: tr.kind, starters: tr.starters, need: tr.need, slot: tr.slot, bench: tr.bench,
      lineup: lineupHolds(them), construction: lineupHolds(them), projections: themProj, projNet: finite(parts.themProjNet) ? parts.themProjNet : null,
      projBlock, projShare: projBase !== null && finite(parts.themProjNet) ? parts.themProjNet / projBase : null,
      caution: themProj === false && !projBlock, thin, share,
      pct: pct ? pct.shown : null, pctBand: pct ? pct.band : null, pctOk: !(pct && pct.band === "clearly_worse")};
    const n = {us: usSide, them: themSide, perceived: {agree: null, total: null, min: null, ok: Boolean(parts.perceived) && parts.perceived.ok === true}};
    const results = NATURAL_RULES.map(r => ({key: r.key, ok: Boolean(r.pass(n))}));
    usSide.ok = results.filter(r => r.key.startsWith("your-")).every(r => r.ok);
    themSide.ok = results.filter(r => r.key.startsWith("their-")).every(r => r.ok);
    n.rules = results;
    n.ok = results.every(r => r.ok);
    n.benchDepth = n.ok && ur.kind === "bench";
    n.benchDepthThem = n.ok && tr.kind === "bench";
    n.thin = n.ok && thin;
    return n;
  }
  function tradeFit(sides, ctx) {
    if (!ctx) return null;
    const projKey = ctx.projectionsKey || PROJECTIONS_KEY;
    const us = teamFit(sides.mine, ctx, ctx.ourKey);
    const themKey = ctx.marketKey || PERCEIVED_KEY;   // their valuation (live: ctx.marketKey)
    const them = teamFit(sides.theirs, ctx, themKey);
    const usOther = teamFit(sides.mine, ctx, themKey);
    const themOther = teamFit(sides.theirs, ctx, ctx.ourKey);
    const moving = sides.mine.leaving.concat(sides.mine.arriving);
    const projected = projKey !== ctx.ourKey && moving.length > 0 && moving.every(r => r && r.values && finite(r.values[projKey]));
    const usProj = projected ? teamFit(sides.mine, ctx, projKey) : null;

    const myConstruction = rosterConstructionOk(sides.mine, ctx.shape, ctx.ourKey);
    const theirConstruction = rosterConstructionOk(sides.theirs, ctx.shape, themKey);
    const constructionOk = myConstruction.ok && theirConstruction.ok;

    const yourTotalUp = us.net > NET_FLOOR;
    const yourStartersOk = us.starterDelta >= -NET_FLOOR;
    const yourValueOk = yourTotalUp && yourStartersOk;
    const theirNet = them.net;

    const marketSupported = theirNet > NET_FLOOR;

    const perceivedViews = {ok: finite(theirNet) && theirNet >= 0, gain: finite(theirNet) ? theirNet : null};

    const theirPct = rosterChangePct(sides.theirs.roster, sides.theirs.leaving, sides.theirs.arriving, ctx, themKey);
    const natural = naturalFit({yourValueOk, us, them, perceived: perceivedViews,
      usProjNet: projected ? usProj.net : null, themProjNet: projected ? viewNet(sides.theirs, ctx, projKey) : null, theirPct,
      themProjStarters: projected ? lineupValue(sides.theirs.roster, ctx.shape, projKey).starterValue : null});
    const isNatural = natural.ok;
    const label = isNatural ? "natural" : marketSupported ? "market" : "force";

    const variant = label;
    const qualifier = null;
    const usServing = us;
    const fillsNeed = us.toward || them.toward;
    return {label, variant, qualifier, us, usProj, usServing, usOther, them, themOther, fillsNeed, projected,
      constructionOk, myConstruction, theirConstruction, yourValueOk, marketSupported, natural, theirPct, perceived: perceivedViews};
  }
  const fitFmt = n => (Math.abs(n) < 0.05 ? "0.0" : (n > 0 ? "+" : "−") + Math.abs(n).toFixed(1));
  const VIEW_NAME = {ddf_value: "DDF Value", perceived: "market gain", ddf_value_projections: "DDF Value (projections)"};
  function stateText(t) {
    const short = DEPTH_POS.filter(pos => t.depth[pos] && t.depth[pos].statusBefore === "under");
    const deep = DEPTH_POS.filter(pos => t.depth[pos] && t.depth[pos].statusBefore === "over");
    const parts = [];
    if (short.length) parts.push(`short at ${listJoin(short)}`);
    if (deep.length) parts.push(`deep at ${listJoin(deep)}`);
    return parts.length ? parts.join(" and ") : "balanced by position";
  }

  function naturalMisses(fit, names) {
    const n = fit && fit.natural;
    if (!n || n.ok) return [];
    const view = t => (names && names[t === fit.us ? "you" : "them"]) || VIEW_NAME[t.key] || t.key;
    return NATURAL_RULES.filter((r, i) => !n.rules[i].ok).map(r => r.miss(n, fit, view));
  }

  function naturalChecks(fit, names) {
    const n = fit && fit.natural;
    if (!n) return [];
    const {us, them} = fit;
    const view = t => (names && names[t === us ? "you" : "them"]) || VIEW_NAME[t.key] || t.key;
    const reasonText = side => side.reason === "starters" ? "starters improve" : side.reason === "need"
      ? (side.need.length ? `fills ${listJoin(side.need)}` : "fills an empty starting slot") : side.reason === "bench" ? "bench depth" : "none";
    const detail = {
      "your-starters": `starters ${us.starterBefore.toFixed(1)} to ${us.starterAfter.toFixed(1)} (${fitFmt(us.starterDelta)}) on ${view(us)}`,
      "your-total": `${fitFmt(us.net)} on ${view(us)}, bench weighted`,
      "your-reason": `${reasonText(n.us)}; bench ${fitFmt(us.benchDelta)} once weighted`,
      "your-projections": n.us.projections === null ? "not checked (a player has none)" : fitFmt(n.us.projNet),
      "their-total": `${fitFmt(them.net)} on ${view(them)}, bench weighted`,
      "their-starters": `starters ${them.starterBefore.toFixed(1)} to ${them.starterAfter.toFixed(1)} (${fitFmt(them.starterDelta)}) on ${view(them)}`,
      "their-reason": `${reasonText(n.them)}; bench ${fitFmt(them.benchDelta)} once weighted`,
      "their-projections": n.them.projNet === null ? "not checked" : fitFmt(n.them.projNet),
      "perceived": n.perceived.ok ? "yes" : "no"
    };
    const noProj = !fit.projected && n.us.projections === null && n.them.projNet === null;
    const rows = NATURAL_RULES.map((r, i) => ({key: r.key, ok: n.rules[i].ok, text: `${r.text}: ${detail[r.key]}`})).filter(r => !(noProj && /projections$/.test(r.key)));
    if (n.them.caution) rows.push({key: "their-projections-caution", ok: null, text: `Caution: their projection-based value ${fitFmt(n.them.projNet)} (under ${pctText(PROJ_BLOCK_SHARE)} of their starters, not a blocker)`});
    return rows;
  }

  function naturalTags(fit) {
    const n = fit && fit.natural;
    if (!n || !n.ok) return [];
    return [n.benchDepth ? "Bench depth" : null, n.benchDepthThem ? "Bench depth for them" : null, n.thin ? "Thin for them" : null].filter(Boolean);
  }

  function fitText(fit) {
    const {us, them} = fit;
    const n = fit.natural || null;
    const depth = us.ready || them.ready
      ? ` ${us.ready ? `You are ${stateText(us)}` : ""}${us.ready && them.ready ? "; " : ""}${them.ready ? `${us.ready ? "they" : "They"} are ${stateText(them)}` : ""}.`
      : "";
    const caution = n && n.them.caution ? ` Caution: their DDF Value (projections) falls ${Math.abs(n.them.projNet).toFixed(1)} (under ${Math.round(PROJ_BLOCK_SHARE * 100)}% of their starters on projections).` : "";
    if (fit.label === "natural") {
      const yours = n.us.reason === "starters" ? `your starters gain ${fitFmt(us.starterDelta)} on ${VIEW_NAME[us.key] || us.key}`
        : n.us.reason === "need" ? `you fill ${n.us.need.length ? listJoin(n.us.need) + ", where you are short" : "an empty starting slot"}`
          : `bench depth only: your starters do not change and your bench gains ${fitFmt(us.benchDelta)} once weighted`;
      const theirs = `they gain ${fitFmt(them.net)} on ${VIEW_NAME[them.key] || them.key}` + (n.them.reason === "starters" ? ` with their starters ${fitFmt(them.starterDelta)}`
        : n.them.reason === "bench" ? `, bench depth only: their starters do not change and their bench gains ${fitFmt(them.benchDelta)} once weighted`
          : ` and fill ${n.them.need.length ? listJoin(n.them.need) + ", where they are short" : "an empty starting slot"}`);
      const thin = n.thin ? ` Thin for them: the gain is under ${Math.round(THIN_SHARE * 100)}% of their starters.` : "";
      return `Natural fit (it looks even or better to them): ${yours}; ${theirs}.${thin}${caution}${depth}`;
    }
    const misses = naturalMisses(fit);
    const not = misses.length ? ` Not a Natural fit: ${misses.join("; ")}.` : "";
    if (fit.label === "market") return `Market supported: their market gain is positive (${fitFmt(them.net)}).${not}${caution}${depth}`;
    const other = [[fit.usOther, "you", us], [fit.themOther, "they", them]].filter(([o, , own]) => !own.ok && o.up).map(([o, who]) => `Only on ${VIEW_NAME[o.key]} do ${who} gain (${fitFmt(o.net)}).`);
    return `Force fit: their market gain is not positive (${fitFmt(them.net)}).${not}${other.length ? ` ${other.join(" ")}` : ""}${caution}${depth}`;
  }

  function tierOrder(labels) {
    return labels.map((label, i) => ({i, t: label ? FIT_TIER[label] : 3})).sort((a, b) => a.t - b.t || a.i - b.i).map(item => item.i);
  }
  function tierGroups(groups, fitOf) {
    return tierOrder(groups.map(g => { const f = fitOf(g); return f ? f.label : null; })).map(i => groups[i]);
  }

  function fitHeadline(state, info) {
    const n = (info && info.count) || 0;
    if (state === "missing") return {text: "Add both rosters to see fit", link: null};
    if (state === "pending") return {text: "Press Find trades to see fit", link: null};
    if (state === "natural") {
      const perceivedViews = (info && info.perceivedOnly) || 0, proj = (info && info.projectionsOnly) || 0;
      const parts = [perceivedViews ? `${perceivedViews} ${perceivedViews === 1 ? "is" : "are"} backed by market gain but not the projections` : "", proj ? `${proj} ${proj === 1 ? "is" : "are"} backed by the projections but not market gain` : ""].filter(Boolean);
      return {text: `Natural fit found: ${n} group${n === 1 ? "" : "s"}`, subtitle: parts.join("; ") || null, link: "Jump to the first natural group"};
    }
    if (state === "unjudged") return {text: "Fit not judged: market gain is not available this week", link: null};
    return {text: `No natural fit between these rosters: ${info && info.reason ? info.reason : "the trades below are market supported or force fits"}`, link: null};
  }

  const hasProjections = rows => rows.some(r => r && r.values && finite(r.values[PROJECTIONS_KEY]));

  function chipTooltip(values) {
    const one = (label, v) => `${label}: ${finite(v) ? v.toFixed(1) : "no value"}`;
    const v = values || {};
    return [one("DDF Value", v.ddf), one("Projections", v.projections), one("Market Consensus", v.market)].join("\n");
  }

  function deltaLine(what, deltas) {
    const sign = n => (Math.abs(n) < 0.05 ? "0.0" : (n > 0 ? "+" : "\u2212") + Math.abs(n).toFixed(1));
    const d = deltas || {};
    const others = [finite(d.projections) ? `${sign(d.projections)} projections` : "", finite(d.market) ? `${sign(d.market)} market` : ""].filter(Boolean);
    if (!finite(d.ddf)) return `${what}: no value`;
    return `${what} ${sign(d.ddf)} DDF Value${others.length ? ` (${others.join(", ")})` : ""}`;
  }

  const VIEW_TIPS = {ddf: "What a player is worth in your league: priced to your league's scoring, size and lineup.",
    market: "What other managers are likely to pay. The common language for trade proposals.",
    projections: "The same read rooted in projections: projected points, adjusted for position weight and your league's rosters. Good for steady producers; it can underrate upside."};

  function viewTip(id, basis) {
    const custom = Boolean(basis && !basis.isDefault);
    const name = custom ? basis.label : "";
    if (id === "ddf" && custom) return `Your basis, not the default DDF Value: ${name}, adjusted for your league's position weights. Change it on Overrides.`;
    return VIEW_TIPS[id];
  }

  const FIT_TIPS = {

    natural: "Natural fit: good for both rosters' starting lineups, each on its own valuation (theirs is market gain by default). " + NATURAL_RULES.map(r => r.text[0].toLowerCase() + r.text.slice(1)).join("; ") + ". Their DDF Value (projections) falling by less is a caution; a gain under 1% of their starters is shown as thin. On the Find page an offer a free pickup mostly matches is not Natural. Fit totals weight bench value by the league's bench share.",
    market: "Market supported: their market fit value rises by more than 0.05 points, using the league's bench share. A trade can earn this label while their starters lose value or either roster has construction issues; check the team-fit details.",
    force: "Force fit: a roster would be broken, a side loses, or the other team does not clear the bar on market gain."
  };
  const fitTip = variant => FIT_TIPS[variant] || FIT_TIPS.force;

  const FINDER_ID = /^[0-9A-Za-z_-]+$/;
  const FINDER_MAX_SIDE = 40;
  const finderKeys = list => (list || []).map(p => (typeof p === "string" ? p : p && p.key))
    .filter(k => k !== undefined && k !== null && k !== "").map(k => encodeURIComponent(String(k))).join(",");

  const FINDER_TEAM_ID = /^[0-9A-Za-z_-]{1,64}$/;

  function encodeFinderHash(state, leagueQuery) {
    const s = state || {};
    const parts = [];
    const mine = finderKeys(s.mine);
    const theirs = finderKeys(s.theirs);
    if (mine) parts.push(`mine=${mine}`);
    if (theirs) parts.push(`theirs=${theirs}`);
    const size = Number(s.maxSize);
    parts.push(`size=${MAX_SIZE_CHOICES.includes(size) ? size : 2}`);
    parts.push(`km=${s.keepMine === false ? 0 : 1}`);
    parts.push(`kt=${s.keepTheirs === false ? 0 : 1}`);
    const g = s.guardrails || {};
    const backups = GUARDRAIL_POSITIONS.filter(pos => g.minBackups && g.minBackups[pos] > 0)
      .map(pos => `${pos}:${g.minBackups[pos]}`);
    if (backups.length) parts.push(`backups=${backups.join(",")}`);
    const positions = GUARDRAIL_POSITIONS.filter(pos => Array.isArray(g.protectedPositions) && g.protectedPositions.includes(pos));
    if (positions.length) parts.push(`protect=${positions.join(",")}`);
    if (g.minDdfEdge > 0) parts.push(`minEdge=${g.minDdfEdge}`);
    if (g.minUserLineupGain !== null && g.minUserLineupGain !== undefined) parts.push(`minMine=${g.minUserLineupGain}`);
    if (g.minTheirLineupGain !== null && g.minTheirLineupGain !== undefined) parts.push(`minTheirs=${g.minTheirLineupGain}`);
    if (s.viableOnly) parts.push("viable=1");
    const t = s.teams || {};
    const ids = [["mt", t.mineId], ["tt", t.theirId]].filter(([, id]) => FINDER_TEAM_ID.test(String(id || "")));
    if (FINDER_TEAM_ID.test(String(t.workspaceId || "")) && ids.length) parts.push(`ws=${t.workspaceId}`, ...ids.map(([k, id]) => `${k}=${id}`));
    const tail = String(leagueQuery || "").replace(/^[?&]+/, "");
    if (tail) parts.push(tail);
    return `#find-trade?${parts.join("&")}`;
  }

  function decodeFinderHash(query, knownKeys) {

    const raw = String(query || "");
    const params = new URLSearchParams(raw.includes("?") ? raw.slice(raw.indexOf("?") + 1) : raw.replace(/^[#?]+/, ""));
    const known = knownKeys ? new Set([...knownKeys].map(String)) : null;
    let dropped = 0;
    let unknown = 0;
    const readSide = name => {
      const out = [];
      const seen = new Set();
      String(params.get(name) || "").split(",").map(s => s.trim()).filter(Boolean).forEach(raw => {
        let id; try { id = decodeURIComponent(raw); } catch (error) { id = raw; }
        if (!FINDER_ID.test(id)) { dropped += 1; return; }
        if (seen.has(id)) return;
        if (known && !known.has(id)) { unknown += 1; return; }
        if (out.length >= FINDER_MAX_SIDE) { dropped += 1; return; }
        seen.add(id);
        out.push(id);
      });
      return out;
    };
    const mine = readSide("mine");
    const mineSet = new Set(mine);
    const theirsAll = readSide("theirs");
    const both = theirsAll.filter(k => mineSet.has(k));
    const theirs = theirsAll.filter(k => !mineSet.has(k));
    const size = Number(params.get("size"));
    const validMinimum = name => {
      if (!params.has(name)) return null;
      const raw = params.get(name);
      if (!/^(?:\d{1,3})(?:\.\d)?$/.test(raw)) return null;
      const n = Number(raw);
      return n <= 100 ? n : null;
    };
    const backups = {};
    (params.get("backups") || "").split(",").forEach(entry => {
      const match = /^(QB|RB|WR|TE):(\d{1,2})$/.exec(entry);
      if (match && Number(match[2]) <= 20) backups[match[1]] = Number(match[2]);
    });
    const teamId = name => (FINDER_TEAM_ID.test(params.get(name) || "") ? params.get(name) : null);
    const teams = {workspaceId: teamId("ws"), mineId: teamId("mt"), theirId: teamId("tt")};
    if (!teams.workspaceId || teams.mineId === teams.theirId) { teams.mineId = null; teams.theirId = null; }
    if (!teams.mineId && !teams.theirId) teams.workspaceId = null;
    return {mine, theirs, size: MAX_SIZE_CHOICES.includes(size) ? size : 2,
      keepMine: params.get("km") !== "0", keepTheirs: params.get("kt") !== "0", viableOnly: params.get("viable") === "1", teams, dropped, unknown, both: both.length,
      guardrails: {protectedPositions: GUARDRAIL_POSITIONS.filter(pos => (params.get("protect") || "").split(",").includes(pos)), minBackups: backups,
        minDdfEdge: validMinimum("minEdge") || 0, minUserLineupGain: validMinimum("minMine"), minTheirLineupGain: validMinimum("minTheirs")}};
  }

  function linkTeamsFor(link, mine, theirs, workspace) {
    const none = {mineId: null, theirId: null};
    const fromLink = (list, keys) => list.every(p => keys.has(String(p.key)));
    if (!link || !workspace || workspace.id !== link.workspaceId) return none;
    if (!fromLink(mine, link.mineKeys) || !fromLink(theirs, link.theirKeys)) return none;
    const has = id => Boolean(id) && workspace.teams.some(team => team.id === id);
    return {mineId: has(link.mineId) ? link.mineId : null, theirId: has(link.theirId) ? link.theirId : null};
  }

  function biggestImbalance(balance) {
    let worst = null;
    DEPTH_POS.forEach(pos => {
      const b = balance.positions[pos];
      const gap = b.status === "under" ? b.lo - b.have : b.status === "over" ? b.have - b.hi : 0;
      if (b.status !== "ok" && (!worst || gap > worst.gap)) worst = {pos, status: b.status, have: b.have, range: b.range, gap};
    });
    return worst;
  }

  const api = {encodeFinderHash, decodeFinderHash, linkTeamsFor, benchBackups, startersAtGivenPositions, givenPositionsLine, viableGroups, viewTip, VIEW_TIPS, fitTip, FIT_TIPS, hasProjections, chipTooltip, deltaLine, fitHeadline, biggestImbalance, teamFit, tradeFit, naturalFit, rosterChangePct, rosterWorth, shownPct, pctBand, PCT_MIN_BASE, PCT_BANDS, projectionsHold, PROJ_FLOOR, FIT_VARIANTS, fitText, valueNoise, PROJECTION_KEYS, PROJECTIONS_KEY, tierGroups, tierOrder, benchWeight, naturalMisses, naturalTags, naturalChecks, NATURAL_RULES, NATURAL_MIN_PERCEIVED, THIN_SHARE, BENCH_MIN_SHARE, PROJ_BLOCK_SHARE, FIT_Z, FIT_TIER, expectedDepth, rosterBalance, evalSentence, DEPTH_POS, USABLE_MIN, looksLikePage, isNotEvaluated, NOT_EVALUATED_POS, findTrades, evaluateCombo, collapseThrowIns, groupTrades, coreOf, pickStarters, lineupValue, rosterImpact, rosterConstructionOk, balanceCounts, viabilityLabel, withPerceived, needLine, teamSummary, SUMMARY_ROWS, PERCEIVED_KEY, lineupIssues, issueText, rosterGaps, matchNames, normName, parsePasted, subsets, subsetCount, OUR_KEY, PERCEIVED_KEYS, MIN_PERCEIVED, SEARCH_MIN_PERCEIVED, MAX_SIZE_CHOICES, MAX_SUBSETS, EXTRA_PLAYER_WEIGHT, LIMIT};

  function savedTeamChoices(workspace) {
    return workspace.teams.map((team, i) => ({id: team.id,
      label: `${team.name} · Team ${i + 1} · ${team.entries.length} players${workspace.myTeamId === team.id ? " · Your team" : ""}`}));
  }
  api.savedTeamChoices = savedTeamChoices;
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }

  const engine = () => root.TradeValueCurveControls;
  function depthContext() {
    const C = engine();
    if (!C || !C.getAdjustmentWeights || !C.getRosterShape) return null;
    let allocation;
    try { allocation = C.getAdjustmentWeights().allocation; } catch (error) { return null; }
    const expected = expectedDepth(allocation, C.getState().teams);
    return expected ? {expected, shape: C.getRosterShape()} : null;
  }
  function benchWeights() {
    const C = engine();
    const readout = C && C.getBenchShareReadout ? C.getBenchShareReadout() : null;
    const overall = readout && finite(readout.overall) ? readout.overall : (C && C.getBenchShare ? C.getBenchShare() : null);
    const weights = {overall: finite(overall) ? overall : 0};
    DEPTH_POS.forEach(pos => { if (readout && finite(readout[pos])) weights[pos] = readout[pos]; });
    return weights;
  }
  api.ui = {depthContext, benchWeights, biggestImbalance};
  root.TradeValueFinder = api;
})(typeof window !== "undefined" ? window : globalThis);
