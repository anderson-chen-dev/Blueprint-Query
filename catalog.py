"""藍圖查詢白名單。每張表明列投影、識別鍵及選用的語言文字表。"""
from dataclasses import dataclass, replace

from parameters import PARAMETERS, SUPPLEMENT

MODULES = {"FI": "財務會計", "CO": "管理會計", "MM": "物料管理",
           "SD": "銷售與配銷", "PP": "生產規劃", "AA": "資產會計",
           "AB": "客製程式與增強"}

ADT_QUERY_BYTES = 255
CENTER_TEXT_FIELDS = ("KTEXT", "LTEXT")
ACTIVITY_TEXT_FIELDS = (*CENTER_TEXT_FIELDS, "MSEHL", "DDTEXT")


def literal(value):
    """游標只使用 ADT 傳回的鍵值。跳脫單引號，保留前導零與空白鍵。"""
    if any(ord(ch) < 32 for ch in value):
        raise ValueError("無法將控制字元用於續讀條件。")
    return "'" + (value or " ").replace("'", "''") + "'"


def count_sql(sql):
    """保留與資料批次一致的來源表、聯結及篩選條件。"""
    source = sql.split(" FROM ", 1)[1].rsplit(" ORDER BY ", 1)[0]
    return "SELECT COUNT( * ) AS NROWS FROM " + source


@dataclass(frozen=True)
class Spec:
    module: str
    table: str
    title: str
    key: str
    columns: str
    note: str
    text: str = ""
    client: str = "MANDT"
    predicate: str = ""
    primary: bool = False

    @property
    def keys(self):
        return self.key.split()

    @property
    def fields(self):
        return dict(col.split("=", 1) for col in self.columns.split())

    @property
    def client_field(self):
        return "CLIENT" if self.table == "T003O" else self.client

    @property
    def center(self):
        return self.table in ("CSKS", "CEPC")

    @property
    def auxiliary_fields(self):
        if self.table == "TADIR":
            return ("TABCLASS", "OBJ_TEXT")
        if self.table == "TDEVC":
            return ("CTEXT",)
        if self.table == "CSLA":
            return ACTIVITY_TEXT_FIELDS
        return CENTER_TEXT_FIELDS if self.center else ()

    @property
    def source_fields(self):
        # CO 主檔與套件的補充欄位分批另查，不把衍生欄位當作 SAP 主表實體欄位。
        extra = self.auxiliary_fields
        return [f for f in self.fields if f not in extra]

    def center_text(self, cfg):
        """CSKT、CEPCT、CSLT 均按語言和主檔完整識別鍵取名稱及說明。"""
        fields = self.fields
        columns = " ".join(f"{k}={fields[k]}" for k in (*self.keys, *CENTER_TEXT_FIELDS))
        day = cfg.key_date.replace("-", "")
        return Spec(self.module, self.text.split()[0], self.title + "文字", self.key,
                    "SPRAS=語言 " + columns, "", predicate=f"SPRAS = '{{lang}}' AND DATBI >= '{day}'")

    def activity_sources(self, cfg):
        # 固定同一網域與生效版本後，VALPOS 才能對應 DD07L 的實際代碼與 DD07T 的說明。
        active = "DOMNAME = 'LATYP' AND AS4LOCAL = 'A' AND AS4VERS = '0000'"
        units = Spec("CO", "T006A", "作業單位文字", "MSEHI",
                     "SPRAS=語言 MSEHI=內部單位 MSEHL=單位長文 MSEHT=單位短文", "",
                     predicate="SPRAS = '{lang}'")
        values = Spec("CO", "DD07L", "作業類別代碼", "VALPOS",
                      "VALPOS=順序 DOMVALUE_L=類別代碼", "", client="", predicate=active)
        labels = Spec("CO", "DD07T", "作業類別文字", "VALPOS",
                      "DDLANGUAGE=語言 VALPOS=順序 DDTEXT=類別說明", "", client="",
                      predicate=active + " AND DDLANGUAGE = '{lang}'")
        return self.center_text(cfg), units, values, labels

    @property
    def dated(self):
        return self.center or self.table == "CSLA"

    def sql(self, cfg):
        # 只使用此檔白名單及已驗證的日期、語言與 Client，不接受瀏覽器傳入 SQL。
        fields = self.source_fields
        order = self.keys
        source = self.table
        if self.client_field and self.client_field not in fields:
            fields.insert(0, self.client_field)
        where = " WHERE " + self.predicate.replace("{lang}", cfg.text_language) if self.predicate else ""
        if self.table == "/SCWM/TMAPSTLOC":
            # 以目前 Client 的邏輯系統限定來源，不將其他 ERP 系統的同碼儲位混入。
            return ("SELECT a~MANDT, a~PLANT, a~STGE_LOC, a~LGNUM FROM /SCWM/TMAPSTLOC AS a "
                    "INNER JOIN T000 AS b ON a~LOGSYS = b~LOGSYS "
                    f"WHERE b~MANDT = '{cfg.client}' AND b~LOGSYS <> ' ' ORDER BY a~PLANT, a~STGE_LOC")
        if self.table == "T000":
            where = f" WHERE MANDT = '{cfg.client}'"
        elif self.dated:
            day = cfg.key_date.replace("-", "")
            where = f" WHERE DATAB <= '{day}' AND DATBI >= '{day}'"
        if self.text and not self.auxiliary_fields:
            table, label = self.text.split()
            fields = [("b~" if f == label else "a~") + f for f in fields]
            order = ["a~" + k for k in order]
            join = " AND ".join(f"b~{k} = a~{k}" for k in self.keys)
            source += f" AS a LEFT OUTER JOIN {table} AS b ON {join} AND b~SPRAS = '{cfg.text_language}'"
        order_by = "PRIMARY KEY" if self.primary else ", ".join(order)
        projection = ", ".join(fields)
        sql = f"SELECT {projection} FROM {source}{where} ORDER BY {order_by}"
        if len(sql.encode("utf-8")) > ADT_QUERY_BYTES:
            sql = f"SELECT {','.join(fields)} FROM {source}{where} ORDER BY {order_by}"
        return sql

    def pages(self, cfg, last=None, depth=None):
        """按識別鍵排序續讀。長條件拆成依序且互斥的範圍，以符合 ADT 單次查詢長度。"""
        sql = self.sql(cfg)
        if last is None:
            return [sql]
        head, order = sql.rsplit(" ORDER BY ", 1)
        keys = (self.keys if order == "PRIMARY KEY" else order.split(", "))[:depth]
        values = [literal(last[field]) for field in self.keys[:depth]]
        terms = [f"{field} = {value}" for field, value in zip(keys, values)]
        head += " AND " if " WHERE " in head else " WHERE "
        queries = []
        end = len(keys)
        # 例如 (A,B,C) > (a,b,c) 可拆為 A=a 且 (B,C)>(b,c)，接著 A>a。
        while end:
            for start in range(end):
                cond = f"{keys[end-1]} > {values[end-1]}"
                for i in range(end - 2, start - 1, -1):
                    cond = f"( {keys[i]} > {values[i]} OR {terms[i]} AND {cond} )"
                sql = head + " AND ".join([*terms[:start], cond]) + " ORDER BY " + order
                if len(sql.encode("utf-8")) <= ADT_QUERY_BYTES:
                    queries.append(sql)
                    end = start
                    break
            else:
                raise ValueError("續讀條件超出 ADT 查詢長度。")
        return queries

    def resume(self, cfg, last):
        """若完整鍵的 WHERE 過長，先補完末一組前綴，再依前綴續讀。"""
        try:
            return self.pages(cfg, last), None
        except ValueError:
            if not (last and self.primary):
                raise
        head, order = self.sql(cfg).rsplit(" ORDER BY ", 1)
        head += " AND " if " WHERE " in head else " WHERE "
        for depth in range(len(self.keys) - 1, 0, -1):
            keys = self.keys[:depth]
            where = " AND ".join(f"{k} = {literal(last[k])}" for k in keys)
            group = head + where + " ORDER BY " + order
            if len(group.encode("utf-8")) > ADT_QUERY_BYTES:
                continue
            try:
                return self.pages(cfg, last, depth), (group, keys)
            except ValueError:
                continue
        raise ValueError("續讀條件超出 ADT 查詢長度。")

    def info(self):
        text = self.text.split()[0] if self.text else ""
        if self.table == "CSLA":
            text = "CSLT + T006A + DD07L + DD07T"
        return dict(module=self.module, table=self.table, title=self.title, keys=self.keys,
                    fields=self.fields, note=self.note, text=text,
                    dated=self.dated, globalTable=not self.client_field)


S = Spec
SPECS = (
    S("FI", "T001", "公司代碼", "BUKRS",
      "BUKRS=公司代碼 BUTXT=公司名稱 LAND1=國家或地區 WAERS=本位幣 KTOPL=科目表 PERIV=會計年度變式 KKBER=信用控制範圍 RCOMP=公司 OPVAR=過帳期間變式",
      "公司代碼是財務記帳單位。可由科目表、年度變式及本位幣比對各公司的記帳設定。"),
    S("CO", "TKA01", "控制範圍", "KOKRS",
      "KOKRS=控制範圍 BEZEI=名稱 WAERS=幣別 KTOPL=科目表 KHINR=標準階層 ERKRS=營運考量",
      "公司與控制範圍的實際分配請查 TKA02，幣別可與公司本位幣交叉核對。"),
    S("CO", "TKEB", "營運考量", "ERKRS",
      "ERKRS=營運考量 ERKRS_BZ=營運考量名稱 WAERS=營運考量幣別 PERIV=會計年度變式 PERIV2=代用期間年度變式",
      "CO-PA 的營運考量。點選 ERKRS 可查看 TKA01 指派的控制範圍，再由 TKA02 核對公司代碼。", "TKEBT ERKRS_BZ"),
    S("MM", "T001W", "工廠", "WERKS",
      "WERKS=工廠 NAME1=工廠名稱 BWKEY=評價範圍 EKORG=標準採購組織 LAND1=國家或地區 REGIO=地區 FABKL=工廠日曆",
      "工廠透過 BWKEY 連結 T001K 取得公司代碼。EKORG 是標準採購組織，完整分配請查 T024W。"),
    S("SD", "TVKO", "銷售組織", "VKORG",
      "VKORG=銷售組織 VTEXT=名稱 BUKRS=公司代碼 WAERS=幣別",
      "依 BUKRS 確認公司歸屬，配合 TVTA 查銷售範圍。", "TVKOT VTEXT"),
    S("MM", "T001L", "儲存地點", "WERKS LGORT",
      "WERKS=工廠 LGORT=儲存地點 LGOBE=地點名稱 SPART=產品組",
      "庫存地點代碼要連同工廠辨識。相同代碼可出現在不同工廠。"),
    S("MM", "T024E", "採購組織", "EKORG",
      "EKORG=採購組織 EKOTX=名稱 BUKRS=公司代碼",
      "可搭配 T024W 查看採購組織服務的工廠。公司代碼空白時需另核對跨公司分配。"),
    S("SD", "TVTA", "銷售範圍", "VKORG VTWEG SPART",
      "VKORG=銷售組織 VTWEG=配銷通路 SPART=產品組 KKBER=信用控制範圍",
      "銷售組織、配銷通路和產品組共同定義銷售範圍。"),
    S("CO", "TKA02", "公司與控制範圍分配", "BUKRS GSBER",
      "BUKRS=公司代碼 KOKRS=控制範圍 GSBER=業務範圍",
      "依公司代碼與業務範圍檢視指派，參照 TKA01。"),
    S("MM", "T001K", "評價範圍", "BWKEY",
      "BWKEY=評價範圍 BUKRS=公司代碼 BWMOD=評價分組碼 MLBWA=物料分類帳啟用",
      "透過 BWKEY 連結工廠與公司。評價範圍與工廠代碼不一定相同。"),
    S("CO", "CSKS", "成本中心", "KOKRS KOSTL DATBI",
      "KOKRS=控制範圍 KOSTL=成本中心 KTEXT=名稱 LTEXT=說明 BUKRS=公司代碼 PRCTR=利潤中心 KOSAR=類別 WAERS=幣別 DATAB=有效起日 DATBI=有效迄日",
      "成本中心用來歸集部門或工作單位的成本。依基準日查看有效的主檔，並核對公司代碼與所屬利潤中心。", "CSKT KTEXT LTEXT"),
    S("CO", "CEPC", "利潤中心", "PRCTR DATBI KOKRS",
      "KOKRS=控制範圍 PRCTR=利潤中心 KTEXT=名稱 LTEXT=說明 SEGMENT=部門區段 KHINR=標準階層 DATAB=有效起日 DATBI=有效迄日",
      "利潤中心用來分析各責任單位的收入、成本與損益。只列基準日有效的主檔，控制範圍分配不能直接證明公司實際使用。", "CEPCT KTEXT LTEXT"),
    S("CO", "CSLA", "作業類型", "KOKRS LSTAR DATBI",
      "KOKRS=控制範圍 LSTAR=作業類型 KTEXT=作業類型名稱 LTEXT=作業類型說明 LEINH=作業單位 MSEHL=作業單位說明 LATYP=類別 DDTEXT=類別說明 DATAB=有效起日 DATBI=有效迄日",
      "作業類型表示成本中心提供的服務，作業單位用來計量服務數量，類別決定輸入與分攤方式。優先顯示繁體中文，簡中及內建繁中另加註記。",
      "CSLT KTEXT LTEXT T006A MSEHL MSEHT DD07L DOMVALUE_L DD07T DDTEXT"),
    S("FI", "T000", "用戶端", "MANDT", "MANDT=用戶端 CCCATEGORY=用戶端角色 MWAER=標準幣別",
      "只讀本次登入的 Client。角色碼由 SAP 定義。"),
    S("FI", "T880", "公司", "RCOMP", "RCOMP=公司 NAME1=名稱 CNTRY=國家或地區 CURR=幣別",
      "以 T001 的 RCOMP 核對合併公司代碼。"),
    S("FI", "T004", "會計科目表", "KTOPL", "KTOPL=科目表 KTPLT=名稱 SAKLN=科目長度 KKTPL=集團科目表",
      "查閱科目表目錄，搭配 T001 查公司實際指派。", "T004T KTPLT"),
    S("FI", "T009", "會計年度變式", "PERIV",
      "PERIV=年度變式 XKALE=曆年 XJABH=年度相依 ANZBP=一般期間數 ANZSP=特殊期間數",
      "依 T001 的 PERIV 查會計年度結構及特殊期間數。"),
    S("FI", "TCURC", "幣別代碼", "WAERS", "WAERS=幣別 ISOCD=ISO代碼",
      "比對公司、控制範圍及銷售組織幣別。"),
    S("FI", "T014", "信用控制範圍", "KKBER", "KKBER=信用控制範圍 WAERS=幣別 PERIV=年度變式",
      "供核對傳統信用控制設定，實際使用狀態需另外確認。"),
    S("FI", "T003", "會計憑證類型", "BLART",
      "BLART=憑證類型 LTEXT=名稱 NUMKR=號碼範圍 STBLA=沖銷憑證類型 XNEGP=允許負數過帳",
      "查核會計憑證分類、號碼範圍及沖銷設定。", "T003T LTEXT"),
    S("FI", "TBSL", "過帳碼", "BSCHL", "BSCHL=過帳碼 SHKZG=借貸指示 KOART=科目類型 STBSL=沖銷過帳碼 XSONU=特殊總帳",
      "查看過帳碼的借貸方向與適用科目。"),
    S("FI", "T052", "付款條件", "ZTERM ZTAGG",
      "ZTERM=付款條件 ZTAGG=日上限 ZTAG1=天數一 ZTAG2=天數二 ZTAG3=淨到期天數 KOART=科目類型",
      "同一付款條件可依日上限分成多筆。"),
    S("FI", "T007A", "稅碼", "KALSM MWSKZ",
      "KALSM=計算程序 MWSKZ=稅碼 MWART=稅別 PRUEF=檢查指示",
      "稅碼需搭配計算程序辨識，此處不計算稅額。"),
    S("CO", "TFKB", "功能範圍", "FKBER", "FKBER=功能範圍 FKBTX=名稱",
      "可核對功能別費用分類定義。", "TFKBT FKBTX"),
    S("CO", "TGSB", "業務範圍", "GSBER", "GSBER=業務範圍 GTEXT=名稱",
      "供對照 TKA02 的業務範圍欄位。", "TGSBT GTEXT"),
    S("CO", "FAGL_SEGM", "部門區段", "SEGMENT", "SEGMENT=部門區段",
      "依 CEPC 的 SEGMENT 核對區段設定。"),
    S("MM", "T024W", "工廠與採購組織分配", "WERKS EKORG", "WERKS=工廠 EKORG=採購組織",
      "列出採購組織與工廠的分配組合。"),
    S("MM", "T024", "採購群組", "EKGRP", "EKGRP=採購群組 EKNAM=群組名稱",
      "只保留群組代碼及名稱，不讀取電話或電子郵件欄位。"),
    S("MM", "T134", "物料類型", "MTART",
      "MTART=物料類型 MTBEZ=名稱 KKREF=科目類別參考 VPRSV=價格控制 NUMKI=內部號碼範圍 NUMKE=外部號碼範圍",
      "檢視物料類型的預設價格控制與號碼範圍。", "T134T MTBEZ"),
    S("MM", "T161", "採購文件類型", "BSTYP BSART",
      "BSTYP=文件類別 BSART=文件類型 BATXT=名稱 NUMKI=內部號碼範圍 NUMKE=外部號碼範圍",
      "同一文件類型需連同文件類別識別。", "T161T BATXT"),
    S("MM", "T156", "庫存移動類型", "BWART", "BWART=移動類型 SHKZG=借貸指示 XSTBW=沖銷指示",
      "查核庫存異動的基本控制指示。"),
    S("MM", "T030", "自動科目決定", "KTOPL KTOSL BWMOD KOMOK BKLAS",
      "KTOPL=科目表 KTOSL=交易碼 BWMOD=評價分組碼 KOMOK=科目修改碼 BKLAS=評價類別 KONTS=借方科目 KONTH=貸方科目",
      "搭配 T001K 之評價分組碼與公司科目表查詢科目決定。"),
    S("SD", "TVTW", "配銷通路", "VTWEG", "VTWEG=配銷通路 VTEXT=名稱",
      "對照銷售範圍中的通路代碼。", "TVTWT VTEXT"),
    S("SD", "TSPA", "產品組", "SPART", "SPART=產品組 VTEXT=名稱",
      "查核銷售範圍所引用的產品組。", "TSPAT VTEXT"),
    S("SD", "TVBUR", "銷售辦公室", "VKBUR", "VKBUR=銷售辦公室 BEZEI=名稱",
      "銷售辦公室的銷售範圍分配請查 TVKBZ。", "TVKBT BEZEI"),
    S("SD", "TVKGR", "銷售群組", "VKGRP", "VKGRP=銷售群組 BEZEI=名稱",
      "配合 TVBVK 查群組所屬的銷售辦公室。", "TVGRT BEZEI"),
    S("SD", "TVKBZ", "銷售範圍與辦公室分配", "VKORG VTWEG SPART VKBUR",
      "VKORG=銷售組織 VTWEG=配銷通路 SPART=產品組 VKBUR=銷售辦公室", "對照銷售範圍與銷售辦公室。"),
    S("SD", "TVBVK", "辦公室與銷售群組分配", "VKBUR VKGRP",
      "VKBUR=銷售辦公室 VKGRP=銷售群組", "查閱辦公室與銷售群組之組合。"),
    S("SD", "TVKWZ", "銷售組織與供貨工廠", "VKORG VTWEG WERKS",
      "VKORG=銷售組織 VTWEG=配銷通路 WERKS=工廠", "依銷售組織和配銷通路核對可供貨工廠。"),
    S("SD", "TVST", "出貨點", "VSTEL", "VSTEL=出貨點 VTEXT=名稱 FABKL=工廠日曆 ALAND=出貨國家",
      "依 TVSWZ 核對工廠和出貨點的關係。", "TVSTT VTEXT"),
    S("SD", "TVSWZ", "工廠與出貨點分配", "WERKS VSTEL", "WERKS=工廠 VSTEL=出貨點",
      "查看每個工廠的出貨點。"),
    S("SD", "TVAK", "銷售文件類型", "AUART", "AUART=文件類型 BEZEI=名稱 VBTYP=文件類別 LFARV=交貨類型 FKARV=交貨相關請款類型 FKARA=訂單相關請款類型",
      "對照後續交貨與請款文件的預設類型。", "TVAKT BEZEI"),
    S("SD", "TVLK", "交貨類型", "LFART", "LFART=交貨類型 VTEXT=名稱 VBTYP=文件類別 NUMKI=內部號碼範圍",
      "檢視交貨類型及內部編號設定。", "TVLKT VTEXT"),
    S("SD", "TVFK", "請款類型", "FKART", "FKART=請款類型 VTEXT=名稱 VBTYP=文件類別 FKARTS=取消請款類型 BLART=會計憑證類型",
      "可用 BLART 連回會計憑證類型。", "TVFKT VTEXT"),
    S("PP", "T399D", "工廠 MRP 參數", "WERKS", "WERKS=工廠 PLAHZ=規劃期間 AUART=訂單類型",
      "依工廠查看物料需求規劃參數。"),
    S("PP", "T438A", "MRP 類型", "DISMM", "DISMM=MRP類型 DIBEZ=名稱 DISVF=規劃程序 FXART=固定類型",
      "查看物料需求規劃程序與固定類型。", "T438T DIBEZ"),
    S("PP", "T024D", "MRP 控制員", "WERKS DISPO", "WERKS=工廠 DISPO=MRP控制員 EKGRP=採購群組 PRCTR=利潤中心",
      "僅查控制員代碼與組織分配，未讀取姓名或電話。"),
    S("PP", "T024F", "生產排程員", "WERKS FEVOR", "WERKS=工廠 FEVOR=排程員 SFCPF=生產排程設定檔",
      "查閱排程員代碼與設定檔指派。"),
    S("PP", "T003O", "訂單類型", "AUART", "AUART=訂單類型 TXT=名稱 AUTYP=訂單類別 NUMKR=號碼範圍",
      "含跨模組訂單類型，請搭配訂單類別辨識。", "T003P TXT"),
    S("AA", "T093C", "公司折舊表分配", "BUKRS", "BUKRS=公司代碼 AFAPL=折舊表 PERIV=會計年度變式 AFBLRT=折舊憑證類型",
      "查閱資產會計使用的折舊表與公司年度變式。"),
    S("AA", "T093", "折舊範圍", "AFAPL AFABER", "AFAPL=折舊表 AFABER=折舊範圍 AFBKTX=名稱 XSTORE=實際範圍",
      "依折舊表查核折舊範圍定義。", "T093T AFBKTX"),
    S("AA", "T093B", "公司折舊範圍參數", "BUKRS AFABE", "BUKRS=公司代碼 AFABE=折舊範圍 WAERS=幣別 PERIV=會計年度變式",
      "查閱各公司折舊範圍的幣別及年度變式。"),
    S("MM", "T320", "儲存地點與倉庫分配", "WERKS LGORT",
      "WERKS=工廠 LGORT=儲存地點 LGNUM=倉庫號碼", "以工廠與儲存地點的組合查詢 ERP 倉庫。"),
    S("MM", "T300", "ERP 倉庫", "LGNUM",
      "LGNUM=倉庫號碼 LNUMT=倉庫名稱", "依 T320 查看所屬工廠及儲存地點。", "T300T LNUMT"),
    S("MM", "/SCWM/TMAPSTLOC", "儲存地點與 EWM 分配", "PLANT STGE_LOC",
      "PLANT=工廠 STGE_LOC=儲存地點 LGNUM=EWM倉庫",
      "只讀取 T000 所指定的目前邏輯系統。以工廠及儲存地點兩個鍵核對 EWM 倉庫。"),
    S("MM", "/SCWM/T300", "EWM 倉庫", "LGNUM",
      "LGNUM=EWM倉庫 LNUMT=倉庫名稱", "EWM 倉庫依 /SCWM/TMAPSTLOC 的分配查詢。", "/SCWM/T300T LNUMT"),
)
WAREHOUSE_TABLES = {"T320", "T300", "/SCWM/TMAPSTLOC", "/SCWM/T300"}
CORE_TABLES = frozenset(spec.table for spec in SPECS)
# 停用的主表只用於識別舊快照。先移出可查詢清單，避免預設落入模組參數。
PAUSED_TABLES = frozenset("NRIV TVCPA TVCPF TVCPL T683V T683C T134M ANKB THOC T090NS T082G".split())
CORE_FIELDS = {s.table: set(s.source_fields) for s in SPECS}
SPECS = tuple(replace(s, columns=s.columns + " " + SUPPLEMENT[s.table])
              if s.table in SUPPLEMENT else s for s in SPECS)
SPECS += tuple(Spec(module, table, title, keys, columns, note, client=client,
                    predicate=predicate, primary=True)
               for module, table, title, keys, columns, note, client, predicate in PARAMETERS
               if table not in PAUSED_TABLES)
BY_TABLE = {s.table: s for s in SPECS}

# 以實際來源表及鍵值保存 ECC 資料，避免把傳統分類帳欄位當作 FINSC 資料。
ECC_LEDGERS = (
    S("FI", "T881", "ECC 分類帳主檔", "RLDNR",
      "RLDNR=分類帳 GCURR=分類帳幣別 CLASS=分類帳類別 TAB=彙總表 APPL=應用程式 "
      "GLFLEX=分類帳類型 XLEADING=主導分類帳",
      "ECC 的分類帳定義。依 GLFLEX、XLEADING 核對實際用途，主檔也可能包含特殊目的分類帳。"),
    S("FI", "T882G", "ECC 公司代碼與分類帳分配", "RBUKRS RLDNR",
      "RBUKRS=公司代碼 RLDNR=分類帳 CURT1=第一幣別類型 CURT2=第二幣別類型 CURT3=第三幣別類型 "
      "CURR1=第一幣別 CURR2=第二幣別 CURR3=第三幣別 PERIV=會計年度變式 KTOPL=科目表 OPVAR=過帳期間變式",
      "ECC 新總帳的公司與分類帳設定。搭配 T881、T001 查看，不以空表推定未啟用總帳。"),
)
FINSC_TABLES = frozenset(s.table for s in SPECS if s.table.startswith("FINSC_"))
ALL_SPECS = SPECS + ECC_LEDGERS
ALL_BY_TABLE = {s.table: s for s in ALL_SPECS}


def catalog_for(system):
    """沒有版本資訊的舊版快照保有原始目錄。版本只決定固定清單，不接受外來表名。"""
    return ALL_SPECS if (system or {}).get("family") == "ecc" else SPECS
