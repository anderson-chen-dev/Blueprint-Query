"""以隔離的合成資料驗證組織圖、同值連結、舊快照及顯示切換。"""
import unittest
from copy import deepcopy
from dataclasses import replace

from sample import DiagramExample, fixture
from blueprint_query import Application
from catalog import BY_TABLE, WAREHOUSE_TABLES
from connection import Failure, settings
from query import View
from relations import COLUMNS, TARGETS
from snapshot import directory, encode, load, masked_view, refresh


def follow(view, ref):
    table, field, pos = ref.split(":")
    return view.details(dict(table=table, field=field, pos=int(pos)))


def codes(nodes):
    return {n["code"] for n in nodes}


class Maps(unittest.TestCase):
    def setUp(self):
        ctx = fixture()
        self.root = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.local = self.root / "local"
        self.cfg = settings(self.root)
        self.snap = refresh(self.cfg, local=self.local, factory=DiagramExample)
        self.view = View(self.snap)
        self.assertFalse(self.snap["history"][0]["errors"])

    def org(self, **args):
        return self.view.organization({"q": "H100", **args})

    def test_company_exact_ahead_of_name_and_non_search_fields(self):
        for q in ("H100", "  h100 ", "h1"):
            response = self.org(q=q)
            self.assertEqual(response["selected"]["BUKRS"], "H100")
            self.assertEqual(response["rows"][0]["BUKRS"], "H100")
        self.assertEqual(self.org()["total"], 27)
        self.assertEqual(self.org()["matches"][:2], [0, 3])
        self.assertEqual(self.org(q="YCOA")["total"], 0)
        self.assertEqual(self.org(q="示範製造公司")["selected"]["BUKRS"], "H100")
        self.assertEqual(self.org(page=2)["total"], 27)
        self.assertIsNone(self.org(q="XYZ_UNKNOWN")["graph"])
        search = self.view.search({"q":"h100"})
        self.assertTrue(search["T001"]["exact"])
        self.assertEqual(search["T001"]["locate"]["slot"], self.org()["slot"])
        self.assertEqual(search["TVKO"]["locate"]["sale"], self.org()["graph"]["sale"])
        self.assertNotIn("locate",self.view.search({"q":"h10"})["T001"])
        self.assertEqual(self.view.details(dict(table="T001", q="h100"))["rows"][0]["BUKRS"], "H100")
        self.assertEqual(self.view.details(dict(table="T001", q="h100", sort="BUKRS"))["rows"][0]["BUKRS"], "1000")
        self.assertEqual(self.view.rows("T001")[0]["BUKRS"], "1000")

    def test_supply_ownership_and_pagination_are_separate(self):
        other = deepcopy(self.snap)
        source = other["data"]["T001W"]["rows"]
        source.append({**source[0], "WERKS":"H103", "BWKEY":"B101"})
        # 故意加入不屬於該公司的跨公司供貨工廠。
        other["data"]["TVKWZ"]["rows"].append(dict(VKORG="H100", WERKS=source[0]["WERKS"], VTWEG="10"))
        v = View(other)
        supply = v.organization(dict(q="H100"))["graph"]
        self.assertEqual(supply["saleNode"]["code"], "H100")
        self.assertEqual(supply["pages"], 2)
        self.assertEqual(supply["plants"][0]["owner"]["code"], "1000")
        self.assertNotIn("H103", codes(supply["plantChoices"]))
        owned = v.organization(dict(q="H100", sale=-1, plantPage=2))["graph"]
        self.assertEqual(owned["plants"][0]["node"]["code"], "H103")
        self.assertNotIn("saleNode", owned)
        self.assertNotIn(source[0]["WERKS"], codes(owned["plantChoices"]))
        empty_sale = next(s["pos"] for s in supply["saleChoices"] if s["code"] == "D000")
        self.assertEqual(v.organization(dict(q="H100", sale=empty_sale))["graph"]["plants"], [])

    def test_compare_plant_pair_and_common_purchasing(self):
        graph = self.org(diagram="compare")["graph"]
        self.assertNotEqual(graph["left"], graph["right"])
        a, b = graph["plants"]
        self.assertEqual([a["node"]["code"], b["node"]["code"]], ["H101","H102"])
        self.assertEqual(codes(a["purchases"]) & codes(b["purchases"]), {"H100"})
        self.assertEqual(codes(a["sales"]) & codes(b["sales"]), {"H100"})
        swapped = self.org(diagram="compare", left=graph["right"], right=graph["left"])["graph"]
        self.assertEqual(swapped["plants"][0]["node"]["code"], "H102")
        with self.assertRaises(Failure):
            self.org(diagram="compare", left=graph["left"], right=graph["left"])
        with self.assertRaises(Failure):
            self.org(diagram="compare", left=0)
        self.assertFalse(self.org(diagram="compare", sale=graph["saleChoices"][-1]["pos"])["graph"]["plants"])

    def test_warehouse_scoped_keys_and_missing_ewm(self):
        graph = self.org(diagram="warehouse")["graph"]
        first, second = [p["warehouse"] for p in graph["plants"]]
        self.assertEqual((first["total"], second["total"]), (11, 3))
        for wh, plant, wm in ((first,"H101","H10"), (second,"H102","H20")):
            group = next(g for g in wh["groups"] if "101A" in codes(g["places"]))
            self.assertEqual(group["wm"]["code"], wm)
            self.assertEqual(bool(group["ewm"]), plant == "H101")
            ref = next(p["ref"] for p in group["places"] if p["code"] == "101A")
            detail = follow(self.view,ref)
            self.assertEqual(detail["total"], 1)
            self.assertEqual(detail["rows"][0]["WERKS"], plant)
            x = detail["exact"]
            self.assertEqual(x["context"], plant)
            self.assertEqual(x["locate"]["diagram"], "warehouse")
            for link in x["related"]:
                dest = follow(self.view, link["ref"])
                self.assertEqual(dest["total"], link["count"])
                self.assertEqual(dest["exact"]["context"], plant)
                if link["table"] == "T320":
                    self.assertEqual(dest["rows"][0]["LGNUM"], wm)
            self.assertEqual(any(l["table"]=="/SCWM/TMAPSTLOC" for l in x["related"]), plant=="H101")

    def test_typed_links_and_same_literal(self):
        r = self.org()
        company = r["graph"]["companyRefs"]["BUKRS"]
        exact = follow(self.view, company)["exact"]
        related = {(x["table"],x["field"]) for x in exact["related"]}
        others = {(x["table"],x["field"]) for x in exact["others"]}
        self.assertIn(("TVKO","BUKRS"), related)
        self.assertIn(("TVKO","VKORG"), others)
        self.assertIn(("T024E","EKORG"), others)
        self.assertIn(("/SCWM/T300","LGNUM"), others)
        self.assertEqual(exact["locate"]["slot"], r["slot"])
        self.assertTrue(related.isdisjoint(others))
        for link in exact["related"] + exact["others"]:
            self.assertEqual(follow(self.view, link["ref"])["total"], link["count"])
        plant = follow(self.view, r["graph"]["plants"][0]["node"]["ref"])
        self.assertEqual(plant["total"],1)
        self.assertTrue(plant["refs"][0]["BWKEY"].startswith("T001K:BWKEY:"))
        self.assertTrue(plant["refs"][0]["EKORG"].startswith("T024E:EKORG:"))
        loc = plant["exact"]["locate"]
        org = self.view.organization(dict(slot=loc["slot"], sale=loc["sale"], plant=loc["plant"]))
        self.assertEqual(org["graph"]["plants"][0]["node"]["code"], "H101")
        self.assertEqual(org["page"], 2)

    def test_finance_sales_and_summary_paths(self):
        f = self.org(diagram="finance")["graph"]["finance"]
        self.assertEqual(codes(f["controls"][0]["costs"]), {"C0001"})
        self.assertEqual(codes(f["controls"][0]["profits"]), {"P0001"})
        self.assertEqual(codes(f["activeAreas"]), {"01"})
        self.assertTrue(f["activeAreas"][0]["ref"].startswith("T093:AFABER:"))
        s = self.org(diagram="sales")["graph"]["distribution"]
        self.assertEqual(codes(s["channels"]), {"10"})
        self.assertEqual(codes(s["divisions"]), {"01"})
        self.assertEqual(codes(s["offices"]), {"D001"})
        self.assertEqual(codes(s["teams"]), {"A01"})
        self.assertEqual(follow(self.view, s["divisions"][0]["ref"])["exact"]["value"], "01")
        summary = self.org(diagram="summary")
        for table,item in summary["items"].items():
            result = self.view.details(dict(table=table,companySlot=summary["slot"]))
            self.assertEqual(item["count"], result["total"])

    def test_center_descriptions_follow_the_company_assignment_and_controlling_area(self):
        summary = self.org(diagram="summary")
        control = self.org(diagram="finance")["graph"]["finance"]["controls"][0]
        for table, group, name, text in (
                ("CSKS", "costs", "製造一課", "組裝線人力及間接成本"),
                ("CEPC", "profits", "製造事業部", "生產與銷售損益")):
            item = summary["items"][table]
            self.assertEqual(item["count"], 1)
            self.assertEqual(item["sample"][0]["KTEXT"], name)
            node, = control[group]
            self.assertEqual((node["name"], node["description"]), (name, text))
            self.assertEqual(follow(self.view, node["ref"])["rows"], item["sample"])
            self.assertEqual(self.view.search(dict(q=name))[table]["count"], 1)
            self.assertEqual(self.view.details(dict(table=table, companySlot=summary["slot"], q=text))["total"], 1)
        self.assertNotIn("另一控制範圍", str(control))
        masked = View(masked_view(self.cfg, self.snap, self.local))
        safe = masked.organization(dict(slot=summary["slot"], diagram="finance"))
        self.assertNotIn("製造一課", str(safe))
        self.assertNotIn("生產與銷售損益", str(safe))
        self.assertEqual(safe["items"]["CEPC"]["count"], 1)

    def test_snapshot_mask_preserves_qualified_links(self):
        raw = self.org(diagram="compare")
        for snap in (masked_view(self.cfg,self.snap,self.local),
                     refresh(replace(self.cfg,mask=True),local=self.local,factory=DiagramExample)):
            view = View(snap)
            result = view.organization(dict(slot=raw["slot"],sale=raw["graph"]["sale"],diagram="compare"))
            for term in ("H100","H101","H102","示範製造公司",'"101A"'):
                self.assertNotIn(term,encode(result).decode())
            wh = result["graph"]["plants"][0]["warehouse"]
            pair = next(g for g in wh["groups"] if g["ewm"])
            self.assertTrue(pair["wm"]["ref"].startswith("T300:"))
            self.assertTrue(pair["ewm"]["ref"].startswith("/SCWM/T300:"))
            x = follow(view,pair["places"][0]["ref"])["exact"]
            self.assertEqual({r["table"] for r in x["related"]}, {"T320","/SCWM/TMAPSTLOC"})
            self.assertFalse(x["others"])
            self.assertEqual(x["context"], result["graph"]["plants"][0]["node"]["code"])

    def test_refresh_relocates_by_keys_and_revalidates_scope(self):
        class Reordered(DiagramExample):
            def read(self, spec):
                rows, cut = super().read(spec)
                return list(reversed(rows)), cut

        new = refresh(self.cfg,local=self.local,factory=Reordered)
        app = Application(self.root, self.local)
        mark = dict(company="H100", sale="H100", left="H102", right="H101")
        args = dict(bookmark=mark, id=self.snap["id"])
        state = app.query("/api/overview", args)["resume"]
        self.assertNotEqual(state["slot"], self.org()["slot"])
        updated = View(new).organization(dict(state, diagram="compare"))
        self.assertEqual(updated["selected"]["BUKRS"], "H100")
        self.assertEqual([p["node"]["code"] for p in updated["graph"]["plants"]], ["H102", "H101"])
        self.assertIsNone(app.query("/api/overview", dict(args, id="unknown"))["resume"])
        self.assertTrue(View(new).resume_org(dict(mark, company="NOPE"))["missing"])
        self.assertTrue(View(new).resume_org(dict(mark, sale="V000"))["changed"])
        self.assertTrue(View(new).resume_org(dict(mark, left="P000"))["changed"])

    def test_legacy_snapshot_requires_no_network_or_rewrite(self):
        old = deepcopy(self.snap)
        from catalog import CORE_TABLES
        old["data"] = {t:part for t,part in old["data"].items() if t in CORE_TABLES - WAREHOUSE_TABLES - {"TKEB"}}
        path = directory(self.cfg,self.local) / "latest.json"
        path.write_bytes(encode(old))
        loaded = load(self.cfg,self.local)
        self.assertEqual(set(loaded["data"]), set(BY_TABLE))
        for t in WAREHOUSE_TABLES:
            self.assertIn("更新資料", loaded["data"][t]["error"])
        self.assertEqual(View(loaded).organization(dict(q="H100"))["selected"]["BUKRS"], "H100")
        self.assertEqual(path.read_bytes(), encode(old))

    def test_routes_and_invalid_references(self):
        for table, field in TARGETS.values():
            self.assertIn((table, field), COLUMNS)
        sql = BY_TABLE["/SCWM/TMAPSTLOC"].sql(self.cfg)
        self.assertIn("a~LOGSYS = b~LOGSYS", sql)
        self.assertIn("b~MANDT = '000'", sql)
        self.assertIn("b~LOGSYS <> ' '", sql)
        for args in (dict(plant=True),dict(sale=999999),dict(plant=0),dict(diagram=[]),
                     dict(diagram="unknown"),dict(q="",slot=-1)):
            with self.assertRaises(Failure):
                self.org(**args)
        for field,pos in (("BUKRS", -1),("BUKRS",True),("BUTXT",0),("BUKRS",10000)):
            with self.assertRaises(Failure):
                self.view.details(dict(table="T001", field=field, pos=pos))
        app = Application(self.root,self.local)
        with self.assertRaises(Failure):
            app.query("/api/details", dict(table="T001", id="old", field="BUKRS",pos=0))


if __name__ == "__main__":
    unittest.main()
