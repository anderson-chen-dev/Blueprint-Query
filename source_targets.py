"""從目前快照的 ABAP 目錄解析可選的程式碼物件。這裡不存取 SAP。"""
from __future__ import annotations

import re

from storage import DiskRows


SOURCE_TABLES = frozenset("""
    TADIR TRDIR TRDIRT TSTC TSTCT ENLFDIR TFDIR D010INC
    ENHHEADER ENHOBJ ENHINCINX ENHCOMPHEADER ENHCOMPCHILDENH ENHCOMPCHILDCOMP
    ENHSPOTHEADER ENHSPOTOBJ ENHSPOTCOMPHEAD ENHSPOTCOMPSPOT ENHSPOTCOMPCOMP
    BADIIMPL_ENH BADI_IMPL BADI_MAIN BADI_SPOT BADI_FILTER
    SXC_ATTR SXC_EXIT SXC_CLASS SXS_ATTR SXS_INTER
    MODATTR MODACT MODSAP TBE24 TBE34 TPS34
""".split())

_CUSTOM = re.compile(r"(?:[YZ]|/[A-Z0-9_]+/)[A-Z0-9_-]+")
_GROUP = re.compile(r"(?:/[A-Z0-9_]+/)?[A-Z0-9_]+")
_POOL = re.compile(r"(/[A-Z0-9_]+/)?SAPL([A-Z0-9_]+)")
_GENERATED = re.compile(r"(?:/[A-Z0-9_]+/)?[A-Z0-9_]+[A-Z0-9_=]*=[A-Z0-9_=]*")


def _custom(name):
    return isinstance(name, str) and len(name) <= 40 and bool(_CUSTOM.fullmatch(name))


_REPOSITORY_KINDS = frozenset("PROG CLAS INTF ENHO ENHC ENHS ENSC FUGR FUNC SXCI SXSD TRAN".split())


def repository_candidate(kind, name, subtype=""):
    """先排除不支援的種類及名稱。需跨表查找的實作留到點選時才解析。"""
    return (kind in _REPOSITORY_KINDS and _custom(name)
            and (kind != "PROG" or subtype in ("", "I", "1", "M", "S")))


def _pool_group(program):
    # TFDIR.INCLUDE 是編號。完整函式群組可從 SAPL<群組> 或 /命名空間/SAPL<群組> 還原。
    match = _POOL.fullmatch(program)
    return (match[1] or "") + match[2] if match else ""


class _Sources:
    def __init__(self, view):
        self.view = view
        self.found = {}

    def match(self, table, field, value):
        if not value:
            return ()
        # View.links 的記憶體索引按快照共用。SQLite 先找位置，再按批取回符合的列。
        ids = self.view.links.positions(table, field, value)
        if not ids:
            return ()
        rows = self.view.rows(table)
        return rows.pick(ids) if isinstance(rows, DiskRows) else (rows[i] for i in ids)

    def add(self, kind, name, via, group="", *, generated=False):
        if not _custom(name) and not (generated and name and len(name) <= 40 and _GENERATED.fullmatch(name)):
            return
        if kind == "function" and not (group and len(group) <= 26 and _GROUP.fullmatch(group)):
            return
        self.found.setdefault((kind, name, group), dict(kind=kind, name=name, group=group, via=via))

    def program(self, name, via, subc=""):
        if not _custom(name):
            return
        if not subc:
            subc = next((r.get("SUBC") for r in self.match("TRDIR", "NAME", name)), "")
        if subc == "I" or (not subc and any(self.match("D010INC", "INCLUDE", name))):
            self.add("include", name, via)
        elif subc in ("", "1", "M", "S"):
            self.add("program", name, via)

    def transaction(self, tcode):
        for row in self.match("TSTC", "TCODE", tcode):
            self.program(row.get("PGMNA"), "交易啟動程式 · TSTC")

    def function(self, name, via, group=""):
        if not _custom(name):
            return
        if not group:
            group = next((r["AREA"] for r in self.match("ENLFDIR", "FUNCNAME", name) if r.get("AREA")), "")
        if not group:
            group = next((_pool_group(r["PNAME"]) for r in self.match("TFDIR", "FUNCNAME", name)
                          if r.get("PNAME")), "")
        self.add("function", name, via, group)

    def function_group(self, group):
        if not _custom(group):
            return
        for row in self.match("ENLFDIR", "AREA", group):
            self.function(row.get("FUNCNAME"), "群組成員 · ENLFDIR", group)
        prefix, _, base = group.rpartition("/")
        program = (prefix + "/" if prefix else "") + "SAPL" + base
        for row in self.match("TFDIR", "PNAME", program):
            self.function(row.get("FUNCNAME"), "群組成員 · TFDIR", group)

    def enhancement_include(self, row):
        # PROGRAMNAME 與 ENHOBJ.OBJ_NAME 指向被增強的物件，不能代替實作。
        name = row.get("ENHINCLUDE")
        if (_custom(row.get("ENHNAME")) and row.get("VERSION", "A") == "A"
                and name and name != row.get("PROGRAMNAME")):
            self.add("include", name, "增強實作 Include · ENHINCINX", generated=True)

    def implementation(self, row):
        if _custom(row.get("ENHNAME")):
            self.add("class", row.get("CLASS_NAME"), "BAdI 實作類別 · BADI_IMPL")

    def assigned_implementation(self, row):
        # 同一增強可能有多個 BAdI。從指定的實作列進入時，不能帶出兄弟實作。
        if not row.get("BADI_IMPL"):
            return
        for impl in self.match("BADI_IMPL", "ENHNAME", row.get("ENHNAME")):
            if (impl.get("BADI_IMPL") == row["BADI_IMPL"]
                    and (not row.get("BADI_NAME") or impl.get("BADI_NAME") == row["BADI_NAME"])):
                self.implementation(impl)

    def enhancement(self, name):
        if not _custom(name):
            return
        for impl in self.match("BADI_IMPL", "ENHNAME", name):
            self.implementation(impl)
        for item in self.match("ENHINCINX", "ENHNAME", name):
            self.enhancement_include(item)
        for attr in self.match("SXC_ATTR", "MIG_ENHNAME", name):
            self.classic_classes(attr.get("IMP_NAME"))

    def definition(self, name):
        for impl in self.match("BADI_IMPL", "BADI_NAME", name):
            self.implementation(impl)

    def spot(self, name):
        for assignment in self.match("BADIIMPL_ENH", "SPOTNAME", name):
            self.assigned_implementation(assignment)
        for definition in self.match("BADI_SPOT", "ENHSPOTNAME", name):
            self.definition(definition.get("BADI_NAME"))

    def composite(self, root, *, spot=False):
        # 只沿子物件展開。共用子樹或異常環狀指派均只走訪一次。
        if spot:
            key, branches, leaves, child = "ENHSPOTCOMPOSITE", "ENHSPOTCOMPCOMP", "ENHSPOTCOMPSPOT", "CHILDSPOT"
        else:
            key, branches, leaves, child = "ENHCOMPOSITE", "ENHCOMPCHILDCOMP", "ENHCOMPCHILDENH", "CHILDENH"
        pending, seen, names = [root], set(), {}
        while pending:
            name = pending.pop()
            if not _custom(name) or name in seen:
                continue
            seen.add(name)
            for row in self.match(leaves, key, name):
                if row.get("VERSION", "A") == "A":
                    names[row.get(child)] = None
            pending.extend(row.get("CHILDCOMPOSITE") for row in self.match(branches, key, name)
                           if row.get("VERSION", "A") == "A")
        for name in names:
            self.spot(name) if spot else self.enhancement(name)

    def classic_classes(self, name, interface=""):
        for row in self.match("SXC_CLASS", "IMP_NAME", name):
            if not interface or row.get("INTER_NAME") == interface:
                self.add("class", row.get("IMP_CLASS"), "傳統 BAdI 實作類別 · SXC_CLASS")

    def classic(self, name):
        if not _custom(name):
            return
        self.classic_classes(name)
        for attr in self.match("SXC_ATTR", "IMP_NAME", name):
            self.enhancement(attr.get("MIG_ENHNAME"))

    def classic_exit(self, name, interface=""):
        implementations = dict.fromkeys(r.get("IMP_NAME") for r in self.match("SXC_EXIT", "EXIT_NAME", name))
        for impl in implementations:
            self.classic_classes(impl, interface)

    def cmod(self, row):
        self.classic(row.get("BADI_IMP"))
        for part in self.match("MODSAP", "NAME", row.get("MEMBER")):
            self.function(part.get("MEMBER"), "增強元件函式 · MODSAP")

    def repository(self, row):
        name, obj = row.get("OBJ_NAME"), row.get("OBJECT")
        if not repository_candidate(obj, name):
            return
        if obj == "PROG":
            self.program(name, "程式目錄 · TADIR")
        elif obj in ("CLAS", "INTF"):
            self.add("class" if obj == "CLAS" else "interface", name, "物件目錄 · TADIR")
        elif obj == "FUNC":
            self.function(name, "函式目錄 · TADIR")
        else:
            resolver = {"FUGR": self.function_group, "TRAN": self.transaction,
                        "ENHO": self.enhancement, "ENHC": self.composite, "ENHS": self.spot,
                        "SXCI": self.classic, "SXSD": self.classic_exit}.get(obj)
            if resolver:
                resolver(name)
            elif obj == "ENSC":
                self.composite(name, spot=True)

    def resolve(self, table, row):
        if table.startswith("ENH") and row.get("VERSION", "A") != "A":
            return
        if table == "TADIR":
            self.repository(row)
        elif table in ("TRDIR", "TRDIRT"):
            self.program(row.get("NAME"), "程式目錄 · TRDIR", row.get("SUBC", ""))
        elif table == "D010INC":
            self.add("include", row.get("INCLUDE"), "客製 Include · D010INC")
        elif table == "TSTC":
            self.program(row.get("PGMNA"), "交易啟動程式 · TSTC")
        elif table == "TSTCT":
            self.transaction(row.get("TCODE"))
        elif table in ("ENLFDIR", "TFDIR"):
            group = row.get("AREA") or _pool_group(row.get("PNAME", ""))
            self.function(row.get("FUNCNAME"), "函式模組 · " + table, group)
        elif table in ("ENHHEADER", "ENHOBJ", "ENHCOMPCHILDENH"):
            self.enhancement(row.get("CHILDENH") or row.get("ENHNAME"))
        elif table == "ENHINCINX":
            self.enhancement_include(row)
        elif table in ("ENHCOMPHEADER", "ENHCOMPCHILDCOMP"):
            self.composite(row.get("CHILDCOMPOSITE") or row.get("ENHCOMPOSITE"))
        elif table in ("ENHSPOTHEADER", "ENHSPOTOBJ", "ENHSPOTCOMPSPOT"):
            self.spot(row.get("CHILDSPOT") or row.get("ENHSPOT"))
        elif table in ("ENHSPOTCOMPHEAD", "ENHSPOTCOMPCOMP"):
            self.composite(row.get("CHILDCOMPOSITE") or row.get("ENHSPOTCOMPOSITE"), spot=True)
        elif table == "BADIIMPL_ENH":
            self.assigned_implementation(row)
        elif table == "BADI_IMPL":
            self.implementation(row)
        elif table in ("BADI_MAIN", "BADI_SPOT", "BADI_FILTER"):
            self.definition(row.get("BADI_NAME"))
            if table == "BADI_MAIN":
                self.add("interface", row.get("INTERFACE_NAME"), "BAdI 介面 · BADI_MAIN")
                self.add("class", row.get("DEFAULT_CLASS"), "BAdI 預設類別 · BADI_MAIN")
        elif table in ("SXC_ATTR", "SXC_EXIT"):
            self.classic(row.get("IMP_NAME"))
        elif table == "SXC_CLASS":
            self.add("class", row.get("IMP_CLASS"), "傳統 BAdI 實作類別 · SXC_CLASS")
        elif table in ("SXS_ATTR", "SXS_INTER"):
            self.classic_exit(row.get("EXIT_NAME"), row.get("INTER_NAME", ""))
            self.add("interface", row.get("INTER_NAME"), "傳統 BAdI 介面 · SXS_INTER")
        elif table == "MODATTR":
            for mapping in self.match("MODACT", "NAME", row.get("NAME")):
                self.cmod(mapping)
        elif table == "MODACT":
            self.cmod(row)
        elif table == "MODSAP":
            self.function(row.get("MEMBER"), "增強元件函式 · MODSAP")
        elif table == "TBE24":
            for source in ("TBE34", "TPS34"):
                for mapping in self.match(source, "PRDKT", row.get("PRDKT")):
                    self.function(mapping.get("FUNCT"), "BTE 客戶函式 · " + source)
        elif table in ("TBE34", "TPS34"):
            self.function(row.get("FUNCT"), "BTE 客戶函式 · " + table)


def targets(view, table, row):
    """只解析伺服器由快照定位的資料列。缺乏有效關聯時不猜測物件名稱。"""
    if table not in SOURCE_TABLES or not row or not view.snap or view.snap.get("masked"):
        return []
    result = _Sources(view)
    result.resolve(table, row)
    return list(result.found.values())
