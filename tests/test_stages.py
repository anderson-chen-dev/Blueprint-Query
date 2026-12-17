"""分組擷取、SQLite 本機查詢及跨版本保留。資料均為測試產生。"""
from __future__ import annotations

import json
from pathlib import Path
import unittest
from unittest.mock import patch

from sample import Example, fixture
from blueprint_query import Application
from catalog import BY_TABLE, CORE_TABLES, PAUSED_TABLES
from connection import Failure, TableFailure, settings
from query import View
from snapshot import LATER_MODULE_TABLES, directory, load, masked_view, refresh
from stages import estimates, STAGES, STAGE_OF
from storage import DiskRows


class BigExample(Example):
    # 每個組別至少一張測試表會跨過 SQLite 門檻。
    change = False
    fail = ""
    calls = []
    def read(self, spec):
        self.calls.append(spec.table)
        if spec.table==self.fail:
            raise TableFailure("沒有權限")
        if spec.table in ("T005","TRDIR","TSTC"):
            rows = []
            for i in range(1660):
                row = {f: "" for f in spec.fields}
                key = f"ZDEMO{i:05d}"
                if spec.table=="T005":
                    row.update(LAND1=f"{i:05d}", SPRAS="M")
                elif spec.table=="TRDIR":
                    row.update(NAME=key,SUBC="1",APPL="DEMO")
                else:
                    row.update(TCODE=f"ZTX{i:05d}",PGMNA=key,DYPNO="0001")
                rows.append(row)
            if self.change and spec.table=="TSTC":
                rows[0]["TCODE"] = "ZNEW"
                rows[1]["DYPNO"] = "0002"
            return rows, False
        rows,_=super().read(spec)
        return rows,False


class StageTests(unittest.TestCase):
    def setUp(self):
        temp = fixture()
        self.root = temp.__enter__()
        self.addCleanup(temp.__exit__,None,None,None)
        self.local = self.root/"local"
        self.cfg = settings(self.root)
        self.storage = directory(self.cfg,self.local)
        BigExample.calls = []
        BigExample.change = False
        BigExample.fail = ""

    def update(self, stage="core"):
        BigExample.calls=[]
        snap=refresh(self.cfg,local=self.local,factory=BigExample,stage=stage)
        self.assertEqual(BigExample.calls, [s.table for s in STAGES[stage]])
        self.assertFalse(snap["history"][0]["errors"])
        return snap

    def test_choose_only_one_disjoint_group(self):
        all_tables=[s.table for group in STAGES.values() for s in group]
        self.assertEqual(len(all_tables),len(set(all_tables)))
        self.assertEqual(set(all_tables),set(BY_TABLE))
        self.assertEqual({s.table for s in STAGES["core"]}, CORE_TABLES)
        self.assertTrue(PAUSED_TABLES.isdisjoint(all_tables))
        self.assertEqual(len(STAGES["core"]),56)
        self.assertEqual(set(STAGES),{"core","modules","custom"})
        for key in ("modules","bulk","custom","other"):
            with self.assertRaises(Failure):
                self.update(key)
        self.assertEqual(BigExample.calls,[])
        with self.assertRaises(Failure):
            Application(self.root,self.local).start(["core"])
        self.assertEqual(len(estimates(None)),3)
        snap=self.update()
        self.assertTrue(all(p["time"] or p["error"] for p in snap["data"].values()))
        self.assertEqual(sum(bool(p["time"]) for p in snap["data"].values()),56)
        self.assertEqual(snap["history"][0]["tables"],56)
        self.assertEqual(snap["history"][0]["rows"],snap["history"][0]["count"])
        self.assertEqual(sum(g["complete"] for g in estimates(snap)),1)
        config=estimates(snap)[0]
        self.assertEqual(config["rows"],snap["history"][0]["rows"])
        self.assertGreater(config["measured"],0)
        before=load(self.cfg,self.local)
        next_snap=self.update("custom")
        self.assertEqual(next_snap["data"]["T001"],before["data"]["T001"])
        self.assertEqual(next_snap["stages"]["core"],before["stages"]["core"])
        self.assertNotIn("bulk",next_snap["stages"])
        self.assertNotIn("modules",next_snap["stages"])

    def test_paused_tables_are_not_read_or_refreshed_after_upgrade(self):
        self.update()
        target = self.storage / "latest.json"
        original = json.loads(target.read_bytes())
        removed = dict(stage="bulk", id="0123456789abcdef", rows=3)
        for older in (False, True):
            old = json.loads(json.dumps(original))
            if older:
                for key in LATER_MODULE_TABLES:
                    old["data"].pop(key)
            for table in PAUSED_TABLES:
                # 即使原先的獨立 SQLite 檔案沒有搬入，新版也不應開啟它。
                old["data"][table] = dict(time="2026-12-15", rows={"sqlite": 3, "revision": removed["id"]})
            old["history"].insert(0, removed)
            old["stages"]["bulk"] = removed
            payload = json.dumps(old).encode()
            target.write_bytes(payload)
            snap = load(self.cfg, self.local)
            self.assertEqual(set(snap["data"]), set(BY_TABLE))
            self.assertNotIn("bulk", snap["stages"])
            self.assertNotIn(removed, snap["history"])
            self.assertEqual(len(View(snap).tables), 454)
            self.assertTrue(PAUSED_TABLES.isdisjoint(Application.report(snap)))
            with self.assertRaises(Failure):
                View(snap).details({"table":"NRIV"})
            with self.assertRaises(Failure):
                self.update("bulk")
            self.assertEqual(BigExample.calls, [])
            self.assertEqual(target.read_bytes(), payload)
        self.update("modules")
        self.assertTrue(PAUSED_TABLES.isdisjoint(BigExample.calls))
        self.assertTrue(PAUSED_TABLES.isdisjoint(json.loads(target.read_bytes())["data"]))
        self.assertEqual((self.storage / "previous.json").read_bytes(), payload)
        archive, = self.storage.glob("paused-*.json")
        self.assertEqual(archive.read_bytes(), payload)

    def test_disk_search_navigation_mask_and_paging(self):
        self.update()
        self.update("custom")
        snap=load(self.cfg,self.local)
        view=View(snap)
        self.assertIsInstance(view.rows("TRDIR"), DiskRows)
        self.assertEqual(view.search({"q":"zdemo00017"})["TRDIR"]["count"],1)
        self.assertTrue(view.search({"q":"zdemo00017"})["TRDIR"]["exact"])
        self.assertNotIn("TRDIR",view.search({"q":"%_' OR 1=1"}))
        r=view.details(dict(table="TSTC",sort="TCODE",desc=True,page=2,size=10))
        self.assertEqual((r["total"], r["rows"][0]["TCODE"]),(1660,"ZTX01649"))
        r=view.details(dict(table="TSTC",q="ZDEMO00017",size=10))
        self.assertEqual(r["refs"][0]["PGMNA"],"TRDIR:NAME:17")
        clicked=view.details(dict(table="TRDIR",field="NAME",pos=17))
        self.assertIn("TSTC",[i["table"] for i in clicked["exact"]["related"]])
        self.assertEqual(clicked["total"],1)
        hidden=View(masked_view(self.cfg,snap,self.local))
        masked=hidden.details({"table":"TSTC","page":2,"size":10})
        self.assertNotIn("ZDEMO",json.dumps(masked))
        self.assertEqual(masked["refs"][7]["PGMNA"],"TRDIR:NAME:17")
        value=masked["rows"][7]["PGMNA"]
        self.assertEqual(hidden.details(dict(table="TRDIR",q=value))["total"],1)
        self.assertEqual(hidden.search({"q":value})["TRDIR"]["count"],1)
        self.assertNotIn("TRDIR",hidden.search({"q":"ZDEMO00017"}))
        self.assertEqual(view.rows("TSTC")[17]["PGMNA"],"ZDEMO00017")

    def test_independent_files_lifecycle_and_failure_protection(self):
        self.update()
        old=self.update("custom")
        initial=old["data"]["TRDIR"]["rows"].path
        self.update("modules")
        self.update("core")
        current=load(self.cfg,self.local)
        self.assertTrue(all(s["complete"] for s in estimates(current)))
        self.assertTrue(initial.exists())
        self.assertEqual(current["data"]["TRDIR"]["rows"][0]["NAME"],"ZDEMO00000")
        BigExample.change=True
        later=self.update("custom")
        self.assertEqual(later["data"]["TSTC"]["changes"],[1,1,1])
        self.assertTrue(initial.exists())  # 前一版仍引用
        self.update("core")
        self.assertFalse(initial.exists())
        before=load(self.cfg,self.local)
        BigExample.fail="TSTC"
        with self.assertRaises(Failure):
            self.update("custom")
        saved=load(self.cfg,self.local)
        self.assertEqual(saved["id"],before["id"])
        self.assertEqual(saved["data"]["TSTC"]["rows"][0]["TCODE"],"ZNEW")
        self.assertEqual(len(list(self.storage.glob("tables/*.sqlite3"))),2)
        BigExample.fail=""
        with patch("snapshot.os.replace",side_effect=PermissionError),self.assertRaises(PermissionError):
            self.update("modules")
        self.assertEqual(load(self.cfg,self.local)["id"],before["id"])

    def test_invalid_db_references_fail_closed(self):
        self.update()
        self.update("modules")
        target=self.storage/"latest.json"
        doc=json.loads(target.read_bytes())
        doc["data"]["T005"]["rows"]["revision"]="../external"
        target.write_text(json.dumps(doc),encoding="utf-8")
        with self.assertRaises(Failure):
            load(self.cfg,self.local)
