"""本機模擬 ADT 短批與複合鍵。使用 SQLite 執行產生的分段條件，不需 SAP。"""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import patch

from sample import EXAMPLE, Example, fixture
from blueprint_query import Application
from catalog import Spec, count_sql
from connection import ADT, BatchTooLarge, Failure, Settings, TableFailure, settings
from snapshot import refresh
from test_blueprint import xml


class Offline(unittest.TestCase):
    def test_local_queries_skip_remote_validation(self):
        with fixture() as root:
            local = root / "local"
            snap = refresh(settings(root), local=local, factory=Example)
            with patch.dict("os.environ", {"BLUEPRINT_SAP_PASSWORD": ""}):
                for change in [("100", "0"), ("100", "-1"), ("100", "unlimited"),
                               ("EXAMPLE_ONLY", ""), ("ZF", "ZF\ntimeout = 999"),
                               ("ZF", "ZF\nca_file = missing.crt"), ("2026-12-15", "bad-date")]:
                    with self.subTest(field=change):
                        text = EXAMPLE.replace(*change)
                        (root / "ADT.ini").write_text(text, encoding="utf-8")
                        app = Application(root, local, lambda *_: self.fail("不可連線"))
                        app.init()
                        self.assertFalse(app.status()["busy"])
                        self.assertFalse(app.status()["error"])
                        self.assertEqual(app.query("/api/overview", {})["info"]["id"], snap["id"])
                        org = app.query("/api/org", dict(q="1001", id=snap["id"]))
                        self.assertEqual(org["selected"]["BUKRS"], "1001")
                        result = app.query("/api/details", dict(table="T001", id=snap["id"]))
                        self.assertEqual(result["total"], 26)
                        if change[1] != "0":
                            with self.assertRaises(Failure):
                                settings(root)
            (root / "ADT.ini").write_text(EXAMPLE.replace("000", "111"), encoding="utf-8")
            self.assertIsNone(app.query("/api/overview", {})["info"])

    def test_zero_blank_omitted_and_large_limits(self):
        with fixture() as root:
            for value, expected in (("", 0), ("0", 0), (None, 0), ("900100", 900100)):
                line = "" if value is None else "max_rows = " + value
                (root / "ADT.ini").write_text(EXAMPLE.replace("max_rows = 100", line), encoding="utf-8")
                self.assertEqual(settings(root).limit, expected)


class Simulated(ADT):
    def __init__(self, db, cap=5000):
        super().__init__(Settings("https://example.invalid", "000", "demo", "demo"))
        self.db, self.cap, self.calls = db, cap, []

    def _count(self, sql):
        # 這組本機資料庫只有分批與翻譯測例，模擬沒有讀取系統字典的權限。
        if " FROM CVERS " in sql or " FROM DD03L " in sql:
            raise TableFailure("未授權讀取元件及字典。")
        return self.db.execute(count_sql(sql)).fetchone()[0]

    def _batch(self, sql, fields, size):
        self.calls.append(sql)
        rows = self.db.execute(sql + " LIMIT ?", (min(self.cap, size),))
        return [dict(zip(fields, (v.rstrip(" ") for v in row))) for row in rows], size


class Batches(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE TEST(MANDT, AA, BB, CC, DD, PRIMARY KEY(AA,BB,CC,DD))")
        self.spec = Spec("FI", "TEST", "測試", "AA BB CC DD", "AA=甲 BB=乙 CC=丙 DD=丁", "")

    def fill(self, size):
        self.db.executemany("INSERT INTO TEST VALUES ('000',?,?,?,?)",
                            ((str(i // 3000), "B", "C", f"{i:08}") for i in range(size)))

    def test_unlimited_and_voluntary_limit(self):
        self.fill(50137)
        api = Simulated(self.db, cap=3917)
        progress = []
        api.on_batch = lambda n, total: progress.append((n, total))
        rows, cut = api.read(self.spec)
        self.assertFalse(cut)
        self.assertEqual(len(rows), 50137)
        self.assertEqual(len({r["DD"] for r in rows}), 50137)
        self.assertTrue(all(total == 50137 for n, total in progress))
        self.assertGreater(len(progress), 10)
        api.cfg = replace(api.cfg, limit=50001)
        rows, cut = api.read(self.spec)
        self.assertTrue(cut)
        self.assertEqual(len(rows), 50001)

    def test_overlong_composite_clause_split_and_short_responses(self):
        expected = [(a, b, c, d) for a in ["A" * 22, "中文鍵值" * 2, "O'Neil" * 3]
                    for b in ["B" * 18, "C" * 18] for c in ["", "1" * 12] for d in ["D1", "D2", "D3"]]
        self.db.executemany("INSERT INTO TEST VALUES ('000',?,?,?,?)",
                            [(a, b, c or " ", d) for a, b, c, d in expected])
        api = Simulated(self.db, cap=2)
        rows, cut = api.read(self.spec)
        self.assertFalse(cut)
        self.assertEqual([tuple(row.values()) for row in rows], sorted(expected))
        self.assertTrue(any("O''Neil" in q for q in api.calls))
        self.assertTrue(all(len(q.encode()) <= 255 for q in api.calls))
        self.assertTrue(any(len(self.spec.pages(api.cfg, row)) > 1 for row in rows))

    def test_batch_reduction_retries_same_cursor(self):
        api = ADT(Settings("https://example.invalid", "000", "demo", "demo"))
        with patch.object(api, "_request", side_effect=[BatchTooLarge(), xml([("VALUE", [1])])]) as req:
            block, size = api._batch("SQL", ["VALUE"], 10)
            self.assertEqual([call.args for call in req.call_args_list], [("SQL", 10), ("SQL", 5)])
            self.assertEqual((block, size), ([{"VALUE": "1"}], 5))

    def test_empty_short_duplicate_or_changed_total(self):
        api = Simulated(self.db, cap=1)
        self.assertEqual(api.read(self.spec), ([], False))
        self.fill(2)
        with patch.object(api, "_batch", return_value=([], 1)), self.assertRaises(Failure):
            api.read(self.spec)
        sample = dict(AA="A", BB="B", CC="C", DD="D", MANDT="000")
        with patch.object(api, "_batch", return_value=([sample.copy(), sample.copy()], 2)):
            with self.assertRaisesRegex(Failure, "重複"):
                api.read(self.spec)
        with patch.object(api, "_count", side_effect=[2, 3]), self.assertRaisesRegex(Failure, "筆數變更"):
            api.read(self.spec)

    def test_explicit_repository_projection(self):
        self.fill(4)
        api = Simulated(self.db, cap=1)
        s = replace(self.spec, client="", predicate="DD >= '00000002'")
        self.assertNotIn("MANDT", s.sql(api.cfg))
        self.assertEqual([r["DD"] for r in api.read(s)[0]], ["00000002", "00000003"])
