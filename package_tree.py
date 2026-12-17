"""本機套件瀏覽器。套件歸屬以 DEVCLASS 為準，子套件只採用 PARENTCL。"""
from __future__ import annotations

from collections import defaultdict

from connection import Failure
from relations import COLUMNS, identifier
from source_targets import repository_candidate
from storage import DiskRows

# 只有實際存在的分類會出現在樹中。未知種類保留 SAP 原碼，不把它當成程式。
TYPES = {
    "TABL": ("字典物件", "資料表或結構（待分類）"),
    "TTYP": ("字典物件", "表格類型"),
    "DTEL": ("字典物件", "資料元素"),
    "DOMA": ("字典物件", "網域"),
    "VIEW": ("字典物件", "檢視"),
    "SHLP": ("字典物件", "搜尋輔助說明"),
    "ENQU": ("字典物件", "鎖定物件"),
    "DDLS": ("字典物件", "資料定義（Data Definitions）"),
    "DDLX": ("字典物件", "中繼資料延伸"),
    "DCLS": ("字典物件", "存取控制"),
    "TYPE": ("字典物件", "類型群組"),
    "CLAS": ("類別程式庫", "類別"),
    "INTF": ("類別程式庫", "介面"),
    "PROG": ("程式", ""),
    "FUGR": ("功能群組", ""),
    "FUNC": ("函式模組", ""),
    "TRAN": ("交易", ""),
    "MSAG": ("訊息類別", ""),
    "APLO": ("應用程式日誌物件", ""),
    "SUSH": ("權限預設值", ""),
    "SUSO": ("權限物件", ""),
    "SUSC": ("權限物件類別", ""),
    "VKOI": ("條件表資訊結構", ""),
    "VKOS": ("條件表", ""),
    "ENHO": ("增強", "增強實作"),
    "ENHS": ("增強", "增強點"),
    "ENHC": ("增強", "複合增強實作"),
    "ENSC": ("增強", "複合增強點"),
    "SXCI": ("增強", "傳統 BAdI 實作"),
    "SXSD": ("增強", "傳統 BAdI 定義"),
    "CMOD": ("增強", "CMOD 專案"),
    "SMOD": ("增強", "SMOD 增強"),
    "SSFO": ("表單", "Smart Forms"),
    "SSST": ("表單", "Smart Styles"),
    "FORM": ("表單", "SAPscript"),
    "SFPF": ("表單", "Adobe Forms"),
    "SFPI": ("表單", "表單介面"),
    "SOBJ": ("傳輸物件定義", ""),
    "DEVC": ("套件定義", ""),
}
REGISTRY = {
    "TRANSP": "資料庫表格", "POOL": "資料庫表格", "CLUSTER": "資料庫表格",
    "INTTAB": "結構", "APPEND": "附加結構", "VIEW": "檢視",
}
ORDER = ("字典物件", "類別程式庫", "程式", "功能群組", "函式模組", "INCLUDE", "交易",
         "訊息類別", "應用程式日誌物件", "權限預設值", "權限物件", "權限物件類別",
         "條件表資訊結構", "條件表", "增強", "表單", "傳輸物件定義", "套件定義", "其他物件")
DICTIONARY = ("資料庫表格", "表格類型", "結構", "附加結構", "資料表或結構（待分類）", "資料元素",
              "網域", "檢視", "搜尋輔助說明", "鎖定物件", "資料定義（Data Definitions）")


def _records(rows, positions):
    return rows.pick(positions) if isinstance(rows, DiskRows) else [rows[n] for n in positions]


def _lookup(view, table, field, keys):
    """按套件中真正出現的名稱批次查找，不為每個物件開一次 SQLite。"""
    if not keys:
        return {}
    rows = view.rows(table)
    if not isinstance(rows, DiskRows):
        return {r[field]: r for r in rows if r.get(field) in keys}
    positions = []
    values = list(keys)
    for n in range(0, len(values), 400):
        positions.extend(rows.first_matches(field, values[n:n+400]).values())
    return {row[field]: row for row in rows.pick(positions)} if positions else {}


def _part_status(view, table):
    part = view.data.get(table)
    if not part or not part.get("time"):
        return "尚未擷取"
    if part.get("error"):
        return "未取得"
    if part.get("cut"):
        return "僅部分資料"
    return ""


def package_tree(view, args, *, alias=None):
    """僅接受快照內有效的套件欄位位置，代碼或 SQL 不由用戶端指定。"""
    table, field, pos = (args.get(k) for k in ("table", "field", "pos"))
    if (not view.snap or not isinstance(table, str) or not isinstance(field, str)
            or COLUMNS.get((table, field)) != "DEVCLASS" or type(pos) is not int
            or not 0 <= pos < len(view.rows(table))):
        raise Failure("套件連結已失效，請回到套件清單重新選取。")
    package = view.rows(table)[pos].get(field)
    if not package:
        raise Failure("此列沒有套件代碼。")
    masked = bool(view.snap.get("masked"))
    # 只對照已知的固定型別碼。遮蔽時不還原或傳出物件名稱、說明、程式碼目標。
    known = {alias("OBJECT", k): k for k in TYPES} if masked and alias else {}
    reg = {alias("TABCLASS", k): v for k, v in REGISTRY.items()} if masked and alias else REGISTRY

    def packages(column, value):
        if not value:
            return []
        positions = view.links.positions("TDEVC", column, value)
        return [(row, identifier("TDEVC", "DEVCLASS", n)) for n, row in
                zip(positions, _records(view.rows("TDEVC"), positions))]

    def package_link(row, ref):
        return dict(name=row["DEVCLASS"], ref=ref, text="" if masked else row.get("CTEXT", ""))

    master = packages("DEVCLASS", package)
    head = master[0][0] if master else {}
    higher = head.get("PARENTCL")
    parent = None
    if higher and higher != package:
        original = packages("DEVCLASS", higher)
        parent = package_link(*original[0]) if original else dict(name=higher, ref=None, text="")
    children = [package_link(row, ref) for row, ref in packages("PARENTCL", package)
                if row.get("DEVCLASS") and row["DEVCLASS"] != package]
    children.sort(key=lambda child: child["name"].casefold())
    positions = view.links.positions("TADIR", "DEVCLASS", package)
    records = _records(view.rows("TADIR"), positions)
    alerts = []
    for t in ("TADIR", "TDEVC"):
        if problem := _part_status(view, t):
            alerts.append(f"{t} {problem}。")
    if not master and not _part_status(view, "TDEVC"):
        alerts.append("套件定義不在快照內，依物件目錄的套件指派顯示。")
    if higher == package:
        alerts.append("上層套件指向自己，請核對套件指派。")
    if any(item["name"] == higher for item in children):
        alerts.append("套件間有循環指派，請核對上層套件。")
    by_type = defaultdict(set)
    if not masked:
        for obj in records:
            by_type[obj["OBJECT"]].add(obj["OBJ_NAME"])
    programs = by_type["PROG"]
    directory = _lookup(view, "TRDIR", "NAME", programs)
    titles = _lookup(view, "TRDIRT", "NAME", programs)
    transactions = _lookup(view, "TSTCT", "TCODE", by_type["TRAN"])
    appends = _lookup(view, "DD02L", "TABNAME", by_type["TABL"])
    missing = {k for k in programs if not directory.get(k, {}).get("SUBC")}
    included = _lookup(view, "D010INC", "INCLUDE", missing)
    if programs and (issue := _part_status(view, "TRDIR")):
        alerts.append(f"TRDIR {issue}，部分程式類型待確認。")

    groups = defaultdict(lambda: defaultdict(list))
    unknown = 0
    for n, row in zip(positions, records):
        name = row["OBJ_NAME"]
        obj = known.get(row["OBJECT"], "") if masked else row["OBJECT"]
        group, folder = TYPES.get(obj, ("其他物件", row["OBJECT"]))
        title = "" if masked else row.get("OBJ_TEXT", "")
        subtype = ""
        if obj == "TABL":
            folder = reg.get(row.get("TABCLASS", ""), "")
            if not folder and name in appends:
                folder = "附加結構"
            if not folder:
                folder = TYPES["TABL"][1]
                unknown += 1
        elif obj == "PROG":
            subtype = directory.get(name, {}).get("SUBC", "")
            if subtype == "I" or name in included:
                group = "INCLUDE"
            elif not subtype:
                folder = "類型待確認"
            title = titles.get(name, {}).get("TEXT") or title
        elif obj == "TRAN":
            title = transactions.get(name, {}).get("TTEXT") or title
        elif obj == "DEVC" and name == package and not masked:
            title = head.get("CTEXT") or title
        groups[group][folder].append(dict(name=name, text=title, kind=row["OBJECT"],
                                          ref=identifier("TADIR", "OBJ_NAME", n),
                                          source=not masked and repository_candidate(obj, name, subtype)))
    if masked:
        alerts.append("去識別化檢視隱藏說明與程式碼，無法核對的物件保留在待分類項目。")
    else:
        info = view.data.get("TADIR", {})
        if "TABCLASS" in info.get("pending", ()) and not info.get("text_issue"):
            alerts.append("此快照尚未補齊字典類別與說明。請更新「客製與增強」一次。")
        elif unknown:
            alerts.append(f"有 {unknown:,} 個字典物件缺少明確類別，列入「資料表或結構（待分類）」。")
        for t in ("TADIR", "TDEVC"):
            if issue := view.data.get(t, {}).get("text_issue"):
                alerts.append(issue)
    tree = []
    for group in ORDER:
        if group not in groups:
            continue
        folders = []
        for label, leaves in sorted(groups[group].items(), key=lambda e: (
                DICTIONARY.index(e[0]) if e[0] in DICTIONARY else len(DICTIONARY), e[0])):
            leaves.sort(key=lambda item: (item["name"].casefold(), item["kind"]))
            folders.append(dict(label=label, items=leaves))
        tree.append(dict(label=group, folders=folders, count=sum(len(f["items"]) for f in folders)))
    return dict(name=package, text="" if masked else head.get("CTEXT", ""), parent=parent,
                children=children, groups=tree, count=len(records), alerts=alerts, masked=masked,
                status=_part_status(view, "TADIR"), time=view.data.get("TADIR", {}).get("time", ""))

