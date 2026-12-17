"""只對本機快照執行搜尋、排序與組織關聯查詢。"""
from __future__ import annotations

from catalog import ALL_BY_TABLE as BY_TABLE, ALL_SPECS, MODULES, catalog_for
from connection import Failure
from blueprint_map import Diagram
from relations import Links
from storage import DiskRows
from stages import STAGE_OF, STAGES, estimates, for_system
from sap_profile import version_skip
from guide_data import TOPICS
from localization import words as vocabulary


def tokens(value):
    if not isinstance(value, str) or len(value) > 150:
        raise Failure("查詢字串最多 150 個字元。")
    return value.casefold().split()


def matches(words, text):
    return all(w in text for w in words)


def page(items, num, size):
    if type(num) is not int or type(size) is not int or size not in (10, 20, 50, 100):
        raise Failure("分頁參數錯誤。")
    num = min(max(1, num), max(1, (len(items) + size - 1) // size))
    return dict(page=num, total=len(items), rows=items[(num - 1) * size:num * size])


def multilingual_terms(*labels):
    lookup = vocabulary()
    return " ".join(phrase for label in labels for phrase in lookup.get(label.split(" · ")[0], ()))


def meta_text(spec):
    return " ".join([spec.table, spec.title, spec.module, MODULES[spec.module],
                     spec.text, *spec.fields, *spec.fields.values(),
                     multilingual_terms(spec.title, MODULES[spec.module], *spec.fields.values())]).casefold()


META = {spec.table: meta_text(spec) for spec in ALL_SPECS}
for _table in ("TKEB", "TKA01"):
    META[_table] += " 經營範圍 作業考量 co-pa operating concern"
for _source, _n, _kind, _title, _tables, _codes, _ in TOPICS:
    if _kind != "step":
        for _table in _tables:
            META[_table] += " " + " ".join([_title, *_codes, multilingual_terms(_title)]).casefold()

# 沿實際指派鍵串連，避免將工廠、公司或銷售組織代碼相同視為隸屬。
LINKS = (
    ("T001", "BUKRS", "TKA02", "BUKRS"),
    ("TKA02", "KOKRS", "TKA01", "KOKRS"),
    ("TKA01", "ERKRS", "TKEB", "ERKRS"),
    ("T001", "BUKRS", "CSKS", "BUKRS"),
    ("T001", "BUKRS", "T093C", "BUKRS"),
    ("T001", "BUKRS", "T093B", "BUKRS"),
    ("T001", "BUKRS", "T001K", "BUKRS"),
    ("T001K", "BWKEY", "T001W", "BWKEY"),
    ("T001W", "WERKS", "T001L", "WERKS"),
    ("T001W", "WERKS", "T024W", "WERKS"),
    ("T024W", "EKORG", "T024E", "EKORG"),
    ("T001W", "WERKS", "TVSWZ", "WERKS"),
    ("T001W", "WERKS", "T320", "WERKS"),
    ("T001W", "WERKS", "/SCWM/TMAPSTLOC", "PLANT"),
    ("T320", "LGNUM", "T300", "LGNUM"),
    ("/SCWM/TMAPSTLOC", "LGNUM", "/SCWM/T300", "LGNUM"),
    ("T001", "BUKRS", "TVKO", "BUKRS"),
    ("TVKO", "VKORG", "TVTA", "VKORG"),
    ("TVKO", "VKORG", "TVKWZ", "VKORG"),
)


class View:
    def __init__(self, snap):
        self.snap = snap
        self.links = Links(self)
        self.data = snap["data"] if snap else {}
        self.system = (snap or {}).get("system") or {}
        self.catalog = catalog_for(self.system)
        self.index = {}
        self.tables = []
        for spec in self.catalog:
            item = self.data.get(spec.table)
            rows = item["rows"] if item else []
            if not isinstance(rows, DiskRows):
                self.index[spec.table] = ["\n".join(r.values()).casefold() for r in rows]
            details = {k: item[k] for k in ("cut", "time", "error", "changes")} if item else {}
            # 僅依核心已確認的產品排除專屬來源，不為尚未執行的模組虛構擷取時間。
            excluded = version_skip(self.system, spec.table) if item and not item["time"] else ""
            if excluded:
                details["error"] = excluded
            self.tables.append({**spec.info(), **details, "count": len(rows) if item and item["time"] else None,
                                "stage": STAGE_OF[spec.table],
                                "skipped": bool(excluded or (item and item.get("skipped"))),
                                "omitted": item.get("omitted", []) if item else [],
                                "textIssue": item.get("text_issue", "") if item else "",
                                "pending": item.get("pending", []) if item else []})

    def overview(self):
        info = {k: v for k, v in self.snap.items() if k != "data"} if self.snap else None
        return dict(info=info, tables=self.tables, modules=MODULES, stages=estimates(self.snap))

    def rows(self, table):
        return self.data.get(table, {}).get("rows", [])

    def search(self, args):
        words = tokens(args.get("q", ""))
        stage, module = args.get("stage", ""), args.get("module", "")
        if not isinstance(stage, str) or (stage and stage not in STAGES):
            raise Failure("請選擇有效的擷取組別。")
        if not isinstance(module, str) or (module and module not in MODULES):
            raise Failure("請選擇有效的 SAP 模組。")

        # 先縮小設定表範圍，避免搜尋小表時連帶掃描大型明細的 SQLite 資料。
        hits = {}
        for spec in (for_system(stage, self.system) if stage else self.catalog):
            if module and spec.module != module:
                continue
            table = spec.table
            text = META[table]
            remain = [w for w in words if w not in text]
            if not remain:
                hits[table] = {"count": None, "filter": ""}
            elif table not in self.index:
                n, exact = self.rows(table).search(remain)
                if n:
                    hits[table] = {"count": n, "filter": " ".join(remain), "exact": len(words)==1 and exact}
            else:
                n = sum(1 for row in self.index[table] if matches(remain, row))
                if n:
                    exact = len(words) == 1 and any(
                        any(r[k].casefold() == words[0] for k in BY_TABLE[table].keys)
                        for r in self.rows(table))
                    hits[table] = {"count": n, "filter": " ".join(remain), "exact": exact}
        # 在總覽直接開啟符合整個代碼的組織圖，名稱命中不提供這個捷徑。
        if len(words) == 1:
            for table, field in (("T001", "BUKRS"), ("T001W", "WERKS"), ("TVKO", "VKORG")):
                if table not in hits:
                    continue
                for pos, row in enumerate(self.rows(table)):
                    if row[field].casefold() == words[0]:
                        loc = self.links.locate(table, field, pos)
                        if loc:
                            hits[table].update(locate=loc, code=row[field])
                        break
        return hits

    def related(self, company):
        companies = [r for r in self.rows("T001") if r["BUKRS"] == company]
        if not companies:
            raise Failure("公司代碼不在這份快照中。")
        groups = {"T001": companies}
        for src, src_key, dest, dest_key in LINKS:
            codes = {r[src_key] for r in groups[src] if r[src_key]}
            groups[dest] = [r for r in self.rows(dest) if r[dest_key] in codes]
        # 只列公司有效成本中心實際指派的利潤中心，避開其他控制範圍的同碼主檔。
        assignments = {(r["KOKRS"], r["PRCTR"]) for r in groups["CSKS"] if r["KOKRS"] and r["PRCTR"]}
        groups["CEPC"] = [r for r in self.rows("CEPC")
                          if (r["KOKRS"], r["PRCTR"]) in assignments] if assignments else []
        return groups

    def resume_org(self, bookmark):
        """更新會改變列位置。按完整代碼重新定位，並確認銷售、工廠指派仍在。"""
        if not isinstance(bookmark, dict) or any(not isinstance(v, str) for v in bookmark.values()):
            return None
        company = bookmark.get("company")
        companies = self.links.positions("T001", "BUKRS", company)
        if len(companies) != 1:
            return {"missing": True}
        slot = companies[0]
        state = dict(slot=slot, page=slot // 20 + 1, company=company, q="")
        if "sale" not in bookmark:
            return state
        sale = bookmark["sale"]
        sale_id = -1
        if sale:
            choices = self.links.positions("TVKO", "VKORG", sale)
            if len(choices) != 1 or self.rows("TVKO")[choices[0]]["BUKRS"] != company:
                return dict(state, changed=True)
            sale_id = choices[0]
        diagram = Diagram(self, self.rows("T001")[slot], self.related(company))
        options = diagram.build({"sale": sale_id})["plantChoices"]
        plants = {p["code"]: p["pos"] for p in options}
        state["sale"] = sale_id
        for field in ("plant", "left", "right"):
            code = bookmark.get(field)
            if code and code in plants:
                state[field] = plants[code]
            elif code:
                state["changed"] = True
        if state.get("changed"):
            state.pop("left", None)
            state.pop("right", None)
        if bookmark.get("first") in plants:
            state["plantPage"] = list(plants).index(bookmark["first"]) // 2 + 1
        return state

    def organization(self, args):
        words = tokens(args.get("q", ""))
        # 先排完整公司代碼，再排前綴、代碼片段與公司名稱。其他欄位不參與公司搜尋。
        term = " ".join(words)
        def rank(row):
            code = row["BUKRS"].casefold()
            return (0 if code == term else 1 if code.startswith(term) else 2 if term in code else 3)
        choices = [r for r in self.rows("T001")
                   if matches(words, (r["BUKRS"] + "\n" + r["BUTXT"]).casefold())]
        if term:
            choices.sort(key=rank)
        if args.get("slot") is not None and not term and not args.get("company"):
            slot = args["slot"]
            if type(slot) is not int or not 0 <= slot < len(choices):
                raise Failure("所選公司已不在快照內。")
            args = {**args, "company": choices[slot]["BUKRS"], "page": slot // 20 + 1}
        result = page(choices, args.get("page", 1), 20)
        options = result["rows"]
        selected = next((r for r in options if r["BUKRS"] == args.get("company")),
                        options[0] if options else None)
        groups = self.related(selected["BUKRS"]) if selected else {}
        items = {t: {"count": len(rows), "sample": rows[:4],
                     "refs": [self.links.cells(t, r) for r in rows[:4]]} for t, rows in groups.items()}
        slot = self.rows("T001").index(selected) if selected else None
        graph = Diagram(self, selected, groups).build(args) if selected else None
        return {**result, "selected": selected, "slot": slot, "items": items, "graph": graph,
                "matches": [rank(r) if term else -1 for r in options]}

    def details(self, args):
        t = args.get("table")
        if not isinstance(t, str) or t not in BY_TABLE or BY_TABLE[t] not in self.catalog:
            raise Failure("找不到這張設定表。")
        rows = self.rows(t)
        company, exact = args.get("company"), None
        if args.get("companySlot") is not None:
            slot = args["companySlot"]
            if type(slot) is not int or not 0 <= slot < len(self.rows("T001")):
                raise Failure("公司連結已失效。")
            company = self.rows("T001")[slot]["BUKRS"]
        if args.get("field") is not None:
            field, pos = args["field"], args.get("pos")
            if not isinstance(field, str) or company:
                raise Failure("無效的代碼連結。")
            rows, exact = self.links.exact(t, field, pos)
            exact["locate"] = self.links.locate(t, field, pos)
        if company:
            rows = self.related(company).get(t, [])
        words = tokens(args.get("q", ""))
        if isinstance(rows, DiskRows):
            number, size = args.get("page", 1), args.get("size", 20)
            page([], number, size)
            sort = args.get("sort")
            if sort and (not isinstance(sort, str) or sort not in BY_TABLE[t].fields):
                raise Failure("不支援的排序欄位。")
            result = rows.page(words, sort, bool(args.get("desc")), number, size)
            if result is not None:
                return {**result, "exact": exact, "company": company,
                        "refs": [self.links.cells(t, row) for row in result["rows"]]}
        if words:
            if company or exact or isinstance(rows, DiskRows):
                rows = [r for r in rows if matches(words, "\n".join(r.values()).casefold())]
            else:
                rows = [r for r, idx in zip(rows, self.index[t]) if matches(words, idx)]
        sort = args.get("sort")
        if sort:
            if not isinstance(sort, str) or sort not in BY_TABLE[t].fields:
                raise Failure("不支援的排序欄位。")
            rows = sorted(rows, key=lambda r: r[sort].casefold(), reverse=bool(args.get("desc")))
        elif len(words) == 1:
            # 從總覽或本表搜尋時，名稱包含代碼的資料不能擠掉完全命中的識別鍵。
            keys = BY_TABLE[t].keys
            rows.sort(key=lambda row: not any(row[k].casefold() == words[0] for k in keys))
        result = page(rows, args.get("page", 1), args.get("size", 20))
        return {**result, "exact": exact, "company": company,
                "refs": [self.links.cells(t, row) for row in result["rows"]]}
