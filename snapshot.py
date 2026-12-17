"""本機版本、去識別化、逐表擷取與原子替換。"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from functools import lru_cache
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from catalog import SPECS, BY_TABLE, WAREHOUSE_TABLES, CORE_TABLES, CORE_FIELDS
from connection import ADT, Failure, TableFailure, LOCAL, local_path
from storage import DiskRows, Writer, restore, dbpath, references
from stages import STAGES, STAGE_OF, PROFILES, duration
from catalog import PAUSED_TABLES
from catalog import ALL_BY_TABLE, catalog_for
from sap_profile import Plan, NotApplicable, changed, detect
from stages import for_system

SCHEMA = 1
# 初版手冊核對的 447 表已可離線查詢。這 18 表待該組更新時補齊。
LATER_MODULE_TABLES = frozenset((
    "T021R T16CA T16CC T16CE T16CR CVIC_MAP_CONTACT UKM_CRLT_RULE "
    "/SAPSLL/TDNOS /SAPSLL/DNOSCT /SAPSLL/NOSCA /SAPSLL/TUNOS /SAPAPO/SYSLST /SAPAPO/SYSDIR "
    "T462A TKKAZ TKEDR TKEDRH TKEDRS"
).split())
# 只允許一般期間數、日期及標準布林指示在去識別模式保留原值。
COUNTS = {"ANZBP", "ANZSP", "SAKLN", "ZTAGG", "ZTAG1", "ZTAG2", "ZTAG3", "PLAHZ"}
FLAGS = {"XKALE", "XJABH", "XNEGP", "XSONU", "XSTBW", "XSTORE", "MLBWA", "PRUEF"}
SAME_CODE = {"AFABER": "AFABE", "STBLA": "BLART", "AFBLRT": "BLART",
             "FKARTS": "FKART", "FKARA": "FKART", "FKARV": "FKART",
             "LFARV": "LFART", "STBSL": "BSCHL", "KKTPL": "KTOPL",
             "KONTH": "SAKNR", "KONTS": "SAKNR", "ALAND": "LAND1",
             "CNTRY": "LAND1", "MWAER": "WAERS", "CURR": "WAERS",
             "PLANT": "WERKS", "STGE_LOC": "LGORT", "PERIV2": "PERIV"}


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def directory(cfg, local=LOCAL):
    return local_path(local / "snapshots" / cfg.scope / ("masked" if cfg.mask else "original") / "v2")


def source_path(cfg, local=LOCAL):
    # 舊服務可能正在使用舊版目錄，升級只讀取舊檔，後續一律寫到新版目錄。
    folder = directory(cfg, local)
    current = folder / "latest.json"
    return current if current.is_file() else folder.parent / "latest.json"


def load(cfg, local=LOCAL):
    path = source_path(cfg, local)
    if not path.exists():
        return None
    try:
        snap = json.loads(path.read_bytes())
        system = snap.get("system") or {}
        if not isinstance(system, dict) or system.get("family", "unknown") not in ("ecc", "s4", "unknown"):
            raise ValueError
        expected = {s.table for s in catalog_for(system)}
        # 僅承認已發行版本完整的資料表組合。只在記憶體補上明確的「未擷取」狀態。
        present = set(snap["data"])
        if present in (set(BY_TABLE) | PAUSED_TABLES,
                       (set(BY_TABLE) - LATER_MODULE_TABLES) | PAUSED_TABLES):
            # 舊快照僅還原可查詢項目，不開啟停用組的 SQLite 或建立搜尋索引。
            for table in PAUSED_TABLES:
                del snap["data"][table]
            present -= PAUSED_TABLES
            snap.get("stages", {}).pop("bulk", None)
            snap["history"] = [h for h in snap["history"] if h.get("stage") != "bulk"]
        core_only = present in (CORE_TABLES, CORE_TABLES - {"TKEB"},
                                CORE_TABLES - WAREHOUSE_TABLES - {"TKEB"})
        if core_only:
            for table in set(BY_TABLE) - present:
                snap["data"][table] = dict(rows=[], time="", cut=False, changes=None,
                                           error="此版快照尚未擷取本項，請按「更新資料」。")
        if present == set(BY_TABLE) - LATER_MODULE_TABLES:
            for table in LATER_MODULE_TABLES:
                snap["data"][table] = waiting(table)
        if (snap["schema"] != SCHEMA or snap["masked"] != cfg.mask or not snap["time"]
                or set(snap["data"]) != expected):
            raise ValueError
        restore(path.parent, snap)
        for table, part in snap["data"].items():
            spec = ALL_BY_TABLE[table]
            omitted = part.get("omitted", [])
            if (not isinstance(omitted, list) or not set(omitted) <= set(spec.fields) - set(spec.keys)
                    or (part.get("skipped") and (part["rows"] or not part["error"]))):
                raise ValueError
            if isinstance(part["rows"], DiskRows):
                continue
            if not isinstance(part["rows"], list):
                raise ValueError
            fields = set(spec.fields)
            if not part["rows"] or set(part["rows"][0]) == fields:
                continue
            # 舊核心版、CO 主檔文字與套件補充欄位只在記憶體補齊，保留原檔與列位置。
            if not ((core_only and table in present) or spec.auxiliary_fields):
                raise ValueError
            stored_fields = CORE_FIELDS.get(table, set(spec.source_fields))
            part["pending"] = [f for f in spec.fields if f not in stored_fields]
            for row in part["rows"]:
                if set(row) != stored_fields:
                    raise ValueError
                row.update(dict.fromkeys(part["pending"], ""))
        return snap
    except (KeyError, TypeError, ValueError, OSError, IndexError, sqlite3.Error):
        raise Failure("無法讀取本機快照，請檢查 local 資料夾及 previous.json 備份。") from None


def make_dir(path):
    # Windows 繼承本機使用者資料夾的 ACL，避免建立僅限暫時執行身分的目錄。
    path.mkdir(mode=0o777 if os.name == "nt" else 0o700, parents=True, exist_ok=True)


def write_atomic(path, data):
    path = local_path(path)
    make_dir(path.parent)
    tmp = path.with_name(secrets.token_hex(16) + ".tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def exclusive(local):
    """同一份資料夾有兩個 BAT / 命令列時也不讓擷取工作重疊。"""
    make_dir(local)
    with (local / "refresh.lock").open("a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Failure("已有更新工作進行中，請等待完成。") from None
        yield


def mask_key(local=LOCAL):
    path = local / "aliases.key"
    if not path.exists():
        make_dir(local)
        try:
            with path.open("xb") as fp:
                fp.write(secrets.token_bytes(32))
        except FileExistsError:
            pass  # 另一個本機查詢已產生相同用途的金鑰，接著驗證長度。
    key = path.read_bytes()
    if len(key) != 32:
        raise Failure("本機別名金鑰異常，請檢查 local 資料夾。")
    return key


def aliases(cfg, local=LOCAL, reverse=False):
    # 每個連線範圍使用獨立的 HMAC，不儲存原值與別名對照表。
    key = hmac.digest(mask_key(local), cfg.scope.encode(), "sha256")
    original = {}

    @lru_cache(maxsize=80000)
    def alias(field, value):
        if not value:
            return ""
        if field in COUNTS and value.isascii() and value.isdigit():
            return value
        if field in FLAGS and value in ("X", "0", "1"):
            return value
        if field in ("DATAB", "DATBI") and all(c in "0123456789-./" for c in value):
            return value
        group = SAME_CODE.get(field, field)
        code = hmac.new(key, (group + "\0" + value).encode(), hashlib.sha256).hexdigest()[:10].upper()
        if reverse:
            if len(original) >= 300000:
                original.clear()
            original[group, code] = value
        return code
    alias.original = lambda field, code: original.get((SAME_CODE.get(field, field), code))
    return alias


def mask_domain(table, key):
    from relations import mask_role
    if key == "LGNUM" and table.startswith("/SCWM/"):
        return "EWM_LGNUM"
    return mask_role(table, key)


def mask_rows(rows, alias, table=""):
    def domain(key):
        return mask_domain(table, key)
    if isinstance(rows, DiskRows):
        return rows.masked(lambda batch: mask_rows(batch, alias, table),
                           lambda field, value: alias.original(domain(field), value))
    domains = {k: domain(k) for k in rows[0]} if rows else {}
    return [{key: alias(domains[key], value) for key, value in row.items()} for row in rows]


def masked_view(cfg, snap, local=LOCAL):
    if snap["masked"]:
        return snap
    alias = aliases(cfg, local, reverse=True)
    return {**snap, "masked": True, "client": "•••",
            "data": {table: {**part, "rows": mask_rows(part["rows"], alias, table)}
                     for table, part in snap["data"].items()}}


def keyed(spec, rows):
    mapping = {tuple(row[k] for k in spec.keys): row for row in rows}
    if len(mapping) != len(rows):
        raise TableFailure("識別鍵重複，請核對 DDIC 或文字表分配。")
    return mapping


def compare(spec, current, before, same_day=True):
    after = keyed(spec, current["rows"])
    if (not before or before["error"] or before.get("pending") or current.get("pending")
            or before["cut"] or current["cut"]):
        return None
    if spec.dated and not same_day:
        return None
    old = keyed(spec, before["rows"])
    return [len(after.keys() - old.keys()),
            sum(after[k] != old[k] for k in after.keys() & old.keys()),
            len(old.keys() - after.keys())]


def waiting(table):
    title = PROFILES[STAGE_OF[table]][0]
    return dict(rows=[], time="", cut=False, changes=None,
                error=f"尚未擷取。請點選上方「{title}」讀取此表。")


def refresh(cfg, progress=lambda *_: None, local=LOCAL, factory=ADT, *, stage="core"):
    if stage not in STAGES:
        raise Failure("找不到指定的更新範圍。")
    revision = secrets.token_hex(8)
    folder = directory(cfg, local)
    with exclusive(local), Writer(folder, revision) as writer:
        previous = load(cfg, local)
        if not previous and stage != "core":
            raise Failure("請先完成核心設定，再擷取其他組別。")
        alias = aliases(cfg, local) if cfg.mask else None
        started = now()
        record = getattr(progress, "record", lambda *_: None)
        progress(0, "登入 SAP ADT")
        with factory(cfg) as sap:
            system = (previous or {}).get("system") or {}
            reset = False
            dictionary = ""
            if isinstance(sap, ADT):
                progress(0, "辨識 SAP 產品與元件版本")
                detected = detect(sap)
                reset = changed(system, detected, (previous or {}).get("data"))
                system = detected
            selected = for_system(stage, system)
            if hasattr(progress, "identify"):
                progress.identify(system, len(selected))
            if reset and stage != "core":
                raise Failure("偵測到 SAP 版本已變更，請先更新核心設定。原快照已保留。")
            if isinstance(sap, ADT):
                sap.plan = Plan.inspect(sap, system, selected, progress)
                dictionary = sap.plan.notice
            # 版本切換時原快照仍寫入 previous.json，但不把舊產品的模組資料混入新版本。
            last = previous["data"] if previous and not reset else {}
            data = {s.table: last.get(s.table) or waiting(s.table) for s in catalog_for(system)}
            for n, spec in enumerate(selected):
                table = spec.table
                progress(n, table)
                record(table, 0, None, "reading")
                try:
                    if isinstance(sap, ADT):
                        def batch(done, total):
                            progress(n, f"{table}　{done:,} / {total:,} 筆")
                            record(table, done, total, "reading")
                        sap.on_batch = batch
                    rows, cut = sap.read(spec)
                    if table in ("T000", "T001") and not rows:
                        raise TableFailure("未取得用戶端或公司代碼，請確認範圍與讀取權限。")
                    if alias:
                        rows = mask_rows(rows, alias, table)
                    part = dict(rows=rows, cut=cut, time=now(), error="",
                                total=getattr(sap, "total", None) if isinstance(sap, ADT)
                                else (None if cut else len(rows)))
                    if spec.auxiliary_fields and isinstance(sap, ADT) and sap.text_issue:
                        missing = [f for f in spec.auxiliary_fields if f in sap.text_pending]
                        part.update(pending=missing, text_issue=sap.text_issue)
                    if isinstance(sap, ADT) and sap.omitted:
                        part["omitted"] = [f for f in spec.fields if f in sap.omitted]
                    before = last.get(table)
                    # 兩版欄位集合不同時，不把欄位差異誤算成使用者修改設定。
                    if before and part.get("omitted") != before.get("omitted"):
                        before = None
                    writer.store(spec, part, before,
                                 not previous or previous["day"] == cfg.key_date, compare)
                except TableFailure as exc:
                    skip = isinstance(exc, NotApplicable)
                    # 已成功擷取的來源本次失敗時，整版保留。不混用新舊資料。
                    if table in ("T001", "T000") or (table in last and not last[table]["error"]):
                        record(table, 0, getattr(sap, "total", None), "failed", str(exc))
                        raise Failure(f"{table} 更新中止。{exc}") from None
                    record(table, 0, getattr(sap, "total", None), "skipped" if skip else "failed", str(exc))
                    part = dict(rows=[], cut=False, time=now(), error=str(exc), changes=None)
                    if skip:
                        part["skipped"] = True
                except Failure as exc:
                    record(table, None, getattr(sap, "total", None), "failed", str(exc))
                    raise
                if not part["error"]:
                    adapted = part.get("omitted", [])
                    record(table, len(rows), part.get("total"), "limited" if cut else
                           ("adapted" if adapted else "done"),
                           "版本未提供欄位 " + "、".join(adapted) if adapted else "")
                    del rows
                data[table] = part
        progress(len(selected), "儲存本機快照")
        history = previous["history"][:19] if previous else []
        finished = now()
        items = {s.table: data[s.table] for s in selected}
        summary = dict(id=revision, stage=stage, start=started, time=finished, day=cfg.key_date,
                       seconds=duration(started, finished), tables=len(items), limit=cfg.limit,
                       rows=sum(len(p["rows"]) for p in items.values()),
                       count=sum(len(p["rows"]) for p in data.values()),
                       system=system, dictionary=dictionary, reset=reset,
                       skipped=[t for t, p in items.items() if p.get("skipped")],
                       adapted=[t for t, p in items.items() if p.get("omitted")],
                       errors=[t for t, p in items.items() if p["error"] and not p.get("skipped")],
                       cuts=[t for t, p in items.items() if p["cut"]])
        stages = dict(previous.get("stages", {}) if previous and not reset else {})
        stages[stage] = summary
        snap = dict(schema=SCHEMA, id=revision, start=started, time=finished, stages=stages,
                    client="•••" if cfg.mask else cfg.client, language=cfg.language,
                    day=cfg.key_date if stage == "core" else previous["day"],
                    limit=cfg.limit, masked=cfg.mask, system=system, data=data, history=[summary, *history])
        writer.finish()
        target = folder / "latest.json"
        if previous:
            prior = source_path(cfg, local).read_bytes()
            # 首次更新舊環境時保留停用前的清單，讓原有資料庫仍可按原版本追溯。
            if b'"NRIV"' in prior:
                archived = json.loads(prior)
                if any(archived["data"].get(t, {}).get("time") for t in PAUSED_TABLES):
                    archive = folder / ("paused-" + hashlib.sha256(prior).hexdigest()[:16] + ".json")
                    if not archive.exists():
                        write_atomic(archive, prior)
            write_atomic(folder / "previous.json", prior)
        manifest = {**snap, "data": {t: ({**part, "rows": {"sqlite": len(part["rows"]),
                                                            "revision": part["rows"].path.stem}}
                                         if isinstance(part["rows"], DiskRows) else part)
                                     for t, part in data.items()}}
        write_atomic(target, encode(manifest))
        writer.published = True
        # 各組可跨版本保留。只回收由既有歷史確認、且目前與備份都不再引用的檔案。
        keep = references(previous) | references(snap)
        for entry in history:
            if entry["id"] not in keep:
                try:
                    dbpath(folder, entry["id"]).unlink(missing_ok=True)
                except (OSError, ValueError):
                    pass
        return snap
