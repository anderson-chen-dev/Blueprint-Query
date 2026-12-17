'use strict';
// 使用隔離的版本測例，由本機 Portal 提供頁面。禁止觸發真實更新、資料來源或外站。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {chromium} = require(require.resolve('playwright',{paths:[__dirname,path.dirname(process.execPath)]}));
const synthetic = `
from sample import fixture, settings, refresh, Application, Portal
from profile_sample import SampleSystem
import sys,threading

def reject(*a,**kw):
    raise AssertionError("unexpected refresh")
with fixture() as folder:
    local=folder/"local"
    sap=SampleSystem(sys.argv[1])
    sap.schema["T001"].remove("XPROD")
    del sap.schema["/SCWM/T300"]
    sap.blocked.add("T001W")
    for stage in ("core","modules"):
        refresh(settings(folder),local=local,factory=sap.factory,stage=stage)
    app=Application(folder,local,reject)
    app.init()
    with Portal(0,app) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        print("http://"+server.address,flush=True)
        sys.stdin.readline()
        server.shutdown()
        thread.join()
`;
async function run(browser,family,folder){
  const server=spawn('python',['-B','-X','utf8','-c',synthetic,family],
    {cwd:__dirname,windowsHide:true,stdio:['pipe','pipe','inherit']});
  const ended=once(server,'close');
  const page=await browser.newPage({locale:'zh-TW',viewport:{width:1440,height:930}});
  page.setDefaultTimeout(6500);
  const issues=[];
  page.on('pageerror',e=>issues.push(e.message));
  const shot=async name=>{
    await page.waitForTimeout(250);
    if(folder)await page.screenshot({path:path.join(folder,family+'-'+name+'.png'),animations:'disabled'});
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1?[]:
      Array.from(document.querySelectorAll('body,header,.actions,main,#page,#stageOptions,.sapVersion,.panel'))
        .map(n=>[n.id||n.className||n.tagName,n.clientWidth,n.scrollWidth,n.getBoundingClientRect().right]));
    assert.deepEqual(overflow,[],'horizontal overflow: '+name+' '+JSON.stringify(overflow));
  };
  try{
    const base=await Promise.race([once(server.stdout,'data').then(([b])=>b.toString().trim()),
      ended.then(()=>{throw Error('No local server');})]);
    assert.match(base,/^http:\/\/127\.0\.0\.1:\d+$/);
    await page.route('**/*',r=>{
      const u=new URL(r.request().url());
      if(u.origin===base&&!['/api/refresh','/api/source'].includes(u.pathname))return r.continue();
      issues.push(u.pathname);return r.abort();
    });
    const l=s=>page.locator(s).first(),text=(s,t)=>page.locator(s).filter({hasText:t}).first().waitFor();
    const product=family==='ecc'?'SAP ECC 6.0 EHP8':'SAP S/4HANA';
    await page.goto(base);
    await text('#capStage',product);
    await l('#capFilter').selectOption('adapted');await text('#capRows','XPROD');
    await l('#capFilter').selectOption('skipped');await text('#capRows','/SCWM/T300');
    await shot('capture');
    await l('#capClose').click();
    await text('.sapVersion',product);
    await text('.sapVersion',family==='ecc'?'SAP_APPL 618':'S4CORE 107');
    await shot('home');
    await l('.stageBtn[data-stage="modules"]').click();
    await text('#updateDescription',product);
    await text('#updateTables',family==='ecc'?'355 張':'359 張');
    if(family==='ecc')await text('#updateDescription','6 張表不適用');
    await l('#updateCancel').click();
    await l('#filter').selectOption('adapted');await text('#results','已調整欄位');
    await l('#results a[href="#table/T001"]').click();
    await text('.sapVersion.adjusted','XPROD');
    await text('#results','測試公司');
    assert.equal(await page.locator('[data-sort="XPROD"]').count(),0);
    await shot('company');
    await l('#nav a[href="#modules"]').click();
    await l('#filter').selectOption('skipped');
    if(family==='ecc'){
      await text('#results','FINSC_LEDGER');
      await l('#filter').selectOption('all');
      await l('#page input[type="search"]').fill('T882G');
      await l('#page a[href="#table/T882G"]').click();
      await text('#results','0L');
      await l('#results a[data-code="0L"]').click();
      await page.waitForURL(/#table\/T881\//);
      await text('#results','0L');
    }else{
      await text('#results','沒有符合');
      await l('#filter').selectOption('all');
      await l('#page input[type="search"]').fill('FINSC_LEDGER');
      await l('#page a[href="#table/FINSC_LEDGER"]').click();
      await text('#results','0L');
    }
    await l('#nav a[href="#history"]').click();
    await text('.sapVersion',product);await text('#page','版本略過');
    await l('#theme').click();
    await page.setViewportSize({width:390,height:844});
    await shot('history-mobile');
    await page.goto(base+'/#home');
    await text('.sapVersion',product);await shot('home-mobile');
    assert.deepEqual(issues,[]);
  }finally{
    server.stdin.end();
    await page.close();
    assert.equal((await ended)[0],0);
  }
}
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
   const folder=process.argv.includes('--screenshots')?fs.mkdtempSync(path.resolve(__dirname,'../.work/profile-ui-')):null;
   if(folder)console.log(folder);
   for(const family of ['ecc','s4']) await run(browser,family,folder);
   console.log('PASS ECC + S/4HANA, version badge, skipped/adjusted/failed, native ledger, history, mobile and dark mode');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
