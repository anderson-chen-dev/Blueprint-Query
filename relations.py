"""SAP 代碼導覽。以當前快照的表、欄位及列位置做書籤，網址不放原始值。"""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from catalog import ALL_BY_TABLE as BY_TABLE
from connection import Failure
from storage import DiskRows


# 同碼不一定同義，例如 ERP 與 EWM 的 LGNUM、銷售與生產的 AUART。
PRIMARY = {
    "BUKRS": "T001", "RCOMP": "T880", "WAERS": "TCURC", "PERIV": "T009",
    "KTOPL": "T004", "KKBER": "T014", "KOKRS": "TKA01", "GSBER": "TGSB", "ERKRS": "TKEB",
    "KOSTL": "CSKS", "PRCTR": "CEPC", "SEGMENT": "FAGL_SEGM", "LSTAR": "CSLA",
    "FKBER": "TFKB", "WERKS": "T001W", "BWKEY": "T001K", "LGORT": "T001L",
    "EKORG": "T024E", "EKGRP": "T024", "VKORG": "TVKO", "VTWEG": "TVTW",
    "SPART": "TSPA", "VKBUR": "TVBUR", "VKGRP": "TVKGR", "VSTEL": "TVST",
    "AUART": "TVAK", "LFART": "TVLK", "FKART": "TVFK", "BLART": "T003",
    "BSCHL": "TBSL", "AFAPL": "T093", "AFABER": "T093", "LGNUM": "T300",
    "DISMM": "T438A", "DISPO": "T024D", "FEVOR": "T024F", "MTART": "T134",
    "BSART": "T161", "BWART": "T156", "ZTERM": "T052", "MWSKZ": "T007A",
}
PRIMARY.update({
    "OPVAR": "T010O", "FSTVA": "T004V", "KURST": "TCURV", "RLDNR": "FINSC_LEDGER",
    "LAND1": "T005", "ANLKL": "ANKA", "KTOGR": "T095A", "AFASL": "T090NA",
    "WITHT": "T059P", "ZLSCH": "T042Z", "HBKID": "T012", "HKTID": "T012K",
    "KTOKD": "T077D", "KTOKK": "T077K", "KTOKS": "T077S", "BU_GROUP": "TB001",
    "KOSAR": "TKA05", "VERSN": "TKA09", "CVPROF": "TCVPROF", "STSMA": "TJ20",
    "APROF": "TKB1A", "ABSCH": "TKB5A", "URSCH": "TKB4A", "ELEHK": "TCKH4",
    "KLVAR": "TCK03", "BWVAR": "TCK05", "ABGSL": "TKKAA", "MATLED": "TCKM1",
    "ASCHEMA": "CKMLAB01", "FIENM": "TKEF", "PLPROF": "TKA50", "MSEHI": "T006",
    "BKLAS": "T025", "KKREF": "T025K", "KTOSL": "T030A", "MATKL": "T023",
    "KNTTP": "T163K", "FRGGR": "T16FG", "FRGCO": "T16FC", "FRGSX": "T16FS",
    "KALSE": "TMKE", "KALSM": "T683", "KSCHL": "T685", "KOZGF": "T682",
    "KOTABNR": "T681", "PSTYV": "TVAP", "ETTYP": "TVEP", "MTPOS": "TPTM",
    "CREDIT_SGMNT": "UKMCRED_SGM0C", "CHECK_RULE": "UKM_CHCK_RULE",
    "KTGRM": "TVKM", "KTGRD": "TVKT", "PARVW": "TPAR", "FEHGR": "TVUV", "STATG": "TVUVS",
    "LIFSP": "TVLS", "FAKSP": "TVFS", "VSBED": "TVSB", "ABGRU": "TVAG",
    "AUGRU": "TVAU", "ROUTE": "TVRO", "INCO1": "TINC", "INCOV": "TINCV",
    "TDOBJECT": "TTXOB", "TDID": "TTXID", "MTVFP": "TMVF", "PRREG": "T441R",
    "BERID": "MDLV", "PUWNR": "T439B", "BEDAE": "T459A", "BEDAR": "T459K",
    "STLAN": "T416", "CAPID": "TC04", "SFCPF": "T024F", "FTGID": "THOL",
    "TCODE": "TSTC", "DEVCLASS": "TDEVC", "FUNCNAME": "ENLFDIR",
    "ENHNAME": "ENHHEADER", "ENHSPOT": "ENHSPOTHEADER", "BADI_NAME": "BADI_MAIN",
    "BADI_IMPL": "BADIIMPL_ENH", "IMP_NAME": "SXC_ATTR", "EXIT_NAME": "SXS_ATTR",
    "ENHCOMPOSITE": "ENHCOMPHEADER", "ENHSPOTCOMPOSITE": "ENHSPOTCOMPHEAD", "PRDKT": "TBE24"
})
TARGETS = {key: (table, key) for key, table in PRIMARY.items()}
TARGETS.update({"EWM": ("/SCWM/T300", "LGNUM"), "ORDER": ("T003O", "AUART")})
TARGETS.update({"PROGRAM": ("TRDIR", "NAME"), "CMOD": ("MODATTR", "NAME"),
                "SMOD": ("MODSAP", "NAME"), "REPOSITORY": ("TADIR", "OBJ_NAME"),
                "FACTORY_CALENDAR": ("TFACD", "IDENT"), "HOLIDAY_CALENDAR": ("THOCI", "IDENT"),
                "DELIVERY_ITEM": ("TVLP", "PSTYV"), "FIN_VERSION": ("T011", "VERSN"),
                "SFCPF": ("TCO43", "CO_PRODPRF")})
ALIASES = {"PLANT": "WERKS", "STGE_LOC": "LGORT", "KKTPL": "KTOPL", "PERIV2": "PERIV",
           "ALAND": "LAND1", "CNTRY": "LAND1", "MWAER": "WAERS", "CURR": "WAERS", "STBLA": "BLART", "AFBLRT": "BLART",
           "STBSL": "BSCHL", "LFARV": "LFART", "FKARA": "FKART", "FKARV": "FKART",
           "FKARTS": "FKART", "AFABE": "AFABER", "KONTS": "SAKNR", "KONTH": "SAKNR"}
ALIASES.update({"ZBUKR": "BUKRS", "BUKRSN": "BUKRS", "KTBUKRS": "BUKRS", "SKBUKRS": "BUKRS",
                "J_1BBRANCH": "BRANCH", "PLWRK": "WERKS", "WRK02": "WERKS", "RESWK": "WERKS",
                "WERZG": "WERKS", "FCURR": "WAERS", "TCURR": "WAERS", "CURRENCY": "WAERS",
                "BWAER": "WAERS", "PCACUR": "WAERS", "LMONA": "PERIV", "DPRCT": "PRCTR",
                "VMTPO": "MTPOS", "MWSKV": "MWSKZ", "MWSKA": "MWSKZ",
                "AUARN": "AUART", "AUARV": "AUART", "LFARN": "LFART", "FKARN": "FKART",
                "ETTYV": "ETTYP", "ETTYN": "ETTYP", "LIFSK": "LIFSP", "FAKSK": "FAKSP",
                "PARGK": "PARGR", "PSTYN": "PSTYV", "CO_PRODPRF": "SFCPF",
                "KLVARP": "KLVAR", "KLVARI": "KLVAR", "VERSN_011": "FIN_VERSION",
                "FABKL": "FACTORY_CALENDAR", "HOCID": "HOLIDAY_CALENDAR",
                "PGMNA": "PROGRAM", "PGNAM": "PROGRAM", "PGNAM2": "PROGRAM",
                "PROGRAMNAME": "PROGRAM", "MASTER": "PROGRAM", "ENHINCLUDE": "PROGRAM",
                "PNAME": "PROGRAM", "FORMPOOL": "PROGRAM", "FUNCT": "FUNCNAME",
                "MIG_ENHNAME": "ENHNAME", "CHILDENH": "ENHNAME", "CHILDSPOT": "ENHSPOT",
                "SPOTNAME": "ENHSPOT", "ENHSPOTNAME": "ENHSPOT", "MIG_EXIT_NAME": "EXIT_NAME",
                "BADI_IMP": "IMP_NAME", "PARENTCL": "DEVCLASS", "IMP_CLASS": "CLASS_NAME",
                "MAIN_CRED_SGMNT": "CREDIT_SGMNT", "VTWKO": "VTWEG", "VTWKU": "VTWEG",
                "VTWAU": "VTWEG", "SPAKU": "SPART", "SPAKO": "SPART", "SPAAU": "SPART"})
SPECIAL = {
    ("T004F", "BUKRS"): "FSTVA", ("T001B", "BUKRS"): "OPVAR",
    ("T438M", "MTART"): "MRP_GROUP", ("TB030", "AUTYP"): "BP_AUTH",
    ("T011", "VERSN"): "FIN_VERSION", ("T093A", "VERSN"): "FIN_VERSION",
    ("T033", "VERSN"): "FIN_VERSION", ("TFACD", "IDENT"): "FACTORY_CALENDAR",
    ("THOC", "IDENT"): "HOLIDAY_CALENDAR", ("THOCI", "IDENT"): "HOLIDAY_CALENDAR",
    ("MODACT", "NAME"): "CMOD", ("MODATTR", "NAME"): "CMOD",
    ("MODACT", "MEMBER"): "SMOD", ("MODSAP", "NAME"): "SMOD",
    ("MODSAP", "MEMBER"): "FUNCNAME", ("D010INC", "INCLUDE"): "PROGRAM",
    ("TRDIR", "NAME"): "PROGRAM", ("TRDIRT", "NAME"): "PROGRAM",
    ("TADIR", "OBJ_NAME"): "REPOSITORY", ("ENHCOMPCHILDCOMP", "CHILDCOMPOSITE"): "ENHCOMPOSITE",
    ("ENHSPOTCOMPCOMP", "CHILDCOMPOSITE"): "ENHSPOTCOMPOSITE",
}
SECONDARY = {"BWMOD", "BKLAS", "LAND1", "FABKL", "KALSM", "BSTYP", "KTOSL",
             "KHINR", "OPVAR", "ISOCD", "MANDT", "KOMOK", "SAKNR", "REGIO",
             "KOSAR", "LEINH", "LATYP", "VBTYP", "SHKZG", "KOART", "MWART", "KKREF",
             "VPRSV", "DISVF", "FXART", "SFCPF", "AUTYP"}
SECONDARY.update({"WT_WITHCD", "KSTAR", "ZLNID", "KALVG", "KAPPL", "KVEWE", "BRANCH",
                  "PARGR", "CLASS_NAME", "AREA", "INTER_NAME", "OBJ_NAME", "MAIN_NAME",
                  "FORMNAME", "COGS_SCHEME", "OBJ_TYPE", "HRKFT", "BERSL", "KALKA"})
SCOPES = {"LGORT": "WERKS", "KOSTL": "KOKRS", "PRCTR": "KOKRS", "LSTAR": "KOKRS",
          "DISPO": "WERKS", "FEVOR": "WERKS", "MWSKZ": "KALSM", "BSART": "BSTYP",
          "AFABER": "AFAPL", "SAKNR": "KTOPL", "REGIO": "LAND1"}


SCOPES.update({"HKTID": "BUKRS+HBKID", "HBKID": "BUKRS", "WITHT": "LAND1",
               "WT_WITHCD": "LAND1+WITHT", "ZLSCH": "LAND1", "KTOKS": "KTOPL",
               "VERSN": "KOKRS", "AFASL": "AFAPL", "BRANCH": "BUKRS",
               "FRGCO": "FRGGR", "FRGSX": "FRGGR", "TDID": "TDOBJECT", "SFCPF": "WERKS",
               "KALSM": "KVEWE+KAPPL", "KSCHL": "KVEWE+KAPPL", "KOZGF": "KVEWE+KAPPL",
               "KOTABNR": "KVEWE", "ZLNID": "KOKRS", "REPOSITORY": "OBJECT"})


def role(table, field):
    if table == "T882G" and field == "RBUKRS":
        return "BUKRS"
    if (table == "T881" and field == "GCURR") or (table == "T882G" and field in ("CURR1", "CURR2", "CURR3")):
        return "WAERS"
    if (table, field) in SPECIAL:
        return SPECIAL[table, field]
    if field == "LGNUM" and table.startswith("/SCWM/"):
        return "EWM"
    if table in ("T184L", "TVLP") and field.startswith("PSTY"):
        return "DELIVERY_ITEM"
    if table == "T184" and field.startswith("PSTY"):
        return "PSTYV"
    if table == "TVEPZ" and field.startswith("ETTY"):
        return "ETTYP"
    if table == "T16FS" and field.startswith("FRGC"):
        return "FRGCO"
    if field == "AUART" and table in ("T003O", "T399D", "TCORU", "TCO11", "TCO12", "T399X", "TCO43", "TCX01"):
        return "ORDER"
    return ALIASES.get(field, field)


def mask_role(table, field):
    kind = role(table, field)
    return {"AFABER": "AFABE", "ORDER": "AUART"}.get(kind, kind)


COLUMNS = {(t, f): role(t, f) for t, spec in BY_TABLE.items() for f in spec.fields
           if role(t, f) in TARGETS or role(t, f) in SECONDARY}


def identifier(table, field, pos):
    return f"{table}:{field}:{pos}"


class Links:
    def __init__(self, view):
        self.view = view
        self.index = lru_cache(maxsize=None)(self._index)

    def _index(self, table, field):
        positions = defaultdict(list)
        for pos, row in enumerate(self.view.rows(table)):
            if row[field]:
                positions[row[field]].append(pos)
        return dict(positions)

    def scope(self, table, field, row):
        key = SCOPES.get(role(table, field))
        if not key:
            return ""
        if table == "/SCWM/TMAPSTLOC":
            return row["PLANT"]
        if table == "T093B":
            ids = self.index("T093C", "BUKRS").get(row["BUKRS"], [])
            return self.view.rows("T093C")[ids[0]]["AFAPL"] if len(ids) == 1 else ""
        if key.startswith("BUKRS") and "ZBUKR" in row and "BUKRS" not in row:
            row = {**row, "BUKRS": row["ZBUKR"]}
        values = [row.get(k, "") for k in key.split("+")]
        return " / ".join(values) if all(values) else ""

    def positions(self, table, field, value, context=""):
        rows = self.view.rows(table)
        ids = (rows.positions(field, value) if isinstance(rows, DiskRows)
               else self.index(table, field).get(value, []))
        if context:
            group = rows.pick(ids) if isinstance(rows, DiskRows) else (rows[i] for i in ids)
            return [i for i, row in zip(ids, group) if self.scope(table, field, row) == context]
        return ids

    def target(self, table, field, row):
        """優先連到該類代碼的定義表。找不到主檔時，仍可按原欄的值精準查詢。"""
        key = COLUMNS.get((table, field))
        value = row.get(field)
        if not key or not value:
            return None
        if key == "REPOSITORY" and row.get("OBJECT") == "DEVC":
            packages = self.positions("TDEVC", "DEVCLASS", value)
            if packages:
                return identifier("TDEVC", "DEVCLASS", packages[0])
        target = TARGETS.get(key)
        if key == "RLDNR" and self.view.rows("T881"):
            target = ("T881", "RLDNR")
        scope = self.scope(table, field, row)
        if target and (key not in SCOPES or scope):
            ids = self.positions(*target, value, scope)
            if ids:
                return identifier(*target, ids[0])
        ids = self.positions(table, field, value, scope)
        return identifier(table, field, ids[0]) if ids else None

    def cells(self, table, row):
        return {field: dest for field in row if (dest := self.target(table, field, row))}

    def exact(self, table, field, pos):
        rows = self.view.rows(table)
        if ((table, field) not in COLUMNS or type(pos) is not int or not 0 <= pos < len(rows)
                or not rows[pos][field]):
            raise Failure("代碼連結已失效，請重新查詢。")
        row, key = rows[pos], role(table, field)
        value = row[field]
        context = self.scope(table, field, row)
        ids = self.positions(table, field, value, context)
        result = dict(field=field, value=value, related=[], others=[], context=context,
                      qualifier=SCOPES.get(key), role=key)
        for (other, col), kind in COLUMNS.items():
            if (table, field) == (other, col):
                continue
            # 目錄本身依種類區隔同名物件，跨表的同名程式或交易仍以「其他欄位」列出。
            if kind != key and (self.view.snap["masked"] or (kind in SCOPES and kind != "REPOSITORY")
                                or (key in SCOPES and key != "REPOSITORY")):
                continue
            # 同一欄位語意時套用工廠、控制範圍等複合識別鍵。純字面相同另列。
            matches = self.positions(other, col, value, context if key == kind else "")
            if not matches:
                continue
            result["related" if kind == key else "others"].append(dict(
                ref=identifier(other, col, matches[0]), table=other, field=col,
                label=BY_TABLE[other].fields[col], count=len(matches)))
        return (rows.pick(ids) if isinstance(rows, DiskRows) else [rows[i] for i in ids]), result

    def locate(self, table, field, pos):
        """從明細回到公司、工廠或銷售組織的圖，不以字面相同推定公司。"""
        row = self.view.rows(table)[pos]
        kind = role(table, field)
        company, plant, sale = "", None, None
        if kind == "BUKRS":
            company = row[field]
        elif kind in ("WERKS", "LGORT"):
            code = row[field] if kind == "WERKS" else row.get("PLANT", row.get("WERKS", ""))
            plants = self.positions("T001W", "WERKS", code)
            if len(plants) == 1:
                plant = plants[0]
                area = self.view.rows("T001W")[plant]["BWKEY"]
                areas = self.positions("T001K", "BWKEY", area)
                if len(areas) == 1:
                    company = self.view.rows("T001K")[areas[0]]["BUKRS"]
        elif kind == "VKORG":
            sales = self.positions("TVKO", "VKORG", row[field])
            if len(sales) == 1:
                sale = sales[0]
                company = self.view.rows("TVKO")[sale]["BUKRS"]
        companies = self.positions("T001", "BUKRS", company)
        if len(companies) == 1:
            return dict(slot=companies[0], plant=plant, sale=-1 if plant is not None else sale,
                        diagram="warehouse" if kind == "LGORT" else "network")
        return None
