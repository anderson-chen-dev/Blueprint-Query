"""只使用隔離的假帳密，驗證 Windows 加密、舊版移轉及錯誤時保留原檔。"""
import configparser
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import config_store as store
import blueprint_query as bq
from blueprint_query import Application
from connection import Failure, settings
from first_run import configure, defaults
from sample import EXAMPLE, ROOT, fixture


@unittest.skipUnless(os.name == "nt", "DPAPI 只在 Windows 上提供")
class EncryptedSettings(unittest.TestCase):
    def setUp(self):
        tmp = fixture()
        self.root = tmp.__enter__()
        self.addCleanup(tmp.__exit__, None, None, None)
        self.ini = self.root / "ADT.ini"
        self.local = self.root / "local"
        self.plain = (EXAMPLE + "\n# 保留備註\n").replace(
            "EXAMPLE_ONLY", "TEST_ONLY_%；測試!#").replace("\n", "\r\n").encode("utf-8-sig")
        self.ini.write_bytes(self.plain)

    def test_full_encryption_preserves_every_byte_and_scope(self):
        before = settings(self.root)
        self.assertTrue(store.protect_existing(self.ini))
        blob = self.ini.read_bytes()
        self.assertTrue(store.protected(blob))
        for private in [b"[SAP]", b"[Query]", b"example.invalid", b"SAMPLE",
                        b"TEST_ONLY_", "保留備註".encode(), b"key_date ="]:
            self.assertNotIn(private, blob)
        self.assertEqual(store.unpack(blob), self.plain)
        current = settings(self.root)
        self.assertTrue(current.encrypted)
        self.assertEqual(current.scope, before.scope)
        self.assertEqual(current.password, before.password)
        self.assertTrue(current.verify_tls)
        self.assertFalse(store.protect_existing(self.ini))
        self.assertEqual(self.ini.read_bytes(), blob)
        self.assertEqual(list(self.root.iterdir()), [self.ini])
        store.save(self.ini, self.plain, expected=blob)
        self.assertNotEqual(self.ini.read_bytes(), blob)

    def test_headless_startup_protects_legacy_and_check_is_read_only(self):
        with patch.object(bq, "ROOT", self.root), patch.object(bq, "Application") as app, \
             patch.object(bq, "Portal"), patch.object(bq, "load", return_value=None), \
             patch.object(bq, "settings", side_effect=lambda **kw:settings(self.root, **kw)), \
             redirect_stdout(io.StringIO()) as out:
            with patch.object(sys, "argv", ["blueprint_query.py", "--launcher", "--check"]):
                self.assertEqual(bq.main(), 0)
                self.assertEqual(self.ini.read_bytes(), self.plain)
                self.assertIn("尚未加密", out.getvalue())
            with patch.object(sys, "argv", ["blueprint_query.py", "--launcher", "--no-browser"]):
                self.assertEqual(bq.main(), 0)
                app.return_value.init.assert_called_once()
            enc = self.ini.read_bytes()
            self.assertTrue(store.protected(enc))
            self.assertEqual(store.unpack(enc), self.plain)
            with patch.object(sys, "argv", ["blueprint_query.py", "--check"]):
                self.assertEqual(bq.main(), 0)
                self.assertEqual(self.ini.read_bytes(), enc)
                self.assertIn("已使用 Windows 帳號加密", out.getvalue())
            self.assertNotIn("TEST_ONLY_", out.getvalue())

    def test_another_process_can_read_same_users_file(self):
        self.assertTrue(store.protect_existing(self.ini))
        result = subprocess.run([sys.executable, "-B", "-I", "-S", "-X", "utf8", "-c",
            "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
            "from connection import settings; c=settings(Path(sys.argv[2])); "
            "sys.exit(0 if c.encrypted and c.password.startswith('TEST_ONLY_') else 3)",
            str(ROOT), str(self.root)], capture_output=True, timeout=12)
        self.assertEqual(result.returncode, 0)
        self.assertFalse(result.stdout or result.stderr)

    def test_damaged_version_or_payload_never_overwrites(self):
        store.protect_existing(self.ini)
        valid = self.ini.read_bytes()
        for broken in (valid[:len(store.MAGIC)], valid[:-10], valid[:30]+bytes([valid[30]^1])+valid[31:],
                       valid+b"extra", valid[:-1]+bytes([valid[-1]^1]),
                       valid.replace(store.MAGIC,b"BQ-ADT-DPAPI\x00\xff")):
            self.ini.write_bytes(broken)
            with self.assertRaises(Failure):
                settings(self.root)
            with self.assertRaises(Failure):
                configure(self.root, self.local, force=True, show=lambda *_:self.fail("不應清空原設定"))
            self.assertEqual(self.ini.read_bytes(), broken)
        self.assertFalse(self.local.exists())

    def test_wrong_profile_cannot_open_or_silently_reset(self):
        store.protect_existing(self.ini)
        before = self.ini.read_bytes()
        with patch.object(store, "_dpapi", side_effect=store.ConfigError(store.UNREADABLE)):
            with self.assertRaisesRegex(Failure, "Windows"):
                defaults(self.root)
            with self.assertRaisesRegex(Failure, "Windows"):
                settings(self.root, local_only=True)
        self.assertEqual(self.ini.read_bytes(), before)

    def test_invalid_plaintext_is_not_replaced(self):
        for raw in (b"", b"[SAP]\n", b"not a config", b"[SAP]\n[Query]\n[Query]\n"):
            self.ini.write_bytes(raw)
            with self.assertRaises(store.ConfigError):
                store.protect_existing(self.ini)
            self.assertEqual(self.ini.read_bytes(), raw)

    def test_write_failure_only_creates_ciphertext_and_keeps_original(self):
        def stop(tmp, dest):
            candidate = tmp.read_bytes()
            self.assertTrue(store.protected(candidate))
            self.assertEqual(store.unpack(candidate), self.plain)
            raise PermissionError("test")
        with patch.object(store.os, "replace", side_effect=stop), self.assertRaises(PermissionError):
            store.protect_existing(self.ini)
        self.assertEqual(self.ini.read_bytes(), self.plain)
        self.assertEqual(list(self.root.iterdir()), [self.ini])

    def test_encryption_failure_never_writes_or_logs_secret(self):
        output = io.StringIO()
        with patch.object(store, "_dpapi", side_effect=store.ConfigError("失敗")), \
             redirect_stdout(output), redirect_stderr(output), self.assertRaises(store.ConfigError):
            store.protect_existing(self.ini)
        self.assertEqual(self.ini.read_bytes(), self.plain)
        self.assertEqual(list(self.root.iterdir()), [self.ini])
        self.assertEqual(output.getvalue(), "")

    def test_cancel_and_concurrent_modification_preserve_other_data(self):
        store.protect_existing(self.ini)
        current = self.ini.read_bytes()
        self.assertFalse(configure(self.root, self.local, force=True, show=lambda *_:False))
        self.assertEqual(current, self.ini.read_bytes())
        with self.assertRaisesRegex(store.ConfigError, "其他程式"):
            store.save(self.ini, self.plain, expected=self.plain)
        self.assertEqual(self.ini.read_bytes(), current)

    def test_setup_updates_encrypted_options_and_never_returns_connection_data(self):
        store.protect_existing(self.ini)
        def change(old, submit, cached):
            self.assertTrue(old["password"].startswith("TEST_ONLY_"))
            submit(dict(verify_tls="false", timeout="72", max_rows="0", key_date="2026-12-01"))
            return True
        self.assertTrue(configure(self.root, self.local, force=True, show=change))
        cfg = settings(self.root)
        self.assertTrue(cfg.encrypted)
        self.assertEqual((cfg.timeout, cfg.limit, cfg.key_date), (72,0,"2026-12-01"))
        self.assertFalse(cfg.verify_tls)
        self.assertIn("保留備註", store.read_text(self.ini))
        local = settings(self.root, local_only=True)
        self.assertEqual(local.password, "")
        overview = Application(self.root, self.local).query("/api/overview", {})
        self.assertTrue(overview["configEncrypted"])
        self.assertFalse(overview["verifyTls"])
        for private in [cfg.password, cfg.user, cfg.url, "TEST_ONLY_", "BEGIN PRIVATE KEY"]:
            self.assertNotIn(private, json.dumps(overview,ensure_ascii=False))

    def test_environment_password_is_not_materialized_in_config(self):
        self.ini.write_text(EXAMPLE.replace("EXAMPLE_ONLY",""), encoding="utf-8")
        with patch.dict(os.environ, {"BLUEPRINT_SAP_PASSWORD":"SESSION_ONLY_SECRET"}):
            store.protect_existing(self.ini)
            self.assertEqual(settings(self.root).password,"SESSION_ONLY_SECRET")
            cfg=configparser.ConfigParser(interpolation=None)
            cfg.read_string(store.read_text(self.ini))
            self.assertFalse(cfg["SAP"]["password"])
