'use strict';
// 物件關聯來自本機快照。僅在使用者選定單一物件並按確定後才讀取 SAP。
const sourceKinds={program:'ABAP 程式',include:'Include',class:'ABAP 類別',interface:'ABAP 介面',function:'函式模組'};
function sourceShortcuts(){
  const links=[['TDEVC','點選套件，展開子套件與物件結構'],['TRDIR','查看報表、模組集與 Include'],['ENHHEADER','依增強名稱查詢實作程式碼'],['BADI_IMPL','查看 BAdI 實作類別']];
  return `<div class="coShortcuts packageShortcuts">${links.map(([key,label])=>{
    const t=tables[key];
    return `<a class="panel" href="${tableURL(key)}"><div><b>${esc(t.title)} ${code(key)}</b>
      <small>${esc(label)}</small></div><span>${t.error||t.count==null?pill(t):num(t.count)+' 筆'} ${icon('right',16)}</span></a>`;
  }).join('')}</div><p class="srcHint">${mask||data.force?'去識別化模式下無法查看原始程式碼。':'進入明細後按「查看程式碼」。確認後才連線 SAP，讀取該物件目前的啟用版本。'}</p>`;
}
function sourceAction(options,index){
  if(!options.length)return '<td><span class="srcNone" title="本機目錄未找到可讀取的實作類別、程式或 Include。可核對客製與增強的擷取狀態。">無對應程式碼</span></td>';
  return `<td><button type="button" class="srcOpen" data-source="${index}" aria-haspopup="dialog" aria-controls="sourceConfirm">
    ${icon('braces',15)}查看程式碼${options.length>1?' ('+num(options.length)+')':''}</button></td>`;
}
function dismissSource(){
  if($('#sourceConfirm').open)$('#sourceCancel').click();
  if($('#sourceViewer').open)$('#sourceClose').click();
}
function askSource(t,row,options){
  if(!options.length||mask||data.force)return;
  const dialog=$('#sourceConfirm'), keys=t.keys.map(f=>row[f]);
  const label=o=>sourceKinds[o.kind]+'　'+o.name;
  const choices=options.map((o,i)=>`<option value="${i}">${esc(label(o))}</option>`).join('');
  dialog.innerHTML=`<div class="tools"><h2 id="sourcePrompt">是否觀看程式碼？</h2>
      <button class="icon" id="sourceDismiss" aria-label="關閉確認視窗">${icon('close')}</button></div>
    <section>
      <p class="srcFrom">${esc(t.title)}　${esc(keys.filter(Boolean).join(' · '))}</p>
      <div class="srcChoice">${options.length>1?`<label for="sourceObject">選擇要讀取的物件（共 ${num(options.length)} 個）</label>
        <select id="sourceObject">${choices}</select>`:`<strong>${icon('braces')} ${esc(label(options[0]))}</strong>`}
        <small id="sourceVia"></small></div>
      <p id="sourceNote">確定後將連線 SAP，即時讀取所選物件的啟用版本。程式碼可能含敏感資訊，僅在本頁顯示，不寫入快照。</p>
      <p id="sourceError" role="alert" hidden></p>
    </section><div class="confirmActions"><button id="sourceCancel" class="light" autofocus>取消</button>
      <button id="sourceAccept" class="primary">確定觀看</button></div>`;
  const select=$('#sourceObject'), accept=$('#sourceAccept'), error=$('#sourceError');
  const choice=()=>options[select?.selectedIndex??0];
  const describe=()=>{
    const obj=choice();
    $('#sourceVia').textContent=obj.via+(obj.group?' · '+obj.group:'');
    error.hidden=true;
  };
  describe();
  if(select)select.onchange=describe;
  function closeConfirm(){
    dialog.close();
    dialog.replaceChildren();
    dialog.onclick=dialog.oncancel=null;
  }
  $('#sourceCancel').onclick=$('#sourceDismiss').onclick=closeConfirm;
  dialog.onclick=e=>{if(e.target===dialog)closeConfirm();};
  dialog.oncancel=e=>{e.preventDefault();closeConfirm();};
  accept.onclick=async()=>{
    if(accept.disabled||!dialog.open||mask||data.force)return;
    const target=choice();
    accept.disabled=true;
    accept.textContent='讀取中…';
    if(select)select.disabled=true;
    $('#sourceCancel').textContent='關閉';
    error.hidden=true;
    try{
      const result=await api('source',{confirmed:true,table:t.table,keys,target});
      if(!dialog.open||!accept.isConnected||mask||data.force)return;
      closeConfirm();
      showSource(target,result,keys[0]);
    }catch(e){
      if(!dialog.open||!accept.isConnected)return;
      error.hidden=false;
      error.textContent=e.message;
      if(select)select.disabled=false;
      accept.textContent='確定重試';
      accept.disabled=false;
    }
  };
  dialog.showModal();
}

// 程式碼視為文字，只有本頁建立的標籤可進入 HTML。保留 ABAP 欄位符號、引號和縮排。
function abapHTML(line,query){
  if(query && line.toLowerCase().includes(query)){
    const re=new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi');
    let result='',pos=0;
    for(const m of line.matchAll(re)){
      result+=esc(line.slice(pos,m.index))+'<mark>'+esc(m[0])+'</mark>';
      pos=m.index+m[0].length;
    }
    return result+esc(line.slice(pos));
  }
  if(line.startsWith('*'))return '<span class="abComment">'+esc(line)+'</span>';
  const tokens=/"[^\n]*|'(?:''|[^'])*'|`(?:``|[^`])*`|\b(?:report|program|include|function|endfunction|class|implementation|definition|endclass|method|endmethod|form|endform|module|endmodule|perform|data|types|constants|tables|parameters|select-options|start-of-selection|end-of-selection|select|from|where|into|loop|endloop|at|read|table|if|else|elseif|endif|case|when|endcase|call|return|check|try|catch|endtry|write|message|modify|append|assign|clear|enhancement|end-enhancement)\b/gi;
  let result='',pos=0;
  for(const m of line.matchAll(tokens)){
    const value=m[0], cls=value[0]==='"'?'abComment':/^['`]/.test(value)?'abString':'abKeyword';
    result+=esc(line.slice(pos,m.index))+'<span class="'+cls+'">'+esc(value)+'</span>';
    pos=m.index+value.length;
  }
  return result+esc(line.slice(pos));
}

function showSource(target,result,origin){
  const viewer=$('#sourceViewer'), lines=result.source.replace(/\r\n?/g,'\n').replace(/\n$/,'').split('\n');
  const outline=[{line:0,label:'程式開頭'}];
  const section=/^\s*((?:METHOD|FORM|FUNCTION|MODULE|CLASS|INTERFACE|ENHANCEMENT)\s+[^\s.]+|(?:START-OF-SELECTION|END-OF-SELECTION|INITIALIZATION|AT SELECTION-SCREEN)\b)/i;
  lines.forEach((text,i)=>{
    const match=section.exec(text);
    if(match)outline.push({line:i,label:match[1]});
  });
  const name=esc(target.name), kind=esc(sourceKinds[target.kind]);
  viewer.innerHTML=`<div class="srcBar"><span>${icon('braces',21)} ABAP 程式碼</span><span class="srcStatus">啟用版本</span>
    <small>讀取時間　${stamp(result.time)}</small><button class="icon" id="sourceClose" aria-label="關閉程式碼">${icon('close',21)}</button></div>
    <div class="srcLayout">
      <div class="srcMenu"><h3>程式物件</h3><div class="srcActive"><strong>${name}</strong><small>${kind}</small></div>
        <h3>程式結構</h3><div id="sourceOutline">${outline.map(s=>`<button data-line="${s.line+1}"><span>${esc(s.label)}</span><small>${s.line+1}</small></button>`).join('')}</div>
      </div>
      <div class="srcMain">
        <div class="srcInfo"><h2 id="sourceTitle">${name}</h2>
          <p>${esc(target.via)}${origin&&origin!==target.name?'　·　'+esc(origin):''}</p>
          <select aria-label="跳至程式段落" id="sourceJump">${outline.map(s=>`<option value="${s.line}">${s.line+1}　${esc(s.label)}</option>`).join('')}</select>
        </div>
        <div class="srcPanel">
          <div class="srcToolbar"><b>原始碼</b><span>${num(lines.length)} 行</span>
            <div class="srcSearch">${icon('search',16)}
              <input id="sourceSearch" type="search" autocomplete="off" spellcheck="false" maxlength="160" aria-label="搜尋程式碼" placeholder="搜尋程式碼">
              <small id="sourceCount" role="status"></small>
              <button id="sourcePrev" aria-label="上一個符合行" disabled>${icon('left',16)}</button>
              <button id="sourceNext" aria-label="下一個符合行" disabled>${icon('right',16)}</button></div>
          </div>
          <div id="sourceScroll" tabindex="0" role="region" aria-label="ABAP 原始碼"><pre id="sourceCode"></pre></div>
          <div id="sourcePages" hidden><button id="sourceBack">上一頁</button><small></small><button id="sourceMore">下一頁</button></div>
        </div>
      </div>
    </div>`;
  const pane=$('#sourceScroll'), body=$('#sourceCode'), search=$('#sourceSearch');
  const back=$('#sourceBack'), more=$('#sourceMore'), prev=$('#sourcePrev'), next=$('#sourceNext');
  // 大型程式分頁繪製，搜尋與結構跳轉仍涵蓋全文。
  const size=lines.length>2000?1000:lines.length;
  let start=-1,query='',hits=[],cursor=0,delay;
  function draw(line,force=false){
    const first=Math.floor(line/size)*size;
    if(!force&&first===start)return;
    start=first;
    const end=Math.min(start+size,lines.length);
    body.innerHTML=lines.slice(start,end).map((text,i)=>
      `<span class="srcLine" data-line="${start+i+1}">${abapHTML(text,query)}</span>`).join('\n');
    $('#sourcePages').hidden=size===lines.length;
    $('#sourcePages small').textContent=num(start+1)+' – '+num(end)+' ／ '+num(lines.length)+' 行';
    back.disabled=!start;
    more.disabled=end===lines.length;
    pane.scrollTo(0,0);
  }
  function jump(line){
    draw(line);
    body.querySelector('.current')?.classList.remove('current');
    const el=body.children[line-start];
    el.classList.add('current');
    (el.querySelector('mark')||el).scrollIntoView({block:'center',inline:'nearest'});
  }
  function move(by){
    if(!hits.length)return;
    cursor=(cursor+by+hits.length)%hits.length;
    $('#sourceCount').textContent=num(cursor+1)+' / '+num(hits.length)+' 行';
    jump(hits[cursor]);
  }
  function find(){
    clearTimeout(delay);
    query=search.value.toLowerCase();
    hits=[];cursor=0;
    if(query)lines.forEach((line,i)=>{if(line.toLowerCase().includes(query))hits.push(i);});
    prev.disabled=next.disabled=hits.length<2;
    $('#sourceCount').textContent=query?'找不到':'';
    draw(hits[0]??start,true);
    move(0);
  }
  search.oninput=()=>{clearTimeout(delay);delay=setTimeout(find,130);};
  search.onkeydown=e=>{
    if(e.key==='Enter'){
      e.preventDefault();
      if(search.value.toLowerCase()!==query)find();
      else move(e.shiftKey?-1:1);
    }
  };
  prev.onclick=()=>move(-1);
  next.onclick=()=>move(1);
  back.onclick=()=>draw(start-size);
  more.onclick=()=>draw(start+size);
  $('#sourceJump').onchange=e=>jump(Number(e.target.value));
  $('#sourceOutline').onclick=e=>{
    const link=e.target.closest('button[data-line]');
    if(!link)return;
    $('#sourceOutline .selected')?.classList.remove('selected');
    link.classList.add('selected');
    jump(Number(link.dataset.line)-1);
  };
  viewer.onkeydown=e=>{
    if((e.key==='/'&&e.target!==search)||((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='f')){
      e.preventDefault();search.focus();search.select();
    }
  };
  // 關閉時立即清掉內容和延遲搜尋，避免下一次開啟沿用上一個物件。
  function closeViewer(){
    clearTimeout(delay);
    viewer.close();
    viewer.replaceChildren();
    viewer.onkeydown=viewer.oncancel=null;
  }
  $('#sourceClose').onclick=closeViewer;
  viewer.oncancel=e=>{e.preventDefault();closeViewer();};
  draw(0);
  viewer.showModal();
}
