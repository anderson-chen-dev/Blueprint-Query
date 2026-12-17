"""從已讀取的 SAP 分配表建立圖形資料，圖形節點使用同一套明細超連結。"""
from __future__ import annotations

from collections import defaultdict

from connection import Failure

MODES = {"network", "compare", "sales", "warehouse", "finance", "summary"}


class Diagram:
    def __init__(self, view, company, groups):
        self.view = view
        self.company = company
        self.groups = groups
        self.links = view.links

    def take(self, table, field, code):
        rows = self.view.rows(table)
        return [rows[i] for i in self.links.positions(table, field, code)]

    def node(self, table, row, field, name=None):
        if not row or not row.get(field):
            return None
        return dict(code=row[field], name=row.get(name, ""), ref=self.links.target(table, field, row))

    def nodes(self, table, rows, field, name=None):
        unique = {}
        for row in rows:
            value = row[field]
            if value and value not in unique:
                unique[value] = self.node(table, row, field, name)
        return list(unique.values())

    def choice(self, table, row, field, name):
        ids = self.links.positions(table, field, row[field])
        return dict(code=row[field], name=row[name], pos=ids[0])

    def warehouse(self, plant):
        code = plant["WERKS"]
        erp = {r["LGORT"]: r for r in self.take("T320", "WERKS", code)}
        ewm = {r["STGE_LOC"]: r for r in self.take("/SCWM/TMAPSTLOC", "PLANT", code)}
        stock = self.take("T001L", "WERKS", code)
        # 相同儲存地點代碼在不同工廠可重複，兩側都先限定工廠再比對 LGORT。
        grouped = defaultdict(list)
        for row in stock:
            loc = row["LGORT"]
            grouped[(erp.get(loc, {}).get("LGNUM", ""), ewm.get(loc, {}).get("LGNUM", ""))].append(row)
        groups = []
        for (lgnum, wme), rows in sorted(grouped.items(), key=lambda x: (not x[0][0], not x[0][1], x[0])):
            loc = rows[0]["LGORT"]
            groups.append(dict(
                wm=self.node("T320", erp.get(loc), "LGNUM") if lgnum else None,
                ewm=self.node("/SCWM/TMAPSTLOC", ewm.get(loc), "LGNUM") if wme else None,
                places=self.nodes("T001L", rows, "LGORT", "LGOBE")))
        unmatched = len((erp.keys() | ewm.keys()) - {r["LGORT"] for r in stock})
        return dict(groups=groups, total=len(stock), unmatched=unmatched)

    def plant(self, row, sale, compare=False):
        code = row["WERKS"]
        owner = self.take("T001K", "BWKEY", row["BWKEY"])
        shipping = self.take("TVSWZ", "WERKS", code)
        supply = self.take("TVKWZ", "WERKS", code)
        selected = [r for r in supply if r["VKORG"] == sale] if sale else supply
        return dict(
            node=self.node("T001W", row, "WERKS", "NAME1"),
            area=self.node("T001W", row, "BWKEY"),
            owner=self.node("T001K", owner[0], "BUKRS") if len(owner) == 1 else None,
            standard=self.node("T001W", row, "EKORG"),
            purchases=self.nodes("T024W", self.take("T024W", "WERKS", code), "EKORG"),
            sales=self.nodes("TVKWZ", supply if compare else selected, "VKORG"),
            channels=self.nodes("TVKWZ", selected, "VTWEG") if sale else [],
            shipping=self.nodes("TVSWZ", shipping, "VSTEL"),
            warehouse=self.warehouse(row))

    def finance(self):
        costs = self.groups["CSKS"]
        profit_master = {(r["KOKRS"], r["PRCTR"]): r for r in self.groups["CEPC"]}
        controls = []
        for control in self.nodes("TKA02", self.groups["TKA02"], "KOKRS"):
            rows = [r for r in costs if r["KOKRS"] == control["code"]]
            # 從此公司成本中心上設定的 PRCTR 反查，不能把整個控制範圍的利潤中心視為該公司所有。
            master = next((r for r in self.groups["TKA01"] if r["KOKRS"] == control["code"]), None)
            concern = self.node("TKA01", master, "ERKRS")
            if concern:
                definition = next((r for r in self.groups["TKEB"] if r["ERKRS"] == concern["code"]), None)
                if definition:
                    concern.update(name=definition["ERKRS_BZ"], currency=self.node("TKEB", definition, "WAERS"),
                                   year=self.node("TKEB", definition, "PERIV"))
            cost_nodes = self.nodes("CSKS", rows, "KOSTL", "KTEXT")
            cost_master = {r["KOSTL"]: r for r in rows}
            for node in cost_nodes:
                node["description"] = cost_master[node["code"]].get("LTEXT", "")
            profit_nodes = self.nodes("CSKS", rows, "PRCTR")
            for node in profit_nodes:
                master = profit_master.get((control["code"], node["code"]), {})
                node.update(name=master.get("KTEXT", ""), description=master.get("LTEXT", ""),
                            missing=not master)
            controls.append(dict(node=control, concern=concern, costs=cost_nodes, profits=profit_nodes))
        charts = []
        for chart in self.nodes("T093C", self.groups["T093C"], "AFAPL"):
            rows = self.take("T093", "AFAPL", chart["code"])
            charts.append(dict(node=chart, areas=self.nodes("T093", rows, "AFABER", "AFBKTX")))
        return dict(controls=controls, charts=charts,
                    activeAreas=self.nodes("T093B", self.groups["T093B"], "AFABE"))

    def distribution(self, sale):
        sales = self.take("TVTA", "VKORG", sale) if sale else self.groups["TVTA"]
        areas = {(r["VKORG"], r["VTWEG"], r["SPART"]) for r in sales}
        offices = [r for r in self.view.rows("TVKBZ") if (r["VKORG"], r["VTWEG"], r["SPART"]) in areas]
        office_keys = {r["VKBUR"] for r in offices}
        teams = [r for r in self.view.rows("TVBVK") if r["VKBUR"] in office_keys]
        return dict(channels=self.nodes("TVTA", sales, "VTWEG"),
                    divisions=self.nodes("TVTA", sales, "SPART"),
                    offices=self.nodes("TVKBZ", offices, "VKBUR"),
                    teams=self.nodes("TVBVK", teams, "VKGRP"), count=len(sales))

    @staticmethod
    def comparison(args, options, rows):
        """依供貨範圍選擇兩座不同工廠，左右兩側均可獨立指定。"""
        by_id = {opt["pos"]: row for opt, row in zip(options, rows)}
        left = args.get("left", args.get("plant", -1))
        if left == -1:
            start = min(max(0, (args.get("plantPage", 1) - 1) * 2), max(len(options) - 1, 0))
            left = options[start]["pos"] if options else -1
        if left != -1 and left not in by_id:
            raise Failure("左側工廠不在目前範圍。")
        choices = [key for key in by_id if key != left]
        right = args.get("right", -1)
        if right == -1:
            right = next((key for key in choices if key > left), choices[0] if choices else -1)
        if right != -1 and right not in choices:
            raise Failure("請選擇目前範圍內的另一座工廠。")
        return left, right, [by_id[k] for k in (left, right) if k != -1]

    def build(self, args):
        mode = args.get("diagram", "network")
        if not isinstance(mode, str) or mode not in MODES:
            raise Failure("未知的藍圖檢視。")
        for key in ("sale", "plant", "plantPage", "left", "right"):
            if key in args and type(args[key]) is not int:
                raise Failure("請重新選擇組織範圍。")
        result = dict(mode=mode,
                      controls=self.nodes("TKA02", self.groups["TKA02"], "KOKRS"),
                      concerns=self.nodes("TKA01", self.groups["TKA01"], "ERKRS"),
                      companyRefs=self.links.cells("T001", self.company))
        if mode == "finance":
            result["finance"] = self.finance()
            return result
        if mode == "summary":
            return result

        direct = self.groups["T001W"]
        sales = self.groups["TVKO"]
        supply = defaultdict(set)
        for row in self.groups["TVKWZ"]:
            supply[row["VKORG"]].add(row["WERKS"])
        choices = [dict(**self.choice("TVKO", r, "VKORG", "VTEXT"), count=len(supply[r["VKORG"]]))
                   for r in sales]
        # 選用同碼銷售組織只是一個起始檢視。必須同時有 TVKO 公司指派及 TVKWZ 供貨紀錄。
        preferred = next((s["pos"] for s in choices if s["code"] == self.company["BUKRS"] and s["count"]), -1)
        sale_id = args.get("sale", preferred)
        sale = next((r for r in choices if r["pos"] == sale_id), None)
        if sale_id != -1 and not sale:
            raise Failure("此銷售組織不屬於目前選取的公司。")
        code = sale["code"] if sale else None
        if sale:
            plant_rows = [r for r in self.view.rows("T001W") if r["WERKS"] in supply[code]]
            result["saleNode"] = self.node("TVKO", self.view.rows("TVKO")[sale_id], "VKORG", "VTEXT")
        else:
            plant_rows = direct
        options = [self.choice("T001W", r, "WERKS", "NAME1") for r in plant_rows]
        plant_id = args.get("plant", -1)
        if mode == "compare":
            left, right, shown = self.comparison(args, options, plant_rows)
            result.update(sale=sale_id, saleChoices=choices, plantChoices=options,
                          owned=len(direct), left=left, right=right,
                          missing=len(supply[code]) - len(options) if sale else 0,
                          plants=[self.plant(r, code, compare=True) for r in shown])
            return result
        if plant_id != -1:
            plant_rows = [r for option, r in zip(options, plant_rows) if option["pos"] == plant_id]
            if not plant_rows:
                raise Failure("所選工廠不在這份供貨或公司範圍內。")
        pages = max(1, (len(plant_rows) + 1) // 2)
        current = min(max(1, args.get("plantPage", 1)), pages)
        shown = plant_rows[2 * (current - 1):2 * current]
        if mode == "sales":
            result["distribution"] = self.distribution(code)
        result.update(sale=sale_id, plant=plant_id, saleChoices=choices, plantChoices=options,
                      owned=len(direct), plantPage=current, pages=pages,
                      missing=len(supply[code]) - len(options) if sale else 0,
                      plants=[self.plant(r, code) for r in shown])
        return result
