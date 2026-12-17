// Exact Next adapter/UI contract. The shipped weekState computes the
// offered/default views; a fake engine transports that result without prices.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname, '..');
const source = name => fs.readFileSync(path.join(root, 'app/next', name), 'utf8');
const model = require(process.env.DDF_VALUE_MODEL || path.join(root, 'app/trade-value-chart/assets/value-model.js'));
const keys = ['cbs', 'usatoday', 'fantasypros', 'fantasycalc', 'espn', 'cbsros', 'razzball'];
const memoryKey = 'ddf:values:week', legacyMemoryKey = 'ddf.valuesWeek';

function store(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {map, getItem: k => map.get(k) ?? null,
    setItem: (k, v) => map.set(k, String(v)), removeItem: k => map.delete(k)};
}

async function start(pathname, fresh, settings = {}) {
  let at = 0, chosen = null;
  const stack = [{url: new URL(pathname, 'https://ddf.example'), state: null}];
  const fired = {}, applied = [];
  const history = {
    get state() { return stack[at].state; },
    replaceState(s, _, url) { stack[at] = {state:s, url:new URL(url, stack[at].url)}; },
    pushState(s, _, url) { stack.splice(at + 1); stack.push({state:s,url:new URL(url, stack[at].url)}); ++at; },
  };
  const C = {
    isReady: () => true, getState: () => ({scoring:'ppr',teams:12}), getRosterShape: () => ({}),
    getAllRows: () => [], setBasis() {},
    getWeekState() {
      // An engine hold is not passed to the week model, and cannot be reenabled by the adapter.
      const ws = model.weekState(keys.filter(k => k !== settings.hold)
        .map((source, i) => ({source, week:i < fresh ? 14 : 13})));
      const week = ws.transition && ws.weeks.includes(chosen) ? chosen : ws.default_week;
      return {...ws, week, selected:week !== ws.default_week};
    },
    setWeek(week, publish) { assert.equal(publish, false); applied.push(week); chosen = week; },
  };
  const window = {TradeValueCurveControls:C, addEventListener:(n, fn)=>{fired[n]=fn;}};
  const html = settings.html ?? (pathname.match(/^(?:https:\/\/[^/]+)?\/values(?:[.?#/]|$)/) ? source('values.html') : '');
  const sandbox = {window, document:{addEventListener(){},
    getElementById:id=>html.includes('id="'+id+'"')?{}:null}, get location() { return stack[at].url; },
    localStorage:store(), sessionStorage:settings.session || store(), history, URL, URLSearchParams, console, setTimeout};
  vm.runInNewContext(source('ddf-engine.js'), sandbox);
  const engine = window.DDF.engine;
  await engine.ready;
  return {engine, sandbox, applied, get url() { return stack[at].url; }, move(delta) {
    at += delta; if(fired.popstate)fired.popstate(); if(fired.hashchange)fired.hashchange();
  }, changeFragment(hash) {
    const url=new URL(stack[at].url);url.hash=hash;history.pushState(null,'',url);
    if(fired.hashchange)fired.hashchange();
  }};
}

function weekUI(instance, expected, late=false) {
  const nodes = {};
  const $ = id => nodes[id] ||= {dataset:{}, textContent:'', replaceChildren(...items) { this.items=items; },
    addEventListener(name, cb) { this[name]=cb; }};
  const text = source('values-chart.js');
  const start = text.indexOf('const WEEK_SOURCES='), end = text.indexOf('function syncChips()', start);
  assert(start >= 0 && end > start, 'Next week picker must be wired to the actual Values chart');
  const window = {TradeValueProductData:{getSourceFreshness:()=>({current_content_week:expected}),
    pastThursdayNoon:w=>w===expected&&late}};
  const sync = vm.runInNewContext(text.slice(start,end)+'\nsyncWeeks', {$, window, E:()=>instance.engine,document:{createElement:()=>({})}});
  sync(instance.engine.weekState());
  return nodes;
}

async function copyLink(instance) {
  const snippets = source('values-overrides.js').split('/* copy link with my overrides */')[1].split("\n$('ov-chat')")[0];
  const result = {}, elements = {
    'ov-copylink':{addEventListener(_, fn) {result.click=fn;}},
    'ov-share':{},
  };
  vm.runInNewContext(snippets, {$:key=>elements[key], E:()=>instance.engine, VL:()=>({
    formatBasisParam:()=>'test-basis',formatOvParam:()=>'test-override'
  }),location:instance.url,LINK_BUDGET:2000,navigator:{clipboard:{
    writeText:url=>{result.url=new URL(url);return Promise.resolve();}
  }}});
  result.click();
  await Promise.resolve();
  return result.url;
}

async function noStalePrior() {
  const chart=source('values-chart.js');
  const beginning=chart.indexOf(' let priorRequest=0;');
  const end=chart.indexOf(' return V0;',beginning);
  assert(beginning>=0&&end>beginning);
  const asks=[], listeners=[], painted=[], timer=[];
  const exports=vm.runInNewContext("let prior=null,priorState='loading'; "+chart.slice(beginning,end)+
    "; ({snapshot:()=>[prior,priorState]})",{
      V0:{}, E:()=>({priorWeek:()=>new Promise(resolve=>asks.push(resolve)),on:cb=>listeners.push(cb)}),
      load(){},syncChips(){},render(){},syncBasisNote(){},
      renderRisers(){painted.push('rendered');},document:{dispatchEvent(){}},CustomEvent:function(){},
      clearTimeout(){},setTimeout:cb=>timer.push(cb),
    });
  assert.equal(asks.length,1);
  listeners[0]();
  assert.equal(exports.snapshot()[0],null);
  assert.equal(exports.snapshot()[1],'loading');
  asks[0]({available:true,currentWeek:13}); // old request finishes before the debounce
  await Promise.resolve();
  assert.equal(exports.snapshot()[0],null);
  assert.equal(painted.length,1, 'old callback must not repaint a prior result');
  timer[0]();
  asks[1]({available:true,currentWeek:14});
  await Promise.resolve();
  assert.equal(exports.snapshot()[0].currentWeek,14);
  assert.equal(exports.snapshot()[1],'ok');
}

(async()=>{
 await noStalePrior();
 const session=store({[legacyMemoryKey]:'12'});
 const mixed=await start('/values?scaler=8#buy-sell?player=1&other=keep',2,{session});
 assert.equal(mixed.engine.weekState().week,13);
 assert.equal(mixed.engine.pickedWeek(),null);
 const initialUI=weekUI(mixed,14);
 assert.equal(initialUI['vweek-pick'].hidden,false);
 assert.equal(initialUI.vweek.value,'13');
 assert.equal(initialUI.vweek.items.length,2);
 assert(initialUI.vweek.items.some(o=>o.textContent==='Week 14 (2 of 7 sources)'));
 let updates=0;mixed.engine.on(()=>updates++);
 assert.equal(mixed.engine.chooseWeek(11),false);
 assert.equal(mixed.engine.chooseWeek(null),false);
 assert.deepEqual(mixed.applied,[]);
 assert.equal(mixed.engine.chooseWeek(14),true);
 assert.equal(mixed.engine.weekState().week,14);
 assert.equal(mixed.engine.weekState().views[14].sources.length,2);
 assert.equal(mixed.engine.weekState().views[14].missing_sources.length,5);
 assert.equal(session.map.get(memoryKey),'14');
 assert.equal(mixed.sandbox.localStorage.map.size,0);
 assert.equal(mixed.url.searchParams.get('wk'),'14');
 assert.equal(mixed.url.searchParams.get('scaler'),'8');
 assert.equal(mixed.url.hash,'#buy-sell?player=1&other=keep');
 assert.equal(updates,1);
 const selectedUI=weekUI(mixed,14,true);
 assert.match(selectedUI['vweek-text'].textContent,/Week 14 sources: CBS Sports, USA Today/);
 assert.match(selectedUI['vweek-text'].textContent,/Left out: .*FantasyPros.*No values carried forward/);
 assert.match(selectedUI['vweek-text'].textContent,/after Thursday noon CT/);
 assert.equal(selectedUI['vweek-stale'].hidden,false);
 const share=await copyLink(mixed);
 assert.match(share.hash,/#overrides\?valuecontext=1&wk=14&basis=test-basis&ov=test-override/);
 const opened=await start(share.href,2);
 assert.equal(opened.engine.weekState().week,14);
 assert.equal(opened.url.searchParams.get('wk'),'14','legacy override share becomes a stable Values week address');
 opened.changeFragment('#buy-sell?player=receiver');
 assert.equal(opened.engine.weekState().week,14,'switching tabs preserves the carried Values week');
 assert.equal((await start(mixed.url.href,2)).engine.weekState().week,14);
 assert.equal((await start('/values',2,{session})).engine.weekState().week,14);
 for(const route of ['find','waivers','build','team','explore']){
  const page=await start('/'+route+'?wk=14#demo?wk=14',2,{session,html:source(route+'.html')});
  assert.equal(page.engine.weekState().week,13,route+' ignores Values address/session state');
  assert.equal(page.engine.chooseWeek(14),false,route+' has no picker');
  assert.deepEqual(page.applied,[]);
  page.engine.applyVisit({week:14}); // existing deliberate visit path, not supplied by the new Values URL parser
  assert.equal(page.engine.weekState().week,14,route+' still accepts the existing applyVisit path');
  page.changeFragment('#result');
  assert.equal(page.engine.weekState().week,14,route+' Values hash listener must not reset the existing visit');
  assert.deepEqual(page.applied,[14]);
  assert.equal(session.map.get(memoryKey),'14');
 }
 const deliberate=await start('/values',2,{session:store()});
 deliberate.engine.applyVisit({week:14});
 deliberate.changeFragment('#buy-sell');
 assert.equal(deliberate.engine.weekState().week,14,'existing deliberate visit takes precedence over absent stored week');
 mixed.move(-1);
 assert.equal(mixed.engine.weekState().week,13, 'Back restores the earlier default');
 assert.equal(session.map.has(memoryKey),false,'Back to automatic clears the Values memory');
 assert.equal((await start('/values',2,{session})).engine.weekState().week,13,'fresh Values navigation cannot resurrect the old pick');
 mixed.move(1);
 assert.equal(mixed.engine.weekState().week,14, 'Forward restores the explicit pick');
 assert.equal(session.map.get(memoryKey),'14','Forward restores Values-only memory');
 assert.equal(session.map.get(legacyMemoryKey),'12','older /v2/ routes retain their own state');
 assert.equal(mixed.engine.chooseWeek(13),true);
 assert.equal(mixed.url.searchParams.has('wk'),false);
 assert.equal((await copyLink(mixed)).hash.includes('wk='),false);
 assert.equal(session.map.has(memoryKey),false);

 for(const wk of ['12','20','0','14.1','0xE','%2B14','']) {
  const variant=await start('/values?wk='+wk,2,{session:store({[memoryKey]:'14'})});
  assert.equal(variant.engine.weekState().week,13);
  assert.deepEqual(variant.applied,[]);
 }
 const clearLegacy=await start('/values#overrides?wk=14&basis=x',2);
 assert.equal(clearLegacy.engine.weekState().week,14);
 clearLegacy.engine.chooseWeek(13);
 assert.equal(clearLegacy.url.hash,'#overrides?basis=x');
 assert.equal(clearLegacy.url.searchParams.has('wk'),false);

 const none=await start('/values?wk=14',0,{session:store({[memoryKey]:'14'})});
 assert.equal(none.engine.weekState().week,13);
 assert.equal(none.sandbox.sessionStorage.map.has(memoryKey),false);
 const noneUI=weekUI(none,14);
 assert.equal(noneUI['vweek-pick'].hidden,true);
 assert.match(noneUI['vweek-text'].textContent,/No eligible source has published Week 14/);
 const all=await start('/values?wk=13',7);
 assert.equal(all.engine.weekState().week,14);
 const allUI=weekUI(all,14,true);
 assert.equal(allUI['vweek-pick'].hidden,true);
 assert.equal(allUI['vweek-note'].hidden,true);
 const majority=await start('/values',4);
 assert.equal(majority.engine.weekState().week,14,'4/7 keeps the shared default rule');
 const equal=await start('/values',3,{hold:'razzball'});
 assert.equal(equal.engine.weekState().week,13,'explicit hold stays out and a tie stays on the older week');
 assert.equal(equal.engine.weekState().total,6);
 console.log('PASS Next eligible-only default, selection, native control/status, session, Back/Forward, share, and stale/out-of-window cases');
})().catch(e=>{console.error(e);process.exitCode=1});
