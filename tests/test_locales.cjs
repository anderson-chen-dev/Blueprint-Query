'use strict';
// 只由隔離的本機服務提供合成資料。禁止觸發真實 SAP 抓取或桌面編輯。
const assert = require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const fixture=`
from sample import Application,Portal,fixture,refresh,DiagramExample,settings
from first_run import configure,marker
import threading, time
class Demo(DiagramExample):
    def read(self,spec):
        rows,cut=super().read(spec)
        if spec.table=="T001":
            for row in rows:
                if row["BUKRS"]=="H100":
                    row["BUTXT"]="測試公司代碼與成本中心"
        return rows,cut
with fixture() as root:
    local=root/"local"
    for stage in ("core","modules","custom"):
        refresh(settings(root),local=local,factory=Demo,stage=stage)
    def forbid(*args,**kw):
        raise AssertionError("SAP not allowed")
    app=Application(root,local,forbid)
    app.init()
    seq=iter(["cancel","apply","cancel"])
    def edit(ui):
        time.sleep(.35)
        if next(seq)=="cancel": return 2
        assert ui=="en"
        def submit(old,save,cached):
            save(dict(language="JA",timeout="88",key_date="",max_rows="0",verify_tls="false"))
            return True
        return 0 if configure(root,local,force=True,show=submit) else 1
    app._show_editor=edit
    with Portal(0,app) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        print("http://"+server.address,flush=True)
        input()
        server.shutdown()
        thread.join()
`;
const langs=['zh-Hant','en','ja','zh-Hans'];
const names=['繁體中文','English','日本語','简体中文'];
const maps=['組織關聯','Organization map','組織関連図','组织关联'];
const costing=['成本中心','Cost center','原価センタ','成本中心'];
const server=spawn('python',['-B','-X','utf8','-c',fixture],{cwd:__dirname,windowsHide:true,stdio:['pipe','pipe','inherit']});
const ended=once(server,'close');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const url=(await Promise.race([once(server.stdout,'data').then(([s])=>String(s).trim()),ended.then(()=>{throw Error("server stopped")})]));
  assert.match(url,/^http:\/\/127\.0\.0\.1:\d+$/);
  const context=await browser.newContext({locale:'ja-JP',viewport:{width:1440,height:910}});
  const page=await context.newPage();
  page.setDefaultTimeout(7000);
  const issues=[],mutations=[],folder=process.argv.includes('--audit')?path.resolve(__dirname,'../.work/i18n'):null;
  if(folder)fs.mkdirSync(folder,{recursive:true});
  await context.route('**/*',route=>route.request().url().startsWith(url+'/')?route.continue():route.abort());
  page.on('pageerror',e=>issues.push(e.message));
  page.on('request',req=>{
    if(/\/api\/(edit-settings|refresh|source)$/.test(req.url()))mutations.push([new URL(req.url()).pathname,req.postDataJSON()]);
  });
  const go=async route=>{
    await page.goto(url+'/#'+route);
    await page.locator('#nav a[href="#org"]').waitFor({state:'attached'});
    await page.waitForTimeout(150);
  };
  const switchTo=async key=>{
    await page.selectOption('#uiLanguage',key);
    await page.waitForFunction(k=>document.documentElement.lang===k,key);
    await page.waitForTimeout(30);
    assert.equal((await page.locator('#nav a[href="#org"]').innerText()).trim(),maps[langs.indexOf(key)]);
  };
  async function layout(tag){
    const bounds=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth,document.querySelector('header .actions').getBoundingClientRect().right]);
    if(folder)await page.screenshot({path:path.join(folder,tag+'.png'),animations:'disabled'});
    if(bounds[0]>bounds[1]+1||bounds[2]>bounds[1]+1)issues.push('overflow '+tag+' '+bounds.join(' '));
  }
  async function checkGuide(i,tag){
    const trigger=page.locator('#viewConnectionGuide');
    const viewer=page.locator('#connectionGuide');
    const tabs=viewer.getByRole('tab');
    const active=viewer.getByRole('tabpanel');
    const title=['SAP 連線操作圖','SAP connection guide','SAP 接続ガイド','SAP 连接操作图'][i];
    const label=['查看操作圖','View guide','操作図を見る','查看操作图'][i];
    const mutationsBefore=mutations.length;
    assert.equal((await trigger.textContent()).trim(),label);
    await trigger.click();
    await viewer.waitFor({state:'visible'});
    assert.equal(await viewer.locator('h2').textContent(),title);
    assert.equal(await tabs.count(),3);
    const tabPosition=(await tabs.first().boundingBox()).y;
    for (const [n,photo] of ['smicm-services','smicm-https','sicf-adt'].entries()){
      if(n)await page.keyboard.press('ArrowRight');
      assert.equal(await tabs.nth(n).getAttribute('aria-selected'),'true');
      assert.equal(await active.count(),1);
      const image=active.locator('img');
      assert.equal(await image.getAttribute('src'),'/connection-guide/'+photo+'.png');
      await image.evaluate(img=>img.decode());
      assert(Math.abs((await tabs.first().boundingBox()).y-tabPosition)<=1,'guide moved '+tag);
      assert.deepEqual(await image.evaluate(img=>[img.naturalWidth,img.naturalHeight]),[[169,181],[348,96],[428,165]][n]);
      assert(await viewer.evaluate(d=>d.scrollWidth<=d.clientWidth+1),'guide overflow '+tag+' '+n);
      if(i===1)assert(!/[一-龥]/.test(await viewer.innerText()),'untranslated guide');
      if(n===1)assert((await active.innerText()).includes('44300'));
      if(n===2)assert((await active.innerText()).includes('/sap/bc/adt'));
      if(folder)await viewer.screenshot({path:path.join(folder,'connection-guide-'+tag+'-'+n+'.png')});
    }
    await page.keyboard.press('Home');
    assert.equal(await tabs.first().getAttribute('aria-selected'),'true');
    await tabs.last().click();
    assert.equal(await tabs.last().getAttribute('aria-selected'),'true');
    await page.keyboard.press('Escape');
    await viewer.waitFor({state:'hidden'});
    assert(await page.locator('#dialog').isVisible());
    assert(await trigger.evaluate(b=>document.activeElement===b));
    await trigger.click();
    assert.equal(await tabs.first().getAttribute('aria-selected'),'true');
    await page.click('#connectionGuideClose');
    assert(await page.locator('#dialog').isVisible());
    assert.equal(mutations.length,mutationsBefore);
  }
  await go('home');
  assert.equal(await page.locator('.brand .byline').textContent(),'Created by Anderson');
  assert.equal(await page.locator('html').getAttribute('lang'),'zh-Hant');
  assert.deepEqual(await page.locator('#uiLanguage option').allTextContents(),names);
  if(await page.locator('#capture').isVisible())await page.click('#capClose');
  for(const [i,k] of langs.entries()){
    await switchTo(k);
    assert.equal(await page.locator('.brand .byline').textContent(),'Created by Anderson');
    for(const width of [1440,1024,768,390,320]){
      await page.setViewportSize({width,height:840});
      await layout('local-'+k+'-'+width);
    }
    await page.setViewportSize({width:1440,height:910});
    const box=page.locator('#page input[type=search]').first();
    let response=page.waitForResponse(r=>r.url().endsWith('/api/search')&&r.request().postDataJSON().q===costing[i]);
    await box.fill(costing[i]);
    const data=await (await response).json();
    assert('CSKS' in data,'missing CSKS '+k);
    await box.fill('');
    await page.click('#settings');
    assert((await page.locator('#dialog').innerText()).includes('繁體中文 (ZF)'));
    if(i===0)assert.equal(await page.locator('#connectionGuide img[src]').count(),0);
    if(folder)await page.locator('#dialog').screenshot({path:path.join(folder,'connection-settings-'+k+'.png')});
    await checkGuide(i,k+'-desktop');
    await page.keyboard.press('Escape');
  }
  await page.reload();
  await page.waitForFunction(()=>document.documentElement.lang==='zh-Hans');
  await page.click('#theme');
  await page.click('#privacy');
  await page.waitForSelector('#privacy[aria-checked=true]');
  await switchTo('ja');
  assert.equal(await page.locator('#privacy').getAttribute('aria-checked'),'true');
  await page.click('#settings');
  await checkGuide(2,'ja-dark-masked');
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#privacy').getAttribute('aria-checked'),'true');
  await page.click('#privacy');
  await page.waitForSelector('#privacy[aria-checked=false]');
  await go('org');
  await page.locator('#page input[type=search]').first().fill('H100');
  await page.getByText('測試公司代碼與成本中心',{exact:true}).first().waitFor();
  for(const k of langs){
    await switchTo(k);
    assert(await page.getByText('測試公司代碼與成本中心',{exact:true}).count());
    assert.equal(await page.locator('#page input[type=search]').first().inputValue(),'H100');
    await layout('org-'+k);
  }
  await page.click('#theme');
  await switchTo('en');
  await go('table/T001');
  await page.locator('#page input[type=search]').first().fill('H100');
  await page.locator('.records').getByText('測試公司代碼與成本中心',{exact:true}).first().waitFor();
  if(folder){
    const untranslated=new Set();
    const audit=async()=>{await page.waitForTimeout(130);for(const s of await page.evaluate(()=>{
      const list=[],walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
      let n;
      while(n=walk.nextNode()){
        if(n.parentElement.closest('[translate=no],[data-sap-value],code,script,noscript,svg,pre,.valueLink,.pkgText,.pkgName'))continue;
        if(/[一-龥]/.test(n.nodeValue))list.push(n.nodeValue.trim());
      }
      for(const e of document.querySelectorAll('[aria-label],[title],[placeholder]')){
        if(e.closest('[translate=no],[data-sap-value]'))continue;
        for(const k of ['aria-label','title','placeholder'])if(/[一-龥]/.test(e.getAttribute(k)))list.push(e.getAttribute(k));
      }
      return list;
    }))untranslated.add(s)};
    for(const route of ['home','mod/AB','mod/CO','modules','history','guide','table/T001','table/T001W','table/TKA01','table/CSLA','table/TDEVC','table/TADIR','org']){
      await go(route);
      if(route==='org'){
        await page.locator('#page input[type=search]').first().fill('H100');await page.waitForTimeout(330);
        for(const b of await page.locator('[data-mode]').all()){await b.click();await audit()}
      }else await audit();
    }
    await page.click('#refresh');await audit();await page.keyboard.press('Escape');
    await page.click('#settings');await audit();await page.keyboard.press('Escape');
    fs.writeFileSync(path.join(folder,'remaining.txt'),Array.from(untranslated).sort().join('\n'));
    assert.deepEqual([...untranslated],[]);
  }
  assert.deepEqual(mutations,[]);
  await go('home');
  await page.click('#settings');await page.click('#editSettings');
  await page.waitForFunction(()=>document.querySelector('#editMessage')?.textContent.includes('Cancelled'));
  await page.click('#editSettings');
  await page.waitForSelector('#confirmUpdate[open]');
  await page.click('#updateCancel');
  await page.click('#settings');
  const newSettings=await page.locator('#dialog').innerText();
  assert(newSettings.includes('日本語 (JA)')&&newSettings.includes('88')&&newSettings.includes('Unlimited'));
  assert.equal(mutations.length,2);
  for(const [path,data] of mutations){
    assert.equal(path,'/api/edit-settings');
    assert.deepEqual(Object.keys(data).sort(),['confirmed','id','mask','revision','ui']);
    assert.equal(data.ui,'en');
    assert(data.confirmed);
  }
  // 首次 discovery 被拒絕時，直接從錯誤明細開啟相同的桌面編輯器。
  await page.keyboard.press('Escape');
  const denied='HTTP 403 · ADT discovery 連線遭拒，尚未讀取資料表。請核對主機、Client 和帳號，並請 Basis 檢查 SICF、S_ADT_RES 及代理伺服器。';
  await page.route('**/api/status',async route=>{
    const r=await route.fetch(),response=await r.json();
    response.error=denied;
    response.first={mode:'fetch',ticket:'mock-error',records:{}};
    await route.fulfill({response:r,json:response});
  });
  await page.setViewportSize({width:375,height:820});
  await page.reload();await page.waitForSelector('#capture[open] #capEdit');
  assert.match(await page.locator('#capText').innerText(),/403 · ADT discovery denied before any table was read/);
  await layout('local-error-375');
  await page.click('#capEdit');
  await page.waitForFunction(()=>document.querySelector('#capNote')?.textContent.includes('Cancelled'));
  assert.equal(mutations.length,3);
  assert.equal(mutations[2][0],'/api/edit-settings');
  await page.click('#capClose');
  for(const k of langs){
    await switchTo(k);await page.click('#menu');await page.click('#settings');
    assert(await page.locator('#dialog').evaluate(x=>x.scrollWidth<=x.clientWidth+1));
    await layout('settings-'+k+'-375');
    await checkGuide(langs.indexOf(k),k+'-mobile');
    if(k==='en'){
      await page.setViewportSize({width:320,height:568});
      await checkGuide(1,'en-narrow');
      await page.setViewportSize({width:375,height:820});
    }
    await page.keyboard.press('Escape');
  }
  // 模擬解壓不完整，操作圖無法載入時仍可查看文字，重新開啟可再次嘗試載入。
  await page.route('**/connection-guide/smicm-services.png',route=>route.fulfill({status:404,body:''}),{times:1});
  await page.reload();
  await page.waitForSelector('#nav a[href="#org"]',{state:'attached'});
  await page.click('#capClose');
  await page.click('#menu');await page.click('#settings');await page.click('#viewConnectionGuide');
  await page.locator('#guideMenuPanel [role=status]').waitFor({state:'visible'});
  assert((await page.locator('#guideMenuPanel').innerText()).includes('SMICM'));
  await page.click('#connectionGuideClose');await page.click('#viewConnectionGuide');
  await page.locator('#guideMenuPanel img').evaluate(img=>img.decode());
  assert.equal(await page.locator('#guideMenuPanel [role=status]').count(),0);
  assert.equal(mutations.length,3);
  assert.deepEqual(issues,[]);
  console.log('PASS: four languages, default, search, mobile, dark mode, raw SAP values, masking, settings, three guide tabs and missing-image retry, no automatic refresh');
 } finally {
   server.stdin.end('\n');await browser.close();
   await ended;
 }
})().catch(e=>{console.error(e);server.stdin.end('\n');process.exitCode=1});
