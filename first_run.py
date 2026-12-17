"""首次在 Windows 啟動時於本機設定 ADT。密碼不經過網址、參數或網頁。"""
from __future__ import annotations

import sys
from pathlib import Path
if __name__ == "__main__":
    # 可攜版及編輯視窗均使用 Python 隔離模式，只加入本程式所在目錄。
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import configparser
import config_store
import getpass
import os
import re
import socket

from localization import (DEFAULT_UI, UI_LANGUAGES, UI_NAMES, SAP_LANGUAGES, SAP_LABELS,
                          preferred_ui, translate)

from connection import Failure, digest, settings, local_path
from snapshot import source_path, write_atomic

FIELDS = (("base_url", "SAP HTTPS 網址"), ("client", "用戶端 Client"),
          ("user", "SAP 帳號"), ("password", "SAP 密碼"), ("language", "登入語言"))
OPTIONAL = (("expired_cert_sha256", "過期或自簽憑證 SHA-256"), ("ca_file", "CA 檔案"))
OPTIONS = (("timeout", "逾時秒數（1–180）"), ("max_rows", "每表上限（0 表示不限制）"),
           ("key_date", "基準日（YYYY-MM-DD，空白為今天）"))
DEFAULTS = {"language": "ZF", "deidentify": "false"}

# 首次連線時提供 SAP GUI 查找位置。範例不帶入表單，也不探測或啟用 SAP 服務。
GUIDE_TITLE = "SAP 連線操作圖"
GUIDE_MISSING = "操作圖無法載入，請依文字步驟核對。"
PORT_START = "在 SAP GUI 輸入 SMICM，從 Goto 選單開啟 Services。"
PORT_TITLE = "查詢 HTTPS 連接埠"
PORT_MENU = "Goto → Services（Shift+F1）"
PORT_STEP = "在 Active Services 找到 HTTPS，查看該列的 Service Name/Port。"
PORT_SAMPLE = "44300（範例）"
PORT_NOTE = "請填實際連接埠。若透過代理伺服器連線，請向 SAP Basis 確認對外網址。"
PORT_EXAMPLE = "網址範例  https://sap.example.com:44300"
PORT_BRIEF = "Goto → Services（Shift+F1），查看 HTTPS 的 Service Name/Port。"
ADT_TITLE = "確認 ADT 是否啟用"
ADT_STEP = "在「虛擬主機」輸入 DEFAULT_HOST，按 F8 展開服務樹。"
ADT_PATH = "default_host → sap → bc → adt"
ADT_NOTE = "確認 /sap/bc/adt 及上層節點已啟用。若未啟用或無權查看，請洽 SAP Basis。"
ADT_BRIEF = "DEFAULT_HOST → F8，確認 /sap/bc/adt 及上層已啟用。若有疑問請洽 SAP Basis。"
GUIDE_VIEW = "查看操作圖"
GUIDE_ZOOM = "點圖放大"
GUIDE_LABELS = (GUIDE_TITLE, GUIDE_MISSING, PORT_START, PORT_TITLE, PORT_MENU, PORT_STEP, PORT_SAMPLE, PORT_NOTE,
                PORT_EXAMPLE, PORT_BRIEF, ADT_TITLE, ADT_STEP, ADT_NOTE, ADT_BRIEF, GUIDE_VIEW, GUIDE_ZOOM)
GUIDE_IMAGES = ("docs/assets/smicm-services.png", "docs/assets/smicm-https.png", "docs/assets/sicf-adt.png")


def marker(root, local, cfg, name):
    # 只在本機區分安裝位置、電腦與查詢範圍。檔案中不存放電腦名稱或帳號。
    here = os.path.normcase(str(root.resolve()))
    identity = "\0".join([socket.gethostname(), here, cfg.scope, str(cfg.mask)])
    return local_path(local / "startup" / digest(identity) / name)


def defaults(root):
    path = root / "ADT.ini"
    if not path.exists():
        path = root / "ADT.example.ini"
    try:
        content = config_store.read_text(path).replace("\r\n", "\n")
        ini = configparser.ConfigParser(interpolation=None)
        ini.read_string(content)
        sap, query = ini["SAP"], ini["Query"]
        values = {k: sap.get(k, DEFAULTS.get(k, "")) for k, _ in FIELDS + OPTIONAL}
        values["deidentify"] = str(query.getboolean("deidentify", False)).lower()
        # 空白範本用新預設，既有網址未指定模式時沿用舊版驗證。
        values["verify_tls"] = str(sap.getboolean("verify_tls", fallback=bool(values["base_url"]))).lower()
        values.update(timeout=sap.get("timeout", "45"), max_rows=query.get("max_rows", "0"),
                      key_date=query.get("key_date", ""))
        return content, values
    except config_store.ConfigError as exc:
        raise Failure(str(exc)) from None
    except (OSError, configparser.Error, ValueError, KeyError):
        raise Failure("無法讀取設定範本。請檢查 ADT.ini 及 ADT.example.ini 的格式，原檔未變更。") from None


def login_identity(values):
    return (values.get("base_url", "").strip().lower().rstrip("/"),
            values.get("client", "").strip(), values.get("user", "").strip())


def prepare(root, content, old, values):
    explicit_tls = "verify_tls" in values
    explicit_password = "password" in values
    values = {**old, **values}
    if not explicit_password and login_identity(values) != login_identity(old):
        values["password"] = ""
    for field, label in FIELDS + OPTIONAL + OPTIONS:
        value = values.get(field, "")
        if any(ord(ch) < 32 or ch in "\x85\u2028\u2029" for ch in value):
            raise Failure(f"{label} 不可包含換行或控制字元。")
        if field == "password" and value != value.strip():
            raise Failure("密碼前後不可有空白，若有需要請使用 BLUEPRINT_SAP_PASSWORD 環境變數。")
        values[field] = value.strip()
    missing = [label for field, label in FIELDS if not values[field]
               and not (field == "password" and os.getenv("BLUEPRINT_SAP_PASSWORD"))]
    if missing:
        raise Failure("請填寫" + "、".join(missing) + "。")
    if not re.fullmatch(r"[0-9]{3}", values["client"]):
        raise Failure("用戶端 Client 請輸入三位數字，例 000。")
    values["base_url"] = values["base_url"].rstrip("/")
    values["language"] = values["language"].upper()
    if old.get("base_url", "").rstrip("/").lower() != values["base_url"].lower():
        if not explicit_tls:
            values["verify_tls"] = "false"
        for key in ("expired_cert_sha256", "ca_file"):
            if values[key] == old.get(key):
                values[key] = ""  # 換主機不沿用前一主機的例外。
    if values.get("verify_tls") not in ("true", "false"):
        raise Failure("verify_tls 請設定為 true 或 false。")
    # 只編輯表單包含的選項，保留使用者的註解、進階選項與其他節。
    sections = {"SAP": {k: values[k] for k, _ in FIELDS + OPTIONAL},
                "Query": {"deidentify": values["deidentify"]}}
    sections["SAP"].update(verify_tls=values["verify_tls"], timeout=values["timeout"] or "45")
    sections["Query"].update(max_rows=values["max_rows"] or "0", key_date=values["key_date"])
    result, section = [], None
    for line in content.splitlines() + [None]:
        heading = re.match(r"^\s*\[([^\]]+)]", line or "")
        if heading or line is None:
            result.extend(f"{k} = {v}" for k, v in sections.get(section, {}).items())
            section = heading[1] if heading else None
        if line is None:
            break
        option = re.match(r"^\s*([a-zA-Z_0-9]+)\s*[:=]", line)
        if option and option[1].lower() in sections.get(section, {}):
            key = option[1].lower()
            line = f"{key} = {sections[section].pop(key)}"
        result.append(line)
    new = "\n".join(result) + "\n"
    # 驗證在記憶體進行，必填欄位未完整時不建立 ADT.ini，也不接觸 SAP。
    cfg = settings(root, content=new)
    if cfg.password != (values["password"] or os.getenv("BLUEPRINT_SAP_PASSWORD", "")):
        raise Failure("密碼格式無法完整儲存，請改用 BLUEPRINT_SAP_PASSWORD。")
    return new, cfg


def configure(root, local, force=False, show=None, *, editing=False, ui=None):
    cached = None
    path = root / "ADT.ini"
    try:
        cfg = settings(root, local_only=True)
        cached = cfg if source_path(cfg, local).is_file() else None
        if (not force and marker(root, local, cfg, "configured").exists()
                and (root / "ADT.ini").exists()):
            if cached:
                if not cfg.encrypted:
                    config_store.protect_existing(path)
                return True  # 本機查詢不要求連線設定有效。
            # 尚無快照時可能是先前版本中途失敗，讓使用者再次確認連線設定。
    except Failure:
        pass
    except config_store.ConfigError as exc:
        raise Failure(str(exc)) from None
    prior = path.read_bytes() if path.exists() else None
    content, old = defaults(root)

    def submit(values, ask=None, confirm_tls=None):
        if values is None:
            if not cached:
                raise Failure("本機尚無可用快照。")
            selected = cached
        else:
            new, selected = prepare(root, content, old, values)
            if selected.verify_tls and ask is not None and (force or not source_path(selected, local).is_file()):
                from repair_tls import repair
                try:
                    repair(root, lambda question: ask(selected.url, question), selected,
                           lambda *_: None, confirm=confirm_tls)
                except (OSError, ValueError) as exc:
                    raise Failure("連線檢查失敗，請確認網路、VPN、主機、連接埠及 CA 檔案。") from exc
            if (path.read_bytes() if path.exists() else None) != prior:
                raise Failure("設定檔已由其他程式變更，請關閉視窗再重新開啟。")
        try:
            if values is None:
                if not selected.encrypted:
                    config_store.protect_existing(path)
            elif prior is None or not config_store.protected(prior) or new != content:
                config_store.save(path, new.replace("\n", "\r\n").encode("utf-8-sig"), expected=prior)
        except config_store.ConfigError as exc:
            raise Failure(str(exc)) from None
        write_atomic(marker(root, local, selected, "configured"), b"1")

    if show is not None:
        return show(old, submit, bool(cached))

    def remember(language):
        try:
            write_atomic(local_path(local / "ui-language.txt"), language.encode("ascii"))
        except OSError:
            pass  # 介面偏好不影響已儲存的 SAP 設定。

    return prompt(old, submit, bool(cached), ui=ui or preferred_ui(local),
                  editing=editing, remember=remember)


def terminal(old, submit, cached, *, ui=DEFAULT_UI):
    print("\nBlueprint Query  ·  SAP ADT 連線設定")
    if not sys.stdin.isatty():
        raise Failure("未取得互動視窗，請在桌面雙擊 Blueprint Query.bat 設定連線。")
    try:
        if cached and input("輸入 L 直接查詢本機快照，按 Enter 設定連線  ").strip().upper() == "L":
            submit(None)
            return True
        if not cached:
            for tcode, title, steps in (
                ("SMICM", PORT_TITLE, (PORT_MENU, PORT_STEP, PORT_EXAMPLE, PORT_NOTE)),
                ("SICF", ADT_TITLE, (ADT_STEP, ADT_PATH, ADT_NOTE)),
            ):
                print(f"\n{tcode}  {translate(title, ui)}")
                for step in steps:
                    print("  " + translate(step, ui))
            print()
        values = old.copy()
        while True:
            prior_url = values.get("base_url", "").lower().rstrip("/")
            prior_identity = login_identity(values)
            for key, label in FIELDS:
                if key=="client" and prior_url and values["base_url"].lower().rstrip("/")!=prior_url:
                    for item in ("password","expired_cert_sha256","ca_file"):
                        values[item]=""
                    values["verify_tls"] = "false"
                if key == "password":
                    if login_identity(values) != prior_identity:
                        values[key] = ""
                    keep = "（留空沿用）" if values[key] else ""
                    value = getpass.getpass(label + keep + "  ")
                else:
                    value = input(f"{label} [{values[key]}]  ")
                values[key] = value or values[key]
            if values.get("verify_tls") == "false":
                print("HTTPS 已加密，未驗證 SAP 伺服器身分。請確認網址與網路可信任。")
            answer = input("啟用去識別化 [Y/N，留空沿用]  ").strip().lower()
            if answer in ("y", "n"):
                values["deidentify"] = "true" if answer == "y" else "false"
            try:
                submit(values, lambda url, q: input(url+"  "+q+"  "))
                return True
            except Failure as error:
                print(str(error), "請重新輸入，按 Ctrl+C 取消。")
    except (KeyboardInterrupt, EOFError):
        return False


def confirm_certificate(parent, url, code, fingerprint, source, *, ui=DEFAULT_UI):
    """先顯示伺服器資料讓操作者核對。取消、關閉及按 Esc 都不會建立信任。"""
    import tkinter as tk
    from tkinter import ttk

    reasons = {10: "憑證已過期", 18: "伺服器使用自簽憑證", 19: "憑證鏈有自簽憑證",
               20: "找不到簽發憑證的機構", 21: "無法核對簽發鏈"}
    dlg = tk.Toplevel(parent)
    def tr(text):
        return translate(text, ui)
    dlg.title("Blueprint Query 1.8.0  |  " + tr("核對 SAP 憑證"))
    dlg.transient(parent)
    dlg.resizable(False, False)
    dlg.configure(bg="white")
    body = tk.Frame(dlg, padx=24, pady=18, bg="white")
    body.pack()
    font = ("Microsoft JhengHei UI", 10)

    def line(text, color="#20384c", size=10, weight="normal"):
        tk.Label(body, text=tr(text), font=(font[0], size, weight), wraplength=520,
                 fg=color, bg="white", anchor="w", justify="left").pack(fill="x", pady=4)

    line("核對 SAP 伺服器憑證", "#096960", 15, "bold")
    line(url, "#173859", 11, "bold")
    reason = tr(reasons.get(code, "憑證驗證未通過"))
    line(tr("{0}（代碼 {1}）。尚未送出 SAP 帳號或密碼。").format(reason, code), "#944306")
    if source:
        line(source, "#944306")
    line("此主機回傳的 SHA-256 指紋", weight="bold")
    pretty = ":".join(fingerprint[i:i+2].upper() for i in range(0, 64, 2))
    for part in (pretty[:47], pretty[48:]):
        tk.Label(body, text=part, font=("Consolas", 11, "bold"), anchor="w",
                 bg="#eaf3f3", fg="#124943", padx=10, pady=5).pack(fill="x")
    line("請與 SAP 管理員透過其他管道提供的指紋逐字比對。若無法核對，請返回設定並指定企業 CA 檔案。")
    verified = tk.BooleanVar(dlg, value=False)
    accepted = False

    def accept():
        nonlocal accepted
        if verified.get():
            accepted = True
            dlg.destroy()

    def toggle():
        ok.config(state="normal" if verified.get() else "disabled")

    tk.Checkbutton(body, text=tr("我已核對此網址與完整指紋，兩者都相符"), bg="white",
                   variable=verified, command=toggle, font=font).pack(anchor="w", pady=7)
    actions = tk.Frame(body, bg="white")
    actions.pack(fill="x", pady=6)
    cancel = ttk.Button(actions, text=tr("返回設定"), command=dlg.destroy)
    cancel.pack(side="left")
    ok = ttk.Button(actions, text=tr("信任此主機並繼續"), state="disabled", command=accept)
    ok.pack(side="right")
    dlg.bind("<Escape>", lambda _: dlg.destroy())
    dlg.update_idletasks()
    x = max(0, (dlg.winfo_screenwidth() - dlg.winfo_reqwidth()) // 2)
    y = max(0, (dlg.winfo_screenheight() - dlg.winfo_reqheight()) // 2)
    dlg.geometry(f"+{x}+{y}")
    dlg.grab_set()
    cancel.focus_set()
    parent.wait_window(dlg)
    return accepted


def _load_sap_images(win):
    """僅從隨程式發行的三個固定檔名載入操作圖。"""
    import tkinter as tk

    try:
        return tuple(tk.PhotoImage(master=win, file=str(Path(__file__).resolve().parent / path))
                     for path in GUIDE_IMAGES)
    except (tk.TclError, OSError):
        return ()  # 解壓不完整時仍顯示文字步驟。


def _view_sap_images(parent, images, start, tr, font):
    """在本機切換三張操作圖。視窗只顯示內建圖片，沒有連線欄位或送出動作。"""
    import tkinter as tk
    from tkinter import ttk

    win = parent.winfo_toplevel()
    viewer = tk.Toplevel(win, bg="white", name="sap_images")
    viewer.title(tr(GUIDE_TITLE))
    viewer.transient(win)
    viewer.resizable(False, False)
    tabs = ttk.Notebook(viewer)
    tabs.pack(fill="both", expand=True, padx=12, pady=10)
    steps = (
        ("1   SMICM   ·   Services", (PORT_START, PORT_MENU)),
        ("2   SMICM   ·   HTTPS", (PORT_STEP, PORT_EXAMPLE, PORT_NOTE)),
        ("3   SICF   ·   ADT", (ADT_STEP, ADT_PATH, ADT_NOTE)),
    )
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    width = min(sw-90, max(525, min(880, sw*2//3)))
    for index, (tab, lines) in enumerate(steps):
        body = tk.Frame(tabs, bg="white", padx=12, pady=10)
        tabs.add(body, text=tab)
        if images:
            photo = images[index]
            zoom = 2 if photo.width()*2 < sw-90 and photo.height()*2 < sh-330 else 1
            pic = tk.Label(body, bg="white")
            pic.photo = photo.zoom(zoom) if zoom > 1 else photo
            pic.config(image=pic.photo)
            pic.pack(expand=True, pady=6)
        else:
            tk.Label(body, text=tr(GUIDE_MISSING), fg="#944306", bg="white",
                     font=font, wraplength=width).pack(pady=6)
        for line in lines:
            tk.Label(body, text=tr(line), fg="#153d4b", bg="white", font=font,
                     wraplength=width, justify="left").pack(anchor="w", pady=2)
    tabs.select(start)
    ttk.Button(viewer, text=tr("關閉"), command=viewer.destroy).pack(pady=(0, 10))
    viewer.bind("<Escape>", lambda _: viewer.destroy())
    viewer.update_idletasks()
    viewer.geometry(f"+{max(0, (sw - viewer.winfo_reqwidth())//2)}"
                    f"+{max(0, (sh - viewer.winfo_reqheight() - 80)//2)}")
    viewer.grab_set()
    tabs.focus_set()


def _sap_guide(box, caption, tr, font, scale, narrow):
    """首次設定時顯示 SAP GUI 操作指引，窄螢幕則置於輸入欄上方。"""
    import tkinter as tk
    from tkinter import ttk

    win = box.winfo_toplevel()
    images = _load_sap_images(win)
    # 截圖以原始像素呈現，表單則隨 Windows 的文字比例調整。
    wide = (bool(images) and win.winfo_screenwidth() >= max(1220, 1130 * scale)
            and win.winfo_screenheight() >= max(710, 620 * scale))
    guide = tk.LabelFrame(box, name="sap_guide", bg="white", bd=0,
                          padx=8 if narrow else 14, pady=3 if narrow else 8,
                          highlightthickness=1, highlightbackground="#ccdfdf")
    teal, ink = "#096760", "#233e50"
    badge = dict(font=("Consolas", font[1]+1, "bold"), fg="white", bg=teal, padx=7, pady=3)

    def view(index=0):
        _view_sap_images(guide, images, index, tr, font)
        return "break"

    def picture(parent, index):
        thumb = tk.Button(parent, name=f"step{index+1}", cursor="hand2", takefocus=True,
                          bg="white", bd=0, relief="flat", padx=0, pady=0, activebackground="#edf6f5",
                          highlightthickness=1, highlightbackground="#c6d9df", highlightcolor=teal,
                          command=lambda: view(index))
        thumb.photo = images[index] if wide else images[index].subsample(2)
        thumb.config(image=thumb.photo)
        thumb.bind("<Return>", lambda _: view(index))
        return thumb

    if narrow:
        guide.grid(row=2, column=0, columnspan=2, sticky="ew", pady=3)
        for row, (code, text) in enumerate((("SMICM", PORT_BRIEF), ("SICF", ADT_BRIEF))):
            tk.Label(guide, text=code, **badge).grid(row=row, column=0, sticky="ew", pady=2)
            caption(tk.Label(guide, font=font, bg="white", fg=ink, justify="left",
                             wraplength=round(390 * scale)), text).grid(row=row, column=1, sticky="w", padx=7)
        if images:
            show_guide = caption(ttk.Button(guide, command=view), GUIDE_VIEW)
            show_guide.grid(row=0, column=2, rowspan=2)
            show_guide.bind("<Return>", lambda _: view())
        return

    width = max(546, round(420 * scale)) if wide else round(292 * scale)
    guide.grid(row=0, column=2, rowspan=17, padx=(22, 0), sticky="nsew")

    def line(text, *, color=ink, bold=False, bg="white", pad=2, parent=guide, wrap=width):
        item = tk.Label(parent, wraplength=wrap, justify="left", anchor="w", fg=color, bg=bg,
                        font=(*font, "bold") if bold else font)
        caption(item, text).pack(fill="x", pady=pad)

    def heading(code, title, hint=""):
        row = tk.Frame(guide, bg="white")
        row.pack(fill="x", pady=(4, 3))
        tk.Label(row, text=code, **badge).pack(side="left")
        caption(tk.Label(row, font=(*font, "bold"), bg="white", fg=ink,
                         wraplength=round(210 * scale), justify="left"), title).pack(side="left", padx=(8, 0))
        if hint:
            caption(tk.Label(row, font=font, bg="white", fg=teal), hint).pack(side="right")

    heading("SMICM", PORT_TITLE, GUIDE_ZOOM if wide else "")
    if wide:
        row = tk.Frame(guide, bg="white")
        row.pack(fill="x", pady=4)
        picture(row, 0).pack(side="left", padx=(0, 12))
        right = tk.Frame(row, bg="white")
        right.pack(side="left", fill="both", expand=True)
        line(PORT_MENU, parent=right, wrap=width-190, bold=True)
        line(PORT_STEP, parent=right, wrap=width-190)
        picture(right, 1).pack(anchor="w", pady=3)
        line(PORT_SAMPLE, parent=right, bold=True, color=teal)
    else:
        line(PORT_MENU, bold=True)
        line(PORT_STEP)
        if images:
            row = tk.Frame(guide, bg="white")
            row.pack(pady=2)
            picture(row, 0).pack(side="left", padx=(0, 8))
            picture(row, 1).pack(side="left")
        line(PORT_SAMPLE, bold=True, color=teal)
    line(PORT_NOTE, color="#456477")
    ttk.Separator(guide).pack(fill="x", pady=5)
    heading("SICF", ADT_TITLE, ADT_PATH if wide else "")
    line(ADT_STEP)
    if not wide:
        line(ADT_PATH, bold=True, color=teal)
    if images:
        picture(guide, 2).pack(pady=4)
        if not wide:
            line(GUIDE_ZOOM, color=teal)
    else:
        line("ABAP Development Tools", color=teal)
    line(ADT_NOTE, color="#456477")


def prompt(old, submit, cached, *, ui=DEFAULT_UI, editing=False, remember=None):
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        if editing:
            raise Failure("無法開啟本機設定視窗。")
        return terminal(old, submit, cached, ui=ui)
    try:
        win = tk.Tk()
    except tk.TclError:
        if editing:
            raise Failure("無法開啟本機設定視窗。")
        return terminal(old, submit, cached, ui=ui)

    if ui not in UI_LANGUAGES:
        ui = DEFAULT_UI
    def tr(text):
        return translate(text, ui)

    captions = {}
    def caption(widget, text, **kwargs):
        captions[widget] = text
        widget.config(text=tr(text), **kwargs)
        return widget

    win.title("Blueprint Query 1.8.0  |  " + tr("SAP 連線設定"))
    win.resizable(False, False)
    win.configure(bg="#f4f8f9")
    first = not cached and not editing
    scale = win.winfo_fpixels("1i") / 96
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    narrow = first and (sw < 990 * scale or sh < max(700, 600 * scale))
    compact = first and sh < 840 * scale
    short = first and sh < 700 * scale
    gap = 1 if short else 2 if compact else 4
    label_gap = 0 if short and narrow else gap
    font = ("Microsoft JhengHei UI", 9 if short else 10)
    box = tk.Frame(win, bg="#f4f8f9", padx=16 if narrow else 26, pady=6 if short else 10 if compact else 20)
    box.pack(fill="both", expand=True)

    def position(initial=False):
        # 語言或進階設定可能使視窗變大，保留標題列、工作列及底部操作按鈕的空間。
        heading.grid_configure(padx=(0, interface.winfo_reqwidth() + ui_label.winfo_reqwidth() + 24))
        win.update_idletasks()
        right = max(0, sw - win.winfo_reqwidth() - 16)
        bottom = max(0, sh - win.winfo_reqheight() - round(80 * scale))
        if initial:
            win.geometry(f"+{right // 2}+{bottom // 2}")
        elif win.winfo_x() > right or win.winfo_y() > bottom:
            win.geometry(f"+{max(0, min(right, win.winfo_x()))}+{max(0, min(bottom, win.winfo_y()))}")

    def label(text, row, column=0, span=1, color="#233e50", face=font, **kwargs):
        w = tk.Label(box, anchor="w", bg="#f4f8f9", fg=color, font=face, **kwargs)
        caption(w, text)
        w.grid(row=row, column=column, columnspan=span, sticky="ew", pady=label_gap)
        return w

    heading = label("Blueprint Query 1.8.0", 0, span=2, color="#096760",
                    face=("Segoe UI", 14 if short else 17, "bold"))
    label("SAP ADT 連線設定", 1, span=2, face=(font[0], 11 if short else 13, "bold"))
    interface = ttk.Combobox(box, values=UI_NAMES, font=font, width=13, state="readonly")
    interface.current(UI_LANGUAGES.index(ui))
    interface.grid(row=0, column=1, sticky="e", ipady=3)
    ui_label = label("介面語言", 0, column=1, color="#456477")
    ui_label.grid_configure(sticky="e", padx=(0, interface.winfo_reqwidth() + 8))

    def switch_language(event=None):
        nonlocal ui
        ui = UI_LANGUAGES[interface.current()]
        win.title("Blueprint Query 1.8.0  |  " + tr("SAP 連線設定"))
        for widget, text in captions.items():
            widget.config(text=tr(text))
        position()

    interface.bind("<<ComboboxSelected>>", switch_language)
    intro = ("儲存後會切換本機快照。確認更新後才會擷取 SAP 資料。" if editing else
             "請填寫以下五欄。首次擷取後，平常可直接查詢本機快照。")
    if not narrow:
        label(intro, 2, span=2, wraplength=510, justify="left")
    if first:
        _sap_guide(box, caption, tr, font, scale, narrow)
    else:
        # 編輯既有設定時只按需讀取圖檔，Enter 開圖不能觸發下方的儲存動作。
        def view_guide(event=None):
            _view_sap_images(box, _load_sap_images(win), 0, tr, font)
            return "break"

        guide_button = caption(ttk.Button(box, name="view_guide", command=view_guide), GUIDE_VIEW)
        guide_button.grid(row=1, column=1, sticky="e")
        guide_button.bind("<Return>", view_guide)
    codes, labels = SAP_LANGUAGES, SAP_LABELS
    code = old["language"].strip().upper()
    if code in {"DE", "FR", "ES", "KO", "IT", "PT"}:
        # 舊版可手填其他 SAP 語言，調整逾時等選項時保留原值。
        codes, labels = codes + (code,), labels + (code,)
    entries = {}
    options = {key: old[key] for key, _ in OPTIONS}
    keep_password = bool(old["password"])
    for i, (name, title) in enumerate(FIELDS + OPTIONAL, 3):
        row = i if i < 8 else i + 1
        lab = label(title, row)
        if name == "language":
            entry = ttk.Combobox(box, values=labels, width=36, font=font, state="readonly")
            entry.current(codes.index(code) if code in codes else 0)
        else:
            entry = ttk.Entry(box, width=38, font=font, show="●" if name == "password" else "")
        if name == "password":
            password_label = lab
            if keep_password:
                caption(lab, "SAP 密碼（留空沿用）")
        elif name != "language":
            entry.insert(0, old[name])
        entry.grid(row=row, column=1, sticky="ew", padx=(16, 0), ipady=1 if short else 3 if compact else 4,
                   pady=gap)
        entries[name] = entry
        if i >= 8:
            lab.grid_remove()
            entry.grid_remove()
            entry.caption = lab
    verify = tk.BooleanVar(value=old["verify_tls"] == "true")
    notice = label("", 11, span=2, justify="left", wraplength=470)
    def expand(initial=False):
        for name, _ in OPTIONAL:
            for item in (entries[name], entries[name].caption):
                item.grid() if verify.get() else item.grid_remove()
        if verify.get():
            caption(notice, "使用系統信任的憑證，可另填企業 CA 或已確認的指紋。", fg="#456477")
        else:
            caption(notice, "HTTPS 會加密，但未驗證伺服器身分。請確認網址與網路可信任。", fg="#944306")
        if first and not initial:
            position()
    caption(ttk.Checkbutton(box, variable=verify, command=expand), "驗證 SAP 伺服器憑證（選填）").grid(
        row=8, column=0, columnspan=2, sticky="w", pady=2 if short else 6)
    expand(initial=True)
    mask = tk.BooleanVar(value=old["deidentify"] == "true")
    caption(ttk.Checkbutton(box, variable=mask), "去識別化保存快照（預設關閉）").grid(
        row=12, column=0, columnspan=2, sticky="w", pady=2 if short else 6)
    label(PORT_EXAMPLE, 13, span=2, color="#456477")
    label("連線設定由 Windows 帳號加密保存。換電腦或帳號時請重新設定。", 14, span=2,
          color="#456477", wraplength=510, justify="left")
    message = label("", 15, span=2, color="#a33328", justify="left", wraplength=460)
    if short and narrow:
        message.grid_remove()
    actions = tk.Frame(box, bg="#f4f8f9")
    actions.grid(row=16, column=0, columnspan=2, sticky="ew", pady=(6, 0))
    done = False

    previous = login_identity(old)
    def clear_previous(event=None):
        nonlocal keep_password, previous
        current = login_identity({key: entries[key].get() for key in ("base_url", "client", "user")})
        if keep_password and previous != current:
            keep_password = False
            caption(password_label, "SAP 密碼")
            entries["password"].delete(0, "end")
            caption(message, "登入身分已變更，請重新填寫密碼。")
        if previous[0] and previous[0] != current[0]:
            for key in ("password", "expired_cert_sha256", "ca_file"):
                entries[key].delete(0, "end")
            verify.set(False)
            expand()
            caption(message, "主機已變更，請重新填寫密碼。新連線預設不驗證憑證。")
        previous = current
    for key in ("base_url", "client", "user"):
        entries[key].bind("<FocusOut>", clear_previous)

    def edit_options():
        # 加密後不能再用文字編輯器改寫 ADT.ini。這些欄位只在主表單確認時才落盤。
        dlg = tk.Toplevel(win)
        dlg.title(tr("擷取選項"))
        dlg.transient(win)
        dlg.resizable(False, False)
        controls = {}
        for n, (field, caption) in enumerate(OPTIONS):
            ttk.Label(dlg, text=tr(caption), font=font).grid(row=n, column=0, padx=14, pady=9, sticky="w")
            item = ttk.Entry(dlg, font=font, width=18)
            item.insert(0, options[field])
            item.grid(row=n, column=1, padx=14, pady=9)
            controls[field] = item
        def accept(event=None):
            options.update({key: item.get().strip() for key, item in controls.items()})
            dlg.destroy()
        ttk.Button(dlg, text=tr("取消"), command=dlg.destroy).grid(row=3, column=0, padx=14, pady=12, sticky="w")
        ttk.Button(dlg, text=tr("套用"), command=accept).grid(row=3, column=1, padx=14, pady=12, sticky="e")
        dlg.bind("<Return>", accept)
        dlg.bind("<Escape>", lambda _: dlg.destroy())
        dlg.grab_set()
        controls["timeout"].focus_set()
        win.wait_window(dlg)

    def ask(url, question):
        from tkinter import simpledialog
        result = simpledialog.askstring(tr("確認 SAP 伺服器憑證"), url+"\n\n"+tr(question), parent=win)
        if result is None:
            raise Failure("已取消，未登入。請核對此環境的 CA 或指紋。")
        return result

    def confirm(offline=False):
        nonlocal done
        try:
            if not offline:
                clear_previous()
                message.grid()
                caption(message, "正在檢查連線設定，尚未送出 SAP 帳密。")
                win.update_idletasks()
            fields = {name: entry.get() for name, entry in entries.items()}
            fields["language"] = codes[entries["language"].current()]
            if keep_password and not fields["password"]:
                fields["password"] = old["password"]
            fields.update(options)
            fields["deidentify"] = str(mask.get()).lower()
            fields["verify_tls"] = str(verify.get()).lower()
            submit(None if offline else fields, ask,
                   lambda *args: confirm_certificate(win, *args, ui=ui))
        except Failure as error:
            caption(message, str(error))
            if first:
                position()
            for k, desc in FIELDS + OPTIONAL:
                if desc in str(error):
                    entries[k].focus_set()
                    break
            return
        except OSError:
            caption(message, "無法儲存設定，請確認程式資料夾有寫入權限。")
            return
        if remember:
            remember(ui)
        done = True
        win.destroy()

    caption(ttk.Button(actions, command=win.destroy), "取消").pack(side="left")
    caption(ttk.Button(actions, command=edit_options), "擷取選項").pack(side="left", padx=(8, 0))
    save = tk.Button(actions, fg="white", bg="#096760", activebackground="#0c756d",
                     font=(font[0], 10, "bold"), relief="flat", padx=16, pady=6, command=confirm)
    caption(save, "儲存並套用" if editing else "儲存並開啟").pack(side="right")
    if cached and not editing:
        caption(ttk.Button(actions, command=lambda: confirm(True)), "直接查本機快照").pack(side="right", padx=10)
    win.bind("<Return>", lambda e: None if isinstance(e.widget, ttk.Combobox) else confirm())
    win.bind("<Escape>", lambda _: win.destroy())
    entries[next((k for k, _ in FIELDS if not old[k]), "base_url")].focus_set()
    position(initial=True)
    if editing:
        win.lift()
        win.attributes("-topmost", True)
        win.after(400, lambda: win.attributes("-topmost", False))
    win.mainloop()
    return done


if __name__ == "__main__":
    from connection import ROOT, LOCAL
    if len(sys.argv) != 3 or sys.argv[1] != "--edit" or sys.argv[2] not in UI_LANGUAGES:
        raise SystemExit(1)
    try:
        saved = configure(ROOT, LOCAL, force=True, editing=True, ui=sys.argv[2])
    except (Failure, OSError, config_store.ConfigError):
        raise SystemExit(1)
    raise SystemExit(0 if saved else 2)
