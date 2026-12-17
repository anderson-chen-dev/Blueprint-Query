"""本機套件樹、身份保護、升版相容及 ADT 物件目錄的合成測試。"""
import json
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import patch

from sample import Application, EXAMPLE, fixture, refresh, settings
from package_sample import ROOT_PACKAGE, SUBPACKAGE, SamplePackages
from test_paging import Simulated
from catalog import ADT_QUERY_BYTES, BY_TABLE, count_sql
from connection import ADT, Failure, TableFailure
from package_texts import read_directory, supplement
from package_tree import package_tree
from query import View
from snapshot import compare, directory, encode, load, source_path
from storage import DiskRows, Writer


def leaves(tree):
    return [(group["label"], folder["label"], item) for group in tree["groups"]
            for folder in group["folders"] for item in folder["items"]]


def index(snap, key, field, value):
    return next(i for i, r in enumerate(snap["data"][key]["rows"]) if r[field] == value)


class LocalTree(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(fixture())
        self.local = self.root / "local"
        self.cfg = settings(self.root)
        self.app = Application(self.root, self.local, lambda *_: self.fail("不可發動更新"))
        patcher = patch.object(ADT, "__init__", side_effect=AssertionError("不可連線 SAP"))
        patcher.start()
        self.addCleanup(patcher.stop)
        for stage in ("core", "custom"):
            self.snap = refresh(self.cfg, local=self.local, factory=SamplePackages, stage=stage)
        self.args = dict(table="TDEVC", field="DEVCLASS", id=self.snap["id"],
                         pos=index(self.snap, "TDEVC", "DEVCLASS", ROOT_PACKAGE))

    def tree(self, **kw):
        return self.app.query("/api/package", {**self.args, **kw})

    def test_only_direct_objects_and_actual_parents(self):
        tree = self.tree()
        self.assertEqual((tree["name"], tree["text"], tree["count"]), (ROOT_PACKAGE, "採購管理", 132))
        self.assertEqual([c["name"] for c in tree["children"]], [SUBPACKAGE])
        self.assertEqual(sum(g["count"] for g in tree["groups"]), 132)
        self.assertEqual(len({obj["ref"] for _, _, obj in leaves(tree)}), 132)
        self.assertNotIn("ZREQ_CHECK", [item["name"] for _, _, item in leaves(tree)])
        subpos = int(tree["children"][0]["ref"].split(":")[2])
        sub = self.tree(pos=subpos)
        self.assertEqual((sub["count"], sub["parent"]["name"]), (1, ROOT_PACKAGE))
        self.assertEqual(self.tree(pos=subpos, field="PARENTCL"), tree)
        self.assertEqual(self.tree(table="TADIR", pos=0), tree)
        empty = self.tree(pos=index(self.snap, "TDEVC", "DEVCLASS", "ZDEMO_EMPTY"))
        self.assertEqual((empty["count"], empty["groups"]), (0, []))

    def test_type_resolution_and_precise_leaf(self):
        out = leaves(self.tree())
        summaries = {(g, f, o["name"]): o for g, f, o in out}
        self.assertEqual(sum(f == "資料庫表格" for g, f, o in out), 5)
        self.assertIn(("字典物件", "結構", "ZS_PO_HEAD"), summaries)
        self.assertIn(("INCLUDE", "", "ZPO_MAIN_TOP"), summaries)
        self.assertIn(("類別程式庫", "介面", "ZIF_PO_CHECK"), summaries)
        self.assertIn(("條件表", "", "A912"), summaries)
        self.assertIn(("條件表資訊結構", "", "A910"), summaries)
        self.assertIn(("增強", "增強實作", "ZPO_EXT"), summaries)
        self.assertEqual(summaries["交易", "", "ZPO_LIST"]["text"], "採購清單查詢")
        for g, f, item in out:
            if item["name"] == "ZPO_CHECK":
                t, field, pos = item["ref"].split(":")
                result = self.app.query("/api/details", dict(self.args, table=t, field=field, pos=int(pos)))
                self.assertEqual([r["OBJECT"] for r in result["rows"]], [item["kind"]])
                self.assertEqual(result["refs"][0]["OBJ_NAME"], item["ref"])
                self.assertEqual(bool(result["sources"][0]), item["kind"] == "PROG")
                self.assertEqual(result["exact"]["qualifier"], "OBJECT")
        links = View(self.snap).links
        self.assertEqual(links.target("TADIR", "OBJ_NAME", {"OBJ_NAME": ROOT_PACKAGE, "OBJECT": "DEVC"}),
                         "TDEVC:DEVCLASS:" + str(self.args["pos"]))

    def test_no_remote_or_free_form_queries(self):
        for kw in (dict(table="T001"), dict(field="CTEXT"), dict(pos=False), dict(pos=-1),
                   dict(pos=999999), dict(table=[]), dict(field="OBJ_NAME"), dict(id="expired"),
                   dict(pos="0"), dict(field="PARENTCL")):
            with self.subTest(kw=kw), self.assertRaises(Failure):
                self.tree(**kw)
        self.assertEqual(self.tree(package="ZANY", name="ZANY", sql="invalid"), self.tree())

    def test_no_leaks_in_both_privacy_modes(self):
        for persistent in (False, True):
            if persistent:
                (self.root / "ADT.ini").write_text(EXAMPLE.replace("false", "true"), encoding="utf-8")
                for stage in ("core", "custom"):
                    self.snap = refresh(settings(self.root), local=self.local, factory=SamplePackages, stage=stage)
                self.args["id"] = self.snap["id"]
            tree = self.tree(mask=not persistent)
            encoded = json.dumps(tree, ensure_ascii=False)
            self.assertTrue(tree["masked"])
            self.assertEqual((tree["count"], len(tree["children"])), (132, 1))
            self.assertIn("資料庫表格", encoded)
            for secret in (ROOT_PACKAGE, SUBPACKAGE, "ZPO_", "ZPUR_REPORT", "採購管理", "請購簽核", "採購檢核"):
                self.assertNotIn(secret, encoded)
            self.assertFalse(any(o["text"] or o["source"] for _, _, o in leaves(tree)))

    def test_legacy_json_remains_read_only(self):
        part = self.snap["data"]["TADIR"]
        for row in part["rows"]:
            del row["TABCLASS"], row["OBJ_TEXT"]
        old = encode(self.snap)
        path = source_path(self.cfg, self.local)
        path.write_bytes(old)
        tree = self.tree()
        self.assertIn("待分類", str(tree["groups"]))
        self.assertIn("客製與增強", str(tree["alerts"]))
        self.assertEqual(tree["count"], 132)
        self.assertEqual(path.read_bytes(), old)

    def test_disk_legacy_and_cross_batch_lookup(self):
        spec = BY_TABLE["TADIR"]
        old_spec = replace(spec, columns=" ".join(f"{f}=欄位" for f in spec.source_fields))
        part = self.snap["data"]["TADIR"]
        part["rows"] = [dict(OBJECT="PROG", OBJ_NAME=f"ZR_{i:04}", DEVCLASS=ROOT_PACKAGE, GENFLAG="")
                        for i in range(1721)]
        progs = self.snap["data"]["TRDIR"]
        progs["rows"] = [dict(NAME=r["OBJ_NAME"], SUBC="I" if n % 5 == 0 else "1", APPL="", RSTAT="")
                         for n, r in enumerate(part["rows"])]
        with Writer(directory(self.cfg, self.local), self.snap["id"]) as writer:
            for source, component in ((old_spec, part), (BY_TABLE["TRDIR"], progs)):
                writer.store(source, component, None, True, compare)
                self.assertIsInstance(component["rows"], DiskRows)
                component["rows"] = {"sqlite": 1721}
            writer.published = True
        source_path(self.cfg, self.local).write_bytes(encode(self.snap))
        self.assertEqual(load(self.cfg, self.local)["data"]["TADIR"]["pending"], ["TABCLASS", "OBJ_TEXT"])
        total = {g["label"]:g["count"] for g in self.tree()["groups"]}
        self.assertEqual(total, {"程式": 1376, "INCLUDE": 345})
        self.assertEqual(self.tree(mask=True)["count"], 1721)

        # 只更新核心時，舊版客製目錄的 SQLite 及待補欄位要完整保留。
        next_snap = refresh(self.cfg, local=self.local, factory=SamplePackages, stage="core")
        after = load(self.cfg, self.local)["data"]["TADIR"]
        self.assertEqual(after["pending"], ["TABCLASS", "OBJ_TEXT"])
        self.assertEqual(after["rows"].path.stem, self.snap["id"])
        self.assertEqual(self.tree(id=next_snap["id"])["count"], 1721)
        latest = refresh(self.cfg, local=self.local, factory=SamplePackages, stage="custom")
        self.assertEqual(self.tree(id=latest["id"])["count"], 132)
        self.assertFalse(load(self.cfg, self.local)["data"]["TADIR"].get("pending"))
        with self.assertRaisesRegex(Failure, "快照已切換"):
            self.tree(mask=True)

    def test_missing_package_definition_or_unsupported_program(self):
        data = self.snap["data"]
        data["TADIR"]["rows"][0].update(OBJECT="PROG", OBJ_NAME="AOTHER", DEVCLASS="ZNO_MASTER")
        data["TADIR"]["rows"][1].update(OBJECT="PROG", OBJ_NAME="ZPOOL", DEVCLASS="ZNO_MASTER")
        data["TRDIR"]["rows"].append({"NAME":"ZPOOL", "SUBC":"F"})
        tree = package_tree(View(self.snap), dict(self.args,table="TADIR",pos=0))
        self.assertEqual((tree["name"],tree["count"]),("ZNO_MASTER",2))
        self.assertIn("套件定義不在快照內", str(tree["alerts"]))
        self.assertFalse(any(item["source"] for _, _, item in leaves(tree)))

    def test_missing_data_unknown_types_and_cycles(self):
        data = self.snap["data"]
        data["TDEVC"]["rows"][0]["PARENTCL"] = SUBPACKAGE
        data["TADIR"]["rows"][0].update(OBJECT="ZZ99", TABCLASS="")
        data["TADIR"]["cut"] = True
        out = package_tree(View(self.snap), self.args)
        self.assertIn("循環", str(out["alerts"]))
        self.assertIn("僅部分資料", out["status"])
        self.assertIn(("其他物件", "ZZ99"), [(g,f) for g,f,_ in leaves(out)])
        data["TADIR"].update(error="缺少權限", rows=[], cut=False)
        failed = package_tree(View(self.snap), self.args)
        self.assertEqual(failed["status"], "未取得")
        self.assertEqual(len(failed["children"]), 1)
        del data["TADIR"]
        self.assertEqual(package_tree(View(self.snap), self.args)["status"], "尚未擷取")


class DirectoryRead(Simulated):
    def _batch(self, sql, fields, size):
        if len(sql.encode("utf-8")) > ADT_QUERY_BYTES:
            raise AssertionError("ADT 查詢過長")
        return super()._batch(sql.replace("ORDER BY PRIMARY KEY", "ORDER BY OBJECT, OBJ_NAME"), fields, size)


class RepositoryExtraction(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.api = DirectoryRead(self.db, cap=7)
        self.spec = BY_TABLE["TADIR"]
        self.db.execute("CREATE TABLE TADIR(PGMID, OBJECT, OBJ_NAME, DEVCLASS, GENFLAG, DELFLAG)")

    def test_disjoint_names_long_keys_deleted_objects_and_optional_limit(self):
        valid = [(kind, prefix + "_" * 36 + str(n).zfill(3), pkg)
                 for kind in ("TABL", "PROG") for prefix,pkg in
                 (("Z","YMM"),("Y","ZMM"),("A","ZMM"),("B","YMM"),("C","ZMM"),("D","YMM"),("Z","OTHER"))
                 for n in (range(16) if pkg!="OTHER" else range(16,22))]
        for kind, name, pkg in valid + [("TABL", "STANDARD", "OTHER")]:
            self.db.execute("INSERT INTO TADIR VALUES ('R3TR',?,?,?,' ',' ')", (kind,name,pkg))
        self.db.execute("INSERT INTO TADIR VALUES ('LIMU','TABL','YINVALID','ZMM',' ',' ')")
        self.db.execute("INSERT INTO TADIR VALUES ('R3TR','PROG','ZDELETE','ZMM',' ','X')")
        self.assertLessEqual(len(count_sql(self.spec.sql(self.api.cfg)).encode()), ADT_QUERY_BYTES)
        progress = []
        self.api.on_batch = lambda n,m: progress.append(n)
        rows, cut = read_directory(self.api, self.spec)
        self.assertFalse(cut)
        self.assertEqual(self.api.total,len(valid))
        self.assertEqual(len(rows),len(valid))
        self.assertEqual({(r["OBJECT"],r["OBJ_NAME"],r["DEVCLASS"]) for r in rows},set(valid))
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[-1], len(valid))
        self.assertTrue(all("OBJ_TEXT" not in sql and "TABCLASS" not in sql for sql in self.api.calls))
        for limit in (10,86,146):
            self.api.cfg = replace(self.api.cfg,limit=limit)
            rows, cut = read_directory(self.api, self.spec)
            self.assertTrue(cut)
            self.assertEqual(len(rows),limit)
            self.assertEqual(len({(r["OBJECT"], r["OBJ_NAME"]) for r in rows}),limit)

    def test_ddl_and_language_fallback(self):
        api = self.api
        self.db.execute("CREATE TABLE TDEVC(DEVCLASS, PARENTCL, COMPONENT)")
        self.db.execute("INSERT INTO TDEVC VALUES ('ZPKG','YTOP','APP')")
        self.db.execute("CREATE TABLE TDEVCT(DEVCLASS, SPRAS, CTEXT)")
        self.db.execute("INSERT INTO TDEVCT VALUES ('ZPKG','E','Purchase')")
        self.db.execute("CREATE TABLE DD02L(TABNAME, AS4LOCAL, AS4VERS, TABCLASS)")
        self.db.execute("CREATE TABLE DD02T(TABNAME, DDLANGUAGE, AS4LOCAL, AS4VERS, DDTEXT)")
        for name, cat in (("ZTBL","TRANSP"), ("ZSTR","INTTAB")):
            self.db.execute("INSERT INTO TADIR VALUES ('R3TR','TABL',?,'ZPKG','',' ')", (name,))
            self.db.execute("INSERT INTO DD02L VALUES (?,'A','0000',?)", (name,cat))
            self.db.execute("INSERT INTO DD02T VALUES (?,'E','A','0000','English')", (name,))
            self.db.execute("INSERT INTO DD02T VALUES (?,'M','N','0000','Inactive')", (name,))
        self.db.execute("INSERT INTO DD02T VALUES ('ZTBL','M','A','0000','採購單')")
        api.cfg = replace(api.cfg, language="ZF")
        packages, _ = api.read(replace(BY_TABLE["TDEVC"],primary=False))
        self.assertEqual(packages[0]["CTEXT"],"Purchase")
        self.assertFalse(any("CTEXT" in sql for sql in api.calls if " FROM TDEVC " in sql))
        objects, cut = api.read(self.spec)
        self.assertEqual({r["OBJ_NAME"]:(r["TABCLASS"],r["OBJ_TEXT"]) for r in objects},
                         {"ZTBL":("TRANSP","採購單"),"ZSTR":("INTTAB","English")})
        self.assertFalse(cut)
        self.assertEqual(api.total,2)
        self.assertFalse(api.text_issue)

    def test_auxiliary_failure_preserves_directory(self):
        self.api.text_pending = set()
        row = dict(OBJECT="TABL", OBJ_NAME="ZTABLE", DEVCLASS="ZPKG")
        with patch.object(self.api,"_read_rows",side_effect=TableFailure("不可揭露原因")):
            supplement(self.api,self.spec,[row])
        self.assertEqual(row["OBJ_NAME"],"ZTABLE")
        self.assertEqual((row["TABCLASS"], row["OBJ_TEXT"]),("",""))
        self.assertEqual(self.api.text_pending,{"TABCLASS","OBJ_TEXT"})
        self.assertIn("DD02T",self.api.text_issue)
        self.assertNotIn("不可揭露原因",self.api.text_issue)
