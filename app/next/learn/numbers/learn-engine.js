/* Learn > How we get our numbers: read-only view of the live engine (JEG-1536).
   No value math here: every number is read from the engine hidden on this page (window.DDF.engine over
   TradeValueCurveControls: getInspection(), getAllRows(), getPublishedMath()). The Health check and Source build-up come
   from v2/audit-pie.js and v2/audit-source.js, so they are computed in one place only.
   A value the engine does not have stays null and is shown as a dash: missing is never zero. */
(function () {
  'use strict';

  /*<private>*/var CHARTS = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc'];
  var PROJECTIONS = ['espn', 'cbsros', 'razzball'];
  var LABELS = {
    cbs: 'CBS Sports', usatoday: 'USA Today', fantasypros: 'FantasyPros', fantasycalc: 'FantasyCalc',
    espn: 'ESPN', cbsros: 'CBS rest of season', razzball: 'Razzball'
  };
  /*</private>*/var SCORING_LABEL = { standard: 'Standard', half_ppr: 'Half PPR', ppr: 'Full PPR' };
  var SLOT_KEYS = ['QB', 'RB', 'WR', 'TE', 'FLEX', 'SUPERFLEX', 'BENCH'];
  var finite = function (v) { return typeof v === 'number' && isFinite(v) ? v : null; };

  function engine() { return window.DDF && window.DDF.engine ? window.DDF.engine : null; }

  /* ---- the engine, started on demand (JEG-1762) ----
     learn.html keeps the engine in <template id="learn-engine"> (build_root_pages.py) so the Writing tab loads without
     it. boot() puts it in the page once and runs its scripts in document order: external ones are requested at once
     (async = false), and an inline script waits for every external one before it, as when the parser ran them. Data
     files are fetched up front. A page without the template boots at once. */
  var booting = null, pendingRebuild = [];
  function runScript(old) {
    return new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      Array.prototype.forEach.call(old.attributes, function (a) { if (a.name !== 'type') s.setAttribute(a.name, a.value); });
      if (old.src) {
        s.async = false;
        s.onload = function () { resolve(); };
        s.onerror = function () { reject(new Error('could not load ' + old.getAttribute('src'))); };
      } else {
        s.text = old.text;
      }
      old.replaceWith(s);
      if (!old.src) resolve();
    });
  }
  function boot() {
    if (booting) return booting;
    var tpl = document.getElementById('learn-engine');
    if (!tpl || !tpl.content) {
      booting = Promise.resolve();
    } else {
      var frag = document.importNode(tpl.content, true);
      var js = Array.prototype.filter.call(frag.querySelectorAll('script'), function (s) {
        var t = (s.getAttribute('type') || '').trim().toLowerCase();
        return !t || t === 'text/javascript' || t === 'application/javascript';
      });
      js.forEach(function (s) { s.setAttribute('type', 'text/x-learn-engine'); });   // inert until run below
      /* The engine data preloads the builder puts beside the engine become plain fetches, started once the fetch-share
         shim has run (below): the engine's own fetches of the same URLs reuse them, so the data still downloads in
         parallel with the scripts, and Chrome does not report a preload the slow engine reads more than a few seconds
         later (on a throttled phone it did, four times). */
      var data = Array.prototype.map.call(frag.querySelectorAll('link[rel="preload"][as="fetch"]'), function (l) {
        var href = l.getAttribute('href');
        l.remove();
        return href;
      });
      tpl.replaceWith(frag);
      var before = [];   // every script so far, in order
      js.forEach(function (s) {
        if (s.src) before.push(runScript(s));
        else if (!before.length) before.push(runScript(s));   // nothing before it (the fetch-share shim): run it now
        else before.push(Promise.all(before.slice()).then(function () { return runScript(s); }));
      });
      data.forEach(function (href) { window.fetch(href).catch(function () {}); });
      booting = Promise.all(before);
    }
    booting = booting.then(function () {
      var E = engine();
      if (!E) throw new Error('engine missing');
      pendingRebuild.splice(0).forEach(function (fn) { if (E.on) E.on(fn); });
      if (window.DDF.startDdfBasisNotice) window.DDF.startDdfBasisNotice();   // site.js looked for the engine before it was here
      return E;
    });
    return booting;
  }

  /* ---- settings ---- */
  function rosterLabel(r) {
    return ['QB', 'RB', 'WR', 'TE', 'FLEX'].map(function (k) { return k + (r[k] || 0); }).join(' ') +
      (r.SUPERFLEX ? ' SUPERFLEX' + r.SUPERFLEX : '') + ' BENCH' + (r.BENCH || 0);
  }
  function currentSettings(C) {
    var st = C.getState();
    var roster = C.getRosterShape();
    var r = {};
    SLOT_KEYS.forEach(function (k) { r[k] = Number(roster[k] || 0); });
    return {
      scoring: st.scoring, scoringLabel: SCORING_LABEL[st.scoring] || st.scoring, teams: Number(st.teams),
      superflex: r.SUPERFLEX > 0, roster: r, rosterLabel: rosterLabel(r)
    };
  }

  /*<private>*/function fillPathOf(vp, source, pos, pk) {
    var o = vp.sources && vp.sources[source], e = o && o.positions && o.positions[pos] && o.positions[pos].estimates;
    return e && e[pk] ? e[pk].path || null : null;
  }

  /* JEG-2102: what each projection gives one player in DDF Value, from the engine's own list of the sources it averaged
     for him (ddfByVersion.blended.sources), so the shown sum has the engine's divisor.
       value  averaged at its adjusted value; lastListed = the date Razzball dropped him after (number kept 3 days, JEG-2174)
       zero   averaged as 0: it prices his position but does not project him (JEG-2081)
       held   not averaged: held for the week, or our hold on this one number (rz_held)
       none   not averaged for another reason (does not price the position, or whether he is held is unknown) */
  function projectionParts(inputs, heldInputs, averaged, sources, row, earlier) {
    return PROJECTIONS.filter(function (s) { return inputs.indexOf(s) >= 0 || heldInputs.indexOf(s) >= 0; }).map(function (s) {
      var adj = sources[s] ? sources[s].adjusted : null;
      if (heldInputs.indexOf(s) >= 0) return { source: s, state: 'held', value: null, week: true };
      if (averaged.indexOf(s) >= 0) {
        if (adj === null) return { source: s, state: 'zero', value: 0 };
        var last = s === 'razzball' && !earlier ? row.rz_carried_from : null;
        return last ? { source: s, state: 'value', value: adj, lastListed: last } : { source: s, state: 'value', value: adj };
      }
      if (s === 'razzball' && row.rz_held && !earlier) return { source: s, state: 'held', value: null, week: false };
      return { source: s, state: 'none', value: null };
    });
  }

  /* ---- snapshot of the engine's current build ---- */
  function snapshot() {
    var E = engine();
    var C = E.controls();
    var ins = C.getInspection();
    var vp = ins.valuePipeline || {};
    var settings = currentSettings(C);
    var meta = (E.meta && E.meta()) || {};
    var basis = C.getBasis ? C.getBasis() : null;
    var comp = C.getCompositeInputs ? C.getCompositeInputs() : null;
    var rows = C.getAllRows();

    /* What DDF Value averages this week, from the engine: the trade charts, or the projections while too few charts are
       current (JEG-2102). `inputs` leaves a held source out, never counts it as zero (getCompositeInputs().series);
       `heldInputs` names the held projections. `charts` is the charts publishing now, on either basis. */
    var family = meta.ddfBasis === 'projections' ? 'projection' : 'chart';
    var FAMILY = family === 'projection' ? PROJECTIONS : CHARTS;
    var SOURCES = family === 'projection' ? PROJECTIONS.concat(CHARTS) : CHARTS;
    var used = (comp && (comp.series || comp.inputs)) || FAMILY, held = (comp && comp.held) || [];
    var inputs = FAMILY.filter(function (k) { return used.indexOf(k) >= 0; });
    var heldInputs = family === 'projection' ? PROJECTIONS.filter(function (k) { return inputs.indexOf(k) < 0 && (held.indexOf(k) >= 0 || ((comp && comp.inputs) || []).indexOf(k) >= 0); }) : [];
    /* Projections left out because they have not posted this week yet (nothing is carried forward). */
    var lateInputs = family === 'projection' && !meta.earlierWeek ? ((comp && comp.excluded) || []).filter(function (e) { return e.notPublished && PROJECTIONS.indexOf(e.key) >= 0; }).map(function (e) { return e.key; }) : [];
    var chartComp = family === 'projection' && C.getCompositeInputs ? C.getCompositeInputs('ddf_value_charts') : null;
    var charts = family === 'chart' ? inputs : CHARTS.filter(function (k) { return chartComp && (chartComp.series || []).indexOf(k) >= 0; });

    var factor = {}, factorTotals = {};
    var players = [];
    rows.forEach(function (row) {
      var pk = String(row.player_key);
      var blended = row.ddfByVersion && row.ddfByVersion.blended;
      /* The model's own DDF Value: with a reader override, applyDdfOverride keeps it in pipelineValue. */
      var overridden = row.valueOverride !== undefined && row.valueOverride !== null;
      if (overridden && !(blended && finite(blended.pipelineValue) !== null)) return;   // no model value to explain
      var ddf = finite(blended && (overridden ? blended.pipelineValue : blended.value));
      if (ddf === null) return;
      var irow = (ins.rows && ins.rows[pk]) || {};
      var sources = {};
      SOURCES.forEach(function (s) {
        var p = ins.players && ins.players[s] && ins.players[s][pk];
        /* Indexed and adjusted come from the engine's row: a chart that does not list a player can still carry a
           real 0 there, and DDF Value averages it. Only the published value is missing (null) then. */
        var idx = finite(irow.indexed && irow.indexed[s]), adj = finite(irow.adjusted && irow.adjusted[s]);
        if (!p && idx === null && adj === null) { sources[s] = null; return; }
        if (factor[s] === undefined && CHARTS.indexOf(s) >= 0) {
          var pm = C.getPublishedMath(row.player_key, s);
          factor[s] = pm ? finite(pm.factor) : null;
          /* The factor's own two totals, over the same players (the ones the chart lists; estimates excluded). */
          factorTotals[s] = pm ? { ddf: finite(pm.anchorTotal), published: finite(pm.chartTotal), players: finite(pm.sharedPlayers) } : null;
        }
        sources[s] = {
          published: p ? finite(p.native) : null, indexed: idx, adjusted: adj, role: p ? p.role || null : null,
          estimated: p ? Boolean(p.estimated) : false, listed: Boolean(p), rank: p ? finite(p.rank) : null,
          fillPath: p && p.estimated ? fillPathOf(vp, s, p.pos, pk) : null
        };
      });
      players.push({
        player_key: row.player_key, name: row.name, pos: row.pos, team: row.team || '',
        ddf: ddf, tier: row.ddfTier || null,
        ddfSources: (blended.sources || []).slice(),
        parts: family === 'projection' ? projectionParts(inputs, heldInputs, blended.sources || [], sources, row, !!meta.earlierWeek) : null,
        override: overridden ? finite(row.values && row.values.ddf_value) : null,
        overrideSet: overridden,
        sources: sources
      });
    });
    players.sort(function (a, b) { return b.ddf - a.ddf || a.player_key - b.player_key; });
    players.forEach(function (p, i) { p.rank = i + 1; });

    var startSlots = ['QB', 'RB', 'WR', 'TE', 'FLEX', 'SUPERFLEX'].reduce(function (t, k) { return t + (settings.roster[k] || 0); }, 0);
    var pie = finite(vp.pie);
    // JEG-1745: the pie is 200 per team by default (budget x teams).
    var perTeam = pie !== null && settings.teams ? pie / settings.teams : null;

    var srcMeta = {};
    SOURCES.forEach(function (s) {
      var ps = (ins.players && ins.players[s]) || {};
      var keys = Object.keys(ps);
      var totals = { published: 0, indexed: 0, adjusted: 0 };
      var filled = 0;
      keys.forEach(function (k) {
        var p = ps[k], r = (ins.rows && ins.rows[k]) || {};
        if (p.estimated) filled += 1; else totals.published += finite(p.native) || 0;
        totals.indexed += finite(r.indexed && r.indexed[s]) || 0;
        totals.adjusted += finite(r.adjusted && r.adjusted[s]) || 0;
      });
      var excluded = (ins.excluded || []).filter(function (e) { return e.key === s; })[0] || null;
      srcMeta[s] = {
        key: s, label: LABELS[s], players: keys.length, listed: keys.length - filled, filledIn: filled,
        totals: totals, factor: factor[s] === undefined ? null : factor[s], factorTotals: factorTotals[s] || null,
        inDdf: inputs.indexOf(s) >= 0, excludedReason: excluded ? excluded.reason : null
      };
    });

    return {
      settings: settings,
      meta: { week: meta.week === undefined ? null : meta.week, asOf: meta.asOf || null, build: meta.buildTag || null, builtAt: meta.builtAt || null,
        ddfBasis: meta.ddfBasis || null },   // JEG-2063 / JEG-1992: "charts" | "projections"
      pie: pie, perTeam: perTeam !== null && Math.abs(perTeam - Math.round(perTeam)) < 1e-6 ? Math.round(perTeam) : perTeam,
      startSlots: startSlots,
      family: family, inputs: inputs, heldInputs: heldInputs, lateInputs: lateInputs, charts: charts, earlier: !!meta.earlierWeek,
      basis: basis ? { isDefault: basis.isDefault !== false, label: basis.label || '', percents: basis.percents || {} } : { isDefault: true, label: '', percents: {} },
      sources: srcMeta,
      players: players,
      overrides: players.filter(function (p) { return p.overrideSet; }).length,
      inspection: ins
    };
  }

  /* Health check (the old #values-auditing/health-check): AuditPie's own extract + checks. */
  function health(snap) {
    var A = window.AuditPie;
    if (!A) return null;
    var data = A.extract(snap.inspection);
    if (!data) return null;
    A.computeFlags(data);
    data.checks = A.computeChecks(data);
    return data;
  }

  /* Source build-up (the old #values-auditing/single-source): DDFAuditSource's own model. */
  function buildUp(snap, source, position) {
    var S = window.DDFAuditSource;
    return S ? S.build(snap.inspection, source, position) : null;
  }
  /* One player's path from a source's own number to its Adjusted value (JEG-1393): the engine's own intermediates
     (getInspection players[source][key], valuePipeline.sources[source]). A readout the engine does not expose stays
     null. The formulas' inputs come from the same records; one readout is derived, the chance he fills in from the
     bench (lineup share ÷ availability − chance above the starter line, the engine's own identity). */
  function worked(snap, source, key) {
    var ins = snap && snap.inspection;
    var p = ins && ins.players && ins.players[source] && ins.players[source][String(key)];
    if (!p) return null;
    var vsrc = (ins.valuePipeline && ins.valuePipeline.sources && ins.valuePipeline.sources[source]) || {};
    var posInfo = (vsrc.positions && vsrc.positions[p.pos]) || {};
    var rates = vsrc.rates || {};
    var vp = ins.valuePipeline || {}, groups = vsrc.groups || {};
    /* JEG-1569 (VP-4.6): on the charts-only split a projection is paid on its own family's weights, W_proj. */
    var W = (vp.ddfSplit === 'charts' && vsrc.family === 'projection' && vp.ddfWeightsProjections) || vp.ddfWeights || {};
    var budget = function (g) { return finite(vp.pie) !== null && finite(W[g]) !== null ? vp.pie * W[g] : null; };
    var movedGroups = (vsrc.unfundedMoved || []).concat(vsrc.unfundedGroups || []).reduce(function (acc, m) {
      [m.from, m.to, m.group].forEach(function (g) { if (g) acc[g] = true; }); return acc;
    }, {});
    var avail = finite(posInfo.avail), share = finite(p.lineupShare), pStart = finite(p.startWorthy);
    var fill = avail && share !== null && pStart !== null ? Math.max(0, share / avail - pStart) : null;
    var sg = p.pos + '|starter', bg = p.pos + '|bench';
    /* R4-OP-04: the spread the chance above the starter line uses (esPositionParts: σ = max(rate × native, floor)). */
    var lineup = posInfo.lineup || {};
    var sigmaRel = finite(lineup.sigmaRel), sigmaFloor = finite(lineup.sigmaFloor) || 0, native = finite(p.native);
    var sigma = sigmaRel === null || native === null ? null : native > 0 ? Math.max(sigmaRel * native, sigmaFloor) : sigmaFloor;
    var lp = vp.lineup || {}, cs = (vp.chartSigma || {})[p.pos] || null;
    var est = p.estimated && posInfo.estimates ? posInfo.estimates[String(key)] : null;
    return {
      /* JEG-1393 R5-OP-02: the inputs behind availability, the starter line, the spread rate and the DDF weights, at
         the reader's setting, so the worked rows can print their derivation. */
      family: vsrc.family || null, byeShare: finite(lp.bye), missRate: finite(lineup.m), confidence: finite(lp.projection_confidence),
      chartSpread: vsrc.family === 'chart' && cs ? { rate: finite(cs.sigma_rel), band: finite(cs.band), starters: finite(cs.starters),
        rostered: finite(cs.rostered), players: finite(cs.players) } : null,
      starterLineParts: starterLineParts(ins, source, p.pos, posInfo),
      waiverLineParts: waiverLineParts(snap, source, p.pos, posInfo), leagueRostered: finite(posInfo.rostered),
      starterWeightInputs: weightInputs(vp, sg, p.pos, vsrc.family), fillInWeightInputs: weightInputs(vp, bg, p.pos, vsrc.family),
      allocationParts: allocationParts(vp, p.pos),
      fillPath: est ? est.path || null : null,
      sigmaRel: sigmaRel, sigmaFloor: sigmaFloor, sigma: sigma,
      /* R4-OP-03 / R4-OP-09: how many league allocations the engine averages, and the averaged total value above
         waivers the value-pie factor divides (vorpFactor = pie ÷ surplusTotal in each allocation). */
      allocations: Array.isArray(vp.allocationMix) && vp.allocationMix.length ? vp.allocationMix.length : 1,
      surplusTotal: finite(vsrc.surplusTotal),
      source: source, key: String(key), pos: p.pos, estimated: Boolean(p.estimated), role: p.role || null,
      published: finite(p.native), waiver: finite(posInfo.waiver), starterLine: finite(posInfo.starterLine),
      availability: finite(posInfo.avail), aboveWaivers: finite(p.vorp), startWorthy: finite(p.startWorthy),
      lineupShare: finite(p.lineupShare), starterPart: finite(p.starterSlice), fillInPart: finite(p.benchSlice),
      starterRate: finite(rates[p.pos + '|starter']), fillInRate: finite(rates[p.pos + '|bench']),
      adjusted: finite(p.adjusted),
      aboveWaiversPie: finite(p.vorpDisplay), vorpFactor: finite(vsrc.vorpFactor), fillInChance: fill,
      starterBudget: budget(sg), fillInBudget: budget(bg), starterWeight: finite(W[sg]), fillInWeight: finite(W[bg]),
      starterGroupTotal: finite(groups[sg]), fillInGroupTotal: finite(groups[bg]),
      starterMoved: Boolean(movedGroups[sg]), fillInMoved: Boolean(movedGroups[bg]), pie: finite(vp.pie)
    };
  }
  /* The starter line's two players (value-model.js VP-2.5: the midpoint of the last starter and the first non-starter on
     the source's filled-in list, never below the waiver line), for each starter count the league allocations give the
     position, with the share of the allocations that have it. The list is the engine's own order (rank). */
  function starterLineParts(ins, source, pos, posInfo) {
    var vp = ins.valuePipeline || {};
    var ps = (ins.players && ins.players[source]) || {};
    var work = Object.keys(ps).filter(function (k) { return ps[k].pos === pos && finite(ps[k].rank) !== null && finite(ps[k].native) !== null; })
      .sort(function (a, b) { return ps[a].rank - ps[b].rank; }).map(function (k) { return { key: k, value: ps[k].native }; });
    var mix = Array.isArray(vp.allocationMix) && vp.allocationMix.length ? vp.allocationMix : [{ weight: 1, allocation: vp.allocation }];
    var byS = {}, total = 0;
    mix.forEach(function (m) {
      var a = m.allocation && m.allocation[pos], S = a ? finite(a.starters) : null, wt = finite(m.weight);
      if (S === null || wt === null) return;
      byS[S] = (byS[S] || 0) + wt; total += wt;
    });
    var waiver = finite(posInfo.waiver);
    if (!total || waiver === null) return null;
    var groups = Object.keys(byS).map(Number).sort(function (a, b) { return b - a; }).map(function (S) {
      if (S <= 0 || work.length < S) return { starters: S, share: byS[S] / total, last: null, next: null, line: waiver, floored: true };
      var last = work[S - 1], next = work.length > S ? work[S] : null;
      var mid = next ? (last.value + next.value) / 2 : last.value;
      return { starters: S, share: byS[S] / total, last: last, next: next, mid: mid, line: Math.max(mid, waiver), floored: mid < waiver };
    });
    var line = groups.reduce(function (t, g) { return t + g.share * g.line; }, 0);
    return { groups: groups, line: line, waiver: waiver };
  }
  /* JEG-1393 R6-OP-01: where the waiver line comes from (VP-2.3: a chart reads the player at the first seat past the
     rostered count, work[W]; a projection the mean of the 7 around it). Read once per snapshot from each league
     allocation's own run (TradeValueCurveHarness.runPipelineWith, read-only). A league whose waiver line follows a
     replacement player's own row has no derivation. */
  function allocationRuns(snap) {
    if (snap._allocRuns !== undefined) return snap._allocRuns;
    var H = window.TradeValueCurveHarness, vp = (snap.inspection && snap.inspection.valuePipeline) || {};
    var mix = Array.isArray(vp.allocationMix) && vp.allocationMix.length ? vp.allocationMix : null;
    var runs = null;
    try {
      if (!mix || mix.length === 1) runs = [{ weight: 1, res: null, allocation: mix ? mix[0].allocation : vp.allocation }];
      else if (H && H.runPipelineWith) runs = mix.map(function (m) { return { weight: m.weight, res: H.runPipelineWith({ seatAllocation: m.allocation }), allocation: m.allocation }; });
    } catch (e) { runs = null; }
    snap._allocRuns = runs;
    return runs;
  }
  function waiverLineParts(snap, source, pos, posInfo) {
    var ins = snap && snap.inspection, waiver = finite(posInfo.waiver);
    if (!ins || waiver === null) return null;
    var vsrc = (ins.valuePipeline && ins.valuePipeline.sources && ins.valuePipeline.sources[source]) || {};
    var family = vsrc.family || null;
    var runs = allocationRuns(snap);
    if (!runs) return null;
    var reads = [];
    for (var j = 0; j < runs.length; j++) {
      var r = runs[j];
      /* One allocation and no rerun: the inspection itself is that allocation's run. */
      var src = r.res ? (r.res.sources || {})[source] : { players: ins.players[source], positions: vsrc.positions };
      var P = src && src.positions && src.positions[pos];
      if (!P || P.bench_basis === 'above_replacement' || finite(P.waiver) === null) return null;
      var ps = src.players || {};
      var work = Object.keys(ps).filter(function (k) { return ps[k].pos === pos && finite(ps[k].rank) !== null && finite(ps[k].native) !== null; })
        .sort(function (a, b) { return ps[a].rank - ps[b].rank; });
      var a = r.allocation && r.allocation[pos];
      var W = finite(P.replacement) !== null ? P.replacement : a ? finite(a.rostered) : finite(P.rostered);
      if (W === null) return null;
      var read = { weight: finite(r.weight) || 0, rostered: W, listed: work.length, waiver: P.waiver };
      if (work.length > W) {
        if (family === 'projection') {
          read.lo = Math.max(0, W - 3) + 1; read.hi = Math.min(work.length, W + 4);
        } else {
          read.key = work[W]; read.value = ps[work[W]].native; read.estimated = Boolean(ps[work[W]].estimated);
        }
      } else if (work.length) {
        read.short = true; read.key = work[work.length - 1]; read.value = ps[read.key].native;
      } else return null;
      reads.push(read);
    }
    var tot = reads.reduce(function (t, x) { return t + x.weight; }, 0);
    if (!tot) return null;
    var heavy = reads.reduce(function (h, x) { return x.weight > h.weight ? x : h; }, reads[0]);
    var line = reads.reduce(function (t, x) { return t + x.weight * x.waiver; }, 0) / tot;
    return { family: family, reads: reads, heavy: heavy, line: line, waiver: waiver, allocations: reads.length };
  }
  /* One group's DDF weight and the included sources' own shares it averages (value-model.js VP-4, ES-15.1: each source
     counts where it has weights and players at the position; held sources are in the included set). */
  /* R7-OP-03: the league allocations at the reader's setting for one position (value-model.js vpAllocate with fractional
     flex and bench seats: allocationMix, each a whole split of the seats with a weight, and allocationExpected, their
     weighted mean). Heaviest first. */
  function allocationParts(vp, pos) {
    var mix = Array.isArray(vp.allocationMix) && vp.allocationMix.length ? vp.allocationMix : vp.allocation ? [{ weight: 1, allocation: vp.allocation }] : null;
    if (!mix) return null;
    var F = ['dedicated', 'superflex', 'flex', 'bench', 'starters', 'rostered'];
    var list = mix.map(function (m) {
      var a = m.allocation && m.allocation[pos];
      if (!a) return null;
      var o = { weight: finite(m.weight) };
      F.forEach(function (f) { o[f] = finite(a[f]); });
      return o.weight === null || o.starters === null || o.rostered === null ? null : o;
    }).filter(Boolean).sort(function (a, b) { return b.weight - a.weight; });
    if (!list.length) return null;
    var e = vp.allocationExpected && vp.allocationExpected[pos], expected = null;
    if (e) { expected = {}; F.forEach(function (f) { expected[f] = finite(e[f]); }); }
    return { list: list, expected: expected };
  }
  /* JEG-1569 (VP-4.6): on the charts-only split DDF Value's weights W average the included trade charts only, and
     a projection is priced on W_proj, the same average over the included projections. null = every included source. */
  function splitFamily(vp, sourceFamily) {
    if (!vp || vp.ddfSplit !== 'charts') return null;
    return sourceFamily === 'projection' && vp.ddfWeightsProjections ? 'projection' : 'chart';
  }
  function groupMean(vp, group, pos, family) {
    var srcs = vp.sources || {};
    var rows = (vp.included || []).filter(function (s) {
      var o = srcs[s];
      return o && (!family || o.family === family) && o.weights && finite(o.weights[group]) !== null && !(o.positions && o.positions[pos] && o.positions[pos].method === 'no_players');
    }).map(function (s) { return { source: s, label: LABELS[s] || s, share: srcs[s].weights[group] }; });
    return rows.length ? { rows: rows, mean: rows.reduce(function (t, r) { return t + r.share; }, 0) / rows.length } : null;
  }
  var ROLES = ['starter', 'bench'];
  var POS4 = ['QB', 'RB', 'WR', 'TE'];
  /* R7-CX-01: each DDF weight's derivation, from the engine's own inputs (value-model.js vpWeightsOver, ES-15.1, JEG-1366).
     Default (JEG-1569): the mean of the included charts' own shares, renormalized over the 8 groups; "all" split: of
     every included source's. With two or more QB slots and no superflex, QB is the mean of the included projections' QB
     shares (held ones too), and the rest keep their relative shares. Saved position shares come last (VP-4). The page
     prints the derivation only when it reproduces the engine's weight. */
  function twoQbRule(vp) {  /* off on the charts-only split (JEG-1569 decision 4) */
    var st = vp.setting || {}, slots = st.slots || {};
    return Math.floor(Number(slots.QB) || 0) >= 2 && !(Number(st.superflex) > 0) && vp.ddfSplit !== 'charts';
  }
  function weightModel(vp, family) {
    var srcs = vp.sources || {}, means = {}, total = 0;
    POS4.forEach(function (p) { ROLES.forEach(function (role) { var g = p + '|' + role, m = groupMean(vp, g, p, family); means[g] = m; total += m ? m.mean : 0; }); });
    var base = {}, two = null;
    POS4.forEach(function (p) { ROLES.forEach(function (role) { var g = p + '|' + role; base[g] = means[g] && total > 0 ? means[g].mean / total : 0; }); });
    if (twoQbRule(vp)) {
      var projs = (vp.included || []).filter(function (s) {
        var o = srcs[s];
        return o && o.family === 'projection' && o.weights && finite(o.weights['QB|starter']) !== null && !(o.positions && o.positions.QB && o.positions.QB.method === 'no_players');
      });
      if (projs.length) {
        var q = {};
        ROLES.forEach(function (role) { q[role] = projs.reduce(function (t, s) { return t + srcs[s].weights['QB|' + role]; }, 0) / projs.length; });
        var restRaw = 0;
        ['RB', 'WR', 'TE'].forEach(function (p) { ROLES.forEach(function (role) { restRaw += means[p + '|' + role] ? means[p + '|' + role].mean : 0; }); });
        var remainder = 1 - q.starter - q.bench;
        two = { projections: projs, qbStarter: q.starter, qbBench: q.bench, remainder: remainder, restRaw: restRaw };
        POS4.forEach(function (p) { ROLES.forEach(function (role) {
          var g = p + '|' + role;
          base[g] = p === 'QB' ? q[role] : means[g] && restRaw > 0 ? means[g].mean * remainder / restRaw : 0;
        }); });
      }
    }
    var shares = vp.setting && vp.setting.position_shares && typeof vp.setting.position_shares === 'object' ? vp.setting.position_shares : null;
    /* JEG-1616 (VP-4.6): the projections' split is scaled by share / the charts' own share, then renormalized. */
    var charts = shares && family === 'projection' ? weightModel(vp, 'chart').base : null, ref = charts || base;
    var final = {}, ownShare = {}, sum = 0;
    POS4.forEach(function (p) {
      var sh = shares ? finite(shares[p]) : null, bt = ref[p + '|starter'] + ref[p + '|bench'];
      ownShare[p] = bt;
      ROLES.forEach(function (role) { var g = p + '|' + role; final[g] = sh !== null && bt > 0 ? base[g] * sh / bt : base[g]; sum += final[g]; });
    });
    if (charts && sum > 0) Object.keys(final).forEach(function (g) { final[g] /= sum; });
    return { means: means, total: total, base: base, two: two, shares: shares, final: final, scaled: charts ? { chartShare: ownShare, sum: sum } : null };
  }
  function weightInputs(vp, group, pos, sourceFamily) {
    var family = splitFamily(vp, sourceFamily);
    var m = groupMean(vp, group, pos, family);
    var Wset = family === 'projection' ? vp.ddfWeightsProjections : vp.ddfWeights;
    var W = Wset ? finite(Wset[group]) : null;
    if (!m || W === null) return null;
    var M = weightModel(vp, family), srcs = vp.sources || {}, role = group.split('|')[1];
    var sh = M.shares ? finite(M.shares[pos]) : null;
    /* The 2-QB rescale and saved shares are ratios, applied in each league allocation and then averaged, so the
       derivation from the averaged source shares lands close to the engine's weight, not on it (about 1e-5 here). */
    var gap = Math.abs(M.final[group] - W);
    var out = { rows: m.rows, mean: m.mean, weight: W, total: M.total, base: M.base[group], computed: M.final[group],
      verified: gap <= 5e-4, exact: gap <= 5e-6, split: family ? family + 's' : 'all' };
    if (M.two) {
      out.twoQb = { projections: M.two.projections.map(function (s) { return { source: s, label: LABELS[s] || s, share: srcs[s].weights['QB|' + role] }; }),
        qbStarter: M.two.qbStarter, qbBench: M.two.qbBench, remainder: M.two.remainder, restRaw: M.two.restRaw };
    }
    if (sh !== null) out.shares = { share: sh, baseStarter: M.base[pos + '|starter'], baseBench: M.base[pos + '|bench'],
      chartShare: M.scaled ? M.scaled.chartShare[pos] : null, scaledSum: M.scaled ? M.scaled.sum : null };
    return out;
  }
  /* How each filled-in player at a source got his estimate (value-model.js estimateFor: "peers" = scaled from the other
     charts, "curve" = the chart's own values against projected points), counted over the given positions. */
  function fillMethods(snap, source, positions) {
    var vsrc = snap && snap.inspection && snap.inspection.valuePipeline && snap.inspection.valuePipeline.sources && snap.inspection.valuePipeline.sources[source];
    if (!vsrc || !vsrc.positions) return null;
    var out = { peers: 0, curve: 0, other: 0 };
    positions.forEach(function (pos) {
      var e = (vsrc.positions[pos] && vsrc.positions[pos].estimates) || {};
      Object.keys(e).forEach(function (k) { var path = e[k] && e[k].path; out[path === 'peers' || path === 'curve' ? path : 'other'] += 1; });
    });
    return out;
  }
  function buildUpSources() {
    var S = window.DDFAuditSource;
    return S ? S.SOURCES.map(function (s) { return { key: s.key, label: LABELS[s.key] || s.label, family: s.family }; }) : [];
  }

  /* A source's own page, from the bundle (sources.<key>.url, else .source_url); same position swap as audit-source.js. */
  function sourceUrl(key, position) {
    var snap = window.TradeValueProductData && window.TradeValueProductData.getSnapshot ? window.TradeValueProductData.getSnapshot() : null;
    var src = snap && snap.sources && snap.sources[key];
    var url = src && (src.url || src.source_url);
    if (typeof url !== 'string' || !/^https?:\/\//.test(url)) return '';
    var pos = ['QB', 'RB', 'WR', 'TE'].indexOf(position) >= 0 ? position : 'QB';
    if (key === 'cbsros') return url.replace('/QB/', '/' + pos + '/');
    if (key === 'razzball') return url.replace('-qb-', '-' + pos.toLowerCase() + '-');
    return url;
  }

  /*</private>*//*<public>function snapshot() {
    var E = engine();
    var C = E.controls();
    var settings = currentSettings(C);
    var meta = (E.meta && E.meta()) || {};
    var players = [];
    C.getAllRows().forEach(function (row) {
      var overridden = row.valueOverride !== undefined && row.valueOverride !== null;
      var ddf = finite(row.ddfPipelineValue);
      if (ddf === null) return;
      players.push({
        player_key: row.player_key, name: row.name, pos: row.pos, team: row.team || '',
        ddf: ddf, tier: row.ddfTier || null, vaw: finite(row.vaw),
        override: overridden ? finite(row.values && row.values.ddf_value) : null,
        overrideSet: overridden
      });
    });
    players.sort(function (a, b) { return b.ddf - a.ddf || a.player_key - b.player_key; });
    players.forEach(function (p, i) { p.rank = i + 1; });
    return {
      settings: settings,
      meta: { week: meta.week === undefined ? null : meta.week, asOf: meta.asOf ? String(meta.asOf).slice(0, 10) : null, build: meta.buildTag || null, builtAt: meta.builtAt || null, ddfBasis: meta.ddfBasis || null },
      players: players,
      overrides: players.filter(function (p) { return p.overrideSet; }).length
    };
  }

  </public>*//* Settings checked on this page apply to this page only: the engine's own setters with publish off, never
     DDF.engine.apply (which saves them as the reader's league). With no settings the engine keeps the reader's
     saved league, which ddf-engine.js applied before `ready` resolved. */
  /*<public>var appliedKey = null, pending = 0;
  function whenReady(E) {
    return new Promise(function (resolve, reject) {
      var off = null;
      var check = function () {
        var st = E.status ? E.status().state : 'ready';
        if (st === 'working') return false;
        if (off) off();
        if (st === 'ready') resolve(); else reject(new Error('no values for these settings'));
        return true;
      };
      if (!check()) off = E.on(check);
    });
  }
  </public>*/function applyHere(C, s) {
    /*<private>*/if (s.scoring) C.setScoring(s.scoring, false);
    if (s.teams) C.setTeams(Number(s.teams), false);
    if (s.roster) Object.keys(s.roster).forEach(function (k) { C.setRosterSpot(k, s.roster[k], false); });/*</private>*//*<public>var st = C.getState(), r = C.getRosterShape(), want = {}, roster = {};
    if (s.scoring && s.scoring !== st.scoring) want.scoring = s.scoring;
    if (s.teams && Number(s.teams) !== Number(st.teams)) want.teams = Number(s.teams);
    if (s.roster) Object.keys(s.roster).forEach(function (k) { if (Number(s.roster[k]) !== Number(r[k])) roster[k] = Number(s.roster[k]); });
    if (Object.keys(roster).length) want.roster = roster;
    var key = JSON.stringify(want);
    if (key === '{}') { appliedKey = null; return; }
    if (key === appliedKey) return;
    appliedKey = key;
    C.setLeague(want);</public>*/
  }
  /* Learn explains the default DDF Value (the four-chart mean), so a reader's own value basis is set aside on this
     page only (publish off; ddf-engine.js keeps it saved) and named in the page's notes. */
  function readerBasisLabel(E) {
    var rec = E.basis ? E.basis() : null;
    if (!rec || !rec.mode || rec.mode === 'default') return null;/*<private>*/
    if (rec.mode === 'single') return (LABELS[rec.source] || rec.source) + ' only';
    return 'a blend of ' + (rec.sources || []).map(function (s) { return LABELS[s] || s; }).join(', ');/*</private>*/
  }
  function pinDefaultBasis(C) {
    var b = C.getBasis ? C.getBasis() : null;
    if (b && b.isDefault === false) C.setBasis(null, false);
  }
  /* JEG-1774: when assets/comparison-sources-data.json cannot be fetched, the engine never becomes ready and
     ddf-engine.js gives up only after a minute. product-data.js (JEG-1774) exposes `detailFailed`, a Promise
     that rejects the moment the detail asset has exhausted all its attempts. We race it against E.ready so the
     error box appears immediately — no polling timer, no multiple-timer risk from repeated load() calls. */
  function readyOrDataFailure(ready) {
    var P = window.TradeValueProductData;
    var fail = P && P.detailFailed ? P.detailFailed : null;
    return fail ? Promise.race([ready, fail]) : ready;
  }
  /* JEG-2205: after a load() that failed because there was no engine yet: fn runs once when it comes, and load() works. */
  var cameLate = false;
  function onArrival(fn) {
    boot().then(function (E) {
      if (E.arrived && !(E.controls && E.controls())) E.arrived.then(function () { cameLate = true; fn(); });
    }, function () { /* no engine */ });
  }
  function load(settings) {
    /*<public>pending += 1;
    var done = function (v) { pending -= 1; return v; }, fail = function (e) { pending -= 1; throw e; };
    </public>*/return boot().then(function (E) { return cameLate ? E.arrived : readyOrDataFailure(E.ready); }).then(function (C) {
      var E = engine();
      C = E.controls() || C;
      pinDefaultBasis(C);
      if (settings) applyHere(C, settings);/*<public> else { appliedKey = null; E.endVisit(); }</public>*/
      /*<private>*/var snap = snapshot();
      snap.readerBasis = readerBasisLabel(E);
      return snap;/*</private>*//*<public>return whenReady(E).then(function () {
        var snap = snapshot();
        snap.readerBasis = readerBasisLabel(E);
        return snap;
      });</public>*/
    })/*<public>.then(done, fail)</public>*/;
  }

  window.DDFLearnEngine = {
    /*<private>*/CHARTS: CHARTS, LABELS: LABELS, /*</private>*/SCORING_LABEL: SCORING_LABEL,
    load: load, snapshot: snapshot, /*<private>*/health: health, buildUp: buildUp, worked: worked, fillMethods: fillMethods, buildUpSources: buildUpSources, sourceUrl: sourceUrl,/*</private>*/
    rosterLabel: rosterLabel, boot: boot, onArrival: onArrival,
    onRebuild: /*<private>*/function (fn) { var E = engine(); if (E && E.on) E.on(fn); else pendingRebuild.push(fn); }/*</private>*//*<public>function (fn) {
      var settled = function () { var E = engine(); if (!pending && !(E.status && E.status().state === 'working')) fn(); };
      var E = engine();
      if (E && E.on) E.on(settled); else pendingRebuild.push(settled);
    }</public>*/
  };

  /* JEG-2432: numbers scripts (numbers.js, audit-pie.js, audit-source.js) are stripped from the <head> by
     build_root_pages.py and load on demand when the Numbers tab is needed.  This stub lets learn.html call
     DDFNumbers.prefetch() before those scripts land, and wires the tab's interaction events so a click or
     hashchange before the idle prefetch starts loading immediately.  When numbers.js finishes loading it
     replaces this object with its full implementation. */
  /*<private>*/(function () {
    var isNumbersHash = function () { return /^#numbers(\/|\?|$)/.test(location.hash); };
    var numbersLoading = null;
    function loadScript(src) {
      return new Promise(function (resolve, reject) {
        var s = document.createElement('script');
        s.src = src;
        s.onload = resolve;
        s.onerror = function () { reject(new Error('could not load ' + src)); };
        document.head.appendChild(s);
      });
    }
    function versionSuffix() {
      var m = document.querySelector('script[src*="learn-engine.js"]');
      var v = m && /[?&]v=([^&]+)/.exec(m.getAttribute('src') || '');
      return v ? '?v=' + v[1] : '';
    }
    /* On failure, clear numbersLoading so the next click or hashchange retries rather than replaying the
       rejected promise forever.  Re-throw so callers that need to show an error can catch it. */
    function loadAll() {
      if (numbersLoading) return numbersLoading;
      var tag = versionSuffix();
      /* Load audit-pie and audit-source first; numbers.js init() reads DDFAuditSource for the Source build-up tab. */
      numbersLoading = loadScript('v2/audit-pie.js' + tag)
        .then(function () { return loadScript('v2/audit-source.js' + tag); })
        .then(function () { return loadScript('learn/numbers/numbers.js' + tag); })
        .catch(function (err) { numbersLoading = null; throw err; });
      return numbersLoading;
    }
    /* Show the Numbers panel error message using the existing #nx-error element.
       The text "The live numbers could not be loaded. Reload the page to try again." already covers script
       load failures; no new visible copy is added. */
    function showLoadError() {
      var panel = document.getElementById('panel-numbers');
      var err = document.getElementById('nx-error');
      if (panel) panel.hidden = false;
      if (err) err.hidden = false;
    }
    if (!window.DDFNumbers) {
      var stub = {
        isNumbersHash: isNumbersHash,
        snapshot: function () { return null; },
        /* warmNumbers() in learn.html calls prefetch() on idle; catch the rejection here so it stays handled. */
        prefetch: function () {
          return loadAll()
            .then(function () {
              /* numbers.js has replaced window.DDFNumbers with its full object; call the real prefetch(). */
              if (window.DDFNumbers !== stub) {
                var pf = window.DDFNumbers.prefetch;
                if (typeof pf === 'function') return pf();
              }
            })
            .catch(function () { /* silent for background prefetch — no UI interruption */ });
        }
      };
      window.DDFNumbers = stub;
      /* Wire early-click triggers so a reader who reaches for the Numbers tab before the idle prefetch fires
         still gets the scripts loading (and sees the error box if that load fails).
         Keyboard navigation between tabs is wired by numbers.js init(); it works as soon as scripts land. */
      function onUserTrigger() { loadAll().catch(showLoadError); }
      function onHashChange() { if (isNumbersHash()) loadAll().catch(showLoadError); }
      function wireTriggers() {
        var tab = document.getElementById('tab-numbers');
        if (tab) {
          ['pointerenter', 'focus', 'touchstart', 'click'].forEach(function (ev) {
            tab.addEventListener(ev, onUserTrigger, { passive: true });
          });
        }
        window.addEventListener('hashchange', onHashChange);
      }
      /* For a direct #numbers deep link or a pre-DOM hashchange, start loading immediately. */
      if (isNumbersHash()) {
        if (document.readyState === 'loading') {
          document.addEventListener('DOMContentLoaded', function () { loadAll().catch(showLoadError); wireTriggers(); }, { once: true });
        } else {
          loadAll().catch(showLoadError);
          wireTriggers();
        }
      } else {
        if (document.readyState === 'loading') {
          document.addEventListener('DOMContentLoaded', wireTriggers, { once: true });
        } else {
          wireTriggers();
        }
      }
    }
  })();/*</private>*/
})();
