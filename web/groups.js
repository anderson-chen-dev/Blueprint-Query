'use strict';
// 每個專區只保留這個分頁上的篩選。查詢字串不寫進網址或磁碟。
let groupStates={}, groupFolded=true;
function groupFor(key) {
  return key==='modules' && data?.stages?.find(g=>g.key===key);
}
function groupOrigin(){
  return groupFor(route) || (route.startsWith('table/') && !lastOrg && groupFor(lastList?.route));
}
function groupNavigation(){
  const g=groupFor('modules');
  if(!g)return '';
  const selected=!!groupOrigin();
  return `<h3>資料專區</h3><a class="navitem ${selected?'active':''}" href="#modules" ${selected?'aria-current="page"':''}>
    ${icon('settings',19)}<span class="navTitle">${esc(g.title)}</span><small>${g.tables}</small></a>`;
}

function updateGroupButton(){
  const g=groupFor(route), btn=$('#groupRefresh');
  if(!g || !btn)return;
  const running=working && currentStage===route;
  btn.disabled=working||!info||!!data.issue;
  btn.classList.toggle('busy',running);
  btn.innerHTML=icon(g.time||running?'refresh':'download',16)+(running?'擷取中':(g.time?'更新':'擷取')+esc(g.title));
  btn.title=!info?'請先擷取核心設定':working?'一次只能更新一組':'連線 SAP，更新本組全部 '+g.tables+' 張表';
}
function groupStatus(t){
  if(t.skipped)return 'skipped';
  if(t.count==null)return 'waiting';
  if(t.error)return 'error';
  if(t.pending?.length)return 'pending';
  if(t.cut)return 'cut';
  return t.count===0?'zero':'full';
}
const needsReview=t=>['pending','cut','error'].includes(groupStatus(t));
function groupPage(){
  const g=groupFor(route);
  const list=data.tables.filter(t=>t.stage===route);
  const review=list.filter(needsReview).length;
  const eligible=g.tables-list.filter(t=>t.skipped).length;
  const completed=list.filter(t=>['full','zero'].includes(groupStatus(t))).length;
  const byModule=modules.map(m=>[m,list.filter(t=>t.module===m).length]).filter(pair=>pair[1]);
  state.module=state.module||'';
  state.order=state.order||'default';
  const options=(values,key)=>values.map(([k,title])=>
    `<option value="${k}" ${state[key]===k?'selected':''}>${title}</option>`).join('');
  const time=g.time?'最近擷取　'+stamp(g.time):'尚未擷取，可先查看表名及欄位';
  $('#page').innerHTML=`<section class="groupPage groupModules">
    ${section(g.title,'依財務、成本、物料、銷售、生產與資產模組查詢設定')}
    <div class="panel groupOverview">
      <div class="groupRead"><span>完整擷取</span>
        <div><strong>${num(completed)}</strong> / ${num(eligible)} 表</div>
        <progress aria-label="完整擷取進度" max="${eligible||1}" value="${completed}"></progress>
      </div>
      <div class="groupRows"><span>本機筆數</span>
        <div><strong>${g.ready?num(g.count):'—'}</strong> 筆</div><small>${esc(time)}</small>
      </div>
      <div class="groupReview"><span>需確認</span><div><strong class="${review?'warn':''}">${review}</strong> 表</div>
        ${review?'<button class="link" id="reviewTables">查看異常項目 '+icon('right',13)+'</button>':
          `<small>${eligible===0?'此版本無適用表':completed===eligible?'適用表已擷取完成':list.filter(t=>groupStatus(t)==='waiting').length+' 表尚未擷取'}</small>`}
      </div>
      <div class="groupUpdate"><div><span>整組擷取預估</span><b>${num(g.rows)} 筆 · ${timeRange(g)}</b></div>
        <button id="groupRefresh" aria-haspopup="dialog" class="primary" type="button"></button>
      </div>
    </div>
    <div class="panel groupTables">
      <div class="groupTabs" role="group" aria-label="依 SAP 模組篩選">
        ${[['',list.length],...byModule].map(([m,n])=>`<button type="button" data-module="${m}" aria-pressed="${state.module===m}">
          ${m?mTag(m)+'<span>'+esc(data.modules[m])+'</span>':'全部模組'}<small>${n}</small></button>`).join('')}
      </div>
      <div class="tools">
        ${search('搜尋表名、設定項目、欄位或代碼')}
        <label class="select">${icon('filter',16)}<select id="filter" aria-label="依擷取狀態篩選">
          ${options([['all','全部狀態'],['waiting','尚未擷取'],['full','已擷取'],['zero','無資料'],['review','需確認'],['error','未取得'],['skipped','版本略過'],['adapted','已調整欄位'],['cut','部分資料'],['pending','缺少欄位']],'filter')}
        </select>${icon('down',14)}</label>
        <label class="select">${icon('sort',16)}<select id="groupOrder" aria-label="排序方式">
          ${options([['default','預設順序'],['rows','本機筆數由多至少'],['name','資料表 A–Z'],['recent','最近擷取優先']],'order')}
        </select>${icon('down',14)}</label>
        <button type="button" class="groupClear" id="clearGroup">${icon('refresh',14)} 重設</button>
      </div>
      <div id="results" aria-live="polite"></div>
    </div></section>`;
  updateGroupButton();
  on('#groupRefresh','click',()=>confirmUpdate(g.key));
  bindSearch(drawGroup);
  for(const [selector,field] of [['#filter','filter'],['#groupOrder','order']]){
    on(selector,'change',e=>{state[field]=e.target.value;state.page=1;drawGroup();});
  }
  const tabs=document.querySelectorAll('.groupTabs button');
  for(const tab of tabs)tab.onclick=()=>{
    state.module=tab.dataset.module;
    tabs.forEach(other=>other.setAttribute('aria-pressed',String(other===tab)));
    state.page=1;drawGroup();
  };
  function reset(filter){
    clearTimeout(timer);
    Object.assign(state,{module:'',q:'',filter,page:1,order:''});
    groupPage();
  }
  on('#reviewTables','click',()=>reset('review'));
  on('#clearGroup','click',()=>reset('all'));
  drawGroup();
}

async function drawGroup(){
  clearTimeout(timer);
  const current=++epoch;
  const container=$('#results');
  try{
    let hits=null;
    if(state.q.trim()){
      container.innerHTML='<div class="empty">正在搜尋本機快照…</div>';
      hits=await api('search',{q:state.q,stage:route,module:state.module});
      if(current!==epoch)return;
    }
    const list=data.tables.filter(t=>t.stage===route && (!state.module || state.module===t.module)
      && (!hits || hits[t.table]) && (state.filter==='all'||state.filter===groupStatus(t)
          ||(state.filter==='adapted'&&t.omitted?.length)||(state.filter==='review'&&needsReview(t))));
    const count=t=>t.error||t.count==null?-1:t.count;
    const rank=t=>!hits||hits[t.table].count==null?0:hits[t.table].exact?1:2;
    list.sort((a,b)=>rank(a)-rank(b) || (state.order==='rows'?count(b)-count(a):
      state.order==='name'?a.table.localeCompare(b.table):
      state.order==='recent'?(b.time||'').localeCompare(a.time||''):0));
    const per=12;
    state.page=Math.max(1,Math.min(state.page,Math.ceil(list.length/per)));
    const rows=list.slice((state.page-1)*per,state.page*per);
    if(!rows.length){
      container.innerHTML=empty('沒有符合的設定表。請調整搜尋條件，或按「重設」查看整組。');
      return;
    }
    container.innerHTML=`<div class="scroll"><table class="groupList">
      <thead><tr><th>設定項目</th><th>SAP 資料表</th><th>模組</th><th class="number">本機筆數</th><th>擷取狀態</th><th>擷取時間</th><th></th></tr></thead>
      <tbody>${rows.map(t=>{
        const n=count(t);
        const status=groupStatus(t)==='pending'?'<span class="state warn">缺少欄位</span>':pill(t);
        const matched=hits?.[t.table]?.count;
        return `<tr data-open="${esc(t.table)}">
          <td><a href="${tableURL(t.table)}">${esc(t.title)}</a>
          ${matched?`<small class="matches">符合 ${num(matched)} 筆</small>`:''}</td>
          <td>${code(t.table)}</td><td>${mTag(t.module)}</td>
          <td class="number"><div>${n<0?'—':num(n)}</div></td>
          <td>${status}</td><td class="groupDate">${t.time?esc(stamp(t.time).slice(0,16)):'—'}</td>
          <td>${icon('right',15)}</td></tr>`;
      }).join('')}</tbody></table></div>`+
      pageBar(list.length,per,state.page,'張');
    bindPage(drawGroup);
    bindTableRows(hits);
  }catch(e){if(current===epoch)container.innerHTML=empty(e.message);}
}

