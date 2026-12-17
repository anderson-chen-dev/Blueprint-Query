"""首次啟動、移機及快照驗證的離線測試。"""
import io
import os
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from sample import EXAMPLE, Example, fixture
from blueprint_query import Application
from stages import STAGES
from connection import settings, Failure
from first_run import configure, defaults, prepare, marker, terminal
from snapshot import refresh


class Startup(unittest.TestCase):
    def setUp(self):
        tmp = fixture()
        self.root = tmp.__enter__()
        self.addCleanup(tmp.__exit__, None, None, None)
        self.local = self.root / "local"
        self.ini = self.root / "ADT.ini"
        self.fields = dict(base_url="https://example.invalid", client="000", user="SAMPLE",
                           password="SECRET_EXAMPLE", language="ZF", deidentify="false")
        template = Path(__file__).resolve().parents[1] / "ADT.example.ini"
        (self.root / template.name).write_bytes(template.read_bytes())

    def test_console_guide_before_first_input_only(self):
        original = self.ini.read_bytes()
        for cached in (False, True):
            output = io.StringIO()
            with self.subTest(cached=cached), redirect_stdout(output), \
                    patch("first_run.sys.stdin.isatty", return_value=True), \
                    patch("builtins.input", side_effect=EOFError), \
                    patch("socket.create_connection", side_effect=AssertionError("Unexpected connection")):
                self.assertFalse(terminal(defaults(self.root)[1], self.fail, cached, ui="en"))
                for hint in ("SMICM", "Goto", "Shift+F1", "Service Name/Port", "https://sap.example.com:44300",
                             "SICF", "DEFAULT_HOST", "F8", "/sap/bc/adt", "SAP Basis"):
                    self.assertEqual(hint in output.getvalue(), not cached, hint)
                self.assertEqual(original, self.ini.read_bytes())

    def test_cancel_or_blank_keeps_existing_config(self):
        initial = self.ini.read_bytes()
        self.assertFalse(configure(self.root, self.local, show=lambda *x: False))
        self.assertEqual(self.ini.read_bytes(), initial)
        with patch.dict(os.environ, {"BLUEPRINT_SAP_PASSWORD": ""}):
            for name, field in (("base_url", "網址"), ("client", "Client"), ("user", "帳號"),
                                ("password", "密碼"), ("language", "語言")):
                with self.subTest(key=name):
                    def incomplete(old, submit, cached):
                        submit({name:""})
                    with self.assertRaisesRegex(Failure, field):
                        configure(self.root, self.local, show=incomplete)
                    self.assertEqual(self.ini.read_bytes(), initial)
        self.assertFalse(self.local.exists())

    def test_fresh_install_validates_before_writing(self):
        self.ini.unlink()
        content, initial = defaults(self.root)
        with patch.dict(os.environ, {"BLUEPRINT_SAP_PASSWORD": ""}):
            with self.assertRaisesRegex(Failure, "網址.*Client.*帳號.*密碼"):
                prepare(self.root, content, initial, {})
        self.assertFalse(self.ini.exists())
        for key, bad in (("client", "12"), ("user", "username\ninjected"), ("base_url", "http://example.invalid"),
                         ("language", "unknown"), ("expired_cert_sha256", "bad"), ("ca_file", "unknown")):
            with self.subTest(key=key), self.assertRaises(Failure) as caught:
                prepare(self.root, content, initial, {**self.fields, "verify_tls":"true", key:bad})
            self.assertNotIn(self.fields["password"], str(caught.exception))
        def confirm(old, submit, cached):
            self.assertFalse(cached)
            self.assertEqual(old["language"], "ZF")
            self.assertEqual(old["deidentify"], "false")
            self.assertEqual(old["verify_tls"], "false")
            self.assertEqual(old["client"], "")
            submit({**self.fields, "password":"%#;==測試"})
            return True
        self.assertTrue(configure(self.root, self.local, show=confirm))
        cfg = settings(self.root)
        self.assertEqual(cfg.password, "%#;==測試")
        self.assertEqual(cfg.limit, 0)
        self.assertFalse(cfg.mask)
        self.assertTrue(cfg.encrypted)
        self.assertFalse(cfg.verify_tls)
        self.assertNotIn(cfg.password.encode("utf8"), self.ini.read_bytes())
        # 已記錄表單但沒有完成快照時，再啟動仍需能重新設定。
        self.assertFalse(configure(self.root, self.local, show=lambda old, submit, cached: cached))
        self.assertTrue(marker(self.root, self.local, cfg, "configured").is_file())

    def test_machine_change_offline_and_explicit_setup(self):
        cfg = settings(self.root)
        refresh(cfg,local=self.local,factory=Example)
        def offline(old, submit, cached):
            self.assertTrue(cached)
            submit(None)
            return True
        self.assertTrue(configure(self.root, self.local, show=offline))
        before = self.ini.read_bytes()
        self.ini.write_text(EXAMPLE.replace("EXAMPLE_ONLY","").replace("100","-1"),encoding="utf8")
        self.assertTrue(configure(self.root, self.local, show=lambda *_:self.fail("應略過遠端設定")))
        self.assertTrue(configure(self.root, self.local, force=True, show=offline))
        self.ini.write_bytes(before)
        with patch("first_run.socket.gethostname",return_value="different-device"):
            self.assertFalse(configure(self.root, self.local, show=lambda *_:False))
        self.assertEqual(self.ini.read_bytes(), before)

    def test_environment_password_is_not_written_and_old_pin_not_reused(self):
        self.ini.write_text(EXAMPLE.replace("EXAMPLE_ONLY", "") + "\n# keep\n", encoding="utf-8")
        content, old = defaults(self.root)
        with patch.dict(os.environ, {"BLUEPRINT_SAP_PASSWORD":"TEST_ENV_ONLY"}):
            new, cfg = prepare(self.root,content,{**old,"expired_cert_sha256":"f"*64},
                               {"base_url":"https://other.invalid"})
            self.assertEqual(cfg.password,"TEST_ENV_ONLY")
            self.assertEqual(cfg.pin,"")
            self.assertNotIn(cfg.password, new)
            self.assertIn("# keep",new)

    def test_other_login_must_not_inherit_stored_password(self):
        content, old = defaults(self.root)
        with patch.dict(os.environ, {"BLUEPRINT_SAP_PASSWORD": ""}):
            for changes in ({"client":"001"}, {"user":"TEST_OTHER"}, {"base_url":"https://other.invalid"}):
                with self.subTest(changed=list(changes)), self.assertRaisesRegex(Failure, "密碼"):
                    prepare(self.root, content, old, changes)
                _, new = prepare(self.root, content, old, {**changes, "password":"OTHER_TEST_ONLY"})
                self.assertEqual(new.password, "OTHER_TEST_ONLY")
            _, same = prepare(self.root, content, old, {"language":"EN"})
            self.assertEqual(same.password, old["password"])

    def test_bad_numbers_explain_how_to_edit_and_preserve_old_file(self):
        content, old = defaults(self.root)
        before = self.ini.read_bytes()
        for option in ("max_rows", "timeout"):
            with self.assertRaisesRegex(Failure, "擷取選項"):
                prepare(self.root, content, old, {option:"invalid"})
        self.assertEqual(self.ini.read_bytes(), before)

    def test_first_capture_report_then_restart_and_migrate(self):
        seen, resume = threading.Event(), threading.Event()
        self.addCleanup(resume.set)
        def capture(cfg, progress, local, *, stage):
            self.assertEqual(stage, "core")
            progress(0,"T001")
            progress.record("T001",5,26,"reading")
            seen.set()
            resume.wait(8)
            return refresh(cfg,progress,local,Example)
        app=Application(self.root,self.local,capture)
        worker = threading.Thread(target=app._worker)
        # 控制初始化流程的執行緒，取樣不依賴計時。
        with patch("blueprint_query.threading.Thread", return_value=worker):
            app.init()
            self.assertTrue(seen.wait(5))
            first=app.status()["first"]
            self.assertEqual(first["mode"],"fetch")
            self.assertEqual(first["records"]["T001"]["count"],5)
            self.assertFalse(app.acknowledge(first)["saved"])
            resume.set()
            worker.join(10)
        report=app.status()
        self.assertFalse(report["busy"])
        self.assertFalse(report["error"])
        records=report["first"]["records"]
        self.assertEqual(len(records),len(STAGES["core"]))
        self.assertEqual(records["T001"]["total"],26)
        self.assertEqual(records["T001L"]["state"],"limited")
        self.assertIsNone(records["T001L"]["total"])
        self.assertFalse(app.acknowledge({"ticket":"wrong"})["saved"])
        self.assertTrue(app.acknowledge(first)["saved"])
        self.assertNotIn("first",app.status())
        def forbidden(*_):
            self.fail("已有快照不應聯絡 SAP")
        other=Application(self.root,self.local,forbidden)
        other.init()
        self.assertNotIn("first",other.status())
        with patch("first_run.socket.gethostname",return_value="different-device"):
            moved=Application(self.root,self.local,forbidden)
            moved.init()
            check=moved.status()["first"]
            self.assertEqual(check["mode"],"cache")
            self.assertEqual(check["records"],records)
            self.assertTrue(moved.acknowledge(check)["saved"])

    def test_failure_does_not_mark_reviewed(self):
        def fail(*_, **kwargs):
            raise Failure("連線失敗")
        app=Application(self.root,self.local,fail)
        with patch.object(app, "start"):
            app.init()
        app._worker()
        report=app.status()
        self.assertEqual(report["error"],"連線失敗")
        self.assertFalse(app.acknowledge(report["first"])["saved"])
        self.assertFalse(app.first_path.exists())
