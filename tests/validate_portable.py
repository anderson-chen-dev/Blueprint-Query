"""用真實的本機 HTTPS、自簽憑證與模擬 ADT 核對可攜版，不存取外部網路。"""
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from sample import fixture, EXAMPLE, ROOT
from package_sample import DATA, ROOT_PACKAGE
from test_tls_handshake import Discovery, loopback, generate_cert
from test_blueprint import xml
from profile_sample import dictionary, metadata
from sap_profile import groups, sources
from stages import STAGES, for_system
from catalog import FINSC_TABLES
from first_run import GUIDE_IMAGES


discovery = Discovery.do_GET
profiles = {"s4": {"SAP_BASIS": "757", "S4CORE": "107"},
            "ecc": {"SAP_BASIS": "750", "SAP_APPL": "618"}}
core_names = {s.table for s in STAGES["core"]}


def get(handler):
    path = urlsplit(handler.path).path
    if path.endswith("/discovery"):
        return discovery(handler)
    assert path == "/sap/bc/adt/oo/classes/zcl_sample/source/main"
    assert handler.headers.get("Accept") == "text/plain"
    handler.server.calls.append(("source", bool(handler.headers.get("Authorization"))))
    body = "* 合成測試".encode()
    handler.send_response(200)
    handler.send_header("Content-Type","text/plain; charset=utf-8")
    handler.send_header("Content-Length",str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def post(handler):
    assert urlsplit(handler.path).path == "/sap/bc/adt/datapreview/freestyle"
    sql = handler.rfile.read(int(handler.headers["Content-Length"])).decode()
    ok = bool(handler.headers.get('Authorization'))
    handler.server.calls.append(('query', ok))
    server = handler.server
    table = sql.split(" FROM ", 1)[1].split()[0]
    server.queries.add(table)
    records = metadata(sql, profiles[server.family], server.dictionary)
    if records is not None:
        if 'AS NROWS' in sql:
            cols = [('NROWS',[str(len(records))])]
        else:
            cols = [(k,[row[k] for row in records]) for k in records[0]]
    elif 'AS NROWS' in sql:
        # 模組擷取時僅為兩張適用分類帳表提供資料，其餘查到零筆。
        has_row = table not in server.modules or table in server.ledgers
        cols = [('NROWS',['1' if has_row else '0'])]
    else:
        fields = [v.strip().split('~')[-1] for v in sql.split(' FROM ',1)[0][7:].split(',')]
        if server.family == "ecc" and table == "T001":
            assert "XPROD" not in fields
        values={'MANDT':'000', 'CLIENT':'000', 'SPRAS':'M', 'DDLANGUAGE':'M', 'VALPOS':'0001',
                'DOMVALUE_L':'1','MSEHI':'H','LEINH':'H','MSEHL':'小時','DDTEXT':'手動輸入、手動分攤'}
        if ' FROM CSLT ' in sql:
            values.update(KTEXT='組裝工時', LTEXT='人工組裝作業')
        if ' FROM CSKT ' in sql or ' FROM CEPCT ' in sql:
            center='CSKT' if ' FROM CSKT ' in sql else 'CEPCT'
            values.update(KTEXT=center+'-name', LTEXT=center+'-description')
        cols = [(k, [values.get(k,'1')]) for k in fields]
    data = xml(cols)
    handler.send_response(200)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


code = """
from pathlib import Path
from unittest.mock import patch
from connection import settings,ROOT,LOCAL,Failure,ADT
import sys, os, time, json
import tkinter, ssl, sqlite3
assert tkinter.Tcl().eval('info patchlevel').startswith(('8.6.', '9.0.'))
from first_run import configure,marker
from blueprint_query import Application, VERSION, BUILD
assert VERSION=='1.8.0'
import config_store
assert Path(sys.executable).resolve().parent==ROOT/'runtime'
assert all(Path(f).resolve().is_relative_to(ROOT) for f in sys.path)
assert not (ROOT/'ADT.ini').exists()
def dialog(old, submit, cached):
    assert not cached and old['verify_tls']=='false'
    def confirm(url, number, observed, note):
        raise AssertionError('New connections must not prompt for a certificate')
    submit(dict(base_url=sys.argv[1],user='TEST_USER',password='TEST_FAKE_PASSWORD',
                client='000',timeout='4'), lambda *_:None, confirm)
    return True
assert configure(ROOT,LOCAL,show=dialog)
blob=(ROOT/'ADT.ini').read_bytes()
assert config_store.protected(blob) and all(v not in blob for v in [b'TEST_USER',b'TEST_FAKE_PASSWORD',b'127.0.0.1'])
assert settings().encrypted and not settings().verify_tls and not settings().pin
assert not (LOCAL/'trust.json').exists()
# 實際載入可攜版 Tk 與設定表單，在不顯示視窗的情況下核對既有密碼留空規則。
from tkinter import ttk
from first_run import prompt, defaults, GUIDE_IMAGES
class HiddenDialog(tkinter.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()
    def mainloop(self):
        box, = self.winfo_children()
        assert 'sap_guide' in box.children
        assert all((ROOT/name).is_file() for name in GUIDE_IMAGES)
        assert len([img for img in self.image_names() if img.startswith("pyimage")]) >= 3
        combos = [item for item in box.winfo_children() if isinstance(item, ttk.Combobox)]
        assert len(combos)==2 and all(item.instate(['readonly']) for item in combos)
        assert combos[0].current()==0
        assert tuple(combos[1]['values']) == ('繁體中文 (ZF)', 'English (EN)', '日本語 (JA)', '简体中文 (ZH)')
        entries = [item for item in box.winfo_children() if isinstance(item, ttk.Entry) and item!=combos[0]]
        assert len(entries) == 7 and not entries[3].get() and entries[3].cget('show')
        toggles = [item for item in box.winfo_children() if isinstance(item, ttk.Checkbutton)]
        assert len(toggles) == 2 and all(not t.instate(['selected']) for t in toggles)
        assert not entries[5].winfo_manager()
        toggles[0].invoke()
        assert entries[5].winfo_manager() == 'grid'
        toggles[0].invoke()
        bar, = [item for item in box.winfo_children() if isinstance(item, tkinter.Frame)]
        save, = [item for item in bar.winfo_children() if isinstance(item, tkinter.Button)]
        save.invoke()
seen = []
def capture(values, *_):
    seen.append(values.get("password") == "TEST_FAKE_PASSWORD" and values["verify_tls"] == "false")
with patch.object(tkinter, 'Tk', HiddenDialog):
    assert prompt(defaults(ROOT)[1], capture, False)
assert seen == [True] and (ROOT/'ADT.ini').read_bytes() == blob
print('Hidden settings dialog, masked password, verification toggle and Tk', tkinter.TkVersion, 'PASS')
app=Application()
app.init()
end=time.monotonic()+45
while app.status()['busy'] and time.monotonic()<end:
    time.sleep(.03)
status=app.status()
assert not status["busy"] and not status["error"],status["error"]
assert len(status['first']['records'])==56
report=app.query('/api/overview',{})
family=sys.argv[2]
ecc=family=='ecc'
assert report['info']['system']['family']==family
assert report['info']['system']['components']==json.loads(sys.argv[3])
assert not report['stages'][0]['dictionary'] and report['stages'][0]['skipped']==int(ecc)
assert report['stages'][0]['adapted']==int(ecc)
if ecc:
    assert status['first']['records']['T001']['state']=='adapted'
    assert status['first']['records']['/SCWM/T300']['state']=='skipped'
assert report['configEncrypted'] is True and report['verifyTls'] is False
assert [s["ready"] for s in report["stages"]]==[55 if ecc else 56,0,0]
assert [s["tables"] for s in report["stages"]]==[56,361 if ecc else 359,39]
assert [s["key"] for s in report["stages"]]==['core','modules','custom']
assert len(report['tables'])==(456 if ecc else 454)
for table, text in [('CSKS','CSKT'),('CEPC','CEPCT')]:
    row,=app.query('/api/details',dict(table=table,id=report['info']['id']))['rows']
    assert (row['KTEXT'],row['LTEXT'])==(text+'-name',text+'-description')
activity,=app.query('/api/details',dict(table='CSLA',id=report['info']['id']))['rows']
assert [activity[f] for f in ('KTEXT','LTEXT','MSEHL','DDTEXT')]==['組裝工時','人工組裝作業','小時','手動輸入、手動分攤']
assert not app.query('/api/search',dict(q='TVCPA',id=report['info']['id']))
assert 'T005' in app.query('/api/search',dict(stage='modules',q='T005',id=report['info']['id']))
assert app.acknowledge(dict(ticket=status['first']['ticket']))['saved']
def fail(*a,**k): raise AssertionError('No second fetch expected')
assert configure(ROOT,LOCAL,show=fail)
second=Application(fetch=fail)
second.init()
assert not second.status()['busy'] and 'first' not in second.status()
from snapshot import refresh
module_snap=refresh(settings(),local=LOCAL,stage="modules")
summary=module_snap["stages"]["modules"]
assert not summary["errors"] and not summary["dictionary"]
assert summary["rows"]==2 and len(summary["skipped"])==(6 if ecc else 0)
for table in (("T881","T882G") if ecc else ("FINSC_LEDGER","FINSC_LD_CMP")):
    assert module_snap["data"][table]["rows"][0]["RLDNR"]=="1"
with ADT(settings()) as adt:
    assert adt.read_source(dict(kind='class',name='ZCL_SAMPLE'))=='* 合成測試'
from contextlib import nullcontext
class LocalPackages:
    def read(self, spec):
        return [{k:r.get(k, '') for k in spec.fields} for r in samples.get(spec.table, [])],False
samples, key=json.load(sys.stdin)
with patch.object(ADT,'__init__',side_effect=fail):
    snap=refresh(settings(),local=LOCAL,factory=lambda cfg:nullcontext(LocalPackages()),stage='custom')
    args=dict(table='TDEVC',field='DEVCLASS',id=snap['id'],pos=0)
    offline=Application(fetch=fail)
    tree=offline.query('/api/package',args)
    assert tree['name']==key and tree['count']==132 and len(tree['children'])==1
    assert tree['groups'][0]['folders'][0]['label']=='資料庫表格'
    assert len(tree['groups'][0]['folders'][0]['items'])==5
    masked=offline.query('/api/package',dict(args,mask=True))
    assert masked['masked'] and key not in json.dumps(masked)
print('PASS',VERSION,BUILD[:10],family,'DPAPI, core, offline restart, native ledgers, source and 132 package objects')
print('runtime',sys.version.split()[0],ssl.OPENSSL_VERSION,sqlite3.sqlite_version)
"""


editor_probe = r"""
# 在解壓出的獨立測試目錄以相同 Python、相同參數執行入口，只以隱藏 Tk 代替人工點選。
import runpy, sys, tkinter, socket
from tkinter import ttk
from unittest.mock import patch
from pathlib import Path
from localization import UI_LANGUAGES, SAP_LANGUAGES, translate
from connection import ROOT
assert Path.cwd() == ROOT
sys.argv.pop(0)
assert sys.argv[1]=='--edit' and sys.argv[2] in UI_LANGUAGES
lang=sys.argv[2]
class HiddenGuide(tkinter.Toplevel):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.withdraw()

class HiddenEditor(tkinter.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()
    def mainloop(self):
        box, = self.winfo_children()
        assert 'sap_guide' not in box.children
        interface, logon = [w for w in box.winfo_children() if isinstance(w,ttk.Combobox)]
        assert interface.current() == UI_LANGUAGES.index(lang)
        assert logon.instate(['readonly'])
        before = (ROOT/'ADT.ini').read_bytes()
        button = box.children['view_guide']
        assert button['text']==translate('查看操作圖',lang)
        button.invoke()
        viewer = self.children['sap_images']
        pages, = [w for w in viewer.winfo_children() if isinstance(w,ttk.Notebook)]
        assert len(pages.tabs())==3
        for i in range(3):
            pages.select(i)
            body=pages.nametowidget(pages.select())
            assert any(isinstance(w,tkinter.Label) and w['image'] for w in body.winfo_children())
        viewer.destroy()
        assert before==(ROOT/'ADT.ini').read_bytes()
        bar, = [w for w in box.winfo_children() if isinstance(w,tkinter.Frame)]
        save, = [w for w in bar.winfo_children() if isinstance(w,tkinter.Button)]
        assert save['text']==translate('儲存並套用',lang)
        if lang=='en':
            self.destroy()
        else:
            logon.current(UI_LANGUAGES.index(lang))
            save.invoke()
with patch.object(tkinter,'Tk',HiddenEditor), patch.object(tkinter,'Toplevel',HiddenGuide), patch.object(socket,'create_connection',side_effect=AssertionError('No SAP connection')):
    runpy.run_path(sys.argv[0],run_name='__main__')
"""


def verify(path, family):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == path.with_suffix('.zip.sha256').read_text(encoding='utf8').split()[0]
    with fixture() as folder:
        tmp = folder / '新機'
        with zipfile.ZipFile(path) as archive:
            assert archive.testzip() is None
            bats = [p for p in archive.namelist() if p.lower().endswith(('.bat','.cmd'))]
            assert len(bats)==1 and bats[0].endswith('/Blueprint Query.bat')
            assert not any(p.endswith(('/check_tls.py','/portable_pack.py','/ADT.ini','/build_release.py')) for p in archive.namelist())
            assert all(p.startswith('Blueprint Query 1.8.0/') for p in archive.namelist())
            private = {'local', 'adt.ini', 'trust.json', 'migration_pin.json', '.work', 'tests', 'backup', '簡報'}
            assert not any(private.intersection(p.lower().split('/')) for p in archive.namelist())
            for name in ('localization.py','web/index.html','web/words.js','web/i18n.js','web/i18n.css','web/app.js',
                         'sap_profile.py','package_tree.py','package_texts.py','web/packages.js','web/packages.css',
                         'connection.py','config_store.py','blueprint_query.py','first_run.py','ADT.example.ini',
                         *GUIDE_IMAGES):
                assert archive.read('Blueprint Query 1.8.0/'+name)==(ROOT/name).read_bytes()
            assert {p.split('/',1)[1] for p in archive.namelist() if p.startswith('Blueprint Query 1.8.0/docs/')
                    and p.endswith('.png')} == set(GUIDE_IMAGES)
            archive.extractall(tmp)
        root = (tmp / bats[0]).parent
        assert not (root/'ADT.ini').exists()
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith(('BLUEPRINT','PYTHON','SAP_'))}
        env['PATH'] = os.path.join(os.environ['SYSTEMROOT'],'System32')
        for key in ('TCL_LIBRARY', 'TK_LIBRARY', 'TCLLIBPATH'):
            env.pop(key, None)
        if (root/'runtime/tcl/tcl8.6/init.tcl').exists():
            env['TCL_LIBRARY'] = str(root/'runtime/tcl/tcl8.6')
            env['TK_LIBRARY'] = str(root/'runtime/tcl/tk8.6')
        ctx,pin = generate_cert(folder)
        with patch.object(Discovery,'do_GET',get), patch.object(Discovery,'do_POST',post,create=True), patch.object(Discovery,'protocol_version','HTTP/1.1'), loopback(ctx) as srv:
            system = {"family": family}
            ecc = family == "ecc"
            srv.family, srv.dictionary, srv.queries = family, dictionary(), set()
            srv.ledgers = {"T881", "T882G"} if ecc else {"FINSC_LEDGER", "FINSC_LD_CMP"}
            module_specs = for_system("modules", system)
            srv.modules = {s.table for s in module_specs}
            if ecc:
                srv.dictionary["T001"].remove("XPROD")
                del srv.dictionary["/SCWM/T300"]
            r = subprocess.run([str(root/'runtime/python.exe'),'-B','-I','-S','-X','utf8','-c',code,srv.url,
                                family,json.dumps(profiles[family])],
                               cwd=root,env=env,input=json.dumps([DATA, ROOT_PACKAGE]),
                               capture_output=True,encoding='utf8',timeout=125)
            if r.returncode:
                raise RuntimeError(r.stderr[-650:])
            # 核心與模組各一次 discovery、CVERS 和分批 DD03L。重新開啟不再探測。
            probes = sum(2 * (1 + len(list(groups(sources(specs, system)))))
                         for specs in (STAGES["core"], module_specs))
            core_requests = 1 + 2 * (len(core_names) - int(ecc) + 6)
            module_requests = 1 + len(srv.modules) - (6 if ecc else 0) + len(srv.ledgers)
            expected = probes + core_requests + module_requests + 2
            assert len(srv.calls)==expected and all(v for _,v in srv.calls), (len(srv.calls), expected)
            assert srv.ledgers <= srv.queries
            assert not (srv.queries & (FINSC_TABLES | {"/SCWM/T300"} if ecc else {"T881", "T882G"}))
            assert srv.calls[-2:]==[('/sap/bc/adt/discovery',True),('source',True)]
            print(path.name,r.stdout.strip())
        before_config = (root/'ADT.ini').read_bytes()
        offline = subprocess.run('cmd.exe /d /c call "Blueprint Query.bat" --protect-config', executable=os.environ['COMSPEC'],
                                 cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=20)
        assert offline.returncode==0 and '解密驗證通過'.encode() in offline.stdout
        assert b'TEST_FAKE_PASSWORD' not in offline.stdout+offline.stderr
        assert (root/'ADT.ini').read_bytes() == before_config
        result=subprocess.run('cmd.exe /d /c call "Blueprint Query.bat" --check', executable=os.environ['COMSPEC'],
                              cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=20)
        assert result.returncode==0 and b'1.8.0' in result.stdout, (result.returncode, result.stdout[-350:],result.stderr[-350:])
        assert '已使用 Windows 帳號加密'.encode() in result.stdout
        assert ('SAP ECC 6.0 EHP8' if ecc else 'SAP S/4HANA').encode() in result.stdout
        assert (root/'ADT.ini').read_bytes() == before_config
        for lang, expected in (('en',2),('ja',0),('zh-Hans',0),('zh-Hant',0)):
            args=[str(root/'runtime/python.exe'),'-I','-S','-B','-X','utf8','-c',editor_probe,
                  str(root/'first_run.py'),'--edit',lang]
            probe=subprocess.run(args,cwd=root,env=env,stdin=subprocess.DEVNULL,capture_output=True,
                                 creationflags=subprocess.CREATE_NO_WINDOW,timeout=20)
            assert probe.returncode==expected, (lang,probe.returncode,probe.stderr[-350:])
            assert b'TEST_FAKE_PASSWORD' not in probe.stdout+probe.stderr
            if expected==2:
                assert (root/'ADT.ini').read_bytes()==before_config
            else:
                assert (root/'local/ui-language.txt').read_text('ascii')==lang
                assert b'TEST_FAKE_PASSWORD' not in (root/'ADT.ini').read_bytes()
        print('Offline editor: cancel, four display languages and encrypted save PASS')
        print('BAT --protect-config, --check and single launcher verified')


if __name__ == '__main__':
    release = ROOT / '發行'
    before = set(release.iterdir())
    retired = subprocess.run([sys.executable, '-B', '-I', '-S', '-X', 'utf8',
                              str(ROOT/'portable_pack.py'), '--same-host'],
                             cwd=ROOT, capture_output=True, encoding='utf8', timeout=30)
    assert retired.returncode != 0 and '只提供通用可攜版' in retired.stderr
    assert set(release.iterdir()) == before
    for family in profiles:
        verify(max(release.glob('Blueprint_Query_1.8.0_Win64_2*.zip')), family)

