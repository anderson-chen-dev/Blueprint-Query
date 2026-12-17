"""以合成資料驗證成本中心與利潤中心文字、續讀及既有快照相容性。"""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import patch

from sample import Example, fixture
from blueprint_query import Application
from test_paging import Simulated
from catalog import ADT_QUERY_BYTES, BY_TABLE, CENTER_TEXT_FIELDS, CORE_TABLES, count_sql
from connection import Failure, TableFailure, settings
from snapshot import compare, directory, encode, load, masked_view, refresh, source_path
from storage import DiskRows, Writer
from query import View


class CenterTexts(unittest.TestCase):
    def setUp(self):
        temp = fixture()
        self.root = temp.__enter__()
        self.addCleanup(temp.__exit__, None, None, None)
        self.local = self.root / "local"
        self.cfg = settings(self.root)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        for table, field in (("CSKS", "KOSTL"), ("CEPC", "PRCTR")):
            spec = BY_TABLE[table]
            text = spec.center_text(self.cfg)
            for source in (spec, text):
                fields = ["MANDT", *source.source_fields]
                self.db.execute(f"CREATE TABLE {source.table} ({','.join(fields)})")
            for area in ("A001", "A002", "A003"):
                common = {"KOKRS": area, field: "0000000012", "DATBI": "99991231"}
                self.insert(spec, dict(common, DATAB="20200101"))
                if area != "A003":
                    self.insert(text, dict(common, SPRAS="M", KTEXT=area + "名稱", LTEXT=area + "說明"))
                self.insert(text, dict(common, SPRAS="E", KTEXT="English", LTEXT="Description"))
                self.insert(text, dict(common, SPRAS="M", DATBI="20301231", KTEXT="其他版本"))

    def insert(self, spec, values):
        row = ["000", *(values.get(f, "") for f in spec.source_fields)]
        self.db.execute(f"INSERT INTO {spec.table} VALUES ({','.join('?' * len(row))})", row)

    def api(self, **options):
        api = Simulated(self.db, cap=1)
        api.cfg = replace(self.cfg, **options)
        return api

    def test_labels_match_full_key_on_paginated_queries(self):
        self.assertEqual(len(CORE_TABLES), 56)
        self.assertEqual(len(BY_TABLE), 454)
        for table, source in (("CSKS", "CSKT"), ("CEPC", "CEPCT")):
            spec = BY_TABLE[table]
            self.assertEqual(spec.info()["text"], source)
            api = self.api()
            reports = []
            api.on_batch = lambda n, total: reports.append((n, total))
            rows, cut = api.read(spec)
            self.assertFalse(cut or api.text_issue)
            self.assertEqual(api.total, 3)
            self.assertTrue(reports and all(total == 3 for _, total in reports))
            self.assertEqual([(r["KTEXT"], r["LTEXT"]) for r in rows],
                             [("A001名稱", "A001說明"), ("A002名稱", "A002說明"), ("", "")])
            self.assertTrue(all(set(r) == set(spec.fields) for r in rows))
            self.assertTrue(any(f" FROM {source} WHERE SPRAS = 'M'" in q for q in api.calls))
            for statement in api.calls:
                self.assertLessEqual(len(statement.encode()), ADT_QUERY_BYTES)
                self.assertLessEqual(len(count_sql(statement).encode()), ADT_QUERY_BYTES)
            english, _ = self.api(language="EN").read(spec)
            self.assertEqual([r["KTEXT"] for r in english], ["English"] * 3)

    def test_text_table_client_mismatch_stops_acquisition(self):
        self.db.execute("UPDATE CSKT SET MANDT='999'")
        with self.assertRaisesRegex(Failure, "Client"):
            self.api().read(BY_TABLE["CSKS"])

    def test_text_limit_does_not_cut_the_master_or_inflate_total(self):
        api = self.api(limit=3)
        rows, cut = api.read(BY_TABLE["CEPC"])
        self.assertEqual((len(rows), api.total, cut), (3, 3, False))
        self.assertIn("CEPCT", api.text_issue)
        api.cfg = replace(self.cfg, limit=0)
        api.read(BY_TABLE["CSKS"])
        self.assertFalse(api.text_issue)

    def test_missing_text_permission_keeps_master_and_skips_false_changes(self):
        db = self.db

        class Denied(Simulated):
            def __init__(self, cfg):
                super().__init__(db)
                self.cfg = cfg

            def __enter__(self):
                return self

            def read(self, spec):
                if spec.center:
                    return super().read(spec)
                return Example.read(self, spec)

            def _count(self, sql):
                if " FROM CSKT " in sql:
                    raise TableFailure("讀取權限不足。")
                return super()._count(sql)

        refresh(self.cfg, local=self.local, factory=Example)
        snap = refresh(self.cfg, local=self.local, factory=Denied)
        part = snap["data"]["CSKS"]
        self.assertEqual(part["total"], 3)
        self.assertFalse(part["error"])
        self.assertIsNone(part["changes"])
        self.assertIn("CSKT", part["text_issue"])
        record = Application.report(snap, "core")["CSKS"]
        self.assertEqual((record["state"], record["error"]), ("limited", part["text_issue"]))
        self.assertEqual(part["pending"], ["KTEXT", "LTEXT"])
        self.assertTrue(all(not row["KTEXT"] and row["KOKRS"] for row in part["rows"]))
        self.assertNotIn("pending", snap["data"]["CEPC"])
        masked = masked_view(self.cfg, load(self.cfg, self.local), self.local)
        self.assertNotIn("A001名稱", encode(masked).decode())
        self.assertNotIn("A001說明", encode(masked).decode())
        self.assertEqual(View(snap).search({"q": "A001說明"})["CEPC"]["count"], 1)
        self.assertNotIn("CEPC", View(masked).search({"q": "A001說明"}))

    def test_pre_text_snapshot_is_readable_without_disk_mutation(self):
        snap = refresh(self.cfg, local=self.local, factory=Example)
        path = source_path(self.cfg, self.local)
        for t in ("CSKS", "CEPC"):
            for row in snap["data"][t]["rows"]:
                for field in CENTER_TEXT_FIELDS:
                    del row[field]
        path.write_bytes(encode(snap))
        saved = path.read_bytes()
        older = load(self.cfg, self.local)
        self.assertEqual(path.read_bytes(), saved)
        for t in ("CSKS", "CEPC"):
            self.assertEqual(older["data"][t]["pending"], ["KTEXT", "LTEXT"])
            self.assertEqual(older["data"][t]["rows"][0]["KTEXT"], "")
        current = refresh(self.cfg, local=self.local, factory=Example)
        for t in ("CSKS", "CEPC"):
            self.assertNotIn("pending", current["data"][t])
            self.assertIsNone(current["data"][t]["changes"])

    def test_pre_text_sqlite_snapshot_projects_blank_labels(self):
        snap = refresh(self.cfg, local=self.local, factory=Example)
        spec = BY_TABLE["CSKS"]
        legacy = replace(spec, text="", columns=" ".join(f"{f}=欄位" for f in spec.source_fields))
        part = snap["data"]["CSKS"]
        part["rows"] = [{f: f + str(i) for f in legacy.fields} for i in range(1500)]
        with patch("storage.CORE_TABLES", set()), Writer(directory(self.cfg, self.local), snap["id"]) as writer:
            writer.store(legacy, part, None, True, compare)
            self.assertIsInstance(part["rows"], DiskRows)
            part["rows"] = {"sqlite": 1500}
            writer.published = True
        source_path(self.cfg, self.local).write_bytes(encode(snap))
        old = load(self.cfg, self.local)
        part = old["data"]["CSKS"]
        self.assertEqual(part["pending"], ["KTEXT", "LTEXT"])
        first = part["rows"].page([], "KTEXT", False, 1, 10)["rows"][0]
        self.assertEqual((first["KTEXT"], first["LTEXT"], first["BUKRS"]), ("", "", "BUKRS0"))
        masked = masked_view(self.cfg, old, self.local)["data"]["CSKS"]["rows"][0]
        self.assertEqual(masked["LTEXT"], "")
        self.assertNotEqual(masked["BUKRS"], "BUKRS0")
