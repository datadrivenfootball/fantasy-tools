(()=>{

const $=id=>document.getElementById(id);
const E=()=>window.DDF&&window.DDF.engine;
const V=()=>window.DDFValues;
const VL=()=>window.DDFValueLink;
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const f1=v=>(typeof v==='number'&&isFinite(v))?v.toFixed(1):'—';
const sg=v=>(typeof v==='number'&&isFinite(v))?(Math.abs(v)<0.05?'±':v>0?'+':'−')+Math.abs(v).toFixed(1):'—';
const isAdj=e=>!!(e&&typeof e==='object'&&e.type==='adjustment');
const NEAR=4,LINK_BUDGET=1800;

const EPOS=['QB','RB','WR','TE'];
function syncBasisFromEngine(){}
let cur=null;let mode='absolute';let opts=[],act=-1;
const inp=$('ov-search'),list=$('ov-list');

function getAllPlayers(){const e=E();return e?e.players():[]}
function pRec(key){const e=E();return e&&key!=null?e.player(String(key)):null}

function openList(){
  if(!inp||!list)return;
  const q=inp.value.trim().toLowerCase();
  if(!q){list.innerHTML='<li class="none" role="option" aria-disabled="true" aria-selected="false">Search a player by name.</li>';list.hidden=false;inp.setAttribute('aria-expanded','true');act=-1;inp.removeAttribute('aria-activedescendant');return}
  const e=E();const oAll=e?e.overrides.all():{};
  opts=getAllPlayers().filter(p=>p.n.toLowerCase().includes(q)).slice(0,50);
  if(act>=opts.length)act=opts.length-1;
  list.innerHTML=opts.length?opts.map((p,i)=>`<li role="option" id="ov-o${i}" data-k="${esc(p.key)}" aria-selected="${i===act}"><span>${esc(p.n)} <span class="pos pos-${esc(p.pos)}">${esc(p.pos)}</span>${oAll[p.key]!=null?'<span class="ov-badge">Yours</span>':''}</span><small>DDF ${f1(p.ddf)}</small></li>`).join(''):'<li class="none" role="option" aria-disabled="true" aria-selected="false">No player matches.</li>';
  list.hidden=false;inp.setAttribute('aria-expanded','true');
  if(act>=0){inp.setAttribute('aria-activedescendant','ov-o'+act);const el=$('ov-o'+act);if(el)el.scrollIntoView({block:'nearest'})}else inp.removeAttribute('aria-activedescendant');
}

function closeList(){if(!list||!inp)return;list.hidden=true;inp.setAttribute('aria-expanded','false');inp.removeAttribute('aria-activedescendant');act=-1}

function pick(key){
  cur=key;const p=pRec(key);
  if(p&&inp)inp.value=p.n;closeList();
  const sv=$('ov-saved');if(sv)sv.hidden=true;
  renderEditor(false);const num=$('ov-num');if(num){num.focus();num.select()}
}

if(inp){
  inp.addEventListener('input',()=>{act=inp.value.trim()?0:-1;openList()});
  inp.addEventListener('click',()=>{if(list&&list.hidden)openList()});
  inp.addEventListener('keydown',e=>{
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();if(list.hidden){act=e.key==='ArrowDown'?0:opts.length-1;openList();return}
      const n=opts.length;if(!n)return;act=e.key==='ArrowDown'?(act+1)%n:(act-1+n)%n;openList()
    }else if(e.key==='Enter'){if(!list.hidden&&opts.length){e.preventDefault();pick(opts[Math.max(0,act)].key)}}
    else if(e.key==='Escape'){if(!list.hidden){e.preventDefault();e.stopPropagation();closeList()}}
  });
  inp.addEventListener('blur',()=>setTimeout(()=>{if(document.activeElement!==inp)closeList()},150));
}
if(list){
  list.addEventListener('mousedown',e=>e.preventDefault());
  list.addEventListener('click',e=>{const li=e.target.closest('li[data-k]');if(li)pick(li.dataset.k)});
}

function readNum(){const s=($('ov-num')&&$('ov-num').value||'').trim();const v=+s;return s!==''&&isFinite(v)?v:null}

function getEffective(p,v){
  if(mode==='adjustment'){const base=p.base!=null?p.base:(p.ddf||0);return Math.min(100,Math.max(0,base+v))}
  return v;
}

function comparablesHTML(key,effVal){
  const all=getAllPlayers().filter(p=>p.ddf!=null);if(!all.length)return'';
  const replaced=all.map(p=>p.key===String(key)?{...p,ddf:effVal}:p).sort((a,b)=>b.ddf-a.ddf);
  const rank=replaced.findIndex(p=>p.key===String(key));if(rank<0)return'';
  const above=replaced.slice(Math.max(0,rank-NEAR),rank);
  const below=replaced.slice(rank+1,Math.min(replaced.length,rank+1+NEAR));
  return[...above,{...replaced[rank],isSelf:true},...below].map(p=>`<li class="${p.isSelf?'ov-comp-self':''}">${esc(p.n)} <span class="pos pos-${esc(p.pos||'')} ov-comp-pos">${esc(p.pos||'')}</span> <span class="ov-comp-val">${f1(p.ddf)}</span></li>`).join('');
}

function preview(){
  const p=cur&&pRec(cur);if(!p)return;const v=readNum();
  const err=$('ov-err'),pre=$('ov-preview'),comp=$('ov-comparables');
  if(err)err.textContent=v===null?('Enter a value from '+(mode==='adjustment'?'−100 to +100':'0 to 100')+'.'):'' ;
  if(!pre)return;
  if(v===null){pre.textContent='';if(comp)comp.hidden=true;return}
  const eff=getEffective(p,v);
  const all=getAllPlayers().filter(q=>q.ddf!=null);
  const sorted=all.map(q=>q.key===String(cur)?{key:q.key,ddf:eff}:{key:q.key,ddf:q.ddf}).sort((a,b)=>b.ddf-a.ddf);
  const rank=sorted.findIndex(q=>q.key===String(cur))+1;
  const base=p.base!=null?p.base:p.ddf;
  if(mode==='absolute')pre.textContent=Math.abs(v-(base||0))<0.005?'Same as DDF Value (rank #'+rank+').':'At '+f1(eff)+' ('+sg(eff-(base||0))+' vs DDF): rank #'+rank+' by DDF Value.';
  else pre.textContent=Math.abs(v)<0.005?'No change.':'Adjust by '+sg(v)+': '+f1(base||0)+' → '+f1(eff)+' (rank #'+rank+').';
  if(comp){comp.innerHTML='<ul class="ov-comp-list">'+comparablesHTML(cur,eff)+'</ul>';comp.hidden=false}
}

function renderEditor(keepField){
  const p=cur&&pRec(cur);const ed=$('ov-editor');if(!ed)return;
  if(!p){ed.hidden=true;return}ed.hidden=false;
  const name=$('ov-name'),pos=$('ov-pos'),team=$('ov-team'),ddfEl=$('ov-ddf'),curEl=$('ov-cur');
  if(name)name.textContent=p.n;
  if(pos){pos.className='pos pos-'+p.pos;pos.textContent=p.pos}
  if(team)team.textContent=p.team||'';
  const base=p.base!=null?p.base:p.ddf;
  if(ddfEl)ddfEl.textContent=f1(base);
  const e=E();const curEntry=e?e.overrides.get(String(cur)):null;const hasEntry=curEntry!==null&&curEntry!==undefined;
  if(curEl){
    if(!hasEntry)curEl.textContent='= DDF';
    else if(isAdj(curEntry))curEl.textContent=sg(curEntry.delta)+' adj.';
    else curEl.textContent=f1(Number(curEntry));
    curEl.className=hasEntry?'yours':'';
  }
  const mAbs=$('ov-mode-abs'),mAdj=$('ov-mode-adj');
  const lbl=$('ov-num-lbl'),range=$('ov-range'),num=$('ov-num');
  if(!keepField){
    if(hasEntry){
      if(isAdj(curEntry)){mode='adjustment';if(mAdj)mAdj.checked=true;if(mAbs)mAbs.checked=false}
      else{mode='absolute';if(mAbs)mAbs.checked=true;if(mAdj)mAdj.checked=false}
    }else{mode='absolute';if(mAbs)mAbs.checked=true;if(mAdj)mAdj.checked=false}
  }
  if(mAbs)mAbs.checked=(mode==='absolute');if(mAdj)mAdj.checked=(mode==='adjustment');
  if(lbl)lbl.textContent=mode==='absolute'?'Your value (0 to 100)':'Adjust by (−100 to +100)';
  if(range){range.min=mode==='adjustment'?'-100':'0';range.max='100';range.step='0.1'}
  if(num){num.min=mode==='adjustment'?'-100':'0';num.max='100';num.step='0.1'}
  if(!keepField){
    const initV=hasEntry?(isAdj(curEntry)?Number(curEntry.delta):Number(curEntry)):(mode==='absolute'?(base||0):0);
    if(range)range.value=initV;if(num)num.value=+initV.toFixed(2);
  }
  const ap=$('ov-apply'),rs=$('ov-reset');
  if(ap)ap.textContent=hasEntry?'Update override':'Set override';
  if(rs)rs.disabled=!hasEntry;
  preview();
}

const mAbsEl=$('ov-mode-abs'),mAdjEl=$('ov-mode-adj');
function updateMode(m){
  mode=m;const p=cur&&pRec(cur);if(!p)return;
  const lbl=$('ov-num-lbl'),range=$('ov-range'),num=$('ov-num');
  if(lbl)lbl.textContent=m==='absolute'?'Your value (0 to 100)':'Adjust by (−100 to +100)';
  if(range)range.min=m==='adjustment'?'-100':'0';if(num)num.min=m==='adjustment'?'-100':'0';
  const e=E();const curEntry=e?e.overrides.get(String(cur)):null;const hasEntry=curEntry!==null&&curEntry!==undefined;
  const base=p.base!=null?p.base:p.ddf;
  if(!hasEntry){const dfl=m==='absolute'?(base||0):0;if(range)range.value=dfl;if(num)num.value=+dfl.toFixed(2)}
  preview();
}
if(mAbsEl)mAbsEl.addEventListener('change',()=>{if(mAbsEl.checked)updateMode('absolute')});
if(mAdjEl)mAdjEl.addEventListener('change',()=>{if(mAdjEl.checked)updateMode('adjustment')});
$('ov-num')&&$('ov-num').addEventListener('input',()=>{const v=readNum();const r=$('ov-range');if(v!==null&&r)r.value=v;preview()});
$('ov-num')&&$('ov-num').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();$('ov-apply')&&$('ov-apply').click()}});
$('ov-range')&&$('ov-range').addEventListener('input',()=>{const r=$('ov-range'),n=$('ov-num');if(r&&n)n.value=(+r.value).toFixed(1);preview()});

$('ov-apply')&&$('ov-apply').addEventListener('click',()=>{
  const p=cur&&pRec(cur);const v=readNum();if(!p)return;
  if(v===null){preview();$('ov-num')&&$('ov-num').focus();return}
  const e=E();if(!e){const err=$('ov-err');if(err)err.textContent='Overrides are not available in this browser.';return}
  if(mode==='adjustment'){
    if(Math.abs(v)<0.005){e.overrides.remove(String(cur));const sv=$('ov-saved');if(sv)sv.hidden=true;const c=onChange();announce(p.n+' is back to DDF Value. '+c+(c===1?' change.':' changes.'));return}
    e.overrides.set(String(cur),{type:'adjustment',delta:v});const c=onChange();showSaved(p.n,mode,v);announce('Override set: '+p.n+' '+sg(v)+'. '+c+(c===1?' change.':' changes.'));
  }else{
    const base=p.base!=null?p.base:p.ddf;
    if(Math.abs(v-(base||0))<0.005){const ce=e.overrides.get(String(cur));if(ce!=null)e.overrides.remove(String(cur));const sv=$('ov-saved');if(sv)sv.hidden=true;const c=onChange();announce(p.n+' is back to DDF Value. '+c+(c===1?' change.':' changes.'));return}
    e.overrides.set(String(cur),v);const c=onChange();showSaved(p.n,mode,v);announce('Override set: '+p.n+' '+f1(v)+'. '+c+(c===1?' change.':' changes.'));
  }
});

$('ov-reset')&&$('ov-reset').addEventListener('click',()=>{
  const p=cur&&pRec(cur);if(!p)return;const e=E();if(e)e.overrides.remove(String(cur));
  const sv=$('ov-saved');if(sv)sv.hidden=true;const c=onChange();announce(p.n+' reset to DDF Value. '+c+(c===1?' change.':' changes.'));
  $('ov-num')&&$('ov-num').focus();
});

function showSaved(n,m,v){
  const s=$('ov-saved');if(!s)return;
  const q=encodeURIComponent(n).replace(/%20/g,'+');
  if(m==='adjustment')s.innerHTML='Saved: '+esc(n)+' adjusted by '+sg(v)+'. <a href="#buy-sell?player='+q+'">See it in Watchlist</a>';
  else s.innerHTML='Saved: '+esc(n)+' at '+f1(v)+'. <a href="#buy-sell?player='+q+'">See it in Watchlist</a> · <a href="find.html">See it in Trade &amp; Waiver Recommendations</a>';
  s.hidden=false;
}

function renderActive(){
  const e=E();const oAll=e?e.overrides.all():{};const keys=Object.keys(oAll),n=keys.length;
  const nEl=$('ov-n');if(nEl)nEl.textContent=n;
  const cl=$('ov-clear');if(cl)cl.hidden=!n;
  const cp=$('ov-copylink');if(cp)cp.hidden=!n;
  const L=window.DDF&&DDF.link;
  const ch=$('ov-chat');if(ch)ch.hidden=!(n&&L&&typeof L.copyForChat==='function'&&L.current&&L.current());
  const tb=$('ov-tabn');if(tb){tb.hidden=!n;tb.textContent=n;tb.setAttribute('aria-label',n+(n===1?' override':' overrides'))}
  const sn=$('ov-session-note');
  if(sn){if(e&&e.overrides.session()){sn.textContent='These overrides came from a link and apply for this visit. Any change you make here saves them as your own.';sn.hidden=false}else sn.hidden=true}
  const ov=$('ov-active');if(!ov)return;
  if(!n){ov.innerHTML='<li class="ov-empty">None yet. Pick a player and set your value; every tab then uses it in place of DDF Value.</li>';return}
  ov.innerHTML=keys.map(key=>{
    const p=pRec(key);const entry=oAll[key];const adj=isAdj(entry);
    if(!p)return`<li><div class="ov-who"><strong>${esc(key)}</strong><span>Player not in this build, so nothing is recomputed here.</span></div><div class="ov-acts"><button type="button" class="btn" data-rm="${esc(key)}" aria-label="Remove override">Remove</button></div></li>`;
    const name=p.n,base=p.base!=null?p.base:p.ddf;
    const disp=adj?(sg(entry.delta)+' adjustment'):('Yours '+f1(Number(entry)));
    const dVal=adj?Number(entry.delta):(Number(entry)-(base||0));
    return`<li><div class="ov-who"><strong>${esc(name)} <span class="pos pos-${esc(p.pos)}">${esc(p.pos)}</span></strong><span>DDF ${f1(base)} → ${adj?disp:disp} <span class="ov-d ${(typeof dVal==='number'&&dVal>=0)?'up':'dn'}">${sg(dVal)}</span></span></div><div class="ov-acts"><button type="button" class="btn" data-edit="${esc(key)}" aria-label="Edit override for ${esc(name)}">Edit</button><button type="button" class="btn" data-rm="${esc(key)}" aria-label="Remove override for ${esc(name)}">Remove</button></div></li>`;
  }).join('');
}

$('ov-clear')&&$('ov-clear').addEventListener('click',clearAll);
$('ov-loaded-clear')&&$('ov-loaded-clear').addEventListener('click',clearAll);

function clearAll(){
  const e=E();if(e)e.overrides.clear();const sv=$('ov-saved');if(sv)sv.hidden=true;
  const lo=$('ov-loaded');if(lo)lo.hidden=true;onChange();announce('All overrides removed. Every tab uses DDF Value again.');if(inp)inp.focus();
}

$('ov-active')&&$('ov-active').addEventListener('click',ev=>{
  const ed=ev.target.closest('[data-edit]'),rm=ev.target.closest('[data-rm]');
  if(ed){
    const key=ed.dataset.edit;cur=key;const p=pRec(key);if(p&&inp)inp.value=p.n;renderEditor(false);
    const ph=$('ov-pick-h');if(ph)ph.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});
    const num=$('ov-num');if(num){num.focus();num.select()}return
  }
  if(rm){
    const key=rm.dataset.rm;const p=pRec(key);const name=p?p.n:key;const e=E();if(e)e.overrides.remove(key);
    const c=onChange();announce('Override removed: '+name+'. '+c+(c===1?' change.':' changes.'));
    const oa=$('ov-active');if(!oa)return;const btns=[...oa.querySelectorAll('[data-rm]')];const idx=btns.indexOf(rm);
    const nb=[...oa.querySelectorAll('[data-rm]')];const next=nb[Math.min(idx,nb.length-1)]||inp;if(next)next.focus();
  }
});

$('ov-copylink')&&$('ov-copylink').addEventListener('click',()=>{
  const e=E();const vl=VL();const st=$('ov-share');if(!e||!vl)return;
  const ov=vl.formatOvParam(e.overrides.all());
  const basePart='';
  const ovPart=ov?'&ov='+encodeURIComponent(ov):'';
  const full=location.origin+location.pathname+'#overrides?valuecontext=1'+basePart+ovPart;
  if(full.length>LINK_BUDGET){
    const short=location.origin+location.pathname+'#overrides?valuecontext=1'+basePart;
    if(st)st.textContent='Player overrides are too large for a link; they were left out. Use Export to share them as a file.';
    navigator.clipboard&&navigator.clipboard.writeText(short);return;
  }
  navigator.clipboard?navigator.clipboard.writeText(full).then(()=>{if(st)st.textContent='Link copied.'},()=>{if(st)st.textContent='Could not copy link in this browser.'}):(st&&(st.textContent='Could not copy link in this browser.'));
});

$('ov-chat')&&$('ov-chat').addEventListener('click',()=>{const L=window.DDF&&DDF.link;if(L&&L.copyForChat)L.copyForChat($('ov-share'))});

function exportDoc(){
  const e=E();if(!e)return null;
  const vals=e.overrides.all();
  const names={};Object.keys(vals).forEach(key=>{const p=pRec(key);if(p)names[key]=p.n});
  return{v:2,basis:{mode:'default'},values:vals,names};
}

$('ov-export')&&$('ov-export').addEventListener('click',()=>{
  const doc=exportDoc();if(!doc)return;
  const blob=new Blob([JSON.stringify(doc,null,2)+'\n'],{type:'application/json'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');a.href=url;a.download='ddf-overrides.json';document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
});

$('ov-import')&&$('ov-import').addEventListener('click',()=>{
  const input=document.createElement('input');input.type='file';input.accept='application/json,.json';
  input.addEventListener('change',()=>{
    const file=input.files&&input.files[0];input.remove();if(!file)return;
    file.text().then(text=>{
      let doc=null;try{doc=JSON.parse(text)}catch(_){}
      const note=$('ov-import-note');
      if(!doc||typeof doc!=='object'||![1,2].includes(doc.v)||!doc.values){if(note)note.textContent='That file is not an overrides export, so nothing was changed.';return}
      const e=E();if(!e)return;const vl=VL();
      const basisSet=false;
      const vals={};
      Object.keys(doc.values||{}).forEach(key=>{
        const raw=doc.values[key];const entry=vl?vl.normalizeEntry(raw):raw;if(entry!=null)vals[key]=entry;
      });
      e.overrides.replaceAll(vals);const n=Object.keys(vals).length;
      if(note)note.textContent='Imported '+n+' player override'+(n===1?'':'s')+(basisSet?' and the value basis':'')+'.';
      onChange();
    });
  });
  document.body.append(input);input.click();
});

/* The basis picker ("What DDF Value is built from") is removed on the public site: it only picks or blends sources. */
function renderBasis(){}
function updateBasisLabel(){}

function renderBlendEditor(){}

function ranks(useBase){
  const D=V()&&V().D;if(!D)return new Map();
  const m=new Map();D.map((p,i)=>({p,i})).sort((a,b)=>(useBase?b.p.base-a.p.base:b.p.ddf-a.p.ddf)||a.i-b.i).forEach((o,j)=>m.set(o.p.key,j+1));return m;
}

const cell=(b,a,ch)=>`<span class="ov-num">${esc(b)}</span> → <span class="ov-num">${ch?'<strong>'+esc(a)+'</strong>':esc(a)}</span>`;

function renderWhat(){
  const box=$('ov-what');if(!box)return 0;
  const e=E();const oAll=e?e.overrides.all():{};
  if(!Object.keys(oAll).length){box.innerHTML='<p class="ov-empty">No overrides yet. Set a value above and this panel lists what moves: ranks and the Watchlist.</p>';return 0}
  const D=V()&&V().D;const rows=[];
  if(D){
    const r0=ranks(true),r1=ranks(false);
    D.filter(p=>p.ov||(r0.get(p.key)!==r1.get(p.key))).sort((a,b)=>(r1.get(a.key)||0)-(r1.get(b.key)||0)).forEach(p=>{
      const b=r0.get(p.key),a=r1.get(p.key);
      rows.push({area:'Rank by DDF Value',what:p.n+(p.ov?' (your value)':''),before:'#'+b,after:'#'+a,changed:a!==b,up:a<b});
    });
  }
  const bs=V()&&V().bs;
  if(bs&&typeof bs.makeDB==='function'&&typeof bs.isLeague==='function'){
    const lg=bs.isLeague();
    (lg?['sell','buy']:['buy']).forEach(side=>{
      const fn=side==='sell'?bs.sellList:bs.buyList;if(typeof fn!=='function')return;
      let baseDB,effDB;try{baseDB=bs.makeDB(true);effDB=bs.makeDB(false)}catch(_){return}
      const b=fn(baseDB).slice(0,5),a=fn(effDB).slice(0,5);
      const bn=b.map(o=>o.p.n),an=a.map(o=>o.p.n);const L=side==='sell'?'Your watchlist':'Watchlist';
      const gap=o=>(o&&o.p)?('DDF '+f1(o.p.ddf)):'';
      a.forEach((o,i)=>{const j=bn.indexOf(o.p.n);
        if(j<0)rows.push({area:L,what:o.p.n+' enters '+L+' top 5',before:'not in top 5',after:'#'+(i+1)+(gap(o)?' · '+gap(o):''),changed:true});
        else if(b[j]&&Math.abs(b[j].p.ddf-o.p.ddf)>=0.005)rows.push({area:L,what:o.p.n+' value changes',before:'#'+(j+1)+' · '+gap(b[j]),after:'#'+(i+1)+' · '+gap(o),changed:true});
        else if(i!==j)rows.push({area:L,what:o.p.n+' moves in '+L+' top 5',before:'#'+(j+1),after:'#'+(i+1),changed:true});
      });
      b.forEach((o,j)=>{if(!an.includes(o.p.n))rows.push({area:L,what:o.p.n+' leaves '+L+' top 5',before:'#'+(j+1)+(gap(o)?' · '+gap(o):''),after:'not in top 5',changed:true})});
    });
  }
  const n=rows.filter(r=>r.changed).length;
  const areas=['Rank by DDF Value','Your watchlist','Watchlist'];const byArea={};areas.forEach(a=>{byArea[a]=rows.filter(r=>r.area===a)});
  box.innerHTML='<div class="ov-areas">'+areas.filter(a=>byArea[a].length>0).map(areaTitle=>`<section class="ov-area"><h4>${esc(areaTitle)}</h4><ul>${byArea[areaTitle].map(r=>`<li class="${r.changed?'':'same'}">${esc(r.what)}: ${cell(r.before,r.after,r.changed)}${!r.changed?' · unchanged':''}</li>`).join('')}</ul></section>`).join('')+'</div><p class="bs-note" style="margin-top:12px">Trade &amp; Waiver Recommendations and Build a Trade use the same values.</p>';
  return n;
}

function renderAll(){renderActive();renderEditor(true);renderBasis();renderBlendEditor();updateBasisLabel();renderWhat()}

function announce(msg){const l=$('ov-live');if(!l)return;l.textContent='';setTimeout(()=>{l.textContent=msg},60)}

let sig=null;const sigNow=()=>JSON.stringify(E()?E().overrides.all():{});

function onChange(){
  sig=sigNow();const v=V();
  if(v){if(typeof v.applyOverrides==='function')v.applyOverrides();if(typeof v.hideCard==='function')v.hideCard();if(typeof v.render==='function')v.render();if(v.bs&&typeof v.bs.refresh==='function')v.bs.refresh()}
  renderActive();renderEditor(false);return renderWhat();
}

document.addEventListener('ddf:values-change',()=>queueMicrotask(()=>{
  const curSig=sigNow();
  if(curSig!==sig){const c=onChange();announce('Updated. '+c+(c===1?' change.':' changes.'))}
  else{syncBasisFromEngine();renderBasis();renderBlendEditor();updateBasisLabel()}
}));

function start(){
  sig=sigNow();syncBasisFromEngine();renderAll();
  const v=V();if(!v)return;
  if(typeof v.applyOverrides==='function')v.applyOverrides();
  if(v.D&&v.D.some(p=>p.ov)){if(typeof v.render==='function')v.render();if(v.bs&&typeof v.bs.refresh==='function')v.bs.refresh()}
}

const v0=window.DDFValues;
if(v0){
  v0.ovRender=renderAll;
  v0.ovPreselect=(n,focus)=>{
    const q=getAllPlayers().find(p=>p.n.toLowerCase()===String(n).toLowerCase());if(!q)return;
    cur=q.key;if(inp)inp.value=q.n;closeList();const sv=$('ov-saved');if(sv)sv.hidden=true;renderEditor(false);
    if(focus){const ph=$('ov-pick-h');if(ph)ph.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});const num=$('ov-num');if(num){num.focus();num.select()}}
  };
}

const vv=window.DDFValues;
if(vv&&vv.ready&&typeof vv.ready.then==='function')vv.ready.then(start);
else{if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start()}

})();
