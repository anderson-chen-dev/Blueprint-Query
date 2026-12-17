"""套件結構示範資料。限本機測試與產品展示使用。"""
from sample import DiagramExample

ROOT_PACKAGE = "ZDEMO_PURCH"
SUBPACKAGE = "ZDEMO_APPROVAL"
DATA = {
    "TDEVC": [dict(DEVCLASS=ROOT_PACKAGE, CTEXT="採購管理"),
              dict(DEVCLASS=SUBPACKAGE, CTEXT="請購簽核", PARENTCL=ROOT_PACKAGE),
              dict(DEVCLASS="ZDEMO_EMPTY", CTEXT="尚無物件")],
    "TRDIR": [], "TRDIRT": [], "TADIR": [],
    "TSTCT": [dict(TCODE="ZPO_LIST", SPRSL="M", TTEXT="採購清單查詢")],
    "TSTC": [dict(TCODE="ZPO_LIST", PGMNA="ZPO_CHECK")],
}


def add(kind, name, text="", dd="", package=ROOT_PACKAGE, subtype="1"):
    DATA["TADIR"].append(dict(OBJECT=kind, OBJ_NAME=name, DEVCLASS=package, TABCLASS=dd, OBJ_TEXT=text))
    if kind == "PROG":
        DATA["TRDIR"].append(dict(NAME=name, SUBC=subtype, RSTAT="K"))
        DATA["TRDIRT"].append(dict(NAME=name, SPRSL="M", TEXT=text))


for code, title in (("APPROVAL", "採購單簽核紀錄"), ("CHECK", "採購單檢核規則"),
                    ("ITEM", "採購單項目對照"), ("LOG", "採購單異動紀錄"), ("PRICE", "採購價格條件")):
    add("TABL", "ZPO_" + code, title, "TRANSP")
add("TTYP", "ZTT_PO_ITEMS", "採購明細表格類型")
add("TABL", "ZS_PO_HEAD", "採購單表頭結構", "INTTAB")
add("DTEL", "ZPO_REASON", "採購原因")
add("SHLP", "ZPO_HELP", "採購類型搜尋輔助")
add("DDLS", "ZPO_DATA", "採購分析")
add("PROG", "ZPO_CHECK", "檢核採購單")
add("PROG", "ZPO_MAIN_TOP", "採購報表共用定義", subtype="I")
add("CLAS", "ZCL_PO_CHECK", "採購規則檢核")
add("INTF", "ZIF_PO_CHECK", "採購檢核介面")
add("FUGR", "ZFG_PO", "採購共用函式")
add("TRAN", "ZPO_LIST")
add("APLO", "ZPO_APPLOG")
add("SUSH", "ZPO_AUTH")
add("VKOI", "A910")
add("VKOS", "A912")
add("ENHO", "ZPO_EXT")
add("PROG", "ZREQ_CHECK", "請購簽核檢核", package=SUBPACKAGE)
for index in range(132 - len(DATA["TADIR"]) + 1):
    add("PROG", f"ZPUR_REPORT_{index+1:03}", f"採購分析報表 {index+1:03}")


class SamplePackages(DiagramExample):
    def read(self, spec):
        if spec.module != "AB":
            return super().read(spec)
        return [{f: r.get(f, "") for f in spec.fields} for r in DATA.get(spec.table, [])], False
