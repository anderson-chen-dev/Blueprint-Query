'use strict';
const diagramModes={summary:'關聯總覽',network:'組織藍圖',compare:'工廠對照',warehouse:'倉儲與 EWM',sales:'銷售與供貨',finance:'財務與成本'};
const branches=[
  ['CO','財務與成本',['TKA02','TKA01','TKEB','CSKS','CEPC','T093C','T093B']],
  ['MM','工廠與採購',['T001K','T001W','T001L','T024W','T024E','TVSWZ','T320','T300','/SCWM/TMAPSTLOC','/SCWM/T300']],
  ['SD','銷售與供貨',['TVKO','TVTA','TVKWZ']]
];
const sampleFields={TKA02:['KOKRS'],TKA01:['KOKRS'],TKEB:['ERKRS'],CSKS:['KOSTL'],CEPC:['PRCTR'],T093C:['AFAPL'],T093B:['AFABE'],
  T001K:['BWKEY'],T001W:['WERKS'],T001L:['WERKS','LGORT'],T024W:['WERKS','EKORG'],T024E:['EKORG'],
  TVSWZ:['WERKS','VSTEL'],TVKO:['VKORG'],TVTA:['VKORG','VTWEG','SPART'],TVKWZ:['VKORG','VTWEG','WERKS'],
  T320:['LGNUM'],T300:['LGNUM'],'/SCWM/TMAPSTLOC':['LGNUM'],'/SCWM/T300':['LGNUM']};
const nodeLink=(n,cls='')=>n?linkValue(n.ref,n.code,'tagCode '+cls,n.name):'';
function tags(nodes,limit=6,cls='') {
  if(!nodes.length)return '<span class="noNode">未查到分配</span>';
  const part=list=>list.map(n=>nodeLink(n,cls)).join('');
  return `<div class="tags">${part(nodes.slice(0,limit))}${nodes.length>limit?`<details class="moreTags">
    <summary><span>＋${num(nodes.length-limit)}</span><em>收合</em></summary>
    <div class="tags">${part(nodes.slice(limit))}</div></details>`:''}</div>`;
}
function rootCard(co,g) {
  const field=f=>linkValue(g.companyRefs[f],co[f]);
  return `<div class="coNode" data-node="company">
    <div><span>公司代碼</span>${field('BUKRS')}<strong data-sap-value>${esc(co.BUTXT)}</strong></div>
    <div class="rootFacts"><span>本位幣 ${field('WAERS')}</span><span>科目表 ${field('KTOPL')}</span>
      <span>控制範圍 ${g.controls.length?g.controls.map(n=>linkValue(n.ref,n.code)).join('、'):'—'}</span>
      <span>營運考量 ${g.concerns?.length?g.concerns.map(n=>linkValue(n.ref,n.code)).join('、'):'—'}</span>
      <span>年度變式 ${field('PERIV')}</span></div></div>`;
}
function card(kind,title,body,id,parent,extra='') {
  return `<div class="mapNode ${kind} ${extra}" data-node="${id}" data-parent="${parent}">
    <div class="nodeHead">${title}</div>${body}</div>`;
}
function saleCard(g) {
  const n=g.saleNode;
  return n?card('purple',`銷售組織 ${nodeLink(n)}<span data-sap-value>${esc(n.name)}</span>`,'','sale','company','single'):'';
}
function plantCard(p,i,g,co,parent=g.saleNode?'sale':'company') {
  const cross=p.owner && p.owner.code!==co.BUKRS;
  const note=!p.owner?'公司待核對':cross?`供貨工廠所屬公司 ${nodeLink(p.owner)}`:`評價範圍 ${nodeLink(p.area)}`;
  return card('blue',`工廠 ${nodeLink(p.node)} <span data-sap-value>${esc(p.node.name)}</span>`,
    `<div class="plantInfo">${note}${p.channels.length?`<span>通路 ${p.channels.map(n=>nodeLink(n)).join(' ')}</span>`:''}</div>`,
    'plant'+i,parent,'plantCard');
}
function unique(nodes) {
  return [...new Map(nodes.filter(Boolean).map(n=>[n.code,n])).values()];
}
function warehouseLines(group) {
  return `<div class="binToWh">
    <div class="stockTags">${tags(group.places,7,'stock')}</div>
    <div class="whPair">${group.wm?`<span>ERP ${nodeLink(group.wm,'erp')}</span>`:''}
    ${group.ewm?`<span>EWM ${nodeLink(group.ewm,'ewm')}</span>`:''}
    ${!group.ewm&&!group.wm?'<span class="noNode">未查到倉庫分配</span>':''}</div></div>`;
}
function warehouseBody(p) {
  const wh=p.warehouse;
  if(!wh.total)return '<p class="noNode">未查到儲存地點</p>';
  return `<div class="binRows">${wh.groups.map(warehouseLines).join('')}</div>
    ${wh.unmatched?`<p class="nodeNote">另有 ${wh.unmatched} 個分配未在 T001L 找到對應地點。</p>`:''}`;
}
function plantFlow(g,co,isWarehouse) {
  const shared=g.plants.length===2 ? new Set(g.plants[0].warehouse.groups.filter(x=>x.wm).map(x=>x.wm.code)
    .filter(c=>g.plants[1].warehouse.groups.some(x=>x.wm?.code===c))) : new Set();
  return `${saleCard(g)}<div class="plantGrid ${g.plants.length===1?'one':''}">${g.plants.map((p,i)=>{
    const groups=p.warehouse.groups;
    const priority=x=>(x.wm&&shared.has(x.wm.code)?4:0)+(x.ewm?2:0)+(x.wm?1:0);
    groups.sort((a,b)=>priority(b)-priority(a));
    let contents=plantCard(p,i,g,co);
    if(isWarehouse){
      contents+=card('cyan',`儲存地點（${p.warehouse.total}）<small>ERP ／ EWM 倉庫</small>`,
        warehouseBody(p),'bins'+i,'plant'+i,'binNode');
    }else{
      const sharedPurchases=p.purchases.filter(n=>g.plants.every(q=>q.purchases.some(o=>o.code===n.code)));
      const purchases=[...sharedPurchases,...p.purchases.filter(n=>!sharedPurchases.includes(n))];
      const standard=p.standard?`<span>標準 ${nodeLink(p.standard)}</span>`:'';
      const stores=groups.flatMap(x=>x.places);
      const erp=unique(groups.map(x=>x.wm)), ewm=unique(groups.map(x=>x.ewm));
      contents+=`<div class="plantChildren">
        ${card('coral',`採購組織 <small>${purchases.length}</small>`,tags(purchases,6)+`<div class="nodeNote">${standard}</div>`,'buy'+i,'plant'+i)}
        ${card('cyan',`儲存地點 <small>${p.warehouse.total}</small>`,tags(stores,9,'stock'),'stock'+i,'plant'+i)}
      </div>`;
      if(erp.length || ewm.length){
        contents+=card('orange',`倉庫 <button type="button" data-mode="warehouse">查看地點指派 ${icon('right',13)}</button>`,
          `<div class="wareCodes">${erp.length?`<div>ERP ${tags(erp,3,'erp')}</div>`:''}${ewm.length?`<div>EWM ${tags(ewm,3,'ewm')}</div>`:''}</div>`,
          'warehouse'+i,'stock'+i,'whSummary');
      }
    }
    return `<section class="plantBranch">${contents}</section>`;
  }).join('')}</div>`;
}
// 工廠對照的中心只放兩邊都有分配的代碼，儲存地點保留各自的工廠鍵。
function compareFlow(g,co) {
  if(g.plants.length<2)return saleCard(g)+(g.plants.length?
    '<div class="mapEmpty">目前範圍只有一座工廠。請切換供貨範圍，或回到 <button class="link" data-mode="network">組織藍圖</button>。</div>':'');
  const [left,right]=g.plants;
  const side=(nodes,cls='')=>nodes.length?tags(nodes,5,cls):'<span class="noNode">—</span>';
  const group=(label,kind,lists,cls='')=>{
    const [a,b]=lists;
    if(!a.length&&!b.length)return '';
    const keys=new Set(b.map(n=>n.code));
    const common=a.filter(n=>keys.has(n.code));
    const shared=new Set(common.map(n=>n.code));
    const rest=items=>items.filter(n=>!shared.has(n.code));
    return `<div class="compareRow ${kind} ${common.length?'joined':''}">
      <div class="compareSide">${side(rest(a),cls)}</div>
      <div class="compareCenter"><b>${label}</b>${common.length?side(common,cls):'<small>無共同指派</small>'}</div>
      <div class="compareSide">${side(rest(b),cls)}</div></div>`;
  };
  const warehouses=(field,cls,label)=>{
    const pairs=g.plants.map(p=>p.warehouse.groups.filter(b=>b[field]));
    const nodes=pairs.map(list=>unique(list.map(b=>b[field])));
    const shared=nodes[0].filter(n=>nodes[1].some(o=>o.code===n.code));
    if(!shared.length)return group(label,'orange',nodes,cls);
    const lines=shared.map(n=>{
      const cells=pairs.map(list=>side(list.filter(b=>b[field].code===n.code).flatMap(b=>b.places),'stock'));
      return `<div class="compareRow orange joined">
        <div class="compareSide"><small>儲存地點</small>${cells[0]}</div>
        <div class="compareCenter"><b>共用 ${label}</b>${nodeLink(n,cls)}</div>
        <div class="compareSide"><small>儲存地點</small>${cells[1]}</div></div>`;
    }).join('');
    const other=nodes.map(list=>list.filter(n=>!shared.some(o=>o.code===n.code)));
    return lines+group('其他 '+label,'orange',other,cls);
  };
  return `${saleCard(g)}<div class="compareTop">
    ${plantCard(left,0,g,co)}<span>兩廠共用</span>${plantCard(right,1,g,co)}</div>
    <div class="compareBody">
    ${group('採購組織','coral',g.plants.map(p=>p.purchases))}
    ${group('銷售組織','purple',g.plants.map(p=>p.sales))}
    ${group('出貨點','blue',g.plants.map(p=>p.shipping))}
    ${warehouses('wm','erp','ERP 倉庫')}
    ${warehouses('ewm','ewm','EWM 倉庫')}
    </div>`;
}
function subGroup(title,nodes,limit=5,cls='') {
  return `<div class="subGroup"><b>${title}<small>${num(nodes.length)}</small></b>${tags(nodes,limit,cls)}</div>`;
}
function salesFlow(g,co) {
  const d=g.distribution, parent=g.saleNode?'sale':'company';
  const displays=g.plants.map((p,i)=>`<section class="plantBranch">${plantCard(p,i,g,co,'supply')}
    ${card('cyan',`供貨銷售組織 <small>${p.sales.length}</small>`,tags(p.sales)+subGroup('出貨點',p.shipping,7),'shipping'+i,'plant'+i)}</section>`);
  return `${saleCard(g)}<div class="splitFlow">
    ${card('purple',`銷售範圍 <small>${num(d.count)} 組</small>`,subGroup('配銷通路',d.channels)+subGroup('產品組',d.divisions),'areas',parent)}
    ${card('blue','業務組織',subGroup('銷售辦公室',d.offices)+subGroup('銷售群組',d.teams),'office',parent)}</div>
    <div class="parallelPath">${g.saleNode?'供貨路徑 · TVKWZ':'直屬工廠與供貨組織'}</div>
    <div class="secondRoot" data-node="supply">${g.saleNode?'銷售組織 '+nodeLink(g.saleNode):'公司代碼 '+linkValue(g.companyRefs.BUKRS,co.BUKRS)}</div>
    <div class="plantGrid ${displays.length===1?'one':''}">${displays.join('')}</div>`;
}
function centers(title,nodes){
  const row=n=>`<div class="centerRow">${nodeLink(n)}
    <div ${n.name||n.description?'data-sap-value':''}>${esc(n.name||n.description||(n.missing?'未查到有效主檔':'—'))}
    ${n.name&&n.description&&n.name!==n.description?`<span data-sap-value>${esc(n.description)}</span>`:''}</div></div>`;
  const more=nodes.length>4?`<details class="moreTags"><summary><span>另有 ${num(nodes.length-4)} 個</span><em>收合</em></summary>
    <div class="centerScroll">${nodes.slice(4).map(row).join('')}</div></details>`:'';
  return `<div class="subGroup centers"><b>${title}<small>${num(nodes.length)}</small></b>
    ${nodes.length?nodes.slice(0,4).map(row).join(''):'<span class="noNode">未查到指派</span>'}${more}</div>`;
}
function financeFlow(g,co) {
  const d=g.finance;
  const facts=[['RCOMP','公司'],['WAERS','本位幣'],['KTOPL','科目表'],['PERIV','年度變式'],['KKBER','信用控制範圍'],['OPVAR','過帳期間變式']];
  const fi=facts.map(([f,label])=>`<div class="fact"><span>${label}</span>${linkValue(g.companyRefs[f],co[f])}</div>`).join('');
  const concern=n=>n?`<div class="concern">
      <div class="fact"><span>營運考量</span>${nodeLink(n)}</div>
      ${n.name?`<small data-sap-value>${esc(n.name)}</small>`:''}
      ${n.currency||n.year?`<div class="concernFacts">${n.currency?`<span>幣別 ${nodeLink(n.currency)}</span>`:''}${n.year?`<span>年度變式 ${nodeLink(n.year)}</span>`:''}</div>`:''}
    </div>`:'<div class="fact"><span>營運考量</span><span>未查到指派</span></div>';
  const controls=d.controls.map(c=>`<div class="subRoot">控制範圍 ${nodeLink(c.node)}</div>
    ${concern(c.concern)}${centers('成本中心',c.costs)}${centers('成本中心指派的利潤中心',c.profits)}`).join('');
  const charts=d.charts.map(c=>`<div class="subRoot">折舊表 ${nodeLink(c.node)}</div>
    ${subGroup('折舊範圍定義',c.areas,8)}`).join('');
  return `<div class="financeGrid">
    ${card('green',mTag('FI')+' 財務設定',fi,'fi','company')}
    ${card('purple',mTag('CO')+' 成本管理',controls||'<p class="noNode">未查到控制範圍分配</p>','co','company')}
    ${card('rose',mTag('AA')+' 資產會計',(charts||'<p class="noNode">未查到公司折舊表</p>')+subGroup('公司折舊範圍參數',d.activeAreas,8),'aa','company')}
    </div>`;
}
function summaryFlow(r) {
  return `<div class="financeGrid">${branches.map(([m,title,ids])=>card('summaryNode',mTag(m)+' '+title,
    ids.filter(t=>r.items[t]).map(t=>{
      const part=r.items[t];
      const center=t==='CSKS'||t==='CEPC';
      const refs=part.sample.slice(0,2).map((row,i)=>{
        const link=sampleFields[t].map(f=>linkValue(part.refs[i][f],row[f])).join(' / ');
        return center?`<span class="centerPreview" data-sap-value>${link} ${esc(row.KTEXT||row.LTEXT)}</span>`:link;
      }).join(center?'':'、');
      const title=t==='CEPC'?'成本中心指派的利潤中心':tables[t].title;
      return `<div class="summaryItem"><a href="${groupURL(t,r.slot)}">${title}<b>${tables[t].error?'—':num(part.count)} ${icon('right',13)}</b></a>
        <div>${refs||esc(t)}${part.count>2?' …':''}</div></div>`;
    }).join(''),m,'company')).join('')}</div>`;
}
function mapControls(g) {
  if(['finance','summary'].includes(g.mode))return '';
  const select=(id,title,all,options,value)=>`<label>${title}<select aria-label="${title}" id="${id}"><option value="-1">${all}</option>${options.map(opt=>
    `<option data-sap-value value="${opt.pos}" ${opt.pos===value?'selected':''}>${esc(opt.code)} ${esc(opt.name)}${opt.count==null?'':' · '+opt.count+' 廠'}</option>`).join('')}</select></label>`;
  if(g.mode==='compare'){
    const pick=(id,label,value,exclude)=>`<label>${label}<select id="${id}" aria-label="${label}" ${value<0?'disabled':''}>${value<0?'<option>無其他工廠</option>':
      g.plantChoices.map(o=>`<option data-sap-value value="${o.pos}" ${o.pos===value?'selected':''} ${o.pos===exclude?'disabled':''}>${esc(o.code)} ${esc(o.name)}</option>`).join('')}</select></label>`;
    return `<div class="mapControls compareControls">
      ${select('scopeSale','供貨範圍','全部直屬工廠 · '+num(g.owned)+' 廠',g.saleChoices,g.sale)}
      ${pick('scopeLeft','左廠',g.left,g.right)}${pick('scopeRight','右廠',g.right,g.left)}</div>`;
  }
  return `<div class="mapControls">
    ${select('scopeSale','供貨範圍','全部直屬工廠 · '+num(g.owned)+' 廠',g.saleChoices,g.sale)}
    ${select('scopePlant','工廠','全部 · '+num(g.plantChoices.length)+' 廠',g.plantChoices,g.plant)}
    ${g.pages>1?`<div class="mapPager"><button id="plantsPrev" class="icon" aria-label="上一組工廠" ${g.plantPage===1?'disabled':''}>${icon('left')}</button>
      ${g.plantPage} / ${g.pages}<button id="plantsNext" class="icon" aria-label="下一組工廠" ${g.plantPage===g.pages?'disabled':''}>${icon('right')}</button></div>`:''}</div>`;
}
function mapContent(r) {
  const g=r.graph, co=r.selected;
  let content;
  if(g.mode==='summary') content=summaryFlow(r);
  else if(g.mode==='compare') content=compareFlow(g,co);
  else if(g.mode==='finance') content=financeFlow(g,co);
  else if(g.mode==='sales') content=salesFlow(g,co);
  else content=plantFlow(g,co,g.mode==='warehouse');
  const note={
    network:'工廠歸屬依評價範圍 T001K，供貨依 TVKWZ，採購依 T024W。倉庫為各廠儲存地點的彙總。',
    compare:'中間是兩廠共用的指派，左右列各廠其餘代碼。共用倉庫旁列對應的儲存地點。供貨範圍用來選廠，銷售組織列出兩廠所有 TVKWZ 指派。',
    warehouse:'按工廠與儲存地點逐組比對 T320 和 /SCWM/TMAPSTLOC。右側列出同組地點的兩種倉庫指派，未查到的分配保留空白。',
    sales:'銷售範圍依 TVTA，辦公室與群組依 TVKBZ 和 TVBVK。供貨工廠依 TVKWZ，出貨點依 TVSWZ。',
    finance:'控制範圍依 TKA02，營運考量依 TKA01 的 ERKRS 連到 TKEB。利潤中心僅列該公司有效成本中心指派的代碼。資產會計依 T093C、T093 與 T093B。',
    summary:'點項目查看該公司的全部明細，點代碼直接開啟代碼定義。'
  }[g.mode];
  const extra={finance:['T093'],sales:['TVKBZ','TVBVK']}[g.mode]||[];
  const centerPending=['summary','finance'].includes(g.mode)&&['CSKS','CEPC'].some(k=>tables[k].pending?.length);
  const partial=Object.keys(r.items).concat(extra).filter(k=>tables[k].cut||tables[k].error);
  return `${mapControls(g)}<div class="mapCanvas"><svg id="wires" aria-hidden="true"></svg>
    ${rootCard(co,g)}${content}
    ${g.plants&&!g.plants.length?`<div class="mapEmpty">${g.saleNode?'此銷售組織未查到供貨工廠。':'未查到直屬工廠。'}<button class="link" data-mode="finance">查看財務與成本 ${icon('right',15)}</button></div>`:''}
    </div>${g.missing?`<div class="banner warn">${g.missing} 個供貨工廠代碼未在 T001W 查到。</div>`:''}
    ${partial.length?`<div class="banner warn">${partial.join('、')} 未完整擷取，關聯及筆數限於目前快照。</div>`:''}
    ${centerPending?'<div class="banner warn">部分中心缺少名稱或說明欄位。請更新「核心設定」，並確認文字表的讀取權限。</div>':''}
    <p class="diagramNote">${icon('info',15)}${note}</p>`;
}
// 以瀏覽器實際排版的節點邊界畫連線，展開更多、縮放或摺疊側欄時重新計算。
let wireObserver;
function drawWires() {
  const svg=$('#wires'); if(!svg)return;
  const canvas=svg.parentElement, bounds=canvas.getBoundingClientRect();
  const boxes=new Map([...canvas.querySelectorAll('[data-node]')].map(el=>[el.dataset.node,el.getBoundingClientRect()]));
  const edges=[];
  for(const el of canvas.querySelectorAll('[data-parent]')){
    const a=boxes.get(el.dataset.parent), b=boxes.get(el.dataset.node);
    if(!a||!b)continue;
    const x1=(a.left+a.right)/2-bounds.left,y1=a.bottom-bounds.top;
    const x2=(b.left+b.right)/2-bounds.left,y2=b.top-bounds.top;
    if(y2<y1)continue;
    let d;
    if(y2-y1>65) {
      const edge=b.left-bounds.left-7;
      d=`M${x1} ${y1} v10 H${edge} V${y2-10} H${x2} V${y2}`;
    }else d=`M${x1} ${y1} V${y1+Math.min((y2-y1)/2,15)} H${x2} V${y2}`;
    edges.push(`<path d="${d}"/><circle cx="${x2}" cy="${y2}" r="2.7"/>`);
  }
  svg.innerHTML=edges.join('');
}
function watchMap() {
  wireObserver?.disconnect();
  const canvas=$('.mapCanvas'); if(!canvas)return;
  wireObserver=new ResizeObserver(drawWires);
  for(const el of [canvas,...canvas.querySelectorAll('[data-node]')]) wireObserver.observe(el);
  drawWires();
}
function resetPlants(){
  delete state.bookmark;delete state.sale;delete state.plant;delete state.plantPage;delete state.left;delete state.right;
}
function changeDiagram(mode) {
  state.diagram=mode;
  document.querySelectorAll('.mapTabs [data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
  drawOrg(true);
}
function setWideMap(wide){
  state.wide=wide;
  document.body.classList.toggle('wideMap',wide);
  $('#enlarge').innerHTML=icon('menu',16)+(wide?' 還原版面':' 放大圖表');
}
function organization() {
  state.diagram=state.diagram||'summary';
  $('#page').innerHTML=section(pages.org,'輸入公司代碼或名稱。點選圖中的代碼，可查看定義及其他同值設定。',
    `<button class="light enlarge" id="enlarge">${icon('menu',16)} 放大圖表</button>`)+
    `<div class="org"><div class="panel choices"><h2>公司代碼</h2>${search('搜尋公司代碼或名稱')}<div id="choices"></div></div>
    <div class="panel diagram"><div class="mapTabs">${Object.entries(diagramModes).map(([k,label])=>
    `<button data-mode="${k}" aria-pressed="${state.diagram===k}">${label}</button>`).join('')}</div><div id="graph"></div></div></div>`;
  setWideMap(!!state.wide);
  on('#enlarge','click',()=>setWideMap(!state.wide));
  on('.mapTabs','click',e=>{const b=e.target.closest('[data-mode]');if(b)changeDiagram(b.dataset.mode);});
  on('.choices input','input',e=>{
    ++epoch;state.q=e.target.value; resetPlants(); state.company='';state.page=1;state.slot=null;
    clearTimeout(timer);timer=setTimeout(()=>drawOrg(),170);
  });
  drawOrg();
}
async function drawOrg(keepScroll=false) {
  const current=++epoch;
  const y=keepScroll?$('.companyList')?.scrollTop:0;
  try {
    const {bookmark,...params}=state;
    const r=await api('org',params);if(current!==epoch)return;
    const co=r.selected, g=r.graph;
    state.page=r.page;state.company=co?.BUKRS||'';state.slot=r.slot;
    $('#choices').innerHTML=r.rows.length?`<div class="companyList">${r.rows.map((c,i)=>`<button class="${c.BUKRS===state.company?'selected':''}" data-idx="${i}">
      <b>${esc(c.BUKRS)}${r.matches[i]===0?'<small>完全相符</small>':r.matches[i]===3?'<small>名稱相符</small>':''}</b>
      <span data-sap-value>${esc(c.BUTXT)}</span>${icon('right',15)}</button>`).join('')}</div>`+pageBar(r.total,20,r.page):empty('找不到公司代碼或名稱。');
    if(y && $('.companyList'))$('.companyList').scrollTop=y;
    else {
      const list=$('.companyList'), chosen=$('.companyList .selected');
      if(chosen && list){
        const below=chosen.getBoundingClientRect().bottom-list.getBoundingClientRect().bottom;
        if(below>0)list.scrollTop=below;
      }
    }
    bindPage(()=>{resetPlants();state.slot=null;state.company='';drawOrg();});
    document.querySelectorAll('[data-idx]').forEach(btn=>btn.onclick=()=>{
      clearTimeout(timer);state.company=r.rows[btn.dataset.idx].BUKRS;resetPlants();drawOrg(true);
    });
    wireObserver?.disconnect();
    if(!co){$('#graph').innerHTML=empty('請調整搜尋條件。');return;}
    if(g.mode==='compare')Object.assign(state,{sale:g.sale,left:g.left,right:g.right});
    else if(g.plants)Object.assign(state,{sale:g.sale,plant:g.plant,plantPage:g.plantPage});
    const pickCode=(options,pos)=>options.find(o=>o.pos===pos)?.code||'';
    if(g.plants){
      state.bookmark={company:co.BUKRS,sale:pickCode(g.saleChoices,state.sale),
        plant:pickCode(g.plantChoices,state.plant),left:pickCode(g.plantChoices,state.left),
        right:pickCode(g.plantChoices,state.right),
        first:g.mode==='compare'?(bookmark?.first||''):(g.plants[0]?.node.code||'')};
    }else if(!bookmark || bookmark.company!==co.BUKRS)state.bookmark={company:co.BUKRS};
    $('#graph').innerHTML=mapContent(r);
    document.querySelectorAll('#graph [data-mode]').forEach(b=>b.onclick=()=>changeDiagram(b.dataset.mode));
    on('#scopeLeft','change',e=>{state.left=Number(e.target.value);drawOrg(true);});
    on('#scopeRight','change',e=>{state.right=Number(e.target.value);drawOrg(true);});
    on('#scopeSale','change',e=>{resetPlants();state.sale=Number(e.target.value);state.plant=-1;state.plantPage=1;drawOrg(true);});
    on('#scopePlant','change',e=>{delete state.left;delete state.right;state.plant=Number(e.target.value);state.plantPage=1;drawOrg(true);});
    on('#plantsPrev','click',()=>{delete state.left;delete state.right;--state.plantPage;drawOrg(true);});
    on('#plantsNext','click',()=>{delete state.left;delete state.right;++state.plantPage;drawOrg(true);});
    watchMap();
  }catch(e){if(current===epoch)$('#graph').innerHTML=empty(e.message);}
}
