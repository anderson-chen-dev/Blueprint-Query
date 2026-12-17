"""介面譯文只用於本機程式文案與搜尋。SAP 資料與原始碼不經字串轉換。"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

UI_LANGUAGES = ("zh-Hant", "en", "ja", "zh-Hans")
UI_NAMES = ("繁體中文", "English", "日本語", "简体中文")
SAP_LANGUAGES = ("ZF", "EN", "JA", "ZH")
SAP_LABELS = tuple(f"{name} ({code})" for name, code in zip(UI_NAMES, SAP_LANGUAGES))
DEFAULT_UI = UI_LANGUAGES[0]


@lru_cache(maxsize=1)
def words():
    # 僅剖析隨程式發佈的 JSON 字典，絕不執行 JavaScript。
    data = (Path(__file__).resolve().parent / "web" / "words.js").read_text(encoding="utf-8")
    return json.loads(data.strip().removeprefix("window.BQWords=").removesuffix(";"))


def translate(text, ui):
    if not text or ui == DEFAULT_UI or ui not in UI_LANGUAGES:
        return text
    items = words().get(text)
    if items:
        return items[UI_LANGUAGES.index(ui) - 1]
    if text.startswith("請填寫") and text.endswith("。"):
        fields = [translate(s, ui) for s in text[3:-1].split("、")]
        return translate("請填寫{0}。", ui).format((", " if ui == "en" else "、").join(fields))
    suffix = " 不可包含換行或控制字元。"
    if text.endswith(suffix):
        return translate("{0}" + suffix, ui).format(translate(text[:-len(suffix)], ui))
    # 僅處理設定視窗的憑證驗證代碼。網址、密碼、伺服器回應均不傳給譯文函式。
    if "憑證" in text and (number := re.search(r"(?<=代碼 )[0-9]+|(?<=錯誤 )[0-9]+", text)):
        tpl = text[:number.start()] + "{0}" + text[number.end():]
        if tpl in words():
            return translate(tpl, ui).format(number.group())
    return text


def preferred_ui(local):
    try:
        ui = (local / "ui-language.txt").read_text(encoding="ascii").strip()
        if ui in UI_LANGUAGES:
            return ui
    except (OSError, UnicodeError):
        pass
    return DEFAULT_UI
