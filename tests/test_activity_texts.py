"""作業類型中文文字。SQLite 模擬語言、網域版本及跨系統缺欄，不連線 SAP。"""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import patch

from sample import Example, fixture
from test_paging import Simulated
from catalog import ACTIVITY_TEXT_FIELDS, ADT_QUERY_BYTES, BY_TABLE, CORE_TABLES, count_sql
from connection import Failure, TableFailure, settings
from query import View
from snapshot import compare, directory, encode, load, masked_view, refresh, source_path
from storage import Writer


class ActivityTexts(unittest.TestCase):
    def setUp(self):
        temp = fixture()
        self.root = temp.__enter__()
        self.addCleanup(temp.__exit__, None, None, None)
        self.local = self.root / "local"
        self.spec = BY_TABLE["CSLA"]
        self.cfg = replace(settings(self.root), language="EN")
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE CSLA(MANDT, KOKRS, LSTAR, LEINH, LATYP, DATAB, DATBI);
            CREATE TABLE CSLT(MANDT, SPRAS, KOKRS, LSTAR, DATBI, KTEXT, LTEXT);
            CREATE TABLE T006A(MANDT, SPRAS, MSEHI, MSEHL, MSEHT);
            CREATE TABLE DD07L(DOMNAME, AS4LOCAL, AS4VERS, VALPOS, DOMVALUE_L);
            CREATE TABLE DD07T(DOMNAME, AS4LOCAL, AS4VERS, DDLANGUAGE, VALPOS, DDTEXT);
            INSERT INTO CSLA VALUES ('000','A001','T001','H','1','20200101','99991231');
            INSERT INTO CSLT VALUES ('000','M','A001','T001','99991231','裝配','生產裝配'),
                                    ('000','E','A001','T001','99991231','Assembly','Line'),
                                    ('000','1','A001','T001','99991231','组装','生产组装');
            INSERT INTO T006A VALUES ('000','M','H','小時','時'),('000','1','H','小时','时');
            INSERT INTO DD07L VALUES ('LATYP','A','0000','0007','1'),
                                     ('LATYP','N','0000','0007','2'),
                                     ('LATYP','A','0001','0007','3');
            INSERT INTO DD07T VALUES ('LATYP','A','0000','M','0007','手動輸入及分攤'),
                                     ('LATYP','N','0000','M','0007','未生效'),
                                     ('LATYP','A','0001','M','0007','舊版本'),
                                     ('OTHER','A','0000','M','0007','其他網域');
        """)

    def api(self, cap=5000):
        api = Simulated(self.db, cap=cap)
        api.cfg = self.cfg
        return api

    def test_traditional_chinese_first_and_domain_by_position(self):
        self.assertEqual(len(CORE_TABLES), 56)
        api = self.api()
        rows, cut = api.read(self.spec)
        self.assertFalse(cut or api.text_issue)
        self.assertEqual(api.total, 1)
        self.assertEqual(len(api.calls), 5)
        self.assertFalse(any("= '1'" in sql or "= 'E'" in sql for sql in api.calls))
        self.assertEqual(tuple(rows[0][k] for k in ACTIVITY_TEXT_FIELDS),
                         ("裝配", "生產裝配", "小時", "手動輸入及分攤"))
        self.assertEqual(set(rows[0]), set(self.spec.fields))

    def test_field_level_fallback_and_paginated_full_key_matching(self):
        self.db.executescript("""
            UPDATE CSLT SET LTEXT='' WHERE SPRAS='M';
            INSERT INTO CSLA VALUES ('000','A002','T001','MIN','3','20200101','99991231');
            INSERT INTO CSLT VALUES ('000','M','A002','T001','20350101','異動版本','測試'),
                                    ('000','1','A002','T001','99991231','检查','工序检查');
            INSERT INTO T006A VALUES ('000','1','MIN','','分钟');
            INSERT INTO DD07L VALUES ('LATYP','A','0000','0009','3');
            INSERT INTO DD07T VALUES ('LATYP','A','0000','1','0009','手工输入、间接分配');
        """)
        api = self.api(cap=1)
        rows, cut = api.read(self.spec)
        self.assertFalse(cut or api.text_issue)
        self.assertEqual([tuple(r[k] for k in ACTIVITY_TEXT_FIELDS) for r in rows], [
            ("裝配", "生产组装（簡中）", "小時", "手動輸入及分攤"),
            ("检查（簡中）", "工序检查（簡中）", "分钟（簡中）", "手工输入、间接分配（簡中）")])
        for sql in api.calls:
            self.assertLessEqual(len(sql.encode()), ADT_QUERY_BYTES)
            self.assertLessEqual(len(count_sql(sql).encode()), ADT_QUERY_BYTES)

    def test_missing_domain_translations_and_unknown_codes(self):
        self.db.execute("DELETE FROM DD07T")
        for code, label in (("1", "手動輸入、手動分攤"), ("2", "間接計算、間接分攤"),
                            ("3", "手動輸入、間接分攤"), ("4", "手動輸入、不分攤"), ("9", "")):
            self.db.execute("UPDATE CSLA SET LATYP=?", (code,))
            rows, _ = self.api().read(self.spec)
            self.assertEqual(rows[0]["DDTEXT"], label + "（內建繁中）" if label else "")

    def test_failure_is_scoped_to_missing_label_fields_and_masking_applies(self):
        db = self.db

        class NoUnitAccess(Simulated):
            def __init__(self, cfg):
                super().__init__(db)
                self.cfg = cfg

            def __enter__(self):
                return self

            def read(self, spec):
                if spec.table == "CSLA":
                    return super().read(spec)
                return Example.read(self, spec)

            def _count(self, sql):
                if " FROM T006A " in sql:
                    raise TableFailure("無單位表權限。")
                return super()._count(sql)

        snap = refresh(self.cfg, local=self.local, factory=NoUnitAccess)
        item = snap["data"]["CSLA"]
        self.assertFalse(item["error"])
        self.assertEqual(item["pending"], ["MSEHL"])
        self.assertIn("T006A", item["text_issue"])
        self.assertEqual(item["rows"][0]["MSEHL"], "")
        self.assertEqual(item["rows"][0]["LEINH"], "H")
        self.assertEqual(View(snap).search({"q": "生產裝配"})["CSLA"]["count"], 1)
        masked = masked_view(self.cfg, load(self.cfg, self.local), self.local)
        self.assertNotIn("生產裝配", encode(masked).decode())
        self.assertNotIn("手動輸入及分攤", encode(masked).decode())

    def test_wrong_client_still_blocks_update(self):
        self.db.execute("UPDATE T006A SET MANDT='999'")
        with self.assertRaisesRegex(Failure, "Client"):
            self.api().read(self.spec)

    def test_json_and_sqlite_snapshots_without_activity_text(self):
        snap = refresh(self.cfg, local=self.local, factory=Example)
        part = snap["data"]["CSLA"]
        path = source_path(self.cfg, self.local)
        for row in part["rows"]:
            for field in ACTIVITY_TEXT_FIELDS:
                del row[field]
        path.write_bytes(encode(snap))
        self.assertEqual(load(self.cfg, self.local)["data"]["CSLA"]["pending"], list(ACTIVITY_TEXT_FIELDS))
        legacy = replace(self.spec, text="", columns=" ".join(f"{f}=欄位" for f in self.spec.source_fields))
        part["rows"] = [{f: f + str(i) for f in legacy.fields} for i in range(1500)]
        with patch("storage.CORE_TABLES", set()), Writer(directory(self.cfg, self.local), snap["id"]) as writer:
            writer.store(legacy, part, None, True, compare)
            part["rows"] = {"sqlite": 1500}
            writer.published = True
        path.write_bytes(encode(snap))
        old = load(self.cfg, self.local)["data"]["CSLA"]
        self.assertEqual(old["pending"], list(ACTIVITY_TEXT_FIELDS))
        row = old["rows"].page([], "MSEHL", False, 1, 10)["rows"][0]
        self.assertEqual((row["LEINH"], row["LATYP"], row["DDTEXT"]), ("LEINH0", "LATYP0", ""))
