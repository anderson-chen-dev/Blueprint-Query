"""三組擷取範圍。預估僅使用離線參考量或這台電腦上次完成的同組紀錄。"""
from __future__ import annotations

from datetime import datetime

from catalog import ALL_SPECS, CORE_TABLES, ECC_LEDGERS, SPECS
from sap_profile import version_skip

# 基準值為初次實測的概略量級。預估與各表實際筆數上限無關。
PROFILES = {
    "core": ("核心設定", "公司、工廠、營運考量、倉儲與組織關聯", 133000, 45, 90),
    "modules": ("模組參數", "FI、CO、MM、SD、PP、AA 的日常設定", 490000, 240, 480),
    "custom": ("客製與增強", "交易碼、程式、Include、CMOD、BAdI 與增強", 552000, 120, 240),
}


def group(spec):
    if spec.table in CORE_TABLES:
        return "core"
    if spec.module == "AB":
        return "custom"
    return "modules"


STAGES = {key: tuple(s for s in SPECS if group(s) == key) for key in PROFILES}
STAGE_OF = {s.table: group(s) for s in ALL_SPECS}


def for_system(stage, system):
    if stage == "modules" and (system or {}).get("family") == "ecc":
        return STAGES[stage] + ECC_LEDGERS
    return STAGES[stage]


def duration(start, end):
    try:
        return max(1, round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()))
    except (TypeError, ValueError):
        return None


def estimates(snap):
    result = []
    data = snap["data"] if snap else {}
    system = (snap or {}).get("system") or {}
    for key, (title, description, approx, low, high) in PROFILES.items():
        specs = for_system(key, system)
        excluded = sum(bool(version_skip(system, spec.table)) for spec in specs)
        parts = [data[s.table] for s in specs if s.table in data and data[s.table].get("time")]
        valid = [p for p in parts if not p["error"] and not p.get("skipped")]
        skipped = sum(bool(p.get("skipped")) for p in parts)
        adapted = sum(bool(p.get("omitted")) for p in valid)
        count = sum(len(p["rows"]) for p in valid)
        complete = bool(valid) and len(valid) + skipped == len(specs) and not any(
            p["cut"] or p.get("pending") for p in valid)
        time = max((p["time"] for p in parts), default="")
        record = (snap or {}).get("stages", {}).get(key, {})
        seconds = record.get("seconds") if complete else None
        if seconds:
            low, high = max(1, round(seconds * .8)), max(2, round(seconds * 1.3))
        result.append(dict(key=key, title=title, description=description, tables=len(specs),
                           ready=len(valid), complete=complete, time=time, count=count,
                           rows=count if complete else approx, low=low, high=high, measured=seconds,
                           date=record.get("day", ""), errors=len(parts)-len(valid)-skipped,
                           excluded=excluded, skipped=skipped, adapted=adapted, dictionary=record.get("dictionary", ""),
                           partial=sum(bool(p["cut"]) for p in parts)))
    return result
