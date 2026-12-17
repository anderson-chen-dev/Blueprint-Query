/* 本機版和示範站共用。僅替換顯示文案，保留 DOM、焦點、資料鍵、查詢及輸入內容。 */
(() => {
  'use strict';
  const root = document.documentElement, words = Object.assign(Object.create(null),window.BQWords);
  const locales = ['zh-Hant','en','ja','zh-Hans'];
  const names = ['繁體中文','English','日本語','简体中文'];
  const languageKey = 'blueprint-query.ui-language';
  const demo = root.hasAttribute('data-demo-ui');
  const chosen = new URLSearchParams(location.search).get('lang');
  let previous;
  try { previous = localStorage.getItem(languageKey); } catch {}
  let lang = [chosen,previous,root.dataset.defaultUi].find(k=>locales.includes(k)) || locales[0];
  let col = locales.indexOf(lang) - 1;
  root.lang = lang;

  const hasHan = /[\u3400-\u9fff]/;
  const index = new Map(), patterns = [];
  const escapeRegExp = s=>s.replace(/[.*+?^$(){}|[\]\\]/g,'\\$&');
  for(const key of Object.keys(words)){
    if(/\{\d+\}/.test(key)){
      const chunks=key.split(/\{\d+\}/);
      patterns.push({key, start:chunks[0], end:chunks.at(-1),
        re:new RegExp('^'+chunks.map(escapeRegExp).join('(.{1,400}?)')+'$','u')});
    } else if(hasHan.test(key)){
      if(!index.has(key[0]))index.set(key[0],[]);
      index.get(key[0]).push(key);
    }
  }
  for(const items of index.values())items.sort((a,b)=>b.length-a.length);
  const exact = s=>col<0?s:words[s]?.[col] || s;
  function render(s,depth=0){
    if(!s||col<0||!hasHan.test(s))return s;
    const key=s.trim();
    if(words[key])return s.replace(key,()=>exact(key));
    // 分頁以筆數呈現，不把「共 1 筆」翻成複數。
    const range=key.match(/^([\d,]+–[\d,]+) ／ 共 ([\d,]+) ([筆項張])$/);
    if(range&&lang==='en')return s.replace(key,range[1]+' of '+range[2]);
    if(range&&lang==='ja')return s.replace(key,'全 '+range[2]+' 件中 '+range[1]+' 件');
    if(depth<2 && /[　\n]/.test(key)){
      return s.split(/([　\n]+)/).map(part=>render(part,depth+1)).join('');
    }
    if(depth<2){
      for(const p of patterns){
        if(!key.startsWith(p.start)||!key.endsWith(p.end))continue;
        const m=key.match(p.re);
        if(m)return s.replace(key,()=>exact(p.key).replace(/\{(\d+)\}/g,(_,n)=>render(m[Number(n)+1],depth+1)));
      }
    }
    // Reuse whole labels in counters, breadcrumbs and compound captions.
    // Only approved UI phrases can match. SAP text and code are excluded below.
    let out='';
    for(let i=0;i<s.length;){
      let hit=index.get(s[i])?.find(k=>s.startsWith(k,i));
      if(hit){
        const phrase=exact(hit);
        if(lang==='en'&&/[A-Za-z0-9)]$/.test(out)&&/^[A-Za-z0-9(]/.test(phrase))out+=' ';
        out+=phrase;
        i+=hit.length;
        if(lang==='en'&&/[A-Za-z0-9]$/.test(out)&&/^[A-Za-z0-9]/.test(s.slice(i,i+1)))out+=' ';
      }else{
        out+=s[i++];
      }
    }
    // Unknown text must remain readable. Never splice translated fragments into
    // an unrecognized Chinese sentence.
    if(lang==='en' && hasHan.test(out))return s;
    return out;
  }

  const originals=new WeakMap();
  const attrs=['title','placeholder','aria-label','aria-description','aria-valuetext','alt'];
  const exclude='script,style,noscript,textarea,pre,svg,code,[translate="no"],#languagePicker';
  const raw = demo ? exclude : exclude+',.valueLink,.pkgText,.pkgName,#sourceCode,[data-sap-value]';
  function change(node,attr=''){
    const value=attr?node.getAttribute(attr):node.nodeValue;
    if(!value)return;
    const saved=originals.get(node);
    const last=saved?.[attr];
    if(last && value===last.shown && last.lang===lang)return;
    const source=last && value===last.shown ? last.source : value;
    if(!hasHan.test(source))return;
    const shown=render(source);
    if(!saved)originals.set(node,Object.create(null));
    originals.get(node)[attr]={source,shown,lang};
    if(value===shown)return;
    if(attr)node.setAttribute(attr,shown);
    else{
      const parent=node.parentElement;
      if(parent?.tagName==='OPTION'&&!parent.hasAttribute('value'))parent.value=parent.textContent;
      node.nodeValue=shown;
    }
  }
  function translateTree(node){
    if(!node.isConnected)return;
    if(node.nodeType===3){
      if(node.parentElement&&!node.parentElement.closest(raw))change(node);
      return;
    }
    if(node.nodeType!==1||node.closest(exclude))return;
    function visit(el){
      if(el.matches(exclude))return;
      for(const a of attrs)if(el.hasAttribute(a))change(el,a);
      if(!demo && el.matches('.valueLink,.pkgText,.pkgName,#sourceCode,[data-sap-value]'))return;
      for(let child=el.firstChild;child;child=child.nextSibling){
        if(child.nodeType===3)change(child);
        if(child.nodeType===1)visit(child);
      }
    }
    if(!node.parentElement?.closest(raw))visit(node);
  }
  function updatePicker(){
    const select=document.getElementById('uiLanguage');
    if(!select)return;
    select.value=lang;
    select.title=exact('介面語言')+' · '+names[col+1];
    select.setAttribute('aria-label',exact('介面語言'));
    document.getElementById('languageShort').textContent=['繁中','EN','日本語','简中'][col+1];
  }
  function switchTo(next){
    if(!locales.includes(next))return;
    lang=next;col=locales.indexOf(lang)-1;
    root.lang=lang;
    try {localStorage.setItem(languageKey,lang);}catch{}
    if(chosen && new URL(location.href).searchParams.get('lang')!==lang){
      const url=new URL(location.href);url.searchParams.set('lang',lang);
      history.replaceState(history.state,'',url);
    }
    updatePicker();
    translateTree(root);
    window.dispatchEvent(new CustomEvent('bq-language',{detail:lang}));
  }
  function start(){
    const picker=document.getElementById('languagePicker');
    if(!picker)return;
    picker.setAttribute('translate','no');
    picker.innerHTML='<svg aria-hidden="true" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.65"><circle cx="12" cy="12" r="9.4"/><ellipse cx="12" cy="12" rx="4.3" ry="9.4"/><path d="M2.5 12h19"/></svg><span id="languageShort" aria-hidden="true"></span><select id="uiLanguage"></select>';
    const select=document.getElementById('uiLanguage');
    locales.forEach((id,i)=>{const o=new Option(names[i],id);o.lang=id;select.add(o);});
    select.addEventListener('change',()=>switchTo(select.value));
    updatePicker();
    translateTree(root);
    const observer=new MutationObserver(records=>{
      if(col<0)return;
      const roots=new Set();
      for(const r of records){
        if(r.type==='attributes'){
          if(r.target.isConnected&&!r.target.closest(exclude))change(r.target,r.attributeName);
        }else if(r.type==='characterData')roots.add(r.target);
        else for(const child of r.addedNodes)roots.add(child);
      }
      for(const node of roots)if(!roots.has(node.parentNode))translateTree(node);
    });
    observer.observe(root,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:attrs});
  }
  window.BQi18n=Object.freeze({t:render,labels:key=>[key,...(words[key]||[])],get lang(){return lang;}});
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});
  else start();
})();
