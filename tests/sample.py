"""隔離的合成資料及手動瀏覽測試。這個測試服務不讀取正式 ADT.ini 或 SAP。"""
from pathlib import Path
import sys
import time
import uuid
import shutil
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from blueprint_query import Application, Portal
from snapshot import refresh
from connection import settings

EXAMPLE = """[SAP]
base_url = https://example.invalid
client = 000
user = SAMPLE
password = EXAMPLE_ONLY
language = ZF

[Query]
max_rows = 100
deidentify = false
key_date = 2026-12-15
"""


@contextmanager
def fixture():
    root = ROOT / ".work" / uuid.uuid4().hex
    root.mkdir(parents=True)
    try:
        (root / "ADT.ini").write_text(EXAMPLE, encoding="utf-8")
        yield root
    finally:
        actual = root.resolve()
        if (actual != root or actual.parent != ROOT / ".work" or
                len(actual.name) != 32 or uuid.UUID(actual.name).hex != actual.name):
            raise RuntimeError("僅可清理本次測試產生的暫存目錄。")
        # 深層解壓時快照檔名可能超過 MAX_PATH。測試與應用程式一樣支援長路徑。
        target = str(actual)
        if sys.platform == "win32" and not target.startswith("\\\\?\\"):
            target = ("\\\\?\\UNC\\" + target[2:] if target.startswith("\\\\") else "\\\\?\\" + target)
        shutil.rmtree(target)


class Example:
    def __init__(self, cfg):
        self.cfg = cfg

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def read(self, spec):
        count = {"T001": 26, "TKA01": 8, "T001W": 68, "TVKO": 19, "T001L": 100,
                 "T024E": 12, "TVTA": 87, "TKA02": 26, "T001K": 68, "T000": 1}
        rows = []
        for i in range(count.get(spec.table, 15)):
            record = {k: str(1000 + i) for k in spec.fields}
            values = {"BUKRS": str(1000 + i % 26), "MANDT": "000",
                      "BUTXT": ["範例製造", "範例物流", "範例貿易"][i % 3] + f" {i+1:02}",
                      "WAERS": "TWD", "KTOPL": "DEMO", "LAND1": "TW", "PERIV": "K4",
                      "BWKEY": f"B{i:03}", "WERKS": f"P{i%68:03}", "NAME1": f"示範工廠 {i}",
                      "LGOBE": f"示範倉庫 {i}", "VKORG": f"V{i%19:03}", "KOKRS": f"K{i%8:03}"}
            if spec.table == "T001W":
                values["VKORG"] = "DEMO"
            for key in ("WAERS", "PERIV", "KTOPL", "LAND1"):
                if key in spec.keys:
                    del values[key]
            record.update({k: v for k, v in values.items() if k in record})
            rows.append(record)
        return rows, spec.table == "T001L"


class DiagramExample(Example):
    """刻意使代碼的完整命中排在多筆名稱命中後，另有跨工廠的同碼儲位。"""
    def read(self, spec):
        rows, _ = super().read(spec)
        if spec.table == "T001":
            for row in rows:
                row["BUTXT"] += " H100"
        extra = {
            "T001": [dict(BUKRS="H100", BUTXT="示範製造公司", KTOPL="YCOA", WAERS="CNY", PERIV="K4")],
            "T004": [dict(KTOPL="YCOA", KTPLT="示範科目表")],
            "TCURC": [dict(WAERS="CNY")], "T009": [dict(PERIV="K4")],
            "TKA02": [dict(BUKRS="H100", KOKRS="A000")],
            "TKA01": [dict(KOKRS="A000", KTOPL="YCOA", ERKRS="OP01")],
            "TKEB": [dict(ERKRS="OP01", ERKRS_BZ="示範營運考量", WAERS="CNY", PERIV="K4")],
            "T001K": [dict(BUKRS="H100", BWKEY="B101"), dict(BUKRS="H100", BWKEY="B102")],
            "T001W": [dict(WERKS="H101", BWKEY="B101", NAME1="示範製造廠", EKORG="H101"),
                      dict(WERKS="H102", BWKEY="B102", NAME1="示範貿易廠", EKORG="H102")],
            "T024E": [dict(EKORG=x,BUKRS="H100") for x in ("H100","H101","H102")],
            "T024W": [dict(EKORG=x, WERKS=p) for p in ("H101","H102") for x in ("H100",p)],
            "TVKO": [dict(VKORG="H100",BUKRS="H100",VTEXT="示範銷售組織"),
                     dict(VKORG="D000",BUKRS="H100",VTEXT="其他銷售組織")],
            "TVKWZ": [dict(VKORG="H100",VTWEG="10",WERKS=p) for p in ("H101","H102")],
            "TVTA": [dict(VKORG="H100",VTWEG="10",SPART="01")],
            "TVTW": [dict(VTWEG="10")], "TSPA": [dict(SPART="01")],
            "TVKBZ": [dict(VKORG="H100",VTWEG="10",SPART="01",VKBUR="D001")],
            "TVBVK": [dict(VKBUR="D001",VKGRP="A01")],
            "T001L": [dict(WERKS="H101", LGORT="101"+s) for s in "ABCDEFQRSTW"]
                     +[dict(WERKS="H102",LGORT=x) for x in ("101A","102A","102W")],
            "T320": [dict(WERKS="H101",LGORT="101A",LGNUM="H10"),
                     dict(WERKS="H102",LGORT="101A",LGNUM="H20"),
                     dict(WERKS="H102",LGORT="102W",LGNUM="H10")],
            "T300": [dict(LGNUM="H10"),dict(LGNUM="H20")],
            "/SCWM/TMAPSTLOC": [dict(PLANT="H101",STGE_LOC="101A",LGNUM="H100")],
            "/SCWM/T300": [dict(LGNUM="H100")],
            "T093C": [dict(BUKRS="H100",AFAPL="D001")],
            "T093": [dict(AFAPL="D001",AFABER="01")],
            "T093B": [dict(BUKRS="H100",AFABE="01")],
            "CSKS": [dict(BUKRS="H100",KOSTL="C0001",KOKRS="A000",PRCTR="P0001",
                          KTEXT="製造一課",LTEXT="組裝線人力及間接成本")],
            "CSLA": [dict(KOKRS="A000",LSTAR="LAB01",KTEXT="組裝工時",LTEXT="人工組裝作業",
                          LEINH="H",MSEHL="小時",LATYP="1",DDTEXT="手動輸入、手動分攤",
                          DATAB="20200101",DATBI="99991231")],
            "CEPC": [dict(PRCTR="P0001",KOKRS="A000",KTEXT="製造事業部",LTEXT="生產與銷售損益"),
                     dict(PRCTR="P0001",KOKRS="B000",KTEXT="另一控制範圍",LTEXT="異區同碼"),
                     dict(PRCTR="P0002",KOKRS="A000",KTEXT="未指派部門",LTEXT="未指派")],
        }
        if spec.table == "T001L":
            rows = rows[:60]
        rows.extend({k:record.get(k,"") for k in spec.fields} for record in extra.get(spec.table,[]))
        return rows, False


def demo_refresh(cfg, progress, local, *, stage="core"):
    def step(n, label):
        progress(n, label)
        time.sleep(.06)
    step.record = progress.record
    return refresh(cfg, step, local, DiagramExample, stage=stage)


if __name__ == "__main__":
    with fixture() as root:
        local = root / "local"
        refresh(settings(root), local=local, factory=DiagramExample)
        app = Application(root, local, demo_refresh)
        app.init()
        with Portal(18876, app) as server:
            print(f"TEST http://{server.address}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
