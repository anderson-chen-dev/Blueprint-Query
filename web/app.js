'use strict';
const $ = s => document.querySelector(s);
const token = $('meta[name="blueprint"]').content;
const paths = {
  braces:'M8 4H6a2 2 0 0 0-2 2v4l-2 2 2 2v4a2 2 0 0 0 2 2h2M16 4h2a2 2 0 0 1 2 2v4l2 2-2 2v4a2 2 0 0 1-2 2h-2M14 8l-4 8',
  download:'M5 15v5h14v-5M12 3v12m-5-5 5 5 5-5',
  moon:'M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  org:'M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4M6 16v-4h12v4',
  clock:'M3 11a9 9 0 1 1 2.3 7M3 5v6h6M12 7v5l3 2',
  settings:'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0M13 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0M7 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  db:'M4 6a8 3 0 0 0 16 0 8 3 0 0 0-16 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
  eye:'M2 12q10-16 20 0-10 16-20 0M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  image:'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M3 17l5-5 4 4 4-5 5 5 M13 8a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0',
  hide:'M3 3l18 18M9 5a11 11 0 0 1 13 7l-3 4M6 6l-4 6q5 10 15 6M10 10a3 3 0 0 0 4 4',
  refresh:'M20 10a8.3 8.3 0 0 0-14-4L3 9m0-5v5h5M4 14a8.3 8.3 0 0 0 14 4l3-3m0 5v-5h-5',
  menu:'M3 4h18v16H3z M9 4v16', right:'m9 6 6 6-6 6', left:'m15 6-6 6 6 6',
  down:'m6 9 6 6 6-6', arrow:'M5 12h14m-6-6 6 6-6 6',back:'M19 12H5m6 6-6-6 6-6',
  search:'M4 10a6.5 6.5 0 1 0 13 0 6.5 6.5 0 1 0-13 0M15 15l6 6',
  sort:'M8 4v16m-4-4 4 4 4-4M16 20V4m-4 4 4-4 4 4',
  close:'m6 6 12 12M6 18 18 6',filter:'M3 5h18l-7 8v6l-4 2v-8z',
  info:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 11v5m0-9v.5',
  check:'m5 12 4 4 10-10', table:'M3 4h18v16H3zM3 10h18M3 15h18M10 10v10',
  time:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 7v5l3 2',
};
function icon(key, size=18) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key]}"/></svg>`;
}
// 四張等角圖以同一座標系繪製，固定為裝飾，數值由本機快照提供。
function illustration(t) {
  const lines = (n, fn) => Array.from({length:n},(_,i)=>fn(i)).join('');
  const block = (x,y,w,h,d,windows) => {
    let top = `M${x} ${y}l${w} -${w/2} ${d} ${d/2} -${w} ${w/2}z`;
    return `<path d="${top}" class="roof"/><path class="front" d="M${x} ${y}v${h}l${d} ${d/2}v-${h}z"/><path class="side" d="M${x+d} ${y+d/2}v${h}l${w} -${w/2}v-${h}z"/>` +
      (windows ? lines(Math.floor(h/7),i => `<path opacity=".8" d="M${x+3} ${y+4+7*i}l${d-6} ${(d-6)/2}m6 0l${w-6} -${(w-6)/2}"/>`) : '');
  };
  const drawings = {
    T001: block(40,21,22,49,21,true)+block(45,16,9,3,9,false)+block(8,49,21,23,23,true)+block(57,59,23,19,19,true),
    T001W: block(57,16,7,44,6,false)+block(71,24,7,42,6,false)+block(14,54,42,21,37,false)+
      lines(3,i=>`<path class="roof" d="M${14+i*14} ${54-i*7}l14 -19v12l37 18.5-14 7z"/><path class="side" d="M${28+i*14} ${35-i*7}l37 18.5v12l-37-18.5z"/>`)+
      '<path d="M21 78V64l22 11v14M59 74l26-13M59 79l26-13"/>',
    TKA01: block(32,17,16,14,17,true)+block(5,61,15,14,16,true)+block(35,75,15,14,16,true)+block(64,60,15,14,16,true)+
      '<path d="M49 40v14M20 53v-4l17-9 43 21M50 67v-6l19-10"/>',
    TVKO: block(16,44,36,27,35,false)+
      '<path class="roof" d="M8 45 28 24 59 8 94 26 93 47 55 67z"/><path class="front" d="M8 45 28 24l35 18-8 25z"/>'+
      lines(4,i=>`<path class="side" d="M${28+9*i} ${24+4.5*i}l-20 21 5 2.5 20-21z"/>`)+
      '<path d="M21 73V57l12 6v16M39 80V67l8 4v14M60 69l21-11v11L60 80z"/>'
  };
  return `<svg class="art" viewBox="0 0 101 102" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linejoin="round" aria-hidden="true"><path opacity=".23" d="M1 72 50 47l49 25-49 25zM6 82l49-25 40 20M15 91l49-25M1 64l64 32"/>${drawings[t]}</svg>`;
}
const esc = value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = n => n == null ? '—' : n.toLocaleString('en-US');
const stamp = t => t ? t.slice(0,19).replaceAll('-','/').replace('T',' ') : '尚未擷取';
let modules = [];
const pages = {home:'藍圖總覽', org:'組織關聯', history:'更新紀錄'};
const mTag = m => `<span class="mod ${m}">${m}</span>`;
const code = s => `<code>${esc(s)}</code>`;
const pill = t => t?.skipped ? '<span class="state neutral">版本略過</span>' :
  !t || t.count==null ? '<span class="state neutral">尚未擷取</span>' :
  t.error ? '<span class="state bad">未取得</span>' : t.cut ? '<span class="state warn">部分資料</span>' :
  t.pending?.length ? '<span class="state warn">缺少欄位</span>' :
  t.omitted?.length ? '<span class="state good">已調整欄位</span>' :
  t.count===0 ? '<span class="state neutral">無資料</span>' : '<span class="state good">已擷取</span>';
let data, info, tables, state={}, mask=sessionStorage.getItem('mask')==='1';
let timer, pollTimer, toastTimer, epoch=0, working=false, prevRun;
let route='home', lastList, lastOrg, focusTable;
const on = (sel, event, fn) => { const el=$(sel); if(el) el.addEventListener(event, fn); };
async function api(name, body={}) {
  let response;
  try {
    response = await fetch('/api/'+name, {method:'POST',headers:{'Content-Type':'application/json','X-Blueprint':token},
      body:JSON.stringify({...body,revision:data?.revision,id:info?.id ?? null,mask:mask||(name!=='overview' && !!data?.force)})});
  } catch { throw Error('無法連線至本機入口，請確認 BAT 視窗仍開啟。'); }
  const obj=await response.json();
  if(!response.ok && response.status!==409) throw Error(obj.error||'查詢失敗，請重新整理。');
  return obj;
}
function toast(message) {
  clearTimeout(toastTimer);
  $('#toast').textContent=message; $('#toast').classList.add('show');
  toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),4200);
}
function notice(message, kind='warn') {
  $('#notice').innerHTML=message ? `<div class="banner ${kind}">${icon('info')}<span>${esc(message)}</span></div>` : '';
}
function section(title,description='',extra='') {
  return `<div class="title"><div><h1>${esc(title)}</h1><p>${description}</p></div>${extra}</div>`;
}
function empty(text) {
  return `<div class="empty">${icon('search',26)}<strong>${esc(text)}</strong></div>`;
}
function search(placeholder) {
  return `<label class="search">${icon('search')}<input type="search" maxlength="150" aria-label="${placeholder}" placeholder="${placeholder}" value="${esc(state.q)}" autocomplete="off" spellcheck="false"><kbd>/</kbd></label>`;
}
function bindSearch(fn) {
  on('input[type=search]','input',e=>{
    state.q=e.target.value; state.page=1; state.company=''; ++epoch;
    clearTimeout(timer); timer=setTimeout(fn,180);
  });
}
function pageBar(total, size, page, label='筆', sizes=false) {
  const n=Math.max(1,Math.ceil(total/size));
  return `<footer><span>${total ? num((page-1)*size+1)+'–'+num(Math.min(total,page*size))+' ／ ' : ''}共 ${num(total)} ${label}</span>
    <div>${sizes ? `<select id="size" aria-label="每頁顯示筆數">${[10,20,50,100].map(k=>`<option ${k===size?'selected':''} value="${k}">${k} 筆／頁</option>`).join('')}</select>` : ''}
    <button class="icon prev" aria-label="上一頁" ${page<=1?'disabled':''}>${icon('left')}</button>
    <span>${page} / ${num(n)}</span><button class="icon next" aria-label="下一頁" ${page>=n?'disabled':''}>${icon('right')}</button></div></footer>`;
}
function bindPage(fn) {
  on('.prev','click',()=>{state.page--;fn();});
  on('.next','click',()=>{state.page++;fn();});
  on('#size','change',e=>{state.size=Number(e.target.value);state.page=1;fn();});
}
function setNav() {
  $('#nav').innerHTML='<h3>工作區</h3>'+Object.keys(pages).map((k,i)=>`
    <a href="#${k}" class="navitem ${route===k?'active':''}">${icon(['grid','org','clock','table'][i],19)}${pages[k]}</a>`).join('')+
    groupNavigation()+ '<h3>模組查詢</h3>'+modules.map(m=>`<a href="#mod/${m}" class="navitem ${route==='mod/'+m||(!groupOrigin()&&tables[routeParts()[1]]?.module===m)?'active':''}">${mTag(m)}<span class="navTitle">${data.modules[m]}</span><small>${data.tables.filter(t=>t.module===m).length}</small></a>`).join('');
  $('#local').innerHTML=`<div class="dbicon">${icon('db',19)}</div><div><b>${info?'本機快照':'尚無快照'}</b><small>${info?'Client '+esc(info.client)+' · '+esc(info.language):'SAP ADT'}</small></div><span class="led ${info?'on':''}"></span>`;
  const privacy=$('#privacy'), masked=mask || data.force;
  privacy.innerHTML=icon(masked?'hide':'eye')+'<span>去識別化</span><i class="toggle" aria-hidden="true"></i>';
  privacy.title=data.force?'由 ADT.ini 控制，無法在此顯示原值':masked?'關閉本分頁去識別化，顯示 SAP 原值':'只在本分頁開啟去識別化';
  privacy.setAttribute('role','switch');privacy.setAttribute('aria-label','去識別化');
  privacy.setAttribute('aria-checked',String(masked));
  privacy.disabled=!!data.force;privacy.classList.toggle('masked',masked);
}
function componentLine(system){
  return Object.entries(system?.components||{}).map(([name,n])=>name+' '+n).join('  ·  ');
}
function systemNote(){
  const sys=info?.system, label=sys?.label||(info?'舊版快照':'待首次擷取');
  const skipped=data.tables.filter(t=>t.skipped).length, adjusted=data.tables.filter(t=>t.omitted?.length).length;
  const warnings=(data.stages||[]).filter(g=>g.dictionary).map(g=>g.title);
  const summary=`略過 ${skipped} 表 · 調整欄位 ${adjusted} 表`;
  const context=componentLine(sys);
  const message=sys?.notice||(!sys?.label&&info?'下次更新時自動辨識版本。':'');
  return `<section class="sapVersion" aria-label="SAP 版本與擷取範圍">
    <div class="sapSummary">${icon('db',17)}<strong>${esc(label)}</strong>
      ${context?`<span>${esc(context)}</span>`:''}
      ${skipped||adjusted?(route==='history'?`<span>${summary}</span>`:`<a href="#history">${summary} ${icon('right',13)}</a>`):''}</div>
    <p>更新時自動辨識 ECC 或 S/4HANA，依 SAP 資料字典選取可用的表與欄位。查詢本機快照時沿用上次結果。</p>
    ${message?`<p class="versionIssue">${esc(message)}</p>`:''}
    ${warnings.length?`<p class="versionIssue">${esc(warnings.join('、'))}未能完整核對 DD03L，已使用固定欄位。請確認字典讀取權限。</p>`:''}
    ${info?.history?.[0]?.reset?'<p class="versionIssue">偵測到版本變更，已重建核心設定。需要的其他組別請分別更新。</p>':''}
  </section>`;
}
function cards() {
  return '<div class="cards">'+['T001','T001W','TKA01','TVKO'].map((id,i)=>{
    const t=tables[id];
    return `<a class="stat c${i}" href="${tableURL(id)}"><span>${t.title} ${icon('right',15)}</span><strong>${t.error?'—':num(t.count)+(t.cut?'+':'')}</strong><small>${t.table}</small>${illustration(id)}</a>`;
  }).join('')+'</div>';
}
function coShortcuts(){
  const links=[['CSKS','按部門或工作單位歸集成本'],['CEPC','按責任單位分析收入、成本與損益'],
    ['CSLA','查詢作業名稱、計量單位與分攤類別']];
  return `<div class="coShortcuts">${links.map(([id,note])=>{
    const t=tables[id];
    return `<a class="panel" href="${tableURL(id)}"><div>
      <b>${esc(t.title)} ${code(id)}</b><small>${note}</small></div>
      <span>${t.error||t.count==null||t.pending?.length?pill(t):num(t.count)+' 筆'} ${icon('right',16)}</span></a>`;
  }).join('')}</div>`;
}
function list(module) {
  const title=module?data.modules[module]:pages.home;
  const scope=data.tables.filter(t=>!module || t.module===module);
  const count=scope.length, loaded=scope.filter(t=>t.time&&!t.error).length;
  const last=scope.reduce((stamp,t)=>t.time>stamp?t.time:stamp,'');
  $('#page').innerHTML=section(title,`${icon('time',15)} 最後更新　${stamp(last)}<span class="sep">·</span>本機已讀 ${loaded} / ${count} 張設定表${scope.some(t=>t.skipped)?`　·　略過 ${scope.filter(t=>t.skipped).length} 張`:``}`,module?mTag(module):'')+
    (module?'':systemNote())+
    (module==='CO'?coShortcuts():module==='AB'?sourceShortcuts():module?'':cards())+`<div class="panel">
    <div class="tools"><h2>設定表查詢</h2>${search('搜尋表名、欄位、代碼或名稱')}
    <label class="select">${icon('filter',16)}<select id="filter" aria-label="依資料狀態篩選">${[['all','全部狀態'],['waiting','尚未擷取'],['cut','部分資料'],['error','未取得'],['skipped','版本略過'],['adapted','已調整欄位'],['zero','無資料'],['full','已擷取']].map(([k,v])=>`<option ${state.filter===k?'selected':''} value="${k}">${v}</option>`).join('')}</select>${icon('down',14)}</label></div>
    <div id="results"></div></div>`;
  bindSearch(drawList);
  on('#filter','change',e=>{state.filter=e.target.value;state.page=1;drawList();});
  drawList();
}
async function drawList() {
  const current=++epoch;
  try {
    const m=route.split('/')[1];
    const hits=state.q.trim()?await api('search',{q:state.q,module:m||''}):null;
    if(current!==epoch) return;
    let filtered=data.tables.filter(t=>(!m || t.module===m) && (!hits || hits[t.table]) &&
      ({all:true,waiting:t.count==null&&!t.skipped,cut:t.cut,skipped:t.skipped,adapted:t.omitted?.length,error:t.count!=null&&!!t.error&&!t.skipped,zero:!t.error&&t.count===0,full:!t.cut&&!t.error&&t.count>0})[state.filter]);
    if(hits) {
      const rank=t=>hits[t.table].count===null?0:hits[t.table].exact?1:2;
      filtered.sort((a,b)=>rank(a)-rank(b));
    }
    const jumps=hits?filtered.filter(t=>hits[t.table].locate).map(t=>{
      const hit=hits[t.table];
      return `<a class="jumpLink" href="${mapURL(hit.locate)}">${t.title} <b data-sap-value>${esc(hit.code)}</b> ${icon('right',14)}</a>`;
    }).join(''):'';
    const shortcuts=jumps?`<div class="linkRow quickMaps">${icon('org',16)} <strong>開啟組織圖</strong> ${jumps}</div>`:'';
    const per=10;
    state.page=Math.max(1,Math.min(state.page,Math.ceil(filtered.length/per)));
    const rows=filtered.slice((state.page-1)*per,state.page*per);
    $('#results').innerHTML=rows.length?`${shortcuts}<div class="scroll"><table class="catalog"><thead><tr>
      <th>設定項目</th><th>SAP 資料表</th><th>所屬模組</th><th class="number">本機筆數</th><th>擷取狀態</th><th></th></tr></thead>
      <tbody>${rows.map(t=>`<tr data-open="${t.table}"><td><a href="${tableURL(t.table)}">${t.title}</a>${hits?.[t.table]?.count ? `<small class="matches">符合 ${num(hits[t.table].count)} 筆</small>`:''}</td>
        <td>${code(t.table)}</td><td>${mTag(t.module)}<span class="moduleName">${data.modules[t.module]}</span></td>
        <td class="number">${t.error?'—':num(t.count)}</td><td>${pill(t)}${t.count==null&&t.stage?`<small class="matches">${esc(stageName(t.stage))}</small>`:''}</td><td>${icon('right',16)}</td></tr>`).join('')}</tbody></table></div>`+
      pageBar(filtered.length,per,state.page,'張'):empty('沒有符合的設定表，請調整關鍵字或篩選條件。');
    bindPage(drawList);
    bindTableRows(hits);
  } catch(e){if(epoch===current) toast(e.message);}
}
function bindTableRows(hits) {
  document.querySelectorAll('[data-open]').forEach(tr=>tr.onclick=e=>{
    if(e.metaKey || e.ctrlKey) return;
    e.preventDefault(); const id=tr.dataset.open;
    focusTable={id,q:hits?.[id]?.filter||''}; location.hash=tableURL(id);
  });
}

function detail(t) {
  const back=state.companySlot!=null||lastOrg?'org':lastList?.route||'home';
  const source=[t.table,t.text].filter(Boolean).map(code).join(' + ');
  const center=t.table==='CSKS'||t.table==='CEPC';
  const note=t.count==null&&t.stage&&!t.skipped?('尚未擷取。請從上方選擇「'+stageName(t.stage)+'」。'):
    t.textIssue || (t.pending?.length?'此快照缺少 '+t.pending.map(f=>t.fields[f]||f).join('、')+' 欄位。請更新「'+stageName(t.stage)+'」。':
    t.error || (t.cut?`本表超過擷取上限，只能查詢前 ${num(t.count)} 筆。下列筆數以本機資料為準。`:''));
  $('#page').innerHTML=`<a class="back" href="#${back}">${icon('back',15)} 返回${groupFor(back)?.title||pages[back]||data.modules[t.module]}</a>`+
    section(t.title,source+pill(t),mTag(t.module))+
    '<div id="packagePanel" hidden></div>'+
    `<div class="explain"><div>${icon('info')}<span>${esc(t.note)}${t.globalTable?'　本表為跨用戶端設定。':''}</span></div>
      <p>擷取時間　${stamp(t.time)}　 · 　本機筆數　${t.error?'—':num(t.count)}　 · 　識別鍵　${t.keys.join(' + ')}${t.dated?'　 · 　基準日　'+esc(info?.day):''}${t.table==='CSLA'?'　 · 　文字語言　繁體中文優先':t.text?'　 · 　文字語言　'+esc(info?.language):''}</p></div>
      ${note?`<div class="banner warn">${icon('info')}${esc(note)}</div>`:''}
      ${t.omitted?.length?`<div class="sapVersion adjusted">${icon('info',16)}<span>依本次字典調整查詢，未擷取 ${t.omitted.map(f=>esc(t.fields[f]||f)+' '+code(f)).join('、')}。</span></div>`:''}
      ${t.module==='AB'&&(mask||data.force)?'<p class="centerHint">去識別化模式下無法查看原始程式碼。</p>':''}
      ${center&&t.count&&!t.pending?.length?`<p class="centerHint">名稱與說明依登入語言 ${esc(info?.language)} 讀取。破折號表示沒有對應文字。</p>`:''}
      <div id="sameValues"></div>
      <div class="panel"><div class="tools"><h2>設定明細</h2><span id="companyFilter"></span>
      ${search(center?'搜尋中心代碼、名稱或說明':t.table==='CSLA'?'搜尋作業代碼、名稱、單位或類別':'搜尋本表欄位值')}</div><div id="results"></div></div>`;

  on('input[type=search]','input',e=>{state.q=e.target.value;state.page=1; ++epoch;clearTimeout(timer);timer=setTimeout(drawDetails,160);});
  drawDetails();
}
function recordsTable(t,result){
  const activity=t.table==='CSLA';
  const sources=result.sources;
  // 作業主檔的中文直接放在代碼旁。保留各欄排序及原有同值連結。
  const columns=(activity?[['KOKRS'],['LSTAR','KTEXT','LTEXT'],['LEINH','MSEHL'],['LATYP','DDTEXT'],['DATAB'],['DATBI']]:
    Object.keys(t.fields).map(f=>[f])).map(group=>group.filter(f=>!t.omitted?.includes(f))).filter(group=>group.length);
  const heading=f=>`<button class="sort" data-sort="${f}"><span>${t.fields[f]}<small>${f}</small></span>${state.sort===f?(state.desc?'↓':'↑'):icon('sort',14)}</button>`;
  const subheading=f=>`<button class="textSort" data-sort="${f}" title="依${t.fields[f]}排序">${f}${state.sort===f?(state.desc?'↓':'↑'):''}</button>`;
  const header=columns.map(([key,...texts],j)=>`<th>${heading(key)}${texts.length?`<div class="textSorts">${texts.map(subheading).join('')}</div>`:''}</th>${sources&&j===0?'<th class="srcHead">程式碼<small>SAP ADT</small></th>':''}`).join('');
  const rows=result.rows.map((row,i)=>`<tr>${columns.map(([key,label,description],j)=>{
    const value=linkValue(result.refs[i]?.[key],row[key]);
    if(!label)return `<td data-sap-value>${value}</td>${sources&&j===0?sourceAction(sources[i],i):''}`;
    const text=row[label]||row[description]||'—';
    return `<td class="activityText" data-sap-value><div>${value} <span>${esc(text)}</span></div>${description&&row[description]&&row[description]!==text?`<small>${esc(row[description])}</small>`:''}</td>`;
  }).join('')}</tr>`).join('');
  return `<div class="scroll records"><table class="${activity?'activityTable':''}"><thead><tr>${header}</tr></thead><tbody>${rows}</tbody></table></div>`;
}
async function drawDetails() {
  const current=++epoch;
  const table=routeParts()[1], t=tables[table];
  try {
    const result=await api('details',{...state,table});
    if(current!==epoch)return;
    state.page=result.page;
    sameValues(result,t);
    if(result.exact&&$('#packagePanel')?.hidden&&typeof openPackageTree==='function')openPackageTree(t,result.exact);
    $('#companyFilter').innerHTML=result.company?`<a class="chip" href="${tableURL(t.table)}">公司 ${esc(result.company)} ${icon('close',14)}</a>`:'';
    $('#results').innerHTML=recordsTable(t,result)+
      (result.total?pageBar(result.total,state.size,result.page,'筆',true):empty(t.skipped?'此版本已略過本表。':t.error?'這張表尚未取得資料。':'找不到符合的資料。'));
    bindPage(drawDetails);
    document.querySelectorAll('#results [data-source]').forEach(b=>b.onclick=()=>{
      const i=Number(b.dataset.source);
      askSource(t,result.rows[i],result.sources[i]);
    });
    document.querySelectorAll('[data-sort]').forEach(b=>b.onclick=()=>{
      const f=b.dataset.sort; state.desc=state.sort===f && !state.desc;
      state.sort=f;state.page=1;drawDetails();
    });
  }catch(e){if(current===epoch) toast(e.message);}
}
let guideInfo=null;
async function guidePage(){
  const revision=++epoch;
  $('#page').innerHTML=section('手冊對照','正在核對本機物件索引…');
  try{
    const index=guideInfo||await api('guide');
    if(revision!==epoch)return;
    guideInfo=index;
    const counts=Object.fromEntries(Object.keys(index.kinds).map(k=>[k,index.entries.filter(e=>e.kind===k).length]));
    const customReady=data.stages.find(g=>g.key==='custom')?.complete;
    const result=index.issue||(!index.visible?'去識別化或尚無快照時，隱藏參考物件名稱。':!index.compared?'本機無此連線的專案名稱索引，仍可查詢設定表與客製物件。':customReady?
      `增強參考名稱 ${num(index.compared)} 個，快照中有 ${num(index.found)} 個同名物件。名稱相同不代表已啟用。`:'擷取「客製與增強」後可比對手冊內的技術名稱。');
    const selector=(id,label,choices,value)=>`<label class="select">${icon('filter',16)}
      <select id="${id}" aria-label="${label}"><option value="">${label}</option>${Object.entries(choices).map(([k,v])=>`<option value="${esc(k)}" ${value===k?'selected':''}>${esc(v)}</option>`).join('')}</select>${icon('down',14)}</label>`;
    $('#page').innerHTML=section('手冊對照',`${Object.keys(index.documents).length} 份文件　·　${index.entries.length} 個主題　·　${Object.entries(index.kinds).map(([k,v])=>v+' '+counts[k]).join('　')}`)+
      `<div class="explain"><div>${icon('info')}<span>直接對應表示可查主要設定表。部分核對仍須確認相關欄位、規則或程式邏輯。操作說明不會執行。${esc(result)}</span></div></div>
      <div class="panel guidePanel"><div class="tools guideTools">${search('搜尋主題、交易碼、表名或物件')}
      ${selector('guideDoc','全部文件',index.documents,state.doc)}${selector('guideKind','全部類型',index.kinds,state.kind)}
      ${selector('guideReady','擷取狀態',{ready:'均已擷取',missing:'仍待擷取',found:'物件同名'},state.ready)}</div>
      <div id="results"></div></div>`;
    bindSearch(drawGuide);
    for(const [id,key] of [['guideDoc','doc'],['guideKind','kind'],['guideReady','ready']]){
      on('#'+id,'change',e=>{state[key]=e.target.value;state.page=1;drawGuide();});
    }
    drawGuide();
  }catch(e){if(revision===epoch)$('#page').innerHTML=empty(e.message);}
}
function drawGuide(){
  const {documents,kinds,entries}=guideInfo;
  const terms=state.q.toLowerCase().trim().split(/\s+/);
  const filtered=entries.filter(item=>{
    if(state.doc&&state.doc!==item.source || state.kind&&state.kind!==item.kind)return false;
    const required=item.tables.map(t=>tables[t]).filter(t=>!t.skipped);
    const ready=required.length>0&&required.every(t=>t.time&&!t.error&&!t.cut&&!t.pending?.length);
    if(state.ready==='ready'&&!ready||state.ready==='missing'&&(!required.length||ready)||
        state.ready==='found'&&!item.objects.some(o=>o.refs.length))return false;
    const text=[...BQi18n.labels(documents[item.source]),...BQi18n.labels(item.title),
      ...item.codes,...item.tables,...required.flatMap(t=>BQi18n.labels(t.title)),...item.objects.map(o=>o.name)].join(' ').toLowerCase();
    return terms.every(w=>text.includes(w));
  });
  const size=12;state.page=Math.max(1,Math.min(state.page,Math.ceil(filtered.length/size)));
  const chunks=filtered.slice((state.page-1)*size,state.page*size);
  const tableLink=id=>{
    const t=tables[id], n=t.skipped?'版本略過':t.count==null?stageName(t.stage):t.error?'未取得':num(t.count)+(t.cut?'+':'');
    return `<a class="guideSource ${t.count==null?'pending':''}" title="${esc(t.title+' · '+stageName(t.stage))}" href="${tableURL(id)}">${esc(id)} <small>${esc(n)}</small></a>`;
  };
  $('#results').innerHTML=chunks.length?`<div class="scroll"><table class="guideList"><thead><tr><th>設定主題與參考交易碼</th><th>對應程度</th><th>設定表與本機筆數</th></tr></thead>
      <tbody>${chunks.map(item=>`<tr><td><small>${esc(documents[item.source])}　·　${item.number}</small><strong>${esc(item.title)}</strong>
        ${item.codes.length?`<div class="guideCodes">${item.codes.map(code).join(' ')}</div>`:''}</td>
      <td><span class="state ${item.kind==='direct'?'good':item.kind==='step'?'neutral':'warn'}">${esc(kinds[item.kind])}</span></td>
      <td><div class="guideTables">${item.tables.map(tableLink).join('')||'<span class="muted">流程參考</span>'}</div>
      ${item.objects.length?`<div class="guideObjects">${item.objects.map(o=>o.refs.length?linkValue(o.refs[0],o.name):code(o.name)).join(' ')}</div>`:''}</td></tr>`).join('')}</tbody></table></div>`+
      pageBar(filtered.length,size,state.page,'項'):empty('找不到相關主題，請調整關鍵字或篩選條件。');
  bindPage(drawGuide);
}

function historyPage() {
  $('#page').innerHTML=section(pages.history,'各組獨立更新，保留最近 20 次完成紀錄。')+
    (info?systemNote():'')+
    (info?`<div class="panel"><div class="scroll"><table><thead><tr><th>完成時間</th><th>組別</th><th>SAP 版本</th><th>耗時</th><th>擷取筆數</th><th>基準日</th><th class="number">本機總筆數</th><th>部分資料</th><th>版本略過</th><th>調整欄位</th><th>未取得</th></tr></thead>
    <tbody>${info.history.map(h=>`<tr><td>${stamp(h.time)}</td><td>${esc(h.stage?stageName(h.stage):'舊版快照')}</td><td>${esc(h.system?.label||"未記錄")}</td><td>${spanTime(h.seconds)}</td><td>${num(h.rows??h.count)}</td><td>${esc(h.day)}</td><td class="number">${num(h.count)}</td><td>${h.cuts.length}</td><td>${h.skipped?.length||0}</td><td>${h.adapted?.length||0}</td><td>${h.errors.length}</td></tr>`).join('')}</tbody></table></div></div>
    <div class="title"><div><h2>設定表異動</h2><p>${info.history.length>1?'列出各表上次更新與該組前一版的差異。缺少資料、欄位範圍改變或基準日不同時不比較。':'目前為第一版。下次更新後可比較新增、修改和移除筆數。'}</p></div></div>
    <div class="panel"><div class="scroll"><table><thead><tr><th>設定項目</th><th>資料表</th><th>組別</th><th>上次擷取</th><th>狀態</th><th>新增</th><th>修改</th><th>移除</th></tr></thead><tbody>
    ${[...data.tables].sort((a,b)=>(Number(!!b.time&&!!(b.cut||b.error||b.omitted?.length))-Number(!!a.time&&!!(a.cut||a.error||a.omitted?.length)))).map(t=>`<tr><td><a class="link" href="${tableURL(t.table)}">${t.title}</a></td><td>${code(t.table)}</td><td>${esc(stageName(t.stage))}</td><td>${stamp(t.time)}</td><td>${pill(t)}</td>${[0,1,2].map(i=>`<td>${num(t.changes?.[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div></div>`:empty('尚無快照紀錄。'));
}
let editorPending=false;
function syncEditor(active){
  if(editorPending!==active){
    editorPending=active;
    if(active && updateDialog.open)updateDialog.close();
    drawStages();
  }
  for(const node of document.querySelectorAll('#editSettings,#capEdit,#errorEdit')){
    node.disabled=active||working;
    node.textContent=active?'請在 Windows 視窗完成設定':'修改登入與擷取設定';
  }
}
async function openEditor(){
  if(working||editorPending||!data?.revision)return;
  syncEditor(true);
  try{
    await api('edit-settings',{confirmed:true,ui:document.documentElement.lang});
    check();
  }catch(e){
    syncEditor(false);
    const target=document.querySelector('#dialog[open] #editMessage,#capture[open] #capNote');
    if(target)target.textContent=e.message;else notice(e.message,'bad');
  }
}
// 操作圖只讀取隨程式發行的圖檔，保持下層設定視窗及編輯狀態。
function showConnectionGuide(){
  const viewer=$('#connectionGuide');
  const tabs=[...viewer.querySelectorAll('[role=tab]')];
  const close=$('#connectionGuideClose');
  close.innerHTML=icon('close');
  close.onclick=()=>viewer.close();
  function select(index){
    for(const [i,tab] of tabs.entries()){
      const current=i===index;
      const panel=document.getElementById(tab.getAttribute('aria-controls'));
      tab.setAttribute('aria-selected',String(current));
      tab.tabIndex=current?0:-1;
      panel.hidden=!current;
      if(!current)continue;
      panel.scrollTop=0;
      const image=panel.querySelector('img');
      if(!image.hasAttribute('src')||image.hidden){
        image.hidden=false;
        const figure=image.parentElement;
        figure.querySelector('p')?.remove();
        image.onerror=()=>{
          image.hidden=true;
          const hint=document.createElement('p');
          hint.setAttribute('role','status');
          hint.textContent='操作圖無法載入，請依文字步驟核對。';
          figure.append(hint);
        };
        image.src=image.dataset.src;
      }
    }
    tabs[index].focus({preventScroll:true});
    viewer.scrollTop=0;
  }
  tabs.forEach((tab,i)=>{
    tab.onclick=()=>select(i);
    tab.onkeydown=e=>{
      const pos={ArrowLeft:(i+tabs.length-1)%tabs.length,ArrowRight:(i+1)%tabs.length,
                 Home:0,End:tabs.length-1}[e.key];
      if(!Number.isInteger(pos))return;
      e.preventDefault();
      select(pos);
    };
  });
  viewer.showModal();
  select(0);
}
function settingsDialog() {
  if(!data)return;
  document.body.classList.remove('open');
  const dlg=$('#dialog');
  dlg.innerHTML=`<div class="tools"><h2 id="dialog-title">連線與資料設定</h2><button class="icon" aria-label="關閉">${icon('close')}</button></div>
    <section><div class="settingsActions">
      <button type="button" class="primary" id="editSettings">修改登入與擷取設定</button>
      <button type="button" class="light" id="viewConnectionGuide" aria-haspopup="dialog" aria-controls="connectionGuide">${icon('image',17)}查看操作圖</button>
    </div>
    <p id="editMessage" role="status">在本機 Windows 視窗修改帳號、密碼及 SAP 登入語言。「擷取選項」可調整每表上限、基準日與逾時秒數。儲存後會切換本機快照，確認更新後才會擷取資料。</p>
    <dl><dt>執行版本</dt><dd>Blueprint Query ${esc(data.version||'舊版')}</dd><dt>登入來源</dt><dd>${data.issue?'設定待確認':data.shared?'SAP_AI 專案設定':'ADT.ini'}</dd>
    <dt>SAP 產品</dt><dd>${esc(info?.system?.label||'下次更新時辨識')}</dd>
    <dt>軟體元件</dt><dd>${esc(componentLine(info?.system)||'—')}</dd>
    <dt>登入用戶端</dt><dd>${esc(data.loginClient||info?.client||'—')}</dd>
    <dt>SAP 登入語言</dt><dd translate="no">${esc(sapLanguage(data.loginLanguage||info?.language))}</dd>
    <dt>SAP 憑證驗證設定</dt><dd>${data.verifyTls===false?'略過（僅加密）':data.verifyTls===true?'啟用':'待確認'}</dd>
    <dt>ADT.ini 保護</dt><dd>${data.configEncrypted===true?'Windows 帳號加密':data.configEncrypted===false?'尚未加密':'待確認'}</dd>
    <dt>每表上限</dt><dd>${data.limit===0?'不限制':num(data.limit)}</dd><dt>逾時秒數</dt><dd>${num(data.timeout||null)}</dd>
    <dt>擷取基準日</dt><dd>${data.today?'擷取當日':esc(data.fetchDay||'—')}</dd>
    <dt>快照基準日</dt><dd>${esc(info?data.day:'—')}</dd>
    <dt>快照去識別化</dt><dd>${data.issue?'—':data.force?'開啟':'已停用'}</dd></dl>
    ${data.verifyTls===false?'<p>HTTPS 連線會加密，但沒有驗證 SAP 伺服器身分。請確認網址與網路可信任。需要驗證時，可在連線設定勾選「驗證 SAP 伺服器憑證」。</p>':''}
    <h4>去識別化</h4><p>勾選「去識別化保存快照」後，新快照使用代碼別名，與原始快照分開保存。舊的原始檔仍會保留。</p>
    <p>右上方眼睛按鈕只切換這個分頁的顯示。關閉分頁即重設，不影響設定檔與已儲存的資料。</p>
    <h4>移機與本機資料</h4><p>快照、前一版、金鑰及首次檢視紀錄集中在 ${code('local')} 內。移機重抓時請略過該資料夾。每個客戶請使用獨立資料夾。</p>
      <h4>本機查詢</h4><p>${data.limit===0?'更新時分批讀取整張表，核對 SAP 筆數後儲存。':''}首次只擷取核心設定。更新前以 CVERS 自動辨識 ECC 或 S/4HANA，再依 DD03L 選取適用欄位。相同版本各組分別更新，若 SAP 版本改變，請先更新核心再重新擷取其他組。預估依參考環境或該組最近一次完成紀錄計算。設定紀錄代表系統已定義的內容，實際使用情形仍需業務確認。</p></section>`;
  dlg.querySelector('button').onclick=()=>dlg.close();
  $('#viewConnectionGuide').onclick=showConnectionGuide;
  $('#editSettings').onclick=openEditor;syncEditor(editorPending);dlg.showModal();
}
function render(reset=false) {
  if(typeof packageSession==='function')packageSession();
  dismissSource();
  if(updateDialog.open)updateDialog.close();
  clearTimeout(timer); ++epoch;
  const next=location.hash.slice(1);
  const [kind,id,revision,field,pos,plant]=routeParts();
  wireObserver?.disconnect();
  highlightLinks(null);
  document.body.classList.remove('wideMap');
  if(!reset && groupFor(route)) groupStates[route]={...state};
  if(!reset && (groupFor(route)||route==='home'||route==='guide'||route.startsWith('mod/')))lastList={...state,route};
  if(!reset && route==='org')lastOrg={...state};
  route=kind==='org'?'org':Object.hasOwn(pages,next) || groupFor(next) || (kind==='mod' && modules.includes(id)) ||
    (kind==='table' && Object.hasOwn(tables,id)) ? next : 'home';
  state={page:1,size:20,q:'',company:'',filter:'all'};
  if(groupFor(route)||route==='home'||route==='guide'||route==='history'||route.startsWith('mod/'))lastOrg=null;
  if(groupFor(route) && groupStates[route])state={...groupStates[route]};
  if(!reset && lastList?.route===route) state={...lastList};
  if(route==='org' && lastOrg) state={...lastOrg};
  if(kind==='table' && revision) {
    if(revision===info?.id && /^\d+$/.test(pos)) {
      if(field==='company')state.companySlot=Number(pos);
      else Object.assign(state,{field,pos:Number(pos)});
    }else toast('快照已切換，舊連結已失效。請重新點選代碼。');
  }
  if(kind==='org' && id) {
    if(id===info?.id && /^\d+$/.test(revision) && Object.hasOwn(diagramModes,field) &&
        /^(?:auto|-1|\d+)$/.test(pos) && /^(?:-1|\d+)$/.test(plant)){
      resetPlants();
      Object.assign(state,{slot:Number(revision),diagram:field,company:'',q:'',plant:Number(plant),plantPage:1});
      if(pos!=='auto')state.sale=Number(pos);
    }else toast('這個組織連結已失效，請重新選擇公司。');
    // 連結只用於定位。離開再返回時，保留使用者後來選取的範圍與圖別。
    history.replaceState(null,'','#org');
  }
  if(focusTable && focusTable.id===id) Object.assign(state,focusTable);
  focusTable=null;
  document.body.classList.remove('open'); setNav();
  setStageVisibility();
  const name=groupFor(route)?.title||pages[route]||tables[id]?.title||data.modules[id];
  document.title=name+' · Blueprint Query '+(data.version||'');
  $('#crumb').innerHTML=`<a href="#home">SAP 企業藍圖</a>${icon('right',14)}<b>${esc(name)}</b>`;
  if(groupFor(route)) groupPage();
  else if(route==='org') organization();
  else if(route==='history') historyPage();
  else if(route==='guide') guidePage();
  else if(route.startsWith('table/')) detail(tables[id]);
  else list(route==='home'?'':id);
  window.scrollTo(0,0);
}
async function load(restore=false,refreshed=false) {
  const orgState=route==='org'?state:lastOrg;
  const slot=restore && orgState?.company ? orgState.slot : null;
  const overview=await api('overview',{slot,bookmark:refreshed?orgState?.bookmark:undefined});
  data=overview;modules=Object.keys(data.modules);guideInfo=null;
  if(data.stages)pages.guide='手冊對照';else delete pages.guide;
  info=data.info;tables=Object.fromEntries(data.tables.map(t=>[t.table,t]));
  if(refreshed && groupFor(route)) groupStates[route]={...state};
  if(!refreshed) groupStates={}; // 切換遮蔽模式時清除搜尋值。
  lastOrg=lastList=focusTable=null;
  if(overview.company) {
    lastOrg={page:Math.floor(slot/20)+1,company:overview.company,slot,q:'',
      diagram:orgState.diagram,plant:orgState.plant,sale:orgState.sale,plantPage:orgState.plantPage,
      left:orgState.left,right:orgState.right,wide:orgState.wide};
  }
  if(overview.resume && !overview.resume.missing) {
    lastOrg={...overview.resume,diagram:orgState.diagram,wide:orgState.wide};
    if(!overview.resume.changed)lastOrg.bookmark=orgState.bookmark;
  }
  if(!data.stages)notice('舊版入口可繼續查詢原快照。請重新雙擊 Blueprint Query.bat 開啟新版。');
  else if(data.issue) notice(data.issue,'bad');
  else if(overview.resume?.missing)notice('原公司代碼已不在新快照內。請重新選取公司。');
  else if(overview.resume?.changed)notice('原指派已變更，請核對新快照的銷售組織與工廠。');
  else if(!info && !working) notice('這組設定尚無本機快照，請點選上方「核心設定」。');
  else if(!working) notice('');
  drawStages();render(true);
}
function spanTime(seconds){
  if(seconds==null)return '—';
  const mins=Math.floor(seconds/60), left=seconds%60;
  if(mins>=60)return Math.floor(mins/60)+' 小時 '+(mins%60)+' 分';
  return mins?mins+' 分'+(left?' '+left+' 秒':''):left+' 秒';
}
function timeRange(group){
  const {low,high}=group;
  if(low>=60 && high>120)return Math.max(1,Math.floor(low/60))+'–'+Math.ceil(high/60)+' 分鐘';
  if(high<=120)return low+'–'+high+' 秒';
  return spanTime(low)+'–'+spanTime(high);
}
function stageName(key){return data?.stages?.find(g=>g.key===key)?.title||'整批更新';}
// 所有手動更新都先核對同一份本機估算。只有確認按鈕會送出更新請求。
const updateDialog=$('#confirmUpdate'), updateStage=$('#updateStage');
let fixedStage='';
function selectedUpdate(){
  return data?.stages?.find(g=>g.key===updateStage.value && (!fixedStage||g.key===fixedStage)
    && (info||g.key==='core'));
}
function describeUpdate(){
  const g=selectedUpdate();
  $('#updateAccept').disabled=!g||working||!!data.issue;
  if(!g)return;
  $('#updateDescription').textContent=g.description+(info?.system?.label?'　目前快照為 '+info.system.label+'。':'')+
    (g.excluded?`依上次版本，清單中有 ${g.excluded} 張表不適用。實際範圍會在連線後重新核對。`:'');
  $('#updateTables').textContent=num(g.tables-(g.excluded||0))+' 張';
  $('#updateRows').textContent='約 '+num(g.rows)+' 筆';
  $('#updateTime').textContent=timeRange(g);
  $('#updateLast').textContent=stamp(g.time);
}
function confirmUpdate(key=''){
  if(working||editorPending||!data?.stages||data.issue||updateDialog.open)return;
  const groups=data.stages.filter(g=>info||g.key==='core');
  const currentTable=route.startsWith('table/')?tables[routeParts()[1]]:null;
  const preferred=key||groupFor(route)?.key||currentTable?.stage||'core';
  fixedStage=key;
  updateStage.replaceChildren(...groups.map(g=>new Option(g.title,g.key)));
  updateStage.value=groups.some(g=>g.key===preferred)?preferred:'core';
  updateStage.disabled=!!key||groups.length===1;
  if(!selectedUpdate())return;
  describeUpdate();
  updateDialog.showModal();
  $('#updateCancel').focus();
}
$('#updateClose').innerHTML=icon('close',19);
$('#toggleStages').innerHTML=icon('down',15);
on('#updateStage','change',describeUpdate);
for(const id of ['#updateCancel','#updateClose'])on(id,'click',()=>updateDialog.close());
on('#confirmUpdate','click',e=>{
  if(e.target!==updateDialog)return;
  const box=updateDialog.getBoundingClientRect();
  if(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom)updateDialog.close();
});
on('#updateAccept','click',()=>{
  const g=selectedUpdate();
  if(!updateDialog.open||!g||working||data.issue)return;
  $('#updateAccept').disabled=true;
  updateDialog.close();
  check(g.key);
});
let currentStage='',stageFolded=false;
function setStageVisibility(){
  const hidden=!data?.stages || (groupFor(route)?groupFolded:stageFolded);
  $('#stageOptions').hidden=hidden;
  const toggle=$('#toggleStages');
  toggle.setAttribute('aria-expanded',String(!hidden));
  toggle.title=hidden?'展開分組選項':'收合分組選項';
  toggle.setAttribute('aria-label',toggle.title);
  toggle.disabled=!data?.stages;
  $('#refresh').disabled=working||editorPending||!data?.stages||!!data.issue;
}
function drawStages(){
  const pane=$('#stageOptions'), groups=data?.stages;
  setStageVisibility();
  if(!groups)return;
  const actions=groups.map((g,i)=>{
    const running=working && currentStage===g.key;
    const label=running?'更新中':g.time?'更新':'擷取';
    const loaded=g.complete?stamp(g.time).slice(5,16):'已讀 '+g.ready+'/'+(g.tables-(g.skipped||0))+' 表';
    const incomplete=data.tables.some(t=>t.stage===g.key&&t.pending?.length);
    const status=running?'正在讀取 SAP':g.time?loaded+'　'+num(g.count)+' 筆'+(incomplete?'（缺少欄位）':g.partial?'（部分）':'')+(g.skipped?' · 略過 '+g.skipped+' 表':''):'尚未擷取';
    const source=g.measured?'依上次耗時 '+spanTime(g.measured)+' 估算':'依參考環境估算，實際時間依 SAP 與網路而異';
    const off=working||editorPending||(!info&&g.key!=='core')||data.issue;
    const button=`<button type="button" class="stageBtn ${g.complete?'ready':''} ${running?'running':''}"
        data-stage="${g.key}" aria-haspopup="dialog" ${off?'disabled':''} title="${esc(g.description)}　·　${esc(source)}${g.time?'　上次擷取 '+stamp(g.time):''}">
      <span class="stageTitle"><span class="stageIcon">${icon(['org','table','braces','db'][i],17)}</span>
      <b>${esc(g.title)}</b><small>${g.tables-(g.excluded||0)} 表</small><em>${icon(running?'refresh':g.time?'refresh':'download',14)} ${label}</em></span>
      <span class="stageSize">約 <strong>${num(g.rows)}</strong> 筆 <i>·</i> ${timeRange(g)}</span>
      <span class="stageLast">${g.complete?icon('check',13):icon('time',13)} ${esc(status)}</span>
    </button>`;
    if(!groupFor(g.key))return button;
    return `<div class="stageChoice">${button}<a href="#${g.key}" aria-label="瀏覽${esc(g.title)}本機資料">瀏覽 ${icon('right',13)}</a></div>`;
  }).join('');
  pane.innerHTML=`<div class="stageGrid">${actions}</div>`;
  pane.querySelectorAll('[data-stage]').forEach(button=>button.onclick=()=>{
    confirmUpdate(button.dataset.stage);
  });
}
function busy(flag,stage=''){
  const changed=working!==flag||currentStage!==stage;
  working=flag;currentStage=stage;
  if(flag && updateDialog.open)updateDialog.close();
  const toggle=$('#refresh');
  toggle.innerHTML=icon('refresh')+(flag?'更新中':'更新資料');
  toggle.classList.toggle('busy',flag);
  if(changed){drawStages();updateGroupButton();}
}
// 只在首次有效快照顯示。讀取搬入的快照時，來源筆數沿用當時的計數。
let capStatus, capTicket='', capHidden=false, capAck='';
function paintCapture(){
  if(!capStatus)return;
  const {first,step,busy:running,error}=capStatus;
  const fromCache=first.mode==='cache', list=first.records;
  const lines=Object.values(tables).filter(t=>fromCache?!!list[t.table]:t.stage===capStatus.stage).map(t=>({...t,capture:list[t.table]||{state:'pending'}}));
  const issue=x=>['failed','limited'].includes(x);
  const done=lines.filter(t=>['done','limited','adapted'].includes(t.capture.state)).length;
  const skipped=lines.filter(t=>t.capture.state==='skipped').length;
  const bad=lines.filter(t=>issue(t.capture.state)).length;
  const processed=lines.filter(t=>['done','limited','failed','skipped','adapted'].includes(t.capture.state)).length;
  const count=lines.reduce((v,t)=>v+(t.capture.count||0),0);
  $('#capStage').textContent='Blueprint Query '+(data.version||'舊版')+'　·　'+(fromCache?'本機快照  /  首次驗證':'SAP ADT  /  首次擷取  ·  '+stageName(capStatus.stage));
  const current=capStatus.system||info?.system;
  if(current?.label)$('#capStage').textContent+='　·　'+current.label;
  $('#capture-title').textContent=fromCache?'已讀取搬入或既有的快照':running?'正在擷取'+stageName(capStatus.stage):error?'首次擷取中止':bad?'擷取完成，有項目需要確認':'首次擷取完成';
  $('#capText').textContent=error||(running ? step+'　已用 '+spanTime(capStatus.elapsed) : `${stamp(first.time)}　${!fromCache&&first.seconds?'耗時 '+spanTime(first.seconds)+'　':''}${fromCache?'已從 local 載入，未連線至 SAP。':'資料已儲存於 local，可直接在本機查詢。'}`);
  $('#capProgress').max=lines.length||1;$('#capProgress').value=processed;
  $('#capStats').innerHTML=`<span>已擷取 <b>${done} / ${lines.length}</b> 表</span><span>已讀 <b>${num(count)}</b> 筆</span><span>需確認 <b>${bad}</b> 表</span>${skipped?`<span>版本略過 <b>${skipped}</b> 表</span>`:''}`;
  const term=$('#capSearch').value.trim().toLowerCase(), filter=$('#capFilter').value;
  const labels={skipped:['版本略過','neutral'],adapted:['已調整欄位','good'],pending:['等候中','neutral'],reading:['擷取中','warn'],done:['完成','good'],failed:['未取得','bad'],limited:['部分','warn']};
  const priority={reading:0,failed:1,limited:2,skipped:3,adapted:4,done:5,pending:6};
  const matches=lines.filter(t=>(!filter||filter===t.capture.state||(filter==='issue'&&issue(t.capture.state)))&&
    [t.module,t.table,...BQi18n.labels(t.title)].join(' ').toLowerCase().includes(term));
  matches.sort((a,b)=>priority[a.capture.state]-priority[b.capture.state]);
  const scroll=$('.capScroll').scrollTop;
  $('#capRows').innerHTML=matches.map(t=>{
    const r=t.capture,[label,kind]=labels[r.state];
    return `<tr class="cap-${r.state}"><td>${mTag(t.module)}</td><td><b>${esc(t.table)}</b><small>${esc(t.title)}</small>${r.error?`<small class="${issue(r.state)?'capError':''}">${esc(r.error)}</small>`:''}</td><td>${r.state==='skipped'?'—':num(r.count)}</td><td>${num(r.total)}</td><td><span class="state ${kind}">${label}</span></td></tr>`;
  }).join('')||'<tr><td colspan="5">沒有符合條件的項目</td></tr>';
  $('.capScroll').scrollTop=scroll;
  $('#capNote').textContent=running?'保留 BAT 視窗即可繼續擷取。':error?'請核對連線設定，再按「核心設定」。':fromCache?'來源筆數沿用當次紀錄，未記錄時顯示 —。':'下次啟動會直接進入本機查詢。';
  $('#capEdit').hidden=!error||running;
  $('#capClose').textContent=running?'背景繼續':error?'返回入口':'進入查詢';
}
function showCapture(status){
  if(!status.first)return;
  const first=status.first, dlg=$('#capture');
  const wasBusy=capStatus?.busy;
  if(first.ticket!==capTicket){
    capTicket=first.ticket;capHidden=false;$('#capSearch').value='';$('#capFilter').value='';
  }
  capStatus=status;
  if(wasBusy&&!status.busy)capHidden=false;
  if(capHidden)return;
  paintCapture();
  if(!dlg.open)dlg.showModal();
  if(!status.busy && first.id && capAck!==capTicket){
    capAck=capTicket;
    api('reviewed',{ticket:capTicket}).catch(()=>{$('#capNote').textContent='無法記錄首次檢視，下次啟動可能再次顯示。';});
  }
}
on('#capSearch','input',paintCapture);
on('#capFilter','change',paintCapture);
on('#capClose','click',()=>$('#capture').close());
on('#capEdit','click',openEditor);
on('#capture','close',()=>{capHidden=true;});
let statusRequest=0;
async function check(trigger='') {
  const request=++statusRequest;
  clearTimeout(pollTimer);
  if(trigger) busy(true,trigger);
  try {
    const status=await api(trigger?'refresh':'status',trigger?{stage:trigger,confirmed:true}:{});
    if(request!==statusRequest)return;
    if(status.revision && data?.revision && status.revision!==data.revision){
      // 重建分頁以清除前一連線的明細、原始碼、書籤與快取，保留本分頁的遮蔽選項。
      ++epoch; dismissSource();
      document.querySelectorAll('dialog[open]').forEach(d=>d.close());
      document.body.replaceChildren();
      sessionStorage.setItem('bqSettingsChanged',status.revision);
      history.replaceState(null,'','#home');
      location.reload();
      return;
    }
    const wasEditing=editorPending;
    const editing=status.editor?.state==='open';
    syncEditor(editing);
    const finished=!status.busy && (working || (prevRun!==undefined && prevRun!==status.run) || (status.first?.id&&!info));
    prevRun=status.run;busy(status.busy,status.busy?status.stage:'');
    showCapture(status);
    if(wasEditing&&!editing){
      const note=status.editor?.state==='cancelled'?'已取消，原設定未變更。':'無法開啟或套用設定。請核對本機視窗及設定檔權限。';
      const target=document.querySelector('#dialog[open] #editMessage,#capture[open] #capNote');
      if(target)target.textContent=note;else toast(note);
    }
    if(working) {
      $('#notice').innerHTML=`<div class="banner progress">${icon('refresh')}<strong>${esc(stageName(status.stage))}　${esc(status.step)}</strong><span>已用 ${spanTime(status.elapsed)}</span>
      <progress max="${status.total}" value="${status.done}"></progress><span>${status.done} / ${status.total}</span>${status.first?'<button id="capOpen" class="light">擷取明細</button>':''}</div>`;
      on('#capOpen','click',()=>{capHidden=false;showCapture(status);});
    } else {
      if(finished) {
        await load(false,true);
        if(!status.error && info) toast(info.history[0].errors.length?'已更新可讀取的資料，請查看更新紀錄。':'本機快照已更新');
      }
      if(status.error||data.issue){
        const error=status.error||data.issue;
        if($('#notice .banner span')?.textContent!==BQi18n.t(error+(info?' 目前顯示上次成功的快照。':''))||!$('#errorEdit')){
          notice(error+(info?' 目前顯示上次成功的快照。':''),'bad');
          const button=document.createElement('button');
          button.className='light';button.id='errorEdit';button.onclick=openEditor;
          $('#notice .banner').append(button);
        }
        syncEditor(editing);
      }
    }
  } catch(e) {
    if(request!==statusRequest)return;
    busy(false);notice(e.message,'bad');
  }
  if(request!==statusRequest)return;
  clearTimeout(pollTimer);
  pollTimer=setTimeout(()=>check(),working||editorPending?750:12000);
}
function showTheme(dark){
  const button=$('#theme');
  document.documentElement.dataset.theme=dark?'dark':'light';
  button.setAttribute('aria-pressed',String(dark));
  button.setAttribute('aria-label',dark?'淺色模式':'深色模式');
  button.title=dark?'切換到淺色模式':'切換到深色模式';
  button.innerHTML=icon(dark?'sun':'moon',17)+'<span>'+(dark?'淺色模式':'深色模式')+'</span>';
}
showTheme(document.documentElement.dataset.theme==='dark');
on('#theme','click',()=>{
  showTheme(document.documentElement.dataset.theme!=='dark');
  try {localStorage.setItem(themeKey,document.documentElement.dataset.theme);}
  catch {toast('已切換外觀，瀏覽器未允許儲存偏好。');}
});
window.addEventListener('storage',e=>{if(e.key===themeKey)showTheme(e.newValue==='dark');});
$('#menu').innerHTML=icon('menu',20);$('#settings').innerHTML=icon('settings',20)+'連線設定';
on('#menu','click',()=>{
  if(state.wide && route==='org')setWideMap(false);
  else document.body.classList.toggle(innerWidth<=900?'open':'compact');
});
on('#backdrop','click',()=>document.body.classList.remove('open'));
on('#nav','click',()=>document.body.classList.remove('open'));
on('#settings','click',settingsDialog);
on('#refresh','click',()=>confirmUpdate());
on('#toggleStages','click',()=>{
  if(groupFor(route)) groupFolded=!groupFolded;
  else stageFolded=!stageFolded;
  drawStages();
  if(!$('#stageOptions').hidden)window.scrollTo({top:0,behavior:'smooth'});
});
on('#privacy','click',async()=>{
  if(data.force)return;
  mask=!mask;sessionStorage.setItem('mask',mask?'1':'0');
  ++epoch; clearTimeout(timer);
  $('#page').innerHTML='<div class="empty">正在切換資料顯示…</div>';
  $('#local').innerHTML='';$('#dialog').innerHTML='';$('#privacy').disabled=true;
  try {await load(true);toast(mask?'本分頁已去識別化，原始快照保持不變。':'已顯示原始設定值。');}
  catch(e){notice(e.message,'bad');$('#privacy').disabled=false;}
});
on('body','keydown',e=>{
  if(updateDialog.open||$('#sourceConfirm').open||$('#sourceViewer').open||$('#connectionGuide')?.open)return;
  if(e.key==='/' && !e.target.matches('input,select') && !$('#dialog').open && !$('#capture').open){
    e.preventDefault();
    if(state.wide && route==='org')setWideMap(false);
    $('input[type=search]')?.focus();
  }
  if(e.key==='Escape'){
    document.body.classList.remove('open');
    if(document.body.classList.contains('wideMap'))$('#enlarge')?.click();
  }
});
window.addEventListener('hashchange',()=>{if(data)render();});
busy(false);
function sapLanguage(code){
  return ({ZF:'繁體中文 (ZF)',EN:'English (EN)',JA:'日本語 (JA)',ZH:'简体中文 (ZH)'})[code]||code||'—';
}
window.addEventListener('focus',()=>{if(data?.stages&&!working)check();});
load().then(async()=>{
  const changed=sessionStorage.getItem('bqSettingsChanged');
  sessionStorage.removeItem('bqSettingsChanged');
  if(data?.stages)await check();else $('#refresh').disabled=true;
  if(changed && changed===data?.revision && !data.issue){
    if(!info)confirmUpdate('core');
    else toast('已套用連線設定，正在使用本機快照。');
  }
}).catch(e=>notice(e.message,'bad'));
