'use strict';
// node tests/test_package_pages.cjs [--screenshots] 只使用隔離的合成快照。
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {chromium}=require(require.resolve('playwright',{paths:[__dirname,path.dirname(process.execPath)]}));
const fixture=String.raw`
import socket,sys,threading
from unittest.mock import patch
from sample import Application, Portal, fixture, refresh, settings, EXAMPLE
from package_sample import SamplePackages, DATA
# 有其他套件主檔、唯獨缺少目前套件的定義時，應可直接按物件目錄的 DEVCLASS 查看。
DATA['TADIR'].insert(0,dict(OBJECT='PROG', OBJ_NAME='A_DEMO_ENTRY', DEVCLASS='ZNO_MASTER'))
def reject(*a,**kw):
    raise AssertionError('Network or refresh not allowed')
with fixture() as root,patch.object(socket,'create_connection',reject):
    (root/'ADT.ini').write_text(EXAMPLE.replace('max_rows = 100','max_rows = 0'),encoding='utf-8')
    for group in ['core','custom']:
        refresh(settings(root),local=root/'local',factory=SamplePackages,stage=group)
    app=Application(root,root/'local',reject)
    app.init()
    app.acknowledge(dict(ticket=app.status()['first']['ticket']))
    with Portal(0,app) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        print('http://'+server.address,flush=True)
        sys.stdin.readline()
        server.shutdown()
        thread.join()
`;
async function check(page,origin){
  const problems=[], snaps=process.argv.includes('--screenshots');
  const out=path.resolve(__dirname,'驗證畫面_1.6.0');
  if(snaps)fs.mkdirSync(out,{recursive:true});
  page.on('pageerror',e=>problems.push(e.message));
  page.on('response',r=>{if(r.status()>=400)problems.push([r.status(),new URL(r.url()).pathname]);});
  await page.route('**/*',route=>{
    const {origin:base,pathname}=new URL(route.request().url());
    if(base!==origin||['/api/source','/api/refresh'].includes(pathname)){
      problems.push('Unexpected request '+pathname);
      return route.abort();
    }
    return route.continue();
  });
  const at=s=>page.locator(s);
  const snap=async(name,tree=false)=>{
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if(!snaps)return;
    await (tree?at('.pkgBrowser'):page).screenshot({path:path.join(out,name+'.png'),animations:'disabled'});
  };
  const root=at('.pkgName strong').filter({hasText:'ZDEMO_PURCH'});
  const row=name=>at('.pkgItem').filter({has:at('a[data-code="'+name+'"]')});
  await page.goto(origin+'/#table/TADIR');
  await at('#results a[data-code="ZNO_MASTER"]').click();
  await at('.pkgName strong').filter({hasText:'ZNO_MASTER'}).waitFor();
  assert.match(await at('.pkgAlerts').innerText(),/套件定義不在快照內/);
  assert.equal(await row('A_DEMO_ENTRY').count(),1);
  assert.equal(await at('[data-pkg-code]').count(),0);
  await page.goto(origin+'/#mod/AB');
  await at('.packageShortcuts a[href="#table/TDEVC"]').click();
  await at('#results td:first-child a[data-code="ZDEMO_PURCH"]').click();
  await root.waitFor();
  await at('#sameValues .jumpLink[href*="TADIR"]').waitFor();
  assert.match(await at('.pkgStats').innerText(),/直屬物件\s+132\s+子套件\s+1/);
  assert.equal(await at('#pkgRows .pkgItem:visible').count(),5);
  assert.equal(await row('ZPO_CHECK').first().locator('.pkgText').innerText(),'採購單檢核規則');
  assert.doesNotMatch(await at('#results').innerText(),/無效欄位/);
  assert.ok(!page.url().includes('ZDEMO_PURCH'));
  await snap('套件結構');
  await snap('字典物件',true);
  await at('#pkgFold').click();
  assert.equal(await at('#pkgRows details[open]').count(),0);
  await snap('分類總覽',true);
  await at('#pkgExpand').click();
  assert.ok(await at('#pkgRows details[open]').count()>10);
  await at('.pkgMore').click();
  await at('.pkgMore').click();
  assert.equal(await at('#pkgRows .pkgItem').count(),133);
  await at('#pkgSearch').fill('檢核規則');
  assert.equal(await at('.pkgItem').count(),1);
  await at('.pkgObject').click();
  await at('#sameValues .chip').filter({hasText:'OBJECT = TABL'}).waitFor();
  assert.equal(await at('#results tbody tr').count(),1);
  assert.equal(await at('#results [data-source]').count(),0);
  await at('.back').filter({hasText:'返回套件結構'}).click();
  await root.waitFor();
  assert.equal(await at('#pkgSearch').inputValue(),'檢核規則');
  await at('#pkgSearch').fill('prog zpo_check');
  await at('[data-pkg-code]').click();
  await at('#sourceConfirm[open]').waitFor();
  assert.match(await at('#sourceConfirm').innerText(),/ZPO_CHECK/);
  await at('#sourceCancel').click();
  await at('.pkgObject').click();
  await at('#sameValues .chip').filter({hasText:'OBJECT = PROG'}).waitFor();
  assert.equal(await at('#results [data-source]').count(),1);
  await page.goBack();
  await root.waitFor();
  await at('#pkgSearch').fill('zreq_check');
  assert.equal(await at('.pkgItem').count(),0);
  await at('#pkgSearch').fill('請購');
  await at('.pkgObject').click();
  await at('.pkgName').filter({hasText:'ZDEMO_APPROVAL'}).waitFor();
  await at('a[data-code="ZREQ_CHECK"]').waitFor();
  await at('.pkgStats a[data-code="ZDEMO_PURCH"]').click();
  await root.waitFor();
  await at('#pkgSearch').fill('');
  await at('#pkgJump').click();
  await at('#sameValues .jumpLink[href*="TADIR"]').click();
  await at('#results footer').filter({hasText:'132'}).waitFor();
  await at('#results a[data-code="ZDEMO_PURCH"]').first().click();
  await root.waitFor();
  await at('#theme').click();
  await snap('深色模式');
  await page.setViewportSize({width:390,height:844});
  await at('.pkgBrowser').scrollIntoViewIfNeeded();
  await snap('手機瀏覽');
  await at('#pkgSearch').fill('PROG');
  await at('#privacy').click();
  await at('#privacy[aria-checked=true]').waitFor();
  await at('.pkgAlerts').filter({hasText:'去識別化'}).waitFor();
  await at('#pkgExpand').click();
  assert.equal(await at('#pkgSearch').inputValue(),'');
  assert.equal(await at('[data-pkg-code]').count(),0);
  assert.doesNotMatch(await at('#packagePanel').innerHTML(),/ZPO_|ZDEMO_|採購管理|請購簽核|ZPUR_REPORT/);
  assert.match(await at('#packagePanel').innerText(),/字典物件/);
  await snap('去識別化',true);
  assert.deepEqual(problems,[]);
}
async function main(){
  const server=spawn('python',['-B','-X','utf8','-c',fixture],{cwd:__dirname,windowsHide:true,stdio:['pipe','pipe','inherit']});
  const ended=once(server,'close');
  let browser;
  try{
    const origin=await Promise.race([once(server.stdout,'data').then(([buf])=>buf.toString().trim()),
      ended.then(()=>{throw Error('Test server unavailable');})]);
    assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/);
    browser=await chromium.launch({channel:'chrome',headless:true});
    const page=await browser.newPage({viewport:{width:1580,height:1060},locale:'zh-TW',reducedMotion:'reduce'});
    page.setDefaultTimeout(6500);
    await check(page,origin);
  }finally{
    server.stdin.end('\n');
    await browser?.close();
    assert.equal((await ended)[0],0);
  }
  console.log('PASS 132 objects, 5 tables, links, search, pagination, source consent, parent/child, desktop/mobile, dark, masked, offline');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
