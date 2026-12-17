"""Blueprint Query • 只讀取本機設定，不將帳密、網址或 SAP 回應放入錯誤訊息。"""
from __future__ import annotations

import base64
import configparser
import hashlib
import hmac
import http.client
import json
import os
import re
import ssl
import xml.etree.ElementTree as ET
import config_store
from dataclasses import dataclass, field, replace
from datetime import date
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from catalog import CENTER_TEXT_FIELDS, count_sql


ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / "local"
MAX_BYTES = 24 * 1024 * 1024
BATCH_ROWS = 5000  # 單次 ADT 取回筆數，與整表筆數無關。
# 已核對標準 SAP LATYP 網域。僅在現場無可用中文文字時補上已知代碼。
ACTIVITY_CATEGORIES = {
    "1": "手動輸入、手動分攤",
    "2": "間接計算、間接分攤",
    "3": "手動輸入、間接分攤",
    "4": "手動輸入、不分攤",
}


class Failure(Exception):
    """可直接顯示在本機頁面的訊息。"""


class TableFailure(Failure):
    """單一來源表不存在、缺權限、或結構不符。"""


class BatchTooLarge(Failure):
    """單次預覽超過可解析大小，可縮小本批重試。"""


def local_path(path):
    """保留 Windows 原始路徑，僅在深層安裝位置為快照、暫存及 SQLite 留出長檔名空間。"""
    if os.name != "nt":
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith("\\\\?\\") or len(absolute.encode("utf-16-le")) < 400:
        return path
    # 先正規化絕對路徑，再加入延伸長度前綴。UNC 共用路徑有專屬格式。
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True, repr=False)
class Settings:
    url: str
    client: str
    user: str
    password: str = field(repr=False)
    language: str = "ZF"
    timeout: int = 45
    limit: int = 0
    key_date: str = ""
    mask: bool = False
    pin: str = ""
    ca: str = ""
    shared: bool = False
    # 舊設定沒有此欄位時沿用驗證。新安裝由範本明確指定模式。
    verify_tls: bool | None = True
    encrypted: bool = False
    today: bool = False

    @property
    def scope(self):
        # 同一使用者改密碼後仍可查本機快照，切換使用者、主機、Client 或語言則隔離。
        return digest(json.dumps([self.url, self.client, self.user.upper(), self.language]))

    @property
    def text_language(self):
        return {"ZF": "M", "ZH": "1", "EN": "E", "DE": "D", "JA": "J",
                "FR": "F", "ES": "S", "KO": "3", "IT": "I", "PT": "P"}[self.language]


def settings(root=ROOT, *, local_only=False, content=None):
    cfg = configparser.ConfigParser(interpolation=None)
    try:
        encrypted = False
        if content is None:
            blob = (root / "ADT.ini").read_bytes()
            encrypted = config_store.protected(blob)
            content = config_store.unpack(blob).decode("utf-8-sig")
        cfg.read_string(content)
        sap, query = cfg["SAP"], cfg["Query"]
        keys = ["base_url", "client", "user", "password"]
        shared = not any(sap.get(k, "") for k in keys)
        if shared:
            source = root.parent / "SAP_AI" / "sap_connection.json"
            if not source.is_file():
                raise Failure("請以 Blueprint Query.bat --setup 填寫網址、Client、帳號及密碼。")
            login = json.loads(source.read_text(encoding="utf-8-sig"))
        else:
            login = sap
        url, client, user, password = (str(login.get(k, "")) for k in keys)
        if not shared and not password:
            password = os.getenv("BLUEPRINT_SAP_PASSWORD", "")
        url = url.rstrip("/").lower()
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.port == 0
                or parts.username is not None or parts.query or parts.path or parts.fragment
                or re.search(r"[\s\\?#]", url)):
            raise Failure("base_url 請填 HTTPS 主機及連接埠，不要加路徑或帳密。")
        if not re.fullmatch("[0-9]{3}", client) or not user or ":" in user or (not password and not local_only):
            raise Failure("請以 Blueprint Query.bat --setup 確認三碼 Client、帳號和密碼。")
        language = sap.get("language", "ZF").upper()
        mask = query.getboolean("deidentify", False)
        when = query.get("key_date", "") or date.today().isoformat()
        try:
            verify_tls = sap.getboolean("verify_tls", fallback=True)
        except ValueError:
            if not local_only:
                raise Failure("verify_tls 請設定為 true 或 false。") from None
            verify_tls = None  # 設定有誤時仍可讀取本機快照。
        if local_only:
            # 本機入口只核對快照歸屬及去識別模式，不依賴密碼、憑證或擷取設定。
            value = query.get("max_rows", "") or "0"
            limit = int(value) if value.isascii() and value.isdigit() and len(value) < 64 else None
            seconds = sap.get("timeout", "45")
            timeout = int(seconds) if seconds.isascii() and seconds.isdigit() and len(seconds) < 8 else 0
            return Settings(url, client, user, "", language, timeout=timeout, limit=limit, key_date=when,
                            mask=mask, shared=shared, verify_tls=verify_tls, encrypted=encrypted,
                            today=not query.get("key_date", ""))
        try:
            limit = int(query.get("max_rows", "") or "0")
            timeout = sap.getint("timeout", 45)
        except ValueError:
            raise Failure("請在「擷取選項」填寫整數。每表上限為 0 表示不限制，逾時秒數為 1 至 180。") from None
        try:
            valid_day = date.fromisoformat(when).isoformat() == when
        except ValueError:
            valid_day = False
        if not valid_day:
            raise Failure("key_date 請使用 YYYY-MM-DD。")
        if limit < 0 or not 1 <= timeout <= 180:
            raise Failure("max_rows 請留空、填 0（不限制）或正整數。timeout 必須介於 1 至 180 秒。")
        ca = sap.get("ca_file", "") if verify_tls else ""
        if ca:
            ca = str(root / ca)
            if not Path(ca).is_file():
                raise Failure("找不到 ca_file，請確認本機 CA 憑證路徑。")
        pin = re.sub(r"[:\s]", "", sap.get("expired_cert_sha256", "").lower()) if verify_tls else ""
        trust = root / "local" / "trust.json"
        if verify_tls and not pin and trust.is_file():
            pin = json.loads(trust.read_text(encoding="utf-8-sig")).get(digest(url), "")
        if pin and not re.fullmatch("[0-9a-f]{64}", pin):
            raise Failure("憑證指紋格式不正確，請確認 SHA-256。")
        result = Settings(url, client, user, password, language, timeout, limit, when,
                          mask, pin, ca, shared, verify_tls=verify_tls, encrypted=encrypted,
                          today=not query.get("key_date", ""))
        try:
            result.text_language
        except KeyError:
            raise Failure("語言請填 ZF、ZH、EN、DE、JA、FR、ES、KO、IT 或 PT。") from None
        return result
    except config_store.ConfigError as exc:
        raise Failure(str(exc)) from None
    except FileNotFoundError:
        raise Failure("找不到 ADT.ini，請雙擊 Blueprint Query.bat 設定連線。") from None
    except (ValueError, TypeError, KeyError, AttributeError, OSError, configparser.Error):
        raise Failure("無法讀取連線設定。請檢查設定檔是否完整或執行 Blueprint Query.bat --setup。") from None


def tag(name):
    return name.split("}")[-1].lower()


class _PreviewBuilder(ET.TreeBuilder):
    """在解析器辨識文件編碼後拒絕 DTD，ADT tableData 不需要文件型別宣告。"""

    def doctype(self, name, pubid, system):
        raise TableFailure("資料預覽格式不符。")


def parse_preview(xml, fields):
    # ADT tableData 採欄式排列，空白 data 必須佔一列，否則不同欄位會錯位。
    try:
        root = ET.fromstring(xml, parser=ET.XMLParser(target=_PreviewBuilder()))
    except (ET.ParseError, LookupError, ValueError):
        raise TableFailure("無法解析 ADT 的 XML 回應。") from None
    if tag(root.tag) != "tabledata":
        raise TableFailure("回應不是 ADT 資料預覽，請核對登入及權限。")
    columns, total = {}, -1
    for item in root:
        if tag(item.tag) == "totalrows" and (item.text or "").strip().isdigit():
            total = int(item.text)
        if tag(item.tag) != "columns":
            continue
        meta = item.find("{*}metadata")
        dataset = item.find("{*}dataSet")
        if meta is None or dataset is None:
            raise TableFailure("缺少欄位資訊或資料集。")
        name = next((v.upper() for k, v in meta.attrib.items() if tag(k) == "name"), "")
        if name not in fields or name in columns:
            raise TableFailure("回傳欄位與查詢定義不符。")
        values = [(node.text or "").rstrip(" ") for node in dataset if tag(node.tag) == "data"]
        if len(values) != len(dataset):
            raise TableFailure("資料列格式不符。")
        columns[name] = values
    if columns.keys() != set(fields) or len({len(v) for v in columns.values()}) != 1:
        raise TableFailure("欄位缺漏或筆數不一致。")
    rows = [dict(zip(fields, vals)) for vals in zip(*(columns[f] for f in fields))]
    return rows, total


def source_path_for(target):
    """只組合 ADT 的唯讀原始碼資源，物件取自本機快照。"""
    def segment(name):
        if not isinstance(name, str) or len(name) > 40 or not re.fullmatch(
                r"(?:/[A-Z0-9_]+/)?[A-Z0-9_=-]+", name, re.ASCII | re.I):
            raise Failure("不支援此 SAP 物件名稱。")
        return quote(name.lower(), safe="")

    name = segment(target.get("name"))
    kind = target.get("kind")
    if kind == "function":
        base = "functions/groups/" + segment(target.get("group")) + "/fmodules"
    else:
        base = {"class": "oo/classes", "interface": "oo/interfaces",
                "program": "programs/programs", "include": "programs/includes"}.get(kind)
    if not base:
        raise Failure("此物件無法直接讀取程式碼。")
    return f"{base}/{name}/source/main"


class ADT:
    """同一來源、單一 HTTPS 連線，不跟隨轉址。只開放 discovery、固定資料預覽與原始碼讀取。"""

    def __init__(self, cfg):
        self.cfg = cfg
        self.connection = None
        self.token = ""
        self.cookies = {}
        self.pinned = False
        self.on_batch = None
        self.total = None
        self.text_issue = ""
        self.text_pending = set()
        self.plan = None
        self.omitted = []

    def _connect(self):
        target = urlsplit(self.cfg.url)

        def open_tls(ctx):
            conn = http.client.HTTPSConnection(target.hostname, target.port or 443,
                                               timeout=self.cfg.timeout, context=ctx)
            conn.connect()
            return conn

        if self.cfg.verify_tls is False:
            # 限定這次 ADT 連線。HTTPS 仍加密，但不驗證主機、憑證鏈或指紋。
            self.connection = open_tls(ssl._create_unverified_context())
            self.connection.auto_open = False
            self.pinned = False
            return

        context = ssl.create_default_context()
        if self.cfg.ca:
            context.load_verify_locations(cafile=self.cfg.ca)
        try:
            conn = open_tls(context)
        except ssl.SSLCertVerificationError as exc:
            if exc.verify_code not in (10, 18, 19, 20, 21) or not self.cfg.pin:
                raise
            # 只對已明確信任的過期或信任鏈問題比對整張葉憑證，不接受其他憑證或重新連線。
            conn = open_tls(ssl._create_unverified_context())
        # 已經登記的主機即使改用受 CA 信任的憑證，也先核對同一條 TLS 連線。
        if self.cfg.pin:
            actual = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
            if not hmac.compare_digest(actual, self.cfg.pin):
                conn.close()
                raise Failure("伺服器憑證與已登記的指紋不一致，已中止登入。請向管理員核對，再以 Blueprint Query.bat --setup 更新進階設定。") from None
            self.pinned = True
        self.connection = conn
        self.connection.auto_open = False

    def _request(self, sql=None, row_count=BATCH_ROWS, *, source=None):
        cfg = self.cfg
        params = {"sap-client": cfg.client, "sap-language": cfg.language}
        auth = base64.b64encode(f"{cfg.user}:{cfg.password}".encode()).decode("ascii")
        headers = {"Authorization": "Basic " + auth, "Accept": "*/*",
                   "X-CSRF-Token": self.token or "Fetch", "User-Agent": "BlueprintQuery/1.8.0"}
        if self.cookies:
            headers["Cookie"] = "; ".join(k + "=" + v for k, v in self.cookies.items())
        if source is not None:
            method, path, body = "GET", source_path_for(source), None
            headers["Accept"] = "text/plain"
            params["version"] = "active"
        elif sql is None:
            method, path, body = "GET", "discovery", None
        else:
            method, path, body = "POST", "datapreview/freestyle", sql.encode("utf-8")
            params["rowNumber"] = str(row_count)
            headers["Content-Type"] = "text/plain; charset=utf-8"
        try:
            if not self.connection or not self.connection.sock:
                self._connect()
            self.connection.request(method, "/sap/bc/adt/" + path + "?" + urlencode(params),
                                    body=body, headers=headers)
            reply = self.connection.getresponse()
            data = reply.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                self.connection.close()
                if source is not None:
                    raise Failure("程式碼超過單次讀取容量，請直接在 SAP ADT 檢視。")
                raise BatchTooLarge("單批回應過大，無法安全解析。")
            for key, value in reply.getheaders():
                if key.lower() == "set-cookie":
                    for name, cookie in SimpleCookie(value).items():
                        self.cookies[name] = cookie.coded_value
            status = reply.status
            if status == 401:
                raise Failure("SAP 登入失敗 (401)，請核對 Client、帳號及密碼。")
            if source is not None:
                if status == 403:
                    raise Failure("SAP 拒絕讀取程式碼 (403)，請確認此物件的 ADT 顯示權限。")
                if status in (400, 404):
                    raise Failure(f"ADT 找不到可讀的啟用版本或不支援此物件 ({status})。請核對物件與客製快照。")
                if status != 200:
                    raise Failure(f"無法讀取程式碼 (HTTP {status})，請確認 SAP ADT 服務。")
                mime = reply.getheader("Content-Type", "").split(";")[0].strip().lower()
                if mime != "text/plain":
                    raise Failure("SAP 回應不是純文字程式碼，請確認登入狀態及 ADT 服務。")
                return data
            if status == 403:
                if sql is None:
                    raise Failure("HTTP 403 · ADT discovery 連線遭拒，尚未讀取資料表。"
                                  "請核對主機、Client 和帳號，並請 Basis 檢查 SICF、S_ADT_RES 及代理伺服器。")
                if reply.getheader("X-CSRF-Token", "").strip().lower() == "required":
                    raise Failure("HTTP 403 · ADT 資料預覽要求有效的 CSRF 權杖。"
                                  "請重新更新，若仍失敗，請 Basis 檢查工作階段與代理伺服器。")
                raise TableFailure("HTTP 403 · ADT datapreview/freestyle 拒絕資料預覽。"
                                   "請確認此服務與資料表的讀取權限。")
            if status in (404, 405, 501):
                service = "datapreview/freestyle" if sql else "discovery"
                problem = TableFailure if sql and status == 404 else Failure
                raise problem(f"ADT 回傳 HTTP {status}。請確認 /sap/bc/adt/{service} "
                              "是否支援、已啟用並允許此帳號讀取。")
            if status == 400 and sql:
                raise TableFailure(f"ADT 回傳 {status}，請核對資料表、欄位或讀取權限。")
            if status != 200:
                raise Failure(f"ADT 回傳 HTTP {status}，請確認服務及權限。")
            if sql is None:
                self.token = reply.getheader("X-CSRF-Token", "")
                if not self.token or self.token.lower() in ("required", "fetch"):
                    raise Failure("未取得 ADT 驗證權杖，請核對登入方式及權限。")
            return data
        except ssl.SSLCertVerificationError as exc:
            if exc.verify_code == 18:
                raise Failure("SAP 使用自簽憑證（代碼 18），此網址沒有已登記的指紋。請關閉入口並重新雙擊 Blueprint Query.bat，核對該環境的憑證。") from None
            if exc.verify_code == 10:
                raise Failure("SAP HTTPS 憑證已過期。請在「Blueprint Query.bat --setup」的進階設定填入管理員確認的 SHA-256 指紋。") from None
            if exc.verify_code in (62, 64):
                raise Failure("憑證與網址不符。請在「Blueprint Query.bat --setup」改用憑證列出的主機名稱。") from None
            if exc.verify_code == 9:
                raise Failure("憑證尚未生效。請確認電腦日期及憑證生效日。") from None
            raise Failure(f"HTTPS 憑證驗證失敗（代碼 {exc.verify_code}）。請確認系統時間與信任鏈，必要時從「Blueprint Query.bat --setup」指定管理員提供的 CA 檔案。") from None
        except ssl.SSLError:
            raise Failure("HTTPS 憑證驗證失敗，請確認主機名稱、信任鏈與憑證有效期。") from None
        except TimeoutError:
            raise Failure("SAP 連線逾時，請確認網路或調整 timeout。") from None
        except (OSError, http.client.HTTPException):
            raise Failure("無法連線至 ADT，請確認網路、VPN、主機與連接埠。") from None

    def __enter__(self):
        try:
            self._request()
        except Exception:
            self.close()
            raise
        return self

    def close(self):
        if self.connection:
            self.connection.close()
        self.token = ""
        self.cookies.clear()

    def __exit__(self, *_):
        self.close()

    def read_source(self, target):
        """單一啟用版本。拒絕登入頁或錯誤文件，不在訊息中帶出回應內容。"""
        raw = self._request(source=target)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise Failure("SAP 程式碼的字元編碼無法辨識，請在 ADT 檢視。") from None
        if not text.strip():
            raise Failure("SAP 未傳回程式碼，請確認該物件有啟用版本。")
        if "\0" in text or re.match(r"\s*<(?:!doctype|html|head|body|form|\?xml)\b", text, re.I):
            raise Failure("SAP 未傳回有效的 ABAP 程式碼，請確認登入狀態及 ADT 服務。")
        return text

    def _count(self, sql):
        rows, _ = parse_preview(self._request(count_sql(sql), 1), ["NROWS"])
        if len(rows) != 1 or not rows[0]["NROWS"].strip().isascii() or not rows[0]["NROWS"].strip().isdigit():
            raise TableFailure("無法核對 SAP 筆數。")
        return int(rows[0]["NROWS"])

    def _batch(self, sql, fields, size):
        """限制單次 XML 記憶體用量，必要時從同一個游標縮小批次。"""
        while True:
            try:
                rows, _ = parse_preview(self._request(sql, size), fields)
                if len(rows) > size:
                    raise TableFailure("ADT 回傳筆數超過本批要求，請核對資料來源。")
                return rows, size
            except BatchTooLarge:
                if size == 1:
                    raise
                size = max(1, size // 2)

    def read(self, spec):
        self.text_issue = ""
        self.text_pending.clear()
        self.total = None
        self.omitted = []
        active = spec
        if self.plan:
            active, self.omitted = self.plan.project(spec)
        if spec.table == "TADIR":
            from package_texts import read_directory
            rows, cut = read_directory(self, active)
        else:
            rows, cut = self._read_rows(active)
        if self.omitted:
            # 快照沿用固定欄位排列，供舊版組織圖與 SQLite 索引使用。畫面依 omitted 隱藏未讀欄位。
            empty = dict.fromkeys(self.omitted, "")
            for row in rows:
                row.update(empty)
            if spec.table == "CSLA":
                if "LEINH" in empty:
                    self.omitted.append("MSEHL")
                if "LATYP" in empty:
                    self.omitted.append("DDTEXT")
        if rows and spec.center:
            self._center_texts(spec, rows)
        elif rows and spec.table == "CSLA":
            self._activity_texts(spec, rows)
        elif rows and spec.table in ("TADIR", "TDEVC"):
            from package_texts import supplement
            supplement(self, spec, rows)
        return rows, cut

    def _center_texts(self, spec, rows):
        """文字表沿用主檔完整鍵，按登入語言對照，缺譯時保留空白。"""
        source = spec.center_text(self.cfg)
        keys = spec.keys
        languages = {self.cfg.text_language, self.cfg.language}

        def identity(row):
            return tuple(row[k] for k in keys)

        texts = {}
        try:
            parts, limited = self._read_rows(source, auxiliary=True)
            if any(p["SPRAS"] not in languages for p in parts):
                raise TableFailure("文字語言與設定不符。")
            texts = {identity(p): p for p in parts}
            if limited:
                self.text_issue = f"{source.table} 已達擷取上限，部分名稱與說明可能缺漏。"
        except TableFailure as exc:
            # 文字表缺權限或版本欄位不符時，主檔仍可用。登入、Client 及連線錯誤繼續上拋。
            self.text_issue = f"{source.table} 未取得名稱與說明。{exc}"
        if self.text_issue:
            self.text_pending.update(CENTER_TEXT_FIELDS)
        for row in rows:
            match = texts.get(identity(row), {})
            for field in CENTER_TEXT_FIELDS:
                row[field] = match.get(field, "")

    def _activity_texts(self, spec, rows):
        """分批補作業類型、單位及類別。先取繁中，僅在缺譯時再查簡中。"""
        names, units, values, categories = spec.activity_sources(self.cfg)
        issues = []
        for row in rows:
            row.update(dict.fromkeys(spec.auxiliary_fields, ""))

        def optional(source, fields, language=""):
            if language:
                source = replace(source, predicate=source.predicate.replace("{lang}", language))
            try:
                parts, limited = self._read_rows(source, auxiliary=True)
                if language:
                    lang_field = "DDLANGUAGE" if source.table == "DD07T" else "SPRAS"
                    allowed = ("M", "ZF") if language == "M" else ("1", "ZH")
                    if any(p[lang_field] not in allowed for p in parts):
                        raise TableFailure("文字語言與查詢條件不符。")
                if limited:
                    issues.append(f"{source.table} 已達擷取上限，部分文字可能缺漏。")
                    self.text_pending.update(fields)
                return parts
            except TableFailure as exc:
                issues.append(f"{source.table} 未取得文字。{exc}")
                self.text_pending.update(fields)
                return None

        def translate(source, fields, key):
            source_keys = source.keys
            for language in ("M", "1"):
                if not any(key(row) and any(not row[f] for f in fields) for row in rows):
                    break
                parts = optional(source, fields, language)
                if parts is None:
                    break
                by_key = {tuple(p[k] for k in source_keys): p for p in parts}
                for row in rows:
                    match = by_key.get(key(row))
                    if not match:
                        continue
                    for field in fields:
                        text = match[field]
                        if field == "MSEHL" and not text:
                            text = match["MSEHT"]
                        if text and not row[field]:
                            row[field] = text + ("（簡中）" if language == "1" else "")

        translate(names, CENTER_TEXT_FIELDS, lambda r: (r["KOKRS"], r["LSTAR"], r["DATBI"]))
        translate(units, ("MSEHL",), lambda r: (r["LEINH"],) if r["LEINH"] else None)
        if any(row["LATYP"] for row in rows):
            parts = optional(values, ("DDTEXT",))
            positions = {p["DOMVALUE_L"]: (p["VALPOS"],) for p in parts or () if p["DOMVALUE_L"]}
            translate(categories, ("DDTEXT",), lambda r: positions.get(r["LATYP"]))
            for row in rows:
                if not row["DDTEXT"] and row["LATYP"] in ACTIVITY_CATEGORIES:
                    row["DDTEXT"] = ACTIVITY_CATEGORIES[row["LATYP"]] + "（內建繁中）"
        self.text_issue = " ".join(issues)

    def _read_rows(self, spec, *, auxiliary=False, progress=None):
        """依完整識別鍵讀到 SAP 計數，伺服器短批或 totalRows 為零均不視作讀完。"""
        omitted = []
        if auxiliary and self.plan and spec.table != "TADIR":
            spec, omitted = self.plan.project(spec, auxiliary=True)
            if spec.table in ("CSKT", "CEPCT", "CSLT"):
                self.omitted.extend(f for f in omitted if f not in self.omitted)
        base = spec.sql(self.cfg)
        report = progress if auxiliary else self.on_batch
        if not auxiliary:
            self.total = None
        total = self._count(base)
        if not auxiliary:
            self.total = total
        if report:
            report(0, total)
        target = min(self.cfg.limit, total) if self.cfg.limit else total
        fields = spec.source_fields
        strip_client = bool(spec.client_field and spec.client_field not in fields)
        if strip_client:
            fields.insert(0, spec.client_field)
        rows, seen = [], set()
        keys = spec.keys
        size = BATCH_ROWS
        batches = 0
        while len(rows) < target:
            before = len(rows)
            try:
                queries, tail = spec.resume(self.cfg, rows[-1] if rows else None)
            except ValueError:
                raise Failure(f"{spec.table} 無法建立安全的續讀條件，更新中止。") from None
            if tail:
                # 例如異動類型的多欄鍵太長。先核對末一組已讀鍵，再補齊其餘成員。
                group, prefix = tail
                end = rows[-1]
                begin = len(rows) - 1
                while begin and all(rows[begin - 1][f] == end[f] for f in prefix):
                    begin -= 1
                taken = len(rows) - begin
                count = self._count(group)
                if count < taken:
                    raise Failure(f"{spec.table} 續讀時來源群組已變更，請重新更新。")
                if count > taken:
                    queries.insert(0, group)
                else:
                    tail = None
            for index, sql in enumerate(queries):
                skip = taken if index == 0 and tail else 0
                requested = min(size, target - len(rows)) + skip
                block, used = self._batch(sql, fields, requested)
                if skip:
                    if len(block) <= skip or any(
                            tuple(r[k] for k in keys) != tuple(old[k] for k in keys)
                            for r, old in zip(block[:skip], rows[-skip:])):
                        raise Failure(f"{spec.table} 分批交界未能核對，更新中止。")
                    block = block[skip:]
                    used -= skip
                    requested -= skip
                if used < requested:
                    size = used
                if not block:
                    continue
                batches += 1
                for row in block:
                    if spec.client_field and row[spec.client_field] != self.cfg.client:
                        raise Failure("回傳的 Client 與設定不一致，已中止更新。")
                    key = tuple(row[k] for k in keys)
                    if key in seen:
                        raise Failure(f"{spec.table} 續讀時出現重複識別鍵，更新中止。")
                    seen.add(key)
                    if strip_client:
                        del row[spec.client_field]
                rows.extend(block)
                if report and len(rows) < target:
                    report(len(rows), target)
                if len(block) == used:
                    break
                # 複合鍵跨度太長時有多個查詢。先確認短批確實耗盡，才能前往下一區間。
                if index + 1 < len(queries) and self._count(sql) != len(block) + skip:
                    break
            if len(rows) == before:
                raise Failure(f"{spec.table} 讀取未完整（{len(rows):,} / {target:,}），請重新更新。")
        if batches > 1 and self._count(base) != total:
            raise Failure(f"{spec.table} 分批讀取期間來源筆數變更，請重新更新。")
        if omitted:
            empty = dict.fromkeys(omitted, "")
            for row in rows:
                row.update(empty)
        return rows, target < total
