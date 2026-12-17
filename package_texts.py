"""僅於確認更新「客製與增強」時，批次補套件及物件的文字與 DDIC 類別。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

from catalog import Spec
from connection import Failure, TableFailure


def read_directory(adt, spec):
    """先收 Y/Z 名稱，再補套件內的其他名稱，保留 40 字元物件鍵的續讀空間。"""
    head = "PGMID = 'R3TR' AND DELFLAG = ' ' AND "
    branches = [head + "( OBJ_NAME LIKE 'Y%' OR OBJ_NAME LIKE 'Z%' )"]
    # 每支 SQL 排除同字首的大宗資料。另一個 Y/Z 字首已在首批收錄，在本機排除。
    branches.extend(head + f"DEVCLASS LIKE '{letter}%' AND OBJ_NAME NOT LIKE '{letter}%'"
                    for letter in ("Y", "Z"))
    # 原查詢的總數必須等於分批結果。若手動設了上限，仍只採計該上限內的資料。
    base = spec.sql(adt.cfg)
    total = adt.total = adt._count(base)
    target = min(adt.cfg.limit or total, total)
    rows = []
    if adt.on_batch:
        adt.on_batch(0, total)
    def progress(done, _total):
        if adt.on_batch and done:
            adt.on_batch(done, target)

    for i, predicate in enumerate(branches):
        if len(rows) >= target:
            break
        batch, _ = adt._read_rows(replace(spec, predicate=predicate), auxiliary=True,
                                  progress=progress if not i else None)
        if i:
            batch = [r for r in batch if not r["OBJ_NAME"].startswith(("Y", "Z"))]
        if target == total and len(batch) > target - len(rows):
            raise Failure("TADIR 套件目錄筆數有變動，請重新更新。")
        rows.extend(batch[:target - len(rows)])
        if adt.on_batch:
            adt.on_batch(len(rows), target)
    if len(rows) != target or adt._count(base) != total:
        raise Failure("TADIR 套件目錄筆數有變動，請重新更新。")
    return rows, target < total


# 物件種類、文字表、名稱、語言、說明、是否只查有效版本、是否有版本號。
# 表名與投影是固定白名單。套件、搜尋字串和物件名稱均不會被插入 SQL。
SOURCES = (
    (("TABL",), "DD02T", "TABNAME", "DDLANGUAGE", "DDTEXT", True, True),
    (("VIEW", "ENQU"), "DD25T", "VIEWNAME", "DDLANGUAGE", "DDTEXT", True, True),
    (("DTEL",), "DD04T", "ROLLNAME", "DDLANGUAGE", "DDTEXT", True, True),
    (("DOMA",), "DD01T", "DOMNAME", "DDLANGUAGE", "DDTEXT", True, True),
    (("TTYP",), "DD40T", "TYPENAME", "DDLANGUAGE", "DDTEXT", True, False),
    (("SHLP",), "DD30T", "SHLPNAME", "DDLANGUAGE", "DDTEXT", True, False),
    (("CLAS", "INTF"), "SEOCLASSTX", "CLSNAME", "LANGU", "DESCRIPT", False, False),
    (("FUGR",), "TLIBT", "AREA", "SPRAS", "AREAT", False, False),
    (("PROG",), "TRDIRT", "NAME", "SPRSL", "TEXT", False, False),
    (("TRAN",), "TSTCT", "TCODE", "SPRSL", "TTEXT", False, False),
)
PACKAGE_TEXT = (("DEVC",), "TDEVCT", "DEVCLASS", "SPRAS", "CTEXT", False, False)


def auxiliary(table, key, label, *, field="", lang="", active=False, version=False):
    # 每一來源的其他主鍵已固定，排序與續讀只需唯一名稱。
    terms = [f"( {key} LIKE 'Y%' OR {key} LIKE 'Z%' )"]
    fields = [key, label]
    if active:
        terms.append("AS4LOCAL = 'A'")
    if version:
        terms.append("AS4VERS = '0000'")
    if field:
        terms.append(f"{field} = '{lang}'")
        fields.append(field)
    return Spec("AB", table, "套件結構補充", key,
                " ".join(f"{f}={f}" for f in fields), "", client="",
                predicate=" AND ".join(terms))


def supplement(adt, spec, rows):
    """按目錄名稱交集補文字。單一文字表未授權不會使整份目錄失效。"""
    package = spec.table == "TDEVC"
    column = "CTEXT" if package else "OBJ_TEXT"
    key = "DEVCLASS" if package else "OBJ_NAME"
    by_type = defaultdict(dict)
    for row in rows:
        row.update(dict.fromkeys(spec.auxiliary_fields, ""))
        by_type["DEVC" if package else row["OBJECT"]][row[key]] = row
    issues = []

    def read(source, target, language_field="", language=""):
        try:
            result, cut = adt._read_rows(source, auxiliary=True)
            if language_field:
                allowed = {language, adt.cfg.language if language == adt.cfg.text_language else "EN"}
                if any(row[language_field] not in allowed for row in result):
                    raise TableFailure("文字語言與設定不符。")
            if cut:
                issues.append(source.table + " 只取得部分資料。")
                adt.text_pending.add(target)
            return result
        except TableFailure:
            adt.text_pending.add(target)
            issues.append(source.table + " 未取得，請核對版本及授權。")
            return None

    if "TABL" in by_type:
        source = auxiliary("DD02L", "TABNAME", "TABCLASS", active=True, version=True)
        for item in read(source, "TABCLASS") or ():
            target = by_type["TABL"].get(item["TABNAME"])
            if target:
                target["TABCLASS"] = item["TABCLASS"]
    for kinds, table, name, field, label, active, version in ((PACKAGE_TEXT,) if package else SOURCES):
        relevant = [by_type[kind] for kind in kinds if kind in by_type]
        if not relevant:
            continue
        # 程式、交易的登入語言文字已有專屬表，只在目錄保留必要的英文備援。
        if table in ("TRDIRT", "TSTCT"):
            languages = [] if adt.cfg.text_language == "E" else ["E"]
        else:
            languages = list(dict.fromkeys((adt.cfg.text_language, "E")))
        for language in languages:
            if not any(not row[column] for group in relevant for row in group.values()):
                break
            source = auxiliary(table, name, label, field=field, lang=language, active=active, version=version)
            items = read(source, column, field, language)
            if items is None:
                break
            for item in items:
                if not item[label]:
                    continue
                for group in relevant:
                    found = group.get(item[name])
                    if found and not found[column]:
                        found[column] = item[label]
    adt.text_issue = " ".join(dict.fromkeys(issues))

