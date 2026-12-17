"""Blueprint Query 1.8.0 • SAP 企業藍圖本機查詢入口。"""
from __future__ import annotations

import argparse
import config_store
import hashlib
import hmac
import http.client
import json
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from catalog import BY_TABLE, SPECS
from stages import PROFILES, STAGES, STAGE_OF
from connection import ADT, Failure, LOCAL, ROOT, settings, digest, local_path
from source_targets import SOURCE_TABLES, targets
from first_run import GUIDE_IMAGES, configure, marker
from localization import UI_LANGUAGES, preferred_ui, translate
from guide import reference
from query import View
from package_tree import package_tree
from snapshot import aliases, encode, load, masked_view, refresh, source_path, write_atomic
from storage import DiskRows

HOST = "127.0.0.1"
PORT = 8876
VERSION = "1.8.0"
# 只提供和桌面設定視窗共用的三張操作圖，不公開 docs 資料夾。
GUIDE_ROUTES = {"/connection-guide/" + name.rsplit("/", 1)[-1]: ROOT / name for name in GUIDE_IMAGES}
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/words.js": ("words.js", "text/javascript"), "/i18n.js": ("i18n.js", "text/javascript"),
          "/i18n.css": ("i18n.css", "text/css"),
          "/links.js": ("links.js", "text/javascript"), "/map.js": ("map.js", "text/javascript"),
          "/map.css": ("map.css", "text/css"),
          "/source.js": ("source.js", "text/javascript"), "/source.css": ("source.css", "text/css"),
          "/packages.js": ("packages.js", "text/javascript"), "/packages.css": ("packages.css", "text/css"),
          "/groups.js": ("groups.js", "text/javascript"), "/groups.css": ("groups.css", "text/css"),
          "/style.css": ("style.css", "text/css"), "/mark.svg": ("mark.svg", "image/svg+xml")}


def build_digest(root):
    """只核對入口程式及網頁資源，不包含設定檔、帳密、憑證或快照。"""
    sources = ("blueprint_query.py", "blueprint_map.py", "catalog.py", "connection.py", "config_store.py",
               "first_run.py", "repair_tls.py", "guide.py", "guide_data.py", "parameters.py", "query.py",
               "package_texts.py", "package_tree.py", "relations.py", "snapshot.py", "source_targets.py",
               "stages.py", "storage.py", "sap_profile.py", "localization.py")
    files = (*sources, *("web/" + name for name, _ in STATIC.values()))
    build = hashlib.sha256()
    for name in files:
        build.update(name.encode("utf-8"))
        build.update(hashlib.sha256((root / name).read_bytes()).digest())
    return build.hexdigest()


# 在程式載入時固定，避免原地解壓更新後，舊服務以新檔案計算自己的版本。
BUILD = build_digest(ROOT)


class ConsoleProgress:
    def __init__(self, stage):
        self.total = len(STAGES[stage])

    def identify(self, system, total):
        self.total = total
        print(system.get("label", "未記錄 SAP 版本"), flush=True)

    def __call__(self, n, label):
        print(f"{n}/{self.total} {label}", flush=True)


class RefreshProgress:
    def __init__(self, app):
        self.app = app

    def __call__(self, n, label):
        self.app.update(done=n, step=label)

    def identify(self, system, total):
        self.app.update(system=system, total=total)

    def record(self, table, count, total, status, error=""):
        with self.app.state_lock:
            if self.app.first is None:
                return
            records = self.app.first["records"]
            old = records.get(table, {})
            if not old:
                self.app.table_start = time.monotonic()
            records[table] = dict(count=old.get("count", 0) if count is None else count,
                                  total=total, state=status, error=error)


class Application:
    def __init__(self, root=ROOT, local=LOCAL, fetch=refresh):
        self.root, self.local, self.fetch = root, local, fetch
        self.token = secrets.token_hex(24)
        self.views = {}
        self.version = None
        self.view_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.readers = 0
        self.pending_first = False
        self.revision = secrets.token_hex(12)
        self.editor = dict(state="idle", ticket="")
        self.first = self.first_path = None
        self.initial_profile = None
        self.started = self.table_start = time.monotonic()
        self.state = dict(busy=False, done=0, total=len(STAGES["core"]), step="",
                          stage="core", error="", run="")

    def status(self):
        with self.state_lock:
            status = self.state.copy()
            status.update(revision=self.revision, editor=self.editor.copy())
            if self.state["busy"]:
                status["elapsed"] = int(time.monotonic() - self.started)
                status["tableElapsed"] = int(time.monotonic() - self.table_start)
            if self.first is not None:
                status["first"] = {**self.first, "records": self.first["records"].copy()}
            return status

    def update(self, **kwargs):
        with self.state_lock:
            self.state.update(kwargs)

    def current(self, temporary=False):
        cfg = settings(self.root, local_only=True)
        path = source_path(cfg, self.local)
        with self.view_lock:
            version = (cfg.scope, cfg.mask, path, path.stat().st_mtime_ns if path.exists() else None)
            if version != self.version:
                self.views = {False: View(load(cfg, self.local))}
                self.version = version
            if temporary and not cfg.mask and self.views[False].snap:
                if True not in self.views:
                    self.views[True] = View(masked_view(cfg, self.views[False].snap, self.local))
                return cfg, self.views[True]
            return cfg, self.views[False]

    def acknowledge(self, args):
        with self.state_lock:
            if (self.first is None or args.get("ticket") != self.first["ticket"]
                    or self.state["busy"] or self.state["error"] or not self.first.get("id")):
                return {"saved": False}
            write_atomic(self.first_path, b"1")
            self.first = None
            return {"saved": True}

    def edit_settings(self, args):
        """只讓目前的本機桌面開啟固定表單。瀏覽器不能傳入連線資料或指定檔案。"""
        language = args.get("ui", "zh-Hant")
        if (args.get("confirmed") is not True or language not in UI_LANGUAGES
                or set(args) - {"confirmed", "ui", "revision", "id", "mask"}):
            raise Failure("請從「連線設定」開啟本機編輯視窗。")
        with self.state_lock:
            if args.get("revision") != self.revision:
                raise Failure("連線設定已變更，請重新整理頁面。")
            if self.state["busy"] or self.readers:
                raise Failure("正在讀取 SAP，請完成後再修改設定。")
            if self.editor["state"] == "open":
                return self.editor.copy()
            self.editor = dict(state="open", ticket=secrets.token_hex(8))
            ticket = self.editor.copy()
        threading.Thread(target=self._edit_worker, args=(language,), name="blueprint-settings",
                         daemon=True).start()
        return ticket

    def _show_editor(self, language):
        # 獨立 Tk 程序有自己的主執行緒。參數僅含 UI 語言，沒有連線資訊或密碼。
        if self.root.resolve() != ROOT.resolve() or language not in UI_LANGUAGES:
            raise Failure("無法開啟本機設定視窗。")
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(ROOT / "first_run.py"),
             "--edit", language], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False).returncode

    def _edit_worker(self, language):
        result = "failed"
        try:
            code = self._show_editor(language)
            if code == 2:
                result = "cancelled"
            elif code == 0:
                cfg = settings(self.root, local_only=True)
                profile = self.profile(cfg)
                reviewed = marker(self.root, self.local, cfg, "reviewed")
                exists = source_path(cfg, self.local).is_file()
                with self.view_lock:
                    self.views.clear()
                    self.version = None
                with self.state_lock:
                    self.initial_profile = profile
                    self.first_path = reviewed
                    self.first = None
                    self.pending_first = not exists
                    self.state.update(busy=False, done=0, total=len(STAGES["core"]), step="",
                                      stage="core", error="", system=None, run="")
                    self.revision = secrets.token_hex(12)
                    result = "saved"
        except (Failure, OSError, subprocess.SubprocessError, config_store.ConfigError):
            # 不將子程序錯誤、連線資料或本機路徑傳給網頁。
            result = "failed"
        finally:
            with self.state_lock:
                self.editor["state"] = result

    def start(self, stage="core", *, revision=None):
        if not isinstance(stage, str) or stage not in STAGES:
            raise Failure("請選擇有效的更新組別。")
        with self.state_lock:
            if revision is not None and revision != self.revision:
                raise Failure("連線設定已變更，請重新整理頁面。")
            if self.editor["state"] == "open":
                raise Failure("請先儲存或取消本機的連線設定。")
            if self.state["busy"]:
                return False
            if self.pending_first or self.first is not None:
                self.pending_first = False
                self.first = dict(mode="fetch", records={}, ticket=secrets.token_hex(8))
            self.started = self.table_start = time.monotonic()
            self.state.update(busy=True, done=0, step="讀取連線設定", stage=stage, system=None,
                              total=len(STAGES[stage]), error="", run=secrets.token_hex(6))
        threading.Thread(target=self._worker, name="blueprint-refresh", daemon=False).start()
        return True

    def _worker(self):
        error = ""
        try:
            cfg = settings(self.root)
            stage = self.state["stage"]
            snap = self.fetch(cfg, RefreshProgress(self), self.local, stage=stage)
            with self.state_lock:
                if snap:
                    self.state["system"] = snap.get("system")
                    self.state["done"] = self.state["total"] = snap["history"][0]["tables"]
                if self.first is not None and snap:
                    self.first_path = marker(self.root, self.local, cfg, "reviewed")
                    self.first["id"] = snap["id"]
                    self.first["time"] = snap["time"]
                    self.first["seconds"] = snap["history"][0].get("seconds")
                    self.first["records"] = self.report(snap, stage)
        except Failure as exc:
            error = str(exc)
        except (OSError, sqlite3.Error):
            error = "本機快照寫入失敗，請檢查磁碟空間和資料夾權限。"
        except Exception as exc:
            error = f"更新未完成 ({type(exc).__name__})，請重試或檢查設定。"
        finally:
            self.update(busy=False, step="", error=error)

    @staticmethod
    def report(snap, stage=None):
        records = {}
        for name, part in snap["data"].items():
            if not part["time"] or (stage and STAGE_OF[name] != stage):
                continue
            message = part["error"]
            if part.get("pending") and not message:
                message = part.get("text_issue") or "此版快照缺少欄位，請更新「" + PROFILES[STAGE_OF[name]][0] + "」。"
            limited = part["cut"] or part.get("pending")
            state = "failed" if part["error"] else ("limited" if limited else "done")
            if part.get("skipped"):
                state = "skipped"
            elif part.get("omitted"):
                state = "adapted" if state == "done" else state
                message = (message + " 版本未提供欄位 " + "、".join(part["omitted"])).strip()
            records[name] = dict(count=len(part["rows"]), total=part.get("total"), state=state, error=message)
        return records

    def init(self):
        try:
            cfg, view = self.current()
            self.initial_profile = self.profile(cfg)
            self.first_path = marker(self.root, self.local, cfg, "reviewed")
            if not view.snap or not self.first_path.exists():
                self.first = dict(mode="cache" if view.snap else "fetch", records={},
                                  ticket=secrets.token_hex(8))
                if view.snap:
                    self.first.update(records=self.report(view.snap), id=view.snap["id"],
                                      time=view.snap["time"])
            if not view.snap:
                self.start()
        except Failure as exc:
            self.update(error=str(exc))

    def profile(self, cfg):
        """啟動時的連線範圍與設定表單儲存時間，僅供本機程序內比較。"""
        path = marker(self.root, self.local, cfg, "configured")
        return path, path.stat().st_mtime_ns if path.is_file() else None

    def reusable(self):
        """只重用同一組設定下仍有快照或正在擷取的正常服務。"""
        with self.state_lock:
            if self.initial_profile is None or self.state["error"]:
                return False
            busy = self.state["busy"]
        try:
            cfg = settings(self.root, local_only=True)
            return (self.initial_profile == self.profile(cfg)
                    and (busy or source_path(cfg, self.local).is_file()))
        except (Failure, OSError):
            return False

    def read_source(self, cfg, view, args):
        """重查本機識別鍵與實作關聯。只允許已確認的該列物件，網址及路徑由伺服器決定。"""
        if args.get("confirmed") is not True:
            raise Failure("請先確認是否觀看程式碼。")
        if cfg.mask or args.get("mask") is not False or not view.snap or view.snap["masked"]:
            raise Failure("請使用未去識別化的快照查看程式碼。")
        table, keys = args.get("table"), args.get("keys")
        if (not isinstance(table, str) or table not in SOURCE_TABLES or not isinstance(keys, list)
                or len(keys) != len(BY_TABLE[table].keys) or not all(isinstance(k, str) for k in keys)):
            raise Failure("請從客製程式與增強明細選擇物件。")
        fields = BY_TABLE[table].keys
        rows = view.rows(table)
        positions = view.links.positions(table, fields[0], keys[0])
        candidates = rows.pick(positions) if isinstance(rows, DiskRows) else (rows[p] for p in positions)
        row = next((r for r in candidates if [r[f] for f in fields] == keys), None)
        target = next((obj for obj in targets(view, table, row) if obj == args.get("target")), None)
        if target is None:
            raise Failure("找不到對應的程式碼物件，請重新選取該筆明細。")
        live = settings(self.root)
        if live.scope != cfg.scope or live.mask:
            raise Failure("連線或去識別化設定已變更，請重新整理頁面。")
        with ADT(live) as adt:
            text = adt.read_source(target)
        return {"source": text, "time": time.strftime("%Y-%m-%dT%H:%M:%S")}

    def query(self, path, args):
        if path == "/api/source":
            with self.state_lock:
                if self.editor["state"] == "open":
                    raise Failure("請先儲存或取消本機的連線設定。")
                self.readers += 1
            try:
                return self._query(path, args)
            finally:
                with self.state_lock:
                    self.readers -= 1
        return self._query(path, args)

    def _query(self, path, args):
        revision = self.revision
        if args.get("revision", revision) != revision and path != "/api/overview":
            raise Failure("連線設定已變更，請重新整理頁面。")
        masked = args.get("mask") is True
        try:
            cfg, view = self.current(masked)
        except Failure as exc:
            if path == "/api/overview":
                return {**View(None).overview(), "version": VERSION, "issue": str(exc), "force": True,
                        "revision": revision}
            raise
        if path == "/api/overview":
            # 同一份快照的原值與遮蔽檢視排序一致。切換時只傳列位置，不回傳代碼對照表。
            slot, companies = args.get("slot"), view.rows("T001")
            keep = (type(slot) is int and 0 <= slot < len(companies) and view.snap
                    and view.snap["id"] == args.get("id"))
            # 僅同一組連線及儲存模式的快照可延續上次選取的組織。
            resume = None
            if (view.snap and args.get("bookmark")
                    and any(step["id"] == args.get("id") for step in view.snap["history"])):
                resume = view.resume_org(args["bookmark"])
            return {**view.overview(), "version": VERSION, "force": cfg.mask, "shared": cfg.shared,
                    "revision": revision, "timeout": getattr(cfg, "timeout", None),
                    "loginLanguage": getattr(cfg, "language", ""), "loginClient": getattr(cfg, "client", ""),
                    "fetchDay": cfg.key_date, "today": getattr(cfg, "today", False),
                    "verifyTls": cfg.verify_tls, "configEncrypted": cfg.encrypted, "limit": cfg.limit,
                    "day": view.snap["day"] if view.snap else cfg.key_date,
                    "issue": "", "resume": resume,
                    "company": companies[slot]["BUKRS"] if keep else None}
        if args.get("id") != (view.snap["id"] if view.snap else None):
            raise Failure("快照已切換，請重新整理頁面。")
        if path == "/api/guide":
            return reference(view, local_path(self.local / "snapshots" / cfg.scope / "reference_objects.json"))
        if path == "/api/search":
            return view.search(args)
        if path == "/api/package":
            alias = None
            if view.snap and view.snap["masked"] and (self.local / "aliases.key").is_file():
                alias = aliases(cfg, self.local)
            return package_tree(view, args, alias=alias)
        if path == "/api/details":
            result = view.details(args)
            table = args["table"]
            if table in SOURCE_TABLES and view.snap and not (masked or cfg.mask or view.snap["masked"]):
                result["sources"] = [targets(view, table, row) for row in result["rows"]]
            return result
        if path == "/api/source":
            return self.read_source(cfg, view, args)
        if path == "/api/org":
            return view.organization(args)
        raise Failure("找不到查詢項目。")


class Handler(BaseHTTPRequestHandler):
    server_version = "BlueprintQuery/" + VERSION
    sys_version = ""

    def log_message(self, *_):
        # 登入資料、搜尋字串及原始回應一律不寫入日誌。
        return

    def reply(self, status, body, mime="application/json"):
        if not isinstance(body, bytes):
            body = encode(body)
        self.send_response(status)
        self.send_header("Content-Type", mime if mime == "image/png" else mime + "; charset=utf-8")
        if self.path == "/health" and status == 200:
            self.send_header("X-Blueprint-Install", digest(str(self.server.app.root.resolve())))
            self.send_header("X-Blueprint-Build", BUILD)
            self.send_header("X-Blueprint-Reuse", "1" if self.server.app.reusable() else "0")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            return

    def check_host(self):
        return self.headers.get("Host") == self.server.address

    def do_GET(self):
        if not self.check_host():
            return self.reply(403, {})
        if self.path == "/health":
            return self.reply(200, {"app": "Blueprint Query", "version": 1})
        if self.path in GUIDE_ROUTES:
            image = GUIDE_ROUTES[self.path]
            try:
                if image.resolve(strict=True) != image:
                    return self.reply(404, {})
                content = image.read_bytes()
            except (OSError, RuntimeError):
                return self.reply(404, {})
            if not content.startswith(b"\x89PNG\r\n\x1a\n"):
                return self.reply(404, {})
            return self.reply(200, content, "image/png")
        if self.path not in STATIC:
            return self.reply(404, {})
        file, mime = STATIC[self.path]
        content = (ROOT / "web" / file).read_bytes()
        if self.path == "/":
            content = content.replace(b"__TOKEN__", self.server.app.token.encode("ascii"))
            content = content.replace(b"__UI__", preferred_ui(self.server.app.local).encode("ascii"))
        self.reply(200, content, mime)

    def do_POST(self):
        app = self.server.app
        if (not self.check_host() or self.headers.get("Origin") != "http://" + self.server.address
                or not hmac.compare_digest(self.headers.get("X-Blueprint", "").encode(), app.token.encode())
                or self.headers.get_content_type() != "application/json"):
            return self.reply(403, {"error": "本機工作階段已更換，請重新整理頁面。"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 2 or size > 8192:
                return self.reply(413, {})
            args = json.loads(self.rfile.read(size))
            if not isinstance(args, dict):
                return self.reply(400, {})
            if self.path == "/api/status":
                return self.reply(200, app.status())
            if self.path == "/api/reviewed":
                return self.reply(200, app.acknowledge(args))
            if self.path == "/api/edit-settings":
                return self.reply(202, app.edit_settings(args))
            if self.path == "/api/refresh":
                if args.get("confirmed") is not True:
                    raise Failure("尚未確認更新。請選擇組別並按「確定更新」。")
                options = {"revision": args["revision"]} if "revision" in args else {}
                return self.reply(202 if app.start(args.get("stage"), **options) else 409, app.status())
            return self.reply(200, app.query(self.path, args))
        except Failure as exc:
            return self.reply(422, {"error": str(exc)})
        except (ValueError, RecursionError, TypeError):
            return self.reply(400, {"error": "請確認查詢條件。"})
        except (OSError, sqlite3.Error):
            return self.reply(500, {"error": "本機資料夾讀取失敗，請檢查檔案權限。"})


class Portal(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, port, app):
        super().__init__((HOST, port), Handler)
        self.address = f"{HOST}:{self.server_port}"
        self.app = app

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(12)
        return sock, addr


def running_version(port):
    conn = http.client.HTTPConnection(HOST, port, timeout=2)
    try:
        conn.request("GET", "/health")
        resp = conn.getresponse()
        if resp.status == 200 and json.loads(resp.read(200)) == {"app": "Blueprint Query", "version": 1}:
            if (resp.getheader("X-Blueprint-Install") != digest(str(ROOT.resolve()))
                    or resp.getheader("X-Blueprint-Build") != BUILD
                    or resp.getheader("X-Blueprint-Reuse") != "1"
                    or resp.getheader("Server", "").strip() != "BlueprintQuery/" + VERSION):
                return "other"
            return VERSION
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Blueprint Query · 企業藍圖")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--launcher", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--setup", action="store_true", help="重新開啟本機連線設定")
    parser.add_argument("--stage", choices=list(STAGES), default="core", help="選擇一次更新的組別")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="只檢查本機設定與快照")
    group.add_argument("--protect-config", action="store_true", help="只加密本機 ADT.ini，不連線 SAP")
    group.add_argument("--refresh", action="store_true", help="執行一次 SAP 唯讀更新後退出")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("連接埠必須介於 1 至 65535。")
    if args.protect_config:
        if not (ROOT / "ADT.ini").is_file():
            raise Failure("找不到 ADT.ini，請先設定連線。")
        changed = config_store.protect_existing(ROOT / "ADT.ini")
        print("已加密並驗證 ADT.ini。" if changed else "ADT.ini 已加密，解密驗證通過。")
        return 0
    if args.refresh and (ROOT / "ADT.ini").is_file():
        config_store.protect_existing(ROOT / "ADT.ini")
    if args.check or args.refresh:
        print("Blueprint Query", VERSION)
        cfg = settings(local_only=args.check)
        print("ADT.ini", "已使用 Windows 帳號加密" if cfg.encrypted else "尚未加密，可執行 --protect-config")
        snap = (refresh(cfg, ConsoleProgress(args.stage), stage=args.stage)
                if args.refresh else load(cfg))
        print("設定可讀。去識別化", "開啟" if cfg.mask else "關閉")
        if snap:
            sources = snap["data"].values()
            system = snap.get("system") or {}
            print("SAP 版本", system.get("label", "舊版快照，更新時辨識"))
            if system.get("notice"):
                print(system["notice"])
            for key, record in snap.get("stages", {}).items():
                if record.get("dictionary"):
                    print(PROFILES[key][0], record["dictionary"])
            missing = sum(bool(p["error"]) for p in sources if p["time"] and not p.get("skipped"))
            print("快照時間", snap["time"], "設定表", len(snap["data"]),
                  "未擷取", sum(not p["time"] for p in sources),
                  "版本略過", sum(bool(p.get("skipped")) for p in sources),
                  "已調整欄位", sum(bool(p.get("omitted")) for p in sources),
                  "部分資料", sum(bool(p["cut"]) for p in sources), "未取得", missing)
            return 1 if missing else 0
        print("尚無快照。首次啟動入口會自動讀取。")
        return 0

    interactive = args.setup or (args.launcher and not args.no_browser)
    if interactive:
        if not configure(ROOT, LOCAL, force=args.setup):
            print(translate("已取消設定，未啟動連線。雙擊 Blueprint Query.bat 可再設定。", preferred_ui(LOCAL)))
            return 0
    ui = preferred_ui(LOCAL)
    app = Application()
    port = args.port
    while True:
        url = f"http://{HOST}:{port}/"
        try:
            portal = Portal(port, app)
            break
        except OSError:
            version = running_version(port)
            if version == VERSION and not args.setup:
                print("Blueprint Query", VERSION, translate("入口已啟動", ui), url)
                if not args.no_browser:
                    webbrowser.open(url)
                return 0
            if version is not None and port < min(args.port + 25, 65535):
                print(translate("偵測到另一個入口仍在執行，本次改用另一個本機連接埠。", ui))
                port += 1
                continue
            raise Failure("本機連接埠無法使用，請改用 --port 指定其他連接埠。") from None
    with portal:
        # 開發端直接啟動或 --no-browser 不經過設定畫面，仍須保護舊設定。
        if not interactive and (ROOT / "ADT.ini").is_file():
            config_store.protect_existing(ROOT / "ADT.ini")
        print("Blueprint Query", VERSION, url, flush=True)
        print(translate("請保留此視窗。按 Ctrl+C 結束服務。", ui), flush=True)
        app.init()
        if not args.no_browser:
            webbrowser.open(url)
        try:
            portal.serve_forever()
        except KeyboardInterrupt:
            print(translate("正在關閉入口。若有更新，將在完成後結束。", ui))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Failure, config_store.ConfigError) as exc:
        print(translate(str(exc), preferred_ui(LOCAL)), file=sys.stderr)
        sys.exit(1)
    except OSError as exc:
        print(translate("本機檔案或網路操作失敗", preferred_ui(LOCAL)), type(exc).__name__, file=sys.stderr)
        sys.exit(1)
