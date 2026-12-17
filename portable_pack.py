"""Blueprint Query 可攜發行工具，僅複製核准的程式及 CPython 標準環境。"""
import configparser
import hashlib
import re
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from catalog import BY_TABLE, MODULES, SPECS, ECC_LEDGERS, FINSC_TABLES, ALL_SPECS
from localization import words
from first_run import GUIDE_IMAGES, GUIDE_LABELS
from stages import PROFILES, STAGE_OF, STAGES
from guide import LEVELS
from guide_data import DOCUMENTS, TOPICS
from blueprint_query import STATIC, VERSION

APP = ('Blueprint Query.bat', 'ADT.example.ini', 'blueprint_query.py',
       'blueprint_map.py', 'catalog.py', 'parameters.py', 'query.py', 'relations.py',
       'package_tree.py', 'package_texts.py', 'sap_profile.py',
       'connection.py', 'config_store.py', 'first_run.py', 'storage.py', 'snapshot.py', 'source_targets.py', 'stages.py',
       'guide.py', 'guide_data.py', 'repair_tls.py', 'localization.py')
WEB = tuple('web/' + n for n in ('app.js','index.html','map.js','map.css','links.js','style.css','mark.svg',
                                 'groups.js','groups.css','source.js','source.css','packages.js','packages.css',
                                 'i18n.css','i18n.js','words.js'))
DOC = ('README.md', 'LICENSE', '查詢範圍.md', '手冊參數對照.md', '驗證紀錄.md',
       'docs/en/README.en.md', 'docs/ja/README.ja.md',
       'docs/assets/plants-zh-Hant.gif', 'docs/assets/plants-en.gif', 'docs/assets/plants-ja.gif',
       *GUIDE_IMAGES)

BASE = Path(sys.base_prefix).resolve()
TAG = f"python{sys.version_info.major}{sys.version_info.minor}"
START = r"""@echo off
setlocal
chcp 65001 >nul
echo Blueprint Query 1.8.0 - Windows x64
pushd "%~dp0" || exit /b 1
set "TCL_LIBRARY="
set "TK_LIBRARY="
set "TCLLIBPATH="
if exist "runtime\tcl\tcl8.6\init.tcl" set "TCL_LIBRARY=%CD%\runtime\tcl\tcl8.6"
if exist "runtime\tcl\tk8.6\tk.tcl" set "TK_LIBRARY=%CD%\runtime\tcl\tk8.6"
"runtime\python.exe" -I -S -B -X utf8 "blueprint_query.py" --launcher %*
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
"""
HELP = """Blueprint Query 1.8.0 可攜版　Windows x64
Created by Anderson
1. 將 ZIP 全部解壓到新的可寫入目錄。每個客戶使用獨立的資料夾，避免混用連線、憑證和快照。
2. 關閉舊網頁和舊啟動視窗。雙擊唯一的 Blueprint Query.bat，確認連線設定視窗顯示 1.8.0。
   首次連線前，請在 SAP GUI 核對以下兩項。點擊圖片即可放大，小螢幕請按「查看操作圖」。
   SMICM → Goto → Services（Shift+F1），查看 HTTPS 列的 Service Name/Port。44300 只是範例。
   SICF → 虛擬主機 DEFAULT_HOST → F8，確認 default_host → sap → bc → adt 及上層節點已啟用。
   網址只填 https://主機:連接埠。使用代理伺服器、服務未啟用或無權查看時，請洽 SAP Basis。
3. 新連線預設使用 HTTPS，但不驗證 SAP 主機身分，不會要求核對指紋。請確認網址與網路可信任。
   若連線遭攔截，帳密及資料可能送往冒充的主機。需要驗證時，請勾選「驗證 SAP 伺服器憑證」。
4. 填好登入資訊，按「儲存並開啟」。Windows 會用目前的使用者身分加密整份 ADT.ini。
   不要用記事本修改密文，也不要把 ADT.ini 帶到新機。更換 Windows 帳號請在新目錄重新設定。
   使用舊版 ADT.ini 且未指定 verify_tls 時，保留原驗證行為。
   介面預設繁體中文。右上角可切換繁體中文、English、日本語、简体中文。
   SAP 登入語言另外選擇 ZF（繁體中文，預設）、EN、JA 或 ZH，不受介面切換影響。
5. 請使用 BAT 自動開啟的頁面，核對左上角版本。首次只處理 56 張核心表，後續直接查詢快照。
   初次和每次更新會讀取 CVERS，辨識 SAP ECC 6.0 或 S/4HANA，並依 DD03L 核對可用欄位。
   在「藍圖總覽」查看 SAP 版本。若顯示未判定或固定欄位，請確認 ADT 查詢服務與讀取權限。
   產品或元件版本變更後請先更新核心設定，再依需要擷取其餘各組。舊版快照可繼續離線查詢。
   手動更新前會提示確認。擷取「客製與增強」後，從「客製程式與增強 → 客製開發套件」點代碼展開結構。
   若需查看程式碼，選「查看程式碼」，按「確定觀看」後即時讀取。
6. 進入系統後，點左下「連線設定 → 修改登入與擷取設定」。首擷取失敗時可直接點同名按鈕。
   選「連線設定 → 查看操作圖」或按 Windows 編輯視窗的「查看操作圖」，可重看 SMICM 和 SICF。
   圖片在本機開啟。按 Esc 關閉即可繼續填寫，不會送出帳密或儲存變更。
   在 Windows 視窗選「擷取選項」可調整每表上限、基準日和逾時秒數。按「儲存並套用」。
   新範圍如無快照，請核對估算並確認更新。也可關閉服務後用「Blueprint Query.bat --setup」。
首次不需要安裝 Python 或 pip。請保留 runtime 目錄。按 Ctrl+C 可結束服務。
打包不帶 ADT.ini、local、憑證、客戶快照、專案物件名稱索引或第三方 site-packages。
"""

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def checked(base, name):
    p = base / name
    require(p.is_file() and p.resolve() == p, f"缺檔或不允許的連結 {name}")
    return p

def runtime():
    import ssl, sqlite3, tkinter, sysconfig
    require(sysconfig.get_platform() == "win-amd64" and sys.version_info >= (3,10),
            "請使用 Windows x64 的 CPython 3.10 以上版本。")
    require(tkinter.TkVersion in (8.6, 9.0), "需要含 Tcl/Tk 8.6 或 9.0 的 Windows Python。")
    # 官方 Windows Tcl/Tk 9 將腳本包在 DLL 的 zipfs，無須帶入外部 Tcl 目錄。
    if tkinter.TkVersion == 9.0:
        require(tkinter.Tcl().eval("info library").startswith("//zipfs:/"),
                "Tcl/Tk 9 需要使用內嵌函式庫的 Windows 發行版。")
    files = ["python.exe", "python3.dll", TAG+".dll", "LICENSE.txt", "vcruntime140.dll"]
    if (BASE/"vcruntime140_1.dll").is_file():
        files.append("vcruntime140_1.dll")
    for name in files:
        yield checked(BASE,name)
    for p in sorted((BASE/"DLLs").iterdir()):
        if ((p.suffix == ".pyd" and p.stem in sys.stdlib_module_names and not p.stem.startswith("_test"))
             or re.fullmatch(r"(libcrypto-[\w.-]+|libssl-[\w.-]+|libffi-\d+|sqlite3|tk86t|tcl86t|tcl90|tcl9tk90|libtommath|zlib1)\.dll",p.name)):
            yield checked(BASE,p.relative_to(BASE))
    for name in sorted(sys.stdlib_module_names):
        lib = BASE/"Lib"/name
        if lib.with_suffix(".py").is_file():
            yield checked(BASE,lib.with_suffix(".py").relative_to(BASE))
        elif lib.is_dir() and name not in {"ensurepip","idlelib","turtledemo","venv"}:
            for p in sorted(lib.rglob("*.py")):
                if not {"test","tests","__pycache__"}.intersection(p.parts):
                    yield checked(BASE,p.relative_to(BASE))
    if tkinter.TkVersion == 9.0:
        return
    for directory in ("tcl8","tcl8.6","tk8.6"):
        for p in sorted((BASE/"tcl"/directory).rglob("*")):
            if p.is_file() and "demos" not in p.parts and p.suffix.lower() in {
                    ".tcl",".tm",".enc",".msg",".gif",".png",".xbm",".txt",".ico",".cur",".xpm",".ppm",".xbm",".bmp",".tclsrc"}:
                yield checked(BASE,p.relative_to(BASE))
            elif p.is_file() and p.name in ("tclIndex","license.terms"):
                yield checked(BASE,p.relative_to(BASE))

def retry_sharing(action, *args, **kwargs):
    """Windows 其他程序讀取新檔時，等待分享鎖釋放。其他錯誤直接回報。"""
    until = time.monotonic() + 15
    while True:
        try:
            return action(*args, **kwargs)
        except PermissionError as exc:
            if getattr(exc, "winerror", None) != 32 or time.monotonic() >= until:
                raise
            time.sleep(0.25)


def clean(s):
    return str(s).replace('|',r'\|').replace('\n',' ')


def write(name, lines):
    lines[1:1] = ['', 'Blueprint Query｜Created by Anderson']
    text='\n'.join(lines).rstrip()+'\n'
    (ROOT/name).write_text(text,encoding='utf-8')


def docs():
    total=len(SPECS)
    lines=[f'# Blueprint Query {VERSION} 查詢範圍','',
           f'基礎清單共 {total} 張主表，另有 {len(ECC_LEDGERS)} 張 ECC 分類帳來源。文字表另列於對應主表。實際適用範圍取決於產品、字典欄位、授權及更新狀態。',
           '', '首次及每次更新以 CVERS 判定 ECC 或 S/4HANA，按組從 DD03L 核對有效欄位。ECC 略過 '
           + '、'.join(sorted(FINSC_TABLES)) + '，分類帳請查看文末的 ECC 專屬來源。',
           '', '## 分組與模組', '',
           '| 模組 | '+' | '.join(p[0] for p in PROFILES.values())+' | 合計 |',
           '|---|'+'---:|'*(len(PROFILES)+1)]
    for m,title in MODULES.items():
        cells=[sum(s.module==m for s in items) for items in STAGES.values()]
        lines.append(f'| {m} {title} | '+' | '.join(map(str,cells))+f' | {sum(cells)} |')
    lines.extend(['| 合計 | '+' | '.join(str(len(items)) for items in STAGES.values())+f' | {total} |','',
              '## 判讀方式','',
              '灰色或空白資料應先核對更新狀態。每表只投影下方列出的欄位。識別鍵用於續讀、定位及兩次快照比對。擷取時另依表結構核對用戶端，未顯示的 Client 欄位仍會用於驗證。','',
              '作業類型名稱、作業單位與類別優先使用繁體中文，其餘文字欄位依登入語言擷取。有效日以設定檔的 key_date 或擷取日為準。條件中 {lang} 指 SAP 內部語言碼。涉及 EWM 的儲存地點對照會限定登入 Client 的邏輯系統。','',
              '客製與增強快照收錄目錄、分類、說明和關聯。按「查看程式碼」並確認後，才從 SAP ADT 即時讀取所選物件的啟用版本。','',
              'TDEVC 的 CTEXT 由 TDEVCT 補讀。TADIR 的 TABCLASS 來自 DD02L，OBJ_TEXT 依物件類型由支援的文字表補讀。說明以 Y、Z 名稱為主，採登入語言並以英文備援。上述補充欄位不直接從主表查詢。','',
              '請參閱 [手冊參數對照](手冊參數對照.md) 或用入口搜尋表名、中文主題或交易碼。'])
    for m,title in MODULES.items():
        subset=[s for s in SPECS if s.module==m]
        lines.extend(['',f'## {m} {title}（{len(subset)} 張）',''])
        for st,(name,*_) in PROFILES.items():
            selected=[s for s in subset if STAGE_OF[s.table]==st]
            if not selected:
                continue
            lines.extend([f'### {m} {name}（{len(selected)} 張）',''])
            for s in selected:
                flags=[('跨用戶端' if s.info()['globalTable'] else '登入用戶端')]
                if s.text:flags.append('文字表 '+s.text)
                if s.info()['dated']:flags.append('依基準日')
                if s.predicate:flags.append('擷取條件 `'+s.predicate+'`')
                if s.table=='/SCWM/TMAPSTLOC':flags.append('登入用戶端的邏輯系統')
                columns='、'.join(f'`{k}` {v}' for k,v in s.fields.items())
                lines.extend([f'#### {s.table}　{s.title}', '',s.note,'',
                      '- 識別鍵　`'+' + '.join(s.keys)+'`','- 適用範圍　'+'，'.join(flags),
                      '- 顯示欄位　'+columns,''])
    lines.extend(['## ECC 專屬模組參數', ''])
    for s in ECC_LEDGERS:
        lines.extend([f'### {s.table}　{s.title}', '', s.note, '',
                      '- 識別鍵　`' + ' + '.join(s.keys) + '`',
                      '- 顯示欄位　' + '、'.join(f'`{k}` {v}' for k,v in s.fields.items()), ''])
    write('查詢範圍.md',lines)

    counts=Counter(e[2] for e in TOPICS)
    lines=[f'# Blueprint Query {VERSION} 手冊參數對照','',
           f'{len(DOCUMENTS)} 份來源共 {len(TOPICS)} 個主題。'+'、'.join(f'{title} {counts[k]} 項' for k,title in LEVELS.items())+'。',
           '', '## 使用方式', '',
           '進入「手冊對照」搜尋交易碼或中文主題。點表名可查看已擷取的本機資料。來源編號沿用整理時的項次，並非頁碼。跨文件相似主題會分別列出。','',
           '- 直接對應可查主要設定表，仍須確認相關值、有效日期和業務流程。',
           '- 部分核對提供可定位的設定或物件，其餘欄位、程式邏輯及啟用狀態須由顧問查驗。',
           '- 操作說明供訪談與人工確認。程式不執行交易碼或手冊中的變更步驟。',
           '', '本表不含原始附件、專案技術名稱、參數值或客戶識別。查詢欄位詳見 [查詢範圍](查詢範圍.md)。','','## 來源分布','',
           '| 參考文件 | 直接對應 | 部分核對 | 操作說明 | 總計 |','|---|---:|---:|---:|---:|']
    for doc,title in DOCUMENTS.items():
        count=Counter(e[2] for e in TOPICS if e[0]==doc)
        lines.append('| '+title+' | '+' | '.join(str(count[k]) for k in LEVELS)+f' | {sum(count.values())} |')
    for doc,title in DOCUMENTS.items():
        lines.extend(['','## '+title,'','| 項次 | 主題 | 交易碼 | 對照程度 | 主表 | 擷取組別 |','|---:|---|---|---|---|---|'])
        for source,n,level,label,tables,codes,names in TOPICS:
            if source!=doc:
                continue
            require(not names and all(t in BY_TABLE for t in tables), "手冊對照有未核准名稱或資料表。")
            groups={STAGE_OF[t] for t in tables}
            gs='、'.join(PROFILES[k][0] for k in STAGES if k in groups)
            row=(n,label,'、'.join(codes) or '—',LEVELS[level],'、'.join(tables) or '—',gs or '人工核對')
            lines.append('| '+' | '.join(map(clean,row))+' |')
    write('手冊參數對照.md',lines)


def build():
    print("正在打包 Blueprint Query",VERSION,"與 Windows x64 Python",sys.version.split()[0],flush=True)
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(ROOT/"ADT.example.ini", encoding="utf-8-sig")
    require(all(not cfg["SAP"][k].strip() for k in ("base_url","user","password","client","ca_file","expired_cert_sha256")),
            "ADT.example.ini 請保持空白登入範本。")
    require(cfg["SAP"].getboolean("verify_tls", fallback=None) is False, "請檢查新連線的憑證預設設定。")
    require(not any(e[-1] for e in TOPICS),"共用索引含專案名稱，已停止。")
    require(set(WEB) == {"web/"+f for f,_ in STATIC.values()}, "網頁清單與入口程式不一致。")
    require(cfg["SAP"].get("language") == "ZF", "SAP 預設登入語言應為繁體中文 ZF。")
    labels = words()
    required = {text for spec in ALL_SPECS for text in (spec.title, spec.note, *spec.fields.values())}
    required.update(item[3] for item in TOPICS)
    required.update(("介面語言", "登入語言", "修改登入與擷取設定", "儲存並套用"))
    required.update(GUIDE_LABELS)
    require(all(text in labels for text in required if re.search("[一-龥]", text)) and
            all(len(row) == 3 and all(row) for row in labels.values()),
            "語系檔不完整，請先執行 translations/build.py。")
    require(len(BY_TABLE) == 454 and len(TOPICS) == 562 and len(FINSC_TABLES) == 6 and
            {s.table for s in ECC_LEDGERS} == {"T881", "T882G"} and
            all(s.table not in BY_TABLE for s in ECC_LEDGERS),
            "請核對 ECC、S/4HANA 查詢範圍和手冊索引。")
    require(cfg["Query"].getint("max_rows") == 0 and not cfg["Query"].getboolean("deidentify"),
            "請核對每表上限及快照保存模式。")
    out = ROOT/"發行"
    out.mkdir(exist_ok=True)
    dest = out / f"Blueprint_Query_{VERSION}_Win64_{datetime.now():%Y%m%d_%H%M%S_%f}.zip"
    temp = dest.with_suffix(".part")
    prefix = f"Blueprint Query {VERSION}/"
    try:
        with zipfile.ZipFile(temp,"x",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            # 只放入口及其相依程式，打包工具及其他啟動腳本留在開發端。
            for name in APP + WEB + DOC:
                p = checked(ROOT,name)
                if name=="Blueprint Query.bat":
                    z.writestr(prefix+name,START.replace("\n","\r\n").encode("ascii"))
                else:
                    if p.suffix == ".py":
                        compile(p.read_bytes(), name, "exec")
                    z.write(p,prefix+name)
            z.writestr(prefix+"移機必讀.txt",(HELP+f"\nPython {sys.version.split()[0]} x64\n").encode("utf-8-sig"))
            for p in runtime():
                z.write(p,prefix+"runtime/"+p.relative_to(BASE).as_posix())
            z.writestr(prefix+"runtime/"+TAG+"._pth",b"Lib\r\nDLLs\r\n.\r\n..\r\n")
        print("正在驗證壓縮內容…",flush=True)
        with zipfile.ZipFile(temp) as z:
            members=set(z.namelist())
            require({m for m in members if m.lower().endswith((".bat", ".cmd"))}
                    == {prefix+"Blueprint Query.bat"}, "只允許一個啟動檔")
            require(prefix+"repair_tls.py" in members and prefix+"check_tls.py" not in members,
                    "請確認憑證處理程式")
            require(all(z.read(prefix+name).startswith(b"\x89PNG\r\n\x1a\n") for name in GUIDE_IMAGES),
                    "請確認首次連線操作圖完整。")
            require(len(members)==len(z.infolist()) and z.testzip() is None,"壓縮檔完整性檢查失敗")
            import tkinter
            tcl_files = (["DLLs/tcl90.dll", "DLLs/tcl9tk90.dll", "DLLs/libtommath.dll"]
                         if tkinter.TkVersion == 9.0 else
                         ["DLLs/tcl86t.dll", "DLLs/tk86t.dll", "tcl/tcl8.6/init.tcl", "tcl/tk8.6/tk.tcl"])
            for name in ["python.exe",TAG+".dll","Lib/encodings/__init__.py","DLLs/_tkinter.pyd",
                         "DLLs/_sqlite3.pyd","DLLs/_ssl.pyd","DLLs/_ctypes.pyd","Lib/ctypes/__init__.py",*tcl_files]:
                require(prefix+"runtime/"+name in members, "缺少 "+name)
            excluded = {"local", "adt.ini", "trust.json", "migration_pin.json", "site-packages", "__pycache__", "backup"}
            require(not any(excluded.intersection(n.lower().split("/")) for n in members),
                    "包含非發行檔案")
        digest=hashlib.sha256(temp.read_bytes()).hexdigest()
        retry_sharing(temp.rename, dest)
        dest.with_suffix(".zip.sha256").write_text(f"{digest}  {dest.name}\n",encoding="utf8")
        print("完成", dest, "\n請將 ZIP 複製至新機，完整解壓後雙擊 Blueprint Query.bat。")
    finally:
        try:
            retry_sharing(temp.unlink, missing_ok=True)
        except PermissionError:
            print("暫存檔仍被占用，請稍後清理", temp.name)

if __name__=="__main__":
    if sys.argv[1:] == ["--docs"]:
        docs()
        raise SystemExit(0)
    if len(sys.argv) != 1:
        raise SystemExit("只提供通用可攜版。請直接執行「建立可攜移機包.bat」，不需要指定參數。")
    build()

