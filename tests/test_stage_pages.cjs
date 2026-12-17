'use strict';
// 開發端執行 node tests/test_stage_pages.cjs [--core] [--screenshots]，使用本機 Chrome 及 Playwright。
// Portal 僅讀取 sample.fixture 暫存目錄，瀏覽器攔截全部外部請求及手動擷取要求。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {chromium} = require(require.resolve('playwright', {paths:[__dirname, path.dirname(process.execPath)]}));
const coreOnly = process.argv.includes('--core');
const fixture = `
import sys, threading
from sample import Application, Portal, DiagramExample, fixture, settings, refresh
from config_store import protect_existing

def reject_refresh(*args, **kwargs):
    raise AssertionError("Unexpected refresh")

with fixture() as root:
    local = root / 'local'
    ini = root / 'ADT.ini'
    ini.write_text(ini.read_text(encoding='utf-8').replace('[SAP]', '[SAP]\\nverify_tls = false'), encoding='utf-8')
    assert protect_existing(ini)
    for group in sys.argv[1:]:
        refresh(settings(root), local=local, factory=DiagramExample, stage=group)
    app = Application(root, local, reject_refresh)
    app.init()
    assert app.acknowledge(dict(ticket=app.status()['first']['ticket']))['saved']
    with Portal(0, app) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print('http://' + server.address, flush=True)
        sys.stdin.readline()
        server.shutdown()
        thread.join()
`;

async function checkCenters(page, snap) {
  const search = page.locator('#page input[type=search]');
  const centers = [
    ['CSKS', 'C0001', '製造一課', '組裝線人力及間接成本'],
    ['CEPC', 'P0001', '製造事業部', '生產與銷售損益'],
  ];
  await page.locator('#nav a[href="#org"]').click();
  await page.locator('.choices input[type=search]').fill('H100');
  await page.locator('.companyList button.selected').filter({hasText:'H100'}).waitFor();
  for (const [, id, name] of centers) {
    await page.locator('.centerPreview').filter({hasText:id}).filter({hasText:name}).waitFor();
  }
  await snap('centers-overview');
  await page.locator('.mapTabs [data-mode=finance]').click();
  for (const [, id, name, description] of centers) {
    await page.locator('.centerRow').filter({hasText:id}).filter({hasText:name})
      .filter({hasText:description}).waitFor();
  }
  assert.doesNotMatch(await page.locator('#graph').innerText(), /另一控制範圍|未指派部門/);
  await snap('centers-finance');
  await page.locator('.centerRow a[data-code="P0001"]').click();
  await page.waitForURL(/#table\/CEPC\//);
  const rows = page.locator('#results tbody tr');
  await rows.filter({hasText:'製造事業部'}).filter({hasText:'生產與銷售損益'}).waitFor();
  for (const [table, id, name, description] of centers) {
    await page.locator('#nav a[href="#mod/CO"]').click();
    await page.locator('.coShortcuts a[href="#table/' + table + '"]').click();
    await page.locator('#results th [data-sort=KTEXT]').filter({hasText:'名稱'}).waitFor();
    await page.locator('#results th [data-sort=LTEXT]').filter({hasText:'說明'}).waitFor();
    for (const term of [name, description]) {
      const done = page.waitForResponse(r => r.url().endsWith('/api/details') && r.request().postDataJSON().q === term);
      await search.fill(term);
      await done;
      await page.waitForFunction(() => document.querySelectorAll('#results tbody tr').length === 1);
      await rows.filter({hasText:id}).filter({hasText:name}).filter({hasText:description}).waitFor();
    }
    await snap('centers-' + table);
  }
  await page.locator('#nav a[href="#mod/CO"]').click();
  await page.locator('.coShortcuts a[href="#table/CSLA"]').click();
  for (const field of ['LEINH','LATYP']) {
    await page.locator('#results th [data-sort=' + field + ']').filter({hasText:field}).waitFor();
  }
  await search.fill('組裝工時');
  await page.waitForFunction(() => document.querySelectorAll('#results tbody tr').length === 1);
  for (const value of ['組裝工時','人工組裝作業','小時','手動輸入、手動分攤']) {
    assert.ok((await rows.innerText()).includes(value), value);
  }
  await snap('activity-CSLA');
}

async function checkVisibleGroups(page, origin) {
  const hidden = new Set('NRIV TVCPA TVCPF TVCPL T683V T683C T134M ANKB THOC T090NS T082G'.split(' '));
  await page.locator('#results tr[data-open]').first().waitFor();
  assert.deepEqual(await page.locator('[data-stage]').evaluateAll(items => items.map(b => b.dataset.stage)),
    ['core','modules','custom']);
  assert.equal(await page.locator('a[href="#bulk"], [data-stage=bulk], #groupRefresh').count(), 0);
  assert.doesNotMatch(await page.locator('#nav').innerText(), /大型明細/);
  // 逐頁核對總覽和每個模組的項目，避免檢查到的只有第一頁。
  const catalog = async () => {
    const ids = new Set();
    for (;;) {
      const rows = await page.locator('#results tr[data-open]').evaluateAll(items => items.map(tr => tr.dataset.open));
      assert.ok(rows.length);
      for (const id of rows) {
        assert.ok(!hidden.has(id) && !ids.has(id), id);
        ids.add(id);
      }
      const next = page.locator('#results .next');
      if (await next.isDisabled()) return ids;
      await next.click();
    }
  };
  const home = await catalog();
  assert.equal(home.size, 454);
  const moduleTables = new Set();
  for (const link of await page.locator('#nav a[href^="#mod/"]').evaluateAll(items => items.map(a => a.hash))) {
    await page.locator('#nav a[href="' + link + '"]').click();
    await page.locator('#nav a.active[href="' + link + '"]').waitFor();
    assert.equal(await page.locator('#groupRefresh').count(), 0);
    for (const id of await catalog()) moduleTables.add(id);
  }
  assert.deepEqual(moduleTables, home);
  for (const hash of ['#bulk','#table/NRIV']) {
    await page.goto(origin + '/' + hash);
    await page.locator('#nav a.active[href="#home"]').waitFor();
    assert.equal(await page.locator('#groupRefresh, .records, tr[data-open=NRIV]').count(), 0);
    assert.doesNotMatch(await page.locator('#page').innerText(), /大型明細|NRIV/);
  }
}

async function checkConfirmation(page, origin, jump, snap) {
  const dialog = page.locator('dialog#confirmUpdate[open]');
  const select = page.locator('#updateStage');
  const posts = [];
  const mockUpdate = route => {
    const request = route.request();
    const {stage, confirmed} = request.postDataJSON();
    posts.push({method:request.method(), stage, confirmed});
    return route.fulfill({status:202, json:{
      busy:true, stage, run:'mock', done:0, total:39, elapsed:0, step:'測試更新', error:''
    }});
  };
  const mockStatus = route => route.fulfill({status:200, json:{
    busy:false, stage:'custom', run:posts.length ? 'mock' : '', done:39, total:39, error:''
  }});
  // 覆蓋測試期間的兩條本機 API，任何擷取請求都在瀏覽器端就回應。
  await page.route(origin + '/api/refresh', mockUpdate);
  await page.route(origin + '/api/status', mockStatus);
  const open = async (button, stage, fixed) => {
    await page.locator(button).click();
    await dialog.waitFor();
    const help = await dialog.innerText();
    for (const caption of ['設定表','預估筆數','預估時間']) assert.ok(help.includes(caption), caption);
    assert.equal(await select.inputValue(), stage);
    assert.equal(await select.isVisible() && await select.isEnabled(), !fixed);
    assert.deepEqual(await select.locator('option').evaluateAll(items => items.map(o => o.value)),
      ['core','modules','custom']);
    assert.deepEqual(posts, []);
  };
  const cancel = async action => {
    if (action === 'esc') await page.keyboard.press('Escape');
    else if (action === 'outside') await page.mouse.click(5, 5);
    else await page.locator(action).click();
    await dialog.waitFor({state:'hidden'});
    assert.deepEqual(posts, []);
  };
  await page.locator('#stageOptions').waitFor();
  await page.locator('#toggleStages').click();
  await page.locator('#stageOptions').waitFor({state:'hidden'});
  await page.locator('#toggleStages').click();
  await page.locator('#stageOptions').waitFor();
  assert.equal(await dialog.count(), 0);
  await open('#refresh', 'core', false);
  await cancel('#updateCancel');
  const dismiss = {core:'esc', modules:'#updateClose', custom:'outside'};
  for (const [key, action] of Object.entries(dismiss)) {
    await open('[data-stage="' + key + '"]', key, true);
    await cancel(action);
  }
  await jump('modules');
  await open('#groupRefresh', 'modules', true);
  await cancel('#updateCancel');
  await open('#refresh', 'modules', false);
  await select.selectOption('custom');
  await snap('confirm-update');
  assert.deepEqual(posts, []);
  // 快速重複確認仍只允許一次 POST，等待狀態結束與本機清單重載。
  const complete = page.waitForResponse(r => r.url() === origin + '/api/overview');
  await page.locator('#updateAccept').evaluate(button => {button.click(); button.click();});
  await dialog.waitFor({state:'hidden'});
  await complete;
  await page.locator('#results tr[data-open]').first().waitFor();
  assert.deepEqual(posts, [{method:'POST', stage:'custom', confirmed:true}]);
  await page.unroute(origin + '/api/refresh', mockUpdate);
  await page.unroute(origin + '/api/status', mockStatus);
  // 重新載入測試快照，清除模擬更新的工作識別碼。
  await page.reload();
}

async function run(page, origin, screenshots) {
  const problems = [];
  page.on('pageerror', e => problems.push(e.message));
  page.on('response', r => { if (r.status() >= 400) problems.push([r.status(), new URL(r.url()).pathname]); });
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin === origin && url.pathname !== '/api/refresh') return route.continue();
    problems.push('Unexpected request ' + url.pathname);
    return route.abort();
  });
  const snap = async name => {
    // 跨裝置切換會觸發側欄寬度過場，等畫面穩定後再量測。
    await page.locator('#workspace').evaluate(el => {
      el.getBoundingClientRect();
      return Promise.allSettled(el.getAnimations().map(a => a.finished));
    });
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(extra <= 1, name + ' overflow ' + extra);
    if (screenshots) {
      await page.locator('#toast.show').waitFor({state:'hidden'});
      const fullPage = !await page.locator('dialog[open]').count();
      await page.screenshot({path:path.join(screenshots, name + '.png'), fullPage, animations:'disabled'});
    }
  };
  const rows = '#results tr[data-open]';
  const count = n => page.waitForFunction(([selector, n]) => document.querySelectorAll(selector).length === n, [rows, n]);
  const search = page.locator('#page input[type=search]');
  const sd = page.locator('#page button[data-module="SD"]');
  const jump = async key => {
    await page.locator('#nav a[href="#' + key + '"]').click();
    await page.waitForURL(origin + '/#' + key);
    await page.locator('#nav a[aria-current=page][href="#' + key + '"]').waitFor();
    await page.locator(rows).first().waitFor();
  };
  await page.goto(origin + '/');
  await page.locator('#results tr[data-open]').first().waitFor();
  await page.locator('#settings').click();
  const settingsWindow = page.locator('dialog[open]');
  const config = await settingsWindow.innerText();
  for (const label of ['1.8.0', 'Windows 帳號加密', '略過（僅加密）', '修改登入與擷取設定', '擷取選項']) {
    assert.ok(config.includes(label), label);
  }
  assert.doesNotMatch(config, /example\.invalid|EXAMPLE_ONLY|SAMPLE|記事本|尚未加密/);
  await settingsWindow.getByRole('button', {name:'關閉'}).click();
  await checkVisibleGroups(page, origin);
  await checkConfirmation(page, origin, jump, snap);
  await checkCenters(page, snap);
  await jump('modules');
  const footer = page.locator('#results footer');
  assert.match(await footer.innerText(), /359/);
  await snap('modules');
  await sd.click();
  assert.match(await footer.innerText(), /107/);
  const first = () => page.locator(rows).first().getAttribute('data-open');
  const top = await first();
  await footer.locator('.next').click();
  assert.notEqual(await first(), top);
  await page.locator('#clearGroup').click();
  assert.match(await footer.innerText(), /359/);
  const fi = page.locator('#page button[data-module="FI"]');
  await fi.click();
  await page.locator('#groupOrder').selectOption('name');
  const names = await page.locator(rows).evaluateAll(trs => trs.map(tr => tr.dataset.open));
  assert.deepEqual(names, [...names].sort());
  assert.match(await footer.innerText(), /67/);
  const state = coreOnly ? 'waiting' : 'full';
  await page.locator('#filter').selectOption(coreOnly ? 'full' : 'waiting');
  await page.locator('#results .empty').waitFor();
  await page.locator('#filter').selectOption(state);
  await count(12);
  await search.fill('T005');
  await count(1);
  await page.locator(rows + '[data-open="T005"] a').first().click();
  await page.locator('#page .back[href="#modules"]').click();
  await count(1);
  assert.equal(await search.inputValue(), 'T005');
  assert.equal(await page.locator('#filter').inputValue(), state);
  assert.equal(await page.locator('#groupOrder').inputValue(), 'name');
  assert.equal(await fi.getAttribute('aria-pressed'), 'true');
  await search.fill('');
  await count(12);
  await page.locator('#theme').click();
  await page.locator('html[data-theme=dark]').waitFor();
  await page.locator('#privacy').click();
  await page.locator('#privacy[aria-checked=true]').waitFor();
  await page.locator(rows).first().waitFor();
  await page.locator('#clearGroup').click();
  await count(12);
  await snap('modules-dark');
  await page.setViewportSize({width:390, height:844});
  await snap('modules-mobile');
  assert.deepEqual(problems, []);
}

async function main() {
  const stages = coreOnly ? ['core'] : ['core','modules'];
  const server = spawn('python', ['-B', '-X', 'utf8', '-c', fixture, ...stages],
    {cwd:__dirname, windowsHide:true, stdio:['pipe','pipe','inherit']});
  const ended = once(server, 'close');
  let browser;
  try {
    const origin = await Promise.race([once(server.stdout, 'data').then(([buf]) => buf.toString().trim()),
      ended.then(() => {throw Error('Test server unavailable');})]);
    assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
    const screenshots = process.argv.includes('--screenshots') ?
      fs.mkdtempSync(path.resolve(__dirname, '../.work/stage-pages-')) : null;
    if (screenshots) console.log(screenshots);
    browser = await chromium.launch({channel:'chrome', headless:true});
    const page = await browser.newPage({viewport:{width:1440,height:960}, locale:'zh-TW'});
    page.setDefaultTimeout(6000);
    await run(page, origin, screenshots);
  } finally {
    server.stdin.end();
    await browser?.close();
    assert.equal((await ended)[0], 0);
  }
  console.log('PASS:', stages.join(', '), '3 groups, 454 tables, confirmation, one mocked POST, CO centers and activities, desktop/mobile');
}
main().catch(e => {console.error(e); process.exitCode = 1;});
