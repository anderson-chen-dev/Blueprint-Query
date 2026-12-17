"""手冊主題、交易碼與本機設定交叉比對。任何操作說明都不執行。"""
import json
import re

from guide_data import DOCUMENTS, TOPICS
from relations import COLUMNS, identifier
from storage import DiskRows

LEVELS = {"direct": "直接對應", "partial": "部分核對", "step": "操作說明"}
# 先找專屬定義，再找物件目錄及被增強的程式。技術名稱相符不代表實際執行。
SOURCES = (
    ("ENHHEADER", "ENHNAME"), ("BADIIMPL_ENH", "BADI_IMPL"),
    ("SXC_ATTR", "IMP_NAME"), ("SXC_EXIT", "EXIT_NAME"), ("SXS_ATTR", "EXIT_NAME"),
    ("MODACT", "MEMBER"), ("MODSAP", "NAME"), ("MODSAP", "MEMBER"),
    ("TRDIR", "NAME"), ("D010INC", "INCLUDE"), ("ENHINCINX", "PROGRAMNAME"),
    ("ENHOBJ", "OBJ_NAME"), ("ENHOBJ", "MAIN_NAME"), ("BADI_MAIN", "BADI_NAME"),
    ("BADI_IMPL", "CLASS_NAME"), ("SXC_CLASS", "IMP_CLASS"), ("TADIR", "OBJ_NAME"),
)


def object_index(view, terms):
    matches = {}
    if not terms:
        return matches
    for table, column in SOURCES:
        if (table, column) not in COLUMNS:
            continue
        rows = view.rows(table)
        if isinstance(rows, DiskRows):
            results = rows.first_matches(column, terms)
        else:
            results = {}
            for pos, row in enumerate(rows):
                if row[column] in terms:
                    results.setdefault(row[column], pos)
        for value, pos in results.items():
            matches.setdefault(value, []).append(identifier(table, column, pos))
    return matches


def local_names(path):
    """只讀目前連線的選用索引。格式異常時仍提供通用主題。"""
    if path is None:
        return {}, ""
    try:
        if path.stat().st_size > 1024 * 1024:
            raise ValueError
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
        known = {f"{e[0]}:{e[1]}" for e in TOPICS}
        if not isinstance(obj, dict) or not obj.keys() <= known:
            raise ValueError
        for values in obj.values():
            if (not isinstance(values, list) or len(values) > 100
                    or any(not isinstance(v, str) or not re.fullmatch(r"[a-zA-Z0-9_/()+~.=\-]{1,120}", v)
                           for v in values)):
                raise ValueError
        return obj, ""
    except FileNotFoundError:
        return {}, ""
    except (OSError, ValueError, RecursionError):
        return {}, "專案參考索引無法讀取。通用設定主題仍可查詢。"


def reference(view, source=None):
    if getattr(view, "guide", None) is not None:
        return view.guide
    visible = bool(view.snap and not view.snap["masked"])
    extra, issue = local_names(source) if visible else ({}, "")
    topics = [(src, n, kind, title, tables, codes, extra.get(f"{src}:{n}", names))
              for src, n, kind, title, tables, codes, names in TOPICS]
    terms = {k for entry in topics for k in entry[-1]} if visible else set()
    matched = object_index(view, terms)
    entries = []
    for src, n, kind, title, tables, codes, names in topics:
        if view.system.get("family") == "ecc":
            # 保留原手冊列出的 S/4 資料來源及其略過狀態，並列出 ECC 可查的實際設定。
            alternatives = {"FINSC_LEDGER": "T881", "FINSC_LD_CMP": "T882G"}
            tables = [alternatives[t] for t in tables if t in alternatives] + list(tables)
        entries.append(dict(source=src, number=n, kind=kind, title=title, tables=tables, codes=codes,
                            objects=[dict(name=k, refs=matched.get(k, [])) for k in names] if visible else []))
    view.guide = dict(documents=DOCUMENTS, kinds=LEVELS, entries=entries,
                      visible=visible, issue=issue, compared=len(terms), found=len(matched))
    return view.guide
