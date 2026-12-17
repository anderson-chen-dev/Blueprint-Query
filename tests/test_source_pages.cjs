'use strict';
// 開發端以 node tests/test_source_pages.cjs [--screenshots] 測試。只使用合成本機快照和模擬 ADT。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {chromium} = require(require.resolve('playwright', {paths:[__dirname, path.dirname(process.execPath)]}));

const fixture = String.raw`
import sys, threading, socket
from unittest.mock import patch
from sample import Application, Portal, DiagramExample, fixture, settings, refresh
from connection import ADT

implementation = dict(ENHNAME='ZDEMO_ORDER', BADI_NAME='ZDEMO_CHECK', BADI_IMPL='ZDEMO_IMPL')
category = 'ZCL_DEMO_ORDER'
program = 'ZDEMO_COST'
objects = {
    'ENHHEADER': [dict(ENHNAME=implementation['ENHNAME'], VERSION='A', TYPE='BADI',
                       ENHTOOLTYPE='BADI_IMPL', STATE='A')],
    'BADI_IMPL': [dict(implementation, POS='1', CLASS_NAME=category)],
    'BADIIMPL_ENH': [dict(implementation, ACTIVE='X', SPOTNAME='ZDEMO_SPOT')],
    'TRDIR': [dict(NAME=program, SUBC='1', RSTAT='K')],
    'TADIR': [dict(OBJECT=kind, OBJ_NAME=name, DEVCLASS='ZDEMO')
              for kind, name in [('CLAS',category), ('PROG',program), ('ENHO',implementation['ENHNAME'])]],
}

class SampleObjects(DiagramExample):
    def read(self, spec):
        if spec.module != 'AB':
            return super().read(spec)
        return [{f:row.get(f, '') for f in spec.fields} for row in objects.get(spec.table, [])], False

events = []

def reject(*args, **kwargs):
    raise AssertionError("Outbound request or refresh")

def enter(self):
    events.append('enter')
    return self

def read_source(self, target):
    # 兩次開啟同一個增強必須各讀一次。物件由伺服器依資料表關聯解析。
    name = category if len(events) < 5 else program
    assert name in str(target).upper()
    events.append(name)
    header = "* 合成範例 %02d\n* <script type='text/plain'>文字範例</script>\n" % (len(events)//2)
    if name == category:
        return header + """CLASS zcl_demo_order IMPLEMENTATION.
  METHOD check_quantity.
    " 檢查訂單項目的數量
    IF iv_quantity <= 0.
      rv_valid = abap_false.
      RETURN.
    ENDIF.
    rv_valid = abap_true.
  ENDMETHOD.

  METHOD describe_item.
    rv_text = '組裝工時'.
  ENDMETHOD.
ENDCLASS."""
    return header + """REPORT zdemo_cost.

START-OF-SELECTION.
  PERFORM display_item.

FORM display_item.
  WRITE '組裝工時'.
ENDFORM."""

with fixture() as root, patch.object(socket, 'create_connection', reject), \
        patch.object(ADT, '__enter__', enter), patch.object(ADT, '_request', reject), \
        patch.object(ADT, 'read_source', read_source):
    local = root / 'local'
    for group in ['core','custom']:
        refresh(settings(root), local=local, factory=SampleObjects, stage=group)
    app = Application(root, local, reject)
    app.init()
    assert app.acknowledge(dict(ticket=app.status()['first']['ticket']))['saved']
    with Portal(0, app) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print('http://' + server.address, flush=True)
        result = sys.stdin.readline().strip()
        server.shutdown()
        thread.join()
    if result == 'pass':
        assert events == ['enter', category, 'enter', category, 'enter', program]
`;

async function test(page, origin, screenshots) {
  const calls = [], problems = [];
  page.on('pageerror', error => problems.push(error.message));
  page.on('response', r => {if (r.status() >= 400) problems.push([r.status(), new URL(r.url()).pathname]);});
  await page.route('**/*', route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin || url.pathname === '/api/refresh') {
      problems.push('Unexpected request ' + url.pathname);
      return route.abort();
    }
    if (url.pathname === '/api/source') calls.push([req.method(), req.postDataJSON().confirmed]);
    return route.continue();
  });
  const action = page.locator('#results [data-source]');
  const confirm = page.locator('#sourceConfirm[open]');
  const viewer = page.locator('#sourceViewer[open]');
  const code = viewer.locator('#sourceCode');
  const search = viewer.locator('#sourceSearch');
  const snap = async (dialog, name) => {
    const box = await dialog.boundingBox(), {width, height} = page.viewportSize();
    assert.ok(box && box.x >= 0 && box.y >= 0 && box.x + box.width <= width + 1 && box.y + box.height <= height + 1);
    if (screenshots) await page.screenshot({path:path.join(screenshots, name + '.png'), animations:'disabled'});
  };
  const open = async previous => {
    await action.click();
    await confirm.waitFor();
    assert.equal(calls.length, previous);
  };
  const accept = async n => {
    const response = page.waitForResponse(r => r.url() === origin + '/api/source');
    await page.locator('#sourceAccept').click();
    assert.equal((await response).status(), 200);
    await viewer.waitFor();
    await code.filter({hasText:'合成範例 0' + n}).waitFor();
    assert.deepEqual(calls, Array(n).fill(['POST', true]));
    assert.match(await code.textContent(), /<script type='text\/plain'>文字範例<\/script>/);
    assert.equal(await code.locator('script').count(), 0);
  };
  const close = async () => {
    await page.locator('#sourceClose').click();
    await viewer.waitFor({state:'hidden'});
    assert.ok(!(await page.locator('#sourceCode').allTextContents()).join('').includes('合成範例'));
  };

  await page.goto(origin + '/#table/ENHHEADER');
  await action.filter({hasText:'查看程式碼'}).waitFor();
  await open(0);
  await snap(confirm, 'source-confirm');
  await page.locator('#sourceCancel').click();
  await confirm.waitFor({state:'hidden'});
  await open(0);
  await page.keyboard.press('Escape');
  await confirm.waitFor({state:'hidden'});
  await open(0);
  await accept(1);
  assert.match(await code.innerText(), /CLASS zcl_demo_order IMPLEMENTATION/);
  await search.fill('組裝工時');
  await code.locator('mark').filter({hasText:'組裝工時'}).waitFor();
  await snap(viewer, 'source-viewer');
  await close();
  await open(1);
  await accept(2);
  assert.equal(await search.inputValue(), '');
  await viewer.locator('#sourceOutline button').filter({hasText:'METHOD describe_item'}).click();
  assert.match(await code.locator('.current').textContent(), /METHOD describe_item/);
  await page.keyboard.press('Escape');
  await viewer.waitFor({state:'hidden'});
  assert.equal(await page.locator('#sourceCode').count(), 0);

  await page.goto(origin + '/#table/TRDIR');
  await page.locator('#results tr').filter({hasText:'ZDEMO_COST'}).waitFor();
  await page.setViewportSize({width:390, height:844});
  await page.locator('#theme').click();
  await open(2);
  await snap(confirm, 'source-confirm-mobile');
  await accept(3);
  assert.match(await code.innerText(), /REPORT zdemo_cost/);
  await snap(viewer, 'source-mobile');
  await close();

  await page.locator('#privacy').click();
  await page.locator('#privacy[aria-checked=true]').waitFor();
  for (const table of ['TRDIR','ENHHEADER']) {
    await page.goto(origin + '/#table/' + table);
    await page.locator('#page .title code').filter({hasText:table}).first().waitFor();
    await page.locator('#results tbody tr').first().waitFor();
    assert.equal(await action.count(), 0);
  }
  assert.equal(calls.length, 3);
  assert.deepEqual(problems, []);
}

async function main() {
  const server = spawn('python', ['-B','-X','utf8','-c',fixture],
    {cwd:__dirname, windowsHide:true, stdio:['pipe','pipe','inherit']});
  const ended = once(server, 'close');
  let browser, passed = false;
  try {
    const origin = await Promise.race([once(server.stdout, 'data').then(([buf]) => buf.toString().trim()),
      ended.then(() => {throw Error('Test server unavailable');})]);
    assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
    const screenshots = process.argv.includes('--screenshots') ?
      fs.mkdtempSync(path.resolve(__dirname, '../.work/source-pages-')) : null;
    if (screenshots) console.log(screenshots);
    browser = await chromium.launch({channel:'chrome', headless:true});
    const page = await browser.newPage({viewport:{width:1440,height:960}, locale:'zh-TW', reducedMotion:'reduce'});
    page.setDefaultTimeout(6500);
    await test(page, origin, screenshots);
    passed = true;
  } finally {
    server.stdin.end(passed ? 'pass\n' : 'fail\n');
    await browser?.close();
    assert.equal((await ended)[0], 0);
  }
  console.log('PASS: ENHHEADER to BAdI class, TRDIR, consent, re-read, HTML text, search, desktop/mobile, privacy');
}
main().catch(error => {console.error(error); process.exitCode = 1;});
