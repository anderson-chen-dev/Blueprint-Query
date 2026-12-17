'use strict';
// 每個套件只展開一層子套件。所有跳轉都用快照位置，不把搜尋字串或物件名稱放進網址。
const packageMemory=new Map();
let packageOrigin=null, packageScope='';
function packageSession(){
  const key=String(info?.id)+'/'+Boolean(mask||data?.force);
  if(key!==packageScope){
    packageScope=key;
    packageMemory.clear();
    packageOrigin=null;
  }
}
async function openPackageTree(t,exact){
  packageSession();
  const host=$('#packagePanel'), {field,pos}=state;
  if(!host||!Number.isInteger(pos))return;
  if(t.table==='TADIR'&&field==='OBJ_NAME'&&packageOrigin?.to===location.hash){
    const back=$('#page .back');
    back.href=packageOrigin.from;
    back.innerHTML=icon('back',15)+' 返回套件結構';
  }
  if(!['PARENTCL','DEVCLASS'].includes(field)||t.module!=='AB')return;
  // 同值連結仍可切往原始清單。若定義不在本機，直接從物件或表單的套件欄開樹。
  if(t.table!=='TDEVC'&&exact.related.some(hit=>hit.table==='TDEVC'&&hit.field==='DEVCLASS')){
    host.hidden=false;
    host.innerHTML='<button type="button" class="light pkgShow">'+icon('org')+' 展開套件結構</button>';
    host.querySelector('button').onclick=loadPackage;
  }else await loadPackage();
  async function loadPackage(){
    if(!host.isConnected)return;
    host.hidden=false;
    host.innerHTML='<p role="status" class="pkgLoading">正在整理本機套件結構…</p>';
    try{
      const result=await api('package',{table:t.table,field,pos});
      if(host.isConnected)drawPackageTree(host,result);
    }catch(err){
      if(host.isConnected)host.innerHTML=`<div class="banner warn">${icon('info')}${esc(err.message)}</div>`;
    }
  }
}
function drawPackageTree(host,pkg){
  const addr=location.hash, batch=40;
  const saved=packageMemory.get(addr) || {q:'',opened:null,limits:new Map(),scroll:0};
  packageMemory.delete(addr);
  packageMemory.set(addr,saved);
  if(packageMemory.size>12)packageMemory.delete(packageMemory.keys().next().value);
  const folderIcon='<svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M2 6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2Z"/><path d="M2 10h20"/></svg>';
  const heading=`<span class="pkgName">${icon('org',20)}<strong>${esc(pkg.name)}</strong>${pkg.text?`<span>${esc(pkg.text)}</span>`:''}</span>`;
  const parent=pkg.parent?`<span>上層套件　${linkValue(pkg.parent.ref,pkg.parent.name,'',pkg.parent.text)}</span>`:'';
  const alerts=pkg.alerts.length?`<div class="pkgAlerts">${icon('info',16)}<span>${pkg.alerts.map(esc).join(' ')}</span></div>`:'';
  host.innerHTML=`<section class="panel pkgBrowser" aria-label="套件結構">
    <div class="pkgTop"><div>${heading}<div class="pkgStats">
      <span>直屬物件 <b>${num(pkg.count)}</b></span><span>子套件 <b>${num(pkg.children.length)}</b></span>${parent}
      <span>物件目錄　${esc(stamp(pkg.time))}</span></div></div>
      <div class="pkgLinks"><a href="#table/TDEVC">套件清單</a><button type="button" id="pkgJump">同值連結與明細 ${icon('down',15)}</button></div>
    </div>
    ${alerts}
    <div class="pkgToolbar">
      <label class="search">${icon('search')}<input type="search" id="pkgSearch" maxlength="150" autocomplete="off" spellcheck="false" value="${esc(saved.q)}" placeholder="搜尋物件、說明或類別" aria-label="搜尋套件內的物件、說明或類別"></label>
      <span class="pkgMatches" role="status"></span>
      <button type="button" class="light" id="pkgExpand">全部展開</button><button type="button" class="light" id="pkgFold">全部收合</button>
    </div>
    <div class="pkgScroll" tabindex="0" aria-label="套件物件目錄">
      <div class="pkgColumns"><span>物件名稱</span><span>說明</span><span>類型</span></div>
      <div id="pkgRows"></div>
    </div>
  </section>`;
  const scroll=host.querySelector('.pkgScroll'), rows=$('#pkgRows'), input=$('#pkgSearch');
  const children={label:'子套件',folders:[{label:'',items:pkg.children}]};
  const tree=pkg.children.length?[children,...pkg.groups]:pkg.groups;
  const position=new Map();
  for(const g of tree)for(const f of g.folders)for(const item of f.items)position.set(item.ref,item);
  const branch=(key,label,count,content,opened)=>{
    const show=saved.opened===null?opened:saved.opened.has(key);
    return `<details data-branch="${key}"${show?' open':''}><summary>${icon('right',14)}${folderIcon}<span>${esc(label)}</span><b>${num(count)}</b></summary>${content}</details>`;
  };
  function leaves(key,items){
    const limit=saved.limits.get(key)||batch;
    const more=items.length>limit?`<button type="button" class="pkgMore" data-limit="${key}">再顯示 ${num(Math.min(batch,items.length-limit))} 項（剩餘 ${num(items.length-limit)} 項）</button>`:'';
    return items.slice(0,limit).map(item=>{
      const action=item.source&&!pkg.masked?`<button type="button" class="srcOpen" data-pkg-code="${esc(item.ref)}" aria-label="查看 ${esc(item.name)} 程式碼" aria-haspopup="dialog">${icon('braces',14)}查看程式碼</button>`:'';
      return `<div class="pkgItem"><span>${item.kind?icon(item.kind==='TABL'?'table':'grid',15):icon('org',15)}${linkValue(item.ref,item.name,'pkgObject',item.text||item.kind||'子套件')}</span>
        <span class="pkgText">${esc(item.text)||'—'}</span><span class="pkgKind">${code(item.kind||'DEVC')}${action}</span></div>`;
    }).join('')+more;
  }
  const opened=()=>new Set(Array.from(rows.querySelectorAll('details[open]'),d=>d.dataset.branch));
  function paint(){
    const terms=saved.q.trim().toUpperCase().split(/\s+/).filter(Boolean);
    let hits=0,subs=0;
    rows.innerHTML=tree.map((g,gi)=>{
      let count=0;
      const content=g.folders.map((f,fi)=>{
        const matches=terms.length?f.items.filter(item=>{
          const hay=[...BQi18n.labels(g.label),...BQi18n.labels(f.label),item.kind,item.name,item.text].join(' ').toUpperCase();
          return terms.every(word=>hay.includes(word));
        }):f.items;
        if(!matches.length)return '';
        count+=matches.length;
        const key=gi+'-'+fi, body=leaves(key,matches);
        return f.label?branch(key,f.label,matches.length,body,terms.length||fi===0):body;
      }).join('');
      if(!count)return '';
      if(g===children)subs=count;else hits+=count;
      return branch(String(gi),g.label,count,content,terms.length||g===pkg.groups[0]||!pkg.groups.length);
    }).join('')||empty(terms.length?'找不到符合的物件或子套件。':pkg.status?'物件目錄尚不完整，請更新「客製與增強」。':'本機快照中沒有直屬物件或子套件。');
    host.querySelector('.pkgMatches').textContent=terms.length?`符合 ${num(hits)} 個物件、${num(subs)} 個子套件`:'';
    $('#pkgExpand').disabled=$('#pkgFold').disabled=!(hits+subs);
    scroll.scrollTop=saved.scroll;
  }
  rows.addEventListener('toggle',()=>{if(host.isConnected)saved.opened=opened();},true);
  scroll.onscroll=()=>{if(host.isConnected)saved.scroll=scroll.scrollTop;};
  input.oninput=()=>{
    saved.q=input.value;
    saved.scroll=0;saved.opened=null;saved.limits.clear();
    paint();
  };
  const fold=expand=>{
    rows.querySelectorAll('details').forEach(d=>d.open=expand);
    saved.opened=opened();
    scroll.scrollTop=saved.scroll=0;
  };
  $('#pkgExpand').onclick=()=>fold(true);
  $('#pkgFold').onclick=()=>fold(false);
  $('#pkgJump').onclick=()=>$('#sameValues')?.scrollIntoView({block:'start'});
  rows.onclick=async e=>{
    const link=e.target.closest('a.pkgObject'), more=e.target.closest('[data-limit]'), btn=e.target.closest('[data-pkg-code]');
    if(link){
      saved.opened=opened();saved.scroll=scroll.scrollTop;
      packageOrigin={from:addr,to:link.hash};
    }else if(more){
      const key=more.dataset.limit;
      saved.opened=opened();saved.scroll=scroll.scrollTop;
      saved.limits.set(key,(saved.limits.get(key)||batch)+batch);
      paint();
    }else if(btn&&!mask&&!data.force){
      const item=position.get(btn.dataset.pkgCode);
      if(!item?.source||btn.disabled)return;
      btn.disabled=true;
      try{
        // 只查本機可看目標，確認對話框由既有程式碼檢視器負責。
        const res=await api('details',{table:'TADIR',field:'OBJ_NAME',pos:Number(item.ref.split(':')[2])});
        if(!btn.isConnected||mask||data.force)return;
        const idx=res.rows.findIndex(row=>row.OBJ_NAME===item.name&&row.OBJECT===item.kind&&row.DEVCLASS===pkg.name);
        if(!res.sources?.[idx]?.length)toast('本機目錄未找到可讀取的程式或實作，請查看物件明細。');
        else askSource(tables.TADIR,res.rows[idx],res.sources[idx]);
      }catch(err){if(btn.isConnected)toast(err.message);}
      finally{btn.disabled=false;}
    }
  };
  paint();
}
