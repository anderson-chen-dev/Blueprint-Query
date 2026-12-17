'use strict';
// 在載入樣式前讀取外觀偏好，避免深色模式切頁時先閃出白底。
const themeKey='blueprint-query.theme';
try { document.documentElement.dataset.theme=localStorage.getItem(themeKey)==='dark'?'dark':'light'; }
catch { document.documentElement.dataset.theme='light'; }
// 書籤只保留快照識別碼、欄位及列位置。原值與搜尋文字不寫入網址。
const tableURL = table => '#table/'+encodeURIComponent(table);
function refURL(ref) {
  const [table,field,pos]=ref.split(':');
  return `${tableURL(table)}/${info.id}/${field}/${pos}`;
}
function linkValue(ref,value,extra='',label='') {
  if(!value) return '<span class="muted">—</span>';
  if(!ref) return esc(value);
  const [t,f]=ref.split(':');
  return `<a href="${refURL(ref)}" class="valueLink ${extra}" ${label?'translate="no"':''} title="${esc(label||tables[t]?.title)} · ${esc(t)}-${esc(f)}" data-code="${esc(value)}">${esc(value)}</a>`;
}
function routeParts() {
  const parts=location.hash.slice(1).split('/');
  try { parts[1]=decodeURIComponent(parts[1]||''); }
  catch { return ['home','']; }
  return parts;
}
function mapURL(loc) {
  return `#org/${info.id}/${loc.slot}/${loc.diagram}/${loc.sale??'auto'}/${loc.plant??-1}`;
}
function groupURL(table,slot) {
  return `${tableURL(table)}/${info.id}/company/${slot}`;
}
function sameValues(result,t) {
  const panel=$('#sameValues');
  if(!result.exact) {panel.innerHTML='';return;}
  const x=result.exact;
  const list=items=>items.map(hit=>`<a class="jumpLink" href="${refURL(hit.ref)}" title="${esc(hit.table)}-${hit.field}">
    ${tables[hit.table].title}<small>${hit.field}</small><b>${num(hit.count)}</b></a>`).join('');
  const locationLink=x.locate?`<a href="${mapURL(x.locate)}" class="toMap">${icon('org',16)} 開啟組織圖 ${icon('right',14)}</a>`:'';
  const context=x.context?`${x.qualifier} = ${esc(x.context)}　·　`:'';
  panel.innerHTML=`<div class="jumpPanel">
    <div class="exactRow"><a class="chip" href="${tableURL(t.table)}" title="清除精準條件"><span data-sap-value>${context}${x.field} = ${esc(x.value)}</span> ${icon('close',14)}</a>${locationLink}</div>
    ${x.related.length?`<div class="linkRow"><strong>同值連結</strong>${list(x.related.slice(0,4))}
      ${x.related.length>4?`<details><summary>再看 ${x.related.length-4} 項</summary><div class="linkRow">${list(x.related.slice(4))}</div></details>`:''}</div>`:''}
    ${x.others.length?`<details class="otherCodes"><summary>其他欄位也有「<span data-sap-value>${esc(x.value)}</span>」 · ${x.others.length} 項</summary>
      <p>以下僅比對完整代碼，欄位意義不同。若要確認組織指派，請查看關聯圖。</p><div class="linkRow">${list(x.others)}</div></details>`:''}
  </div>`;
}
let previousHighlights=[];
function highlightLinks(source) {
  for(const el of previousHighlights) el.classList.remove('twin');
  previousHighlights=[];
  if(!source)return;
  for(const other of document.querySelectorAll('a[data-code]')) {
    if(other!==source && source.dataset.code===other.dataset.code) {
      other.classList.add('twin'); previousHighlights.push(other);
    }
  }
}
for(const event of ['mouseover','focusin','mouseout','focusout']) {
  document.addEventListener(event,e=>{
    const target=e.target.closest?.('a[data-code]');
    if(target)highlightLinks(['mouseout','focusout'].includes(event)?null:target);
  });
}
