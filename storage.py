"""大量設定按表寫入本機 SQLite。小表與組織圖維持原本的記憶體檢視。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from urllib.parse import quote

from catalog import ALL_BY_TABLE as BY_TABLE, CORE_TABLES
from connection import Failure, TableFailure, local_path


def dbpath(folder, revision):
    if not isinstance(revision, str) or not re.fullmatch("[a-f0-9]{16}", revision):
        raise ValueError
    return local_path(folder / "tables" / (revision + ".sqlite3"))


def dbname(spec):
    # SQLite 名稱僅依後端白名單產生，欄位按投影順序給予 c0、c1 等內部名稱。
    return "s" + hashlib.sha256(spec.table.encode()).hexdigest()[:24]


def sqlite_uri(path):
    # Path.as_uri() 會誤把 Windows 延伸前綴的問號當作主機。整段編碼後交由 SQLite 解碼。
    path = local_path(path)
    if str(path).startswith("\\\\?\\"):
        return "file:" + quote(str(path), safe="")
    return path.resolve().as_uri()


def readonly(path):
    return sqlite_uri(path) + "?mode=ro&immutable=1"


def connect(path):
    try:
        db = sqlite3.connect(readonly(path), uri=True)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        return db
    except sqlite3.Error:
        raise Failure("無法開啟本機資料庫，請確認 local 資料夾完整。") from None


def spelling(spec, *, legacy_master=False):
    fields = spec.source_fields if legacy_master else list(spec.fields)
    return json.dumps(fields, separators=(",", ":"))


class DiskRows:
    """以穩定的零起始位置提供查詢連結。臨時遮蔽檢視只在傳回時轉換，不另寫檔。"""
    def __init__(self, spec, path, count, transform=None, reverse=None, *, legacy_master=False):
        self.spec = spec
        self.path = path
        self.count = count
        self.transform = transform
        self.reverse = reverse
        self.name = dbname(spec)
        self.legacy_master = legacy_master
        fields = spec.source_fields if legacy_master else spec.fields
        self.cols = {field: "c" + str(i) for i, field in enumerate(fields)}
        if legacy_master:
            # 舊版實體欄位順序不變，未擷取的文字欄位在查詢結果中補空字串。
            self.cols = {field: self.cols.get(field, "''") for field in spec.fields}
        self.select = ", ".join(self.cols.values())

    def masked(self, transform, reverse):
        return DiskRows(self.spec, self.path, self.count, transform, reverse, legacy_master=self.legacy_master)

    def __len__(self):
        return self.count

    def _decode(self, data):
        rows = [dict(zip(self.cols, values)) for values in data]
        return self.transform(rows) if self.transform else rows

    def __iter__(self):
        with closing(connect(self.path)) as db:
            cursor = db.execute(f"SELECT {self.select} FROM {self.name} ORDER BY rowid")
            while batch := cursor.fetchmany(1500):
                yield from self._decode(batch)

    def __getitem__(self, index):
        if isinstance(index, slice):
            start, stop, step = index.indices(len(self))
            if step != 1:
                return self.pick(range(start, stop, step))
        else:
            start = index + len(self) if index < 0 else index
            if not 0 <= start < len(self):
                raise IndexError
            stop = start + 1
        with closing(connect(self.path)) as db:
            data = db.execute(f"SELECT {self.select} FROM {self.name} WHERE rowid > ? AND rowid <= ? "
                              "ORDER BY rowid", (start, stop))
            result = self._decode(data)
        return result if isinstance(index, slice) else result[0]

    def pick(self, positions):
        result = []
        with closing(connect(self.path)) as db:
            for i in range(0, len(positions), 500):
                group = positions[i:i + 500]
                sql = f"SELECT rowid,{self.select} FROM {self.name} WHERE rowid IN ({','.join('?' * len(group))})"
                found = {r[0]-1: r[1:] for r in db.execute(sql, [p+1 for p in group])}
                result.extend(self._decode(found[p] for p in group))
        return result

    def first_matches(self, field, values):
        """供手冊的有限技術名稱集合批次比對，只回傳每個名稱的首筆位置。"""
        if self.transform or not values:
            return {}
        col = self.cols[field]
        with closing(connect(self.path)) as db:
            sql = (f"SELECT {col}, min(rowid)-1 FROM {self.name} "
                   f"WHERE {col} IN ({','.join('?' * len(values))}) GROUP BY {col}")
            return dict(db.execute(sql, list(values)))

    def positions(self, field, value):
        if self.transform:
            raw = self.reverse(field, value)
            if raw is None:
                # 查詢的別名可能來自另一表，僅走訪本欄位，絕不將原值帶到回應。
                with closing(connect(self.path)) as db:
                    candidates = db.execute(f"SELECT DISTINCT {self.cols[field]} FROM {self.name}")
                    raw = next((v for v, in candidates
                                if self.transform([{field: v}])[0][field] == value), None)
                if raw is None:
                    return []
            value = raw
        with closing(connect(self.path)) as db:
            return [n-1 for n, in db.execute(
                f"SELECT rowid FROM {self.name} WHERE {self.cols[field]} = ? ORDER BY rowid", (value,))]

    def search(self, words):
        if self.transform:
            if not all(re.fullmatch(r"[a-f0-9x./-]+", w) for w in words):
                return 0, False
            n, exact = 0, False
            keys = self.spec.keys
            for row in self:
                text = "\n".join(row.values()).casefold()
                if all(w in text for w in words):
                    n += 1
                    if len(words) == 1 and any(row[k].casefold() == words[0] for k in keys):
                        exact = True
            return n, exact
        where = " AND ".join("instr(words, ?) > 0" for _ in words)
        with closing(connect(self.path)) as db:
            n = db.execute(f"SELECT count(*) FROM {self.name} WHERE {where}", words).fetchone()[0]
            if n and len(words) == 1:
                test = " OR ".join("fold(" + self.cols[k] + ") = ?" for k in self.spec.keys)
                db.create_function("fold", 1, str.casefold)
                check = f"SELECT 1 FROM {self.name} WHERE {where} AND ({test}) LIMIT 1"
                return n, bool(db.execute(check, words + words * len(self.spec.keys)).fetchone())
        return n, False

    def page(self, words, sort, desc, number, size):
        """在資料庫完成搜尋及排序，只載入目前頁面。"""
        if not words and not sort:
            number = min(max(number, 1), max(1, (len(self) + size - 1) // size))
            return dict(page=number, total=len(self), rows=self[(number-1)*size:number*size])
        if self.transform:
            return None
        where = " WHERE " + " AND ".join("instr(words, ?) > 0" for _ in words) if words else ""
        params = list(words)
        order = "rowid"
        if sort:
            order = f"fold({self.cols[sort]}) " + ("DESC" if desc else "ASC") + ", rowid"
        elif len(words) == 1:
            test = " OR ".join("fold(" + self.cols[k] + ") = ?" for k in self.spec.keys)
            order = f"({test}) DESC, rowid"
            params.extend(words * len(self.spec.keys))
        with closing(connect(self.path)) as db:
            db.create_function("fold", 1, str.casefold)
            total = db.execute(f"SELECT count(*) FROM {self.name}{where}", words).fetchone()[0]
            number = min(max(number, 1), max(1, (total + size - 1) // size))
            sql = f"SELECT {self.select} FROM {self.name}{where} ORDER BY {order} LIMIT ? OFFSET ?"
            rows = self._decode(db.execute(sql, params + [size, (number-1)*size]))
        return dict(page=number, total=total, rows=rows)


def restore(folder, snap):
    """僅開啟屬於該次快照、欄位及筆數均相符的資料庫。"""
    groups = {}
    for table, part in snap["data"].items():
        if isinstance(part["rows"], dict):
            revision = part["rows"].get("revision", snap["id"])
            groups.setdefault(revision, []).append(table)
    for revision, stored in groups.items():
        path = dbpath(folder, revision)
        with closing(connect(path)) as db:
            inventory = {t: (n, fields, rev) for t, n, fields, rev in db.execute(
                "SELECT name, size, fields, revision FROM inventory")}
            for t in stored:
                item, spec = snap["data"][t], BY_TABLE[t]
                n = item["rows"].get("sqlite")
                if type(n) is not int or n <= 0:
                    raise ValueError
                legacy_master = bool(spec.auxiliary_fields) and inventory.get(t) == (
                    n, spelling(spec, legacy_master=True), revision)
                if legacy_master:
                    item["pending"] = list(spec.auxiliary_fields)
                elif inventory.get(t) != (n, spelling(spec), revision):
                    raise ValueError
                bounds = db.execute(f"SELECT min(rowid), max(rowid), count(*) FROM {dbname(spec)}").fetchone()
                if bounds != (1, n, n):
                    raise ValueError
                item["rows"] = DiskRows(spec, path, n, legacy_master=legacy_master)


def references(snap):
    if not snap:
        return set()
    return {part["rows"].path.stem for part in snap["data"].values() if isinstance(part["rows"], DiskRows)}


class Writer:
    """當次寫入與上次成功快照分離，latest.json 最後才原子替換。"""
    def __init__(self, folder, revision):
        self.path = dbpath(folder, revision)
        self.revision = revision
        self.db = None
        self.prior = {}
        self.created = False
        self.published = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.finish()
        if not self.published and self.created:
            self.path.unlink(missing_ok=True)

    def finish(self):
        if self.db:
            self.db.close()
            self.db = None

    def store(self, spec, part, before, same_day, compare):
        rows = part["rows"]
        if len(rows) < 1500 or (spec.table in CORE_TABLES and len(rows) < 100000):
            part["changes"] = compare(spec, part, before, same_day)
            return
        if self.db is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("xb"):
                self.created = True
            self.db = sqlite3.connect(sqlite_uri(self.path), uri=True)
            self.db.execute("PRAGMA trusted_schema=OFF")
            self.db.execute("PRAGMA cache_size=-32768")
            self.db.execute("CREATE TABLE inventory(name TEXT PRIMARY KEY, size INTEGER, fields TEXT, revision TEXT)")
        db = self.db
        source = DiskRows(spec, self.path, len(rows))
        name, columns = source.name, source.cols
        keys = [columns[k] for k in spec.keys]
        defs = ", ".join(c + " TEXT NOT NULL" for c in columns.values())
        marks = ",".join("?" * (len(columns) + 1))
        def records():
            for row in rows:
                values = tuple(row[k] for k in columns)
                yield (*values, "\n".join(values).casefold())

        with db:
            db.execute(f"CREATE TABLE {name}({defs}, words TEXT NOT NULL)")
            db.executemany(f"INSERT INTO {name} VALUES ({marks})", records())
            try:
                db.execute(f"CREATE UNIQUE INDEX {name}_keys ON {name} ({','.join(keys)})")
            except sqlite3.IntegrityError:
                raise TableFailure("快照識別鍵重複，無法核對資料。") from None
            from relations import COLUMNS
            for field, col in columns.items():
                if (spec.table, field) in COLUMNS and col != keys[0]:
                    db.execute(f"CREATE INDEX {name}_{col} ON {name} ({col})")
            db.execute("INSERT INTO inventory VALUES (?, ?, ?, ?)",
                       (spec.table, len(rows), spelling(spec), self.revision))
        part["changes"] = None
        if before and not (part["cut"] or part.get("pending") or before["cut"] or before["error"]
                           or before.get("pending") or (spec.dated and not same_day)):
            old = before["rows"]
            if isinstance(old, DiskRows):
                if old.path not in self.prior:
                    alias = "prior" + str(len(self.prior))
                    db.execute(f"ATTACH DATABASE ? AS {alias}", (readonly(old.path),))
                    self.prior[old.path] = alias
                alias = self.prior[old.path]
                join = " AND ".join(f"a.{k}=b.{k}" for k in keys)
                change = " OR ".join(f"a.{f}<>b.{f}" for f in columns.values() if f not in keys) or "0"
                keep, edits = db.execute(f"SELECT count(*), sum({change}) FROM main.{name} a "
                                         f"INNER JOIN {alias}.{name} b ON {join}").fetchone()
                part["changes"] = [len(rows)-keep, edits or 0, len(old)-keep]
            else:
                part["changes"] = compare(spec, part, before, same_day)
        part["rows"] = source
