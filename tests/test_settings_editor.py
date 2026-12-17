"""四語與本機設定視窗。完全使用隔離的合成設定、虛構密碼和 ADT 回應。"""
import json
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from sample import Example, fixture, refresh, settings
from blueprint_query import Application
from connection import ADT, Failure, TableFailure
from first_run import (ADT_BRIEF, ADT_NOTE, ADT_PATH, ADT_STEP, GUIDE_IMAGES, GUIDE_LABELS, GUIDE_MISSING,
                       GUIDE_TITLE, GUIDE_VIEW, PORT_BRIEF, PORT_EXAMPLE, PORT_MENU, PORT_SAMPLE, PORT_STEP,
                       configure, defaults, prompt, prepare, marker)
from localization import UI_LANGUAGES, UI_NAMES, SAP_LABELS, SAP_LANGUAGES, preferred_ui, translate, words
from config_store import protected


class Editor(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(fixture())
        self.local = self.folder / "local"
        self.ini = self.folder / "ADT.ini"
        self.fetch = Mock(side_effect=AssertionError("No implicit refresh"))
        self.app = Application(self.folder, self.local, self.fetch)
        self.revision = self.app.revision

    def request(self, **kw):
        return self.app.edit_settings(dict({"revision": self.revision, "confirmed": True, "ui":"zh-Hant"}, **kw))

    def wait(self):
        for _ in range(200):
            entry = self.app.status()["editor"]
            if entry["state"] != "open":
                return entry
            time.sleep(0.02)
        self.fail("editor did not finish")

    def test_cancel_and_exclusive_edit_during_reads(self):
        entered, release = threading.Event(), threading.Event()
        def editor(ui):
            entered.set()
            release.wait(3)
            return 2
        self.app._show_editor = Mock(side_effect=editor)
        self.app.update(busy=True)
        with self.assertRaises(Failure):
            self.request()
        self.app.update(busy=False, error="403")
        self.app.readers = 1
        with self.assertRaises(Failure):
            self.request()
        self.app.readers = 0
        old = self.ini.read_bytes()
        try:
            ticket = self.request(ui="ja")
            self.assertTrue(entered.wait(1))
            self.assertEqual(ticket, self.request())
            self.app._show_editor.assert_called_once_with("ja")
            with self.assertRaises(Failure):
                self.app.start()
            with self.assertRaises(Failure):
                self.app.query("/api/source", {})
        finally:
            release.set()
        self.assertEqual(self.wait()["state"], "cancelled")
        self.assertEqual(self.app.revision, self.revision)
        self.assertEqual(self.ini.read_bytes(), old)
        self.assertEqual(self.app.status()["error"], "403")
        self.fetch.assert_not_called()

    def test_edit_does_not_accept_credentials_or_arbitrary_input(self):
        for kw in ({"ui": "fr"}, {"ui": []}, {"ui": None}, {"confirmed": 1},
                   {"base_url":"https://example.invalid"}, {"password":"DUMMY"},
                   {"revision":"old"}, {"path":"file"}, {"confirmed":False}):
            with self.subTest(kw=kw), self.assertRaises(Failure):
                self.request(**kw)
        with self.assertRaises(Failure):
            self.app._show_editor("ja")  # 測試目錄不能開啟真實設定
        self.fetch.assert_not_called()

    def test_encrypted_changes_invalidate_session_and_keep_separate_snapshots(self):
        refresh(settings(self.folder),local=self.local,factory=Example)
        self.app.init()
        before=self.app.query("/api/overview",{})
        self.assertTrue(before["info"])
        self.app.update(error="403")
        def editor(language):
            def commit(old,submit,cached):
                submit(dict(timeout="62",key_date="",max_rows="0",language="ZH"))
                return True
            return 0 if configure(self.folder,self.local,force=True,show=commit) else 2
        self.app._show_editor=editor
        self.request(ui="en")
        self.assertEqual(self.wait()["state"],"saved")
        self.fetch.assert_not_called()
        after=self.app.query("/api/overview",{})
        self.assertFalse(after["info"])
        self.assertTrue(self.app.pending_first)
        self.assertFalse(self.app.status()["error"])
        self.assertNotEqual(after["revision"],before["revision"])
        self.assertEqual((after["limit"],after["timeout"],after["today"],after["loginLanguage"]),(0,62,True,"ZH"))
        self.assertTrue(protected(self.ini.read_bytes()))
        self.assertEqual(settings(self.folder).password,"EXAMPLE_ONLY")
        for key in ("EXAMPLE_ONLY","example.invalid","SAMPLE"):
            self.assertNotIn(key,json.dumps([after,self.app.status()]))
        with self.assertRaises(Failure):
            self.app.start(revision=self.revision)
        with self.assertRaises(Failure):
            self.app.query("/api/details",{"revision":self.revision})
        with self.assertRaises(Failure):
            self.request()
        self.fetch.assert_not_called()
        self.app._show_editor=lambda _: 0 if configure(self.folder,self.local,force=True,
            show=lambda old,submit,cached: submit({"language":"ZF"}) is None) else 2
        self.request(revision=after["revision"])
        self.assertEqual(self.wait()["state"],"saved")
        self.assertEqual(before["info"]["id"],self.app.query("/api/overview",{})["info"]["id"])
        self.assertTrue(self.app.reusable())
        self.fetch.assert_not_called()

    def test_ui_language_and_logon_independent_and_403_is_scoped(self):
        self.assertEqual(preferred_ui(self.local),"zh-Hant")
        self.assertEqual(UI_LANGUAGES,("zh-Hant","en","ja","zh-Hans"))
        self.assertEqual(SAP_LANGUAGES,("ZF","EN","JA","ZH"))
        content, old=defaults(self.folder)
        scopes=set()
        for ui,code,internal in zip(UI_LANGUAGES,SAP_LANGUAGES,("M","E","J","1")):
            _,cfg=prepare(self.folder,content,old,dict(language=code))
            scopes.add(cfg.scope)
            self.assertEqual(cfg.text_language,internal)
            api=ADT(cfg)
            api.connection=Mock()
            response=api.connection.getresponse.return_value
            response.read.return_value=b'private SAP error'
            response.getheaders.return_value=[]
            response.getheader.return_value=""
            response.status=403
            for query,keyword in ((None,"discovery"),("only a fixture","datapreview/freestyle"),("csrf","CSRF")):
                response.getheader.return_value="Required" if query=="csrf" else ""
                with self.assertRaises(Failure) as failed:
                    api._request(query)
                message=str(failed.exception)
                self.assertIn(keyword,message)
                if ui!="zh-Hant":
                    self.assertNotEqual(translate(message,ui),message)
                    self.assertIn(keyword,translate(message,ui))
                self.assertNotIn('private',message)
                self.assertNotIn('S_USER_PRO',message)
                self.assertEqual(isinstance(failed.exception,TableFailure),query=="only a fixture")
                args=api.connection.request.call_args.args
                self.assertEqual(parse_qs(urlsplit(args[1]).query)["sap-language"],[code])
            self.assertIn("SAP",translate("請填寫SAP 帳號、SAP 密碼。",ui))
        self.assertEqual(len(scopes),4)

    def test_catalog_manual_and_preference_defaults(self):
        import re
        from catalog import ALL_SPECS
        from guide_data import TOPICS
        from connection import ROOT
        labels=words()
        clean=self.folder/"fresh"
        clean.mkdir()
        (clean/"ADT.example.ini").write_bytes((ROOT/"ADT.example.ini").read_bytes())
        self.assertEqual(defaults(clean)[1]["language"],"ZF")
        topics=[e[3] for e in TOPICS]
        entries=topics+[s for t in ALL_SPECS for s in (t.title,t.note,*t.fields.values())]
        for key in set(entries):
            if re.search("[一-龥]",key):
                self.assertIn(key,labels)
                self.assertEqual(len(labels[key]),3)
                self.assertTrue(all(labels[key]))
        pref=self.local/"ui-language.txt"
        pref.parent.mkdir(parents=True,exist_ok=True)
        for v in (*UI_LANGUAGES,"xx","zh-hant",'<script>',""):
            pref.write_text(v,encoding="ascii")
            self.assertEqual(preferred_ui(self.local),v if v in UI_LANGUAGES else "zh-Hant")
        self.assertEqual(translate("憑證錯誤 18，請確認網址、主機名稱和系統時間。","en"),
                         "Certificate error 18. Check the URL, host name and system clock.")

    def test_first_run_sap_guide_and_image_viewer(self):
        import tkinter as tk
        from tkinter import ttk

        outer = self
        old = dict(defaults(self.folder)[1], base_url="", user="", client="", password="", language="ZF")
        original = self.ini.read_bytes()
        submit = Mock(side_effect=AssertionError("Preview must not submit settings"))

        def descendants(widget):
            for item in widget.winfo_children():
                yield item
                yield from descendants(item)

        class HiddenViewer(tk.Toplevel):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.withdraw()

        class Hidden(tk.Tk):
            def __init__(self):
                super().__init__()
                self.withdraw()
                self.tk.call("tk", "scaling", 96 / 72)

            def winfo_screenwidth(self):
                return width

            def winfo_screenheight(self):
                return height

            def mainloop(self):
                try:
                    box, = self.winfo_children()
                    ui, logon = [w for w in box.winfo_children() if isinstance(w, ttk.Combobox)]
                    url = box.grid_slaves(row=3, column=1)[0]
                    if cached or editing:
                        outer.assertNotIn("sap_guide", box.children)
                        button = box.children["view_guide"]
                        outer.assertTrue(button.bind("<Return>"))
                        url.insert(0, "https://example.invalid:44301")
                        logon.current(2)
                        for n, locale in enumerate(UI_LANGUAGES):
                            ui.current(n)
                            ui.event_generate("<<ComboboxSelected>>")
                            self.update()
                            outer.assertEqual(button["text"], translate(GUIDE_VIEW, locale))
                            outer.assertNotIn("sap_images", self.children)
                            button.invoke()
                            viewer = self.children["sap_images"]
                            outer.assertEqual(viewer.title(), translate(GUIDE_TITLE, locale))
                            tabs, = [w for w in viewer.winfo_children() if isinstance(w, ttk.Notebook)]
                            outer.assertEqual(len(tabs.tabs()), 3)
                            tabs.select(2)
                            labels = [w for w in descendants(viewer) if isinstance(w, tk.Label)]
                            outer.assertEqual(sum(bool(w["image"]) for w in labels), 3 if available else 0)
                            outer.assertIn(translate(ADT_NOTE, locale), [w["text"] for w in labels])
                            if not available:
                                outer.assertIn(translate(GUIDE_MISSING, locale), [w["text"] for w in labels])
                            viewer.destroy()
                            outer.assertEqual(url.get(), "https://example.invalid:44301")
                            outer.assertEqual(logon.current(), 2)
                        return
                    guide = box.children["sap_guide"]
                    outer.assertNotIn("view_guide", box.children)
                    title = next(w for w in box.winfo_children()
                                 if isinstance(w, tk.Label) and w["text"].startswith("Blueprint Query"))
                    for n, locale in enumerate(UI_LANGUAGES):
                        ui.current(n)
                        ui.event_generate("<<ComboboxSelected>>")
                        self.update()
                        text = [w["text"] for w in descendants(guide) if isinstance(w, (tk.Label, ttk.Button))]
                        expected = ((PORT_BRIEF, ADT_BRIEF, GUIDE_VIEW) if width < 990 else
                                    (PORT_MENU, PORT_STEP, PORT_SAMPLE, ADT_STEP, ADT_PATH, ADT_NOTE))
                        for key in ("SMICM", "SICF", *expected):
                            outer.assertIn(translate(key, locale), text)
                        outer.assertIn(translate(PORT_EXAMPLE, locale),
                                       [w["text"] for w in box.winfo_children() if isinstance(w, tk.Label)])
                        outer.assertFalse(url.get())
                        outer.assertEqual(logon.current(), 0)
                        desc = next(w for w in box.winfo_children() if isinstance(w, tk.Label)
                                    and w["text"] == translate("介面語言", locale))
                        outer.assertLessEqual(title.winfo_x() + title.winfo_reqwidth(), desc.winfo_x())
                        outer.assertLessEqual(box.winfo_reqwidth(), width-12)
                        outer.assertLessEqual(box.winfo_reqheight(), height-60)
                    pics = [w for w in descendants(guide) if isinstance(w, tk.Button) and w["image"]]
                    if not available:
                        outer.assertFalse(pics)
                        outer.assertIn("ABAP Development Tools", text)
                        return
                    if width < 990:
                        button, = [w for w in descendants(guide) if isinstance(w, ttk.Button)]
                        actions = [button.invoke]
                    else:
                        outer.assertEqual(len(pics), 3)
                        actions = [p.invoke for p in pics]
                    for index, action in enumerate(actions):
                        action()
                        self.update()
                        viewer = self.children["sap_images"]
                        tabs, = [w for w in viewer.winfo_children() if isinstance(w, ttk.Notebook)]
                        outer.assertEqual(len(tabs.tabs()), 3)
                        outer.assertEqual(tabs.index("current"), index)
                        outer.assertLessEqual(viewer.winfo_reqwidth(), width-12)
                        outer.assertLessEqual(viewer.winfo_reqheight(), height-60)
                        viewer.destroy()
                finally:
                    self.destroy()

        for key in GUIDE_LABELS:
            self.assertIn(key, words())
            self.assertTrue(all(words()[key]))
        for width, height, cached, editing, available in (
            (1920, 1080, False, False, True), (1024, 768, False, False, True),
            (800, 600, False, False, True), (1280, 800, False, False, False),
            (1280, 800, True, False, True), (1280, 800, False, True, True),
            (1280, 800, True, True, True), (1280, 800, True, True, False),
        ):
            files = GUIDE_IMAGES if available else ("missing-guide.png",)
            with self.subTest(width=width, cached=cached, editing=editing, available=available), \
                    patch.object(tk, "Tk", Hidden), patch.object(tk, "Toplevel", HiddenViewer), \
                    patch("first_run.GUIDE_IMAGES", files), \
                    patch("socket.create_connection", side_effect=AssertionError("Unexpected connection")):
                self.assertFalse(prompt(old, submit, cached, editing=editing))
        submit.assert_not_called()
        self.assertEqual(self.ini.read_bytes(), original)

    def test_native_setup_four_languages_and_blank_password(self):
        import tkinter as tk
        from tkinter import ttk
        outer=self
        seen=[]
        class Hidden(tk.Tk):
            def __init__(self):
                super().__init__()
                self.withdraw()
            def mainloop(self):
                box,=self.winfo_children()
                outer.assertNotIn("sap_guide", box.children)
                interface,logon=[w for w in box.winfo_children() if isinstance(w,ttk.Combobox)]
                outer.assertEqual(tuple(interface["values"]),UI_NAMES)
                outer.assertEqual(tuple(logon["values"]),SAP_LABELS)
                outer.assertTrue(logon.instate(["readonly"]))
                outer.assertEqual(logon.current(),0)
                password,=[w for w in box.winfo_children() if isinstance(w,ttk.Entry) and not isinstance(w,ttk.Combobox) and w.cget('show')]
                outer.assertFalse(password.get())
                bar,=[w for w in box.winfo_children() if isinstance(w,tk.Frame)]
                save,=[w for w in bar.winfo_children() if isinstance(w,tk.Button)]
                for n,locale in enumerate(UI_LANGUAGES):
                    interface.current(n)
                    interface.event_generate("<<ComboboxSelected>>")
                    self.update()
                    outer.assertEqual(save["text"],translate("儲存並套用",locale))
                    outer.assertEqual(logon.current(),0)
                    desc,=[w for w in box.winfo_children() if isinstance(w,tk.Label) and
                           w["text"]==translate("介面語言",locale)]
                    outer.assertLessEqual(desc.winfo_x()+desc.winfo_reqwidth(), interface.winfo_x())
                    heading,=[w for w in box.winfo_children() if isinstance(w,tk.Label) and
                              w["text"].startswith("Blueprint Query")]
                    outer.assertLessEqual(heading.winfo_x()+heading.winfo_reqwidth(), desc.winfo_x())
                logon.current(2)
                save.invoke()
        with patch.object(tk,"Tk",Hidden):
            self.assertTrue(prompt(defaults(self.folder)[1],lambda values,*_:seen.append(values),
                                   True,editing=True))
        self.assertEqual(seen[0]["language"],"JA")
        self.assertEqual(seen[0]["password"],"EXAMPLE_ONLY")
