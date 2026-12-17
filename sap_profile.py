"""SAP 產品與資料字典辨識。只查目前組別的固定表名，SAP 回值永遠不成為 SQL 識別字。"""
from __future__ import annotations

import re
from dataclasses import replace

from catalog import ADT_QUERY_BYTES, FINSC_TABLES, literal
from connection import BATCH_ROWS, Failure, TableFailure

# CVERS 的 RELEASE 指軟體元件版本。不可用 BASIS 猜產品，也不可把 EXTRELEASE 當作 SP。
COMPONENTS = ("S4CORE", "SAP_APPL", "SAP_BASIS")
ERP = {"600": "", "601": "EHP1", "602": "EHP2", "603": "EHP3", "604": "EHP4",
       "605": "EHP5", "606": "EHP6", "616": "EHP6", "617": "EHP7", "618": "EHP8"}
RELEASE_SQL = ("SELECT COMPONENT, RELEASE FROM CVERS WHERE COMPONENT IN ( "
               + ", ".join(map(literal, COMPONENTS)) + " ) ORDER BY COMPONENT")
ACTIVE = "AS4LOCAL = 'A' AND AS4VERS = '0000'"


def product(components, notice=""):
    info = dict(family="unknown", label="產品版本未判定", components=components, notice=notice)
    core, appl = components.get("S4CORE"), components.get("SAP_APPL")
    if core:
        info.update(family="s4", label="SAP S/4HANA")
    elif appl in ERP:
        info.update(family="ecc", label=("SAP ECC 6.0 " + ERP[appl]).strip())
    elif not notice:
        info["notice"] = "CVERS 未提供可辨識的 S4CORE 或 SAP_APPL 版本。使用通用查詢清單。"
    return info


def detect(adt):
    """整批小型元件清單不套用業務表筆數上限。缺權限、內容不完整均不推測產品。"""
    try:
        n = adt._count(RELEASE_SQL)
        if n > len(COMPONENTS):
            raise TableFailure("元件筆數不符。")
        rows = adt._batch(RELEASE_SQL, ["COMPONENT", "RELEASE"], n)[0] if n else []
        values = {}
        for item in rows:
            key = item["COMPONENT"].strip()
            value = item["RELEASE"].strip()
            if key not in COMPONENTS or key in values or not re.fullmatch(r"[1-9][0-9]{2}", value):
                raise TableFailure("元件資料無法判定。")
            values[key] = value
        if len(values) != n:
            raise TableFailure("元件清單不完整。")
        return product(values)
    except TableFailure:
        return product({}, "無法核對 CVERS，請確認版本及讀取權限。使用通用查詢清單。")


def changed(old, new, previous_data=None):
    """元件版本變更時，禁止將不同產品或版本的各組拼成一份快照。"""
    if not old or old.get("family") == "unknown":
        # 舊快照沒有 CVERS。若已保存即將被 ECC 排除的分類帳來源，必須先重建核心。
        return new["family"] == "ecc" and any(
            part.get("time") and not part["error"] for table, part in (previous_data or {}).items()
            if table in FINSC_TABLES)
    if new["family"] == "unknown":
        raise Failure("本次無法核對 CVERS，已保留原快照。請確認 SAP 元件版本的讀取權限。")
    if old["family"] != new["family"] or any(
            old["components"][k] != v for k, v in new["components"].items() if k in old["components"]):
        return True
    if not old["components"].keys() <= new["components"].keys():
        raise Failure("CVERS 未完整提供先前的軟體元件，已保留原快照。請核對版本及讀取權限。")
    return False


def version_skip(system, table):
    if system.get("family") == "ecc" and table in FINSC_TABLES:
        return "ECC 使用 T881、T882G 核對分類帳，略過此 S/4HANA 設定。"
    return ""


def sources(specs, system):
    """主檔、文字聯結、作業類別和套件補充來源均先計畫，不預讀其他組業務資料。"""
    names = set()
    for spec in specs:
        if version_skip(system, spec.table):
            continue
        names.add(spec.table)
        if spec.text:
            names.add(spec.text.split()[0])
        if spec.table == "CSLA":
            names.update(("T006A", "DD07L", "DD07T"))
        if spec.table in ("TDEVC", "TADIR"):
            from package_texts import SOURCES, PACKAGE_TEXT
            names.add(PACKAGE_TEXT[1])
            if spec.table == "TADIR":
                names.update(entry[1] for entry in SOURCES)
                names.add("DD02L")
    return names


def dictionary_sql(names):
    # 每一批用 T000-MANDT 驗證字典確實可讀。沒有字典資料不等於所有表都不存在。
    tables = ", ".join(map(literal, ("T000", *names)))
    return (f"SELECT TABNAME, FIELDNAME FROM DD03L WHERE {ACTIVE} "
            f"AND TABNAME IN ( {tables} ) ORDER BY PRIMARY KEY")


def groups(names):
    group = []
    for name in sorted(names - {"T000"}):
        if len(dictionary_sql([*group, name]).encode()) > ADT_QUERY_BYTES:
            yield group
            group = []
        group.append(name)
    yield group


def inspect_group(adt, names):
    """以計數確認每批完整。伺服器縮短回應時拆表重讀，從不以短批判定欄位缺少。"""
    sql = dictionary_sql(names)
    n = adt._count(sql)
    rows = []
    if 0 < n <= BATCH_ROWS:
        rows, _ = adt._batch(sql, ["TABNAME", "FIELDNAME"], n)
    if n and len(rows) != n and len(names) > 1:
        mid = len(names) // 2
        return {**inspect_group(adt, names[:mid]), **inspect_group(adt, names[mid:])}
    found = {name: set() for name in ("T000", *names)}
    if not n or len(rows) != n:
        raise TableFailure("DD03L 回應不完整。")
    for item in rows:
        name, field = item["TABNAME"].strip(), item["FIELDNAME"].strip()
        if name not in found or not field:
            raise TableFailure("DD03L 回應範圍不符。")
        found[name].add(field)
    if "MANDT" not in found["T000"]:
        raise TableFailure("無法確認 DD03L 的可用性。")
    return found


class NotApplicable(TableFailure):
    """字典已核對或產品規則明確排除。連線、權限或查詢失敗不屬於此狀態。"""


def required_fields(spec):
    required = set(spec.keys)
    if spec.client_field:
        required.add(spec.client_field)
    if spec.dated:
        required.update(("DATAB", "DATBI"))
    if spec.table == "/SCWM/TMAPSTLOC":
        required.update(("LOGSYS", "LGNUM"))
    # 只辨識程式清單既有的等值與 LIKE 條件，絕不因缺欄而放寬來源範圍。
    required.update(re.findall(r"\b([A-Z0-9_]+)\s*(?==|(?:NOT )?LIKE\b|>=|<=|<>)", spec.predicate))
    return required


class Plan:
    def __init__(self, system, fields=None, notice=""):
        self.system = system
        self.fields = fields
        self.notice = notice

    @classmethod
    def inspect(cls, adt, system, specs, progress):
        batches = list(groups(sources(specs, system)))
        found = {}
        try:
            for i, names in enumerate(batches, 1):
                progress(0, f"{system['label']}　核對資料表與欄位 {i}/{len(batches)}")
                found.update(inspect_group(adt, names))
        except TableFailure:
            # 查不到字典時仍可使用固定清單。既有的回應欄位、Client 與批次驗證全部保留。
            return cls(system, None, "未能完整讀取 DD03L，改用固定欄位。請核對字典權限和未取得的表。")
        return cls(system, found)

    def project(self, spec, *, auxiliary=False):
        """僅縮減既有投影。識別鍵、Client、分頁、日期及查詢條件不可省略。"""
        table = spec.table
        reason = version_skip(self.system, table)
        if reason:
            raise NotApplicable(reason)
        if self.fields is None:
            return spec, []
        available = self.fields.get(table)
        if available is None:
            raise TableFailure(f"{table} 不在本次字典核對範圍。")
        if not available:
            raise NotApplicable(f"目前系統的 DD03L 找不到 {table} 的有效欄位。")
        missing = required_fields(spec) - available
        if missing:
            raise TableFailure(f"{table} 缺少必要欄位 {'、'.join(sorted(missing))}，未執行查詢。")
        if not spec.client_field and "MANDT" in available:
            raise TableFailure(f"{table} 的用戶端欄位和查詢定義不符。")
        if table == "/SCWM/TMAPSTLOC" and "LOGSYS" not in self.fields["T000"]:
            raise TableFailure("T000 缺少 LOGSYS，無法安全核對 EWM 的來源系統。")

        retained = set(available)
        text = spec.text
        if text and not spec.auxiliary_fields:
            source, label = text.split()
            target = self.fields.get(source, set())
            # 文字表或聯結鍵無法使用時只取主檔，不改用不同語言或刪減聯結條件。
            if {label, "SPRAS", *spec.keys}.issubset(target) and (
                    not spec.client_field or {"MANDT", "CLIENT"}.intersection(target)):
                retained.add(label)
            else:
                retained.discard(label)
                text = ""
        omitted = [f for f in spec.source_fields if f not in retained]
        if not omitted:
            return spec, []
        if auxiliary:
            # 中心說明及單位長短文可分別取得。其餘單值對照缺欄時交由原文字備援處理。
            optional = {"CSKT": {"KTEXT", "LTEXT"}, "CEPCT": {"KTEXT", "LTEXT"},
                        "CSLT": {"KTEXT", "LTEXT"}, "T006A": {"MSEHT", "MSEHL"}}.get(table, set())
            if not set(omitted) <= optional or not optional.intersection(available):
                raise TableFailure(f"{table} 缺少對照欄位 {'、'.join(omitted)}。")
        columns = " ".join(f"{k}={v}" for k, v in spec.fields.items() if k not in omitted)
        return replace(spec, columns=columns, text=text), omitted
