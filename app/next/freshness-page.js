/* Source freshness page: renders DDF.freshness.summarize() (site.js) from modules/comparison-chain-status.json. */
(function(){
  function el(tag, cls, text){ var e = document.createElement(tag); if(cls) e.className = cls; if(text !== undefined) e.textContent = text; return e; }
  function fmt(iso, withTime){
    if(!iso) return 'Not reported';
    var dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(iso);
    var d = new Date(dateOnly ? iso + 'T12:00:00Z' : iso);
    if(isNaN(d.getTime())) return 'Not reported';
    var opt = dateOnly ? {timeZone:'UTC', month:'short', day:'numeric'}
      : {timeZone:'America/Chicago', month:'short', day:'numeric', hour:'numeric', minute:'2-digit'};
    var s = d.toLocaleString('en-US', opt);
    return dateOnly || !withTime ? s : s + ' CT';
  }
  /* JEG-2102: what DDF Value averages this week, from the build's own answer (answers/data/grid.json ddf_basis). Unknown
     or unreadable: null, and the page claims neither. */
  function loadBasis(){
    return fetch('answers/data/grid.json', {credentials:'omit'}).then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); })
      .then(function(j){ return (j && j.ddf_basis) || null; }).catch(function(){ return null; });
  }
  var CHARTS = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc'];
  var PROJ = ['espn', 'cbsros', 'razzball'];
  /* JEG-2278: projection sources missing from DDF Value's shown week when on projections mode.
     Mirrors weekState: every row still in DDF Value counts toward the majority (final sources
     included; final charts leave through their red holds). Only projection sources are flagged.
     A source with no known week counts in total but not on newest. */
  function projMissing(sum){
    if(!sum) return [];
    /* Only an amber fidelity hold keeps a source in DDF Value; every other hold takes it out. */
    var eligible = sum.rows.filter(function(r){ return !r.iH || (r.hd.hold_severity === 'amber' && /^fidelity:/.test(r.hd.reason || '')); });
    if(!eligible.length) return [];
    var newest = eligible.reduce(function(m,r){ return r.served !== null && r.served > m ? r.served : m; }, 0);
    if(!newest) return [];
    var onNewest = eligible.filter(function(r){ return r.served === newest; }).length;
    if(onNewest * 2 <= eligible.length) return []; /* <=half on newer: site still on old week */
    return eligible.filter(function(r){ return PROJ.indexOf(r.key) >= 0 && r.served !== null && r.served !== newest; }).map(function(r){ return r.key; });
  }
  /* JEG-2381: one star's number from this source is very low. It is a label only. With no other projection to compare
     with, the check used its own fixed range. renderBasis adds that the source still counts, where that is true. */
  function lowStarText(r){
    var star = r.iH && r.hd.hold_severity === 'amber' && r.hd.low_star;
    if(!star) return '';
    return r.label + '\'s number for ' + star.name + ' is far below ' + (star.band_source === 'fallback' ? 'what we expect for him.' : 'the other projections.');
  }
  function renderBasis(basis, sum){
    var on = basis === 'projections', line = document.getElementById('fresh-basis');
    line.textContent = on ? 'Right now DDF Value uses only the projections, because too few trade charts are still publishing.' : '';
    line.hidden = !on;
    if(!on) return;
    var missing = projMissing(sum);
    /* JEG-2381: on trade charts DDF Value averages no projection, and a divergence review can leave a source out. */
    sum.rows.forEach(function(r){
      var note = document.querySelector('#fresh-list .fresh-item[data-source="' + r.key + '"] [data-note="low-star"]');
      if(note && missing.indexOf(r.key) < 0 && !r.hd.excluded) note.textContent += ' ' + r.label + ' still counts in DDF Value.';
    });
    Array.prototype.forEach.call(document.querySelectorAll('#fresh-list .fresh-item'), function(li){
      var src = li.getAttribute('data-source');
      if(CHARTS.indexOf(src) >= 0 || missing.indexOf(src) >= 0) li.appendChild(el('p', 'fresh-reason', 'Not in DDF Value right now.'));
    });
  }
  function render(sum){
    var dot = document.getElementById('fresh-sum-dot'), t = document.getElementById('fresh-sum-t'), s = document.getElementById('fresh-sum-s');
    var list = document.getElementById('fresh-list'), checked = document.getElementById('fresh-checked');
    list.textContent = '';
    if(!sum){
      dot.removeAttribute('data-state'); dot.setAttribute('aria-hidden', 'true');
      t.textContent = 'Freshness status is not available right now';
      s.textContent = ' Try again in a few minutes.';
      checked.textContent = '';
      return;
    }
    var label = DDF.freshness.dotLabel(sum);
    dot.setAttribute('data-state', sum.state); dot.setAttribute('role', 'img'); dot.setAttribute('aria-label', label); dot.removeAttribute('aria-hidden');
    t.textContent = label;
    s.textContent = ' ' + sum.fresh + ' of ' + sum.total + ' are on ' + (sum.expected ? 'Week ' + sum.expected : 'the newest week') + '.'
      /* JEG-2109: projections are final by the calendar; their publishers have not stopped. */
      + (sum.rows.some(function(r){ return r.final && /^(espn|cbsros|razzball)$/.test(r.key); }) ? ' ' + sum.final + ' are final for the season.' : sum.final ? ' ' + sum.final + (sum.final === 1 ? ' has' : ' have') + ' stopped publishing for the season (final).' : '');
    sum.rows.forEach(function(r){
      var li = el('li', 'fresh-item'); li.setAttribute('data-source', r.key);
      var head = el('div', 'fresh-head'); head.appendChild(el('h2', '', r.label));
      var chip = el('span', 'fresh-chip'); chip.setAttribute('data-fresh', r.final ? 'final' : (r.fresh ? 'yes' : (r.stale ? 'stale' : 'no')));
      chip.textContent = r.final ? 'Final: Week ' + r.finalWeek : (r.fresh ? 'Fresh' : (r.stale ? 'Stale' : 'Behind'));
      head.appendChild(chip); li.appendChild(head);
      var dl = el('dl', 'fresh-facts');
      [['Data is on', r.served === null ? 'Not reported' : 'Week ' + r.served],
       ['Newest expected', r.final ? (/^(espn|cbsros|razzball)$/.test(r.key) ? 'None, final for the season' : 'None, season over') : (r.expected === null ? 'Not reported' : 'Week ' + r.expected)],
       ['Last updated', fmt(r.updated, true)]].forEach(function(f){
        var d = el('div'); d.appendChild(el('dt', '', f[0])); d.appendChild(el('dd', '', f[1])); dl.appendChild(d);
      });
      li.appendChild(dl);
      if(r.reason){ var p = el('p', 'fresh-reason', r.reason); p.setAttribute('data-stale', r.stale ? 'yes' : 'no'); li.appendChild(p); }
      var low = lowStarText(r);
      if(low){ var note = el('p', 'fresh-reason', low); note.setAttribute('data-note', 'low-star'); li.appendChild(note); }
      list.appendChild(li);
    });
    checked.textContent = sum.runAt ? 'Status checked ' + fmt(sum.runAt, true) + '. It refreshes whenever the site data updates.' : '';
  }
  function go(){ DDF.freshness.load().then(function(sum){ render(sum); return loadBasis().then(function(basis){ renderBasis(basis, sum); }); }); }
  if(window.DDF && DDF.freshness) go(); else window.addEventListener('load', go);
})();
