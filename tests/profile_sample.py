"""僅用於離線回歸的虛構 ADT 回應。不代表任何客戶的 DDIC 或授權。"""
import re
from collections import defaultdict

from sample import ROOT
from catalog import ALL_SPECS, ADT_QUERY_BYTES
from connection import ADT, TableFailure
from package_texts import SOURCES, PACKAGE_TEXT
from test_blueprint import xml


def dictionary():
    """提供基礎投影測例。測試會分別移除及加入欄位並驗證實際送出的 SQL。"""
    result = defaultdict(set)
    for s in ALL_SPECS:
        fields = result[s.table]
        fields.update(s.source_fields)
        if s.client_field:
            fields.add(s.client_field)
        if s.text and not s.auxiliary_fields:
            table, label = s.text.split()
            fields.discard(label)
            result[table].update({"MANDT", "SPRAS", label, *s.keys})
        if s.dated:
            result[s.text.split()[0]].update({"MANDT", "SPRAS", "KTEXT", "LTEXT", *s.keys})
    result["T000"].add("LOGSYS")
    result["/SCWM/TMAPSTLOC"].add("LOGSYS")
    result["DD07L"].update("DOMNAME AS4LOCAL AS4VERS VALPOS DOMVALUE_L".split())
    result["DD07T"].update("DOMNAME AS4LOCAL AS4VERS VALPOS DDLANGUAGE DDTEXT".split())
    result["T006A"].update("MANDT SPRAS MSEHI MSEHL MSEHT".split())
    result["TADIR"].update(("PGMID", "DELFLAG"))
    result["DD02L"].update(("AS4LOCAL", "AS4VERS", "TABCLASS"))
    for _, table, name, field, label, active, version in (*SOURCES, PACKAGE_TEXT):
        result[table].update((name, field, label))
        if active:
            result[table].add("AS4LOCAL")
        if version:
            result[table].add("AS4VERS")
    return result


def metadata(sql, components, schema):
    if " FROM CVERS " in sql:
        return [dict(COMPONENT=k, RELEASE=v) for k, v in components.items()]
    if " FROM DD03L " in sql:
        names = re.findall(r"'([^']+)'", sql.split("TABNAME IN ( ")[1])
        return [dict(TABNAME=t, FIELDNAME=f) for t in names for f in sorted(schema.get(t, []))]
    return None


class SampleSystem:
    def __init__(self, family="ecc"):
        self.components = ({"SAP_BASIS": "750", "SAP_APPL": "618"} if family == "ecc"
                           else {"SAP_BASIS": "757", "S4CORE": "107"})
        self.schema = dictionary()
        self.calls = []
        self.blocked = set()
        self.short = 0
        self.content = {"T001": [{"BUKRS": "1000", "BUTXT": "測試公司"}], "T000": [{}],
                        "T881": [{"RLDNR": "0L"}], "T882G": [{"RBUKRS": "1000", "RLDNR": "0L"}],
                        "FINSC_LEDGER": [{"RLDNR": "0L"}], "T001W": [{"WERKS": "1100"}],
                        "TVKO": [{"VKORG": "1000", "BUKRS": "1000"}]}

    def factory(self, cfg):
        sap = SimulatedADT(cfg)
        sap.sample = self
        return sap


class SimulatedADT(ADT):
    def _connect(self):
        raise AssertionError("測試中禁止連線")

    def _request(self, sql=None, row_count=5000, *, source=None):
        if sql is None:
            self.token = "dummy"
            return b""
        assert len(sql.encode()) <= ADT_QUERY_BYTES, sql
        sample = self.sample
        sample.calls.append(sql)
        table = sql.split(" FROM ")[1].split()[0]
        if table in sample.blocked:
            raise TableFailure("ADT 回傳 403，測試拒絕存取。")
        records = metadata(sql, sample.components, sample.schema)
        if records is None:
            records = sample.content.get(table, [])
            if not sample.schema.get(table) and "DD03L" not in sample.blocked:
                raise AssertionError("不應查詢 " + table)
        if " AS NROWS " in sql:
            return xml([("NROWS", [str(len(records))])])
        cols = [e.strip().split("~")[-1] for e in sql.split(" FROM ")[0][7:].split(",")]
        if table not in ("DD03L", "CVERS") and " JOIN " not in sql and "DD03L" not in sample.blocked:
            assert not set(cols) - sample.schema[table], (sql, set(cols) - sample.schema[table])
        if table == "DD03L" and sample.short:
            row_count = min(row_count, sample.short)
        defaults = {"CLIENT": self.cfg.client, "MANDT": self.cfg.client}
        return xml([(k, [r.get(k, defaults.get(k, "")) for r in records[:row_count]]) for k in cols])
